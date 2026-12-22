#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproducible base-vs-Skill comparison for T3 (paperwrite).

The "base" side is a deterministic no-Skill baseline that renders the plan as
plain text and marks every claim supported, without number/evidence checks,
fact table or material index. It is a local reproducible control, not a
leaderboard/LLM score.

Usage (from package root):
  python -B scripts/gain_compare.py --out-dir evidence-gain
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(PKG, "scripts")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


def load(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def baseline(plan):
    """No-Skill baseline: plain text paragraphs, blanket supported, no audits."""
    lines = ["# " + str(plan.get("title") or "Untitled"), ""]
    claims = []
    for sec in plan.get("sections") or []:
        lines += ["## " + str(sec.get("heading") or "Section"), ""]
        for para in sec.get("paragraphs") or []:
            text = para.get("text") if isinstance(para, dict) else str(para)
            lines += [text or "", ""]
            for c in (para.get("claims") or []) if isinstance(para, dict) else []:
                if isinstance(c, dict):
                    claims.append({"claim_id": c.get("claim_id"), "status": "supported",
                                   "severity": "none"})
    lines += ["**Figure 1.**", "**Table 1.**", ""]
    return {
        "case_id": "minimal-paper-demo", "status": "ok",
        "manuscript_markdown": "\n".join(lines).rstrip() + "\n",
        "claims": claims, "unsupported_claims": [], "not_verified": [],
        "fact_consistency": [], "material_index": {},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(PKG, "evidence-gain"))
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="t3-gain-") as td:
        inp, work, out = os.path.join(td, "input"), os.path.join(td, "work"), os.path.join(td, "out")
        os.makedirs(inp); os.makedirs(work); os.makedirs(out)
        minimal = os.path.join(PKG, "examples", "minimal")
        for name in ("case.json", "task.md", "materials.json"):
            shutil.copyfile(os.path.join(minimal, name), os.path.join(inp, name))
        plan = load(os.path.join(minimal, "plan.json"))
        shutil.copyfile(os.path.join(minimal, "plan.json"), os.path.join(inp, "plan.json"))
        shutil.copyfile(os.path.join(minimal, "plan.json"), os.path.join(work, "plan.json"))
        tb = time.perf_counter()
        base_out = baseline(plan)
        base_seconds = round(time.perf_counter() - tb, 4)
        ts = time.perf_counter()
        logs = {}
        for script, argv in [
            ("pw_prep.py", ["--input", inp, "--work", work]),
            ("pw_draft.py", ["--work", work]),
            ("pw_check.py", ["--work", work]),
            ("pw_assemble.py", ["--input", inp, "--work", work, "--out", out]),
        ]:
            p = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, script)] + argv,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=ENV)
            logs[script] = p.returncode
            if p.returncode != 0:
                raise SystemExit("skill pipeline failed %s: %s %s" % (script, p.stdout, p.stderr))
        skill_seconds = round(time.perf_counter() - ts, 4)
        result = load(os.path.join(out, "result.json"))
        rows = {r.get("claim_id"): r for r in result.get("claims") or []}
        red_truth = ["C2"]
        nv_truth = ["C3", "C4"]
        base_rows = {r.get("claim_id"): r for r in base_out.get("claims") or []}
        base_red = sum(1 for cid in red_truth
                       if base_rows.get(cid, {}).get("status") == "unsupported")
        skill_red = sum(1 for cid in red_truth
                        if rows.get(cid, {}).get("status") == "unsupported" and
                        rows.get(cid, {}).get("severity") == "red")
        base_nv = sum(1 for cid in nv_truth
                      if base_rows.get(cid, {}).get("status") == "not_verified")
        skill_nv = sum(1 for cid in nv_truth
                       if rows.get(cid, {}).get("status") == "not_verified" and
                       any(x.get("reason") == "missing_page" for x in rows.get(cid, {}).get("reasons") or []))
        base_false_green = sum(1 for cid in red_truth + nv_truth
                               if base_rows.get(cid, {}).get("status") == "supported")
        skill_false_green = sum(1 for cid in red_truth + nv_truth
                                if rows.get(cid, {}).get("status") == "supported")
        facts = result.get("fact_consistency") or []
        mi_rows = (result.get("material_index") or {}).get("materials") or []
        facts_ok = (bool(facts) and all(all(k in f for k in
                                           ("claim_id", "fact_type", "value", "unit", "status", "source_locator"))
                                        for f in facts))
        fact_doi = any(f.get("fact_type") == "doi" and f.get("source_locator") for f in facts)
        fact_n = any(f.get("fact_type") == "sample_size" and f.get("token") == "n = 40" and
                     f.get("source_locator") for f in facts)
        mi_ok = bool(mi_rows) and all(all(k in m for k in ("supports", "redundancy", "conflict", "missing"))
                                      for m in mi_rows)
        md = result.get("manuscript_markdown") or ""
        formatting_ok = ("### Limitations" in md and "**Figure 1.**" in md and "**Table 1.**" in md)
        citation_ok = result.get("citation_format") == "inline bracket key + page [S1, p. 2]"
        req_caps = [facts_ok, fact_doi, fact_n, mi_ok, formatting_ok, citation_ok]
        base_caps = [False] * len(req_caps)  # baseline output has none of these audits
        skill_caps = req_caps
        base_rework = (len(req_caps) - sum(base_caps) + (len(red_truth) - base_red) +
                       (len(nv_truth) - base_nv) + base_false_green)
        skill_rework = (len(req_caps) - sum(skill_caps) + (len(red_truth) - skill_red) +
                        (len(nv_truth) - skill_nv) + skill_false_green)
        gain = {
            "case": "T3 paperwrite",
            "baseline_definition": "deterministic no-Skill baseline: renders plain text and marks every claim supported; no evidence/number audit, fact table, material index or caption/heading preservation; no LLM/leaderboard claim",
            "fixture": "examples/minimal (C1 supported, C2 unsupported numeric 90%, C3/C4 missing page; Figure 1/Table 1 and citation format in plan)",
            "quality": {
                "red_unsupported_recall": {"base": base_red, "skill": skill_red, "total": len(red_truth)},
                "not_verified_missing_page_recall": {"base": base_nv, "skill": skill_nv, "total": len(nv_truth)},
                "false_green_claims": {"base": base_false_green, "skill": skill_false_green},
                "official_capability_completion": {"base": sum(base_caps), "skill": sum(skill_caps), "total": len(req_caps)},
                "fact_consistency_rows": {"base": len(base_out.get("fact_consistency") or []),
                                          "skill": len(facts)},
                "material_index_rows": {"base": len((base_out.get("material_index") or {}).get("materials") or []),
                                        "skill": len(mi_rows)},
            },
            "efficiency": {
                "wall_seconds": {"base": base_seconds, "skill": skill_seconds},
                "manual_rework_items": {"base": base_rework, "skill": skill_rework},
                "needed_rerun_rounds": {"base": 0 if base_rework == 0 else 1,
                                        "skill": 0 if skill_rework == 0 else 1},
                "pipeline_scripts_run": 4,
            },
            "net_gain": {
                "red_unsupported_recall_pp": round((skill_red - base_red) / len(red_truth) * 100, 1),
                "not_verified_recall_pp": round((skill_nv - base_nv) / len(nv_truth) * 100, 1),
                "false_green_reduced": base_false_green - skill_false_green,
                "official_capability_completion_pp": round((sum(skill_caps) - sum(base_caps)) / len(req_caps) * 100, 1),
                "fact_rows_added": len(facts) - len(base_out.get("fact_consistency") or []),
                "material_index_rows_added": len(mi_rows) - len((base_out.get("material_index") or {}).get("materials") or []),
                "manual_rework_items_reduced": base_rework - skill_rework,
                "needed_rerun_rounds_reduced": (0 if base_rework == 0 else 1) - (0 if skill_rework == 0 else 1),
                "wall_seconds_added": round(skill_seconds - base_seconds, 4),
            },
            "raw_outputs": {"baseline": "t3-base.json", "skill": "t3-skill.json", "pipeline_logs": logs},
            "reproduce_command": "python -B scripts/gain_compare.py --out-dir evidence-gain",
        }
    save(os.path.join(args.out_dir, "t3-base.json"), base_out)
    save(os.path.join(args.out_dir, "t3-skill.json"), {
        "status": result.get("status"), "summary": result.get("summary"),
        "manuscript_markdown": result.get("manuscript_markdown"),
        "claims": result.get("claims"), "fact_consistency": result.get("fact_consistency"),
        "material_index": result.get("material_index"), "citation_format": result.get("citation_format"),
        "figures": result.get("figures"), "tables": result.get("tables"),
    })
    save(os.path.join(args.out_dir, "t3-gain.json"), gain)
    print(json.dumps(gain["net_gain"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
