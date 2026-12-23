#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_prep.py — inventory files, parse pages/paragraphs, load annotations & notes."""
from __future__ import annotations
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402

SKIP = {"case.json", "task.md", "annotations.json", "notes.json"}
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
    if ext not in (".md", ".txt", ".csv", ".tsv", ".json"):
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


def version_stem(path):
    base = os.path.splitext(os.path.basename(path))[0]
    base = re.sub(r"(?i)(?:[_\-\s]*(?:v\d+|final|copy|副本|版本\d*|修订\d*))+$", "", base)
    return base.lower()


def fallback_markdown_annotations(doc, text):
    """Optional fallback: blockquote lines in a markdown doc become highlight annotations."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*>\s?(.+?)\s*$", line)
        if m and len(m.group(1).strip()) >= 6:
            q = m.group(1).strip()
            para, why = C.find_para_by_quote(doc, q)
            if para:
                out.append({"annotation_id": "auto_%s_%d" % (doc["doc_id"], len(out) + 1),
                            "doc_ref": doc["path"], "doc_id": doc["doc_id"], "page": para.get("page"),
                            "locator": para.get("para_id"), "quote": q, "type": "highlight",
                            "color": "unknown", "note": "", "tags": [], "source": "markdown_blockquote"})
    return out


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

    docs, files, missing = [], [], []
    paths = []
    for dp, dn, fn in os.walk(input_dir):
        dn[:] = sorted(d for d in dn if d not in ("__pycache__", ".git"))
        for f in sorted(fn):
            paths.append(os.path.join(dp, f))
    idx = 0
    for path in sorted(paths):
        rel = os.path.relpath(path, input_dir).replace("\\", "/")
        base = os.path.basename(path)
        if base in SKIP or base.startswith(".") or rel in ROOT_EXAMPLE_DOCS:
            continue
        size = os.path.getsize(path)
        mode = oct(os.stat(path).st_mode & 0o777)
        sha = C.sha256_file(path)
        ext = os.path.splitext(path)[1].lower().lstrip(".") or "text"
        txt, ok, why = read_doc(path)
        idx += 1
        doc_id = "D%03d" % idx
        paras = C.split_pages_paragraphs(txt) if ok else []
        doc = {"doc_id": doc_id, "path": rel, "title": os.path.splitext(base)[0],
               "type": ext, "size": size, "sha256": sha, "mode": mode,
               "readable": bool(ok and txt.strip()), "reason": why,
               "paragraphs": paras, "text": txt if ok else ""}
        docs.append(doc)
        files.append({"doc_id": doc_id, "path": rel, "type": ext, "size": size, "sha256": sha,
                      "mode": mode, "readable": doc["readable"], "reason": why,
                      "version_stem": version_stem(path)})
        if not doc["readable"]:
            missing.append({"kind": "file", "path": rel, "doc_id": doc_id, "reason": why or "unavailable"})

    # duplicate files by sha256; version groups by version stem
    by_sha, by_ver = {}, {}
    for f in files:
        if f["sha256"]:
            by_sha.setdefault(f["sha256"], []).append(f["path"])
        by_ver.setdefault(f["version_stem"], []).append(f["path"])
    duplicate_files = [{"sha256": h, "paths": ps} for h, ps in by_sha.items() if len(ps) > 1]
    version_groups = [{"version_stem": k, "paths": ps} for k, ps in by_ver.items() if len(ps) > 1]

    ann_src = find_control(input_dir, "annotations.json")
    raw_ann = C.read_json(ann_src, None) if ann_src else None
    if isinstance(raw_ann, dict):
        raw_ann = raw_ann.get("annotations") or []
    annotations = []
    if isinstance(raw_ann, list):
        for i, a in enumerate(raw_ann):
            if not isinstance(a, dict):
                continue
            ref = a.get("doc_id") or a.get("doc") or a.get("doc_ref") or a.get("document") or a.get("file") or a.get("path") or ""
            doc = C.find_doc(docs, ref)
            ann = {
                "annotation_id": str(a.get("annotation_id") or a.get("id") or ("A%03d" % (i + 1))),
                "doc_ref": ref, "doc_id": doc["doc_id"] if doc else None,
                "doc_path": doc["path"] if doc else None,
                "page": a.get("page") if isinstance(a.get("page"), int) else None,
                "locator": a.get("locator") or a.get("para_id"),
                "quote": str(a.get("quote") or "").strip(),
                "type": str(a.get("type") or "other"),
                "color": a.get("color"), "note": str(a.get("note") or ""),
                "tags": a.get("tags") if isinstance(a.get("tags"), list) else [],
                "version": a.get("version"), "status": a.get("status"),
                "source": str(a.get("source") or "annotations.json"),
            }
            annotations.append(ann)
    else:
        # no structured list and no explicit empty list: simple Markdown blockquote fallback
        if raw_ann is None:
            for d in docs:
                if d["type"] in ("md", "txt") and d["readable"]:
                    annotations += fallback_markdown_annotations(d, d["text"])
    # snapshot source annotation metadata for independent preservation checks
    annotations_source = [{"annotation_id": a.get("annotation_id"), "doc_ref": a.get("doc_ref"),
                           "quote": a.get("quote"), "type": a.get("type"), "color": a.get("color"),
                           "tags": a.get("tags"), "note": a.get("note"), "page": a.get("page")}
                          for a in annotations]
    C.write_json(os.path.join(args.work, "annotations_source.json"), annotations_source)
    # resolve each annotation's page/locator from quote; keep unresolved explicit
    unresolved_ann = []
    for a in annotations:
        doc = C.find_doc(docs, a.get("doc_id") or a.get("doc_ref"))
        a["doc_id"] = doc["doc_id"] if doc else None
        a["doc_path"] = doc["path"] if doc else None
        if not doc:
            unresolved_ann.append({"annotation_id": a["annotation_id"], "reason": "doc_not_found",
                                   "doc_ref": a.get("doc_ref")})
            a["anchor_ok"], a["anchor_reason"] = False, "doc_not_found"
            continue
        para, why = C.find_para_by_quote(doc, a.get("quote", ""), a.get("page"))
        if not para:
            unresolved_ann.append({"annotation_id": a["annotation_id"], "reason": why,
                                   "doc_ref": a.get("doc_ref"), "quote": a.get("quote")})
            a["anchor_ok"], a["anchor_reason"] = False, why
        else:
            a["anchor_ok"], a["anchor_reason"] = True, "ok"
            a["page"] = para.get("page") if para.get("page") is not None else a.get("page")
            a["locator"] = para.get("para_id")
    # duplicate annotation groups (same doc + normalized quote)
    groups = {}
    for a in annotations:
        if a.get("anchor_ok"):
            groups.setdefault((a.get("doc_id"), C.norm(a.get("quote"))), []).append(a["annotation_id"])
    duplicate_annotations = [{"doc_id": k[0], "quote_norm": k[1], "annotation_ids": v}
                             for k, v in groups.items() if len(v) > 1]

    C.write_json(os.path.join(args.work, "annotations.json"), annotations)
    notes_src = find_control(input_dir, "notes.json")
    notes = C.read_json(notes_src, {}) if notes_src else {}
    if not isinstance(notes, dict):
        notes = {}
    for k, default in (("entries", []), ("links", []), ("conflicts", []),
                       ("duplicates", []), ("missing", [])):
        notes.setdefault(k, default)
    C.write_json(os.path.join(args.work, "notes.json"), notes)
    C.write_json(os.path.join(args.work, "notes_template.json"), {
        "entries": [{"entry_id": "K1", "title": "...", "summary": "...", "topics": [], "tags": [], "entities": [],
                     "status": "supported|inference|unresolved",
                     "claims": [{"claim_id": "C1", "text": "...", "annotation_ids": ["A1"],
                                 "evidence": [{"doc_id": "D001", "locator": "p001", "page": 1, "quote": "verbatim"}],
                                 "status": "supported"}]}],
        "links": [{"link_id": "L1", "from": "K1", "to": "K2", "basis": "shared_annotation|shared_topic|explicit_note",
                   "evidence": [{"annotation_id": "A1"}]}],
        "conflicts": [{"conflict_id": "CF1", "statement": "...", "entry_ids": ["K1", "K2"], "evidence": []}],
        "duplicates": [{"duplicate_id": "D1", "annotation_ids": ["A1", "A2"], "reason": "..."}],
        "missing": [{"missing_id": "M1", "path": "...", "reason": "..."}],
    })
    lib = {"schema": C.VERSION, "case_id": case_id, "task": task[:4000], "output_contract": contract,
           "files": files, "docs": [{"doc_id": d["doc_id"], "path": d["path"], "title": d["title"],
                                      "type": d["type"], "sha256": d["sha256"], "mode": d["mode"],
                                      "readable": d["readable"], "reason": d["reason"],
                                      "paragraphs": d["paragraphs"]} for d in docs],
           "annotations": annotations, "unresolved_annotations": unresolved_ann,
           "duplicate_files": duplicate_files, "duplicate_annotations": duplicate_annotations,
           "version_groups": version_groups, "missing_inputs": missing}
    C.write_json(os.path.join(args.work, "library.json"), lib)
    C.write_json(os.path.join(args.work, "plan.json"), {
        "schema": C.VERSION, "case_id": case_id, "output_contract": contract,
        "files": [{"doc_id": f["doc_id"], "path": f["path"], "sha256": f["sha256"],
                   "mode": f["mode"], "readable": f["readable"]} for f in files],
        "duplicate_files": duplicate_files, "duplicate_annotations": duplicate_annotations,
        "version_groups": version_groups, "annotations": len(annotations),
        "unresolved_annotations": unresolved_ann,
        "next": "read library.json, write work/notes.json, then run an_build.py"})
    print(json.dumps({"status": "ok" if any(d["readable"] for d in docs) else "blocked",
                      "case_id": case_id, "files": len(files),
                      "readable_files": sum(1 for f in files if f["readable"]),
                      "annotations": len(annotations), "unresolved_annotations": len(unresolved_ann),
                      "duplicate_files": len(duplicate_files), "duplicate_annotations": len(duplicate_annotations),
                      "version_groups": len(version_groups), "missing_inputs": missing},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
