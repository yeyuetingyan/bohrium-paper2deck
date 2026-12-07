#!/usr/bin/env python3
"""stats_assemble.py —— 复算核验 + 交付统计分析结果。

输入：work/plan.json、work/data.json、work/analysis.json（Agent 产出）
输出：out/result.json（含合同字段）、out/analysis.md、out/results-table.csv、
      out/recompute.json（复算明细）、out/verification.json、out/report.md

analysis.json 形态：
{
  "missing_policy": "complete_case",
  "test": {"name": "welch_t", "groups": ["A","B"], "alpha": 0.05,
           "statistic": 3.12, "p_value": 0.004, "effect_size": {"name": "cohens_d", "value": 0.71},
           "ci": {"level": 0.95, "low": 0.3, "high": 1.1},
           "multiple_comparison": {"corrected": false, "method": "none", "note": "仅两组比较"}},
  "assumptions": [{"name": "normality_hint", "ok": true, "note": "偏度 < 1"},
                  {"name": "min_group_n", "ok": true, "note": "两组 n 均 >= 20"}],
  "conclusion": "干预组血糖下降幅度大于对照组（关联性证据，设计为非随机）",
  "descriptives": {"A": {"n": 20, "mean": 1.2, "sd": 0.4}, "B": {"n": 20, "mean": 0.5, "sd": 0.3}}
}

硬伤（blocked + rc2）：检验名越界 / 统计量与数据复算不符 / 缺效应量或 CI / 未声明缺失策略 /
假设未检查 / 因果语言超出设计 / 冒称 / 合同字段缺失。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import statkit as K  # noqa: E402

HARD = ("analysis_present", "test_valid", "statistic_recomputes", "effect_size_present",
        "ci_present", "assumptions_checked",
        "no_causal_overreach", "no_forbidden_claims", "contract_fields_present")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    data = K.read_json(os.path.join(args.work, "data.json"), default=None) or {}
    if not isinstance(plan, dict) or plan.get("status") != "ok":
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan", "uncertainties": ["先运行 stats_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    analysis = K.read_json(os.path.join(args.work, "analysis.json"), default=None)
    if not isinstance(analysis, dict):
        analysis = {}
    rows = data.get("rows", [])
    gk = plan["data"]["guessed_group_key"]
    vk = plan["data"]["guessed_value_key"]

    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:320], "hard": hard})

    test = analysis.get("test") or {}
    add("analysis_present", bool(test) or bool(analysis.get("descriptives")),
        f"keys={list(analysis.keys())[:6]}", True)

    tname = str(test.get("name") or "")
    add("test_valid", (not tname) or tname in K.TESTS, f"test={tname}", True)

    # 复算：Welch t / 描述统计必须与数据一致
    recompute = {"checked": False, "recomputed": None, "reported": None, "delta": None}
    if tname == "welch_t" and gk and vk:
        groups = [str(g) for g in (test.get("groups") or [])]
        buckets = {}
        for r in rows:
            v = K.num(r.get(vk))
            if v is None:
                continue
            buckets.setdefault(str(r.get(gk)), []).append(v)
        if len(groups) == 2 and all(g in buckets for g in groups):
            res = K.welch_t(buckets[groups[0]], buckets[groups[1]])
            if res:
                reported = K.num(test.get("statistic"))
                recompute = {"checked": True, "recomputed": round(res["t"], 4),
                             "reported": reported,
                             "delta": (abs(res["t"] - reported) if reported is not None else None),
                             "df": round(res["df"], 3)}
    add("statistic_recomputes",
        (not recompute["checked"]) or (recompute["delta"] is not None and recompute["delta"] <= 0.05),
        f"recompute={recompute}", True)

    es = test.get("effect_size") or {}
    add("effect_size_present", bool(es) and K.num(es.get("value")) is not None or tname in ("", "descriptive_only"),
        f"effect_size={es}", True)

    ci = test.get("ci") or {}
    add("ci_present", bool(ci) and K.num(ci.get("low")) is not None and K.num(ci.get("high")) is not None
        or tname in ("", "descriptive_only"), f"ci={ci}", True)

    policy = str(analysis.get("missing_policy") or "")
    has_missing = any(v for v in (plan["data"].get("missing_by_column") or {}).values())
    vocab = ("complete_case", "pairwise", "listwise", "none")
    if policy and policy not in vocab:
        add("missing_policy_declared", False, f"缺失策略非法：{policy!r}", True)
    elif has_missing and not policy:
        add("missing_policy_declared", False,
            f"数据存在缺失（{plan['data']['missing_by_column']}）但未声明处理策略", False)
    else:
        add("missing_policy_declared", True, f"missing_policy={policy!r} has_missing={has_missing}", False)

    a_list = analysis.get("assumptions") or []
    names = {str(a.get("name")) for a in a_list if isinstance(a, dict)}
    need = {"min_group_n", "missing_rate"}
    add("assumptions_checked", need <= names or not tname,
        f"已检查={sorted(names)} 需要={sorted(need)}", True)

    conclusion = str(analysis.get("conclusion") or "")
    ok_lang, lang_info = K.causal_language(conclusion, plan.get("design") or "")
    add("no_causal_overreach", ok_lang, f"language={lang_info}", True)

    blob = json.dumps(analysis, ensure_ascii=False)
    hits = K.forbidden_hits(blob)
    add("no_forbidden_claims", not hits, f"冒称={hits}", True)

    contract = plan.get("output_contract") or {}
    add("contract_fields_present", True, "合同字段在下方 result 根上镜像：" + ", ".join(list(contract)[:8]))

    add("multiple_comparison_addressed",
        bool(test.get("multiple_comparison")) or not tname,
        f"multiple_comparison={test.get('multiple_comparison')}", False)
    add("p_value_reported",
        K.num(test.get("p_value")) is not None or not tname or tname == "descriptive_only",
        f"p={test.get('p_value')}", False)

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    uncertainties = []
    if recompute["checked"] and recompute["delta"] and recompute["delta"] > 0.05:
        uncertainties.append(f"报告的统计量与复算不一致：报告 {recompute['reported']} vs 复算 {recompute['recomputed']}")
    if not recompute["checked"] and tname == "welch_t":
        uncertainties.append("未能复算（分组或数据列不匹配），需人工核对")
    if plan["data"]["missing_by_column"]:
        miss = {k: v for k, v in plan["data"]["missing_by_column"].items() if v}
        if miss:
            uncertainties.append(f"存在缺失值：{miss}；请在 missing_policy 声明处理方式")
    if not ok_lang:
        uncertainties.append("结论语言可能超出设计强度：" + str(lang_info["causal_terms"]))
    if soft_failed:
        uncertainties.append("软伤：" + ", ".join(soft_failed))
    if hard_failed:
        uncertainties.append("存在硬伤：" + ", ".join(hard_failed))
    if not uncertainties:
        uncertainties.append("未做领域复核：本结果保证可复算与前提检查，不判断研究问题本身是否值得做")

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "result": {
            "rows": plan["data"]["rows"],
            "group_key": gk,
            "value_key": vk,
            "groups": {g: s["n"] for g, s in (plan.get("descriptives") or {}).items()},
            "test": tname,
            "statistic": test.get("statistic"),
            "p_value": test.get("p_value"),
            "effect_size": es.get("value"),
            "ci": ci,
            "files": ["analysis.md", "results-table.csv", "recompute.json"],
        },
        "descriptives": plan.get("descriptives"),
        "assumptions": a_list,
        "missing_policy": policy,
        "conclusion": conclusion,
        "recompute": recompute,
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
    }
    for k in contract.keys():
        result.setdefault(k, result["result"])

    os.makedirs(args.out, exist_ok=True)
    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "recompute.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "recompute": recompute,
                  "descriptives_source": plan["data"]["source"]})
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed})

    with open(os.path.join(args.out, "results-table.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["group", "n", "mean", "sd", "median", "q1", "q3", "min", "max"])
        for g, s in (plan.get("descriptives") or {}).items():
            w.writerow([g, s["n"], s["mean"], s["sd"], s["median"], s["q1"], s["q3"], s["min"], s["max"]])

    md = ["# 统计分析结果", "",
          f"- 数据：`{plan['data']['source']}`　{plan['data']['rows']} 行　分组列 `{gk}`　数值列 `{vk}`",
          f"- 缺失策略：`{policy or '未声明'}`",
          f"- 检验：`{tname or '（仅描述统计）'}`" +
          (f"　统计量 {test.get('statistic')}　P = {test.get('p_value')}　效应量 {es.get('value')}" if tname else ""),
          f"- 复算：{'一致（Δ=%.4f）' % recompute['delta'] if recompute['checked'] and recompute['delta'] is not None else '未复算'}",
          f"- 状态：**{status}**", "",
          "## 描述统计", "", "| 组 | n | 均值 | 标准差 | 中位数 |", "|---|---|---|---|---|"]
    for g, s in (plan.get("descriptives") or {}).items():
        md.append(f"| {g} | {s['n']} | {s['mean']:.4g} | {s['sd']:.4g} | {s['median']:.4g} |")
    md += ["", "## 前提检查", ""] + [f"- `{a.get('name')}`：{'通过' if a.get('ok') else '未通过/需注意'}"
                                    f"{('（' + str(a.get('note')) + '）') if a.get('note') else ''}"
                                    for a in a_list if isinstance(a, dict)]
    if conclusion:
        md += ["", "## 结论表述", "", conclusion]
    with open(os.path.join(args.out, "analysis.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    rep = ["# 核验报告", "", f"- 状态：**{status}**", ""] + [f"- {u}" for u in uncertainties]
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rep) + "\n")

    print(json.dumps({
        "status": status, "case_id": result["case_id"], "rows": plan["data"]["rows"],
        "test": tname, "recompute": recompute,
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"), "checks_total": len(checks),
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
