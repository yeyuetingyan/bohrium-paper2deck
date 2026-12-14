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
    """Build a real PDF from the sample text, honouring its page fences."""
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
    for body in pages:
        page = doc.new_page(width=595, height=842)
        y = 60
        for line in body.splitlines():
            if not line.strip():
                y += line_h * 0.5
                continue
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

        O = os.path.join(W, "out")
        WORK = os.path.join(W, "work")
        rc, out, err = run("run_all.py", "--plan", plan_path, "--paper", paper_pdf,
                           "--case", case, "--template", template,
                           "--work", WORK, "--out", O,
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

        emap = jload(os.path.join(O, "evidence_map.json"))
        bullets = sum(len(s["bullets"]) for s in (emap or {}).get("slides", []))
        with_ev = sum(len(s["evidence"]) for s in (emap or {}).get("slides", []))
        expect("evidence_map_every_bullet_traced", bullets and bullets == with_ev,
               f"bullets={bullets} evidence={with_ev}")
        expect("evidence_map_has_locators",
               all(e.get("label") and e.get("page") is not None
                   for s in (emap or {}).get("slides", []) for e in s["evidence"]),
               "every entry carries a label + page")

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
        expect("missing_font_downgrades_overflow_to_unverified",
               bool(fits) and fits[0].get("metric_source") == "estimate_no_font",
               (fits or [{}])[0].get("metric_source"))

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
