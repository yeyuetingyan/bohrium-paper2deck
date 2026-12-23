#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1: build a citable material index from /input.

Supports explicit materials.json/evidence.json (normalized items + citations +
missing items) and falls back to splitting text/CSV/JSON input files into
paragraph-level materials. Missing pages/data become explicit missing_inputs;
nothing is invented.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import trace_log as T  # noqa: E402


def norm_item(item, idx, input_dir, warnings):
    if isinstance(item, str):
        item = {"text": item}
    mid = str(item.get("id") or item.get("material_id") or item.get("key") or ("M%d" % (idx + 1)))
    path = item.get("path") or item.get("file") or item.get("source_path")
    page = item.get("page")
    if page is None:
        page = item.get("page_number")
    text = item.get("text")
    if text is None:
        text = item.get("content")
    if text is None:
        text = item.get("excerpt")
    if text is None:
        text = item.get("quote")
    available = item.get("available", True)
    reason = item.get("missing_reason") or item.get("reason")
    if item.get("missing_page") or item.get("missing_data"):
        available = False
        reason = reason or ("missing_page" if item.get("missing_page") else "data_missing")
    if not available and not reason:
        reason = "unavailable"
    if available and text is None and path:
        p = os.path.join(input_dir, str(path))
        if os.path.isfile(p):
            ext = os.path.splitext(p)[1].lower()
            if ext in (".md", ".markdown", ".txt", ".csv", ".tsv", ".tab", ".json"):
                text = C.read_text(p)
        else:
            warnings.append("material_path_missing:%s:%s" % (mid, path))
    if not available and text is not None:
        # keep a supplied text only if explicitly available; otherwise drop it to avoid passing missing data as fact
        text = None
    locator = item.get("locator") or {
        "path": path, "page": page,
        "section": item.get("section"), "paragraph": item.get("paragraph"),
        "line": item.get("line"),
    }
    if not isinstance(locator, dict):
        locator = {"path": path, "page": page}
    locator.setdefault("path", path)
    locator.setdefault("page", page)
    nums = C.numbers_with_units(text or "")
    return {
        "id": mid, "path": path, "page": page, "available": bool(available),
        "missing_reason": None if available else reason,
        "text": text, "locator": locator, "numbers": nums,
        "type": item.get("type") or "material", "title": item.get("title"),
        "doi": item.get("doi"),
        "conflict": item.get("conflict") or item.get("conflicts"),
        "redundant_with": item.get("redundant_with") or item.get("redundancy"),
        "sha256": C.sha256_file(os.path.join(input_dir, path)) if path and os.path.isfile(os.path.join(input_dir, path)) else None,
    }


def norm_citation(c, idx):
    if isinstance(c, str):
        c = {"key": c}
    key = str(c.get("key") or c.get("id") or c.get("citekey") or ("S%d" % (idx + 1)))
    return {
        "key": key, "title": c.get("title"), "authors": c.get("authors") or c.get("author"),
        "year": c.get("year"), "journal": c.get("journal"), "doi": c.get("doi"),
        "page": c.get("page"), "quote": c.get("quote"),
        "full_text_available": c.get("full_text_available", c.get("fulltext", True)),
        "path": c.get("path"), "source": c.get("source"),
        "note": c.get("note"),
    }


def load_materials_json(input_dir, warnings):
    for name in ("materials.json", "evidence.json", "material_index.json"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            obj = C.read_json(p, default=None)
            if obj is None:
                warnings.append("materials_file_invalid_json:%s" % name)
                continue
            if isinstance(obj, list):
                return {"materials": obj, "citations": [], "missing": [], "conflicts": []}, name
            if isinstance(obj, dict):
                mats = obj.get("materials") or obj.get("items") or obj.get("evidence") or []
                cits = obj.get("citations") or obj.get("references") or []
                missing = obj.get("missing") or obj.get("missing_inputs") or []
                if not isinstance(mats, list):
                    mats = []
                if not isinstance(cits, list):
                    cits = []
                if not isinstance(missing, list):
                    missing = []
                return {"materials": mats, "citations": cits, "missing": missing,
                        "conflicts": obj.get("conflicts") or [], "redundancy": obj.get("redundancy") or []}, name
    return None, None


def fallback_materials(input_dir, files, task_path, warnings):
    mats, cits = [], []
    skip_names = {"case.json", "materials.json", "evidence.json", "material_index.json",
                  "references.json", "sources.json", "plan.json", "plan_template.json"}
    for rel, p in files:
        if rel in skip_names or rel == task_path:
            continue
        ext = os.path.splitext(rel)[1].lower()
        if ext in (".md", ".markdown", ".txt"):
            txt = C.read_text(p)
            page = None
            for i, para in enumerate(re.split(r"\n\s*\n", txt)):
                para = para.strip()
                if not para:
                    continue
                kept = [ln for ln in para.splitlines() if not re.match(r"^#{1,6}\s", ln)]
                para = "\n".join(kept).strip()
                if not para:
                    continue
                mm = re.search(r"(?:\[page\s*(\d+)\]|---\s*page\s*(\d+)\s*---|page\s*(\d+)\s*[:：])", para, re.I)
                if mm:
                    page = int(next(g for g in mm.groups() if g))
                mats.append({"id": "M%d" % (len(mats) + 1), "path": rel, "page": page,
                             "available": True, "text": para, "section": None,
                             "locator": {"path": rel, "page": page, "paragraph": i + 1},
                             "type": "text"})
        elif ext in (".csv", ".tsv", ".tab"):
            try:
                txt = C.read_text(p)
                mats.append({"id": "M%d" % (len(mats) + 1), "path": rel, "page": None,
                             "available": True, "text": txt, "type": "table",
                             "locator": {"path": rel, "line": 1}})
            except Exception as exc:
                warnings.append("table_read_failed:%s:%s" % (rel, exc))
        elif ext == ".json":
            obj = C.read_json(p, default=None)
            if isinstance(obj, (dict, list)):
                mats.append({"id": "M%d" % (len(mats) + 1), "path": rel, "page": None,
                             "available": True, "text": C.write_json if False else str(obj),
                             "type": "json", "locator": {"path": rel}})
    # optional references file
    for name in ("references.json", "sources.json"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            obj = C.read_json(p, default=None)
            if isinstance(obj, list):
                cits.extend(obj)
            elif isinstance(obj, dict) and isinstance(obj.get("references"), list):
                cits.extend(obj["references"])
    return mats, cits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    input_dir, work = os.path.abspath(args.input), os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    case = C.read_json(os.path.join(input_dir, "case.json"), default={})
    if not isinstance(case, dict):
        case = {}
    task_text, task_path = "", None
    for name in ("task.md", "task.txt", "requirement.md", "requirements.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            task_text, task_path = C.read_text(p), name
            break
    files = C.iter_input_files(input_dir)
    file_rows = [{"path": rel, "bytes": os.path.getsize(p), "sha256": C.sha256_file(p)}
                 for rel, p in files]
    warnings = []
    data, source_file = load_materials_json(input_dir, warnings)
    conflicts, redundancy = [], []
    if data is None:
        mats_raw, cits_raw = fallback_materials(input_dir, files, task_path, warnings)
    else:
        mats_raw = data["materials"]
        cits_raw = data["citations"]
        conflicts = data.get("conflicts") or []
        redundancy = data.get("redundancy") or []
        # also collect missing entries
        extra_missing = data.get("missing") or []
        for m in extra_missing:
            if isinstance(m, dict):
                m = dict(m)
                m.setdefault("available", False)
                m.setdefault("id", "MISS%d" % (len(mats_raw) + 1))
                if "reason" not in m and "missing_reason" not in m:
                    m["missing_reason"] = "missing"
                mats_raw.append(m)
    # citations may also live in case.json
    if isinstance(case.get("citations"), list):
        cits_raw = list(case["citations"]) + list(cits_raw or [])
    if isinstance(case.get("references"), list):
        cits_raw = list(case["references"]) + list(cits_raw or [])
    materials = [norm_item(m, i, input_dir, warnings) for i, m in enumerate(mats_raw or [])]
    citations = [norm_citation(c, i) for i, c in enumerate(cits_raw or [])]
    missing_inputs = []
    for m in materials:
        if not m["available"]:
            missing_inputs.append({
                "missing_id": m["id"], "item": m.get("title") or m["id"],
                "path": m["path"], "page": m["page"],
                "reason": m["missing_reason"] or "unavailable",
                "claim_id": None,
            })
    # explicit case-level missing declarations without a material item
    for key in ("missing", "missing_inputs", "gaps"):
        v = case.get(key)
        if isinstance(v, list):
            for i, x in enumerate(v):
                if isinstance(x, str):
                    x = {"item": x}
                if not isinstance(x, dict):
                    continue
                if any((x.get("item") and x.get("item") == mi.get("item")) for mi in missing_inputs):
                    continue
                missing_inputs.append({
                    "missing_id": x.get("id") or ("MISS%d" % (len(missing_inputs) + 1)),
                    "item": x.get("item") or x.get("name") or "unspecified item",
                    "path": x.get("path"), "page": x.get("page"),
                    "reason": x.get("reason") or x.get("missing_reason") or "missing",
                    "claim_id": None,
                })
    # section skeleton for the agent's plan
    import copy
    template = None
    for key in ("sections", "outline", "section_template", "structure"):
        v = case.get(key)
        if isinstance(v, list) and v:
            template = v
            break
    if template is None:
        for key in ("section_template", "required_sections"):
            v = case.get(key)
            if isinstance(v, list) and v:
                template = v
                break
    section_names = []
    for x in template or []:
        if isinstance(x, str):
            section_names.append(x)
        elif isinstance(x, dict):
            section_names.append(str(x.get("heading") or x.get("name") or x.get("title") or "Section"))
    if not section_names:
        section_names = ["Abstract", "Introduction", "Methods", "Results", "Discussion", "Conclusion"]
    plan_template = {
        "title": case.get("title") or "Untitled manuscript",
        "sections": [{"heading": h, "level": 1, "paragraphs": []} for h in section_names],
        "notes": "Fill paragraphs with claims and evidence_ids/citations from materials.json. Do not add facts absent from materials.",
    }
    out = {
        "case_id": str(case.get("case_id") or case.get("caseId") or case.get("id") or "unknown-case"),
        "input_dir": input_dir,
        "task": {"task_text": task_text, "task_path": task_path},
        "case": case,
        "files": file_rows,
        "materials_source": source_file or "fallback_files",
        "materials": materials,
        "citations": citations,
        "missing_inputs": missing_inputs,
        "conflicts": conflicts,
        "redundancy": redundancy,
        "warnings": warnings,
        "summary": {
            "n_files": len(file_rows), "n_materials": len(materials),
            "n_available_materials": sum(1 for m in materials if m["available"]),
            "n_citations": len(citations), "n_missing_inputs": len(missing_inputs),
        },
    }
    C.write_json(os.path.join(work, "materials.json"), out)
    C.write_json(os.path.join(work, "plan_template.json"), plan_template)
    T.append(work, "prep", "ok", "pw_prep.py",
             outputs=["materials.json", "plan_template.json"],
             evidence_locator="work:materials.json#materials",
             command="python scripts/pw_prep.py --input %s --work %s" % (input_dir, work),
             extra={"n_materials": len(materials), "n_citations": len(citations)})
    print("pw_prep: materials=%d (available %d), citations=%d, missing=%d, warnings=%d" % (
        len(materials), out["summary"]["n_available_materials"], len(citations),
        len(missing_inputs), len(warnings)))
    for w in warnings:
        print("WARN", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
