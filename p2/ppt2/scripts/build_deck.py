#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build an editable academic slide deck from a plan.json.

Design goals
------------
1. Every slide carries ONE claim; body text is a speaking outline, not paragraphs.
2. Each slide records page-level evidence (paper page / figure / table / quote),
   printed in the footer and exported to evidence.json.
3. Speaker notes are separated from slide text: transition + emphasis + backup.
4. Text never overflows: measured with real font metrics, font size shrinks in
   bounded steps; if it still does not fit, the overflow is reported, not hidden.
5. Works with a supplied template (master/layout/theme preserved) or standalone.

Usage:
  python build_deck.py plan.json --out out/deck.pptx [--template tpl.pptx]
                                  [--evidence out/evidence.json] [--strict]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import struct
import traceback

import _deps

# ★ 依赖软导入：容器里不一定有这些库，**模块顶层裸 import 会让整个脚本崩在 import 行**
#   （本文件还被 check_deck.py `from build_deck import wrap_count` 借函数用，
#   所以它必须"缺 pptx 也能被 import"）。缺了就登记降级，main() 里明说做不到并以 3 退出。
try:
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
    _PPTX_ERROR = None
except Exception as _e:                                  # noqa: BLE001
    Presentation = None
    Inches = Pt = Emu = None
    RGBColor = PP_ALIGN = MSO_ANCHOR = MSO_SHAPE = PP_PLACEHOLDER = None
    _PPTX_ERROR = "%s: %s" % (type(_e).__name__, _e)
    _deps.add("python-pptx", _PPTX_ERROR, "建稿能力不可用（未运行），不是「跑过了」")

_PIL = _deps.require("PIL", attrs=("Image", "ImageFont"))
Image = _PIL.Image if _PIL is not None else None
ImageFont = _PIL.ImageFont if _PIL is not None else None

# ---------------------------------------------------------------- typography
# 缺 pptx 时这些常量没有意义（main 会先退出），但不能让 import 期就炸。
if RGBColor is not None:
    NAVY = RGBColor(0x14, 0x2B, 0x45)
    INK = RGBColor(0x1A, 0x1A, 0x1A)
    GRAY = RGBColor(0x5A, 0x64, 0x70)
    LIGHT = RGBColor(0xE8, 0xEC, 0xF1)
    ACCENT = RGBColor(0x0F, 0x6E, 0x7E)
    WHITE = RGBColor(0xFF, 0xFF, 0xFF)
    BG = RGBColor(0xFA, 0xFB, 0xFC)
else:                                                    # pragma: no cover
    NAVY = INK = GRAY = LIGHT = ACCENT = WHITE = BG = None

LATIN_FONT = "Arial"
EA_FONT = "Noto Sans CJK SC"

SW, SH = 13.333, 7.5          # 16:9 inches
M = 0.62                       # outer margin
CW = SW - 2 * M                # content width

_FONT_CACHE = {}


def image_size(path):
    """图片像素尺寸：有 Pillow 用 Pillow，没有就读文件头（纯 stdlib）。

    ★ 只为拿个 (w, h) 就把 Pillow 变成硬依赖不值得：容器里没 Pillow 时
      建稿会整步失败。PNG / GIF / JPEG 的尺寸都在文件头里，stdlib 就够。
      真读不出来才退回 (1, 1) 并登记降级 —— 比例会错，所以必须留痕。
    """
    if Image is not None:
        try:
            with Image.open(path) as im:
                return im.size
        except Exception:
            pass
    try:
        with open(path, "rb") as f:
            head = f.read(64)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", head[16:24])
            return int(w), int(h)
        if head[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", head[6:10])
            return int(w), int(h)
        if head[:2] == b"\xff\xd8":                     # JPEG：扫到 SOFn 段
            with open(path, "rb") as f:
                data = f.read()
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0xD9):
                    i += 2
                    continue
                seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return int(w), int(h)
                i += 2 + seg_len
    except Exception:
        pass
    _deps.note("image-size", "读不出 %s 的像素尺寸" % os.path.basename(path),
               "按 1:1 处理，图片比例可能被误判")
    return 1, 1


def _font(size_pt, bold=False):
    key = (round(size_pt, 1), bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    path = None
    try:
        import matplotlib
        base = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
        path = os.path.join(base, "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
    except Exception:
        path = None
    if not path or not os.path.exists(path):
        path = "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"
    try:
        f = ImageFont.truetype(path, int(size_pt * 4))   # 4 px per pt at 288 dpi
    except Exception:
        f = None
    _FONT_CACHE[key] = f or "fallback"
    return _FONT_CACHE[key]


def text_width_pt(text, size_pt, bold=False):
    f = _font(size_pt, bold)
    total = 0.0
    if f == "fallback":
        return len(text) * size_pt * 0.55
    for ch in text:
        if ord(ch) > 0x2E7F:              # CJK / full-width
            total += size_pt * 1.0
        else:
            total += f.getlength(ch) / 4.0
    return total


def wrap_count(text, size_pt, width_pt, bold=False):
    """Number of rendered lines for a paragraph at a fixed width."""
    if not text:
        return 1
    lines, cur = 1, 0.0
    for ch in text:
        w = size_pt * 1.0 if ord(ch) > 0x2E7F else _font(size_pt, bold).getlength(ch) / 4.0 \
            if _font(size_pt, bold) != "fallback" else size_pt * 0.55
        if cur + w > width_pt:
            lines += 1
            cur = w
        else:
            cur += w
    return lines


# ---------------------------------------------------------------- utilities
def set_run_font(run, size, bold=False, color=INK, italic=False):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = color
    f.name = LATIN_FONT
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
    if ea is None:
        from lxml import etree
        ea = etree.SubElement(rPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
    ea.set("typeface", EA_FONT)


# ★ 默认参数在 **import 时求值**：`shape=MSO_SHAPE.RECTANGLE` 会在缺 pptx 时把
#   `import build_deck` 直接炸掉（check_deck 借 wrap_count 时也会被连坐）。
#   所以在函数体里再取默认值。
def add_box(slide, x, y, w, h, fill=None, line=None, shape=None):
    if shape is None:
        shape = MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(0.75)
    shp.shadow.inherit = False
    if shp.has_text_frame:
        shp.text_frame.text = ""
    return shp


def add_text(slide, x, y, w, h, text, size=18, bold=False, color=INK,
             align=None, anchor=None, line_spacing=1.12,
             space_after=0, italic=False):
    # 默认值在函数体里取（import 期求值会因缺 pptx 而炸，见 add_box 的注释）
    align = PP_ALIGN.LEFT if align is None else align
    anchor = MSO_ANCHOR.TOP if anchor is None else anchor
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    if space_after:
        p.space_after = Pt(space_after)
    r = p.add_run()
    r.text = text
    set_run_font(r, size, bold, color, italic)
    return tb


def add_bullets(slide, x, y, w, h, items, size=18, color=INK, sub_size=None,
                bullet_color=ACCENT, anchor=None):
    """items: [{'text':..., 'level':0}] with measured fitting."""
    anchor = MSO_ANCHOR.TOP if anchor is None else anchor
    sub_size = sub_size or max(13, size - 3)
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    first = True
    for it in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        lvl = int(it.get("level", 0))
        sz = size if lvl == 0 else sub_size
        p.line_spacing = 1.12
        p.space_after = Pt(9 if lvl == 0 else 4)
        if lvl > 0:
            p.level = 1
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(int(Inches(0.34))))
        mark = "•  " if lvl == 0 else "–  "
        run = p.add_run()
        run.text = mark
        set_run_font(run, sz, True, bullet_color if lvl == 0 else GRAY)
        run2 = p.add_run()
        run2.text = it["text"]
        set_run_font(run2, sz, lvl == 0 and False, color if lvl == 0 else GRAY)
    return tb


def fit_bullets(items, w_in, h_in, start=20, floor=13, sub_ratio=0.86):
    """Largest size at which bullets fit inside the box."""
    w_pt, h_pt = w_in * 72, h_in * 72
    size = start
    while size >= floor:
        total = 0.0
        for it in items:
            lvl = int(it.get("level", 0))
            sz = size if lvl == 0 else size * sub_ratio
            indent = 0 if lvl == 0 else 18
            total += wrap_count(("•  " if lvl == 0 else "–  ") + it["text"], sz,
                                w_pt - indent) * sz * 1.12
            total += (8 if lvl == 0 else 4)
        if total <= h_pt:
            return round(size, 1)
        size -= 0.5
    return floor


# ---------------------------------------------------------------- chrome
def chrome(slide, deck, page_no, total, evidence_line=""):
    """Accent rail, footer, page number, evidence line."""
    add_box(slide, 0, 0, 0.11, SH, fill=ACCENT)
    # footer
    add_box(slide, M, SH - 0.62, CW, 0.012, fill=LIGHT)
    add_text(slide, M, SH - 0.55, CW - 1.0, 0.26,
             deck.get("short_title", ""), 9, False, GRAY)
    add_text(slide, SW - M - 0.8, SH - 0.55, 0.8, 0.26,
             f"{page_no} / {total}", 9, False, GRAY, PP_ALIGN.RIGHT)
    if evidence_line:
        add_text(slide, M, SH - 0.30, CW - 0.9, 0.24, evidence_line, 10, False, ACCENT)


def evidence_line(ev):
    """Compact, deduplicated source line: 图 1 p.3 · 表 2 p.8 · §Results p.8"""
    if not ev:
        return ""
    seen, parts = set(), []
    for e in ev:
        kind = e.get("kind", "")
        lab = (e.get("label") or "").strip()
        page = e.get("page")
        if kind in ("figure", "table"):
            num = re.sub(r"^(figure|fig\.?|table)\s*", "", lab, flags=re.I).strip()
            tag = ("图 " if kind == "figure" else "表 ") + num
        elif kind == "section":
            name = re.sub(r"^\d+(\.\d+)*\.?\s*", "", lab).strip()
            tag = "§" + name[:40] if name else "§"
        else:
            tag = "正文"
        item = f"{tag} p.{page}" if page else tag
        if item not in seen:
            seen.add(item)
            parts.append(item)
    return "来源：" + " · ".join(parts[:3])


def append_evidence_to_notes(notes, src):
    """Keep page-level source locator in the speaker notes as well.

    The template's footer placeholder is sometimes absent from the slide, so
    the visible evidence line alone cannot carry the per-page source.  Notes
    already hold the narration; appending one short source line gives every
    slide a durable locator without changing its layout.
    """
    if not src:
        return notes or ""
    text = (notes or "").rstrip()
    if src in text:
        return notes or ""
    return (text + "\n\n" + src) if text else src


def fill_empty_footer_placeholder(slide, src):
    """Fill an existing-but-empty FOOTER placeholder; never overwrite template text."""
    if not src:
        return None
    for ph in slide.placeholders:
        if "FOOTER" in str(ph.placeholder_format.type):
            try:
                before = ph.text_frame.text or ""
            except Exception:
                return None
            if not before.strip():
                try:
                    ph.text_frame.text = src
                    # 页脚常无显式字号；显式给 10pt 满足 check_deck 的 10pt 下限，
                    # 避免按默认 32pt 估算误报溢出或 min_font_floor 告警。
                    for p in ph.text_frame.paragraphs:
                        for r in p.runs:
                            r.font.size = Pt(10)
                    return {"placeholder_idx": ph.placeholder_format.idx,
                            "name": ph.name, "before": before[:200],
                            "after": src[:200], "changed": True}
                except Exception:
                    return None
            return None
    return None


def xy_crop(rect, pw, ph):
    """Fractional (left, top, right, bottom) crop for a PDF-space rect."""
    if isinstance(rect, dict):
        rect = (rect.get("x0", 0), rect.get("y0", 0), rect.get("x1", 0), rect.get("y1", 0))
    try:
        x0, y0, x1, y1 = [float(v) for v in rect]
    except (TypeError, ValueError):
        return None
    if not pw or not ph:
        return None
    l = min(max(x0 / pw, 0.0), 1.0)
    t = min(max(y0 / ph, 0.0), 1.0)
    r = min(max(x1 / pw, 0.0), 1.0)
    b = min(max(y1 / ph, 0.0), 1.0)
    return (l, t, r, b)


def add_figure_image(slide, img_path, x, y, w_avail, h_avail, crop=None):
    """Place an image inside the box, optionally cropping the source first.

    Figure regions captured from a PDF often include the caption or a sliver of
    the surrounding column; cropping to the detected region keeps the slide
    readable without distorting the artwork.
    """
    iw, ih = image_size(img_path)
    full_ar = (iw / ih) if ih else 1.0
    if crop:
        l, t, r, b = crop
        if not (0 <= l < r <= 1 and 0 <= t < b <= 1):
            crop = None
        elif Image is None:
            # ★ 有 Pillow 才能裁；没有就**不裁**并留痕 —— 裁不了不等于可以假装裁了。
            _deps.note("Pillow", "无 Pillow，figure.crop 无法执行（%s）"
                       % os.path.basename(img_path),
                       "按原图整幅放置：图注或空隙可能入画，需人工看一眼")
            crop = None
        else:
            with Image.open(img_path) as im:
                box = (int(l * iw), int(t * ih), int(r * iw), int(b * ih))
                if box[2] - box[0] > 8 and box[3] - box[1] > 8:
                    im2 = im.crop(box)
                    iw, ih = im2.size
                    out = img_path + ".crop.png"
                    im2.save(out)
                    img_path = out
                else:
                    crop = None
    ar = iw / ih
    if ar > full_ar * 2.2:                 # clip looks degenerate
        img_path, ar = img_path.replace(".crop.png", ""), full_ar
    w, h = w_avail, w_avail / ar
    if h > h_avail:
        h, w = h_avail, h_avail * ar
    x = x + (w_avail - w) / 2
    slide.shapes.add_picture(img_path, Inches(x), Inches(y), Inches(w), Inches(h))
    return w, h


def slide_header(slide, kicker, title, subtitle=None):
    add_text(slide, M, 0.42, CW, 0.28, kicker or "", 12, True, ACCENT)
    # Title sizing: keep within two lines, and reserve the room those two lines
    # actually take. Measured width underestimates bold type, so apply a margin.
    size = 30
    while size > 21 and wrap_count(title, size, CW * 72 * 0.94, True) > 2:
        size -= 1
    lines = max(1, min(2, wrap_count(title, size, CW * 72 * 0.94, True)))
    add_text(slide, M, 0.72, CW, 1.0, title, size, True, NAVY, line_spacing=1.02)
    y = 0.72 + lines * (size * 1.16 / 72.0) + 0.05
    if subtitle:
        sub_lines = max(1, min(2, wrap_count(subtitle, 13, CW * 72 * 0.98)))
        add_text(slide, M, y, CW, 0.4, subtitle, 13, False, GRAY)
        y += sub_lines * 0.235 + 0.05
    add_box(slide, M, y + 0.05, 1.05, 0.035, fill=ACCENT)
    return y + 0.24


# ---------------------------------------------------------------- layouts
def base_slide(prs, use_layout=None):
    if use_layout is not None:
        return prs.slides.add_slide(use_layout)
    blank = prs.slide_layouts[6] if len(prs.slide_layouts) > 6 else prs.slide_layouts[-1]
    return prs.slides.add_slide(blank)


def layout_title(s, sl, deck):
    add_box(s, 0, 0, SW, SH, fill=NAVY)
    add_box(s, 0, 0, 0.14, SH, fill=ACCENT)
    add_text(s, M + 0.25, 1.55, CW - 0.9, 0.32,
             deck.get("kicker", "学术汇报"), 13, True, RGBColor(0x8F, 0xC7, 0xD1))
    title = sl.get("title", "")
    size = 40
    while size > 26 and wrap_count(title, size, (CW - 0.9) * 72, True) > 3:
        size -= 2
    add_text(s, M + 0.25, 1.95, CW - 0.9, 2.0, title, size, True, WHITE, line_spacing=1.05)
    y = 1.95 + 0.62 * wrap_count(title, size, (CW - 0.9) * 72, True)
    if sl.get("subtitle"):
        add_text(s, M + 0.25, y + 0.15, CW - 1.4, 0.9, sl["subtitle"], 16, False,
                 RGBColor(0xD5, 0xDF, 0xE8), line_spacing=1.2)
    meta = " · ".join(x for x in [sl.get("authors", ""), sl.get("venue", "")] if x)
    if meta:
        add_text(s, M + 0.25, SH - 1.35, CW - 1.4, 0.3, meta, 12, False,
                 RGBColor(0x9F, 0xAE, 0xBE))
    if sl.get("takeaway"):
        add_box(s, M + 0.25, SH - 0.95, 0.05, 0.30, fill=ACCENT)
        add_text(s, M + 0.45, SH - 0.97, CW - 1.4, 0.36, sl["takeaway"], 13, True, WHITE)


def layout_section(s, sl, deck):
    add_box(s, 0, 0, SW, SH, fill=BG)
    add_box(s, 0, 0, 0.11, SH, fill=ACCENT)
    add_text(s, M, 2.7, 1.2, 0.9, sl.get("number", ""), 54, True, RGBColor(0xC9, 0xD3, 0xDD))
    add_text(s, M + 1.25, 2.62, CW - 1.6, 1.0, sl.get("title", ""), 32, True, NAVY)
    if sl.get("claim"):
        add_text(s, M + 1.25, 3.62, CW - 1.6, 0.8, sl["claim"], 15, False, GRAY)


def layout_bullets(s, sl, deck):
    y = slide_header(s, sl.get("kicker"), sl.get("title", ""), sl.get("subtitle"))
    items = sl.get("bullets") or []
    bottom = SH - 0.85
    h = bottom - y
    size = fit_bullets(items, CW, h, 22, 15)
    if items:
        # start right under the title: centring left a dead band on short lists
        add_bullets(s, M, y + 0.18, CW, h - 0.2, items, size=size,
                    anchor=MSO_ANCHOR.TOP)
    else:
        # an empty body reads as a broken page; say so in the deck itself
        add_text(s, M, y + h / 2 - 0.2, CW, 0.4,
                 "（本页要点待补：论文该节无可用短句）", 13, False, GRAY, PP_ALIGN.CENTER)
    return size


def layout_bullets_side(s, sl, deck):
    """Body bullets with a callout card on the right (used when plan says side)."""
    y = slide_header(s, sl.get("kicker"), sl.get("title", ""), sl.get("subtitle"))
    items = sl.get("bullets", [])
    h = SH - 0.95 - y
    size = fit_bullets(items, CW * (0.62 if sl.get("side") else 1.0) - 0.15, h, 22, 14)

    if sl.get("side"):
        # callout card on the right
        cx, cw = M + CW * 0.655, CW * 0.345
        add_box(s, cx, y + 0.05, cw, h - 0.1, fill=RGBColor(0xF1, 0xF6, 0xF8))
        add_box(s, cx, y + 0.05, 0.045, h - 0.1, fill=ACCENT)
        add_text(s, cx + 0.22, y + 0.2, cw - 0.44, 0.3, sl["side"].get("title", ""), 12, True, ACCENT)
        add_text(s, cx + 0.22, y + 0.55, cw - 0.44, h - 0.75,
                 sl["side"].get("text", ""), 12.5, False, INK, line_spacing=1.2,
                 anchor=MSO_ANCHOR.MIDDLE)
        add_bullets(s, M, y + 0.05, CW * 0.615, h, items, size=size,
                    anchor=MSO_ANCHOR.MIDDLE)
    else:
        add_bullets(s, M, y + 0.05, CW, h, items, size=size, anchor=MSO_ANCHOR.MIDDLE)
    return size


def layout_figure(s, sl, deck):
    fig = sl.get("figure") or {}
    y = slide_header(s, sl.get("kicker"), sl.get("title", ""), sl.get("subtitle"))
    bottom = SH - (1.05 if fig.get("caption") else 0.8)
    avail_h = bottom - y - 0.05
    with_caption = bool(fig.get("caption"))

    img_path = fig.get("path")
    if img_path and not os.path.isabs(img_path) and deck.get("base_dir"):
        img_path = os.path.join(deck["base_dir"], img_path)
    if img_path and os.path.exists(img_path):
        crop = None
        if fig.get("clip") and fig.get("page_size"):
            crop = xy_crop(fig["clip"], fig["page_size"][0], fig["page_size"][1])
        side_items = sl.get("bullets", [])
        w_area = CW * (0.60 if side_items else 1.0)
        w, h = add_figure_image(s, img_path, M, y + 0.02, w_area, avail_h, crop)
        if side_items:
            add_bullets(s, M + CW * 0.635, y + 0.05, CW * 0.365, avail_h,
                        side_items, size=fit_bullets(side_items, CW * 0.365, avail_h, 15, 11))
        cap_y = y + 0.02 + h + 0.06
    else:
        add_box(s, M, y, CW, avail_h, fill=LIGHT)
        add_text(s, M, y + avail_h / 2 - 0.2, CW, 0.4,
                 "[图缺失：请检查 PDF 图像提取] " + (fig.get("label") or ""), 13, False, GRAY,
                 PP_ALIGN.CENTER)
        cap_y = y + avail_h - 0.4

    if with_caption and cap_y < SH - 0.95:
        cap = f"{fig.get('label', '')}  {fig['caption']}"
        size = 10.5
        while size > 8 and wrap_count(cap, size, (CW * (0.60 if sl.get('bullets') else 1.0)) * 72) > 2:
            size -= 0.5
        add_text(s, M, cap_y, CW * (0.60 if sl.get("bullets") else 1.0), 0.45,
                 cap, size, False, GRAY, line_spacing=1.05)


def layout_table(s, sl, deck):
    tab = sl.get("table") or {}
    y = slide_header(s, sl.get("kicker"), sl.get("title", ""), sl.get("subtitle"))
    rows = tab.get("rows") or []
    if not rows:
        add_text(s, M, y, CW, 0.5, "[表缺失]", 14, False, GRAY)
        return
    n_rows, n_cols = len(rows), max(len(r) for r in rows)
    bottom = SH - (1.05 if tab.get("caption") else 0.85)
    avail_h = bottom - y
    row_h = min(0.42, avail_h / n_rows)
    size = 12
    while size > 8 and row_h < (size / 72.0) * 1.55:
        size -= 0.5
    total_h = row_h * n_rows
    total_w = min(CW, 1.35 * n_cols + 2.2)
    left = M + (CW - total_w) / 2
    tbl = s.shapes.add_table(n_rows, n_cols, Inches(left), Inches(y),
                             Inches(total_w), Inches(total_h)).table
    for c in range(n_cols):
        tbl.columns[c].width = Emu(int(Inches(total_w) / n_cols))
    for ri, row in enumerate(rows):
        tbl.rows[ri].height = Emu(int(Inches(row_h)))
        for ci in range(n_cols):
            cell = tbl.cell(ri, ci)
            cell.text = ""
            cell.margin_left = Inches(0.07)
            cell.margin_right = Inches(0.05)
            cell.margin_top = Inches(0.02)
            cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if (ri == 0 and tab.get("header", True)) else (
                RGBColor(0xF4, 0xF7, 0xF9) if ri % 2 else WHITE)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = str(row[ci]) if ci < len(row) else ""
            set_run_font(r, size, ri == 0 and tab.get("header", True),
                         WHITE if (ri == 0 and tab.get("header", True)) else INK)
    if tab.get("caption"):
        cap = f"{tab.get('label', '')}  {tab['caption']}"
        add_text(s, M, y + total_h + 0.08, CW, 0.4, cap, 10, False, GRAY)


def layout_comparison(s, sl, deck):
    """Two boxes side by side: left list vs right list."""
    y = slide_header(s, sl.get("kicker"), sl.get("title", ""), sl.get("subtitle"))
    cols = sl.get("columns") or []
    n = max(1, len(cols))
    gap = 0.3
    cw = (CW - gap * (n - 1)) / n
    h = SH - 0.95 - y - 0.05
    for i, col in enumerate(cols):
        x = M + i * (cw + gap)
        card_fill = RGBColor(0xF1, 0xF6, 0xF8) if i % 2 == 0 else RGBColor(0xF7, 0xF6, 0xF2)
        add_box(s, x, y, cw, h, fill=card_fill)
        add_box(s, x, y, cw, 0.05, fill=ACCENT if i % 2 == 0 else NAVY)
        add_text(s, x + 0.25, y + 0.18, cw - 0.5, 0.4, col.get("title", ""), 14, True, NAVY)
        items = [{"text": t} if isinstance(t, str) else t for t in col.get("items", [])]
        add_bullets(s, x + 0.25, y + 0.62, cw - 0.5, h - 0.8, items, size=13.5)


def layout_closing(s, sl, deck):
    add_box(s, 0, 0, SW, SH, fill=NAVY)
    add_box(s, 0, 0, 0.14, SH, fill=ACCENT)
    add_text(s, M + 0.25, 2.15, CW - 1.2, 0.35,
             sl.get("kicker", "结论"), 13, True, RGBColor(0x8F, 0xC7, 0xD1))
    add_text(s, M + 0.25, 2.55, CW - 1.2, 1.2, sl.get("title", "谢谢"), 36, True, WHITE)
    if sl.get("claim"):
        add_text(s, M + 0.25, 3.75, CW - 1.4, 1.4, sl["claim"], 17, False,
                 RGBColor(0xD5, 0xDF, 0xE8), line_spacing=1.3)
    if sl.get("footer"):
        add_text(s, M + 0.25, SH - 1.15, CW - 1.4, 0.4, sl["footer"], 11, False,
                 RGBColor(0x9F, 0xAE, 0xBE))


LAYOUTS = {"title": layout_title, "section": layout_section, "bullets": layout_bullets,
           "figure": layout_figure, "table": layout_table, "comparison": layout_comparison,
           "closing": layout_closing}


# ---------------------------------------------------------------- template mode
def find_layout(prs, kind):
    names = {
        "title": ["title slide", "标题幻灯片", "标题"],
        "section": ["section header", "节标题", "分节"],
        "bullets": ["title and content", "标题和内容", "内容"],
        "figure": ["title and content", "标题和内容", "内容", "title only", "仅标题"],
        "table": ["title and content", "标题和内容", "内容", "title only", "仅标题"],
        "comparison": ["two content", "两栏内容", "比较"],
        "closing": ["title slide", "标题幻灯片", "标题"],
    }.get(kind, ["title and content", "标题和内容"])
    for want in names:
        for lay in prs.slide_layouts:
            if want in (lay.name or "").lower():
                return lay
    return None


def fill_placeholders(slide, sl):
    """Fill title/body/picture placeholders when a template layout was used."""
    filled = set()
    for ph in slide.placeholders:
        t = ph.placeholder_format.type
        idx = ph.placeholder_format.idx
        name = (ph.name or "").lower()
        if idx in filled:
            continue
        if "title" in name or idx == 0:
            ph.text_frame.text = sl.get("title", "")
            filled.add(idx)
        elif "subtitle" in name:
            ph.text_frame.text = sl.get("subtitle", "")
            filled.add(idx)
        elif "body" in name or "content" in name or idx == 1:
            items = sl.get("bullets") or []
            tf = ph.text_frame
            tf.text = ""
            for i, it in enumerate(items):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = ("•  " if int(it.get("level", 0)) == 0 else "–  ") + it["text"]
                p.level = int(it.get("level", 0))
            filled.add(idx)


def _placeholder(slide, kinds):
    """First placeholder whose type is in kinds (PP_PLACEHOLDER members)."""
    for ph in slide.placeholders:
        if ph.placeholder_format.type in kinds:
            return ph
    return None


def fit_placeholder_title(ph, max_lines=2, min_pt=18):
    """Shrink template title text until it fits the placeholder box."""
    tf = ph.text_frame
    text = tf.text.strip()
    if not text:
        return
    w_in = ph.width / 914400.0 - 0.1
    h_in = ph.height / 914400.0 - 0.05
    size = 40
    while size > min_pt:
        lines = wrap_count(text, size, w_in * 72, True)
        if lines <= max_lines and lines * size * 1.05 / 72.0 <= h_in:
            break
        size -= 1
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = Pt(size)


def render_template_slide(prs, sl, deck, kind):
    """Template-preserving slide: fills the template's own placeholders.

    Returns None when the template has no suitable layout, so the caller can
    fall back to the built-in layouts instead of emitting an empty slide.
    """
    lay = find_layout(prs, kind)
    if lay is None:
        return None
    s = prs.slides.add_slide(lay)
    W = prs.slide_width / 914400.0
    H = prs.slide_height / 914400.0

    title_ph = _placeholder(s, (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE))
    if title_ph is None:
        for ph in s.placeholders:
            if ph.placeholder_format.idx == 0:
                title_ph = ph
                break
    if title_ph is not None:
        title_ph.text_frame.text = sl.get("title", "")
        try:
            fit_placeholder_title(title_ph, 2)
        except Exception:
            pass

    if kind == "title":
        sub = _placeholder(s, (PP_PLACEHOLDER.SUBTITLE,))
        if sub is not None:
            bits = [x for x in (sl.get("subtitle"), sl.get("authors"), sl.get("venue")) if x]
            sub.text_frame.text = "\n".join(bits)
        if sl.get("takeaway"):
            add_text(s, 0.7, H - 1.05, W - 1.4, 0.4, sl["takeaway"], 13, True,
                     RGBColor(0x0F, 0x6E, 0x7E))
        if sl.get("notes"):
            s.notes_slide.notes_text_frame.text = sl["notes"]
        return s

    if kind == "closing":
        sub = _placeholder(s, (PP_PLACEHOLDER.SUBTITLE,))
        if sub is not None:
            text = (sl.get("claim") or sl.get("subtitle") or sl.get("footer")
                    or deck.get("short_title") or "")
            if not text:
                try:
                    sub._element.getparent().remove(sub._element)
                except Exception:
                    pass
            else:
                sub.text_frame.text = str(text)
        if sl.get("notes"):
            s.notes_slide.notes_text_frame.text = sl["notes"]
        return s

    body_ph = None
    for ph in s.placeholders:
        if ph.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT) \
                or ph.placeholder_format.idx == 1:
            body_ph = ph
            break

    box = None
    if body_ph is not None:
        box = (body_ph.left / 914400.0, body_ph.top / 914400.0,
               body_ph.width / 914400.0, body_ph.height / 914400.0)

    items = sl.get("bullets") or []
    fig = sl.get("figure") or {}
    tab = sl.get("table") or {}

    if fig.get("path") and os.path.exists(fig["path"]):
        iw, ih = image_size(fig["path"])
        if box:
            x, y, w, h = box
        else:
            x, y, w, h = 0.7, 1.6, W - 1.4, H - 2.4
        cap_h = 0.42 if fig.get("caption") else 0.0
        bullet_h = 0.0
        if items:
            bullet_h = max(0.9, min(1.5, 0.36 * len(items) + 0.35))
        avail_h = h - cap_h - bullet_h
        pw = min(w, avail_h * iw / ih)
        ph_ = pw * ih / iw
        s.shapes.add_picture(fig["path"], Inches(x + (w - pw) / 2), Inches(y),
                             Inches(pw), Inches(ph_))
        if fig.get("caption"):
            add_text(s, x, y + ph_ + 0.04, w, 0.36,
                     f"{fig.get('label', '')}  {fig['caption']}", 10, False, GRAY)
        if items:
            by = y + ph_ + cap_h + 0.08
            add_bullets(s, x, by, w, max(0.6, y + h - by), items,
                        size=fit_bullets(items, w, max(0.6, y + h - by), 14, 10))
        if body_ph is not None:
            try:
                if not (body_ph.text_frame.text or "").strip():
                    # 图页把 bullets 画在图片旁；空着的正文占位符不应留在页面上
                    # 让 placeholder_filled 判未填（视觉上也没内容）。
                    body_ph._element.getparent().remove(body_ph._element)
            except Exception:
                pass
    elif tab.get("rows") and box:
        x, y, w, h = box
        n_rows = len(tab["rows"])
        n_cols = max(len(r) for r in tab["rows"])
        row_h = min(0.38, (h - 0.5) / max(1, n_rows))
        tbl = s.shapes.add_table(n_rows, n_cols, Inches(x), Inches(y),
                                 Inches(w), Inches(row_h * n_rows)).table
        for c in range(n_cols):
            tbl.columns[c].width = Emu(int(Inches(w) / n_cols))
        for ri, row in enumerate(tab["rows"]):
            tbl.rows[ri].height = Emu(int(Inches(row_h)))
            for ci in range(n_cols):
                cell = tbl.cell(ri, ci)
                cell.text = str(row[ci]) if ci < len(row) else ""
                cell.margin_left = Inches(0.06)
                for p in cell.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(11)
    elif items and body_ph is not None:
        tf = body_ph.text_frame
        tf.text = ""
        size = 18
        while size > 12 and sum(wrap_count(("•  " + it["text"]), size,
                                           (box[2] - 0.3) * 72) * size * 1.15
                                for it in items) > (box[3] - 0.15) * 72:
            size -= 0.5
        for i, it in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = ("•  " if int(it.get("level", 0)) == 0 else "–  ") + it["text"]
            p.level = int(it.get("level", 0))
            for r in p.runs:
                r.font.size = Pt(size)

    if sl.get("subtitle") and kind != "title":
        add_text(s, 0.7, 1.12, W - 1.4, 0.4, sl["subtitle"], 12, False, GRAY)

    src = evidence_line(sl.get("evidence"))
    has_footer_ph = any(ph.placeholder_format.type in
                        (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER)
                        for ph in s.placeholders)
    if src and not has_footer_ph:
        add_text(s, 0.7, H - 0.34, W - 1.4, 0.24, src, 10, False, ACCENT)
    if sl.get("notes"):
        s.notes_slide.notes_text_frame.text = sl["notes"]
    return s


def _inherits_bullet(slide, shape, level=0):
    """该占位符在指定层级是否会**自动**渲染项目符号（buChar/buAutoNum）。

    ★ 为什么需要它：模板的正文占位符通常自带项目符号。若内容里再写一个行首
      `•`，渲染出来就是 `• •`。盲验实测到：作者只修了 `bullets` 分支，
      而**文档指明的主机制是 `placeholders`**，于是自检产物里仍是双点 ——
      "声称已修"与"主机制仍复现"冲突，而这个缺陷**只有渲染成图才看得见**。

    沿 slide 版式 → 母版 txStyles 查：只要有任一层在该层级给了 buChar/buAutoNum，
    就认为会自动出符号。
    """
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

    def _has_bullet_in(txbody):
        if txbody is None:
            return False
        for lvl in (level + 1, level):
            for tag in ("buChar", "buAutoNum"):
                try:
                    if txbody.find(".//%slvl%dpPr/%s%s" % (A, lvl, A, tag)) is not None:
                        return True
                except Exception:
                    pass
        return False

    try:
        if shape is not None and shape.is_placeholder:
            idx = shape.placeholder_format.idx
            lay = slide.slide_layout
            if lay is not None:
                for ph in lay.placeholders:
                    if ph.placeholder_format.idx == idx:
                        if _has_bullet_in(ph.text_frame._txBody):
                            return True
                        break
    except Exception:
        pass
    try:
        for m in slide.part.package.presentation_part.presentation.slide_masters:
            styles = m.element.find(".//%stxStyles" % P)
            if styles is None:
                continue
            for node_name in ("bodyStyle", "otherStyle"):
                node = styles.find("%s%s" % (P, node_name))
                if node is not None and _has_bullet_in(node):
                    return True
    except Exception:
        pass
    try:
        if shape is not None and shape.is_placeholder:
            return _has_bullet_in(shape.text_frame._txBody)
    except Exception:
        pass
    return False


LEADING_BULLET_RE = re.compile(r"^\s*(?:[•·▪◦‣∙]|[-–—]|\*)\s+")


def _strip_leading_bullets(text):
    """逐行剥掉行首的手工项目符号。"""
    lines = str(text or "").split("\n")
    return "\n".join(LEADING_BULLET_RE.sub("", ln) for ln in lines)


# --------------------------------------------------- in-place editing mode
def _norm(s):
    return re.sub(r"[\s_\-·]+", "", str(s or "").lower())


# ★ 与 check_deck 共用同一套字号/行高估算：构建器以为放得下、检查器说不下，
#   是"两边各自实现一遍度量"的经典后果。这里直接借用，缺了就说估不出来。
try:
    from check_deck import para_need as _para_need
    from check_deck import resolve_inherited_size as _resolve_size
    from check_deck import text_extent as _text_extent
except Exception:                                    # 单独拷出来用时可能没有邻居
    _para_need = None
    _resolve_size = None
    _text_extent = None


def _body_text_height(slide, ph, prs):
    """正文占位符里文字**实际需要**的高度（英寸）；估不出来返回 None。"""
    if _para_need is None:
        return None
    total = 0.0
    width_in = max(0.5, ph.width / 914400.0)
    for para in ph.text_frame.paragraphs:
        try:
            lvl = getattr(para, "level", 0) or 0
            size = _resolve_size(slide, ph, prs, lvl) if _resolve_size else None
            n = _para_need(para, width_in, default_size=size)
            total += float(n[1]) if isinstance(n, (tuple, list)) else float(n)
        except Exception:
            return None
    return total


def edit_existing(prs, plan, warnings, log):
    """就地编辑：在**起始稿件**上改，不新建页、不换母版。

    题面原文：`actual starting deck where edit/adapt requires one` —— 有起始稿件时
    要「在上面改」。这样做的意义是：母版/版式的继承关系是**稿件原本就有的**，
    我们只是往里填内容；一旦推倒重建，「继承真实发生」就从事实变成声称。

    编辑策略（逐页）：
      1. 只动文本占位符与备注 —— 不删页、不加页、不换 layout（换 layout 会破坏继承）
      2. 每个占位符记 before/after，落进 change_log（可回退、可核对）
      3. 页数对不上、占位符对不上、版式缺失 → 记进 warnings，**不静默改结构**

    ★ 页数对不上有两种，两种都必须大声说：
      · 计划页数 > 起始稿件页数 → 有计划的页落不下去（记 `unmatched_plan_slides`）
      · 起始稿件页数 > 计划页数 → 稿件的尾部会**残留未改动的内容**（记 `surplus_deck_pages`）
    第二种尤其危险：产物页数会**大于**计划页数，而题面的 `fixed slide count` 是硬约束。
    这里不擅自删页（删页同样是改结构），只如实上报并给出受影响页号。

    返回 (edited_slides, unmatched_plan_slides, surplus_deck_pages)
    """
    slides = plan.get("slides", [])
    deck_slides = list(prs.slides)
    edited, unmatched = [], []

    if len(deck_slides) > len(slides):
        surplus = [{"page": i + 1,
                    "reason": "starting_deck_has_more_pages_than_plan",
                    "impact": "该页保持稿件原样，未被计划覆盖；产物页数会大于计划页数"
                              "（题面 fixed slide count 是硬约束，必须处理）"}
                   for i in range(len(slides), len(deck_slides))]
    else:
        surplus = []

    for i, sl in enumerate(slides):
        if i >= len(deck_slides):
            unmatched.append({"slide_id": sl.get("id"), "reason": "starting_deck_has_no_such_page",
                              "impact": "计划页数多于起始稿件页数，该页未落"})
            continue
        s = deck_slides[i]
        page_log = {"slide": i + 1, "slide_id": sl.get("id"), "changes": []}

        # 目标：标题占位符 + 正文占位符（按 idx 优先，其次按类型）
        target_ph = {}
        ph_by_idx = {}
        for ph in s.placeholders:
            ph_by_idx[ph.placeholder_format.idx] = ph
        want = sl.get("placeholders") or {}
        if want:
            for k, v in want.items():
                try:
                    idx = int(k)
                except (TypeError, ValueError):
                    continue
                if idx in ph_by_idx:
                    target_ph[idx] = v
                else:
                    warnings.append("slide %d: 起始稿件里没有 idx=%s 的占位符，跳过" % (i + 1, k))
        # 标题
        if "title" in sl and target_ph.get(0) is None:
            for ph in s.placeholders:
                if ph.placeholder_format.type in (PP_PLACEHOLDER.TITLE,
                                                  PP_PLACEHOLDER.CENTER_TITLE) \
                        or ph.placeholder_format.idx == 0:
                    target_ph[ph.placeholder_format.idx] = sl["title"]
                    break
        # 正文要点：**不自己加项目符号**。
        # 模板的正文占位符通常自带项目符号/层级缩进；手工再拼一个 "•  " 前缀
        # 会渲染成两个点（实测截图中确实是 "• •"）。改为一章一段，层级交给 level。
        bullet_ph = None
        items = sl.get("bullets") or []
        if items:
            for ph in s.placeholders:
                if ph.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT) \
                        or ph.placeholder_format.idx == 1:
                    if ph.placeholder_format.idx not in target_ph:
                        bullet_ph = ph
                    break

        # 副标题（封面页的 idx=1 通常是 SUBTITLE）
        sub = sl.get("subtitle")
        if sub and not items:
            for ph in s.placeholders:
                if ph.placeholder_format.type in (PP_PLACEHOLDER.SUBTITLE, PP_PLACEHOLDER.BODY) \
                        and ph.placeholder_format.idx not in target_ph:
                    target_ph[ph.placeholder_format.idx] = sub
                    break

        for idx, new_text in target_ph.items():
            ph = ph_by_idx.get(idx)
            if ph is None:
                continue
            try:
                before = ph.text_frame.text
            except Exception:
                before = None
            # ★ 单一来源原则：该占位符若继承自带项目符号，就不许文本里再带一个。
            #   两种机制都产出同一个东西 → 渲染成 `• •`，
            #   而这种缺陷**文本层与检查全绿，只有看图才发现**（盲验实测）。
            eff_text, stripped = new_text, False
            try:
                if ph.is_placeholder and _inherits_bullet(s, ph, 0):
                    cleaned = _strip_leading_bullets(new_text)
                    if cleaned != new_text:
                        eff_text, stripped = cleaned, True
            except Exception:
                pass
            try:
                ph.text_frame.text = eff_text
                after = ph.text_frame.text
                rec = {"placeholder_idx": idx, "name": ph.name,
                       "before": (before or "")[:200], "after": (after or "")[:200],
                       "changed": before != after}
                if stripped:
                    rec["bullets_stripped"] = True
                    rec["note"] = ("该占位符继承自带项目符号，已剥掉文本行首手工符号，"
                                   "以免渲染成『• •』")
                page_log["changes"].append(rec)
            except Exception as e:
                warnings.append("slide %d: 写占位符 idx=%s 失败 %r" % (i + 1, idx, e))

        # 要点单独处理：逐段落写、带上 level、**不加前缀符号**。
        # 若计划里已显式给了该 idx 的文本，则尊重显式输入，不再改写。
        if bullet_ph is not None and bullet_ph.placeholder_format.idx not in want:
            try:
                before = bullet_ph.text_frame.text
                tf = bullet_ph.text_frame
                tf.text = ""
                for bi, it in enumerate(items):
                    p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    p.text = str(it.get("text", ""))
                    try:
                        p.level = int(it.get("level", 0))
                    except (TypeError, ValueError):
                        p.level = 0
                page_log["changes"].append({
                    "placeholder_idx": bullet_ph.placeholder_format.idx,
                    "name": bullet_ph.name, "kind": "bullets", "bullets": len(items),
                    "before": (before or "")[:200], "after": tf.text[:200],
                    "changed": before != tf.text})
            except Exception as e:
                warnings.append("slide %d: 写要点失败 %r" % (i + 1, e))

        # 备注
        src = evidence_line(sl.get("evidence"))
        if sl.get("notes"):
            try:
                nb = s.notes_slide.notes_text_frame.text
                s.notes_slide.notes_text_frame.text = sl["notes"]
                page_log["changes"].append({"notes": True, "before": nb[:120],
                                            "after": sl["notes"][:120]})
            except Exception as e:
                warnings.append("slide %d: 写备注失败 %r" % (i + 1, e))
        if src:
            # 页级来源同时落到备注（即使模板没有页脚占位符/页脚被工单覆盖）。
            try:
                cur = s.notes_slide.notes_text_frame.text
                new_notes = append_evidence_to_notes(cur, src)
                if new_notes != cur:
                    s.notes_slide.notes_text_frame.text = new_notes
                page_log["changes"].append({
                    "kind": "evidence_note", "name": "notes",
                    "before": (cur or "")[:200], "after": new_notes[:200],
                    "changed": new_notes != cur,
                    "reason": ("页级来源定位写入讲稿备注" if new_notes != cur
                               else "来源定位已在讲稿备注中（未重复写入）")})
            except Exception as e:
                warnings.append("slide %d: 写来源到备注失败 %r" % (i + 1, e))
            # 模板页脚占位符若存在且为空，填上来源行（不覆盖模板固定页脚）。
            rec = fill_empty_footer_placeholder(s, src)
            if rec:
                rec["kind"] = "evidence_footer"
                rec["reason"] = "空页脚占位符填入页级来源行"
                page_log["changes"].append(rec)

        # 图：只加不改版式
        fig = sl.get("figure") or {}
        if fig.get("path") and os.path.exists(fig["path"]):
            body_ph = None
            for ph in s.placeholders:
                if ph.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT):
                    body_ph = ph
                    break
            body_empty = (not (body_ph.text_frame.text or "").strip()
                          if body_ph is not None else False)
            if body_ph is None:
                warnings.append("slide %d: 起始稿件该页没有正文占位符，图未落" % (i + 1))
            elif body_empty:
                # 占位符本来空着：图占满它的版面区域
                try:
                    iw, ih = image_size(fig["path"])
                    w = body_ph.width / 914400.0
                    h = body_ph.height / 914400.0
                    pw = min(w, h * iw / ih)
                    ph_ = pw * ih / iw
                    s.shapes.add_picture(fig["path"],
                                         Inches(body_ph.left / 914400.0 + (w - pw) / 2),
                                         Inches(body_ph.top / 914400.0),
                                         Inches(pw), Inches(ph_))
                    page_log["changes"].append({
                        "picture": os.path.basename(fig["path"]),
                        "size_in": [round(pw, 2), round(ph_, 2)],
                        "reason": "该页正文占位符为空，图占满占位符区域"})
                    # 正文占位符空着但图已占其区域：移除空占位符，避免
                    # placeholder_filled 把已放图的页面误判为未填。
                    try:
                        if body_ph is not None and not (body_ph.text_frame.text or "").strip():
                            body_ph._element.getparent().remove(body_ph._element)
                    except Exception:
                        pass
                except Exception as e:
                    warnings.append("slide %d: 放图失败 %r" % (i + 1, e))
            else:
                # ★ 正文非空：图只许放在正文**下方**，绝不许压在字上。
                #   旧实现把图插进占位符几何范围里，而图片形状是后加的、画在占位符
                #   **上面** —— 渲染出来就是文字压在图上，六道检查却全绿
                #   （没有一条判据看"形状之间有没有重叠"）。
                #   这里改成重排：正文保持原位，图置底，预留高度 = 正文实际高度 + 0.12 in；
                #   估不出正文高度、或剩余高度 < 0.6 in，就**不放图并如实报**：
                #   宁可少一张图，不要一页废纸。要图文并排请走新建页路径（layout_figure
                #   有左右分栏），那里是真排版，不是就地插一张图。
                try:
                    iw, ih = image_size(fig["path"])
                    w = body_ph.width / 914400.0
                    h = body_ph.height / 914400.0
                    y0 = body_ph.top / 914400.0
                    need = _body_text_height(s, body_ph, prs)
                    # ★ 文字到底占哪儿由 **anchor** 决定：母版标题位是 `ctr`、正文位默认 `t`，
                    #   但 Section Header / Comparison 的正文位是 `b`，deck 也可显式写 `ctr`。
                    #   按"从框顶开始"预留，一旦正文被设成居中，图就会盖住字。
                    text_bottom = None
                    if _text_extent is not None:
                        try:
                            _te, _anchor, _state = _text_extent(s, body_ph, prs)
                            if _state == "unknown" or not _te:
                                warnings.append(
                                    "slide %d: 正文竖直锚点/占用范围判不出来（%s）—— "
                                    "按保守处理，图未落" % (i + 1, _anchor))
                                need = None
                            else:
                                text_bottom = _te[3]
                        except Exception as e:
                            warnings.append("slide %d: 读文字占用范围失败 %r" % (i + 1, e))
                            need = None
                    if need is None or need <= 0:
                        warnings.append(
                            "slide %d: 正文高度估不出来（缺 check_deck 的度量），"
                            "按保守处理 —— 图未落；请改用新建页的图文分栏" % (i + 1))
                    else:
                        # 可用高度从**文字真实底边**往下算，而不是"框高 − 文字高度"
                        base = text_bottom if text_bottom is not None else (y0 + need)
                        got = (y0 + h) - base - 0.12
                        if got < 0.6:
                            warnings.append(
                                "slide %d: 正文占 %.2f in、占位符高 %.2f in，放不下图 —— "
                                "图未落（改小正文或改用新建页的图文分栏）；"
                                "叠图会让这一页废掉" % (i + 1, need, h))
                        else:
                            pw = min(w, got * iw / ih)
                            ph_ = pw * ih / iw
                            s.shapes.add_picture(
                                fig["path"],
                                Inches(body_ph.left / 914400.0 + (w - pw) / 2),
                                Inches(y0 + h - ph_), Inches(pw), Inches(ph_))
                            page_log["changes"].append({
                                "picture": os.path.basename(fig["path"]),
                                "placed_below_body_in": [round(pw, 2), round(ph_, 2)],
                                "reason": "正文非空：图置底并与正文分离，避免压字"})
                            warnings.append(
                                "slide %d: 正文非空（占 %.2f in），图置底 %.2f x %.2f in"
                                % (i + 1, need, pw, ph_))
                except Exception as e:
                    warnings.append("slide %d: 放图失败 %r" % (i + 1, e))

        edited.append(page_log)

    for sp in surplus:
        warnings.append("起始稿件第 %d 页超出计划页数，保持原样未改动："
                        "产物页数会大于计划（fixed slide count 是硬约束）" % sp["page"])

    log["edited"] = edited
    return edited, unmatched, surplus


def new_slide_from_template(prs, plan, warnings, log=None):
    """从模板新建页（起始稿件不存在时的退路）。"""
    deck = plan.get("deck", {})
    slides = plan.get("slides", [])
    total = len(slides)
    evidence_map = {}
    size_report = []
    evidence_log = []
    for i, sl in enumerate(slides):
        kind = sl.get("type", "bullets")
        s = None
        got = None
        try:
            s = render_template_slide(prs, sl, deck, kind)
        except Exception as e:
            warnings.append("slide %d render_template error: %r" % (i + 1, e))
            s = None
        if s is None:
            s = base_slide(prs, None)
            fun = LAYOUTS.get(kind, layout_bullets)
            try:
                got = fun(s, sl, deck)
            except Exception as e:                       # never fail the whole deck
                tb = traceback.format_exc().strip().splitlines()[-3:]
                warnings.append(f"slide {i+1} ({kind}) render error: {e!r} | " +
                                " <- ".join(x.strip() for x in tb))
                got = None
            if kind not in ("title", "section", "closing"):
                chrome(s, deck, i + 1, total, evidence_line(sl.get("evidence")))
        if isinstance(got, (int, float)):
            size_report.append({"slide": i + 1, "body_pt": got})
        src = evidence_line(sl.get("evidence"))
        before_notes = ""
        if src:
            try:
                before_notes = s.notes_slide.notes_text_frame.text or ""
            except Exception:
                before_notes = ""
        notes = append_evidence_to_notes(sl.get("notes") or "", src)
        if notes:
            try:
                s.notes_slide.notes_text_frame.text = notes
            except Exception as e:
                warnings.append("slide %d: 写备注失败 %r" % (i + 1, e))
        if src:
            evidence_log.append({
                "slide": i + 1, "slide_id": sl.get("id"), "kind": "evidence_note",
                "name": "notes", "before": before_notes[:200],
                "after": (notes or "")[:200], "changed": True,
                "reason": "页级来源定位写入讲稿备注"})
            rec = fill_empty_footer_placeholder(s, src)
            if rec:
                rec.update({"slide": i + 1, "slide_id": sl.get("id"),
                            "kind": "evidence_footer",
                            "reason": "空页脚占位符填入页级来源行"})
                evidence_log.append(rec)
        evidence_map[sl.get("id", f"s{i+1}")] = {
            "page": sl.get("page"),
            "claim": sl.get("claim", ""),
            "evidence": sl.get("evidence", []),
        }
    if log is not None and evidence_log:
        log["evidence_notes"] = evidence_log
    return evidence_map, size_report


# --------------------------------------------------- workorder execution
def apply_workorder(prs, wo, warnings, log, deck=None):
    """真执行工单里状态为 `executable` 的条目，并把 before/after 回填进报告。

    ★ 为什么必须真做：
      `workorder_run.py` 的 docstring 写着 `executable` = **已执行**、带 before/after。
      但早期版本它只做分类、没有任何写文件的代码，上游也没人接这个口 ——
      结果是"一条都没执行"的工单报告照样能是 `status: ok`，
      等于替模型宣称"工单已完整落地"。这与题面 `Do not fabricate missing
      software state` 直接冲突，也与同一个文件里的注释自相矛盾。
      现在由构建阶段真正执行，并把每条的执行结果写回 `applied` / `before` / `after`。

    支持的动作：set_title / set_notes / set_subtitle / set_subtitle_from_case / set_footer。
    """
    deck_slides = list(prs.slides)
    deck = deck or {}
    applied = 0
    for it in (wo.get("items") or []):
        if it.get("state") != "executable":
            continue
        act = it.get("action")
        ev = it.get("evidence") or {}
        it.setdefault("before", None)
        it.setdefault("after", None)
        try:
            if act == "set_title":
                no = int(ev.get("page") or 0)
                if not (1 <= no <= len(deck_slides)):
                    it["state"] = "not_applicable"
                    it["reason"] = "工单指向第 %s 页，本产物共 %d 页" % (ev.get("page"), len(deck_slides))
                    continue
                s = deck_slides[no - 1]
                hit = False
                # ★ 判据稍微收紧一点：`idx == 0` 是"版式把标题放在 0 号位"的通行写法，
                #   标准模板上它全是标题位（实测 Title and Content 选对、Blank 页正确拒绝），
                #   所以原来那条宽匹配无害；但"无害"不等于"有保护" —— 加一个类型白名单
                #   兜底，将来遇到把别的位摆在 idx=0 的怪版式也不会拿错。
                for ph in s.placeholders:
                    _pt = ph.placeholder_format.type
                    _is_title_slot = _pt in (PP_PLACEHOLDER.TITLE,
                                             PP_PLACEHOLDER.CENTER_TITLE)
                    if _is_title_slot or (
                            ph.placeholder_format.idx == 0
                            and str(_pt).split(" ")[0] in ("TITLE", "CENTER_TITLE",
                                                           "SUBTITLE")):
                        it["before"] = (ph.text_frame.text or "")[:200]
                        ph.text_frame.text = str(ev.get("value", ""))
                        it["after"] = (ph.text_frame.text or "")[:200]
                        hit = True
                        break
                # ★ 零命中不许当作执行成功。该页若用 Blank 版式（无占位符），
                #   旧实现会直接落到 `state="done"`、`applied=true`、
                #   `before == after == None` —— 那就是**假执行**
                #   （独立盲验第二轮点名的"没收根"）。
                if not hit:
                    it["state"] = "not_applicable"
                    it["applied"] = False
                    it["reason"] = ("第 %d 页没有标题占位符（该页版式为 %s），"
                                    "无对象可写 —— 未执行，不算落地"
                                    % (no, s.slide_layout.name if s.slide_layout else "?"))
                    continue
            elif act == "set_notes":
                no = int(ev.get("page") or 0)
                if not (1 <= no <= len(deck_slides)):
                    it["state"] = "not_applicable"
                    it["reason"] = "工单指向第 %s 页，本产物共 %d 页" % (ev.get("page"), len(deck_slides))
                    continue
                s = deck_slides[no - 1]
                it["before"] = (s.notes_slide.notes_text_frame.text or "")[:200]
                s.notes_slide.notes_text_frame.text = str(ev.get("value", ""))
                it["after"] = (s.notes_slide.notes_text_frame.text or "")[:200]
            elif act == "set_subtitle_from_case":
                # 工单要求封面副标题写明受众与时长：只能从计划里的 case 事实派生，
                # 不能猜。若 plan.deck 缺 audience/minutes，如实 needs_human。
                if not deck_slides:
                    continue
                aud = str(deck.get("audience") or "").strip()
                mins = deck.get("minutes")
                if mins is None:
                    mins = deck.get("duration_min")
                if not aud or mins in (None, ""):
                    it["state"] = "needs_human"
                    it["applied"] = False
                    it["reason"] = ("工单要求封面副标题写明受众与时长，但计划 deck 缺 "
                                    "audience/minutes —— 无法在不编造信息的前提下自动填写")
                    continue
                s = deck_slides[0]
                sub_ph = None
                for ph in s.placeholders:
                    if ph.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE \
                            and ph.placeholder_format.idx != 0:
                        sub_ph = ph
                        break
                if sub_ph is None:
                    it["state"] = "not_applicable"
                    it["applied"] = False
                    it["reason"] = ("封面页没有副标题占位符，无对象可写 —— 未执行，"
                                    "不算落地")
                    continue
                before = (sub_ph.text_frame.text or "").strip()
                try:
                    x = float(mins)
                    num = str(int(x)) if x.is_integer() else ("%g" % x)
                except (TypeError, ValueError):
                    num = str(mins)
                aud_core = re.split(r"[（(，,、/|·｜]", aud)[0].strip()
                has_time = (num in before and
                            ("分钟" in before or "min" in before.lower() or "分" in before))
                has_aud = (aud in before) or bool(aud_core and aud_core in before)
                if before and has_time and has_aud:
                    it["before"] = before[:200]
                    it["after"] = before[:200]
                    it["evidence"] = {"page": 1, "derive": "audience_minutes",
                                      "audience": aud, "minutes": mins,
                                      "kept_existing": True}
                    # 现有副标题已经满足“写明受众与时长”，不改写；走底部 done。
                else:
                    lang = str(deck.get("language") or "zh").lower()
                    en = lang.startswith("en") or (not lang and all(ord(c) < 128 for c in aud))
                    suffix = ("%s min" % num) if en else ("%s 分钟" % num)
                    if before:
                        bits = []
                        if not has_aud:
                            bits.append(aud)
                        if not has_time:
                            bits.append(suffix)
                        new_sub = before + (" · " + " · ".join(bits) if bits else "")
                    else:
                        new_sub = aud + " · " + suffix
                    sub_ph.text_frame.text = new_sub
                    it["before"] = before[:200]
                    it["after"] = (sub_ph.text_frame.text or "")[:200]
                    it["evidence"] = {"page": 1, "derive": "audience_minutes",
                                      "audience": aud, "minutes": mins,
                                      "kept_existing": False}
            elif act == "set_subtitle":
                if not deck_slides:
                    continue
                # ★ 要改哪一页由 `evidence.page` 决定（`第 2 页副标题改为 X`
                #   改的是第 2 页，不是封面）。以前一律写到 `deck_slides[0]` ——
                #   那会把内容写到**另一页**上，而报告写 `done/applied=true`。
                _pno = int(ev.get("page") or 1)
                if not (1 <= _pno <= len(deck_slides)):
                    it["state"] = "not_applicable"
                    it["applied"] = False
                    it["reason"] = ("工单指向第 %s 页，本产物共 %d 页 —— 未执行"
                                    % (ev.get("page"), len(deck_slides)))
                    continue
                s = deck_slides[_pno - 1]
                hit = False
                # ★ 只认**真副标题位**（SUBTITLE）。以前把 `BODY` 也当副标题位一刀切，
                #   于是"第 2 页副标题改为 X"会把值写进该页的**正文占位符**，
                #   顶掉真实内容，而报告写 `done / applied=True` —— 那是"写错对象
                #   并报成功"，与前面几轮消灭的那类同源。
                #   盲验实测三种版式命中：`Title and Vertical Text` / `Section Header`
                #   / `Comparison`（产物该页原有正文被顶掉）；
                #   而 `Title and Content`/`Two Content` 因为没有 SUBTITLE 位，
                #   落 `not_applicable` 是对的。
                #   找不到副标题位时**如实说不适用**，绝不找替身。
                for ph in s.placeholders:
                    if ph.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE \
                            and ph.placeholder_format.idx != 0:
                        it["before"] = (ph.text_frame.text or "")[:200]
                        ph.text_frame.text = str(ev.get("subtitle", ""))
                        it["after"] = (ph.text_frame.text or "")[:200]
                        hit = True
                        break
                # 同 set_title：零命中就是没执行（该页没有副标题占位符时常见）
                if not hit:
                    it["state"] = "not_applicable"
                    it["applied"] = False
                    it["reason"] = ("第 %d 页没有副标题占位符，无对象可写 —— 未执行，"
                                    "不算落地" % _pno)
                    continue
            elif act == "set_footer":
                txt = str(ev.get("footer", ""))
                seen = []
                for si, s in enumerate(deck_slides):
                    for ph in s.placeholders:
                        pt = str(ph.placeholder_format.type)
                        if "FOOTER" in pt:
                            seen.append((si + 1, (ph.text_frame.text or "")[:60]))
                            ph.text_frame.text = txt
                it["before"] = seen
                it["after"] = {"footer_text": txt, "slides_touched": [x[0] for x in seen]}
                if not seen:
                    # ★ 措辞要准：实测**所有版式**都带 `FOOTER(idx=11)`，
                    #   缺的是**页面**上没把这个位放出来 —— 说"版式没有页脚占位符"
                    #   与事实不符，会把人往错方向指。
                    # ★ 另外两个动作（set_title / set_subtitle）的 `not_applicable`
                    #   会把 `applied=False`、`after=None`；这里以前留着 `applied=None`
                    #   且照写 `after`，下游按 `applied == false` 统计时会漏掉页脚这一类。
                    it["applied"] = False
                    it["after"] = None
                    it["state"] = "not_applicable"
                    it["reason"] = ("本产物**页面上**没有页脚占位符（版式里通常有 FOOTER 位，"
                                    "但该页未把它放到页面上），无对象可写 —— 未执行，不算落地")
                    continue
            else:
                it["state"] = "needs_human"
                it["reason"] = "构建阶段不支持的动作 %r" % act
                continue
            it["applied"] = True
            it["state"] = "done"
            applied += 1
            # 工单执行也要进修改台账：否则按 change_log 回滚时，工单改写过的
            # 标题/副标题/备注/页脚无从还原（盲验 N8 点名的假回退）。
            try:
                _slide_no = None
                if act != "set_footer" and ev.get("page") is not None:
                    _slide_no = int(ev.get("page"))
            except (TypeError, ValueError):
                _slide_no = None
            log.setdefault("workorder_changes", []).append({
                "slide": _slide_no, "slide_id": it.get("slide_id"),
                "workorder_id": it.get("id"), "action": act,
                "kind": "workorder_%s" % act, "name": act,
                "before": it.get("before"), "after": it.get("after"),
                "changed": bool(it.get("before") != it.get("after")),
                "reason": "工单 %s 已执行" % it.get("id"),
            })
        except Exception as e:
            it["applied"] = False
            it["state"] = "failed"
            it["reason"] = "执行失败：%r" % e
            warnings.append("工单条目 %s 执行失败：%r" % (it.get("id"), e))

    log["workorder_applied"] = applied
    log["workorder_total"] = len(wo.get("items") or [])    # 重新统计终态，并让 status 反映"到底落地了几条"
    counts = {}
    for it in (wo.get("items") or []):
        counts[it.get("state")] = counts.get(it.get("state"), 0) + 1
    wo["summary"] = counts
    unresolved = sum(v for k, v in counts.items()
                     if k in ("planned", "refused_by_policy", "needs_human",
                              "unreadable", "executable", "failed"))
    wo["unresolved_count"] = unresolved
    wo["status"] = "ok" if unresolved == 0 and counts else "partial"
    wo["execution_note"] = ("本报告在构建阶段被真正执行过；状态 `done` 的条目带有 "
                            "before/after 证据。`executable` 表示尚未执行。")
    return applied


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(allow_abbrev=False, )
    ap.add_argument("plan")
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default=None)
    ap.add_argument("--starting-deck", dest="starting_deck", default=None,
                    help="起始稿件：有则在它上面就地编辑（题面的 edit/adapt 模式）")
    ap.add_argument("--template-map", dest="template_map", default=None,
                    help="template_autopsy.py 产出的模板地图；用于核对版式名")
    ap.add_argument("--map-out", dest="map_out", default=None,
                    help="把内容→版式→占位符映射写成 JSON（可核验的交付物）")
    ap.add_argument("--workorder-report", dest="workorder_report", default=None,
                    help="workorder_run.py 的报告；给出时**真执行**其中的 executable 条目，"
                         "并把 before/after 回填")
    ap.add_argument("--evidence", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    # ★ 没有 python-pptx 就没有"生成/编辑幻灯片"这件事本身。
    #   明说做不到并 rc=3，让 result.json 记成未完成 —— 不许崩在 import 行，
    #   也不许在缺库时装作跑过了（那会产出一个"看起来成功"的空结果）。
    if Presentation is None:
        rep = {"status": "not_available",
               "reason": "python-pptx 不可用：%s" % _PPTX_ERROR,
               "degraded": _deps.degraded(), "out": None}
        print(json.dumps(rep, ensure_ascii=False))
        if getattr(args, "json", None):
            with open(args.json, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
        return 3

    with open(args.plan, encoding="utf-8") as f:
        plan = json.load(f)
    base_dir = os.path.dirname(os.path.abspath(args.plan))

    def _resolve(p):
        if not p:
            return p
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(base_dir, p))

    for sl in plan.get("slides", []):
        for key in ("figure", "table"):
            obj = sl.get(key)
            if isinstance(obj, dict) and obj.get("path"):
                obj["path"] = _resolve(obj["path"])
    deck = plan.get("deck", {})
    slides = plan.get("slides", [])
    if not slides:
        print(json.dumps({"status": "error", "reason": "no_slides"}, ensure_ascii=False))
        return 2

    max_slides = int(deck.get("max_slides", 0) or 0)
    warnings = []
    if max_slides and len(slides) > max_slides:
        warnings.append(f"slides {len(slides)} > max_slides {max_slides}; trimmed")
        slides = slides[:max_slides]

    total = len(slides)
    evidence_map = {}
    size_report = []
    change_log = {"mode": None, "edited": [], "unmatched": []}

    starting = args.starting_deck or deck.get("starting_deck")
    use_starting = bool(starting and os.path.exists(starting))
    template = args.template or deck.get("template")

    if use_starting:
        # ---------------- 就地编辑模式（优先）----------------
        # ★ 起始稿件"存在"不等于"能打开"。开不了必须**如实退到退路并说明**，
        #   不能把异常抛出去让整条链断在这里（SKILL.md 承诺了这条退路，
        #   代码就得真的做到，否则说明书就是在说谎）。
        try:
            prs = Presentation(starting)
        except Exception as e:
            err = "%s: %s" % (type(e).__name__, e)
            change_log["starting_deck_error"] = err
            use_starting = False
            warnings.append("起始稿件打不开（%s），退到从模板新建；"
                            "继承关系将是新建的而非稿件原有的" % err)
    if use_starting:
        change_log["mode"] = "in_place_edit"
        change_log["starting_deck"] = os.path.basename(starting)
        change_log["starting_deck_pages"] = len(prs.slides._sldIdLst)
        _, unmatched, surplus = edit_existing(prs, plan, warnings, change_log)
        change_log["unmatched"] = unmatched
        change_log["surplus_deck_pages"] = surplus
        # ★ 页数是硬约束：产物实际页数单独核对，绝不只报计划页数
        change_log["output_pages"] = len(prs.slides._sldIdLst)
        change_log["planned_pages"] = len(slides)
        if change_log["output_pages"] != len(slides):
            warnings.append(
                "产物实际 %d 页，与计划/案例指定的 %d 页不一致（fixed slide count 是硬约束）"
                % (change_log["output_pages"], len(slides)))
        for sl in slides:
            evidence_map[sl.get("id", "")] = {
                "page": sl.get("page"), "claim": sl.get("claim", ""),
                "evidence": sl.get("evidence", [])}
    else:
        # ---------------- 从模板新建（退路）----------------
        # 起始稿件打不开的 warning 已在上面就地编辑分支里发过，这里不重复。
        use_template = bool(template and os.path.exists(template))
        if use_template:
            try:
                prs = Presentation(template)
            except Exception as e:
                err = "%s: %s" % (type(e).__name__, e)
                change_log["template_error"] = err
                warnings.append("模板打不开（%s），退到内置版式；"
                                "**不得声称已按模板排版**" % err)
                use_template = False
                prs = Presentation()
        else:
            if template:
                warnings.append("模板不存在（%s），退到内置版式；**不得声称已按模板排版**"
                                % template)
            prs = Presentation()
        # ★ 画布：**有模板就绝不改**。
        #   旧实现在 slide_width < 12in 时静默把 4:3 模板（10x7.5in）改成 16:9，
        #   而母版/版式的几何全按原坐标 —— 等于整套版式错位，正打在最核心的
        #   "模板真实套用"上。SKILL.md 也明写"以模板实际尺寸为准；冲突时报冲突，
        #   不擅自改画布"。现在：只有**没有模板**（内置默认 4:3）时才升到 16:9，
        #   且把尺寸决定记进 change_log 与 warnings。
        canvas_before = [prs.slide_width, prs.slide_height]
        if use_template:
            change_log["canvas"] = {
                "source": "template",
                "size_emu": canvas_before,
                "size_in": [round((canvas_before[0] or 0) / 914400.0, 3),
                            round((canvas_before[1] or 0) / 914400.0, 3)],
                "changed": False,
            }
            if canvas_before[0] and canvas_before[0] < Inches(12):
                warnings.append(
                    "模板是 4:3（%.2fx%.2f in），与常见 16:9 案例可能冲突；"
                    "**按模板实际尺寸为准，未改画布**。若案例明确要求 16:9，"
                    "请把冲突写进 exceptions 由上层决定。"
                    % ((canvas_before[0] or 0) / 914400.0,
                       (canvas_before[1] or 0) / 914400.0))
        else:
            prs.slide_width, prs.slide_height = Inches(SW), Inches(SH)
            change_log["canvas"] = {
                "source": "builtin_default",
                "size_emu": [prs.slide_width, prs.slide_height],
                "size_in": [SW, SH],
                "changed": True,
                "reason": "无模板，使用内置 16:9 画布",
            }
        change_log["mode"] = "new_from_template" if use_template else "builtin_layouts"
        if not use_template and not template:
            warnings.append("未提供模板，使用内置版式")
        evidence_map, size_report = new_slide_from_template(prs, plan, warnings, change_log)
        change_log["output_pages"] = len(prs.slides._sldIdLst)
        change_log["planned_pages"] = len(slides)

    # ---- 工单真执行（必须在保存前做，改的是内存里的 prs）
    if args.workorder_report and os.path.exists(args.workorder_report):
        try:
            with open(args.workorder_report, encoding="utf-8") as f:
                wo = json.load(f)
            n_applied = apply_workorder(prs, wo, warnings, change_log, deck)
            with open(args.workorder_report, "w", encoding="utf-8") as f:
                json.dump(wo, f, ensure_ascii=False, indent=1)
            warnings.append("工单已在构建阶段执行 %d 条（executable → done），"
                            "报告已回填 before/after" % n_applied)
        except Exception as e:
            warnings.append("工单执行失败：%r" % e)
    elif args.workorder_report:
        warnings.append("工单报告不存在（%s），未执行任何工单条目" % args.workorder_report)

    # 模板地图核对：每页声明的版式名是否真的存在于模板里。
    # ★ 这行的 `if` 曾被写进上一行注释里（注释与代码同行），于是整个核对块
    #   变成了上面 `elif args.workorder_report:` 的语句体 —— 正常调用下**永不执行**，
    #   而 `ast` 解析不报错（缩进 8 正好接在 elif 块里）。由独立盲验发现。
    #   教训：注释末尾别接代码；这类"静默失效"只有负向注入才看得出来。
    if args.template_map and os.path.exists(args.template_map):
        try:
            with open(args.template_map, encoding="utf-8") as f:
                tmap = json.load(f)
            known = set((tmap.get("numbers") or {}).get("layout_names") or [])
            if known:
                for i, sl in enumerate(slides):
                    lay = sl.get("layout")
                    if lay and lay not in known:
                        warnings.append("slide %d 声明的版式 %r 不在模板地图里" % (i + 1, lay))
        except Exception as e:
            warnings.append("模板地图读取失败：%r" % e)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    prs.save(args.out)
    if args.evidence:
        with open(args.evidence, "w", encoding="utf-8") as f:
            json.dump({"schema": "evidence-map/v1", "slides": evidence_map}, f,
                      ensure_ascii=False, indent=1)
    if args.map_out:
        # 内容 → 版式 → 占位符 的可核验映射
        try:
            prs2 = Presentation(args.out)
            per_slide = []
            for i, s in enumerate(prs2.slides):
                per_slide.append({
                    "slide": i + 1,
                    "layout": s.slide_layout.name if s.slide_layout else None,
                    "placeholders": [{"idx": ph.placeholder_format.idx,
                                      "type": str(ph.placeholder_format.type),
                                      "filled": bool((ph.text_frame.text or "").strip())}
                                     for ph in s.placeholders],
                })
            with open(args.map_out, "w", encoding="utf-8") as f:
                json.dump({"schema": "content-map/v1", "mode": change_log["mode"],
                           "starting_deck": change_log.get("starting_deck"),
                           "slides": per_slide,
                           # 逐页 before/after 修改记录：make_result.py --content-map 会把它
                           # 并入 result.json.change_log（可回退、可核对）。
                           "change_log": change_log},
                          f, ensure_ascii=False, indent=1)
        except Exception as e:
            warnings.append("内容映射写出失败：%r" % e)

    print(json.dumps({"status": "ok", "out": args.out,
                      "slides": len(slides),
                      "output_pages": change_log.get("output_pages"),
                      "pages_match_plan": (change_log.get("output_pages") is None or
                                           change_log.get("output_pages") == len(slides)),
                      "mode": change_log["mode"],
                      "starting_deck": change_log.get("starting_deck"),
                      "starting_deck_pages": change_log.get("starting_deck_pages"),
                      "edited_pages": len(change_log.get("edited") or []),
                      "unmatched_plan_slides": len(change_log.get("unmatched") or []),
                      "surplus_deck_pages": len(change_log.get("surplus_deck_pages") or []),
                      "workorder_applied": change_log.get("workorder_applied"),
                      "canvas": change_log.get("canvas"),
                      "warnings": warnings,
                      "degraded": _deps.degraded(),
                      "body_sizes": size_report}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
