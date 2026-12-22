#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3: independent checks over inventory + calibrated chart data.

Catches silent unreadable images, fabricated points, out-of-bounds pixels,
calibration mismatches and missing provenance; never rewrites values.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import chart_extract as X  # noqa: E402


def tolerance(axis, cal_value=None):
    vals = []
    for t in (axis or {}).get("ticks") or []:
        try:
            vals.append(float(t["value"]))
        except Exception:
            pass
    span = (max(vals) - min(vals)) if vals else 0.0
    return max(0.02 * span, 0.02 * abs(cal_value or 0.0), 1e-6)


def check_all(inventory, chart):
    checks, hard = [], []

    def add(name, ok, detail, obj=None):
        row = {"check": name, "status": "pass" if ok else "fail", "detail": detail}
        if obj:
            row["object"] = obj
        checks.append(row)
        if not ok:
            hard.append(row)

    images = {i.get("path"): i for i in inventory.get("images") or []}
    main_rel = (chart.get("image") or {}).get("path") if isinstance(chart.get("image"), dict) else None
    other = {i.get("path"): i for i in chart.get("other_images") or []}
    unreadable_inv = [p for p, i in images.items() if not i.get("readable")]
    named_unreadable = set()
    if isinstance(chart.get("unreadable"), dict):
        named_unreadable.add(chart["unreadable"].get("image"))
    for p, i in other.items():
        if not i.get("readable"):
            named_unreadable.add(p)
    missing_unreadable = sorted(set(unreadable_inv) - named_unreadable)
    add("all_unreadable_images_named", not missing_unreadable,
        "missing=%s" % missing_unreadable if missing_unreadable else
        "unreadable_images=%s" % sorted(unreadable_inv))
    # every inventory image is accounted for
    known = set([main_rel] + list(other.keys()))
    missing_imgs = sorted(set(images) - known)
    add("all_images_accounted", not missing_imgs,
        "missing=%s" % missing_imgs if missing_imgs else "images=%d accounted" % len(images))

    # unreadable image must carry no data points
    pts_bad = []
    readable = bool(chart.get("readable"))
    if not readable or chart.get("unreadable"):
        for s in chart.get("series") or []:
            for p in s.get("points") or []:
                pts_bad.append("%s:%s:%s" % (main_rel, s.get("name"), p.get("point_id")))
    add("unreadable_has_no_fabricated_points", not pts_bad,
        "bad=%s" % pts_bad if pts_bad else "no points on unreadable image")

    # image identity
    main = chart.get("image") if isinstance(chart.get("image"), dict) else {}
    inv_main = images.get(main_rel, {})
    hash_bad = []
    if main_rel and inv_main.get("sha256") != main.get("sha256"):
        hash_bad.append("sha256_mismatch")
    if main_rel and main.get("readable") and not main.get("sha256"):
        hash_bad.append("missing_sha256")
    add("image_identity_matches_inventory", not hash_bad,
        "bad=%s" % hash_bad if hash_bad else "sha256 matched for %s" % main_rel)

    # axes calibration recompute (a no-reading/blocked chart legitimately has axes=None)
    cal_bad = []
    axes_obj = chart.get("axes")
    if isinstance(axes_obj, dict) and axes_obj:
        for name in [n for n in ("x", "y", "y2") if n in axes_obj] + [
                n for n in axes_obj if n not in ("x", "y", "y2")]:
            ax = axes_obj.get(name) or {}
            cal = ax.get("calibration") or {}
            ref = X.fit_axis({"scale": ax.get("scale"), "ticks": ax.get("ticks") or []})
            if cal.get("ok") != ref.get("ok"):
                cal_bad.append("%s:ok_flag" % name)
            elif cal.get("ok"):
                for key in ("slope", "intercept"):
                    if abs(float(cal.get(key, 0)) - float(ref.get(key, 0))) > 1e-6 * max(1.0, abs(ref.get(key, 0))):
                        cal_bad.append("%s:%s" % (name, key))
            for k in ("tick_start", "tick_interval", "unit_magnitude"):
                if k not in ax:
                    cal_bad.append("%s:missing_%s" % (name, k))
                elif cal.get("ok") and ax.get(k) is None:
                    cal_bad.append("%s:null_%s" % (name, k))
        for k in ("axis_type", "axis_types"):
            if not chart.get(k):
                cal_bad.append("missing_%s" % k)
        cal_detail = "calibration recomputed from ticks"
    elif not chart.get("readable") or not (chart.get("series") or []):
        cal_detail = "axes not declared; chart is partial/blocked with no points"
    else:
        cal_bad.append("axes_missing_for_readable_points")
        cal_detail = "readable chart with points must declare axes"
    add("axis_calibration_recomputable", not cal_bad,
        "bad=%s" % cal_bad if cal_bad else cal_detail)

    # point values: bounds, numeric, calibration consistency, provenance
    point_bad = []
    n_points = 0
    for s in chart.get("series") or []:
        y_axis = "y2" if (s.get("axis") in ("y2", "right") and "y2" in (chart.get("axes") or {})) else "y"
        y_ax = (chart.get("axes") or {}).get(y_axis) or {}
        for p in s.get("points") or []:
            n_points += 1
            pid = "%s/%s" % (s.get("name"), p.get("point_id"))
            pix = p.get("pixel")
            if not (isinstance(pix, list) and len(pix) == 2 and all(isinstance(v, int) for v in pix)):
                point_bad.append("%s:pixel_missing" % pid)
                continue
            if main.get("width") and main.get("height") and not (
                    0 <= pix[0] < main["width"] and 0 <= pix[1] < main["height"]):
                point_bad.append("%s:pixel_out_of_bounds" % pid)
            if p.get("verified") and (not isinstance(p.get("x"), (int, float)) or
                                      not isinstance(p.get("y"), (int, float))):
                point_bad.append("%s:verified_without_numeric_xy" % pid)
            state = p.get("reading_state")
            if state not in ("directly_readable", "reasonable_inference", "cannot_determine"):
                point_bad.append("%s:invalid_reading_state=%s" % (pid, state))
            if p.get("verified") and state == "cannot_determine":
                point_bad.append("%s:verified_but_cannot_determine" % pid)
            if state == "directly_readable" and not p.get("verified"):
                point_bad.append("%s:direct_state_but_not_verified" % pid)
            for k in ("x_unit", "y_unit", "x_precision", "y_precision",
                      "x_error_range", "y_error_range", "error_range", "reading_path"):
                if k not in p:
                    point_bad.append("%s:missing_%s" % (pid, k))
            # when an axis declares a unit, the emitted point must carry that unit (not None)
            x_ax_unit = ((chart.get("axes") or {}).get("x") or {}).get("unit")
            y_ax_unit = y_ax.get("unit")
            if x_ax_unit is not None and p.get("x_unit") != x_ax_unit:
                point_bad.append("%s:x_unit_mismatch" % pid)
            if y_ax_unit is not None and p.get("y_unit") != y_ax_unit:
                point_bad.append("%s:y_unit_mismatch" % pid)
            if p.get("x_precision") is None:
                point_bad.append("%s:missing_x_precision_value" % pid)
            if p.get("y_precision") is None:
                point_bad.append("%s:missing_y_precision_value" % pid)
            if not p.get("reading_path"):
                point_bad.append("%s:empty_reading_path" % pid)
            for axis_name, pix_val in (("x", pix[0]), ("y", pix[1])):
                ax = (chart.get("axes") or {}).get("x" if axis_name == "x" else y_axis) or {}
                cal = ax.get("calibration") or {}
                if not cal.get("ok"):
                    continue
                calc = X.calibrate(cal, pix_val)
                stored = p.get("%s_calibrated" % axis_name)
                if calc is not None and stored is not None:
                    if abs(calc - stored) > 1e-4 * max(1.0, abs(calc)):
                        point_bad.append("%s:%s_calibrated_mismatch" % (pid, axis_name))
                report_val = p.get(axis_name)
                if calc is not None and isinstance(report_val, (int, float)):
                    if abs(calc - report_val) > tolerance(ax, calc) + 1e-9:
                        point_bad.append("%s:%s_reported_value_out_of_tolerance" % (pid, axis_name))
                claim = p.get("%s_claimed" % axis_name)
                if calc is not None and isinstance(claim, (int, float)):
                    if abs(calc - claim) > tolerance(ax, calc) + 1e-9:
                        point_bad.append("%s:%s_claim_out_of_tolerance" % (pid, axis_name))
            # error range must match value +/- error
            for axis_name in ("x", "y"):
                val = p.get(axis_name)
                err = p.get("error_%s" % axis_name)
                rng = p.get("%s_error_range" % axis_name)
                if isinstance(val, (int, float)) and isinstance(err, (int, float)):
                    exp = [round(val - err, 6), round(val + err, 6)]
                    if not (isinstance(rng, list) and len(rng) == 2 and
                            all(abs(float(rng[i]) - exp[i]) <= 1e-5 * max(1.0, abs(exp[i]))
                                for i in range(2))):
                        point_bad.append("%s:%s_error_range_mismatch" % (pid, axis_name))
                elif rng is not None:
                    point_bad.append("%s:%s_error_range_without_error" % (pid, axis_name))
    add("points_recomputable_without_contradiction", not point_bad,
        "bad=%s" % point_bad[:12] if point_bad else "checked %d points" % n_points)

    # provenance / locator and verified flags
    prov_bad = []
    for s in chart.get("series") or []:
        for p in s.get("points") or []:
            loc = p.get("locator") or {}
            if loc.get("type") != "pixel" or loc.get("image") != main_rel:
                prov_bad.append("%s/%s:locator" % (s.get("name"), p.get("point_id")))
            if not p.get("value_source"):
                prov_bad.append("%s/%s:value_source" % (s.get("name"), p.get("point_id")))
    add("points_have_pixel_provenance", not prov_bad,
        "bad=%s" % prov_bad[:10] if prov_bad else "all points carry pixel locator + value_source")

    # unreadable must be named in not_verified / warnings
    nv_bad = []
    if chart.get("unreadable"):
        target = (chart.get("unreadable") or {}).get("image")
        if not any(str(target) in str(x) for x in chart.get("not_verified") or []):
            nv_bad.append("unreadable_image_not_in_not_verified")
        if chart.get("readable"):
            nv_bad.append("readable_true_with_unreadable_object")
    add("unreadable_boundary_is_explicit", not nv_bad,
        "bad=%s" % nv_bad if nv_bad else "unreadable boundary explicit")

    # tables: row/column counts and hashes
    table_bad = []
    for t in inventory.get("tables") or []:
        if t.get("error"):
            continue
        if t.get("n_rows", 0) > 0 and not t.get("columns"):
            table_bad.append("%s:no_columns" % t.get("path"))
        if t.get("n_rows", 0) + 1 > 0 and "rows" not in t:
            table_bad.append("%s:no_rows_key" % t.get("path"))
    add("tables_keep_columns_and_rows", not table_bad,
        "bad=%s" % table_bad if table_bad else "tables=%d, rows=%d" % (
            len(inventory.get("tables") or []),
            sum(t.get("n_rows", 0) for t in inventory.get("tables") or [])))
    return {"checks": checks, "hard_failures": hard,
            "status": "pass" if not hard else "fail",
            "summary": {"n_checks": len(checks), "n_failed": len(hard),
                        "n_points": n_points,
                        "n_images": len(images), "n_tables": len(inventory.get("tables") or [])}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    inventory = C.read_json(os.path.join(work, "inventory.json"))
    chart = C.read_json(os.path.join(work, "chart.json"))
    if not isinstance(inventory, dict) or not isinstance(chart, dict):
        print("chart_check: missing inventory.json/chart.json", file=sys.stderr)
        return 2
    report = check_all(inventory, chart)
    out = os.path.join(work, "checks.json") if not args.out else args.out
    C.write_json(out, report)
    print("chart_check: %d checks, %d failed" % (len(report["checks"]), len(report["hard_failures"])))
    for c in report["hard_failures"]:
        print("FAIL", c["check"], "::", c["detail"])
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
