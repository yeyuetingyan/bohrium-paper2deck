#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ts_check.py — independent structural/evidence checks (hard fails rc=1).

Constants below are intentionally simple so selftest can mutate a temporary copy
and prove the check is not permanently green.
"""
from __future__ import annotations
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ts_common as C  # noqa: E402

REQUIRE_GAP_EXCLUSION = True
REQUIRE_PRODUCTS = tuple(C.REQUIRED_PRODUCTS)
CITATION_ONLY = {"highestcitations", "citationcount", "totalcitations", "总被引", "被引最多", "高被引排序"}


def item_id(it, prefix):
    return str(it.get(prefix) or it.get("id") or it.get("title") or "?")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    work = args.work
    corpus = C.read_json(os.path.join(work, "corpus.json"), {}) or {}
    docs = corpus.get("docs") or []
    records_wrap = C.read_json(os.path.join(work, "records_normalized.json"), {"records": []}) or {}
    records = records_wrap.get("records") or []
    stats = C.read_json(os.path.join(work, "stats.json"), {}) or {}
    analysis = C.read_json(os.path.join(work, "analysis.json"), {}) or {}
    if not isinstance(analysis, dict):
        analysis = {}
    checks = []

    def add(name, ok, detail="", hard=True):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:360], "hard": hard})

    avail_docs = [d for d in docs if d.get("available") and d.get("paragraphs")]
    add("corpus_has_docs", bool(avail_docs), "available_docs=%d docs=%d" % (len(avail_docs), len(docs)))

    inc = [r for r in records if r.get("inclusion") == "included"]
    bad_inc = [r.get("record_id") for r in records if r.get("inclusion") not in ("included", "excluded")]
    bad_records = [r.get("record_id") for r in inc
                   if not r.get("record_id") or not r.get("title") or not r.get("topics")]
    add("records_present_and_valid", bool(inc) and not bad_records and not bad_inc,
        "included=%d bad=%s invalid_inclusion=%s" % (len(inc), bad_records[:6], bad_inc[:6]))

    bad_rec_src = []
    for r in inc:
        src = r.get("source")
        if not isinstance(src, dict):
            bad_rec_src.append({"record": r.get("record_id"), "why": "source_missing"})
            continue
        ok, _, _, why = C.evidence_resolved(docs, src)
        if not ok:
            bad_rec_src.append({"record": r.get("record_id"), "why": why})
    add("record_sources_verbatim", not bad_rec_src, "bad=%s" % (bad_rec_src[:5],))

    # ---- products and states ----
    missing_products = []
    for key in REQUIRE_PRODUCTS:
        if not isinstance(analysis.get(key), list) or not analysis.get(key):
            missing_products.append(key)
    if not str(analysis.get("question") or "").strip():
        missing_products.append("question")
    add("required_products_present", not missing_products, "missing=%s" % missing_products)

    bad_state = []
    for key in REQUIRE_PRODUCTS:
        for it in (analysis.get(key) or []):
            if not isinstance(it, dict) or str(it.get("state")) not in C.STATES:
                bad_state.append({"product": key, "id": item_id(it, "id"), "state": (it or {}).get("state")})
    add("three_state_labels_valid", not bad_state, "bad=%s" % (bad_state[:5],))

    # ---- evidence across all products + conflicts ----
    bad_ev = []
    for key in REQUIRE_PRODUCTS:
        for it in (analysis.get(key) or []):
            if not isinstance(it, dict):
                continue
            iid = item_id(it, {"trends": "trend_id", "topic_evolution": "evolution_id",
                               "representative_works": "rep_id", "gaps": "gap_id"}[key])
            evs = it.get("evidence") if isinstance(it.get("evidence"), list) else []
            if not evs:
                bad_ev.append({"id": iid, "why": "evidence_missing"})
                continue
            for ev in evs:
                ok, _, _, why = C.evidence_resolved(docs, ev)
                if not ok:
                    bad_ev.append({"id": iid, "doc_id": (ev or {}).get("doc_id") if isinstance(ev, dict) else None,
                                   "locator": (ev or {}).get("locator") if isinstance(ev, dict) else None,
                                   "why": why})
    for cf in (analysis.get("conflicts") or []):
        if not isinstance(cf, dict) or not cf.get("statement"):
            bad_ev.append({"id": "conflict", "why": "conflict_malformed"})
            continue
        cevs = cf.get("evidence") if isinstance(cf.get("evidence"), list) else []
        if not cevs:
            bad_ev.append({"id": cf.get("conflict_id", "conflict"), "why": "conflict_evidence_missing"})
        for ev in cevs:
            ok, _, _, why = C.evidence_resolved(docs, ev)
            if not ok:
                bad_ev.append({"id": cf.get("conflict_id", "conflict"), "doc_id": (ev or {}).get("doc_id"),
                               "why": why})
    add("evidence_locators_verbatim", not bad_ev, "bad=%s" % (bad_ev[:5],))

    # ---- gaps: exclusion evidence + search scope ----
    bad_gap = []
    for gap in (analysis.get("gaps") or []):
        if not isinstance(gap, dict):
            continue
        gid = item_id(gap, "gap_id")
        ex = gap.get("exclusion_evidence") if isinstance(gap.get("exclusion_evidence"), list) else []
        if REQUIRE_GAP_EXCLUSION and not ex:
            bad_gap.append({"id": gid, "why": "exclusion_evidence_missing"})
        for ev in ex:
            ok, _, _, why = C.evidence_resolved(docs, ev)
            if not ok:
                bad_gap.append({"id": gid, "why": why})
        if not str(gap.get("search_scope") or "").strip():
            bad_gap.append({"id": gid, "why": "search_scope_missing"})
    add("gap_exclusion_evidence", not bad_gap, "bad=%s" % (bad_gap[:5],))

    # ---- representatives: not citation-only; stage + record link ----
    bad_rep = []
    rec_ids = {r.get("record_id") for r in inc}
    for rep in (analysis.get("representative_works") or []):
        if not isinstance(rep, dict):
            continue
        rid = item_id(rep, "rep_id")
        if rep.get("record_id") not in rec_ids:
            bad_rep.append({"id": rid, "why": "record_not_in_included"})
        if not str(rep.get("stage") or "").strip():
            bad_rep.append({"id": rid, "why": "stage_missing"})
        basis = str(rep.get("selection_basis") or "").strip()
        if not basis or C.norm(basis) in CITATION_ONLY:
            bad_rep.append({"id": rid, "why": "selection_basis_missing_or_citation_only"})
    add("representative_works_valid", not bad_rep, "bad=%s" % (bad_rep[:5],), hard=False)

    # ---- stats must match a fresh deterministic recompute from raw records ----
    raw_records = C.read_json(os.path.join(work, "records.json"), {"records": []}) or {"records": []}
    expect_records = C.normalize_records(raw_records, docs)
    expect = C.compute_stats(expect_records)
    expect["source_missing_ids"] = [r["record_id"] for r in expect_records
                                    if r.get("inclusion") == "included" and not r.get("source_resolved")]
    diffs = []
    if records != expect_records:
        diffs.append("records_normalized_vs_raw_records")
    for k in sorted(expect.keys()):
        if stats.get(k) != expect.get(k):
            diffs.append(k)
    add("stats_reproducible", not diffs, "diffs=%s" % diffs)

    # ---- missing inputs must be explicit in analysis uncertainty ----
    missing_paths = [m.get("path") for m in (corpus.get("missing_inputs") or [])]
    blob = json.dumps(analysis.get("uncertainty", []), ensure_ascii=False)
    unmentioned = [p for p in missing_paths if p not in blob and os.path.basename(p) not in blob]
    add("missing_inputs_flagged", not unmentioned, "unmentioned=%s" % unmentioned, hard=False)

    # ---- conflicts schema (if any) ----
    cf_bad = []
    if "conflicts" in analysis and not isinstance(analysis.get("conflicts"), list):
        cf_bad.append("conflicts_not_list")
    for cf in (analysis.get("conflicts") or []):
        if not isinstance(cf, dict) or not str(cf.get("statement") or "").strip():
            cf_bad.append("conflict_statement_missing")
        elif not (cf.get("evidence") if isinstance(cf.get("evidence"), list) else []):
            cf_bad.append("conflict_evidence_missing")
    add("conflicts_schema", not cf_bad, "bad=%s" % cf_bad[:5], hard=False)

    # ---- contract declared ----
    add("contract_declared", isinstance(corpus.get("output_contract"), dict),
        "output_contract=%s" % list((corpus.get("output_contract") or {}).keys()), hard=False)

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    C.write_json(os.path.join(work, "checks.json"), {
        "schema": C.VERSION, "checks": checks, "hard_failed": hard_failed,
        "soft_failed": soft_failed,
        "status": "blocked" if hard_failed else ("partial" if soft_failed else "ok"),
    })
    print(json.dumps({"status": "blocked" if hard_failed else ("partial" if soft_failed else "ok"),
                      "failed_hard": hard_failed, "failed_soft": soft_failed,
                      "checks_total": len(checks), "checks_passed": sum(1 for c in checks if c["status"] == "pass")},
                     ensure_ascii=False))
    return 1 if hard_failed else 0


if __name__ == "__main__":
    sys.exit(main())
