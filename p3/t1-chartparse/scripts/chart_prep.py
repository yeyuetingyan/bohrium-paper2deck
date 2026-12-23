#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1: inventory /input, decode chart images and parse all original tables.

Nothing is guessed: unreadable images keep their machine-checkable issues;
tables keep file SHA-256 and row counts.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import trace_log as T  # noqa: E402

# minimum readable image dimensions (mutation tests lower these constants)
MIN_WIDTH = 160
MIN_HEIGHT = 120
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")
TABLE_EXTS = (".csv", ".tsv", ".tab", ".json", ".md", ".markdown", ".txt")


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
    task_text = ""
    task_path = None
    for name in ("task.md", "task.txt", "requirement.md", "requirements.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            task_text = C.read_text(p)
            task_path = name
            break
    files = C.iter_input_files(input_dir)
    file_rows = []
    images = []
    tables = []
    warnings = []
    for rel, p in files:
        ext = os.path.splitext(rel)[1].lower()
        row = {"path": rel, "bytes": os.path.getsize(p), "sha256": C.sha256_file(p),
               "kind": ext.lstrip(".") or "none"}
        file_rows.append(row)
        if ext in IMAGE_EXTS:
            # honor MIN_WIDTH/MIN_HEIGHT as injectable module constants
            facts = C.analyze_image(p, rel)
            # module constants are checked here so mutation tests on them are observable
            if facts.get("width") is not None and facts.get("height") is not None:
                if facts["width"] < MIN_WIDTH or facts["height"] < MIN_HEIGHT:
                    if not any(x.startswith("too_small") for x in facts["issues"]):
                        facts["issues"].append("too_small:%dx%d" % (facts["width"], facts["height"]))
                else:
                    facts["issues"] = [x for x in facts["issues"] if not x.startswith("too_small")]
            facts["readable"] = not any(i.split(":")[0] in
                                        ("missing_file", "empty_file", "decode_failed",
                                         "too_small", "blank_or_low_contrast", "no_axis_or_data")
                                        for i in facts["issues"])
            images.append(facts)
        elif ext in TABLE_EXTS:
            if rel == "case.json" or rel == task_path:
                continue
            tables.extend(C.parse_table_file(p, rel))
    if not images:
        warnings.append("no_image_found under input")
    if not tables:
        warnings.append("no_original_table_found under input")
    for img in images:
        if not img.get("readable"):
            warnings.append("unreadable_image:%s:%s" % (img.get("path"), ",".join(img.get("issues") or [])))
    for t in tables:
        if t.get("error"):
            warnings.append("table_error:%s:%s" % (t.get("path"), t.get("error")))
    inventory = {
        "case_id": str(case.get("case_id") or case.get("caseId") or case.get("id") or "unknown-case"),
        "input_dir": input_dir,
        "task": {"task_text": task_text, "task_path": task_path},
        "case": case,
        "files": file_rows,
        "images": images,
        "tables": tables,
        "warnings": warnings,
        "summary": {
            "n_files": len(file_rows), "n_images": len(images),
            "n_readable_images": sum(1 for i in images if i.get("readable")),
            "n_tables": len(tables), "total_table_rows": sum(t.get("n_rows", 0) for t in tables),
        },
    }
    C.write_json(os.path.join(work, "inventory.json"), inventory)
    T.append(work, "prep", "ok", "chart_prep.py",
             outputs=["inventory.json"], evidence_locator="work:inventory.json#summary",
             command="python scripts/chart_prep.py --input %s --work %s" % (input_dir, work),
             extra={"n_files": len(file_rows), "n_images": len(images), "n_tables": len(tables)})
    print("chart_prep: %d files, %d images (readable %d), %d tables, warnings=%d" % (
        len(file_rows), len(images), inventory["summary"]["n_readable_images"],
        len(tables), len(warnings)))
    for w in warnings:
        print("WARN", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
