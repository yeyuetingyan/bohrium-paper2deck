#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_build.py — resolve annotation/evidence anchors, normalize entries/links/conflicts/duplicates/index."""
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
    args = ap.parse_args()
    work = args.work
    lib = C.read_json(os.path.join(work, "library.json"), {}) or {}
    docs = lib.get("docs") or []
    notes = C.read_json(os.path.join(work, "notes.json"), {}) or {}
    if not isinstance(notes, dict):
        notes = {}
    anns = lib.get("annotations") or []
    ann_by_id = {a.get("annotation_id"): a for a in anns}
    errors = []

    entries_out = []
    for e in notes.get("entries") or []:
        if not isinstance(e, dict):
            continue
        eid = str(e.get("entry_id") or "").strip()
        claims_out = []
        for c in e.get("claims") or []:
            if not isinstance(c, dict):
                continue
            cid = str(c.get("claim_id") or "").strip()
            evs_in = []
            if isinstance(c.get("evidence"), list):
                evs_in += c.get("evidence")
            for aid in (c.get("annotation_ids") or []):
                evs_in.append({"annotation_id": aid})
            resolved = []
            seen = set()
            for ev in evs_in:
                ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
                aid = ev.get("annotation_id") if isinstance(ev, dict) else None
                ev_obj = {"annotation_id": aid, "doc_id": (doc or {}).get("doc_id") if doc else ev.get("doc_id") if isinstance(ev, dict) else None,
                          "doc_path": (doc or {}).get("path"),
                          "page": (para or {}).get("page"),
                          "locator": (para or {}).get("para_id"),
                          "quote": ev.get("quote") if isinstance(ev, dict) and ev.get("quote") else (ann_by_id.get(aid, {}) or {}).get("quote"),
                          "quote_verified": bool(ok), "why": why}
                key = (ev_obj["doc_id"], ev_obj["locator"], C.norm(ev_obj["quote"]))
                if key in seen:
                    continue
                seen.add(key)
                resolved.append(ev_obj)
                if not ok:
                    errors.append({"claim_id": cid, "why": why, "annotation_id": aid})
            claims_out.append({
                "claim_id": cid, "text": str(c.get("text") or ""),
                "status": str(c.get("status") or e.get("status") or "unresolved"),
                "annotation_ids": c.get("annotation_ids") or [],
                "evidence": resolved,
                "evidence_ok": bool(resolved) and all(x["quote_verified"] for x in resolved),
            })
        entries_out.append({
            "entry_id": eid, "title": str(e.get("title") or ""), "summary": str(e.get("summary") or ""),
            "question": str(e.get("question") or ""),
            "topics": e.get("topics") if isinstance(e.get("topics"), list) else [],
            "tags": e.get("tags") if isinstance(e.get("tags"), list) else [],
            "entities": e.get("entities") if isinstance(e.get("entities"), list) else [],
            "status": str(e.get("status") or "unresolved"),
            "claims": claims_out,
        })
    entry_ids = {e["entry_id"] for e in entries_out}

    links_out = []
    for l in notes.get("links") or []:
        if not isinstance(l, dict):
            continue
        ev_res = []
        for ev in (l.get("evidence") or []):
            ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
            ev_res.append({"annotation_id": ev.get("annotation_id") if isinstance(ev, dict) else None,
                           "doc_id": (doc or {}).get("doc_id") if doc else ev.get("doc_id") if isinstance(ev, dict) else None,
                           "page": (para or {}).get("page"), "locator": (para or {}).get("para_id"),
                           "quote": ev.get("quote") if isinstance(ev, dict) and ev.get("quote") else (ann_by_id.get((ev or {}).get("annotation_id"), {}) or {}).get("quote"),
                           "quote_verified": bool(ok), "why": why})
        links_out.append({"link_id": str(l.get("link_id") or ""), "from": str(l.get("from") or ""),
                          "to": str(l.get("to") or ""), "basis": str(l.get("basis") or ""),
                          "evidence": ev_res,
                          "from_exists": str(l.get("from") or "") in entry_ids,
                          "to_exists": str(l.get("to") or "") in entry_ids})

    conflicts_out = []
    for cf in notes.get("conflicts") or []:
        if not isinstance(cf, dict):
            continue
        ev_res = []
        for ev in (cf.get("evidence") or []):
            ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
            ev_res.append({"annotation_id": ev.get("annotation_id") if isinstance(ev, dict) else None,
                           "doc_id": (doc or {}).get("doc_id") if doc else ev.get("doc_id") if isinstance(ev, dict) else None,
                           "page": (para or {}).get("page"), "locator": (para or {}).get("para_id"),
                           "quote": ev.get("quote") if isinstance(ev, dict) and ev.get("quote") else (ann_by_id.get((ev or {}).get("annotation_id"), {}) or {}).get("quote"),
                           "quote_verified": bool(ok), "why": why})
        conflicts_out.append({"conflict_id": str(cf.get("conflict_id") or ""),
                              "statement": str(cf.get("statement") or ""),
                              "entry_ids": cf.get("entry_ids") or [], "evidence": ev_res,
                              "resolution": str(cf.get("resolution") or "")})

    duplicates_out = []
    for d in notes.get("duplicates") or []:
        if isinstance(d, dict):
            dd = dict(d)
            dd.setdefault("kind", "annotation_duplicate" if dd.get("annotation_ids") else
                          ("file_duplicate" if dd.get("paths") else "other"))
            dd["source"] = "notes"
            duplicates_out.append(dd)
    # auto-add duplicate annotation groups and duplicate files not already covered
    covered_ann = set()
    for d in duplicates_out:
        covered_ann.update(d.get("annotation_ids") or [])
    for i, g in enumerate(lib.get("duplicate_annotations") or [], 1):
        ids = g.get("annotation_ids") or []
        if not any(aid in covered_ann for aid in ids):
            duplicates_out.append({"duplicate_id": "AUTO_A%d" % i, "kind": "annotation_duplicate",
                                   "annotation_ids": ids, "doc_id": g.get("doc_id"),
                                   "reason": "same document + normalized quote", "source": "auto",
                                   "action": "保留一条主批注，重复副本单独标注，不静默合并"})
    covered_paths = set()
    for d in duplicates_out:
        covered_paths.update(d.get("paths") or [])
    for i, g in enumerate(lib.get("duplicate_files") or [], 1):
        ps = g.get("paths") or []
        if not any(p in covered_paths for p in ps):
            duplicates_out.append({"duplicate_id": "AUTO_F%d" % i, "kind": "file_duplicate",
                                   "paths": ps, "sha256": g.get("sha256"),
                                   "reason": "identical sha256", "source": "auto",
                                   "action": "保留一份主文件，副本标注重复与哈希"})
    # auto-add duplicate entry groups (same normalized title OR same normalized summary)
    covered_entries = set()
    for d in duplicates_out:
        covered_entries.update(d.get("entry_ids") or [])
    entry_groups = []
    seen_pairs = set()
    for field in ("title", "summary"):
        groups = {}
        for e in entries_out:
            key = C.norm(e.get(field) or "")
            if key:
                groups.setdefault(key, []).append(e["entry_id"])
        for ids in groups.values():
            if len(ids) > 1 and tuple(ids) not in seen_pairs:
                seen_pairs.add(tuple(ids))
                entry_groups.append((field, ids))
    for i, (field, ids) in enumerate(entry_groups, 1):
        if not any(eid in covered_entries for eid in ids):
            duplicates_out.append({"duplicate_id": "AUTO_E%d" % i, "kind": "entry_duplicate",
                                   "entry_ids": ids, "reason": "same normalized " + field,
                                   "source": "auto",
                                   "action": "保留主条目，重复条目显式标注，不静默合并"})

    missing_out = []
    seen_m = set()
    for m in notes.get("missing") or []:
        if isinstance(m, dict):
            k = ("note", m.get("path"), m.get("annotation_id"), m.get("reason"))
            if k not in seen_m:
                seen_m.add(k); mm = dict(m); mm["source"] = "notes"; missing_out.append(mm)
    for m in lib.get("missing_inputs") or []:
        k = ("file", m.get("path"), None, m.get("reason"))
        if k not in seen_m:
            seen_m.add(k); missing_out.append({"kind": "file", "path": m.get("path"),
                                                "doc_id": m.get("doc_id"), "reason": m.get("reason"),
                                                "source": "prep"})
    for m in lib.get("unresolved_annotations") or []:
        k = ("annotation", None, m.get("annotation_id"), m.get("reason"))
        if k not in seen_m:
            seen_m.add(k); missing_out.append({"kind": "annotation", "annotation_id": m.get("annotation_id"),
                                                "reason": m.get("reason"), "source": "prep"})

    # search index
    postings, facets = {}, {"topics": {}, "tags": {}, "entities": {}}
    for e in entries_out:
        texts = [e["title"], e["summary"], e["question"], " ".join(e["topics"]),
                 " ".join(e["tags"]), " ".join(e["entities"])]
        for c in e["claims"]:
            texts.append(c["text"])
            for ev in c["evidence"]:
                texts.append(str(ev.get("doc_path") or "") + " " + str(ev.get("quote") or ""))
                if str(ev.get("page") or "").isdigit():
                    texts.append(str(ev.get("page")))
        toks = set()
        for t in texts:
            toks.update(tokenize(t))
        for tok in toks:
            postings.setdefault(tok, []).append(e["entry_id"])
        for facet, key in (("topics", "topics"), ("tags", "tags"), ("entities", "entities")):
            for v in e.get(key) or []:
                facets[facet].setdefault(str(v), []).append(e["entry_id"])
    index = {"schema": C.VERSION, "entry_count": len(entries_out), "postings": postings,
             "facets": facets, "entries": [{"entry_id": e["entry_id"], "title": e["title"],
                                             "topics": e["topics"], "tags": e["tags"],
                                             "entities": e["entities"]} for e in entries_out]}

    C.write_json(os.path.join(work, "entries.json"), {
        "schema": C.VERSION, "entries": entries_out, "links": links_out,
        "conflicts": conflicts_out, "duplicates": duplicates_out, "missing": missing_out,
        "build_errors": errors, "annotation_count": len(anns),
    })
    C.write_json(os.path.join(work, "index.json"), index)
    print(json.dumps({"entries": len(entries_out), "links": len(links_out),
                      "conflicts": len(conflicts_out), "duplicates": len(duplicates_out),
                      "missing": len(missing_out), "build_errors": len(errors),
                      "index_terms": len(postings)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
