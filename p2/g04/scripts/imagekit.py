"""imagekit.py -- deterministic pixel utilities for label repair.

Dependencies: numpy + Pillow only (no scipy, no opencv, no OCR, no network).
Every function here is reproducible from (image, parameters), which is what
lets the verification step *prove* that non-target pixels did not change.

Coordinate convention: bbox is [x0, y0, x1, y1] with x1/y1 EXCLUSIVE,
i.e. the region is img[y0:y1, x0:x1].  Every emitted bbox uses this.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

# --------------------------------------------------------------------------
# io
# --------------------------------------------------------------------------


def load_rgb(path):
    """Open any Pillow-readable image as an HxWx3 uint8 RGB array."""
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P", "PA"):
        im = im.convert("RGBA")
        base = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(base, im)
    elif im.mode != "RGB":
        im = im.convert("RGB")
    return np.asarray(im, dtype=np.uint8).copy()


def save_rgb(arr, path):
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").save(path)


def gray(rgb):
    a = rgb.astype(np.float32)
    return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]


# --------------------------------------------------------------------------
# colour helpers
# --------------------------------------------------------------------------


def mode_color(pix, quant=16):
    """Return (mean colour, purity) for the dominant quantised colour bin.

    pix: (N, 3) uint8.  purity = share of the winning bin (0..1).
    Quantisation keeps near-identical anti-aliased colours together.
    """
    if pix.size == 0:
        return np.array([255.0, 255.0, 255.0], np.float32), 0.0
    pix = pix.reshape(-1, 3)
    q = (pix.astype(np.int16) // quant).astype(np.int32)
    key = (q[:, 0] << 10) | (q[:, 1] << 5) | q[:, 2]
    vals, counts = np.unique(key, return_counts=True)
    win = vals[int(np.argmax(counts))]
    sel = pix[key == win]
    return sel.mean(axis=0), float(counts.max()) / float(len(key))


def hexcol(c):
    return "#%02x%02x%02x" % tuple(int(round(v)) for v in np.clip(c, 0, 255))


def parse_hex(s, default=(0, 0, 0)):
    if not s:
        return np.array(default, np.float32)
    s = str(s).strip().lstrip("#")
    if len(s) == 8:
        s = s[:6]
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    try:
        return np.array([int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)], np.float32)
    except Exception:
        return np.array(default, np.float32)


def color_dist(a, b):
    a = np.asarray(a, np.float32).reshape(-1, 3)
    b = np.asarray(b, np.float32).reshape(-1, 3)
    return np.abs(a - b).sum(axis=-1)


# --------------------------------------------------------------------------
# masks
# --------------------------------------------------------------------------


def _long_runs(mask, min_len, axis):
    """Pixels belonging to a straight run of at least `min_len` along `axis`."""
    if min_len <= 1:
        return np.zeros_like(mask)
    m = mask if axis == 1 else mask.T
    L = int(min_len)
    if m.shape[1] <= L:
        return np.zeros_like(mask)
    pad = np.zeros((m.shape[0], 1), np.int32)
    c = np.cumsum(np.concatenate([pad, m.astype(np.int32)], axis=1), axis=1)
    win = c[:, L:] - c[:, :-L]
    full = win >= L
    out = np.zeros_like(m)
    w = full.shape[1]
    for shift in range(L):
        out[:, shift:shift + w] |= full
    return out if axis == 1 else out.T


def suppress_straight_lines(mask, min_len):
    """Strip long axis-aligned runs (gridlines, frames, table rules) from a mask.

    Without this, a label drawn ON a gridline is one connected component with the
    gridline, and the gridline is one component with the plot frame -- so the
    whole figure becomes a single blob and the label disappears from detection.
    Glyph strokes are far shorter than `min_len`, so they survive untouched; the
    result is dilated by 1px so the corners and stubs left at a line's ends do
    not come back as fake "glyphs".
    """
    lines = _long_runs(mask, min_len, 1) | _long_runs(mask, min_len, 0)
    if not lines.any():
        return mask
    return mask & ~dilate(lines, 2)


def edge_mask(g, thr=14.0, max_density=0.30, drop_lines=False, line_min_len=None):
    """Binary mask of pixels adjacent to a >thr jump in luminance.

    Adaptive: if the fixed threshold lights up more than `max_density` of the
    canvas the image is too busy (photo / heatmap), so the threshold is raised
    until the mask is usable.  The chosen threshold is returned for reporting.
    """
    a = g.astype(np.int16)
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, :-1] = np.abs(a[:, 1:] - a[:, :-1])
    gx[:, -1] = gx[:, -2]
    gy[:-1, :] = np.abs(a[1:, :] - a[:-1, :])
    gy[-1, :] = gy[-2, :]
    mag = np.maximum(gx, gy)
    for t in (thr, thr * 2, thr * 3, thr * 5, thr * 8):
        m = mag > t
        if m.mean() <= max_density:
            break
    if drop_lines:
        L = line_min_len or max(25, int(0.04 * max(m.shape)))
        m = suppress_straight_lines(m, L)
    return m, float(t)


def dilate(mask, r=1):
    out = mask.copy()
    for _ in range(int(r)):
        m = out
        n = m.copy()
        n[1:, :] |= m[:-1, :]
        n[:-1, :] |= m[1:, :]
        n[:, 1:] |= m[:, :-1]
        n[:, :-1] |= m[:, 1:]
        n[1:, 1:] |= m[:-1, :-1]
        n[:-1, :-1] |= m[1:, 1:]
        n[1:, :-1] |= m[:-1, 1:]
        n[:-1, 1:] |= m[1:, :-1]
        out = n
    return out


def _row_runs(row):
    pad = np.zeros(row.size + 2, np.int8)
    pad[1:-1] = row
    d = np.diff(pad)
    starts = np.flatnonzero(d == 1)
    ends = np.flatnonzero(d == -1) - 1
    return starts, ends


class _UF:
    __slots__ = ("p",)

    def __init__(self):
        self.p = []

    def add(self):
        self.p.append(len(self.p))
        return len(self.p) - 1

    def find(self, a):
        p = self.p
        root = a
        while p[root] != root:
            root = p[root]
        while p[a] != root:
            p[a], a = root, p[a]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def connected_components(mask, connectivity=8):
    """Label the mask.  Returns (labels int32 array, list of component dicts).

    Run-length + union-find; no scipy needed.  Component dicts carry bbox/area
    so callers never have to touch the label image again.
    """
    H, W = mask.shape
    pad_x = 1 if connectivity == 8 else 0
    uf = _UF()
    runs = []                       # (y, x0, x1, id)
    prev = []                       # (x0, x1, id) of previous row
    for y in range(H):
        row = mask[y]
        if not row.any():
            prev = []
            continue
        s, e = _row_runs(row)
        cur = []
        i = 0
        for x0, x1 in zip(s.tolist(), e.tolist()):
            my = uf.add()
            while i < len(prev) and prev[i][1] < x0 - pad_x:
                i += 1
            k = i
            while k < len(prev) and prev[k][0] <= x1 + pad_x:
                uf.union(my, prev[k][2])
                k += 1
            cur.append((x0, x1, my))
            runs.append((y, x0, x1, my))
        prev = cur

    stats = {}
    for (y, x0, x1, rid) in runs:
        r = uf.find(rid)
        st = stats.get(r)
        if st is None:
            stats[r] = {"x0": x0, "x1": x1, "y0": y, "y1": y, "area": x1 - x0 + 1, "runs": 1, "root": r}
        else:
            if x0 < st["x0"]:
                st["x0"] = x0
            if x1 > st["x1"]:
                st["x1"] = x1
            if y < st["y0"]:
                st["y0"] = y
            st["y1"] = y
            st["area"] += x1 - x0 + 1
            st["runs"] += 1

    comps = list(stats.values())
    comps.sort(key=lambda c: (c["y0"], c["x0"]))
    labels = np.zeros((H, W), np.int32)
    root2idx = {}
    for k, st in enumerate(comps):
        root2idx[st["root"]] = k + 1
    for (y, x0, x1, rid) in runs:
        labels[y, x0:x1 + 1] = root2idx[uf.find(rid)]
    for k, st in enumerate(comps):
        st["id"] = k + 1
        st["w"] = st["x1"] - st["x0"] + 1
        st["h"] = st["y1"] - st["y0"] + 1
        st["fill"] = st["area"] / float(max(1, st["w"] * st["h"]))
        st.pop("root", None)
    return labels, comps


# --------------------------------------------------------------------------
# text-line grouping
# --------------------------------------------------------------------------


def _v_overlap(a, b):
    lo = max(a["y0"], b["y0"])
    hi = min(a["y1"], b["y1"])
    return max(0, hi - lo + 1)


def _ink_colour(img, box, keep_frac=0.10):
    """Median colour of the darkest `keep_frac` of a box's pixels.

    Used as a cheap "is this the same piece of writing" test while merging: one
    label is drawn in one colour, so ink of a clearly different hue (a red data
    curve crossing an annotation, a coloured marker under a caption) must never
    be absorbed into the label's box.

    The fraction is deliberately small: a sparse label ("T >") covers only a few
    percent of its box, so a wider sample is mostly background and would report
    pale pink for dark-red text.  10% of the darkest pixels is the strokes.
    """
    H_, W_ = img.shape[:2]
    x0, x1 = max(0, int(box["x0"])), min(W_, int(box["x1"]) + 1)
    y0, y1 = max(0, int(box["y0"])), min(H_, int(box["y1"]) + 1)
    if x1 <= x0 or y1 <= y0:
        return None
    sub = img[y0:y1, x0:x1].reshape(-1, 3)
    if not len(sub):
        return None
    lum = gray(sub.reshape(-1, 1, 3))[:, 0]
    keepn = max(1, int(round(keep_frac * len(sub))))
    sel = np.argsort(lum)[:keepn]
    return np.median(sub[sel], axis=0)


def _same_ink(a, b, tol=60.0):
    if a is None or b is None:
        return True
    return float(np.abs(np.asarray(a, np.float32) - np.asarray(b, np.float32)).max()) <= tol


def _has_glyph_gaps(mask, comp):
    """True when a wide component has the internal structure of a row of marks.

    Counts, per column, how many separate vertical ink runs the component has.
    A glyph is a stack of strokes, so most of its columns contain two or more
    runs (the bowl of an "o", the three bars of a "m"); a rule, a frame edge or
    a filled bar has exactly one run in every column.  This is what keeps a
    large merged CJK label from being thrown away as "oversized" -- a 30px
    annotation on a coloured bar touches its neighbours, so it has no empty
    column anywhere and a gap-based test cannot see it at all.
    """
    x0, x1 = max(0, comp["x0"]), min(mask.shape[1], comp["x1"] + 1)
    y0, y1 = max(0, comp["y0"]), min(mask.shape[0], comp["y1"] + 1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return False
    sub = mask[y0:y1, x0:x1]
    if float(sub.mean()) > 0.80:
        return False                     # solid: a bar, not a line of text
    padded = np.zeros((sub.shape[0] + 2, sub.shape[1]), np.int8)
    padded[1:-1] = sub
    rises = np.diff(padded, axis=0) == 1
    runs_per_col = rises.sum(axis=0)
    return float((runs_per_col >= 2).mean()) >= 0.25


def group_text(img, thr=None, min_h=4, max_h_frac=0.18, max_comps=400000,
               drop_long_lines=True):
    """Detect text-ish blocks.

    Returns (candidates, info).  Each candidate:
        {id, bbox, n_lines, n_comps, stroke_h, line_h, text_color, bg_color,
         bg_purity, ink_density, rotation_hint, lines: [bbox...]}

    The detector is deliberately conservative about what counts as a glyph and
    generous about what it merges: a label split into several words must come
    back as ONE candidate, otherwise the erase box would leave debris behind.
    """
    H, W = img.shape[:2]
    g = gray(img)
    m, used_thr = edge_mask(g, 14.0 if thr is None else float(thr),
                            drop_lines=drop_long_lines)
    labels, comps = connected_components(m)
    info = {
        "canvas": [int(W), int(H)],
        "edge_threshold": used_thr,
        "edge_density": float(m.mean()),
        "components": len(comps),
        "filtered": {"too_tall": 0, "too_wide": 0, "too_small": 0, "too_full": 0,
                     "hollow": 0, "oversized": 0},
    }
    if len(comps) > max_comps:
        info["note"] = "component count over cap; detection may be coarse"
    max_h = max(min_h + 1, int(round(max_h_frac * H)), 24)
    keep = []
    for c in comps:
        if c["h"] < min_h or c["area"] < 12:
            info["filtered"]["too_small"] += 1
            continue
        if c["h"] > max_h and c["fill"] < 0.30:
            info["filtered"]["too_tall"] += 1
            continue
        if c["w"] > 0.75 * W and c["w"] > 8 * c["h"]:
            info["filtered"]["too_wide"] += 1
            continue
        keep.append(c)

    # a glyph is a compact mark; a box outline, a frame or a rule is not.
    # Both thresholds are relative to the figure's own median glyph height, so
    # the same code works on a 900px sketch and a 4000px poster.
    #
    # A width test alone is not enough: large CJK text merges into ONE component
    # that is wide AND only ~2x a glyph tall, and a white-on-blue annotation bar
    # is wide AND hollow.  Both are perfectly good labels.  What separates them
    # from a rule is internal structure -- text is a row of marks with empty
    # columns between them, a rule is solid along its whole length.
    med_h = float(np.median([c["h"] for c in keep])) if keep else float(max(6, min_h * 2))
    keep2 = []
    for c in keep:
        wide = c["w"] > 6.0 * med_h
        low = c["fill"] < 0.30
        texty = wide and _has_glyph_gaps(m, c)
        # room under a threshold the eye can still count as one mark
        if c["h"] > 3.0 * med_h and not wide and not low:
            info["filtered"]["oversized"] += 1
            continue
        if wide and c["h"] <= 2.0 * med_h and not texty:
            info["filtered"]["oversized"] += 1
            continue
        if wide and low and not texty:
            info["filtered"]["oversized"] += 1
            continue
        if c["fill"] < 0.12 and min(c["w"], c["h"]) > 2.2 * med_h and not texty:
            info["filtered"]["hollow"] += 1
            continue
        if c["fill"] < 0.16 and c["w"] > 2.0 * c["h"] and not texty:
            info["filtered"]["hollow"] += 1
            continue
        keep2.append(c)
    keep = keep2
    info["median_glyph_h"] = round(med_h, 1)

    # ---- merge components into text lines ----------------------------------
    keep.sort(key=lambda c: (c["y0"], c["x0"]))
    lines = []
    for c in keep:
        placed = False
        for ln in lines:
            if _v_overlap(c, ln) < 0.45 * min(c["h"], ln["h"]):
                continue
            hmax = max(c["h"], ln["h"])
            if abs(c["h"] - ln["h"]) > 0.55 * hmax:
                continue
            gap = max(c["x0"] - ln["x1"] - 1, ln["x0"] - c["x1"] - 1)
            if gap <= max(1.5 * hmax, 10):
                ln["x0"] = min(ln["x0"], c["x0"])
                ln["x1"] = max(ln["x1"], c["x1"])
                ln["y0"] = min(ln["y0"], c["y0"])
                ln["y1"] = max(ln["y1"], c["y1"])
                ln["h"] = ln["y1"] - ln["y0"] + 1
                ln["w"] = ln["x1"] - ln["x0"] + 1
                ln["n"] += 1
                ln["hs"].append(c["h"])
                placed = True
                break
        if not placed:
            lines.append({"x0": c["x0"], "x1": c["x1"], "y0": c["y0"], "y1": c["y1"],
                          "h": c["h"], "w": c["w"],
                          "n": 1, "hs": [c["h"]]})
    for ln in lines:
        ln["h"] = ln["y1"] - ln["y0"] + 1
        ln["w"] = ln["x1"] - ln["x0"] + 1
        ln["stroke_h"] = float(np.median(ln["hs"])) if ln["hs"] else float(ln["h"])
        ln["ink"] = _ink_colour(img, ln)

    # ---- merge lines into blocks -------------------------------------------
    lines.sort(key=lambda l: (l["y0"], l["x0"]))
    blocks = []
    for ln in lines:
        placed = False
        for b in blocks:
            lh = max(ln["h"], b["line_h"])
            vgap = ln["y0"] - b["y1"] - 1
            if vgap > max(0.9 * lh, 8) or vgap < -0.4 * lh:
                continue
            hov = _v_overlap(ln, b)
            hov_prev = _h_overlap(ln, b)
            if hov_prev <= 0.5 * min(ln["w"], b["w"]):
                continue
            if abs(ln["h"] - b["line_h"]) > 0.6 * lh:
                continue
            if hov >= 0.5 * min(ln["h"], b["line_h"]):
                continue  # same line, already handled
            if not _same_ink(ln.get("ink"), b.get("ink")):
                continue  # different colour: a curve crossing a label, not a second row
            b["x0"] = min(b["x0"], ln["x0"])
            b["x1"] = max(b["x1"], ln["x1"])
            b["y0"] = min(b["y0"], ln["y0"])
            b["y1"] = max(b["y1"], ln["y1"])
            b["lines"].append(ln)
            b["ink"] = _ink_colour(img, b)
            b["line_h"] = float(np.median([x["h"] for x in b["lines"]]))
            b["w"] = b["x1"] - b["x0"] + 1
            b["h"] = b["y1"] - b["y0"] + 1
            placed = True
            break
        if not placed:
            blocks.append({"x0": ln["x0"], "x1": ln["x1"], "y0": ln["y0"], "y1": ln["y1"],
                           "w": ln["w"], "h": ln["h"], "ink": ln.get("ink"),
                           "lines": [ln], "line_h": float(ln["h"]),
                           "multi": bool(ln["h"] > 1.55 * ln["h"] and len(ln["hs"]) > 1)})

    # ---- merge blocks that sit on the same baseline (one label, many words) --
    # The line grouper already absorbs the word gaps of a single label; this
    # second pass only fuses what it left behind, and it is deliberately
    # conservative (see _merge_horizontal).
    blocks = _merge_horizontal(blocks, img, H, gate_on=_has_two_row_block(blocks))
    blocks = _merge_vertical_columns(blocks, H)

    # ---- describe candidates ----------------------------------------------
    cands = []
    page_bg, _ = mode_color(np.concatenate([img[0:1, :].reshape(-1, 3),
                                            img[-1:, :].reshape(-1, 3),
                                            img[:, 0:1].reshape(-1, 3),
                                            img[:, -1:].reshape(-1, 3)]))
    for k, b in enumerate(blocks):
        x0, x1, y0, y1 = b["x0"], b["x1"] + 1, b["y0"], b["y1"] + 1
        x0 = max(0, x0 - 1)
        y0 = max(0, y0 - 1)
        x1 = min(W, x1 + 1)
        y1 = min(H, y1 + 1)
        sub = img[y0:y1, x0:x1]
        if sub.size == 0:
            continue
        ring = _ring_pixels(img, (x0, y0, x1, y1), 3)
        # text colour is measured from the box's own darkest ink, not from a mode
        # of "everything that is not the background": a gridline crossing behind
        # the glyphs carries far more pixels than the strokes do and would win
        bg, purity = mode_color(ring)
        txt = np.array([0.0, 0.0, 0.0], np.float32)
        sp = b.get("_space")
        if sp and sp[1] - sp[0] > 0:
            xa, xb, ya, yb = sp
            px = img[max(0, ya):max(1, yb), max(0, xa):max(1, xb)].reshape(-1, 3)
            if len(px):
                share = float((color_dist(px, bg) > 26).mean())
                # ink in the "gap" means these are two real labels, not one
                # (tolerant when the gap is just a space, strict when it is wide)
                tol_ink = 0.20 if b.get("_space_strict") else 0.03
                if share > tol_ink:
                    continue
        ink = _ink_pixels(sub, bg)
        if ink is None or len(ink) == 0:
            continue
        # the label's colour is its DARKEST ink (the strokes), so a gridline or a
        # table rule passing behind the text cannot vote
        lums = gray(ink.reshape(-1, 1, 3))[:, 0]
        keepn = max(1, int(round(0.35 * len(ink))))
        txt, _ = mode_color(ink[np.argsort(lums)[:keepn]], quant=8)
        n_lines = len(b["lines"])
        stroke_h = float(np.median([ln["stroke_h"] for ln in b["lines"]]) or (y1 - y0))
        w, h = x1 - x0, y1 - y0
        cands.append({
            "id": 0,
            "bbox": [int(x0), int(y0), int(x1), int(y1)],
            "w": int(w), "h": int(h),
            "n_lines": int(n_lines),
            "line_boxes": [[int(l["x0"]), int(l["y0"]), int(l["x1"] + 1), int(l["y1"] + 1)] for l in b["lines"]],
            "stroke_h": round(stroke_h, 1),
            "line_h": round(float(b["line_h"]), 1),
            "text_color": hexcol(txt),
            "bg_color": hexcol(bg),
            "bg_purity": round(purity, 3),
            "ink_density": round(len(ink) / float(max(1, w * h)), 3),
            "rotation_hint": 90 if (h > 2.2 * w and w <= 0.06 * W) else 0,
        })
    cands.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
    cands = _drop_contained(cands)
    for i, c in enumerate(cands):
        c["id"] = i + 1
    info["page_bg"] = hexcol(page_bg)
    info["blocks"] = len(cands)
    return cands, info


def _h_overlap(a, b):
    lo = max(a["x0"], b["x0"])
    hi = min(a["x1"], b["x1"])
    return max(0, hi - lo + 1)


def _has_two_row_block(blocks):
    """True when the page already has a real multi-row label.

    That is the fingerprint of a DIFFERENT label sitting close on the same
    baseline (a last data point next to a band, a caption next to a legend).
    Only then is the strict space-gap test needed; on a page of plain labels the
    looser rule recovers words that a CJK face's padded glyph boxes had split.
    """
    return any(b["w"] > b["h"] and b["h"] > 1.55 * b["line_h"] for b in blocks)


def _merge_horizontal(blocks, img=None, H_=0, gate_on=False):
    """Fuse neighbouring blocks on the same baseline into one label.

    A label such as "磁通密集 (mT)" arrives as "磁通密集" + "(mT)" (the CJK font
    pads its glyph boxes, so the line grouper sees a gap).  Leaving them apart
    would erase only half the label.  The gap tolerated here is generous; what
    stops runaway merging is the row check, the height ratio and the ink-fill
    check on the space between the two blocks.
    """
    if not blocks:
        return blocks
    blocks = sorted(blocks, key=lambda b: (b["y0"], b["x0"]))
    changed = True
    while changed:
        changed = False
        out = []
        for b in blocks:
            merged = False
            for o in out:
                if o["y1"] + 1 < b["y0"] or b["y1"] + 1 < o["y0"]:
                    continue
                lh = max(o["h"], b["h"])
                if abs(o["h"] - b["h"]) > 0.7 * lh:
                    continue
                # "multi-line" is judged by vertical extent, not by how many
                # fragments the line grouper left behind: two words of ONE label
                # arrive as two single-row blocks and must still fuse.
                o_multi = o["h"] > 1.55 * o["line_h"]
                b_multi = b["h"] > 1.55 * b["line_h"]
                if o_multi and b_multi:
                    continue
                if o_multi or b_multi:
                    # a single-row block may merge into a multi-row one only when
                    # it sits INSIDE that block's vertical span (a continuation of
                    # one label), not beside it as a separate label
                    multi, single = (o, b) if o_multi else (b, o)
                    if not (multi["y0"] - 2 <= single["y0"] and single["y1"] <= multi["y1"] + 2):
                        continue
                gap = max(b["x0"] - o["x1"] - 1, o["x0"] - b["x1"] - 1)
                vo = _v_overlap(o, b)
                if gap < 0:
                    # glyph boxes of a CJK face can pad so much that two halves of
                    # ONE label come back as boxes that overlap horizontally
                    if vo < 0.6 * min(o["h"], b["h"]):
                        continue
                else:
                    cap = max(1.5 * lh, 18)
                    if gap > cap:
                        # a wider gap is only a space if the strip between the two
                        # boxes is provably empty -- that is how "phi" "=" "0.5"
                        # comes back as one label while its enclosing frame does not
                        xa, xb = o["x1"] + 1, b["x0"] - 1
                        if b["x1"] < o["x0"]:
                            xa, xb = b["x1"] + 1, o["x0"] - 1
                        strip = None
                        if img is not None and xb > xa:
                            y0 = max(0, max(o["y0"], b["y0"]) - 1)
                            y1 = min(H_, min(o["y1"], b["y1"]) + 1)
                            strip = img[max(0, y0):max(0, y1), max(0, xa):max(0, xb)]
                        if strip is None or strip.size == 0:
                            continue
                        bg, _ = mode_color(_ring_pixels(
                            img, union_box([o["x0"], o["y0"], o["x1"], o["y1"]],
                                           [b["x0"], b["y0"], b["x1"], b["y1"]]), 4))
                        ink = color_dist(strip.reshape(-1, 3), bg) > 40
                        cov = float(ink.mean())
                        if cov <= 0.10:
                            pass                      # an empty space: one label
                        else:
                            # ink in the gap is fine when it is a low separator
                            # glyph ("=", "-", ":") that is centred and does not
                            # span the strip; a real label boundary does.
                            band = ink.reshape(strip.shape[0], strip.shape[1])
                            rows = np.flatnonzero(band.any(axis=1))
                            span = (rows[-1] - rows[0] + 1) / float(band.shape[0]) if len(rows) else 1.0
                            touches = len(rows) and (rows[0] == 0 or rows[-1] == band.shape[0] - 1)
                            shared = min(o["y1"], b["y1"]) - max(o["y0"], b["y0"]) + 1
                            if touches or span > 0.55 or shared < 0.6 * lh:
                                continue
                        if gap > max(2.5 * lh, 34):
                            continue
                if not _same_ink(o.get("ink"), b.get("ink")):
                    continue
                if gate_on and gap >= 3:
                    # on a page that already has a multi-row label, a wide gap has
                    # to look like a space in every respect
                    xa, xb = min(o["x1"], b["x1"]) + 1, max(o["x0"], b["x0"]) - 1
                    shared = min(o["y1"], b["y1"]) - max(o["y0"], b["y0"]) + 1
                    if xb - xa <= 0 or shared < 0.6 * lh or (xb - xa) > 1.8 * lh:
                        continue
                    o["_space"] = (xa, xb, max(o["y0"], b["y0"]), min(o["y1"], b["y1"]))
                    if img is not None:
                        y0 = max(0, max(o["y0"], b["y0"]) - 1)
                        y1 = min(H_, min(o["y1"], b["y1"]) + 1)
                        strip = img[max(0, y0):max(0, y1), max(0, xa):max(0, xb)]
                        if strip.size:
                            bg, _ = mode_color(_ring_pixels(
                                img, union_box([o["x0"], o["y0"], o["x1"], o["y1"]],
                                               [b["x0"], b["y0"], b["x1"], b["y1"]]), 4))
                            cov = float((color_dist(strip.reshape(-1, 3), bg) > 40).mean())
                            if cov > 0.12:
                                continue
                o["x0"] = min(o["x0"], b["x0"])
                o["x1"] = max(o["x1"], b["x1"])
                o["y0"] = min(o["y0"], b["y0"])
                o["y1"] = max(o["y1"], b["y1"])
                o["w"] = o["x1"] - o["x0"] + 1
                o["h"] = o["y1"] - o["y0"] + 1
                o["lines"] = o["lines"] + b["lines"]
                o["ink"] = _ink_colour(img, o) if img is not None else o.get("ink")
                o["line_h"] = float(np.median([x["h"] for x in o["lines"]]))
                o["multi"] = o["h"] > 1.55 * o["line_h"]
                merged = True
                changed = True
                break
            if not merged:
                out.append(b)
        blocks = sorted(out, key=lambda b: (b["y0"], b["x0"]))
    return blocks


def _merge_vertical_columns(blocks, H):
    """Fuse the fragments of a ROTATED label into one candidate.

    A 90-degree y-axis title arrives as a vertical stack of small blocks.  They
    share a column, sit a few pixels apart, and the union is clearly taller than
    it is wide -- that is the signature used here.  Ordinary stacked tick labels
    stay apart because their gaps are an order of magnitude larger.
    """
    if not blocks:
        return blocks
    blocks = sorted(blocks, key=lambda b: (b["x0"], b["y0"]))
    changed = True
    while changed:
        changed = False
        out = []
        for b in blocks:
            merged = False
            for o in out:
                # the fragments of a rotated label share a column: their
                # horizontal centres line up to within about one glyph height,
                # which is far tighter than any neighbouring tick label
                cxo = (o["x0"] + o["x1"]) / 2.0
                cxb = (b["x0"] + b["x1"]) / 2.0
                if abs(cxo - cxb) > max(0.6 * min(o["line_h"], b["line_h"]), 6):
                    continue
                ov = _h_overlap(o, b)
                if ov < 0.5 * min(o["w"], b["w"]):
                    continue
                if not _same_ink(o.get("ink"), b.get("ink")):
                    continue
                if abs(o["w"] - b["w"]) > 0.6 * max(o["w"], b["w"]):
                    continue
                lo, hi = (o, b) if o["y0"] <= b["y0"] else (b, o)
                gap = hi["y0"] - lo["y1"] - 1
                # overlap or a small gap both merge: a rotated string's fragments
                # often share rows, and one glyph piece can sit inside another's span
                if gap > max(0.7 * min(o["line_h"], b["line_h"]), 10):
                    continue
                ny0 = min(o["y0"], b["y0"])
                ny1 = max(o["y1"], b["y1"])
                nw = max(o["x1"], b["x1"]) - min(o["x0"], b["x0"]) + 1
                nh = ny1 - ny0 + 1
                tall_enough = nh >= 1.8 * nw
                if not tall_enough or nh > 0.85 * H:
                    continue
                o["x0"] = min(o["x0"], b["x0"])
                o["x1"] = max(o["x1"], b["x1"])
                o["y0"], o["y1"] = ny0, ny1
                o["w"], o["h"] = o["x1"] - o["x0"] + 1, nh
                o["lines"] = o["lines"] + b["lines"]
                o["line_h"] = float(np.median([x["h"] for x in o["lines"]]))
                o["multi"] = True
                merged = True
                changed = True
                break
            if not merged:
                out.append(b)
        blocks = sorted(out, key=lambda b: (b["y0"], b["x0"]))
    return blocks


def _drop_contained(cands):
    """Remove candidates that are essentially covered by a bigger one.

    Artwork detail inside a candidate's box (an arrow head, a marker, a piece of
    a filled area) can surface as its own block; offering it as a "label" would
    invite the agent to erase the wrong thing.
    """
    keep = []
    for c in sorted(cands, key=lambda c: -(c["w"] * c["h"])):
        box = c["bbox"]
        covered = False
        for k in keep:
            kx0, ky0, kx1, ky1 = k["bbox"]
            if (box[0] >= kx0 - 2 and box[1] >= ky0 - 2
                    and box[2] <= kx1 + 2 and box[3] <= ky1 + 2):
                covered = True
                break
        if not covered:
            keep.append(c)
    return sorted(keep, key=lambda c: (c["bbox"][1], c["bbox"][0]))


def estimate_text_color(img, box, bg=None, tol=26, keep_frac=0.35):
    """Colour of the LABEL inside `box`, ignoring rules and gridlines.

    Text is the darkest ink in its box; a gridline crossing behind it is lighter
    and covers far more pixels, so a plain mode over "everything that is not the
    background" would return the gridline's grey instead of the glyph colour.
    """
    H, W = img.shape[:2]
    x0, y0, x1, y1 = clip_box(box, W, H)
    if x1 <= x0 or y1 <= y0:
        return np.array([20.0, 20.0, 20.0], np.float32), 0
    sub = img[y0:y1, x0:x1]
    if bg is None:
        bg, _ = mode_color(_ring_pixels(img, box, 3))
    bg = np.asarray(bg, np.float32)
    pix = sub.reshape(-1, 3)
    ink = pix[color_dist(pix, bg) > tol]
    if len(ink) == 0:
        return bg * 0.1, 0
    lum = gray(ink.reshape(-1, 1, 3))[:, 0]
    order = np.argsort(lum)
    take = ink[order[:max(1, int(round(keep_frac * len(order))))]]
    col, _ = mode_color(take, quant=8)
    return col, len(ink)


def _ring_pixels(img, box, pad=3):
    """Pixels in a band around `box` (the box itself excluded).

    Tolerates a box given in any corner order and any box that only partly
    overlaps the canvas: it is a measurement helper, so an unusable box returns
    an empty array rather than raising inside numpy.
    """
    H, W = img.shape[:2]
    if box is None or len(box) != 4:
        return np.zeros((0, 3), np.uint8)
    x0, y0, x1, y1 = norm_box(box)
    ox0, oy0 = max(0, x0 - pad), max(0, y0 - pad)
    ox1, oy1 = min(W, x1 + pad), min(H, y1 + pad)
    if ox1 <= ox0 or oy1 <= oy0:
        return np.zeros((0, 3), np.uint8)
    outer = img[oy0:oy1, ox0:ox1].reshape(-1, 3)
    mask = np.ones((oy1 - oy0, ox1 - ox0), bool)
    ix0, iy0 = max(ox0, x0) - ox0, max(oy0, y0) - oy0
    ix1, iy1 = min(ox1, x1) - ox0, min(oy1, y1) - oy0
    if ix1 > ix0 and iy1 > iy0:
        mask[iy0:iy1, ix0:ix1] = False
    return outer[mask.reshape(-1)]


def _ink_pixels(sub, bg, tol=26):
    """Pixels of `sub` that are clearly not the background colour."""
    d = color_dist(sub, bg)
    return sub.reshape(-1, 3)[d.reshape(-1) > tol]


# --------------------------------------------------------------------------
# erase / fill
# --------------------------------------------------------------------------


def text_bbox_in_region(img, region, pad=2):
    """Tight bbox of the TEXT inside a loose region, ignoring frames and rules.

    A region like "the annotation at the bottom right" usually also contains an
    axis spine or a plot frame.  Taking the bbox of *all* edge content there
    would erase the frame together with the label, so components are filtered to
    glyph-sized marks relative to the region (frames are long and/or tall).
    """
    H, W = img.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in region]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return None, {"reason": "region_too_small"}
    sub = img[y0:y1, x0:x1]
    m, _ = edge_mask(gray(sub), 12.0, max_density=1.0)
    _, comps = connected_components(m)
    rh, rw = y1 - y0, x1 - x0
    keep, dropped = [], {"frame": 0, "too_small": 0, "outlier": 0}
    for c in comps:
        if c["h"] < 4:
            dropped["too_small"] += 1
            continue
        if c["h"] >= 0.55 * rh and c["w"] >= 0.55 * rw:
            dropped["frame"] += 1
            continue
        if c["h"] > 0.35 * rh and c["w"] > 0.35 * rw and c["fill"] < 0.35:
            dropped["frame"] += 1
            continue
        if c["w"] > 0.95 * rw and c["h"] <= 4:
            dropped["frame"] += 1
            continue
        keep.append(c)
    if not keep:
        return None, {"reason": "no_glyph_components", "dropped": dropped}
    med = float(np.median([c["h"] for c in keep]))
    keep = [c for c in keep if c["h"] <= max(3.5 * med, 14)]
    bx0 = min(c["x0"] for c in keep)
    bx1 = max(c["x1"] for c in keep) + 1
    by0 = min(c["y0"] for c in keep)
    by1 = max(c["y1"] for c in keep) + 1
    box = [max(0, x0 + bx0 - pad), max(0, y0 + by0 - pad),
           min(W, x0 + bx1 + pad), min(H, y0 + by1 + pad)]
    return box, {"kept_components": len(keep), "dropped": dropped,
                 "median_glyph_h": round(med, 1)}


def ink_bbox_in_region(img, region, pad=2):
    """Union bbox of all edge content inside `region` (exclusive x1/y1).

    This is how a loose region from a plan becomes a tight erase box: the
    caller says "the label lives around here", the pixels say exactly where.
    """
    H, W = img.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in region]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0:
        return None
    sub = img[y0:y1, x0:x1]
    g = gray(sub)
    m, _ = edge_mask(g, 12.0, max_density=1.0)
    ys, xs = np.nonzero(m)
    if len(xs) == 0:
        return None
    bx0 = max(0, x0 + int(xs.min()) - pad)
    by0 = max(0, y0 + int(ys.min()) - pad)
    bx1 = min(W, x0 + int(xs.max()) + 1 + pad)
    by1 = min(H, y0 + int(ys.max()) + 1 + pad)
    return [bx0, by0, bx1, by1]


def fill_box(img, box, content=None, max_rows_repair=420):
    """Replace `box` with a plausible background, leaving the array in place.

    Three-tier strategy, cheapest first:
      1. constant fill with the ring's dominant colour;
      2. per-row / per-column repair from the pixels just outside the box, so a
         gridline or a table rule that passed *behind* the text is continued
         instead of punched out;
      3. small-neighbourhood diffusion for anything the first two left ragged.

    Nothing outside `box` is written.  That is the invariant verify.py re-checks
    on the artefact.
    """
    H, W = img.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0:
        return {"filled": False, "reason": "empty_box"}

    ring = _ring_pixels(img, (x0, y0, x1, y1), 4)
    bg, purity = mode_color(ring)
    bw = x1 - x0
    bh = y1 - y0
    F = np.empty((bh, bw, 3), np.float32)
    F[:] = bg
    row_repair = 0
    col_repair = 0

    # ---- 1. row repair (continuation of horizontal structure) --------------
    if bh <= max_rows_repair * 4:
        for y in range(y0, y1):
            l = _band_med(img, y, y + 1, max(0, x0 - 4), x0)
            r = _band_med(img, y, y + 1, x1, min(W, x1 + 4))
            if l is None or r is None:
                continue
            if float(np.abs(l - r).max()) <= 12.0 and float(np.abs(l - bg).max()) > 10.0:
                F[y - y0, :] = (l + r) * 0.5
                row_repair += 1

    # ---- 2. column repair, only where rows left plain background -----------
    claimed = np.abs(F - bg).max(axis=2) > 6.0
    if bw <= max_rows_repair * 4:
        for x in range(x0, x1):
            t = _band_med(img, max(0, y0 - 4), y0, x, x + 1)
            b = _band_med(img, y1, min(H, y1 + 4), x, x + 1)
            if t is None or b is None:
                continue
            if float(np.abs(t - b).max()) <= 12.0 and float(np.abs(t - bg).max()) > 10.0:
                ci = x - x0
                sel = ~claimed[:, ci]
                F[sel, ci:ci + 1, :] = (t + b) * 0.5
                col_repair += int(sel.sum())

    out = img.copy()
    out[y0:y1, x0:x1] = np.clip(F, 0, 255).astype(np.uint8)

    # ---- 3. diffusion polish of residual structure -------------------------
    diffusion = 0
    if purity < 0.55 and content is not None:
        pad = 1
        oy0, ox0 = max(0, y0 - pad), max(0, x0 - pad)
        oy1, ox1 = min(H, y1 + pad), min(W, x1 + pad)
        reg = out[oy0:oy1, ox0:ox1].astype(np.float32)
        known = np.ones(reg.shape[:2], bool)
        known[y0 - oy0:y1 - oy0, x0 - ox0:x1 - ox0] = False
        iters = int(min(400, max(60, 2 * max(bh, bw))))
        _jacobi_fill(reg, known, iters)
        out[oy0:oy1, ox0:ox1] = np.clip(reg, 0, 255).astype(np.uint8)
        diffusion = iters

    img[y0:y1, x0:x1] = out[y0:y1, x0:x1]
    return {
        "filled": True,
        "bg_color": hexcol(bg),
        "bg_purity": round(purity, 3),
        "row_repair_px": int(row_repair * bw),
        "col_repair_px": int(col_repair),
        "diffusion_iters": diffusion,
        "warning": None if purity >= 0.55 else "erase_region_not_clean_background",
    }


def _band_med(img, y0, y1, x0, x1):
    if y1 <= y0 or x1 <= x0:
        return None
    band = img[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    if len(band) == 0:
        return None
    return np.median(band, axis=0)


def _jacobi_fill(u, known, iters):
    """Laplacian-style fill of ~known pixels from the boundary inward."""
    kf = known.astype(np.float32)[..., None]
    for _ in range(int(iters)):
        acc = np.zeros_like(u)
        cnt = np.zeros(u.shape[:2], np.float32)
        acc[1:, :] += u[:-1, :]
        cnt[1:, :] += 1
        acc[:-1, :] += u[1:, :]
        cnt[:-1, :] += 1
        acc[:, 1:] += u[:, :-1]
        cnt[:, 1:] += 1
        acc[:, :-1] += u[:, 1:]
        cnt[:, :-1] += 1
        cnt = np.maximum(cnt, 1)
        avg = acc / cnt[..., None]
        upd = (~known)[..., None]
        u = np.where(upd, avg, u)
    return u


# --------------------------------------------------------------------------
# diff / measurement
# --------------------------------------------------------------------------


def diff_mask(a, b, tol=0):
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    return d > tol, int((d > tol).sum())


def mask_bbox(mask):
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def clip_box(box, W, H):
    x0, y0, x1, y1 = [int(v) for v in box]
    return [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]


def norm_box(box):
    """Order a 4-tuple so it is a real rectangle: x0<=x1, y0<=y1.

    Every box in this package uses the convention [x0, y0, x1, y1] with x1/y1
    EXCLUSIVE, so a box whose corners were taken from two different rectangles
    in the wrong order (target block to the LEFT of the reference block, or
    ABOVE it) silently becomes a negative width/height.  numpy then raises
    "negative dimensions are not allowed" deep inside a slice, which used to
    abort the whole chain and produce no artefacts at all.  Sorting the corners
    here makes such a box merely "the bounding box of the two", which is what
    the caller always meant.
    """
    x0, y0, x1, y1 = [int(v) for v in box]
    return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]


def union_box(*boxes):
    """Bounding box of one or more boxes, in any corner order. None if none given."""
    pts = [b for b in boxes if b is not None and len(b) == 4]
    if not pts:
        return None
    x0 = min(min(int(b[0]), int(b[2])) for b in pts)
    y0 = min(min(int(b[1]), int(b[3])) for b in pts)
    x1 = max(max(int(b[0]), int(b[2])) for b in pts)
    y1 = max(max(int(b[1]), int(b[3])) for b in pts)
    return [x0, y0, x1, y1]


def box_ok(box):
    """True when the box is a usable, non-empty rectangle."""
    if box is None or len(box) != 4:
        return False
    x0, y0, x1, y1 = [int(v) for v in box]
    return x1 > x0 and y1 > y0


def safe_box(box, W, H, min_size=1):
    """clip + order; returns None instead of a degenerate rectangle.

    Callers use this to keep a bad box from reaching a numpy slice: an empty
    region must degrade to "nothing to do here", never to an exception.
    """
    if box is None or len(box) != 4:
        return None
    b = clip_box(norm_box(box), W, H)
    if b[2] - b[0] < min_size or b[3] - b[1] < min_size:
        return None
    return b


def box_area(box):
    x0, y0, x1, y1 = box
    return max(0, x1 - x0) * max(0, y1 - y0)


def intersect(a, b):
    return [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]


def content_mask(img, thr=12.0):
    """Everything that looks like drawn structure (lines, fills, shapes, text)."""
    g = gray(img)
    m, _ = edge_mask(g, thr, max_density=1.0)
    return dilate(m, 1)


def dark_ink_pixels(img, box, bg, rel=0.62):
    """Count dark (text-like) pixels inside `box` relative to a background colour.

    Used to prove a REMOVED annotation is really gone: gridlines and frames are
    light grey and stay under the threshold, while annotation text does not.
    """
    H, W = img.shape[:2]
    x0, y0, x1, y1 = clip_box(box, W, H)
    if x1 <= x0 or y1 <= y0:
        return 0, None
    sub = img[y0:y1, x0:x1]
    lum = gray(sub)
    bg_arr = np.asarray(bg, np.uint8).reshape(1, 1, 3)
    bg_lum = float(gray(bg_arr)[0, 0])
    thr = rel * bg_lum
    m = lum < thr
    if not m.any():
        return 0, None
    ys, xs = np.nonzero(m)
    bbox = [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]
    return int(m.sum()), bbox


def measure_text_ink(img, box, text_color, bg_hint=None, alpha_floor=32, tol=160, ref=None):
    """Measure the ink actually present in `box` of the *output* image.

    Used by verify.py to fill labels_check from pixels instead of from the plan.

    With a background hint the predicate is *alpha-equivalent*: a pixel counts
    as ink when it differs from the background by at least `alpha_floor`/255 of
    the full text-on-background contrast and sits on the text side of the
    segment.  That is exactly what "a glyph pixel with alpha >= alpha_floor"
    means after compositing, so the recorded box and the measured box agree
    without either of them being copied from the other.

    `ref` (the original figure) additionally requires the pixel to have CHANGED,
    which excludes surviving anti-aliasing of the label that used to be there --
    those pixels are neither drawn by this run nor part of the artwork.
    """
    H, W = img.shape[:2]
    x0, y0, x1, y1 = clip_box(box, W, H)
    if x1 <= x0 or y1 <= y0:
        return None, 0, "empty_box"
    sub = img[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    tc = np.asarray(text_color, np.float32)
    if bg_hint is not None:
        bg = np.asarray(bg_hint, np.float32)
        contrast = float(np.abs(tc - bg).sum())
        if contrast < 30:
            return None, 0, "text_colour_indistinct_from_background"
        d_bg = np.abs(sub - bg).sum(axis=1)
        d_tc = np.abs(sub - tc).sum(axis=1)
        # ...and it must also be on the TEXT side of the segment, not a gridline
        # or a table rule that was faithfully restored behind the label
        sel = (d_bg >= (alpha_floor / 255.0) * contrast) & (d_tc <= 0.5 * contrast)
        method = "alpha_equivalent(floor=%d/255)" % alpha_floor
    else:
        sel = np.abs(sub - tc).sum(axis=1) <= tol
        method = "text_colour"
    if ref is not None and ref.shape == img.shape:
        r = ref[y0:y1, x0:x1].reshape(-1, 3).astype(np.int16)
        changed = np.abs(r - sub.astype(np.int16)).max(axis=1) > 0
        sel = sel & changed
        method += "+changed_vs_original"
    if not sel.any():
        return None, 0, method + ":no_match"
    idx = np.flatnonzero(sel)
    w = x1 - x0
    ys = idx // w
    xs = idx % w
    bbox = [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]
    return bbox, int(sel.sum()), method
