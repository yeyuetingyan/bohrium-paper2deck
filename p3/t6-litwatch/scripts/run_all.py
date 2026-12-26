#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-entry runner: prep -> scan -> check -> assemble -> replay with fault tolerance."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import lw_common as C  # noqa: E402


def run_stage(script, args):
    cmd = [sys.executable, "-B", os.path.join(HERE, script)] + args
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, timeout=300)
        out = (p.stdout or "").strip()
        err = (p.stderr or "").strip()
        last = ""
        for line in (out + "\n" + err).splitlines():
            if line.strip():
                last = line.strip()
        return {"script": script, "rc": p.returncode, "stdout": out[-1200:],
                "stderr": err[-1200:], "error": last[:240] if p.returncode else ""}
    except Exception as exc:  # never throw a stack to the calling agent
        return {"script": script, "rc": 99, "stdout": "", "stderr": "",
                "error": "%s:%s" % (type(exc).__name__, str(exc)[:200])}


def one_line(x, limit=180):
    s = " ".join(str(x or "").split())
    return s[:limit]


def add_fail(fails, name, detail):
    name = one_line(name, 80) or "run_all"
    detail = one_line(detail)
    item = (name, detail)
    if item not in fails:
        fails.append(item)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.environ.get("LITWATCH_INPUT", "/input"))
    ap.add_argument("--work", default=os.environ.get("LITWATCH_WORK", "/app/work"))
    ap.add_argument("--out", default=os.environ.get("LITWATCH_OUT", "/app/output"))
    args = ap.parse_args()
    input_dir, work, out_dir = os.path.abspath(args.input), os.path.abspath(args.work), os.path.abspath(args.out)
    try:
        os.makedirs(work, exist_ok=True)
        os.makedirs(out_dir, exist_ok=True)
    except Exception as exc:
        print("status=partial")
        print("new_items=0 updates=0 retracted=0")
        print("outputs=")
        return 1

    stages = [
        ("lw_prep.py", ["--input", input_dir, "--work", work]),
        ("lw_scan.py", ["--work", work]),
        ("lw_check.py", ["--work", work]),
        ("lw_assemble.py", ["--input", input_dir, "--work", work, "--out", out_dir]),
        ("lw_replay.py", ["--input", input_dir, "--work", work, "--out", out_dir]),
    ]
    stage_results = []
    fails = []
    for script, sargs in stages:
        res = run_stage(script, sargs)
        stage_results.append(res)
        if res.get("rc") != 0:
            add_fail(fails, "stage:" + script, "rc=%s %s" % (res.get("rc"), res.get("error")))
    stages_ok = all(r.get("rc") == 0 for r in stage_results)

    # Collect hard check failures (top 3 most important after stage errors).
    check_fails = []
    for src in (os.path.join(work, "checks.json"), os.path.join(out_dir, "result.json")):
        doc = C.read_json(src, default=None)
        if not isinstance(doc, dict):
            continue
        hf = []
        if isinstance(doc.get("hard_failures"), list):
            hf = doc.get("hard_failures")
        elif isinstance(doc.get("checks"), dict):
            hf = doc.get("checks").get("hard_failures") or []
        for h in hf:
            if isinstance(h, dict):
                add_fail(check_fails, h.get("check") or "check", h.get("detail") or "")
    all_fails = []
    for x in check_fails + fails:
        if x not in all_fails:
            all_fails.append(x)

    result_path = os.path.join(out_dir, "result.json")
    result = C.read_json(result_path, default=None)
    library = C.read_json(os.path.join(work, "library.json"), default={}) or {}
    case = library.get("case") if isinstance(library, dict) and isinstance(library.get("case"), dict) else {}
    if result is None:
        result = C.read_json(os.path.join(input_dir, "case.json"), default={}) or {}
        if not isinstance(result, dict):
            result = {}
        case = result
    case_id = str((result.get("case_id") if isinstance(result, dict) else None) or
                  (library.get("case_id") if isinstance(library, dict) else None) or
                  case.get("case_id") or case.get("caseId") or case.get("id") or "unknown-case")
    if not isinstance(result, dict):
        result = {}

    # Determine honest status; any stage failure or non-ok result is partial.
    if result.get("status") == "blocked":
        result["status"] = "failed"
    if not stages_ok and result.get("status") in (None, "ok"):
        result["status"] = "partial"
    if not result.get("status"):
        result["status"] = "failed" if all_fails else "partial"
    if not isinstance(result.get("new_items"), list):
        result["new_items"] = []
    if not isinstance(result.get("updates"), list):
        result["updates"] = []
    if not isinstance(result.get("retractions"), list):
        result["retractions"] = []
    if not isinstance(result.get("failure_reasons"), list):
        result["failure_reasons"] = [{"stage": n, "reason": d} for n, d in all_fails]
    result["case_id"] = case_id
    if not isinstance(result.get("uncertainty"), dict):
        result["uncertainty"] = {"status": result["status"], "limitations": [d for _, d in all_fails],
                                 "unsupported_claims": []}
    if not isinstance(result.get("sources"), list):
        result["sources"] = result.get("source_files") if isinstance(result.get("source_files"), list) else []
    if not isinstance(result.get("change_records"), list):
        result["change_records"] = []
    if not isinstance(result.get("summary"), dict):
        result["summary"] = {"n_works": len(result.get("works") or []),
                             "n_new_items": len(result["new_items"]),
                             "n_updates": len(result["updates"]),
                             "n_retractions": len(result["retractions"])}
    result["检索结果"] = result.get("检索结果") or {
        "候选文献": result.get("works") or [], "排序筛选结果": {"new_items": result["new_items"]},
        "元数据": [], "来源定位": result.get("source_files") or [],
    }
    result["selection_basis"] = result.get("selection_basis") or {
        "query": result.get("query"), "scope": "fallback: result assembled without scan basis",
        "sources": result.get("sources") or [], "criteria": [],
        "ranking_rule": "no candidates ranked in fallback result",
        "candidates": [],
    }
    result["omissions"] = result.get("omissions") or [
        {"kind": "空窗口", "where": "fallback", "what": "扫描阶段未完整产出；空窗口/非空窗口以 new_items 为准",
         "why": "stage failure", "impact": "不将空结果当作全域无新论文"},
        {"kind": "无结果", "where": "fallback", "what": "未找到可确认的额外遗漏记录（pipeline 失败）",
         "why": "stage failure", "impact": "遗漏说明可能不完整，未补造"},
        {"kind": "来源未覆盖", "where": "input", "what": "仅覆盖输入材料中的本地文件，未实时访问外部来源",
         "why": "离线读取", "impact": "外部数据库/全文中的文献可能未纳入"},
        {"kind": "权限失败", "where": "input", "what": "pipeline 阶段未报告可用的权限失败明细",
         "why": "stage failure", "impact": "对应来源内容未覆盖"},
        {"kind": "接口失败", "where": "pipeline", "what": "scan/assemble 阶段未产出完整结果，详见 failure_reasons",
         "why": "stage failure", "impact": "候选筛选依据/遗漏说明不完整，未补造"},
    ]
    if not result.get("window_coverage"):
        win_fb = result.get("window") if isinstance(result.get("window"), dict) else {}
        if win_fb.get("start") and win_fb.get("end"):
            result["window_coverage"] = [{"window_id": win_fb.get("current_window_id") or "W1",
                                          "start": win_fb.get("start"), "end": win_fb.get("end"),
                                          "scanned": True, "new": len(result["new_items"]),
                                          "delayed_index": len(result.get("newly_indexed") or [])}]
        else:
            result["window_coverage"] = []
    result["证据记录"] = result.get("证据记录") or {
        "查询": {"query": result.get("query"), "window": result.get("window")},
        "筛选或追踪依据": {"dedupe_keys": result.get("dedupe_keys") or [],
                    "alert_policy": result.get("alert_policy") or {},
                    "replay": result.get("replay") or {},
                    "trace": result.get("trace") or {}},
    }
    result["状态说明"] = result.get("状态说明") or {
        "status": result["status"], "空结果": len(result["new_items"]) == 0,
        "冲突": result.get("conflicts") or [], "权限或接口异常": result.get("failures") or [],
        "已完成": [], "未完成": {"failures": result.get("failures") or [], "limitations": [d for _, d in all_fails]},
        "不补造文献": "缺失元数据/日期/冲突/失败均显式列出，不补造记录、全文或引用次数",
    }
    if isinstance(result.get("状态说明"), dict):
        result["状态说明"]["status"] = result["status"]
    if not isinstance(result.get("contract"), dict):
        try:
            result = C.mirror_contract(case, result)
        except Exception:
            pass
    run_status = "complete" if (stages_ok and result.get("status") == "ok") else "partial"
    result["run_all"] = {
        "status": run_status, "pipeline_status": result.get("status"),
        "stages": [{"script": r.get("script"), "rc": r.get("rc"), "error": r.get("error")}
                   for r in stage_results],
        "failures": [{"check": n, "detail": d} for n, d in all_fails[:3]],
    }

    wrote_any = False
    try:
        C.write_json(result_path, result)
        wrote_any = True
    except Exception as exc:
        add_fail(all_fails, "run_all:write_result", "%s:%s" % (type(exc).__name__, exc))
    try:
        C.write_json(os.path.join(work, "run_all.json"),
                     {"status": run_status, "stages": stage_results,
                      "failures": [{"check": n, "detail": d} for n, d in all_fails]})
    except Exception:
        pass
    outputs = []
    try:
        outputs = sorted(os.listdir(out_dir))
        wrote_any = wrote_any or bool(outputs)
    except Exception:
        outputs = []
    actual_status = result.get("status") if wrote_any else "failed"
    summary_status = "complete" if (run_status == "complete" and actual_status == "ok") else "partial"

    print("status=%s" % summary_status)
    print("new_items=%d updates=%d retracted=%d" % (
        len(result.get("new_items") or []), len(result.get("updates") or []),
        len(result.get("retractions") or [])))
    preferred = [f for f in ("result.json", "report.md", "replay.md", "trace.jsonl") if f in outputs]
    shown = preferred if preferred else outputs[:4]
    print("outputs=%s" % ",".join(shown))
    return 0 if wrote_any else 1


if __name__ == "__main__":
    sys.exit(main())
