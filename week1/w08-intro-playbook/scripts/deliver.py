#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""deliver.py — put the six artifacts into result.json as CONTENT, then verify them.

    python scripts/deliver.py --case /input/case.json --work /app/work --out /app/output
    python scripts/deliver.py ... --answers /app/work/answers.json

Contract fields carry what the reader needs to see (text, rows, metadata), never a file name.
Two statuses are reported separately and honestly:

    writing_status  ok | partial | failed     — did the writing pipeline run
    case_status     complete | incomplete | blocked | failed — did verification pass

`case_status = complete` is only written when every hard check passes. A judgement field
(`review`, `critique`, `summary`, ...) with no answer makes the case `blocked` and exits 2,
because a missing judgement is not the same thing as an empty section.

Exit codes: 0 delivered, 1 delivered with a soft failure, 2 blocked or failed.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_intro import CITE_RE, SECTIONS, norm, read_text  # noqa: E402

CASE_FILES = ("introduction.md", "introduction.txt")
CLAIM_FILES = ("claims.json", "claims.jsonl")
GROUP_FILES = ("groups.json", "groups.jsonl")
GAP_FILES = ("gaps.json", "gaps.jsonl")
CONTRIB_FILES = ("contributions.json", "contributions.jsonl")
CMAP_FILES = ("citation_map.json",)
CHECK_FILES = ("check.json",)
REVIEW_FILES = ("review.md", "review.txt")

EXACT = {
    "introduction": "introduction", "intro": "introduction", "related_work": "groups",
    "relatedwork": "groups", "related-works": "groups", "claims": "claims",
    "claim_table": "claims", "contributions": "contributions", "contribution": "contributions",
    "groups": "groups", "grouping": "groups", "gaps": "gaps", "gap": "gaps",
    "citation_map": "citation_map", "citations": "citation_map", "references": "citation_map",
    "bibliography_map": "citation_map", "check": "check", "check_report": "check",
    "verification": "verification", "review": "review", "self_review": "review",
    "notes": "review", "report": "review",
}
JUDGEMENT_RE = ("answer", "question", "qa", "verdict", "judge", "explain", "why", "reason",
                "rationale", "summary", "summarize", "conclusion", "critique", "comment",
                "assessment", "note", "opinion", "recommend")

ITEM_FILES = {"claims": CLAIM_FILES, "contributions": CONTRIB_FILES,
              "groups": GROUP_FILES, "gaps": GAP_FILES}

HARD = ("case_readable", "introduction_sections", "claims_have_evidence",
        "evidence_quote_verbatim", "citations_resolve", "groups_comparative",
        "gaps_cited", "contributions_anchored", "required_fields_present")


def find(work, names):
    for name in names:
        path = os.path.join(work, name)
        if os.path.exists(path):
            return path
    return None


def load_any(path, default=None):
    """JSON array, JSON object or JSONL — all three shapes appear in the wild."""
    if not path or not os.path.exists(path):
        return default
    text = read_text(path)
    if not text.strip():
        return default
    try:
        return json.loads(text)
    except ValueError:
        pass
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows or default


def rows_of(data, keys=()):
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in tuple(keys) + ("items", "records", "rows", "entries", "list"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
    return []


def resolve_key(key, work):
    low = str(key or "").lower()
    if low in EXACT:
        return EXACT[low]
    if any(tok in low for tok in JUDGEMENT_RE):
        return "review"
    for cand in EXACT:
        if cand in low or low in cand:
            return EXACT[cand]
    return low


def content_for(kind, work):
    if kind == "introduction":
        path = find(work, CASE_FILES)
        if not path:
            return None
        text = read_text(path)
        sections, current = [], None
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                if current:
                    sections.append(current)
                current = {"heading": stripped.lstrip("# ").strip(), "lines": []}
            elif current is not None:
                current["lines"].append(line)
        if current:
            sections.append(current)
        out = []
        for sec in sections:
            body = "\n".join(sec["lines"]).strip()
            out.append({"heading": sec["heading"], "chars": len(body), "text": body})
        return {"path": os.path.basename(path), "chars": len(text),
                "sections": out, "text": text}
    if kind in ("claims", "contributions", "groups", "gaps"):
        names = {"claims": CLAIM_FILES, "contributions": CONTRIB_FILES,
                 "groups": GROUP_FILES, "gaps": GAP_FILES}[kind]
        data = load_any(find(work, names), None)
        items = rows_of(data, (kind,))
        if data is None:
            return None
        return {"count": len(items), "items": items}
    if kind == "citation_map":
        data = load_any(find(work, CMAP_FILES), None)
        if data is None:
            return None
        by_key = data.get("by_key") if isinstance(data, dict) else None
        if not isinstance(by_key, dict):
            by_key = {}
            for rec in rows_of(data, ("entries", "citations")):
                key = rec.get("key") or rec.get("citation_key") or rec.get("id")
                if key:
                    by_key[str(key)] = rec
        return {"count": len(by_key), "by_key": by_key}
    if kind == "check":
        data = load_any(find(work, CHECK_FILES), None)
        if data is None:
            return None
        return {"status": data.get("status"), "metrics": data.get("metrics") or {},
                "issues": data.get("issues") or [], "unresolved": data.get("unresolved") or []}
    if kind in ("review", "verification"):
        path = find(work, REVIEW_FILES)
        if not path:
            return None
        text = read_text(path)
        return {"path": os.path.basename(path), "chars": len(text), "text": text}
    path = find(work, (kind + ".json", kind + ".jsonl", kind + ".md"))
    if not path:
        return None
    if path.endswith(".md"):
        text = read_text(path)
        return {"path": os.path.basename(path), "chars": len(text), "text": text}
    return load_any(path, None)


def evidence_of(rec):
    ev = rec.get("evidence") or rec.get("sources") or rec.get("source")
    if isinstance(ev, dict):
        ev = [ev]
    if isinstance(ev, str):
        ev = [{"quote": ev}]
    return ev or []


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deliver the introduction artifacts as content, then verify.")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--answers", default=None, help="JSON file with judgement-field answers")
    ap.add_argument("--json", default=None, help="write the verification report here")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.out):
        print(json.dumps({"status": "failed", "reason": "out_dir_missing", "detail": args.out},
                         ensure_ascii=False))
        return 2
    case_view = load_any(os.path.join(args.work, "case_view.json"), None)
    if case_view is None:
        for cand in ("case.json", os.path.join("..", "input", "case.json")):
            path = os.path.join(args.work, cand)
            if os.path.exists(path):
                case_view = load_any(path, {})
                break
    # Quoting happens against the raw material when it is available; facts.md carries
    # line numbers and would make every verbatim check fail for the wrong reason.
    raw_material = read_text(os.path.join(args.work, "material.txt"))
    facts = raw_material or read_text(os.path.join(args.work, "facts.md"))
    material = norm(facts)
    bib = load_any(os.path.join(args.work, "bibliography.json"), {"entries": []})
    traceable = material + norm(json.dumps(bib, ensure_ascii=False))
    answers = load_any(args.answers, {}) if args.answers else {}
    answers = answers.get("answers", answers) if isinstance(answers, dict) else {}

    checks, missing_information = [], []
    delivered, kinds = {}, {}

    def add(name, ok, detail, hard=True):
        checks.append({"name": name, "ok": bool(ok), "hard": bool(hard), "detail": detail})
        return bool(ok)

    add("case_readable", case_view is not None and bool(case_view.get("case_id")),
        "case_view.json %s" % ("ok" if case_view else "missing — run prepare_case.py first"))

    contract = (case_view or {}).get("contract") or {}
    judgement_missing, optional_absent = [], []
    for key, spec in (contract.items() if isinstance(contract, dict) else []):
        kind = resolve_key(key, args.work)
        is_required = not isinstance(spec, dict) or spec.get("required", True)
        value = answers.get(key) if key in answers else None
        if value is None:
            value = answers.get(kind)
        if value is not None:
            delivered[key] = value
            kinds[key] = kind
            continue
        got = content_for(kind, args.work)
        if got is None and any(tok in str(key).lower() for tok in JUDGEMENT_RE):
            if is_required:
                judgement_missing.append(str(key))
            else:
                optional_absent.append(str(key))
            continue
        if got is None:
            (missing_information if is_required else optional_absent).append(
                {"field": key, "kind": kind, "reason": "no_artifact_maps_to_field"})
            continue
        delivered[key] = got
        kinds[key] = kind

    for key in ("introduction", "claims", "contributions", "groups", "gaps", "citation_map", "check"):
        if key in delivered:
            continue
        got = content_for(key, args.work)
        if got is not None:
            delivered[key] = got
            kinds[key] = key

    required = [str(k) for k, v in (contract.items() if isinstance(contract, dict) else [])
                if not isinstance(v, dict) or v.get("required", True)]
    have = [k for k in required if k in delivered]
    add("required_fields_present", not judgement_missing and len(have) == len(required),
        "delivered %d/%d required fields%s%s"
        % (len(have), len(required),
           ("; unanswered judgement fields: " + ", ".join(judgement_missing)) if judgement_missing else "",
           ("; optional not produced: " + ", ".join(str(o) for o in optional_absent)) if optional_absent else ""))

    intro = delivered.get("introduction") or content_for("introduction", args.work) or {}
    intro_text = intro.get("text", "")
    low = intro_text.lower()
    missing_sections = [name for name, keys in SECTIONS if not any(k in low for k in keys)]
    add("introduction_sections", bool(intro_text.strip()) and not missing_sections,
        "missing sections: %s" % (", ".join(missing_sections) or "none"))

    def items_of(kind):
        """Rows for a check: from the delivered contract field, else straight from --work."""
        got = delivered.get(kind)
        if isinstance(got, dict) and isinstance(got.get("items"), list):
            return got["items"]
        data = load_any(find(args.work, ITEM_FILES[kind]), None)
        return rows_of(data, (kind,))

    claims = delivered.get("claims") or {}
    claim_items = items_of("claims")
    no_evidence = [str(c.get("claim_id") or c.get("id") or "?") for c in claim_items
                   if not evidence_of(c)]
    add("claims_have_evidence", bool(claim_items) and not no_evidence,
        "%d claims; without evidence: %s" % (len(claim_items), ", ".join(no_evidence[:8]) or "none"))

    bad_quotes = []
    for rec in claim_items:
        cid = str(rec.get("claim_id") or rec.get("id") or "?")
        for ev in evidence_of(rec):
            quote = str((ev or {}).get("quote") or (ev or {}).get("text") or "").strip()
            if not quote:
                bad_quotes.append(cid + ":empty_quote")
            elif material and norm(quote) not in material:
                bad_quotes.append(cid + ":quote_not_in_material")
    add("evidence_quote_verbatim", not bad_quotes,
        "%d offending quotes%s" % (len(bad_quotes), (": " + "; ".join(bad_quotes[:6])) if bad_quotes else ""))

    cmap = delivered.get("citation_map") or {}
    by_key = cmap.get("by_key") or {}
    unresolved = []
    for marker in CITE_RE.findall(intro_text):
        raw = marker[1] or marker[2] or ""
        for part in [p.strip() for p in raw.replace(";", ",").split(",") if p.strip()]:
            if part.isdigit() or part.startswith("n:"):
                continue
            if part not in by_key:
                unresolved.append(part)
    add("citations_resolve", not unresolved and bool(by_key),
        "%d unresolved%s; citation_map has %d keys"
        % (len(set(unresolved)), (": " + ", ".join(sorted(set(unresolved))[:8])) if unresolved else "",
           len(by_key)))

    groups = items_of("groups")
    weak_groups = []
    for g in groups:
        if not str(g.get("dimension") or g.get("dim") or "").strip() \
                or not str(g.get("compare_on") or g.get("comparison") or "").strip() \
                or not (g.get("members") or g.get("refs")):
            weak_groups.append(str(g.get("id") or g.get("dimension") or "?"))
    add("groups_comparative", bool(groups) and not weak_groups,
        "%d groups; incomplete: %s" % (len(groups), ", ".join(weak_groups[:8]) or "none"))

    gaps = items_of("gaps")
    uncited_gaps = []
    for g in gaps:
        refs = g.get("from_refs") or g.get("refs") or g.get("sources") or []
        if isinstance(refs, dict):
            refs = list(refs.keys())
        if not refs:
            uncited_gaps.append(str(g.get("id") or g.get("gap") or "?")[:40])
    add("gaps_cited", bool(gaps) and not uncited_gaps,
        "%d gaps; without from_refs: %s" % (len(gaps), ", ".join(uncited_gaps[:6]) or "none"))

    contribs = items_of("contributions")
    unanchored = [str(c.get("id") or c.get("contrib_id") or c.get("contribution") or "?")[:40]
                  for c in contribs
                  if not (c.get("anchors") or c.get("anchor") or c.get("evidence"))]
    add("contributions_anchored", bool(contribs) and not unanchored,
        "%d contributions; unanchored: %s" % (len(contribs), ", ".join(unanchored[:6]) or "none"))

    import re as _re
    # Compare digit runs after the same punctuation stripping the corpus went through,
    # otherwise "23.5" can never match the normalized "235" in the material.
    nums = set(n.replace(".", "").replace(",", "") for n in _re.findall(r"\d+(?:[.,]\d+)?", intro_text))
    stray = sorted(n for n in nums if len(n) > 1 and traceable and n not in traceable)
    add("numbers_traceable", not stray,
        "numbers not found in material or bibliography: %s" % (", ".join(stray[:8]) or "none"),
        hard=False)

    if missing_information or judgement_missing:
        declared = bool(answers.get("missing_information")) or bool(
            (load_any(os.path.join(args.work, "missing.json"), {}) or {}).get("items"))
        add("missing_declared", declared,
            "missing: %s" % json.dumps(missing_information + [{"field": j,
                "reason": "question_not_answered"} for j in judgement_missing], ensure_ascii=False)[:400],
            hard=False)

    hard_failed = [c["name"] for c in checks if c["hard"] and not c["ok"]]
    soft_failed = [c["name"] for c in checks if not c["hard"] and not c["ok"]]
    prep = load_any(os.path.join(args.work, "prep.json"), {}) or {}
    material_ok = bool((prep.get("material_chars") or 0) > 0) or bool(material)
    if judgement_missing:
        case_status = "blocked"
    elif not material_ok and case_view is None:
        case_status = "failed"
    elif hard_failed:
        case_status = "incomplete"
    else:
        case_status = "complete"
    writing_status = "ok" if (intro_text.strip() and not hard_failed) else (
        "partial" if intro_text.strip() else "failed")

    verification = {
        "schema": "intro-delivery/1.0",
        "case_id": (case_view or {}).get("case_id"),
        "checks": checks,
        "passed": sum(1 for c in checks if c["ok"]),
        "total": len(checks),
        "hard_failed": hard_failed,
        "soft_failed": soft_failed,
        "status": "ok" if not hard_failed else "fail",
    }

    result = {
        "schema": "intro-result/1.0",
        "case_id": (case_view or {}).get("case_id"),
        "writing_status": writing_status,
        "case_status": case_status,
        "primary_result": {k: v for k, v in delivered.items()},
        "verification": verification,
        "missing_information": missing_information + [
            {"field": j, "reason": "question_not_answered"} for j in judgement_missing],
        "optional_absent": [str(o) for o in optional_absent],
        "evidence": [{"field": k, "source": v.get("path") if isinstance(v, dict) else None}
                     for k, v in delivered.items()],
        "uncertainty": [
            "No online check of DOI existence or of claims made outside the supplied material.",
            "Which sentence needs a citation is a scholarly judgement, not a mechanical one.",
        ],
        "material_chars": prep.get("material_chars"),
        "bibliography_entries": (bib or {}).get("count"),
    }
    for key, value in delivered.items():
        result[key] = value

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "verification.json"), "w", encoding="utf-8") as fh:
        json.dump(verification, fh, ensure_ascii=False, indent=2)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(verification, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"writing_status": writing_status, "case_status": case_status,
                      "checks_passed": verification["passed"], "checks_total": verification["total"],
                      "hard_failed": hard_failed, "soft_failed": soft_failed,
                      "contract_fields": len(delivered)}, ensure_ascii=False))
    if case_status in ("blocked", "failed"):
        return 2
    return 0 if not hard_failed else 1


if __name__ == "__main__":
    sys.exit(main())
