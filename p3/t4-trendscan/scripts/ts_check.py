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
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ts_common as C  # noqa: E402

REQUIRE_GAP_EXCLUSION = True
REQUIRE_PRODUCTS = tuple(C.REQUIRED_PRODUCTS)
CITATION_ONLY = {"highestcitations", "citationcount", "totalcitations", "总被引", "被引最多", "高被引排序"}


def item_id(it, prefix):
    return str(it.get(prefix) or it.get("id") or it.get("title") or "?")


def unnegated_phrase(text, phrases):
    """True when a forbidden phrase occurs without a nearby negation (非/不/无/未/not...)."""
    for p in phrases:
        start = 0
        while True:
            idx = text.find(p, start)
            if idx < 0:
                break
            prefix = text[max(0, idx - 8):idx]
            if not any(neg in prefix for neg in ("非", "不", "无", "未", "别", "否", "not", "non")):
                return True
            start = idx + len(p)
    return False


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

    # ---- search protocol / time slice / screening rules must be explicit and recomputable ----
    scope = analysis.get("scope") if isinstance(analysis.get("scope"), dict) else {}
    tr = scope.get("time_range")
    tr_ok = (isinstance(tr, list) and len(tr) >= 2 and
             all(isinstance(x, int) and not isinstance(x, bool) for x in tr[:2]) and tr[0] <= tr[1])
    scope_ok = (bool(str(analysis.get("search_protocol") or "").strip()) and tr_ok and
                isinstance(scope.get("inclusion_rules"), list) and bool(scope.get("inclusion_rules")) and
                isinstance(scope.get("exclusion_rules"), list) and bool(scope.get("exclusion_rules")))
    add("protocol_and_scope_present", scope_ok,
        "search_protocol=%s time_range=%s inclusion=%s exclusion=%s" %
        (bool(str(analysis.get("search_protocol") or "").strip()), tr,
         isinstance(scope.get("inclusion_rules"), list), isinstance(scope.get("exclusion_rules"), list)))

    bad_state = []
    for key in REQUIRE_PRODUCTS:
        for it in (analysis.get(key) or []):
            if not isinstance(it, dict) or str(it.get("state")) not in C.STATES:
                bad_state.append({"product": key, "id": item_id(it, "id"), "state": (it or {}).get("state")})
    add("three_state_labels_valid", not bad_state, "bad=%s" % (bad_state[:5],))

    # ---- trends/gaps must be backed by recomputable stats ----
    bad_stat = []
    for key in ("trends", "gaps"):
        for it in (analysis.get(key) or []):
            if not isinstance(it, dict):
                continue
            iid = item_id(it, {"trends": "trend_id", "gaps": "gap_id"}[key])
            bases = it.get("stat_basis") if isinstance(it.get("stat_basis"), list) else []
            if not bases:
                bad_stat.append({"product": key, "id": iid, "why": "stat_basis_missing"})
                continue
            for b in bases:
                ok, actual, why = C.evaluate_stat_basis(b, stats)
                if not ok:
                    bad_stat.append({"product": key, "id": iid,
                                     "metric": (b or {}).get("metric") if isinstance(b, dict) else None,
                                     "selector": (b or {}).get("selector") if isinstance(b, dict) else None,
                                     "why": why, "actual": actual})
    add("statistical_support", not bad_stat, "bad=%s" % (bad_stat[:6],))

    # ---- five official anti-patterns must fail red ----
    bad_pat = []
    included_topics = {str(t) for r in inc for t in (r.get("topics") or [])}
    norm_trend_ok = {C.norm(x) for x in C.TREND_BASES}
    norm_gap_ok = {C.norm(x) for x in C.GAP_BASES}
    norm_stage_ok = {C.norm(x) for x in C.STAGE_BASES}
    for it in (analysis.get("trends") or []):
        if not isinstance(it, dict):
            continue
        iid = item_id(it, "trend_id")
        tb = C.norm(it.get("trend_basis") or it.get("basis_type") or "")
        if "firstn" in tb or "topn" in tb or "前n" in tb or re.search(
                r"(first|top)\d+|前[一二三四五六七八九十百千万两几\d]+[条篇]?|前若干|检索前|搜索结果前|排序前", tb):
            bad_pat.append({"id": iid, "pattern": "first_n_frontier", "trend_basis": it.get("trend_basis")})
        elif any(x in tb for x in ("keyword", "hotness", "keywordheat", "热度", "关键词热")):
            bad_pat.append({"id": iid, "pattern": "keyword_hotness_trend", "trend_basis": it.get("trend_basis")})
        elif tb not in norm_trend_ok:
            bad_pat.append({"id": iid, "pattern": "missing_or_unknown_trend_basis", "trend_basis": it.get("trend_basis")})
    for it in (analysis.get("topic_evolution") or []):
        if not isinstance(it, dict):
            continue
        iid = item_id(it, "evolution_id")
        canon = str(it.get("canonical_topic") or "").strip()
        merge = C.norm(it.get("merge_basis") or "")
        stage_basis = C.norm(it.get("stage_basis") or "")
        forbidden_merge = {C.norm(x) for x in C.FORBIDDEN_MERGE_BASES}
        if not canon or canon not in included_topics:
            bad_pat.append({"id": iid, "pattern": "term_rename_topic", "why": "canonical_topic_missing_or_not_in_records"})
        elif (not merge or merge in forbidden_merge or
              unnegated_phrase(merge, ("alias", "synonym", "术语替换", "换术语", "换成新词",
                                       "换个说法", "更换术语", "术语更名", "改名", "renamed"))):
            bad_pat.append({"id": iid, "pattern": "term_rename_topic", "merge_basis": it.get("merge_basis")})
        elif stage_basis not in norm_stage_ok:
            bad_pat.append({"id": iid, "pattern": "missing_or_unknown_stage_basis",
                            "stage_basis": it.get("stage_basis")})
    rep_ids = {r.get("record_id") for r in inc}
    for it in (analysis.get("representative_works") or []):
        if not isinstance(it, dict):
            continue
        iid = item_id(it, "rep_id")
        sel = C.norm(it.get("selection_basis") or "")
        if not sel:
            bad_pat.append({"id": iid, "pattern": "highest_citations_rep", "why": "selection_basis_missing"})
        elif (unnegated_phrase(sel, [C.norm(x) for x in C.SELECTION_FORBIDDEN_SUBSTR]) or
              re.search(r"(first|top)\d+|前\d+|检索前|排序前", sel) or
              ("citation" in sel and "only" in sel)):
            bad_pat.append({"id": iid, "pattern": "highest_citations_rep",
                            "selection_basis": it.get("selection_basis")})
        elif it.get("record_id") not in rep_ids:
            bad_pat.append({"id": iid, "pattern": "representative_record_not_included",
                            "record_id": it.get("record_id")})
    for it in (analysis.get("gaps") or []):
        if not isinstance(it, dict):
            continue
        iid = item_id(it, "gap_id")
        gb = C.norm(it.get("gap_basis") or "")
        scope = C.norm(it.get("search_scope") or "")
        if gb not in norm_gap_ok or unnegated_phrase(scope, [C.norm(x) for x in C.GAP_SCOPE_FORBIDDEN]):
            bad_pat.append({"id": iid, "pattern": "no_results_gap", "gap_basis": it.get("gap_basis"),
                            "search_scope": it.get("search_scope")})
    add("anti_pattern_guards", not bad_pat, "bad=%s" % (bad_pat[:8],))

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
    stage_labels = {str(s.get("stage")) for s in (stats.get("stages") or [])
                    if isinstance(s, dict) and s.get("stage")}
    rep_stages = {str(r.get("stage")) for r in (analysis.get("representative_works") or [])
                  if isinstance(r, dict) and r.get("stage")}
    uncovered = sorted(stage_labels - rep_stages)
    add("representative_stage_coverage", not uncovered,
        "stages=%s representative_stages=%s uncovered=%s" %
        (sorted(stage_labels), sorted(rep_stages), uncovered))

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
    input_hash_names = ("corpus.json", "records.json", "records_normalized.json", "stats.json", "analysis.json")
    input_hashes = {name: C.sha256_file(os.path.join(work, name))
                    for name in input_hash_names if os.path.isfile(os.path.join(work, name))}
    C.write_json(os.path.join(work, "checks.json"), {
        "schema": C.VERSION, "checks": checks, "hard_failed": hard_failed,
        "soft_failed": soft_failed, "input_hashes": input_hashes,
        "status": "blocked" if hard_failed else ("partial" if soft_failed else "ok"),
    })
    print(json.dumps({"status": "blocked" if hard_failed else ("partial" if soft_failed else "ok"),
                      "failed_hard": hard_failed, "failed_soft": soft_failed,
                      "checks_total": len(checks), "checks_passed": sum(1 for c in checks if c["status"] == "pass")},
                     ensure_ascii=False))
    return 1 if hard_failed else 0


if __name__ == "__main__":
    sys.exit(main())
