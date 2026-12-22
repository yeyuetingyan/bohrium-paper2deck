#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3: independent consistency checks over the verification checklist.

Hard failures are returned with an explicit claim id / finding id so bad output
cannot silently pass. Expected findings (fabricated citation, page mismatch,
quote mismatch, unsupported claim) are not failures of this check; pretending
they are supported, deleting required findings, or drifting page/quote evidence is.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402


def quote_actual_pages(quote, pages):
    """Page(s) where the normalized loose quote occurs; supports cross-page spans."""
    nq = C.norm_loose(quote)
    if not nq:
        return []
    hits = []
    for page, text in pages:
        if nq in C.norm_loose(text):
            hits.append(str(page))
    if hits:
        return sorted(set(hits))
    chunks, bounds, pos = [], [], 0
    for page, text in pages:
        nt = C.norm_loose(text)
        chunks.append(nt)
        bounds.append((pos, pos + len(nt), str(page)))
        pos += len(nt)
    joined = "".join(chunks)
    idx = joined.find(nq)
    if idx >= 0:
        end = idx + len(nq)
        span = [p for a, b, p in bounds if not (b <= idx or a >= end)]
        return sorted(set(span))
    return []


def check_all(materials, checklist):
    checks = []
    hard = []
    sources = {str(s.get("source_id")): s for s in materials.get("sources") or []}
    claims = {str(c.get("claim_id")): c for c in materials.get("manuscript", {}).get("claims") or []}
    findings = checklist.get("findings") or []
    claim_rows = checklist.get("claims") or []

    def add(name, ok, detail, claim_id=None):
        row = {"check": name, "status": "pass" if ok else "fail", "detail": detail}
        if claim_id is not None:
            row["claim_id"] = claim_id
        checks.append(row)
        if not ok:
            hard.append(row)

    # 1. every manuscript claim is represented in the checklist
    seen_claim_ids = {str(c.get("claim_id")) for c in claim_rows}
    missing_claims = sorted(set(claims) - seen_claim_ids)
    add("all_claims_present", not missing_claims,
        "missing_claims=%s" % missing_claims if missing_claims else "all %d claims present" % len(claims))

    # 2. every finding has the required public contract / official checklist fields
    allowed_cats = {"fact_check", "citation_support", "method_design",
                    "statistical_reporting", "argument_chain", "academic_norms"}
    missing_fields = []
    for f in findings:
        for k in ("claim", "claim_id", "source", "page", "quote", "verdict", "evidence",
                  "location", "original_text", "severity", "suggestion",
                  "category", "categories", "citation_exists", "citation_supports",
                  "verbatim_quote"):
            if k not in f:
                missing_fields.append("%s:%s" % (f.get("finding_id"), k))
        cats = f.get("categories")
        if not isinstance(cats, list) or not cats or any(c not in allowed_cats for c in cats):
            missing_fields.append("%s:bad_categories=%s" % (f.get("finding_id"), cats))
        if f.get("category") not in allowed_cats:
            missing_fields.append("%s:bad_category=%s" % (f.get("finding_id"), f.get("category")))
    cat_counts = (checklist.get("summary") or {}).get("category_counts") or {}
    missing_cat_keys = sorted(allowed_cats - set(cat_counts))
    if missing_cat_keys:
        missing_fields.append("summary_missing_categories=%s" % missing_cat_keys)
    add("finding_required_fields", not missing_fields,
        "missing=%s" % missing_fields[:10] if missing_fields else
        "all findings carry official checklist fields and all six category counts")

    # 3. verdict vocabulary
    allowed = {"supported", "partially_supported", "not_supported", "not_verified"}
    bad_verdicts = ["%s:%s" % (f.get("finding_id"), f.get("verdict"))
                    for f in findings if f.get("verdict") not in allowed]
    add("verdict_vocabulary", not bad_verdicts,
        "bad=%s" % bad_verdicts if bad_verdicts else "verdicts in %s" % sorted(allowed))

    # 4. fabricated citations must point at a key absent from the library
    fab_bad = []
    for f in findings:
        if f.get("issue_type") == "fabricated_citation":
            sid = f.get("source_id")
            key = f.get("source") or (f.get("evidence") or {}).get("citation_key")
            if sid is not None or str(key) in sources:
                fab_bad.append("%s:%s" % (f.get("claim_id"), key))
    add("fabricated_citation_absent", not fab_bad,
        "bad=%s" % fab_bad if fab_bad else "fabricated citations point to no source in library")

    # 5. a supported finding must have a real source in the library and no issue flag
    bad_label = []
    for f in findings:
        if f.get("verdict") == "supported":
            ev = f.get("evidence") or {}
            if ev.get("source_found") is not True or f.get("issue_type") != "none" or \
                    str(f.get("source_id")) not in sources:
                bad_label.append("%s:%s" % (f.get("claim_id"), f.get("finding_id")))
    add("supported_requires_real_evidence", not bad_label,
        "bad=%s" % bad_label if bad_label else "no supported finding has a missing source/issue flag")

    # 6. quote/page evidence must be recomputable from source text; page mismatch must be real
    quote_bad = []
    quote_checked = 0
    for f in findings:
        cid = f.get("claim_id")
        fid = f.get("finding_id")
        if f.get("verdict") in ("supported", "partially_supported"):
            sid = f.get("source_id")
            src = sources.get(str(sid))
            if not src:
                quote_bad.append("%s/%s:source_missing" % (cid, fid))
                continue
            if (f.get("evidence") or {}).get("source_found") is not True:
                quote_bad.append("%s/%s:source_found_not_true" % (cid, fid))
            q = f.get("quote")
            if not q:
                quote_bad.append("%s/%s:empty_quote" % (cid, fid))
                continue
            pages = [(p.get("page"), str(p.get("text") or "")) for p in src.get("pages") or []]
            ev = f.get("evidence") or {}
            actual_pages = quote_actual_pages(q, pages)
            quote_checked += 1
            if not actual_pages:
                quote_bad.append("%s/%s:quote_not_in_source" % (cid, fid))
                continue
            if f.get("issue_type") == "page_mismatch":
                mp = str(ev.get("matched_page", f.get("page")))
                cited = str(ev.get("cited_page", f.get("page")))
                if mp not in actual_pages:
                    quote_bad.append("%s/%s:matched_page_wrong" % (cid, fid))
                if cited in actual_pages:
                    quote_bad.append("%s/%s:page_not_actually_mismatched" % (cid, fid))
                if cited == mp:
                    quote_bad.append("%s/%s:cited_equals_matched_page" % (cid, fid))
            else:
                if f.get("page") is None or str(f.get("page")) not in actual_pages:
                    quote_bad.append("%s/%s:reported_page_not_where_quote_occurs" % (cid, fid))
        elif f.get("issue_type") == "quote_mismatch":
            src = sources.get(str(f.get("source_id")))
            q = f.get("quote")
            if src and q:
                pages = [(p.get("page"), str(p.get("text") or "")) for p in src.get("pages") or []]
                if quote_actual_pages(q, pages):
                    quote_bad.append("%s/%s:quote_mismatch_but_quote_found" % (cid, fid))
    add("quote_and_page_recomputable", not quote_bad,
        "checked=%d bad=%s" % (quote_checked, quote_bad[:12]) if quote_bad else
        "checked=%d quotes found at recorded pages" % quote_checked)

    # 7. every claim row has complete findings and finding_ids matching the actual findings
    by_claim = {}
    for f in findings:
        by_claim.setdefault(str(f.get("claim_id")), []).append(f)
    coverage_bad = []
    for c in claim_rows:
        cid = str(c.get("claim_id"))
        fs = by_claim.get(cid, [])
        expected = {str(f.get("finding_id")) for f in fs}
        listed = {str(x) for x in (c.get("finding_ids") or [])}
        if not fs:
            coverage_bad.append("%s:no_findings" % cid)
        elif listed != expected:
            coverage_bad.append("%s:finding_ids=%s expected=%s" % (
                cid, sorted(listed), sorted(expected)))
    extra_claim_ids = sorted(set(by_claim) - seen_claim_ids)
    if extra_claim_ids:
        coverage_bad.append("findings_for_unknown_claims=%s" % extra_claim_ids)
    add("claim_findings_complete", not coverage_bad,
        "bad=%s" % coverage_bad if coverage_bad else "all %d claims have complete finding ids" % len(claim_rows))

    # 8. claim-level verdict/issue/severity agree with their findings
    agg_bad = []
    rank = {"none": 0, "low": 1, "medium": 2, "high": 3}
    for c in claim_rows:
        cid = str(c.get("claim_id"))
        fs = by_claim.get(cid, [])
        if not fs:
            expected_v, expected_i, expected_s = "not_verified", "no_citation", "medium"
        else:
            verdicts = [f.get("verdict") for f in fs]
            issues = [f.get("issue_type") for f in fs if f.get("issue_type") != "none"]
            max_sev = max([f.get("severity") or "none" for f in fs],
                          key=lambda x: rank.get(x, 0))
            if verdicts and all(v == "supported" for v in verdicts):
                expected_v, expected_i, expected_s = "supported", "none", "none"
            elif any(v in ("supported", "partially_supported") for v in verdicts):
                expected_v = "partially_supported"
                expected_i = issues[0] if issues else "weak_support"
                expected_s = max_sev
            elif any(v == "not_supported" for v in verdicts):
                expected_v = "not_supported"
                expected_i = issues[0] if issues else "unsupported_claim"
                expected_s = max_sev if max_sev in ("high", "medium") else "high"
            else:
                expected_v = "not_verified"
                expected_i = issues[0] if issues else "not_verified"
                expected_s = max_sev
        if (c.get("verdict") != expected_v or c.get("issue_type") != expected_i or
                c.get("severity") != expected_s):
            agg_bad.append("%s:got=%s/%s/%s expected=%s/%s/%s" % (
                cid, c.get("verdict"), c.get("issue_type"), c.get("severity"),
                expected_v, expected_i, expected_s))
        if any(f.get("issue_type") == "fabricated_citation" for f in fs) and c.get("verdict") == "supported":
            agg_bad.append("%s:fabricated_but_claim_supported" % cid)
    add("claim_verdict_consistent", not agg_bad,
        "bad=%s" % agg_bad if agg_bad else "claim-level verdict/issue/severity agree with findings")

    # 9. reverse-example labels are internally honest (no expected issue marked supported)
    issues = {f.get("issue_type") for f in findings}
    expected_present = [i for i in ("fabricated_citation", "page_mismatch", "quote_mismatch") if i in issues]
    add("negative_examples_named", not any(
        f.get("verdict") == "supported" and f.get("issue_type") in
        ("fabricated_citation", "page_mismatch", "quote_mismatch") for f in findings),
        "issues=%s" % expected_present if expected_present else "no reverse examples in this fixture")
    return {"checks": checks, "hard_failures": hard,
            "status": "pass" if not hard else "fail",
            "summary": {"n_checks": len(checks), "n_failed": len(hard),
                        "n_findings": len(findings)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    materials = C.read_json(os.path.join(work, "materials.json"))
    checklist = C.read_json(os.path.join(work, "checklist.json"))
    if not isinstance(materials, dict) or not isinstance(checklist, dict):
        print("cite_check: missing materials.json/checklist.json", file=sys.stderr)
        return 2
    report = check_all(materials, checklist)
    out = os.path.join(work, "checks.json") if not args.out else args.out
    C.write_json(out, report)
    print("cite_check: %d checks, %d failed" % (len(report["checks"]), len(report["hard_failures"])))
    for c in report["hard_failures"]:
        print("FAIL", c["check"], "::", c["detail"])
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
