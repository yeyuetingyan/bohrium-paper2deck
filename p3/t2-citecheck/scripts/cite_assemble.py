#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4: assemble result.json (contract fields), claims checklists and report."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402


def md_escape(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def make_report(result, checklist, materials):
    lines = []
    lines.append("# 引用与事实核验报告")
    lines.append("")
    lines.append("- case_id：`%s`" % result.get("case_id"))
    lines.append("- 状态：`%s`" % result.get("status"))
    s = result.get("summary") or {}
    lines.append("- 结论：%d 条 claim / %d 条 citation finding；supported=%d，partially_supported=%d，not_supported=%d，not_verified=%d" % (
        s.get("n_claims", 0), s.get("n_findings", 0),
        (s.get("verdict_counts") or {}).get("supported", 0),
        (s.get("verdict_counts") or {}).get("partially_supported", 0),
        (s.get("verdict_counts") or {}).get("not_supported", 0),
        (s.get("verdict_counts") or {}).get("not_verified", 0)))
    lines.append("- 反向样例计数：fabricated_citation=%d，page_mismatch=%d，quote_mismatch=%d，unsupported_claim=%d" % (
        (s.get("issue_counts") or {}).get("fabricated_citation", 0),
        (s.get("issue_counts") or {}).get("page_mismatch", 0),
        (s.get("issue_counts") or {}).get("quote_mismatch", 0),
        (s.get("issue_counts") or {}).get("unsupported_claim", 0)))
    lines.append("")
    lines.append("## 1. 逐条核验清单（位置 / 原文 / 判定 / 严重度 / 修改建议）")
    lines.append("")
    lines.append("| claim | 位置 | 原文 | 类别 | 判定 | 严重度 | 引用存在 | 引用支持 | 问题类型 | 来源/页码/逐字引文 | 修改建议 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for f in result.get("findings") or []:
        loc = f.get("location") or f.get("claim_locator") or {}
        loc_s = "%s p%s" % (loc.get("path") or "-", loc.get("paragraph") if loc.get("paragraph") is not None else "-")
        src = f.get("source") or "-"
        if f.get("source_title"):
            src += " / " + str(f.get("source_title"))
        page = f.get("page")
        quote = f.get("verbatim_quote") or f.get("quote") or ""
        ev = f.get("evidence") or {}
        why = ev.get("rule") or ""
        if f.get("issue_type") == "fabricated_citation":
            why = "引用键在资料库与参考文献表中都不存在"
        cat_s = "%s / %s" % (f.get("category") or "-", ",".join(f.get("categories") or []))
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s p%s: %s | %s |" % (
            f.get("claim_id"), md_escape(loc_s), md_escape(f.get("claim"))[:140],
            md_escape(cat_s), f.get("verdict"), f.get("severity"),
            f.get("citation_exists"), f.get("citation_supports"),
            f.get("issue_type"), md_escape(src), page if page is not None else "?",
            md_escape(quote)[:180], md_escape(f.get("suggestion") or why)[:160]))
    lines.append("")
    lines.append("### 六类问题计数")
    lines.append("")
    cats = (result.get("summary") or {}).get("categories") or {}
    counts = (result.get("summary") or {}).get("category_counts") or {}
    for k, label in cats.items():
        lines.append("- %s（`%s`）：%d" % (label, k, counts.get(k, 0)))
    lines.append("")
    lines.append("> 判定列中 `citation_exists` 表示引用的来源是否存在于资料库；`citation_supports` 表示该来源原文是否真正支持论断。")
    lines.append("")
    lines.append("## 2. 需要处理的问题")
    lines.append("")
    bad = [f for f in result.get("findings") or [] if f.get("verdict") != "supported"]
    if not bad:
        lines.append("未发现需要处理的引用/事实问题。")
    else:
        for f in bad:
            lines.append("- **%s**（%s / %s, severity=%s）：%s — %s" % (
                f.get("claim_id"), f.get("verdict"), f.get("issue_type"),
                f.get("severity"), md_escape(f.get("claim"))[:220],
                f.get("suggestion") or ""))
    lines.append("")
    lines.append("## 3. 来源与核验口径")
    lines.append("")
    lines.append("- 核验只使用输入材料中实际存在的来源文本；没有全文的来源只标记 `not_verified`，不补造原文或页码。")
    lines.append("- 四类判定：`supported`（有直接原文支持）、`partially_supported`（部分支持/页码错位/数字缺失）、`not_supported`（原文不支撑）、`not_verified`（来源缺失或全文不可读）。")
    lines.append("- 问题类型：fabricated_citation / page_mismatch / quote_mismatch / numeric_missing / weak_support / unsupported_claim / source_text_missing / no_citation。")
    lines.append("- 逐条证据（位置、来源哈希、匹配句、数字核对）写入 `result.json.findings[].evidence` 与 `claims_checklist.json`。")
    lines.append("")
    lines.append("## 4. 边界与未验证项")
    lines.append("")
    for x in result.get("uncertainty", {}).get("limitations") or []:
        lines.append("- " + x)
    if not result.get("uncertainty", {}).get("limitations"):
        lines.append("- 无额外未验证项；仍需人工复核专业语义。")
    lines.append("")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    input_dir, work, out_dir = (os.path.abspath(args.input), os.path.abspath(args.work),
                                os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    materials = C.read_json(os.path.join(work, "materials.json"), default={})
    checklist = C.read_json(os.path.join(work, "checklist.json"), default={})
    checks = C.read_json(os.path.join(work, "checks.json"), default={})
    case = C.read_json(os.path.join(input_dir, "case.json"), default={})
    if not isinstance(case, dict):
        case = {}
    if not isinstance(materials, dict) or not isinstance(checklist, dict):
        print("cite_assemble: missing materials/checklist; run prep+verify first", file=sys.stderr)
        return 2
    findings = checklist.get("findings") or []
    summary = dict(checklist.get("summary") or {})
    hard = checks.get("hard_failures") or []
    warnings = materials.get("warnings") or []
    if not (materials.get("manuscript") or {}).get("claims"):
        status = "blocked"
    elif hard or warnings:
        status = "partial"
    elif (any(f.get("issue_type") == "source_text_missing" for f in findings) or
          (findings and all(f.get("verdict") == "not_verified" for f in findings))):
        status = "partial"
    else:
        status = "ok"
    limitations = [
        "支持度使用字符/词 token 的保守重叠与逐字引用匹配；同义改写、反讽或跨段落综合需要人工复核。",
        "来源级版本、撤稿、预印本与正式版本差异未联网核对；仅依据输入材料中的文本。",
        "扫描 PDF 若无文本层，需先 OCR；本流程不会猜测 OCR 结果。",
    ]
    if warnings:
        limitations.extend(["输入警告：" + str(w) for w in warnings])
    if not any(s.get("full_text_available") for s in materials.get("sources") or []):
        limitations.append("所有来源均无可用全文：只能标记 not_verified，不能声称已核验支持。")
    result = {
        "case_id": materials.get("case_id") or case.get("case_id") or "unknown-case",
        "status": status,
        "task": {"task_text": materials.get("task_text") or "",
                 "input_dir": materials.get("input_dir")},
        "summary": summary,
        "claims": checklist.get("claims") or [],
        "findings": findings,
        "itemized_checklist": [{
            "finding_id": f.get("finding_id"), "claim_id": f.get("claim_id"),
            "location": f.get("location"), "original_text": f.get("original_text"),
            "verdict": f.get("verdict"), "severity": f.get("severity"),
            "suggestion": f.get("suggestion"), "category": f.get("category"),
            "categories": f.get("categories"), "issue_type": f.get("issue_type"),
            "citation_exists": f.get("citation_exists"),
            "citation_supports": f.get("citation_supports"),
            "source": f.get("source"), "source_title": f.get("source_title"),
            "page": f.get("page"), "verbatim_quote": f.get("verbatim_quote"),
            "evidence": f.get("evidence"),
        } for f in findings],
        "categories": summary.get("categories") or {},
        "category_counts": summary.get("category_counts") or {},
        "citation_exists_vs_supports": summary.get("citation_exists_vs_supports") or {},
        "sources": checklist.get("sources") or materials.get("sources") or [],
        "evidence": findings,
        "uncertainty": {
            "limitations": limitations,
            "not_verified_finding_ids": [f.get("finding_id") for f in findings
                                         if f.get("verdict") == "not_verified"],
            "sources_without_fulltext": [s.get("source_id") for s in materials.get("sources") or []
                                         if not s.get("full_text_available")],
        },
        "checks": checks,
        "change_records": [
            {"step": "cite_prep", "changed": "parsed manuscript claims and indexed sources",
             "files": [materials.get("manuscript", {}).get("path")]},
            {"step": "cite_verify", "changed": "checked %d claims / %d citation pairs" % (
                summary.get("n_claims", 0), summary.get("n_findings", 0))},
            {"step": "cite_check", "changed": "ran %d consistency checks" % len(checks.get("checks") or [])},
        ],
        "input_files": materials.get("files") or [],
        "report": "report.md",
        "output_files": ["result.json", "report.md", "claims_checklist.json"],
    }
    result = C.mirror_contract(case, result)
    report_text = make_report(result, checklist, materials)
    C.write_json(os.path.join(out_dir, "result.json"), result)
    C.write_json(os.path.join(out_dir, "claims_checklist.json"), checklist)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(report_text)
    print("cite_assemble: status=%s findings=%d -> %s" % (status, len(findings), out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
