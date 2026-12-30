#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-entry runner: zero-argument official layout /input /app/work /app/output."""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import common as C  # noqa: E402
import engine  # noqa: E402


def fallback_result(input_dir, out_dir, exc):
    case = C.read_json(os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    err = "%s:%s" % (type(exc).__name__, str(exc)[:240])
    result = {
        "case_id": C.case_id_of(case), "status": "failed",
        "summary": {"n_files": 0, "n_copied": 0, "n_duplicates": 0, "n_version_groups": 0,
                    "n_failures": 1, "categories": [], "n_workorder_items": 0, "n_workorder_done": 0},
        "资料结果": {"文件清单": [], "目录结构": {}, "元数据": [], "版本关系": [],
                  "重复文件": [], "知识结构": {"categories": {}, "tags": {}}},
        "操作证据": {"哈希": [], "来源": [], "权限": {"readable": [], "unreadable": [],
                                                "input_read_only": True, "output_writable": True},
                  "变更": [], "日志": [], "回滚": {"mode": "copy_only_originals_untouched",
                                                "rollback_manifest": "rollback.json", "operations": 0}},
        "失败与恢复": {"跳过": [], "冲突": [], "无权限": [], "缺失文件": [], "重复": [],
                  "恢复": {"strategy": "abort_and_record", "failures_recorded": 1,
                           "originals_modified": False},
                  "失败记录": [{"stage": "run_all", "reason": "exception", "detail": err}]},
        "selection_basis": {"query": str(case.get("query") or case.get("topic") or ""),
                            "scope": "fallback result after exception", "sources": [],
                            "criteria": [], "ranking_rule": "no candidates", "candidates": []},
        "omissions": [
            {"kind": "空窗口", "where": "/input", "what": "整理流程异常，未产出完整清单",
             "why": err, "impact": "不得视为完成"},
            {"kind": "无结果", "where": "/input", "what": "无完整结果", "why": err, "impact": "需重跑"},
            {"kind": "来源未覆盖", "where": "/input", "what": "未访问外部来源", "why": "离线", "impact": "外部资料未覆盖"},
            {"kind": "权限失败", "where": "/input", "what": "未确认权限失败", "why": err, "impact": "未知"},
            {"kind": "接口失败", "where": "run_all", "what": err, "why": "exception", "impact": "结果不完整"},
        ],
        "reproducible_basis": {"script_version": C.VERSION, "deterministic_inputs": "fallback",
                               "rerun": "run_all.py", "input_hashes": [], "rules": {}},
        "sources": [], "uncertainty": {"status": "failed", "limitations": ["run_all exception: " + err],
                                       "missing_metadata": [], "failures": [{"stage": "run_all", "detail": err}],
                                       "conflicts": [], "unsupported_claims": []},
        "change_records": [{"change": "fallback", "detail": "exception caught; partial result written honestly"}],
        "workorder": {"source": None, "n_items": 0, "items": []},
        "workorder_completion": [],
        "workorder_artifacts": {},
    }
    return C.mirror_contract(case, result)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.environ.get("DOCLASS_INPUT", "/input"))
    ap.add_argument("--work", default=os.environ.get("DOCLASS_WORK", "/app/work"))
    ap.add_argument("--out", default=os.environ.get("DOCLASS_OUT", "/app/output"))
    ap.add_argument("--answer-file", default=None)
    args = ap.parse_args()
    input_dir, work, out = os.path.abspath(args.input), os.path.abspath(args.work), os.path.abspath(args.out)
    try:
        os.makedirs(work, exist_ok=True)
        os.makedirs(out, exist_ok=True)
    except Exception as exc:
        print("status=partial")
        print("files=0 duplicates=0 versions=0 workorder=0/0")
        print("outputs=")
        return 1
    try:
        result = engine.analyze(input_dir, work, out)
    except Exception as exc:  # never leak a stack to the official agent
        try:
            result = fallback_result(input_dir, out, exc)
            C.write_json(os.path.join(out, "result.json"), result)
        except Exception:
            result = {}
    try:
        if not os.path.exists(os.path.join(out, "result.json")) and isinstance(result, dict):
            C.write_json(os.path.join(out, "result.json"), result)
    except Exception:
        pass
    # Human-readable final answer derived from result.json (custom --answer-file supported).
    answer_path = os.path.abspath(args.answer_file) if args.answer_file else os.path.join(out, "answer.md")
    try:
        if isinstance(result, dict) and result:
            meta = C.write_answer(result, answer_path, "t7-docclass")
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
        import verify_library as V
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
    sm = result.get("summary") if isinstance(result, dict) else {}
    print("files=%d duplicates=%d versions=%d workorder=%d/%d" % (
        len((result.get("资料结果") or {}).get("文件清单") or []) if isinstance(result, dict) else 0,
        len((result.get("资料结果") or {}).get("重复文件") or []) if isinstance(result, dict) else 0,
        len((result.get("资料结果") or {}).get("版本关系") or []) if isinstance(result, dict) else 0,
        sm.get("n_workorder_done", 0), sm.get("n_workorder_items", 0)))
    preferred = [x for x in ("result.json", "corpus_digest.json", "manifest.json", "verify_report.json",
                             "answer.md", "workorder_audit.json", "index.json", "aliases.json",
                             "version_notes.json", "queries.json", "recovery_log.json",
                             "operations.jsonl", "rollback.json", "report.md", "trace.jsonl") if x in outputs]
    print("outputs=%s" % ",".join(preferred or outputs[:6]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
