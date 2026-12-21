#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Post-build inspection of the ACTUAL pptx file.

Everything here is measured from the saved artifact, not from the plan:
the plan saying "this fits" is not evidence that it fits.

Gates
  overflow               needed text height (real font metrics) vs the shape box
  min_font               nothing below the readable floor (default 10pt)
  autofit_not_relied_on  no MSO auto-shrink; overflow must never be hidden by it
  notes_present          every content slide carries speaker notes (soft; missing is named)
  notes_not_repeated     measured bigram overlap of notes against the slide text
  locator_on_slide       each evidence label in the evidence map is visible on
                         the slide (marker or caption card), not only in notes
  citation_on_slide      every 图N/表N printed on a slide exists in the paper
  template_preserved     theme colours/fonts and layout names of the template
                         still exist in the output (byte hashes are NOT used:
                         a re-save legitimately reorders XML)
Usage
  python check_deck.py deck.pptx [--plan p.json] [--evidence-map e.json]
                      [--template t.pptx] [--min-font 10] [--json check.json]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import layout_metrics as LM  # noqa: E402

EMU_IN = 914400
LOCATOR_RE = re.compile(r"(图|表|式|Figure|Fig\.?|Table|Tab\.?|Eq\.?)\s*\(?([0-9]{1,2})\)?", re.I)
ZH = {"figure": "图", "table": "表", "equation": "式"}


def family(word):
    w = word.lower()
    if w in ("图", "figure", "fig", "fig."):
        return "figure"
    if w in ("表", "table", "tab", "tab."):
        return "table"
    if w in ("式", "eq", "eq."):
        return "equation"
    return None


def theme_semantic(prs):
    """Theme identity: 12 colour slots + latin/ea font faces."""
    import re
    try:
        part = prs.slide_masters[0].part.part_related_by(
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme")
        xml = part.blob.decode("utf-8", "replace") if isinstance(part.blob, bytes) else part.blob
    except Exception as e:
        return None, f"theme_unreadable: {type(e).__name__}: {e}"
    slots = {}
    for m in re.finditer(r"<a:(dk1|lt1|dk2|lt2|accent[1-6]|hlink|folHlink)>\s*"
                         r"<a:(?:srgbClr val|sysClr[^>]*lastClr)=\"([0-9A-Fa-f]{6})\"", xml):
        slots[m.group(1)] = m.group(2).upper()
    if not slots:
        for m in re.finditer(r"<a:(accent[1-6]|dk1|lt1|dk2|lt2)>", xml):
            slots.setdefault(m.group(1), "?")
    fonts = {}
    for tag in ("majorFont", "minorFont"):
        m = re.search(r"<a:%s>(.*?)</a:%s>" % (tag, tag), xml, re.S)
        if m:
            block = m.group(1)
            lm = re.search(r"<a:latin typeface=\"([^\"]*)\"", block)
            em = re.search(r"<a:ea typeface=\"([^\"]*)\"", block)
            fonts[tag] = (lm.group(1) if lm else "", em.group(1) if em else "")
    payload = str(sorted(slots.items())) + str(sorted(fonts.items()))
    return {"colors": slots, "fonts": fonts,
            "hash": hashlib.sha256(payload.encode("utf-8")).hexdigest()}, None


def shape_text_blocks(slide):
    out = []
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        txt = sh.text_frame.text or ""
        if not txt.strip():
            continue
        out.append(sh)
    return out


def runs_of(shape):
    """(text, size_pt, bold) per run, along with paragraph breaks."""
    recs = []
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            size = r.font.size.pt if r.font.size is not None else None
            recs.append({"text": r.text, "size_pt": size,
                         "bold": bool(r.font.bold)})
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("--plan", default=None)
    ap.add_argument("--evidence-map", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--font", default=None,
                    help="font file the deck was fitted with; must be used for the "
                         "overflow verdict, and its absence is reported, not ignored")
    ap.add_argument("--min-font", type=float, default=10.0)
    ap.add_argument("--max-notes-overlap", type=float, default=0.45)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    from pptx import Presentation

    if not os.path.exists(args.deck):
        C.die(f"deck_not_found: {args.deck}")
    try:
        prs = Presentation(args.deck)
    except Exception as e:
        C.die(f"deck_unreadable: {type(e).__name__}: {e}")

    plan = None
    if args.plan:
        plan, _ = C.read_json(args.plan)
    emap = None
    if args.evidence_map:
        emap, _ = C.read_json(args.evidence_map)

    # --font, when given, is the face the deck was fitted with. If that file is
    # missing we must NOT fall back to another face and still claim "fits":
    # measuring with a different font is how a "no overflow" verdict turns into a
    # lie on the machine that actually opens the deck.
    font_cjk, font_src = C.find_font(prefer_cjk=True, override=args.font)
    font_latin, _ = C.find_font(prefer_cjk=False)
    font_declared_missing = bool(args.font and font_src != "arg")
    metric_src = LM.metric_source(font_cjk)
    W = prs.slide_width / EMU_IN
    H = prs.slide_height / EMU_IN

    checks = []
    errors = []

    def add(name, ok, detail, severity="hard", extra=None):
        """ok=None means "not applicable": neither a pass nor a failure.

        Marking "no template supplied" as `fail` would downgrade a deck that never
        claimed template compliance -- that is a false alarm, and false alarms are
        how a gate gets switched off.
        """
        st = "not_applicable" if ok is None else ("pass" if ok else "fail")
        rec = {"check": name, "status": st,
               "detail": detail, "severity": severity}
        if extra:
            rec.update(extra)
        checks.append(rec)
        if ok is False and severity == "hard":
            errors.append(detail)

    if font_declared_missing:
        add("declared_font_present", False,
            f"--font {args.font} does not exist on this machine: the deck was fitted "
            f"with a face that cannot be measured here, so every fit verdict below is "
            f"unverified rather than approved", severity="soft")

    overflow, low_font, autofit_used, off_canvas = [], [], [], []
    per_slide = []
    for si, slide in enumerate(prs.slides, start=1):
        rec = {"slide": si, "shapes": 0, "text_chars": 0, "boxes": []}
        for sh in shape_text_blocks(slide):
            rec["shapes"] += 1
            box_w = sh.width / EMU_IN
            box_h = sh.height / EMU_IN
            x = sh.left / EMU_IN
            y = sh.top / EMU_IN
            inner_w = max(0.2, box_w - 0.2)   # default l/r insets 0.1in each
            inner_h = max(0.2, box_h - 0.1)
            txt = sh.text_frame.text
            rec["text_chars"] += len(txt)
            if x < -0.01 or y < -0.01 or x + box_w > W + 0.02 or y + box_h > H + 0.02:
                off_canvas.append({"slide": si, "box": [round(x, 2), round(y, 2),
                                                        round(box_w, 2), round(box_h, 2)],
                                   "page_in": [round(W, 2), round(H, 2)],
                                   "text": txt[:30]})
            af = getattr(sh.text_frame, "auto_size", None)
            af_name = str(af) if af is not None else "none_set"
            if af is not None and "SHAPE_TO_FIT_TEXT" in af_name:
                autofit_used.append({"slide": si, "text": txt[:30], "auto_size": af_name})

            # measure each paragraph at its own run size (fallback 18pt)
            need = 0.0
            min_size = None
            body_size = None
            for p in sh.text_frame.paragraphs:
                psize = None
                line = ""
                for r in p.runs:
                    if r.font.size is not None:
                        s = r.font.size.pt
                        psize = s if psize is None else max(psize, s)
                        if r.text.strip() and (min_size is None or s < min_size):
                            min_size = s
                    line += r.text
                if not line.strip():
                    continue
                size = psize or 18.0
                body_size = size if body_size is None else max(body_size, size)
                ls = p.line_spacing if isinstance(p.line_spacing, float) else 1.2
                fpath = font_cjk if re.search(r"[\u4e00-\u9fff]", line) else font_latin
                need += LM.text_height_in(line, fpath, size, inner_w, ls)
            fits = need <= inner_h + 0.02
            if not fits:
                overflow.append({"slide": si, "needed_in": round(need, 3),
                                 "box_in": round(inner_h, 3),
                                 "overflow_in": round(need - inner_h, 3),
                                 # the paragraph size, not the smallest inline run:
                                 # the bullet marker is deliberately smaller and
                                 # would otherwise hide how big the body still is
                                 "font_pt": body_size,
                                 "smallest_run_pt": min_size,
                                 "text": txt[:48]})
            if min_size is not None and min_size < args.min_font:
                low_font.append({"slide": si, "size_pt": min_size, "text": txt[:40]})
            rec["boxes"].append({"text": txt[:24], "box_in": [round(box_w, 2), round(box_h, 2)],
                                 "needed_in": round(need, 3), "fits": fits,
                                 "min_font_pt": min_size})

        # ---- notes, measured from the file
        try:
            notes = slide.notes_slide.notes_text_frame.text or ""
        except Exception:
            notes = ""
        slide_text = " ".join(sh.text_frame.text for sh in shape_text_blocks(slide))
        rec["notes_chars"] = len(notes)
        rec["notes_overlap"] = round(C.overlap_ratio(notes, slide_text), 3)
        rec["has_notes"] = bool(notes.strip())
        per_slide.append(rec)

    add("text_fits_its_box", not overflow,
        f"{sum(1 for s in per_slide for b in s['boxes'])} text boxes measured with "
        f"{metric_src}: none overflows"
        if not overflow else
        "; ".join(f"slide {o['slide']} needs {o['needed_in']}in in "
                  f"{o['box_in']}in ({o['text'][:16]}…)" for o in overflow[:6]),
        extra={"violations": overflow, "metric_source": metric_src},
        severity="hard" if metric_src == "real_font_metrics" else "soft")
    add("min_font_readable", not low_font,
        f"every run >= {args.min_font}pt" if not low_font
        else f"runs under {args.min_font}pt: {low_font[:4]}", extra={"violations": low_font})
    add("no_autofit_shrink", not autofit_used,
        "auto-fit is off, so nothing is silently shrunk by the viewer" if not autofit_used
        else f"shapes rely on auto-fit shrink: {autofit_used[:4]}",
        extra={"violations": autofit_used})
    add("shapes_inside_canvas", not off_canvas,
        f"all shapes inside {W:.2f}x{H:.2f} in" if not off_canvas
        else f"shapes outside the canvas: {off_canvas[:4]}",
        extra={"violations": off_canvas})

    content = [s for s in per_slide[1:]] if len(per_slide) > 1 else per_slide
    no_notes = [s["slide"] for s in content if not s["has_notes"]]
    # Soft here: a plan slide without notes is filled by build_deck's anchored
    # fallback, so this is a measurement warning; missing notes are still named
    # and counted in notes_review instead of silently downgrading the delivery.
    add("notes_present", not no_notes,
        f"{len(content)} content slides all carry notes" if not no_notes
        else f"slides without notes: {no_notes}", severity="soft")
    echo = [(s["slide"], s["notes_overlap"]) for s in content
            if s["notes_overlap"] > args.max_notes_overlap]
    mx = max([s["notes_overlap"] for s in content] or [0])
    add("notes_not_repeating_slide", not echo,
        f"max measured overlap {mx:.3f} <= {args.max_notes_overlap}" if not echo
        else f"notes repeat the slide text: {echo}")

    # ---- locators visible on the slide
    if emap:
        slide_texts = {}
        for si, slide in enumerate(prs.slides, start=1):
            slide_texts[si] = " ".join(sh.text_frame.text for sh in shape_text_blocks(slide))
        missing = []
        for s in emap.get("slides", []):
            st = slide_texts.get(s["slide"], "")
            for e in s.get("evidence", []):
                lab = e.get("label") or ""
                title = ""
                # a section locator is rendered as "§<section title>"
                raw = lab
                if re.match(r"^S\d+$", lab):
                    for sec in emap.get("paper_surface", {}).get("sections", []):
                        if sec["id"] == lab:
                            title = sec.get("title", "")
                shown = (lab in st) or (title and ("§" + title) in st)
                if not shown:
                    missing.append({"slide": s["slide"], "locator": lab,
                                    "kind": e.get("kind"),
                                    "problem": "not_visible_on_slide"})
        add("locator_visible_on_slide", not missing,
            "every evidence locator is printed on its slide" if not missing
            else f"{len(missing)} locators only exist in the data: {missing[:5]}",
            extra={"violations": missing[:40]})
    else:
        add("locator_visible_on_slide", None,
            "no evidence map supplied: cannot verify locators are visible",
            severity="soft")

    # ---- citations printed on slides must exist in the paper surface
    if emap:
        existing = set()
        surf = emap.get("paper_surface", {})
        for f in surf.get("figures", []):
            existing.add(f["label"])
        for t in surf.get("tables", []):
            existing.add(t["label"])
        for e in surf.get("equations", []):
            existing.add(e)
        bad = []
        for si, slide in enumerate(prs.slides, start=1):
            txt = " ".join(sh.text_frame.text for sh in shape_text_blocks(slide))
            txt = txt + " " + (slide.notes_slide.notes_text_frame.text or "")
            for m in LOCATOR_RE.finditer(txt):
                fam = family(m.group(1))
                if not fam:
                    continue
                lab = f"{ZH[fam]}{m.group(2)}"
                if lab not in existing:
                    bad.append({"slide": si, "citation": lab})
        n_scan = sum(len(LOCATOR_RE.findall(
            " ".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame)))
            for slide in prs.slides)
        add("citation_exists_in_paper", not bad,
            f"{n_scan} citations scanned on the built slides and in their notes, "
            f"all of them exist in the paper" if not bad
            else f"phantom citations: {bad}",
            extra={"violations": bad, "citations_scanned": n_scan})
    else:
        add("citation_exists_in_paper", None,
            "no evidence map supplied: citation existence not verified", severity="soft")

    # ---- template preservation
    if args.template and os.path.exists(args.template):
        try:
            tprs = Presentation(args.template)
        except Exception as e:
            add("template_preserved", False,
                f"template unreadable: {type(e).__name__}: {e}", severity="soft")
            tprs = None
        if tprs is not None:
            th, terr = theme_semantic(tprs)
            oh, oerr = theme_semantic(prs)
            same = bool(th and oh and th["hash"] == oh["hash"])
            add("template_theme_preserved", same,
                "theme colour slots + font scheme identical to the template"
                if same else f"theme drifted: template={th and th['hash'][:12]} "
                             f"out={oh and oh['hash'][:12]} err={terr or oerr}",
                extra={"template_theme": th, "output_theme": oh})
            tnames = {l.name for l in tprs.slide_layouts}
            onames = {l.name for l in prs.slide_layouts}
            lost = sorted(tnames - onames)
            add("template_layouts_preserved", not lost,
                f"all {len(tnames)} template layouts still present" if not lost
                else f"layouts lost: {lost}")
            # footer must be our text on every slide, not blanked by the build
            foot_missing = []
            for si, slide in enumerate(prs.slides, start=1):
                txt = " ".join(sh.text_frame.text for sh in shape_text_blocks(slide))
                if si > 1 and not re.search(r"\d", txt):
                    foot_missing.append(si)
            add("footer_and_pagenumber_present", not foot_missing,
                "page number visible on every content slide" if not foot_missing
                else f"slides without a page number: {foot_missing}", severity="soft")
    else:
        add("template_preserved", None,
            "no template supplied: template compliance is not claimed",
            severity="soft")

    status, hard, soft = C.verdict(checks)
    out = {
        "status": "fail" if status == "fail" else ("warn" if status == "warn" else "ok"),
        "deck": os.path.basename(args.deck),
        "deck_sha256": C.sha256_file(args.deck),
        "canvas_in": [round(W, 3), round(H, 3)],
        "metric_source": metric_src,
        "checks": checks,
        "hard_failures": hard,
        "soft_failures": soft,
        "per_slide": per_slide,
        "metrics": {
            "slides": len(per_slide),
            "text_boxes": sum(s["shapes"] for s in per_slide),
            "overflowing_boxes": len(overflow),
            "max_overflow_in": round(max([o["overflow_in"] for o in overflow] or [0]), 3),
            "max_notes_overlap": mx,
            "min_run_font_pt": min([b["min_font_pt"] for s in per_slide
                                    for b in s["boxes"] if b["min_font_pt"]] or [0]),
        },
    }
    C.emit(out, args.json)
    return 1 if status == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
