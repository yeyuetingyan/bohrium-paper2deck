#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for chartparse: good chart + unreadable bad image, reverse injections,
code mutation, and package hygiene."""
from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

sys.dont_write_bytecode = True
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(PKG, "scripts")
PY = sys.executable
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


def jload(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def jsave(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def run(script, *args, cwd=None):
    return subprocess.run([PY, "-B", script] + [str(a) for a in args],
                          cwd=cwd, env=ENV, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def save_png(path, w, h, pixel_fn):
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            r, g, b = pixel_fn(x, y)
            row += bytes((r, g, b))
        rows.append(bytes(row))
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(typ, data):
        return struct.pack(">I", len(data)) + typ + data + struct.pack(
            ">I", zlib.crc32(typ + data) & 0xffffffff)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(png)


def good_chart():
    RED = (220, 50, 47)
    BLUE = (40, 90, 200)
    BLACK = (20, 20, 20)

    def px(x, y):
        if y in (40, 280) and 60 <= x <= 440:
            return BLACK
        if x in (60, 440) and 40 <= y <= 280:
            return BLACK
        for (cx, cy), col in [((140, 200), RED), ((260, 140), RED), ((380, 80), RED),
                              ((140, 240), BLUE), ((260, 200), BLUE), ((380, 160), BLUE)]:
            if (x - cx) ** 2 + (y - cy) ** 2 <= 25:
                return col
        return (255, 255, 255)
    return px


def bad_chart():
    def px(x, y):
        if x == 0 or y == 0 or x == 39 or y == 39:
            return (10, 10, 10)
        if (x - 20) ** 2 + (y - 20) ** 2 <= 9:
            return (200, 30, 30)
        return (255, 255, 255)
    return px


def make_good_input(inp):
    os.makedirs(inp, exist_ok=True)
    jsave(os.path.join(inp, "case.json"), {
        "case_id": "selftest-chart-001",
        "task": "解析图为可复算数据并保留来源",
        "output_contract": ["case_id", "status", "figures", "tables", "evidence",
                            "not_verified", "uncertainty", "checks", "report", "lens_field"],
    })
    open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write(
        "# 任务\n读取 true_chart.png，给出轴、系列点位与原表数据。\n")
    open(os.path.join(inp, "paper.md"), "w", encoding="utf-8").write(
        "# Synthetic paper\n\nFigure 1 on page 3.\n")
    save_png(os.path.join(inp, "true_chart.png"), 480, 320, good_chart())
    open(os.path.join(inp, "table1.csv"), "w", encoding="utf-8", newline="\n").write(
        "sample,group,value\nA,red,10.5\nB,red,20.5\nC,blue,7.2\n")
    jsave(os.path.join(inp, "reading.json"), {
        "image": "true_chart.png",
        "chart_type": "scatter_with_errorbars",
        "source": {"paper": "paper.md", "page": 3, "figure": "Figure 1",
                   "caption": "Synthetic line/scatter chart"},
        "axes": {
            "x": {"label": "Time", "unit": "s", "scale": "linear",
                  "ticks": [{"pixel": 60, "value": 0}, {"pixel": 440, "value": 10}]},
            "y": {"label": "Signal", "unit": "mV", "scale": "linear",
                  "ticks": [{"pixel": 280, "value": 0}, {"pixel": 40, "value": 100}]},
        },
        "series": [
            {"name": "red", "color": "#dc322f", "marker": "o", "points": [
                {"pixel": [140, 200], "error_y": 3.0, "label": "t1"},
                {"pixel": [260, 140], "error_y": 2.5, "label": "t2"},
                {"pixel": [380, 80], "error_y": 2.0, "label": "t3"}]},
            {"name": "blue", "color": "#285ac8", "marker": "s", "points": [
                {"pixel": [140, 240], "error_y": 2.0, "label": "b1"},
                {"pixel": [260, 200], "error_y": 2.0, "label": "b2"},
                {"pixel": [380, 160], "error_y": 2.0, "label": "b3"}]},
        ],
        "unreadable": False,
        "notes": "synthetic test chart",
    })
    return inp


def make_bad_input(inp):
    os.makedirs(inp, exist_ok=True)
    jsave(os.path.join(inp, "case.json"), {"case_id": "selftest-chart-bad"})
    open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write("# 任务\n读取 bad_chart.png。\n")
    save_png(os.path.join(inp, "bad_chart.png"), 40, 40, bad_chart())
    open(os.path.join(inp, "corrupt_scan.png"), "wb").write(b"this is not a png image")
    return inp


def main():
    failures, checks = [], []

    def check(name, cond, detail=""):
        checks.append(name)
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(detail)) if detail and not cond else ""))
        if not cond:
            failures.append((name, detail))

    with tempfile.TemporaryDirectory(prefix="chartparse-selftest-") as td:
        good = make_good_input(os.path.join(td, "good"))
        gwork, gout = os.path.join(td, "gwork"), os.path.join(td, "gout")
        for script, args in [
            ("chart_prep.py", ["--input", good, "--work", gwork]),
            ("chart_extract.py", ["--work", gwork]),
            ("chart_check.py", ["--work", gwork]),
            ("chart_assemble.py", ["--input", good, "--work", gwork, "--out", gout]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            check("good_%s_rc0" % script, p.returncode == 0, p.stdout[-300:] + p.stderr[-300:])
        inv = jload(os.path.join(gwork, "inventory.json"))
        chart = jload(os.path.join(gwork, "chart.json"))
        result = jload(os.path.join(gout, "result.json"))
        check("good_image_readable", inv["images"][0]["readable"] and
              inv["images"][0]["width"] == 480 and inv["images"][0]["height"] == 320,
              inv["images"][0])
        check("good_chart_status_ok", chart["status"] == "ok", chart.get("warnings"))
        red = [s for s in chart["series"] if s["name"] == "red"][0]
        p1 = red["points"][0]
        check("good_point_calibrated", abs(p1["x"] - 2.105263) < 0.02 and
              abs(p1["y"] - 33.333333) < 0.05 and p1["verified"],
              p1)
        check("good_result_ok_and_contract",
              result["status"] == "ok" and result["case_id"] == "selftest-chart-001" and
              "lens_field" in result and result["contract"]["unresolved"] == ["lens_field"],
              result.get("contract"))
        check("good_table_parsed", len(inv["tables"]) == 1 and
              inv["tables"][0]["n_rows"] == 3 and inv["tables"][0]["columns"] == ["sample", "group", "value"],
              inv["tables"])
        check("good_report_source_and_axis",
              "Figure 1" in open(os.path.join(gout, "report.md"), encoding="utf-8").read() and
              "Time" in open(os.path.join(gout, "report.md"), encoding="utf-8").read())
        csv_path = os.path.join(gout, "data.csv")
        csv_text = open(csv_path, encoding="utf-8").read() if os.path.exists(csv_path) else ""
        ax_x = (chart.get("axes") or {}).get("x") or {}
        ax_y = (chart.get("axes") or {}).get("y") or {}
        sys.path.insert(0, SCRIPTS)
        import chart_extract as X  # local import for unit-magnitude regression
        um_min, um_ppm = X.unit_magnitude("min"), X.unit_magnitude("ppm")
        um_ug, um_mv = X.unit_magnitude("µg/L"), X.unit_magnitude("mV")
        check("unit_magnitude_base_units_and_prefixes",
              um_min.get("prefix") is None and um_min.get("base_unit") == "min" and
              um_min.get("exponent") == 0 and um_ppm.get("base_unit") == "ppm" and
              um_ppm.get("exponent") == 0 and um_ug.get("prefix") == "µ" and
              um_ug.get("exponent") == -6 and um_ug.get("base_unit") == "g/L" and
              um_mv.get("prefix") == "m" and um_mv.get("exponent") == -3 and
              um_mv.get("base_unit") == "V",
              (um_min, um_ppm, um_ug, um_mv))
        check("official_units_precision_error_three_state",              chart.get("axis_type") == "linear" and
              ax_x.get("tick_start") == 0.0 and ax_x.get("tick_interval") == 10.0 and
              ax_x.get("unit_magnitude", {}).get("printed") == "s" and
              ax_y.get("unit_magnitude", {}).get("printed") == "mV" and
              ax_y.get("unit_magnitude", {}).get("exponent") == -3 and
              p1.get("x_unit") == "s" and p1.get("y_unit") == "mV" and
              p1.get("reading_state") == "directly_readable" and
              bool(p1.get("reading_path")) and
              isinstance(p1.get("x_precision"), (int, float)) and
              isinstance(p1.get("y_precision"), (int, float)) and
              isinstance(p1.get("y_error_range"), list) and len(p1["y_error_range"]) == 2 and
              len(result.get("structured_data") or []) == 6 and
              result["summary"].get("n_directly_readable") == 6 and
              "reading_state" in csv_text and "x_error_range" in csv_text and
              "data.csv" in (result.get("output_files") or []),
              {"axes": chart.get("axes"), "p1": p1, "summary": result.get("summary"),
               "csv_exists": os.path.exists(csv_path)})
        sc = result.get("scoring_contract") or {}
        sc_fields = sc.get("fields") or {}
        required_terms = ["任务完成度", "结果正确性", "结果完整性", "结果可核验性",
                          "质量增益", "效率增益", "增益可验证性",
                          "新增能力", "方法改进", "创新证据",
                          "调用与易用性", "运行稳定性", "异常处理",
                          "文档完整性", "资源可复用性", "分享推广价值",
                          "公开作品链接"]
        check("scoring_contract_exact_chinese_fields",
              all(t in sc_fields for t in required_terms) and
              all((sc_fields.get(t) or {}).get("value") is not None and
                  (sc_fields.get(t) or {}).get("evidence_locator") and
                  (sc_fields.get(t) or {}).get("assertion") for t in required_terms),
              sorted(sc_fields.keys()))
        tr = result.get("trace") or {}
        check("trace_steps_map_to_artifacts",
              [s.get("step") for s in tr.get("steps") or []] == ["prep", "extract", "check", "assemble"] and
              all(s.get("outputs") and s.get("evidence_locator") for s in tr.get("steps") or []) and
              "trace.jsonl" in (result.get("output_files") or []),
              tr.get("steps"))

        bad = make_bad_input(os.path.join(td, "bad"))
        bwork, bout = os.path.join(td, "bwork"), os.path.join(td, "bout")
        jsave(os.path.join(bad, "reading.json"), {
            "image": "bad_chart.png", "chart_type": "unknown", "unreadable": True,
            "axes": {}, "series": [],
            "source": {"paper": "paper.md", "page": None, "caption": None},
        })
        for script, args in [
            ("chart_prep.py", ["--input", bad, "--work", bwork]),
            ("chart_extract.py", ["--work", bwork]),
            ("chart_check.py", ["--work", bwork]),
            ("chart_assemble.py", ["--input", bad, "--work", bwork, "--out", bout]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            check("bad_%s_rc0" % script, p.returncode == 0, p.stdout[-300:] + p.stderr[-300:])
        bchart = jload(os.path.join(bwork, "chart.json"))
        bres = jload(os.path.join(bout, "result.json"))
        check("bad_image_named_unreadable",
              bchart["readable"] is False and
              bchart["unreadable"]["image"] == "bad_chart.png" and
              any("too_small" in x for x in bchart["unreadable"]["reasons"]),
              bchart.get("unreadable"))
        check("bad_no_fabricated_points", bchart["series"] == [] and bres["status"] == "blocked",
              (bchart["series"], bres["status"]))
        check("bad_named_in_report_and_not_verified",
              "bad_chart.png" in open(os.path.join(bout, "report.md"), encoding="utf-8").read() and
              any("bad_chart.png" in x for x in bres["not_verified"]),
              bres.get("not_verified"))
        corrupt = [i for i in jload(os.path.join(bwork, "inventory.json"))["images"]
                   if i["path"] == "corrupt_scan.png"][0]
        check("corrupt_image_decode_failed_named_in_report",
              corrupt["readable"] is False and any(x.startswith("decode_failed") for x in corrupt["issues"]) and
              "corrupt_scan.png" in open(os.path.join(bout, "report.md"), encoding="utf-8").read() and
              any("corrupt_scan.png" in str(x) for x in bres.get("uncertainty", {}).get("unreadable_images", [])),
              corrupt)

        # No reading.json: must not crash; chart_check passes partial state with axes=None.
        noread_in = os.path.join(td, "good_noread")
        shutil.copytree(good, noread_in)
        os.remove(os.path.join(noread_in, "reading.json"))
        nwork, nout = os.path.join(td, "nwork"), os.path.join(td, "nout")
        ok_steps = True
        detail = ""
        for script, args in [
            ("chart_prep.py", ["--input", noread_in, "--work", nwork]),
            ("chart_extract.py", ["--work", nwork]),
            ("chart_check.py", ["--work", nwork]),
            ("chart_assemble.py", ["--input", noread_in, "--work", nwork, "--out", nout]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            if p.returncode != 0:
                ok_steps = False
                detail += "%s rc=%s %s" % (script, p.returncode, (p.stdout + p.stderr)[-200:])
        nres = jload(os.path.join(nout, "result.json")) if os.path.exists(os.path.join(nout, "result.json")) else {}
        nchart = jload(os.path.join(nwork, "chart.json")) if os.path.exists(os.path.join(nwork, "chart.json")) else {}
        check("no_reading_partial_without_crash",
              ok_steps and nchart.get("axes") is None and nres.get("status") == "partial" and
              any("reading.json" in x for x in nres.get("not_verified", [])),
              (ok_steps, detail, nchart.get("axes"), nres.get("status")))

        # Negative injection 1: corrupt a claimed x value in good chart.json
        b1 = os.path.join(td, "bad_cal")
        shutil.copytree(gwork, b1)
        c1 = jload(os.path.join(b1, "chart.json"))
        c1["series"][0]["points"][0]["x_claimed"] = 20.0
        c1["series"][0]["points"][0]["x"] = 20.0
        jsave(os.path.join(b1, "chart.json"), c1)
        p = run(os.path.join(SCRIPTS, "chart_check.py"), "--work", b1)
        out = p.stdout + p.stderr
        check("neg_corrupted_calibration_caught",
              p.returncode != 0 and "x_claim_out_of_tolerance" in out and "red" in out,
              "rc=%s out=%s" % (p.returncode, out[-400:]))
        # Real failure -> recovery: restore the two fields and rerun the same check.
        c1["series"][0]["points"][0]["x_claimed"] = 2.105263
        c1["series"][0]["points"][0]["x"] = 2.105263
        jsave(os.path.join(b1, "chart.json"), c1)
        p_fix = run(os.path.join(SCRIPTS, "chart_check.py"), "--work", b1)
        p_asm = run(os.path.join(SCRIPTS, "chart_assemble.py"), "--input", good,
                    "--work", b1, "--out", os.path.join(td, "bout_fix"))
        fix_res = jload(os.path.join(td, "bout_fix", "result.json")) if p_asm.returncode == 0 else {}
        recs = (fix_res.get("trace") or {}).get("recoveries") or []
        check("failure_then_recovery_recorded",
              p.returncode != 0 and p_fix.returncode == 0 and p_asm.returncode == 0 and
              any(r.get("step") == "check" and "x_claim_out_of_tolerance" in str(r.get("raw_error")) and
                  r.get("fix") and r.get("rerun_reading") for r in recs),
              {"fail_rc": p.returncode, "fix_rc": p_fix.returncode, "asm_rc": p_asm.returncode,
               "recoveries": recs})

        # Negative injection: remove one rubric field from the contract; check must name it.
        b_rub = os.path.join(td, "bad_rubric")
        shutil.copytree(gwork, b_rub)
        rc_rub = jload(os.path.join(b_rub, "rubric_contract.json"))
        rc_rub["fields"].pop("结果可核验性", None)
        jsave(os.path.join(b_rub, "rubric_contract.json"), rc_rub)
        p_rub = run(os.path.join(SCRIPTS, "chart_check.py"), "--work", b_rub)
        out_rub = p_rub.stdout + p_rub.stderr
        check("neg_missing_scoring_field_named",
              p_rub.returncode != 0 and "scoring_contract_fields" in out_rub and "结果可核验性" in out_rub,
              "rc=%s out=%s" % (p_rub.returncode, out_rub[-400:]))

        # Negative injection 2: add a fabricated point on the unreadable image
        b2 = os.path.join(td, "bad_fake")
        shutil.copytree(bwork, b2)
        c2 = jload(os.path.join(b2, "chart.json"))
        c2["series"] = [{"name": "fake", "points": [{
            "point_id": "fake.P1", "pixel": [10, 10], "x": 1.0, "y": 2.0,
            "verified": True, "locator": {"type": "pixel", "image": "bad_chart.png",
                                           "pixel": [10, 10], "method": "fake"}}]}]
        jsave(os.path.join(b2, "chart.json"), c2)
        p = run(os.path.join(SCRIPTS, "chart_check.py"), "--work", b2)
        out = p.stdout + p.stderr
        check("neg_fabricated_point_on_bad_image_caught",
              p.returncode != 0 and "unreadable_has_no_fabricated_points" in out and "bad_chart.png" in out,
              "rc=%s out=%s" % (p.returncode, out[-400:]))

        # Negative injection 3: tamper only the reported x/y, keeping pixel/calibrated/claimed intact.
        b3 = os.path.join(td, "bad_reported")
        shutil.copytree(gwork, b3)
        c3 = jload(os.path.join(b3, "chart.json"))
        c3["series"][0]["points"][0]["x"] = 999.0
        jsave(os.path.join(b3, "chart.json"), c3)
        p = run(os.path.join(SCRIPTS, "chart_check.py"), "--work", b3)
        out = p.stdout + p.stderr
        check("neg_reported_xy_tamper_caught",
              p.returncode != 0 and "x_reported_value_out_of_tolerance" in out and "red" in out,
              "rc=%s out=%s" % (p.returncode, out[-400:]))

        # Mutation test: lower MIN_WIDTH/MIN_HEIGHT in a temp copy; tiny bad image
        # becomes readable, so the normal "bad must be unreadable" assertion would fail.
        mut_pkg = os.path.join(td, "mut_pkg")
        shutil.copytree(PKG, mut_pkg)
        ppath = os.path.join(mut_pkg, "scripts", "chart_prep.py")
        src = open(ppath, encoding="utf-8").read()
        src = src.replace("MIN_WIDTH = 160", "MIN_WIDTH = 1").replace("MIN_HEIGHT = 120", "MIN_HEIGHT = 1")
        open(ppath, "w", encoding="utf-8", newline="\n").write(src)
        mwork = os.path.join(td, "mwork")
        p = run(os.path.join(mut_pkg, "scripts", "chart_prep.py"), "--input", bad, "--work", mwork)
        minv = jload(os.path.join(mwork, "inventory.json"))
        check("mutation_min_dims_flips_bad_to_readable",
              p.returncode == 0 and minv["images"][0]["readable"] is True,
              "mutant readable=%s issues=%s" % (minv["images"][0]["readable"], minv["images"][0]["issues"]))

        # Package hygiene
        files, total, maxf, bad_ext, pycache, symlinks = [], 0, (None, 0), [], [], []
        for dp, dn, fn in os.walk(PKG):
            if "__pycache__" in dn:
                pycache.append(dp)
            for f in fn:
                pth = os.path.join(dp, f)
                rel = os.path.relpath(pth, PKG).replace("\\", "/")
                files.append(rel)
                sz = os.path.getsize(pth)
                total += sz
                if sz > maxf[1]:
                    maxf = (rel, sz)
                if os.path.islink(pth):
                    symlinks.append(rel)
                if os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp",
                                                      ".bmp", ".tif", ".tiff", ".pdf", ".pptx",
                                                      ".docx", ".xlsx", ".pyc", ".zip"):
                    bad_ext.append(rel)
        check("pkg_count_le_50", len(files) <= 50, len(files))
        check("pkg_total_le_2mb", total <= 2 * 1024 * 1024, total)
        check("pkg_single_le_500kb", maxf[1] <= 500 * 1024, maxf)
        check("pkg_text_only_no_pycache", not bad_ext and not pycache and not symlinks,
              (bad_ext, pycache, symlinks))

    print("\n%d/%d checks passed%s" % (
        len(checks) - len(failures), len(checks),
        "" if not failures else " :: FAILED=" + ", ".join(x[0] for x in failures)))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
