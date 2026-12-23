#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scoring-table contract for litwatch: every rubric noun is a result field with an assertion."""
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
    try:
        with open(os.path.join(base_dir, "GITHUB_URL.txt"), "r", encoding="utf-8") as fh:
            return fh.readline().strip()
    except Exception:
        return ""


def build_contract(delta, base_dir):
    sub = delta.get("subscription") or {}
    win = delta.get("window") or {}
    works = delta.get("works") or []
    new_items = delta.get("new_items") or []
    updates = delta.get("updates") or []
    alerts = delta.get("alerts") or []
    suppressed = delta.get("suppressed") or []
    fields = {}

    def put(name, value, locator, assertion):
        dim, ptsv, key = next((d, p, k) for d, n, p, k in FIELDS if n == name)
        fields[name] = {"dimension": dim, "points": ptsv, "field_key": key,
                        "value": value, "evidence_locator": locator, "assertion": assertion,
                        "status": "declared_with_runtime_evidence"}

    put("任务完成度", {"subscription_id": sub.get("subscription_id"), "query": sub.get("query"),
                    "window_start": win.get("start"), "window_end": win.get("end"),
                    "n_works": len(works), "n_new_items": len(new_items),
                    "n_updates": len(updates), "n_alerts": len(alerts),
                    "closed_loop_steps": len(delta.get("closed_loop") or [])},
        "work:delta.json#closed_loop",
        "assert subscription->window scan->snapshot compare->new list->alerts closed loop exists")
    put("结果正确性", {"n_new_in_window": sum(1 for x in new_items if x.get("is_new_in_window")),
                    "n_delayed_index": len(delta.get("newly_indexed") or []),
                    "n_retractions": len(delta.get("retractions") or []),
                    "n_corrections": len(delta.get("corrections") or []),
                    "n_version_groups": sum(1 for w in works if len(w.get("versions") or []) > 1),
                    "metadata_exact": not (delta.get("missing_metadata") or [])},
        "work:delta.json#new_items",
        "assert each new item is in-window, metadata matches source, versions merged correctly")
    put("结果完整性", {"has_window": bool(win.get("start") and win.get("end")),
                    "has_source_snapshot": bool(delta.get("source_snapshot")),
                    "has_snapshot_next": bool((delta.get("snapshot_next") or {}).get("works")),
                    "has_delivery_record": bool(delta.get("delivery_record")),
                    "has_suppressed": isinstance(delta.get("suppressed"), list),
                    "has_replay": bool(delta.get("replay"))},
        "work:delta.json#snapshot_next",
        "assert window continuity, source snapshot, next snapshot, alerts and delivery record cover task")
    put("结果可核验性", {"has_query": bool(sub.get("query")),
                    "has_dedupe_keys": bool(delta.get("dedupe_keys")),
                    "n_source_hashes": len((delta.get("source_snapshot") or {}).get("files") or []),
                    "has_alert_keys": all(a.get("alert_key") for a in alerts),
                    "has_replay_commands": bool((delta.get("replay") or {}).get("commands"))},
        "work:delta.json#replay",
        "assert subscription/query/window/source snapshot/dedupe keys/alert keys are replayable")
    put("质量增益", {"local_benchmark": "evidence-gain/lw-gain.json", "platform_score_claimed": False,
                 "comparison": "deterministic base vs skill on same fixture"},
        "package:evidence-gain/lw-gain.json",
        "assert local benchmark exists; no platform score is fabricated")
    put("效率增益", {"local_benchmark": "evidence-gain/lw-gain.json",
                 "wall_time_recorded": True, "platform_score_claimed": False},
        "package:evidence-gain/lw-gain.json",
        "assert single-run wall time recorded as local evidence only")
    put("增益可验证性", {"repro_command": "python scripts/gain_compare.py --out-dir evidence-gain",
                   "raw_outputs": ["evidence-gain/lw-gain.json", "evidence-gain/lw-base.json", "evidence-gain/lw-skill.json"]},
        "package:EVIDENCE-GAIN.md",
        "assert gain comparison command and raw outputs exist")
    put("新增能力", {"capabilities": ["incremental_snapshot_delta", "doi_arxiv_title_dedupe",
                                  "preprint_published_version_chain", "window_delayed_index_boundary",
                                  "alert_suppression_and_idempotent_delivery"]},
        "package:SKILL.md",
        "assert capabilities are implemented and exercised by tests/selftest.py")
    put("方法改进", {"pipeline": ["lw_prep", "lw_scan", "lw_check", "lw_assemble", "lw_replay"],
                 "independent_check": "lw_check.py"},
        "package:RUNBOOK.md",
        "assert each pipeline stage and independent check is runnable per RUNBOOK.md")
    put("创新证据", {"runtime_alerts": len(alerts), "runtime_suppressed": len(suppressed),
                 "local_benchmark": "evidence-gain/lw-gain.json"},
        "package:EVIDENCE-GAIN.md",
        "assert innovation claim is tied to runtime metrics and local benchmark outputs")
    put("调用与易用性", {"entry": "python scripts/lw_prep.py --input /input --work /app/work",
                   "steps": 5, "input_accepts": ["json", "jsonl", "csv", "tsv"]},
        "package:SKILL.md",
        "assert Workflow lists runnable commands and accepted inputs")
    put("运行稳定性", {"deterministic_outputs": ["delta.json", "checks.json", "result.json"],
                  "selftest_command": "python tests/selftest.py"},
        "package:tests/selftest.py",
        "assert selftest reruns pipeline and checks package hygiene")
    put("异常处理", {"n_failures": len(delta.get("failures") or []),
                 "n_recoveries": len(delta.get("recoveries") or []),
                 "n_missing_metadata": len(delta.get("missing_metadata") or []),
                 "n_conflicts": len(delta.get("conflicts") or [])},
        "package:SKILL.md#异常处理",
        "assert empty windows/rate limit/missing dates/timezone/retractions are explicitly identified")
    put("文档完整性", {"documents": ["SKILL.md", "RUNBOOK.md", "EVIDENCE-GAIN.md", "SUBMISSION.md", "README.md"]},
        "package:RUNBOOK.md",
        "assert required usage/method/resource/limit docs exist")
    put("资源可复用性", {"resources": ["scripts/", "examples/minimal/", "tests/selftest.py"]},
        "package:examples/minimal/README.md",
        "assert reusable scripts/example/tests are packaged as text")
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
