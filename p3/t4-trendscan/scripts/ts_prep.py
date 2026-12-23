#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ts_prep.py — inventory materials, split paragraphs, prepare trendscan work files."""
from __future__ import annotations
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ts_common as C  # noqa: E402

SKIP = {"case.json", "task.md", "records.json", "analysis.json"}
ROOT_EXAMPLE_DOCS = {"README.md", "sample_output.md"}


def read_doc(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        try:
            import fitz  # type: ignore
            doc = fitz.open(path)
            return "\n\n".join(page.get_text("text") for page in doc), True, ""
        except Exception as e:
            return "", False, "pdf_parser_unavailable_or_unreadable:" + type(e).__name__
    if ext not in (".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml"):
        return "", False, "unsupported_file_type"
    txt = C.read_text(path)
    if not txt.strip():
        return "", False, "empty_or_unreadable"
    if ext == ".json":
        obj = C.read_json(path, None)
        if obj is not None:
            txt = json.dumps(obj, ensure_ascii=False, indent=2)
    return txt, True, ""


def find_control(input_dir, name):
    for cand in (os.path.join(input_dir, name), os.path.join(input_dir, "materials", name)):
        if os.path.exists(cand):
            return cand
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    os.makedirs(args.work, exist_ok=True)
    input_dir = os.path.abspath(args.input)
    case = C.read_json(os.path.join(input_dir, "case.json"), {}) or {}
    if not isinstance(case, dict):
        case = {}
    case_id = case.get("case_id") or case.get("id") or os.path.basename(input_dir)
    contract = case.get("output_contract") or {}
    task = C.read_text(os.path.join(input_dir, "task.md"))

    docs, inventory, missing = [], [], []
    for ctrl, why in (("case.json", "control_file_missing"), ("task.md", "control_file_missing")):
        if not os.path.exists(os.path.join(input_dir, ctrl)):
            missing.append({"path": ctrl, "doc_id": None, "reason": why})
    if not task.strip() and os.path.exists(os.path.join(input_dir, "task.md")):
        missing.append({"path": "task.md", "doc_id": None, "reason": "empty_or_unreadable"})
    idx = 0
    all_files = []
    for dp, dn, fn in os.walk(input_dir):
        dn[:] = sorted(d for d in dn if d not in ("__pycache__", ".git"))
        for f in sorted(fn):
            all_files.append(os.path.join(dp, f))
    for path in sorted(all_files):
        rel = os.path.relpath(path, input_dir).replace("\\", "/")
        base = os.path.basename(path)
        is_root_example_doc = rel in ROOT_EXAMPLE_DOCS
        if base in SKIP or base.startswith(".") or is_root_example_doc:
            continue
        size = os.path.getsize(path)
        kind = os.path.splitext(path)[1].lower().lstrip(".") or "text"
        txt, ok, why = read_doc(path)
        idx += 1
        doc_id = "D%03d" % idx
        paragraphs = C.split_paragraphs(txt) if ok else []
        doc = {"doc_id": doc_id, "path": rel, "title": os.path.splitext(base)[0],
               "kind": kind, "sha256": C.sha256_file(path), "size": size,
               "available": bool(ok and txt.strip()), "reason": why,
               "paragraphs": paragraphs}
        docs.append(doc)
        inventory.append({"path": rel, "doc_id": doc_id, "kind": kind, "size": size,
                          "sha256": doc["sha256"], "available": doc["available"], "reason": why})
        if not doc["available"]:
            missing.append({"path": rel, "doc_id": doc_id, "reason": why or "unavailable"})

    rec_src = find_control(input_dir, "records.json")
    rec_obj = C.read_json(rec_src, {"records": []}) if rec_src else {"records": []}
    if isinstance(rec_obj, list):
        rec_obj = {"records": rec_obj, "excluded": []}
    if not isinstance(rec_obj, dict):
        rec_obj = {"records": [], "excluded": []}
    rec_obj.setdefault("records", [])
    rec_obj.setdefault("excluded", [])
    C.write_json(os.path.join(args.work, "records.json"), rec_obj)
    C.write_json(os.path.join(args.work, "records_template.json"),
                 {"records": [{"record_id": "R1", "title": "work title", "year": 2020,
                               "year_basis": "online|print|preprint|not_reported",
                               "topics": ["topic"], "venue": "", "citations": 0,
                               "inclusion": "included", "reason": "",
                               "source": {"doc_id": "D001", "locator": "p001", "quote": "verbatim"}}],
                  "excluded": []})
    ana_src = find_control(input_dir, "analysis.json")
    ana_obj = C.read_json(ana_src, {}) if ana_src else {}
    if not isinstance(ana_obj, dict):
        ana_obj = {}
    for k in C.REQUIRED_PRODUCTS:
        ana_obj.setdefault(k, [])
    ana_obj.setdefault("conflicts", [])
    ana_obj.setdefault("uncertainty", [])
    C.write_json(os.path.join(args.work, "analysis.json"), ana_obj)
    C.write_json(os.path.join(args.work, "analysis_template.json"), {
        "question": "research question", "scope": {"time_range": [], "inclusion_rules": [], "exclusion_rules": []},
        "search_protocol": "search/screening protocol",
        "trends": [{"trend_id": "T1", "statement": "", "state": "directly_supported",
                    "topic": "", "trend_basis": "yearly_counts|topic_counts|topic_year|growth|stages",
                    "stat_basis": [{"metric": "yearly_counts", "selector": "2020", "reported": 1,
                                    "slice": "纳入记录按年统计口径"}],
                    "evidence": [{"doc_id": "D001", "locator": "p001", "quote": "verbatim"}]}],
        "topic_evolution": [{"evolution_id": "E1", "topic": "", "canonical_topic": "",
                             "merge_basis": "topic_terms_from_records：按记录 topics 字段限定的归并规则",
                             "stage": "emergence|growth|consolidation|decline", "stage_basis": "topic_year",
                             "statement": "", "state": "reasonable_inference",
                             "evidence": [{"doc_id": "D001", "locator": "p001", "quote": "verbatim"}]}],
        "representative_works": [{"rep_id": "RP1", "record_id": "R1", "stage": "",
                                  "selection_basis": "stage_cover + method_first",
                                  "state": "directly_supported",
                                  "evidence": [{"doc_id": "D001", "locator": "p001", "quote": "verbatim"}]}],
        "gaps": [{"gap_id": "G1", "statement": "", "state": "cannot_determine",
                  "gap_basis": "explicit_limitation|unresolved_conflict|method_failure|evidence_gap",
                  "search_scope": "scope and query", "stat_basis": [{"metric": "topic_counts", "selector": "topic",
                                                                      "reported": 1, "slice": "纳入记录主题统计"}],
                  "evidence": [{"doc_id": "D001", "locator": "p001", "quote": "verbatim"}],
                  "exclusion_evidence": [{"doc_id": "D001", "locator": "p001", "quote": "verbatim"}]}],
        "conflicts": [], "uncertainty": []})

    corpus = {
        "schema": C.VERSION,
        "status": ("ok" if any(d["available"] for d in docs) and not missing
                   else ("partial" if any(d["available"] for d in docs) else "blocked")),
        "case_id": case_id, "task": task[:4000], "output_contract": contract,
        "docs": docs, "file_inventory": inventory, "missing_inputs": missing,
        "records_source": os.path.relpath(rec_src, input_dir).replace("\\", "/") if rec_src else "",
        "analysis_source": os.path.relpath(ana_src, input_dir).replace("\\", "/") if ana_src else "",
    }
    C.write_json(os.path.join(args.work, "corpus.json"), corpus)
    C.write_json(os.path.join(args.work, "plan.json"), {
        "schema": C.VERSION, "case_id": case_id, "output_contract": contract,
        "docs": [{"doc_id": d["doc_id"], "path": d["path"], "available": d["available"],
                  "paragraphs": len(d["paragraphs"])} for d in docs],
        "missing_inputs": missing,
        "next": "read corpus.json, write work/records.json and work/analysis.json, then run ts_compute.py",
    })
    print(json.dumps({"status": corpus["status"], "case_id": case_id, "docs": len(docs),
                      "available_docs": sum(1 for d in docs if d["available"]),
                      "missing_inputs": missing, "paragraphs": sum(len(d["paragraphs"]) for d in docs)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
