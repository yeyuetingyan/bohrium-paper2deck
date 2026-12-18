#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""e2e.py — 端到端演示：从一份**合成论文 PDF** 走到 `result.json`，每一步都留实测数字。

与 `selftest.py` 的分工：
  * `selftest.py` 关心"判据有没有用"（成对的正向/负向断言）；
  * `e2e.py`      关心"整条流水线跑一遍是什么样"（命令 + 实测数值 + 产物体积）。

两段链路：
  段 A（从 PDF 出发）：fixtures 造 PDF → extract_paper.py → plan_assist.py（骨架）
  段 B（成稿与核验）：把骨架补成成稿（本例直接把页面指向 PDF 里裁出来的真图）
                     → validate_plan → validate_narrative → audit_numbers →
                       build_deck（就地编辑）→ check_deck / verify_evidence /
                       check_inheritance / render_preview / check_render → make_result

★ 段 B 的 `--paper` 用的是**从 PDF 抽出来的** `paper_auto.json`，
  不是 fixture 里的 paper.json —— 这样"数字能否回原文找到"才是对着真 PDF 核的。

用法
----
  python tests/e2e.py --out D:/tmp/deck2-demo          # 全部落盘，便于逐文件核对
  python tests/e2e.py --out D:/tmp/deck2-demo --json r.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, HERE)
import fixtures  # noqa: E402

PY = sys.executable


def run(script, args, cwd, allow=(0,)):
    cmd = [PY, script] + [str(a) for a in args]
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                       env=env, cwd=cwd)
    rep = {}
    for i, a in enumerate(args):
        if a in ("--json",) and i + 1 < len(args):
            fp = os.path.join(cwd, str(args[i + 1]))
            if os.path.exists(fp):
                try:
                    rep = json.load(open(fp, encoding="utf-8"))
                except Exception:
                    pass
    if not rep:
        for line in reversed((p.stdout or "").strip().splitlines()):
            if line.strip().startswith("{"):
                try:
                    rep = json.loads(line[line.find("{"):])
                    break
                except Exception:
                    continue
    return {"rc": p.returncode, "report": rep,
            "out": (p.stdout or "").strip(), "err": (p.stderr or "").strip()[-600:]}


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False, description="end-to-end demo of the pipeline")
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", dest="json_out", default=None)
    args = ap.parse_args(argv)

    W = os.path.abspath(args.out)
    work = os.path.join(W, "work")
    out = os.path.join(W, "output")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    stages = []

    def stage(name, script, a, allow=(0,)):
        r = run(script, a, work, allow=allow)
        stages.append({"stage": name, "rc": r["rc"], "report": r["report"],
                       "stdout": r["out"][-400:]})
        return r

    # ---------------- 段 A：从 PDF 出发
    paths = fixtures.build_with_pdf(work)
    stage("A1.fixtures", os.path.join(HERE, "fixtures.py"),
          ["--out", ".", "--paper-pdf"])
    stage("A2.extract_paper", os.path.join(SCRIPTS, "extract_paper.py"),
          ["paper.pdf", "--out", "paper_auto.json", "--figdir", "fig_auto"])
    stage("A3.plan_assist", os.path.join(SCRIPTS, "plan_assist.py"),
          ["paper_auto.json", "--case", "case.json",
           "--out", "plan_draft.json"])

    # ---------------- 段 B：成稿与核验
    with open(os.path.join(work, "paper_auto.json"), encoding="utf-8") as f:
        paper_auto = json.load(f)
    figs = paper_auto.get("figures") or []
    plan = json.load(open(paths["plan"], encoding="utf-8"))
    if figs:
        # 页面上引用的图必须是**从 PDF 裁出来的那一张**，否则"图表引用"就是空口
        img = figs[0].get("image")
        for sl in plan["slides"]:
            if sl.get("type") == "figure":
                sl["figure"]["path"] = img
                sl["figure"]["label"] = figs[0].get("label")
    plan_path = os.path.join(work, "slot_plan_final.json")
    with open(plan_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)

    stage("B1.template_autopsy", os.path.join(SCRIPTS, "template_autopsy.py"),
          ["template.pptx", "--out", "template_map.json"])
    stage("B2.workorder_run", os.path.join(SCRIPTS, "workorder_run.py"),
          ["--case", "case.json", "--out", "workorder_report.json"])
    stage("B3.validate_plan", os.path.join(SCRIPTS, "validate_plan.py"),
          ["slot_plan_final.json", "--template-map", "template_map.json",
           "--case", "case.json", "--json", "plan_check.json"])
    stage("B4.validate_narrative", os.path.join(SCRIPTS, "validate_narrative.py"),
          ["slot_plan_final.json", "--json", "narrative.json"])
    stage("B5.audit_numbers", os.path.join(SCRIPTS, "audit_numbers.py"),
          ["slot_plan_final.json", "--paper", "paper_auto.json", "--json", "numbers.json"])
    stage("B6.build_deck", os.path.join(SCRIPTS, "build_deck.py"),
          ["slot_plan_final.json", "--out", "../output/presentation.pptx",
           "--starting-deck", "starting-deck.pptx", "--template-map", "template_map.json",
           "--workorder-report", "workorder_report.json",
           "--map-out", "../output/content_map.json"])
    stage("B7.check_deck", os.path.join(SCRIPTS, "check_deck.py"),
          ["../output/presentation.pptx", "--plan", "slot_plan_final.json",
           "--template-map", "template_map.json", "--json", "../output/check.json"])
    stage("B8.audit_numbers_deck", os.path.join(SCRIPTS, "audit_numbers.py"),
          ["slot_plan_final.json", "--paper", "paper_auto.json",
           "--deck", "../output/presentation.pptx", "--json", "../output/numbers_deck.json"])
    stage("B9.verify_evidence", os.path.join(SCRIPTS, "verify_evidence.py"),
          ["slot_plan_final.json", "--paper", "paper_auto.json",
           "--json", "../output/evidence_check.json"])
    stage("B10.check_inheritance", os.path.join(SCRIPTS, "check_inheritance.py"),
          ["../output/presentation.pptx", "--template", "template.pptx",
           "--json", "../output/inherit.json"])
    stage("B11.render_preview", os.path.join(SCRIPTS, "render_preview.py"),
          ["../output/presentation.pptx", "--out", "../output/preview",
           "--json", "../output/render.json"], allow=(0, 3))
    stage("B12.check_render", os.path.join(SCRIPTS, "check_render.py"),
          ["../output/presentation.pptx", "--render", "../output/render.json",
           "--json", "../output/render_check.json"], allow=(0, 3))
    stage("B13.make_result", os.path.join(SCRIPTS, "make_result.py"),
          ["--case-id", "e2e-synthetic", "--case", "case.json",
           "--deck", "../output/presentation.pptx",
           "--plan", "slot_plan_final.json", "--check", "../output/check.json",
           "--numbers", "../output/numbers_deck.json", "--narrative", "narrative.json",
           "--evidence-check", "../output/evidence_check.json",
           "--inherit", "../output/inherit.json", "--render", "../output/render.json",
           "--render-check", "../output/render_check.json",
           # ★ 工单报告必须传：未执行/被拒的条目要进 result.json 的 exceptions，
           #   否则 result 读起来像"工单全做了"（评测台点名的那处盲区）。
           "--workorder-report", "workorder_report.json",
           "--content-map", "../output/content_map.json",
           "--template", "template.pptx", "--out", "../output/result.json"])
    stage("B14.scan_placeholders", os.path.join(SCRIPTS, "scan_placeholders.py"),
          ["--deck", "../output/presentation.pptx", "--plan", "slot_plan_final.json",
           "--result", "../output/result.json",
           "--json", "../output/placeholder_scan.json"])

    R = {s["stage"]: s["report"] for s in stages}
    result_json = {}
    rp = os.path.join(out, "result.json")
    if os.path.exists(rp):
        try:
            result_json = json.load(open(rp, encoding="utf-8"))
        except Exception:
            result_json = {}
    by_state = {}
    for e in ((R.get("B8.audit_numbers_deck") or R.get("B5.audit_numbers") or {})
              .get("by_number") or []):
        by_state[e.get("state")] = by_state.get(e.get("state"), 0) + 1

    def size(p):
        return os.path.getsize(p) if os.path.exists(p) else None

    summary = {
        "A_pdf_to_skeleton": {
            "sections": (R.get("A2.extract_paper") or {}).get("sections"),
            "figures": (R.get("A2.extract_paper") or {}).get("figures"),
            "pages": (R.get("A2.extract_paper") or {}).get("pages"),
            "draft_slides": (R.get("A3.plan_assist") or {}).get("slides"),
            "draft_figures_used": (R.get("A3.plan_assist") or {}).get("figures_used"),
            "draft_quotes_verified": (R.get("A3.plan_assist") or {}).get("quotes_verified"),
        },
        "B_deck_and_checks": {
            "plan_check": (R.get("B3.validate_plan") or {}).get("status"),
            "narrative": (R.get("B4.validate_narrative") or {}).get("status"),
            "numbers": (R.get("B5.audit_numbers") or {}).get("status"),
            "numbers_total": (R.get("B5.audit_numbers") or {}).get("numbers_total"),
            "numbers_verified": (R.get("B5.audit_numbers") or {}).get("numbers_verified"),
            "numbers_by_state": by_state,
            "deck_pages": (R.get("B6.build_deck") or {}).get("output_pages"),
            "pages_match_plan": (R.get("B6.build_deck") or {}).get("pages_match_plan"),
            "workorder_applied": (R.get("B6.build_deck") or {}).get("workorder_applied"),
            "check_deck": (R.get("B7.check_deck") or {}).get("status"),
            "check_deck_errors": len((R.get("B7.check_deck") or {}).get("errors") or []),
            "evidence": (R.get("B9.verify_evidence") or {}).get("status"),
            "evidence_checked": (R.get("B9.verify_evidence") or {}).get("evidence_checked"),
            "evidence_verified": (R.get("B9.verify_evidence") or {}).get("evidence_verified"),
            "lineage_state": ((R.get("B10.check_inheritance") or {})
                              .get("template_inheritance") or {}).get("lineage_state"),
            "render_status": (R.get("B11.render_preview") or {}).get("status"),
            "render_pages": (R.get("B12.check_render") or {}).get("pages"),
            "render_canvas_ratio": (R.get("B12.check_render") or {}).get("canvas_ratio"),
            "render_fonts": sorted({f for p in ((R.get("B12.check_render") or {})
                                                .get("per_page") or [])
                                    for f in p.get("fonts") or []}),
            "unembedded_fonts": len((R.get("B12.check_render") or {}).get("unembedded_fonts") or []),
            "out_of_page_text": len((R.get("B12.check_render") or {}).get("out_of_page_text") or []),
            "clipped_images": len((R.get("B12.check_render") or {}).get("clipped_images") or []),
            "result_status": result_json.get("status"),
            "result_compliance_checks": len(result_json.get("compliance_checks") or []),
            "result_hard_failed": [c.get("check") for c in
                                   (result_json.get("compliance_checks") or [])
                                   if c.get("severity") == "hard" and c.get("status") != "pass"],
            "result_exceptions": len(result_json.get("exceptions") or []),
            "placeholder_scan": (R.get("B14.scan_placeholders") or {}).get("status"),
            "placeholder_hits": (R.get("B14.scan_placeholders") or {}).get("hit_count"),
            "placeholder_texts_scanned": ((R.get("B14.scan_placeholders") or {})
                                          .get("scanned") or {}).get("texts"),
        },
        "artifacts": {
            "pptx_bytes": size(os.path.join(out, "presentation.pptx")),
            "pdf_bytes": size(os.path.join(out, "preview", "presentation.pdf")),
            "result_bytes": size(os.path.join(out, "result.json")),
            "placeholder_scan_bytes": size(os.path.join(out, "placeholder_scan.json")),
        },
        "stages": [{"stage": s["stage"], "rc": s["rc"]} for s in stages],
    }

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=1))

    bad = [s["stage"] for s in stages if s["rc"] not in (0,)]
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
