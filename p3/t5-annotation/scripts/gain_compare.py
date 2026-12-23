#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproducible base-vs-Skill comparison for T5 annotation.

Base is a deterministic no-Skill control that returns plain snippets only; it has
no structured annotations, evidence-resolved knowledge entries, duplicate flags,
or searchable index. It is not an LLM/leaderboard score.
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


def baseline(annotations):
    return {"case_id": "minimal-annotation-demo", "status": "ok",
            "summary": "Plain quote snippets only; no source locators/structured entries/index.",
            "snippets": [{"quote": a.get("quote")} for a in annotations]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(PKG, "evidence-gain"))
    args = ap.parse_args()
    minimal = os.path.join(PKG, "examples", "minimal")
    with tempfile.TemporaryDirectory(prefix="an-gain-") as td:
        inp, work, out = os.path.join(td, "input"), os.path.join(td, "work"), os.path.join(td, "out")
        shutil.copytree(minimal, inp)
        os.makedirs(work); os.makedirs(out)
        anns = load(os.path.join(minimal, "annotations.json"))
        t0 = time.perf_counter()
        base = baseline(anns)
        base_seconds = round(time.perf_counter() - t0, 4)
        t1 = time.perf_counter()
        logs = {}
        for script, argv in [
            ("an_prep.py", ["--input", inp, "--work", work]),
            ("an_build.py", ["--work", work]),
            ("an_check.py", ["--work", work]),
            ("an_assemble.py", ["--work", work, "--out", out]),
            ("an_search.py", ["--work", work, "--query", "encapsulation 82%"]),
        ]:
            p = subprocess.run([PY, "-B", os.path.join(SCRIPTS, script)] + argv,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=ENV)
            logs[script] = p.returncode
            if script != "an_search.py" and p.returncode != 0:
                raise SystemExit("skill pipeline failed %s: %s %s" % (script, p.stdout, p.stderr))
            if script == "an_search.py":
                search_out = json.loads(p.stdout) if p.stdout.strip().startswith("{") else {}
        skill_seconds = round(time.perf_counter() - t1, 4)
        res = load(os.path.join(out, "result.json"))
        manifest = load(os.path.join(out, "library_manifest.json"))
        op_log = load(os.path.join(out, "operation_log.json"))
        search_out = search_out or {}
        entries = res.get("entries") or []
        anns_out = res.get("annotations") or []
        dup = res.get("duplicates") or []
        lib_out = res.get("library") or {}
        cap_names = ["file_inventory", "annotations_with_types", "entries_with_evidence",
                     "links", "duplicates", "version_diffs", "directory_permission_source",
                     "closed_loop_operation_log", "replay_record", "search_index"]
        base_caps = [False] * len(cap_names)
        version_diffs = sum(len(g.get("diffs") or []) for g in (lib_out.get("version_groups") or []))
        meta_ok = bool(lib_out.get("directory_tree")) and bool(lib_out.get("directories")) and all(
            isinstance(f.get(k), dict) for f in (lib_out.get("files") or []) for k in ("permission", "source", "metadata"))
        op_ok = len(res.get("closed_loop") or []) == 4 and len(op_log.get("stages") or []) == 4
        replay_ok = bool((op_log.get("replay") or {}).get("commands")) and len((op_log.get("replay") or {}).get("outputs") or {}) == 7
        skill_caps = [bool(lib_out.get("files")), bool(anns_out), bool(entries),
                      bool(res.get("links")), bool(dup), version_diffs > 0, meta_ok,
                      op_ok, replay_ok, bool(res.get("search_index", {}).get("postings_count"))]
        types_needed = ["highlight", "underline", "margin", "handwriting"]
        skill_types = sum(1 for t in types_needed if any(a.get("type") == t for a in anns_out))
        base_types = 0
        evidence_targets = ["C1", "C2", "C3"]
        def claims_by_id():
            m = {}
            for e in entries:
                for c in e.get("claims", []):
                    m[c.get("claim_id")] = c
            return m
        cmap = claims_by_id()
        skill_ev = sum(1 for cid in evidence_targets
                       if cmap.get(cid, {}).get("evidence") and
                       all(x.get("quote_verified") for x in cmap.get(cid, {}).get("evidence", [])))
        base_ev = 0
        dup_targets = ["annotation_duplicate", "file_duplicate"]
        skill_dup = sum(1 for k in dup_targets if any(d.get("kind") == k for d in dup))
        base_dup = 0
        base_search = 0
        skill_search = 1 if any(h.get("entry_id") == "K1" for h in search_out.get("hits", [])) else 0
        base_rework = ((len(cap_names) - sum(base_caps)) + (len(types_needed) - base_types) +
                       (len(evidence_targets) - base_ev) + (len(dup_targets) - base_dup) + (1 - base_search))
        skill_rework = ((len(cap_names) - sum(skill_caps)) + (len(types_needed) - skill_types) +
                        (len(evidence_targets) - skill_ev) + (len(dup_targets) - skill_dup) + (1 - skill_search))
        gain = {
            "case": "T5 annotation",
            "baseline_definition": "deterministic no-Skill control: plain quote snippets only; no structured annotations/entries/evidence links/duplicate flags/version diffs/coverage/operation log/search index; not an LLM or leaderboard score",
            "fixture": "examples/minimal (6 annotations incl. duplicate A6, duplicate file article_copy.md, 2 entries, 3 claims, 1 link, directory metadata, operation log + replay record, search query encapsulation 82%)",
            "quality": {
                "official_capability_completion": {"base": sum(base_caps), "skill": sum(skill_caps), "total": len(cap_names)},
                "annotation_type_recall": {"base": base_types, "skill": skill_types, "total": len(types_needed)},
                "entry_evidence_recall": {"base": base_ev, "skill": skill_ev, "total": len(evidence_targets)},
                "duplicate_group_flags": {"base": base_dup, "skill": skill_dup, "total": len(dup_targets)},
                "search_top_hit": {"base": base_search, "skill": skill_search, "total": 1},
                "checks_passed": {"base": 0, "skill": sum(1 for c in res.get("checks", []) if c.get("status") == "pass"),
                                  "total": len(res.get("checks", []))},
            },
            "efficiency": {
                "wall_seconds": {"base": base_seconds, "skill": skill_seconds},
                "manual_rework_items": {"base": base_rework, "skill": skill_rework},
                "needed_rerun_rounds": {"base": 0 if base_rework == 0 else 1,
                                        "skill": 0 if skill_rework == 0 else 1},
                "pipeline_scripts_run": 5,
            },
            "net_gain": {
                "official_capability_completion_pp": round((sum(skill_caps) - sum(base_caps)) / len(cap_names) * 100, 1),
                "annotation_type_recall_pp": round((skill_types - base_types) / len(types_needed) * 100, 1),
                "entry_evidence_recall_pp": round((skill_ev - base_ev) / len(evidence_targets) * 100, 1),
                "duplicate_group_flags_pp": round((skill_dup - base_dup) / len(dup_targets) * 100, 1),
                "search_top_hit_pp": round((skill_search - base_search) * 100, 1),
                "manual_rework_items_reduced": base_rework - skill_rework,
                "needed_rerun_rounds_reduced": (0 if base_rework == 0 else 1) - (0 if skill_rework == 0 else 1),
                "wall_seconds_added": round(skill_seconds - base_seconds, 4),
            },
            "raw_outputs": {"baseline": "t5-base.json", "skill": "t5-skill.json",
                            "search_query": "encapsulation 82%", "pipeline_logs": logs},
            "reproduce_command": "python -B scripts/gain_compare.py --out-dir evidence-gain",
        }
    save(os.path.join(args.out_dir, "t5-base.json"), base)
    save(os.path.join(args.out_dir, "t5-skill.json"), {
        "status": res.get("status"), "result": res.get("result"), "checks": res.get("checks"),
        "annotations": anns_out, "entries": entries, "links": res.get("links"),
        "conflicts": res.get("conflicts"), "duplicates": dup, "missing": res.get("missing"),
        "closed_loop": res.get("closed_loop"), "library_manifest": manifest,
        "operation_log": op_log, "search_index": res.get("search_index"), "search_output": search_out,
    })
    save(os.path.join(args.out_dir, "t5-gain.json"), gain)
    print(json.dumps(gain["net_gain"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
