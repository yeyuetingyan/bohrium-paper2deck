#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local benchmark: naive base vs full litwatch pipeline on the synthetic minimal example."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lw_common as C  # noqa: E402

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))


def naive_base(input_dir):
    """Naive baseline: exact DOI dedupe only, no snapshot/version chain/alert suppression/replay."""
    files = C.iter_input_files(input_dir)
    sub = {}
    recs = []
    for rel, p in files:
        if rel == "subscription.json":
            sub = C.read_json(p, default={}) or {}
        if rel in ("case.json", "task.md", "subscription.json", "prior_snapshot.json"):
            continue
        recs.extend(C.parse_records_file(p, rel, C.sha256_file(p)))
    start = C.parse_ts((sub.get("window") or {}).get("start"))
    end = C.parse_ts((sub.get("window") or {}).get("end"))
    seen, items, out = set(), [], []
    for r in recs:
        key = r.get("doi") or r.get("title")
        if key in seen:
            continue
        seen.add(key)
        d = C.parse_ts(r.get("imported_at") or r.get("published_date"))
        if d and start and end and start <= d <= end:
            items.append({"title": r.get("title"), "doi": r.get("doi")})
        else:
            out.append({"title": r.get("title"), "doi": r.get("doi")})
    return {"n_records": len(recs), "n_new": len(items), "n_excluded": len(out),
            "snapshot_compare": False, "version_chain": False, "alert_suppression": False,
            "replay": False, "new_items": items}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(BASE_DIR, "evidence-gain"))
    args = ap.parse_args()
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    inp = os.path.join(BASE_DIR, "examples", "minimal", "input")
    t0 = time.perf_counter()
    base = naive_base(inp)
    base["wall_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    with tempfile.TemporaryDirectory(prefix="litwatch-gain-") as td:
        work, out = os.path.join(td, "work"), os.path.join(td, "out")
        t1 = time.perf_counter()
        cmds = [
            [sys.executable, "-B", os.path.join(SCRIPTS, "lw_prep.py"), "--input", inp, "--work", work],
            [sys.executable, "-B", os.path.join(SCRIPTS, "lw_scan.py"), "--work", work],
            [sys.executable, "-B", os.path.join(SCRIPTS, "lw_check.py"), "--work", work],
            [sys.executable, "-B", os.path.join(SCRIPTS, "lw_assemble.py"), "--input", inp, "--work", work, "--out", out],
            [sys.executable, "-B", os.path.join(SCRIPTS, "lw_replay.py"), "--input", inp, "--work", work, "--out", out],
        ]
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        rcs = []
        for cmd in cmds:
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            rcs.append(p.returncode)
        wall_ms = round((time.perf_counter() - t1) * 1000, 2)
        result = C.read_json(os.path.join(out, "result.json"), default={}) or {}
        checks = C.read_json(os.path.join(work, "checks.json"), default={}) or {}
        skill = {
            "wall_ms": wall_ms, "rcs": rcs, "status": result.get("status"),
            "n_records": len((C.read_json(os.path.join(work, "records.json"), default={}) or {}).get("records") or []),
            "n_works": len(result.get("works") or []),
            "n_new": len(result.get("new_items") or []),
            "n_updates": len(result.get("updates") or []),
            "n_newly_indexed": len(result.get("newly_indexed") or []),
            "n_alerts": len(result.get("alerts") or []),
            "n_suppressed": len(result.get("suppressed") or []),
            "snapshot_compare": bool(result.get("snapshot_next")),
            "version_chain": any(len(w.get("versions") or []) > 1 for w in result.get("works") or []),
            "alert_suppression": isinstance(result.get("suppressed"), list),
            "replay": bool(result.get("replay")),
            "n_checks": (checks.get("summary") or {}).get("n_checks"),
            "n_failed": (checks.get("summary") or {}).get("n_failed"),
            "replay_verified": (C.read_json(os.path.join(out, "replay_verification.json"), default={}) or {}).get("status"),
        }
    gain = {
        "benchmark": "local synthetic minimal fixture (examples/minimal/input); not official case data",
        "platform_score_claimed": False,
        "base": "naive DOI dedupe + window filter; no snapshot/version chain/suppression/replay",
        "skill": "lw_prep -> lw_scan -> lw_check -> lw_assemble -> lw_replay",
        "comparison": {
            "base_wall_ms": base["wall_ms"], "skill_wall_ms": skill["wall_ms"],
            "base_new": base["n_new"], "skill_new_items": skill["n_new"],
            "skill_updates": skill["n_updates"], "skill_newly_indexed": skill["n_newly_indexed"],
            "skill_version_chain": skill["version_chain"],
            "skill_snapshot_compare": skill["snapshot_compare"],
            "skill_alert_suppression": skill["alert_suppression"],
            "skill_replay": skill["replay"], "skill_replay_verified": skill["replay_verified"],
            "skill_checks": skill["n_checks"], "skill_failed": skill["n_failed"],
        },
        "limitations": [
            "single synthetic fixture; wall time is local measurement only",
            "does not claim live remote retrieval coverage, global novelty or citation counts",
        ],
        "generated_by": "scripts/gain_compare.py",
    }
    C.write_json(os.path.join(out_dir, "lw-base.json"), base)
    C.write_json(os.path.join(out_dir, "lw-skill.json"), skill)
    C.write_json(os.path.join(out_dir, "lw-gain.json"), gain)
    print("gain_compare: base_new=%d skill_new=%d updates=%d version_chain=%s checks=%s failed=%s" % (
        base["n_new"], skill["n_new"], skill["n_updates"], skill["version_chain"],
        skill["n_checks"], skill["n_failed"]))
    return 0 if (skill["n_failed"] == 0 and all(x == 0 for x in skill["rcs"])) else 1


if __name__ == "__main__":
    sys.exit(main())
