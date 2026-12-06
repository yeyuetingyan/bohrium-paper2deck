#!/usr/bin/env python3
"""compare_assemble.py —— 核验并交付多文档比较结果。

输入：work/plan.json、work/corpus.json、work/matrix.json（Agent 产出）
输出：out/result.json（含工单要求的合同字段）、out/matrix.csv、out/report.md、out/verification.json

matrix.json 形态：
{
  "cells": [{"field":"pce","paper":"D01","value":"23.5","unit":"%",
             "source_document_id":"D01","paragraph_id":"p003",
             "quote":"……原文片段……"}],
  "comparisons": [{"metric":"pce","papers":["D01","D02"],
                   "verdict":"not_comparable",
                   "dims_checked":["task","metric","units","material","pollutant","budget"],
                   "cause":"material","note":"两种材料体系不同，不能合并"}],
  "noncomparable": [{"paper":"D03","field":"pce","why":"材料体系不同"}],
  "unreported": [{"paper":"D03","field":"pce","why":"原文未报告该指标"}]
}

硬伤（status=blocked，退出码 2）：单元格缺来源、引文找不到、数值不在引文里、可比性未体检、
结论无归因、文档未被覆盖、合同字段缺失。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare_kit as K  # noqa: E402

HARD = ("cells_present", "docs_covered", "fields_in_schema", "cells_sourced",
        "quote_verbatim", "numbers_in_quote", "comparability_tested",
        "verdicts_valid", "contract_fields_present")


def load_matrix(work):
    for name in ("matrix.json", "result.json"):
        p = os.path.join(work, name)
        if os.path.exists(p):
            data = K.read_json(p, default=None)
            if isinstance(data, dict):
                return data, p
    return {}, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    corpus = K.read_json(os.path.join(args.work, "corpus.json"), default=None)
    if not isinstance(plan, dict) or plan.get("status") != "ok" or not isinstance(corpus, dict):
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan",
            "matrix": [], "comparisons": [], "uncertainties": ["先运行 compare_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    matrix, matrix_src = load_matrix(args.work)
    cells = matrix.get("cells") or matrix.get("matrix") or []
    if isinstance(cells, dict):
        cells = [dict(v, field=k) for k, v in cells.items() if isinstance(v, dict)]
    if not isinstance(cells, list):
        cells = []
    comparisons = matrix.get("comparisons") or []
    noncomparables = matrix.get("noncomparable") or []
    unreported = matrix.get("unreported") or []
    fields_schema = [f for f in (plan.get("fields") or []) if f]
    contract = plan.get("output_contract") or {}

    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:300], "hard": hard})

    add("cells_present", bool(cells), f"cells={len(cells)} src={matrix_src}", True)

    covered = {str(c.get("paper") or c.get("source_document_id") or "") for c in cells}
    covered |= {str(x.get("paper") or "") for x in noncomparables}
    covered |= {str(x.get("paper") or "") for x in unreported}
    missing_docs = sorted(set(corpus.keys()) - covered)
    add("docs_covered", not missing_docs, f"not_represented={missing_docs}", True)

    if fields_schema:
        bad_fields = sorted({str(c.get("field", "")) for c in cells} - set(fields_schema))
        add("fields_in_schema", not bad_fields, f"outside_schema={bad_fields[:8]}", True)
    else:
        add("fields_in_schema", True, "工单未给字段表，跳过")

    PURENUM = re.compile(r"^[-+]?\d+(?:\.\d+)?$")

    def numeric_tokens(v):
        return re.findall(r"[-+]?\d+(?:\.\d+)?", str(v))

    sourced, quote_bad, num_bad, unit_missing = [], [], [], []
    for i, c in enumerate(cells, 1):
        did = str(c.get("source_document_id") or c.get("paper") or "")
        pid = str(c.get("paragraph_id") or c.get("paragraph") or "")
        quote = str(c.get("quote") or "")
        doc = corpus.get(did)
        paras = {p["paragraph_id"]: p["text"] for p in (doc or {}).get("paragraphs", [])}
        if not doc or pid not in paras or not quote:
            sourced.append({"cell": i, "doc": did, "para": pid})
            continue
        if not K.quote_in_paragraph(quote, paras[pid]):
            quote_bad.append({"cell": i, "doc": did, "para": pid, "quote": quote[:60]})
        val = str(c.get("value", ""))
        # 只对"数值单元格"做数字核验：值里出现的每个数字都要在引文里
        if PURENUM.match(val.strip()):
            if K.norm(val) not in K.norm(quote):
                num_bad.append({"cell": i, "value": val, "quote": quote[:60]})
            if not str(c.get("unit") or "").strip():
                unit_missing.append({"cell": i, "value": val})
        elif re.search(r"\d", val):
            # 混合值（如 "pH 6.5"、"0.1 mol/L 电解液"）：只核验"带单位的量"与小数，
            # 不核验化学式里的下标数字（TiO2、Na2SO4 的 2/4）
            missing_nums = []
            for m in K.NUM_UNIT_RE.finditer(val):
                tok = m.group("value")
                unit = (m.group("unit") or "").strip()
                after = val[m.end():m.end() + 1]
                before = val[max(0, m.start() - 1):m.start()]
                # 化学式/编号里的数字（Ti O2、P25、Na2SO4）：前后紧邻字母或数字就跳过
                if before.isalpha() or after.isalnum():
                    continue
                if unit or "." in tok:
                    if K.norm(tok) not in K.norm(quote):
                        missing_nums.append(tok)
            if missing_nums:
                num_bad.append({"cell": i, "value": val, "not_in_quote": missing_nums[:3]})

    add("cells_sourced", not sourced, f"unsourced={sourced[:5]}", True)
    add("quote_verbatim", not quote_bad, f"not_found={quote_bad[:5]}", True)
    add("numbers_in_quote", not num_bad, f"value_not_in_quote={num_bad[:5]}", True)
    add("units_recorded", not unit_missing, f"numeric_without_unit={unit_missing[:6]}", False)

    # 可比性体检：**只对定量指标**（出现纯数值的字段）且在 ≥2 篇论文上取值时要求
    by_metric = {}
    quantitative = set()
    for c in cells:
        f = str(c.get("field", ""))
        by_metric.setdefault(f, set()).add(str(c.get("paper") or c.get("source_document_id") or ""))
        if re.match(r"^[-+]?\d+(?:\.\d+)?$", str(c.get("value", "")).strip()):
            quantitative.add(f)
    need = {m for m, docs in by_metric.items() if len(docs) >= 2 and m in quantitative}
    have = {}
    for cmp_ in comparisons:
        m = str(cmp_.get("metric") or cmp_.get("field") or "")
        have.setdefault(m, []).append(cmp_)
    untested, incomplete = [], []
    for m in sorted(need):
        if m not in have:
            untested.append(m)
            continue
        for cmp_ in have[m]:
            dims = [str(d).lower() for d in (cmp_.get("dims_checked") or [])]
            lack = [d for d in K.COMPARE_DIMS if d not in dims]
            if lack:
                incomplete.append({"metric": m, "missing_dims": lack})
    add("comparability_tested", not untested and not incomplete,
        f"untested={untested} incomplete={incomplete[:4]}", True)

    bad_verdict, bad_cause = [], []
    for cmp_ in comparisons:
        v = str(cmp_.get("verdict") or "")
        if v not in K.VERDICTS:
            bad_verdict.append(v)
            continue
        if v != "comparable":
            cause = str(cmp_.get("cause") or "")
            if cause not in K.CAUSES:
                bad_cause.append({"metric": cmp_.get("metric"), "cause": cause})
    add("verdicts_valid", not bad_verdict and not bad_cause,
        f"bad_verdict={bad_verdict[:4]} bad_cause={bad_cause[:4]}", True)

    missing_contract = [k for k in contract.keys() if k not in (matrix or {}) and k not in
                        {"cells", "matrix", "comparisons", "noncomparable", "unreported", "status"}]
    add("contract_fields_present", not missing_contract,
        f"missing={missing_contract[:8]}", True)

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    uncertainties = []
    if missing_docs:
        uncertainties.append("以下文档未进入矩阵也未声明不可比/未报告：" + ", ".join(missing_docs))
    if untested or incomplete:
        uncertainties.append("可比性体检不完整：" + str(untested + incomplete)[:200])
    if quote_bad or num_bad or sourced:
        uncertainties.append("存在来源/引文/数值对不上的单元格，见 failed 明细")
    if unit_missing:
        uncertainties.append(f"{len(unit_missing)} 个数值单元格缺单位")
    if not comparisons:
        uncertainties.append("没有可比性结论：多文档比较不能只给单篇摘要")
    if not uncertainties:
        uncertainties.append("未做领域复核：只保证来源、引文与可比性记录完整，不判断结论正确性")

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "documents": plan.get("documents", []),
        "matrix": cells,
        "comparisons": comparisons,
        "noncomparable": noncomparables,
        "unreported": unreported,
        "sources": [{"cell": i + 1, "source_document_id": c.get("source_document_id"),
                     "paragraph_id": c.get("paragraph_id"), "quote": str(c.get("quote", ""))[:160]}
                    for i, c in enumerate(cells)],
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
    }
    for k in contract.keys():
        if k not in result:
            result[k] = matrix.get(k)
    os.makedirs(args.out, exist_ok=True)
    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed})

    cols = ["field", "paper", "value", "unit", "source_document_id", "paragraph_id", "quote"]
    with open(os.path.join(args.out, "matrix.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for c in cells:
            w.writerow({k: ("" if c.get(k) is None else c.get(k)) for k in cols})

    md = ["# 多文档比较报告", "",
          f"- 文档：{len(plan.get('documents', []))} 篇　单元格：{len(cells)}　比较结论：{len(comparisons)}",
          f"- 不可比条目：{len(noncomparables)}　未报告条目：{len(unreported)}",
          f"- 状态：**{status}**", ""]
    if comparisons:
        md += ["## 可比性结论", "", "| 指标 | 论文 | 结论 | 归因 | 说明 |", "|---|---|---|---|---|"]
        for c in comparisons:
            md.append(f"| {c.get('metric')} | {','.join(c.get('papers') or [])} | {c.get('verdict')} | "
                      f"{c.get('cause', '')} | {str(c.get('note', ''))[:80]} |")
    if noncomparables or unreported:
        md += ["", "## 不可比 / 未报告（保留）", ""]
        for x in noncomparables:
            md.append(f"- 不可比：{x.get('paper')} / {x.get('field')} —— {x.get('why', '')}")
        for x in unreported:
            md.append(f"- 未报告：{x.get('paper')} / {x.get('field')} —— {x.get('why', '')}")
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    print(json.dumps({
        "status": status, "case_id": result["case_id"], "cells": len(cells),
        "comparisons": len(comparisons), "docs": len(plan.get("documents", [])),
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"), "checks_total": len(checks),
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
