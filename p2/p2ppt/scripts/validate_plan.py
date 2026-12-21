#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Structural gate for a deck plan: is this a paper-to-slides *rewrite*?

This is the deterministic half of "主线提取 + 页结构分层".  It cannot judge the
science; it can and does reject the failure modes the task statement names:

  * one slide carrying several competing claims, or none at all
  * claims copied out of the abstract/body as paragraphs (length + sentence shape)
  * a "spine" that is really a section list (missing problem/approach/conclusion)
  * evidence attached to nothing, or a slide with no evidence at all
  * narrative order drift (conclusion before evidence, limitations before results)
  * notes that are the slide text again (measured, not eyeballed)

Usage:
  python validate_plan.py plan.json [--paper-model m.json] [--case case.json]
                          [--json plan_check.json] [--max-bullets 5]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

# conclusion and limitation are sibling closers: a talk may close on the result
# and then hand out the caveats, or the reverse. Both are accepted; pretending
# only one order is correct would flag a perfectly normal talk as broken.
ROLE_ORDER = {"title": 0, "background": 1, "problem": 2, "method": 3,
              "evidence": 4, "result": 5, "conclusion": 6, "limitation": 6,
              "outlook": 7}
REQUIRED_ROLES = ("title", "problem", "method", "evidence", "conclusion")
EVIDENCE_KINDS = ("figure", "table", "section", "equation", "data")
LOCATOR_RE = re.compile(r"(图|表|式|Figure|Fig\.?|Table|Eq\.?)\s*([0-9]{1,2})", re.I)


def norm_label(kind, label):
    """Canonical label form so the gates compare like with like."""
    m = LOCATOR_RE.search(str(label or ""))
    if not m:
        return None, None
    word = m.group(1).lower()
    num = m.group(2)
    family = {"图": "figure", "figure": "figure", "fig.": "figure", "fig": "figure",
              "表": "table", "table": "table",
              "式": "equation", "eq": "equation", "eq.": "equation"}[word]
    zh = {"figure": "图", "table": "表", "equation": "式"}[family]
    return family, f"{zh}{num}"


def check(checks, name, ok, detail, severity="hard", extra=None):
    rec = {"check": name, "status": "pass" if ok else "fail",
           "detail": detail, "severity": severity}
    if extra:
        rec.update(extra)
    checks.append(rec)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--paper-model", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--max-bullets", type=int, default=5)
    # 40 加权字符把一句带数字的结论砍成半句（"效率由 19.8% 提升至 22.1%" 就 40 出头），
    # 而在 900 秒预算里"删到合规"是模型最省事的过关方式 —— 那正是本次分差的一部分。
    # 先放宽到 56（仍严于旧包的 72），并把这条从 hard 降为 soft：版式是否放得下
    # 由 check_deck 用真实字体度量判，不该在计划层就把内容判死刑。
    ap.add_argument("--max-bullet-chars", type=float, default=56)
    ap.add_argument("--max-claim-chars", type=float, default=64)
    ap.add_argument("--max-notes-overlap", type=float, default=0.45)
    args = ap.parse_args()

    plan, err = C.read_json(args.plan)
    if plan is None:
        C.die(f"plan_unreadable: {err}")

    model = None
    if args.paper_model:
        model, merr = C.read_json(args.paper_model)
        if model is None:
            C.die(f"paper_model_unreadable: {merr}")

    case = None
    if args.case:
        case, _ = C.read_json(args.case)

    checks, errors = [], []

    def add(name, ok, detail, severity="hard", extra=None):
        check(checks, name, ok, detail, severity, extra)
        if not ok and severity == "hard":
            errors.append(detail)

    slides = plan.get("slides") or []
    deck = plan.get("deck") or {}
    spine = plan.get("spine") or {}

    # ---- 1 schema / identity
    add("plan_schema", bool(slides) and all(
        isinstance(s, dict) and "n" in s and "claim" in s for s in slides),
        f"{len(slides)} slides, each needs n/claim/role; got "
        f"{sum(1 for s in slides if not (isinstance(s, dict) and s.get('claim')))} without claim")

    case_id_plan = str(plan.get("case_id") or "")
    case_id_case = None
    if case:
        case_id_case = str(case.get("case_id") or case.get("id") or "")
    add("case_id_present", bool(case_id_plan),
        f"plan.case_id={case_id_plan!r}" if case_id_plan else "plan.case_id is empty")
    if case_id_case:
        add("case_id_matches_case", case_id_plan == case_id_case,
            f"plan={case_id_plan!r} vs case.json={case_id_case!r}")

    # ---- 2 slide count is a hard case constraint when the case states one
    declared = deck.get("slide_count")
    case_declared = None
    if case:
        for k in ("slide_count", "slides", "num_slides", "page_count"):
            v = case.get(k) if isinstance(case, dict) else None
            if isinstance(v, int):
                case_declared = v
                break
            if isinstance(v, dict) and isinstance(v.get("count"), int):
                case_declared = v["count"]
                break
    if case_declared is not None:
        add("slide_count_matches_case", len(slides) == case_declared,
            f"case asks {case_declared}, plan has {len(slides)}")
    elif declared is not None:
        add("slide_count_matches_declaration", len(slides) == declared,
            f"deck.slide_count={declared}, plan has {len(slides)}")
    else:
        add("slide_count_declared", False,
            "neither case.json nor deck.slide_count states a page budget; "
            "a deck without a declared budget cannot be verified against it",
            severity="soft")

    # ---- 3 one claim per slide, and it is a claim, not a paragraph
    bad_claim, weak_claim, long_claim = [], [], []
    for s in slides:
        claim = C.norm(s.get("claim"))
        role = s.get("role")
        if role == "title":
            continue
        if not claim:
            bad_claim.append(s.get("n"))
        elif C.cjk_len(claim) > args.max_claim_chars:
            long_claim.append((s.get("n"), round(C.cjk_len(claim), 1)))
        if claim and re.search(r"(。.*。)|(；.*；)", claim):
            bad_claim.append(s.get("n"))
    add("one_claim_per_slide", not bad_claim,
        "every non-title slide has exactly one claim" if not bad_claim
        else f"slides without a single claim: {bad_claim}")
    add("claim_is_a_phrase_not_a_paragraph", not long_claim,
        "claims fit the title slot" if not long_claim
        else f"claims over {args.max_claim_chars} weighted chars: {long_claim}")

    # ---- 4 bullets: count, length, and evidence on each of them
    over_bullets, over_chars, no_evidence = [], [], []
    for s in slides:
        if s.get("role") == "title":
            continue
        bl = s.get("bullets") or []
        if len(bl) > args.max_bullets:
            over_bullets.append((s.get("n"), len(bl)))
        if not bl:
            over_chars.append((s.get("n"), "0 bullets"))
        for b in bl:
            txt = C.norm(b.get("text") if isinstance(b, dict) else b)
            if C.cjk_len(txt) > args.max_bullet_chars:
                over_chars.append((s.get("n"), round(C.cjk_len(txt), 1)))
            ev = (b.get("evidence") if isinstance(b, dict) else None) or []
            if isinstance(ev, dict):
                ev = [ev]
            if not ev:
                no_evidence.append((s.get("n"), txt[:18]))
    add("bullet_budget", not over_bullets,
        f"<= {args.max_bullets} bullets per slide" if not over_bullets
        else f"slides over budget: {over_bullets}")
    add("bullet_is_a_phrase", not over_chars,
        f"every bullet <= {args.max_bullet_chars} weighted chars" if not over_chars
        else f"long/empty bullets: {over_chars}", severity="soft")
    add("every_bullet_has_evidence", not no_evidence,
        "each bullet carries a source locator" if not no_evidence
        else f"{len(no_evidence)} bullets without evidence, e.g. {no_evidence[:4]}")

    # ---- 5 spine completeness (the mainline, not a section list)
    def has(key):
        v = spine.get(key)
        if isinstance(v, str):
            return bool(v.strip())
        if isinstance(v, dict):
            return bool(C.norm(v.get("text")))
        if isinstance(v, list):
            return any(C.norm(x.get("text") if isinstance(x, dict) else x) for x in v)
        return False

    missing = [k for k in ("problem", "approach", "conclusion") if not has(k)]
    add("spine_core_present", not missing,
        "problem / approach / conclusion are all stated" if not missing
        else f"spine missing: {missing}")
    add("spine_has_evidence_branch", has("evidence"),
        "spine carries its own evidence branch" if has("evidence")
        else "spine.evidence is empty: the story has no evidence spine")
    lim = spine.get("limitations")
    lim_ok = has("limitations") or (
        isinstance(lim, dict) and lim.get("not_reported_by_paper") is True
        and C.norm(lim.get("reason")))
    add("spine_limits_declared", lim_ok,
        "limitations stated or explicitly marked absent in the paper"
        if lim_ok else "no limitations: either the paper has none (say so) "
                       "or the mainline dropped them", severity="soft")

    # ---- 6 role coverage and narrative order
    roles = [s.get("role") for s in slides]
    miss_roles = [r for r in REQUIRED_ROLES if r not in roles]
    add("required_roles_covered", not miss_roles,
        "title/problem/method/evidence/conclusion all present" if not miss_roles
        else f"missing roles: {miss_roles}")
    order = [ROLE_ORDER.get(r, 4) for r in roles]
    inversions = [(slides[i].get("n"), slides[i].get("role"), slides[i + 1].get("role"))
                  for i in range(len(order) - 1) if order[i] > order[i + 1]]
    add("narrative_order", not inversions,
        "role order is title→problem→method→evidence→conclusion→limits"
        if not inversions else f"order reversals: {inversions}")
    add("title_first", bool(roles) and roles[0] == "title",
        f"first slide role={roles[0] if roles else None}")

    # ---- 7 support hierarchy: 主结论 vs 支撑性细节
    main = [s.get("n") for s in slides if s.get("support_level") == "main"]
    sup = [s.get("n") for s in slides if s.get("support_level") == "supporting"]
    unknown = [s.get("n") for s in slides
               if s.get("support_level") not in ("main", "supporting", None)]
    add("support_hierarchy_declared", bool(main),
        f"main={main} supporting={sup}" if main
        else "no slide is marked support_level=main: the deck has no backbone")
    add("support_level_values", not unknown,
        "support_level in {main, supporting}" if not unknown
        else f"unknown support_level values on slides {unknown}")

    # ---- 8 notes: present, long enough, and NOT the slide text again
    notes_missing, notes_short, notes_echo = [], [], []
    overlaps = []
    for s in slides:
        if s.get("role") == "title":
            continue
        notes = C.norm(s.get("notes"))
        page_text = " ".join([C.norm(s.get("claim"))] + [
            C.norm(b.get("text") if isinstance(b, dict) else b)
            for b in (s.get("bullets") or [])])
        if not notes:
            notes_missing.append(s.get("n"))
            continue
        if C.cjk_len(notes) < 24:
            notes_short.append((s.get("n"), round(C.cjk_len(notes), 1)))
        r = C.overlap_ratio(notes, page_text)
        overlaps.append({"slide": s.get("n"), "overlap": round(r, 3)})
        if r > args.max_notes_overlap:
            notes_echo.append((s.get("n"), round(r, 3)))
    # A missing note on a plan slide is no longer a hard failure: build_deck
    # fills an anchored fallback (real locator + page) and the deck-level gate
    # measures the saved pptx.  Keep the finding visible as soft.
    add("notes_present", not notes_missing,
        "every content slide has speaker notes" if not notes_missing
        else f"slides without notes: {notes_missing}", severity="soft")
    add("notes_substantive", not notes_short,
        "notes长于一句话" if not notes_short
        else f"notes shorter than 24 weighted chars: {notes_short}", severity="soft")
    add("notes_do_not_repeat_slide_text", not notes_echo,
        f"max overlap {max([o['overlap'] for o in overlaps], default=0):.3f} "
        f"<= {args.max_notes_overlap}" if not notes_echo
        else f"notes echo the slide text: {notes_echo}")

    # ---- 9 plan-level citation sanity (full gate lives in evidence_check.py)
    if model is not None:
        exist = {f["label"] for f in model.get("figures", [])}
        exist |= {t["label"] for t in model.get("tables", [])}
        exist |= {e["label"] for e in model.get("equations", [])}
        sec_ids = {s["id"] for s in model.get("sections", [])}
        bad, kinds_bad = [], []
        for s in slides:
            for b in s.get("bullets") or []:
                ev = b.get("evidence") if isinstance(b, dict) else None
                for e in ([ev] if isinstance(ev, dict) else (ev or [])):
                    kind = e.get("kind")
                    if kind not in EVIDENCE_KINDS:
                        kinds_bad.append((s.get("n"), kind))
                        continue
                    if kind in ("figure", "table", "equation"):
                        fam, lab = norm_label(kind, e.get("label"))
                        if lab is None or lab not in exist:
                            bad.append((s.get("n"), e.get("label")))
                    elif kind == "section":
                        sid = str(e.get("label") or "")
                        if sid not in sec_ids:
                            bad.append((s.get("n"), f"section:{sid}"))
        add("evidence_locators_exist", not bad,
            "every locator resolves to a figure/table/section in the paper"
            if not bad else f"unresolvable locators: {bad}")
        add("evidence_kind_vocabulary", not kinds_bad,
            "kinds in figure/table/section/equation/data" if not kinds_bad
            else f"unknown kinds: {kinds_bad}")

    status, hard, soft = C.verdict(checks)
    out = {
        "status": "fail" if status == "fail" else ("warn" if status == "warn" else "ok"),
        "plan": os.path.basename(args.plan),
        "slides": len(slides),
        "checks": checks,
        "hard_failures": hard,
        "soft_failures": soft,
        "notes_overlap": overlaps,
        "metrics": {
            "max_bullets_per_slide": max([len(s.get("bullets") or []) for s in slides] or [0]),
            "max_claim_chars": max([C.cjk_len(C.norm(s.get("claim"))) for s in slides] or [0]),
            "max_notes_overlap": max([o["overlap"] for o in overlaps] or [0]),
        },
    }
    C.emit(out, args.json)
    return 1 if status == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
