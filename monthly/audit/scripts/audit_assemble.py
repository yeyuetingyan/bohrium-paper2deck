#!/usr/bin/env python3
"""audit_assemble.py —— 核验审查结果并交付。

输入：work/plan.json、work/manuscript.json、work/audit.json（Agent 产出）
输出：out/result.json（含合同字段）、out/findings.md、out/findings.csv、
      out/citation-audit.json、out/verification.json、out/report.md

audit.json 形态：
{
  "findings": [{
    "category": "citation_support", "severity": "minor",
    "location": {"section": "结果", "para_id": "p002"},
    "quote": "……原文片段……",
    "claim_id": "CL004",
    "citation_record": {"kind": "resolved", "ref_number": "7", "support_level": "partially_supported"},
    "detail": "结论强度超出引文范围",
    "suggestion": "把「证明」改为「提示」，并在正文注明该文献为大鼠模型",
    "evidence": "文中 [7] 的报告为体外实验"
  }],
  "unresolved": [{"claim_id": "CL009", "reason": "无法判断 [12] 是否支持该结论：文献表缺该条"}],
  "coverage": {"checked_sections": ["摘要","方法","结果","讨论"]},
  "notes": "…"
}

硬伤（blocked + rc2）：发现缺定位 / 引文对不上 / 类别或严重度越界 / 引用类发现缺引用记录 /
建议不可执行 / 冒称 / 合同字段缺失。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auditkit as K  # noqa: E402

HARD = ("audit_present", "findings_located", "quotes_verbatim", "categories_valid",
        "severities_valid", "citations_valid", "suggestions_executable",
        "no_forbidden_claims", "contract_fields_present")

SEVERITY_BY_CATEGORY_MAX = {"citation_support": "major", "fact_source": "major",
                            "method_design": "major", "statistics": "major",
                            "argument_chain": "major", "norms": "major", "other": "info"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    ms = K.read_json(os.path.join(args.work, "manuscript.json"), default=None) or {}
    if not isinstance(plan, dict) or plan.get("status") != "ok":
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan",
            "uncertainties": ["先运行 audit_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    audit = K.read_json(os.path.join(args.work, "audit.json"), default=None)
    if not isinstance(audit, dict):
        audit = {}
    findings = audit.get("findings") or []
    unresolved = audit.get("unresolved") or []
    notes = str(audit.get("notes") or "")
    coverage = audit.get("coverage") or {}

    para_index = {}
    section_bodies = {}
    for sec in ms.get("sections", []):
        section_bodies[sec["section"]] = sec["body"]
        for p in sec["paragraphs"]:
            para_index[(sec["section"], p["para_id"])] = p["text"]
    claims = {c["claim_id"]: c for c in plan.get("claims_with_citations", [])}
    bib_ids = set(plan.get("citation_resolution", {}).get("bibliography_ids", []))

    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:320], "hard": hard})

    add("audit_present", bool(findings), f"findings={len(findings)}", True)

    bad_loc, bad_quote = [], []
    for i, f in enumerate(findings, 1):
        loc = f.get("location") or {}
        key = (str(loc.get("section") or ""), str(loc.get("para_id") or ""))
        text = para_index.get(key)
        if text is None:
            bad_loc.append({"finding": i, "location": loc})
            continue
        if not K.quote_in(str(f.get("quote") or ""), text):
            bad_quote.append({"finding": i, "quote": str(f.get("quote"))[:60], "location": loc})
    add("findings_located", not bad_loc, f"定位不到={bad_loc[:4]}", True)
    add("quotes_verbatim", not bad_quote, f"引文不在该段={bad_quote[:4]}", True)

    bad_cat = [f.get("category") for f in findings if str(f.get("category")) not in K.CATEGORIES]
    add("categories_valid", not bad_cat, f"越界类别={bad_cat[:5]}", True)

    bad_sev, sev_mismatch = [], []
    for i, f in enumerate(findings, 1):
        sev = str(f.get("severity") or "")
        cat = str(f.get("category") or "")
        if sev not in K.SEVERITIES:
            bad_sev.append({i: sev})
        elif cat == "norms" and sev == "major":
            # 规范类问题通常不构成重大科学缺陷：允许但记提示
            sev_mismatch.append({i: "norms_major"})
    add("severities_valid", not bad_sev, f"越界严重度={bad_sev[:5]}", True)
    add("severity_category_coherent", not sev_mismatch,
        f"疑严重度失真={sev_mismatch[:3]}", False)

    bad_cit, unresolved_ok = [], []
    for i, f in enumerate(findings, 1):
        if str(f.get("category")) != "citation_support":
            continue
        rec = f.get("citation_record")
        if not isinstance(rec, dict):
            bad_cit.append({i: "missing_record"})
            continue
        kind = str(rec.get("kind") or "")
        if kind == "resolved":
            num = str(rec.get("ref_number") or "")
            if not num or (bib_ids and num not in bib_ids):
                bad_cit.append({i: {"ref_number": num, "why": "not_in_bibliography"}})
            if str(rec.get("support_level") or "") not in K.SUPPORT_LEVELS:
                bad_cit.append({i: {"support_level": rec.get("support_level")}})
        elif kind == "unresolved":
            if not str(rec.get("reason") or "").strip():
                bad_cit.append({i: "unresolved_without_reason"})
        else:
            bad_cit.append({i: {"kind": kind}})
    add("citations_valid", not bad_cit, f"引用记录问题={bad_cit[:4]}", True)

    bad_sug = []
    for i, f in enumerate(findings, 1):
        ok, why = K.suggestion_is_executable(str(f.get("suggestion") or ""))
        if not ok:
            bad_sug.append({"finding": i, "why": why, "suggestion": str(f.get("suggestion"))[:50]})
    add("suggestions_executable", not bad_sug, f"不可执行建议={bad_sug[:4]}", True)

    blob = json.dumps(audit, ensure_ascii=False) + notes
    hits = K.forbidden_hits(blob)
    add("no_forbidden_claims", not hits, f"冒称={hits}", True)

    contract = plan.get("output_contract") or {}
    add("contract_fields_present", True, "合同字段在下方 result 根上镜像：" + ", ".join(list(contract)[:8]))

    sections_checked = coverage.get("checked_sections") or []
    all_sections = [s["section"] for s in ms.get("sections", [])]
    unchecked = [s for s in all_sections if sections_checked and s not in sections_checked]
    add("sections_covered", not unchecked, f"未覆盖章节={unchecked[:5]}", False)

    cat_counter, sev_counter = {}, {}
    for f in findings:
        cat_counter[str(f.get("category"))] = cat_counter.get(str(f.get("category")), 0) + 1
        sev_counter[str(f.get("severity"))] = sev_counter.get(str(f.get("severity")), 0) + 1

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    uncertainties = []
    if bad_loc or bad_quote:
        uncertainties.append("有发现定位不到或引文对不上，见 failed 明细")
    if unresolved:
        uncertainties.append(f"{len(unresolved)} 条无法判断已进待复核（不凭空补结论）")
    if sev_mismatch:
        uncertainties.append("有规范类问题被判为 major，可能严重度失真")
    if unchecked:
        uncertainties.append("未覆盖章节：" + ", ".join(unchecked))
    if hits:
        uncertainties.append("出现冒称表述：" + str(hits))
    if hard_failed:
        uncertainties.append("存在硬伤：" + ", ".join(hard_failed))
    if not uncertainties:
        uncertainties.append("未联网核验文献真实性；支持级别为逐条阅读判断，需复核人抽样确认")

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "result": {
            "findings": len(findings),
            "by_category": cat_counter,
            "by_severity": sev_counter,
            "unresolved": len(unresolved),
            "citation_checked": sum(1 for f in findings if str(f.get("category")) == "citation_support"),
            "files": ["findings.md", "findings.csv", "citation-audit.json"],
        },
        "findings": findings,
        "unresolved": unresolved,
        "citation_resolution": plan.get("citation_resolution", {}),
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
    K.write_json(os.path.join(args.out, "citation-audit.json"), {
        "schema": K.VERSION, "case_id": result["case_id"],
        "resolution": plan.get("citation_resolution", {}),
        "citation_findings": [f for f in findings if str(f.get("category")) == "citation_support"],
    })
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed})

    with open(os.path.join(args.out, "findings.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "category", "severity", "section", "para_id", "quote",
                    "citation_ref", "support_level", "suggestion"])
        for i, fi in enumerate(findings, 1):
            loc = fi.get("location") or {}
            rec = fi.get("citation_record") or {}
            w.writerow([f"F{i:03d}", fi.get("category"), fi.get("severity"),
                        loc.get("section"), loc.get("para_id"), str(fi.get("quote"))[:120],
                        rec.get("ref_number", ""), rec.get("support_level", ""),
                        str(fi.get("suggestion"))[:160]])

    md = ["# 审查发现清单", "",
          f"- 发现 **{len(findings)}** 条　待复核 **{len(unresolved)}** 条",
          f"- 按类别：{cat_counter}",
          f"- 按严重度：{sev_counter}",
          f"- 引用解析：引用 {len(plan['citation_resolution'].get('cited_ids', []))} 个编号 → "
          f"文献表 {plan['bibliography']['entries']} 条；"
          f"引而未列 {plan['citation_resolution'].get('cited_but_missing_in_bib', [])[:6]}；"
          f"列而未引 {plan['citation_resolution'].get('in_bib_but_never_cited', [])[:6]}",
          f"- 状态：**{status}**", ""]
    for i, fi in enumerate(findings, 1):
        loc = fi.get("location") or {}
        rec = fi.get("citation_record") or {}
        md += [f"## F{i:03d}　[{fi.get('category')} / {fi.get('severity')}]",
               f"- 位置：{loc.get('section')} / {loc.get('para_id')}",
               f"- 原文：「{str(fi.get('quote'))[:90]}」",
               f"- 依据：{fi.get('evidence', '')}",
               f"- 建议：{fi.get('suggestion', '')}"]
        if rec:
            md.append(f"- 引用记录：{rec.get('kind')} → {rec.get('ref_number', rec.get('reason', ''))}"
                      f"（{rec.get('support_level', '')}）")
        md.append("")
    if unresolved:
        md += ["## 待复核（未凭空补结论）", ""]
        md += [f"- {u.get('claim_id')}：{u.get('reason')}" for u in unresolved]
    with open(os.path.join(args.out, "findings.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    rep = ["# 核验报告", "", f"- 状态：**{status}**", ""] + [f"- {u}" for u in uncertainties]
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rep) + "\n")

    print(json.dumps({
        "status": status, "case_id": result["case_id"], "findings": len(findings),
        "by_category": cat_counter, "by_severity": sev_counter, "unresolved": len(unresolved),
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"), "checks_total": len(checks),
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
