#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4: assemble structured result, editable manuscript and review report."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402


def esc(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def fmt_reason(x):
    if not isinstance(x, dict):
        return str(x)
    parts = [str(x.get("code") or x.get("type") or "not_verified")]
    for k in ("evidence_id", "citation", "claim_id", "missing_id", "item", "reason",
              "detail", "page", "path"):
        if x.get(k) not in (None, ""):
            parts.append("%s=%s" % (k, x.get(k)))
    return " ".join(parts)


def make_report(result, checks_doc, materials_doc):
    s = result.get("summary") or {}
    lines = ["# 学术论文写作：证据锚定稿件与核验报告", ""]
    lines.append("- case_id：`%s`" % result.get("case_id"))
    lines.append("- 状态：`%s`" % result.get("status"))
    lines.append("- 结构：%d 个章节，%d 个段落，%d 条 claim（supported=%d，unsupported(red)=%d，not_verified claim=%d）" % (
        s.get("n_sections", 0), s.get("n_paragraphs", 0), s.get("n_claims", 0),
        s.get("n_supported", 0), s.get("n_unsupported", 0), s.get("n_not_verified_claims", 0)))
    lines.append("")
    lines.append("## 1. 可编辑稿件")
    lines.append("")
    lines.append("见 `manuscript.md`（与 `result.json.manuscript_markdown` 同文）。")
    lines.append("")
    lines.append("## 2. 论断—证据映射表")
    lines.append("")
    lines.append("| claim | 状态 | severity | 论断 | 证据/引用 | 定位 | 原因 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in checks_doc.get("claims") or []:
        evs = ["M:%s" % x for x in (r.get("evidence_ids") or [])]
        evs += ["C:%s" % c.get("key") for c in (r.get("citations") or [])]
        locs = []
        for loc in r.get("locators") or []:
            if isinstance(loc, dict):
                locs.append("%s p%s" % (loc.get("path") or "-", loc.get("page") if loc.get("page") is not None else "?"))
        reasons = "; ".join(fmt_reason(x) for x in r.get("reasons") or [])
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            r.get("claim_id"), r.get("status"), r.get("severity"),
            esc(r.get("claim"))[:180], esc(", ".join(evs)), esc(", ".join(locs))[:180], esc(reasons)[:180]))
    lines.append("")
    lines.append("## 3. 红色未支持论断（不得作为结论）")
    lines.append("")
    unsupported = checks_doc.get("unsupported_claims") or []
    if not unsupported:
        lines.append("- 无。")
    else:
        for r in unsupported:
            why = "; ".join(fmt_reason(x) for x in r.get("reasons") or [])
            lines.append("- **RED %s**（%s）：%s —— %s" % (
                r.get("claim_id"), r.get("status"), esc(r.get("claim"))[:240], why))
    lines.append("")
    lines.append("## 4. not_verified（缺失页/数据/全文或定位）")
    lines.append("")
    for x in result.get("not_verified") or []:
        lines.append("- `%s`" % esc(fmt_reason(x)))
    if not result.get("not_verified"):
        lines.append("- 无。")
    lines.append("")
    lines.append("## 5. 材料与文献索引")
    lines.append("")
    for m in materials_doc.get("materials") or []:
        lines.append("- `%s`：%s | path=%s | page=%s | available=%s | numbers=%s" % (
            m.get("id"), esc(m.get("title") or m.get("type")), m.get("path"), m.get("page"),
            m.get("available"), ", ".join(m.get("numbers") or [])[:160]))
    for c in materials_doc.get("citations") or []:
        lines.append("- `%s`：%s (%s) | doi=%s | page=%s | fulltext=%s" % (
            c.get("key"), esc(c.get("title")), c.get("year"), c.get("doi"), c.get("page"),
            c.get("full_text_available")))
    lines.append("")
    lines.append("## 6. 边界与复核")
    lines.append("")
    for x in (result.get("uncertainty") or {}).get("limitations") or []:
        lines.append("- " + x)
    lines.append("- 稿件中每个数字、引用和事实性论断可用 `result.json.evidence_claims[].locators` 回溯到材料位置；红色项修复前不应当作结论。")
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
    materials_doc = C.read_json(os.path.join(work, "materials.json"), default={})
    draft = C.read_json(os.path.join(work, "draft.json"), default={})
    checks_doc = C.read_json(os.path.join(work, "checks.json"), default={})
    case = C.read_json(os.path.join(input_dir, "case.json"), default={})
    if not isinstance(case, dict):
        case = {}
    if not isinstance(materials_doc, dict) or not isinstance(draft, dict):
        print("pw_assemble: missing materials/draft; run prep/draft/check first", file=sys.stderr)
        return 2
    if not isinstance(checks_doc, dict) or not checks_doc:
        print("pw_assemble: missing checks.json; run pw_check.py first", file=sys.stderr)
        return 2
    if not draft.get("sections") or not draft.get("claims"):
        status = "blocked"
    elif checks_doc.get("hard_failures") or checks_doc.get("unsupported_claims") or checks_doc.get("not_verified") \
            or draft.get("warnings") or materials_doc.get("warnings"):
        status = "partial"
    else:
        status = "ok"
    limitations = [
        "支持度使用词面 token 重叠（阈值 %.2f）与数字出现性检查；同义改写、跨段推理和领域语义需人工复核。" % (
            checks_doc.get("summary", {}).get("support_threshold", 0.35)),
        "文献仅核验输入材料中提供的条目与引文；不联网查作者/年份/期刊/DOI 元数据，也不补造未提供的全文。",
        "未验证的页码/数据/全文已列入 not_verified，不得在后续稿件中改写成确定结论。",
        "稿件为可编辑 Markdown；图表/Word 版式需另行转换。",
    ]
    if materials_doc.get("warnings"):
        limitations.extend(["输入警告：" + str(w) for w in materials_doc["warnings"]])
    if draft.get("warnings"):
        limitations.extend(["草稿警告：" + str(w) for w in draft["warnings"]])
    md = draft.get("manuscript_markdown") or ""
    result = {
        "case_id": materials_doc.get("case_id") or case.get("case_id") or "unknown-case",
        "status": status,
        "title": draft.get("title"),
        "task": materials_doc.get("task") or {},
        "summary": {
            "n_sections": len(draft.get("sections") or []),
            "n_paragraphs": len(draft.get("paragraphs") or []),
            "n_claims": len(checks_doc.get("claims") or []),
            "n_supported": len(checks_doc.get("supported_claims") or []),
            "n_unsupported": len(checks_doc.get("unsupported_claims") or []),
            "n_not_verified_claims": len(checks_doc.get("not_verified_claims") or []),
            "n_not_verified_items": len(checks_doc.get("not_verified") or []),
            "n_materials": len(materials_doc.get("materials") or []),
            "n_citations": len(materials_doc.get("citations") or []),
        },
        "manuscript_markdown": md,
        "manuscript": {"title": draft.get("title"), "sections": draft.get("sections"),
                       "paragraphs": draft.get("paragraphs")},
        "sections": draft.get("sections") or [],
        "paragraphs": draft.get("paragraphs") or [],
        "claims": checks_doc.get("claims") or [],
        "evidence_claims": checks_doc.get("claims") or [],
        "unsupported_claims": checks_doc.get("unsupported_claims") or [],
        "not_verified": checks_doc.get("not_verified") or [],
        "evidence": {
            "materials": materials_doc.get("materials") or [],
            "citations": materials_doc.get("citations") or [],
            "claim_map": [{"claim_id": r.get("claim_id"), "status": r.get("status"),
                           "locators": r.get("locators"), "reasons": r.get("reasons")}
                          for r in checks_doc.get("claims") or []],
        },
        "citations": materials_doc.get("citations") or [],
        "references": materials_doc.get("citations") or [],
        "sources": [{"path": f.get("path"), "sha256": f.get("sha256"), "bytes": f.get("bytes")}
                    for f in materials_doc.get("files") or []],
        "uncertainty": {"limitations": limitations,
                        "missing_inputs": materials_doc.get("missing_inputs") or []},
        "checks": checks_doc,
        "warnings": list(materials_doc.get("warnings") or []) + list(draft.get("warnings") or []),
        "change_records": [
            {"step": "pw_prep", "changed": "indexed %d materials, %d citations, %d missing inputs" % (
                len(materials_doc.get("materials") or []), len(materials_doc.get("citations") or []),
                len(materials_doc.get("missing_inputs") or []))},
            {"step": "pw_draft", "changed": "rendered %d sections / %d paragraphs / %d claims" % (
                len(draft.get("sections") or []), len(draft.get("paragraphs") or []), len(draft.get("claims") or []))},
            {"step": "pw_check", "changed": "checked %d claims; %d unsupported(red), %d not_verified" % (
                len(checks_doc.get("claims") or []), len(checks_doc.get("unsupported_claims") or []),
                len(checks_doc.get("not_verified") or []))},
        ],
        "input_files": materials_doc.get("files") or [],
        "report": "report.md",
        "output_files": ["result.json", "manuscript.md", "report.md"],
    }
    result = C.mirror_contract(case, result)
    report_text = make_report(result, checks_doc, materials_doc)
    C.write_json(os.path.join(out_dir, "result.json"), result)
    with open(os.path.join(out_dir, "manuscript.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(md)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(report_text)
    print("pw_assemble: status=%s claims=%d unsupported=%d not_verified=%d -> %s" % (
        status, len(checks_doc.get("claims") or []), len(checks_doc.get("unsupported_claims") or []),
        len(checks_doc.get("not_verified") or []), out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
