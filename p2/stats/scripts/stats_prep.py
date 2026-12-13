#!/usr/bin/env python3
"""stats_prep.py —— 读数据与分析要求，做描述统计与前提体检，给出可复算的数字。

不调用模型。输出：
  work/plan.json    数据结构（列/行/缺失）、来源溯源（数据集族/版本/SQLite 库表列）、
                    分组描述统计、前提体检结果、候选检验、待确认项
  work/data.json    逐行原始数据（供复算与溯源；不改写、不插补）

输入源由 `datasource.py` 统一适配：
  case.json 内嵌 rows/table → SQLite(.db/.sqlite) → 分隔符文本 → UCI CSV 快照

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
import datasource as DS  # noqa: E402
import statkit as K  # noqa: E402
import tabular as T  # noqa: E402

# 窄编码控制台（Windows 默认 GBK）会把中文/特殊符号打成 UnicodeEncodeError，
# 让一个本来正确的运行变成 rc=1。把自身输出改成 utf-8 + replace，只影响显示。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                            # noqa: BLE001
        pass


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

    picked = DS.resolve_source(input_dir, case)
    prov = picked.get("provenance") or {}
    rows = picked.get("rows") or []
    task_md = picked.get("task_md") or DS.read_task_md(input_dir)
    notes7 = []

    if picked.get("status") != "ok" or not rows:
        reason = picked.get("failed") or picked.get("reason") or "no_data"
        # 提示性细节：把真实原因（哪个文件/哪张表读不出来）提到 reason 里，
        # 而不是只留在 reason_detail，避免读者按 SKILL 的 Failure modes 表找不到对应行。
        low = str(reason)
        if low.startswith("sqlite_read_failed"):
            short = "sqlite_read_failed"
        elif low.startswith("sqlite_table_empty"):
            short = "sqlite_table_empty"
        elif low.startswith("read_failed"):
            short = "read_failed"
        else:
            short = "no_data"
        detail = {
            "status": "failed",
            "reason": short,
            "reason_detail": reason,
            "case_id": case_id,
            "output_contract": contract,
            "provenance": prov,
            "trace": prov.get("trace"),
            "where_we_looked": list((prov.get("trace") or {}).get("candidates") or []),
            "next_step": ("在 /input 或 /input/materials 下提供数据源：分隔符文本、"
                          ".db/.sqlite 数据库，或 case.json 的 rows/table"),
        }
        K.write_json(os.path.join(args.out, "plan.json"), detail)
        print(json.dumps({"status": "failed", "reason": detail["reason"], "case_id": case_id,
                          "reason_detail": reason}, ensure_ascii=False))
        return 2

    columns = list(rows[0].keys())
    data_quality = picked.get("data_quality") or DS.scan_placeholder(rows, columns)
    refusal = None
    if data_quality.get("placeholder_suspect"):
        refusal = {
            "code": "repeated_placeholder_rows",
            "message": ("输入疑似旧案例的「重复三行占位符」：%s。"
                        "本包如实报告并拒绝把它当作真实数据计算推断统计量；"
                        "只允许降级为 descriptive_only，且必须在结论里写明该限制。"
                        % "；".join(data_quality.get("reasons") or [])),
            "evidence": data_quality,
        }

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
    # V7：无表头数据列名是数据值，case.json 里的列指示要按列位置解析
    if (picked.get("notation_detail") or {}).get("has_header") is False:
        g2, v2, why = T.resolve_analysis_columns(columns, case)
        if g2 or v2:
            if g2:
                group_key = g2
            if v2:
                value_key = v2
            column_resolution = {"group_key": group_key, "value_key": value_key, "how": why}
        else:
            column_resolution = {"group_key": group_key, "value_key": value_key,
                                 "how": "列指示无法解析：%s；沿用自动推断" % why}
            notes7.append("无表头数据未能按 case.json 解析列指示（%s），沿用自动推断" % why)
        columns_note = (f"无表头：列名来自 {prov.get('header_source')}；"
                        f"分组列/数值列=%s/%s" % (group_key, value_key))
    else:
        column_resolution = None
        columns_note = None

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

    forbidden = []
    if not group_key or not value_key:
        forbidden.append("缺少可用的分组列或数值列，无法做组间比较")
    if data_quality.get("placeholder_suspect"):
        forbidden.append("输入疑似重复占位符，禁止据此计算推断统计量（只能 descriptive_only）")
    if desc and min(s["n"] for s in desc.values()) < 5:
        forbidden.append("组内 n < 5，不宜使用参数检验（改 mann_whitney_u 或 descriptive_only）")

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "output_contract": contract,        "task": str(case.get("task") or "")[:1200],
        "task_md_found": bool(task_md.get("found")),
        "task_md_file": task_md.get("file"),
        "design": str(case.get("design") or case.get("study_design") or ""),
        "data": {
            "source": picked["source"],
            "source_kind": picked["kind"],
            "rows": len(rows),
            "columns": columns,
            "numeric_columns": numeric_cols,
            "categorical_columns": group_cols,
            "guessed_group_key": group_key,
            "guessed_value_key": value_key,
            "missing_by_column": missing_by_col,
        },
        "provenance": prov,
        "data_quality": data_quality,
        "input_refusal": refusal,
        "notation": picked.get("notation_detail") or (prov.get("trace") or {}).get("notation"),
        "column_resolution": column_resolution,
        "notation_notes": notes7,
        "task_md": task_md,
        "descriptives": desc,
        "assumptions": assumptions,
        "candidate_tests": K.TESTS,
        "forbidden": forbidden,
        "units_evidence": DS.unit_evidence(prov),
        "environment": DS.environment_record(os.path.dirname(os.path.abspath(__file__))),
        "rules": [
            "S01 每个统计量都要能从 work/data.json 复算，或指向已给出的值",
            "S02 检验前先体检：组内 n、缺失、正态性提示、方差齐性；不过就换非参数或只做描述",
            "S03 缺失策略必须声明并被遵守（成对删除 / 列表删除 / 不处理）；本包不做插补",
            "S04 非随机设计不得用因果语言；观察性差异只能说关联",
            "S05 多重比较要说明是否校正；只给 P 值不给效应量会被判不完整",
            "S06 置信区间只能由原始数据计算，不能从 P 值反推",
            "S07 输入可能是 SQLite 库文件：必须写明用的库（含 sha256）、表、列",
            "S08 识别到公开数据集要如实记录来源与版本；Iris 要标明 bezdek 变体或已知勘误版本",
            "S09 疑似「重复三行占位符」必须如实报告并拒绝据此计算推断统计量",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "data.json"), {"case_id": case_id, "rows": rows})

    out = {
        "status": "refused_placeholder" if refusal else "ok",
        "case_id": case_id, "rows": len(rows),
        "source": picked["source"], "source_kind": picked["kind"],
        "dataset_family": prov.get("dataset_family"),
        "dataset_version": prov.get("dataset_version"),
        "row_count_match": prov.get("row_count_match"),
        "table": (prov.get("trace") or {}).get("table"),
        "group_key": group_key, "value_key": value_key,
        "groups": {g: s["n"] for g, s in (desc or {}).items()},
        "missing_values": missing_values,
        "placeholder_suspect": bool(data_quality.get("placeholder_suspect")),
        "refusal": (refusal or {}).get("code"),
        "forbidden": forbidden,
        "assumptions": [a["check"] for a in assumptions],
        "work": os.path.abspath(args.out),
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
