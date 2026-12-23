#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2: normalize a chart reading and calibrate pixels to data values.

The reader/agent supplies work/reading.json (axes ticks, series points, pixel
positions and optional source page/caption). This script recomputes x/y from
the pixel positions using the declared ticks (linear or log), verifies pixel
bounds and (when Pillow is available) the pixel color against the series
color. If reading.json is absent it writes a template and exits 0 with an
honest partial chart.json; it never invents axes or points.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import rubric_contract as R  # noqa: E402
import trace_log as T  # noqa: E402

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def parse_color(value):
    if not value:
        return None
    s = str(value).strip()
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", s)
    if m:
        h = m.group(1)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.match(r"rgb\((\d+)\s*,\s*(\d+)\s*,\s*(\d+)\)", s, re.I)
    if m:
        return tuple(int(x) for x in m.groups())
    return None


def fit_axis(axis):
    """Return calibration dict from ticks (linear least squares or log10)."""
    ticks = []
    for t in (axis or {}).get("ticks") or []:
        try:
            ticks.append((float(t["pixel"]), float(t["value"])))
        except Exception:
            continue
    if len(ticks) < 2:
        return {"ok": False, "reason": "insufficient_ticks:%d" % len(ticks),
                "scale": (axis or {}).get("scale") or "linear", "ticks_used": ticks}
    scale = ((axis or {}).get("scale") or "linear").lower()
    xs = [p for p, v in ticks]
    ys = []
    if scale == "log":
        if any(v <= 0 for _, v in ticks):
            return {"ok": False, "reason": "log_scale_requires_positive_ticks",
                    "scale": scale, "ticks_used": ticks}
        ys = [math.log10(v) for _, v in ticks]
    elif scale in ("linear", "lin"):
        scale = "linear"
        ys = [v for _, v in ticks]
    else:
        return {"ok": False, "reason": "unsupported_scale:%s" % scale,
                "scale": scale, "ticks_used": ticks}
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if abs(den) < 1e-12:
        return {"ok": False, "reason": "duplicate_tick_pixels", "scale": scale,
                "ticks_used": ticks}
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    intercept = my - slope * mx
    resid = max(abs((slope * x + intercept) - y) for x, y in zip(xs, ys))
    return {"ok": True, "scale": scale, "slope": slope, "intercept": intercept,
            "max_tick_residual": resid, "n_ticks": n,
            "ticks_used": [{"pixel": p, "value": v} for p, v in ticks],
            "function": ("value = slope*log10(pixel)+intercept" if scale == "log"
                         else "value = slope*pixel+intercept")}


def calibrate(cal, pixel):
    if not cal or not cal.get("ok") or pixel is None:
        return None
    y = cal["slope"] * float(pixel) + cal["intercept"]
    if cal["scale"] == "log":
        try:
            return 10.0 ** y
        except Exception:
            return None
    return y


def axis_tolerance(axis, cal_value):
    vals = []
    for t in (axis or {}).get("ticks") or []:
        try:
            vals.append(float(t["value"]))
        except Exception:
            pass
    span = (max(vals) - min(vals)) if vals else 0.0
    return max(0.02 * span, 0.02 * abs(cal_value or 0.0), 1e-6)


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def unit_magnitude(unit):
    """Describe printed unit and SI prefix magnitude without unit conversion."""
    s = str(unit or "").strip()
    if not s:
        return {"printed": None, "prefix": None, "exponent": None,
                "base_unit": None, "status": "not_reported"}
    # Non-prefix / base units must win before SI prefix splitting (min, ppm, counts...).
    base_units = {"%", "‰", "°C", "K", "M", "m", "s", "h", "min", "V", "A", "Hz",
                  "Pa", "mol", "Da", "bp", "kb", "x", "times", "rpm", "g", "L",
                  "eV", "J", "W", "N", "C", "ppm", "ppb", "ppt", "counts", "count"}
    if s in base_units:
        return {"printed": s, "prefix": None, "exponent": 0, "base_unit": s,
                "status": "parsed_base"}
    prefixes = [("da", 1), ("k", 3), ("M", 6), ("G", 9), ("T", 12),
                ("m", -3), ("u", -6), ("µ", -6), ("μ", -6), ("n", -9),
                ("p", -12), ("c", -2), ("d", -1)]
    # A bare unit such as "m" or "M" is not a prefix on an empty base unit.
    for pref, exp in prefixes:
        if s.startswith(pref) and len(s) > len(pref) and not s.startswith("mol"):
            return {"printed": s, "prefix": pref, "exponent": exp,
                    "base_unit": s[len(pref):], "status": "parsed_prefix"}
    return {"printed": s, "prefix": None, "exponent": 0, "base_unit": s,
            "status": "unparsed_prefix_treated_as_base"}


def decimal_places(values):
    dp = 0
    for v in values:
        s = ("%g" % float(v))
        if "e" in s.lower():
            continue
        if "." in s:
            dp = max(dp, len(s.split(".", 1)[1]))
    return dp


def axis_summary(ax, cal):
    """Tick start/end/interval, unit magnitude and resolution for one axis."""
    vals = []
    for t in (ax or {}).get("ticks") or []:
        try:
            vals.append(float(t["value"]))
        except Exception:
            pass
    vals = sorted(set(vals))
    interval = None
    interval_type = None
    if len(vals) >= 2:
        if (ax or {}).get("scale", "linear").lower() == "log":
            ratios = [vals[i + 1] / vals[i] for i in range(len(vals) - 1) if vals[i] > 0]
            if ratios:
                ratios.sort()
                interval = round(ratios[len(ratios) // 2], 6)
                interval_type = "ratio"
        else:
            diffs = [abs(vals[i + 1] - vals[i]) for i in range(len(vals) - 1)]
            diffs.sort()
            interval = round(diffs[len(diffs) // 2], 6) if diffs else None
            interval_type = "additive"
    resolution = None
    if cal and cal.get("ok"):
        slope = abs(float(cal.get("slope") or 0.0))
        if slope > 0 and (ax or {}).get("scale", "linear").lower() != "log":
            resolution = round(slope, 6)
    stated_precision = ax.get("precision") if is_number(ax.get("precision")) else None
    precision = stated_precision if stated_precision is not None else resolution
    return {
        "tick_start": vals[0] if vals else None,
        "tick_end": vals[-1] if vals else None,
        "tick_interval": interval,
        "interval_type": interval_type,
        "tick_count": len(vals),
        "unit": ax.get("unit"),
        "unit_magnitude": unit_magnitude(ax.get("unit")),
        "resolution": resolution,
        "precision": precision,
        "precision_source": "reading" if stated_precision is not None else "derived_from_ticks",
        "decimal_places": (int(ax.get("decimal_places"))
                           if is_number(ax.get("decimal_places")) else decimal_places(vals)),
    }


def pixel_color(rows, x, y, w, h, radius=1):
    vals = []
    for yy in range(max(0, y - radius), min(h, y + radius + 1)):
        row = rows[yy]
        for xx in range(max(0, x - radius), min(w, x + radius + 1)):
            off = xx * 3
            vals.append((row[off], row[off + 1], row[off + 2]))
    if not vals:
        return None
    n = len(vals)
    return tuple(int(sum(v[i] for v in vals) / n) for i in range(3))


def close_color(a, b, tol=55):
    if a is None or b is None:
        return None
    return max(abs(a[i] - b[i]) for i in range(3)) <= tol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--reading", default=None)
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    inventory = C.read_json(os.path.join(work, "inventory.json"))
    if not isinstance(inventory, dict):
        print("chart_extract: missing inventory.json; run chart_prep.py first", file=sys.stderr)
        return 2
    images = inventory.get("images") or []
    reading_path = args.reading or os.path.join(work, "reading.json")
    if not args.reading and not os.path.exists(reading_path) and inventory.get("input_dir"):
        for cand in ("reading.json", "chart_reading.json", "spec.json"):
            cp = os.path.join(inventory["input_dir"], cand)
            if os.path.exists(cp):
                reading_path = cp
                break
    reading_exists = os.path.exists(reading_path)
    reading = None
    reading_error = None
    if reading_exists:
        try:
            with open(reading_path, "r", encoding="utf-8-sig") as fh:
                reading = json.load(fh)
            if not isinstance(reading, dict):
                reading_error = "reading_not_object:%s" % type(reading).__name__
                reading = None
        except Exception as exc:
            reading_error = "reading_invalid_json:%s" % type(exc).__name__
            reading = None
    if reading is None:
        # write a template for the agent; never fabricate a reading
        template = {
            "image": images[0]["path"] if images else None,
            "chart_type": "unknown",
            "source": {"paper": None, "page": None, "figure": None, "caption": None},
            "axes": {
                "x": {"label": None, "unit": None, "scale": "linear", "ticks": []},
                "y": {"label": None, "unit": None, "scale": "linear", "ticks": []},
            },
            "series": [],
            "unreadable": False,
            "notes": "Fill axes ticks (pixel,value) and series points (pixel, x, y, error) from the actual image. Do not guess.",
        }
        C.write_json(os.path.join(work, "reading_template.json"), template)
        warns = ["reading_template_written"] + ([reading_error] if reading_error else [])
        chart = {
            "case_id": inventory.get("case_id"), "image": images[0] if images else None,
            "readable": bool(images and images[0].get("readable")),
            "chart_type": "unknown", "source": None, "axes": None, "series": [],
            "not_verified": ["reading.json unusable: %s; axes/series/pixel values were not read" % (
                reading_error or "not supplied")],
            "warnings": warns,
            "status": "partial",
        }
        C.write_json(os.path.join(work, "chart.json"), chart)
        contract = R.build_contract(inventory, chart, BASE_DIR)
        C.write_json(os.path.join(work, "rubric_contract.json"), contract)
        msg = "chart_extract: reading unusable (%s); wrote reading_template.json and partial chart.json" % (
            reading_error or "missing")
        T.append(work, "extract", "fail", "chart_extract.py",
                 outputs=["chart.json", "reading_template.json", "rubric_contract.json"],
                 evidence_locator="work:chart.json#not_verified",
                 raw_error=msg, fix="按 reading_template.json 填写 work/reading.json 的真实轴/点位后重跑 chart_extract.py",
                 command="python scripts/chart_extract.py --work %s" % work)
        print(msg)
        return 0

    img_rel = reading.get("image") or (images[0]["path"] if images else None)
    facts = next((i for i in images if i.get("path") == img_rel), None)
    warnings, not_verified = [], []
    if facts is None:
        facts = {"path": img_rel, "readable": False, "width": None, "height": None,
                 "sha256": None, "issues": ["image_not_in_inventory"]}
        warnings.append("image_not_in_inventory:%s" % img_rel)
        not_verified.append("image:%s:not_in_inventory" % img_rel)
    readable = bool(facts.get("readable")) and not bool(reading.get("unreadable"))
    input_dir = inventory.get("input_dir")
    real_img = None
    if input_dir and img_rel:
        real_img = os.path.join(input_dir, img_rel)
    rows = w = h = None
    if readable and real_img and os.path.isfile(real_img):
        try:
            w, h, rows, _engine = C.load_rgb(real_img)
        except Exception:
            rows = None
    # If inventory lacks input_dir (older prep), derive it from known layout is impossible; charts still work with facts dimensions.
    ax_in = reading.get("axes") or {}
    axis_names = ["x", "y"] + (["y2"] if ax_in.get("y2") else [])
    cal_by_name = {name: fit_axis(ax_in.get(name)) for name in axis_names}
    cal_x = cal_by_name["x"]
    cal_y = cal_by_name["y"]
    cal_y2 = cal_by_name.get("y2")
    axes_out = {}
    for name in axis_names:
        ax = ax_in.get(name) or {}
        cal = cal_by_name[name]
        summary = axis_summary(ax, cal)
        axes_out[name] = {
            "label": ax.get("label"), "unit": ax.get("unit"),
            "unit_status": "reported" if ax.get("unit") else "not_reported",
            "scale": ax.get("scale") or "linear",
            "ticks": ax.get("ticks") or [],
            "calibration": cal,
            **summary,
        }
        if not cal.get("ok"):
            not_verified.append("axis:%s:%s" % (name, cal.get("reason")))
        if not ax.get("unit"):
            not_verified.append("axis:%s:unit_not_reported" % name)
        if not ax.get("label"):
            not_verified.append("axis:%s:label_not_reported" % name)
    scales = [axes_out[n].get("scale") for n in axis_names if n in axes_out]
    dual_axis = "y2" in axes_out
    if reading.get("axis_type"):
        axis_type = str(reading.get("axis_type")).lower()
    elif dual_axis:
        axis_type = "dual"
    elif any(str(s).lower() == "log" for s in scales):
        axis_type = "log"
    else:
        axis_type = "linear"
    axis_types = {"label": axis_type, "x": axes_out.get("x", {}).get("scale"),
                  "y": axes_out.get("y", {}).get("scale"),
                  "y2": axes_out.get("y2", {}).get("scale") if dual_axis else None,
                  "dual_axis": dual_axis}

    unreadable = None
    if not readable:
        unreadable = {
            "image": img_rel,
            "reasons": list(facts.get("issues") or []) + (["reading_marked_unreadable"] if reading.get("unreadable") else []),
            "width": facts.get("width"), "height": facts.get("height"),
            "sha256": facts.get("sha256"),
        }
        series_out = []
        if reading.get("series"):
            warnings.append("points_ignored_because_image_unreadable")
        status = "blocked" if not facts.get("readable") else "partial"
        not_verified.append("image:%s:unreadable" % img_rel)
    else:
        series_out = []
        for si, s in enumerate(reading.get("series") or []):
            sname = s.get("name") or ("series_%d" % (si + 1))
            color = s.get("color")
            rgb_target = parse_color(color)
            x_unit = axes_out["x"].get("unit")
            y_axis = "y2" if (s.get("axis") in ("y2", "right") and "y2" in axes_out) else "y"
            y_ax_out = axes_out.get(y_axis) or axes_out["y"]
            y_ax_in = ax_in.get(y_axis) or ax_in.get("y") or {}
            cal_y_use = cal_by_name.get(y_axis) or cal_y
            y_unit = y_ax_out.get("unit")
            x_precision = axes_out["x"].get("precision")
            y_precision = y_ax_out.get("precision")
            pts_out = []
            for pi, p in enumerate(s.get("points") or []):
                pix = p.get("pixel")
                px_x = px_y = None
                if isinstance(pix, (list, tuple)) and len(pix) == 2:
                    try:
                        px_x, px_y = int(round(float(pix[0]))), int(round(float(pix[1])))
                    except Exception:
                        px_x = px_y = None
                bounds_ok = True
                if px_x is None or px_y is None:
                    bounds_ok = False
                    warnings.append("%s.p%d:pixel_missing" % (sname, pi + 1))
                elif facts.get("width") and facts.get("height"):
                    if not (0 <= px_x < facts["width"] and 0 <= px_y < facts["height"]):
                        bounds_ok = False
                        warnings.append("%s.p%d:pixel_out_of_bounds" % (sname, pi + 1))
                xcal = calibrate(cal_x, px_x) if bounds_ok else None
                ycal = calibrate(cal_y_use, px_y) if bounds_ok else None
                x_claim = p.get("x") if is_number(p.get("x")) else None
                y_claim = p.get("y") if is_number(p.get("y")) else None
                # choose the claimed value if present, but keep calibrated value and consistency flag
                x = x_claim if x_claim is not None else xcal
                y = y_claim if y_claim is not None else ycal
                consistent = None
                tol_x = tol_y = None
                if xcal is not None and x_claim is not None:
                    tol_x = axis_tolerance(ax_in.get("x"), xcal)
                    consistent = abs(xcal - x_claim) <= tol_x
                    if not consistent:
                        warnings.append("%s.p%d:x_calibration_mismatch" % (sname, pi + 1))
                if ycal is not None and y_claim is not None:
                    tol_y = axis_tolerance(y_ax_in, ycal)
                    cy = abs(ycal - y_claim) <= tol_y
                    consistent = cy if consistent is None else (consistent and cy)
                    if not cy:
                        warnings.append("%s.p%d:y_calibration_mismatch" % (sname, pi + 1))
                color_match = None
                if rows is not None and bounds_ok:
                    observed = pixel_color(rows, px_x, px_y, w, h, radius=1)
                    color_match = close_color(observed, rgb_target)
                    if color_match is False and rgb_target is not None:
                        warnings.append("%s.p%d:pixel_color_mismatch" % (sname, pi + 1))
                calibrated_ok = bool(cal_x.get("ok") and cal_y_use.get("ok"))
                verified = bool(bounds_ok and calibrated_ok and consistent is not False and
                                color_match is not False)
                if not bounds_ok:
                    not_verified.append("%s.p%d:pixel_not_verified" % (sname, pi + 1))
                elif not calibrated_ok:
                    not_verified.append("%s.p%d:axis_calibration_incomplete" % (sname, pi + 1))
                if not verified:
                    reading_state = "cannot_determine"
                    if bounds_ok and calibrated_ok:
                        not_verified.append("%s.p%d:cannot_determine" % (sname, pi + 1))
                elif color_match is True and consistent is not False:
                    reading_state = "directly_readable"
                else:
                    reading_state = "reasonable_inference"
                err_x = p.get("error_x") if is_number(p.get("error_x")) else None
                err_y = p.get("error_y") if is_number(p.get("error_y")) else None
                x_range = ([round(x - err_x, 6), round(x + err_x, 6)]
                           if (is_number(x) and err_x is not None) else None)
                y_range = ([round(y - err_y, 6), round(y + err_y, 6)]
                           if (is_number(y) and err_y is not None) else None)
                reading_path = ("%s#pixel(%s,%s) -> x[%s scale] ticks->value -> y[%s scale] ticks->value"
                                % (img_rel, px_x, px_y, axes_out["x"].get("scale"),
                                   y_ax_out.get("scale")))
                pts_out.append({
                    "point_id": "%s.P%d" % (re.sub(r"[^A-Za-z0-9_]+", "_", sname)[:24] or ("S%d" % (si + 1)), pi + 1),
                    "pixel": [px_x, px_y],
                    "x": round(x, 6) if is_number(x) else None,
                    "y": round(y, 6) if is_number(y) else None,
                    "x_calibrated": round(xcal, 6) if xcal is not None else None,
                    "y_calibrated": round(ycal, 6) if ycal is not None else None,
                    "x_claimed": x_claim,
                    "y_claimed": y_claim,
                    "x_unit": x_unit, "y_unit": y_unit,
                    "x_precision": x_precision, "y_precision": y_precision,
                    "error_y": err_y, "error_x": err_x,
                    "error_range": {"x": x_range, "y": y_range},
                    "x_error_range": x_range, "y_error_range": y_range,
                    "reading_state": reading_state,
                    "reading_state_label": {
                        "directly_readable": "图中直接可读",
                        "reasonable_inference": "合理推断",
                        "cannot_determine": "无法确定",
                    }[reading_state],
                    "reading_path": reading_path,
                    "label": p.get("label"),
                    "calibrated": calibrated_ok and bounds_ok,
                    "calibration_consistent": consistent,
                    "pixel_color_match": color_match,
                    "verified": verified,
                    "value_source": ("reported" if x_claim is not None and y_claim is not None
                                     else "calibrated_from_pixel" if calibrated_ok else "reported_only"),
                    "locator": {"type": "pixel", "image": img_rel, "pixel": [px_x, px_y],
                                "method": "visual_reading+axis_calibration",
                                "y_axis": y_axis},
                })
            series_out.append({
                "name": sname, "color": color, "marker": s.get("marker"),
                "unit": s.get("unit"), "axis": y_axis, "points": pts_out,
            })
        status = "ok" if (cal_x.get("ok") and cal_y.get("ok") and not warnings) else "partial"

    state_counts = {"directly_readable": 0, "reasonable_inference": 0, "cannot_determine": 0}
    for s in series_out:
        for p in s.get("points") or []:
            st = p.get("reading_state")
            if st in state_counts:
                state_counts[st] += 1
    chart = {
        "case_id": inventory.get("case_id"),
        "image": facts,
        "readable": readable,
        "unreadable": unreadable,
        "chart_type": reading.get("chart_type") or "unknown",
        "source": reading.get("source") or {},
        "axis_type": axis_type,
        "axis_types": axis_types,
        "axes": axes_out,
        "calibration_record": {
            name: {"scale": axes_out[name].get("scale"),
                   "ticks": axes_out[name].get("ticks"),
                   "calibration": axes_out[name].get("calibration"),
                   "tick_start": axes_out[name].get("tick_start"),
                   "tick_interval": axes_out[name].get("tick_interval"),
                   "unit_magnitude": axes_out[name].get("unit_magnitude")}
            for name in axes_out
        },
        "series": series_out,
        "reading_states": state_counts,
        "three_state_labels": {
            "directly_readable": "图中直接可读",
            "reasonable_inference": "合理推断",
            "cannot_determine": "无法确定",
        },
        "other_images": [i for i in images if i.get("path") != img_rel],
        "not_verified": not_verified,
        "warnings": warnings,
        "notes": reading.get("notes"),
        "status": status,
    }
    C.write_json(os.path.join(work, "chart.json"), chart)
    contract = R.build_contract(inventory, chart, BASE_DIR)
    C.write_json(os.path.join(work, "rubric_contract.json"), contract)
    T.append(work, "extract", "ok", "chart_extract.py",
             outputs=["chart.json", "rubric_contract.json"],
             evidence_locator="work:chart.json#series",
             command="python scripts/chart_extract.py --work %s" % work,
             rerun_reading="status=%s series=%d points=%d" % (
                 status, len(series_out), sum(len(s["points"]) for s in series_out)),
             extra={"n_points": sum(len(s["points"]) for s in series_out)})
    print("chart_extract: status=%s readable=%s series=%d points=%d warnings=%d" % (
        status, readable, len(series_out), sum(len(s["points"]) for s in series_out), len(warnings)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
