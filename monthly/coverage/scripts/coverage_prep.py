#!/usr/bin/env python3
"""coverage_prep.py —— 冻结参考集、读检索日志与结果，算命中矩阵，给漏检候选。

不调用模型。输出：
  work/plan.json    参考集（冻结版本+哈希）、查询日志、结果集、命中矩阵、统计（覆盖率/遗漏率）、漏检候选
  work/materials.json 原始材料核对视图（参考集/结果 逐条留存）
  work/frozen_refset.json 冻结的参考集（含 sha256），用于"分母是否被事后改动"的核验

用法：
    python scripts/coverage_prep.py --input /input --out /app/work
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import covkit as K  # noqa: E402


def freeze(items):
    blob = json.dumps(items, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input")
    ap.add_argument("--case")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    input_dir = os.path.abspath(args.input or os.path.dirname(os.path.abspath(args.case)))
    case = K.read_json(args.case or os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    case_id = case.get("case_id") or case.get("id") or os.path.basename(input_dir)
    contract = case.get("output_contract") or case.get("contract") or {}

    ref_path = K.find_file(input_dir, ["reference-set.json", "reference_set.json", "known-set.json", "refset.json"])
    res_path = K.find_file(input_dir, ["search-results.json", "results.json", "records.json"])
    qry_path = K.find_file(input_dir, ["queries.json", "query-log.json", "search-log.json", "iterations.json"])
    md_path = K.find_file(input_dir, ["search-strategy.md", "protocol.md", "task.md"])

    refs = K.parse_reference_set(K.read_json(ref_path, default=[])) if ref_path else \
        K.parse_reference_set(case.get("reference_set") or case.get("known") or [])
    results = K.parse_results(K.read_json(res_path, default=[])) if res_path else \
        K.parse_results(case.get("results") or [])
    queries = K.parse_queries(K.read_json(qry_path, default=[])) if qry_path else \
        K.parse_queries(case.get("queries") or [])

    if not refs or not results:
        reason = "no_reference_set" if not refs else "no_results"
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": reason, "case_id": case_id})
        print(json.dumps({"status": "failed", "reason": reason, "case_id": case_id}, ensure_ascii=False))
        return 2

    # 命中矩阵：每条参考条目在结果集里找最可能的匹配
    matrix, misses = [], []
    for ref in refs:
        best = {"kind": "none", "score": 0.0, "result_id": None}
        for r in results:
            kind, score = K.match_kind(ref, r)
            if score > best["score"]:
                best = {"kind": kind, "score": round(score, 3), "result_id": r["result_id"],
                        "source": r.get("source", ""), "query_id": r.get("query_id", "")}
        row = {"ref_id": ref["ref_id"], "title": ref.get("title", ""), "year": ref.get("year", ""),
               "doi": K.norm_doi(ref.get("doi")), "status": "hit" if best["kind"] != "none" else "miss",
               "match": best}
        matrix.append(row)
        if row["status"] == "miss":
            misses.append({"ref_id": ref["ref_id"], "title": ref.get("title", ""),
                           "year": ref.get("year", ""), "doi": K.norm_doi(ref.get("doi"))})

    hits = sum(1 for m in matrix if m["status"] == "hit")
    coverage = hits / len(matrix)
    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "output_contract": contract,
        "frozen": {
            "reference_set_size": len(refs),
            "reference_set_sha256": freeze(refs),
            "results_size": len(results),
            "queries_size": len(queries),
            "sources": sorted({r.get("source", "") for r in results if r.get("source")}),
        },
        "paths": {
            "reference_set": os.path.relpath(ref_path, input_dir) if ref_path else "",
            "results": os.path.relpath(res_path, input_dir) if res_path else "",
            "queries": os.path.relpath(qry_path, input_dir) if qry_path else "",
            "notes": os.path.relpath(md_path, input_dir) if md_path else "",
        },
        "queries": queries,
        "matrix": matrix,
        "misses": misses,
        "stats": {
            "hits": hits,
            "reference_total": len(matrix),
            "coverage": round(coverage, 4),
            "miss_rate": round(1 - coverage, 4),
        },
        "miss_causes": K.MISS_CAUSES,
        "rules": [
            "V01 分母只能来自冻结的参考集（reference_set_sha256），不得用检索结果反推分母",
            "V02 未命中条目保留在清单里并归类原因，不得当作不相关划掉",
            "V03 漏检归类要落到具体查询/字段/时间窗/来源，不能只写「数据库覆盖不足」",
            "V04 补检必须带来实质新增（新命中的 ref_id），同义词重跑不算补检",
            "V05 不得声称已实时覆盖全部数据库或无遗漏",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "frozen_refset.json"),
                 {"case_id": case_id, "sha256": plan["frozen"]["reference_set_sha256"], "items": refs})
    K.write_json(os.path.join(args.out, "materials.json"),
                 {"reference_set": refs, "results": results, "queries": queries})

    print(json.dumps({
        "status": "ok", "case_id": case_id,
        "reference_total": len(matrix), "results": len(results), "queries": len(queries),
        "hits": hits, "coverage": round(coverage, 4), "misses": len(misses),
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
