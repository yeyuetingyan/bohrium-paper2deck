#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mutation_check.py —— **变异测试**：把代码改回旧行为，新断言必须变红。

为什么要有这个文件：一条"永远为真"的检查等于没有检查。`selftest.py` 只能证明
"现在的代码在现在的输入上全绿"，它证明不了"检查真的会红"。这里对四条改动各准备一个
**回退补丁**：把新写法换回旧写法，然后跑同一条断言 —— 断言必须从 PASS 变 FAIL，
而且失败细节要对得上当初那个症状。

    python tests/mutation_check.py                    # 跑全部变异
    python tests/mutation_check.py --only M2,M3       # 只跑指定变异
    python tests/mutation_check.py --json out.json    # 落一份报告

退出码：0 = 每个变异都被抓住（断言变红）；1 = 有变异没被抓住（说明断言是摆设）。
本文件只读自己的包体：变异跑在**临时目录里的副本**上，原包一个字节都不动。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.dont_write_bytecode = True
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


# ---------------------------------------------------------------- 探针输入

FIG_CJK = '''\
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(3.4, 2.6))
    ax.plot([0, 1, 2], [1, 3, 2], marker="o", linewidth=1.0, label="A")
    ax.set_xlabel("\\u65f6\\u95f4 t (min)")
    ax.set_title("\\u9000\\u706b\\u6e29\\u5ea6 25 \\u00b0C")
    ax.legend(fontsize=6.0, frameon=False)
    fig.tight_layout(pad=0.3)
    return fig
'''

FIG_COLOR = '''\
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(3.4, 2.6))
    ax.plot([0, 1, 2], [1, 3, 2], marker="o", linewidth=1.0, color="#1b6ca8", label="A")
    ax.plot([0, 1, 2], [2, 1, 3], marker="s", linewidth=0.8, color="#d1495b", label="B")
    ax.set_xlabel("Time t (min)")
    ax.set_title("Two traces")
    ax.legend(fontsize=6.0, frameon=False)
    fig.tight_layout(pad=0.3)
    return fig
'''

#: 真的叠了半透明：alpha=0.3 的线会走 /CA 0.3 的绘图状态（实测确认）
FIG_ALPHA = FIG_COLOR.replace(
    'ax.plot([0, 1, 2], [1, 3, 2], marker="o", linewidth=1.0, color="#1b6ca8", label="A")',
    'ax.plot([0, 1, 2], [1, 3, 2], marker="o", linewidth=1.0, color="#1b6ca8",\n'
    '            alpha=0.3, label="A")')

#: 探针输入：每个 case 是一份要求 JSON + 一份作图脚本 + 一条"期望的判定"
CASES = {
    # 中文撞上一个不含 CJK 字形的字族 → 后端只能拿回退字体画豆腐块
    "tofu": {
        "req": {"case_id": "mut-tofu", "file_name": "figure.pdf", "format": "PDF",
                "physical_size_in": {"width": 3.4, "height": 2.6}, "dpi": 300,
                "color_space": "RGB", "font_embedding": "required",
                "font_family": "DejaVu Sans", "transparency": False,
                "line_width_pt": 0.5, "max_file_size_kb": 900},
        "fig": FIG_CJK,
    },
    # 彩色矢量图，要求 RGB；操作符会被 matplotlib 压在同一行
    "rgb_color": {
        "req": {"case_id": "mut-color", "file_name": "figure.pdf", "format": "PDF",
                "physical_size_in": {"width": 3.4, "height": 2.6}, "dpi": 300,
                "color_space": "RGB", "font_embedding": "required",
                "transparency": False, "line_width_pt": 0.5, "max_file_size_kb": 900},
        "fig": FIG_COLOR,
    },
    # 完全不透明的图，要求就是不透明
    "opaque": {
        "req": {"case_id": "mut-opaque", "file_name": "figure.pdf", "format": "PDF",
                "physical_size_in": {"width": 3.4, "height": 2.6}, "dpi": 300,
                "color_space": "RGB", "font_embedding": "required",
                "transparency": False, "line_width_pt": 0.5, "max_file_size_kb": 900},
        "fig": FIG_COLOR,
    },
    # 真的叠了半透明（alpha=0.3 的线），要求就是有透明
    "alpha": {
        "req": {"case_id": "mut-alpha", "file_name": "figure.pdf", "format": "PDF",
                "physical_size_in": {"width": 3.4, "height": 2.6}, "dpi": 300,
                "color_space": "RGB", "font_embedding": "required",
                "transparency": True, "line_width_pt": 0.5, "max_file_size_kb": 900},
        "fig": FIG_ALPHA,
    },
    # 要求 JSON 里点名 platform 统一约定的契约字段
    "contract": {
        "req": {"case_id": "mut-contract", "file_name": "figure.tiff", "format": "TIFF",
                "physical_size_in": {"width": 3.4, "height": 2.6}, "dpi": 300,
                "color_mode": "RGB", "compression": "LZW", "embed_fonts": True,
                "transparency": False, "min_line_width_pt": 0.6,
                "output_contract": ["case_id", "status", "artifact", "preflight", "all_pass"]},
        "fig": FIG_COLOR,
    },
}


def run_case(pkg: str, case_key: str, workdir: str) -> dict:
    """在给定包上跑一个探针，返回 (summary, preflight, result)。"""
    spec = CASES[case_key]
    d = os.path.join(workdir, case_key)
    os.makedirs(d, exist_ok=True)
    req_p = os.path.join(d, "requirements.json")
    fig_p = os.path.join(d, "figure_script.py")
    with open(req_p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(spec["req"], f, ensure_ascii=False, indent=2)
    with open(fig_p, "w", encoding="utf-8", newline="\n") as f:
        f.write(spec["fig"])
    out = os.path.join(d, "out")
    p = subprocess.run([sys.executable, "-B",
                        os.path.join(pkg, "scripts", "export_artwork.py"),
                        req_p, fig_p, out],
                       cwd=d, env=ENV, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    pf = _load(os.path.join(out, "preflight.json"))
    res = _load(os.path.join(out, "result.json"))
    return {"rc": p.returncode, "preflight": pf, "result": res,
            "stderr_tail": (p.stderr or "")[-400:]}


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _status(pf, cid):
    for c in pf.get("checks", []):
        if c.get("id") == cid:
            return c.get("status")
    return None


# ---------------------------------------------------------------- 断言

def a_tofu(run):
    """中文撞上不含 CJK 的字族 → 必须判缺字形（fail），而不是 all_pass。"""
    st = _status(run["preflight"], "text_glyph_coverage")
    ok = (st == "fail"
          and run["preflight"].get("all_pass") is False
          and run["result"].get("status") in ("blocked", "partial"))
    detail = ("text_glyph_coverage=%s all_pass=%s status=%s"
              % (st, run["preflight"].get("all_pass"), run["result"].get("status")))
    return ok, detail


def a_rgb(run):
    """彩色的干净矢量图，要求 RGB → color_mode 必须 pass（不能被行首锚定卡成 0 个操作符）。"""
    st = _status(run["preflight"], "color_mode")
    c = next((c for c in run["preflight"].get("checks", [])
              if c.get("id") == "color_mode"), {})
    ops = (c.get("measured") or {}).get("rgb_ops")
    return st == "pass", "color_mode=%s rgb_ops=%s" % (st, ops)


def a_opaque(run):
    """完全不含 alpha 的图 + 要求不透明 → transparency 必须 pass。"""
    st = _status(run["preflight"], "transparency")
    c = next((c for c in run["preflight"].get("checks", [])
              if c.get("id") == "transparency"), {})
    m = c.get("measured") or {}
    detail = ("transparency=%s non_opaque_used=%s marker_count=%s"
              % (st, m.get("extgstate_non_opaque_used"), m.get("extgstate_marker_count")))
    return st == "pass", detail


def a_alpha(run):
    """alpha=0.3 的线 + 要求透明 → transparency 必须 pass（不能把真透明也判没了）。"""
    st = _status(run["preflight"], "transparency")
    c = next((c for c in run["preflight"].get("checks", [])
              if c.get("id") == "transparency"), {})
    m = c.get("measured") or {}
    detail = ("transparency=%s non_opaque_used=%s alpha=%s"
              % (st, m.get("extgstate_non_opaque_used"), m.get("alpha_values")))
    return st == "pass", detail


def a_contract(run):
    """output_contract 点名的字段必须能被认出、并落到 result.json 的镜像里。"""
    res = run["result"]
    unmapped = res.get("unmapped_requirement_keys") or []
    cfv = res.get("contract_field_values") or {}
    missing = [n for n in ("artifact", "all_pass") if n not in cfv]
    ok = (not unmapped) and not missing
    detail = ("unmapped=%s contract_field_values_keys=%s missing=%s"
              % (unmapped, sorted(cfv.keys()), missing))
    return ok, detail


# ---------------------------------------------------------------- 变异表
#
# 每一条 = (被改的文件, 现在的新写法, 换回去的旧写法, 探针 case, 断言, 当初的症状)

MUTATIONS = {
    "M1": {
        "what": "3.1 字形完整性检查（回退字体检测）",
        "file": "scripts/preflight.py",
        "new": """    # ---------- 字形完整性（缺字/豆腐块）----------
    gc = _coverage_checks(fmt, m, export_info, exceptions, uncertainties)
    checks.extend(gc)
""",
        "old": """    # （旧行为：没有字形完整性检查 —— 满图豆腐块也照样 all_pass）
""",
        "case": "tofu",
        "assert": a_tofu,
        "symptom": "中文撞上不含 CJK 的字族：后端用回退字体把字画成豆腐块，"
                   "报告却 all_pass=true / status=ok",
    },
    "M2": {
        "what": "3.2 着色操作符位置无关计数",
        "file": "scripts/measure_artifact.py",
        "new": """    res["color_ops"] = {
        # 位置无关计数（见 count_color_ops 的说明）：不再要求操作数顶行首
        "rg": count_color_ops(content, b"rg", 3),
        "RG": count_color_ops(content, b"RG", 3),
        "k_cmyk_fill": count_color_ops(content, b"k", 4),
        "K_cmyk_stroke": count_color_ops(content, b"K", 4),
        "g_gray": count_color_ops(content, b"g", 1),
        "G_gray_stroke": count_color_ops(content, b"G", 1),
    }
""",
        "old": """    res["color_ops"] = {
        "rg": len(re.findall(rb"(?m)^(?:\\s*[-+0-9.]+\\s+){3}rg\\b", content)),
        "RG": len(re.findall(rb"(?m)^(?:\\s*[-+0-9.]+\\s+){3}RG\\b", content)),
        "k_cmyk_fill": len(re.findall(rb"(?m)^(?:\\s*[-+0-9.]+\\s+){4}k\\b", content)),
        "K_cmyk_stroke": len(re.findall(rb"(?m)^(?:\\s*[-+0-9.]+\\s+){4}K\\b", content)),
        "g_gray": len(re.findall(rb"(?m)^\\s*[-+0-9.]+\\s+g\\b", content)),
        "G_gray_stroke": len(re.findall(rb"(?m)^\\s*[-+0-9.]+\\s+G\\b", content)),
    }
""",
        "case": "rgb_color",
        "assert": a_rgb,
        "symptom": "行首锚定数不到被压在同一行的着色操作符 → 干净彩色矢量图被判 color_mode fail",
    },
    "M3": {
        "what": "3.3 透明度按 ca/CA 真实值判定",
        "file": "scripts/measure_artifact.py",
        "new": '''            if ALPHA_TOL < v < 1.0 - ALPHA_TOL:
                # 0 < alpha < 1：画面上真的叠了半透明
                non_opaque.append(name)
                break
            if v <= ALPHA_TOL:
''',
        "old": '''            # 旧行为：alpha 非空就算非不透明（= 文件里有 /ExtGState 就算有透明）
            if v is not None:
                non_opaque.append(name)
                break
            if v <= ALPHA_TOL:
''',
        "case": "opaque",
        "assert": a_opaque,
        "symptom": "matplotlib 每张图都写一份 /A1 </CA 0 /ca 1>（关描边用）→ 干净的不透明图被判有透明",
    },
    "M3b": {
        "what": "3.3 透明度判据把 0<alpha<1 误当成「不画东西」",
        "file": "scripts/measure_artifact.py",
        "new": """            if ALPHA_TOL < v < 1.0 - ALPHA_TOL:
                # 0 < alpha < 1：画面上真的叠了半透明
                non_opaque.append(name)
                break
""",
        "old": """            # 反向变异：把真半透明（0<alpha<1）也当成"不画东西"，
            # 于是"要求有透明"的判定永远判不出有透明
""",
        "case": "alpha",
        "assert": a_alpha,
        "symptom": "alpha=0.3 的画面上叠着半透明，必须能判出「有透明」",
    },
    "M4": {
        "what": "3.4 output_contract 数组形态的字段名",
        "file": "scripts/export_kit.py",
        "new": """                if canon is None and _match_key(k) == "output_contract":
                    put_contract(v, child)
                    continue
""",
        "old": """                if canon is None and _match_key(k) == "output_contract" \\
                        and not isinstance(v, (dict, list)):
                    put_contract(v, child)
                    continue
""",
        "case": "contract",
        "assert": a_contract,
        "symptom": "列表形态的 output_contract 被当容器递归 → 字段名逐项落进 unmapped，"
                   "result.json 的字段镜像拿不到名字",
    },
}


# ---------------------------------------------------------------- 主流程

def build_mutant(src_pkg: str, spec: dict, dest: str) -> str:
    """把包拷一份，按变异表把新写法换回旧写法。"""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(src_pkg, dest)
    path = os.path.join(dest, spec["file"])
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if spec["new"] not in text:
        raise RuntimeError("变异点没找到（%s）：代码变了，变异表要跟着改" % spec["file"])
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.replace(spec["new"], spec["old"], 1))
    return dest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="变异测试：把代码改回旧行为，断言必须变红")
    ap.add_argument("--only", default=None, help="只跑指定变异，逗号分隔")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    want = [m.strip() for m in (a.only or "").split(",") if m.strip()] or list(MUTATIONS)
    root = tempfile.mkdtemp(prefix="s06-mut-")
    results = []
    baseline: dict = {}

    for mid in want:
        spec = MUTATIONS[mid]
        case = spec["case"]
        if case not in baseline:
            baseline[case] = run_case(PKG, case, os.path.join(root, "pristine"))
        base_ok, base_detail = spec["assert"](baseline[case])

        mutant_pkg = build_mutant(PKG, spec, os.path.join(root, "mutant-" + mid))
        mrun = run_case(mutant_pkg, case, os.path.join(root, "mutant-" + mid))
        mut_ok, mut_detail = spec["assert"](mrun)

        caught = base_ok and not mut_ok
        results.append({
            "id": mid, "what": spec["what"], "case": case,
            "symptom": spec["symptom"],
            "pristine_assert_passed": base_ok, "pristine_detail": base_detail,
            "mutant_assert_passed": mut_ok, "mutant_detail": mut_detail,
            "caught": caught,
        })
        print("=" * 78)
        print("[%s] %s" % ("CAUGHT" if caught else "MISSED", mid) + "  " + spec["what"])
        print("   症状　　：%s" % spec["symptom"])
        print("   原包　　 ：断言 %s —— %s" % ("PASS" if base_ok else "FAIL", base_detail))
        print("   改回旧行为：断言 %s —— %s" % ("PASS" if mut_ok else "FAIL", mut_detail))
        if not caught:
            print("   ⚠ 这个变异没被抓住：新断言是摆设，得修断言或修代码")

    bad = [r["id"] for r in results if not r["caught"]]
    report = {"schema": "artwork-export-mutation/v1", "mutations": len(results),
              "caught": len(results) - len(bad), "missed": bad,
              "root": root, "items": results}
    if a.json:
        target = os.path.abspath(a.json)
        if target.startswith(os.path.abspath(PKG) + os.sep):
            target = os.path.join(tempfile.gettempdir(), os.path.basename(a.json))
            print("[note] 变异报告不写进包内，改写到 %s" % target)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({"mutations": report["mutations"], "caught": report["caught"],
                      "missed": bad}, ensure_ascii=False))
    shutil.rmtree(root, ignore_errors=True)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
