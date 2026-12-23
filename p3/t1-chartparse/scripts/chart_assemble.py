#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4: assemble result.json, evidence/report and run the final contract mirror."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import trace_log as T  # noqa: E402


def fmt(v):
    if isinstance(v, float):
        return ("%.6g" % v)
    return str(v)


def structured_rows(chart):
    rows = []
    src = chart.get("source") or {}
    for sr in chart.get("series") or []:
        for p in sr.get("points") or []:
            rows.append({
                "series": sr.get("name"), "point_id": p.get("point_id"),
                "x": p.get("x"), "x_unit": p.get("x_unit"),
                "y": p.get("y"), "y_unit": p.get("y_unit"),
                "error_x": p.get("error_x"), "error_y": p.get("error_y"),
                "x_error_range": p.get("x_error_range"),
                "y_error_range": p.get("y_error_range"),
                "x_precision": p.get("x_precision"),
                "y_precision": p.get("y_precision"),
                "reading_state": p.get("reading_state"),
                "reading_state_label": p.get("reading_state_label"),
                "reading_path": p.get("reading_path"),
                "pixel_x": (p.get("pixel") or [None, None])[0],
                "pixel_y": (p.get("pixel") or [None, None])[1],
                "verified": p.get("verified"),
                "source_page": src.get("page"), "caption": src.get("caption"),
                "locator": p.get("locator"),
            })
    return rows


def write_data_csv(path, rows):
    fields = ["series", "point_id", "x", "x_unit", "y", "y_unit",
              "error_x", "error_y", "x_error_range", "y_error_range",
              "x_precision", "y_precision", "reading_state",
              "reading_state_label", "reading_path", "pixel_x", "pixel_y",
              "verified", "source_page", "caption"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for row in rows:
            r = dict(row)
            for k in ("x_error_range", "y_error_range"):
                r[k] = ("[%s, %s]" % tuple(r[k])) if isinstance(r.get(k), list) and len(r[k]) == 2 else ""
            w.writerow(r)


def make_report(result, inventory, chart):
    lines = []
    lines.append("# 科研图表解析报告")
    lines.append("")
    lines.append("- case_id：`%s`" % result.get("case_id"))
    lines.append("- 状态：`%s`" % result.get("status"))
    s = result.get("summary") or {}
    lines.append("- 输入：%d 张图（可读 %d），%d 张原表（%d 行），%d 个 series / %d 个点" % (
        s.get("n_images", 0), s.get("n_readable_images", 0), s.get("n_tables", 0),
        s.get("n_table_rows", s.get("total_table_rows", 0)),
        s.get("n_series", 0), s.get("n_points", 0)))
    src = chart.get("source") or {}
    lines.append("- 图件来源：paper=%s，page=%s，figure=%s，caption=%s" % (
        src.get("paper"), src.get("page"), src.get("figure"), src.get("caption")))
    at = chart.get("axis_types") or {}
    lines.append("- 坐标轴类型：`%s`（x=%s，y=%s，y2=%s，dual_axis=%s）" % (
        chart.get("axis_type"), at.get("x"), at.get("y"), at.get("y2"), at.get("dual_axis")))
    lines.append("")
    lines.append("## 1. 图件与可读性")
    lines.append("")
    for img in inventory.get("images") or []:
        w = img.get("width")
        h = img.get("height")
        lines.append("- `%s`：%sx%s，sha256=`%s`，readable=%s%s" % (
            img.get("path"), w if w is not None else "?", h if h is not None else "?",
            (img.get("sha256") or "")[:16], img.get("readable"),
            ("；issues=" + ", ".join(img.get("issues") or [])) if img.get("issues") else ""))
    unreadable = chart.get("unreadable") or {}
    if unreadable.get("image") and unreadable.get("image") not in [i.get("path") for i in inventory.get("images") or []]:
        lines.append("- `%s`：readable=False；issues=%s（reading 指向的图不在输入库存中/不可读）" % (
            unreadable.get("image"), ", ".join(unreadable.get("reasons") or [])))
    if not (inventory.get("images") or []):
        lines.append("- 未发现图像文件（已记入 not_verified/warnings，未凭空生成图）。")
    lines.append("")
    lines.append("## 2. 坐标轴与单位")
    lines.append("")
    axes = chart.get("axes") or {}
    if not axes:
        lines.append("- 未读取坐标轴：见 not_verified。")
    for name in [n for n in ("x", "y", "y2") if n in axes] + [n for n in axes if n not in ("x", "y", "y2")]:
        ax = axes.get(name) or {}
        cal = ax.get("calibration") or {}
        lines.append("- **%s 轴**：label=%s，unit=%s（%s），scale=%s，tick_start=%s，tick_interval=%s（%s），unit_magnitude=%s，precision=%s（%s），ticks=%s，calibration=%s" % (
            name, ax.get("label"), ax.get("unit"), ax.get("unit_status"), ax.get("scale"),
            ax.get("tick_start"), ax.get("tick_interval"), ax.get("interval_type"),
            ax.get("unit_magnitude"), ax.get("precision"), ax.get("precision_source"),
            ax.get("ticks") or [], "ok" if cal.get("ok") else str(cal.get("reason"))))
    lines.append("")
    lines.append("## 3. 系列与点位数据（可复算）")
    lines.append("")
    series = chart.get("series") or []
    if not series:
        lines.append("- 无可核验的 series/点位；见 not_verified 与 unreadable。")
    else:
        lines.append("| series | point | x (unit) | y (unit) | error_range_y | precision | state | pixel | verified |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for sr in series:
            for p in sr.get("points") or []:
                lines.append("| %s | %s | %s %s | %s %s | %s | x=%s, y=%s | %s | %s | %s |" % (
                    sr.get("name"), p.get("point_id"),
                    fmt(p.get("x")), p.get("x_unit") or "", fmt(p.get("y")), p.get("y_unit") or "",
                    p.get("y_error_range") if p.get("y_error_range") is not None else "-",
                    fmt(p.get("x_precision")), fmt(p.get("y_precision")),
                    p.get("reading_state"), p.get("pixel"), p.get("verified")))
        lines.append("")
        lines.append("- 三态计数：图中直接可读=%s，合理推断=%s，无法确定=%s；逐点 `reading_path` 见 `data.csv`/`result.json`。" % (
            (chart.get("reading_states") or {}).get("directly_readable", 0),
            (chart.get("reading_states") or {}).get("reasonable_inference", 0),
            (chart.get("reading_states") or {}).get("cannot_determine", 0)))
    lines.append("")
    lines.append("## 4. 原表清单")
    lines.append("")
    for t in inventory.get("tables") or []:
        lines.append("- `%s`（%s）：%d 行 × %d 列，columns=%s，sha256=`%s`%s" % (
            t.get("path"), t.get("format"), t.get("n_rows", 0), t.get("n_cols", 0),
            t.get("columns"), (t.get("sha256") or "")[:16],
            "；error=" + t.get("error") if t.get("error") else ""))
    if not (inventory.get("tables") or []):
        lines.append("- 未发现原表文件。")
    lines.append("")
    lines.append("## 5. 未验证项与边界")
    lines.append("")
    nv = result.get("not_verified") or []
    if nv:
        for x in nv:
            lines.append("- `%s`" % x)
    else:
        lines.append("- 无 not_verified 项；仍需人工抽查图像与单位。")
    for x in (result.get("uncertainty") or {}).get("limitations") or []:
        lines.append("- " + x)
    lines.append("")
    lines.append("## 6. 评分表字段对齐（逐字字段名 + 断言）")
    lines.append("")
    sc = result.get("scoring_contract") or {}
    for name, row in (sc.get("fields") or {}).items():
        lines.append("- **%s**（%s / %s 分）：value=%s；locator=`%s`；assertion=%s" % (
            name, row.get("dimension"), row.get("points"), fmt(row.get("value")),
            row.get("evidence_locator"), row.get("assertion")))
    lines.append("")
    lines.append("## 7. 执行轨迹与失败恢复")
    lines.append("")
    tr = result.get("trace") or {}
    for ev in tr.get("steps") or []:
        lines.append("- step=%s status=%s script=%s outputs=%s locator=`%s`" % (
            ev.get("step"), ev.get("status"), ev.get("script"),
            ",".join(ev.get("outputs") or []), ev.get("evidence_locator")))
    for ev in tr.get("recoveries") or []:
        lines.append("- recovered step=%s raw_error=`%s` fix=`%s` rerun=`%s`" % (
            ev.get("step"), ev.get("raw_error"), ev.get("fix"), ev.get("rerun_reading")))
    lines.append("")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    input_dir, work, out_dir = (os.path.abspath(args.input), os.path.abspath(args.work),
                                os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    inventory = C.read_json(os.path.join(work, "inventory.json"), default={})
    chart = C.read_json(os.path.join(work, "chart.json"), default={})
    checks = C.read_json(os.path.join(work, "checks.json"), default={})
    case = C.read_json(os.path.join(input_dir, "case.json"), default={})
    if not isinstance(case, dict):
        case = {}
    if not isinstance(inventory, dict) or not isinstance(chart, dict):
        print("chart_assemble: missing inventory/chart; run prep/extract/check first", file=sys.stderr)
        return 2
    warnings = list(inventory.get("warnings") or []) + list(chart.get("warnings") or [])
    if not chart.get("image"):
        warnings.append("chart_missing_run_chart_extract")
    nv = list(chart.get("not_verified") or [])
    # unreadable main/other images (including a reading.image that is absent from inventory)
    unreadable_paths = [i.get("path") for i in inventory.get("images") or [] if not i.get("readable")]
    if isinstance(chart.get("unreadable"), dict) and chart["unreadable"].get("image"):
        unreadable_paths.append(chart["unreadable"]["image"])
    for i in chart.get("other_images") or []:
        if not i.get("readable"):
            nv.append("image:%s:unreadable" % i.get("path"))
            unreadable_paths.append(i.get("path"))
    unreadable_paths = sorted(set(p for p in unreadable_paths if p))
    for t in inventory.get("tables") or []:
        if t.get("error"):
            nv.append("table:%s:unreadable" % t.get("path"))
    if not (inventory.get("images") or []):
        nv.append("no_image_found")
    if not (inventory.get("tables") or []):
        nv.append("no_original_table_found")
    src = chart.get("source") or {}
    if not src.get("page"):
        nv.append("source_page_not_reported")
    if not src.get("caption"):
        nv.append("figure_caption_not_reported")
    if not nv and not warnings:
        status = "ok"
    elif not chart.get("readable") or not inventory.get("summary", {}).get("n_readable_images"):
        status = "blocked" if not inventory.get("images") or not chart.get("readable") else "partial"
    else:
        status = "partial"
    checks_ok = bool(checks.get("checks")) and checks.get("status") == "pass" and not checks.get("hard_failures")
    if not checks_ok:
        if checks.get("hard_failures"):
            warnings.append("chart_check_hard_failures_present")
        elif not checks.get("checks"):
            warnings.append("checks_missing_run_chart_check")
        if status == "ok":
            status = "partial"
    figures = [{
        "image": chart.get("image"),
        "chart_type": chart.get("chart_type"),
        "source": src,
        "readable": chart.get("readable"),
        "unreadable": chart.get("unreadable"),
        "axes": chart.get("axes"),
        "series": chart.get("series") or [],
        "status": chart.get("status"),
    }]
    limitations = [
        "像素到数值的换算依赖 reading.json 中的轴刻度标定；刻度读错时数值会同步偏移，需对照原图人工复核。",
        "曲线重叠、遮挡、误差线端帽和显著性标记可能无法仅靠点位还原；未在 reading.json 中声明的元素不凭空补齐。",
        "图像分辨率低、无坐标轴或模糊时会标记 unreadable，而不是猜数据。",
        "表内数值按原表原样保留，未做单位换算或统计学解释。",
    ]
    for w in warnings:
        if w not in limitations:
            limitations.append("warning:" + str(w))
    structured = structured_rows(chart)
    state_counts = chart.get("reading_states") or {}
    T.append(work, "assemble", "ok", "chart_assemble.py",
             outputs=["trace.jsonl"],
             evidence_locator="out:result.json#trace",
             command="python scripts/chart_assemble.py --input %s --work %s --out %s" % (input_dir, work, out_dir),
             rerun_reading="assembled status=%s" % status, extra={"n_points": len(structured),
                                                                  "out_artifacts": ["result.json", "report.md", "data.csv"]})
    trace_summary = T.summarize(work)
    rubric_contract = C.read_json(os.path.join(work, "rubric_contract.json"), default={})
    result = {
        "case_id": inventory.get("case_id") or case.get("case_id") or "unknown-case",
        "status": status,
        "task": inventory.get("task") or {},
        "summary": {
            **(inventory.get("summary") or {}),
            "n_table_rows": sum(t.get("n_rows", 0) for t in inventory.get("tables") or []),
            "n_series": len(chart.get("series") or []),
            "n_points": sum(len(s.get("points") or []) for s in chart.get("series") or []),
            "n_unreadable": len(unreadable_paths),
            "n_not_verified": len(nv),
            "n_directly_readable": state_counts.get("directly_readable", 0),
            "n_reasonable_inference": state_counts.get("reasonable_inference", 0),
            "n_cannot_determine": state_counts.get("cannot_determine", 0),
            "n_points_with_error_range": sum(1 for r in structured if r.get("x_error_range") or r.get("y_error_range")),
            "n_points_with_unit": sum(1 for r in structured if r.get("x_unit") and r.get("y_unit")),
            "n_points_with_precision": sum(1 for r in structured if r.get("x_precision") is not None and r.get("y_precision") is not None),
        },
        "figures": figures,
        "charts": figures,
        "tables": inventory.get("tables") or [],
        "axis_type": chart.get("axis_type"),
        "axis_types": chart.get("axis_types"),
        "axes": chart.get("axes"),
        "calibration_record": chart.get("calibration_record"),
        "reading_states": state_counts,
        "three_state_labels": chart.get("three_state_labels") or {
            "directly_readable": "图中直接可读",
            "reasonable_inference": "合理推断",
            "cannot_determine": "无法确定",
        },
        "structured_data": structured,
        "evidence": {
            "images": inventory.get("images") or [],
            "axes": chart.get("axes"),
            "calibration_record": chart.get("calibration_record"),
            "series": chart.get("series") or [],
            "tables": [{"path": t.get("path"), "sha256": t.get("sha256"),
                        "locator": t.get("locator")} for t in inventory.get("tables") or []],
        },
        "not_verified": nv,
        "uncertainty": {"limitations": limitations,
                        "unreadable_images": unreadable_paths},
        "warnings": warnings,
        "checks": checks,
        "sources": [{"path": f.get("path"), "sha256": f.get("sha256"),
                     "bytes": f.get("bytes")} for f in inventory.get("files") or []],
        "change_records": [
            {"step": "chart_prep", "changed": "inventoried %d files, decoded %d images, parsed %d tables" % (
                len(inventory.get("files") or []), len(inventory.get("images") or []),
                len(inventory.get("tables") or []))},
            {"step": "chart_extract", "changed": "calibrated %d points across %d series" % (
                result_points(chart), len(chart.get("series") or []))},
            {"step": "chart_check", "changed": "ran %d checks" % len(checks.get("checks") or [])},
        ],
        "input_files": inventory.get("files") or [],
        "scoring_contract": rubric_contract,
        "trace": {"steps": trace_summary["steps"], "recoveries": trace_summary["recoveries"],
                  "n_steps": trace_summary["n_steps"], "n_recoveries": trace_summary["n_recoveries"]},
        "report": "report.md",
        "output_files": ["result.json", "report.md", "data.csv", "trace.jsonl"],
    }
    result = C.mirror_contract(case, result)
    report_text = make_report(result, inventory, chart)
    C.write_json(os.path.join(out_dir, "result.json"), result)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(report_text)
    write_data_csv(os.path.join(out_dir, "data.csv"), structured)
    with open(os.path.join(out_dir, "trace.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
        for ev in trace_summary["events"]:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("chart_assemble: status=%s figures=%d points=%d not_verified=%d -> %s" % (
        status, len(figures), result["summary"]["n_points"], len(nv), out_dir))
    return 0


def result_points(chart):
    return sum(len(s.get("points") or []) for s in chart.get("series") or [])


if __name__ == "__main__":
    sys.exit(main())
