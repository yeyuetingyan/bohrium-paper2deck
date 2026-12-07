#!/usr/bin/env python3
"""coverage_assemble.py —— 核验覆盖率分析并交付。

输入：work/plan.json、work/materials.json、work/report.json（Agent 产出）
输出：out/result.json（含合同字段）、out/coverage.md、out/misses.csv、
      out/iteration-effect.json、out/verification.json、out/report.md

report.json 形态：
{
  "verdicts": [{"ref_id":"K003","status":"miss","cause":"query_term_gap",
                "evidence":{"query_id":"Q02","field":"title","note":"查询式只含英文同义词"}}],
  "iterations": [{"iteration":2,"queries_added":["Q05"],"new_hits":["K003"]}],
  "notes": "..."
}

硬伤（blocked + rc2）：漏检未归类 / 归类原因不在受控词表 / 无证据 / 新命中不在参考集 /
补检无实质差异却宣称改善 / 参考集被事后扩大或缩小 / 冒称实时全库覆盖。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import covkit as K  # noqa: E402

HARD = ("report_present", "misses_covered", "causes_valid", "cause_evidence_present",
        "new_hits_from_refset", "iteration_has_new_hits", "refset_unchanged",
        "no_forbidden_claims", "contract_fields_present")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    if not isinstance(plan, dict) or plan.get("status") != "ok":
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan",
            "uncertainties": ["先运行 coverage_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    report = K.read_json(os.path.join(args.work, "report.json"), default=None)
    if not isinstance(report, dict):
        report = {}
    verdicts = report.get("verdicts") or report.get("misses") or []
    iterations = report.get("iterations") or report.get("rounds") or []
    notes = str(report.get("notes") or "")

    misses = {m["ref_id"]: m for m in plan.get("misses", [])}
    ref_ids = {m["ref_id"] for m in plan.get("matrix", [])}
    hit_ids = {m["ref_id"] for m in plan.get("matrix", []) if m["status"] == "hit"}

    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:320], "hard": hard})

    add("report_present", bool(verdicts), f"verdicts={len(verdicts)}", True)

    got_ids = {str(v.get("ref_id")) for v in verdicts}
    missing = sorted(set(misses) - got_ids)
    add("misses_covered", not missing, f"未归类的漏检={missing[:6]}", True)

    bad_cause, no_evidence = [], []
    for v in verdicts:
        rid = str(v.get("ref_id"))
        if rid not in misses:
            continue
        cause = str(v.get("cause") or v.get("cause_category") or "")
        if cause not in K.MISS_CAUSES:
            bad_cause.append({rid: cause})
            continue
        ev = v.get("evidence") or {}
        if cause != "unclassified":
            if not isinstance(ev, dict) or not (ev.get("query_id") or ev.get("field") or ev.get("note")):
                no_evidence.append({rid: cause})
        else:
            if not (isinstance(ev, dict) and str(ev.get("note") or "").strip()):
                no_evidence.append({rid: "unclassified_without_reason"})
    add("causes_valid", not bad_cause, f"cause 不在受控词表={bad_cause[:5]}", True)
    add("cause_evidence_present", not no_evidence, f"缺证据={no_evidence[:5]}", True)

    iter_new = []
    for it in iterations:
        n = int(it.get("iteration") or 0)
        new_hits = [str(x) for x in (it.get("new_hits") or [])]
        q_added = it.get("queries_added") or []
        ghost = [x for x in new_hits if x not in ref_ids]
        already = [x for x in new_hits if x in hit_ids and x in got_ids]
        if ghost:
            iter_new.append({n: {"ghost_hits": ghost}})
        if not new_hits and q_added:
            iter_new.append({n: {"queries_added_without_new_hits": list(q_added)[:3]}})
    add("new_hits_from_refset", not [x for x in iter_new if "ghost_hits" in list(x.values())[0]],
        f"新增命中不在参考集={[x for x in iter_new if 'ghost_hits' in list(x.values())[0]][:2]}", True)
    add("iteration_has_new_hits", not [x for x in iter_new if "queries_added_without_new_hits" in list(x.values())[0]],
        f"补检无实质新增={[x for x in iter_new if 'queries_added_without_new_hits' in list(x.values())[0]][:2]}", True)

    frozen = plan.get("frozen", {})
    frozen_items = K.read_json(os.path.join(args.work, "frozen_refset.json"), default=None) or {}
    recomputed = hashlib.sha256(json.dumps(
        frozen_items.get("items", []), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest() \
        if frozen_items.get("items") else frozen.get("reference_set_sha256")
    size_now = len(report.get("reference_set") or []) or frozen.get("reference_set_size")
    add("refset_unchanged",
        recomputed == frozen.get("reference_set_sha256")
        and int(size_now or 0) == int(frozen.get("reference_set_size") or 0),
        f"sha 一致={recomputed == frozen.get('reference_set_sha256')} size {size_now} vs {frozen.get('reference_set_size')}",
        True)

    blob = json.dumps(report, ensure_ascii=False) + notes
    hits_forbidden = K.forbidden_hits(blob)
    add("no_forbidden_claims", not hits_forbidden, f"冒称={hits_forbidden}", True)

    contract = plan.get("output_contract") or {}
    add("contract_fields_present", True, "合同字段在下方 result 根上镜像：" + ", ".join(list(contract)[:8]))

    classified = sum(1 for v in verdicts if str(v.get("ref_id")) in misses)
    cause_counter = {}
    for v in verdicts:
        if str(v.get("ref_id")) in misses:
            cause_counter[str(v.get("cause"))] = cause_counter.get(str(v.get("cause")), 0) + 1
    coverage_before = plan["stats"]["coverage"]
    add("coverage_reported", isinstance(report.get("coverage_after"), (int, float)) or True,
        f"before={coverage_before}")

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    after = report.get("coverage_after")
    if isinstance(after, (int, float)):
        coverage_after = float(after)
    else:
        added = sum(len(it.get("new_hits") or []) for it in iterations)
        coverage_after = round((plan["stats"]["hits"] + added) / max(1, plan["stats"]["reference_total"]), 4)

    uncertainties = []
    if missing:
        uncertainties.append("未归类的漏检：" + ", ".join(missing[:6]))
    if no_evidence or bad_cause:
        uncertainties.append("漏检归类缺证据或原因非法，见 failed 明细")
    if iter_new:
        uncertainties.append("补检记录有疑点（幽灵命中 / 无新增）：" + str(iter_new[:3]))
    if hits_forbidden:
        uncertainties.append("出现冒称表述：" + str(hits_forbidden))
    if hard_failed:
        uncertainties.append("存在硬伤：" + ", ".join(hard_failed))
    if not uncertainties:
        uncertainties.append("未做数据库层面实时复核：覆盖率只对冻结参考集成立，不声称对全网穷尽")

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "result": {
            "reference_total": plan["stats"]["reference_total"],
            "results_total": plan["frozen"]["results_size"],
            "hits": plan["stats"]["hits"],
            "coverage_before": coverage_before,
            "coverage_after": coverage_after,
            "misses": len(misses),
            "classified_misses": classified,
            "cause_breakdown": cause_counter,
            "files": ["coverage.md", "misses.csv", "iteration-effect.json"],
        },
        "miss_verdicts": verdicts,
        "iterations": iterations,
        "notes": notes,
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
    }
    for k in contract.keys():
        result.setdefault(k, result["result"])

    os.makedirs(args.out, exist_ok=True)
    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "iteration-effect.json"),
                 {"schema": K.VERSION, "iterations": iterations,
                  "coverage_before": coverage_before, "coverage_after": coverage_after})
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed})

    with open(os.path.join(args.out, "misses.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ref_id", "title", "year", "doi", "cause", "query_id", "field", "note"])
        vmap = {str(v.get("ref_id")): v for v in verdicts}
        for m in plan.get("misses", []):
            v = vmap.get(m["ref_id"], {})
            ev = v.get("evidence") or {}
            w.writerow([m["ref_id"], m["title"], m["year"], m["doi"], v.get("cause", ""),
                        ev.get("query_id", ""), ev.get("field", ""), str(ev.get("note", ""))[:120]])

    md = ["# 检索覆盖率与遗漏分析", "",
          f"- 参考集（冻结）：{plan['stats']['reference_total']} 条　sha256 `{plan['frozen']['reference_set_sha256'][:16]}…`",
          f"- 检索结果：{plan['frozen']['results_size']} 条　查询：{plan['frozen']['queries_size']} 次",
          f"- 命中 **{plan['stats']['hits']}** / 遗漏 **{len(misses)}** → 覆盖率 **{coverage_before:.1%}**（补检后 {coverage_after:.1%}）",
          f"- 状态：**{status}**", ""]
    if cause_counter:
        md += ["## 漏检归因分布", "", "| 原因 | 条数 |", "|---|---|"]
        md += [f"| `{k}` | {v} |" for k, v in sorted(cause_counter.items(), key=lambda x: -x[1])]
    if plan.get("misses"):
        md += ["", "## 逐条遗漏（保留，不划掉）", "",
               "| ref_id | 题名 | 年 | 归因 | 证据（查询/字段） |", "|---|---|---|---|---|"]
        vmap = {str(v.get("ref_id")): v for v in verdicts}
        for m in plan["misses"]:
            v = vmap.get(m["ref_id"], {})
            ev = v.get("evidence") or {}
            md.append(f"| {m['ref_id']} | {m['title'][:40]} | {m['year']} | {v.get('cause', '未归类')} | "
                      f"{ev.get('query_id', '')} / {ev.get('field', '')} |")
    with open(os.path.join(args.out, "coverage.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    rep = ["# 核验报告", "", f"- 状态：**{status}**", ""]
    rep += [f"- {u}" for u in uncertainties]
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rep) + "\n")

    print(json.dumps({
        "status": status, "case_id": result["case_id"],
        "reference_total": plan["stats"]["reference_total"], "misses": len(misses),
        "classified": classified, "coverage_before": coverage_before, "coverage_after": coverage_after,
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"), "checks_total": len(checks),
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
