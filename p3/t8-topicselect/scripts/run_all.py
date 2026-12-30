#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-entry runner for topic selection & innovation assessment (zero args -> /input /app/work /app/output)."""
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
        "summary": {"n_records": 0, "n_included": 0, "n_conflicts": 0, "n_claims": 0,
                    "n_covered_claims": 0, "question": str(case.get("research_question") or ""),
                    "n_workorder_items": 0, "n_workorder_done": 0},
        "研究产物": {"问题定义": {"question": str(case.get("research_question") or case.get("title") or ""),
                              "object": None, "variables": [], "baseline": None,
                              "expected_conclusion": None, "falsifiable_conditions": [],
                              "complete": False, "missing_elements": ["object", "variables", "baseline",
                                                                      "expected_conclusion", "falsifiable_conditions"]},
                 "已有工作比较": {"rows": [], "closest_works": [], "incomparable_reasons": []},
                 "创新点识别": {"claims": [], "global_novelty_claimed": False,
                           "boundary": "运行异常，无法评估"},
                 "可行性判断": {"prerequisites": [], "conditions": [], "failure_risks": ["运行异常"],
                           "conclusion": "unverified"},
                 "研究空白": [], "综合结论": {"conclusion": "运行异常，未能完成评估"}},
        "证据矩阵": {"查询与范围": {}, "纳排规则": [], "文献证据": [], "对比矩阵": {}, "证据回链": []},
        "不确定性": {"冲突证据": [], "偏倚": [], "空白": [], "无法确定项": [{"item": "run_all", "reason": err}],
                 "limitations": ["run_all exception: " + err], "failures": [{"stage": "run_all", "detail": err}],
                 "missing_fields": [], "unsupported_claims": []},
        "selection_basis": {"query": str(case.get("research_question") or case.get("title") or ""),
                            "scope": "fallback after exception", "sources": [], "criteria": [],
                            "ranking_rule": "no candidates", "candidates": []},
        "omissions": [
            {"kind": "空窗口", "where": "provided literature", "what": "流程异常，未完成评估", "why": err, "impact": "不得视为完成"},
            {"kind": "无结果", "where": "provided literature", "what": "无完整结果", "why": err, "impact": "需重跑"},
            {"kind": "来源未覆盖", "where": "/input", "what": "未访问外部来源", "why": "离线", "impact": "外部文献未覆盖"},
            {"kind": "权限失败", "where": "/input", "what": "未确认权限失败", "why": err, "impact": "未知"},
            {"kind": "接口失败", "where": "run_all", "what": err, "why": "exception", "impact": "结果不完整"},
        ],
        "reproducible_basis": {"script_version": C.VERSION, "protocol": "fallback", "input_hashes": []},
        "sources": [], "change_records": [{"change": "fallback", "detail": "exception caught; honest partial result written"}],
        "workorder": {"source": None, "n_items": 0, "items": []},
        "workorder_completion": [],
        "workorder_artifacts": {},
    }
    return C.mirror_contract(case, result)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.environ.get("TOPICSELECT_INPUT", "/input"))
    ap.add_argument("--work", default=os.environ.get("TOPICSELECT_WORK", "/app/work"))
    ap.add_argument("--out", default=os.environ.get("TOPICSELECT_OUT", "/app/output"))
    ap.add_argument("--answer-file", default=None)
    args = ap.parse_args()
    input_dir, work, out = os.path.abspath(args.input), os.path.abspath(args.work), os.path.abspath(args.out)
    try:
        os.makedirs(work, exist_ok=True)
        os.makedirs(out, exist_ok=True)
    except Exception:
        print("status=partial")
        print("records=0 claims=0 conflicts=0 workorder=0/0")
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
            meta = C.write_answer(result, answer_path, "t8-topicselect")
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
        import verify_evaluation as V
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
    print("status=%s" % ("complete" if ok and status == "ok" else "partial"))
    s = result.get("summary") if isinstance(result, dict) else {}
    print("records=%d claims=%d conflicts=%d workorder=%d/%d" % (
        s.get("n_records", 0), s.get("n_claims", 0), s.get("n_conflicts", 0),
        s.get("n_workorder_done", 0), s.get("n_workorder_items", 0)))
    preferred = [x for x in ("result.json", "corpus_digest.json", "manifest.json", "verify_report.json",
                             "answer.md", "workorder_audit.json", "evidence_matrix.json", "index.json",
                             "aliases.json", "queries.json", "recovery_log.json",
                             "evaluation_report.md", "trace.jsonl") if x in outputs]
    print("outputs=%s" % ",".join(preferred or outputs[:4]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
