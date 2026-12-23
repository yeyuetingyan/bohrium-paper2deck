#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4: assemble structured result, editable manuscript and review report."""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import trace_log as T  # noqa: E402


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


def norm_conflicts(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def build_material_index(materials_doc, checks_doc):
    mats = materials_doc.get("materials") or []
    claims = checks_doc.get("claims") or []
    global_conflicts = norm_conflicts(materials_doc.get("conflicts"))
    rows = []
    for i, m in enumerate(mats):
        mid = str(m.get("id"))
        supporting = [r for r in claims if mid in [str(x) for x in (r.get("evidence_ids") or [])]]
        supports = [{
            "claim_id": r.get("claim_id"), "section": r.get("section"),
            "paragraph_id": r.get("paragraph_id"), "status": r.get("status"),
        } for r in supporting]
        sections = []
        for r in supporting:
            if r.get("section") and r["section"] not in sections:
                sections.append(r.get("section"))
        redundancy = []
        for x in norm_conflicts(m.get("redundant_with")):
            redundancy.append({"with": x.get("id") if isinstance(x, dict) else str(x),
                               "reason": "explicit"})
        # deterministic near-duplicate detection over available material texts
        if m.get("available") and m.get("text"):
            for other in mats[i + 1:]:
                if not other.get("available") or not other.get("text"):
                    continue
                sim = C.similarity(str(m.get("text")), str(other.get("text")))
                if sim >= 0.9:
                    redundancy.append({"with": str(other.get("id")),
                                       "reason": "near_duplicate_text",
                                       "similarity": round(sim, 4)})
        conflicts = []
        for c in norm_conflicts(m.get("conflict")):
            conflicts.append(c)
        for c in global_conflicts:
            blob = str(c)
            names = [str(x) for x in [m.get("id"), m.get("title")] if x]
            if any(n and n in blob for n in names):
                conflicts.append(c)
        rows.append({
            "id": mid,
            "title": m.get("title") or m.get("type"),
            "type": m.get("type"), "path": m.get("path"), "page": m.get("page"),
            "available": bool(m.get("available")),
            "missing": not bool(m.get("available")),
            "missing_reason": m.get("missing_reason"),
            "doi": m.get("doi"),
            "supports": supports,
            "supports_sections": sections,
            "supports_claim_ids": [x.get("claim_id") for x in supports],
            "redundancy": redundancy,
            "conflict": conflicts,
            "locator": m.get("locator"),
            "numbers": m.get("numbers") or [],
        })
    return {
        "materials": rows,
        "conflicts": global_conflicts,
        "summary": {
            "n_materials": len(rows),
            "n_missing": sum(1 for x in rows if x["missing"]),
            "n_redundant": sum(1 for x in rows if x["redundancy"]),
            "n_conflicted": sum(1 for x in rows if x["conflict"]),
            "n_supporting_at_least_one_claim": sum(1 for x in rows if x["supports"]),
        },
    }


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
    lines.append("## 5. 事实一致性对照表（数值 / 单位 / 样本量 / DOI 的来源落点）")
    lines.append("")
    facts = result.get("fact_consistency") or []
    if not facts:
        lines.append("- 无登记的事实数字/DOI。")
    else:
        lines.append("| claim | 类型 | 值 / 单位 | 状态 | 来源落点 | 原文片段 |")
        lines.append("|---|---|---|---|---|---|")
        for f in facts:
            loc = f.get("source_locator") or {}
            if isinstance(loc, dict):
                loc_s = "%s p%s" % (loc.get("path") or loc.get("citation") or "-",
                                    loc.get("page") if loc.get("page") is not None else "?")
                if loc.get("source_id"):
                    loc_s += " id=%s" % loc.get("source_id")
            else:
                loc_s = str(loc)
            val_s = "%s %s" % (f.get("value"), f.get("unit") or "")
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                f.get("claim_id"), f.get("fact_type"), esc(val_s.strip()),
                f.get("status"), esc(loc_s)[:140],
                esc((loc.get("quote") if isinstance(loc, dict) else "") or "")[:180]))
    lines.append("")
    lines.append("## 6. 材料索引（支撑关系 / 冗余 / 冲突 / 缺失）")
    lines.append("")
    mi = result.get("material_index") or {}
    for m in mi.get("materials") or []:
        red_s = "; ".join("%s(%s)" % (x.get("with"), x.get("reason")) for x in m.get("redundancy") or []) or "-"
        conf_s = "; ".join(str(x) for x in m.get("conflict") or []) or "-"
        lines.append("- `%s`（%s）| path=%s | page=%s | missing=%s%s | supports=%s | redundancy=%s | conflict=%s" % (
            m.get("id"), esc(m.get("title") or m.get("type")), m.get("path"), m.get("page"),
            m.get("missing"), ("/" + str(m.get("missing_reason"))) if m.get("missing") else "",
            ", ".join(m.get("supports_claim_ids") or []) or "-", esc(red_s), esc(conf_s)))
    if not (mi.get("materials") or []):
        lines.append("- 无材料条目。")
    if mi.get("conflicts"):
        lines.append("- 显式冲突声明：%s" % esc(mi.get("conflicts")))
    for c in materials_doc.get("citations") or []:
        lines.append("- 引用 `%s`：%s (%s) | doi=%s | page=%s | fulltext=%s" % (
            c.get("key"), esc(c.get("title")), c.get("year"), c.get("doi"), c.get("page"),
            c.get("full_text_available")))
    lines.append("")
    lines.append("## 7. 边界与复核")
    lines.append("")
    for x in (result.get("uncertainty") or {}).get("limitations") or []:
        lines.append("- " + x)
    lines.append("- 稿件中每个数字、引用和事实性论断可用 `result.json.evidence_claims[].locators` 回溯到材料位置；红色项修复前不应当作结论。")
    lines.append("")
    lines.append("## 8. 评分表字段对齐（逐字字段名 + 断言）")
    lines.append("")
    sc = result.get("scoring_contract") or {}
    for name, row in (sc.get("fields") or {}).items():
        lines.append("- **%s**（%s / %s 分）：value=%s；locator=`%s`；assertion=%s" % (
            name, row.get("dimension"), row.get("points"), esc(row.get("value")),
            row.get("evidence_locator"), esc(row.get("assertion"))))
    lines.append("")
    lines.append("## 9. 执行轨迹与失败恢复")
    lines.append("")
    tr = result.get("trace") or {}
    for ev in tr.get("steps") or []:
        lines.append("- step=%s status=%s script=%s outputs=%s locator=`%s`" % (
            ev.get("step"), ev.get("status"), ev.get("script"),
            ",".join(ev.get("outputs") or []), ev.get("evidence_locator")))
    for ev in tr.get("recoveries") or []:
        lines.append("- recovered step=%s raw_error=`%s` fix=`%s` rerun=`%s`" % (
            ev.get("step"), esc(ev.get("raw_error")), esc(ev.get("fix")), esc(ev.get("rerun_reading"))))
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
    fact_consistency = checks_doc.get("fact_consistency") or []
    material_index = build_material_index(materials_doc, checks_doc)
    T.append(work, "assemble", "ok", "pw_assemble.py", outputs=["trace.jsonl"],
             evidence_locator="out:result.json#trace",
             command="python scripts/pw_assemble.py --input %s --work %s --out %s" % (input_dir, work, out_dir),
             rerun_reading="assembled status=%s" % status,
             extra={"out_artifacts": ["result.json", "manuscript.md", "report.md"]})
    trace_summary = T.summarize(work)
    rubric_contract = C.read_json(os.path.join(work, "rubric_contract.json"), default={})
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
            "n_facts": len(fact_consistency),
            "n_facts_verified": sum(1 for f in fact_consistency if f.get("status") == "verified"),
            "n_facts_not_supported": sum(1 for f in fact_consistency if f.get("status") == "not_supported"),
            "n_facts_not_verified": sum(1 for f in fact_consistency if f.get("status") == "not_verified"),
            "n_figures": len(draft.get("figures") or []),
            "n_tables": len(draft.get("tables") or []),
        },
        "manuscript_markdown": md,
        "citation_format": draft.get("citation_format") or "preserve_input_markers",
        "figures": draft.get("figures") or [],
        "tables": draft.get("tables") or [],
        "manuscript": {"title": draft.get("title"), "sections": draft.get("sections"),
                       "paragraphs": draft.get("paragraphs"),
                       "figures": draft.get("figures") or [],
                       "tables": draft.get("tables") or [],
                       "citation_format": draft.get("citation_format") or "preserve_input_markers"},
        "sections": draft.get("sections") or [],
        "paragraphs": draft.get("paragraphs") or [],
        "claims": checks_doc.get("claims") or [],
        "evidence_claims": checks_doc.get("claims") or [],
        "fact_consistency": fact_consistency,
        "material_index": material_index,
        "unsupported_claims": checks_doc.get("unsupported_claims") or [],
        "not_verified": checks_doc.get("not_verified") or [],
        "evidence": {
            "materials": materials_doc.get("materials") or [],
            "citations": materials_doc.get("citations") or [],
            "fact_consistency": fact_consistency,
            "material_index": material_index,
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
        "scoring_contract": rubric_contract,
        "trace": {"steps": trace_summary["steps"], "recoveries": trace_summary["recoveries"],
                  "n_steps": trace_summary["n_steps"], "n_recoveries": trace_summary["n_recoveries"]},
        "report": "report.md",
        "output_files": ["result.json", "manuscript.md", "report.md", "trace.jsonl"],
    }
    result = C.mirror_contract(case, result)
    report_text = make_report(result, checks_doc, materials_doc)
    C.write_json(os.path.join(out_dir, "result.json"), result)
    with open(os.path.join(out_dir, "manuscript.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(md)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(report_text)
    with open(os.path.join(out_dir, "trace.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
        for ev in trace_summary["events"]:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("pw_assemble: status=%s claims=%d unsupported=%d not_verified=%d -> %s" % (
        status, len(checks_doc.get("claims") or []), len(checks_doc.get("unsupported_claims") or []),
        len(checks_doc.get("not_verified") or []), out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
