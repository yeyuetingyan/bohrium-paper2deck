#!/usr/bin/env python3
"""selftest.py -- proves the pipeline does what SKILL.md claims, end to end.

    python tests/selftest.py                     # 167 assertions, rc=0 means all pass
    python tests/selftest.py --json /tmp/report.json

Groups
    A  unit: geometry / wrapping / size search / measurement primitives
    B  end-to-end on six synthetic cases (zh typo, bilingual long label,
       English symbols, boxed-in label, removal, big label on a band)
    C  negative injection: each proof is broken on purpose and MUST fail
    D  degradation: unreadable / missing inputs must degrade honestly
    E  contract: result.json mirrors output_contract, including a custom field
    F  package hygiene: text only, size caps, no __pycache__

`tests/mutation_check.py` complements this file: it reverts the code to its old
behaviour and asserts that these checks go red, so none of them is a no-op.

No report is written inside the package: a path under the package is redirected
to the system temp directory, because submitted packages must stay text-only.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True

import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, "scripts")
EXAMPLES = os.path.join(PKG, "examples")
PY = sys.executable

sys.path.insert(0, SCRIPTS)
sys.path.insert(0, EXAMPLES)

import numpy as np                      # noqa: E402
from PIL import Image, ImageDraw        # noqa: E402

import imagekit                         # noqa: E402
import textkit                          # noqa: E402
import make_examples                    # noqa: E402

RESULTS = []
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


def check(name, ok, detail=""):
    RESULTS.append({"check": name, "ok": bool(ok), "detail": str(detail)[:400]})
    return bool(ok)


def run(args, expect_rc=None):
    r = subprocess.run([PY, "-B"] + args, env=ENV, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if expect_rc is not None:
        check("cmd_rc:%s==%d" % (os.path.basename(args[0]), expect_rc),
              r.returncode == expect_rc,
              "rc=%d out=%s err=%s" % (r.returncode, (r.stdout or "")[-200:], (r.stderr or "")[-200:]))
    return r


def script(name):
    return os.path.join(SCRIPTS, name)


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def pipeline(case_dir, work, out, review=True):
    """Run the documented four commands, honouring the review gate if asked."""
    run([script("inspect_inputs.py"), "--input", case_dir, "--work", work], 0)
    run([script("locate_text.py"), "--input", case_dir, "--work", work], 0)
    run([script("plan_auto.py"), "--input", case_dir, "--work", work], 0)
    run([script("redraw.py"), "--input", case_dir, "--work", work, "--out", out], 0)
    rv = run([script("verify.py"), "--input", case_dir, "--work", work, "--out", out])
    v = read_json(os.path.join(work, "verification.json"))
    if review and "match_confirmed_before_shipping" in (v.get("failed_hard") or []):
        plan = read_json(os.path.join(work, "plan.json"))
        plan["reviewed"] = True
        plan["review_districts"] = "reviewed by looking at work/candidates_annotated.png"
        write_json(os.path.join(work, "plan.json"), plan)
        run([script("redraw.py"), "--input", case_dir, "--work", work, "--out", out], 0)
        rv = run([script("verify.py"), "--input", case_dir, "--work", work, "--out", out])
    run([script("assemble.py"), "--input", case_dir, "--work", work, "--out", out])
    return rv, read_json(os.path.join(work, "verification.json"))


# ---------------------------------------------------------------------------
# A. unit level
# ---------------------------------------------------------------------------


def group_a(tmp):
    font = textkit.pick_font("DejaVu Sans", "Abc 123")
    fpath = font["path"]
    f20 = textkit.load_font(fpath, 20)

    w, h, dx, dy = textkit.line_ink(f20, "Hello")
    check("A1_ink_metrics_positive", w > 20 and h > 8, "w=%s h=%s" % (w, h))

    lines, hard = textkit.wrap_paragraph("alpha beta gamma delta epsilon zeta eta theta", f20, 70, 5)
    check("A2_wraps_at_spaces", len(lines) >= 3 and not hard, lines)

    lines, hard = textkit.wrap_paragraph("supercalifragilisticexpialidocious", f20, 40, 5)
    check("A3_hard_break_when_unit_too_wide", hard and len(lines) >= 2, lines)

    zh, _ = textkit.wrap_paragraph("临界电流密度与磁通密度的关系", textkit.load_font(
        textkit.pick_font("Noto Sans CJK SC", "中")["path"], 20), 60, 6)
    check("A4_cjk_wraps_by_character", len(zh) >= 2, zh)

    fit = textkit.fit_block(["a fairly long label that must shrink"], fpath, 70, 24, 30, 6)
    check("A5_size_search_moves_downward", fit["history"][0]["size"] == 30 and fit["size"] < 30,
          fit.get("history")[-3:])
    check("A6_size_search_records_history", len(fit["history"]) >= 2,
          [h.get("size") for h in fit["history"]])

    fit2 = textkit.fit_block(["tiny"], fpath, 8, 6, 20, 6)
    check("A7_impossible_box_exhausts_honestly",
          (not fit2["ok"]) and fit2["reason"].startswith("min_size_overflow"),
          fit2.get("reason"))

    img = Image.new("RGB", (240, 60), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((6, 8), "T > 300 K", font=textkit.load_font(fpath, 18), fill=(200, 30, 30))
    arr = np.asarray(img).copy()
    box, n, method = imagekit.measure_text_ink(arr, [0, 0, 240, 60], (200, 30, 30),
                                               (255, 255, 255))
    check("A8_measure_finds_drawn_ink", box is not None and n > 30 and box[0] > 2,
          (box, n, method))

    dark, _ = imagekit.dark_ink_pixels(arr, [0, 0, 240, 60], (255, 255, 255))
    check("A9_dark_ink_counts_red_text", dark > 20, dark)

    cands, info = imagekit.group_text(arr)
    check("A10_detector_finds_the_text", len(cands) >= 1, cands)

    # a 90-degree label must come back as ONE candidate with rotation hint 90
    rot = Image.new("RGB", (200, 320), (255, 255, 255))
    tile = Image.new("RGBA", (240, 26), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((2, 2), "Magnetisation (a.u.)",
                              font=textkit.load_font(fpath, 18), fill=(30, 30, 30))
    tile = tile.rotate(90, expand=True)
    rot.paste(tile, (70, 40), tile)
    rcands, rinfo = imagekit.group_text(np.asarray(rot).copy())
    tall = [c for c in rcands if c["h"] > 2.2 * c["w"] and c["n_lines"] >= 3]
    big = max(rcands, key=lambda c: c["h"])
    check("A10b_rotated_label_is_one_block",
          big["h"] > 0.5 * rot.height and big["w"] < 40 and len(tall) >= 1,
          [(c["bbox"], c["h"], c["n_lines"]) for c in rcands])

    # fill_box must not write outside its box
    before = arr.copy()
    imagekit.fill_box(arr, [20, 10, 60, 30])
    diff, n = imagekit.diff_mask(before, arr)
    inside = diff[10:30, 20:60].sum()
    check("A11_fill_only_inside_box", n == int(inside) and n > 0, "changed=%d inside=%d" % (n, inside))

    # A box composed from two boxes whose corners disagree (target ABOVE or LEFT
    # of the reference) used to become a negative width/height and crash numpy
    # with "negative dimensions are not allowed", killing the whole chain before
    # any artefact existed.  The unions must stay rectangles in any order.
    u1 = imagekit.union_box([100, 200, 150, 230], [40, 60, 90, 80])
    u2 = imagekit.union_box([40, 60, 90, 80], [100, 200, 150, 230])
    check("A12_union_box_is_order_independent", u1 == u2 == [40, 60, 150, 230], (u1, u2))
    n1 = imagekit.norm_box([150, 230, 100, 200])
    check("A13_norm_box_orders_corners", n1 == [100, 200, 150, 230], n1)
    ring = imagekit._ring_pixels(arr, [150, 230, 100, 200], 3)
    check("A14_ring_pixels_survives_reversed_box", ring.ndim == 2, getattr(ring, "shape", None))
    check("A15_safe_box_refuses_empty", imagekit.safe_box([10, 10, 10, 10], 240, 60) is None)

    # A big CJK label sitting on a coloured bar used to vanish from detection: it
    # merges into ONE wide component about two glyph-heights tall, which the
    # "oversized" filter threw away as if it were a rule.
    band = Image.new("RGB", (420, 120), (255, 255, 255))
    bd = ImageDraw.Draw(band)
    bd.rectangle([20, 26, 400, 96], fill=(236, 242, 250), outline=(150, 170, 200), width=2)
    big_zh = textkit.pick_font("Noto Sans CJK SC", "磁通密度")["path"]
    bd.text((34, 40), "磁通密度 (mT)", font=textkit.load_font(big_zh, 30), fill=(30, 30, 30))
    barr = np.asarray(band).copy()
    bcands, _ = imagekit.group_text(barr)
    hit = [c for c in bcands if c["w"] > 0.35 * band.width and c["h"] > 20]
    check("A16_big_cjk_label_on_bar_is_detected", len(hit) >= 1,
          [(c["bbox"], c["w"], c["h"]) for c in bcands])

    # A variable font instantiates at its THINNEST master by default; load_font
    # must pin a normal weight or every replacement comes out as a hairline.
    try:
        vf = textkit.pick_font("Noto Sans CJK SC", "磁通密度")
        fv = textkit.load_font(vf["path"], 40)
        tile = Image.new("L", (200, 80), 0)
        ImageDraw.Draw(tile).text((4, 4), "磁通", font=fv, fill=255)
        dens = float((np.asarray(tile) > 96).mean())
    except Exception as exc:                       # pragma: no cover - no CJK font
        dens = 0.0
        check("A17_variable_font_weight_is_pinned", False, str(exc))
    else:
        check("A17_variable_font_weight_is_pinned", dens > 0.06, "ink density=%.3f" % dens)


# ---------------------------------------------------------------------------
# B. end to end
# ---------------------------------------------------------------------------


def group_b(tmp, manifest):
    by = {m["case_id"]: m["dir"] for m in manifest}
    out = {}

    # --- EX1: Chinese typo, and a gridline crossing behind the label --------
    case = by["EX1"]
    work = os.path.join(tmp, "EX1", "work")
    outs = os.path.join(tmp, "EX1", "out")
    _, v = pipeline(case, work, outs)
    out["EX1"] = v
    check("B1_EX1_pipeline_ok", v["status"] == "ok", v["status"])
    check("B2_EX1_no_pixel_change_outside_label", v["summary"]["changed_pixels_outside_allowed"] == 0,
          v["summary"])
    check("B3_EX1_no_graphics_destroyed", v["summary"]["graphics_pixels_destroyed"] == 0,
          v["summary"])
    lc = read_json(os.path.join(outs, "labels_check.json"))
    lab = lc["labels"][0]
    check("B4_EX1_text_replaced_verbatim", lab["new_text"] == "磁通密度 (mT)", lab["new_text"])
    check("B5_EX1_language_zh", lc["language"] == "zh", lc["language"])
    check("B6_EX1_measured_from_png", lab["measured_source"] == "figure.png"
          and lab["measured_ink_bbox"] is not None, lab["measured_source"])
    check("B7_EX1_gridline_preserved",
          _sameline_at(outs, case, lab), "row repair keeps the gridline under the label")

    # --- EX2: long bilingual label -----------------------------------------
    case = by["EX2"]
    work = os.path.join(tmp, "EX2", "work")
    outs = os.path.join(tmp, "EX2", "out")
    _, v = pipeline(case, work, outs)
    out["EX2"] = v
    lc = read_json(os.path.join(outs, "labels_check.json"))
    lab = lc["labels"][0]
    check("B8_EX2_pipeline_ok", v["status"] == "ok", (v["status"], v["failed_hard"]))
    check("B9_EX2_two_lines", lab["line_count"] == 2, lab["lines"])
    check("B10_EX2_zh_line_first", _has_cjk(lab["lines"][0]) and not _has_cjk(lab["lines"][1]),
          lab["lines"])
    check("B11_EX2_line_gap_sane", lab["line_gap_px"] >= max(1, int(0.08 * lab["font_size_px"])),
          (lab["line_gap_px"], lab["font_size_px"]))
    check("B12_EX2_no_overflow", not lab["overflowed"], lab["measured_ink_bbox"])
    check("B13_EX2_no_overlap_graphics", not lab["overlaps_graphics"], lab["warnings"])
    check("B14_EX2_pixels_clean", v["summary"]["changed_pixels_outside_allowed"] == 0
          and v["summary"]["graphics_pixels_destroyed"] == 0, v["summary"])

    # --- EX3: English symbols ----------------------------------------------
    case = by["EX3"]
    work = os.path.join(tmp, "EX3", "work")
    outs = os.path.join(tmp, "EX3", "out")
    _, v = pipeline(case, work, outs)
    out["EX3"] = v
    lc = read_json(os.path.join(outs, "labels_check.json"))
    lab = lc["labels"][0]
    check("B15_EX3_pipeline_ok", v["status"] == "ok", (v["status"], v["failed_hard"]))
    check("B16_EX3_symbols_kept", "10^18" in lab["new_text"] and "cm^-3" in lab["new_text"],
          lab["new_text"])
    check("B17_EX3_english_only", not _has_cjk("".join(lab["lines"])), lab["lines"])
    check("B18_EX3_pixels_clean", v["summary"]["changed_pixels_outside_allowed"] == 0
          and v["summary"]["graphics_pixels_destroyed"] == 0, v["summary"])

    # --- EX4: label boxed in by two rules ----------------------------------
    case = by["EX4"]
    work = os.path.join(tmp, "EX4", "work")
    outs = os.path.join(tmp, "EX4", "out")
    _, v = pipeline(case, work, outs)
    out["EX4"] = v
    lc = read_json(os.path.join(outs, "labels_check.json"))
    lab = lc["labels"][0]
    check("B19_EX4_pipeline_ok", v["status"] == "ok", (v["status"], v["failed_hard"]))
    check("B20_EX4_shrank_to_fit", lab["size_search"]["accepted_px"] <= lab["size_search"]["start_px"],
          lab["size_search"])
    check("B21_EX4_not_unreadably_small", (lab["font_size_px"] or 0) >= 7, lab["font_size_px"])
    check("B22_EX4_no_overflow", not lab["overflowed"], lab["measured_ink_bbox"])
    check("B23_EX4_box_rules_intact", v["summary"]["graphics_pixels_destroyed"] == 0, v["summary"])

    # --- EX5: removal -------------------------------------------------------
    case = by["EX5"]
    work = os.path.join(tmp, "EX5", "work")
    outs = os.path.join(tmp, "EX5", "out")
    _, v = pipeline(case, work, outs)
    out["EX5"] = v
    lc = read_json(os.path.join(outs, "labels_check.json"))
    lab = lc["labels"][0]
    check("B24_EX5_pipeline_ok", v["status"] == "ok", (v["status"], v["failed_hard"]))
    check("B25_EX5_action_remove", lab["action"] == "remove" and lab["line_count"] == 0, lab["action"])
    check("B26_EX5_old_ink_gone", bool(lab["old_ink_removed"] and lab["old_ink_removed"]["cleared"]),
          lab["old_ink_removed"])
    check("B27_EX5_neighbour_text_untouched",
          _text_still_there(case, outs, "Temperature T (K)"),
          "the x-axis label next to the removed annotation must survive")

    # --- EX6: large label on a band, data curve passing underneath ----------
    case = by["EX6"]
    work = os.path.join(tmp, "EX6", "work")
    outs = os.path.join(tmp, "EX6", "out")
    _, v = pipeline(case, work, outs)
    out["EX6"] = v
    lc = read_json(os.path.join(outs, "labels_check.json"))
    rep = [l for l in lc["labels"] if l.get("action", "replace") != "remove"]
    rem = [l for l in lc["labels"] if l.get("action") == "remove"]
    check("B28_EX6_pipeline_ok", v["status"] == "ok", (v["status"], v["failed_hard"]))
    check("B29_EX6_big_label_replaced", len(rep) == 1 and rep[0]["new_text"] == "磁通密度 (mT)",
          [(l.get("new_text"), l.get("bbox")) for l in rep])
    check("B30_EX6_box_on_label_not_on_curve",
          len(rep) == 1 and 90 <= rep[0]["bbox"][1] <= 130 and rep[0]["bbox"][3] <= 185,
          rep[0].get("bbox") if rep else None)
    check("B31_EX6_curve_survives", v["summary"]["graphics_pixels_destroyed"] == 0, v["summary"])
    check("B32_EX6_pixels_clean", v["summary"]["changed_pixels_outside_allowed"] == 0, v["summary"])
    check("B33_EX6_removal_complete",
          len(rem) == 1 and bool(rem[0]["old_ink_removed"] and rem[0]["old_ink_removed"]["cleared"]),
          rem[0].get("old_ink_removed") if rem else "no removal label")
    return out


def _has_cjk(s):
    return any("\u4e00" <= ch <= "\u9fff" for ch in s)


def _sameline_at(outs, case, lab):
    """A gridline crossing the label band must still be present.

    The erase box is deliberately chosen to cover part of a horizontal gridline;
    the row repair either rebuilds that grey row or leaves a white hole.  The
    comparison is done on the SAME rows as the original, so it cannot be
    satisfied by some unrelated grey pixel elsewhere in the band.
    """
    o = imagekit.load_rgb(os.path.join(outs, "figure.png"))
    g = imagekit.load_rgb(os.path.join(case, "original.png"))
    x0, y0, x1, y1 = lab["bbox"]
    # locate the gridline row inside the original band
    best_y, best_n = None, 0
    for y in range(max(0, y0 - 6), min(g.shape[0], y1 + 6)):
        row = g[y, x0:x1]
        n = int(((np.abs(row.astype(int) - 208) < 26).all(axis=1)).sum())
        if n > best_n:
            best_y, best_n = y, n
    check("B7a_gridline_found_in_original", best_n >= 0.5 * (x1 - x0),
          "row %s: %d/%d grey" % (best_y, best_n, x1 - x0))
    if best_y is None:
        return False
    row_o = o[best_y, x0:x1]
    kept = int(((np.abs(row_o.astype(int) - 208) < 26).all(axis=1)).sum())
    check("B7b_gridline_row_kept", kept >= 0.5 * (x1 - x0),
          "row %s: %d/%d grey after the rewrite" % (best_y, kept, x1 - x0))
    return kept >= 0.5 * (x1 - x0)


def _text_still_there(case, outs, text_hint):
    """The original red annotation is gone AND some other text of the figure survived."""
    o = imagekit.load_rgb(os.path.join(outs, "figure.png"))
    g = imagekit.load_rgb(os.path.join(case, "original.png"))
    diff, _ = imagekit.diff_mask(g, o)
    bbox = imagekit.mask_bbox(diff)
    check("B27a_diff_is_local", bbox is not None and (bbox[3] - bbox[1]) < 0.25 * o.shape[0],
          bbox)
    return int(diff[560:640, :].sum()) == 0


# ---------------------------------------------------------------------------
# C. negative injection
# ---------------------------------------------------------------------------


def group_c(tmp, manifest, bresults):
    by = {m["case_id"]: m["dir"] for m in manifest}

    # C1: a single stray pixel outside the allowed boxes must be caught -------
    case, work, outs = by["EX1"], os.path.join(tmp, "EX1", "work"), os.path.join(tmp, "EX1", "out")
    fig = os.path.join(outs, "figure.png")
    backup = fig + ".bak"
    shutil.copyfile(fig, backup)
    arr = imagekit.load_rgb(fig)
    arr[10, 10] = (0, 0, 0)
    imagekit.save_rgb(arr, fig)
    r = run([script("verify.py"), "--input", case, "--work", work, "--out", outs])
    v = read_json(os.path.join(work, "verification.json"))
    check("C1_stray_pixel_detected",
          r.returncode == 2 and "non_target_pixels_unchanged" in v["failed_hard"],
          (v["failed_hard"], v["summary"]["changed_pixels_outside_allowed"]))
    shutil.copyfile(backup, fig)
    os.remove(backup)
    run([script("verify.py"), "--input", case, "--work", work, "--out", outs])
    v = read_json(os.path.join(work, "verification.json"))
    check("C1b_restored_run_is_clean", v["status"] == "ok", v["failed_hard"])

    # C2: erasing the plot frame (a wrong box) must be caught ------------------
    case = by["EX1"]
    work2 = os.path.join(tmp, "C2", "work")
    outs2 = os.path.join(tmp, "C2", "out")
    shutil.copytree(work, work2)
    os.makedirs(outs2, exist_ok=True)
    plan = read_json(os.path.join(work2, "plan.json"))
    plan["labels"][0]["candidate_id"] = None
    plan["labels"][0]["bbox"] = [118, 58, 122, 562]      # the left spine of the axes
    plan["labels"][0]["draw_box"] = [100, 50, 200, 570]
    plan["labels"][0]["new_text"] = "磁通密度 (mT)"
    plan["labels"][0]["new_text_zh"] = "磁通密度 (mT)"
    plan["reviewed"] = True
    write_json(os.path.join(work2, "plan.json"), plan)
    run([script("redraw.py"), "--input", case, "--work", work2, "--out", outs2], 0)
    r = run([script("verify.py"), "--input", case, "--work", work2, "--out", outs2])
    v = read_json(os.path.join(work2, "verification.json"))
    check("C2_wrong_box_eats_graphics_detected",
          r.returncode == 2 and ({"graphics_not_consumed", "erase_box_looks_like_a_label"}
                                 & set(v.get("failed_hard") or [])),
          (v.get("failed_hard"), (v.get("summary") or {}).get("graphics_pixels_destroyed")))

    # C3: an unreviewed weak auto match must block ----------------------------
    case = by["EX3"]
    work3 = os.path.join(tmp, "C3", "work")
    outs3 = os.path.join(tmp, "C3", "out")
    shutil.copytree(os.path.join(tmp, "EX3", "work"), work3)
    os.makedirs(outs3, exist_ok=True)
    plan = read_json(os.path.join(work3, "plan.json"))
    plan["reviewed"] = False
    for l in plan["labels"]:            # simulate a match the auto-matcher doubted
        l["confidence"] = 0.21
        l["needs_review"] = True
    write_json(os.path.join(work3, "plan.json"), plan)
    run([script("redraw.py"), "--input", case, "--work", work3, "--out", outs3], 0)
    r = run([script("verify.py"), "--input", case, "--work", work3, "--out", outs3])
    v = read_json(os.path.join(work3, "verification.json"))
    check("C3_unreviewed_weak_match_blocks",
          r.returncode == 2 and "match_confirmed_before_shipping" in v["failed_hard"],
          v["failed_hard"])

    # C4: spoken text that does not match the given text must be caught -------
    case = by["EX3"]
    work4 = os.path.join(tmp, "C4", "work")
    outs4 = os.path.join(tmp, "C4", "out")
    shutil.copytree(os.path.join(tmp, "EX3", "work"), work4)
    os.makedirs(outs4, exist_ok=True)
    plan = read_json(os.path.join(work4, "plan.json"))
    plan["labels"][0]["new_text"] = "Carrier density 10"          # silently dropped the exponent
    plan["reviewed"] = True
    write_json(os.path.join(work4, "plan.json"), plan)
    run([script("redraw.py"), "--input", case, "--work", work4, "--out", outs4], 0)
    r = run([script("verify.py"), "--input", case, "--work", work4, "--out", outs4])
    v = read_json(os.path.join(work4, "verification.json"))
    check("C4_dropped_qualifier_detected",
          r.returncode == 2 and "text_matches_input" in v["failed_hard"], v["failed_hard"])

    # C5: bilingual case rendered in one language only must be caught ---------
    case = by["EX2"]
    work5 = os.path.join(tmp, "C5", "work")
    outs5 = os.path.join(tmp, "C5", "out")
    shutil.copytree(os.path.join(tmp, "EX2", "work"), work5)
    os.makedirs(outs5, exist_ok=True)
    plan = read_json(os.path.join(work5, "plan.json"))
    plan["labels"][0]["new_text_en"] = ""
    plan["labels"][0]["new_text"] = "临界电流密度 Jc"
    plan["labels"][0]["max_lines"] = 1
    plan["reviewed"] = True
    write_json(os.path.join(work5, "plan.json"), plan)
    run([script("redraw.py"), "--input", case, "--work", work5, "--out", outs5], 0)
    r = run([script("verify.py"), "--input", case, "--work", work5, "--out", outs5])
    v = read_json(os.path.join(work5, "verification.json"))
    check("C5_missing_bilingual_side_detected",
          r.returncode == 2 and ("language_version_respected" in (v.get("failed_hard") or [])
                                 or "text_matches_input" in (v.get("failed_hard") or [])),
          v.get("failed_hard"))

    # C6: CJK text in an English case must be caught --------------------------
    case = by["EX3"]
    work6 = os.path.join(tmp, "C6", "work")
    outs6 = os.path.join(tmp, "C6", "out")
    shutil.copytree(os.path.join(tmp, "EX3", "work"), work6)
    os.makedirs(outs6, exist_ok=True)
    plan = read_json(os.path.join(work6, "plan.json"))
    plan["labels"][0]["new_text"] = "载流子浓度"
    plan["reviewed"] = True
    write_json(os.path.join(work6, "plan.json"), plan)
    run([script("redraw.py"), "--input", case, "--work", work6, "--out", outs6], 0)
    r = run([script("verify.py"), "--input", case, "--work", work6, "--out", outs6])
    v = read_json(os.path.join(work6, "verification.json"))
    check("C6_language_version_respected",
          r.returncode == 2 and "language_version_respected" in v["failed_hard"], v["failed_hard"])

    # C7: a font without the glyphs must be reported, not silently tofu'd ----
    real = textkit.discover_fonts
    try:
        textkit.discover_fonts = lambda extra_roots=(): [
            f for f in real() if "dejavu" in f["path"].lower()]
        textkit._font_cache = None
        got = textkit.pick_font("DejaVu Sans", "磁通密度")
        check("C7_missing_glyph_reported", got["ok"] is False and got["coverage_missing"],
              {"ok": got["ok"], "missing": got["coverage_missing"], "font": got["path"]})
    finally:
        textkit.discover_fonts = real
        textkit._font_cache = None

    # C8: labels_check must be re-measured, not copied ------------------------
    # Corrupt a pixel INSIDE the label's erase/draw box so the measurement must
    # move: if labels_check were copied from the plan it would not budge.
    case, work, outs = by["EX1"], os.path.join(tmp, "EX1", "work"), os.path.join(tmp, "EX1", "out")
    lc = read_json(os.path.join(outs, "labels_check.json"))
    measured_before = list(lc["labels"][0]["measured_ink_bbox"])
    fig = os.path.join(outs, "figure.png")
    arr = imagekit.load_rgb(fig)
    dx0, dy0, dx1, dy1 = lc["labels"][0]["draw_box"]
    tc = tuple(int(lc["labels"][0]["text_color"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    arr[dy0 + 2:dy0 + 4, dx0 + 2:dx0 + 4] = tc          # ink of the right colour, right place
    imagekit.save_rgb(arr, fig)
    run([script("verify.py"), "--input", case, "--work", work, "--out", outs])
    lc2 = read_json(os.path.join(outs, "labels_check.json"))
    check("C8_labels_check_is_measured_live",
          lc2["labels"][0]["measured_ink_bbox"] != measured_before,
          {"before": measured_before, "after": lc2["labels"][0]["measured_ink_bbox"]})
    # leave the workspace clean for later groups
    pipeline(case, work, outs)

    # ---------------------------------------------------------------------
    # C10-C13: degenerate / hostile boxes must degrade, never crash.
    #
    # These are the four shapes that used to raise "negative dimensions are not
    # allowed" inside a numpy slice, which aborted the whole chain and left the
    # run with NO artefacts at all (a blank submission).  Each one is really
    # executed here: the plan is edited, the last three steps are re-run, and
    # the assertion is "rc == 0, a figure exists, and the reason is recorded" --
    # not "it printed something".
    # ---------------------------------------------------------------------
    def _degenerate(tag, mutate, expect_kind):
        base = by["EX1"]
        w = os.path.join(tmp, tag, "work")
        o = os.path.join(tmp, tag, "out")
        shutil.copytree(os.path.join(tmp, "EX1", "work"), w)
        os.makedirs(o, exist_ok=True)
        pl = read_json(os.path.join(w, "plan.json"))
        mutate(pl)
        write_json(os.path.join(w, "plan.json"), pl)
        r_draw = run([script("redraw.py"), "--input", base, "--work", w, "--out", o])
        fig = os.path.join(o, "figure.png")
        rj = read_json(os.path.join(w, "redraw.json")) if os.path.exists(
            os.path.join(w, "redraw.json")) else {}
        kinds = [d.get("kind") for d in (rj.get("degradations") or [])]
        ok = (r_draw.returncode == 0 and os.path.exists(fig) and expect_kind in kinds)
        check("C%s_%s" % (tag.split("_")[0][1:], tag.split("_", 1)[1]),
              ok, {"rc": r_draw.returncode, "figure": os.path.exists(fig), "degradations": kinds})
        # and the whole chain must still produce a contract-complete result
        r_ver = run([script("verify.py"), "--input", base, "--work", w, "--out", o])
        r_asm = run([script("assemble.py"), "--input", base, "--work", w, "--out", o])
        res = read_json(os.path.join(o, "result.json")) if os.path.exists(
            os.path.join(o, "result.json")) else {}
        ver = read_json(os.path.join(w, "verification.json")) if os.path.exists(
            os.path.join(w, "verification.json")) else {}
        # The whole point of the exercise: a degenerate box must NOT cost us the
        # submission.  The figure and the contract fields are still produced, the
        # run is `partial` rather than `blocked`, and the reason is written down.
        # (The old expectation allowed "blocked" -- that let a broken run pass,
        # which is the opposite of what this test exists for.)
        check("C%s_%s_records_it" % (tag.split("_")[0][1:], tag.split("_", 1)[1]),
              res.get("status") == "partial" and r_ver.returncode == 0
              and os.path.exists(os.path.join(o, "figure.png"))
              and res.get("figure") == "figure.png"
              and os.path.exists(os.path.join(o, "labels_check.json"))
              and any(expect_kind in u for u in (res.get("uncertainty") or [])),
              {"verify_rc": r_ver.returncode, "assemble_rc": r_asm.returncode,
               "status": res.get("status"), "figure": res.get("figure"),
               "uncertainty": (res.get("uncertainty") or [])[:3]})
        # The severity split is the whole argument, and it differs by shape:
        #
        #   negative_box -- the corners disagreed, so the box was normalised and
        #     the label was still drawn.  Nothing was lost, so the check passes
        #     and the run is a plain `partial` that carries the note.
        #   empty_box -- there was nothing to draw into.  That label is skipped,
        #     which is a real defect and must be SAID, but as a SOFT failure:
        #     promoting it to a hard stop would trade a figure for a blank page,
        #     which is exactly the trade this package refuses to make.
        dg_checks = [c for c in (ver.get("checks") or []) if c["id"] == "no_degenerate_boxes"]
        check("C%s_%s_severity_is_right" % (tag.split("_")[0][1:], tag.split("_", 1)[1]),
              len(dg_checks) == 1 and dg_checks[0]["severity"] == "soft"
              and (dg_checks[0]["ok"] is True if expect_kind == "negative_box"
                   else dg_checks[0]["ok"] is False)
              and "no_degenerate_boxes" not in (ver.get("failed_hard") or [])
              and (ver.get("status") == "ok" if expect_kind == "negative_box"
                   else ver.get("status") == "partial"),
              {"severity": dg_checks[0]["severity"] if dg_checks else None,
               "check_ok": dg_checks[0]["ok"] if dg_checks else None,
               "hard": ver.get("failed_hard"), "soft": ver.get("failed_soft"),
               "status": ver.get("status")})

    def _box_left(pl):
        pl["labels"][0]["candidate_id"] = None
        # The bug this guards is a NEGATIVE WIDTH: two boxes joined in the wrong
        # order produced [larger_x, ..., smaller_x, ...].  A plan bbox is taken
        # verbatim from JSON, so the way to express that here is corners the
        # wrong way round -- x1 < x0 -- not merely a box that sits far left.
        # (The earlier value was ordered (52 < 57), so it was a perfectly valid
        # rectangle and could never reach the branch under test.)
        pl["labels"][0]["bbox"] = [57, 150, 52, 168]      # LEFT: corners reversed, x1 < x0
        pl["reviewed"] = True

    def _box_above(pl):
        pl["labels"][0]["candidate_id"] = None
        pl["labels"][0]["bbox"] = [300, 168, 402, 150]    # ABOVE: y1 < y0
        pl["reviewed"] = True

    def _box_zero(pl):
        pl["labels"][0]["candidate_id"] = None
        pl["labels"][0]["bbox"] = [300, 150, 300, 150]    # zero area
        pl["reviewed"] = True

    def _box_outside(pl):
        pl["labels"][0]["candidate_id"] = None
        # "Past the canvas edge" only degenerates when NOTHING is left after
        # clipping: a box that merely pokes over the edge still has real area and
        # is legitimately clipped (that is ordinary, not a degradation).  The
        # canvas here is 960x640, so this box lies wholly outside it.
        pl["labels"][0]["bbox"] = [1000, 700, 1100, 780]  # wholly past the canvas edge
        pl["reviewed"] = True

    _degenerate("C10_target_left_of_reference", _box_left, "negative_box")
    _degenerate("C11_target_above_reference", _box_above, "negative_box")
    _degenerate("C12_zero_area_box", _box_zero, "empty_box")
    _degenerate("C13_box_past_canvas_edge", _box_outside, "empty_box")


# ---------------------------------------------------------------------------
# D. degradation
# ---------------------------------------------------------------------------


def group_d(tmp, manifest):
    by = {m["case_id"]: m["dir"] for m in manifest}

    # D1: no original.png at all
    case = os.path.join(tmp, "D1", "case")
    os.makedirs(case, exist_ok=True)
    for f in ("case.json", "task.md", "capability_scope.json", "font_rules.json"):
        shutil.copyfile(os.path.join(by["EX1"], f), os.path.join(case, f))
    work = os.path.join(tmp, "D1", "work")
    outs = os.path.join(tmp, "D1", "out")
    os.makedirs(outs, exist_ok=True)
    run([script("inspect_inputs.py"), "--input", case, "--work", work], 0)
    r = run([script("locate_text.py"), "--input", case, "--work", work])
    check("D1_locate_reports_missing_image", r.returncode == 3 and "missing" in (r.stdout or ""),
          (r.returncode, r.stdout))
    r = run([script("redraw.py"), "--input", case, "--work", work, "--out", outs])
    check("D1b_redraw_refuses_without_image", r.returncode == 4, r.returncode)
    ins = read_json(os.path.join(work, "inputs.json"))
    check("D1c_problem_recorded_honestly", "original.png_missing" in " ".join(ins["problem"]),
          ins["problem"])

    # D2: no case.json -> contract falls back to the task statement
    case = os.path.join(tmp, "D2", "case")
    os.makedirs(case, exist_ok=True)
    for f in ("task.md", "capability_scope.json", "font_rules.json", "original.png"):
        shutil.copyfile(os.path.join(by["EX1"], f), os.path.join(case, f))
    work = os.path.join(tmp, "D2", "work")
    outs = os.path.join(tmp, "D2", "out")
    os.makedirs(outs, exist_ok=True)
    run([script("inspect_inputs.py"), "--input", case, "--work", work], 0)
    ins = read_json(os.path.join(work, "inputs.json"))
    check("D2_contract_fallback_used", ins["contract_source"] == "task_statement_fallback",
          ins["contract_source"])
    pipeline(case, work, outs)
    res = read_json(os.path.join(outs, "result.json"))
    check("D2b_result_still_has_contract_fields",
          res.get("figure") == "figure.png" and res.get("labels_check") == "labels_check.json",
          {k: res.get(k) for k in ("figure", "labels_check")})

    # D3: unreadable image file
    case = os.path.join(tmp, "D3", "case")
    os.makedirs(case, exist_ok=True)
    for f in ("task.md", "capability_scope.json", "font_rules.json"):
        shutil.copyfile(os.path.join(by["EX1"], f), os.path.join(case, f))
    with open(os.path.join(case, "original.png"), "w", encoding="utf-8") as fh:
        fh.write("this is not a png")
    work = os.path.join(tmp, "D3", "work")
    run([script("inspect_inputs.py"), "--input", case, "--work", work])
    ins = read_json(os.path.join(work, "inputs.json"))
    check("D3_unreadable_image_reported",
          any("original_unreadable" in p for p in ins["problem"]), ins["problem"])

    # D4: no font_rules.json / capability_scope.json -> language unknown, honest
    case = os.path.join(tmp, "D4", "case")
    os.makedirs(case, exist_ok=True)
    shutil.copyfile(os.path.join(by["EX3"], "case.json"), os.path.join(case, "case.json"))
    shutil.copyfile(os.path.join(by["EX3"], "original.png"), os.path.join(case, "original.png"))
    with open(os.path.join(case, "task.md"), "w", encoding="utf-8") as fh:
        fh.write("Fix `Carrier density 10 cm` to `Carrier density 10^18 cm^-3`.\n")
    work = os.path.join(tmp, "D4", "work")
    outs = os.path.join(tmp, "D4", "out")
    os.makedirs(outs, exist_ok=True)
    run([script("inspect_inputs.py"), "--input", case, "--work", work], 0)
    ins = read_json(os.path.join(work, "inputs.json"))
    check("D4_missing_rule_files_listed",
          "font_rules.json" in ins["missing"] and "capability_scope.json" in ins["missing"],
          ins["missing"])
    check("D4b_language_still_resolved_from_task",
          ins["language"] is None or ins["language"] in ("zh", "en", "bilingual"),
          (ins["language"], ins["language_source"]))
    run([script("locate_text.py"), "--input", case, "--work", work], 0)
    run([script("plan_auto.py"), "--input", case, "--work", work], 0)
    run([script("redraw.py"), "--input", case, "--work", work, "--out", outs], 0)
    run([script("verify.py"), "--input", case, "--work", work, "--out", outs])
    r = run([script("assemble.py"), "--input", case, "--work", work, "--out", outs])
    res = read_json(os.path.join(outs, "result.json"))
    check("D4c_uncertainty_mentions_missing_inputs",
          any("font_rules.json" in u for u in res["uncertainty"]), res["uncertainty"][:4])

    # D5: `terms.json` is documented as OPTIONAL and only one of the four real
    # cases ships one.  A case that does not declare it must not have its absence
    # reported as a missing input -- that would put a permanent false alarm in
    # every result.json for three cases out of four.  It is still LISTED, worded
    # as what it is, so nothing is hidden.
    case = by["EX1"]                       # EX1 declares no terms.json in input_files
    work = os.path.join(tmp, "D5", "work")
    outs = os.path.join(tmp, "D5", "out")
    os.makedirs(outs, exist_ok=True)
    run([script("inspect_inputs.py"), "--input", case, "--work", work], 0)
    ins = read_json(os.path.join(work, "inputs.json"))
    check("D5_undeclared_optional_not_missing",
          "terms.json" not in ins["missing"] and "terms.json" in ins["absent_optional"],
          {"missing": ins["missing"], "absent_optional": ins["absent_optional"]})
    pipeline(case, work, outs)
    res = read_json(os.path.join(outs, "result.json"))
    check("D5b_uncertainty_words_it_as_optional",
          not any(u.startswith("input file not provided: terms.json") for u in res["uncertainty"])
          and any("optional input not part of this case: terms.json" in u
                  for u in res["uncertainty"]),
          res["uncertainty"][:4])

    # D6: a file the case DOES declare and which is absent is still a real gap.
    case = os.path.join(tmp, "D6", "case")
    os.makedirs(case, exist_ok=True)
    for f in ("task.md", "capability_scope.json", "font_rules.json", "original.png"):
        shutil.copyfile(os.path.join(by["EX1"], f), os.path.join(case, f))
    cj = read_json(os.path.join(by["EX1"], "case.json"))
    cj["input_files"].append({"path": "/input/terms.json"})   # now declared, and absent
    write_json(os.path.join(case, "case.json"), cj)
    work = os.path.join(tmp, "D6", "work")
    run([script("inspect_inputs.py"), "--input", case, "--work", work], 0)
    ins = read_json(os.path.join(work, "inputs.json"))
    check("D6_declared_missing_input_still_missing",
          "terms.json" in ins["missing"] and "terms.json" not in ins["absent_optional"],
          {"missing": ins["missing"], "absent_optional": ins["absent_optional"]})


# ---------------------------------------------------------------------------
# E. contract
# ---------------------------------------------------------------------------


def group_e(tmp, manifest):
    by = {m["case_id"]: m["dir"] for m in manifest}
    case = os.path.join(tmp, "E1", "case")
    os.makedirs(case, exist_ok=True)
    for f in ("task.md", "capability_scope.json", "font_rules.json", "original.png"):
        shutil.copyfile(os.path.join(by["EX1"], f), os.path.join(case, f))
    cj = read_json(os.path.join(by["EX1"], "case.json"))
    cj["output_contract"]["diff_report"] = {"type": "path", "required": True, "value": "figure.png"}
    cj["output_contract"]["note_field"] = {"type": "string", "required": True, "value": "ok"}
    write_json(os.path.join(case, "case.json"), cj)
    work = os.path.join(tmp, "E1", "work")
    outs = os.path.join(tmp, "E1", "out")
    pipeline(case, work, outs)
    res = read_json(os.path.join(outs, "result.json"))
    check("E1_case_id_present", res.get("case_id") == "EX1", res.get("case_id"))
    for field in ("figure", "labels_check", "diff_report"):
        check("E1_contract_field_%s" % field, res.get(field) == "figure.png" if field != "labels_check"
              else res.get(field) == "labels_check.json", res.get(field))
        check("E1_contract_file_%s" % field,
              os.path.exists(os.path.join(outs, res[field])), res.get(field))
    check("E1_string_field_mirrored", res.get("note_field") == "ok", res.get("note_field"))
    check("E1_pixel_invariance_reported",
          res["pixel_invariance"]["changed_pixels_outside_label_boxes"] == 0,
          res["pixel_invariance"])
    check("E1_outputs_listed", {o["name"] for o in res["outputs"]} >=
          {"figure", "labels_check", "diff_report", "note_field"}, res["outputs"])

    # E2: VERIFY fails on a blocked run, and ASSEMBLE refuses to claim ok ----
    case2 = by["EX3"]
    work2 = os.path.join(tmp, "C3", "work")
    outs2 = os.path.join(tmp, "E2", "out")
    os.makedirs(outs2, exist_ok=True)
    plan = read_json(os.path.join(work2, "plan.json"))
    plan["reviewed"] = False
    write_json(os.path.join(work2, "plan.json"), plan)
    run([script("redraw.py"), "--input", case2, "--work", work2, "--out", outs2], 0)
    run([script("verify.py"), "--input", case2, "--work", work2, "--out", outs2])
    r = run([script("assemble.py"), "--input", case2, "--work", work2, "--out", outs2])
    res = read_json(os.path.join(outs2, "result.json"))
    check("E2_assemble_refuses_blocked", r.returncode == 2 and res["status"] == "blocked",
          (r.returncode, res["status"], res.get("contract_problems")))


# ---------------------------------------------------------------------------
# F. package hygiene
# ---------------------------------------------------------------------------


def group_f():
    files, total, biggest = [], 0, ("", 0)
    bad_binary, pycache = [], []
    for root, dirs, names in os.walk(PKG):
        if "__pycache__" in dirs:
            pycache.append(os.path.join(root, "__pycache__"))
        for n in names:
            p = os.path.join(root, n)
            rel = os.path.relpath(p, PKG).replace("\\", "/")
            size = os.path.getsize(p)
            files.append(rel)
            total += size
            if size > biggest[1]:
                biggest = (rel, size)
            with open(p, "rb") as fh:
                blob = fh.read(4096)
            if b"\x00" in blob:
                bad_binary.append(rel)
    check("F1_file_count_within_50", len(files) <= 50, len(files))
    check("F2_single_file_within_500kb", biggest[1] <= 500 * 1024, biggest)
    check("F3_total_within_2mb", total <= 2 * 1024 * 1024, "%.1f KB" % (total / 1024.0))
    check("F4_no_binary_files", not bad_binary, bad_binary)
    check("F5_no_pycache", not pycache, pycache)
    for req in ("SKILL.md", "SUBMISSION.md", "README.md", "GITHUB_URL.txt"):
        check("F6_entry_%s" % req, os.path.exists(os.path.join(PKG, req)), req)
    skill = open(os.path.join(PKG, "SKILL.md"), encoding="utf-8").read()
    check("F7_skill_has_frontmatter",
          skill.startswith("---") and "name:" in skill[:400] and "description:" in skill[:1200],
          skill[:60].replace("\n", " "))
    for sec in ("## Workflow", "## Validation", "## Failure modes"):
        check("F8_skill_section%s" % sec.split()[-1], sec in skill, sec)
    return {"files": len(files), "kb": round(total / 1024.0, 1), "biggest": biggest}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="g04selftest-")
    try:
        manifest = make_examples.build(os.path.join(tmp, "cases"))
        check("A0_examples_built", len(manifest) == 6, [m["case_id"] for m in manifest])
        group_a(tmp)
        group_b(tmp, manifest)
        group_c(tmp, manifest, None)
        group_d(tmp, manifest)
        group_e(tmp, manifest)
        hyg = group_f()
    finally:
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)
        for root, dirs, names in os.walk(PKG):
            if "__pycache__" in dirs:
                shutil.rmtree(os.path.join(root, "__pycache__"), ignore_errors=True)

    passed = sum(1 for r in RESULTS if r["ok"])
    total = len(RESULTS)
    failed = [r for r in RESULTS if not r["ok"]]
    report = {"assertions": total, "passed": passed, "failed": len(failed),
              "hygiene": hyg, "results": RESULTS}
    target = args.json
    if target:
        # never write a test report inside the submission package
        ap_ = os.path.abspath(target)
        if ap_.startswith(os.path.abspath(PKG)):
            target = os.path.join(tempfile.gettempdir(), os.path.basename(target))
            print("note: --json redirected to %s (packages stay text-only)" % target)
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)

    for r in failed:
        print("FAIL %s: %s" % (r["check"], r["detail"]))
    print("selftest: %d/%d assertions passed (rc=%d)" % (passed, total, 0 if not failed else 1))
    print("package: %d files, %.1f KB, largest %s" % (hyg["files"], hyg["kb"], hyg["biggest"]))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
