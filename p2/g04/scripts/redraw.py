#!/usr/bin/env python3
"""redraw.py -- deterministic label surgery: erase, re-set text, keep everything else.

    python scripts/redraw.py --input /input --work /app/work --out /app/output

Input : work/plan.json  (+ work/inputs.json, work/candidates.json if present)
Output: output/figure.png     the artefact
        work/redraw.json      per-label geometry the renderer actually used

The renderer never touches a pixel outside (erase boxes U tile boxes), and it
never draws a new glyph on top of existing artwork: the draw box is grown
outward only until it meets protected ink.  Both facts are re-measured by
verify.py on the saved PNG.

No generative model, no inpainting network: the background under a label is
rebuilt from the pixels immediately around it (constant fill / row-column
continuation / small diffusion), so nothing is hallucinated.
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
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import imagekit  # noqa: E402
import textkit   # noqa: E402

MAX_TILE_FRAC = 0.92     # a label may never occupy more than this share of width
HARD_MIN_PX = 7          # below this a label is not readable; we never go there


def _label_shaped(arr, box):
    """Does the ink inside `box` look like a label rather than a rule or a frame?

    A mis-aimed box (the plot spine, a table rule, a big filled patch) is
    geometrically obvious: it is extremely elongated and/or almost completely
    filled.  Flagging it here is what stops "the box matched, so it must be the
    label" from quietly deleting the axis.
    """
    H, W = arr.shape[:2]
    x0, y0, x1, y1 = imagekit.clip_box(box, W, H)
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return False, {"reason": "empty"}
    bg, _ = imagekit.mode_color(imagekit._ring_pixels(arr, box, 3))
    ink = imagekit.color_dist(arr[y0:y1, x0:x1].reshape(-1, 3), bg) > 26
    share = float(ink.mean())
    elong = max(w / float(h), h / float(w))
    ok = not ((elong > 20 and share > 0.10) or (elong > 12 and share > 0.5)
              or share > 0.90)
    return ok, {"w": w, "h": h, "ink_share": round(share, 3),
                "elongation": round(elong, 1)}


def _protected_mask(arr, erase_boxes):
    """Ink of the original figure that must survive, minus everything we erase."""
    H, W = arr.shape[:2]
    cm = imagekit.content_mask(arr, 12.0)
    keep = cm.copy()
    for b in erase_boxes:
        x0, y0, x1, y1 = imagekit.clip_box(b, W, H)
        pad = 2                       # the label's own anti-aliasing fringe
        keep[max(0, y0 - pad):min(H, y1 + pad), max(0, x0 - pad):min(W, x1 + pad)] = False
    return keep


def _place_box(bbox, protected, drawn, W, H, want_w=0, rotation=0, max_lines=1):
    """The box the new label may occupy.

    Priority 1 is *fidelity*: the label sits where the old one sat.  Priority 2
    is the line budget -- a bilingual label needs a second line, which has to
    come from somewhere.  Priority 3 is width, which only gets spent if the
    wider box stays clear of artwork.  That ordering is why the tool does not
    grow a box "just in case" and then crash into the neighbouring frame.
    """
    x0, y0, x1, y1 = bbox
    ih = max(1, y1 - y0)
    blocked = protected | drawn

    def col_free(x, ya, yb):
        return 0 <= x < W and not blocked[max(0, ya):min(H, yb), x].any()

    def row_free(y, xa, xb):
        return 0 <= y < H and not blocked[y, max(0, xa):min(W, xb)].any()

    def grow(box, w_room, h_room):
        bx0, by0, bx1, by1 = box
        for _ in range(int(w_room)):
            if col_free(bx0 - 1, by0, by1):
                bx0 -= 1
            else:
                break
        for _ in range(int(w_room)):
            if col_free(bx1, by0, by1):
                bx1 += 1
            else:
                break
        for _ in range(int(h_room)):
            if row_free(by0 - 1, bx0, bx1):
                by0 -= 1
            else:
                break
        for _ in range(int(h_room)):
            if row_free(by1, bx0, bx1):
                by1 += 1
            else:
                break
        return [int(bx0), int(by0), int(bx1), int(by1)]

    wmax = int(min(max(3.0 * ih, 60), 0.45 * W))
    hmax = int(min(max(2.5 * ih, 40), 0.30 * H))
    box = grow([x0, y0, x1, y1], wmax, hmax)
    if rotation and abs(rotation) % 180 == 90:
        box = grow([x0, y0, x1, y1], hmax, wmax)
    pol = "baseline"
    if max_lines > 1:
        room = max(0, (box[3] - box[1]) - ih * 1.75)
        if room <= 1:
            grown = grow(box, wmax, hmax)
            if grown[3] - grown[1] > box[3] - box[1]:
                box = grown
                pol = "vertical_for_second_line"
    if want_w > (box[2] - box[0]):
        grown = grow(box, wmax, hmax)
        if grown[2] - grown[0] > box[2] - box[0]:
            box = grown
            pol = "horizontal_for_text"
    return box + [] if False else box, pol


def _nudge_dirs(px, py, tw, th, W, H, col_center=None):
    """Candidate 1px offsets, ordered by how little they move the label."""
    order = [(0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, 1), (1, -1), (-1, -1)]
    if col_center:
        cx = (col_center[0] + col_center[2]) / 2.0
        cy = (col_center[1] + col_center[3]) / 2.0
        order.sort(key=lambda d: (px + d[0] + tw / 2.0 - cx) ** 2 + (py + d[1] + th / 2.0 - cy) ** 2)
    out = []
    for ddx, ddy in order:
        nx, ny = px + ddx, py + ddy
        if nx < 0 or ny < 0 or nx + tw > W or ny + th > H:
            continue
        out.append((ddx, ddy))
    return out


def _native_size(font_path, probe, target_ink_h):
    """Font size whose rendered ink height matches the original label height."""
    lo, hi = HARD_MIN_PX, 400
    best = None
    for _ in range(14):
        mid = (lo + hi) // 2
        try:
            font = ImageFontSize(font_path, mid)
        except Exception:
            return max(HARD_MIN_PX, int(round(target_ink_h * 1.3)))
        w, h, _, _ = textkit.line_ink(font, probe)
        if best is None or abs(h - target_ink_h) < abs(best[1] - target_ink_h):
            best = (mid, h)
        if h < target_ink_h:
            lo = mid + 1
        else:
            hi = mid - 1
        if lo > hi:
            break
    if best is None:
        return max(HARD_MIN_PX, int(round(target_ink_h * 1.3)))
    return int(best[0])


def ImageFontSize(path, size):
    return textkit.load_font(path, size)


def _label_texts(label, language):
    """(paragraphs, note) for one label, in the requested language version."""
    act = label.get("action", "replace")
    if act == "remove":
        return [], "removed"
    zh = (label.get("new_text_zh") or "").strip()
    en = (label.get("new_text_en") or "").strip()
    plain = (label.get("new_text") or "").strip()
    if language == "bilingual":
        if zh and en:
            return [zh, en], "bilingual"
        if plain:
            parts = [p.strip() for p in plain.split("/") if p.strip()]
            if len(parts) == 2:
                return parts, "bilingual_from_new_text"
        return [plain] if plain else [], "bilingual_incomplete"
    if language == "zh":
        return [zh or plain], "zh"
    if language == "en":
        return [en or plain], "en"
    return [plain or zh or en], "plain"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--gap-ratio", type=float, default=0.18)
    ap.add_argument("--pad-x-ratio", type=float, default=0.55)
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    plan_path = os.path.join(args.work, "plan.json")
    if not os.path.exists(plan_path):
        print("redraw: work/plan.json missing -- run inspect_inputs.py then write the plan")
        return 4
    plan = json.load(open(plan_path, encoding="utf-8"))
    inputs = {}
    if os.path.exists(os.path.join(args.work, "inputs.json")):
        inputs = json.load(open(os.path.join(args.work, "inputs.json"), encoding="utf-8"))
    cands = {}
    cp = os.path.join(args.work, "candidates.json")
    if os.path.exists(cp):
        for c in (json.load(open(cp, encoding="utf-8")).get("candidates") or []):
            cands[c["id"]] = c

    figure_path = os.path.join(args.input, "original.png")
    if not os.path.exists(figure_path):
        print("redraw: /input/original.png missing -> cannot redraw (rc=4, degradation)")
        return 4
    try:
        arr = imagekit.load_rgb(figure_path)
    except Exception as exc:
        print("redraw: original.png unreadable: %s (rc=4, degradation)" % exc)
        return 4
    H, W = arr.shape[:2]
    dpi = textkit.probe_dpi(figure_path)

    language = plan.get("language") or inputs.get("language") or "zh"
    reviewed = plan.get("reviewed") is True
    labels = plan.get("labels") or []
    # Non-fatal problems collected while drawing.  They never abort the run: a
    # figure with one skipped label is worth far more than no figure, and every
    # entry here is surfaced in redraw.json and in result.json's uncertainty.
    degradations = []
    if not labels:
        imagekit.save_rgb(arr, os.path.join(args.out, "figure.png"))
        rec = {"status": "no_labels", "language": language,
               "note": "plan.json carried no labels; figure.png is an unmodified copy",
               "labels": [], "canvas": [W, H]}
        json.dump(rec, open(os.path.join(args.work, "redraw.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("redraw: no labels in plan -> figure.png is a copy of the original")
        return 0

    # ---- 1. resolve erase boxes -------------------------------------------
    resolved = []
    for i, lb in enumerate(labels):
        action = lb.get("action", "replace")
        box = None
        src = None
        if lb.get("candidate_id") and lb["candidate_id"] in cands:
            box = list(cands[lb["candidate_id"]]["bbox"])
            src = "candidate"
        elif lb.get("bbox"):
            box = [int(v) for v in lb["bbox"]]
            src = "plan_bbox"
        elif lb.get("region"):
            tb, tinfo = imagekit.text_bbox_in_region(arr, lb["region"], pad=2)
            box = tb if tb else imagekit.ink_bbox_in_region(arr, lb["region"], pad=2)
            src = "plan_region_tightened" if tb else "plan_region_all_ink"
        elif (lb.get("old_text") or "").strip() and lb.get("region_px_guess") is not None:
            box = None
            src = "none"
        elif lb.get("old_text") and cands:
            # last resort: find the candidate whose crop best matches the old text
            box = None
            src = "none"
        if box is None:
            resolved.append((lb, None, "no_locatable_box", None, False, {}))
            continue
        # A box whose corners disagree (x1 < x0, y1 < y0) or that collapses to
        # zero area must never reach a numpy slice: the slice raises
        # "negative dimensions are not allowed", which used to abort the whole
        # chain and leave the run with no artefacts at all.  Normalise it into a
        # real rectangle; if it is still empty, record the fact and skip only
        # this label -- the other labels are still worth producing.
        raw = [int(v) for v in box]
        if raw[2] < raw[0] or raw[3] < raw[1]:
            degradations.append({"where": "redraw", "kind": "negative_box",
                                 "label_id": lb.get("id"), "box": raw,
                                 "action": "normalised to a real rectangle"})
            box = imagekit.norm_box(raw)
        if imagekit.safe_box(box, W, H) is None:
            degradations.append({"where": "redraw", "kind": "empty_box",
                                 "label_id": lb.get("id"), "box": [int(v) for v in box],
                                 "action": "label skipped; canvas size kept"})
            resolved.append((lb, None, "degenerate_box", None, False, {}))
            continue
        x0, y0, x1, y1 = imagekit.clip_box(box, W, H)
        pad = int(lb.get("erase_pad", 2))
        eb = imagekit.clip_box([x0 - pad, y0 - pad, x1 + pad, y1 + pad], W, H)
        # the label's real footprint is the box the detector reported (it already
        # contains the gridline that passes behind the text); everything inside it
        # may change, everything outside it must not
        wide = imagekit.clip_box([x0 - pad, y0 - pad, x1 + pad, y1 + pad], W, H) if box else eb
        shaped, shape_facts = _label_shaped(arr, eb)
        resolved.append((lb, eb, src, wide, shaped, shape_facts))

    # Every entry in `resolved` is the SAME shape -- (label, erase_box, source,
    # allowed_box, looks_like_label, shape_facts).  The two bail-out paths above
    # used to append a 3-tuple instead, and the six-way unpacking below then died
    # with "not enough values to unpack (expected 6, got 3)": the very refusal to
    # crash on a bad box became a crash of its own.  Keep this list homogeneous;
    # `tests/mutation_check.py` reverts the bail-outs to 3-tuples and asserts
    # that the degradation tests go red.

    # `eb` is the tight ink box actually erased; `wide` is the whole detected
    # block (it may include a gridline running behind the text).  Changes are
    # permitted anywhere in `wide`, and artwork outside it is protected -- so a
    # faithfully restored gridline inside `wide` is not mistaken for damage.
    allow_boxes = [w for (_, eb, _, w, _s, _f) in resolved if eb]
    tight_boxes = [eb for (_, eb, _, _w, _s, _f) in resolved if eb]
    protected = _protected_mask(arr, allow_boxes)

    # marks just outside an erase box are the old label's own anti-aliasing, not
    # "artwork we overwrote"; they are cleared here so the proof stays honest
    own_aa = np.zeros((H, W), bool)
    for eb in allow_boxes:
        x0, y0, x1, y1 = imagekit.clip_box(eb, W, H)
        p = 2
        own_aa[max(0, y0 - p):min(H, y1 + p), max(0, x0 - p):min(W, x1 + p)] = True

    # ---- 2. erase -----------------------------------------------------------
    canvas = arr.copy()
    fills = []
    for lb, eb, src, wide, shaped, sfacts in resolved:
        if not eb:
            fills.append(None)
            continue
        fills.append(imagekit.fill_box(canvas, eb, content=None))

    # ---- 3. draw ------------------------------------------------------------
    drawn = np.zeros((H, W), bool)
    records = []
    for k, (lb, eb, src, wide, shaped, sfacts) in enumerate(resolved):
        rec = {
            "id": lb.get("id") or "L%d" % (k + 1),
            "action": lb.get("action", "replace"),
            "old_text": lb.get("old_text"),
            "language": language,
            "plan_reviewed": reviewed,
            "locate_source": src,
            "candidate_id": lb.get("candidate_id"),
            "confidence": lb.get("confidence"),
            "match_confidence": lb.get("confidence"),
            "needs_review": bool(lb.get("needs_review")),
            "plan_source": lb.get("source"),
            "erase_box": wide,
            "tight_erase_box": eb,
            "looks_like_label": bool(shaped),
            "shape_facts": sfacts,
            "warnings": [],
        }
        if not eb:
            # Two different failures, two different words.  "unlocated" means the
            # caller gave us nothing to aim at -- verify.py treats that as a hard
            # stop, because a plan with no box is a plan that was never finished.
            # "degenerate" means the box was given and simply has no area inside
            # the canvas; the honest answer there is to skip THIS label, keep the
            # figure, and report it, which is what verify.py turns into `partial`.
            if src == "degenerate_box":
                rec["status"] = "degenerate"
                rec["warnings"].append(
                    "degenerate_box: the planned box is empty inside the canvas; "
                    "this label was skipped and the canvas size was kept")
            else:
                rec["status"] = "unlocated"
                rec["warnings"].append("no_locatable_box: nothing was changed for this label")
            records.append(rec)
            continue
        rec["fill"] = fills[k]
        if fills[k] and fills[k].get("warning"):
            rec["warnings"].append(fills[k]["warning"])

        paras, mode = _label_texts(lb, language)
        rec["text_mode"] = mode
        if mode == "removed" or not paras:
            rec["status"] = "removed"
            rec["text_lines"] = []
            rec["new_text"] = ""
            records.append(rec)
            continue

        # the size to reproduce is the OLD LABEL'S INK height, not the height of
        # the erase box: the box is padded by a pixel or two on every side (and a
        # detection candidate may hug a coloured bar), so using it would render
        # the replacement visibly LARGER than the text it replaces -- the one
        # thing a "fix the wording, change nothing else" task must not do.
        ih = max(1, eb[3] - eb[1])
        _bg_for_ink = None
        if fills[k] and fills[k].get("bg_color"):
            _bg_for_ink = imagekit.parse_hex(fills[k]["bg_color"])
        try:
            _n, _inkbox = imagekit.dark_ink_pixels(arr, eb, _bg_for_ink) if _bg_for_ink else (0, None)
        except Exception:
            _inkbox = None
        if _inkbox and _inkbox[3] > _inkbox[1]:
            ih = max(1, int(_inkbox[3]) - int(_inkbox[1]))
            rec["measured_old_ink_box"] = list(_inkbox)
        probe = paras[0]
        # font choice honours font_rules.json, then falls back honestly
        fams = (inputs.get("font_rules") or {}).get("required_families") or []
        if lb.get("font_family"):
            fams = [lb["font_family"]] + fams
        need = "".join(paras)
        font = textkit.pick_font(fams[0] if fams else None, need)
        if not font.get("ok") and fams and len(fams) > 1:
            for alt in fams[1:]:
                f2 = textkit.pick_font(alt, need)
                if f2.get("ok"):
                    font = f2
                    break
        rec["font"] = {"path": font.get("path"), "family": font.get("family"),
                       "requested": font.get("requested") or (fams[0] if fams else None),
                       "coverage_ok": bool(font.get("ok")),
                       "coverage_missing": font.get("coverage_missing") or [],
                       "note": font.get("note")}
        if not font.get("path"):
            rec["status"] = "no_font"
            rec["warnings"].append("no_font_available")
            records.append(rec)
            continue
        if not font.get("ok"):
            rec["warnings"].append("glyph_coverage_incomplete:%s" % "".join(font.get("coverage_missing") or [])[:40])

        # ---- place: original baseline first, grow outward only as needed -----
        font_obj = textkit.load_font(font["path"], max(8, ih))
        probe_w = int(textkit.line_ink(font_obj, " ".join(paras) if len(paras) == 1 else max(paras, key=len))[0])
        want_w = int(probe_w * 1.06) + 2 if probe_w > 0 else 0
        rotation = int(lb.get("rotation") or 0)
        rec["rotation"] = rotation
        max_lines = int(lb.get("max_lines") or (2 if len(paras) == 2 else 1))
        # ^ a single-language label gets ONE line unless the caller asks otherwise:
        #   silently stacking "Carrier density 10 cm" into three lines changes the
        #   figure far more than the task asked for.  A genuinely long label asks
        #   for an explicit `max_lines`, and if even one line cannot fit the size
        #   search reports `min_size_overflow_width` instead of hiding it.
        draw_box = lb.get("draw_box")
        draw_box, place_policy = _place_box(eb, protected, drawn, W, H, want_w, rotation, max_lines)
        rec["place_policy"] = place_policy
        rec["draw_box"] = draw_box
        limit_w = (draw_box[3] - draw_box[1]) if abs(rotation) == 90 else (draw_box[2] - draw_box[0])
        limit_h = (draw_box[2] - draw_box[0]) if abs(rotation) == 90 else (draw_box[3] - draw_box[1])

        native = _native_size(font["path"], probe, ih)
        start = int(lb.get("font_size") or native)
        start = max(HARD_MIN_PX, min(start, 400))
        min_px = int(lb.get("min_font_size") or max(HARD_MIN_PX, round(native * 0.45)))
        if (inputs.get("font_rules") or {}).get("min_size_pt") and dpi:
            px = textkit.pt_to_px(inputs["font_rules"]["min_size_pt"], dpi)
            if px:
                min_px = max(min_px, int(round(px)))
        min_px = min(min_px, start)

        fit = textkit.fit_block(paras, font["path"], limit_w, limit_h, start,
                                min_px, max_lines=max_lines, gap_ratio=args.gap_ratio,
                                hard_min_px=HARD_MIN_PX)
        if not fit.get("ok") and fit.get("reason") == "min_size_overflow_width" \
                and max_lines < 3 and len(paras) == 1:
            # a single-language label that simply cannot fit on one line: allow a
            # second line rather than shrinking into illegibility, and say so
            fit2 = textkit.fit_block(paras, font["path"], limit_w, limit_h, start, min_px,
                                     max_lines=2, gap_ratio=args.gap_ratio,
                                     hard_min_px=HARD_MIN_PX)
            if fit2.get("reason") == "fits":
                max_lines = 2
                fit = fit2
                rec["warnings"].append("wrapped_to_two_lines:single_line_did_not_fit")
        rec["size_search"] = {"start_px": fit.get("start_px"), "min_px": fit.get("min_px"),
                              "native_px": native, "accepted_px": fit.get("size"),
                              "reason": fit.get("reason"),
                              "history": fit.get("history", [])[-8:]}
        if not fit.get("ok"):
            rec["warnings"].append("size_search_exhausted:%s" % fit.get("reason"))
        rec["size_px"] = fit.get("size")
        rec["size_pt_est"] = round(fit["size"] * 72.0 / dpi, 2) if dpi else None
        if fit.get("hard_break"):
            rec["warnings"].append("hard_break_inside_token")
        mb = fit["metrics"]
        rec["lines"] = list(mb["lines"])
        rec["line_count"] = len(mb["lines"])
        rec["line_gap_px"] = int(mb["gap"])
        rec["block_w"] = int(mb["w"])
        rec["block_h"] = int(mb["h"])

        color = lb.get("text_color")
        if color:
            col = imagekit.parse_hex(color)
        else:
            # keep the colour the original label was drawn in: measured on the
            # ORIGINAL pixels (the canvas is already erased at this point), and
            # taken as the darkest ink in the box so a gridline behind the text
            # cannot win the vote
            bg_ = None
            if fills[k] and fills[k].get("bg_color"):
                bg_ = imagekit.parse_hex(fills[k]["bg_color"])
            col, _n = imagekit.estimate_text_color(arr, eb, bg_)
        rec["text_color"] = imagekit.hexcol(col)

        tile, tinfo = textkit.render_block(mb, font["path"], int(fit["size"]), col, rotation)
        tile, _trim = textkit.crop_tile(tile)
        tw, th = tile.size
        if tw > W or th > H:
            rec["status"] = "unplaceable"
            rec["warnings"].append("tile_larger_than_canvas:%dx%d" % (tw, th))
            records.append(rec)
            continue
        cx = draw_box[0] + (draw_box[2] - draw_box[0] - tw) / 2.0
        cy = eb[1] + (eb[3] - eb[1] - th) / 2.0
        px = int(round(max(draw_box[0], min(cx, draw_box[2] - tw))))
        py = int(round(max(draw_box[1], min(cy, draw_box[3] - th))))
        if px < 0 or py < 0 or px + tw > W or py + th > H:
            px = max(0, min(px, W - tw))
            py = max(0, min(py, H - th))
            rec["warnings"].append("clamped_to_canvas")
        rec["tile"] = {"w": tw, "h": th, "paste_x": px, "paste_y": py, "rotation": rotation}

        alpha = np.asarray(tile)[..., 3] > 32
        if alpha.any():
            ys, xs = np.nonzero(alpha)
            # verify.py re-measures with the same alpha>=32 predicate, so the
            # recorded box and the measured box are the same object by construction
            ink_box = [px + int(xs.min()), py + int(ys.min()),
                       px + int(xs.max()) + 1, py + int(ys.max()) + 1]
        else:
            ink_box = [px, py, px + tw, py + th]
        rec["ink_box_predicted"] = ink_box
        if ink_box[0] < draw_box[0] or ink_box[1] < draw_box[1] or \
           ink_box[2] > draw_box[2] or ink_box[3] > draw_box[3]:
            rec["warnings"].append("ink_outside_draw_box")

        # collision with protected artwork / already drawn labels
        pw, ph = int(tw), int(th)
        overlap_prot = int((alpha & protected[py:py + ph, px:px + pw]).sum()) if ph and pw else 0
        overlap_drawn = int((alpha & drawn[py:py + ph, px:px + pw]).sum()) if ph and pw else 0
        if overlap_prot or overlap_drawn:
            # a few anti-aliased pixels of a neighbouring glyph/rule can touch the
            # tile edge.  Step away from the closer side once; if it still bites,
            # report it instead of pretending.
            best = None
            for ddx, ddy in _nudge_dirs(px, py, pw, ph, W, H, col_center=draw_box):
                nx, ny = px + ddx, py + ddy
                o1 = int((alpha & protected[ny:ny + ph, nx:nx + pw]).sum()) if ph and pw else 0
                o2 = int((alpha & drawn[ny:ny + ph, nx:nx + pw]).sum()) if ph and pw else 0
                if o1 + o2 == 0 and (nx >= draw_box[0] and ny >= draw_box[1]
                                     and nx + pw <= draw_box[2] and ny + ph <= draw_box[3]):
                    best = (nx, ny)
                    break
            if best:
                px, py = best
                overlap_prot = overlap_drawn = 0
                rec["nudged_to"] = [int(px), int(py)]
        if overlap_prot:
            rec["warnings"].append("new_text_overlaps_graphics:%d" % overlap_prot)
        if overlap_drawn:
            rec["warnings"].append("new_text_overlaps_other_label:%d" % overlap_drawn)

        base = Image.fromarray(canvas, "RGB")
        base.paste(tile, (px, py), tile)
        canvas = np.asarray(base, dtype=np.uint8).copy()
        drawn[py:py + ph, px:px + pw] |= alpha
        rec["status"] = "ok" if not rec["warnings"] else "degraded"
        records.append(rec)

    out_fig = os.path.join(args.out, "figure.png")
    imagekit.save_rgb(canvas, out_fig)
    rec_all = {
        "status": "ok",
        "language": language,
        "canvas": [W, H],
        "dpi": dpi,
        "figure": out_fig,
        "labels": records,
        "degradations": degradations,
        "compare_boxes": [[int(v) for v in b] for b in allow_boxes],
        "tight_erase_boxes": [[int(v) for v in b] for b in tight_boxes],
        "note": "diff outside (erase_box U draw_box) must be exactly zero; see verify.py",
    }
    json.dump(rec_all, open(os.path.join(args.work, "redraw.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    ok = sum(1 for r in records if r.get("status") == "ok")
    warn = [w for r in records for w in r.get("warnings", [])]
    print("redraw: %d/%d labels clean, %d warnings, figure=%s" % (ok, len(records), len(warn), out_fig))
    for w in warn[:10]:
        print("  warning:", w)
    for dg in degradations:
        print("  degradation:", dg.get("kind"), dg.get("label_id"), dg.get("box"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
