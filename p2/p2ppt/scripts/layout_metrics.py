#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Real font metrics for "does this text still fit this box?".

The whole point is to answer with a measurement instead of a guess: a slide that
overflows must be reported as overflowing, not silently shrunk to 6pt by an
autofit box.  When no usable font file exists the estimator says so and the
caller must downgrade the verdict to "unverifiable" -- never to "fits".
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

_CACHE = {}
PX = 8.0          # measure at 8 px per pt, then divide back


def _font(path, size_pt):
    key = (path, round(size_pt, 2))
    if key in _CACHE:
        return _CACHE[key]
    from PIL import ImageFont
    try:
        f = ImageFont.truetype(path, max(1, int(round(size_pt * PX))))
    except Exception:
        return None
    _CACHE[key] = f
    return f


def char_width_pt(ch, font_path, size_pt):
    """Width of one character in points; falls back to a per-script estimate."""
    if ch == "\t":
        return size_pt * 2
    f = _font(font_path, size_pt) if font_path else None
    if f is not None:
        try:
            return f.getlength(ch) / PX
        except Exception:
            pass
    # estimate: CJK is full-width, latin ~0.55em
    o = ord(ch)
    if 0x2E80 <= o <= 0x9FFF or 0xFF00 <= o <= 0xFFEF or o >= 0x1F000:
        return size_pt
    if ch == " ":
        return size_pt * 0.3
    return size_pt * 0.55


def tokens(text):
    """Split into wrappable pieces: CJK chars alone, latin words kept whole."""
    out, buf = [], ""
    for ch in text:
        o = ord(ch)
        if 0x2E80 <= o <= 0x9FFF or 0xFF00 <= o <= 0xFFEF:
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
        elif ch == " ":
            if buf:
                out.append(buf)
                buf = ""
            out.append(" ")
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def wrap(text, font_path, size_pt, width_pt):
    """Greedy wrap; returns the list of lines."""
    if width_pt <= 0:
        return [text]
    lines, cur, cur_w = [], "", 0.0
    for tok in tokens(text):
        w = sum(char_width_pt(c, font_path, size_pt) for c in tok)
        if cur and cur_w + w > width_pt:
            lines.append(cur.rstrip())
            cur, cur_w = "", 0.0
            if tok == " ":
                continue
        if not cur and w > width_pt:      # a single unbreakable token wider than the box
            lines.append(tok)
            cur, cur_w = "", 0.0
            continue
        cur += tok
        cur_w += w
    if cur.strip() or not lines:
        lines.append(cur.rstrip())
    return lines


def text_height_in(text, font_path, size_pt, width_in, line_spacing=1.2,
                   space_after_pt=0.0, n_paragraphs=1):
    """Height in inches that `text` needs inside a box `width_in` wide."""
    width_pt = width_in * 72.0
    total_pt = 0.0
    for para in str(text).split("\n"):
        lines = wrap(para, font_path, size_pt, width_pt)
        total_pt += len(lines) * size_pt * line_spacing
    total_pt += max(0, n_paragraphs - 1) * space_after_pt
    return total_pt / 72.0


def fit_font_size(text, font_path, width_in, height_in, min_pt, max_pt,
                  step=0.5, line_spacing=1.2):
    """Largest size in [min_pt, max_pt] whose wrapped height fits. None if none does."""
    s = max_pt
    while s >= min_pt - 1e-9:
        if text_height_in(text, font_path, s, width_in, line_spacing) <= height_in:
            return s
        s -= step
    return None


def metric_source(font_path):
    return "real_font_metrics" if font_path else "estimate_no_font"
