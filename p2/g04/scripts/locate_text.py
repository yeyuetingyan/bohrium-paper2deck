#!/usr/bin/env python3
"""locate_text.py -- find every text-ish block in the figure, with pixel bboxes.

    python scripts/locate_text.py --input /input --work /app/work

Why this exists: a model cannot reliably name pixel coordinates by looking at a
picture, and a generative inpainting model cannot promise "nothing else moved".
So the *pixels* propose the boxes and the agent only has to say which box is
which label.

Writes:
    work/candidates.json          every block: bbox, line count, colours, size
    work/candidates.md            the same as a readable table
    work/candidates_annotated.png boxes + ids drawn on a copy of the figure
    work/crops/cand_XXX.png       per-block crops (for a vision-capable reader)
"""

from __future__ import annotations

import argparse
import json
import os
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True


import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import imagekit  # noqa: E402


def annotate(arr, cands, path, scale=1.0):
    img = Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGB")
    if scale != 1.0:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))),
                         Image.LANCZOS)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(_annotation_font(), 16)
    except Exception:
        font = ImageFont.load_default()
    for c in cands:
        x0, y0, x1, y1 = [int(v * scale) for v in c["bbox"]]
        d.rectangle([x0, y0, x1 - 1, y1 - 1], outline=(230, 30, 30), width=2)
        tag = str(c["id"])
        tw = d.textlength(tag, font=font)
        ty = max(0, y0 - 18)
        d.rectangle([x0, ty, x0 + tw + 6, ty + 17], fill=(230, 30, 30))
        d.text((x0 + 3, ty + 1), tag, font=font, fill=(255, 255, 255))
    img.save(path)


def _annotation_font():
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/dejavu/DejaVuSans.ttf",
              "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(p):
            return p
    import textkit
    fonts = textkit.discover_fonts()
    return fonts[0]["path"] if fonts else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--image", default=None, help="override the figure path")
    ap.add_argument("--max-height-frac", type=float, default=0.18)
    ap.add_argument("--min-height", type=int, default=4)
    ap.add_argument("--crops", action="store_true", default=True)
    ap.add_argument("--no-crops", dest="crops", action="store_false")
    ap.add_argument("--max-candidates", type=int, default=400)
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    path = args.image or os.path.join(args.input, "original.png")
    if not os.path.exists(path):
        out = {"error": "original_missing", "path": path, "candidates": []}
        with open(os.path.join(args.work, "candidates.json"), "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        print("locate: original image missing at %s" % path)
        return 3

    try:
        arr = imagekit.load_rgb(path)
    except Exception as exc:
        out = {"error": "original_unreadable: %s" % exc, "path": path, "candidates": []}
        with open(os.path.join(args.work, "candidates.json"), "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        print("locate: cannot read image: %s" % exc)
        return 3

    try:
        cands, info = imagekit.group_text(arr, min_h=args.min_height,
                                          max_h_frac=args.max_height_frac)
    except Exception as exc:            # pragma: no cover - defensive
        # Detection is the one step that touches every pixel rectangle in the
        # figure, so it is also the one step where a geometry bug can raise.
        # A run that produces "no candidates, and here is exactly why" is worth
        # far more than a run that leaves nothing behind at all: the later steps
        # can still emit a copy of the original figure and an honest report.
        cands, info = [], {"canvas": [arr.shape[1], arr.shape[0]], "edge_threshold": None,
                           "blocks": 0, "error": "%s: %s" % (type(exc).__name__, exc)}
        print("locate: detection failed (%s); continuing with no candidates" % type(exc).__name__)
    note = None
    if len(cands) > args.max_candidates:
        note = "truncated from %d to %d candidates (raise --max-candidates)" % (
            len(cands), args.max_candidates)
        cands = cands[:args.max_candidates]

    os.makedirs(os.path.join(args.work, "crops"), exist_ok=True)
    for c in cands:
        if not args.crops:
            continue
        x0, y0, x1, y1 = c["bbox"]
        pad = 6
        crop = Image.fromarray(arr, "RGB").crop(
            (max(0, x0 - pad), max(0, y0 - pad), min(arr.shape[1], x1 + pad), min(arr.shape[0], y1 + pad)))
        crop.save(os.path.join(args.work, "crops", "cand_%03d.png" % c["id"]))

    annotate(arr, cands, os.path.join(args.work, "candidates_annotated.png"))
    out = {"canvas": info["canvas"], "info": info, "candidates": cands}
    if note:
        out["note"] = note
    with open(os.path.join(args.work, "candidates.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    lines = ["# detected text blocks (%d)" % len(cands), "",
             "canvas %dx%d, edge threshold %.0f, blocks %s" % (
                 info["canvas"][0], info["canvas"][1], info["edge_threshold"], info["blocks"]),
             ""]
    lines.append("| id | bbox (x0,y0,x1,y1) | w x h | lines | stroke_h | text | bg | purity | rot |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for c in cands[:200]:
        lines.append("| %d | %s | %dx%d | %d | %.1f | %s | %s | %.2f | %d |" % (
            c["id"], ",".join(str(v) for v in c["bbox"]), c["w"], c["h"], c["n_lines"],
            c["stroke_h"], c["text_color"], c["bg_color"], c["bg_purity"], c["rotation_hint"]))
    if note:
        lines.append("")
        lines.append("> %s" % note)
    lines.append("")
    lines.append("Open `work/candidates_annotated.png` and match ids to the label the task names;")
    lines.append("then write those ids into `work/plan.json` (see references/plan-schema.md).")
    with open(os.path.join(args.work, "candidates.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print("locate: %d blocks on %dx%d (edge thr %.0f)" % (
        len(cands), info["canvas"][0], info["canvas"][1], info["edge_threshold"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
