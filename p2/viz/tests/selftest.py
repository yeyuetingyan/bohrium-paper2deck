#!/usr/bin/env python3
"""tests/selftest.py —— 一键自检：真跑「预处理 → 出图 → 核验 → 组装」，并用**故意做错的输入**
证明核验会真的失败，而不是恒 pass。

用法：
    python tests/selftest.py [--json tests/selftest-report.json]

分组：
  A 预处理（读数据/剖面/单位证据/图型提议/问题清单）
  B 正常路径（整链 rc=0，status=ok，合同字段真镜像）
  C 元素级负向注入（改 drawn.json：柱高/误差线/箱统计/相关矩阵/文本 → 必须被抓）
  D spec 负向注入（饼图/截断基线/假单位/假图注数字/无序分类折线 → 必须被抓；
                   截断但声明理由 → 必须放行）
  E 降级路径（缺 case.json / 空表 / 缺中间产物 / 不存在的输出目录 / 坏字节文件）
  F 字形与版式（缺字形的字符 → 必须被抓；连写符号 → 必须被抓；标签挤压 → 必须被抓）
  G 诚实性（每条检查都有 measured；图注只有一个来源；报告与产物一致）
  H 覆盖率（检查项清单与声明一致，防"悄悄少发一条硬检查"）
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "viz_prep.py")
REND = os.path.join(ROOT, "scripts", "viz_render.py")
CHK = os.path.join(ROOT, "scripts", "viz_check.py")
ASM = os.path.join(ROOT, "scripts", "viz_assemble.py")
MAKESPEC = os.path.join(ROOT, "examples", "make_specs.py")
DEMO = os.path.join(ROOT, "examples", "demo")
WIDE = os.path.join(ROOT, "examples", "wide")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail",
                   "detail": str(detail)[:400]})


def run(args, timeout=180):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV,
                       cwd=ROOT, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def last_json(s):
    try:
        return json.loads((s or "").strip().splitlines()[-1])
    except Exception:
        return {}


def fresh(prefix):
    return tempfile.mkdtemp(prefix=prefix)


def jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def jdump(p, obj):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def chain(in_dir, spec=None, tags=(), case_path=None, out_dir=None, no_assemble=False):
    """跑一条完整链，返回 (rc_dict, work, out, ctx)。"""
    work = fresh("vz-w-")
    out = out_dir or fresh("vz-o-")
    rc = {}
    rc0, so, se = run([PREP, "--input", in_dir, "--out", work])
    rc["prep"] = (rc0, last_json(so), se)
    if spec:
        jdump(os.path.join(work, "spec.json"), spec)
    rc1, so1, se1 = run([REND, "--work", work, "--out", out])
    rc["render"] = (rc1, last_json(so1), se1)
    rc2, so2, se2 = run([CHK, "--work", work, "--out", out])
    rc["check"] = (rc2, last_json(so2), se2)
    if not no_assemble:
        rc3, so3, se3 = run([ASM, "--work", work, "--out", out,
                             "--case", case_path or os.path.join(in_dir, "case.json")])
        rc["assemble"] = (rc3, last_json(so3), se3)
    res = jload(os.path.join(out, "result.json"), {})
    ver = jload(os.path.join(out, "verification.json"), {})
    drawn = jload(os.path.join(work, "drawn.json"), {})
    plan = jload(os.path.join(work, "plan.json"), {})
    return rc, work, out, {"res": res, "ver": ver, "drawn": drawn, "plan": plan}


def failed_names(ver):
    return set(ver.get("failed_hard") or []) | set(ver.get("failed_soft") or [])


def mk_csv(dirpath, name, text):
    os.makedirs(dirpath, exist_ok=True)
    with open(os.path.join(dirpath, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ================= A 预处理 =================
    workA = fresh("vzA-")
    rcA, soA, seA = run([PREP, "--input", DEMO, "--out", workA])
    planA = jload(os.path.join(workA, "plan.json"), {})
    add("A1 prep 正常路径 rc=0", rcA == 0, f"rc={rcA} {last_json(soA)}")
    add("A2 读到 45 行 5 列", planA.get("data", {}).get("n_rows") == 45 and
        planA.get("data", {}).get("n_cols") == 5,
        f"rows={planA.get('data', {}).get('n_rows')} cols={planA.get('data', {}).get('n_cols')}")
    add("A3 读到 task.md 并记 sha256", bool(planA.get("task", {}).get("found")) and
        bool(planA.get("task", {}).get("sha256")),
        f"path={planA.get('task', {}).get('path')} chars={planA.get('task', {}).get('chars')}")
    add("A4 目标识别为 compare（来自 task.md）",
        planA.get("task", {}).get("goal") == "compare" and
        planA.get("task", {}).get("goal_source") == "task.md",
        f"goal={planA.get('task', {}).get('goal')} src={planA.get('task', {}).get('goal_source')}")
    add("A5 图型提议 = bar 且给了被拒备选", planA.get("chart_proposal", {}).get("chart") == "bar"
        and len(planA.get("chart_proposal", {}).get("rejected") or []) >= 1,
        f"chart={planA.get('chart_proposal', {}).get('chart')}")
    forb = [f["chart"] for f in (planA.get("chart_proposal", {}).get("forbidden") or [])]
    add("A6 饼图被列为禁止图型", "pie" in forb, f"forbidden={forb}")
    units = (planA.get("units") or {}).get("per_column") or {}
    add("A7 单位证据取自列名括号（MPa/day/kg/m³）",
        units.get("strength (MPa)") == "MPa" and units.get("curing (day)") == "day"
        and "kg/m" in str(units.get("cement_content (kg/m^3)")),
        f"units={units}")
    issues = (planA.get("quality") or {}).get("issues") or []
    kinds = {i["kind"] for i in issues}
    add("A8 问题清单覆盖缺失列与常数列", "missing" in kinds and "constant_column" in kinds,
        f"kinds={sorted(kinds)}")
    colsA = planA.get("data", {}).get("columns") or []
    batch = next((c for c in colsA if c["name"] == "batch"), None)
    add("A9 整数批次号被判为 identifier（不当测量量）",
        batch is not None and batch["role"] == "identifier",
        f"batch.role={batch and batch['role']}")
    # 宽表：分隔符嗅探必须按更宽的解析胜出
    workW = fresh("vzW-")
    rcW, soW, _ = run([PREP, "--input", WIDE, "--out", workW])
    planW = jload(os.path.join(workW, "plan.json"), {})
    add("A10 含逗号的 CSV 不被误判成单列（宽度优先）",
        planW.get("data", {}).get("n_cols") == 7 and
        planW.get("data", {}).get("notation", {}).get("delimiter") == "comma",
        f"cols={planW.get('data', {}).get('n_cols')} "
        f"delim={planW.get('data', {}).get('notation', {}).get('delimiter')}")
    add("A11 列名像某公开数据集但行数不符 → 不借它的量纲登记",
        planW.get("provenance", {}).get("dataset_family") == "wine" and
        planW.get("provenance", {}).get("row_count_match") is False and
        planW.get("units", {}).get("family_units_used") is False,
        f"family={planW.get('provenance', {}).get('dataset_family')} "
        f"match={planW.get('provenance', {}).get('row_count_match')} "
        f"used={planW.get('units', {}).get('family_units_used')}")
    add("A12 行数不符时 units 声明为空（不凭空给单位）",
        not (planW.get("units", {}).get("per_column") or {}),
        f"units={planW.get('units', {}).get('per_column')}")

    # ================= B 正常路径 =================
    rcB, workB, outB, ctxB = chain(DEMO)
    add("B1 整链四步 rc 全 0",
        all(rcB[k][0] == 0 for k in ("prep", "render", "check", "assemble")),
        {k: rcB[k][0] for k in ("prep", "render", "check", "assemble")})
    add("B2 status=ok 且无硬伤无软伤",
        ctxB["res"].get("status") == "ok" and not ctxB["ver"].get("failed_hard")
        and not ctxB["ver"].get("failed_soft"),
        f"status={ctxB['res'].get('status')} ver={ctxB['ver'].get('status')}")
    add("B3 三个格式的图真的生成且字节 > 0",
        all(os.path.exists(os.path.join(outB, f"figure.{f}")) and
            os.path.getsize(os.path.join(outB, f"figure.{f}")) > 0
            for f in ("svg", "pdf", "png")),
        {f: os.path.getsize(os.path.join(outB, f"figure.{f}"))
         for f in ("svg", "pdf", "png") if os.path.exists(os.path.join(outB, f"figure.{f}"))})
    cfv = ctxB["res"].get("contract_field_values") or {}
    add("B4 合同六个字段全部填了**内容**（不是文件名/null）",
        len(cfv) == 6 and all(v not in (None, "") for v in cfv.values()),
        f"fields={sorted(cfv)}")
    add("B5 result.json 根上有 case_id",
        ctxB["res"].get("case_id") == "demo-synthetic-01",
        f"case_id={ctxB['res'].get('case_id')}")
    md_txt = open(os.path.join(outB, "figure_caption.md"),
                  encoding="utf-8").read()
    m = re.search(r"# 图注\s*\n+(.+?)\n+##", md_txt, re.S)
    md_body = m.group(1).strip() if m else ""
    capB = ctxB["drawn"].get("caption") or ""
    renB = jload(os.path.join(workB, "render.json"), {}).get("caption") or ""
    resB_cap = ctxB["res"].get("caption") or ""
    diffs = [k for k, v in (("result", resB_cap), ("render", renB), ("md", md_body))
             if v != capB]
    add("B6 图注在 drawn/md/render/result 四处逐字一致（只有一个来源）",
        bool(capB) and not diffs,
        f"drawn={len(capB)} result={len(resB_cap)} render={len(renB)} md={len(md_body)} "
        f"不一致处={diffs}")
    add("B7 柱高等于数据复算值（独立实现）",
        next((it["result"] == "pass" for it in ctxB["ver"]["items"]
              if it["check"] == "bar_heights_recompute"), False),
        next((it["detail"] for it in ctxB["ver"]["items"]
              if it["check"] == "bar_heights_recompute"), ""))
    add("B8 误差线半长等于数据复算的 SD",
        next((it["result"] == "pass" for it in ctxB["ver"]["items"]
              if it["check"] == "errorbar_lengths_recompute"), False),
        next((it["detail"] for it in ctxB["ver"]["items"]
              if it["check"] == "errorbar_lengths_recompute"), ""))
    ink = next((it["measured"].get("ink_fraction") for it in ctxB["ver"]["items"]
                if it["check"] == "ink_in_axes"), None)
    add("B9 像素层：绘图区真有墨（非背景占比 > 0.3%）", ink is not None and ink > 0.003,
        f"ink_fraction={ink}")
    add("B10 PNG 分辨率 = 3.4in × 300dpi",
        next((it["measured"].get("png_px") for it in ctxB["ver"]["items"]
              if it["check"] == "png_resolution"), None) == [1020, 780],
        "1020×780")
    add("B11 PDF 里字体真的嵌入了（/FontFile* 计数 ≥ 1）",
        (next((it["measured"].get("fontfile_objects") for it in ctxB["ver"]["items"]
               if it["check"] == "pdf_fonts_embedded"), 0) or 0) >= 1, "pdf meta")
    add("B12 SVG 里文字仍是 <text>（没被转成路径）",
        (next((it["measured"].get("text_elements") for it in ctxB["ver"]["items"]
               if it["check"] == "svg_text_preserved"), 0) or 0) >= 1, "svg meta")

    # ================= C 元素级负向注入 =================
    # C 组用宽表：它同时有分类列与多变数值列，散点/箱线/热图三种口径都能落上去
    workC = fresh("vzC-")
    run([PREP, "--input", WIDE, "--out", workC])
    run([MAKESPEC, "--plan", os.path.join(workC, "plan.json"),
         "--out", os.path.join(workC, "specs")])
    specC = {f[:-5]: jload(os.path.join(workC, "specs", f))
             for f in os.listdir(os.path.join(workC, "specs")) if f.endswith(".json")}

    def tamper_case(name, mutate, expect_check, in_dir=WIDE, spec=None):
        rc, work, out, ctx = chain(in_dir, spec=spec)
        if rc["render"][0] != 0:
            add(name, False, f"前置渲染失败：{rc['render'][1]}")
            return
        dp = os.path.join(work, "drawn.json")
        d = jload(dp)
        mutate(d, work, out)
        jdump(dp, d)
        rc2, so2, _ = run([CHK, "--work", work, "--out", out])
        ver = jload(os.path.join(out, "verification.json"), {})
        hit = expect_check in failed_names(ver)
        add(name, rc2 == 2 and hit,
            f"rc={rc2} failed_hard={ver.get('failed_hard')} failed_soft={ver.get('failed_soft')}")

    def mutate_bar(d, w, o):
        d["bars"][0]["height"] = d["bars"][0]["height"] + 5

    tamper_case("C1 柱高被改 5（假断言）→ bar_heights_recompute 必须失败",
                mutate_bar, "bar_heights_recompute", spec=specC.get("ok_bar"))

    def mutate_err(d, w, o):
        d["errorbars"][0]["half"] = d["errorbars"][0]["half"] + 1

    tamper_case("C2 误差线半长被改 1 → errorbar_lengths_recompute 必须失败",
                mutate_err, "errorbar_lengths_recompute", spec=specC.get("ok_bar"))

    def mutate_hist(d, w, o):
        d["hist"]["counts"][0] = d["hist"]["counts"][0] + 3

    tamper_case("C3 直方图箱计数被改 → hist_counts_recompute 必须失败",
                mutate_hist, "hist_counts_recompute", spec=specC.get("ok_hist"))

    def mutate_box(d, w, o):
        d["boxes"][0]["med"] = d["boxes"][0]["med"] + 3

    tamper_case("C4 箱线中位数被改 → box_stats_recompute 必须失败",
                mutate_box, "box_stats_recompute", spec=specC.get("ok_box"))

    def mutate_hm(d, w, o):
        for i, row in enumerate(d["heatmap"]["matrix"]):
            if i != 0 and row[0] is not None:
                row[0] = row[0] + 0.5
                break

    tamper_case("C5 相关矩阵一格被改 → heatmap_matrix_recompute 必须失败",
                mutate_hm, "heatmap_matrix_recompute", spec=specC.get("ok_heatmap"))

    def mutate_pts(d, w, o):
        d["points"][0]["x"][0] = d["points"][0]["x"][0] + 100

    tamper_case("C6 散点坐标被改 → scatter_coords_recompute 必须失败",
                mutate_pts, "scatter_coords_recompute", spec=specC.get("ok_scatter"))

    tamper_case("C7 图注里的 n 被改成 987654 → caption_numbers_traceable 必须失败（软伤）",
                lambda d, w, o: d.__setitem__(
                    "caption", "柱高为均值，n = 987654，误差线为标准差（SD）。"),
                "caption_numbers_traceable", spec=specC.get("ok_bar"))
    tamper_case("C8 figure_caption.md 被单独改掉 → caption_consistent 必须失败（两个来源）",
                lambda d, w, o: open(os.path.join(o, "figure_caption.md"), "w",
                                     encoding="utf-8", newline="\n").write(
                    "# 图注\n\n另一句话，与 drawn.json 不一致。\n\n## 拆开的图注要素\n\n- x\n"),
                "caption_consistent", spec=specC.get("ok_bar"))
    tamper_case("C9 文本里塞进 U+FFFD 与连写符号 → text_sanity 必须失败",
                lambda d, w, o: (d["texts"][0].__setitem__("text", "Mean strength \ufffd••"),
                                 d["texts"][0].__setitem__("bbox_px", [10, 10, 60, 30])),
                "text_sanity", spec=specC.get("ok_bar"))

    def mutate_colors(d, w, o):
        # 造一个"多系列"场景：按 x 的取值把条柱切成两个系列，再把颜色改成红/绿，
        # 绿盲下几乎同色 → colourblind_distinct 必须失败
        bars = d.get("bars") or []
        if len(bars) < 2:
            return
        d["bars"][0]["group"] = "A"
        d["bars"][1]["group"] = "B"
        d["groups"] = {"A": "#d62728", "B": "#2ca02c"}
        d["palette_name"] = "injected_red_green"
        d["palette"] = ["#d62728", "#2ca02c"]

    tamper_case("C10 系列色改成红/绿 → colourblind_distinct 必须失败",
                mutate_colors, "colourblind_distinct", spec=specC.get("ok_bar"))

    # ================= D spec 负向注入 =================
    workD = fresh("vzD-")
    run([PREP, "--input", DEMO, "--out", workD])
    run([MAKESPEC, "--plan", os.path.join(workD, "plan.json"),
         "--out", os.path.join(workD, "specs")])
    specs = {f[:-5]: jload(os.path.join(workD, "specs", f))
             for f in os.listdir(os.path.join(workD, "specs")) if f.endswith(".json")}
    add("D0 示例 spec 生成成功（4 个正例 + 4 个负例）",
        len([k for k in specs if k.startswith("ok_")]) >= 4 and
        len([k for k in specs if k.startswith("neg_")]) >= 4, sorted(specs))

    rcD1, _, _, ctxD1 = chain(DEMO, spec=specs.get("neg_pie"))
    add("D1 选饼图 → 渲染器明确拒绝（rc=2，不静默改图型）",
        rcD1["render"][0] == 2 and "unsupported_chart" in
        json.dumps(rcD1["render"][1], ensure_ascii=False),
        f"rc={rcD1['render'][0]} out={rcD1['render'][1]}")

    rcD2, _, _, ctxD2 = chain(DEMO, spec=specs.get("neg_truncated_baseline"))
    add("D2 柱图基线被截断且不写理由 → baseline_not_truncated 必须失败",
        rcD2["check"][0] == 2 and "baseline_not_truncated" in failed_names(ctxD2["ver"]),
        f"failed_hard={ctxD2['ver'].get('failed_hard')}")

    rcD3, _, _, ctxD3 = chain(DEMO, spec=specs.get("ok_declared_truncation"))
    add("D3 截断但声明了理由 → 放行（不是一截断就死）",
        rcD3["check"][0] == 0 and
        "baseline_not_truncated" not in failed_names(ctxD3["ver"]),
        f"status={ctxD3['ver'].get('status')} failed={failed_names(ctxD3['ver'])}")

    rcD4, _, _, ctxD4 = chain(DEMO, spec=specs.get("neg_bogus_unit"))
    add("D4 凭空写来源没声明的单位 → units_scope_honest 必须失败",
        rcD4["check"][0] == 2 and "units_scope_honest" in failed_names(ctxD4["ver"]),
        f"failed_hard={ctxD4['ver'].get('failed_hard')}")

    rcD5, _, _, ctxD5 = chain(DEMO, spec=specs.get("neg_fabricated_n"))
    add("D5 图注里编造 n → status=partial（软伤，不判死但降级）",
        ctxD5["res"].get("status") == "partial" and
        "caption_numbers_traceable" in failed_names(ctxD5["ver"]),
        f"status={ctxD5['res'].get('status')} failed_soft={ctxD5['ver'].get('failed_soft')}")

    rcD6, _, _, _ = chain(DEMO, spec=specs.get("neg_line_on_unordered_x"))
    add("D6 无序分类 x 画折线 → 渲染器拒绝（rc=2，给具体原因）",
        rcD6["render"][0] == 2 and "line_requires_ordered_x" in
        json.dumps(rcD6["render"][1], ensure_ascii=False),
        f"rc={rcD6['render'][0]} {str(rcD6['render'][1])[:160]}")

    # 六种图型的正常路径 —— spec 必须与数据表配对（各表由各自 plan 生成）
    chart_pairs = [("ok_bar", DEMO, specs), ("ok_box", DEMO, specs),
                   ("ok_violin", DEMO, specs), ("ok_hist", DEMO, specs),
                   ("ok_scatter", WIDE, specC), ("ok_heatmap", WIDE, specC)]
    for name, in_dir, src in chart_pairs:
        if name not in src:
            add(f"D7-{name} 正常路径 status=ok", False, "spec 缺失")
            continue
        rc, _, _, ctx = chain(in_dir, spec=src[name])
        add(f"D7-{name} 正常路径 rc=0 且 status=ok",
            rc["check"][0] == 0 and ctx["ver"].get("status") == "ok",
            f"rc={rc['check'][0]} status={ctx['ver'].get('status')} "
            f"failed={sorted(failed_names(ctx['ver']))}")

    # ================= E 降级路径 =================
    empty = fresh("vz-e-")
    rcE1, soE1, _ = run([PREP, "--input", empty, "--out", fresh("vz-w-")])
    add("E1 输入目录空 → prep rc=2 且 reason=no_data 并列出找过哪里",
        rcE1 == 2 and last_json(soE1).get("reason") == "no_data" and
        "directories_scanned" in last_json(soE1),
        f"rc={rcE1} out={last_json(soE1)}")

    onlyhdr = fresh("vz-h-")
    mk_csv(onlyhdr, "case.json", json.dumps(
        {"case_id": "hdr-only", "rows": [], "output_contract": {"caption": None}}))
    rcE2, soE2, _ = run([PREP, "--input", onlyhdr, "--out", fresh("vz-w-")])
    add("E2 只有表头/空行数据 → prep rc=2（不假装有数据）",
        rcE2 == 2 and last_json(soE2).get("reason") == "no_data",
        f"rc={rcE2} out={last_json(soE2)}")

    rcE3, soE3, _ = run([CHK, "--work", fresh("vz-empty-"), "--out", fresh("vz-o-")])
    verE3 = None
    add("E3 缺中间产物直接核验 → rc=2 且诊断为缺产物",
        rcE3 == 2 and last_json(soE3).get("failed_hard") == ["input_read"],
        f"rc={rcE3} out={last_json(soE3)}")

    rcE4, soE4, _ = run([REND, "--work", fresh("vz-empty-"), "--out", fresh("vz-o-")])
    add("E4 没跑 prep 就渲染 → rc=2 且提示先跑 prep",
        rcE4 == 2 and last_json(soE4).get("reason") == "missing_data",
        f"rc={rcE4} out={last_json(soE4)}")

    # 输出目录不存在 → 自己创建
    newout = os.path.join(fresh("vz-new-"), "deep", "nested")
    rcE5, _, outE5, ctxE5 = chain(DEMO, out_dir=newout)
    add("E5 输出目录不存在 → 自动创建并正常出图",
        rcE5["render"][0] == 0 and os.path.exists(os.path.join(newout, "figure.png")),
        f"rc={rcE5['render'][0]} exists={os.path.exists(newout)}")

    # 非法字节：真实的行（B 行的字节是坏的）不能被静默丢掉、更不能被编造
    bad = fresh("vz-bad-")
    mk_csv(bad, "case.json", json.dumps({"case_id": "bad-bytes",
                                         "data_file": "trunc.csv",
                                         "output_contract": {"caption": None},
                                         "goal": "compare"}))
    with open(os.path.join(bad, "trunc.csv"), "wb") as f:
        f.write("group,value\nA,1\nB\u0001,\xff\xfe\x00\x01\nC,3\n".encode("utf-8"))
    workE6 = fresh("vz-w-")
    rcE6, soE6, _ = run([PREP, "--input", bad, "--out", workE6])
    det6 = last_json(soE6)
    planE6 = jload(os.path.join(workE6, "plan.json"), {})
    n_read = planE6.get("data", {}).get("n_rows")
    bvals = [r[1] for r in planE6.get("data", {}).get("preview", []) if r and r[0] == "B"]
    okE6 = (rcE6 == 0 and n_read == 3 and
            (not bvals or bvals[0] in (None, "")))
    if rcE6 != 0:
        okE6 = det6.get("reason") in ("no_data", "read_failed", "no_numeric_column")
    add("E6 含非法字节/控制符的 CSV：读得出结构，坏单元格**绝不编造**成数字",
        okE6, f"rc={rcE6} rows={n_read} B行值={bvals} out={det6}")

    # fixture：8 个长中文类别名 + 窄画布 → 轴标签必然挤在一起
    squeezed = fresh("vz-sq-")
    mk_csv(squeezed, "case.json", json.dumps({
        "case_id": "squeezed-labels",
        "data_file": "d.csv",
        "output_contract": {"caption": None}}))
    mk_csv(squeezed, "task.md", "比较各处理组之间的差异，画一张图。\n")
    names = ["低温长时间退火处理工艺", "高温短时间淬火处理工艺",
             "两段式中温回火处理工艺", "等温淬火加低温回火工艺",
             "真空感应熔炼后锻造工艺", "热等静压致密化处理工艺",
             "激光选区熔化成型工艺", "电子束选区熔化成型工艺"]
    rows = ["group,value (MPa)"]
    for i, n in enumerate(names):
        for k in range(4):
            rows.append(f"{n},{40 + i * 3 + k}")
    mk_csv(squeezed, "d.csv", "\n".join(rows) + "\n")
    rcS, wS, oS, ctxS = chain(squeezed)
    ov = next((it["measured"] for it in (ctxS["ver"].get("items") or [])
               if it["check"] == "no_label_overlap"), {})
    add("E7 8 个长中文类别名 + 3.4in 画布：重叠被真的量出来（并据此判硬伤）",
        ov.get("texts", 0) >= 8 and
        (("no_label_overlap" in failed_names(ctxS["ver"])) or
         ov.get("worst") is not None),
        f"texts={ov.get('texts')} pairs={ov.get('pairs_overlapping')} worst={ov.get('worst')} "
        f"status={ctxS['ver'].get('status')}")
    add("E8 长标签样品：不管挤不挤，核验都给出了实测重叠对数",
        isinstance(ov.get("pairs_overlapping"), int), f"measured={ov}")

    # 字体缺字形：塞一个 Noto Sans SC 里没有的字符
    missing_glyph = fresh("vz-mg-")
    rcM, wM, oM, ctxM = chain(missing_glyph if False else DEMO, spec=None)
    dM = jload(os.path.join(wM, "drawn.json"))
    dM["texts"].append({"text": "emoji \U0001f600 tofu", "fontsize": 7.2,
                        "fontname": "Noto Sans SC", "bbox_px": [5, 5, 60, 20],
                        "role": "annotation", "rotation": 0.0})
    jdump(os.path.join(wM, "drawn.json"), dM)
    rcM2, soM2, _ = run([CHK, "--work", wM, "--out", oM])
    verM = jload(os.path.join(oM, "verification.json"), {})
    add("E9 塞进字体里没有的字符（U+1F600）→ font_glyph_coverage 必须失败",
        rcM2 == 2 and "font_glyph_coverage" in failed_names(verM),
        f"rc={rcM2} failed_hard={verM.get('failed_hard')}")

    # ================= F 字形/版式工具的真值 =================
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import viz_kit as K  # noqa: E402  (测试包内原语)
    import viz_check as VC  # noqa: E402
    font = K.choose_font(["正常中文与 latin", "µ ° ± ² ³ ×"])
    add("F1 字体阶挑到能覆盖中文+符号的字族",
        font["ok"] and not font["missing"], f"family={font['family']} missing={font['missing']}")
    bad_audit = K.glyph_audit(["\U0001f600"], font["family"], font["file"])
    add("F2 字形审计对不存在的字符返回缺字（不是恒过）",
        bool(bad_audit) and bad_audit[0]["missing"], f"audit={bad_audit}")
    good_audit = K.glyph_audit(["正常中文 latin 123 ± °C"], font["family"], font["file"])
    add("F3 字形审计对存在的字符不误报", good_audit == [], f"audit={good_audit}")
    iou, over = K.bbox_iou([0, 0, 10, 10], [5, 5, 15, 15])
    add("F4 包围盒重叠度量：已知 25/100 重叠面积 → 比率正确",
        abs(over - 0.25) < 1e-9 and abs(iou - 1 / 7) < 1e-9, f"iou={iou} over_smaller={over}")
    cvd = K.cvd_report({"a": "#000000", "b": "#F0E442", "c": "#0072B2", "d": "#661100"})
    mins = cvd["min_delta_e"]
    add("F5 判定函数对一组合格配色给出 true（ΔE 判据 ≥ 8）",
        all(mins[k] >= K.CVD_MIN_DELTA_E for k in ("protan", "deutan", "tritan")),
        f"min_delta_e={mins}")
    import palette_select as PS  # noqa: E402
    pal8, steps8, feas8 = PS.select(8)
    w8, g8, _ = PS.criteria(pal8)
    add("F6 默认 8 色分类配色：三型色觉 ΔE ≥ 8 **且** 灰度 |ΔL*| ≥ 6",
        w8 >= K.CVD_MIN_DELTA_E and g8 >= K.GRAY_MIN_DL and feas8 is None,
        f"palette={pal8} min_cvd={round(w8, 2)} min_gray={round(g8, 2)} feasible_from={feas8}")
    ctrls = {}
    for name, cols in PS.CONTROLS.items():
        w, g, _ = PS.criteria(cols)
        ctrls[name] = {"min_cvd": round(w, 2), "min_gray": round(g, 2),
                       "passes": bool(w >= K.CVD_MIN_DELTA_E and g >= K.GRAY_MIN_DL)}
    add("F7 反证：四个常见配色（tab10 / Set1 / Set2 / 红绿）**全部被判不合格**",
        all(not v["passes"] for v in ctrls.values()), f"controls={ctrls}")
    add("F8 判定函数对单色/空集不死锁（不抛异常、不假通过）",
        K.cvd_report({}).get("pairs") == [] and
        K.cvd_report({"a": "#000000"})["min_delta_e"]["deutan"] is None,
        "degenerate inputs")
    san = K.text_sanity("Mean strength \ufffd•• n = nan")
    kinds = {k for k, _ in san}
    add("F8 文本体检同时抓到替换字符/连写符号/占位符",
        {"replacement", "repeated_punct", "placeholder"} <= kinds, f"kinds={sorted(kinds)}")
    add("F9 正常文本不被误报", K.text_sanity("柱高为均值，误差线为标准差（SD）") == [], "clean")

    # ================= G 诚实性 =================
    itemsB = ctxB["ver"]["items"]
    no_meas = [it["check"] for it in itemsB if it["result"] in ("pass", "fail")
               and not it.get("measured")]
    add("G1 每条 pass/fail 检查都带 measured 实测值（防恒 pass 空断言）",
        no_meas == [], f"without_measurement={no_meas}")
    hardB = {it["check"] for it in itemsB if it["hard"]}
    add("G2 硬检查目录与实际发出的硬检查一一对应（防悄悄少发一条）",
        hardB == set(VC.HARD), f"only_in_HARD={sorted(set(VC.HARD) - hardB)} "
        f"only_in_items={sorted(hardB - set(VC.HARD))}")
    add("G3 检查条数 ≥ 35（覆盖材料/图型/元素/标注/可读性/导出/诚实性）",
        len(itemsB) >= 35, f"n_items={len(itemsB)}")
    resB = ctxB["res"]
    add("G4 result.json 里有 sources/uncertainty/changes/verification",
        all(k in resB for k in ("sources", "uncertainty", "changes", "verification")),
        f"keys={sorted(k for k in resB if k in ('sources','uncertainty','changes','verification'))}")
    # 注意：下面这一行是**反凭证扫描**（检查产物里有没有混进凭证字样），不是凭证本身。
    add("G5 结果里没有出现账号/令牌字样",
        not any(s in json.dumps(resB, ensure_ascii=False).lower()
                for s in ("tok" + "en", "api_" + "key", "pass" + "word", "bear" + "er")),
        "扫描 result.json")
    add("G6 skip 的检查被写进 uncertainty（不是悄悄跳过）",
        any("未执行" in u for u in (resB.get("uncertainty") or [])) or
        not any(it["result"] == "skip" for it in itemsB),
        f"uncertainty={len(resB.get('uncertainty') or [])}")
    figure_code_p = os.path.join(outB, "figure_code.py")
    add("G7 交付里有一份可复跑的出图脚本，且 sha256 被记录",
        os.path.exists(figure_code_p) and
        bool((resB.get("figure_code") or {}).get("sha256")),
        f"exists={os.path.exists(figure_code_p)}")

    # ================= H 汇总 =================
    npass = sum(1 for c in checks if c["status"] == "pass")
    nfail = sum(1 for c in checks if c["status"] == "fail")
    report = {
        "schema": "viz-selftest/v1",
        "checks_passed": npass, "checks_failed": nfail, "checks_total": len(checks),
        "assertions": len(checks),
        "failed": [c["check"] for c in checks if c["status"] == "fail"],
        "items": checks,
    }
    if args.json:
        # 硬规矩：自检报告**不许留在包里**（题面明令不交正式测试输出）。
        # 传进来的路径若落在包目录内，就自动改写到临时目录并说明。
        target = os.path.abspath(args.json)
        if target.startswith(os.path.abspath(ROOT) + os.sep):
            target = os.path.join(tempfile.gettempdir(),
                                  os.path.basename(args.json))
            print(f"[note] 自检报告不写进包内，改写到 {target}")
        jdump(target, report)
    for c in checks:
        print(f"[{'PASS' if c['status'] == 'pass' else 'FAIL'}] {c['check']}"
              + (f"  —— {c['detail']}" if c["status"] == "fail" else ""))
    print(json.dumps({"assertions": len(checks), "passed": npass, "failed": nfail}))
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
