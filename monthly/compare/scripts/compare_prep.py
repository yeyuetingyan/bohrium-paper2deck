#!/usr/bin/env python3
"""compare_prep.py —— 读工单与语料，切段编号，抽出候选数值，生成比较骨架。

不调用模型。输出：
  work/plan.json   工单字段、文档清单（含段号与段落数）、候选取值、可比性维度待查项
  work/corpus.json 逐段正文（供引文逐字核验）

用法：
    python scripts/compare_prep.py --input /input --out /app/work
    python scripts/compare_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare_kit as K  # noqa: E402

DOC_PATTERNS = ("*.md", "*.txt", "*.json")


def load_workorder(path):
    """工单里可能叫 fields / output_contract / contract / schema / matrix_fields。"""
    w = K.read_json(path, default={}) or {}
    if not isinstance(w, dict):
        return {}, {}
    fields = None
    for key in ("fields", "matrix_fields", "columns", "field_definitions"):
        v = w.get(key)
        if isinstance(v, list) and v:
            fields = [x if isinstance(x, str) else (x.get("name") or x.get("field") or "")
                      for x in v]
            fields = [f for f in fields if f]
            break
        if isinstance(v, dict) and v:
            fields = list(v.keys())
            break
    contract = {}
    for key in ("output_contract", "contract", "required_outputs", "outputs"):
        v = w.get(key)
        if isinstance(v, dict) and v:
            contract = v
            break
    return (w, fields or []), contract


def collect_docs(input_dir, workorder):
    docs = []
    listed = workorder.get("documents") or workorder.get("papers") or workorder.get("corpus")
    if isinstance(listed, list):
        for i, item in enumerate(listed, 1):
            if isinstance(item, str):
                docs.append({"doc_id": f"D{i:02d}", "path": item})
            elif isinstance(item, dict):
                did = item.get("id") or item.get("doc_id") or item.get("document_id") or f"D{i:02d}"
                docs.append({"doc_id": str(did),
                             "path": item.get("path") or item.get("file") or "",
                             "title": item.get("title") or ""})
    SKIP_NAMES = {"workorder.json", "comparison-workorder.json", "case.json",
                  "matrix.json", "decisions.json", "plan.json", "corpus.json",
                  "result.json", "verification.json", "report.md"}
    found = []
    for d in (os.path.join(input_dir, "corpus"), os.path.join(input_dir, "materials"), input_dir):
        for pat in DOC_PATTERNS:
            for p in sorted(glob.glob(os.path.join(d, pat))):
                name = os.path.basename(p).lower()
                if name in SKIP_NAMES or name.startswith(("matrix", "plan", "corpus", "result", "verification")):
                    continue
                found.append(p)
    for p in sorted(set(found)):
        docs.append({"doc_id": os.path.splitext(os.path.basename(p))[0], "path": p})
    # 去重
    seen, out = set(), []
    for d in docs:
        if d["doc_id"] in seen:
            continue
        seen.add(d["doc_id"])
        out.append(d)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="输入目录（含 comparison-workorder.json 与语料）")
    ap.add_argument("--case", help="直接给 case.json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    input_dir = args.input or os.path.dirname(os.path.abspath(args.case))
    input_dir = os.path.abspath(input_dir)
    wo_path = None
    for name in ("comparison-workorder.json", "workorder.json", "case.json"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            wo_path = p
            break
    if args.case and os.path.exists(args.case):
        wo_path = args.case

    if not wo_path:
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": "no_workorder"})
        print(json.dumps({"status": "failed", "reason": "no_workorder"}, ensure_ascii=False))
        return 2

    (workorder, fields), contract = load_workorder(wo_path)
    case_id = (workorder.get("case_id") or workorder.get("id")
               or os.path.basename(os.path.dirname(wo_path)))

    docs = collect_docs(input_dir, workorder)
    corpus, doc_meta, candidates = {}, [], []
    for d in docs:
        path = d["path"] if os.path.isabs(d["path"]) else os.path.join(input_dir, d["path"])
        if not os.path.exists(path):
            continue
        raw = K.read_text(path)
        if not raw.strip():
            continue
        paras = K.paragraphs(raw)
        corpus[d["doc_id"]] = {"path": os.path.relpath(path, input_dir), "paragraphs": paras}
        nums = K.numbers_with_unit(raw)
        doc_meta.append({
            "doc_id": d["doc_id"],
            "title": d.get("title") or "",
            "path": os.path.relpath(path, input_dir),
            "paragraphs": len(paras),
            "numbers_found": len(nums),
        })
        for p in paras:
            for n in K.numbers_with_unit(p["text"]):
                candidates.append({"doc_id": d["doc_id"], "paragraph_id": p["paragraph_id"],
                                   "value": n["value"], "unit": n["unit"], "span": n["span"]})

    if not doc_meta:
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": "no_documents", "case_id": case_id})
        print(json.dumps({"status": "failed", "reason": "no_documents"}, ensure_ascii=False))
        return 2

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "workorder": os.path.basename(wo_path),
        "fields": fields,
        "output_contract": contract,
        "compare_dimensions": K.COMPARE_DIMS,
        "documents": doc_meta,
        "candidate_values": candidates[:400],
        "candidate_count": len(candidates),
        "rules": [
            "C01 每个单元格必须带 source_document_id 与 paragraph_id，且 quote 能在该段逐字找到",
            "C02 数值必须出现在 quote 里；有数值就要有单位",
            "C03 汇总前先做可比性体检：task / metric / units / material / pollutant / budget",
            "C04 不可比或未报告的条目必须保留（noncomparable / unreported），不得为凑整表而丢弃",
            "C05 结论冲突要归因到 dataset / condition / unit / material / metric_definition / budget / population / unreported",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "corpus.json"), corpus)

    print(json.dumps({
        "status": "ok",
        "case_id": case_id,
        "documents": len(doc_meta),
        "paragraphs": sum(d["paragraphs"] for d in doc_meta),
        "candidate_values": len(candidates),
        "fields": fields,
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
