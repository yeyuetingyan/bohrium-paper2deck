#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3: claim-level verification for the paperwrite Skill.

For every claim: resolve evidence_ids and citations, require a traceable anchor,
check numeric tokens against available evidence/citation text, compute a
conservative lexical support score, flag unsupported claims as red with their
claim_id, and record missing page/data inputs as not_verified. Hard failures
(e.g. draft claims verified=true while this check finds unsupported) exit 1.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import common as C  # noqa: E402
import rubric_contract as R  # noqa: E402
import trace_log as T  # noqa: E402

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SUPPORT_THRESHOLD = 0.35
MARKER_RE = re.compile(r"\[[^\[\]]{1,64}\]|\([^()]{1,64}\d{4}[a-z]?\)|（[^（）]{1,40}，\s*\d{4}[a-z]?）")


def clean_claim(text):
    return re.sub(r"\s+", " ", C.strip_citations(text)).strip()


def parse_fact_token(token):
    """Split a numeric token into value / unit / official fact category."""
    s = str(token or "").strip()
    m = re.search(r"[-+]?\d+(?:\.\d+)?", s)
    if not m:
        return {"token": s, "value": s, "unit": "", "fact_type": "value",
                "prefix": ""}
    num = m.group(0)
    prefix = s[:m.start()].strip()
    rest = s[m.end():].strip()
    unit = rest if re.fullmatch(r"[A-Za-z%µμ°][A-Za-z0-9%µμ°./^\-]*", rest) else ""
    pl = prefix.lower().replace(" ", "")
    if pl.startswith("n="):
        fact_type = "sample_size"
    elif pl.startswith("p=") or pl.startswith("p<") or pl.startswith("p>") or unit in ("%", "‰"):
        fact_type = "statistical"
    elif unit == "eV" or unit in ("nm", "mm", "cm", "mg", "kg", "mL", "L", "min",
                                 "h", "s", "K", "°C", "mV", "V", "mA", "A", "Hz"):
        fact_type = "measurement"
    elif unit:
        fact_type = "measurement"
    else:
        fact_type = "value"
    return {"token": s, "value": num, "unit": unit, "fact_type": fact_type,
            "prefix": prefix}


def best_quote_for_number(token, text):
    for sentence in C.split_sentences(text or ""):
        if C.number_present(token, sentence):
            return str(sentence).strip()[:240]
    t = re.sub(r"\s+", " ", text or "").strip()
    return t[:240]


def evaluate_claim(claim, mats, cits):
    reasons = []
    red = []
    nv = []
    ev_unknown = []
    ev_missing = []
    locators = []
    available_texts = []
    fact_sources = []
    citation_rows = []
    # evidence materials
    for e in claim.get("evidence") or []:
        eid = str(e.get("id"))
        m = mats.get(eid)
        if m is None:
            ev_unknown.append(eid)
            red.append({"code": "evidence_not_found", "detail": eid})
            continue
        if not m.get("available"):
            ev_missing.append(eid)
            reason = m.get("missing_reason") or "unavailable"
            nv.append({"code": "missing_evidence", "evidence_id": eid,
                       "reason": reason, "item": m.get("title") or m.get("id"),
                       "page": m.get("page"), "path": m.get("path")})
            locators.append(m.get("locator") or {"path": m.get("path"), "page": m.get("page")})
            continue
        if m.get("text"):
            available_texts.append(m["text"])
        loc_m = m.get("locator") or {"path": m.get("path"), "page": m.get("page")}
        locators.append(loc_m)
        if m.get("text"):
            fact_sources.append({
                "kind": "material", "id": eid, "text": m["text"],
                "locator": loc_m, "path": m.get("path"), "page": m.get("page"),
                "sha256": m.get("sha256"), "doi": m.get("doi"),
            })
    # citations: input citation entries are authoritative for page/quote.
    for c in claim.get("citations") or []:
        key = str(c.get("key"))
        cit = cits.get(key)
        plan_page = c.get("page")
        src_page = cit.get("page") if cit else None
        plan_quote = c.get("quote")
        cit_quote = cit.get("quote") if cit else None
        effective_page = src_page if src_page is not None else plan_page
        row = {"key": key, "found": cit is not None, "page": effective_page,
               "plan_page": plan_page, "source_page": src_page,
               "quote": cit_quote or plan_quote, "reason": None,
               "doi": (cit or {}).get("doi"), "title": (cit or {}).get("title"),
               "path": (cit or {}).get("path") or (cit or {}).get("source")}
        if cit is None:
            red.append({"code": "fabricated_citation", "detail": key})
            row["reason"] = "fabricated_citation"
            citation_rows.append(row)
            continue
        if src_page is not None and plan_page is not None and str(src_page) != str(plan_page):
            red.append({"code": "citation_page_mismatch",
                        "detail": "%s plan=%s source=%s" % (key, plan_page, src_page)})
            row["reason"] = "citation_page_mismatch"
        elif src_page is None:
            if plan_page is None:
                nv.append({"code": "citation_page_missing", "citation": key})
                row["reason"] = "citation_page_missing"
            else:
                nv.append({"code": "citation_page_unverified", "citation": key,
                           "plan_page": plan_page})
                row["reason"] = "citation_page_unverified"
        full = cit.get("full_text_available", True)
        if full is False:
            nv.append({"code": "citation_fulltext_missing", "citation": key,
                       "reason": "full_text_unavailable"})
            row["reason"] = row["reason"] or "citation_fulltext_missing"
        elif cit_quote:
            if plan_quote and C.norm_loose(plan_quote) not in C.norm_loose(cit_quote):
                red.append({"code": "quote_mismatch",
                            "detail": "%s: plan quote not found in input source quote" % key})
                row["reason"] = row["reason"] or "quote_mismatch"
                row["quote"] = plan_quote
            else:
                available_texts.append(str(cit_quote))
                row["quote_used"] = True
                loc_c = {"path": cit.get("path") or cit.get("title"),
                         "page": src_page, "quote": str(cit_quote)[:160]}
                locators.append(loc_c)
                fact_sources.append({
                    "kind": "citation", "id": key, "text": str(cit_quote),
                    "locator": loc_c, "path": cit.get("path"), "page": src_page,
                    "doi": cit.get("doi"), "sha256": None,
                })
        elif plan_quote:
            # a plan-supplied quote with no input source quote cannot be trusted as evidence
            nv.append({"code": "citation_quote_unverified", "citation": key,
                       "reason": "no input source quote to verify plan quote"})
            row["reason"] = row["reason"] or "citation_quote_unverified"
        else:
            nv.append({"code": "citation_quote_missing", "citation": key})
            row["reason"] = row["reason"] or "citation_quote_missing"
        citation_rows.append(row)

    text = clean_claim(claim.get("text"))
    # Always re-extract numbers from claim text; union with draft tokens so clearing
    # draft tokens cannot hide a bracket/body number from verification.
    numbers = []
    for n in C.numbers_with_units(text) + list(claim.get("number_tokens") or []):
        if n and n not in numbers:
            numbers.append(n)
    joined = "\n".join(available_texts)
    missing_nums = [n for n in numbers if not C.number_present(n, joined)]
    facts = []
    seen_facts = set()

    def add_fact(fact):
        sig = (fact.get("fact_type"), str(fact.get("token")), str(fact.get("source_id")))
        if sig not in seen_facts:
            seen_facts.add(sig)
            facts.append(fact)

    for token in numbers:
        info = parse_fact_token(token)
        match = None
        for src in fact_sources:
            if C.number_present(token, src.get("text") or ""):
                match = src
                break
        frow = {
            "claim_id": claim.get("claim_id"),
            "fact_type": info["fact_type"], "token": token,
            "value": info["value"], "unit": info["unit"],
            "status": "verified" if match else ("not_supported" if fact_sources else "not_verified"),
            "source_id": match.get("id") if match else None,
            "source_kind": match.get("kind") if match else None,
            "source_locator": None, "reason": None,
        }
        if match:
            loc = dict(match.get("locator") or {})
            loc["source_id"] = match.get("id")
            loc["source_kind"] = match.get("kind")
            loc["quote"] = best_quote_for_number(token, match.get("text") or "")
            if match.get("sha256"):
                loc["sha256"] = match.get("sha256")
            frow["source_locator"] = loc
        else:
            frow["reason"] = "number_not_in_materials" if fact_sources else "no_available_evidence_text"
        add_fact(frow)
    # DOI facts: input citation metadata and material metadata (never externally resolved).
    for row in citation_rows:
        doi = str(row.get("doi") or "").strip()
        if not doi:
            continue
        add_fact({
            "claim_id": claim.get("claim_id"), "fact_type": "doi",
            "token": doi, "value": doi, "unit": "",
            "status": "verified" if row.get("found") else "not_verified",
            "source_id": row.get("key"), "source_kind": "citation",
            "source_locator": {
                "path": row.get("path"), "page": row.get("source_page") or row.get("page"),
                "citation": row.get("key"), "quote": (row.get("quote") or "")[:160],
                "verification_level": "input_metadata_only",
            },
            "verification_level": "input_metadata_only",
            "reason": None if row.get("found") else "citation_not_found",
        })
    for src in fact_sources:
        doi = str(src.get("doi") or "").strip()
        if doi:
            add_fact({
                "claim_id": claim.get("claim_id"), "fact_type": "doi",
                "token": doi, "value": doi, "unit": "",
                "status": "verified", "source_id": src.get("id"),
                "source_kind": src.get("kind"),
                "source_locator": dict(src.get("locator") or {},
                                       verification_level="input_metadata_only"),
                "verification_level": "input_metadata_only", "reason": None,
            })
    if available_texts:
        if missing_nums:
            red.append({"code": "number_not_in_materials", "detail": ", ".join(missing_nums)})
        score = max([C.similarity(text, t) for t in available_texts] or [0.0])
        if score < SUPPORT_THRESHOLD:
            red.append({"code": "weak_support", "detail": "score=%.3f < %.2f" % (score, SUPPORT_THRESHOLD)})
    else:
        score = 0.0
        if not ev_missing and not red:
            # citation metadata without quote is handled above; no evidence at all
            pass
    if not claim.get("evidence_ids") and not claim.get("citations"):
        red.append({"code": "no_evidence_anchor", "detail": "claim has neither evidence_ids nor citations"})
    if not available_texts and not ev_missing and not any(r["code"] == "fabricated_citation" for r in red) \
            and not nv:
        red.append({"code": "no_available_evidence_text", "detail": "no readable evidence or citation quote"})

    # dedupe reasons preserving order
    def uniq(rows):
        out, seen = [], set()
        for r in rows:
            sig = tuple(sorted((k, str(v)) for k, v in r.items()))
            if sig not in seen:
                seen.add(sig)
                out.append(r)
        return out
    red, nv = uniq(red), uniq(nv)
    if red:
        status, severity = "unsupported", "red"
        reasons = red + nv
    elif ev_missing or nv:
        status, severity = "not_verified", "amber"
        reasons = nv or [{"code": "not_verified", "detail": "missing evidence"}]
    else:
        status, severity = "supported", "none"
        reasons = []
    if status == "supported":
        suggestion = "无需修改；保留 evidence locator 与引用页码。"
    elif status == "unsupported":
        suggestion = "删除/收窄无依据论断，或补入材料中真实存在的证据与数字；红色项不得作为结论。"
    else:
        suggestion = "补入缺失页/数据或全文后再核验；当前只能标记 not_verified。"
    return {
        "claim_id": claim.get("claim_id"), "paragraph_id": claim.get("paragraph_id"),
        "section": claim.get("section"), "claim": claim.get("text"),
        "status": status, "severity": severity, "reasons": reasons,
        "missing_numbers": missing_nums, "support_score": round(score, 4),
        "evidence_ids": claim.get("evidence_ids") or [],
        "citations": citation_rows,
        "locators": locators,
        "facts": facts,
        "fact_summary": {
            "n_facts": len(facts),
            "n_verified": sum(1 for x in facts if x.get("status") == "verified"),
            "n_not_supported": sum(1 for x in facts if x.get("status") == "not_supported"),
            "n_not_verified": sum(1 for x in facts if x.get("status") == "not_verified"),
        },
        "suggestion": suggestion,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    materials_doc = C.read_json(os.path.join(work, "materials.json"))
    draft = C.read_json(os.path.join(work, "draft.json"))
    if not isinstance(materials_doc, dict) or not isinstance(draft, dict):
        print("pw_check: missing materials.json/draft.json", file=sys.stderr)
        return 2
    mats = {str(m["id"]): m for m in materials_doc.get("materials") or []}
    cits = {str(c["key"]): c for c in materials_doc.get("citations") or []}
    checks, hard = [], []

    def add(name, ok, detail, obj=None):
        row = {"check": name, "status": "pass" if ok else "fail", "detail": detail}
        if obj is not None:
            row["object"] = obj
        checks.append(row)
        if not ok:
            hard.append(row)

    claims = draft.get("claims") or []
    ids = [c.get("claim_id") for c in claims]
    add("claim_ids_unique", len(ids) == len(set(ids)), "n=%d unique=%d" % (len(ids), len(set(ids))))
    add("draft_has_sections", bool(draft.get("sections")),
        "sections=%d" % len(draft.get("sections") or []))
    add("draft_has_claims", bool(claims), "claims=%d" % len(claims))
    rows = [evaluate_claim(c, mats, cits) for c in claims]
    unsupported = [r for r in rows if r["status"] == "unsupported"]
    not_verified_rows = [r for r in rows if r["status"] == "not_verified"]
    supported = [r for r in rows if r["status"] == "supported"]

    # hard failure: explicitly marked verified in draft but check says otherwise
    contradiction = []
    for c, r in zip(claims, rows):
        if c.get("verified") is True and r["status"] != "supported":
            contradiction.append({"claim_id": c.get("claim_id"), "status": r["status"],
                                  "reasons": [x.get("code") for x in r["reasons"]]})
    add("verified_flags_match_checks", not contradiction,
        "contradictions=%s" % contradiction if contradiction else "no contradictory verified=true flags",
        contradiction or None)
    # hard failure: supported claims must name a locator/quote
    no_loc = [r["claim_id"] for r in supported if not r.get("locators")]
    add("supported_claims_have_locators", not no_loc,
        "missing=%s" % no_loc if no_loc else "all %d supported claims carry locators" % len(supported))

    # official fact-consistency table rows (value/unit/sample size/DOI + source locator)
    facts_all = []
    fact_bad = []
    for r in rows:
        for f in r.get("facts") or []:
            facts_all.append(f)
            for k in ("claim_id", "fact_type", "token", "value", "unit", "status", "source_locator"):
                if k not in f:
                    fact_bad.append("%s:%s:missing_%s" % (r.get("claim_id"), f.get("token"), k))
    add("official_fact_table_complete", not fact_bad,
        "bad=%s" % fact_bad[:10] if fact_bad else "%d fact rows with required fields" % len(facts_all))

    # Scoring-table contract: exact Chinese rubric field names, values re-derived, locators present.
    contract = C.read_json(os.path.join(work, "rubric_contract.json"), default=None)
    expected_contract = R.build_contract(materials_doc, draft, BASE_DIR)
    contract_problems, contract_names = R.validate_contract(contract, expected_contract, BASE_DIR)
    add("scoring_contract_fields", not contract_problems,
        "bad=%s" % contract_problems[:12] if contract_problems else
        "%d rubric fields present and values re-derived" % len(contract_names),
        contract_problems or None)

    # Trace: steps must map to artifacts; prep/draft artifacts must exist.
    trace_events = T.read_events(work)
    trace_bad = []
    trace_steps = {}
    for ev in trace_events:
        if ev.get("status") in ("ok", "partial", "fail"):
            trace_steps.setdefault(ev.get("step"), []).append(ev)
            if not ev.get("outputs"):
                trace_bad.append("%s:no_outputs" % ev.get("step"))
            if not ev.get("evidence_locator"):
                trace_bad.append("%s:no_evidence_locator" % ev.get("step"))
            if ev.get("step") in ("prep", "draft"):
                for out in ev.get("outputs") or []:
                    if not os.path.exists(os.path.join(work, out)):
                        trace_bad.append("%s:missing_artifact:%s" % (ev.get("step"), out))
    for required in ("prep", "draft"):
        if required not in trace_steps:
            trace_bad.append("missing_step:" + required)
    add("trace_chain_complete", not trace_bad,
        "bad=%s" % trace_bad[:10] if trace_bad else "steps=%s" % ",".join(sorted(trace_steps.keys())),
        trace_bad or None)

    # aggregate global not_verified: input gaps + claim-level not_verified
    nv_all = []
    for mi in materials_doc.get("missing_inputs") or []:
        nv_all.append({"type": "input_gap", **mi})
    for r in rows:
        if r["status"] == "not_verified":
            for rs in r["reasons"]:
                nv_all.append({"type": "claim_not_verified", "claim_id": r["claim_id"], **rs})
    # citation-level not_verified only when it was not already included in a not_verified claim's reasons
    for r in rows:
        if r["status"] == "not_verified":
            continue
        for c in r.get("citations") or []:
            if c.get("reason") in ("citation_page_missing", "citation_page_unverified",
                                   "citation_fulltext_missing", "citation_quote_missing",
                                   "citation_quote_unverified"):
                nv_all.append({"type": "citation_not_verified", "claim_id": r["claim_id"],
                               "citation": c.get("key"), "reason": c.get("reason")})
    # dedupe global not_verified items (same input gap may also appear as a claim reason)
    seen_nv, nv_dedup = set(), []
    for item in nv_all:
        sig = json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)
        if sig not in seen_nv:
            seen_nv.add(sig)
            nv_dedup.append(item)
    nv_all = nv_dedup
    report = {
        "case_id": materials_doc.get("case_id"),
        "status": "pass" if not hard else "fail",
        "checks": checks, "hard_failures": hard,
        "claims": rows,
        "supported_claims": supported,
        "unsupported_claims": unsupported,
        "not_verified_claims": not_verified_rows,
        "not_verified": nv_all,
        "fact_consistency": facts_all,
        "summary": {
            "n_claims": len(rows), "n_supported": len(supported),
            "n_unsupported": len(unsupported), "n_not_verified_claims": len(not_verified_rows),
            "n_not_verified_items": len(nv_all),
            "n_facts": len(facts_all),
            "n_facts_verified": sum(1 for f in facts_all if f.get("status") == "verified"),
            "n_facts_not_supported": sum(1 for f in facts_all if f.get("status") == "not_supported"),
            "n_facts_not_verified": sum(1 for f in facts_all if f.get("status") == "not_verified"),
            "support_threshold": SUPPORT_THRESHOLD,
        },
    }
    out = os.path.join(work, "checks.json") if not args.out else args.out
    C.write_json(out, report)
    print("pw_check: %d claims, supported=%d unsupported=%d not_verified=%d, %d checks, %d hard failures" % (
        len(rows), len(supported), len(unsupported), len(not_verified_rows),
        len(checks), len(hard)))
    for r in unsupported:
        print("RED", r["claim_id"], "::", r["claim"], "::", ",".join(x["code"] for x in r["reasons"]))
    for h in hard:
        print("FAIL", h["check"], "::", h["detail"])
    raw = "\n".join("FAIL %s :: %s" % (h["check"], h["detail"]) for h in hard)
    if report["status"] == "pass":
        T.append(work, "check", "ok", "pw_check.py", outputs=["checks.json"],
                 evidence_locator="work:checks.json#checks",
                 command="python scripts/pw_check.py --work %s" % work,
                 rerun_reading="rc=0 checks=%d hard=0" % len(checks),
                 extra={"n_checks": len(checks)})
    else:
        T.append(work, "check", "fail", "pw_check.py", outputs=["checks.json"],
                 evidence_locator="work:checks.json#hard_failures",
                 raw_error=raw or "hard_failures",
                 fix="按 FAIL 行修复 plan/materials/draft/rubric_contract 后重跑 pw_check.py",
                 command="python scripts/pw_check.py --work %s" % work,
                 extra={"n_checks": len(checks), "n_failed": len(hard)})
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
