#!/usr/bin/env python3
"""tests/selftest.py —— 一键自检：真跑「归一化 → 出图 → 导出 → 重新实测 → 预检 → 交付」，
并用**故意做坏的产物**证明每条判定真的会红，而不是恒 pass。

用法：
    python tests/selftest.py [--json <报告路径>]

分组：
  A 要求归一化（别名 / 单位 / 字符串尺寸 / 布尔 / 未知键）
  B 正常路径（TIFF/PDF/EPS 三格式：rc、产物名、preflight 结构、result.json、all_pass）
  C 负向注入（把产物改坏 → 指名的那条检查必须 fail）
  D 诚实性（每条判定都有实测；all_pass 与计数自洽；不许出现"已验证兼容"；未识别键不许静默）
  E 边界与降级（EPS 透明 / 矢量 dpi / 位图线宽 / 位图字体 / PDF CMYK / 空要求 / 坏 JSON / 坏脚本）
  F 复核机制（重测对账能抓出被手改的数值与换过的文件）
  G 包体与预算（文件数 / 单文件 / 总量 / 纯文本 / 无 __pycache__ / 无凭证字样 / SKILL.md 头部）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True      # 自检自己也不许在包里留 __pycache__

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, "scripts")
EXPORT = os.path.join(SCRIPTS, "export_artwork.py")
PREFLIGHT_CLI = os.path.join(SCRIPTS, "preflight.py")
FIXTURE = os.path.join(PKG, "examples", "fixture_figure.py")
CORRUPTER = os.path.join(HERE, "corrupt_artifact.py")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

sys.path.insert(0, SCRIPTS)
import export_kit as K            # noqa: E402
import preflight as PF            # noqa: E402

checks: list = []
_CACHE: dict = {}


def _pick_cjk_family():
    """挑一个**这台机器上真有、且含 CJK 字形**的字族，给"正常路径"用。

    找不到就返回 None：正常路径的图会缺字，自检会如实红，而不是假装通过
    ——「本机没有中文字体」这件事必须被人看见。
    """
    from matplotlib import font_manager as fm
    installed = {f.name for f in fm.fontManager.ttflist}
    for cand in ("Noto Sans SC", "Noto Sans CJK SC", "Microsoft YaHei", "SimHei",
                 "Source Han Sans SC", "WenQuanYi Zen Hei"):
        if cand in installed:
            return cand
    return None


CJK_FAMILY = _pick_cjk_family()


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail",
                   "detail": str(detail)[:500]})


def run(args, cwd=None, timeout=600):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV,
                       cwd=cwd or PKG, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def corrupt(*args):
    """跑注入工具（故意把产物改坏）。"""
    rc, so, se = run([CORRUPTER] + list(args))
    if rc != 0:
        raise RuntimeError(f"注入工具失败 rc={rc}: {(se or so)[-300:]}")
    return so


def last_json(s):
    try:
        return json.loads((s or "").strip().splitlines()[-1])
    except Exception:
        return {}


def jload(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def jdump(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def fresh(prefix):
    return tempfile.mkdtemp(prefix=prefix)


def write_req(obj, name="req.json"):
    d = fresh("s06-req-")
    p = os.path.join(d, name)
    jdump(p, obj)
    return p


def norm(obj):
    return K.normalize_requirements(obj)["values"]


def export(req_obj, out_dir=None, judge_only=False, script=FIXTURE, req_name="req.json"):
    """跑一次入口脚本。返回 (rc, 摘要 dict, 输出目录, stderr)。"""
    out_dir = out_dir or fresh("s06-out-")
    req_p = write_req(req_obj, req_name)
    args = [EXPORT, req_p, script, out_dir] + (["--judge-only"] if judge_only else [])
    rc, so, se = run(args)
    return rc, last_json(so), out_dir, se


def cached_export(key, req_obj, req_name="req.json"):
    """正常路径的产物只跑一次，后面注入时拷贝它。"""
    if key not in _CACHE:
        rc, summary, out, se = export(req_obj, req_name=req_name)
        _CACHE[key] = {"rc": rc, "summary": summary, "out": out, "stderr": se,
                       "req_name": req_name, "req": req_obj}
    return _CACHE[key]


def judge_from(src_out, req_obj, mutate=None, req_name="req.json"):
    """把已有产物目录拷进新目录（可选改坏），在复核模式下重新实测判定。"""
    out = fresh("s06-judge-")
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(src_out, out)
    for junk in ("preflight.json", "result.json", "report.md"):
        p = os.path.join(out, junk)
        if os.path.exists(p):
            os.remove(p)
    if mutate:
        mutate(out)
    rc, summary, out2, se = export(req_obj, out_dir=out, judge_only=True,
                                   req_name=req_name)
    return rc, summary, out2, se


def pf_of(out_dir):
    return jload(os.path.join(out_dir, "preflight.json"), {}) or {}


def res_of(out_dir):
    return jload(os.path.join(out_dir, "result.json"), {}) or {}


def check_of(p, cid):
    for c in p.get("checks", []):
        if c.get("id") == cid:
            return c
    return None


def status_of(p, cid):
    c = check_of(p, cid)
    return (c or {}).get("status")


def failed_ids(p):
    return sorted({c["id"] for c in p.get("checks", []) if c.get("pass") is False})


# ---------------------------------------------------------------- 注入配方

REQ_TIFF = {
    "case_id": "selftest-tiff",
    "file_name": "figure_tiff.tiff",
    "format": "TIFF",
    "physical_size": {"width": 3.4, "height": 2.6, "unit": "in"},
    "resolution_dpi": 300,
    "color_mode": "RGB",
    "compression": "LZW",
    "embed_fonts": True,
    "transparency": False,
    "min_line_width_pt": 0.6,
    "max_file_size_mb": 6,
}
REQ_PDF = {
    "case_id": "selftest-pdf",
    "file_name": "figure_pdf.pdf",
    "format": "PDF",
    "page_size_mm": {"width": 86.36, "height": 66.04},
    "dpi": 600,
    "color_space": "RGB",
    "font_embedding": "required",
    "font_family": CJK_FAMILY or "DejaVu Sans",
    "transparency": True,
    "line_width_pt": 0.5,
    "max_file_size_kb": 900,
}
REQ_EPS = {
    "case_id": "selftest-eps",
    "file_name": "figure_eps.eps",
    "format": "EPS",
    "尺 寸": "3.4 x 2.6 in",
    "分辨率": 300,
    "压缩": "none",
    "嵌入字体": True,
    "线宽": "0.7pt",
}


# ---------------------------------------------------------------- 主流程

def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ================= A 要求归一化 =================
    n1 = norm({"filename": "a.tif", "resolution_dpi": 300,
               "physical_size": {"width": 3.4, "height": 2.6, "unit": "in"},
               "colorspace": "CMYK", "compress": "LZW", "embed_fonts": True,
               "transparent": False, "min_line_width": "0.75pt", "max_size": "2 MB"})
    add("A1 英文别名键全部归一（filename/resolution_dpi/colorspace/compress）",
        n1.get("file_name") == "a.tif" and n1.get("format") == "tiff"
        and n1.get("dpi") == 300 and n1.get("color_mode") == "cmyk"
        and n1.get("compression") == "lzw" and n1.get("font_embedded") is True
        and n1.get("transparency") is False
        and abs(n1.get("min_linewidth_pt", 0) - 0.75) < 1e-9
        and n1.get("max_file_size_bytes") == 2000000,
        f"归一结果={n1}")

    raw2 = {"文件名称": "b.pdf", "格式": "PDF", "尺寸": "86.36 mm x 66.04 mm",
            "分辨率": 600, "色彩空间": "RGB", "压缩": "none", "嵌入字体": True,
            "最小线宽": "0.5pt", "文件大小限制": "500KB"}
    n2 = norm(raw2)
    add("A2 中文键能归一（尺寸/分辨率/嵌入字体/最小线宽/文件大小限制）",
        n2.get("format") == "pdf" and n2.get("dpi") == 600
        and abs(n2.get("width_in", 0) - 86.36 / 25.4) < 1e-9
        and abs(n2.get("height_in", 0) - 66.04 / 25.4) < 1e-9
        and n2.get("font_embedded") is True
        and abs(n2.get("min_linewidth_pt", 0) - 0.5) < 1e-9
        and n2.get("max_file_size_bytes") == 500000,
        f"归一结果={n2}")

    n3 = norm({"width_cm": 8.0, "height_mm": 40.0, "dpi": "300 dpi"})
    add("A3 cm/mm 单位换算正确（8cm=3.1496in，40mm=1.5748in）",
        abs(n3.get("width_in", 0) - 8.0 / 2.54) < 1e-9
        and abs(n3.get("height_in", 0) - 40.0 / 25.4) < 1e-9 and n3.get("dpi") == 300,
        f"归一结果={n3}")

    n4 = norm({"figsize": [3.4, 2.6], "size": "3.4 x 2.6 in", "dpi": [300, 300]})
    add("A4 figsize 数组 / 字符串尺寸 / dpi 数组都能读",
        abs(n4.get("width_in", 0) - 3.4) < 1e-9
        and abs(n4.get("height_in", 0) - 2.6) < 1e-9 and n4.get("dpi") == 300,
        f"归一结果={n4}")

    n5 = norm({"file_name": "out.eps"})
    add("A5 没写 format 时从 file_name 扩展名推定",
        n5.get("format") == "eps", f"format={n5.get('format')}")

    n6 = K.normalize_requirements({"weird_unknown_key": 1, "printer_profile": "sRGB",
                                   "file_name": "a.tiff"})
    add("A6 认不出来的键原样列出（不静默丢弃）",
        sorted(n6["unmapped"]) == ["$.printer_profile", "$.weird_unknown_key"],
        f"unmapped={n6['unmapped']}")

    add("A7 布尔字符串解析（yes/required/必须/否/optional）",
        K.parse_bool("yes") is True and K.parse_bool("required") is True
        and K.parse_bool("必须") is True and K.parse_bool("否") is False
        and K.parse_bool("optional") is False,
        "parse_bool 回归")

    n8 = norm({"dpi": {"value": 600}, "size": {"width": 10, "height": 5, "unit": "cm"},
               "font": {"family": "DejaVu Sans", "embed": True}})
    add("A8 嵌套对象（dpi.value / size 对象 / font 对象）能读",
        n8.get("dpi") == 600 and abs(n8.get("width_in", 0) - 10 / 2.54) < 1e-9
        and n8.get("font_family") == "DejaVu Sans" and n8.get("font_embedded") is True,
        f"归一结果={n8}")

    # ================= B 正常路径 =================
    tiff = cached_export("tiff", REQ_TIFF)
    pdf = cached_export("pdf", REQ_PDF)
    eps = cached_export("eps", REQ_EPS)
    good = {"tiff": tiff, "pdf": pdf, "eps": eps}

    for fmt, blob in good.items():
        out = blob["out"]
        want_name = blob["req"]["file_name"]
        artifact = os.path.join(out, want_name)
        add(f"B-{fmt} 入口 rc=0 且产物文件名严格按要求",
            blob["rc"] == 0 and os.path.exists(artifact)
            and os.path.getsize(artifact) > 0,
            f"rc={blob['rc']} name={want_name} "
            f"size={os.path.getsize(artifact) if os.path.exists(artifact) else None}")

    for fmt, blob in good.items():
        p = pf_of(blob["out"])
        ok_struct = bool(p.get("checks")) and all(
            {"id", "group", "required", "measured", "pass", "status", "method"} <= set(c)
            for c in p["checks"])
        add(f"B-{fmt} preflight 每条都有 required/measured/pass/status/method",
            ok_struct and "all_pass" in p and "counts" in p,
            f"n_checks={len(p.get('checks', []))} all_pass={p.get('all_pass')}")

    for fmt, blob in good.items():
        p = pf_of(blob["out"])
        r = res_of(blob["out"])
        ok = (p.get("all_pass") is True and r.get("case_id") == blob["req"]["case_id"]
              and r.get("status") == "ok"
              and r.get("outputs") == [blob["req"]["file_name"]]
              and (p.get("artifact") or {}).get("sha256"))
        add(f"B-{fmt} all_pass=True、result.json 带 case_id 与产物哈希",
            ok, f"status={r.get('status')} case_id={r.get('case_id')} "
                f"sha={(p.get('artifact') or {}).get('sha256', '')[:12]}")

    for fmt, blob in good.items():
        out = blob["out"]
        add(f"B-{fmt} report.md / result.json / preflight.json 三者都落盘",
            all(os.path.exists(os.path.join(out, f)) for f in
                ("report.md", "result.json", "preflight.json")),
            f"out={os.path.basename(out)}")

    p_tiff = pf_of(tiff["out"])
    add("B-tiff 物理尺寸 3.4x2.6 in 与 300dpi 都由实测判过",
        status_of(p_tiff, "physical_size_in") == "pass"
        and status_of(p_tiff, "resolution_dpi") == "pass",
        json.dumps(check_of(p_tiff, "resolution_dpi")["measured"],
                   ensure_ascii=False)[:300])

    p_pdf = pf_of(pdf["out"])
    add("B-pdf 页面尺寸 = 86.36x66.04 mm（换算 3.4x2.6 in）",
        status_of(p_pdf, "physical_size_in") == "pass",
        json.dumps(check_of(p_pdf, "physical_size_in")["measured"],
                   ensure_ascii=False)[:200])

    p_eps = pf_of(eps["out"])
    add("B-eps HiResBoundingBox 推出 3.4x2.6 in，且与整数框自洽",
        status_of(p_eps, "physical_size_in") == "pass"
        and status_of(p_eps, "render_integrity") == "pass",
        json.dumps(check_of(p_eps, "physical_size_in")["measured"],
                   ensure_ascii=False)[:200])

    # ================= C 负向注入 =================
    def mutate_wrong_format(out):
        from PIL import Image
        p = os.path.join(out, "figure_tiff.tiff")
        Image.open(p).save(p + ".png")
        os.remove(p)
        os.replace(p + ".png", p)

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_wrong_format)
    p = pf_of(out)
    add("C1 PNG 字节改名成 .tiff → artifact_format_magic 必须失败",
        rc == 3 and status_of(p, "artifact_format_magic") == "fail",
        f"rc={rc} failed={failed_ids(p)} "
        f"measured={json.dumps(check_of(p, 'artifact_format_magic')['measured'], ensure_ascii=False)[:170]}")

    def mutate_dpi_tag(out):
        p = os.path.join(out, "figure_tiff.tiff")
        corrupt("pillow", "--in", p, "--out", p, "--dpi", "72")

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_dpi_tag)
    p = pf_of(out)
    add("C2 只把 dpi 标签改成 72（像素不动）→ resolution_dpi 必须失败",
        rc == 3 and status_of(p, "resolution_dpi") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'resolution_dpi')['measured'], ensure_ascii=False)[:240]}")

    def mutate_half_px(out):
        p = os.path.join(out, "figure_tiff.tiff")
        corrupt("pillow", "--in", p, "--out", p, "--scale", "0.5", "--dpi", "300")

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_half_px)
    p = pf_of(out)
    add("C3 像素缩到一半但 dpi 标签不变 → 物理尺寸必须失败",
        rc == 3 and status_of(p, "physical_size_in") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'physical_size_in')['measured'], ensure_ascii=False)[:200]}")

    def mutate_compression(out):
        p = os.path.join(out, "figure_tiff.tiff")
        corrupt("pillow", "--in", p, "--out", p, "--compression", "raw")

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_compression)
    p = pf_of(out)
    add("C4 存成不压缩 TIFF（要求 LZW）→ compression 必须失败",
        rc == 3 and status_of(p, "compression") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'compression')['measured'], ensure_ascii=False)[:170]}")

    def mutate_cmyk(out):
        p = os.path.join(out, "figure_tiff.tiff")
        corrupt("pillow", "--in", p, "--out", p, "--mode", "CMYK", "--dpi", "300")

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_cmyk)
    p = pf_of(out)
    add("C5 像素模式改成 CMYK（要求 RGB）→ color_mode 必须失败",
        rc == 3 and status_of(p, "color_mode") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'color_mode')['measured'], ensure_ascii=False)[:170]}")

    def mutate_oversize(out):
        p = os.path.join(out, "figure_tiff.tiff")
        corrupt("oversize", "--in", p, "--out", p, "--pad", "7000000")

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_oversize)
    p = pf_of(out)
    add("C6 追加 7MB 填充（上限 6MB）→ file_size_limit 必须失败",
        rc == 3 and status_of(p, "file_size_limit") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'file_size_limit')['measured'], ensure_ascii=False)[:170]}")

    def mutate_sibling(out):
        shutil.copyfile(os.path.join(out, "figure_tiff.tiff"),
                        os.path.join(out, "figure_tiff.tif"))

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_sibling)
    p = pf_of(out)
    add("C7 目录里多一个 figure_tiff.tif → delivery_completeness 必须失败",
        rc == 3 and status_of(p, "delivery_completeness") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'delivery_completeness')['measured'], ensure_ascii=False)[:200]}")

    def mutate_truncate(out):
        p = os.path.join(out, "figure_tiff.tiff")
        corrupt("truncate", "--in", p, "--out", p, "--fraction", "0.9")

    rc, s, out, se = judge_from(tiff["out"], REQ_TIFF, mutate_truncate)
    p = pf_of(out)
    add("C8 截掉 90% 字节 → artifact_readable 失败，且不留一条「通过」",
        status_of(p, "artifact_readable") == "fail"
        and not any(c.get("pass") is True for c in p.get("checks", [])),
        f"checks={[(c['id'], c['status']) for c in p.get('checks', [])][:7]}")

    def mutate_font3(out):
        corrupt("font3", "--figure-script", FIXTURE,
                "--out", os.path.join(out, "figure_pdf.pdf"))

    rc, s, out, se = judge_from(pdf["out"], REQ_PDF, mutate_font3)
    p = pf_of(out)
    add("C9 PDF 换成 Type3 字体（无 /FontFile*）→ font_embedded 必须失败",
        rc == 3 and status_of(p, "font_embedded") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'font_embedded')['measured'], ensure_ascii=False)[:240]}")

    def mutate_raster_pdf(out):
        p = os.path.join(out, "figure_pdf.pdf")
        corrupt("rasterpdf", "--in", p, "--out", p)

    rc, s, out, se = judge_from(pdf["out"], REQ_PDF, mutate_raster_pdf)
    p = pf_of(out)
    add("C10 PDF 换成整页位图 → vector_preserved 必须失败",
        rc == 3 and status_of(p, "vector_preserved") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'vector_preserved')['measured'], ensure_ascii=False)[:200]}")

    def mutate_no_alpha(out):
        import pymupdf
        target = os.path.join(out, "figure_pdf.pdf")
        src = pymupdf.open(target)
        pix = src[0].get_pixmap(dpi=150)
        new = pymupdf.open()
        page = new.new_page(width=src[0].rect.width, height=src[0].rect.height)
        page.insert_image(src[0].rect, stream=pix.tobytes("png"))
        tmp = target + ".tmp"
        new.save(tmp)
        new.close()
        src.close()
        os.replace(tmp, target)

    rc, s, out, se = judge_from(pdf["out"], REQ_PDF, mutate_no_alpha)
    p = pf_of(out)
    add("C11 透明被抹平（要求透明）→ transparency 必须失败",
        rc == 3 and status_of(p, "transparency") == "fail",
        f"rc={rc} measured={json.dumps(check_of(p, 'transparency')['measured'], ensure_ascii=False)[:200]}")

    def mutate_fake_eps(out):
        with open(os.path.join(out, "figure_eps.eps"), "wb") as f:
            f.write(b"%!PS-Adobe-2.0\n%%BoundingBox: 0 0 245 188\nshowpage\n")

    rc, s, out, se = judge_from(eps["out"], REQ_EPS, mutate_fake_eps)
    p = pf_of(out)
    add("C12 换成没有字体/没有图形操作符的假 EPS → 字体嵌入与文字存在必须失败",
        status_of(p, "font_embedded") == "fail" and status_of(p, "text_present") == "fail",
        f"failed={failed_ids(p)}")

    # ---- C13~C16：2026-12-15 返修补的四条（每条都有 tests/mutation_check.py 的回退变异）----

    def _write_fig(name, source):
        d = fresh("s06-fig-")
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(source.lstrip())
        return p

    cjk_fig = _write_fig("cjk_figure.py", '''
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(3.4, 2.6))
    ax.plot([0, 1, 2], [1, 3, 2], marker="o", linewidth=1.0, label="A")
    ax.set_xlabel("\\u65f6\\u95f4 t (min)")
    ax.set_title("\\u9000\\u706b\\u6e29\\u5ea6")
    ax.legend(fontsize=6.0, frameon=False)
    fig.tight_layout(pad=0.3)
    return fig
''')

    # C13（对应变异 M1）：中文撞上**不含 CJK 字形**的字族 —— DejaVu Sans 任何环境都有，
    # 所以这一条在本机与容器上都会真的缺字，不是"看运气"的断言。
    glyph_out = fresh("s06-c13-")
    rc_g, s_g, out_g, _ = export({**REQ_PDF, "font_family": "DejaVu Sans"},
                                 out_dir=glyph_out, script=cjk_fig)
    p_g = pf_of(out_g)
    gmeas = (check_of(p_g, "text_glyph_coverage") or {}).get("measured") or {}
    gnote = (check_of(p_g, "text_glyph_coverage") or {}).get("note") or ""
    add("C13 中文撞上不含 CJK 的字族 → text_glyph_coverage 必须失败，且报告点名缺了哪些字",
        status_of(p_g, "text_glyph_coverage") == "fail"
        and p_g.get("all_pass") is False
        and bool(gmeas.get("fallback_chars"))
        and bool(gmeas.get("fallback_fonts"))
        and all(c in gnote for c in gmeas["fallback_chars"][:3]),
        f"status={status_of(p_g, 'text_glyph_coverage')} "
        f"fonts={gmeas.get('fallback_fonts')} chars={''.join(gmeas.get('fallback_chars') or [])} "
        f"all_pass={p_g.get('all_pass')} note={gnote[:80]}")

    # C13b：同样缺字，但格式是 TIFF —— 位图读不出字形，必须诚实地记 not_applicable
    #      （不许判 pass 假装核过，也不许判 fail 冤枉它）
    glyph_tiff = fresh("s06-c13b-")
    rc_gt, _, out_gt, _ = export({**REQ_TIFF, "file_name": "figure_glyph.tiff",
                                  "font_family": "DejaVu Sans"},
                                 out_dir=glyph_tiff, script=cjk_fig)
    p_gt = pf_of(out_gt)
    unc_gt = json.dumps(p_gt.get("uncertainties"), ensure_ascii=False)
    add("C13b TIFF 上核不了字形 → not_applicable，并把导出时后端报的缺字写进 uncertainty",
        status_of(p_gt, "text_glyph_coverage") == "not_applicable"
        and "missing from font" in unc_gt,
        f"status={status_of(p_gt, 'text_glyph_coverage')} "
        f"uncertainty={unc_gt[:160]}")

    # C14（对应变异 M3b）：真叠了半透明（alpha=0.3）→ 要求透明时必须判得出有透明
    alpha_fig = _write_fig("alpha_figure.py", '''
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(3.4, 2.6))
    ax.plot([0, 1, 2], [1, 3, 2], marker="o", linewidth=1.0, alpha=0.3, label="A")
    ax.set_xlabel("Time t (min)")
    ax.legend(fontsize=6.0, frameon=False)
    fig.tight_layout(pad=0.3)
    return fig
''')
    alpha_out = fresh("s06-c14-")
    rc_a, _, out_a, _ = export({**REQ_PDF, "font_family": "DejaVu Sans"},
                               out_dir=alpha_out, script=alpha_fig)
    p_a = pf_of(out_a)
    ameas = (check_of(p_a, "transparency") or {}).get("measured") or {}
    add("C14 画面真的叠了半透明（alpha=0.3）→ 要求透明时 transparency 必须 pass",
        status_of(p_a, "transparency") == "pass"
        and bool(ameas.get("extgstate_non_opaque_used")),
        f"status={status_of(p_a, 'transparency')} "
        f"non_opaque={ameas.get('extgstate_non_opaque_used')} "
        f"alpha={ameas.get('alpha_values')}")

    # C15（对应变异 M2）：干净彩色矢量图 → color_mode 必须 pass，且实测到 RGB 着色操作符
    color_fig = _write_fig("color_figure.py", '''
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def make_figure():
    fig, ax = plt.subplots(figsize=(3.4, 2.6))
    ax.plot([0, 1, 2], [1, 3, 2], marker="o", linewidth=1.0, color="#1b6ca8", label="A")
    ax.plot([0, 1, 2], [2, 1, 3], marker="s", linewidth=0.8, color="#d1495b", label="B")
    ax.set_xlabel("Time t (min)")
    ax.legend(fontsize=6.0, frameon=False)
    fig.tight_layout(pad=0.3)
    return fig
''')
    color_out = fresh("s06-c15-")
    rc_c, _, out_c, _ = export({**REQ_PDF, "font_family": "DejaVu Sans"},
                               out_dir=color_out, script=color_fig)
    p_c = pf_of(out_c)
    cmeas = (check_of(p_c, "color_mode") or {}).get("measured") or {}
    rgb_ops = sum((cmeas.get("rgb_ops") or {}).get(k, 0) for k in ("rg", "RG"))
    add("C15 干净彩色矢量图 → color_mode 必须 pass（位置无关地数到 RGB 着色操作符）",
        status_of(p_c, "color_mode") == "pass" and rgb_ops >= 1,
        f"status={status_of(p_c, 'color_mode')} rgb_ops={cmeas.get('rgb_ops')}")

    # C16（对应变异 M4）：output_contract 写成字段名数组时，字段名必须被认出并落进镜像
    contract_out = fresh("s06-c16-")
    rc_k, _, out_k, _ = export({**REQ_TIFF,
                                "output_contract": ["case_id", "status", "artifact",
                                                    "preflight", "all_pass"]},
                               out_dir=contract_out)
    p_k = pf_of(out_k)
    r_k = res_of(out_k)
    cfv = r_k.get("contract_field_values") or {}
    add("C16 requirements 里 output_contract 写成数组 → 字段名被认出（不进 unmapped）且落进镜像",
        r_k.get("unmapped_requirement_keys") == []
        and all(n in cfv for n in ("artifact", "all_pass")),
        f"unmapped={r_k.get('unmapped_requirement_keys')} "
        f"contract_field_values={sorted(cfv.keys())}")

    # ================= D 诚实性 =================
    for fmt, blob in good.items():
        p = pf_of(blob["out"])
        missing = PF.checks_missing_measurement(p.get("checks", []))
        add(f"D-{fmt} 每条 pass/fail 判定都带非空 measured（防恒 pass 空断言）",
            missing == [], f"without_measured={missing}")

    add("D1 报告里有 checks_have_measurements 这条自证检查且为 pass",
        all(status_of(pf_of(b["out"]), "checks_have_measurements") == "pass"
            for b in good.values()),
        "三条产物上都存在且为 pass")

    ok_self, detail = True, []
    for fmt, blob in good.items():
        p = pf_of(blob["out"])
        judged = [c for c in p["checks"] if c.get("pass") in (True, False)]
        recomputed = (all(c["pass"] for c in judged)
                      and not any(c.get("status") == "not_verified" for c in p["checks"]))
        if recomputed != p.get("all_pass"):
            ok_self = False
            detail.append(f"{fmt}: 重算={recomputed} 报告={p.get('all_pass')}")
        counts = p["counts"]
        if counts["passed"] != sum(1 for c in judged if c["pass"]) or \
                counts["failed"] != sum(1 for c in judged if not c["pass"]):
            ok_self = False
            detail.append(f"{fmt}: counts 与逐条判定不符 {counts}")
    add("D2 all_pass 与逐条判定、计数三方自洽",
        ok_self, "; ".join(detail) or "三个格式都自洽")

    claim_words = ["已验证兼容", "已验证该软件", "verified compatible", "已通过 Adobe",
                   "已在 Photoshop", "已用 Ghostscript", "已在实际软件中打开"]
    leaks = []
    for fmt, blob in good.items():
        for f in ("preflight.json", "result.json", "report.md"):
            t = open(os.path.join(blob["out"], f), encoding="utf-8").read()
            for w in claim_words:
                if w in t:
                    leaks.append(f"{fmt}/{f}:{w}")
    add("D3 产物里没有出现「已验证兼容某外部软件」这类断言（题面红线）",
        not leaks, f"命中={leaks}")

    add("D4 result.json 显式声明未做外部软件验证（不是只靠不写）",
        res_of(pdf["out"]).get("honesty", {}).get("external_software_verified") is False
        and "没有" in res_of(pdf["out"]).get("honesty", {}).get("statement", ""),
        f"honesty={res_of(pdf['out']).get('honesty')}")

    add("D5 要求键溯源：每条归一值都能指回原始键路径",
        bool(check_of(p_tiff, "requirements_recognized")["measured"]["source_keys"])
        and check_of(p_tiff, "requirements_recognized")["measured"]["unmapped_keys"] == [],
        json.dumps(check_of(p_tiff, "requirements_recognized")["measured"]["source_keys"],
                   ensure_ascii=False)[:220])

    unk_out = fresh("s06-unk-")
    rc_u, s_u, out_u, _ = export({**REQ_TIFF, "printer_profile": "sRGB",
                                  "colour_target": "ISOcoated"}, out_dir=unk_out)
    p_u = pf_of(out_u)
    unk = check_of(p_u, "requirements_recognized")
    add("D6 要求里混入未知键 → 列为未识别且该条不是 pass",
        status_of(p_u, "requirements_recognized") == "not_verified"
        and len(unk["measured"]["unmapped_keys"]) == 2,
        f"rc={rc_u} unmapped={unk['measured']['unmapped_keys']}")

    # ================= E 边界与降级 =================
    e1_out = fresh("s06-e1-")
    rc_e1, s_e1, out_e1, _ = export({**REQ_EPS, "透明背景": True}, out_dir=e1_out)
    p_e1 = pf_of(out_e1)
    add("E1 要求 EPS 透明背景（本格式做不到）→ transparency 判 fail 并写进 exceptions",
        rc_e1 == 3 and status_of(p_e1, "transparency") == "fail"
        and any(e.get("check") == "transparency" for e in p_e1.get("exceptions", [])),
        f"rc={rc_e1} exceptions={[e.get('check') for e in p_e1.get('exceptions', [])]}")

    add("E2 EPS 上要求 dpi → resolution_dpi 记 not_applicable（不判 pass 也不判 fail）",
        status_of(p_e1, "resolution_dpi") == "not_applicable"
        and check_of(p_e1, "resolution_dpi")["pass"] is None,
        f"status={status_of(p_e1, 'resolution_dpi')} "
        f"pass={check_of(p_e1, 'resolution_dpi')['pass']}")

    add("E3 位图上的线宽 → applied_unverified（附导出施加值），且不阻塞 all_pass",
        status_of(p_tiff, "min_linewidth_pt") == "applied_unverified"
        and (check_of(p_tiff, "min_linewidth_pt").get("applied") or {})
        .get("min_linewidth_pt") is not None
        and p_tiff.get("all_pass") is True,
        json.dumps(check_of(p_tiff, "min_linewidth_pt").get("applied"),
                   ensure_ascii=False)[:200])

    add("E4 位图上要求字体嵌入 → not_applicable（如实说不适用，不算失败也不算通过）",
        status_of(p_tiff, "font_embedded") == "not_applicable"
        and check_of(p_tiff, "font_embedded")["pass"] is None,
        f"status={status_of(p_tiff, 'font_embedded')}")

    cm_out = fresh("s06-cmykpdf-")
    rc_cm, s_cm, out_cm, _ = export({**REQ_PDF, "color_space": "CMYK"}, out_dir=cm_out)
    p_cm = pf_of(out_cm)
    add("E5 PDF 要求 CMYK（工具链做不到）→ not_verified 且 all_pass=False（不许编造通过）",
        rc_cm == 1 and status_of(p_cm, "color_mode") == "not_verified"
        and p_cm.get("all_pass") is False
        and any(e.get("check") == "color_mode" for e in p_cm.get("exceptions", [])),
        f"rc={rc_cm} status={status_of(p_cm, 'color_mode')} "
        f"all_pass={p_cm.get('all_pass')}")

    e6 = fresh("s06-e6-")
    rc_e6, _, _ = run([EXPORT, os.path.join(e6, "missing.json"), FIXTURE,
                       os.path.join(e6, "out")])
    p_e6 = pf_of(os.path.join(e6, "out"))
    add("E6 要求文件不存在 → rc=2 且仍写出 preflight 说明原因",
        rc_e6 == 2 and p_e6.get("counts", {}).get("failed") == 1
        and "requirements_unreadable" in json.dumps(p_e6, ensure_ascii=False),
        f"rc={rc_e6} counts={p_e6.get('counts')}")

    badjson = fresh("s06-e7-")
    jp = os.path.join(badjson, "bad.json")
    with open(jp, "w", encoding="utf-8", newline="\n") as f:
        f.write("{ this is not json ")
    rc_e7, _, _ = run([EXPORT, jp, FIXTURE, os.path.join(badjson, "out")])
    p_e7 = pf_of(os.path.join(badjson, "out"))
    add("E7 要求 JSON 语法坏 → rc=2，写明 JSON 解析失败（不猜着往下跑）",
        rc_e7 == 2 and "requirements_unreadable" in json.dumps(p_e7, ensure_ascii=False)
        and p_e7.get("all_pass") is False,
        f"rc={rc_e7} exceptions={json.dumps(p_e7.get('exceptions'), ensure_ascii=False)[:200]}")

    noscript = fresh("s06-e8-")
    sp = os.path.join(noscript, "no_figure.py")
    with open(sp, "w", encoding="utf-8", newline="\n") as f:
        f.write("import matplotlib\nmatplotlib.use('Agg')\n# 故意不定义 make_figure()\n")
    rc_e8, _, _ = run([EXPORT, write_req(REQ_TIFF), sp,
                       os.path.join(noscript, "out")])
    p_e8 = pf_of(os.path.join(noscript, "out"))
    add("E8 作图脚本没有 make_figure() → rc=2，原因点名（不静默出个空图）",
        rc_e8 == 2 and "make_figure" in json.dumps(p_e8, ensure_ascii=False),
        f"rc={rc_e8} exceptions={json.dumps(p_e8.get('exceptions'), ensure_ascii=False)[:200]}")

    badfig = fresh("s06-e9-")
    bp = os.path.join(badfig, "boom.py")
    with open(bp, "w", encoding="utf-8", newline="\n") as f:
        f.write("def make_figure():\n    raise RuntimeError('SCRIPT_BOOM')\n")
    rc_e9, _, _ = run([EXPORT, write_req(REQ_TIFF), bp,
                       os.path.join(badfig, "out")])
    p_e9 = pf_of(os.path.join(badfig, "out"))
    add("E9 作图脚本抛异常 → rc=2，异常原文留在报告里",
        rc_e9 == 2 and "SCRIPT_BOOM" in json.dumps(p_e9, ensure_ascii=False),
        f"rc={rc_e9}")

    uns_out = fresh("s06-e10-")
    rc_e10, s_e10, out_e10, _ = export({**REQ_TIFF, "file_name": "figure.png",
                                        "format": "PNG"}, out_dir=uns_out)
    p_e10 = pf_of(out_e10)
    add("E10 目标格式不在支持集合（PNG）→ 明确拒绝，不偷偷换成 TIFF",
        rc_e10 == 2 and "unsupported_format" in json.dumps(p_e10, ensure_ascii=False)
        and not os.path.exists(os.path.join(out_e10, "figure.png")),
        f"rc={rc_e10}")

    # ================= F 复核机制（防造假）=================
    ok_re = PF.verify_against_file(os.path.join(tiff["out"], "preflight.json"),
                                   os.path.join(tiff["out"], "figure_tiff.tiff"), "tiff")
    add("F1 未被动过的产物：重测对账一致（ok=True，零处不符）",
        ok_re["ok"] is True and ok_re["mismatches"] == [],
        f"compared={ok_re['compared_fields']} mismatches={ok_re['mismatches'][:2]}")

    tamper_out = fresh("s06-f2-")
    shutil.copytree(tiff["out"], tamper_out, dirs_exist_ok=True)
    p_tamper = pf_of(tamper_out)
    for c in p_tamper["checks"]:
        if c["id"] == "physical_size_in":
            c["measured"]["physical_in"] = [9.99, 9.99]      # 手改报告里的实测值
    jdump(os.path.join(tamper_out, "preflight.json"), p_tamper)
    bad_re = PF.verify_against_file(os.path.join(tamper_out, "preflight.json"),
                                    os.path.join(tiff["out"], "figure_tiff.tiff"), "tiff")
    add("F2 手改 preflight 里的实测值 → 重测对账必须抓出来",
        bad_re["ok"] is False
        and any(m["field"] == "measured"
                and m["in_report"] != m["recomputed_from_file"]
                for m in bad_re["mismatches"]),
        f"mismatches={json.dumps(bad_re['mismatches'], ensure_ascii=False)[:240]}")

    swapped = fresh("s06-f3-")
    shutil.copytree(tiff["out"], swapped, dirs_exist_ok=True)
    shutil.copyfile(os.path.join(pdf["out"], "figure_pdf.pdf"),
                    os.path.join(swapped, "figure_tiff.tiff"))     # 换个文件顶包
    swap_re = PF.verify_against_file(os.path.join(swapped, "preflight.json"),
                                     os.path.join(swapped, "figure_tiff.tiff"), "tiff")
    add("F3 产物被换掉（哈希变了）→ 对账必须报 sha256 不符",
        swap_re["ok"] is False
        and any(m["field"] == "sha256" for m in swap_re["mismatches"]),
        f"report_sha={str(swap_re['artifact_sha256_in_report'])[:12]} "
        f"disk_sha={str(swap_re['artifact_sha256_on_disk'])[:12]}")

    rc_re, so_re, _ = run([PREFLIGHT_CLI, os.path.join(tiff["out"], "figure_tiff.tiff"),
                           "--preflight", os.path.join(tiff["out"], "preflight.json")])
    add("F4 复核命令独立可跑：未改动产物 rc=0",
        rc_re == 0, f"rc={rc_re} ok={last_json(so_re).get('ok')}")

    rc_re2, so_re2, _ = run([PREFLIGHT_CLI, os.path.join(swapped, "figure_tiff.tiff"),
                             "--preflight", os.path.join(swapped, "preflight.json")])
    add("F5 复核命令对顶包文件 rc=3（非零，能当断言用）",
        rc_re2 == 3, f"rc={rc_re2}")

    # ================= G 包体与预算 =================
    files, pycache = [], []
    for root, dirs, names in os.walk(PKG):
        for n in names:
            f = os.path.join(root, n)
            (pycache if "__pycache__" in f else files).append(f)
    total = sum(os.path.getsize(f) for f in files)
    biggest = max(files, key=os.path.getsize)
    add("G1 包内文件数 <= 50", len(files) <= 50, f"n_files={len(files)}")
    add("G2 单文件 <= 500KB",
        os.path.getsize(biggest) <= 500 * 1024,
        f"max={os.path.relpath(biggest, PKG)} {os.path.getsize(biggest)}B")
    add("G3 总量 <= 2MB", total <= 2 * 1024 * 1024, f"total={total}B")

    allowed = ("", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex",
               ".py", ".sh", ".js", ".html", ".css", ".svg")
    bad_ext = [os.path.relpath(f, PKG) for f in files
               if os.path.splitext(f)[1].lower() not in allowed]
    add("G4 包内只有文本类文件（无 png/pdf/pptx/docx）", not bad_ext, f"违规={bad_ext}")
    add("G5 无 __pycache__ / .pyc 残留", not pycache,
        f"files={[os.path.relpath(f, PKG) for f in pycache]}")

    cred_hits = []
    # 敏感词按片段拼，避免本文件自己的源码命中（否则扫描器会把自己抓出来）
    _frag = ["api" + "[-_]?key", "sec" + "ret", "pass" + "wd", "pass" + "word",
             "bear" + "er", "tok" + "en=", "ak_" + "[A-Za-z0-9]"]
    pat = re.compile("(" + "|".join(_frag) + ")", re.I)
    for f in files:
        if os.path.splitext(f)[1].lower() not in (".md", ".txt", ".json", ".yaml", ".yml",
                                                  ".py", ".sh", ".js", ".html", ".css"):
            continue
        try:
            t = open(f, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for m in pat.finditer(t):
            cred_hits.append(f"{os.path.relpath(f, PKG)}:{m.group(0)[:20]}")
    add("G6 包内没有账号/口令/令牌字样", not cred_hits, f"命中={cred_hits[:5]}")

    sk_path = os.path.join(PKG, "SKILL.md")
    sk = open(sk_path, encoding="utf-8").read() if os.path.exists(sk_path) else ""
    fm = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", sk, re.S)
    name_m = re.search(r"(?m)^name:\s*([^\s#]+)", fm.group(1)) if fm else None
    desc_m = re.search(r"(?m)^description:\s*(.+)$", fm.group(1)) if fm else None
    add("G7 SKILL.md 头部合法：YAML 块 + 非空 name / 单行 description",
        bool(fm) and bool(name_m) and bool(desc_m and desc_m.group(1).strip()),
        f"name={name_m.group(1) if name_m else None} "
        f"desc_len={len(desc_m.group(1)) if desc_m else 0}")

    sub = os.path.join(PKG, "SUBMISSION.md")
    sub_txt = open(sub, encoding="utf-8").read() if os.path.exists(sub) else ""
    add("G8 根目录有 SUBMISSION.md，且三块标题齐（好任务/好作品/好效果）",
        bool(sub_txt) and all(h in sub_txt for h in ("好任务", "好作品", "好效果")),
        f"exists={os.path.exists(sub)} chars={len(sub_txt)}")

    mut = os.path.join(HERE, "mutation_check.py")
    add("G9 变异测试工具在位（tests/mutation_check.py）：四条返修改动各有一个可复跑的"
        "回退变异，证明新断言真的会红",
        os.path.isfile(mut),
        f"exists={os.path.isfile(mut)}（跑法：python tests/mutation_check.py）")

    # ================= H 汇总 =================
    npass = sum(1 for c in checks if c["status"] == "pass")
    nfail = sum(1 for c in checks if c["status"] == "fail")
    report = {
        "schema": "artwork-export-selftest/v1",
        "assertions": len(checks),
        "passed": npass,
        "failed": nfail,
        "failed_checks": [c["check"] for c in checks if c["status"] == "fail"],
        "groups": {g: sum(1 for c in checks if c["check"].startswith(g))
                   for g in ("A", "B", "C", "D", "E", "F", "G")},
        "items": checks,
    }
    if args.json:
        target = os.path.abspath(args.json)
        if target.startswith(os.path.abspath(PKG) + os.sep):
            target = os.path.join(tempfile.gettempdir(), os.path.basename(args.json))
            print(f"[note] 自检报告不写进包内，改写到 {target}")
        jdump(target, report)
    for c in checks:
        print(f"[{'PASS' if c['status'] == 'pass' else 'FAIL'}] {c['check']}"
              + (f" -- {c['detail']}" if c["status"] == "fail" else ""))
    print(json.dumps({"assertions": len(checks), "passed": npass, "failed": nfail},
                     ensure_ascii=False))
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
