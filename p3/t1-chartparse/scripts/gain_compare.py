#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproducible base-vs-Skill comparison for T1 (chartparse).

The "base" side is a deterministic no-Skill baseline (raw pixels/10, no axis
calibration, no provenance/units/error ranges, no readability checks). It is a
local, reproducible control, not a leaderboard/LLM score. Both sides receive
the same input files and Python standard-library permissions.

Usage (from package root):
  python -B scripts/gain_compare.py --out-dir evidence-gain
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(PKG, "scripts")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


def load(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def tiny_png(path, w, h):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\x00" + bytes([250, 250, 250]) * w for _ in range(h))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def linear(ticks, pixel):
    t0, t1 = ticks[0], ticks[1]
    return float(t0["value"]) + (float(pixel) - float(t0["pixel"])) * (
        float(t1["value"]) - float(t0["value"])) / (float(t1["pixel"]) - float(t0["pixel"]))


def baseline(reading):
    """No-Skill baseline: raw pixel/10 values, no calibration/provenance/units."""
    out = {"case_id": "minimal-chart-demo", "status": "ok",
           "axes": {k: {"label": v.get("label"), "unit": v.get("unit"), "scale": v.get("scale")}
                    for k, v in (reading.get("axes") or {}).items()},
           "images_assumed_readable": ["minimal_chart.png", "bad_chart.png"],
           "bad_images_assumed_readable": ["bad_chart.png"],
           "unreadable_images": [], "points": []}
    for s in reading.get("series") or []:
        for p in s.get("points") or []:
            out["points"].append({"pixel": p.get("pixel"),
                                  "x": round(p["pixel"][0] / 10.0, 6),
                                  "y": round(p["pixel"][1] / 10.0, 6),
                                  "error_y": p.get("error_y")})
    return out


def has_path(obj, path):
    cur = obj
    for key in path.split("."):
        if not isinstance(cur, dict) or key not in cur:
            return False
        cur = cur[key]
    return cur is not None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(PKG, "evidence-gain"))
    args = ap.parse_args()
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="t1-gain-") as td:
        inp, work, out = os.path.join(td, "input"), os.path.join(td, "work"), os.path.join(td, "out")
        os.makedirs(inp); os.makedirs(work); os.makedirs(out)
        minimal = os.path.join(PKG, "examples", "minimal")
        for name in ("case.json", "task.md", "table1.csv", "reading.json"):
            shutil.copyfile(os.path.join(minimal, name), os.path.join(inp, name))
        subprocess.run([sys.executable, "-B", os.path.join(minimal, "make_minimal_png.py"),
                        "--out", os.path.join(inp, "minimal_chart.png")],
                       check=True, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=ENV)
        tiny_png(os.path.join(inp, "bad_chart.png"), 40, 40)
        shutil.copyfile(os.path.join(inp, "reading.json"), os.path.join(work, "reading.json"))
        reading = load(os.path.join(inp, "reading.json"))
        # baseline timing
        tb = time.perf_counter()
        base_out = baseline(reading)
        base_seconds = round(time.perf_counter() - tb, 4)
        # Skill pipeline timing
        ts = time.perf_counter()
        logs = {}
        for script, argv in [
            ("chart_prep.py", ["--input", inp, "--work", work]),
            ("chart_extract.py", ["--work", work]),
            ("chart_check.py", ["--work", work]),
            ("chart_assemble.py", ["--input", inp, "--work", work, "--out", out]),
        ]:
            p = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, script)] + argv,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=ENV)
            logs[script] = p.returncode
            if p.returncode != 0:
                raise SystemExit("skill pipeline failed %s: %s %s" % (script, p.stdout, p.stderr))
        skill_seconds = round(time.perf_counter() - ts, 4)
        result = load(os.path.join(out, "result.json"))
        # ground truth from axis ticks (same input, independent arithmetic)
        ax = reading["axes"]
        expected = []
        for s in reading["series"]:
            for p in s["points"]:
                expected.append({"x": linear(ax["x"]["ticks"], p["pixel"][0]),
                                 "y": linear(ax["y"]["ticks"], p["pixel"][1])})
        # metrics helpers
        req_fields = ["axis_type", "axes.x.tick_start", "axes.x.tick_interval",
                      "axes.y.unit_magnitude", "axes.x.unit_magnitude"]
        point_fields = ["x_unit", "y_unit", "x_precision", "y_precision",
                        "x_error_range", "y_error_range", "reading_state", "reading_path"]
        n_req = len(req_fields) + len(point_fields) * len(expected)
        skill_rows = result.get("structured_data") or []
        base_pts = base_out["points"]

        def required_present(obj, rows):
            n = sum(1 for f in req_fields if has_path(obj, f))
            for r in rows:
                n += sum(1 for f in point_fields if f in r)
            return n

        base_present = required_present(base_out, base_pts)
        skill_present = required_present(result, skill_rows)

        def correct_points(rows):
            n = 0
            for i, exp in enumerate(expected):
                if i < len(rows) and isinstance(rows[i].get("x"), (int, float)) and isinstance(rows[i].get("y"), (int, float)):
                    if abs(rows[i]["x"] - exp["x"]) <= 0.05 and abs(rows[i]["y"] - exp["y"]) <= 0.1:
                        n += 1
            return n

        base_correct = correct_points(base_pts)
        skill_correct = correct_points(skill_rows)
        unreadable = set(result.get("uncertainty", {}).get("unreadable_images") or [])
        skill_unreadable_flagged = 1 if any("bad_chart.png" in str(x) for x in unreadable) else 0
        base_unreadable_flagged = 1 if any(
            "bad_chart.png" in str(x) for x in base_out.get("unreadable_images", [])) else 0
        base_false_readable = sum(1 for x in base_out.get("bad_images_assumed_readable", [])
                                  if "bad_chart.png" in str(x))
        skill_false_readable = 0 if skill_unreadable_flagged else 1
        base_missing = n_req - base_present
        skill_missing = n_req - skill_present
        base_wrong = len(expected) - base_correct
        skill_wrong = len(expected) - skill_correct
        base_missed_unreadable = 1 - base_unreadable_flagged
        skill_missed_unreadable = 1 - skill_unreadable_flagged
        base_rework = base_missing + base_wrong + base_missed_unreadable + base_false_readable
        skill_rework = skill_missing + skill_wrong + skill_missed_unreadable + skill_false_readable
        gain = {
            "case": "T1 chartparse",
            "baseline_definition": "deterministic no-Skill baseline: raw pixel/10 values; no axis calibration, provenance, units, error ranges, readability check; no LLM/leaderboard claim",
            "fixture": "examples/minimal + generated minimal_chart.png + synthetic 40x40 bad_chart.png in a temporary directory",
            "inputs_shared": ["case.json", "task.md", "table1.csv", "reading.json", "minimal_chart.png", "bad_chart.png"],
            "quality": {
                "required_official_fields_present": {"base": base_present, "skill": skill_present, "total": n_req},
                "task_completion": {"base": round(base_present / n_req, 4), "skill": round(skill_present / n_req, 4)},
                "value_recall": {"base": round(base_correct / len(expected), 4),
                                 "skill": round(skill_correct / len(expected), 4),
                                 "correct_points": {"base": base_correct, "skill": skill_correct, "total": len(expected)}},
                "unreadable_recall": {"base": base_unreadable_flagged, "skill": skill_unreadable_flagged, "total_bad_images": 1},
                "false_readable_bad_images": {"base": base_false_readable, "skill": skill_false_readable},
            },
            "efficiency": {
                "wall_seconds": {"base": base_seconds, "skill": skill_seconds},
                "manual_rework_items": {"base": base_rework, "skill": skill_rework},
                "needed_rerun_rounds": {"base": 0 if base_rework == 0 else 1, "skill": 0 if skill_rework == 0 else 1},
                "pipeline_scripts_run": 4,
            },
            "net_gain": {
                "task_completion_pp": round((skill_present - base_present) / n_req * 100, 1),
                "value_recall_pp": round((skill_correct - base_correct) / len(expected) * 100, 1),
                "unreadable_recall_pp": round((skill_unreadable_flagged - base_unreadable_flagged) * 100, 1),
                "manual_rework_items_reduced": base_rework - skill_rework,
                "needed_rerun_rounds_reduced": (0 if base_rework == 0 else 1) - (0 if skill_rework == 0 else 1),
                "wall_seconds_added": round(skill_seconds - base_seconds, 4),
            },
            "raw_outputs": {"baseline": "t1-base.json", "skill": "t1-skill.json", "pipeline_logs": logs},
            "reproduce_command": "python -B scripts/gain_compare.py --out-dir evidence-gain",
        }
    save(os.path.join(args.out_dir, "t1-base.json"), base_out)
    # store compact raw skill evidence (no large input bytes)
    save(os.path.join(args.out_dir, "t1-skill.json"), {
        "status": result.get("status"), "axis_type": result.get("axis_type"),
        "axes": result.get("axes"), "structured_data": result.get("structured_data"),
        "reading_states": result.get("reading_states"),
        "summary": result.get("summary"), "not_verified": result.get("not_verified"),
        "unreadable_images": result.get("uncertainty", {}).get("unreadable_images"),
        "checks": result.get("checks"),
    })
    save(os.path.join(args.out_dir, "t1-gain.json"), gain)
    print(json.dumps(gain["net_gain"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
