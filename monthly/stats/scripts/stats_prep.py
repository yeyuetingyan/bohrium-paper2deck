#!/usr/bin/env python3
"""stats_prep.py —— 读数据与分析要求，做描述统计与前提体检，给出可复算的数字。

不调用模型。输出：
  work/plan.json    数据结构（列/行/缺失）、分组描述统计、前提体检结果、候选检验、待确认项
  work/data.json    逐行原始数据（供复算与溯源）

用法：
    python scripts/stats_prep.py --input /input --out /app/work
    python scripts/stats_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import statkit as K  # noqa: E402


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

    rows = []
    src = ""
    if isinstance(case.get("rows"), list):
        rows, src = case["rows"], "case.json:rows"
    elif isinstance(case.get("table"), str):
        rows, src = K.parse_table(case["table"]), "case.json:table"
    if not rows:
        p = K.find_file(input_dir, ["data.csv", "data.tsv", "measurements.csv", "data.txt"])
        if p:
            rows, src = K.parse_table(K.read_text(p)), os.path.relpath(p, input_dir)
    if not rows:
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": "no_data", "case_id": case_id})
        print(json.dumps({"status": "failed", "reason": "no_data", "case_id": case_id}, ensure_ascii=False))
        return 2

    columns = list(rows[0].keys())
    numeric_cols, group_cols = [], []
    for c in columns:
        vals = [K.num(r.get(c)) for r in rows]
        ok = sum(1 for v in vals if v is not None)
        if ok >= max(2, int(0.5 * len(rows))):
            numeric_cols.append(c)
        else:
            group_cols.append(c)

    # 猜测分组列与数值列：分组列取基数最小的分类列
    group_key = None
    for c in sorted(group_cols, key=lambda col: len({str(r.get(col)) for r in rows})):
        card = len({str(r.get(c)) for r in rows})
        if 2 <= card <= max(2, len(rows) // 2):
            group_key = c
            break
    value_key = numeric_cols[-1] if numeric_cols else None
    if isinstance(case.get("group_key"), str) and case["group_key"] in columns:
        group_key = case["group_key"]
    if isinstance(case.get("value_key"), str) and case["value_key"] in columns:
        value_key = case["value_key"]

    desc, missing_values = ({}, 0)
    if group_key and value_key:
        desc, missing_values = K.dataframe_stats(rows, group_key, value_key)

    missing_by_col = {c: sum(1 for r in rows if K.num(r.get(c)) is None) for c in numeric_cols}

    assumptions = []
    if desc:
        for g, s in desc.items():
            assumptions.append({"check": f"normality_hint[{g}]", "n": s["n"],
                                "shapiro_like_ok": K.shapiro_ok([K.num(r.get(value_key)) for r in rows
                                                                 if str(r.get(group_key)) == g
                                                                 and K.num(r.get(value_key)) is not None])})
        ns = [s["n"] for s in desc.values()]
        assumptions.append({"check": "min_group_n", "value": min(ns),
                            "ok": min(ns) >= 5, "note": "组内 n<5 时不宜做参数检验"})
        assumptions.append({"check": "missing_rate",
                            "value": round(missing_values / max(1, len(rows)), 4),
                            "ok": missing_values == 0,
                            "note": "有缺失时必须声明缺失策略（成对删除/列表删除/不处理）"})

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "output_contract": contract,
        "task": str(case.get("task") or "")[:1200],
        "design": str(case.get("design") or case.get("study_design") or ""),
        "data": {
            "source": src,
            "rows": len(rows),
            "columns": columns,
            "numeric_columns": numeric_cols,
            "categorical_columns": group_cols,
            "guessed_group_key": group_key,
            "guessed_value_key": value_key,
            "missing_by_column": missing_by_col,
        },
        "descriptives": desc,
        "assumptions": assumptions,
        "candidate_tests": K.TESTS,
        "rules": [
            "S01 每个统计量都要能从 work/data.json 复算，或指向已给出的值",
            "S02 检验前先体检：组内 n、缺失、正态性提示、方差齐性；不过就换非参数或只做描述",
            "S03 缺失策略必须声明并被遵守（成对删除 / 列表删除 / 不处理）",
            "S04 非随机设计不得用因果语言；观察性差异只能说关联",
            "S05 多重比较要说明是否校正；只给 P 值不给效应量会被判不完整",
            "S06 置信区间只能由原始数据计算，不能从 P 值反推",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "data.json"), {"case_id": case_id, "rows": rows})

    print(json.dumps({
        "status": "ok", "case_id": case_id, "rows": len(rows),
        "group_key": group_key, "value_key": value_key,
        "groups": {g: s["n"] for g, s in (desc or {}).items()},
        "missing_values": missing_values,
        "assumptions": [a["check"] for a in assumptions],
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
