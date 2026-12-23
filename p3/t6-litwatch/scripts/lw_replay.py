#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 5: replay verification: input hashes + deterministic re-scan comparison."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lw_common as C  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    input_dir, work, out_dir = os.path.abspath(args.input), os.path.abspath(args.work), os.path.abspath(args.out)
    delta = C.read_json(os.path.join(work, "delta.json"))
    if not isinstance(delta, dict):
        print("lw_replay: missing delta.json", file=sys.stderr)
        return 2
    rp = delta.get("replay") or {}
    problems = []
    input_hashes = rp.get("input_hashes") or {}
    actual = {}
    if os.path.isdir(input_dir):
        for rel, p in C.iter_input_files(input_dir):
            actual[rel] = C.sha256_file(p)
    if actual and actual != input_hashes:
        for k in sorted(set(actual) | set(input_hashes)):
            if actual.get(k) != input_hashes.get(k):
                problems.append("input_hash_mismatch:%s" % k)
    sub_sha = C.sha256_file(os.path.join(work, "subscription.json"))
    rec_sha = C.sha256_file(os.path.join(work, "records.json"))
    if rp.get("subscription_sha256") != sub_sha:
        problems.append("subscription_hash_mismatch")
    if rp.get("records_sha256") != rec_sha:
        problems.append("records_hash_mismatch")

    same_delta = None
    if not problems:
        with tempfile.TemporaryDirectory(prefix="litwatch-replay-") as td:
            for name in ("subscription.json", "records.json", "snapshot_prev.json", "library.json"):
                src = os.path.join(work, name)
                if os.path.exists(src):
                    shutil.copyfile(src, os.path.join(td, name))
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lw_scan.py")
            env = dict(os.environ)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            p = subprocess.run([sys.executable, "-B", script, "--work", td],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            delta2 = C.read_json(os.path.join(td, "delta.json"))
            if p.returncode != 0 or not isinstance(delta2, dict):
                problems.append("replay_scan_failed:rc=%s" % p.returncode)
            else:
                same_delta = (C.sha256_text(json.dumps(delta, ensure_ascii=False, sort_keys=True)) ==
                              C.sha256_text(json.dumps(delta2, ensure_ascii=False, sort_keys=True)))
                if not same_delta:
                    # report first differing top-level keys
                    diff = [k for k in sorted(set(delta) | set(delta2)) if delta.get(k) != delta2.get(k)]
                    problems.append("delta_not_deterministic:" + ",".join(diff[:8]))
    result = {
        "status": "pass" if not problems else "fail",
        "input_hashes_match": not any(x.startswith("input_hash") for x in problems),
        "subscription_records_bound": not any("subscription_hash" in x or "records_hash" in x for x in problems),
        "deterministic_rerun_equal": same_delta,
        "delta_sha256": C.sha256_file(os.path.join(work, "delta.json")),
        "problems": problems,
        "scope": "Replay verifies local input hashes and deterministic delta reproduction; it does not perform live remote retrieval.",
        "outputs_checked": sorted(os.listdir(out_dir)) if os.path.isdir(out_dir) else [],
    }
    if out_dir and os.path.isdir(out_dir):
        C.write_json(os.path.join(out_dir, "replay_verification.json"), result)
    print("lw_replay: status=%s deterministic=%s problems=%d" % (
        result["status"], same_delta, len(problems)))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
