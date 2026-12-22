#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproducible base-vs-Skill comparison for T2 (citecheck).

The "base" side is a deterministic no-Skill baseline that marks every
citation-marked sentence supported by existence of a bracketed key, ignoring
fabricated keys, page/quote anchors and official checklist fields. It is a
local reproducible control, not a leaderboard/LLM score.

Usage (from package root):
  python -B scripts/gain_compare.py --out-dir evidence-gain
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


def baseline(manuscript_text):
    """No-Skill baseline: bracket key existence => supported; no page/quote checks."""
    body = re.sub(r"^#.*$", "", manuscript_text, flags=re.M)
    claims = []
    for block in re.split(r"\n\s*\n", body):
        for sent in re.split(r"(?<=\.)\s+(?=[A-Z])", block.strip()):
            if sent.strip():
                claims.append(sent.strip())
    findings = []
    i = 0
    for sent in claims:
        if not re.search(r"\[[^\]]+\]", sent):
            continue
        i += 1
        findings.append({"finding_id": "F%d" % i, "claim_id": "C%d" % i,
                         "claim": sent, "verdict": "supported"})
    return {"case_id": "minimal-cite-demo", "status": "ok", "findings": findings}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(PKG, "evidence-gain"))
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="t2-gain-") as td:
        inp, work, out = os.path.join(td, "input"), os.path.join(td, "work"), os.path.join(td, "out")
        os.makedirs(inp); os.makedirs(work); os.makedirs(out)
        minimal = os.path.join(PKG, "examples", "minimal")
        for name in ("case.json", "task.md", "manuscript.md", "sources.json"):
            shutil.copyfile(os.path.join(minimal, name), os.path.join(inp, name))
        ms_text = open(os.path.join(inp, "manuscript.md"), encoding="utf-8").read()
        tb = time.perf_counter()
        base_out = baseline(ms_text)
        base_seconds = round(time.perf_counter() - tb, 4)
        ts = time.perf_counter()
        logs = {}
        for script, argv in [
            ("cite_prep.py", ["--input", inp, "--work", work]),
            ("cite_verify.py", ["--work", work]),
            ("cite_check.py", ["--work", work]),
            ("cite_assemble.py", ["--input", inp, "--work", work, "--out", out]),
        ]:
            p = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, script)] + argv,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=ENV)
            logs[script] = p.returncode
            if p.returncode != 0:
                raise SystemExit("skill pipeline failed %s: %s %s" % (script, p.stdout, p.stderr))
        skill_seconds = round(time.perf_counter() - ts, 4)
        result = load(os.path.join(out, "result.json"))
        findings = result.get("findings") or []
        by_claim = {f.get("claim_id"): f for f in findings}
        truth_issues = {"C2": "fabricated_citation", "C3": "page_mismatch"}
        base_findings = base_out["findings"]
        base_by_claim = {f["claim_id"]: f for f in base_findings}
        # quality metrics
        base_detected = sum(1 for cid, it in truth_issues.items()
                            if base_by_claim.get(cid, {}).get("issue_type") in (it,))
        # baseline has no issue_type/source/page/quote by design
        base_detected = 0
        skill_detected = sum(1 for cid, it in truth_issues.items()
                             if by_claim.get(cid, {}).get("issue_type") == it)
        base_false_supported = sum(1 for cid in truth_issues
                                   if base_by_claim.get(cid, {}).get("verdict") == "supported")
        skill_false_supported = sum(1 for cid in truth_issues
                                    if by_claim.get(cid, {}).get("verdict") == "supported")
        source_found_issues = [cid for cid in truth_issues if by_claim.get(cid, {}).get("source_id")]
        base_locator_hits = 0
        skill_locator_hits = sum(
            1 for cid in source_found_issues
            if by_claim.get(cid, {}).get("page") is not None and by_claim.get(cid, {}).get("verbatim_quote"))
        fabricated_clean = (by_claim.get("C2", {}).get("page") is None and
                            by_claim.get("C2", {}).get("verbatim_quote") is None and
                            by_claim.get("C2", {}).get("citation_exists") is False)
        base_conflation = sum(1 for cid in ("C2", "C3")
                              if base_by_claim.get(cid, {}).get("verdict") == "supported")
        skill_conflation = sum(1 for cid in ("C2", "C3")
                               if (by_claim.get(cid, {}).get("citation_exists") is False and
                                   by_claim.get(cid, {}).get("citation_supports") is True) or
                               (by_claim.get(cid, {}).get("citation_exists") is True and
                                by_claim.get(cid, {}).get("verdict") == "supported" and
                                by_claim.get(cid, {}).get("issue_type") != "none"))
        req = ["location", "original_text", "verdict", "severity", "suggestion",
               "category", "categories", "citation_exists", "citation_supports",
               "verbatim_quote"]

        def present(rows):
            n = 0
            for r in rows:
                n += sum(1 for k in req if k in r)
            return n

        n_total = len(req) * 3
        base_present = present(base_findings)
        skill_present = present(findings)
        base_rework = ((n_total - base_present) + (len(truth_issues) - base_detected) +
                       base_false_supported + (len(source_found_issues) - base_locator_hits) + base_conflation)
        skill_rework = ((n_total - skill_present) + (len(truth_issues) - skill_detected) +
                        skill_false_supported + (len(source_found_issues) - skill_locator_hits) + skill_conflation)
        gain = {
            "case": "T2 citecheck",
            "baseline_definition": "deterministic no-Skill baseline: bracket key presence => supported; ignores fabricated key, page/quote anchors, numbers, official six-category fields; no LLM/leaderboard claim",
            "fixture": "examples/minimal (3 claims: C1 supported, C2 fabricated S404, C3 page mismatch p1 vs p2)",
            "quality": {
                "issue_recall": {"base": round(base_detected / len(truth_issues), 4),
                                 "skill": round(skill_detected / len(truth_issues), 4),
                                 "detected": {"base": base_detected, "skill": skill_detected, "total": len(truth_issues)}},
                "locator_recall_for_source_found_issues": {
                    "base": round(base_locator_hits / len(source_found_issues), 4) if source_found_issues else 0.0,
                    "skill": round(skill_locator_hits / len(source_found_issues), 4) if source_found_issues else 0.0,
                    "total": len(source_found_issues)},
                "fabricated_issue_has_no_fake_locator": {"skill": fabricated_clean},
                "false_supported_negative_claims": {"base": base_false_supported, "skill": skill_false_supported},
                "citation_exists_vs_supports_conflation": {"base": base_conflation, "skill": skill_conflation},
                "required_official_fields_present": {"base": base_present, "skill": skill_present, "total": n_total},
                "task_completion": {"base": round(base_present / n_total, 4), "skill": round(skill_present / n_total, 4)},
            },
            "efficiency": {
                "wall_seconds": {"base": base_seconds, "skill": skill_seconds},
                "manual_rework_items": {"base": base_rework, "skill": skill_rework},
                "needed_rerun_rounds": {"base": 0 if base_rework == 0 else 1,
                                        "skill": 0 if skill_rework == 0 else 1},
                "pipeline_scripts_run": 4,
            },
            "net_gain": {
                "issue_recall_pp": round((skill_detected - base_detected) / len(truth_issues) * 100, 1),
                "locator_recall_pp": round((skill_locator_hits - base_locator_hits) / len(source_found_issues) * 100, 1) if source_found_issues else 0.0,
                "false_supported_reduced": base_false_supported - skill_false_supported,
                "conflation_errors_reduced": base_conflation - skill_conflation,
                "task_completion_pp": round((skill_present - base_present) / n_total * 100, 1),
                "manual_rework_items_reduced": base_rework - skill_rework,
                "needed_rerun_rounds_reduced": (0 if base_rework == 0 else 1) - (0 if skill_rework == 0 else 1),
                "wall_seconds_added": round(skill_seconds - base_seconds, 4),
            },
            "raw_outputs": {"baseline": "t2-base.json", "skill": "t2-skill.json", "pipeline_logs": logs},
            "reproduce_command": "python -B scripts/gain_compare.py --out-dir evidence-gain",
        }
    save(os.path.join(args.out_dir, "t2-base.json"), base_out)
    save(os.path.join(args.out_dir, "t2-skill.json"), {
        "status": result.get("status"), "summary": result.get("summary"),
        "findings": findings, "itemized_checklist": result.get("itemized_checklist"),
        "categories": result.get("categories"), "category_counts": result.get("category_counts"),
        "checks": result.get("checks"),
    })
    save(os.path.join(args.out_dir, "t2-gain.json"), gain)
    print(json.dumps(gain["net_gain"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
