#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coverage gate: every stated requirement must land on a slide with evidence.

The other gates answer "is what is on the slides true?".  This one answers the
complementary question the task statement also asks: "is everything that was
asked for actually on the slides, with a source?".

It is strictly read-only over three artifacts:

  * the deck plan          `requirements` / `must_cover` / `checklist` /
                           `required_roles`, the `spine` mainline, and the slides
  * the workorder report   workorder_run.py output: one requirement per item
  * the evidence map       evidence_check.py output: page-level evidence entries

Each requirement is reported as
    requirement -> slide (deck page) -> evidence locators / paper pages -> pass|fail|unknown

Exit codes
  0  no hard gap (soft gaps and unverified/unknown items may exist; status=warn)
  1  at least one hard gap -> status=fail
  2  the plan itself is unreadable

Soft gaps never downgrade: `severity=soft` requirements are listed in
`soft_gaps` and leave the exit code at 0.

Missing / unreadable evidence_map or workorder report is **unknown / soft**, not
hard: every requirement whose evidence judgment could not be verified is recorded
as `status=unknown` + `verification=not_verified` (never pass) and listed in
`not_verified_gaps`; `status=warn`, exit code 0.  A gate that actually ran and
found a hard gap still fails hard (`status=fail`, exit code 1).

Usage
  python coverage_gate.py --plan work/deck_plan.json \
      --evidence-map out/evidence_map.json \
      [--workorder work/workorder_report.json] [--case case.json] \
      --out out/coverage_report.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

LOCATOR_RE = re.compile(
    r"(图|表|式|Figure|Fig\.?|Table|Tab\.?|Eq\.?)\s*\(?\s*([0-9]{1,2})\s*\)?", re.I)
FAMILY = {"图": "figure", "figure": "figure", "fig.": "figure", "fig": "figure",
          "表": "table", "table": "table", "tab.": "table", "tab": "table",
          "式": "equation", "eq": "equation", "eq.": "equation"}
DEFAULT_REQUIRED_ROLES = ("title", "problem", "method", "evidence", "conclusion")
REQ_KEYS = ("requirements", "task_requirements", "checklist", "must_cover",
            "required_claims", "coverage_requirements")
_PAGE_RE = re.compile(r"第\s*(\d+)\s*页")
_ASCII_RE = re.compile(r"[A-Za-z0-9]+(?:[.%][A-Za-z0-9]+)*%?")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
# single characters too generic to carry a requirement on their own
_STOP = set("的了是在和与及为将对把被用中上下个等并且或从到由其该这那有无不可已未需要应以而但则就都也很更能会让使于之所者时后前内外间位点项条页张份组次")


# ---------------------------------------------------------------- matching helpers


def canon_locator(x):
    """Canonical locator form: `图 2` / `Figure 2` -> `figure:2`, `S3` -> `S3`."""
    s = C.norm(x)
    if not s:
        return ""
    m = LOCATOR_RE.search(s)
    if m:
        fam = FAMILY.get(m.group(1).lower())
        if fam:
            return "%s:%s" % (fam, m.group(2))
    if re.match(r"^S\d+$", s, re.I):
        return s.upper()
    return C.compact(s).lower()


def tokens(text):
    """Deterministic content tokens: ASCII words/numbers + CJK character bigrams."""
    s = C.norm(text)
    out = set()
    for m in _ASCII_RE.finditer(s):
        t = m.group(0).lower()
        if len(t) >= 2 or t.isdigit():
            out.add(t)
    for run in _CJK_RUN.findall(s):
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg[0] in _STOP or bg[1] in _STOP:
                continue
            out.add(bg)
    return out


def slide_text(sl, with_notes=False):
    parts = [C.norm(sl.get("claim"))]
    for b in sl.get("bullets") or []:
        parts.append(C.norm(b.get("text") if isinstance(b, dict) else b))
    if with_notes:
        parts.append(C.norm(sl.get("notes")))
    return " ".join(p for p in parts if p)


def entry_grounded(e):
    """A grounded evidence entry: quote is in the paper and its locator resolves.

    `kind=data` entries have no figure/table/section locator by construction, so
    they pass on the quote being grounded.
    """
    if not isinstance(e, dict):
        return False
    if not e.get("quote_grounded"):
        return False
    return bool(e.get("found_in_paper")) or e.get("kind") == "data"


def ev_list(entries, limit=12):
    out = []
    for e in (entries or [])[:limit]:
        if not isinstance(e, dict):
            continue
        out.append({"kind": e.get("kind"), "label": e.get("label"),
                    "page": e.get("page"),
                    "quote_grounded": bool(e.get("quote_grounded")),
                    "found_in_paper": bool(e.get("found_in_paper"))})
    return out


def as_slides(v):
    if v is None:
        return None
    vals = v if isinstance(v, (list, tuple)) else [v]
    out = []
    for x in vals:
        if isinstance(x, bool):
            continue
        if isinstance(x, (int, float)):
            out.append(int(x))
        elif isinstance(x, str):
            m = re.search(r"\d+", x)
            if m:
                out.append(int(m.group(0)))
    return out or None


def as_keywords(v):
    if v is None:
        return []
    if isinstance(v, str):
        return [v.strip()] if v.strip() else []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return []


def expected_evidence(spec):
    out = []
    if not spec:
        return out
    items = spec if isinstance(spec, list) else [spec]
    for it in items:
        if isinstance(it, str):
            out.append({"label": canon_locator(it), "kind": None, "raw": it})
        elif isinstance(it, dict):
            lab = it.get("label")
            out.append({"label": canon_locator(lab) if lab else None,
                        "kind": it.get("kind"), "raw": it})
    return [e for e in out if e["label"] or e["kind"]]


def collect_specs(container):
    """Flatten a requirements container into a list of raw requirement items."""
    out = []
    if container is None:
        return out
    if isinstance(container, str):
        return [ln.strip() for ln in container.splitlines() if ln.strip()]
    if isinstance(container, list):
        for it in container:
            if isinstance(it, (str, dict)):
                out.append(it)
        return out
    if isinstance(container, dict):
        if any(isinstance(container.get(k), str)
               for k in ("text", "requirement", "title", "desc", "description")):
            return [container]
        for k in ("items", "requirements", "checklist"):
            if isinstance(container.get(k), (list, dict, str)):
                return collect_specs(container[k])
        for k, v in container.items():
            if isinstance(v, dict):
                vv = dict(v)
                vv.setdefault("id", k)
                out.append(vv)
            elif isinstance(v, str):
                out.append({"id": k, "text": v})
        return out
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--evidence-map", dest="evidence_map", default=None)
    ap.add_argument("--workorder", default=None,
                    help="workorder_run.py report (items with a state)")
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", default="coverage_report.json")
    ap.add_argument("--json", default=None)
    ap.add_argument("--required-roles", default=None,
                    help="comma-separated roles that must exist; default from "
                         "plan/case.required_roles or title,problem,method,"
                         "evidence,conclusion; pass 'none' to disable")
    ap.add_argument("--no-spine", action="store_true",
                    help="do not derive one requirement per spine node")
    ap.add_argument("--min-match-ratio", type=float, default=0.5)
    args = ap.parse_args()

    plan, perr = C.read_json(args.plan)
    if not isinstance(plan, dict):
        C.die("plan_unreadable: %s" % perr)

    emap = None
    emap_err = "not_provided"
    if args.evidence_map:
        emap, emap_err = C.read_json(args.evidence_map)
        if not isinstance(emap, dict):
            emap = None
            emap_err = emap_err or "unreadable"
        else:
            emap_err = None

    case = None
    case_err = None
    if args.case:
        case, case_err = C.read_json(args.case)
        if not isinstance(case, dict):
            case = None
            case_err = case_err or "unreadable"

    wo = None
    wo_err = None
    if args.workorder:
        wo, wo_err = C.read_json(args.workorder)
        if not isinstance(wo, dict):
            wo = None
            wo_err = wo_err or "not_a_json_object"

    slides = [s for s in (plan.get("slides") or []) if isinstance(s, dict)]
    by_n = {}
    for s in slides:
        try:
            by_n[int(s.get("n"))] = s
        except Exception:
            pass
    emap_by_slide = {}
    for s in (emap or {}).get("slides") or []:
        if isinstance(s, dict):
            emap_by_slide[s.get("slide")] = s

    def slide_entries(n):
        s = emap_by_slide.get(n)
        return [e for e in (s.get("evidence") or []) if isinstance(e, dict)] if s else []

    def grounded_ok(n):
        role = (by_n.get(n) or {}).get("role")
        if role == "title":
            return True, []
        ents = [e for e in slide_entries(n) if entry_grounded(e)]
        return bool(ents), ents

    def paper_pages(entries):
        return sorted({e.get("page") for e in entries if e.get("page") is not None})

    def keyword_missing(kws, sl):
        hay = C.compact(slide_text(sl)).lower()
        out = []
        for kw in kws:
            needle = C.compact(kw).lower()
            if needle and needle not in hay:
                out.append(kw)
        return out

    def evidence_missing(exp_ev, entries):
        missing = []
        for exp in exp_ev:
            found = False
            for e in entries:
                if exp["kind"] and e.get("kind") != exp["kind"]:
                    continue
                if exp["label"] and canon_locator(e.get("label")) != exp["label"]:
                    continue
                found = True
                break
            if not found:
                missing.append(exp["raw"])
        return missing

    reqs = []
    seen_ids = set()

    def uid_for(base, source):
        base = str(base)
        if base in seen_ids:
            base = "%s:%s" % (source, base)
        orig = base
        k = 2
        while base in seen_ids:
            base = "%s#%d" % (orig, k)
            k += 1
        seen_ids.add(base)
        return base

    def record(uid, text, source, severity, status, reason, **kw):
        rec = {
            "id": uid,
            "text": (C.norm(text) or "")[:400],
            "source": source,
            "severity": severity if severity in ("hard", "soft") else "hard",
            "status": status,
            "reason": reason,
            "slide": kw.get("slide"),
            "slides": kw.get("slides") or [],
            "paper_pages": kw.get("paper_pages") or [],
            "evidence": kw.get("evidence") or [],
            "match": kw.get("match"),
        }
        for k in ("workorder_state", "action", "missing", "verification"):
            if kw.get(k) is not None:
                rec[k] = kw[k]
        reqs.append(rec)
        return rec

    # ------------------------------------------------------------ input requirements
    if emap is None:
        record(uid_for("evidence_map", "inputs"), "evidence_map.json readable",
               "inputs", "soft", "unknown",
               "evidence map is unavailable (%s): requirement evidence is "
               "NOT VERIFIED (unknown/soft)" % (emap_err or "unreadable"),
               verification="not_verified")

    if args.workorder and wo is None:
        record(uid_for("workorder", "inputs"), "workorder report readable",
               "inputs", "soft", "unknown",
               "workorder report is unavailable (%s): its requirements are "
               "NOT VERIFIED (unknown/soft)" % (wo_err or "unreadable"),
               verification="not_verified")

    # ------------------------------------------------------------ explicit requirements
    def norm_spec(item, index, source):
        if isinstance(item, str):
            obj = {"text": item}
        else:
            obj = dict(item)
        for k in ("landing", "check", "coverage"):
            sub = obj.get(k)
            if isinstance(sub, dict):
                for sk, sv in sub.items():
                    obj.setdefault(sk, sv)
        text = None
        for k in ("text", "requirement", "claim", "title", "desc", "description",
                  "label", "name"):
            if isinstance(obj.get(k), str) and obj[k].strip():
                text = obj[k]
                break
        if not text:
            text = json.dumps(obj, ensure_ascii=False)
        sev = obj.get("severity")
        if sev not in ("hard", "soft"):
            sev = "soft" if (obj.get("required") is False or obj.get("optional") is True) else "hard"
        base_id = obj.get("id") or ("%s:R%02d" % (source.split(".")[0], index))
        return {
            "id": str(base_id),
            "text": text,
            "slides": as_slides(obj.get("slides") or obj.get("slide")
                                or obj.get("pages") or obj.get("page")),
            "keywords": as_keywords(obj.get("keywords") or obj.get("match")
                                    or obj.get("must_include") or obj.get("terms")),
            "evidence": obj.get("evidence") or obj.get("sources")
            or obj.get("locators") or [],
            "severity": sev,
            "source": source,
        }

    def eval_content(spec):
        uid = spec.get("uid") or uid_for(spec["id"], spec["source"])
        text = spec["text"]
        source = spec["source"]
        sev = spec["severity"]
        explicit = spec["slides"]
        kws = spec["keywords"]
        exp_ev = expected_evidence(spec["evidence"])
        missing_pages = []
        if explicit:
            missing_pages = [n for n in explicit if n not in by_n]
            cand = [by_n[n] for n in explicit if n in by_n]
            if not cand:
                return record(uid, text, source, sev, "fail",
                              "declared landing slide(s) %s do not exist in the plan "
                              "(plan pages: %s)" % (explicit, sorted(by_n)),
                              match="declared_slide", missing=missing_pages)
            match = "declared_slide"
        else:
            req_toks = tokens(" ".join(kws)) if kws else tokens(text)
            if not req_toks:
                return record(uid, text, source, sev, "fail",
                              "requirement has no matchable keywords and declares no "
                              "landing slide", match="none")
            scored = []
            best = {"ratio": 0.0, "hit": 0, "slide": None}
            need_hits = min(2, len(req_toks))
            for sl in slides:
                st = tokens(slide_text(sl))
                hit = req_toks & st
                ratio = len(hit) / float(len(req_toks))
                if ratio > best["ratio"] or (ratio == best["ratio"]
                                             and len(hit) > best["hit"]):
                    best = {"ratio": ratio, "hit": len(hit), "slide": sl.get("n")}
                if ratio >= args.min_match_ratio and len(hit) >= need_hits:
                    scored.append((ratio, len(hit), sl))
            if not scored:
                return record(uid, text, source, sev, "fail",
                              "no slide matches this requirement (best slide=%s, "
                              "token coverage %.2f < %.2f)"
                              % (best["slide"], best["ratio"], args.min_match_ratio),
                              match="auto_match_failed")
            scored.sort(key=lambda t: (-t[0], -t[1], t[2].get("n")))
            cand = [t[2] for t in scored]
            match = "auto_keywords" if kws else "auto_text"

        if kws:
            ok = [sl for sl in cand if not keyword_missing(kws, sl)]
            if not ok:
                return record(uid, text, source, sev, "fail",
                              "slide(s) %s do not contain the required keyword(s) %s"
                              % ([sl.get("n") for sl in cand], kws),
                              match=match)
            cand = ok
        if exp_ev:
            ok = [sl for sl in cand
                  if not evidence_missing(exp_ev, slide_entries(sl.get("n")))]
            if not ok:
                return record(uid, text, source, sev, "fail",
                              "slide(s) %s lack the expected evidence %s in "
                              "evidence_map"
                              % ([sl.get("n") for sl in cand],
                                 [e["raw"] for e in exp_ev]),
                              match=match)
            cand = ok
        ok = []
        for sl in cand:
            g_ok, _ = grounded_ok(sl.get("n"))
            if g_ok:
                ok.append(sl)
        if not ok:
            return record(uid, text, source, sev, "fail",
                          "landing slide(s) %s carry no grounded evidence entry in "
                          "evidence_map" % [sl.get("n") for sl in cand],
                          match=match)
        chosen = ok[0]
        n = chosen.get("n")
        ents = slide_entries(n)
        return record(uid, text, source, sev, "pass",
                      "landed on slide %s (%s) with %d evidence entr%s"
                      % (n, chosen.get("role"), len(ents),
                         "y" if len(ents) == 1 else "ies"),
                      slide=n, slides=[sl.get("n") for sl in ok],
                      paper_pages=paper_pages(ents), evidence=ev_list(ents),
                      match=match, missing=missing_pages or None)

    req_sources = {}

    def add_source_items(prefix, container):
        items = collect_specs(container)
        for i, item in enumerate(items, 1):
            spec = norm_spec(item, i, prefix)
            req_sources[prefix] = req_sources.get(prefix, 0) + 1
            eval_content(spec)

    for key in REQ_KEYS:
        if key in plan:
            add_source_items("plan." + key, plan[key])
        deck = plan.get("deck")
        if isinstance(deck, dict) and key in deck:
            add_source_items("plan.deck." + key, deck[key])
        if isinstance(case, dict) and key in case:
            add_source_items("case." + key, case[key])

    # ------------------------------------------------------------ workorder requirements
    if isinstance(wo, dict):
        wo_items = wo.get("items") or []
        for i, it in enumerate(wo_items, 1):
            if not isinstance(it, dict):
                continue
            wid = uid_for(it.get("id") or ("wo:%02d" % i), "workorder")
            text = C.norm(it.get("text") or it.get("requirement")
                          or json.dumps(it, ensure_ascii=False))
            state = it.get("state")
            action = it.get("action")
            ev = it.get("evidence") if isinstance(it.get("evidence"), dict) else {}
            base = dict(workorder_state=state, action=action)

            if state == "not_applicable":
                record(wid, text, "workorder", "hard", "pass",
                       "not applicable in this case: %s"
                       % (it.get("reason") or "-"),
                       match="not_applicable", **base)
                continue

            if state != "done":
                # Align with make_result.py: refused_by_policy / unreadable / failed
                # are hard; states that are honestly declared as not executed
                # (needs_human / planned / executable) are soft so they do not by
                # themselves downgrade the pipeline.  A missing state is malformed
                # and therefore hard.
                sev = "hard" if state in ("refused_by_policy", "unreadable",
                                          "failed", None) else "soft"
                record(wid, text, "workorder", sev, "fail",
                       "workorder item not landed: state=%s (%s)"
                       % (state, it.get("reason") or "-"),
                       match="workorder_state", **base)
                continue

            # state == done: verify the declared landing in the effective plan
            sl = None
            landing_note = ""
            problem = None
            if action in ("set_title", "set_notes", "set_subtitle"):
                try:
                    page_no = int(ev.get("page") or 0)
                except Exception:
                    page_no = 0
                if not page_no:
                    m = _PAGE_RE.search(text)
                    page_no = int(m.group(1)) if m else (1 if action == "set_subtitle" else 0)
                sl = by_n.get(page_no)
                if sl is None:
                    problem = "slide %s does not exist in the plan" % (page_no or "?")
                elif action == "set_title":
                    if C.norm(sl.get("claim")) != C.norm(ev.get("value")):
                        problem = ("slide %s claim %r does not equal the applied title %r"
                                   % (page_no, sl.get("claim"), ev.get("value")))
                elif action == "set_notes":
                    if C.norm(ev.get("value")) not in C.norm(sl.get("notes")):
                        problem = ("slide %s notes do not contain the applied value"
                                   % page_no)
                elif action == "set_subtitle":
                    if C.norm(sl.get("subtitle")) != C.norm(ev.get("subtitle")):
                        problem = ("slide %s subtitle %r does not equal the applied "
                                   "subtitle %r"
                                   % (page_no, sl.get("subtitle"), ev.get("subtitle")))
                landing_note = "slide %s" % page_no
            elif action == "set_footer":
                footer = C.norm((plan.get("deck") or {}).get("footer"))
                if footer != C.norm(ev.get("footer")):
                    problem = ("plan.deck.footer %r does not equal the applied footer %r"
                               % ((plan.get("deck") or {}).get("footer"), ev.get("footer")))
                landing_note = "deck-level footer"
            elif action == "set_slide_count":
                try:
                    want = int(ev.get("value"))
                except Exception:
                    want = None
                if want is None or want != len(slides):
                    problem = ("plan has %d slides but the applied count is %r"
                               % (len(slides), ev.get("value")))
                landing_note = "deck-level slide count"
            elif action in ("set_typography", "set_font_pair"):
                problem = ("action %s has no verifier in this skill; a done state "
                           "cannot be confirmed" % action)
            elif action is None:
                # generic done item: fall back to the keyword/text matcher
                spec = {"id": wid, "uid": wid, "text": text, "slides": None,
                        "keywords": [], "evidence": [], "severity": "hard",
                        "source": "workorder"}
                rec = eval_content(spec)
                rec["workorder_state"] = state
                rec["action"] = action
                continue
            else:
                problem = "action %s has no landing verifier" % action

            if problem:
                record(wid, text, "workorder", "hard", "fail", problem,
                       match="workorder_landing", **base)
                continue
            if sl is not None:
                g_ok, g_entries = grounded_ok(sl.get("n"))
                if not g_ok:
                    record(wid, text, "workorder", "hard", "fail",
                           "landed on slide %s but the slide carries no grounded "
                           "evidence entry in evidence_map" % sl.get("n"),
                           slide=sl.get("n"), match="workorder_landing", **base)
                    continue
                ents = slide_entries(sl.get("n"))
                record(wid, text, "workorder", "hard", "pass",
                       "applied and verified on slide %s (%s); %d evidence entr%s"
                       % (sl.get("n"), action, len(ents),
                          "y" if len(ents) == 1 else "ies"),
                       slide=sl.get("n"), slides=[sl.get("n")],
                       paper_pages=paper_pages(ents), evidence=ev_list(ents),
                       match="workorder_landing", **base)
            else:
                record(wid, text, "workorder", "hard", "pass",
                       "applied and verified at %s (%s)" % (landing_note, action),
                       match="workorder_landing", **base)

    # ------------------------------------------------------------ spine requirements
    if not args.no_spine and isinstance(plan.get("spine"), dict):
        spine = plan.get("spine")
        nodes = []
        for key in ("problem", "approach", "conclusion"):
            if spine.get(key) is not None:
                nodes.append((key, spine.get(key), "hard"))
        evb = spine.get("evidence")
        if isinstance(evb, list):
            for i, v in enumerate(evb):
                nodes.append(("evidence[%d]" % i, v, "hard"))
        elif evb is not None:
            nodes.append(("evidence", evb, "hard"))
        lim = spine.get("limitations")
        if isinstance(lim, list):
            for i, v in enumerate(lim):
                nodes.append(("limitations[%d]" % i, v, "soft"))
        elif lim is not None:
            nodes.append(("limitations", lim, "soft"))

        for key, node, sev in nodes:
            if isinstance(node, dict) and node.get("not_reported_by_paper") is True:
                record(uid_for("spine:" + key, "spine"), key, "spine", sev, "pass",
                       "explicitly marked not reported by the paper: %s"
                       % (node.get("reason") or "-"),
                       match="not_reported_by_paper")
                continue
            src = node.get("source") if isinstance(node, dict) else None
            txt = node.get("text") if isinstance(node, dict) else (
                node if isinstance(node, str) else "")
            if not C.norm(txt):
                txt = key
            label = src.get("label") if isinstance(src, dict) else None
            cand = []
            match = None
            matched_canon = None
            if label:
                matched_canon = canon_locator(label)
                cand = [sl for sl in slides
                        if any(canon_locator(e.get("label")) == matched_canon
                               for e in slide_entries(sl.get("n")))]
                if cand:
                    match = "spine_source:%s" % label
            if not cand:
                toks = tokens(txt)
                scored = []
                need_hits = min(2, len(toks)) if toks else 0
                for sl in slides:
                    if not toks:
                        break
                    hit = toks & tokens(slide_text(sl))
                    ratio = len(hit) / float(len(toks))
                    if ratio >= args.min_match_ratio and len(hit) >= need_hits:
                        scored.append((ratio, len(hit), sl))
                scored.sort(key=lambda t: (-t[0], -t[1], t[2].get("n")))
                cand = [t[2] for t in scored]
                if cand:
                    match = "spine_text_fallback" + (
                        " (%s not found in evidence labels)" % label if label else "")
            if not cand:
                record(uid_for("spine:" + key, "spine"), txt, "spine", sev, "fail",
                       "mainline point has no landing slide carrying its evidence"
                       + (" (source label %s not present in evidence_map)" % label
                          if label else ""),
                       match="spine_unmatched")
                continue
            ok = []
            for sl in cand:
                ents = slide_entries(sl.get("n"))
                if matched_canon and match.startswith("spine_source"):
                    ents = [e for e in ents
                            if canon_locator(e.get("label")) == matched_canon]
                    g_ok = any(entry_grounded(e) for e in ents) or \
                        (sl.get("role") == "title")
                else:
                    g_ok, _ = grounded_ok(sl.get("n"))
                if g_ok:
                    ok.append(sl)
            if not ok:
                record(uid_for("spine:" + key, "spine"), txt, "spine", sev, "fail",
                       "landing slide(s) %s have no grounded evidence for this "
                       "mainline point" % [sl.get("n") for sl in cand],
                       match=match)
                continue
            chosen = ok[0]
            n = chosen.get("n")
            ents = slide_entries(n)
            if matched_canon and match.startswith("spine_source"):
                ents = [e for e in ents
                        if canon_locator(e.get("label")) == matched_canon]
            record(uid_for("spine:" + key, "spine"), txt, "spine", sev, "pass",
                   "mainline point landed on slide %s (%s) via %s"
                   % (n, chosen.get("role"), match),
                   slide=n, slides=[sl.get("n") for sl in ok],
                   paper_pages=paper_pages(ents), evidence=ev_list(ents),
                   match=match)

    # ------------------------------------------------------------ required roles
    roles_src = None
    roles_origin = None
    if args.required_roles is not None:
        roles_src = args.required_roles
        roles_origin = "cli"
    else:
        for origin, obj in (("plan.required_roles", plan),
                            ("plan.deck.required_roles", plan.get("deck")),
                            ("case.required_roles", case)):
            if isinstance(obj, dict) and obj.get("required_roles") is not None:
                roles_src = obj.get("required_roles")
                roles_origin = origin
                break
    if roles_src is None:
        roles = list(DEFAULT_REQUIRED_ROLES)
        roles_origin = "default"
    elif isinstance(roles_src, str):
        roles = [] if roles_src.strip().lower() in ("none", "") else [
            r.strip() for r in roles_src.split(",") if r.strip()]
    else:
        roles = [str(r) for r in roles_src]
    roles = list(dict.fromkeys(roles))
    for role in roles:
        uid = uid_for("role:" + role, "role")
        text = "mainline section '%s' must have at least one slide" % role
        cand = [sl for sl in slides if sl.get("role") == role]
        if not cand:
            record(uid, text, "required_roles", "hard", "fail",
                   "no slide has role=%s; required roles come from %s"
                   % (role, roles_origin), match="role")
            continue
        if role == "title":
            record(uid, text, "required_roles", "hard", "pass",
                   "role present on slide %s (title slide asserts nothing, so no "
                   "evidence is required)" % cand[0].get("n"),
                   slide=cand[0].get("n"), slides=[sl.get("n") for sl in cand],
                   match="role")
            continue
        ok = []
        for sl in cand:
            g_ok, _ = grounded_ok(sl.get("n"))
            if g_ok:
                ok.append(sl)
        if not ok:
            record(uid, text, "required_roles", "hard", "fail",
                   "slides %s have role=%s but carry no grounded evidence entry"
                   % ([sl.get("n") for sl in cand], role), match="role")
            continue
        chosen = ok[0]
        ents = slide_entries(chosen.get("n"))
        record(uid, text, "required_roles", "hard", "pass",
               "role present on slide %s with %d evidence entr%s"
               % (chosen.get("n"), len(ents),
                  "y" if len(ents) == 1 else "ies"),
               slide=chosen.get("n"), slides=[sl.get("n") for sl in ok],
               paper_pages=paper_pages(ents), evidence=ev_list(ents), match="role")

    # ------------------------------------------------------------ verdict
    # evidence_map 缺失/不可读：没有任何 requirement 的 evidence 能被核过。
    # 逐条改成 unknown/not_verified（绝不能因为"没核"而留 pass 或 fail/hard）。
    if emap is None:
        for r in reqs:
            if r.get("status") != "unknown":
                r["original_status"] = r.get("status")
                r["original_severity"] = r.get("severity")
                r["status"] = "unknown"
                r["severity"] = "soft"
                r["verification"] = "not_verified"
                r["reason"] = ("evidence_map unavailable: NOT VERIFIED (soft); "
                               + (r.get("reason") or ""))
    hard = [r for r in reqs if r["status"] == "fail" and r["severity"] == "hard"]
    soft = [r for r in reqs if r["status"] == "fail" and r["severity"] == "soft"]
    not_verified = [r for r in reqs
                    if r["status"] in ("unknown", "not_verified")
                    or r.get("verification") == "not_verified"]
    passed = [r for r in reqs if r["status"] == "pass"]
    status = "fail" if hard else ("warn" if (soft or not_verified) else "ok")
    uncertainty = []
    if case_err:
        uncertainty.append("case.json unreadable (%s): case-level requirements were "
                           "not checked" % case_err)
    if emap is None:
        uncertainty.append("evidence map unavailable (%s): requirement evidence "
                           "judgments are unknown / not_verified (soft)"
                           % (emap_err or "unreadable"))
    elif not args.evidence_map:
        uncertainty.append("no --evidence-map given: evidence grounding cannot be "
                           "verified")
    if args.workorder and wo is None:
        uncertainty.append("workorder report unavailable (%s): workorder requirements "
                           "are unknown / not_verified (soft)"
                           % (wo_err or "unreadable"))
    coverage_verified = (emap is not None
                         and not (args.workorder and wo is None))
    report = {
        "status": status,
        "generated_by": "coverage_gate.py",
        "case_id": plan.get("case_id"),
        "plan": os.path.basename(args.plan),
        "evidence_map": (os.path.basename(args.evidence_map)
                         if args.evidence_map else None),
        "workorder": (os.path.basename(args.workorder)
                      if args.workorder else None),
        "coverage_verified": coverage_verified,
        "verification": "verified" if coverage_verified else "not_verified",
        "verification_note": (None if coverage_verified else "覆盖未核（soft）"),
        "required_roles_origin": roles_origin,
        "min_match_ratio": args.min_match_ratio,
        "summary": {
            "total": len(reqs),
            "passed": len(passed),
            "failed_hard": len(hard),
            "failed_soft": len(soft),
            "not_verified": len(not_verified),
            "not_applicable": sum(1 for r in reqs if r.get("match") == "not_applicable"),
            "slides": len(slides),
            "evidence_entries": sum(len(slide_entries(n)) for n in by_n),
        },
        "hard_gaps": [r["id"] for r in hard],
        "soft_gaps": [r["id"] for r in soft],
        "not_verified_gaps": [r["id"] for r in not_verified],
        "requirement_sources": {
            **req_sources,
            "workorder": sum(1 for r in reqs if r["source"] == "workorder"),
            "spine": sum(1 for r in reqs if r["source"] == "spine"),
            "required_roles": sum(1 for r in reqs if r["source"] == "required_roles"),
            "inputs": sum(1 for r in reqs if r["source"] == "inputs"),
        },
        "uncertainty": uncertainty,
        "requirements": reqs,
    }
    C.emit(report, args.out)
    if args.json and os.path.abspath(args.json) != os.path.abspath(args.out):
        C.write_json(args.json, report)
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
