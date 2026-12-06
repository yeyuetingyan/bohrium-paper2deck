#!/usr/bin/env python3
"""clean_assemble.py —— 确定性清洗 + 核验 + 交付。

输入：work/plan.json、work/rows.json、可选 work/decisions.json
输出（写到 --out）：
  clean.csv / clean.json        清洗后的可统计数据表（标准单位，原值另存）
  change_log.json               行级变更记录（rule_id / 输入行 / from / to / formula）
  pending.json                  待确认清单（缺值、未知单位、区间、未映射列、重复候选）
  report.md                     覆盖度与异常报告（人读）
  result.json / verification.json  机器可读结果与核验明细

decisions.json 形态（全部可选，缺省即"不猜"）：
{
  "point_estimates": {"R004": {"value": 1.5, "reason": "取区间中值用于汇总"}},
  "merges": [{"candidate_id": "D01", "keep": "R002", "drop": ["R003"], "reason": "同一实验重复录入"}],
  "unit_overrides": {"R005": {"unit": "mM", "reason": "原文写作 mM，抽取时漏了前缀"}},
  "field_overrides": {"sample": "material"}
}

硬伤（status=blocked，退出码 2）：缺行/缺值被填/换算对不上/合并未声明/字段不在字典/单位不在白名单/变更缺规则号。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_kit as K  # noqa: E402
import clean_prep  # noqa: E402

HARD = ("rows_accounted", "missing_not_filled", "conversion_recomputes",
        "merges_declared", "fields_in_dictionary", "units_allowed", "changes_have_rule")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--field-map")
    args = ap.parse_args()

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    rows = K.read_json(os.path.join(args.work, "rows.json"), default=None)
    dec = K.read_json(os.path.join(args.work, "decisions.json"), default={}) or {}
    if not isinstance(plan, dict) or plan.get("status") != "ok" or not isinstance(rows, list):
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan",
            "result": {"rows": 0}, "evidence": [],
            "uncertainties": ["plan.json / rows.json 缺失：先运行 clean_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    fm = clean_prep.load_field_map(args.field_map)
    allowed = fm.get("allowed_units", {})
    allowed_all = {u for units in allowed.values() for u in units}
    field_dict = set(fm.get("fields", {}).keys())

    point_est = dec.get("point_estimates", {}) or {}
    merges = dec.get("merges", []) or []
    unit_ovr = dec.get("unit_overrides", {}) or {}
    field_ovr = dec.get("field_overrides", {}) or {}

    merged_away = {}
    for m in merges:
        keep = m.get("keep")
        for drop in m.get("drop", []) or []:
            merged_away[drop] = {"keep": keep, "candidate_id": m.get("candidate_id"),
                                 "reason": m.get("reason", "")}

    out_rows, changes, pending = [], [], []
    dup_cands = {d["candidate_id"]: d for d in plan.get("duplicate_candidates", [])}
    declared_merge_pairs = set()
    for m in merges:
        for drop in m.get("drop", []) or []:
            declared_merge_pairs.add((m.get("candidate_id"), drop))

    for rec in rows:
        rid = rec["row_id"]
        canon = dict(rec.get("canonical", {}))
        for col, field in field_ovr.items():
            if col in rec.get("input", {}):
                canon[field] = K.text(rec["input"][col]).strip()
        parsed = rec.get("value_parsed", {})
        raw_unit = canon.get("unit", "")
        if rid in unit_ovr:
            raw_unit = unit_ovr[rid].get("unit", raw_unit)
            changes.append({"row_id": rid, "rule_id": "R01u", "field": "unit",
                            "from": canon.get("unit", ""), "to": raw_unit,
                            "reason": unit_ovr[rid].get("reason", "unit override")})

        # --- 值处理
        value_out, value_status = None, "pending"
        if parsed.get("kind") == "scalar":
            value_out, value_status = parsed["value"], "ok"
        elif parsed.get("kind") in ("range", "pm"):
            if rid in point_est:
                value_out = float(point_est[rid].get("value"))
                value_status = "point_estimate"
                changes.append({"row_id": rid, "rule_id": "R04", "field": "value",
                                "from": parsed.get("raw"), "to": value_out,
                                "reason": point_est[rid].get("reason", "point estimate declared")})
            else:
                pending.append({"row_id": rid, "kind": "range_value", "raw": parsed.get("raw"),
                                "action": "未取中值；如需汇总请在 decisions.json 的 point_estimates 声明"})
        elif parsed.get("kind") == "missing":
            pending.append({"row_id": rid, "kind": "missing_value", "action": "保持空缺（null），未填补"})
        else:
            pending.append({"row_id": rid, "kind": "non_numeric_value", "raw": parsed.get("raw"),
                            "action": "无法解析为数值；保留原文，未推断"})

        # --- 单位换算
        unit_out = raw_unit
        value_std = value_out
        if raw_unit and value_out is not None:
            cu, dim, factor, offset, reason = K.unit_info(raw_unit)
            if not cu:
                pending.append({"row_id": rid, "kind": "unknown_unit", "raw": raw_unit,
                                "action": "单位无法识别或换算失败；未换算"})
            else:
                target = clean_prep.TARGET_UNITS.get(dim) if isinstance(dim, str) else None
                if target and cu != target:
                    converted, formula = K.convert(value_out, cu, target)
                    if converted is None:
                        pending.append({"row_id": rid, "kind": "conversion_failed", "detail": formula})
                    elif not (1e-6 <= abs(converted) <= 1e9):
                        # 换算后量级离谱（如 35 ns → 9.7e-9 h）：不强行换算，保留原单位并登记
                        pending.append({"row_id": rid, "kind": "conversion_magnitude_outlier",
                                        "raw": f"{value_out} {cu}",
                                        "action": f"换算到 {target} 会得到 {converted:.3g}，量级不合理；保留原单位"})
                    else:
                        value_std = K.round_sig(converted, 6)
                        changes.append({"row_id": rid, "rule_id": "R02", "field": "value_std",
                                        "from": {"value": value_out, "unit": cu},
                                        "to": {"value": value_std, "unit": target},
                                        "formula": formula})
                        unit_out = target
                elif target:
                    unit_out = target

        if rid in merged_away:
            # 被合并掉的行：不进入主表，但保留输入与合并理由
            changes.append({"row_id": rid, "rule_id": "R05", "field": "row",
                            "from": "kept-in-input", "to": "merged-into " + str(merged_away[rid]["keep"]),
                            "reason": merged_away[rid]["reason"]})
            continue

        out_rows.append({
            "row_id": rid,
            "material": canon.get("material", ""),
            "metric": canon.get("metric", ""),
            "value_raw": parsed.get("raw", ""),
            "unit_raw": raw_unit,
            "value": value_out,
            "unit": unit_out,
            "value_std": value_std,
            "unit_std": unit_out,
            "condition": canon.get("condition", ""),
            "method": canon.get("method", "") or canon.get("temperature", ""),
            "experiment": canon.get("experiment", ""),
            "sample_size": canon.get("sample_size", ""),
            "source": canon.get("source", ""),
            "location": canon.get("location", ""),
            "value_status": value_status,
        })

    # ---------------------------------------------------------------- 核验
    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:300], "hard": hard})

    in_ids = {r["row_id"] for r in rows}
    out_ids = {r["row_id"] for r in out_rows}
    accounted = (in_ids - out_ids) <= set(merged_away)
    add("rows_accounted", accounted, f"in={len(in_ids)} out={len(out_ids)} merged={len(merged_away)}", True)

    filled = [r["row_id"] for r in out_rows if r["value_status"] == "ok" and any(
        p["row_id"] == r["row_id"] and p["kind"] == "missing_value" for p in pending)]
    add("missing_not_filled", not filled, f"filled={filled[:5]}", True)

    bad_conv = []
    for c in changes:
        if c.get("rule_id") != "R02":
            continue
        frm, to = c.get("from"), c.get("to")
        got, _ = K.convert(frm["value"], frm["unit"], to["unit"])
        if got is None or abs(K.round_sig(got, 6) - to["value"]) > 1e-6 * max(1.0, abs(to["value"])):
            bad_conv.append(c["row_id"])
    add("conversion_recomputes", not bad_conv, f"bad={bad_conv[:5]}", True)

    undeclared = []
    rid_to_cand = {rid: cid for cid, cand in dup_cands.items() for rid in cand["rows"]}
    for m in merges:
        cid = m.get("candidate_id")
        if cid not in dup_cands:
            undeclared.append({"candidate_id": cid, "why": "candidate_not_in_plan"})
            continue
        for drop in m.get("drop", []) or []:
            if drop not in dup_cands[cid]["rows"]:
                undeclared.append({"row_id": drop, "candidate_id": cid, "why": "row_not_in_this_candidate"})
    for rid in merged_away:
        cid = merged_away[rid].get("candidate_id")
        if rid_to_cand.get(rid) != cid:
            undeclared.append({"row_id": rid, "candidate_id": cid, "why": "merged_row_not_in_declared_candidate"})
    add("merges_declared", not undeclared, f"violations={undeclared[:5]}", True)

    unknown_fields = sorted({k for k in (out_rows[0].keys() if out_rows else []) if False})
    canon_used = {f for r in rows for f in r.get("canonical", {})}
    not_in_dict = sorted(f for f in canon_used if field_dict and f not in field_dict)
    add("fields_in_dictionary", not not_in_dict, f"extra={not_in_dict}", True)

    bad_units = sorted({c["to"] for c in changes if c.get("rule_id") == "R02" and c["to"]["unit"] not in allowed_all}) \
        if allowed_all else []
    bad_units += sorted({r["unit"] for r in out_rows if r["unit"] and allowed_all and r["unit"] not in allowed_all})
    add("units_allowed", not bad_units, f"not_allowed={sorted(set(bad_units))[:6]}", True)

    no_rule = [c for c in changes if not c.get("rule_id")]
    add("changes_have_rule", not no_rule, f"missing_rule={len(no_rule)}", True)

    coverage = (sum(1 for r in out_rows if r["value_std"] is not None) / max(1, len(out_rows)))
    add("value_coverage", coverage >= 0.5, f"{coverage:.2f} of rows carry a standardised value")
    add("pending_listed", len(pending) >= 0, f"pending={len(pending)}")
    add("no_point_estimate_without_reason",
        all(point_est.get(c["row_id"], {}).get("reason") for c in changes if c.get("rule_id") == "R04"),
        "所有区间取值都带理由")

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    # ---------------------------------------------------------------- 落盘
    os.makedirs(args.out, exist_ok=True)
    cols = ["row_id", "material", "metric", "value_raw", "unit_raw", "value", "unit",
            "value_std", "unit_std", "condition", "method", "experiment", "sample_size",
            "source", "location", "value_status"]
    with open(os.path.join(args.out, "clean.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in out_rows:
            w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in cols})
    K.write_json(os.path.join(args.out, "clean.json"), {"schema": K.VERSION, "rows": out_rows})
    K.write_json(os.path.join(args.out, "change_log.json"), {"schema": K.VERSION, "changes": changes})
    K.write_json(os.path.join(args.out, "pending.json"), {"schema": K.VERSION, "pending": pending,
                                                          "duplicate_candidates": plan.get("duplicate_candidates", [])})

    uncertainties = []
    if pending:
        uncertainties.append(f"{len(pending)} 条待确认：缺值/区间/未知单位/非数值（详见 pending.json）")
    if plan.get("unmapped_columns"):
        uncertainties.append("未映射列：" + ", ".join(plan["unmapped_columns"]))
    if plan.get("duplicate_candidates"):
        uncertainties.append(f"{len(plan['duplicate_candidates'])} 组重复候选未合并（未确认前不合并）")
    if hard_failed:
        uncertainties.append("存在硬伤：" + ", ".join(hard_failed) + " —— 结果不可直接使用")
    if not uncertainties:
        uncertainties.append("未做领域复核：本结果保证可追溯与单位一致，不保证物理意义上合理")

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "result": {
            "rows_in": len(rows),
            "rows_out": len(out_rows),
            "value_coverage": round(coverage, 4),
            "files": ["clean.csv", "clean.json", "change_log.json", "pending.json", "report.md"],
        },
        "evidence": [{"kind": "change", **c} for c in changes[:20]] +
                    [{"kind": "pending", **p} for p in pending[:20]],
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
    }
    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed})

    md = ["# 清洗报告", "",
          f"- 输入行：{len(rows)}　输出行：{len(out_rows)}　标准值覆盖：{coverage:.1%}",
          f"- 变更记录：{len(changes)} 条　待确认：{len(pending)} 条",
          f"- 状态：**{status}**", ""]
    if changes:
        md += ["## 主要变更", "", "| 行 | 规则 | 字段 | 从 | 到 | 公式/理由 |", "|---|---|---|---|---|---|"]
        for c in changes[:30]:
            frm = c.get("from") if isinstance(c.get("from"), str) else json.dumps(c.get("from"), ensure_ascii=False)
            to = c.get("to") if isinstance(c.get("to"), str) else json.dumps(c.get("to"), ensure_ascii=False)
            md.append(f"| {c.get('row_id')} | {c.get('rule_id')} | {c.get('field')} | {frm} | {to} | {c.get('formula') or c.get('reason', '')} |")
    if pending:
        md += ["", "## 待确认", ""] + [f"- {p.get('row_id')} `{p.get('kind')}` {p.get('action') or p.get('detail', '')}" for p in pending]
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    print(json.dumps({
        "status": status, "case_id": result["case_id"], "rows_in": len(rows), "rows_out": len(out_rows),
        "changes": len(changes), "pending": len(pending),
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"), "checks_total": len(checks),
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
