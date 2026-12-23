#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_check.py — independent checks for annotation/knowledge output."""
from __future__ import annotations
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402

REQUIRE_EVIDENCE_QUOTE = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    work = args.work
    lib = C.read_json(os.path.join(work, "library.json"), {}) or {}
    built = C.read_json(os.path.join(work, "entries.json"), {}) or {}
    index = C.read_json(os.path.join(work, "index.json"), {}) or {}
    docs = lib.get("docs") or []
    anns = lib.get("annotations") or []
    ann_by_id = {a.get("annotation_id"): a for a in anns}
    checks = []

    def add(name, ok, detail="", hard=True):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:360], "hard": hard})

    files = lib.get("files") or []
    bad_files = [f.get("path") for f in files
                 if not f.get("sha256") or not isinstance(f.get("size"), int) or
                 "mode" not in f or "readable" not in f]
    add("inventory_integrity", bool(files) and not bad_files, "files=%d bad=%s" % (len(files), bad_files[:5]))

    readable = [d for d in docs if d.get("readable") and d.get("paragraphs")]
    add("library_has_docs", bool(readable), "readable_docs=%d docs=%d" % (len(readable), len(docs)))

    bad_type = []
    source_anns = C.read_json(os.path.join(work, "annotations_source.json"), None)
    if not isinstance(source_anns, list):
        bad_type.append({"why": "annotations_source_missing"})
        source_anns = []
    source_by = {a.get("annotation_id"): a for a in source_anns if isinstance(a, dict)}
    for a in anns:
        if str(a.get("type")) not in C.ANNOTATION_TYPES:
            bad_type.append({"id": a.get("annotation_id"), "type": a.get("type")})
        if "color" not in a or not isinstance(a.get("tags"), list):
            bad_type.append({"id": a.get("annotation_id"), "why": "color_or_tags_missing"})
        src = source_by.get(a.get("annotation_id"))
        if src:
            for field in ("type", "color", "quote"):
                if str(a.get(field)) != str(src.get(field)):
                    bad_type.append({"id": a.get("annotation_id"), "why": field + "_changed_vs_source",
                                     "expected": src.get(field), "actual": a.get(field)})
    add("annotation_types_preserved", bool(anns) and not bad_type,
        "annotations=%d bad=%s" % (len(anns), bad_type[:5]))

    bad_anchor = []
    for a in anns:
        if not a.get("anchor_ok"):
            bad_anchor.append({"id": a.get("annotation_id"), "why": a.get("anchor_reason")})
            continue
        ok, doc, para, why = C.resolve_evidence(docs, {"annotation_id": a.get("annotation_id")}, ann_by_id)
        if not ok:
            bad_anchor.append({"id": a.get("annotation_id"), "why": why})
    if lib.get("unresolved_annotations"):
        bad_anchor += [{"id": u.get("annotation_id"), "why": u.get("reason")} for u in lib.get("unresolved_annotations")]
    add("annotation_anchors_verbatim", not bad_anchor, "bad=%s" % (bad_anchor[:5],))

    entries = built.get("entries") or []
    bad_struct = []
    for e in entries:
        if not e.get("entry_id") or not e.get("title") or not e.get("summary") or not e.get("claims"):
            bad_struct.append(e.get("entry_id") or "?")
    add("entries_structured", bool(entries) and not bad_struct,
        "entries=%d bad=%s" % (len(entries), bad_struct[:5]))

    bad_state = []
    for e in entries:
        if e.get("status") not in C.ENTRY_STATUS:
            bad_state.append({"entry": e.get("entry_id"), "status": e.get("status")})
        for c in e.get("claims", []):
            if c.get("status") not in C.ENTRY_STATUS:
                bad_state.append({"claim": c.get("claim_id"), "status": c.get("status")})
    add("entry_states_valid", not bad_state, "bad=%s" % (bad_state[:5],))

    bad_ev = []
    for e in entries:
        for c in e.get("claims", []):
            evs = c.get("evidence") or []
            if not evs:
                bad_ev.append({"claim": c.get("claim_id"), "why": "evidence_missing"})
                continue
            for ev in evs:
                ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
                if not ok:
                    if not REQUIRE_EVIDENCE_QUOTE and doc is not None and para is not None:
                        continue
                    bad_ev.append({"claim": c.get("claim_id"), "why": why,
                                   "doc_id": ev.get("doc_id"), "locator": ev.get("locator")})
    add("entry_evidence_verbatim", not bad_ev, "bad=%s" % (bad_ev[:5],))

    # links
    entry_ids = {e.get("entry_id") for e in entries}
    bad_link = []
    for l in built.get("links") or []:
        lid = l.get("link_id") or "link"
        if not l.get("from_exists") or not l.get("to_exists"):
            bad_link.append({"id": lid, "why": "entry_not_found"})
        if str(l.get("basis")) not in C.LINK_BASES:
            bad_link.append({"id": lid, "why": "basis_invalid"})
        evs = l.get("evidence") or []
        if not evs:
            bad_link.append({"id": lid, "why": "link_evidence_missing"})
        for ev in evs:
            ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
            if not ok and not (not REQUIRE_EVIDENCE_QUOTE and doc is not None and para is not None):
                bad_link.append({"id": lid, "why": why})
    add("links_explainable", not bad_link, "bad=%s" % (bad_link[:5],))

    # conflicts from built must be structurally valid; preserve explicit ones
    bad_cf = []
    for cf in built.get("conflicts") or []:
        if not cf.get("conflict_id") or not cf.get("statement"):
            bad_cf.append({"id": cf.get("conflict_id"), "why": "statement_missing"})
            continue
        if not cf.get("evidence"):
            bad_cf.append({"id": cf.get("conflict_id"), "why": "evidence_missing"})
        for ev in cf.get("evidence") or []:
            ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
            if not ok and not (not REQUIRE_EVIDENCE_QUOTE and doc is not None and para is not None):
                bad_cf.append({"id": cf.get("conflict_id"), "why": why})
    add("conflicts_flagged", not bad_cf, "bad=%s" % (bad_cf[:5],))

    # duplicates: every duplicate annotation/file/entry group must be fully covered
    dup = built.get("duplicates") or []
    covered_ann, covered_paths, covered_entries = set(), set(), set()
    for d in dup:
        covered_ann.update(d.get("annotation_ids") or [])
        covered_paths.update(d.get("paths") or [])
        covered_entries.update(d.get("entry_ids") or [])
    bad_dup = []
    for g in lib.get("duplicate_annotations") or []:
        ids = g.get("annotation_ids") or []
        if ids and not set(ids).issubset(covered_ann):
            bad_dup.append({"group": ids, "why": "duplicate_annotations_not_flagged"})
    for g in lib.get("duplicate_files") or []:
        ps = g.get("paths") or []
        if ps and not set(ps).issubset(covered_paths):
            bad_dup.append({"paths": ps, "why": "duplicate_files_not_flagged"})
    entry_groups = []
    for field in ("title", "summary"):
        groups = {}
        for e in entries:
            key = C.norm(e.get(field) or "")
            if key:
                groups.setdefault(key, []).append(e.get("entry_id"))
        for ids in groups.values():
            if len(ids) > 1 and ids not in [g[1] for g in entry_groups]:
                entry_groups.append((field, ids))
    for field, ids in entry_groups:
        if not set(ids).issubset(covered_entries):
            bad_dup.append({"entry_ids": ids, "why": "duplicate_entries_not_flagged:" + field})
    add("duplicates_flagged", not bad_dup, "duplicates=%d bad=%s" % (len(dup), bad_dup[:5]))

    # missing: library missing_inputs + unresolved annotations must be in built.missing
    missing_blob = json.dumps(built.get("missing") or [], ensure_ascii=False)
    bad_missing = []
    for m in lib.get("missing_inputs") or []:
        if str(m.get("path")) not in missing_blob:
            bad_missing.append({"path": m.get("path")})
    for u in lib.get("unresolved_annotations") or []:
        if str(u.get("annotation_id")) not in missing_blob:
            bad_missing.append({"annotation_id": u.get("annotation_id")})
    add("missing_flagged", not bad_missing, "bad=%s" % (bad_missing[:5],))

    idx_entries = {e.get("entry_id") for e in (index.get("entries") or [])}
    add("search_index_present", bool(index.get("postings")) and idx_entries == entry_ids and bool(entry_ids),
        "index_entries=%d entries=%d postings=%d" % (len(idx_entries), len(entry_ids), len(index.get("postings") or {})))

    # optional soft: contract declared
    add("contract_declared", isinstance(lib.get("output_contract"), dict),
        "output_contract=%s" % list((lib.get("output_contract") or {}).keys()), hard=False)

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    missing_any = bool(built.get("missing") or lib.get("missing_inputs") or lib.get("unresolved_annotations"))
    status = "blocked" if hard_failed else ("partial" if (soft_failed or missing_any) else "ok")
    C.write_json(os.path.join(work, "checks.json"), {
        "schema": C.VERSION, "checks": checks, "hard_failed": hard_failed,
        "soft_failed": soft_failed, "status": status,
    })
    print(json.dumps({"status": status,
                      "checks_total": len(checks), "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
                      "failed_hard": hard_failed, "failed_soft": soft_failed}, ensure_ascii=False))
    return 1 if hard_failed else 0


if __name__ == "__main__":
    sys.exit(main())
