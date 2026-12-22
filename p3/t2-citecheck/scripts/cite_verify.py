#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2: check each claim-citation pair against the cited source text.

Verdicts:
  supported / partially_supported / not_supported / not_verified
Issue types distinguish fabricated_citation, page_mismatch, quote_mismatch,
numeric_missing, weak_support, unsupported_claim, source_text_missing and
no_citation. Missing sources are never guessed into existence.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

SUPPORT_THRESHOLD = 0.55
PARTIAL_THRESHOLD = 0.30

# Official six problem categories (官方口径六类问题).
CATEGORIES = {
    "fact_check": "事实核验",
    "citation_support": "引用支持",
    "method_design": "方法设计",
    "statistical_reporting": "统计报告",
    "argument_chain": "论证链",
    "academic_norms": "学术规范",
}
CATEGORY_ALIASES = {
    "事实核验": "fact_check", "fact": "fact_check", "fact_check": "fact_check",
    "引用支持": "citation_support", "citation": "citation_support", "citation_support": "citation_support",
    "方法设计": "method_design", "method": "method_design", "method_design": "method_design",
    "统计报告": "statistical_reporting", "statistics": "statistical_reporting",
    "statistical_reporting": "statistical_reporting",
    "论证链": "argument_chain", "argument": "argument_chain", "argument_chain": "argument_chain",
    "学术规范": "academic_norms", "norms": "academic_norms", "academic_norms": "academic_norms",
}
CATEGORY_RULES = [
    ("method_design", re.compile(
        r"(?i)method|protocol|experimental\s+design|sample\s+size|randomi[sz]ed|control\s+group|"
        r"assay|synth(?:esis|esized)|方法|实验设计|样本|随机|对照组|合成")),
    ("statistical_reporting", re.compile(
        r"(?i)\bp\s*[<=>]|confidence\s+interval|95\s*%\s*ci|significan|standard\s+deviation|"
        r"\bsd\b|\bsem\b|anova|regression|mean\b|median\b|统计|显著性|标准差|误差|均值|中位数")),
    ("argument_chain", re.compile(
        r"(?i)therefore|thus|consequently|because|suggests?\s+that|implies|we\s+conclude|"
        r"demonstrates?\s+that|因此|由此可见|表明|证明|说明")),
    ("academic_norms", re.compile(
        r"(?i)\bdoi\b|journal|reference|citation\s+format|author|year|ethic|consent|funding|"
        r"期刊|参考文献|署名|伦理|知情同意|基金")),
    ("fact_check", re.compile(
        r"(?i)increase|decrease|yield|concentration|temperature|measured|reported|"
        r"数值|结果|浓度|温度|产量|比例|含量")),
]


def normalize_categories(value):
    vals = value if isinstance(value, list) else [value]
    out = []
    for v in vals:
        key = str(v or "").strip()
        mapped = CATEGORY_ALIASES.get(key) or CATEGORY_ALIASES.get(key.lower())
        if mapped and mapped not in out:
            out.append(mapped)
    return out


def classify_categories(claim, finding):
    """Return primary category and full category list for a finding.

    Explicit claim.category/categories wins (so all six official categories can
    be judged on request); otherwise deterministic issue+keyword rules apply.
    """
    explicit = normalize_categories(claim.get("categories") or claim.get("category") or
                                    claim.get("problem_category"))
    text = " ".join(str(x or "") for x in (
        claim.get("text"), finding.get("issue_type"), finding.get("evidence", {}).get("rule")))
    cats = []
    for name, pat in CATEGORY_RULES:
        if pat.search(text) and name not in cats:
            cats.append(name)
    # Citation findings always concern citation support; issues around fabricated
    # citations / page / quote also touch academic norms.
    if finding.get("issue_type") != "none":
        if "citation_support" not in cats:
            cats.insert(0, "citation_support")
        if finding.get("issue_type") in ("fabricated_citation", "page_mismatch",
                                         "quote_mismatch", "source_text_missing",
                                         "no_citation") and "academic_norms" not in cats:
            cats.append("academic_norms")
    if not cats:
        cats = ["citation_support" if claim.get("citations") else "fact_check"]
    if explicit:
        # keep explicit as primary while retaining rule-derived categories
        cats = [c for c in cats if c not in explicit]
        cats = explicit + cats
    return cats[0], cats


def annotate_finding(f, claim, source):
    primary, cats = classify_categories(claim, f)
    f["source_found"] = source is not None
    f["citation_exists"] = bool(source is not None and (f.get("evidence") or {}).get("source_found") is True)
    f["citation_supports"] = f.get("verdict") == "supported"
    f["support_level"] = f.get("verdict")
    f["location"] = f.get("claim_locator")
    f["original_text"] = f.get("claim")
    f["verbatim_quote"] = f.get("quote")
    f["category"] = primary
    f["categories"] = cats
    return f

# Citation markers are removed only for lexical support scoring; raw claim text
# and locator stay intact in the output.
MARKER_RE = re.compile(r"\[[^\[\]]{1,80}\]|\([^()]{1,80}\d{4}[a-z]?\)|（[^（）]{1,40}，\s*\d{4}[a-z]?）|@[A-Za-z0-9_.:-]+")


def clean_claim_text(text):
    return re.sub(r"\s+", " ", MARKER_RE.sub(" ", text or "")).strip()


def page_texts(source):
    return [(p.get("page"), str(p.get("text") or "")) for p in source.get("pages") or []]


def find_source(citation, sources, references):
    key = str(citation.get("key") or "").strip()
    raw = str(citation.get("raw") or "").strip()
    candidates = [key, raw.strip("[]()")]
    # exact source_id / metadata key
    for cand in candidates:
        if not cand:
            continue
        cl = cand.lower()
        for src in sources:
            sid = str(src.get("source_id") or "").lower()
            meta = src.get("metadata") or {}
            if cl == sid or cl == str(meta.get("key") or "").lower():
                return src, "source_id_match"
    # @key or bracket key against manuscript reference entries
    for cand in candidates:
        for ref in references or []:
            if str(ref.get("key") or "").lower() == cand.lower():
                for src in sources:
                    if str(src.get("source_id") or "").lower() == str(ref.get("key") or "").lower():
                        return src, "reference_key_match"
    # author-year fallback: only if surname AND year both appear in metadata/title
    m = re.search(r"([A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\-]{1,30}).*?(\d{4})", key)
    if m:
        surname, year = m.group(1).lower(), m.group(2)
        for src in sources:
            blob = " ".join(str(x) for x in [
                src.get("title"), src.get("authors"), src.get("year"),
                (src.get("metadata") or {}).get("reference_entry")
            ] if x).lower()
            if surname in blob and year in blob:
                return src, "author_year_match"
    return None, "no_source_match"


def find_quote(quote, source):
    """Return list of (page, sentence) where normalized loose quote occurs.

    If the exact quote spans a page boundary, pages covered by the normalized
    concatenation are returned instead of reporting a false quote_mismatch.
    """
    if not quote:
        return []
    nq = C.norm_loose(quote)
    if not nq:
        return []
    pages = page_texts(source)
    hits = []
    for page, text in pages:
        if nq in C.norm_loose(text):
            hits.append((page, quote))
        else:
            for s in C.split_sentences(text):
                if nq in C.norm_loose(s["text"]):
                    hits.append((page, s["text"].strip()))
    if hits:
        return hits
    chunks, bounds, pos = [], [], 0
    for page, text in pages:
        nt = C.norm_loose(text)
        chunks.append(nt)
        bounds.append((pos, pos + len(nt), page))
        pos += len(nt)
    joined = "".join(chunks)
    idx = joined.find(nq)
    if idx >= 0:
        end = idx + len(nq)
        span = [p for a, b, p in bounds if not (b <= idx or a >= end)]
        if span:
            return [(p, quote) for p in span]
    return []


def best_sentence(claim_text, source):
    best = (0.0, None, None, None)
    for page, text in page_texts(source):
        for idx, s in enumerate(C.split_sentences(text)):
            sc = C.similarity(claim_text, s["text"])
            if sc > best[0]:
                best = (sc, page, s["text"].strip(), idx)
    return best


def number_present(num, text):
    n = re.sub(r"[\s%％]", "", str(num)).lower()
    t = re.sub(r"[\s%％]", "", (text or "")).lower()
    if not n:
        return True
    if n in t:
        return True
    # allow 25% in claim to be "25 %" or "25 percent" (only report exact token match)
    try:
        if n.endswith("%") and n[:-1] + "percent" in t:
            return True
    except Exception:
        pass
    return False


def make_finding(idx, claim, citation, source, match_how):
    cited_page = citation.get("page")
    explicit_quote = claim.get("quote") or citation.get("quote")
    claim_text = claim.get("text") or ""
    base = {
        "finding_id": "F%d" % idx,
        "claim_id": claim.get("claim_id"),
        "claim": claim_text,
        "claim_locator": claim.get("locator"),
        "citation": citation.get("raw"),
        "source": None,
        "source_id": None,
        "source_title": None,
        "page": cited_page,
        "quote": explicit_quote,
        "verdict": "not_verified",
        "issue_type": "no_citation",
        "severity": "medium",
        "evidence": {"rule": "unmatched"},
        "suggestion": "",
    }
    if source is None:
        if not citation.get("key") and not citation.get("raw"):
            base.update({
                "source": None,
                "verdict": "not_verified",
                "issue_type": "no_citation",
                "severity": "medium",
                "evidence": {"rule": "claim has no citation marker", "source_found": False,
                             "match_how": match_how},
                "suggestion": "为该论断补充可核查的引用，或将其明确标为作者推断。",
            })
            return base
        base.update({
            "source": citation.get("key") or citation.get("raw"),
            "source_id": None,
            "verdict": "not_verified",
            "issue_type": "fabricated_citation",
            "severity": "high",
            "evidence": {
                "rule": "cited source key not found in input library or manuscript reference list",
                "source_found": False,
                "citation_key": citation.get("key"),
                "match_how": match_how,
            },
            "suggestion": "删去该引用或替换为资料库中可核验的来源；不要把不存在的文献写成已发表证据。",
        })
        return base
    base["source"] = source.get("source_id") or citation.get("key")
    base["source_id"] = source.get("source_id")
    base["source_title"] = source.get("title")
    base["evidence"].update({
        "source_path": source.get("path"),
        "source_sha256": source.get("sha256"),
        "source_found": True,
        "match_how": match_how,
        "full_text_available": source.get("full_text_available"),
    })
    if not source.get("full_text_available"):
        base.update({
            "verdict": "not_verified",
            "issue_type": "source_text_missing",
            "severity": "medium",
            "evidence": dict(base["evidence"], rule="source has metadata only; no full text to verify"),
            "suggestion": "补充该来源的可检索全文/页码后再判断；当前只能标记 not_verified。",
        })
        return base

    # 1) explicit quote path
    if explicit_quote:
        hits = find_quote(explicit_quote, source)
        base["quote"] = explicit_quote
        if not hits:
            base.update({
                "verdict": "not_supported",
                "issue_type": "quote_mismatch",
                "severity": "high",
                "evidence": dict(base["evidence"], rule="quoted text not found in cited source",
                                 quote_found=False, quote_checked=explicit_quote),
                "suggestion": "核对逐字引文与来源原文；当前引用文本在来源中找不到。",
            })
            return base
        hit_pages = sorted(set(p for p, _ in hits))
        actual_page = hit_pages[0]
        base["page"] = cited_page if cited_page is not None else actual_page
        base["evidence"].update({"matched_page": actual_page, "matched_quote": hits[0][1],
                                 "quote_found": True, "quote_checked": explicit_quote,
                                 "matched_pages": hit_pages})
        if cited_page is not None and int(cited_page) not in hit_pages:
            base.update({
                "verdict": "partially_supported",
                "issue_type": "page_mismatch",
                "severity": "medium",
                "evidence": dict(base["evidence"], rule="quote found on a different page than cited",
                                 cited_page=cited_page, actual_page=actual_page),
                "suggestion": "把页码改为实际出现该引文的页码（%s），或更换为正确页的引文。" % actual_page,
            })
            return base
        # quote found on cited page; still check numbers in claim
        nums = C.numbers_with_units(clean_claim_text(claim_text))
        missing = [n for n in nums if not number_present(n, " ".join(
            str(p.get("text") or "") for p in source.get("pages") or []))]
        base["evidence"]["numbers_claimed"] = nums
        base["evidence"]["numbers_missing"] = missing
        if missing:
            base.update({
                "verdict": "partially_supported",
                "issue_type": "numeric_missing",
                "severity": "high",
                "evidence": dict(base["evidence"], rule="quote found but numeric token not in source"),
                "suggestion": "核对数字/单位是否真的出现在被引来源中；缺少的数字不应由引用支撑。",
            })
            return base
        base.update({
            "verdict": "supported",
            "issue_type": "none",
            "severity": "none",
            "evidence": dict(base["evidence"], rule="exact quote found on cited page and numbers present"),
            "suggestion": "无需修改；保留页码与定位信息。",
        })
        return base

    # 2) sentence-support path
    score, spage, squote, sidx = best_sentence(clean_claim_text(claim_text), source)
    nums = C.numbers_with_units(clean_claim_text(claim_text))
    missing = [n for n in nums if not number_present(n, squote or "")]
    base["quote"] = squote
    base["page"] = cited_page if cited_page is not None else spage
    base["evidence"].update({
        "matched_page": spage, "matched_quote": squote,
        "support_score": round(score, 4), "numbers_claimed": nums,
        "numbers_missing": missing,
        "sentence_index": sidx,
    })
    if cited_page is not None and spage is not None and int(cited_page) != int(spage):
        base.update({
            "verdict": "partially_supported",
            "issue_type": "page_mismatch",
            "severity": "medium",
            "evidence": dict(base["evidence"], rule="best supporting sentence is on a different page",
                             cited_page=cited_page, actual_page=spage),
            "suggestion": "核对并更正页码；当前最佳支撑句位于第 %s 页。" % spage,
        })
        return base
    if score >= SUPPORT_THRESHOLD and not missing:
        base.update({
            "verdict": "supported",
            "issue_type": "none",
            "severity": "none",
            "evidence": dict(base["evidence"], rule="lexical support >= threshold and numbers present"),
            "suggestion": "无需修改；建议补上页码/段落定位以方便复核。",
        })
    elif score >= PARTIAL_THRESHOLD or score >= SUPPORT_THRESHOLD:
        issue = "numeric_missing" if missing else "weak_support"
        base.update({
            "verdict": "partially_supported",
            "issue_type": issue,
            "severity": "medium" if issue == "weak_support" else "high",
            "evidence": dict(base["evidence"], rule="partial support or missing numeric token"),
            "suggestion": ("核对数字/单位是否出现在来源中。" if missing else
                           "引用只给出部分支持；收窄论断或换成直接证据句。"),
        })
    else:
        base.update({
            "verdict": "not_supported",
            "issue_type": "unsupported_claim",
            "severity": "high",
            "evidence": dict(base["evidence"], rule="best lexical support below partial threshold"),
            "suggestion": "该来源不足以支持此论断；补充直接证据或改写论断。",
        })
    return base


def aggregate_claims(materials, findings):
    by_claim = {}
    for f in findings:
        by_claim.setdefault(f["claim_id"], []).append(f)
    claims_out = []
    for c in materials.get("manuscript", {}).get("claims", []):
        fs = by_claim.get(c["claim_id"], [])
        if not c.get("citations"):
            verdict, issue, sev = "not_verified", "no_citation", "medium"
        else:
            verdicts = [f["verdict"] for f in fs]
            issues = [f["issue_type"] for f in fs if f["issue_type"] != "none"]
            if verdicts and all(v == "supported" for v in verdicts):
                verdict, issue, sev = "supported", "none", "none"
            elif any(v in ("supported", "partially_supported") for v in verdicts):
                verdict = "partially_supported"
                issue = issues[0] if issues else "weak_support"
                sev = max([f["severity"] for f in fs],
                          key=lambda x: {"none": 0, "low": 1, "medium": 2, "high": 3}.get(x, 0))
            elif any(v == "not_supported" for v in verdicts):
                verdict = "not_supported"
                issue = issues[0] if issues else "unsupported_claim"
                sev = "high"
            else:
                verdict = "not_verified"
                issue = issues[0] if issues else "not_verified"
                sev = max([f["severity"] for f in fs],
                          key=lambda x: {"none": 0, "low": 1, "medium": 2, "high": 3}.get(x, 0))
        fs = by_claim.get(c["claim_id"], [])
        cats = []
        for f in fs:
            for cat in f.get("categories") or []:
                if cat not in cats:
                    cats.append(cat)
        if not cats and (c.get("categories") or c.get("category")):
            cats = normalize_categories(c.get("categories") or c.get("category"))
        if not cats:
            cats = ["citation_support" if c.get("citations") else "fact_check"]
        suggestion = ""
        for f in fs:
            if f.get("verdict") != "supported" and f.get("suggestion"):
                suggestion = f.get("suggestion")
                break
        if not suggestion:
            suggestion = "无需修改；保留页码与定位信息。" if fs else "为该论断补充可核查的引用，或将其明确标为作者推断。"
        claims_out.append({
            "claim_id": c["claim_id"], "claim": c.get("text"),
            "original_text": c.get("text"),
            "location": c.get("locator"),
            "locator": c.get("locator"),
            "citations": c.get("citations") or [],
            "verdict": verdict, "issue_type": issue, "severity": sev,
            "suggestion": suggestion,
            "category": cats[0] if cats else "citation_support",
            "categories": cats,
            "citation_exists": bool(fs and any(f.get("citation_exists") for f in fs)),
            "citation_supports": bool(fs and all(f.get("citation_supports") for f in fs)),
            "finding_ids": [f["finding_id"] for f in fs],
        })
    return claims_out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    materials = C.read_json(os.path.join(work, "materials.json"))
    if not isinstance(materials, dict):
        print("cite_verify: missing materials.json; run cite_prep.py first", file=sys.stderr)
        return 2
    sources = materials.get("sources") or []
    refs = materials.get("manuscript", {}).get("references") or []
    claims = materials.get("manuscript", {}).get("claims") or []
    findings = []
    fid = 0
    for claim in claims:
        citations = claim.get("citations") or []
        if not citations:
            fid += 1
            f = make_finding(fid, claim, {"raw": None, "key": None}, None, "no_citation")
            findings.append(annotate_finding(f, claim, None))
            continue
        for cit in citations:
            src, how = find_source(cit, sources, refs)
            fid += 1
            f = make_finding(fid, claim, cit, src, how)
            findings.append(annotate_finding(f, claim, src))
    claims_out = aggregate_claims(materials, findings)
    verdict_counts = {}
    issue_counts = {}
    category_counts = {k: 0 for k in CATEGORIES}
    for f in findings:
        verdict_counts[f["verdict"]] = verdict_counts.get(f["verdict"], 0) + 1
        issue_counts[f["issue_type"]] = issue_counts.get(f["issue_type"], 0) + 1
        for cat in f.get("categories") or [f.get("category")]:
            if cat in category_counts:
                category_counts[cat] += 1
    checklist = {
        "case_id": materials.get("case_id"),
        "findings": findings,
        "claims": claims_out,
        "summary": {
            "n_claims": len(claims), "n_findings": len(findings),
            "verdict_counts": verdict_counts, "issue_counts": issue_counts,
            "n_fabricated_citations": issue_counts.get("fabricated_citation", 0),
            "n_page_mismatch": issue_counts.get("page_mismatch", 0),
            "n_not_verified": sum(1 for f in findings if f["verdict"] == "not_verified"),
            "category_counts": category_counts,
            "categories": CATEGORIES,
            "citation_exists_vs_supports": {
                "exists_true": sum(1 for f in findings if f.get("citation_exists")),
                "exists_false": sum(1 for f in findings if not f.get("citation_exists")),
                "supports_true": sum(1 for f in findings if f.get("citation_supports")),
                "supports_false": sum(1 for f in findings if not f.get("citation_supports")),
            },
        },
        "sources": [{
            "source_id": s.get("source_id"), "title": s.get("title"),
            "path": s.get("path"), "sha256": s.get("sha256"),
            "pages": len(s.get("pages") or []),
            "full_text_available": s.get("full_text_available"),
        } for s in sources],
        "thresholds": {"support": SUPPORT_THRESHOLD, "partial": PARTIAL_THRESHOLD},
    }
    C.write_json(os.path.join(work, "checklist.json"), checklist)
    print("cite_verify: %d claims, %d findings, fabricated=%d page_mismatch=%d" % (
        len(claims), len(findings), issue_counts.get("fabricated_citation", 0),
        issue_counts.get("page_mismatch", 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
