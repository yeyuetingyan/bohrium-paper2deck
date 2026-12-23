#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_assemble.py — write annotation/knowledge deliverables with audit trail."""
from __future__ import annotations
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    work, out = args.work, args.out
    lib = C.read_json(os.path.join(work, "library.json"), {}) or {}
    built = C.read_json(os.path.join(work, "entries.json"), {}) or {}
    index = C.read_json(os.path.join(work, "index.json"), {}) or {}
    checks_wrap = C.read_json(os.path.join(work, "checks.json"), None)
    if not isinstance(checks_wrap, dict):
        print(json.dumps({"status": "blocked", "reason": "checks_missing"}, ensure_ascii=False))
        return 2
    hard = checks_wrap.get("hard_failed") or []
    soft = checks_wrap.get("soft_failed") or []
    missing_reasons = (bool(lib.get("missing_inputs")) or bool(lib.get("unresolved_annotations"))
                       or bool(built.get("missing")))
    if hard:
        status = "blocked"
    elif soft or missing_reasons:
        status = "partial"
    else:
        status = "ok"

    annotations = lib.get("annotations") or []
    entries = built.get("entries") or []
    links = built.get("links") or []
    conflicts = built.get("conflicts") or []
    duplicates = built.get("duplicates") or []
    missing = built.get("missing") or []
    files = lib.get("files") or []
    docs = lib.get("docs") or []

    result = {
        "schema": C.VERSION,
        "case_id": lib.get("case_id", ""),
        "status": status,
        "library": {
            "files": files,
            "documents": [{"doc_id": d.get("doc_id"), "path": d.get("path"), "title": d.get("title"),
                           "type": d.get("type"), "sha256": d.get("sha256"), "mode": d.get("mode"),
                           "readable": d.get("readable"), "pages": sorted({p.get("page") for p in d.get("paragraphs", []) if p.get("page") is not None})}
                          for d in docs],
            "duplicate_files": lib.get("duplicate_files") or [],
            "version_groups": lib.get("version_groups") or [],
            "duplicate_annotations": lib.get("duplicate_annotations") or [],
            "unresolved_annotations": lib.get("unresolved_annotations") or [],
            "missing_inputs": lib.get("missing_inputs") or [],
        },
        "annotations": annotations,
        "entries": entries,
        "links": links,
        "conflicts": conflicts,
        "duplicates": duplicates,
        "missing": missing,
        "search_index": {"entry_count": index.get("entry_count", 0),
                         "facets": index.get("facets") or {},
                         "postings_count": len(index.get("postings") or {}),
                         "entries": index.get("entries") or []},
        "checks": checks_wrap.get("checks", []),
        "failed_hard": hard,
        "failed_soft": soft,
        "uncertainty": [m for m in missing] + [
            "未联网核验原文/文献元数据；批注类型、颜色与笔记语义由输入/Agent 判断，脚本只核验锚点、逐字引文与结构合法性。"],
        "sources": [{"doc_id": f.get("doc_id"), "path": f.get("path"), "sha256": f.get("sha256"),
                     "size": f.get("size"), "mode": f.get("mode"), "readable": f.get("readable")} for f in files],
        "change_records": [{"action": "normalized_annotations", "target": "annotations.json", "count": len(annotations)},
                           {"action": "built_entries", "target": "entries.json", "count": len(entries)},
                           {"action": "built_search_index", "target": "index.json", "postings": len(index.get("postings") or {})}],
        "result": {
            "files": len(files), "readable_files": sum(1 for f in files if f.get("readable")),
            "annotations": len(annotations), "entries": len(entries), "links": len(links),
            "conflicts": len(conflicts), "duplicates": len(duplicates), "missing": len(missing),
            "annotation_types": {t: sum(1 for a in annotations if a.get("type") == t) for t in C.ANNOTATION_TYPES},
            "files_generated": ["result.json", "knowledge_entries.json", "knowledge_entries.csv",
                                "annotations.csv", "search_index.json", "report.md"],
        },
    }
    for k in (lib.get("output_contract") or {}).keys():
        if k in ("annotations", "entries", "links", "conflicts", "duplicates", "search_index"):
            result[k] = result.get(k) if k in result else result["result"]
        else:
            result.setdefault(k, result["result"])
    for k in (lib.get("output_contract") or {}).keys():
        if k == "annotations":
            result[k] = annotations
        elif k == "entries":
            result[k] = entries
        elif k == "links":
            result[k] = links
        elif k == "conflicts":
            result[k] = conflicts
        elif k == "duplicates":
            result[k] = duplicates
        elif k == "search_index":
            result[k] = result["search_index"]

    os.makedirs(out, exist_ok=True)
    C.write_json(os.path.join(out, "result.json"), result)
    C.write_json(os.path.join(out, "knowledge_entries.json"), {"case_id": result["case_id"], "entries": entries,
                                                               "links": links, "conflicts": conflicts,
                                                               "duplicates": duplicates, "missing": missing})
    C.write_json(os.path.join(out, "search_index.json"), index)
    with open(os.path.join(out, "annotations.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["annotation_id", "doc_id", "doc_path", "page", "locator", "type", "color",
                    "tags", "quote", "note", "anchor_ok", "anchor_reason"])
        for a in annotations:
            w.writerow([a.get("annotation_id"), a.get("doc_id"), a.get("doc_path"), a.get("page"),
                        a.get("locator"), a.get("type"), a.get("color"), "|".join(a.get("tags") or []),
                        a.get("quote"), a.get("note"), a.get("anchor_ok"), a.get("anchor_reason")])
    with open(os.path.join(out, "knowledge_entries.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["entry_id", "title", "entry_status", "topics", "tags", "claim_id", "claim_status",
                    "claim_text", "doc_id", "doc_path", "page", "locator", "quote", "annotation_id", "quote_verified"])
        for e in entries:
            for c in e.get("claims", []):
                for ev in c.get("evidence", []) or [{}]:
                    w.writerow([e.get("entry_id"), e.get("title"), e.get("status"),
                                "|".join(e.get("topics") or []), "|".join(e.get("tags") or []),
                                c.get("claim_id"), c.get("status"), c.get("text"),
                                ev.get("doc_id"), ev.get("doc_path"), ev.get("page"), ev.get("locator"),
                                ev.get("quote"), ev.get("annotation_id"), ev.get("quote_verified")])

    lines = ["# 阅读批注与知识沉淀报告", "",
             f"- case_id：`{result['case_id']}`", f"- status：**{status}**",
             f"- 文件 {len(files)} 个 / 可读 {sum(1 for f in files if f.get('readable'))} 个 / 批注 {len(annotations)} 条 / 知识条目 {len(entries)} 条", "",
             "## 文件清单与版本/重复", ""]
    for f in files:
        lines.append(f"- `{f.get('path')}`（doc_id={f.get('doc_id')}, type={f.get('type')}, "
                     f"sha256={str(f.get('sha256'))[:12]}…, mode={f.get('mode')}, readable={f.get('readable')}）")
    if lib.get("duplicate_files"):
        lines.append(f"- 重复文件组：{json.dumps(lib.get('duplicate_files'), ensure_ascii=False)}")
    if lib.get("version_groups"):
        lines.append(f"- 版本组：{json.dumps(lib.get('version_groups'), ensure_ascii=False)}")
    lines += ["", "## 批注清单（保留类型/颜色/页码/逐字）", ""]
    for a in annotations:
        lines.append(f"- **{a.get('annotation_id')}** [{a.get('type')} / color={a.get('color')} / page={a.get('page')} / {a.get('doc_path')}] "
                     f"「{a.get('quote')}」 note={a.get('note')} tags={a.get('tags')} anchor_ok={a.get('anchor_ok')}")
    lines += ["", "## 知识条目与证据", ""]
    for e in entries:
        lines.append(f"### {e.get('entry_id')} · {e.get('title')} [{e.get('status')}]")
        lines.append(f"- {e.get('summary')}")
        for c in e.get("claims", []):
            lines.append(f"- {c.get('claim_id')} [{c.get('status')}] {c.get('text')}")
            for ev in c.get("evidence", []):
                lines.append(f"  - 证据：{ev.get('doc_path')} p{ev.get('page')}/{ev.get('locator')} "
                             f"「{ev.get('quote')}」 verified={ev.get('quote_verified')}")
    lines += ["", "## 关联、冲突、重复与缺失", ""]
    lines.append(f"- links：{json.dumps(links, ensure_ascii=False)}")
    lines.append(f"- conflicts：{json.dumps(conflicts, ensure_ascii=False)}")
    lines.append(f"- duplicates：{json.dumps(duplicates, ensure_ascii=False)}")
    lines.append(f"- missing：{json.dumps(missing, ensure_ascii=False)}")
    lines += ["", "## 检索入口", "",
              f"- `search_index.json`：{index.get('entry_count', 0)} 条目，"
              f"{len(index.get('postings') or {})} 个 term；支持 `an_search.py --work <work> --query <词> [--tag/--topic]`",
              "", "## 核验检查", ""]
    lines += [f"- `{c['check']}`: {c['status']} ({c['detail']})" for c in result["checks"]]
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print(json.dumps({"status": status, "case_id": result["case_id"],
                      "result": result["result"], "checks_passed": sum(1 for c in result["checks"] if c["status"] == "pass"),
                      "checks_total": len(result["checks"]), "failed_hard": hard, "failed_soft": soft},
                     ensure_ascii=False))
    return 0 if status != "blocked" else 2


if __name__ == "__main__":
    sys.exit(main())
