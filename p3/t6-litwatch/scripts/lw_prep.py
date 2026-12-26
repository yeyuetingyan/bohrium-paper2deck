#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1: inventory input, normalize candidate records and load/heal subscription/snapshot."""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lw_common as C  # noqa: E402
import trace_log as T  # noqa: E402


def task_topic(task_text):
    for raw in (task_text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        s = re.sub(r"^#+\s*", "", s)
        s = re.sub(r"^[-*]\s*", "", s).strip()
        if s:
            return s[:160]
    return ""


def derive_window(records):
    dates = []
    for r in records:
        for key in ("published_date", "updated_date", "imported_at"):
            d = C.parse_ts(r.get(key))
            if d:
                dates.append(d)
    if not dates:
        return None
    start, end = min(dates), max(dates)
    if end <= start:
        end = start + dt.timedelta(days=1)
    return {"start": C.iso(start), "end": C.iso(end), "timezone": "UTC"}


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

    sub_candidates, prior_candidates = [], []
    for rel, _ in files:
        base = os.path.basename(rel).lower()
        ext = os.path.splitext(base)[1]
        if ext == ".json" and base.startswith("subscription"):
            sub_candidates.append(rel)
        if ext == ".json" and (base.startswith("prior") or base.startswith("snapshot")):
            prior_candidates.append(rel)

    file_rows = []
    records = []
    warnings = []
    unsupported = []
    skip_names = {"case.json", task_path, resources_path}
    for rel, path in files:
        ext = os.path.splitext(rel)[1].lower()
        base = os.path.basename(rel).lower()
        sha = C.sha256_file(path)
        row = {"path": rel, "bytes": os.path.getsize(path), "sha256": sha,
               "kind": ext.lstrip(".") or "none"}
        file_rows.append(row)
        if (rel in skip_names or (ext == ".json" and (base.startswith("subscription") or
                                                     base.startswith("prior") or base.startswith("snapshot")))):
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

    derived_window = derive_window(records)
    derived_topic = task_topic(task_text)
    if not derived_topic:
        derived_topic = str(case.get("topic") or case.get("title") or (records[0].get("title") if records else "") or "").strip()[:160]
    if not derived_topic:
        derived_topic = "unspecified topic from input"
    default_fills = []

    def record_fill(field, value, reason):
        default_fills.append({"field": field, "action": "defaulted", "value": value, "reason": reason})

    # subscription: input subscription*.json > case.subscription > case fields > conservative defaults
    sub = None
    sub_source = None
    for rel in sorted(sub_candidates):
        obj = C.read_json(os.path.join(input_dir, rel))
        if isinstance(obj, dict):
            sub = dict(obj)
            sub_source = rel.replace("\\", "/")
            break
    if sub is None and isinstance(case.get("subscription"), dict):
        sub = dict(case["subscription"])
        sub_source = "case.json#subscription"
    if sub is None:
        sub = {}
        sub_source = "template"
        record_fill("subscription", "created", "no subscription file/case.subscription found")
    if not sub.get("subscription_id"):
        val = case.get("subscription_id") or case.get("case_id") or case.get("caseId") or "subscription"
        sub["subscription_id"] = val
        record_fill("subscription_id", val, "missing subscription_id")
    if not str(sub.get("topic") or "").strip():
        sub["topic"] = derived_topic
        record_fill("topic", sub["topic"], "missing topic; derived from task.md/case title/record title")
    if not str(sub.get("query") or "").strip():
        q = case.get("query") or derived_topic
        sub["query"] = str(q).strip()
        record_fill("query", sub["query"], "missing query; derived from task.md topic words/title")
    if not (isinstance(sub.get("sources"), list) and sub["sources"]):
        sub["sources"] = case.get("sources") or ["crossref", "europepmc", "publisher"]
        record_fill("sources", sub["sources"], "missing sources; conservative default")
    win = sub.get("window") if isinstance(sub.get("window"), dict) else {}
    case_win = case.get("window") if isinstance(case.get("window"), dict) else {}
    sub_start = C.parse_ts(win.get("start"))
    sub_end = C.parse_ts(win.get("end"))
    if sub_start and sub_end and sub_start < sub_end:
        sub["window"] = {"start": C.iso(sub_start), "end": C.iso(sub_end),
                         "timezone": win.get("timezone") or "UTC"}
    else:
        start = end = None
        source = None
        for label, s_val, e_val in (
                ("case.json window", case_win.get("start"), case_win.get("end")),
                ("case.json window_start/window_end", case.get("window_start"), case.get("window_end")),
                ("input record time span", (derived_window or {}).get("start"),
                 (derived_window or {}).get("end"))):
            s, e = C.parse_ts(s_val), C.parse_ts(e_val)
            if s and e and s < e:
                start, end, source = s, e, label
                break
        if start and end:
            sub["window"] = {"start": C.iso(start), "end": C.iso(end),
                             "timezone": win.get("timezone") or case_win.get("timezone") or "UTC"}
            record_fill("window", sub["window"],
                        "missing/invalid subscription window; filled from %s" % source)
        else:
            sub["window"] = {"start": C.iso(sub_start), "end": C.iso(sub_end),
                             "timezone": win.get("timezone") or "UTC"}
    if not sub.get("watermark"):
        sub["watermark"] = sub["window"].get("start")
        record_fill("watermark", sub["watermark"], "missing watermark; set to window.start")
    dd = sub.get("dedupe") if isinstance(sub.get("dedupe"), dict) else {}
    if not dd or not dd.get("key_priority"):
        dd["key_priority"] = ["doi", "arxiv_id", "title_norm"]
        dd.setdefault("title_normalization", "casefold_strip_punctuation")
        dd.setdefault("preprint_published_merge", True)
        sub["dedupe"] = dd
        record_fill("dedupe", dd, "missing dedupe/key_priority; DOI+arXiv+title_norm defaults")
    if not isinstance(sub.get("alerts"), dict) or not sub.get("alerts"):
        sub["alerts"] = {
            "types": ["new_paper", "preprint_to_published", "version_update",
                      "retraction", "correction"],
            "suppress_delayed_index": True, "max_per_window": 20,
            "quiet_hours": None, "dedupe_key": "subscription_id+window.end+work_id+version",
        }
        record_fill("alerts", sub["alerts"], "missing alerts policy; conservative defaults")
    if "lookback_days" not in sub:
        sub["lookback_days"] = 0
        record_fill("lookback_days", 0, "missing lookback_days; conservative default 0")
    C.write_json(os.path.join(work, "subscription.json"), sub)
    sub_sha = C.sha256_file(os.path.join(work, "subscription.json"))

    prior = None
    prior_source = None
    for rel in sorted(prior_candidates):
        obj = C.read_json(os.path.join(input_dir, rel))
        if isinstance(obj, (dict, list)):
            prior = obj if isinstance(obj, dict) else {"works": obj, "window": {}}
            prior_source = rel.replace("\\", "/")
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
        "default_fills": default_fills,
        "unsupported": unsupported, "warnings": warnings,
        "hashes": {"subscription_sha256": sub_sha, "prior_snapshot_sha256": prior_sha},
    }
    C.write_json(os.path.join(work, "library.json"), library)
    T.append(work, "prep", "ok", "lw_prep.py",
             outputs=["library.json", "records.json", "subscription.json", "snapshot_prev.json"],
             evidence_locator="work:library.json#files",
             command="python scripts/lw_prep.py --input %s --work %s" % (input_dir, work),
             extra={"n_files": len(file_rows), "n_records": len(records), "n_unsupported": len(unsupported),
                    "n_default_fills": len(default_fills)})
    print("lw_prep: files=%d records=%d subscription_source=%s prior=%s resources=%s defaults=%d warnings=%d" % (
        len(file_rows), len(records), sub_source, prior_source, resources_path or "none",
        len(default_fills), len(warnings)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
