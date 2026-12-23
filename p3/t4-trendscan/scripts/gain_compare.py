#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproducible base-vs-Skill comparison for T4 trendscan.

Base is a deterministic no-Skill control that lists top records without
evidence locators, three-state labels, four products, gap exclusions or checks.
It is not an LLM/leaderboard score.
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
PY = sys.executable
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


def load(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def baseline(records):
    """No-Skill control: top-record list only, no locator/state/product audit."""
    recs = records.get("records") or []
    return {"case_id": "minimal-trend-demo", "status": "ok",
            "summary": "Top retrieved records sorted by year/title; no evidence matrix or three-state labels.",
            "top_items": [{"title": r.get("title"), "year": r.get("year")} for r in recs]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(PKG, "evidence-gain"))
    args = ap.parse_args()
    minimal = os.path.join(PKG, "examples", "minimal")
    with tempfile.TemporaryDirectory(prefix="ts-gain-") as td:
        inp, work, out = os.path.join(td, "input"), os.path.join(td, "work"), os.path.join(td, "out")
        shutil.copytree(minimal, inp)
        os.makedirs(work); os.makedirs(out)
        records = load(os.path.join(minimal, "records.json"))
        t0 = time.perf_counter()
        base = baseline(records)
        base_seconds = round(time.perf_counter() - t0, 4)
        t1 = time.perf_counter()
        logs = {}
        for script, argv in [
            ("ts_prep.py", ["--input", inp, "--work", work]),
            ("ts_compute.py", ["--work", work]),
            ("ts_check.py", ["--work", work]),
            ("ts_assemble.py", ["--work", work, "--out", out]),
        ]:
            p = subprocess.run([PY, "-B", os.path.join(SCRIPTS, script)] + argv,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=ENV)
            logs[script] = p.returncode
            if p.returncode != 0:
                raise SystemExit("skill pipeline failed %s: %s %s" % (script, p.stdout, p.stderr))
        skill_seconds = round(time.perf_counter() - t1, 4)
        res = load(os.path.join(out, "result.json"))
        products = res.get("products") or {}
        matrix = res.get("evidence_matrix") or []
        cap_names = ["trends", "topic_evolution", "representative_works", "gaps", "evidence_matrix", "uncertainty"]
        base_caps = [k in base and bool(base.get(k)) for k in cap_names]
        skill_caps = [
            bool(products.get("trends")), bool(products.get("topic_evolution")),
            bool(products.get("representative_works")), bool(products.get("gaps")),
            bool(matrix), bool(res.get("uncertainty"))]
        targets = ["T1", "T2", "E1", "RP1", "G1"]
        by_id = {}
        for row in matrix:
            by_id.setdefault(row.get("claim_id"), []).append(row)
        def row_ok(cid):
            rows = by_id.get(cid, [])
            return bool(rows) and all(r.get("quote_verified") for r in rows)
        base_ev = sum(1 for cid in targets if cid in (base.get("top_items") or []))
        skill_ev = sum(1 for cid in targets if row_ok(cid))
        # state labels are attached to products in skill; base has no states at all
        state_fields = []
        for key in ("trends", "topic_evolution", "representative_works", "gaps"):
            for it in products.get(key) or []:
                state_fields.append(it.get("state") in ("directly_supported", "reasonable_inference", "cannot_determine"))
        base_states = 0
        skill_states = sum(1 for x in state_fields if x)
        state_total = len(state_fields) or len(targets)
        gap_ex_ok = any(r.get("product") == "gap_exclusion" and r.get("claim_id") == "G1" and r.get("quote_verified")
                        for r in matrix)
        base_gap_ex, skill_gap_ex = 0, (1 if gap_ex_ok else 0)
        base_rework = ((len(cap_names) - sum(base_caps)) + (len(targets) - base_ev) +
                       (state_total - base_states) + (1 - base_gap_ex))
        skill_rework = ((len(cap_names) - sum(skill_caps)) + (len(targets) - skill_ev) +
                        (state_total - skill_states) + (1 - skill_gap_ex))
        gain = {
            "case": "T4 trendscan",
            "baseline_definition": "deterministic no-Skill control: top_items list only; no products/evidence locators/three-state labels/gap exclusion/checks; not an LLM or leaderboard score",
            "fixture": "examples/minimal (4 records 2020-2023 + 1 excluded; trends T1/T2, evolution E1/E2, representative RP1-RP3, gap G1)",
            "quality": {
                "official_capability_completion": {"base": sum(base_caps), "skill": sum(skill_caps), "total": len(cap_names)},
                "evidence_locator_targets": {"base": base_ev, "skill": skill_ev, "total": len(targets)},
                "three_state_labels": {"base": base_states, "skill": skill_states, "total": state_total},
                "gap_exclusion_evidence": {"base": base_gap_ex, "skill": skill_gap_ex, "total": 1},
                "checks_passed": {"base": 0, "skill": sum(1 for c in res.get("checks", []) if c.get("status") == "pass"),
                                  "total": len(res.get("checks", []))},
            },
            "efficiency": {
                "wall_seconds": {"base": base_seconds, "skill": skill_seconds},
                "manual_rework_items": {"base": base_rework, "skill": skill_rework},
                "needed_rerun_rounds": {"base": 0 if base_rework == 0 else 1,
                                        "skill": 0 if skill_rework == 0 else 1},
                "pipeline_scripts_run": 4,
            },
            "net_gain": {
                "official_capability_completion_pp": round((sum(skill_caps) - sum(base_caps)) / len(cap_names) * 100, 1),
                "evidence_locator_recall_pp": round((skill_ev - base_ev) / len(targets) * 100, 1),
                "three_state_label_completion_pp": round((skill_states - base_states) / state_total * 100, 1),
                "gap_exclusion_evidence_pp": round((skill_gap_ex - base_gap_ex) * 100, 1),
                "manual_rework_items_reduced": base_rework - skill_rework,
                "needed_rerun_rounds_reduced": (0 if base_rework == 0 else 1) - (0 if skill_rework == 0 else 1),
                "wall_seconds_added": round(skill_seconds - base_seconds, 4),
            },
            "raw_outputs": {"baseline": "t4-base.json", "skill": "t4-skill.json", "pipeline_logs": logs},
            "reproduce_command": "python -B scripts/gain_compare.py --out-dir evidence-gain",
        }
    save(os.path.join(args.out_dir, "t4-base.json"), base)
    save(os.path.join(args.out_dir, "t4-skill.json"), {
        "status": res.get("status"), "result": res.get("result"), "checks": res.get("checks"),
        "products": {k: [{"id": it.get("trend_id") or it.get("evolution_id") or it.get("rep_id") or it.get("gap_id"),
                          "state": it.get("state"), "statement": it.get("statement")}
                         for it in (products.get(k) or [])] for k in products},
        "evidence_matrix": matrix, "stats": res.get("stats"), "uncertainty": res.get("uncertainty"),
    })
    save(os.path.join(args.out_dir, "t4-gain.json"), gain)
    print(json.dumps(gain["net_gain"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
