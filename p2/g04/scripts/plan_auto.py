#!/usr/bin/env python3
"""plan_auto.py -- best-effort plan.json from the mined task text + detected boxes.

    python scripts/plan_auto.py --input /input --work /app/work

This is a SAFETY NET, not a substitute for reading the task.  It matches each
(old -> new) pair mined from task.md against the detected text blocks by glyph
template IoU, then writes `work/plan.json` with a confidence per label.

Anything it cannot match stays in `unresolved` with the reason -- it never
invents a box, and it never invents a translation.  A bilingual case is only
filled when BOTH language sides already exist in the given material (task text
pair or the terms table); otherwise the label is left for the agent to build.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import re
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True


import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import imagekit  # noqa: E402
import textkit   # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")
H = 32


def _render_mask(text, font_path, color=None):
    """Render `text` and return a tight boolean ink mask normalised to height H."""
    size = 100
    for _ in range(6):
        try:
            font = textkit.load_font(font_path, size)
        except Exception:
            return None
        w = int(font.getlength(text)) + 8
        h = int(size * 2.2) + 8
        img = Image.new("L", (max(8, w), max(8, h)), 255)
        ImageDraw.Draw(img).text((4, size * 0.4), text, font=font, fill=0)
        arr = np.asarray(img)
        m = arr < 200
        if not m.any():
            return None
        ys, xs = np.nonzero(m)
        m = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        scale = H / float(m.shape[0])
        new_w = max(1, int(round(m.shape[1] * scale)))
        im = Image.fromarray((m * 255).astype(np.uint8)).resize((new_w, H), Image.BILINEAR)
        return np.asarray(im) > 96
    return None


def _crop_mask(arr, bbox, bg, tol=40):
    x0, y0, x1, y1 = bbox
    if x1 <= x0 or y1 <= y0:
        return None, 0.0
    sub = arr[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    m = (np.abs(sub - np.asarray(bg, np.float32)).max(axis=1) > tol)
    m = m.reshape(y1 - y0, x1 - x0)
    if not m.any():
        return None, 0.0
    ys, xs = np.nonzero(m)
    tight = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h = tight.shape[0]
    if h < 2:
        return None, 0.0
    scale = H / float(h)
    new_w = max(1, int(round(tight.shape[1] * scale)))
    im = Image.fromarray((tight * 255).astype(np.uint8)).resize((new_w, H), Image.BILINEAR)
    return np.asarray(im) > 96, float(tight.shape[1]) / float(h)


def _row_center(bbox):
    return (float(bbox[1]) + float(bbox[3])) / 2.0


def _column_center(bbox):
    return (float(bbox[0]) + float(bbox[2])) / 2.0


def _boxblur(m, r):
    """Separable box blur on a boolean mask (numpy only)."""
    a = m.astype(np.float32)
    if r <= 0 or a.size == 0:
        return a
    k = 2 * r + 1
    c = np.cumsum(np.pad(a, ((r + 1, r), (0, 0))), axis=0)
    a = (c[k:, :] - c[:-k, :]) / k
    c = np.cumsum(np.pad(a, ((0, 0), (r + 1, r))), axis=1)
    return (c[:, k:] - c[:, :-k]) / k


def _score(a, b, r=3, max_shift=7):
    """Soft shape IoU after height normalisation, with a width-ratio penalty.

    Glyph boxes depend on the *source* font (a CJK face pads every glyph), so a
    hard pixel IoU is useless.  Blurring both masks into coverage fields and
    taking min/max overlap tolerates stroke drift while still refusing a shape
    that is merely "in the neighbourhood".
    """
    if a is None or b is None:
        return 0.0
    A = _boxblur(a, r)
    B = _boxblur(b, r)
    wa, wb = a.shape[1], b.shape[1]
    Wd = max(wa, wb) + 2 * max_shift
    PA = np.zeros((H, Wd), np.float32)
    PA[:, max_shift:max_shift + wa] = A
    best = 0.0
    for dx in range(-max_shift, max_shift + 1):
        off = max_shift + dx
        if off < 0 or off + wb > Wd:
            continue
        PB = np.zeros((H, Wd), np.float32)
        PB[:, off:off + wb] = B
        denom = float(np.maximum(PA, PB).sum())
        if denom <= 0:
            continue
        best = max(best, float(np.minimum(PA, PB).sum()) / denom)
    wr = wa / float(max(1, wb))
    return best * math.exp(-1.2 * abs(math.log(max(1e-3, wr))))


# --- coarse placement hints -------------------------------------------------
# The task text usually says where the label is ("顶部注释条", "top-left").
# That is a soft constraint: it re-ranks, it never invents a box.
_HINT_REGIONS = [
    (("左上", "top-left", "top left", "upper left", "upper-left"), (0.0, 0.0, 0.5, 0.35)),
    (("右上", "top-right", "top right", "upper right", "upper-right"), (0.5, 0.0, 1.0, 0.35)),
    (("左下", "bottom-left", "lower left"), (0.0, 0.6, 0.5, 1.0)),
    (("右下", "bottom-right", "lower right"), (0.5, 0.6, 1.0, 1.0)),
    (("顶部", "上方", "top"), (0.0, 0.0, 1.0, 0.35)),
    (("底部", "下方", "bottom"), (0.0, 0.65, 1.0, 1.0)),
    (("中部", "中间", "中央", "居中", "middle", "center", "centre"), (0.15, 0.2, 0.85, 0.8)),
    (("左侧", "左边", "left"), (0.0, 0.0, 0.5, 1.0)),
    (("右侧", "右边", "right"), (0.5, 0.0, 1.0, 1.0)),
]


def _hint_region(hint, W, H):
    if not hint or W <= 0 or H <= 0:
        return None
    low = str(hint).lower()
    for words, (a, b, c, d) in _HINT_REGIONS:
        if any(w in low for w in words):
            return [a * W, b * H, c * W, d * H]
    return None


def _in_region(bbox, region):
    if region is None:
        return True
    try:
        cx = (float(bbox[0]) + float(bbox[2])) / 2.0
        cy = (float(bbox[1]) + float(bbox[3])) / 2.0
        return float(region[0]) <= cx <= float(region[2]) and float(region[1]) <= cy <= float(region[3])
    except (TypeError, ValueError, IndexError):
        return True          # an unusable region must never hide every candidate


def _match_fonts_for(text, inputs, limit=4):
    """A few plausible faces to render the OLD text with while matching.

    The original figure may have used any face, so scoring against several
    renderings and keeping the best hit is far more robust than betting on one.
    """
    fams = []
    fr = (inputs.get("font_rules") or {}).get("required_families") or []
    fams.extend(fr)
    fams.extend(["DejaVu Sans", "Liberation Sans", "Arial", "Noto Sans CJK SC",
                 "Noto Sans SC", "Microsoft YaHei", "SimHei"])
    got, seen = [], set()
    for fam in fams:
        f = textkit.pick_font(fam, text)
        p = f.get("path")
        if p and os.path.abspath(p) not in seen and f.get("ok"):
            seen.add(os.path.abspath(p))
            got.append(f)
        if len(got) >= limit:
            break
    if not got:
        got = [textkit.pick_font(None, text)]
    return got


def _pick_font_for(text, inputs):
    fams = (inputs.get("font_rules") or {}).get("required_families") or []
    for fam in fams:
        got = textkit.pick_font(fam, text)
        if got.get("ok"):
            return got
    return textkit.pick_font(None, text)


def _split_bilingual(new, old=""):
    """Split a given bilingual string into (zh, en) WITHOUT translating."""
    s = str(new).strip()
    parts = re.split(r"\s*[/|｜]\s*|\s*[;；]\s*|\s+—\s+|\n", s)
    parts = [p for p in parts if p.strip()]
    zh = [p for p in parts if CJK.search(p)]
    en = [p for p in parts if not CJK.search(p) and re.search(r"[A-Za-z]", p)]
    if zh and en and len(parts) <= 3:
        return zh[0].strip(), en[0].strip()
    # "中文 (English)" form
    m = re.match(r"^(.+?)\s*[（(]([^()（）]+)[)）]\s*$", s)
    if m:
        a, b = m.group(1).strip(), m.group(2).strip()
        if CJK.search(a) and re.search(r"[A-Za-z]", b):
            return a, b
        if CJK.search(b) and re.search(r"[A-Za-z]", a):
            return b, a
    return (s, "") if CJK.search(s) else ("", s)


def _term_lookup(terms, text):
    """Find the given counterpart of `text` in the provided term table."""
    low = str(text).strip().lower()
    for t in terms or []:
        en = str(t.get("en", "")).strip()
        zh = str(t.get("zh", "")).strip()
        if not en or not zh:
            continue
        if low == en.lower() or low == zh:
            return zh, en
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--accept", type=float, default=0.10, help="min shape overlap to accept")
    ap.add_argument("--strong", type=float, default=0.45, help="overlap that stands on its own")
    ap.add_argument("--review", type=float, default=0.50, help="below this the label is flagged needs_review")
    ap.add_argument("--margin", type=float, default=1.25, help="required lead over the runner-up")
    ap.add_argument("--top", type=int, default=3)
    args = ap.parse_args()

    wp = os.path.join(args.work, "inputs.json")
    cp = os.path.join(args.work, "candidates.json")
    for p in (wp, cp):
        if not os.path.exists(p):
            print("plan_auto: missing %s -- run inspect_inputs.py and locate_text.py first" % p)
            return 4
    inputs = json.load(open(wp, encoding="utf-8"))
    cands_doc = json.load(open(cp, encoding="utf-8"))
    hints = {}
    hp = os.path.join(args.work, "task_hints.json")
    if os.path.exists(hp):
        hints = json.load(open(hp, encoding="utf-8"))
    cands = cands_doc.get("candidates") or []
    entries = hints.get("entries") or []
    terms = hints.get("term_pairs") or []
    language = inputs.get("language") or "zh"

    img_path = (inputs.get("files") or {}).get("original.png") or {}
    arr = None
    if img_path.get("size"):
        try:
            arr = imagekit.load_rgb(img_path["path"])
        except Exception:
            arr = None

    plan = {
        "case_id": inputs.get("case_id"),
        "language": language,
        "figure": "figure.png",
        "generated_by": "plan_auto",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "reviewed": False,
        "review_note": "set \"reviewed\": true only after looking at "
                       "work/candidates_annotated.png and accepting every box",
        "labels": [],
        "unresolved": [],
    }

    if arr is None or not cands:
        plan["unresolved"] = [{"old": e["old"], "new": e["new"],
                               "reason": "no_candidates_or_unreadable_image"} for e in entries]
        plan["note"] = "plan_auto could not match anything; build plan.json by hand"
        with open(os.path.join(args.work, "plan.json"), "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False, indent=1)
        print("plan_auto: no image/candidates -> wrote empty plan (%d unresolved)" % len(plan["unresolved"]))
        return 0

    # pre-render each entry's mask once, in several candidate faces
    prepared = []
    for e in entries:
        fonts = _match_fonts_for(e["old"], inputs)
        masks = []
        for f in fonts:
            if not f.get("path"):
                continue
            m = _render_mask(e["old"], f["path"])
            if m is not None:
                masks.append(m)
        prepared.append({"entry": e, "masks": masks, "fonts": fonts,
                         "font": fonts[0] if fonts else {}})

    used = set()
    for idx, prep in enumerate(prepared):
        e = prep["entry"]
        if not prep["masks"]:
            plan["unresolved"].append({"old": e["old"], "new": e["new"],
                                       "reason": "glyph_render_failed"})
            continue
        region = None
        hb = e.get("location_hint_boxes") or []     # explicit pixel hint wins
        if hb and isinstance(hb[0], (list, tuple)) and len(hb[0]) == 4:
            region = [float(v) for v in hb[0]]
        if not region:
            region = _hint_region(e.get("location_hint"), arr.shape[1], arr.shape[0])
        scored = []
        for c in cands:
            if c["id"] in used:
                continue
            if not _in_region(c["bbox"], region):
                continue
            cm, _ = _crop_mask(arr, c["bbox"], imagekit.parse_hex(c["bg_color"]))
            s = max(_score(m, cm) for m in prep["masks"])
            scored.append((s, c))
        if region is not None and not scored:
            for c in cands:                       # hint was wrong / too narrow
                if c["id"] in used:
                    continue
                cm, _ = _crop_mask(arr, c["bbox"], imagekit.parse_hex(c["bg_color"]))
                scored.append((max(_score(m, cm) for m in prep["masks"]), c))
            region = None
        scored.sort(key=lambda x: -x[0])
        top = scored[:args.top]
        margin = (top[0][0] / top[1][0]) if len(top) > 1 and top[1][0] > 0 else 99.0
        weak = top[0][0] < args.strong and margin < args.margin if top else True
        if not top or top[0][0] < args.accept or weak:
            plan["unresolved"].append({
                "old": e["old"], "new": e["new"],
                "reason": "no_candidate_above_threshold" if (not top or top[0][0] < args.accept)
                          else "ambiguous_match",
                "best": [{"candidate_id": c["id"], "score": round(s, 3),
                          "bbox": c["bbox"]} for s, c in top],
                "hint": "open work/candidates_annotated.png and name the box yourself",
            })
            continue
        s, c = top[0]
        ambiguous = len(top) > 1 and top[1][0] > 0.85 * s
        used.add(c["id"])
        action = e.get("action") or "replace"
        label = {
            "id": "L%d" % (len(plan["labels"]) + 1),
            "action": action,
            "old_text": e["old"],
            "candidate_id": c["id"],
            "bbox": list(c["bbox"]),
            "language": language,
            "source": "plan_auto",
            "confidence": round(float(s), 3),
            "placed_by": "location_hint" if region is not None else "shape_only",
            "hint_region_used": region is not None,
            "fonts_tried": [os.path.basename(f.get("path") or "") for f in prep["fonts"]],
            "runners_up": [{"candidate_id": cc["id"], "score": round(ss, 3)} for ss, cc in top[1:]],
            "needs_review": bool(ambiguous or s < args.review),
        }
        new = e["new"]
        if action == "remove":
            label["new_text"] = ""
            label["note"] = "removal request: the label is erased and nothing is drawn"
            plan["labels"].append(label)
            continue
        if language == "bilingual":
            zh, en = _split_bilingual(new, e["old"])
            if not (zh and en):
                pair = _term_lookup(terms, new)
                if pair:
                    zh, en = pair
            label["new_text_zh"] = zh or None
            label["new_text_en"] = en or None
            if not (zh and en):
                label["needs_review"] = True
                label["note"] = "bilingual sides incomplete: no given counterpart found"
            label["new_text"] = "%s / %s" % (zh or "", en or "")
        else:
            label["new_text"] = new
            if language == "zh" and not CJK.search(new):
                label["needs_review"] = True
                label["note"] = "language=zh but the given text has no CJK characters"
            if language == "en" and CJK.search(new):
                label["needs_review"] = True
                label["note"] = "language=en but the given text contains CJK characters"
        plan["labels"].append(label)

    with open(os.path.join(args.work, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=1)

    print("plan_auto: %d labels matched, %d unresolved (language=%s)" % (
        len(plan["labels"]), len(plan["unresolved"]), language))
    review = [l["id"] for l in plan["labels"] if l.get("needs_review")]
    if review:
        print("  REVIEW BEFORE SHIPPING: %s (low confidence or ambiguous match; "
              "check work/candidates_annotated.png)" % ", ".join(review))
    for u in plan["unresolved"][:8]:
        print("  unresolved: %r -> %r (%s)" % (u["old"], u["new"], u["reason"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
