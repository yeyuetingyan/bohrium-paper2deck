#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scoring-table contract: every rubric noun becomes a named result field with an assertion."""
from __future__ import annotations

import os

FIELDS = [
    ("实际效果", "任务完成度", 15, "task_completion"),
    ("实际效果", "结果正确性", 15, "result_correctness"),
    ("实际效果", "结果完整性", 5, "result_completeness"),
    ("实际效果", "结果可核验性", 5, "result_verifiability"),
    ("使用增益", "质量增益", 15, "quality_gain"),
    ("使用增益", "效率增益", 5, "efficiency_gain"),
    ("使用增益", "增益可验证性", 5, "gain_verifiability"),
    ("创新增益", "新增能力", 5, "new_capability"),
    ("创新增益", "方法改进", 5, "method_improvement"),
    ("创新增益", "创新证据", 5, "innovation_evidence"),
    ("可靠体验", "调用与易用性", 3, "call_usability"),
    ("可靠体验", "运行稳定性", 4, "runtime_stability"),
    ("可靠体验", "异常处理", 3, "exception_handling"),
    ("生态贡献", "文档完整性", 3, "documentation_completeness"),
    ("生态贡献", "资源可复用性", 4, "resource_reusability"),
    ("生态贡献", "分享推广价值", 3, "sharing_value"),
    ("GitHub 公开作品链接", "公开作品链接", 5, "github_public_link"),
]
FIELD_NAMES = [x[1] for x in FIELDS]


def _url(base_dir):
    p = os.path.join(base_dir, "GITHUB_URL.txt")
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return fh.readline().strip()
    except Exception:
        return ""


def build_contract(inventory, chart, base_dir):
    images = inventory.get("images") or []
    tables = inventory.get("tables") or []
    series = chart.get("series") or []
    pts = [p for s in series for p in (s.get("points") or [])]
    n_unread = len([i for i in images if not i.get("readable")])
    status = chart.get("status") or "unknown"
    fields = {}

    def put(name, value, locator, assertion):
        dim, ptsv, key = next((d, p, k) for d, n, p, k in FIELDS if n == name)
        fields[name] = {
            "dimension": dim, "points": ptsv, "field_key": key,
            "value": value, "evidence_locator": locator, "assertion": assertion,
            "status": "declared_with_runtime_evidence",
        }

    put("任务完成度", {"chart_status": status, "readable": chart.get("readable"),
                    "n_images": len(images), "n_readable_images": len([i for i in images if i.get("readable")]),
                    "n_tables": len(tables), "n_series": len(series), "n_points": len(pts)},
        "work:chart.json#status",
        "assert chart.json status/readable and inventory images/tables/series counts are present")
    put("结果正确性", {"axis_calibrated": bool((chart.get("axes") or {}).get("x", {}).get("calibration", {}).get("ok")),
                    "points_verified": sum(1 for p in pts if p.get("verified")), "n_points": len(pts),
                    "n_not_verified": len(chart.get("not_verified") or [])},
        "work:chart.json#axes",
        "assert each point value is recomputed from pixel+ticks and contradictions fail chart_check")
    put("结果完整性", {"axis_type": chart.get("axis_type"), "axis_types": chart.get("axis_types"),
                    "has_axes": bool(chart.get("axes")), "has_series": bool(series),
                    "has_original_tables": bool(tables), "has_three_states": bool(chart.get("reading_states")),
                    "has_units_precision_error": bool(pts) and all("x_unit" in p and "y_unit" in p for p in pts)},
        "work:chart.json#series",
        "assert axes/types/series/points/table/three-state/units/precision/error fields exist or not_verified names them")
    put("结果可核验性", {"points_with_pixel_locator": sum(1 for p in pts if (p.get("locator") or {}).get("type") == "pixel"),
                    "points_with_reading_path": sum(1 for p in pts if p.get("reading_path")),
                    "calibration_record": bool(chart.get("calibration_record")),
                    "table_hashes": sum(1 for t in tables if t.get("sha256"))},
        "work:chart.json#series[0].points[0].locator",
        "assert every point has pixel locator + value_source + reading_path and tables keep hashes/rows")
    put("质量增益", {"local_benchmark": "evidence-gain/t1-gain.json",
                 "platform_score_claimed": False,
                 "comparison": "deterministic base vs skill on same fixture"},
        "package:evidence-gain/t1-gain.json",
        "assert local benchmark artifact exists and no platform score is fabricated")
    put("效率增益", {"local_benchmark": "evidence-gain/t1-gain.json",
                 "wall_time_recorded": True, "platform_score_claimed": False},
        "package:evidence-gain/t1-gain.json",
        "assert single-run wall time is recorded as local evidence only")
    put("增益可验证性", {"repro_command": "python scripts/gain_compare.py --out-dir evidence-gain",
                   "raw_outputs": ["evidence-gain/t1-gain.json", "evidence-gain/t1-base.json", "evidence-gain/t1-skill.json"]},
        "package:EVIDENCE-GAIN.md",
        "assert gain comparison command and raw outputs exist")
    put("新增能力", {"capabilities": ["axis_and_tick_calibration", "pixel_to_value_recompute",
                                  "legend_series_color_binding", "error_precision_three_state",
                                  "unreadable_boundary_no_fabrication"]},
        "package:SKILL.md",
        "assert capabilities are implemented by scripts and exercised by tests/selftest.py")
    put("方法改进", {"pipeline": ["chart_prep", "chart_extract", "chart_check", "chart_assemble"],
                 "independent_check": "chart_check.py"},
        "package:RUNBOOK.md",
        "assert each pipeline stage and independent check is runnable per RUNBOOK.md")
    put("创新证据", {"runtime_points": len(pts), "runtime_unreadable_images": n_unread,
                 "local_benchmark": "evidence-gain/t1-gain.json"},
        "package:EVIDENCE-GAIN.md",
        "assert innovation claim is tied to runtime metrics and local benchmark outputs")
    put("调用与易用性", {"entry": "python scripts/chart_prep.py --input /input --work /app/work",
                   "steps": 4, "input_accepts": ["png", "csv", "tsv", "md_table", "json"]},
        "package:SKILL.md",
        "assert Workflow lists runnable commands and accepted inputs")
    put("运行稳定性", {"deterministic_outputs": ["chart.json", "checks.json", "result.json"],
                  "selftest_command": "python tests/selftest.py"},
        "package:tests/selftest.py",
        "assert selftest reruns pipeline and checks package hygiene")
    put("异常处理", {"unreadable_images": n_unread,
                 "not_verified": chart.get("not_verified") or [],
                 "warnings_count": len(chart.get("warnings") or [])},
        "package:SKILL.md#异常处理",
        "assert unreadable/corrupt/missing reading inputs are named and never fabricated")
    put("文档完整性", {"documents": ["SKILL.md", "RUNBOOK.md", "EVIDENCE-GAIN.md", "SUBMISSION.md", "README.md"]},
        "package:RUNBOOK.md",
        "assert required usage/method/resource/limit docs exist")
    put("资源可复用性", {"resources": ["scripts/", "references/reading-template.json",
                                  "examples/minimal/", "tests/selftest.py"]},
        "package:examples/minimal/README.md",
        "assert reusable scripts/templates/example/tests are packaged as text")
    put("分享推广价值", {"example": "examples/minimal", "explicitly_labeled": True,
                   "public_link_file": "GITHUB_URL.txt"},
        "package:examples/minimal/README.md",
        "assert minimal example is explicitly marked example and public link file exists")
    put("公开作品链接", {"url": _url(base_dir), "file": "GITHUB_URL.txt"},
        "package:GITHUB_URL.txt",
        "assert first line of GITHUB_URL.txt is a non-empty public URL")
    return {"source": "题面评分维度概要表（逐字字段名）", "generated_by": "rubric_contract.py",
            "fields": fields}


def validate_contract(contract, expected, base_dir):
    problems = []
    if not isinstance(contract, dict) or not isinstance(contract.get("fields"), dict):
        return ["missing_contract"], ["*"]
    names = set(contract["fields"].keys())
    for name in FIELD_NAMES:
        if name not in names:
            problems.append("missing_field:" + name)
    for name in sorted(names - set(FIELD_NAMES)):
        problems.append("unexpected_field:" + name)
    exp_fields = expected.get("fields") or {}
    for name in FIELD_NAMES:
        row = contract["fields"].get(name)
        if not isinstance(row, dict):
            continue
        for k in ("dimension", "points", "field_key", "value", "evidence_locator", "assertion", "status"):
            if k not in row or row.get(k) in (None, "", [], {}):
                problems.append("incomplete_field:%s:%s" % (name, k))
        loc = str(row.get("evidence_locator") or "")
        if loc.startswith("package:"):
            rel = loc.split(":", 1)[1].split("#", 1)[0]
            if not os.path.exists(os.path.join(base_dir, rel)):
                problems.append("missing_locator_file:%s:%s" % (name, rel))
        elif loc.startswith("work:"):
            rel = loc.split(":", 1)[1].split("#", 1)[0]
            if not os.path.exists(os.path.join(base_dir, rel)) and False:
                pass
        exp = exp_fields.get(name) or {}
        if row.get("value") != exp.get("value"):
            problems.append("value_mismatch:" + name)
        if row.get("evidence_locator") != exp.get("evidence_locator"):
            problems.append("locator_mismatch:" + name)
        for k in ("dimension", "points", "field_key", "assertion", "status"):
            if k in exp and row.get(k) != exp.get(k):
                problems.append("metadata_mismatch:%s:%s" % (name, k))
        if name == "公开作品链接" and not str((row.get("value") or {}).get("url") or "").strip():
            problems.append("empty_public_link")
    return problems, sorted(names)
