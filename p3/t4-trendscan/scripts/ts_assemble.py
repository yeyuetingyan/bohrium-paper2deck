#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ts_assemble.py — write trendscan deliverables from verified work files."""
from __future__ import annotations
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ts_common as C  # noqa: E402


def item_id(it, key):
    return str(it.get(key) or it.get("id") or "?")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    work, out = args.work, args.out
    corpus = C.read_json(os.path.join(work, "corpus.json"), {}) or {}
    docs = corpus.get("docs") or []
    records = (C.read_json(os.path.join(work, "records_normalized.json"), {"records": []}) or {}).get("records") or []
    stats = C.read_json(os.path.join(work, "stats.json"), {}) or {}
    analysis = C.read_json(os.path.join(work, "analysis.json"), {}) or {}
    if not isinstance(analysis, dict):
        analysis = {}
    checks_wrap = C.read_json(os.path.join(work, "checks.json"), None)
    if not isinstance(checks_wrap, dict):
        print(json.dumps({"status": "blocked", "reason": "checks_missing"}, ensure_ascii=False))
        return 2
    recorded_hashes = checks_wrap.get("input_hashes")
    stale = []
    if not isinstance(recorded_hashes, dict) or not recorded_hashes:
        stale.append("input_hashes_missing")
    else:
        for name, h in recorded_hashes.items():
            p = os.path.join(work, name)
            if not os.path.isfile(p) or C.sha256_file(p) != h:
                stale.append(name)
    if stale:
        print(json.dumps({"status": "blocked", "reason": "stale_checks",
                          "changed_after_check": stale}, ensure_ascii=False))
        return 2
    hard = checks_wrap.get("hard_failed") or []
    soft = checks_wrap.get("soft_failed") or []
    if hard:
        status = "blocked"
    elif soft or (corpus.get("missing_inputs") or []):
        status = "partial"
    else:
        status = "ok"

    products = {k: analysis.get(k) if isinstance(analysis.get(k), list) else []
                for k in C.REQUIRED_PRODUCTS}
    rec_by_id = {r.get("record_id"): r for r in records if r.get("record_id")}
    def rec_fields(rid):
        r = rec_by_id.get(rid) or {}
        return {
            "record_id": rid or "",
            "title": r.get("title", ""),
            "year": r.get("year", ""),
            "year_basis": r.get("year_basis", ""),
            "venue": r.get("venue", ""),
            "citations": r.get("citations", ""),
            "inclusion": r.get("inclusion", ""),
            "reason": r.get("reason", ""),
            "topics": "|".join(r.get("topics") or []),
        }
    matrix = []
    keymap = {"trends": "trend_id", "topic_evolution": "evolution_id",
              "representative_works": "rep_id", "gaps": "gap_id"}
    for product in C.REQUIRED_PRODUCTS:
        for it in products[product]:
            if not isinstance(it, dict):
                continue
            iid = item_id(it, keymap[product])
            rid = str(it.get("record_id") or "") or (
                "|".join(it.get("record_ids") or []) if isinstance(it.get("record_ids"), list) else "")
            comp = {k: it.get(k) for k in ("topic", "stage", "selection_basis", "search_scope",
                                           "time_range", "metric", "comparison", "year")
                    if it.get(k) is not None}
            evs = it.get("evidence") if isinstance(it.get("evidence"), list) else []
            for ev in evs:
                ok, doc, para, why = C.evidence_resolved(docs, ev)
                row = {"claim_id": iid, "product": product, "statement": it.get("statement", ""),
                       "state": it.get("state", ""), "doc_id": (ev or {}).get("doc_id", "") if isinstance(ev, dict) else "",
                       "doc_path": doc.get("path", "") if doc else "",
                       "section": para.get("section", "") if para else "",
                       "para_id": para.get("para_id", "") if para else "",
                       "quote": (ev or {}).get("quote", "") if isinstance(ev, dict) else "",
                       "quote_verified": bool(ok), "why": why,
                       "comparison_fields": json.dumps(comp, ensure_ascii=False)}
                row.update(rec_fields(rid))
                matrix.append(row)
            if product == "gaps":
                for ev in (it.get("exclusion_evidence") or []):
                    ok, doc, para, why = C.evidence_resolved(docs, ev)
                    row = {"claim_id": iid, "product": "gap_exclusion",
                           "statement": "exclusion evidence for " + iid, "state": it.get("state", ""),
                           "doc_id": (ev or {}).get("doc_id", "") if isinstance(ev, dict) else "",
                           "doc_path": doc.get("path", "") if doc else "",
                           "section": para.get("section", "") if para else "",
                           "para_id": para.get("para_id", "") if para else "",
                           "quote": (ev or {}).get("quote", "") if isinstance(ev, dict) else "",
                           "quote_verified": bool(ok), "why": why,
                           "comparison_fields": json.dumps(comp, ensure_ascii=False)}
                    row.update(rec_fields(rid))
                    matrix.append(row)
    # screening rows for records whose source is verbatim-verified (incl. explicit exclusions)
    for r in records:
        if not r.get("source_resolved"):
            continue
        src = r.get("source") or {}
        ok, doc, para, why = C.evidence_resolved(docs, src)
        row = {"claim_id": r.get("record_id", ""), "product": "record_screening",
               "statement": r.get("title", ""), "state": "",
               "doc_id": src.get("doc_id", ""), "doc_path": doc.get("path", "") if doc else "",
               "section": para.get("section", "") if para else "",
               "para_id": para.get("para_id", "") if para else "",
               "quote": src.get("quote", ""), "quote_verified": bool(ok), "why": why,
               "comparison_fields": json.dumps({"venue": r.get("venue", ""), "citations": r.get("citations")}, ensure_ascii=False)}
        row.update(rec_fields(r.get("record_id", "")))
        matrix.append(row)
    # conflict evidence rows (empty/verified evidence stays visible in matrix)
    for cf in (analysis.get("conflicts") or []):
        if not isinstance(cf, dict):
            continue
        cid = str(cf.get("conflict_id") or "conflict")
        for ev in (cf.get("evidence") or []):
            ok, doc, para, why = C.evidence_resolved(docs, ev)
            row = {"claim_id": cid, "product": "conflict", "statement": cf.get("statement", ""), "state": "",
                   "doc_id": (ev or {}).get("doc_id", "") if isinstance(ev, dict) else "",
                   "doc_path": doc.get("path", "") if doc else "",
                   "section": para.get("section", "") if para else "",
                   "para_id": para.get("para_id", "") if para else "",
                   "quote": (ev or {}).get("quote", "") if isinstance(ev, dict) else "",
                   "quote_verified": bool(ok), "why": why,
                   "comparison_fields": json.dumps({"kind": "conflict"}, ensure_ascii=False)}
            row.update(rec_fields(""))
            matrix.append(row)

    unresolved = {
        "missing_inputs": corpus.get("missing_inputs") or [],
        "missing_year_ids": stats.get("missing_year_ids") or [],
        "source_missing_ids": stats.get("source_missing_ids") or [],
        "analysis_uncertainty": analysis.get("uncertainty") or [],
        "conflicts": analysis.get("conflicts") or [],
        "checks_soft": soft,
    }
    records_public = []
    for r in records:
        records_public.append({k: r.get(k) for k in (
            "record_id", "title", "year", "year_basis", "topics", "venue", "citations",
            "inclusion", "reason", "source", "source_resolved", "source_why")})
    result = {
        "schema": C.VERSION,
        "case_id": corpus.get("case_id", ""),
        "status": status,
        "question": analysis.get("question", ""),
        "scope": analysis.get("scope", {}),
        "search_protocol": analysis.get("search_protocol", ""),
        "products": products,
        "stats": stats,
        "records": records_public,
        "evidence_matrix": matrix,
        "conflicts": analysis.get("conflicts") or [],
        "uncertainty": analysis.get("uncertainty") or [],
        "missing_inputs": corpus.get("missing_inputs") or [],
        "sources": [{"doc_id": d.get("doc_id"), "path": d.get("path"), "sha256": d.get("sha256"),
                     "available": d.get("available"), "reason": d.get("reason")} for d in docs],
        "checks": checks_wrap.get("checks", []),
        "failed_hard": hard,
        "failed_soft": soft,
        "change_records": [{"action": "computed_stats", "from": "records.json", "to": "stats.json"},
                           {"action": "assembled", "from": "work", "to": "output"}],
        "result": {
            "products": {k: len(products[k]) for k in C.REQUIRED_PRODUCTS},
            "evidence_rows": len(matrix),
            "records_total": stats.get("n_records", 0),
            "records_included": stats.get("n_included", 0),
            "records_excluded": stats.get("n_excluded", 0),
            "year_range": stats.get("year_range", []),
            "files": ["result.json", "evidence_matrix.csv", "evidence_matrix.json", "trends.json",
                      "topic_evolution.json", "representative_works.json", "gaps.json", "report.md"],
        },
    }
    for k in (corpus.get("output_contract") or {}).keys():
        if k in ("trends", "topic_evolution", "representative_works", "gaps"):
            result[k] = products[k]
        elif k == "evidence_matrix":
            result[k] = matrix
        elif k == "uncertainty":
            result[k] = result["uncertainty"]
        elif k == "stats":
            result[k] = stats
        else:
            result.setdefault(k, result["result"])

    os.makedirs(out, exist_ok=True)
    C.write_json(os.path.join(out, "result.json"), result)
    C.write_json(os.path.join(out, "evidence_matrix.json"), matrix)
    with open(os.path.join(out, "evidence_matrix.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        cols = ["claim_id", "product", "statement", "state", "doc_id", "doc_path",
                "section", "para_id", "quote", "quote_verified", "why",
                "record_id", "title", "year", "year_basis", "venue", "citations",
                "inclusion", "reason", "topics", "comparison_fields"]
        w.writerow(cols)
        for r in matrix:
            w.writerow([r.get(k, "") for k in cols])
    for k in C.REQUIRED_PRODUCTS:
        C.write_json(os.path.join(out, k + ".json"), {"case_id": result["case_id"], "items": products[k]})

    lines = ["# 研究前沿与趋势分析报告", "",
             f"- case_id：`{result['case_id']}`",
             f"- status：**{status}**",
             f"- 问题：{result.get('question', '')}", ""]
    labels = {"trends": "时间趋势 / 前沿判断", "topic_evolution": "主题演化",
              "representative_works": "代表性工作", "gaps": "研究空白"}
    for k in C.REQUIRED_PRODUCTS:
        lines += [f"## {labels[k]}", ""]
        if not products[k]:
            lines.append("- （无条目）")
        for it in products[k]:
            if not isinstance(it, dict):
                continue
            st = it.get("state", "")
            lines.append(f"- **{item_id(it, keymap[k])}** [{st} / {C.STATE_LABELS.get(st, st)}] "
                         f"{it.get('statement', '')}")
            if k == "representative_works":
                lines.append(f"  - record_id={it.get('record_id', '')} / stage={it.get('stage', '')} / "
                             f"selection_basis={it.get('selection_basis', '')}")
            lines.append(f"  - 依据：{json.dumps(it.get('evidence', []), ensure_ascii=False)}")
            if k == "gaps":
                lines.append(f"  - 排除证据：{json.dumps(it.get('exclusion_evidence', []), ensure_ascii=False)}")
                lines.append(f"  - 检索范围：{it.get('search_scope', '')}")
        lines.append("")
    lines += ["## 记录纳排与比较字段", ""]
    for r in records_public:
        lines.append(f"- `{r.get('record_id', '')}` title={r.get('title', '')} year={r.get('year', '')} "
                     f"year_basis={r.get('year_basis', '')} inclusion={r.get('inclusion', '')} "
                     f"reason={r.get('reason', '')} venue={r.get('venue', '')} citations={r.get('citations', '')} "
                     f"topics={r.get('topics', [])} source={json.dumps(r.get('source'), ensure_ascii=False)}")
    lines += ["", "## 统计与口径", "",
              f"- records：{stats.get('n_records', 0)}，included：{stats.get('n_included', 0)}，excluded：{stats.get('n_excluded', 0)}",
              f"- year_range：{stats.get('year_range', [])}",
              f"- yearly_counts：{json.dumps(stats.get('yearly_counts', {}), ensure_ascii=False)}",
              f"- topic_counts（仅有效年份的纳入记录）：{json.dumps(stats.get('topic_counts', {}), ensure_ascii=False)}",
              f"- growth：{json.dumps(stats.get('growth'), ensure_ascii=False)}",
              f"- stages：{json.dumps(stats.get('stages', []), ensure_ascii=False)}",
              f"- missing_year_ids：{stats.get('missing_year_ids', [])}",
              f"- source_missing_ids：{stats.get('source_missing_ids', [])}",
              f"- duplicate_record_ids：{stats.get('duplicate_record_ids', [])}",
              f"- scope：{json.dumps(result.get('scope', {}), ensure_ascii=False)}",
              f"- search_protocol：{result.get('search_protocol', '')}", "",
              "## 不确定性与缺失", ""]
    lines += [f"- {json.dumps(u, ensure_ascii=False)}" for u in ([result["uncertainty"], result["missing_inputs"], result["conflicts"]]) if u]
    lines += ["", "## 核验检查", ""] + [f"- `{c['check']}`: {c['status']} ({c['detail']})" for c in result["checks"]]
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print(json.dumps({"status": status, "case_id": result["case_id"],
                      "products": result["result"]["products"], "evidence_rows": len(matrix),
                      "checks_passed": sum(1 for c in result["checks"] if c["status"] == "pass"),
                      "checks_total": len(result["checks"]), "failed_hard": hard, "failed_soft": soft},
                     ensure_ascii=False))
    return 0 if status != "blocked" else 2


if __name__ == "__main__":
    sys.exit(main())
