#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_replay.py — verify recorded input/output hashes and deterministically rerun the 4-stage pipeline."""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


def run_script(script, args):
    p = subprocess.run([PY, "-B", os.path.join(SCRIPTS_DIR, script)] + args,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=ENV)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default="")
    ap.add_argument("--record", default="")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--no-rerun", action="store_true")
    args = ap.parse_args()
    record_path = args.record or os.path.join(args.out, "operation_log.json")
    record = C.read_json(record_path, None)
    errors = []
    if not isinstance(record, dict):
        print(json.dumps({"status": "failed", "reason": "operation_log_missing_or_invalid",
                          "record": record_path}, ensure_ascii=False))
        return 1
    replay = record.get("replay") if isinstance(record.get("replay"), dict) else {}
    input_dir = os.path.abspath(args.input)
    out_dir = os.path.abspath(args.out)
    work_dir = os.path.abspath(args.work) if args.work else ""

    stages = [s for s in (record.get("stages") or []) if isinstance(s, dict)]
    stages_by = {s.get("stage"): s for s in stages}
    expected_stages = ["extract", "structure", "check", "assemble"]
    for stg in expected_stages:
        s = stages_by.get(stg)
        if not s:
            errors.append("stage_missing:" + stg)
            continue
        for k in ("script", "script_sha256", "started_at", "finished_at", "status", "counts", "artifacts"):
            if k not in s:
                errors.append("stage_field_missing:%s:%s" % (stg, k))
        if stg == "assemble" and s.get("status") == "done" and s.get("artifact_dir") != "out":
            errors.append("stage_artifact_dir_invalid:" + stg)
        for name, h in (s.get("artifacts") or {}).items():
            if s.get("artifact_dir") == "out":
                p = os.path.join(out_dir, name)
                if not os.path.isfile(p) or C.sha256_file(p) != h:
                    errors.append("stage_artifact_mismatch:%s:%s" % (stg, name))
            elif work_dir:
                p = os.path.join(work_dir, name)
                if not os.path.isfile(p) or C.sha256_file(p) != h:
                    errors.append("stage_artifact_mismatch:%s:%s" % (stg, name))
    if [s.get("stage") for s in stages] != expected_stages:
        errors.append("stage_order_or_set_invalid:" + ",".join(str(s.get("stage")) for s in stages))
    for k in ("closed_loop", "skipped", "failures", "conflicts", "recoveries"):
        if k not in record:
            errors.append("record_section_missing:" + k)
    if len(record.get("closed_loop") or []) != 4:
        errors.append("closed_loop_not_four_steps")

    inputs_checked = 0
    for item in replay.get("input_hashes") or []:
        if not isinstance(item, dict) or not item.get("path"):
            errors.append("input_record_invalid")
            continue
        p = os.path.join(input_dir, item["path"])
        if not os.path.isfile(p):
            errors.append("input_missing:" + str(item["path"]))
            continue
        inputs_checked += 1
        if C.sha256_file(p) != item.get("sha256"):
            errors.append("input_hash_mismatch:" + str(item["path"]))
        elif item.get("size") is not None and os.path.getsize(p) != item.get("size"):
            errors.append("input_size_mismatch:" + str(item["path"]))

    scripts_checked = 0
    for name, h in (replay.get("script_hashes") or {}).items():
        p = os.path.join(SCRIPTS_DIR, name)
        if not os.path.isfile(p):
            errors.append("script_missing:" + str(name))
            continue
        scripts_checked += 1
        if C.sha256_file(p) != h:
            errors.append("script_hash_mismatch:" + str(name))

    outputs = replay.get("outputs") if isinstance(replay.get("outputs"), dict) else {}
    outputs_checked = 0
    for name, h in outputs.items():
        p = os.path.join(out_dir, name)
        if not os.path.isfile(p):
            errors.append("output_missing:" + str(name))
            continue
        outputs_checked += 1
        if C.sha256_file(p) != h:
            errors.append("output_hash_mismatch:" + str(name))

    det = replay.get("deterministic_outputs") if isinstance(replay.get("deterministic_outputs"), list) else []
    comparisons = {}
    replayed = False
    if not args.verify_only and not args.no_rerun:
        with tempfile.TemporaryDirectory(prefix="an-replay-") as td:
            w2, o2 = os.path.join(td, "work"), os.path.join(td, "out")
            steps = [
                ("an_prep.py", ["--input", input_dir, "--work", w2]),
                ("an_build.py", ["--work", w2]),
                ("an_check.py", ["--work", w2]),
                ("an_assemble.py", ["--work", w2, "--out", o2]),
            ]
            all_ok = True
            for script, argv in steps:
                rc, so, se = run_script(script, argv)
                if rc != 0:
                    errors.append("replay_script_failed:%s:rc=%d" % (script, rc))
                    all_ok = False
                    break
            if all_ok:
                replayed = True
                for name in det:
                    p2 = os.path.join(o2, name)
                    if not os.path.isfile(p2):
                        errors.append("replay_output_missing:" + str(name))
                        continue
                    h2 = C.sha256_file(p2)
                    h_rec = outputs.get(name)
                    same = bool(h_rec) and h2 == h_rec
                    comparisons[name] = {"recorded": h_rec, "replayed": h2, "same": same}
                    if not same:
                        errors.append("replay_output_mismatch:" + str(name))
    elif args.verify_only or args.no_rerun:
        comparisons = {"skipped": "verify_only_or_no_rerun"}

    result = {
        "status": "ok" if not errors else "failed",
        "record": os.path.basename(record_path),
        "inputs_checked": inputs_checked,
        "stages_checked": len([s for s in stages if s.get("stage") in expected_stages]),
        "scripts_checked": scripts_checked,
        "outputs_checked": outputs_checked,
        "replayed": replayed,
        "deterministic_outputs": len(det),
        "comparisons": comparisons,
        "mismatches": errors[:20],
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
