#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1: inventory input, normalize candidate records and load subscription/prior snapshot."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lw_common as C  # noqa: E402
import trace_log as T  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    input_dir, work = os.path.abspath(args.input), os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    case = C.read_json(os.path.join(input_dir, "case.json"), default={})
    if not isinstance(case, dict):
        case = {}
    task_text = ""
    task_path = None
    for name in ("task.md", "task.txt", "requirement.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            task_text = C.read_text(p)
            task_path = name
            break
    resources_text = None
    resources_path = None
    for cand in (os.path.join("environment", "resources.yaml"),
                 os.path.join("environment", "resources.yml"),
                 "resources.yaml"):
        rp = os.path.join(input_dir, cand)
        if os.path.exists(rp):
            resources_text = C.read_text(rp)
            resources_path = cand.replace("\\", "/")
            break
    files = C.iter_input_files(input_dir)
    file_rows = []
    records = []
    warnings = []
    unsupported = []
    for rel, path in files:
        ext = os.path.splitext(rel)[1].lower()
        sha = C.sha256_file(path)
        row = {"path": rel, "bytes": os.path.getsize(path), "sha256": sha,
               "kind": ext.lstrip(".") or "none"}
        file_rows.append(row)
        if rel in ("case.json", task_path, resources_path, "subscription.json", "prior_snapshot.json",
                   "snapshot_prev.json", "snapshot.json"):
            continue
        if ext in (".json", ".jsonl", ".ndjson", ".csv", ".tsv"):
            parsed = C.parse_records_file(path, rel, sha)
            if parsed:
                records.extend(parsed)
                row["records_parsed"] = len(parsed)
            else:
                unsupported.append({"path": rel, "reason": "no_records_parsed"})
        else:
            unsupported.append({"path": rel, "reason": "unsupported_file_type"})

    # subscription: input file > case.subscription > case fields > template
    sub = None
    sub_source = None
    for name in ("subscription.json",):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            obj = C.read_json(p)
            if isinstance(obj, dict):
                sub = obj
                sub_source = name
                break
    if sub is None and isinstance(case.get("subscription"), dict):
        sub = dict(case["subscription"])
        sub_source = "case.json#subscription"
    if sub is None:
        win = case.get("window") if isinstance(case.get("window"), dict) else {}
        topic = case.get("topic")
        if not topic and task_text.strip():
            topic = task_text.strip().splitlines()[0]
        sub = {
            "subscription_id": case.get("subscription_id") or case.get("case_id") or "subscription",
            "topic": topic or "",
            "query": case.get("query") or "",
            "sources": case.get("sources") or ["crossref", "europepmc", "publisher"],
            "window": {"start": win.get("start") or case.get("window_start"),
                       "end": win.get("end") or case.get("window_end"),
                       "timezone": win.get("timezone") or "UTC"},
            "watermark": win.get("start") or case.get("window_start"),
            "dedupe": {"key_priority": ["doi", "arxiv_id", "title_year_first_author"],
                       "title_normalization": "casefold_strip_punctuation",
                       "preprint_published_merge": True},
            "alerts": {"types": ["new_paper", "preprint_to_published", "version_update",
                                 "retraction", "correction"],
                       "suppress_delayed_index": True, "max_per_window": 20,
                       "quiet_hours": None, "dedupe_key": "subscription_id+window.end+work_id+version"},
            "lookback_days": 0, "notes": "Fill topic/query/window from the task before lw_scan.py.",
        }
        sub_source = "template"
    C.write_json(os.path.join(work, "subscription.json"), sub)
    sub_sha = C.sha256_file(os.path.join(work, "subscription.json"))

    prior = None
    prior_source = None
    for name in ("prior_snapshot.json", "snapshot_prev.json", "snapshot.json"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            obj = C.read_json(p)
            if isinstance(obj, (dict, list)):
                prior = obj if isinstance(obj, dict) else {"works": obj, "window": {}}
                prior_source = name
                break
    if prior is None:
        prior = {"window": {}, "works": {}, "delivered_alert_keys": []}
        prior_source = "empty_first_window"
    C.write_json(os.path.join(work, "snapshot_prev.json"), prior)
    prior_sha = C.sha256_file(os.path.join(work, "snapshot_prev.json"))

    C.write_json(os.path.join(work, "records.json"), {"records": records,
                                                      "n_records": len(records),
                                                      "source": "lw_prep.py parsed materials"})
    library = {
        "case_id": str(case.get("case_id") or case.get("caseId") or case.get("id") or "unknown-case"),
        "input_dir": input_dir, "task": {"task_text": task_text, "task_path": task_path},
        "resources": {"path": resources_path, "text": resources_text},
        "case": case, "files": file_rows, "n_records": len(records),
        "records_source_files": sorted(set(r.get("_source_file") for r in records if r.get("_source_file"))),
        "subscription_source": sub_source, "prior_snapshot_source": prior_source,
        "unsupported": unsupported, "warnings": warnings,
        "hashes": {"subscription_sha256": sub_sha, "prior_snapshot_sha256": prior_sha},
    }
    C.write_json(os.path.join(work, "library.json"), library)
    T.append(work, "prep", "ok", "lw_prep.py",
             outputs=["library.json", "records.json", "subscription.json", "snapshot_prev.json"],
             evidence_locator="work:library.json#files",
             command="python scripts/lw_prep.py --input %s --work %s" % (input_dir, work),
             extra={"n_files": len(file_rows), "n_records": len(records), "n_unsupported": len(unsupported)})
    print("lw_prep: files=%d records=%d subscription_source=%s prior=%s resources=%s warnings=%d" % (
        len(file_rows), len(records), sub_source, prior_source, resources_path or "none", len(warnings)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
