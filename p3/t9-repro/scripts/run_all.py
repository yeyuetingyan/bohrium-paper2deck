#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-entry runner for reproduction & method verification (zero args -> /input /app/work /app/output)."""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import common as C  # noqa: E402
import engine  # noqa: E402


def fallback_result(input_dir, exc):
    case = C.read_json(os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    err = "%s:%s" % (type(exc).__name__, str(exc)[:240])
    result = {
        "case_id": C.case_id_of(case), "status": "failed",
        "summary": {"n_sources": 0, "n_candidates": 0, "n_executed_ok": 0, "n_within": 0,
                    "n_outside": 0, "n_missing": 0, "grade": "insufficient_materials",
                    "n_workorder_items": 0, "n_workorder_done": 0},
        "阅读/解析结果": {"reported_parameters": [], "parameter_conflicts": [], "expected_metrics": {},
                    "expected_metric_sources": {}, "paper_text_sources": [], "task_text": ""},
        "证据与边界": {"sources": [], "source_locators": [], "expected_metric_locators": {},
                  "missing_materials": [], "unreported_items": ["data", "code", "environment", "seed"],
                  "uncertainties": ["run_all exception: " + err], "failures": [{"stage": "run_all", "detail": err}]},
        "运行状态": {"status": "failed", "reproduction_grade": "insufficient_materials",
                 "grade_reason": err, "candidate_runs": []},
        "environment_snapshot": {"python_version": None},
        "environment_differences": [], "reproduction_checklist": [], "parameter_table": [],
        "data_summary": [], "run_log": [], "comparison_table": [], "attribution": [], "differences": [],
        "reproduction_conclusion": {"grade": "insufficient_materials", "reason": err,
                                    "n_within": 0, "n_outside": 0, "n_missing": 0,
                                    "within_tolerance": False, "claim_scope": "fallback"},
        "selection_basis": {"query": "参数/代码/指标验算与差异归因", "scope": "fallback", "sources": [],
                            "criteria": [], "ranking_rule": "no candidates", "candidates": []},
        "omissions": [
            {"kind": "空窗口", "where": "/input", "what": "流程异常，未完成复现", "why": err, "impact": "不得视为复现"},
            {"kind": "无结果", "where": "reproduction", "what": "无完整结果", "why": err, "impact": "需重跑"},
            {"kind": "来源未覆盖", "where": "/input", "what": "未访问外部来源", "why": "离线", "impact": "外部材料未覆盖"},
            {"kind": "权限失败", "where": "/input", "what": "未确认权限失败", "why": err, "impact": "未知"},
            {"kind": "接口失败", "where": "run_all", "what": err, "why": "exception", "impact": "结果不完整"},
        ],
        "reproducible_basis": {"script_version": C.VERSION, "protocol": "fallback", "input_hashes": []},
        "sources": [], "uncertainty": {"status": "failed", "limitations": [err], "missing_materials": [],
                                       "conflicts": [], "failures": [{"stage": "run_all", "detail": err}],
                                       "unsupported_claims": []},
        "change_records": [{"change": "fallback", "detail": "exception caught; honest partial result written"}],
        "workorder": {"source": None, "n_items": 0, "items": []},
        "workorder_completion": [],
        "workorder_artifacts": {},
    }
    return C.mirror_contract(case, result)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.environ.get("REPRO_INPUT", "/input"))
    ap.add_argument("--work", default=os.environ.get("REPRO_WORK", "/app/work"))
    ap.add_argument("--out", default=os.environ.get("REPRO_OUT", "/app/output"))
    ap.add_argument("--answer-file", default=None)
    args = ap.parse_args()
    input_dir, work, out = os.path.abspath(args.input), os.path.abspath(args.work), os.path.abspath(args.out)
    try:
        os.makedirs(work, exist_ok=True)
        os.makedirs(out, exist_ok=True)
    except Exception:
        print("status=partial")
        print("candidates=0 within=0 outside=0 workorder=0/0")
        print("outputs=")
        return 1
    try:
        result = engine.analyze(input_dir, work, out)
    except Exception as exc:
        try:
            result = fallback_result(input_dir, exc)
            C.write_json(os.path.join(out, "result.json"), result)
        except Exception:
            result = {}
    try:
        if not os.path.exists(os.path.join(out, "result.json")) and isinstance(result, dict):
            C.write_json(os.path.join(out, "result.json"), result)
    except Exception:
        pass
    answer_path = os.path.abspath(args.answer_file) if args.answer_file else os.path.join(out, "answer.md")
    try:
        if isinstance(result, dict) and result:
            meta = C.write_answer(result, answer_path, "t9-repro")
            try:
                rel = os.path.relpath(answer_path, out).replace("\\", "/")
                meta["path"] = rel if not rel.startswith("..") else answer_path
            except Exception:
                meta["path"] = answer_path
            result["answer_file"] = meta
            C.write_json(os.path.join(out, "result.json"), result)
    except Exception:
        pass
    try:
        import reproduce_all as V
        V.verify(input_dir, out)
    except Exception as exc:
        C.write_json(os.path.join(out, "verify_report.json"),
                     {"ok": False, "issues": ["verify_error:%s" % exc], "checks": []})
    outputs = []
    try:
        outputs = sorted(os.listdir(out))
    except Exception:
        pass
    ok = os.path.exists(os.path.join(out, "result.json"))
    status = result.get("status") if isinstance(result, dict) else "failed"
    s = result.get("summary") if isinstance(result, dict) else {}
    print("status=%s" % ("complete" if ok and status == "ok" else "partial"))
    print("candidates=%d within=%d outside=%d workorder=%d/%d" % (
        s.get("n_candidates", 0), s.get("n_within", 0), s.get("n_outside", 0),
        s.get("n_workorder_done", 0), s.get("n_workorder_items", 0)))
    preferred = [x for x in ("result.json", "corpus_digest.json", "manifest.json", "verify_report.json",
                             "answer.md", "workorder_audit.json", "comparison.json", "comparison.csv",
                             "index.json", "aliases.json", "queries.json", "recovery_log.json",
                             "reproduction_report.md", "trace.jsonl") if x in outputs]
    print("outputs=%s" % ",".join(preferred or outputs[:5]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
