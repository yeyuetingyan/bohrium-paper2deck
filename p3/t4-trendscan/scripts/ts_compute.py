#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ts_compute.py — normalize records and compute reproducible trend/topic statistics."""
from __future__ import annotations
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ts_common as C  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    work = args.work
    corpus = C.read_json(os.path.join(work, "corpus.json"), {}) or {}
    docs = corpus.get("docs") or []
    raw = C.read_json(os.path.join(work, "records.json"), {"records": []}) or {"records": []}
    records = C.normalize_records(raw, docs)
    stats = C.compute_stats(records)
    stats["source_missing_ids"] = [r["record_id"] for r in records
                                   if r.get("inclusion") == "included" and not r.get("source_resolved")]
    C.write_json(os.path.join(work, "records_normalized.json"), {"records": records})
    C.write_json(os.path.join(work, "stats.json"), stats)
    print(json.dumps({"n_records": stats["n_records"], "n_included": stats["n_included"],
                      "years": stats["years"], "yearly_counts": stats["yearly_counts"],
                      "topic_counts": stats["topic_counts"], "missing_year_ids": stats["missing_year_ids"],
                      "source_missing_ids": stats["source_missing_ids"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
