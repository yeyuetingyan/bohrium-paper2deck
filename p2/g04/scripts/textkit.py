"""textkit.py -- font resolution, glyph coverage, wrapping and fitted rendering.

Dependencies: numpy + Pillow (+ fontTools when present, for exact glyph
coverage).  Nothing here talks to the network or to a generative model: a
label is redrawn by measuring the actual glyphs, which is the only way to
promise "the glyphs you see are exactly the text you were given".
"""

from __future__ import annotations

import os
import re

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# font discovery
# ---------------------------------------------------------------------------

_FONT_ROOTS = [
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "~/.fonts",
    "~/.local/share/fonts",
    "/system/fonts",
    "/Library/Fonts",
    "/System/Library/Fonts",
    "/opt/conda/fonts",
    "/app/fonts",
    "/input/fonts",
    "C:/Windows/Fonts",
]

_EXT = (".ttf", ".otf", ".ttc", ".otc")

_font_cache = None


def _walk_fonts(root, max_depth=5):
    out = []
    root = os.path.expanduser(root)
    if not os.path.isdir(root):
        return out
    base = root.rstrip("/\\").count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath.count(os.sep) - base > max_depth:
            dirnames[:] = []
            continue
        for fn in filenames:
            if fn.lower().endswith(_EXT):
                out.append(os.path.join(dirpath, fn))
    return out


def discover_fonts(extra_roots=()):
    """All usable font files on this machine, with family tokens attached."""
    global _font_cache
    if _font_cache is not None:
        return _font_cache
    roots = list(_FONT_ROOTS) + list(extra_roots)
    try:
        import matplotlib  # noqa: F401  (only to reach its bundled fonts)
        roots.append(os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf"))
    except Exception:
        pass
    seen = {}
    for r in roots:
        for p in _walk_fonts(r):
            try:
                key = (os.path.basename(p).lower(), os.path.getsize(p))
            except OSError:
                continue
            if key in seen:
                continue
            seen[key] = p
    fonts = []
    for p in seen.values():
        fonts.append({"path": p, "name": os.path.basename(p),
                      "tokens": _family_tokens(os.path.basename(p)),
                      "family": guess_family(p)})
    _font_cache = fonts
    return fonts


def _family_tokens(name):
    stem = os.path.splitext(name)[0]
    stem = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem)
    toks = re.split(r"[^0-9A-Za-z\u4e00-\u9fff]+", stem.lower())
    stop = {"regular", "bold", "italic", "light", "medium", "semibold", "bolditalic",
            "oblique", "thin", "black", "book", "roman", "vf", "variable", "display",
            "text", "mono", "mt", "std", "pro", "cjk", "sc", "tc", "jp", "kr"}
    return [t for t in toks if t and t not in stop]


def guess_family(path):
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(path, fontNumber=0, lazy=True)
        for rec in f["name"].names:
            if rec.nameID == 1:
                try:
                    return str(rec.toUnicode())
                except Exception:
                    continue
    except Exception:
        pass
    return os.path.splitext(os.path.basename(path))[0]


def match_fonts(want, fonts=None):
    """Rank available fonts against a requested family string."""
    fonts = fonts if fonts is not None else discover_fonts()
    if not want:
        return []
    wt = _family_tokens(str(want).replace(" ", "_"))
    if not wt:
        wt = re.split(r"[^0-9A-Za-z\u4e00-\u9fff]+", str(want).lower())
    scored = []
    for f in fonts:
        ft = set(f["tokens"])
        if not ft:
            continue
        hit = sum(1 for t in wt if t in ft)
        if hit == 0:
            # substring fallback: "notosans" vs "noto" "sans"
            joined = "".join(f["tokens"])
            if any(t and t in joined for t in wt):
                hit = 0.5
            else:
                continue
        score = hit / float(len(wt))
        if f["family"]:
            fam = str(f["family"]).lower()
            if str(want).lower() in fam:
                score += 0.5
        scored.append((score, f))
    scored.sort(key=lambda x: (-x[0], len(x[1]["path"])))
    return scored


# ---------------------------------------------------------------------------
# glyph coverage
# ---------------------------------------------------------------------------

_missing_cache = {}


def _cmap_of(path):
    key = ("cmap", path)
    if key in _missing_cache:
        return _missing_cache[key]
    cm = None
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(path, fontNumber=0, lazy=True)
        cm = set()
        for table in f["cmap"].tables:
            cm.update(table.cmap.keys())
    except Exception:
        cm = None
    _missing_cache[key] = cm
    return cm


def missing_glyphs(path, text):
    """Characters of `text` the font cannot draw.  None => coverage unknown."""
    chars = sorted({ch for ch in str(text) if not ch.isspace()})
    if not chars:
        return []
    cm = _cmap_of(path)
    if cm is not None:
        return [c for c in chars if ord(c) not in cm]
    return _missing_glyphs_by_render(path, chars)


def _notdef_bitmap(path, size=32):
    key = ("notdef", path, size)
    if key in _missing_cache:
        return _missing_cache[key]
    try:
        font = load_font(path, size)
        img = Image.new("L", (size * 2, size * 2), 255)
        d = ImageDraw.Draw(img)
        d.text((2, 2), "\ue000\ue001", font=font, fill=0)
        arr = img.tobytes()
    except Exception:
        arr = None
    _missing_cache[key] = arr
    return arr


def _missing_glyphs_by_render(path, chars, size=32):
    """Fallback when fontTools is absent: compare each glyph to .notdef."""
    nd = _notdef_bitmap(path, size)
    if nd is None:
        return []
    out = []
    try:
        font = load_font(path, size)
    except Exception:
        return list(chars)
    for ch in chars:
        img = Image.new("L", (size * 2, size * 2), 255)
        ImageDraw.Draw(img).text((2, 2), ch, font=font, fill=0)
        if img.tobytes() == nd:
            out.append(ch)
    return out


_BAD_TOKENS = ("symbol", "emoji", "dingbat", "webding", "wingding", "stix",
               "music", "math", "emoji", "materials", "awesome", "icons", "mono")


def _pref_key(f):
    """Preference order when no family was requested: plain upright text faces first."""
    name = f["name"].lower()
    bad = 1 if any(t in name for t in _BAD_TOKENS) else 0
    style = 1 if any(t in name for t in ("italic", "oblique", "bold", "light", "thin")) else 0
    common = 0
    for i, t in enumerate(("dejavusans", "notosans", "liberation", "arial", "helvetica",
                           "msyh", "simhei", "simsun", "roboto", "opensans", "source")):
        if t in name.replace("-", "").replace("_", ""):
            common = i
            break
    else:
        common = 99
    return (bad, style, common, len(name))


def _fallback_key(f, need_text=""):
    """Rank substitutes when the requested family is missing.

    Script-aware: a CJK label must reach a CJK-capable face before the 60-font
    trial budget runs out, an all-Latin label should reach DejaVu/Liberation
    first instead of a Chinese font's Latin subset.
    """
    name = f["name"].lower()
    cjk = any("\u2e80" <= ch <= "\u9fff" or "\uff00" <= ch <= "\uffef" for ch in (need_text or ""))
    if cjk:
        script = 0 if any(t in name for t in ("cjk", "noto", "msyh", "simhei", "simsun",
                                              "simkai", "simfang", "han", "hei", "ming",
                                              "song", "yahei", "wqy", "droid")) else 1
    else:
        script = 0 if any(t in name for t in ("dejavu", "liberation", "arial", "helvetica",
                                              "notosans", "roboto", "opensans", "carlito",
                                              "calibri", "verdana")) else 1
    return (script,) + _pref_key(f)


def pick_font(want_family, need_text="", prefer=(), fonts=None):
    """Choose a font that can actually draw `need_text`.

    Returns dict: {path, family, requested, coverage_missing, candidates_tried,
    ok, note}.  `ok` is False when even the best candidate is missing glyphs --
    the caller must record that honestly instead of shipping tofu.
    """
    fonts = fonts if fonts is not None else discover_fonts()
    ordered = []
    for p in prefer:
        for f in fonts:
            if os.path.abspath(f["path"]) == os.path.abspath(p):
                ordered.append((1.0, f))
                break
    ordered += match_fonts(want_family, fonts)
    # always keep sane text faces as a last resort: a substitute that can draw
    # every glyph beats the requested family showing tofu boxes (and the
    # substitution is recorded per label + flagged as a soft check).
    ordered += [(0.25, f) for f in sorted(fonts, key=lambda f: _fallback_key(f, need_text))]
    if not ordered:
        ordered = [(0.25, f) for f in fonts]
    # de-duplicate, keeping order
    seen, cand = set(), []
    for sc, f in ordered:
        ap = os.path.abspath(f["path"])
        if ap in seen:
            continue
        seen.add(ap)
        cand.append((sc, f))
    if not cand:
        # last resort: DejaVu (bundled with matplotlib) or anything scored
        cand = [(0.0, f) for f in fonts if "dejavusans" in f["path"].lower().replace(" ", "")][:1]
    if not cand:
        return {"path": None, "family": None, "requested": want_family,
                "coverage_missing": list(need_text or ""), "candidates_tried": 0,
                "ok": False, "note": "no_fonts_found"}

    tried = []
    best = None
    for sc, f in cand[:60]:
        miss = missing_glyphs(f["path"], need_text)
        tried.append({"path": f["path"], "missing": miss, "score": round(sc, 3)})
        if not miss:
            return {"path": f["path"], "family": f["family"], "requested": want_family,
                    "coverage_missing": [], "candidates_tried": len(tried), "ok": True,
                    "note": "coverage_ok"}
        if best is None or len(miss) < len(best[1]):
            best = (f, miss)
    return {"path": best[0]["path"], "family": best[0]["family"], "requested": want_family,
            "coverage_missing": best[1], "candidates_tried": len(tried), "ok": False,
            "note": "no_font_covers_all_glyphs",
            "tried": tried[:6]}


# ---------------------------------------------------------------------------
# metrics + wrapping
# ---------------------------------------------------------------------------

_CJK = re.compile(r"[\u2e80-\u9fff\u3000-\u303f\uff00-\uffef]")
_NO_LINE_START = "，。、；：？！）】》”’,.;:?!)]}%‰℃"
_NO_LINE_END = "（【《“‘([{"


def _units(text):
    """Split into indivisible layout units: words, numbers, single CJK chars."""
    out = []
    buf = ""
    for ch in text:
        if _CJK.match(ch) or ch.isspace():
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def _segments(line):
    """Split a wrapped line into (text, is_space) segments for measurement."""
    segs = []
    buf = ""
    for ch in line:
        if ch == " ":
            if buf:
                segs.append((buf, False))
                buf = ""
            segs.append((" ", True))
        else:
            buf += ch
    if buf:
        segs.append((buf, False))
    return segs


def load_font(path, size, weight=400.0):
    """Load a face at `size`, pinning a variable font to a normal weight.

    A variable font (NotoSansSC-VF.ttf, Inter-Variable, ...) instantiates at its
    default axis, which for several CJK family files is the THINEST master
    (NotoSansSC-VF defaults to Weight=100).  The label then comes out as a faint
    hairline that neither matches the original figure nor reads at small sizes,
    while every measurement still says "fits" because the metrics are regular.
    Pinning the weight here means the render, the measurement and the self-test
    all see the same face.
    """
    font = ImageFont.truetype(path, int(max(6, round(size))), index=0)
    try:
        axes = font.get_variation_axes()
    except Exception:
        axes = None
    if not axes:
        return font
    try:
        font.set_variation_by_name("Regular")
        return font
    except Exception:
        pass
    try:
        vals = []
        for i, ax in enumerate(axes):
            lo = float(ax.get("minimum", 0))
            hi = float(ax.get("maximum", 0))
            name = ax.get("name", b"")
            if isinstance(name, bytes):
                name = name.decode("latin-1", "replace")
            want = float(weight) if "eight" in str(name) else float(ax.get("default", lo))
            vals.append(min(max(want, lo), hi) if hi > lo else want)
        font.set_variation_by_axes(vals)
    except Exception:
        pass
    return font


def line_ink(font, text):
    """Ink extents of one rendered line: (w, h, dx, dy) relative to draw point."""
    if text == "":
        return 0, 0, 0, 0
    try:
        l, t, r, b = font.getbbox(text)
    except Exception:
        w = int(font.getlength(text))
        return w, int(font.size), 0, 0
    return int(r - l), int(b - t), int(l), int(t)


def wrap_paragraph(text, font, max_w, max_lines=4):
    """Greedy wrap that respects both Latin word breaks and CJK char breaks."""
    text = str(text).strip()
    if max_w <= 0:
        return [text], False
    if line_ink(font, text)[0] <= max_w:
        return [text], False
    units = _units(text)
    lines, cur, hard = [], "", False
    for u in units:
        if u.isspace():
            if cur.strip() == "":
                continue
            trial = cur + " "
            if line_ink(font, trial)[0] > max_w:
                lines.append(cur.rstrip())
                cur = ""
            else:
                cur = trial
            continue
        trial = cur + u
        if line_ink(font, trial)[0] <= max_w:
            cur = trial
            continue
        # would overflow
        if cur.strip():
            if u and u[0] in _NO_LINE_START:
                cur = cur + u            # keep punctuation attached
                lines.append(cur)
                cur = ""
                continue
            if cur and cur[-1] in _NO_LINE_END:
                lines.append(cur[:-1])
                cur = cur[-1] + u
                continue
            lines.append(cur.rstrip())
            cur = u
        else:
            # single unit wider than the box: hard character break
            hard = True
            piece = ""
            for ch in u:
                if line_ink(font, piece + ch)[0] <= max_w:
                    piece += ch
                else:
                    if piece:
                        lines.append(piece)
                    piece = ch
            cur = piece
        if len(lines) >= max_lines + 2:
            break
    if cur.strip():
        lines.append(cur.rstrip())
    return [ln for ln in lines if ln != ""] or [text], hard


def measure_block(lines, font, gap):
    """Ink size of a stacked block and the y offsets of each line."""
    metrics = []
    for ln in lines:
        metrics.append(line_ink(font, ln))
    widths = [m[0] for m in metrics]
    heights = [m[1] for m in metrics]
    total_h = sum(heights) + gap * max(0, len(lines) - 1)
    return {
        "lines": list(lines),
        "line_w": widths,
        "line_h": heights,
        "line_dx": [m[2] for m in metrics],
        "line_dy": [m[3] for m in metrics],
        "w": max(widths) if widths else 0,
        "h": total_h,
        "gap": gap,
    }


def fit_block(paragraphs, font_path, box_w, box_h, start_px, min_px,
              max_lines=1, gap_ratio=0.18, hard_min_px=5, rotation=0,
              measure_render=True):
    """Downward font-size search until the block fits the allowed box.

    Returns a dict with the accepted size, the wrapped lines, the block metrics
    and the full search history -- the history is what makes the recorded size
    auditable ("23 too wide, 22 too wide, 21 fits").

    `measure_render=True` decides "fits" from the *actually rendered* ink (the
    tile that will be pasted), not from the font's reported bbox: some faces
    report a bbox a little smaller than their real ink, and a 2px optimism here
    means a label that eats the neighbouring frame.
    """
    start_px = int(max(hard_min_px, round(start_px)))
    min_px = int(max(hard_min_px, round(min_px)))
    if min_px > start_px:
        min_px = start_px
    history = []
    size = start_px
    fallback = None
    while size >= min_px:
        try:
            font = load_font(font_path, size)
        except Exception as exc:  # pragma: no cover - broken font file
            return {"ok": False, "reason": "font_load_failed", "detail": str(exc),
                    "start_px": start_px, "min_px": min_px, "history": history}
        gap = max(1, int(round(gap_ratio * size)))
        lines, hard = [], False
        for para in paragraphs:
            got, h = wrap_paragraph(para, font, box_w, max_lines)
            lines.extend(got)
            hard = hard or h
        mb = measure_block(lines, font, gap)
        w, h = int(mb["w"]), int(mb["h"])
        if measure_render:
            tile, _ = render_block(mb, font_path, size, (0, 0, 0), rotation)
            tile, _ = crop_tile(tile)
            w, h = tile.size
            mb["w"], mb["h"] = int(w), int(h)
        rec = {"size": size, "lines": len(lines), "w": w, "h": h,
               "hard_break": hard}
        fits = (w <= box_w and h <= box_h and len(lines) <= max_lines)
        rec["fits"] = fits
        history.append(rec)
        if fits:
            return {"ok": True, "size": size, "gap": gap, "metrics": mb,
                    "hard_break": hard, "start_px": start_px, "min_px": min_px,
                    "history": history, "reason": "fits"}
        if fallback is None and mb["w"] <= box_w:
            fallback = (size, gap, mb, lines, hard)
        if len(history) >= 64:
            break
        size -= 1 if size <= 30 else 2

    # nothing fitted: keep the smallest attempt that at least fits the width
    if fallback is not None:
        size, gap, mb, lines, hard = fallback
        return {"ok": False, "size": size, "gap": gap, "metrics": mb,
                "hard_break": hard, "start_px": start_px, "min_px": min_px,
                "history": history, "reason": "min_size_overflow_height"}
    font = load_font(font_path, min_px)
    gap = max(1, int(round(gap_ratio * min_px)))
    lines = []
    for para in paragraphs:
        got, _ = wrap_paragraph(para, font, box_w, max_lines)
        lines.extend(got)
    mb = measure_block(lines, font, gap)
    return {"ok": False, "size": min_px, "gap": gap, "metrics": mb,
            "hard_break": True, "start_px": start_px, "min_px": min_px,
            "history": history, "reason": "min_size_overflow_width"}


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------


def render_block(block, font_path, size, color, rotation=0):
    """Draw the block onto a tight RGBA tile; return (tile, metrics).

    The tile's ink is at (0,0)..(w,h), so the caller only has to paste it at the
    position it wants -- no baseline arithmetic leaks out of this function.
    """
    font = load_font(font_path, size)
    mb = block
    w, h = max(1, int(mb["w"])), max(1, int(mb["h"]))
    pad = 8                                  # absorbs the face's bbox optimism
    img = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = (int(color[0]), int(color[1]), int(color[2]), 255)
    y = pad
    for i, ln in enumerate(mb["lines"]):
        lw = mb["line_w"][i]
        lh = mb["line_h"][i]
        x = pad + (w - lw) // 2 - mb["line_dx"][i]
        d.text((x, y - mb["line_dy"][i]), ln, font=font, fill=col)
        y += lh + mb["gap"]
    if rotation:
        img = img.rotate(float(rotation), expand=True, resample=Image.BICUBIC)
    return img, {"tile_w": img.size[0], "tile_h": img.size[1],
                 "ink_w": int(w), "ink_h": int(h)}


def crop_tile(tile):
    """Trim a rendered tile to its ink (alpha > 8) plus a 1px safety margin.

    PIL's ink metrics are exact for the glyphs, but a font's reported bbox can be
    a pixel optimistic; trimming here means the tile a caller pastes is never
    bigger than the ink it carries, which is what keeps the paste region honest.
    """
    import numpy as _np
    a = _np.asarray(tile)
    if a.size == 0 or a.shape[2] < 4:
        return tile, (0, 0, tile.size[0], tile.size[1])
    ys, xs = _np.nonzero(a[..., 3] > 8)
    if len(xs) == 0:
        return tile, (0, 0, tile.size[0], tile.size[1])
    x0 = max(0, int(xs.min()) - 1)
    y0 = max(0, int(ys.min()) - 1)
    x1 = min(tile.size[0], int(xs.max()) + 2)
    y1 = min(tile.size[1], int(ys.max()) + 2)
    return tile.crop((x0, y0, x1, y1)), (x0, y0, x1, y1)


def probe_dpi(path):
    """DPI recorded in the PNG header, or None (never invented)."""
    try:
        with Image.open(path) as im:
            dpi = im.info.get("dpi")
        if dpi:
            return float(dpi[0]), float(dpi[1])
    except Exception:
        pass
    return None


def pt_to_px(pt, dpi):
    if dpi:
        return float(pt) * dpi / 72.0
    return None
