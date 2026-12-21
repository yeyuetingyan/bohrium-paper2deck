#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for the paper2deck skill: happy path + every negative injection.

Run offline. It synthesises its own paper (a real PDF, built on the fly), its own
template, its own case.json -- no binary asset is shipped inside the package -- then
deliberately breaks things and asserts that the pipeline turns red *and names the
offender*. A check that cannot fail is not a check.

  python tests/selftest.py            # run and clean up
  python tests/selftest.py --keep     # keep the work directory for inspection
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SCRIPTS = os.path.join(SKILL, "scripts")
EXAMPLES = os.path.join(SKILL, "examples")
sys.path.insert(0, SCRIPTS)
import common as C  # noqa: E402

RESULTS = []


def expect(name, ok, detail):
    RESULTS.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else " :: " + str(detail)))
    return ok


def run(script, *args, expect_rc=None):
    cmd = [sys.executable, os.path.join(SCRIPTS, script)] + [str(a) for a in args]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONIOENCODING"] = "utf-8"
    # decode as utf-8 explicitly: the sample paper is Chinese and the default
    # locale codec (gbk here) blows up on the child's stdout
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=600,
                       encoding="utf-8", errors="replace")
    return r.returncode, r.stdout, r.stderr


def jload(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def jdump(obj, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    return p


# ------------------------------------------------------------------ fixtures

def make_paper_pdf(txt_path, pdf_path):
    """Build a real PDF from the sample text, honouring its page fences.

    Figure/table captions get a **vector graphic drawn above them** — the same
    layout a journal PDF uses. Without it the package could only ever show
    figures that someone else had already exported as PNG, which is exactly the
    regression this fixture exists to catch (图必须能从 PDF 本体裁出来).
    """
    import pymupdf as fitz
    text = open(txt_path, encoding="utf-8").read()
    import re
    parts = re.split(r"<!--\s*page:\s*(\d+)\s*-->", text)
    pages = []
    for i in range(2, len(parts), 2):
        pages.append(parts[i].strip())
    font, _ = C.find_font(prefer_cjk=True)
    doc = fitz.open()
    fs = 10.5
    chars_per_line = int((595 - 100) // (fs * 1.05))
    line_h = fs * 1.5
    cap_re = re.compile(r"^\s*(图|表|Figure|Table)\s*\d+")

    def draw_block(page, y):
        """A figure-sized vector block: frame + axes + two curves."""
        x0, x1 = 60, 535
        top, bottom = y, y + 118
        page.draw_rect(fitz.Rect(x0, top, x1, bottom), color=(0.55, 0.6, 0.68), width=0.7)
        page.draw_line(fitz.Point(x0 + 30, bottom - 14), fitz.Point(x1 - 20, bottom - 14),
                       color=(0.2, 0.2, 0.2), width=0.8)
        page.draw_line(fitz.Point(x0 + 30, top + 8), fitz.Point(x0 + 30, bottom - 14),
                       color=(0.2, 0.2, 0.2), width=0.8)
        pts_a = [fitz.Point(x0 + 30 + i * 12, bottom - 20 - (i % 7) * 11) for i in range(38)]
        pts_b = [fitz.Point(x0 + 30 + i * 12, bottom - 24 - (i % 5) * 8) for i in range(38)]
        page.draw_polyline(pts_a, color=(0.80, 0.20, 0.20), width=1.0)
        page.draw_polyline(pts_b, color=(0.20, 0.35, 0.70), width=1.0)
        return bottom

    for body in pages:
        page = doc.new_page(width=595, height=842)
        y = 60
        for line in body.splitlines():
            if not line.strip():
                y += line_h * 0.5
                continue
            if cap_re.match(line):
                if y + 150 > 812:
                    page = doc.new_page(width=595, height=842)
                    y = 60
                y = draw_block(page, y) + line_h * 0.8
            text = line
            while text:
                chunk, text = text[:chars_per_line], text[chars_per_line:]
                if y > 820:
                    page = doc.new_page(width=595, height=842)
                    y = 60
                kw = {"fontsize": fs}
                if font:
                    kw.update({"fontfile": font, "fontname": "cjk"})
                page.insert_text(fitz.Point(50, y), chunk, **kw)
                y += line_h
    doc.save(pdf_path)
    doc.close()
    return pdf_path


def make_template(path, accent="C00000"):
    from pptx import Presentation
    import zipfile
    prs = Presentation()
    prs.slide_width, prs.slide_height = int(13.333 * 914400), int(7.5 * 914400)
    prs.save(path)
    # rewrite theme accent1 so "did we keep the template's theme" is falsifiable
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if "theme" in item.filename and item.filename.endswith(".xml"):
                s = data.decode("utf-8")
                import re
                s = re.sub(r"(<a:accent1>\s*<a:srgbClr val=\")([0-9A-Fa-f]{6})",
                           r"\g<1>" + accent, s, count=1)
                data = s.encode("utf-8")
            zout.writestr(item, data)
    os.replace(tmp, path)
    return path


def make_case(path, contract=True):
    case = {
        "case_id": "SAMPLE-CASE",
        "task": "paper to academic deck",
        "slide_count": 9,
        "audience": "lab meeting",
        "duration_min": 15,
        "template": "template.pptx",
        "material": "paper.pdf",
    }
    if contract:
        case["output_contract"] = [
            "editable_source", "export_artifact", "content_map", "evidence_map",
            "compliance_checks", "exceptions", "rerun",
        ]
    return jdump(case, path)


def make_starting_deck(template, path, n_pages):
    """Organizer-style empty starting deck: placeholders, fixed page count."""
    from pptx import Presentation
    prs = Presentation(template)
    layouts = list(prs.slide_layouts)
    for i in range(n_pages):
        lay = layouts[0] if i == 0 else (layouts[1] if len(layouts) > 1 else layouts[0])
        prs.slides.add_slide(lay)
    prs.save(path)
    return path


# ------------------------------------------------------------------ injections

def inject_phantom_citation(plan, out):
    p = copy.deepcopy(plan)
    p["slides"][3]["bullets"][0]["text"] = "晶粒尺寸见（图 9）"
    p["slides"][3]["bullets"][0]["evidence"] = [{
        "kind": "figure", "label": "图9",
        "quote": "扫描电镜结果显示薄膜晶粒尺寸由 320 纳米增至 410 纳米，晶界密度明显下降"}]
    return jdump(p, out)


def inject_untraceable_number(plan, out):
    p = copy.deepcopy(plan)
    p["slides"][5]["bullets"][0]["text"] = "效率由 21.2% 提升至 31.7%"
    return jdump(p, out)


def inject_rewritten_unit(plan, out):
    p = copy.deepcopy(plan)
    p["slides"][5]["bullets"][0]["text"] = "开路电压由 1.09 升至 1.16 A"
    return jdump(p, out)


def inject_schematic_as_data(plan, out):
    p = copy.deepcopy(plan)
    p["slides"][2]["bullets"][1]["text"] = "界面钝化后效率达到 23.4%"
    p["slides"][2]["bullets"][1]["evidence"] = [{
        "kind": "figure", "label": "图1",
        "quote": "甘氨酸辅助界面钝化与器件结构的示意图"}]
    return jdump(p, out)


def inject_overflow(plan, out):
    p = copy.deepcopy(plan)
    # 12 bullets of 38 chars: even at the 14pt floor the block is far taller than
    # the body box, which is exactly the "long text in a narrow box" failure
    long_line = ("本页刻意放入一段远远长于版心的文字，用来证明溢出会被真实字体度量检出，"
                 "而不是被自动缩放成看不清的字号，钝化层在低温浸渍后形成非晶态覆盖层，"
                 "其厚度与覆盖度共同决定界面缺陷密度与串联电阻，需要在同一页里讲清楚。")
    chunks = [long_line[i:i + 38] for i in range(0, 38 * 12, 38)]
    p["slides"][1]["bullets"] = [
        {"text": c, "evidence": [
            {"kind": "section", "label": "S1",
             "quote": "这些缺陷构成非辐射复合中心，直接压低开路电压"}]}
        for c in chunks]
    return jdump(p, out)


def inject_notes_echo(plan, out):
    p = copy.deepcopy(plan)
    s = p["slides"][1]
    s["notes"] = (s["claim"] + "。" + "；".join(b["text"] for b in s["bullets"])) * 2
    return jdump(p, out)


# ------------------------------------------------------------------ main

def make_figures(pm, outdir, labels=None):
    """给 model 里每个图/表造一张替代图（`图1.png` / `fig1.png` / `表1.png`）。

    为什么要造：`result.json` 现在会把"图/表定位点没嵌上图"记成 hard exception
    （页面上本来就印着「图未提供」）。所以"干净的一跑"必须真的有图可嵌，
    否则那条断言测的就不是诚实性，而是"没查"。
    真实的图由 paper_extract 从 PDF 里裁（那是另一个改造）；这里只保证
    "有素材可用时构建器确实会把它们贴上去"。
    """
    os.makedirs(outdir, exist_ok=True)
    from PIL import Image
    made = {}
    for kind, coll in (("figure", pm.get("figures") or []),
                       ("table", pm.get("tables") or [])):
        for it in coll:
            lab = it.get("label")
            if labels and lab not in labels:
                continue
            n = it.get("number")
            names = ["%s.png" % lab]
            if n is not None:
                names.append(("fig%s.png" if kind == "figure" else "tab%s.png") % n)
            p = os.path.join(outdir, names[0])
            Image.new("RGB", (640, 400), (245, 247, 250)).save(p)
            made[lab] = p
    return made


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    work = tempfile.mkdtemp(prefix="p2ppt_selftest_")
    try:
        W = work
        paper_txt = os.path.join(EXAMPLES, "sample_paper_zh.txt")
        paper_pdf = make_paper_pdf(paper_txt, os.path.join(W, "paper.pdf"))
        template = make_template(os.path.join(W, "template.pptx"))
        case = make_case(os.path.join(W, "case.json"))
        plan_path = os.path.join(EXAMPLES, "sample_deck_plan.json")
        plan = jload(plan_path)

        print("== 1. extraction (text + real PDF)")
        rc, out, err = run("paper_extract.py", paper_pdf, "--out", os.path.join(W, "pm.json"))
        pm = jload(os.path.join(W, "pm.json"))
        expect("extract_pdf_ok", rc == 0 and pm is not None, f"rc={rc} {err[-200:]}")
        if pm:
            labels = [f["label"] for f in pm["figures"]]
            kinds = {f["label"]: f["kind"] for f in pm["figures"]}
            expect("extract_finds_figures_tables",
                   set(labels) >= {"图1", "图2", "图3", "图4"} and pm["tables"],
                   f"figures={labels} tables={[t['label'] for t in pm['tables']]}")
            expect("extract_marks_schematic",
                   kinds.get("图1") == "schematic" and kinds.get("图2") == "data",
                   f"kinds={kinds}")
            expect("extract_pages_real", all(f["page"] for f in pm["figures"]),
                   [f["page"] for f in pm["figures"]])

        print("== 2. happy path end to end (real PDF paper + template + case.json)")
        # the PDF path is the one that matters (the platform hands over a real PDF),
        # so the plan's page numbers are checked against the PDF's own extraction
        # locators must survive the PDF path: figure/table numbers are page-anchored,
        # section ids are positional. A PDF page can hold several numbered headings,
        # so section ids legitimately differ between a text source and a PDF source --
        # what must hold is that the plan's ids exist and point at the right title.
        if pm:
            idx = {s["id"]: s["title"] for s in pm["sections"]}
            plan_ids = sorted({e.get("label") for sl in plan["slides"]
                               for b in (sl.get("bullets") or [])
                               for e in (b.get("evidence") or [])
                               if e.get("kind") == "section"})
            aligned = all(pid in idx for pid in plan_ids)
            expect("plan_section_ids_exist_in_pdf_model", aligned,
                   {"plan_ids": plan_ids, "model_ids": sorted(idx)})
            expect("pdf_figures_tables_page_anchored",
                   all(f["page"] == 4 for f in pm["figures"] if f["label"] in ("图1", "图2", "图3"))
                   and pm["tables"] and pm["tables"][0]["page"] == 5,
                   {f["label"]: f["page"] for f in pm["figures"]})
            expect("pdf_table_rows_recovered", pm["tables"][0].get("rows"),
                   len(pm["tables"][0].get("rows") or []))
            # ---- F1：图必须从 PDF 本体裁出来（不是靠外部图目录喂）
            cropped = [f for f in pm["figures"] if f.get("image")]
            on_disk = [f for f in cropped
                       if os.path.exists(os.path.join(f.get("image_dir") or "",
                                                      f["image"]))
                       and os.path.getsize(os.path.join(f.get("image_dir") or "",
                                                        f["image"])) > 5000]
            expect("extract_crops_figures_from_pdf",
                   len(cropped) >= 3 and len(on_disk) == len(cropped),
                   f"cropped={len(cropped)} on_disk={len(on_disk)} "
                   f"of {len(pm['figures'])} figures")
            expect("crop_region_has_page_and_size",
                   all(f.get("clip") and f.get("page") and f.get("width_px")
                       and f.get("crop_status") == "cropped" for f in cropped),
                   [(f["label"], f.get("clip"), f.get("width_px")) for f in cropped][:3])
            expect("crop_carries_its_caption",
                   all((f.get("caption") or "") for f in cropped),
                   [(f["label"], f.get("caption", "")[:12]) for f in cropped])

        O = os.path.join(W, "out")
        WORK = os.path.join(W, "work")
        # 干净的一跑必须真有图可嵌：否则 result.json 会把"图未提供"记成
        # hard exception（那是刻意的诚实性改造，不是 bug）
        figdir = os.path.join(W, "figures")
        made = make_figures(pm or {}, figdir)
        expect("selftest_figure_assets_built", len(made) >= 4, sorted(made))
        rc, out, err = run("run_all.py", "--plan", plan_path, "--paper", paper_pdf,
                           "--case", case, "--template", template,
                           "--work", WORK, "--out", O, "--figure-dir", figdir,
                           "--json", os.path.join(W, "pipeline.json"))
        pipe = jload(os.path.join(W, "pipeline.json"))
        deck = os.path.join(O, "presentation.pptx")
        pdf = os.path.join(O, "presentation.pdf")
        expect("run_all_rc0", rc == 0, f"rc={rc} {err[-300:]}")
        expect("deck_and_pdf_on_disk",
               os.path.exists(deck) and os.path.exists(pdf)
               and os.path.getsize(deck) > 10000 and os.path.getsize(pdf) > 10000,
               f"deck={os.path.getsize(deck) if os.path.exists(deck) else 0} "
               f"pdf={os.path.getsize(pdf) if os.path.exists(pdf) else 0}")

        res = jload(os.path.join(O, "result.json"))
        expect("result_has_case_id", (res or {}).get("case_id") == "SAMPLE-CASE",
               (res or {}).get("case_id"))
        contract = ["editable_source", "export_artifact", "content_map", "evidence_map",
                    "compliance_checks", "exceptions", "rerun"]
        missing = [k for k in contract if k not in (res or {})]
        expect("result_contract_fields", not missing, f"missing={missing}")
        empt = [k for k in contract if not (res or {}).get(k)]
        # an empty `exceptions` list is the correct answer for a clean run, so it is
        # reported separately from genuinely hollow fields
        hollow_empt = [k for k in empt if k != "exceptions"]
        expect("result_contract_not_hollow", not hollow_empt, f"empty={hollow_empt}")
        expect("result_reports_no_exceptions_on_clean_run",
               (res or {}).get("exceptions") == [], (res or {}).get("exceptions"))
        expect("result_no_fabricated_hollow_report",
               (res or {}).get("contract_report", {}).get("contract_fields_missing") == []
               and (res or {}).get("contract_report", {}).get("contract_fields_hollow") == [],
               (res or {}).get("contract_report"))
        expect("result_change_log_maps_plan_to_build",
               any(c.get("kind") == "slide_mapping" and c.get("slide") == 1
                   for c in (res or {}).get("change_log", []))
               and any(c.get("kind") == "template"
                       for c in (res or {}).get("change_log", [])),
               [(c.get("kind"), c.get("slide"))
                for c in (res or {}).get("change_log", [])[:5]])
        cov_root = (res or {}).get("coverage_report")
        expect("result_has_verified_coverage_report",
               isinstance(cov_root, dict)
               and cov_root.get("status") == "ok"
               and cov_root.get("verification") == "verified"
               and cov_root.get("not_verified_gaps") == []
               and (cov_root.get("requirements_total") or 0) >= 5,
               f"coverage_report={cov_root}")

        emap = jload(os.path.join(O, "evidence_map.json"))
        bullets = sum(len(s["bullets"]) for s in (emap or {}).get("slides", []))
        with_ev = sum(len(s["evidence"]) for s in (emap or {}).get("slides", []))
        expect("evidence_map_every_bullet_traced", bullets and bullets == with_ev,
               f"bullets={bullets} evidence={with_ev}")
        expect("evidence_map_has_locators",
               all(e.get("label") and e.get("page") is not None
                   for s in (emap or {}).get("slides", []) for e in s["evidence"]),
               "every entry carries a label + page")

        # coverage gate wired into run_all: clean run emits the sidecar report and
        # adds no coverage exception (the sample plan's spine + roles all land)
        cov_clean = jload(os.path.join(O, "coverage_report.json")) or {}
        expect("run_all_emits_clean_coverage_report",
               ((pipe or {}).get("outputs") or {}).get("coverage_report")
               == "coverage_report.json"
               and cov_clean.get("status") == "ok"
               and cov_clean.get("hard_gaps") == []
               and cov_clean.get("soft_gaps") == []
               and (cov_clean.get("summary") or {}).get("total", 0) >= 5
               and not any(e.get("item") in ("coverage_gate", "coverage_gate_soft")
                           for e in (pipe or {}).get("exceptions", [])),
               f"outputs={((pipe or {}).get('outputs') or {}).get('coverage_report')} "
               f"status={cov_clean.get('status')} summary={cov_clean.get('summary')} "
               f"exceptions={[e.get('item') for e in (pipe or {}).get('exceptions', [])]}")

        render = jload(os.path.join(O, "render.json"))
        chk = jload(os.path.join(O, "check.json"))
        expect("render_artifact_real", (render or {}).get("pages") == 9,
               f"pages={(render or {}).get('pages')} renderer={(render or {}).get('renderer')}")
        expect("font_embedded_in_pdf", (render or {}).get("font_embedding_ok") is True,
               (render or {}).get("fonts_not_embedded"))
        expect("no_overflow_on_clean_deck",
               (chk or {}).get("metrics", {}).get("overflowing_boxes") == 0,
               (chk or {}).get("metrics"))
        expect("notes_not_repeating_clean_deck",
               (chk or {}).get("metrics", {}).get("max_notes_overlap", 1) <= 0.45,
               (chk or {}).get("metrics", {}).get("max_notes_overlap"))

        # ------------------------------------------------------------------ 2b
        # 平台的真实输入只有 PDF + 模板。图必须从论文本体裁出来 —— 这一节
        # **故意不给 --figure-dir**，并断言图页真的出现了。
        print("== 2b. 只给 PDF（不给 --figure-dir）：图必须从论文本体进来")
        O2 = os.path.join(W, "out_pdfonly")
        WORK2 = os.path.join(W, "work_pdfonly")
        rc, out, err = run("run_all.py", "--plan", plan_path, "--paper", paper_pdf,
                           "--case", case,
                           "--work", WORK2, "--out", O2, "--skip-render",
                           "--json", os.path.join(W, "pipeline_pdfonly.json"))
        expect("pdf_only_run_rc0", rc == 0, f"rc={rc} {err[-200:]}")
        b2 = jload(os.path.join(WORK2, "build.json")) or {}
        pipe2 = jload(os.path.join(W, "pipeline_pdfonly.json")) or {}
        expect("template_autodiscovered_from_case_in_run_all",
               b2.get("template_used") is True
               and (pipe2.get("template") or {}).get("source") == "case.template",
               f"used={b2.get('template_used')} "
               f"source={(pipe2.get('template') or {}).get('source')}")
        figslides = [s for s in b2.get("per_slide") or [] if s.get("figure_embedded")]
        expect("figures_enter_without_figure_dir", len(figslides) >= 3,
               f"{len(figslides)} slides carry a picture; "
               f"lookup={[i for i in (b2.get('image_lookup') or []) if i.get('how') == 'none'][:4]}")
        areas = [s.get("figure_area_in2") or 0 for s in figslides]
        # 旧版把图塞进 3.55in 的侧栏卡（实测 7.09 in²）；图页版式必须明显更大
        expect("figure_page_is_a_real_figure_page",
               bool(areas) and min(areas) >= 12.0, f"areas={areas}")
        expect("figure_page_uses_figure_layout",
               all(s.get("layout_used") == "figure" for s in figslides),
               [(s["slide"], s.get("layout_used")) for s in figslides])
        from pptx import Presentation as _Prs
        deck2 = _Prs(os.path.join(O2, "presentation.pptx"))
        figtexts = []
        for s in figslides:
            sl = deck2.slides[s["slide"] - 1]
            figtexts.append(" ".join(sh.text_frame.text for sh in sl.shapes
                                     if sh.has_text_frame))
        expect("figure_caption_and_source_printed",
               all("来源：" in t for t in figtexts)
               and any("图" in t for t in figtexts),
               [t[:40] for t in figtexts][:3])

        # ---- 表：只给 PDF 也要排成"真表"（原生 pptx 表格，不是图）
        tblslides = [s for s in b2.get("per_slide") or [] if s.get("table_rendered")]
        expect("table_rendered_without_figure_dir", len(tblslides) >= 1,
               [(s["slide"], s.get("table_rows_shown"), s.get("table_cols"))
                for s in tblslides])
        native = []
        for s in tblslides:
            sl = deck2.slides[s["slide"] - 1]
            for sh in sl.shapes:
                if getattr(sh, "has_table", False):
                    native.append({"slide": s["slide"],
                                   "rows": len(sh.table.rows),
                                   "cols": len(sh.table.columns),
                                   "header_bold": bool(sh.table.cell(0, 0).text_frame
                                                       .paragraphs[0].runs
                                                       and sh.table.cell(0, 0).text_frame
                                                       .paragraphs[0].runs[0].font.bold)})
        expect("table_is_a_native_pptx_table",
               bool(native) and all(n["rows"] >= 2 and n["cols"] >= 2 for n in native)
               and all(n["header_bold"] for n in native), native)
        ttexts = []
        for s in tblslides:
            sl = deck2.slides[s["slide"] - 1]
            ttexts.append(" ".join(sh.text_frame.text for sh in sl.shapes
                                   if sh.has_text_frame))
        expect("table_caption_and_source_printed",
               all("来源：表" in t for t in ttexts), [t[:40] for t in ttexts][:2])

        # ---------------------------------------------------------------- 2c
        # 模板自动发现：plan.deck.template 与 /input 默认位都不该要求命令行再传 --template
        print("== 2c. template auto-discovery (plan.deck / /input default)")
        plan_tpl = copy.deepcopy(plan)
        plan_tpl["deck"]["template"] = "template.pptx"
        plan_tpl_path = jdump(plan_tpl, os.path.join(W, "plan_plan_tpl.json"))
        rc, out, err = run("build_deck.py", plan_tpl_path,
                           "--out", os.path.join(W, "deck_plan_tpl.pptx"),
                           "--paper-model", os.path.join(W, "pm.json"),
                           "--figure-dir", figdir,
                           "--json", os.path.join(W, "build_plan_tpl.json"))
        btpl = jload(os.path.join(W, "build_plan_tpl.json")) or {}
        expect("template_discovered_from_plan_deck",
               rc == 0 and btpl.get("template_used") is True
               and btpl.get("template_source") == "plan.deck.template"
               and (btpl.get("theme") or {}).get("accent1") == "#C00000",
               f"rc={rc} used={btpl.get('template_used')} "
               f"source={btpl.get('template_source')} theme={btpl.get('theme')}")
        got, src = C.discover_template(None, plan={"deck": {}}, case={},
                                       default_paths=(template,))
        expect("template_discovered_from_input_default",
               bool(got) and os.path.abspath(got) == os.path.abspath(template)
               and str(src).startswith("default:"),
               f"got={got} source={src}")

        # ---------------------------------------------------------------- 2d
        # starting deck：在组织者给的壳子上就地填，页数与版式名不许变
        print("== 2d. starting deck edited in place (layout + page count preserved)")
        sd_path = make_starting_deck(template, os.path.join(W, "starting-deck.pptx"), 9)
        sd_out = os.path.join(W, "deck_inplace.pptx")
        rc, out, err = run("build_deck.py", plan_path, "--out", sd_out,
                           "--paper-model", os.path.join(W, "pm.json"),
                           "--template", template, "--starting-deck", sd_path,
                           "--figure-dir", figdir,
                           "--json", os.path.join(W, "build_inplace.json"))
        bi = jload(os.path.join(W, "build_inplace.json")) or {}
        sdi = bi.get("starting_deck") or {}
        from pptx import Presentation as _PrsSd
        deck_sd = _PrsSd(sd_out) if os.path.exists(sd_out) else None
        sd_titles = ([s.shapes.title.text_frame.text if s.shapes.title else ""
                      for s in deck_sd.slides] if deck_sd else [])
        sd_layouts = [s.slide_layout.name for s in deck_sd.slides] if deck_sd else []
        plan_claims = [C.norm(s.get("claim")) for s in plan["slides"]]
        expect("starting_deck_used_in_place",
               rc == 0 and bi.get("starting_deck_used") is True
               and sdi.get("mode") == "in_place" and sdi.get("pages") == 9
               and deck_sd is not None and len(deck_sd.slides) == 9,
               f"rc={rc} used={bi.get('starting_deck_used')} mode={sdi.get('mode')} "
               f"pages={sdi.get('pages')} slides={len(deck_sd.slides) if deck_sd else None}")
        expect("starting_deck_layout_names_preserved",
               len(sd_layouts) == 9 and sd_layouts[0] == "Title Slide"
               and all(n == "Title and Content" for n in sd_layouts[1:]),
               sd_layouts)
        expect("starting_deck_titles_match_plan",
               sd_titles == plan_claims,
               f"{sd_titles[:2]} vs {plan_claims[:2]}")
        ip_fig = [s for s in bi.get("per_slide") or [] if s.get("figure_embedded")]
        ip_tbl = [s for s in bi.get("per_slide") or [] if s.get("table_rendered")]
        expect("starting_deck_embeds_figures_and_table",
               len(ip_fig) >= 3 and len(ip_tbl) >= 1,
               f"figures={len(ip_fig)} tables={len(ip_tbl)}")
        rc, out, err = run("check_deck.py", sd_out, "--plan", plan_path,
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--template", template,
                           "--json", os.path.join(W, "check_inplace.json"))
        ci = jload(os.path.join(W, "check_inplace.json")) or {}
        expect("starting_deck_inplace_check_passes",
               rc == 0 and not ci.get("hard_failures"),
               f"rc={rc} hard={ci.get('hard_failures')} soft={ci.get('soft_failures')}")
        expect("starting_deck_change_log_recorded",
               len(sdi.get("edited") or []) == 9
               and all((p.get("changes") or []) for p in sdi.get("edited") or []),
               len(sdi.get("edited") or []))
        # short starting deck: pages that exist are filled, surplus plan slides are
        # declared (not silently dropped, not appended to break the template)
        sd8_path = make_starting_deck(template, os.path.join(W, "starting-deck-8.pptx"), 8)
        sd8_out = os.path.join(W, "deck_inplace8.pptx")
        rc, out, err = run("build_deck.py", plan_path, "--out", sd8_out,
                           "--paper-model", os.path.join(W, "pm.json"),
                           "--template", template, "--starting-deck", sd8_path,
                           "--figure-dir", figdir,
                           "--json", os.path.join(W, "build_inplace8.json"))
        bi8 = jload(os.path.join(W, "build_inplace8.json")) or {}
        sd8i = bi8.get("starting_deck") or {}
        expect("starting_deck_page_mismatch_declared",
               rc == 0 and bi8.get("slides") == 8
               and len(sd8i.get("unmatched_plan_slides") or []) == 1,
               f"rc={rc} slides={bi8.get('slides')} "
               f"unmatched={sd8i.get('unmatched_plan_slides')}")
        rc, out, err = run("make_result.py", "--case-id", "SAMPLE-CASE", "--case", case,
                           "--plan", plan_path, "--paper-model", os.path.join(W, "pm.json"),
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--evidence-report", os.path.join(O, "evidence_report.json"),
                           "--plan-check", os.path.join(WORK, "plan_check.json"),
                           "--deck", sd8_out, "--check", os.path.join(O, "check.json"),
                           "--render", os.path.join(O, "render.json"),
                           "--build", os.path.join(W, "build_inplace8.json"),
                           "--rerun", os.path.join(O, "rerun.json"),
                           "--out", os.path.join(W, "result_inplace8.json"))
        ri8 = jload(os.path.join(W, "result_inplace8.json")) or {}
        expect("starting_deck_page_mismatch_downgrades_partial",
               ri8.get("status") == "partial"
               and any(c.get("check") == "deck:starting_deck_page_mismatch"
                       and c.get("status") == "fail" for c in ri8.get("compliance_checks", [])),
               f"status={ri8.get('status')} "
               f"fails={[c.get('check') for c in ri8.get('compliance_checks', []) if c.get('status') == 'fail']}")
        # a broken starting deck must fall back to the normal path and say so
        bad_sd = os.path.join(W, "broken-deck.pptx")
        with open(bad_sd, "w", encoding="utf-8") as f:
            f.write("this is not a pptx")
        rc, out, err = run("build_deck.py", plan_path,
                           "--out", os.path.join(W, "deck_bad_sd.pptx"),
                           "--paper-model", os.path.join(W, "pm.json"),
                           "--template", template, "--starting-deck", bad_sd,
                           "--figure-dir", figdir,
                           "--json", os.path.join(W, "build_bad_sd.json"))
        bsd = jload(os.path.join(W, "build_bad_sd.json")) or {}
        expect("broken_starting_deck_falls_back_honestly",
               bsd.get("starting_deck_used") is False and bsd.get("slides") == 9
               and any(e.get("item") == "starting_deck_open"
                       for e in bsd.get("exceptions", [])),
               bsd.get("exceptions"))

        # ---------------------------------------------------------------- 2e
        print("== 2e. plan_assist deterministic skeleton")
        pa_plan = os.path.join(W, "plan_assist.json")
        rc, out, err = run("plan_assist.py", os.path.join(W, "pm.json"),
                           "--case", case, "--out", pa_plan,
                           "--json", os.path.join(W, "assist_report.json"))
        ap = jload(pa_plan) or {}
        ar = jload(os.path.join(W, "assist_report.json")) or {}
        roles_pa = [s.get("role") for s in ap.get("slides", [])]
        expect("plan_assist_generates_skeleton",
               rc == 0 and len(ap.get("slides", [])) == 9
               and {"title", "problem", "method", "evidence", "conclusion"} <= set(roles_pa)
               and ar.get("status") == "ok",
               f"rc={rc} slides={len(ap.get('slides', []))} roles={roles_pa}")
        rc_v, _, _ = run("validate_plan.py", pa_plan, "--paper-model",
                         os.path.join(W, "pm.json"), "--case", case,
                         "--json", os.path.join(W, "assist_plan_check.json"))
        apc = jload(os.path.join(W, "assist_plan_check.json")) or {}
        rc_e, _, _ = run("evidence_check.py", pa_plan, "--paper-model",
                         os.path.join(W, "pm.json"),
                         "--out", os.path.join(W, "assist_emap.json"),
                         "--json", os.path.join(W, "assist_erep.json"))
        aep = jload(os.path.join(W, "assist_erep.json")) or {}
        expect("plan_assist_skeleton_passes_both_gates",
               rc_v == 0 and rc_e == 0
               and not apc.get("hard_failures") and not aep.get("hard_failures"),
               f"validate={rc_v} {apc.get('hard_failures')} "
               f"evidence={rc_e} {aep.get('hard_failures')}")

        print("== 2f. notes: anchored, non-echo, fallback for missing notes")
        ap_slides = ap.get("slides", [])
        anchored, anchor_misses, overlaps_pa = 0, [], []
        for sl in ap_slides:
            nt = C.norm(sl.get("notes"))
            page_text = " ".join([C.norm(sl.get("claim"))] + [
                C.norm(b.get("text")) for b in (sl.get("bullets") or [])])
            overlaps_pa.append(round(C.overlap_ratio(nt, page_text), 3))
            exp = []
            for b in sl.get("bullets") or []:
                for e in (b.get("evidence") or []):
                    lab = e.get("label")
                    pg = C.locator_page(pm, lab, e.get("quote"))
                    if lab and pg not in (None, ""):
                        exp.append(f"{lab}（p.{pg}）")
            if sl.get("role") == "title":
                exp += [f"{s.get('id')}（p.{s.get('page')}）"
                        for s in (pm or {}).get("sections") or []
                        if s.get("id") and s.get("page") not in (None, "")]
            if nt and any(x in nt for x in exp):
                anchored += 1
            else:
                anchor_misses.append((sl.get("n"), exp[:3], nt[:60]))
        expect("plan_assist_notes_cite_locator_and_page",
               len(ap_slides) == 9 and anchored == len(ap_slides) and not anchor_misses,
               f"anchored={anchored}/{len(ap_slides)} misses={anchor_misses[:2]}")
        expect("plan_assist_notes_low_overlap",
               bool(overlaps_pa) and max(overlaps_pa) <= 0.45,
               f"max={max(overlaps_pa or [0])} per_slide={overlaps_pa}")

        # Strip notes from four content slides: build_deck must fill every page
        # with an anchored fallback, no hard gate may fire, and status stays ok.
        strip_plan = copy.deepcopy(plan)
        dropped = []
        for sl in strip_plan.get("slides") or []:
            if sl.get("role") == "title" or sl.get("n") in (2, 3, 5, 6):
                if sl.pop("notes", None):
                    dropped.append(sl.get("n"))
        strip_path = jdump(strip_plan, os.path.join(W, "plan_missing_notes.json"))
        FW, FO = os.path.join(W, "fallback_work"), os.path.join(W, "fallback_out")
        rc_fb, out_fb, err_fb = run(
            "run_all.py", "--plan", strip_path, "--paper-model", os.path.join(W, "pm.json"),
            "--case", case, "--template", template, "--work", FW, "--out", FO,
            "--figure-dir", figdir, "--json", os.path.join(W, "fallback_pipeline.json"))
        fchk = jload(os.path.join(FO, "check.json")) or {}
        fres = jload(os.path.join(FO, "result.json")) or {}
        fbuild = jload(os.path.join(FW, "build.json")) or {}
        fpc = jload(os.path.join(FW, "plan_check.json")) or {}
        per_fb = fchk.get("per_slide") or []
        no_notes_fb = [s.get("slide") for s in per_fb if not s.get("has_notes")]
        srcs = {x.get("slide"): x.get("notes_source")
                for x in (fbuild.get("per_slide") or [])}
        fallback_slides = [n for n in dropped if srcs.get(n) == "fallback_locator_page"]
        from pptx import Presentation as _FbPrs
        fb_prs = _FbPrs(os.path.join(FO, "presentation.pptx")) if os.path.exists(
            os.path.join(FO, "presentation.pptx")) else None
        actual_notes = {i: (sl.notes_slide.notes_text_frame.text or "")
                        for i, sl in enumerate(fb_prs.slides, 1)} if fb_prs else {}
        fb_anchor_ok = True
        for sl in strip_plan.get("slides") or []:
            n = sl.get("n")
            if n not in fallback_slides:
                continue
            nt = actual_notes.get(n, "")
            exp = []
            for b in sl.get("bullets") or []:
                for e in (b.get("evidence") or []):
                    lab = e.get("label")
                    pg = C.locator_page(pm, lab, e.get("quote"))
                    if lab and pg not in (None, ""):
                        exp.append(f"{lab}（p.{pg}）")
            if sl.get("role") == "title":
                exp += [f"{s.get('id')}（p.{s.get('page')}）"
                        for s in (pm or {}).get("sections") or []
                        if s.get("id") and s.get("page") not in (None, "")]
            if not nt or not any(x in nt for x in exp):
                fb_anchor_ok = False
        expect("fallback_notes_fill_every_page_with_locator_page",
               rc_fb == 0 and bool(per_fb) and not no_notes_fb
               and len(fallback_slides) == len(dropped) and fb_anchor_ok
               and all((x.get("notes_chars") or 0) > 0
                       for x in (fbuild.get("per_slide") or [])),
               f"rc={rc_fb} dropped={dropped} fallback={fallback_slides} "
               f"no_notes={no_notes_fb} anchors_ok={fb_anchor_ok}")
        plan_np = next((c for c in (fpc.get("checks") or [])
                        if c.get("check") == "notes_present"), {})
        deck_np = next((c for c in (fchk.get("checks") or [])
                        if c.get("check") == "notes_present"), {})
        nr = fres.get("notes_review") or {}
        cmap_fb = {x.get("slide"): x.get("notes_chars")
                   for x in fres.get("content_map") or []}
        expect("fallback_notes_keep_status_ok_and_overlap_low",
               fres.get("status") == "ok" and plan_np.get("severity") == "soft"
               and not fpc.get("hard_failures") and deck_np.get("status") == "pass"
               and (fchk.get("metrics") or {}).get("max_notes_overlap", 1) <= 0.45
               and nr.get("slides", 0) > 0 and nr.get("slides_with_notes") == nr.get("slides")
               and set(nr.get("fallback_slides") or []) == set(fallback_slides)
               and all((cmap_fb.get(n) or 0) > 0 for n in fallback_slides),
               f"status={fres.get('status')} plan_notes={plan_np.get('severity')}/"
               f"{plan_np.get('status')} deck_notes={deck_np.get('status')} "
               f"maxov={(fchk.get('metrics') or {}).get('max_notes_overlap')} "
               f"notes_review={nr} content_map_notes={[(n, cmap_fb.get(n)) for n in fallback_slides]}")

        print("== 3. template preserved")
        tpl_before = C.sha256_file(template)
        rc, out, err = run("check_deck.py", deck, "--plan", plan_path,
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--template", template, "--json", os.path.join(W, "chk_tpl.json"))
        ct = jload(os.path.join(W, "chk_tpl.json"))
        tpl_checks = {c["check"]: c["status"] for c in (ct or {}).get("checks", [])}
        expect("template_theme_preserved", tpl_checks.get("template_theme_preserved") == "pass",
               tpl_checks)
        expect("template_layouts_preserved",
               tpl_checks.get("template_layouts_preserved") == "pass", tpl_checks)
        expect("template_file_untouched", C.sha256_file(template) == tpl_before, "sha256 stable")

        print("== 4. negative injections must fail AND name the offender")
        p1 = inject_phantom_citation(plan, os.path.join(W, "neg_citation.json"))
        rc, out, err = run("evidence_check.py", p1, "--paper-model", os.path.join(W, "pm.json"),
                           "--out", os.path.join(W, "neg1_map.json"),
                           "--json", os.path.join(W, "neg1.json"))
        n1 = jload(os.path.join(W, "neg1.json"))
        viol = (n1 or {}).get("checks", [{}])[0].get("violations", [])
        named = any(v.get("citation") == "图9" and v.get("slide") == 4 for v in viol)
        expect("phantom_figure_citation_fails", rc != 0 and named,
               f"rc={rc} violations={viol}")

        p2 = inject_untraceable_number(plan, os.path.join(W, "neg_number.json"))
        rc, out, err = run("evidence_check.py", p2, "--paper-model", os.path.join(W, "pm.json"),
                           "--out", os.path.join(W, "neg2_map.json"),
                           "--json", os.path.join(W, "neg2.json"))
        n2 = jload(os.path.join(W, "neg2.json"))
        nv = [c for c in (n2 or {}).get("checks", []) if c["check"] == "number_provenance"]
        named = bool(nv) and nv[0]["status"] == "fail" and any(
            v.get("value") == "31.7" and v.get("slide") == 6 for v in nv[0].get("violations", []))
        expect("untraceable_number_fails", rc != 0 and named,
               f"rc={rc} {(nv or [{}])[0].get('violations')}")

        p3 = inject_rewritten_unit(plan, os.path.join(W, "neg_unit.json"))
        rc, out, err = run("evidence_check.py", p3, "--paper-model", os.path.join(W, "pm.json"),
                           "--out", os.path.join(W, "neg3_map.json"),
                           "--json", os.path.join(W, "neg3.json"))
        n3 = jload(os.path.join(W, "neg3.json"))
        uv = [c for c in (n3 or {}).get("checks", []) if c["check"] == "unit_integrity"]
        named = bool(uv) and uv[0]["status"] == "fail" and any(
            v.get("unit_on_slide") == "A" for v in uv[0].get("violations", []))
        expect("rewritten_unit_fails", rc != 0 and named,
               f"rc={rc} {(uv or [{}])[0].get('violations')}")

        # unit rewritten inside a table cell: the unit belongs to the COLUMN, so a
        # whole-header substring test used to pass by accident ("A" ⊂ "mA/cm2")
        p3b = copy.deepcopy(plan)
        p3b["slides"][5]["bullets"][0]["text"] = "开路电压由 1.09 升至 1.16 A"
        p3b["slides"][5]["bullets"][0]["evidence"] = [{
            "kind": "table", "label": "表1",
            "quote": "过长的钝化时间导致效率回落，归因于钝化层过厚引入串联电阻"}]
        p3b = jdump(p3b, os.path.join(W, "neg_unit_table.json"))
        rc, out, err = run("evidence_check.py", p3b, "--paper-model", os.path.join(W, "pm.json"),
                           "--out", os.path.join(W, "neg3b_map.json"),
                           "--json", os.path.join(W, "neg3b.json"))
        n3b = jload(os.path.join(W, "neg3b.json"))
        uv2 = [c for c in (n3b or {}).get("checks", []) if c["check"] == "unit_integrity"]
        named2 = bool(uv2) and uv2[0]["status"] == "fail" and any(
            v.get("unit_on_slide") == "A" and v.get("unit_in_table") == "V"
            for v in uv2[0].get("violations", []))
        expect("rewritten_unit_against_table_column_fails", rc != 0 and named2,
               f"rc={rc} {(uv2 or [{}])[0].get('violations')}")

        p4 = inject_schematic_as_data(plan, os.path.join(W, "neg_schem.json"))
        rc, out, err = run("evidence_check.py", p4, "--paper-model", os.path.join(W, "pm.json"),
                           "--out", os.path.join(W, "neg4_map.json"),
                           "--json", os.path.join(W, "neg4.json"))
        n4 = jload(os.path.join(W, "neg4.json"))
        sv = [c for c in (n4 or {}).get("checks", []) if c["check"] == "schematic_not_shown_as_data"]
        named = bool(sv) and sv[0]["status"] == "fail" and any(
            v.get("figure") == "图1" and v.get("slide") == 3 for v in sv[0].get("violations", []))
        expect("schematic_as_data_fails", rc != 0 and named,
               f"rc={rc} {(sv or [{}])[0].get('violations')}")

        p5 = inject_overflow(plan, os.path.join(W, "neg_overflow.json"))
        neg_deck = os.path.join(W, "neg_overflow.pptx")
        # last two args are the same defaults run_all uses, so this build is the one
        # the gate is supposed to catch (an earlier version passed --max-body and
        # measured a deck nobody would ship)
        run("build_deck.py", p5, "--out", neg_deck, "--paper-model", os.path.join(W, "pm.json"),
            "--max-body", "24.0", "--json", os.path.join(W, "neg5_build.json"))
        rc, out, err = run("check_deck.py", neg_deck, "--plan", p5,
                           "--json", os.path.join(W, "neg5.json"))
        n5 = jload(os.path.join(W, "neg5.json"))
        of = [c for c in (n5 or {}).get("checks", []) if c["check"] == "text_fits_its_box"]
        ov = (n5 or {}).get("metrics", {})
        expect("overflow_detected_not_hidden",
               rc != 0 and bool(of) and of[0]["status"] == "fail"
               and ov.get("overflowing_boxes", 0) >= 1
               and ov.get("max_overflow_in", 0) > 0,
               f"rc={rc} metrics={ov}")
        # the overflowing box must have been given the 14pt floor, i.e. the build
        # reported the overflow instead of shrinking the text into illegibility
        ov_fonts = [o.get("font_pt") for o in (of[0].get("violations", []) if of else [])]
        expect("overflow_not_papered_over_by_autofit",
               ov_fonts and all(f is not None and f >= 14.0 for f in ov_fonts),
               f"overflowing box fonts={ov_fonts} min_run="
               f"{(n5 or {}).get('metrics', {}).get('min_run_font_pt')}")

        p6 = inject_notes_echo(plan, os.path.join(W, "neg_notes.json"))
        rc, out, err = run("validate_plan.py", p6, "--paper-model", os.path.join(W, "pm.json"),
                           "--json", os.path.join(W, "neg6.json"))
        n6 = jload(os.path.join(W, "neg6.json"))
        nv6 = [c for c in (n6 or {}).get("checks", []) if c["check"] == "notes_do_not_repeat_slide_text"]
        expect("notes_echo_fails",
               rc != 0 and bool(nv6) and nv6[0]["status"] == "fail",
               f"rc={rc} {[(o['slide'], o['overlap']) for o in (n6 or {}).get('notes_overlap', [])]}")

        print("== 5. honest degradation")
        rc, out, err = run("run_all.py", "--plan", plan_path, "--paper",
                           os.path.join(W, "does_not_exist.pdf"), "--out", os.path.join(W, "o2"),
                           "--work", os.path.join(W, "w2"), "--json", os.path.join(W, "p2.json"))
        p2r = jload(os.path.join(W, "p2.json"))
        expect("missing_paper_degrades", rc != 0 and (p2r or {}).get("status") == "failed",
               f"rc={rc} status={(p2r or {}).get('status')}")

        bad_tpl = os.path.join(W, "broken.pptx")
        with open(bad_tpl, "w", encoding="utf-8") as f:
            f.write("this is not a pptx")
        rc, out, err = run("build_deck.py", plan_path, "--out", os.path.join(W, "d_badtpl.pptx"),
                           "--template", bad_tpl, "--paper-model", os.path.join(W, "pm.json"),
                           "--json", os.path.join(W, "bad_tpl.json"))
        bt = jload(os.path.join(W, "bad_tpl.json"))
        expect("broken_template_degrades_honestly",
               (bt or {}).get("template_used") is False
               and any(e["item"] == "template_open" for e in (bt or {}).get("exceptions", [])),
               (bt or {}).get("exceptions"))

        rc, out, err = run("build_deck.py", plan_path, "--out", os.path.join(W, "d_nofont.pptx"),
                           "--paper-model", os.path.join(W, "pm.json"), "--font",
                           os.path.join(W, "no_such_font.ttf"),
                           "--json", os.path.join(W, "nofont.json"))
        nf = jload(os.path.join(W, "nofont.json"))
        expect("missing_font_declared",
               (nf or {}).get("fonts", {}).get("found") == "missing"
               and (nf or {}).get("fonts", {}).get("metric_source") == "estimate_no_font",
               (nf or {}).get("fonts"))
        rc, out, err = run("check_deck.py", os.path.join(W, "d_nofont.pptx"), "--plan", plan_path,
                           "--font", os.path.join(W, "no_such_font.ttf"),
                           "--json", os.path.join(W, "nofont_check.json"))
        nfc = jload(os.path.join(W, "nofont_check.json"))
        fits = [c for c in (nfc or {}).get("checks", []) if c["check"] == "text_fits_its_box"]
        # ---- F7：闸门见红也要出片（原则一：宁可产出有瑕疵也别交白卷）
        neg_plan = os.path.join(W, "neg_citation.json")
        if os.path.exists(neg_plan):
            rc, out, err = run("run_all.py", "--plan", neg_plan, "--paper", paper_pdf,
                               "--case", case, "--template", template,
                               "--work", os.path.join(W, "w_gate"), "--out",
                               os.path.join(W, "o_gate"), "--skip-render",
                               "--json", os.path.join(W, "p_gate.json"))
            deck_g = os.path.join(W, "o_gate", "presentation.pptx")
            res_g = jload(os.path.join(W, "o_gate", "result.json"))
            expect("gate_failure_still_delivers",
                   rc == 0 and os.path.exists(deck_g) and os.path.getsize(deck_g) > 10000
                   and (res_g or {}).get("status") == "partial",
                   f"rc={rc} deck={os.path.exists(deck_g)} "
                   f"status={(res_g or {}).get('status')}")
            named = json.dumps((res_g or {}).get("exceptions", []), ensure_ascii=False)
            expect("gate_failure_names_offender_in_result",
                   "citation" in named, named[:300])

        # ---- F6：56 加权字符的要点不该再被计划闸门判死（软警告，不删内容）
        long_plan = copy.deepcopy(plan)
        long_plan["slides"][1]["bullets"][0]["text"] = (
            "钝化处理未引入新的衍射峰，说明钝化层为非晶态且未改变钙钛矿体相结构，"
            "同时界面缺陷密度降低，载流子寿命显著延长，器件稳定性同步提升")
        lp = os.path.join(W, "plan_long_bullet.json")
        jdump(long_plan, lp)
        rc, out, err = run("validate_plan.py", lp, "--paper-model",
                           os.path.join(W, "pm.json"),
                           "--json", os.path.join(W, "plan_long_check.json"))
        lc = jload(os.path.join(W, "plan_long_check.json"))
        bl = [c for c in (lc or {}).get("checks", [])
              if c["check"] == "bullet_is_a_phrase"]
        expect("long_bullet_is_a_warning_not_a_veto",
               rc == 0 and bl and bl[0].get("status") == "fail"
               and bl[0].get("severity") == "soft",
               f"rc={rc} {bl[:1]}")

        expect("missing_font_downgrades_overflow_to_unverified",
               bool(fits) and fits[0].get("metric_source") == "estimate_no_font",
               (fits or [{}])[0].get("metric_source"))

        # 图找不到了：册子照样出（页面上标「图未提供」），但 result.json 必须降级 ——
        # 一份 9 页 0 张图的册子不许报 status=ok
        built = jload(os.path.join(WORK, "build.json")) or {}
        noimg = copy.deepcopy(built)
        for it in noimg.get("image_lookup") or []:
            it["image"] = None
            it["shown"] = False
            if it.get("kind") in ("figure", "table"):
                it["how"] = "not_found"
        noimg_path = os.path.join(W, "build_noimg.json")
        jdump(noimg, noimg_path)
        rc, out, err = run("make_result.py", "--case-id", "SAMPLE-CASE", "--case", case,
                          "--plan", plan_path, "--paper-model", os.path.join(W, "pm.json"),
                          "--evidence-map", os.path.join(O, "evidence_map.json"),
                          "--evidence-report", os.path.join(O, "evidence_report.json"),
                          "--plan-check", os.path.join(WORK, "plan_check_plan.json"),
                          "--deck", deck, "--check", os.path.join(O, "check.json"),
                          "--render", os.path.join(O, "render.json"),
                          "--build", noimg_path, "--rerun", os.path.join(O, "rerun.json"),
                          "--out", os.path.join(W, "result_noimg.json"))
        nr = jload(os.path.join(W, "result_noimg.json"))
        figexc = [e for e in (nr or {}).get("exceptions", [])
                  if e.get("item") == "deck:figure_embedded"]
        expect("missing_figures_downgrade_to_partial",
               (nr or {}).get("status") == "partial" and bool(figexc)
               and "图1" in json.dumps(figexc, ensure_ascii=False),
               f"status={(nr or {}).get('status')} exceptions={figexc}")

        # 表太高：只排放得下的行，并如实降级（不硬塞到看不清）
        pm_wide = copy.deepcopy(jload(os.path.join(W, "pm.json")))
        if pm_wide.get("tables"):
            base_rows = pm_wide["tables"][0]["rows"]
            pm_wide["tables"][0]["rows"] = base_rows + [
                {"row": i, "cells": list(base_rows[1]["cells"])} for i in range(2, 34)]
            pmw = os.path.join(W, "pm_wide.json")
            jdump(pm_wide, pmw)
            deck_w = os.path.join(W, "d_wide.pptx")
            rc, out, err = run("build_deck.py", plan_path, "--out", deck_w,
                               "--paper-model", pmw,
                               "--json", os.path.join(W, "build_wide.json"))
            bw = jload(os.path.join(W, "build_wide.json"))
            wide = [s for s in (bw or {}).get("per_slide") or []
                    if s.get("table_degraded")]
            expect("wide_table_degrades_honestly",
                   rc == 0 and bool(wide)
                   and wide[0]["table_rows_shown"] < wide[0]["table_rows_total"],
                   [(s.get("slide"), s.get("table_rows_shown"),
                     s.get("table_rows_total")) for s in wide] or "no degradation flagged")
            rc, out, err = run("make_result.py", "--case-id", "SAMPLE-CASE", "--case", case,
                               "--plan", plan_path, "--paper-model", pmw,
                               "--evidence-map", os.path.join(O, "evidence_map.json"),
                               "--evidence-report", os.path.join(O, "evidence_report.json"),
                               "--plan-check", os.path.join(WORK, "plan_check.json"),
                               "--deck", deck_w, "--check", os.path.join(O, "check.json"),
                               "--render", os.path.join(O, "render.json"),
                               "--build", os.path.join(W, "build_wide.json"),
                               "--rerun", os.path.join(O, "rerun.json"),
                               "--out", os.path.join(W, "result_wide.json"))
            rw = jload(os.path.join(W, "result_wide.json")) or {}
            texc = [e for e in rw.get("exceptions", [])
                    if e.get("item") == "deck:table_truncated"]
            tsoft = [c for c in rw.get("compliance_checks", [])
                     if c.get("check") == "deck:table_truncated"]
            expect("truncated_table_soft_finding_keeps_status_ok",
                   rw.get("status") == "ok" and bool(texc)
                   and bool(tsoft) and tsoft[0].get("severity") == "soft",
                   f"status={rw.get('status')} exceptions={texc} checks={tsoft}")

        # ---- 软失败不降档：计划里的 soft finding 只进 exceptions/compliance
        rc, out, err = run("make_result.py", "--case-id", "SAMPLE-CASE", "--case", case,
                           "--plan", lp, "--paper-model", os.path.join(W, "pm.json"),
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--evidence-report", os.path.join(O, "evidence_report.json"),
                           "--plan-check", os.path.join(W, "plan_long_check.json"),
                           "--deck", deck, "--check", os.path.join(O, "check.json"),
                           "--render", os.path.join(O, "render.json"),
                           "--build", os.path.join(WORK, "build.json"),
                           "--rerun", os.path.join(O, "rerun.json"),
                           "--out", os.path.join(W, "result_soft_only.json"))
        rso = jload(os.path.join(W, "result_soft_only.json")) or {}
        expect("soft_only_plan_failure_keeps_status_ok",
               rso.get("status") == "ok"
               and any(e.get("item") == "plan:bullet_is_a_phrase"
                       for e in rso.get("exceptions", []))
               and any(c.get("check") == "plan:bullet_is_a_phrase"
                       and c.get("status") == "fail" and c.get("severity") == "soft"
                       for c in rso.get("compliance_checks", [])),
               f"status={rso.get('status')} "
               f"fails={[(c.get('check'), c.get('severity')) for c in rso.get('compliance_checks', []) if c.get('status') == 'fail']}")

        # ---- 硬失败仍降档：缺 PDF / 降级渲染都必须 partial
        rc, out, err = run("make_result.py", "--case-id", "SAMPLE-CASE", "--case", case,
                           "--plan", plan_path, "--paper-model", os.path.join(W, "pm.json"),
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--evidence-report", os.path.join(O, "evidence_report.json"),
                           "--plan-check", os.path.join(WORK, "plan_check.json"),
                           "--deck", deck, "--check", os.path.join(O, "check.json"),
                           "--build", os.path.join(WORK, "build.json"),
                           "--rerun", os.path.join(O, "rerun.json"),
                           "--out", os.path.join(W, "result_nopdf.json"))
        rnp = jload(os.path.join(W, "result_nopdf.json")) or {}
        expect("missing_pdf_downgrades_to_partial",
               rnp.get("status") == "partial"
               and any(c.get("check") == "render:pdf_exported"
                       and c.get("status") == "fail" and c.get("severity") == "hard"
                       for c in rnp.get("compliance_checks", [])),
               f"status={rnp.get('status')}")
        rdeg = copy.deepcopy(jload(os.path.join(O, "render.json")) or {})
        rdeg["render_status"] = "degraded_model_render"
        rdeg_path = os.path.join(W, "render_degraded.json")
        jdump(rdeg, rdeg_path)
        rc, out, err = run("make_result.py", "--case-id", "SAMPLE-CASE", "--case", case,
                           "--plan", plan_path, "--paper-model", os.path.join(W, "pm.json"),
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--evidence-report", os.path.join(O, "evidence_report.json"),
                           "--plan-check", os.path.join(WORK, "plan_check.json"),
                           "--deck", deck, "--check", os.path.join(O, "check.json"),
                           "--render", rdeg_path,
                           "--build", os.path.join(WORK, "build.json"),
                           "--rerun", os.path.join(O, "rerun.json"),
                           "--out", os.path.join(W, "result_degraded.json"))
        rdg = jload(os.path.join(W, "result_degraded.json")) or {}
        expect("degraded_native_export_downgrades_to_partial",
               rdg.get("status") == "partial"
               and any(c.get("check") == "render:native_export"
                       and c.get("status") == "fail" and c.get("severity") == "hard"
                       for c in rdg.get("compliance_checks", [])),
               f"status={rdg.get('status')}")

        # ---- 5b workorder_run + build override application
        print("== 5b. workorder_run + build application")
        wo = {"items": [
            {"id": "W01", "text": "第 2 页标题改为 界面缺陷是开路电压损失的主因"},
            {"id": "W02", "text": "封面页副标题统一为：组会汇报"},
            {"id": "W03", "text": "整册页脚统一为：论文汇报"},
            {"id": "W04", "text": "把正文字号压到 8pt 硬塞"},
        ]}
        wo_path = jdump(wo, os.path.join(W, "workorder.json"))
        wo_rep = os.path.join(W, "workorder_report.json")
        rc, out, err = run("workorder_run.py", "--workorder", wo_path,
                           "--out", wo_rep, "--slide-count", "9")
        wr = jload(wo_rep) or {}
        wstates = {i["id"]: i["state"] for i in wr.get("items", [])}
        expect("workorder_classifies_actions_and_refusals",
               rc == 0 and wstates.get("W01") == "executable"
               and wstates.get("W02") == "executable"
               and wstates.get("W03") == "executable"
               and wstates.get("W04") == "refused_by_policy", wstates)
        wo_deck = os.path.join(W, "deck_wo.pptx")
        rc, out, err = run("build_deck.py", plan_path, "--out", wo_deck,
                           "--paper-model", os.path.join(W, "pm.json"),
                           "--template", template, "--figure-dir", figdir,
                           "--workorder-report", wo_rep,
                           "--json", os.path.join(W, "build_wo.json"))
        bwo = jload(os.path.join(W, "build_wo.json")) or {}
        wr2 = jload(wo_rep) or {}
        wstates2 = {i["id"]: i["state"] for i in wr2.get("items", [])}
        from pptx import Presentation as _PrsWo
        wo_prs = _PrsWo(wo_deck) if os.path.exists(wo_deck) else None
        wo_title2 = (wo_prs.slides[1].shapes.title.text_frame.text
                     if wo_prs and wo_prs.slides[1].shapes.title else "")
        expect("workorder_overrides_applied_to_deck",
               rc == 0 and wstates2.get("W01") == "done"
               and wstates2.get("W02") == "done" and wstates2.get("W03") == "done"
               and len((bwo.get("workorder") or {}).get("applied") or []) == 3
               and wo_title2 == "界面缺陷是开路电压损失的主因",
               f"states={wstates2} title={wo_title2!r}")
        rc, out, err = run("make_result.py", "--case-id", "SAMPLE-CASE", "--case", case,
                           "--plan", plan_path, "--paper-model", os.path.join(W, "pm.json"),
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--evidence-report", os.path.join(O, "evidence_report.json"),
                           "--plan-check", os.path.join(WORK, "plan_check.json"),
                           "--deck", wo_deck, "--check", os.path.join(O, "check.json"),
                           "--render", os.path.join(O, "render.json"),
                           "--build", os.path.join(W, "build_wo.json"),
                           "--rerun", os.path.join(O, "rerun.json"),
                           "--workorder-report", wo_rep,
                           "--out", os.path.join(W, "result_wo.json"))
        rwo = jload(os.path.join(W, "result_wo.json")) or {}
        expect("workorder_refused_item_named_and_partial",
               rwo.get("status") == "partial"
               and any(e.get("item") == "workorder:W04"
                       for e in rwo.get("exceptions", []))
               and (rwo.get("workorder") or {}).get("summary", {}).get("done") == 3
               and any(c.get("check") == "workorder:items_resolved"
                       and c.get("status") == "fail"
                       for c in rwo.get("compliance_checks", [])),
               f"status={rwo.get('status')} "
               f"exc={[e.get('item') for e in rwo.get('exceptions', [])]}")

        # run_all end-to-end: case-level starting deck + workorder discovery.
        # Executable workorder items go through an effective plan copy, so the
        # user's plan file stays byte-identical.
        case_int = jdump({
            "case_id": "SAMPLE-CASE", "slide_count": 9,
            "template": "template.pptx", "starting_deck": "starting-deck.pptx",
            "workorder": "workorder.json",
            "output_contract": ["editable_source", "export_artifact", "content_map",
                                "evidence_map", "compliance_checks", "exceptions", "rerun"],
        }, os.path.join(W, "case_integration.json"))
        rc, out, err = run("run_all.py", "--plan", plan_path, "--paper", paper_pdf,
                           "--case", case_int, "--figure-dir", figdir,
                           "--work", os.path.join(W, "work_int"),
                           "--out", os.path.join(W, "out_int"), "--skip-render",
                           "--json", os.path.join(W, "pipeline_int.json"))
        pint = jload(os.path.join(W, "pipeline_int.json")) or {}
        rint = jload(os.path.join(W, "out_int", "result.json")) or {}
        bint = jload(os.path.join(W, "work_int", "build.json")) or {}
        from pptx import Presentation as _PrsInt
        dint_path = os.path.join(W, "out_int", "presentation.pptx")
        dint = _PrsInt(dint_path) if os.path.exists(dint_path) else None
        int_title2 = (dint.slides[1].shapes.title.text_frame.text
                      if dint and dint.slides[1].shapes.title else "")
        expect("run_all_starting_deck_and_workorder_integration",
               rc == 0 and bint.get("starting_deck_used") is True
               and (pint.get("template") or {}).get("source") == "case.template"
               and (pint.get("starting_deck") or {}).get("source") == "case.starting_deck"
               and dint is not None and len(dint.slides) == 9
               and int_title2 == "界面缺陷是开路电压损失的主因"
               and (pint.get("workorder") or {}).get("applied") == 3,
               f"rc={rc} sd={bint.get('starting_deck_used')} title={int_title2!r} "
               f"wo={pint.get('workorder')}")
        plan_after = jload(plan_path) or {}
        expect("run_all_workorder_uses_effective_plan_copy",
               os.path.exists(os.path.join(W, "work_int", "deck_plan.effective.json"))
               and (plan_after.get("slides") or [{}])[1].get("claim")
               == plan["slides"][1]["claim"]
               and (rint.get("workorder") or {}).get("summary", {}).get("done") == 3
               and any(e.get("item") == "workorder:W04"
                       for e in rint.get("exceptions", [])),
               f"effective={os.path.exists(os.path.join(W, 'work_int', 'deck_plan.effective.json'))} "
               f"plan_unchanged={(plan_after.get('slides') or [{}])[1].get('claim') == plan['slides'][1]['claim']} "
               f"wo={(rint.get('workorder') or {}).get('summary')}")

        print("== 5c. coverage gate (requirement -> slide -> evidence)")
        cov_plan = copy.deepcopy(plan)
        cov_plan["requirements"] = [
            {"id": "R_EFF", "text": "报告最优钝化条件下的效率提升，并用表 1 作证据",
             "keywords": ["效率", "钝化"], "evidence": ["表1"]},
            {"id": "R_MISSING", "text": "器件在双 85（85 摄氏度、85% 相对湿度）下通过 2000 小时老化测试",
             "keywords": ["双 85", "2000 小时", "相对湿度"]},
        ]
        cov_plan_path = jdump(cov_plan, os.path.join(W, "plan_coverage_neg.json"))
        cov_out = os.path.join(W, "coverage_neg.json")
        rc, out, err = run("coverage_gate.py", "--plan", cov_plan_path,
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--out", cov_out)
        cr = jload(cov_out) or {}
        by_id = {r.get("id"): r for r in cr.get("requirements") or []}
        eff = by_id.get("R_EFF") or {}
        miss = by_id.get("R_MISSING") or {}
        expect("coverage_gate_real_requirement_passes",
               eff.get("status") == "pass" and eff.get("slide") == 6
               and any(e.get("label") == "表1" for e in eff.get("evidence") or []),
               f"R_EFF={eff.get('status')} slide={eff.get('slide')} "
               f"evidence={[e.get('label') for e in eff.get('evidence') or []]} "
               f"reason={eff.get('reason')}")
        expect("coverage_gate_missing_requirement_is_hard_gap",
               rc == 1 and cr.get("status") == "fail"
               and "R_MISSING" in (cr.get("hard_gaps") or [])
               and miss.get("status") == "fail" and miss.get("severity") == "hard",
               f"rc={rc} status={cr.get('status')} hard_gaps={cr.get('hard_gaps')} "
               f"R_MISSING={miss.get('status')}/{miss.get('severity')}")
        soft_plan = copy.deepcopy(plan)
        soft_plan["requirements"] = [
            {"id": "R_SOFT", "text": "补充成本与寿命外推的讨论",
             "keywords": ["成本", "外推"], "severity": "soft"},
        ]
        soft_plan_path = jdump(soft_plan, os.path.join(W, "plan_coverage_soft.json"))
        soft_cov = os.path.join(W, "coverage_soft.json")
        rc, out, err = run("coverage_gate.py", "--plan", soft_plan_path,
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--out", soft_cov)
        cs = jload(soft_cov) or {}
        expect("coverage_gate_soft_gap_warns_without_failing",
               rc == 0 and cs.get("status") == "warn"
               and "R_SOFT" in (cs.get("soft_gaps") or [])
               and not cs.get("hard_gaps"),
               f"rc={rc} status={cs.get('status')} soft={cs.get('soft_gaps')} "
               f"hard={cs.get('hard_gaps')}")
        cov_int = jload(os.path.join(W, "out_int", "coverage_report.json")) or {}
        by_wo = {r.get("id"): r for r in cov_int.get("requirements") or []
                 if r.get("source") == "workorder"}
        expect("coverage_gate_tracks_workorder_items",
               by_wo.get("W01", {}).get("status") == "pass"
               and by_wo.get("W01", {}).get("slide") == 2
               and by_wo.get("W03", {}).get("status") == "pass"
               and by_wo.get("W04", {}).get("status") == "fail"
               and "W04" in (cov_int.get("hard_gaps") or []),
               f"W01={by_wo.get('W01', {}).get('status')}@"
               f"{by_wo.get('W01', {}).get('slide')} "
               f"W03={by_wo.get('W03', {}).get('status')} "
               f"W04={by_wo.get('W04', {}).get('status')} "
               f"hard={cov_int.get('hard_gaps')}")

        # ---- P7: 缺 evidence_map / 工单报告不可读 → unknown/soft，绝不当作 pass
        cov_nv_out = os.path.join(W, "coverage_nv.json")
        rc, out, err = run("coverage_gate.py", "--plan", cov_plan_path,
                           "--out", cov_nv_out)
        cn = jload(cov_nv_out) or {}
        nv_reqs = cn.get("requirements") or []
        expect("coverage_gate_missing_map_unknown_soft",
               rc == 0 and cn.get("status") == "warn"
               and cn.get("hard_gaps") == [] and cn.get("soft_gaps") == []
               and cn.get("verification") == "not_verified"
               and cn.get("verification_note") == "覆盖未核（soft）"
               and cn.get("coverage_verified") is False
               and bool(nv_reqs)
               and (cn.get("summary") or {}).get("not_verified", 0) == len(nv_reqs)
               and all(r.get("status") in ("unknown", "not_verified")
                       and r.get("status") != "pass"
                       and r.get("severity") == "soft"
                       and r.get("verification") == "not_verified"
                       for r in nv_reqs),
               f"rc={rc} status={cn.get('status')} ver={cn.get('verification')} "
               f"not_verified={cn.get('summary', {}).get('not_verified')}/{len(nv_reqs)} "
               f"sample={[(r.get('id'), r.get('status'), r.get('severity')) for r in nv_reqs[:4]]}")

        cov_wo_bad = os.path.join(W, "coverage_wo_bad.json")
        rc, out, err = run("coverage_gate.py", "--plan", plan_path,
                           "--evidence-map", os.path.join(O, "evidence_map.json"),
                           "--workorder", os.path.join(W, "does-not-exist-workorder.json"),
                           "--out", cov_wo_bad)
        cw = jload(cov_wo_bad) or {}
        wo_in = [r for r in cw.get("requirements") or []
                 if r.get("source") == "inputs"
                 and "workorder" in str(r.get("id") or "")]
        expect("coverage_gate_unreadable_workorder_unknown_soft",
               rc == 0 and cw.get("status") == "warn"
               and cw.get("hard_gaps") == []
               and cw.get("verification") == "not_verified"
               and cw.get("verification_note") == "覆盖未核（soft）"
               and len(wo_in) == 1
               and wo_in[0].get("status") == "unknown"
               and wo_in[0].get("severity") == "soft"
               and wo_in[0].get("verification") == "not_verified",
               f"rc={rc} status={cw.get('status')} ver={cw.get('verification')} "
               f"wo_input={wo_in} hard={cw.get('hard_gaps')}")

        def run_mr_with_cov(cov_path, out_name):
            rc2, o2, e2 = run("make_result.py", "--case-id", "SAMPLE-CASE",
                              "--case", case, "--plan", plan_path,
                              "--paper-model", os.path.join(W, "pm.json"),
                              "--evidence-map", os.path.join(O, "evidence_map.json"),
                              "--evidence-report", os.path.join(O, "evidence_report.json"),
                              "--plan-check", os.path.join(WORK, "plan_check.json"),
                              "--deck", deck, "--check", os.path.join(O, "check.json"),
                              "--render", os.path.join(O, "render.json"),
                              "--build", os.path.join(WORK, "build.json"),
                              "--rerun", os.path.join(O, "rerun.json"),
                              "--coverage-report", cov_path,
                              "--out", os.path.join(W, out_name))
            return rc2, o2, e2, jload(os.path.join(W, out_name)) or {}

        rc, out, err, rcu = run_mr_with_cov(cov_nv_out, "result_cov_unverified.json")
        cov_root_u = rcu.get("coverage_report") or {}
        expect("result_root_writes_coverage_unverified_soft",
               rc == 0 and rcu.get("status") == "ok"
               and cov_root_u.get("verification") == "not_verified"
               and cov_root_u.get("verified") is False
               and cov_root_u.get("note") == "覆盖未核（soft）"
               and any("覆盖未核" in str(u) for u in rcu.get("uncertainty") or [])
               and any(e.get("item") == "coverage_gate_unverified"
                       for e in rcu.get("exceptions") or [])
               and any(c.get("check") == "coverage:requirements_verified"
                       and c.get("status") == "unknown"
                       and c.get("severity") == "soft"
                       for c in rcu.get("compliance_checks") or []),
               f"rc={rc} status={rcu.get('status')} cov={cov_root_u} "
               f"uncertainty={rcu.get('uncertainty')}")

        rc, out, err, rch = run_mr_with_cov(cov_out, "result_cov_hard.json")
        cov_root_h = rch.get("coverage_report") or {}
        expect("result_coverage_hard_gap_downgrades",
               rch.get("status") == "partial"
               and cov_root_h.get("status") == "fail"
               and cov_root_h.get("verification") == "verified"
               and any(c.get("check") == "coverage:requirements_landed"
                       and c.get("status") == "fail"
                       and c.get("severity") == "hard"
                       for c in rch.get("compliance_checks") or []),
               f"status={rch.get('status')} cov={cov_root_h}")

        print("== 6. rerun record reproduces the same layout")
        rerun = jload(os.path.join(O, "rerun.json"))
        expect("rerun_record_has_hashes",
               bool((rerun or {}).get("inputs")) and bool((rerun or {}).get("outputs"))
               and bool((rerun or {}).get("layout_fingerprint")),
               {"inputs": len((rerun or {}).get("inputs", [])),
                "fp": (rerun or {}).get("layout_fingerprint", "")[:12]})
        # two decks built from the same inputs must agree on the LAYOUT even though
        # their bytes differ (OOXML carries timestamps) -- and a deck whose notes
        # were altered must NOT be accepted as the same layout
        deck2 = os.path.join(W, "rebuild.pptx")
        run("build_deck.py", plan_path, "--out", deck2, "--paper-model", os.path.join(W, "pm.json"),
            "--template", template, "--json", os.path.join(W, "rebuild.json"))
        rc, out, err = run("record_rerun.py", "--mode", "verify", "--record",
                           os.path.join(O, "rerun.json"), "--deck", deck2)
        v = None
        try:
            v = json.loads(out[out.index("{"):])
        except Exception:
            pass
        # deck2 was built with the DEFAULT body size while the record was built with
        # 24pt: the gate must call that a different layout, or "复跑出同一版式" is
        # just words (notes_review would also disagree with the layout it describes)
        expect("layout_fingerprint_detects_different_build_parameters",
               rc != 0 and (v or {}).get("match") is False,
               f"rc={rc} {(v or {}).get('status')}")

        # same inputs AND same parameters -> same layout, byte differences ignored
        params = jload(os.path.join(O, "build_parameters.json"))
        deck3 = os.path.join(W, "rebuild_same_params.pptx")
        run("build_deck.py", plan_path, "--out", deck3,
            "--paper-model", os.path.join(W, "pm.json"),
            "--max-body", str((params or {}).get("max_body_pt", 24.0)),
            "--template", template,
            "--json", os.path.join(W, "rebuild3.json"))
        expect("rebuild_bytes_differ_but_layout_matches",
               C.sha256_file(deck3) != C.sha256_file(deck), "pptx bytes differ (timestamps)")
        rr_same = os.path.join(W, "rerun_same.json")
        run("record_rerun.py", "--mode", "record", "--out", rr_same, "--deck", deck3,
            "--case-id", "SAMPLE-CASE")
        rc, out, err = run("record_rerun.py", "--mode", "verify", "--record", rr_same,
                           "--deck", deck3)
        v2b = None
        try:
            v2b = json.loads(out[out.index("{"):])
        except Exception:
            pass
        expect("layout_fingerprint_ignores_bytes",
               rc == 0 and (v2b or {}).get("match") is True, f"rc={rc} {v2b}")
        expect("layout_fingerprint_reproducible",
               rc == 0 and (v2b or {}).get("match") is True,
               "same inputs + same parameters reproduce the recorded layout, "
               "although the pptx bytes differ")

        import shutil as _sh
        tampered = os.path.join(W, "tampered.pptx")
        _sh.copyfile(deck, tampered)
        from pptx import Presentation as _Pr
        _tp = _Pr(tampered)
        _tp.slides[1].notes_slide.notes_text_frame.text = "改过的备注"
        _tp.save(tampered)
        rc, out, err = run("record_rerun.py", "--mode", "verify", "--record",
                           os.path.join(O, "rerun.json"), "--deck", tampered)
        v3 = None
        try:
            v3 = json.loads(out[out.index("{"):])
        except Exception:
            pass
        expect("layout_fingerprint_catches_edited_notes",
               rc != 0 and (v3 or {}).get("match") is False, f"rc={rc} {v3}")

        print("== 7. package hygiene")
        files, total, biggest, pycache, binary = [], 0, 0, [], []
        for root, dirs, fs in os.walk(SKILL):
            if "__pycache__" in root:
                pycache.append(root)
                continue
            for f in fs:
                p = os.path.join(root, f)
                if p.startswith(work):
                    continue
                rel = os.path.relpath(p, SKILL)
                files.append(rel)
                sz = os.path.getsize(p)
                total += sz
                biggest = max(biggest, sz)
                ext = os.path.splitext(f)[1].lower()
                if ext in (".pptx", ".pdf", ".png", ".jpg", ".docx", ".xlsx"):
                    binary.append(rel)
        expect("package_file_count", len(files) <= 50, len(files))
        expect("package_single_file_bytes", biggest <= 500 * 1024, biggest)
        expect("package_total_bytes", total <= 2 * 1024 * 1024, total)
        expect("package_text_only", not binary, binary)
        expect("package_no_pycache", not pycache, pycache)
        gh_path = os.path.join(SKILL, "GITHUB_URL.txt")
        gh_lines = []
        if os.path.exists(gh_path):
            with open(gh_path, "r", encoding="utf-8") as f:
                gh_lines = [ln for ln in f.read().splitlines() if ln.strip()]
        expect("github_url_single_deep_link",
               len(gh_lines) == 1 and gh_lines[0].startswith("https://github.com/")
               and "/p2/p2ppt" in gh_lines[0],
               gh_lines)
        print(f"  (package: {len(files)} files, {total/1024:.1f} KB, biggest {biggest/1024:.1f} KB)")

    finally:
        if args.keep:
            print("work dir kept:", work)
        else:
            shutil.rmtree(work, ignore_errors=True)

    failed = [r for r in RESULTS if r["status"] == "fail"]
    print("\n%d/%d checks passed" % (len(RESULTS) - len(failed), len(RESULTS)))
    if failed:
        for f in failed:
            print("  FAILED:", f["check"], "::", f["detail"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
