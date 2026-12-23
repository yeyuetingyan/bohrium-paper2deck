#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_search.py — deterministic search over built knowledge entries."""
from __future__ import annotations
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402


def tokenize(text):
    return C.tokenize(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--query", default="")
    ap.add_argument("--tag", default="")
    ap.add_argument("--topic", default="")
    args = ap.parse_args()
    index = C.read_json(os.path.join(args.work, "index.json"), {}) or {}
    entries = (C.read_json(os.path.join(args.work, "entries.json"), {}) or {}).get("entries", [])
    by_id = {e.get("entry_id"): e for e in entries}
    postings = index.get("postings") or {}
    facets = index.get("facets") or {}
    toks = tokenize(args.query)
    score = {}
    matched = {}
    for tok in toks:
        for eid in postings.get(tok, []):
            score[eid] = score.get(eid, 0) + 1
            matched.setdefault(eid, []).append(tok)
    if args.tag:
        for eid in facets.get("tags", {}).get(args.tag, []):
            score[eid] = score.get(eid, 0) + 2
            matched.setdefault(eid, []).append("tag:" + args.tag)
    if args.topic:
        for eid in facets.get("topics", {}).get(args.topic, []):
            score[eid] = score.get(eid, 0) + 2
            matched.setdefault(eid, []).append("topic:" + args.topic)
    hits = []
    for eid in sorted(score, key=lambda x: (-score[x], x)):
        e = by_id.get(eid, {})
        ev = []
        for c in e.get("claims", []):
            for x in c.get("evidence", []):
                ev.append({"claim_id": c.get("claim_id"), "doc_path": x.get("doc_path"),
                           "page": x.get("page"), "locator": x.get("locator"), "quote": x.get("quote")})
        hits.append({"entry_id": eid, "title": e.get("title"), "score": score[eid],
                     "matched_terms": sorted(set(matched.get(eid, []))),
                     "topics": e.get("topics", []), "tags": e.get("tags", []),
                     "evidence": ev})
    out = {"query": args.query, "tag": args.tag, "topic": args.topic,
           "hits": hits, "hit_count": len(hits),
           "note": "无命中时表示当前索引未召回，不代表知识库不存在相关主题；请放宽词/标签或检查缺失输入。"}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
