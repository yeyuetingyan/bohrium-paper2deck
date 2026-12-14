#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the editable deck from a validated plan.

Design rules that are deliberate, not incidental:

* one claim per slide goes into the title slot; bullets are phrases, never
  paragraphs -- the validator has already refused anything longer
* every bullet that has a figure/table source gets a visible locator marker
  (〔图2〕) so the audience can find the evidence without the notes
* speaker notes are written from the plan, never generated from the slide text
* font sizes are FITTED with real metrics and never auto-shrunk by the viewer:
  auto-fit is the mechanism that turns "long sentence in a narrow box" into
  "unreadable 6pt text", which the task statement names as a failure
* the template, when present, keeps its theme/layouts/footers; we only fill it

Output: <out>.pptx plus a build report (geometry, chosen sizes, chosen layouts).
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import layout_metrics as LM  # noqa: E402

EMU_IN = 914400
DEFAULT_W, DEFAULT_H = 13.333, 7.5
MARGIN = 0.55
FOOTER_H = 0.42


def emu(v):
    return int(round(v * EMU_IN))


def set_font(run, name, size_pt, bold=False, color=None, italic=False):
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    run.font.name = name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    if color:
        run.font.color.rgb = RGBColor(*color)


def set_cjk_font(run, name):
    """python-pptx only sets latin; CJK needs the ea face or PowerPoint substitutes."""
    from pptx.oxml.ns import qn
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = rPr.makeelement(qn(tag), {})
            rPr.append(el)
        el.set("typeface", name)


def set_bullet_char(paragraph, char="•", indent_in=0.22, hang_in=0.22):
    """Real PowerPoint bullet (buChar), so the file stays editable as a list."""
    from pptx.oxml.ns import qn
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("marL", str(int(indent_in * EMU_IN)))
    pPr.set("indent", str(int(-hang_in * EMU_IN)))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    bu = pPr.makeelement(qn("a:buChar"), {"char": char})
    pPr.append(bu)


def no_bullet(paragraph):
    from pptx.oxml.ns import qn
    pPr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    pPr.append(pPr.makeelement(qn("a:buNone"), {}))


def kill_autofit(tf):
    """Never let the viewer shrink text: what we measured is what will render."""
    from pptx.enum.text import MSO_AUTO_SIZE
    try:
        tf.auto_size = MSO_AUTO_SIZE.NONE
    except Exception:
        pass
    tf.word_wrap = True


def rect(slide, x, y, w, h, fill=None, line=None, radius=None):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
        emu(x), emu(y), emu(w), emu(h))
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(*fill)
    else:
        shape.fill.background()
    if line:
        shape.line.color.rgb = RGBColor(*line)
        shape.line.width = Pt(1)
    else:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def theme_colors(prs):
    """Accent/text colours straight from the theme, with honest defaults."""
    out = {"accent1": (0x1F, 0x4E, 0x79), "accent2": (0xC0, 0x50, 0x4D),
           "text": (0x22, 0x22, 0x22), "muted": (0x66, 0x66, 0x66),
           "source": "default"}
    try:
        from pptx.oxml.ns import qn
        part = prs.slide_masters[0].part.part_related_by(
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme")
        root = part.blob.decode("utf-8") if isinstance(part.blob, bytes) else ""
        import re
        m = re.search(r'<a:accent1>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', root)
        if m:
            out["accent1"] = tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
            out["source"] = "theme"
        m = re.search(r'<a:accent2>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', root)
        if m:
            out["accent2"] = tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        pass
    return out


def pick_layout(prs, want):
    """Best-effort layout choice by name, reported honestly when it falls back."""
    names = []
    for layout in prs.slide_layouts:
        names.append(layout.name)
    want_low = (want or "").lower()
    alias = {
        "title": ("title slide", "标题幻灯片", "title"),
        "title_bullets": ("title and content", "标题和内容", "content", "正文"),
        "title_table": ("title and content", "标题和内容", "content", "正文"),
        "section": ("section header", "节标题"),
        "blank": ("blank", "空白"),
    }.get(want_low, ())
    for cand in alias:
        for layout in prs.slide_layouts:
            if layout.name.strip().lower() == cand:
                return layout, "name_match"
    for cand in alias:
        for layout in prs.slide_layouts:
            if cand in layout.name.strip().lower():
                return layout, "name_contains"
    return prs.slide_layouts[0], "fallback_first_layout"


def make_display_labels(prs_plan, model):
    """Turn internal locators into things an audience can actually follow.

    A section id (S10) is meaningless on a slide; the section title plus page is
    what a listener needs to find it again. Figure/table labels stay as 图2/表1.
    """
    sec = {}
    if model:
        for s in model.get("sections", []):
            if s.get("title") and s.get("title") != "front":
                sec[s["id"]] = s
    disp = {}
    for sl in prs_plan.get("slides", []):
        for b in (sl.get("bullets") or []):
            for e in ((b.get("evidence") if isinstance(b, dict) else None) or []):
                if not isinstance(e, dict):
                    continue
                lab = str(e.get("label") or "")
                if e.get("kind") == "section" or re.match(r"^S\d+$", lab):
                    s = sec.get(lab)
                    disp[lab] = ("§" + s["title"]) if s else lab
                else:
                    disp[lab] = lab
    return disp


def placeholder_by_idx(layout, idx):
    for ph in layout.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def fill_title(slide, text, size_pt, font_latin, font_cjk, color, box):
    """Put the claim in the layout's title placeholder when there is one."""
    from pptx.util import Emu
    ph = None
    try:
        ph = slide.shapes.title
    except Exception:
        ph = None
    if ph is not None:
        ph.left, ph.top, ph.width, ph.height = (Emu(emu(box[0])), Emu(emu(box[1])),
                                                Emu(emu(box[2])), Emu(emu(box[3])))
        tf = ph.text_frame
    else:
        tf = slide.shapes.add_textbox(emu(box[0]), emu(box[1]),
                                     emu(box[2]), emu(box[3])).text_frame
    kill_autofit(tf)
    tf.clear()
    p = tf.paragraphs[0]
    no_bullet(p)
    r = p.add_run()
    r.text = text
    set_font(r, font_latin, size_pt, bold=True, color=color)
    set_cjk_font(r, font_cjk)
    return tf


def bullets_text_frame(slide, box, plan_bullets, font_latin, font_cjk, size_pt,
                       text_color, accent, disp=None):
    disp = disp or {}
    from pptx.util import Emu, Pt
    tf = slide.shapes.add_textbox(emu(box[0]), emu(box[1]),
                                  emu(box[2]), emu(box[3])).text_frame
    kill_autofit(tf)
    tf.clear()
    first = True
    for b in plan_bullets:
        text = C.norm(b.get("text") if isinstance(b, dict) else b)
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        set_bullet_char(p)
        p.space_after = Pt(8)
        p.line_spacing = 1.15
        r = p.add_run()
        r.text = text
        set_font(r, font_latin, size_pt, color=text_color)
        set_cjk_font(r, font_cjk)
        # visible locator marker: the audience must be able to find the source
        labels = sorted({e.get("label") for e in
                         ((b.get("evidence") if isinstance(b, dict) else None) or [])
                         if isinstance(e, dict) and e.get("label")})
        if labels:
            mr = p.add_run()
            mr.text = "〔" + "·".join(disp.get(l, l) for l in labels) + "〕"
            set_font(mr, font_latin, max(10, size_pt - 6), color=accent)
            set_cjk_font(mr, font_cjk)
    return tf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default=None)
    ap.add_argument("--paper-model", default=None)
    ap.add_argument("--figure-dir", default=None,
                    help="optional directory holding 图1.png / fig1.png etc.")
    ap.add_argument("--font", default=None)
    ap.add_argument("--min-body", type=float, default=14.0)
    ap.add_argument("--max-body", type=float, default=20.0)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    from pptx import Presentation
    from pptx.util import Pt

    plan, err = C.read_json(args.plan)
    if plan is None:
        C.die(f"plan_unreadable: {err}")
    model = None
    if args.paper_model:
        model, merr = C.read_json(args.paper_model)
        if model is None:
            C.die(f"paper_model_unreadable: {merr}")

    font_cjk_path, font_src = C.find_font(prefer_cjk=True, override=args.font)
    font_latin_path, _ = C.find_font(prefer_cjk=False, override=None)
    font_cjk = os.path.splitext(os.path.basename(font_cjk_path))[0] if font_cjk_path else "Arial"
    font_latin = os.path.splitext(os.path.basename(font_latin_path))[0] if font_latin_path else "Arial"
    # PowerPoint family names differ from file names for the Office fonts
    if font_cjk.lower().startswith("simhei"):
        font_cjk = "SimHei"
    elif font_cjk.lower().startswith("msyh"):
        font_cjk = "Microsoft YaHei"
    elif font_cjk.lower().startswith("simsun"):
        font_cjk = "SimSun"
    if font_latin.lower().startswith("arial"):
        font_latin = "Arial"
    elif font_latin.lower().startswith("calibri"):
        font_latin = "Calibri"

    exc = []
    template_used = None
    if args.template and os.path.exists(args.template):
        try:
            prs = Presentation(args.template)
            template_used = args.template
        except Exception as e:
            exc.append({"item": "template_open", "reason": f"{type(e).__name__}: {e}",
                        "impact": "fell back to the built-in 16:9 layout; template "
                                  "inheritance is NOT claimed"})
            prs = Presentation()
    else:
        prs = Presentation()
        if args.template:
            exc.append({"item": "template_missing", "reason": args.template,
                        "impact": "built-in layout used; do not claim template compliance"})

    if not template_used:
        prs.slide_width, prs.slide_height = emu(DEFAULT_W), emu(DEFAULT_H)
    W = prs.slide_width / EMU_IN
    H = prs.slide_height / EMU_IN

    colors = theme_colors(prs)
    accent, muted = colors["accent1"], colors["muted"]
    text_color = colors["text"]
    disp = make_display_labels(plan, model)
    kind_map, snippet_map, kind_of_figure = {}, {}, {}
    if model:
        for f in model.get("figures", []):
            kind_of_figure[f["label"]] = f.get("kind")
    for sl in plan.get("slides", []):
        for b in (sl.get("bullets") or []):
            for e in ((b.get("evidence") if isinstance(b, dict) else None) or []):
                if isinstance(e, dict) and e.get("label"):
                    kind_map.setdefault(e["label"], e.get("kind"))
                    if e.get("kind") == "section":
                        snippet_map.setdefault(e["label"], C.norm(e.get("quote")))

    fig_index = {}
    if model:
        fig_index = {(f["kind"], f["number"]): f for f in model.get("figures", [])}
        for t in model.get("tables", []):
            fig_index[("table", t["number"])] = t

    slides_report = []
    # drop the empty slide python-pptx starts with when building from scratch
    for layout in plan.get("slides", []):
        want = layout.get("layout") or ("title" if layout.get("role") == "title"
                                        else "title_bullets")
        lay, how = pick_layout(prs, want)
        slide = prs.slides.add_slide(lay)

        claim = C.norm(layout.get("claim"))
        is_title = (layout.get("role") == "title")
        track = {"slide": layout.get("n"), "role": layout.get("role"),
                 "layout_requested": want, "layout_used": lay.name,
                 "layout_match": how, "fonts": {}, "boxes": {}, "notes_chars": 0}

        if is_title:
            tbox = (MARGIN, 2.05, W - 2 * MARGIN, 1.75)
            size = LM.fit_font_size(claim, font_cjk_path, tbox[2], tbox[3],
                                    min_pt=22, max_pt=36) or 22
            fill_title(slide, claim, size, font_latin, font_cjk, accent, tbox)
            track["fonts"]["title"] = size
            sub = C.norm(layout.get("subtitle") or "")
            if sub:
                sbox = (MARGIN, 3.95, W - 2 * MARGIN, 0.6)
                ssize = LM.fit_font_size(sub, font_cjk_path, sbox[2], sbox[3],
                                         min_pt=13, max_pt=18) or 13
                tf = slide.shapes.add_textbox(emu(sbox[0]), emu(sbox[1]),
                                              emu(sbox[2]), emu(sbox[3])).text_frame
                kill_autofit(tf)
                tf.clear()
                p = tf.paragraphs[0]
                no_bullet(p)
                r = p.add_run()
                r.text = sub
                set_font(r, font_latin, ssize, color=muted)
                set_cjk_font(r, font_cjk)
                track["fonts"]["subtitle"] = ssize
        else:
            tbox = (MARGIN, 0.40, W - 2 * MARGIN, 1.02)
            tsize = LM.fit_font_size(claim, font_cjk_path, tbox[2], tbox[3],
                                     min_pt=20, max_pt=30) or 20
            fill_title(slide, claim, tsize, font_latin, font_cjk, accent, tbox)
            track["boxes"]["title"] = tbox
            track["fonts"]["title"] = tsize

            bl = layout.get("bullets") or []
            labels = []
            for b in bl:
                for e in ((b.get("evidence") if isinstance(b, dict) else None) or []):
                    if isinstance(e, dict) and e.get("label"):
                        labels.append(e["label"])
            labels = sorted(set(labels))
            has_card = bool(labels)
            card_w = 3.55 if has_card else 0.0
            body_w = W - 2 * MARGIN - (card_w + 0.35 if has_card else 0.0)
            body_h = H - 0.40 - 1.02 - 0.20 - FOOTER_H - 0.50
            body_box = (MARGIN, 1.55, body_w, body_h)
            def marker_for(b):
                labels = sorted({e.get("label") for e in
                                 ((b.get("evidence") if isinstance(b, dict) else None) or [])
                                 if isinstance(e, dict) and e.get("label")})
                if not labels:
                    return ""
                return "〔" + "·".join(disp.get(l, l) for l in labels) + "〕"

            # measure with the *real* marker text, not a placeholder: the marker
            # is part of the line and an under-measured line is exactly how
            # "long sentence in a narrow box" sneaks past the gate
            bullet_txt = "\n".join(
                C.norm(b.get("text") if isinstance(b, dict) else b) + marker_for(b)
                for b in bl)
            bsize = LM.fit_font_size(bullet_txt, font_cjk_path, body_w - 0.3, body_h,
                                     min_pt=args.min_body, max_pt=args.max_body) or args.min_body
            track["fonts"]["body"] = bsize
            # centre the bullet block vertically: a three-line slide pinned to the
            # top of a 5in box reads as an unfinished deck
            need = LM.text_height_in(bullet_txt, font_cjk_path, bsize, body_w - 0.3, 1.15,
                                     space_after_pt=8.0, n_paragraphs=len(bl))
            top = body_box[1] + max(0.0, (body_h - need) / 2.0)
            body_box = (body_box[0], round(top, 3), body_box[2], round(min(body_h, need + 0.15), 3))
            track["boxes"]["body"] = body_box
            bullets_text_frame(slide, body_box, bl, font_latin, font_cjk, bsize,
                               text_color, accent, disp)

            if has_card:
                cx = W - MARGIN - card_w
                card_box = (cx, 1.55, card_w, body_h)
                track["boxes"]["evidence_card"] = card_box
                rect(slide, cx, 1.55, card_w, body_h,
                     fill=(0xF4, 0xF7, 0xFA), line=accent, radius=True)
                tf = slide.shapes.add_textbox(emu(cx + 0.16), emu(1.62),
                                              emu(card_w - 0.32),
                                              emu(body_h - 0.16)).text_frame
                kill_autofit(tf)
                tf.clear()
                head = tf.paragraphs[0]
                no_bullet(head)
                hr = head.add_run()
                hr.text = "证据定位"
                set_font(hr, font_latin, 11, bold=True, color=accent)
                set_cjk_font(hr, font_cjk)
                shown = 0
                for lab in labels:
                    if shown >= 3:
                        break
                    shown += 1
                    cap = ""
                    page = None
                    if model:
                        for f in model.get("figures", []):
                            if f["label"] == lab:
                                cap, page = f.get("caption", ""), f.get("page")
                        for t in model.get("tables", []):
                            if t["label"] == lab:
                                cap, page = t.get("caption", ""), t.get("page")
                    # For a figure/table the caption is the useful anchor. For a
                    # section the caption is just its title (already shown as
                    # "§引言"), so the *quoted sentence* is what tells the reader
                    # where the claim comes from.
                    sub = cap
                    kind = kind_map.get(lab)
                    if kind == "section":
                        sub = snippet_map.get(lab, "")
                    elif kind == "figure" and kind_of_figure.get(lab) == "schematic":
                        sub = "示意图（非实验数据）：" + cap
                    p = tf.add_paragraph()
                    no_bullet(p)
                    p.space_before = Pt(8)
                    r = p.add_run()
                    r.text = f"{disp.get(lab, lab)}" + (f"（p.{page}）" if page else "")
                    set_font(r, font_latin, 11.5, bold=True, color=text_color)
                    set_cjk_font(r, font_cjk)
                    if sub:
                        p2 = tf.add_paragraph()
                        no_bullet(p2)
                        r2 = p2.add_run()
                        r2.text = sub[:64]
                        set_font(r2, font_latin, 10, color=muted)
                        set_cjk_font(r2, font_cjk)
                    img = None
                    if args.figure_dir:
                        num = re.sub(r"\D", "", lab)
                        for name in (f"{lab}.png", f"{lab}.jpg",
                                     f"fig{num}.png", f"fig{num}.jpg"):
                            fp = os.path.join(args.figure_dir, name)
                            if os.path.exists(fp):
                                img = fp
                                break
                    p3 = tf.add_paragraph()
                    no_bullet(p3)
                    r3 = p3.add_run()
                    if img:
                        r3.text = "原图已嵌入" if kind != "table" else "表图已嵌入"
                    elif kind == "section":
                        r3.text = "定位：章节 + 原文引用"
                    else:
                        r3.text = "图未提供，仅保留编号与图注"
                    set_font(r3, font_latin, 10, italic=True,
                             color=(0x8A, 0x8A, 0x8A))
                    set_cjk_font(r3, font_cjk)
                    if img and shown == 1:
                        try:
                            from PIL import Image
                            with Image.open(img) as im:
                                iw, ih = im.size
                            avail_w = card_w - 0.34
                            avail_h = body_h - 1.5
                            scale = min(avail_w / iw, avail_h / ih)
                            slide.shapes.add_picture(img, emu(cx + 0.17),
                                                     emu(1.55 + body_h - avail_h - 0.1),
                                                     emu(iw * scale), emu(ih * scale))
                            track["figure_embedded"] = True
                        except Exception as e:
                            exc.append({"item": "figure_embed", "reason": str(e),
                                        "impact": f"{lab} shown as caption only"})
                track["evidence_card_labels"] = labels

        # ---- footer + page number (template placeholders when they exist)
        short = C.norm((plan.get("deck") or {}).get("footer") or
                       (plan.get("deck") or {}).get("title") or "")[:36]
        fbox = (MARGIN, H - FOOTER_H - 0.05, W - 2 * MARGIN - 0.9, 0.3)
        tf = slide.shapes.add_textbox(emu(fbox[0]), emu(fbox[1]),
                                      emu(fbox[2]), emu(fbox[3])).text_frame
        kill_autofit(tf)
        tf.clear()
        p = tf.paragraphs[0]
        no_bullet(p)
        r = p.add_run()
        r.text = short
        set_font(r, font_latin, 10, color=muted)
        set_cjk_font(r, font_cjk)
        pbox = (W - MARGIN - 0.75, H - FOOTER_H - 0.05, 0.75, 0.3)
        tfp = slide.shapes.add_textbox(emu(pbox[0]), emu(pbox[1]),
                                       emu(pbox[2]), emu(pbox[3])).text_frame
        kill_autofit(tfp)
        tfp.clear()
        pp = tfp.paragraphs[0]
        no_bullet(pp)
        pp.alignment = 2  # right
        rp = pp.add_run()
        rp.text = str(layout.get("n"))
        set_font(rp, font_latin, 10, color=muted)
        track["boxes"]["footer"] = fbox
        track["boxes"]["page_number"] = pbox
        track["footer_text"] = short

        # ---- notes: written by the model, never copied from the slide
        notes = C.norm(layout.get("notes"))
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
            track["notes_chars"] = round(C.cjk_len(notes), 1)

        if not track.get("evidence_card_labels"):
            track["evidence_card_labels"] = []
        slides_report.append(track)

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    prs.save(args.out)

    report = {
        "status": "ok",
        "deck": os.path.basename(args.out),
        "deck_bytes": os.path.getsize(args.out),
        "deck_sha256": C.sha256_file(args.out),
        "slides": len(slides_report),
        "canvas_in": [round(W, 3), round(H, 3)],
        "template": C.file_facts(args.template) if args.template else None,
        "template_used": bool(template_used),
        "theme": {"accent1": "#%02X%02X%02X" % accent, "source": colors["source"]},
        "fonts": {"latin_face": font_latin, "cjk_face": font_cjk,
                  "cjk_file": font_cjk_path, "found": font_src,
                  "metric_source": LM.metric_source(font_cjk_path)},
        "autofit": "disabled (MSO_AUTO_SIZE.NONE) - text is fitted by measurement",
        "per_slide": slides_report,
        "exceptions": exc,
    }
    C.emit(report, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
