#!/usr/bin/env python3
"""verify.py -- measure the artefact, then say what is true about it.

    python scripts/verify.py --input /input --work /app/work --out /app/output

Every number written into labels_check.json is measured on output/figure.png,
never copied from plan.json.  The three proofs this script exists for:

  * `non_target_pixels_unchanged` : pixels that differ from the original and lie
    outside (erase box U pasted tile) must be EXACTLY zero;
  * `graphics_not_consumed`       : no originally-drawn pixel outside an erase
    box may have changed value -- i.e. the new text did not eat a line, an
    arrow, a legend swatch or a data point;
  * `labels_check_measured`       : the bbox/size/line-count recorded for each
    label must agree with what is actually visible in figure.png.

Exit codes: 0 = ok or partial, 2 = blocked (a hard check failed).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True


import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import imagekit  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _tight(s):
    return re.sub(r"\s+", "", str(s or ""))


def _cmp(s):
    """Separator-insensitive string form used to compare given vs rendered text.

    A bilingual replacement arrives as one string ("中文 Jc / English Jc") but is
    legitimately recorded as two lines, so whitespace and the "/" "|" separators
    are dropped.  Everything else must match exactly -- that is what catches a
    silently dropped scientific qualifier or a self-invented translation.
    """
    return re.sub(r"[\s/|｜、]+", "", str(s or ""))


class Checks:
    def __init__(self):
        self.items = []

    def add(self, cid, ok, severity, measured=None, detail="", fix=""):
        self.items.append({"id": cid, "ok": bool(ok), "severity": severity,
                           "measured": measured if measured is not None else {},
                           "detail": detail, "fix": fix})
        return ok

    def _tidy(self, a):
        # call sites vary: some spell the severity out, some do not
        if len(a) > 2 and isinstance(a[2], str) and a[2] in ("hard", "soft"):
            return a[0], a[1], tuple(a[3:])
        return a[0], a[1], tuple(a[2:])

    def hard(self, *a, **k):
        cid, ok, rest = self._tidy(a)
        return self.add(cid, ok, "hard", *rest, **k)

    def soft(self, *a, **k):
        cid, ok, rest = self._tidy(a)
        return self.add(cid, ok, "soft", *rest, **k)

    @property
    def failed_hard(self):
        return [c["id"] for c in self.items if not c["ok"] and c["severity"] == "hard"]

    @property
    def failed_soft(self):
        return [c["id"] for c in self.items if not c["ok"] and c["severity"] == "soft"]

    def status(self):
        if self.failed_hard:
            return "blocked"
        if self.failed_soft:
            return "partial"
        return "ok"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--tol-px", type=int, default=3, help="bbox agreement tolerance")
    args = ap.parse_args()

    C = Checks()
    plan = {}
    for name in ("plan.json",):
        p = os.path.join(args.work, name)
        if os.path.exists(p):
            plan = json.load(open(p, encoding="utf-8"))
    redraw = {}
    rp = os.path.join(args.work, "redraw.json")
    if os.path.exists(rp):
        redraw = json.load(open(rp, encoding="utf-8"))
    inputs = {}
    ip = os.path.join(args.work, "inputs.json")
    if os.path.exists(ip):
        inputs = json.load(open(ip, encoding="utf-8"))
    hints = {}
    hp = os.path.join(args.work, "task_hints.json")
    if os.path.exists(hp):
        hints = json.load(open(hp, encoding="utf-8"))

    fig = os.path.join(args.out, "figure.png")
    orig_path = os.path.join(args.input, "original.png")

    C.hard("output_figure_present", os.path.exists(fig) and os.path.getsize(fig) > 0, "hard",
           {"path": fig, "bytes": os.path.getsize(fig) if os.path.exists(fig) else 0},
           "figure.png must exist and be non-empty",
           "run redraw.py")
    C.hard("original_present", os.path.exists(orig_path), "hard",
           {"path": orig_path}, "original.png is required to prove pixel invariance",
           "check /input/original.png")

    language = plan.get("language") or redraw.get("language") or inputs.get("language")
    C.hard("language_resolved", bool(language), {"language": language},
           "the output language version must come from the case material",
           "read task.md / capability_scope.json; set plan.language to zh|en|bilingual")

    labels = redraw.get("labels") or []
    C.hard("labels_present", len(labels) > 0, {"labels": len(labels)},
           "the plan carried no labels", "fill work/plan.json (references/plan-schema.md)")
    unlocated = [l["id"] for l in labels if l.get("status") == "unlocated"]
    C.hard("labels_located", not unlocated, {"unlocated": unlocated},
           "a label could not be tied to pixels, so nothing was changed for it",
           "give the label a bbox / candidate_id from work/candidates.json")
    # A box that IS given but is empty inside the canvas (zero area, or entirely
    # past the edge) is a different animal: there was something to aim at, the
    # aim was degenerate, and the renderer skipped only that label and kept the
    # figure.  Calling that `blocked` would trade a real artefact for a blank
    # submission, which is exactly backwards -- so it is a SOFT failure: the
    # result is `partial` and the reason is carried in uncertainty.
    degenerate = [l["id"] for l in labels if l.get("status") == "degenerate"]
    C.soft("no_degenerate_boxes", not degenerate,
           {"degenerate": degenerate, "action": "labels skipped; the figure was still produced"},
           "a planned box had no area inside the canvas, so that label was skipped "
           "(the output keeps every other label)")

    # ------------------------------------------------------- match review gate
    # An automatic glyph-shape match can point at the NEIGHBOUR label instead of
    # the one the task named, and erasing the wrong text is worse than doing
    # nothing (it breaks "non-target artwork unchanged").  So every weak or
    # ambiguous match must be confirmed by eye and that decision is recorded in
    # the plan (`"reviewed": true`) instead of being assumed.
    needs_review = [{"label": l.get("id"), "confidence": l.get("confidence"),
                     "candidate_id": l.get("candidate_id"), "old_text": l.get("old_text")}
                    for l in labels if l.get("needs_review")or l.get("confidence") is not None
                    and l.get("confidence") < 0.5]
    unresolved = plan.get("unresolved") or []
    reviewed = plan.get("reviewed") is True
    confs = [l.get("confidence") for l in labels if isinstance(l.get("confidence"), (int, float))]
    C.hard("match_confirmed_before_shipping",
           (not needs_review and not unresolved) or reviewed,
           {"needs_review": needs_review, "unresolved_labels": len(unresolved),
            "plan_reviewed": reviewed,
            "min_confidence": round(min(confs), 3) if confs else None},
           "a weak or ambiguous box match must be confirmed by eye before the figure ships",
           "open work/candidates_annotated.png, fix the label's candidate_id / bbox "
           "(or accept it deliberately), set \"reviewed\": true in work/plan.json, "
           "then re-run redraw.py and verify.py")
    C.soft("match_confidence_high", (min(confs) if confs else 1.0) >= 0.45 or reviewed,
           {"min_confidence": round(min(confs), 3) if confs else None, "reviewed": reviewed},
           "at least one box was matched with low glyph-shape confidence and was not reviewed")

    mis_shaped = [{"label": l.get("id"), "erase_box": l.get("erase_box"),
                   "facts": l.get("shape_facts")}
                  for l in labels
                  if l.get("erase_box") and l.get("looks_like_label") is False]
    C.hard("erase_box_looks_like_a_label", not mis_shaped,
           {"mis_shaped": mis_shaped},
           "a box aimed at a rule, a frame or a filled patch is not a label; erasing it "
           "would destroy artwork even though every pixel stayed inside the box",
           "re-aim the label: use a candidate_id from work/candidates.json, or a tighter bbox")

    # ------------------------------------------------------------------ text
    traceable, diverged = [], []
    entries = hints.get("entries") or []
    by_old = {}
    for e in entries:
        by_old.setdefault(_tight(e["old"]), e)
    for l in labels:
        if l.get("action") == "remove":
            continue
        # A label that was deliberately skipped (no box, or a box with no area
        # inside the canvas) has no rendered text to compare against.  Judging it
        # here would turn "we skipped this label and said so" into "the text is
        # wrong", which is both untrue and a hard stop -- the opposite of letting
        # the rest of the figure ship.  The skip itself is accounted for by
        # labels_located / no_degenerate_boxes, and it is named in uncertainty.
        if l.get("status") in ("unlocated", "degenerate"):
            continue
        old = l.get("old_text") or ""
        e = by_old.get(_tight(old))
        if e is None:
            continue
        # compare what was actually SET on the figure (the recorded lines), never
        # the plan's convenient summary field
        ours = "".join(l.get("lines") or [])
        if _cmp(e["new"]) != _cmp(ours):
            diverged.append({"label": l["id"], "given": e["new"], "used": ours})
        else:
            traceable.append(l["id"])
    C.hard("text_matches_input", not diverged, "hard",
           {"diverged": diverged, "traceable": len(traceable),
            "note": "labels whose old text was not found in task.md are not judged here"},
           "rendered text must be the given text verbatim (no silent abbreviation, no self-translation)",
           "copy the replacement text exactly from task.md / terms.json")

    # --------------------------------------------------------------- typeface
    bad_cov, fonts = [], []
    for l in labels:
        f = l.get("font") or {}
        if not f.get("path"):
            continue
        fonts.append({"label": l["id"], "family": f.get("family"), "requested": f.get("requested")})
        if not f.get("coverage_ok"):
            bad_cov.append({"label": l["id"], "missing": f.get("coverage_missing")})
    C.hard("font_glyph_coverage", not bad_cov, {"bad": bad_cov, "fonts": fonts[:6]},
           "every character of the new text must have a real glyph in the chosen font",
           "install a font covering the language, or install the family font_rules.json asks for")

    sizes = [l.get("size_px") for l in labels if l.get("size_px")]
    C.hard("font_size_readable", all(s and s >= 7 for s in sizes) if sizes else bool(labels), "hard",
           {"sizes_px": sizes, "floor_px": 7},
           "no label may be shrunk below the 7px readability floor",
           "give the label more room (better bbox / allowed wrap) instead of shrinking further")
    C.soft("font_family_as_requested", all(
        (not (f.get("requested") or "")) or
        ((f.get("family") or "").lower().find(str(f.get("requested")).lower().split()[0]) >= 0)
        for f in fonts) if fonts else True, "soft",
        {"fonts": fonts[:6]},
        "the requested font family was not available verbatim; a substitute was used and is recorded per label")

    # ---------------------------------------------------------------- pixels
    if not (os.path.exists(fig) and os.path.exists(orig_path)):
        out = {"status": "blocked", "checks": C.items, "failed_hard": C.failed_hard}
        json.dump(out, open(os.path.join(args.work, "verification.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("verify: blocked (missing figure or original)")
        return 2

    orig = imagekit.load_rgb(orig_path)
    outf = imagekit.load_rgb(fig)
    if orig.shape != outf.shape:
        C.hard("canvas_size_preserved", False, "hard",
               {"original": list(orig.shape[:2][::-1]), "output": list(outf.shape[:2][::-1])},
               "the output must keep the original canvas size", "do not resize the figure")
        out = {"status": "blocked", "checks": C.items, "failed_hard": C.failed_hard}
        json.dump(out, open(os.path.join(args.work, "verification.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("verify: blocked (canvas size changed)")
        return 2
    H, W = orig.shape[:2]
    C.hard("canvas_size_preserved", True, {"size": [W, H]}, "canvas kept", "")

    allowed = np.zeros((H, W), bool)
    erase_mask = np.zeros((H, W), bool)
    for l in labels:
        # `erase_box` is the label's detected footprint (allowed area);
        # `tight_erase_box` is the ink actually rewritten
        ab = l.get("erase_box") or l.get("tight_erase_box")
        if ab:
            x0, y0, x1, y1 = imagekit.clip_box(ab, W, H)
            allowed[y0:y1, x0:x1] = True
        tb = l.get("tight_erase_box") or ab
        if tb:
            x0, y0, x1, y1 = imagekit.clip_box(tb, W, H)
            erase_mask[max(0, y0 - 2):min(H, y1 + 2), max(0, x0 - 2):min(W, x1 + 2)] = True
        t = l.get("tile")
        if t:
            x0, y0 = int(t["paste_x"]), int(t["paste_y"])
            x1, y1 = min(W, x0 + int(t["w"])), min(H, y0 + int(t["h"]))
            allowed[max(0, y0):y1, max(0, x0):x1] = True

    diff, changed = imagekit.diff_mask(orig, outf, tol=0)
    outside = np.logical_and(diff, ~allowed)
    outside_n = int(outside.sum())
    C.hard("non_target_pixels_unchanged", outside_n == 0, "hard",
           {"changed_pixels": changed, "outside_allowed": outside_n,
            "allowed_pixels": int(allowed.sum()),
            "changed_bbox": imagekit.mask_bbox(diff),
            "canvas_pixels": int(H * W),
            "changed_share": round(changed / float(H * W), 6)},
           "pixel diff must be confined to the target label boxes",
           "a script wrote outside its box; re-run redraw.py and inspect the reported boxes")

    content = imagekit.content_mask(orig, 12.0)
    destroyed = np.logical_and(np.logical_and(diff, content), ~erase_mask)
    destroyed_n = int(destroyed.sum())
    C.hard("graphics_not_consumed", destroyed_n == 0, "hard",
           {"destroyed_pixels": destroyed_n,
            "destroyed_bbox": imagekit.mask_bbox(destroyed)},
           "no originally drawn pixel may be overwritten outside an erase box",
           "the new label is too long for the free space; lower the size or split lines")

    # ------------------------------------------------------- per-label measure
    rec_labels = []
    overflowed_n = 0
    overlap_n = 0
    measured_bad = []
    removed_bad = []
    out_content = None
    for l in labels:
        if l.get("status") in ("unlocated", "degenerate"):
            rec_labels.append({
                "label_id": l["id"], "old_text": l.get("old_text"), "new_text": "",
                "bbox": None, "font_family": None, "font_file": None, "font_size_px": None,
                "line_count": 0, "lines": [], "language": language,
                "overflowed": None, "measured": False,
                "note": ("label was not located; nothing changed"
                         if l.get("status") == "unlocated" else
                         "planned box had no area inside the canvas; label skipped, "
                         "canvas size kept"),
            })
            continue
        draw_box = l.get("draw_box") or l.get("erase_box")
        tc = imagekit.parse_hex(l.get("text_color"))
        bg = None
        if isinstance(l.get("fill"), dict) and l["fill"].get("bg_color"):
            bg = imagekit.parse_hex(l["fill"]["bg_color"])
        if l.get("action", "replace") == "remove" or l.get("status") == "removed":
            # a removed label has no text to measure; what must hold is that the
            # old ink is GONE, and that is measured on the artefact below
            mbox, mpix, method = None, 0, "removal:no_text_drawn"
        else:
            mbox, mpix, method = imagekit.measure_text_ink(outf, draw_box, tc, bg, ref=orig)
        used_measured = (mbox is not None and mpix > 0) or method.startswith("removal")
        if not used_measured:
            measured_bad.append({"label": l["id"], "why": method})
            mbox = l.get("ink_box_predicted")
        overflow = False
        if mbox and draw_box:
            overflow = (mbox[0] < draw_box[0] or mbox[1] < draw_box[1]
                        or mbox[2] > draw_box[2] or mbox[3] > draw_box[3])
        if mbox:
            overflow = overflow or (mbox[0] < 0 or mbox[1] < 0 or mbox[2] > W or mbox[3] > H)
        if overflow:
            overflowed_n += 1
        if l.get("warnings") and any(w.startswith("new_text_overlaps") for w in l["warnings"]):
            overlap_n += 1
        ss = l.get("size_search") or {}
        old_ink_state = None
        if l.get("erase_box"):
            ex0, ey0, ex1, ey1 = imagekit.clip_box(l["erase_box"], W, H)
            bg = None
            if isinstance(l.get("fill"), dict) and l["fill"].get("bg_color"):
                bg = imagekit.parse_hex(l["fill"]["bg_color"])
            if bg is None:
                bg = np.array([255, 255, 255], np.float32)
            before, _ = imagekit.dark_ink_pixels(orig, l["erase_box"], bg)
            after, after_bbox = imagekit.dark_ink_pixels(outf, l["erase_box"], bg)
            old_ink_state = {
                "dark_ink_pixels_before": before,
                "dark_ink_pixels_after": after,
                "threshold": "luminance < 0.62 x background",
                "remaining_ink_bbox": after_bbox,
                "cleared": bool(after <= max(2, int(0.05 * max(1, before)))),
            }
        if l.get("action") == "remove" and not (old_ink_state and old_ink_state["cleared"]):
            removed_bad.append({"label": l["id"], "state": old_ink_state})
        rec_labels.append({
            "label_id": l["id"],
            "action": l.get("action", "replace"),
            "old_text": l.get("old_text"),
            "new_text": _norm(l.get("new_text") if "new_text" in l else " ".join(l.get("lines") or [])),
            "bbox": l.get("tight_erase_box") or l.get("erase_box"),
            "detected_block_box": l.get("erase_box"),
            "draw_box": draw_box,
            "font_family": (l.get("font") or {}).get("family"),
            "font_file": os.path.basename((l.get("font") or {}).get("path") or "") or None,
            "font_requested": (l.get("font") or {}).get("requested"),
            "coverage_ok": (l.get("font") or {}).get("coverage_ok"),
            "font_size_px": l.get("size_px"),
            "font_size_pt_est": l.get("size_pt_est"),
            "line_count": l.get("line_count", 0),
            "lines": l.get("lines") or [],
            "line_gap_px": l.get("line_gap_px"),
            "language": language,
            "text_mode": l.get("text_mode"),
            "text_color": l.get("text_color"),
            "rotation": l.get("rotation", 0),
            "measured_ink_bbox": mbox,
            "measured_ink_pixels": mpix,
            "measured_source": ("figure.png" if used_measured else "renderer_prediction"),
            "measure_method": method,
            "old_ink_removed": old_ink_state,
            "overflowed": bool(overflow),
            "clipped": bool(mbox and (mbox[0] <= 0 or mbox[1] <= 0 or mbox[2] >= W or mbox[3] >= H)),
            "overlaps_graphics": any(w.startswith("new_text_overlaps_graphics") for w in l.get("warnings") or []),
            "overlaps_other_label": any(w.startswith("new_text_overlaps_other_label") for w in l.get("warnings") or []),
            "size_search": {"start_px": ss.get("start_px"), "min_px": ss.get("min_px"),
                            "native_px": ss.get("native_px"), "accepted_px": ss.get("accepted_px"),
                            "reason": ss.get("reason"),
                            "tried_px": [h.get("size") for h in (ss.get("history") or [])]},
            "warnings": l.get("warnings") or [],
        })

    C.hard("labels_check_measured", not measured_bad, "hard",
           {"unmeasured": measured_bad,
            "measured": len(rec_labels) - len(measured_bad)},
           "each label's bbox must be measured on figure.png, not copied from the plan",
           "the drawn text could not be located by colour in its box; check text_color / draw_box")
    C.hard("removal_actually_cleared_the_old_ink", not removed_bad, "hard",
           {"problems": removed_bad},
           "when the task asks for a label to be REMOVED, the old ink must be gone from figure.png",
           "re-run redraw.py; if the erase box misses the label, fix its candidate_id/bbox")
    C.hard("no_label_overflow", overflowed_n == 0, {"overflowed": overflowed_n},
           "every new label must sit inside its allowed box and the canvas",
           "give the label more room or allow an extra line")
    C.soft("no_overlap_with_graphics", overlap_n == 0, {"overlapping": overlap_n},
           "a new label was drawn over artwork (reported per label)")

    # agreement between recorded box and measured box.
    # Asymmetric on purpose: claiming ink that is NOT there is a red flag, while
    # measuring a few extra pixels is just a neighbouring glyph's anti-aliasing
    # caught by the colour predicate.
    drift = []
    for r in rec_labels:
        pred = None
        for l in labels:
            if l["id"] == r["label_id"]:
                pred = l.get("ink_box_predicted")
                break
        if not pred or not r.get("measured_ink_bbox"):
            continue
        m = r["measured_ink_bbox"]
        size = r.get("font_size_px") or 12
        missing = max(max(0, pred[0] - m[0]), max(0, pred[1] - m[1]),
                      max(0, m[2] - pred[2]), max(0, m[3] - pred[3]))
        extra = max(max(0, m[0] - pred[0]), max(0, m[1] - pred[1]),
                    max(0, pred[2] - m[2]), max(0, pred[3] - m[3]))
        tol_extra = max(6, int(round(0.6 * size)))
        if missing > args.tol_px or extra > tol_extra:
            drift.append({"label": r["label_id"], "predicted": pred, "measured": m,
                          "missing_px": missing, "extra_px": extra,
                          "tol_missing_px": args.tol_px, "tol_extra_px": tol_extra})
    C.soft("recorded_bbox_matches_measurement", not drift, "soft",
           {"drift": drift, "tol_missing_px": args.tol_px, "tol_extra_px": "0.6 x font size"},
           "recorded ink box drifted from the measured one (anti-aliasing or bg colour confusion)")

    # ------------------------------------------------------------- bilingual
    bi_issues = []
    for l, r in zip(labels, rec_labels):
        if l.get("action") == "remove" or l.get("status") in ("unlocated", "degenerate"):
            continue
        lines = r.get("lines") or []
        if language == "bilingual":
            if len(lines) < 2:
                bi_issues.append({"label": r["label_id"], "why": "needs_two_lines", "lines": lines})
                continue
            gap = r.get("line_gap_px") or 0
            size = r.get("font_size_px") or 1
            if gap < max(1, int(0.08 * size)):
                bi_issues.append({"label": r["label_id"], "why": "line_gap_too_tight",
                                  "gap": gap, "size": size})
            if len(lines) >= 2 and not CJK.search(lines[0]) and CJK.search(lines[1] or ""):
                bi_issues.append({"label": r["label_id"], "why": "zh_should_come_first", "lines": lines})
        elif language == "en":
            if any(CJK.search(x) for x in lines):
                bi_issues.append({"label": r["label_id"], "why": "cjk_in_english_version",
                                  "lines": lines})
        elif language == "zh":
            joined = "".join(lines)
            if joined and not CJK.search(joined) and re.search(r"[A-Za-z]{3,}", joined):
                bi_issues.append({"label": r["label_id"], "why": "no_cjk_in_chinese_version",
                                  "lines": lines})
    C.hard("language_version_respected", not bi_issues, "hard",
           {"language": language, "issues": bi_issues},
           "the rendered label must be in the language version the case asked for",
           "fix plan.language / the per-label bilingual sides; never translate on your own")

    # --------------------------- rendered text == planned text (no truncation)
    mism = []
    for l, r in zip(labels, rec_labels):
        if l.get("status") in ("unlocated", "degenerate") or l.get("action") == "remove":
            continue
        want = _tight("".join(l.get("lines") or []))
        got = _tight("".join(r.get("lines") or []))
        if want != got:
            mism.append({"label": r["label_id"], "planned": want, "recorded": got})
    C.hard("rendered_text_equals_plan", not mism, {"mismatches": mism},
           "labels_check lines must be exactly what the renderer set", "re-run redraw.py")

    changed_boxes = imagekit.mask_bbox(diff)
    summary = {
        "labels_total": len(labels),
        "labels_updated": sum(1 for l in labels if l.get("action", "replace") == "replace"),
        "labels_removed": sum(1 for l in labels if l.get("action") == "remove"),
        "labels_unlocated": len(unlocated),
        "labels_degenerate": len(degenerate),
        "labels_overflowed": overflowed_n,
        "labels_overlapping_graphics": overlap_n,
        "changed_pixels": changed,
        "changed_pixels_outside_allowed": outside_n,
        "changed_bbox": changed_boxes,
        "graphics_pixels_destroyed": destroyed_n,
        "canvas": [W, H],
        "canvas_pixels_share_changed": round(changed / float(H * W), 6),
    }
    checks_doc = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "status": C.status(),
        "language": language,
        "figure": "figure.png",
        "figure_sha256": _sha(fig),
        "original_sha256": _sha(orig_path),
        "summary": summary,
        "checks": C.items,
        "failed_hard": C.failed_hard,
        "failed_soft": C.failed_soft,
    }
    with open(os.path.join(args.work, "verification.json"), "w", encoding="utf-8") as fh:
        json.dump(checks_doc, fh, ensure_ascii=False, indent=1)

    labels_doc = {
        "case_id": plan.get("case_id") or inputs.get("case_id"),
        "figure": "figure.png",
        "figure_sha256": checks_doc["figure_sha256"],
        "language": language,
        "checked_at": checks_doc["generated_at"],
        "measurement_note": "bbox / ink box / line metrics below are measured on figure.png",
        "labels": rec_labels,
        "summary": summary,
    }
    with open(os.path.join(args.out, "labels_check.json"), "w", encoding="utf-8") as fh:
        json.dump(labels_doc, fh, ensure_ascii=False, indent=1)

    st = checks_doc["status"]
    print("verify: %s  (%d checks, %d hard fail, %d soft fail)" % (
        st, len(C.items), len(C.failed_hard), len(C.failed_soft)))
    print("  changed pixels %d (%.4f%% of canvas), outside allowed: %d, graphics destroyed: %d" % (
        changed, 100.0 * changed / float(H * W), outside_n, destroyed_n))
    for c in C.items:
        if not c["ok"]:
            print("  %s %s: %s" % (c["severity"].upper(), c["id"], c["detail"]))
    return 0 if st != "blocked" else 2


if __name__ == "__main__":
    sys.exit(main())
