#!/usr/bin/env python3
"""clean_prep.py —— 确定性预处理：读入抽取记录，规范列名，标出所有"需要裁决"的地方。

不调用模型。输出：
  work/rows.json      逐行归一后的原始记录（raw 永远保留）
  work/plan.json      列映射、单位现状、单位换算建议、缺值/越界/区间、重复候选
  work/issues.md      人读的问题清单

用法：
    python scripts/clean_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_kit as K  # noqa: E402

TARGET_UNITS = {
    "concentration": "mM",
    "mass_conc": "g/L",
    "time": "h",
    "temperature": "K",
    "pressure": "kPa",
    "ratio": "fraction",
    "mass": "g",
    "length": "mm",
    "dimensionless": "dimensionless",
}


def load_field_map(explicit=None):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in [explicit, os.path.join(here, "references", "field-map.json")]:
        if p and os.path.exists(p):
            data = K.read_json(p, default={})
            if data:
                return data
    return {"fields": {}, "allowed_units": {}}


def collect_rows(case, case_path):
    """从 case.json / materials/ 里找表格。"""
    rows, src = [], ""
    if isinstance(case, dict):
        for key in ("rows", "records", "data", "table", "items"):
            v = case.get(key)
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v, f"case.json:{key}"
            if isinstance(v, str) and ("\n" in v) and ("," in v or "\t" in v):
                return K.parse_csv(v), f"case.json:{key}"
    base = os.path.dirname(os.path.abspath(case_path))
    for d in ("materials", base):
        for pat in ("*.csv", "*.tsv", "*.txt", "*.json"):
            for p in sorted(glob.glob(os.path.join(d, pat))):
                if os.path.abspath(p) == os.path.abspath(case_path):
                    continue
                raw = K.read_text(p)
                if p.endswith(".json"):
                    j = K.read_json(p, default=None)
                    if isinstance(j, list) and j and isinstance(j[0], dict):
                        return j, f"file:{os.path.relpath(p, base)}"
                    continue
                if "," in raw or "\t" in raw:
                    parsed = K.parse_csv(raw)
                    if parsed:
                        rows, src = parsed, f"file:{os.path.relpath(p, base)}"
    return rows, src


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--field-map")
    args = ap.parse_args()

    case = K.read_json(args.case, default={}) or {}
    fm = load_field_map(args.field_map)
    fields = fm.get("fields", {})
    allowed = fm.get("allowed_units", {})

    rows, src = collect_rows(case, args.case)
    if not rows:
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": "no_rows", "case_id": _cid(case, args.case)})
        print(json.dumps({"status": "failed", "reason": "no_rows"}, ensure_ascii=False))
        return 2

    # 列名 → 规范字段
    columns = list(rows[0].keys())
    mapping, unmapped = {}, []
    for col in columns:
        nc = K.norm_key(col)
        hit = None
        for canon, syns in fields.items():
            if nc in {K.norm_key(s) for s in syns} or nc == K.norm_key(canon):
                hit = canon
                break
        if hit:
            mapping[col] = hit
        else:
            unmapped.append(col)

    # 逐行检查
    out_rows, issues, conv, dup_keys = [], [], [], {}
    for i, row in enumerate(rows, 1):
        rid = f"R{i:03d}"
        canon = {}
        for col, field in mapping.items():
            canon.setdefault(field, K.text(row.get(col)).strip())
        raw_value = canon.get("value", "")
        raw_unit = canon.get("unit", "")
        parsed = K.parse_number(raw_value)
        rec = {
            "row_id": rid,
            "input": {k: v for k, v in row.items()},
            "canonical": canon,
            "value_parsed": parsed,
        }
        out_rows.append(rec)

        if parsed["kind"] == "missing":
            issues.append({"row_id": rid, "kind": "missing_value", "field": "value",
                           "detail": "数值为空：保持空缺，不推断"})
        elif parsed["kind"] in ("range", "pm"):
            issues.append({"row_id": rid, "kind": "range_value", "field": "value",
                           "detail": f"区间/± 值（{parsed['raw']}）：不自动取中值，需确认是否允许 point estimate"})
        elif parsed["kind"] == "text":
            issues.append({"row_id": rid, "kind": "non_numeric_value", "field": "value",
                           "detail": f"无法解析为数值：{parsed['raw'][:40]}"})

        if raw_unit:
            cu, dim, factor, offset, reason = K.unit_info(raw_unit)
            if not cu:
                issues.append({"row_id": rid, "kind": "unknown_unit", "field": "unit",
                               "detail": f"单位无法识别：{raw_unit}（{reason}）"})
            else:
                target = TARGET_UNITS.get(dim) if isinstance(dim, str) else None
                if target and cu != target and parsed["kind"] in ("scalar", "range", "pm"):
                    conv.append({"row_id": rid, "from": cu, "to": target, "dimension": dim})

        # 重复候选：材料 + 指标 + 条件 + 实验 全同 → 可能是重复记录
        key_parts = [K.norm_key(canon.get(f, "")) for f in ("material", "metric", "condition", "experiment")]
        key = "|".join(key_parts)
        if any(key_parts[:2]):
            dup_keys.setdefault(key, []).append(rid)

    dup_candidates = [
        {"candidate_id": f"D{n:02d}", "key": key, "rows": ids,
         "note": "同材料+指标+条件+实验出现多行：可能是重复录入，也可能是一次记录的多次读数；"
                 "只有确认是**重复记录**才合并，不同实验必须保留"}
        for n, (key, ids) in enumerate((kv for kv in dup_keys.items() if len(kv[1]) > 1), 1)
    ]

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": _cid(case, args.case),
        "source": src,
        "row_count": len(out_rows),
        "columns": columns,
        "field_mapping": mapping,
        "unmapped_columns": unmapped,
        "target_units": {k: v for k, v in TARGET_UNITS.items()},
        "allowed_units": allowed,
        "conversions": conv,
        "issues": issues,
        "duplicate_candidates": dup_candidates,
        "rules": [
            "R01 列名按 references/field-map.json 归一；无法映射的列进待确认清单，不猜",
            "R02 单位换算只新增列，原始值保留在 input 中",
            "R03 缺值保持空缺（null），不填补、不推断",
            "R04 区间与 ± 值不自动取中值；确认后才允许 point estimate 并记录理由",
            "R05 重复记录合并必须有判定键与理由；不同实验的相同读数保留为两行",
            "R06 每个改动都写进 change_log.json，带 rule_id 与输入行号",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "rows.json"), out_rows)

    lines = ["# 清洗预处理清单", "", f"- 来源：`{src}`", f"- 行数：{len(out_rows)}", ""]
    if mapping:
        lines += ["## 列映射", "", "| 原列 | 规范字段 |", "|---|---|"]
        lines += [f"| `{c}` | `{f}` |" for c, f in mapping.items()]
    if unmapped:
        lines += ["", "## 未映射列（需确认）", ""] + [f"- `{c}`" for c in unmapped]
    if conv:
        lines += ["", "## 需要换算的行", "", "| 行 | 原单位 | 目标单位 | 维度 |", "|---|---|---|---|"]
        lines += [f"| {c['row_id']} | {c['from']} | {c['to']} | {c['dimension']} |" for c in conv]
    if issues:
        lines += ["", "## 问题清单", ""] + [f"- {i['row_id']} `{i['kind']}` {i['detail']}" for i in issues]
    if dup_candidates:
        lines += ["", "## 重复候选", ""] + [f"- {d['candidate_id']} 行 {d['rows']}（{d['key']}）" for d in dup_candidates]
    with open(os.path.join(args.out, "issues.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print(json.dumps({
        "status": "ok",
        "case_id": plan["case_id"],
        "source": src,
        "rows": len(out_rows),
        "mapped_fields": len(mapping),
        "unmapped": len(unmapped),
        "conversions": len(conv),
        "issues": len(issues),
        "duplicates": len(dup_candidates),
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


def _cid(case, path):
    if isinstance(case, dict):
        for k in ("case_id", "id", "name"):
            if case.get(k):
                return str(case[k])
    return os.path.basename(os.path.dirname(os.path.abspath(path)))


if __name__ == "__main__":
    sys.exit(main())
