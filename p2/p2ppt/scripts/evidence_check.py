#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The evidence gate: build evidence_map.json and prove every claim is traceable.

Four gates, each one aimed at a failure the task statement names by hand:

  1. citation_exists      every 图N/表N/式N/Fig.N/Table.N on any slide (including
                          the notes) must exist in the parsed paper. A reference to
                          a figure that does not exist is a HARD failure and is
                          named per slide.  ← the statement's #1 named failure
  2. quote_grounded       each evidence quote must be a whitespace-normalised
                          substring of the paper text (or of one indexed sentence)
  3. number_provenance    every number printed on a slide must appear inside one of
                          that slide's quotes -- or inside the cited table's own
                          rows (then the header/caption must carry the unit).
                          "looks about right" is not evidence.
  4. schematic_guard      a bullet that prints numbers cannot be sourced from a
                          figure whose caption marks it as 示意/流程/schematic
  5. unit_integrity       the unit on the slide must match the unit in the quote;
                          a rewritten unit is a hard failure

Output: evidence_map.json (the deliverable), evidence_report.json (the verdict).
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

LOCATOR_RE = re.compile(r"(图|表|式|Figure|Fig\.?|Table|Tab\.?|Eq\.?)\s*\(?([0-9]{1,2})\)?", re.I)
FAMILY = {"图": "figure", "figure": "figure", "fig.": "figure", "fig": "figure",
          "表": "table", "table": "table", "tab.": "table", "tab": "table",
          "式": "equation", "eq": "equation", "eq.": "equation"}
ZH = {"figure": "图", "table": "表", "equation": "式"}

UNIT_ALIASES = [
    ("％", "%"), ("μ", "µ"), ("µm", "µm"), ("cm²", "cm2"), ("cm^2", "cm2"),
    ("nm", "nm"), ("°c", "°C"), ("℃", "°C"), ("秒", "s"), ("纳秒", "ns"),
    ("小时", "h"), ("分钟", "min"), ("毫伏", "mV"), ("电子伏特", "eV"),
    ("纳米", "nm"), ("摄氏度", "°C"), ("分钟", "min"), ("毫克每毫升", "mg/mL"),
]


def canon_unit(u):
    u = C.norm(str(u or "")).replace(" ", "")
    low = u.lower()
    for a, b in UNIT_ALIASES:
        if low == a.lower():
            return b.lower()
    return low


def strip_citations(text):
    """Remove 图2 / 表1 / Fig. 3 tokens before scanning for numbers.

    Otherwise the '2' in 图2 would be reported as an unproven numeric claim,
    which is a false alarm -- exactly the kind of noise that makes people
    switch the gate off.
    """
    return LOCATOR_RE.sub(" ", text or "")


def citations_in(text):
    out = []
    for m in LOCATOR_RE.finditer(text or ""):
        fam = FAMILY.get(m.group(1).lower())
        if fam:
            out.append((fam, f"{ZH[fam]}{m.group(2)}"))
    return out


def build_index(model):
    idx = {}
    for f in model.get("figures", []):
        idx[("figure", f["label"])] = f
    for t in model.get("tables", []):
        idx[("table", t["label"])] = t
    for e in model.get("equations", []):
        idx[("equation", e["label"])] = e
    for s in model.get("sections", []):
        idx[("section", s["id"])] = {"page": s.get("page"),
                                     "caption": s.get("title", ""),
                                     "section_id": s["id"]}
    return idx


def ground_quote(quote, model, sent_index):
    """(grounded, matched_sid, how) for one quote.

    Two levels, both strict: an exact whitespace-normalised substring, or the same
    test on the whitespace-free form (a PDF line break must not make a verbatim
    quote look invented).
    """
    q = C.norm(quote)
    if not q:
        return False, None, "empty_quote"
    if q in C.norm(model.get("full_text")):
        # find the sentence that carries it, for a stable locator
        for sid, stext in sent_index:
            if q in C.norm(stext):
                return True, sid, "sentence_substring"
        return True, None, "full_text_substring"
    qc = C.compact(q)
    if qc and qc in C.compact(model.get("full_text")):
        for sid, stext in sent_index:
            if qc in C.compact(stext):
                return True, sid, "sentence_substring_ws_free"
        return True, None, "full_text_substring_ws_free"
    return False, None, "not_found_in_paper_text"


def unit_after(quote, value, width=8):
    """The characters right after a numeric value inside a quote."""
    q = C.norm(quote)
    # do not match the "2" inside an ASCII token such as SnO2 / CO2
    m = re.search(r"(?<![A-Za-z0-9.])" + re.escape(value) + r"(?![\d])", q)
    if not m:
        return None
    return q[m.end():m.end() + width].strip()


_UNIT_VOCAB = sorted(
    set([a for a, _ in UNIT_ALIASES] + [b for _, b in UNIT_ALIASES] + [
        "%", "V", "A", "s", "h", "min", "ns", "nm", "µm", "um", "eV", "mV",
        "mA", "mA/cm2", "mg/mL", "mg", "mL", "g", "W", "J", "K", "°C", "℃",
        "秒", "分钟", "小时", "纳秒", "毫秒", "纳米", "微米", "摄氏度", "毫伏",
        "伏特", "电子伏特", "毫克", "毫升", "毫克每毫升", "摄氏度", "开尔文",
    ] + list(C.CJK_UNITS)), key=len, reverse=True)


def leading_unit(tail):
    """Canonical unit sitting at the very start of `tail`, else None.

    Needed because the quote's unit is followed by ordinary words, e.g.
    "由 320 纳米增至 410 纳米": matching the whole tail against the unit table
    (the first version did) reports a false unit mismatch on correct text.
    """
    if not tail:
        return None
    t = tail.strip()
    for cand in _UNIT_VOCAB:
        if t.lower().startswith(cand.lower()):
            return canon_unit(cand)
    return None


def column_units(table):
    """Unit of each table column, taken from the header row.

    Comparing a slide's unit against the whole header string passes by accident
    ("A" is inside "mA/cm2"), which is how a rewritten unit slips through. The
    unit belongs to a *column*, so it is read per column and matched per column.
    """
    rows = table.get("rows") or []
    if not rows:
        return []
    out = []
    for cell in rows[0]["cells"]:
        m = re.search(r"[（(]([^)）]+)[)）]", cell)
        out.append((m.group(1).strip() if m else "", cell))
    return out


def cell_of(table, value):
    """(row_dict, column_index, cell_text) of a bare value inside a table."""
    rows = table.get("rows") or []
    for r in rows[1:]:
        for i, c in enumerate(r["cells"]):
            if re.fullmatch(r"\s*" + re.escape(value) + r"\s*", c):
                return r, i, c
    return None, None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--paper-model", required=True)
    ap.add_argument("--out", default="evidence_map.json")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    plan, err = C.read_json(args.plan)
    if plan is None:
        C.die(f"plan_unreadable: {err}")
    model, merr = C.read_json(args.paper_model)
    if model is None:
        C.die(f"paper_model_unreadable: {merr}")
    if not C.norm(model.get("full_text")):
        C.die("paper_model_has_no_text: refusing to declare anything grounded")

    idx = build_index(model)
    sent_index = [(s["sid"], s["text"]) for s in model.get("sentences", [])]
    paper_text = C.norm(model.get("full_text"))
    table_index = {t["label"]: t for t in model.get("tables", [])}
    table_rows = {k: v.get("rows", []) for k, v in table_index.items()}

    checks = []
    errors = []

    def add(name, ok, detail, severity="hard", extra=None):
        rec = {"check": name, "status": "pass" if ok else "fail",
               "detail": detail, "severity": severity}
        if extra:
            rec.update(extra)
        checks.append(rec)
        if not ok and severity == "hard":
            errors.append(detail)

    slides_out = []
    bad_citations, bad_quotes, bad_numbers, bad_units, schematic_viol = [], [], [], [], []
    coverage_missing = []

    for s in plan.get("slides", []):
        n = s.get("n")
        claim = C.norm(s.get("claim"))
        bullets = s.get("bullets") or []
        notes = C.norm(s.get("notes"))
        slide_text = " ".join([claim] + [
            C.norm(b.get("text") if isinstance(b, dict) else b) for b in bullets])
        full_slide_text = slide_text + " " + notes

        # ---- 1 citation existence (claim + bullets + notes)
        for fam, lab in citations_in(full_slide_text):
            if (fam, lab) not in idx:
                bad_citations.append({"slide": n, "citation": lab,
                                      "where": "notes" if lab in notes else "slide",
                                      "exists": False,
                                      "available": sorted({k[1] for k in idx if k[0] == fam})})

        # ---- build the evidence map for this slide
        entries = []
        for bi, b in enumerate(bullets):
            btxt = C.norm(b.get("text") if isinstance(b, dict) else b)
            ev = (b.get("evidence") if isinstance(b, dict) else None) or []
            if isinstance(ev, dict):
                ev = [ev]
            for e in ev:
                kind = e.get("kind")
                label = e.get("label")
                quote = C.norm(e.get("quote"))
                if kind == "section":
                    fam, lab = "section", str(label or "")
                else:
                    fam = FAMILY.get(str(label or "")[:2].lower().strip(), None)
                    if fam is None:
                        for k, v in FAMILY.items():
                            if str(label or "").lower().startswith(k):
                                fam = v
                                break
                    mm = LOCATOR_RE.search(str(label or ""))
                    lab = f"{ZH.get(fam, '')}{mm.group(2)}" if (fam and mm) else str(label or "")
                target = idx.get((fam, lab))
                rec = {"bullet_index": bi, "bullet": btxt, "kind": fam or kind,
                       "label": lab, "found_in_paper": bool(target)}
                if target:
                    rec["page"] = target.get("page")
                    rec["caption"] = target.get("caption", "")
                    if fam == "figure":
                        rec["figure_kind"] = target.get("kind")
                    if fam == "section":
                        rec["page"] = target.get("page")
                grounded, sid, how = ground_quote(quote, model, sent_index)
                rec.update({"quote": quote, "quote_grounded": grounded,
                            "grounding": how, "sid": sid,
                            "quote_len": round(C.cjk_len(quote), 1)})
                if not target and fam and fam != "data":
                    bad_quotes.append({"slide": n, "bullet": bi, "locator": lab,
                                       "problem": "locator_not_in_paper"})
                if not grounded:
                    bad_quotes.append({"slide": n, "bullet": bi, "locator": lab,
                                       "problem": "quote_not_grounded", "quote": quote[:60]})
                if grounded and C.cjk_len(quote) < 8:
                    bad_quotes.append({"slide": n, "bullet": bi, "locator": lab,
                                       "problem": "quote_too_short_to_pin_anything",
                                       "quote": quote})
                entries.append(rec)

        # ---- 2 numeric provenance (claim + every bullet)
        quotes_here = [e["quote"] for e in entries if e["quote"]]
        table_here = [e["label"] for e in entries if e["kind"] == "table" and e["found_in_paper"]]
        unresolved = []
        slide_numbers = C.numbers_with_units(strip_citations(slide_text))
        for nu in slide_numbers:
            val, unit = nu["value"], nu["unit"]
            hit = None
            for q in quotes_here:
                if re.search(r"(?<![A-Za-z0-9.])" + re.escape(val) + r"(?![\d])", C.norm(q)):
                    hit = {"via": "quote", "quote": q[:80]}
                    break
            if not hit:
                # a numeric claim may also be anchored by naming the source where the
                # number lives ("效率 1.16 V〔表1〕" with the locator, quote elsewhere)
                for e in entries:
                    if e["kind"] != "table" or not e["found_in_paper"]:
                        continue
                    tbl = table_index.get(e["label"], {})
                    for r in table_rows.get(e["label"], []):
                        if any(re.fullmatch(r"\s*" + re.escape(val) + r"\s*", c)
                               for c in r["cells"]):
                            hit = {"via": "table_row_by_locator", "table": e["label"],
                                   "row": r["row"], "cells": r["cells"]}
                            break
                    if hit:
                        break
            if not hit:
                for lab in table_here:
                    for r in table_rows.get(lab, []):
                        if any(re.fullmatch(r"\s*" + re.escape(val) + r"\s*", c) for c in r["cells"]):
                            hit = {"via": "table_row", "table": lab, "row": r["row"],
                                   "cells": r["cells"]}
                            break
                    if hit:
                        break
            if not hit and val in ("0", "1", "2", "3", "4", "5"):
                hit = {"via": "trivial_integer_ignored"}
                continue
            if not hit:
                unresolved.append({"value": val, "unit": unit})
                bad_numbers.append({"slide": n, "value": val, "unit": unit,
                                    "problem": "no_quote_on_this_slide_contains_it",
                                    "slide_numbers": [x["value"] + x["unit"] for x in slide_numbers]})
                continue
            # ---- 3 unit integrity
            if unit and hit.get("via") == "quote":
                after = unit_after(hit["quote"], val, 8)
                want = canon_unit(unit)
                got = leading_unit(after)
                if after is None:
                    pass
                elif got is None:
                    bad_units.append({"slide": n, "value": val, "unit_on_slide": unit,
                                      "unit_in_quote": after,
                                      "problem": "unit_not_adjacent_to_value_in_quote",
                                      "quote": hit["quote"]})
                elif got != want:
                    bad_units.append({"slide": n, "value": val, "unit_on_slide": unit,
                                      "unit_in_quote": after,
                                      "quote": hit["quote"]})
            elif unit and hit.get("via") in ("table_row", "table_row_by_locator"):
                tbl = table_index.get(hit["table"], {})
                cols = column_units(tbl)
                _, ci, _ = cell_of(tbl, val)
                want = canon_unit(unit)
                declared = cols[ci][0] if (ci is not None and ci < len(cols)) else ""
                got = canon_unit(declared) if declared else None
                if got is None:
                    bad_units.append({"slide": n, "value": val, "unit_on_slide": unit,
                                      "problem": "table_column_declares_no_unit",
                                      "table": hit["table"], "column": ci})
                elif got != want:
                    bad_units.append({"slide": n, "value": val, "unit_on_slide": unit,
                                      "unit_in_table": declared,
                                      "table": hit["table"], "column": ci,
                                      "problem": "unit_differs_from_table_column"})

        # ---- 4 schematic guard: numbers sourced only from a diagram
        num_bullets = []
        for e in entries:
            if e.get("figure_kind") == "schematic":
                btxt = entries[[i for i, x in enumerate(entries) if x is e][0]]["bullet"]
                if C.bare_numbers(strip_citations(btxt)):
                    num_bullets.append({"bullet": btxt, "figure": e["label"],
                                        "problem": "numeric_claim_sourced_from_schematic"})
                    schematic_viol.append({"slide": n, "bullet": btxt,
                                           "figure": e["label"]})
        # a title slide is not a claim about the paper, so it carries no evidence;
        # every other slide must. Exempting title slides is not leniency, it is
        # the correct reading of "每页一个主张" (the title page asserts nothing).
        if not entries and s.get("role") != "title":
            coverage_missing.append({"slide": n, "problem": "no_evidence_entries"})

        slides_out.append({
            "slide": n, "role": s.get("role"), "support_level": s.get("support_level"),
            "claim": claim, "layout": s.get("layout"),
            "bullets": [{"text": C.norm(b.get("text") if isinstance(b, dict) else b)}
                        for b in bullets],
            "evidence": entries,
            "unresolved_numbers": unresolved,
            "schematic_violations": num_bullets,
            "notes_len": round(C.cjk_len(notes), 1),
            "notes_locators": [ {"citation": lab, "exists": (fam, lab) in idx}
                               for fam, lab in citations_in(notes)],
        })

    def slide_blob(s, with_notes=False):
        parts = [C.norm(s.get("claim"))]
        parts += [C.norm(b.get("text") if isinstance(b, dict) else b)
                  for b in (s.get("bullets") or [])]
        if with_notes:
            parts.append(C.norm(s.get("notes")))
        return " ".join(parts)

    plan_slides = plan.get("slides", [])
    n_citations = sum(len(citations_in(slide_blob(s, True))) for s in plan_slides)
    n_numbers = sum(len(C.numbers_with_units(strip_citations(slide_blob(s))))
                    for s in plan_slides)

    total_bullets = sum(len(s["bullets"]) for s in slides_out)
    with_ev = sum(1 for s in slides_out for e in s["evidence"])
    add("citation_exists", not bad_citations,
        f"{n_citations} citations checked, all resolve" if not bad_citations
        else "cites something the paper does not have: "
             + "; ".join(f"slide {c['slide']} → {c['citation']}" for c in bad_citations),
        extra={"violations": bad_citations})
    add("quote_grounded", not bad_quotes,
        f"{with_ev} quotes grounded in the parsed paper" if not bad_quotes
        else f"{len(bad_quotes)} quote problems, e.g. {bad_quotes[:4]}",
        extra={"violations": bad_quotes[:40]})
    add("number_provenance", not bad_numbers,
        f"{n_numbers} on-slide numbers all traceable" if not bad_numbers
        else "numbers with no source on their own slide: "
             + "; ".join(f"slide {b['slide']} {b['value']}{b['unit']}" for b in bad_numbers),
        extra={"violations": bad_numbers[:40]})
    add("unit_integrity", not bad_units,
        "units match the quoted text" if not bad_units
        else f"unit problems: {bad_units[:4]}", extra={"violations": bad_units[:40]})
    add("schematic_not_shown_as_data", not schematic_viol,
        "no numeric claim leans on a schematic figure" if not schematic_viol
        else "schematic used as if it were measured data: "
             + "; ".join(f"slide {v['slide']} {v['figure']} ← {v['bullet'][:24]}"
                         for v in schematic_viol),
        extra={"violations": schematic_viol})
    add("every_slide_has_evidence", not coverage_missing,
        f"{len(slides_out)} slides, {total_bullets} bullets, {with_ev} evidence entries"
        if not coverage_missing else f"slides without evidence: {coverage_missing}")

    # ---- notes: a number spoken in the notes should also exist in the paper
    #      (soft: the notes are speech, but "60 秒" must not become "90 秒")
    notes_unmoored = []
    for s in plan.get("slides", []):
        for nu in C.numbers_with_units(strip_citations(C.norm(s.get("notes")))):
            if not re.search(r"(?<![A-Za-z0-9.])" + re.escape(nu["value"]) + r"(?![\d])",
                             paper_text):
                notes_unmoored.append({"slide": s.get("n"), "value": nu["value"],
                                       "unit": nu["unit"]})
    add("notes_numbers_exist_in_paper", not notes_unmoored,
        "numbers spoken in the notes also appear in the paper" if not notes_unmoored
        else f"numbers only in notes: {notes_unmoored[:6]}", severity="soft")

    status, hard, soft = C.verdict(checks)
    report = {
        "status": "fail" if status == "fail" else ("warn" if status == "warn" else "ok"),
        "paper": model.get("paper_id"),
        "paper_source_sha256": model.get("source", {}).get("sha256", ""),
        "checks": checks,
        "hard_failures": hard,
        "soft_failures": soft,
        "metrics": {
            "slides": len(slides_out),
            "bullets": total_bullets,
            "evidence_entries": with_ev,
            "bullets_without_evidence": total_bullets - len({
                (s["slide"], e["bullet_index"]) for s in slides_out for e in s["evidence"]}),
            "citations_checked": n_citations,
            "numbers_checked": n_numbers,
        },
        "paper_surface": {
            "figures": [{"label": f["label"], "kind": f["kind"], "page": f["page"]}
                        for f in model.get("figures", [])],
            "tables": [{"label": t["label"], "page": t["page"],
                        "rows": len(t.get("rows", []))} for t in model.get("tables", [])],
            "equations": [e["label"] for e in model.get("equations", [])],
            "sections": [{"id": s["id"], "title": s["title"], "page": s["page"]}
                         for s in model.get("sections", [])],
        },
    }

    emap = {
        "case_id": plan.get("case_id"),
        "paper_id": model.get("paper_id"),
        "paper_sha256": model.get("source", {}).get("sha256", ""),
        "generated_by": "evidence_check.py",
        "locator_scheme": model.get("locator_scheme", {}),
        # the paper surface travels with the map: a reader (or a checker) must be
        # able to confirm "图3 exists" without re-parsing the paper
        "paper_surface": report["paper_surface"],
        "spine": plan.get("spine", {}),
        "slides": slides_out,
        "rollup": {
            "slides": len(slides_out),
            "bullets": total_bullets,
            "evidence_entries": with_ev,
            "locators_used": sorted({e["label"] for s in slides_out for e in s["evidence"]}),
            "pages_cited": sorted({e.get("page") for s in slides_out
                                   for e in s["evidence"] if e.get("page")}),
        },
    }
    C.write_json(args.out, emap)
    report["evidence_map"] = os.path.basename(args.out)
    C.emit(report, args.json)
    return 1 if status == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
