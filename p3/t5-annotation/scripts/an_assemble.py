#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_assemble.py — write annotation/knowledge deliverables + manifest + operation log/replay record."""
from __future__ import annotations
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402

OUTPUT_FILES = ["result.json", "knowledge_entries.json", "knowledge_entries.csv",
                "annotations.csv", "search_index.json", "library_manifest.json", "report.md"]
ALL_OUTPUT_FILES = OUTPUT_FILES + ["operation_log.json"]


def render_tree(node, lines, indent=0):
    if not isinstance(node, dict):
        return
    if node.get("type") == "directory":
        lines.append("  " * indent + "- `%s/` (depth=%s, files=%s)" %
                     (node.get("name"), node.get("depth"), node.get("file_count")))
        for ch in node.get("children") or []:
            render_tree(ch, lines, indent + 1)
    else:
        lines.append("  " * indent + "- `%s` [%s%s, depth=%s]" %
                     (node.get("name"), node.get("role"),
                      ", material" if node.get("included_in_inventory") else "",
                      node.get("depth")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    t0 = C.utc_now()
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
    directories = lib.get("directories") or []
    directory_tree = lib.get("directory_tree") or {}
    all_input_files = lib.get("all_input_files") or []
    skipped_files = lib.get("skipped_files") or []
    version_groups = lib.get("version_groups") or []
    annotation_source = lib.get("annotation_source") or {}

    claim_total = sum(len(e.get("claims") or []) for e in entries)
    linked_claims = 0
    for e in entries:
        for c in e.get("claims") or []:
            if c.get("annotation_ids"):
                linked_claims += 1
    ann_by_id = {a.get("annotation_id") for a in annotations}

    # ---- closed loop: extract -> structure -> link -> index ----
    step_status = "blocked" if status == "blocked" else "done"
    closed_loop = [
        {"step": "annotation_extraction", "label": "批注抽取", "artifact": "annotations.json",
         "status": step_status if annotations else "blocked", "count": len(annotations),
         "anchor_ok": sum(1 for a in annotations if a.get("anchor_ok")),
         "unresolved": len(lib.get("unresolved_annotations") or [])},
        {"step": "note_structuring", "label": "笔记结构化", "artifact": "entries.json",
         "status": step_status if entries else "blocked", "count": len(entries),
         "claims": claim_total, "linked_claims": linked_claims},
        {"step": "knowledge_linking", "label": "知识关联", "artifact": "entries.json#links",
         "status": step_status, "count": len(links),
         "basis_ok": sum(1 for l in links if l.get("basis_ok"))},
        {"step": "indexing", "label": "检索入库", "artifact": "index.json",
         "status": step_status if (index.get("entries") or []) else "blocked",
         "count": len(index.get("entries") or []),
         "postings": len(index.get("postings") or {})},
    ]

    # ---- skipped / failures / conflicts / recoveries ----
    failures = []
    for m in lib.get("missing_inputs") or []:
        failures.append({"kind": "file", "stage": "extract", "path": m.get("path"),
                         "doc_id": m.get("doc_id"), "reason": m.get("reason")})
    for u in lib.get("unresolved_annotations") or []:
        failures.append({"kind": "annotation", "stage": "extract",
                         "annotation_id": u.get("annotation_id"), "reason": u.get("reason")})
    for e in built.get("build_errors") or []:
        failures.append({"kind": "build_error", "stage": "structure",
                         "claim_id": e.get("claim_id"), "annotation_id": e.get("annotation_id"),
                         "reason": e.get("why")})
    for c in checks_wrap.get("checks") or []:
        if c.get("status") != "pass":
            failures.append({"kind": "check_failure", "stage": "check",
                             "check": c.get("check"), "hard": bool(c.get("hard")),
                             "detail": c.get("detail")})
    conflicts_log = [{"conflict_id": c.get("conflict_id"), "statement": c.get("statement"),
                      "entry_ids": c.get("entry_ids") or [],
                      "resolution": c.get("resolution") or "",
                      "evidence_count": len(c.get("evidence") or [])}
                     for c in conflicts]

    op_work = C.read_json(os.path.join(work, "operation_log.json"), {}) or {}
    prep_stage = next((s for s in op_work.get("stages") or [] if s.get("stage") == "extract"), {})
    build_stage = next((s for s in op_work.get("stages") or [] if s.get("stage") == "structure"), {})
    recoveries = []
    seen_rec = set()
    for src_recs in (prep_stage.get("recoveries") or [], build_stage.get("recoveries") or []):
        for r in src_recs:
            if isinstance(r, dict) and r.get("recovery_id") not in seen_rec:
                seen_rec.add(r.get("recovery_id"))
                recoveries.append(r)
    for d in duplicates:
        rid = "RC_DUP_%s" % (d.get("duplicate_id") or len(recoveries) + 1)
        if rid not in seen_rec:
            seen_rec.add(rid)
            recoveries.append({"recovery_id": rid, "trigger": d.get("kind") or "duplicate",
                               "target": d.get("duplicate_id") or d.get("paths") or d.get("annotation_ids"),
                               "action": d.get("action") or "保留主项并显式标重复，不静默合并",
                               "status": "flagged_duplicate"})
    for g in version_groups:
        rid = "RC_VERSION_%s" % g.get("version_stem")
        if rid not in seen_rec:
            seen_rec.add(rid)
            recoveries.append({"recovery_id": rid, "trigger": "version_group",
                               "target": g.get("paths"), "action": "计算版本哈希与文本 diff，输出版本差异，不跨版本静默合并批注",
                               "status": "recorded_diff",
                               "diffs": len(g.get("diffs") or [])})
    for cf in conflicts:
        rid = "RC_CONFLICT_%s" % (cf.get("conflict_id") or len(recoveries) + 1)
        if rid not in seen_rec:
            seen_rec.add(rid)
            recoveries.append({"recovery_id": rid, "trigger": "conflict",
                               "target": cf.get("conflict_id"),
                               "action": "保留冲突双方证据与条目引用，显式标冲突，不静默消解",
                               "status": "flagged_conflict"})

    # ---- library manifest ----
    manifest = {
        "schema": C.VERSION,
        "case_id": lib.get("case_id", ""),
        "summary": {
            "files": len(files), "readable_files": sum(1 for f in files if f.get("readable")),
            "directories": len(directories), "all_input_files": len(all_input_files),
            "skipped_files": len(skipped_files),
            "file_types": (lib.get("coverage") or {}).get("file_types") or {},
            "duplicate_file_groups": len(lib.get("duplicate_files") or []),
            "duplicate_annotation_groups": len(lib.get("duplicate_annotations") or []),
            "version_groups": len(version_groups),
            "version_diffs": sum(len(g.get("diffs") or []) for g in version_groups),
            "annotations": len(annotations),
            "annotation_source": annotation_source,
        },
        "directories": directories,
        "directory_tree": directory_tree,
        "files": files,
        "documents": [{"doc_id": d.get("doc_id"), "path": d.get("path"), "title": d.get("title"),
                       "type": d.get("type"), "sha256": d.get("sha256"), "mode": d.get("mode"),
                       "directory": d.get("directory"), "depth": d.get("depth"),
                       "permission": d.get("permission"), "source": d.get("source"),
                       "metadata": d.get("metadata"), "mtime_utc": d.get("mtime_utc"),
                       "readable": d.get("readable"), "reason": d.get("reason"),
                       "pages": sorted({p.get("page") for p in (d.get("paragraphs") or [])
                                        if p.get("page") is not None}),
                       "paragraphs": len(d.get("paragraphs") or [])} for d in docs],
        "all_input_files": all_input_files,
        "skipped_files": skipped_files,
        "annotation_source": annotation_source,
        "duplicate_files": lib.get("duplicate_files") or [],
        "duplicate_annotations": lib.get("duplicate_annotations") or [],
        "version_groups": version_groups,
        "unresolved_annotations": lib.get("unresolved_annotations") or [],
        "missing_inputs": lib.get("missing_inputs") or [],
        "coverage": lib.get("coverage") or {},
    }

    result = {
        "schema": C.VERSION,
        "case_id": lib.get("case_id", ""),
        "status": status,
        "library": {
            "files": files,
            "documents": manifest["documents"],
            "directories": directories,
            "directory_tree": directory_tree,
            "all_input_files": all_input_files,
            "skipped_files": skipped_files,
            "annotation_source": annotation_source,
            "duplicate_files": lib.get("duplicate_files") or [],
            "version_groups": version_groups,
            "duplicate_annotations": lib.get("duplicate_annotations") or [],
            "unresolved_annotations": lib.get("unresolved_annotations") or [],
            "missing_inputs": lib.get("missing_inputs") or [],
            "coverage": lib.get("coverage") or {},
        },
        "annotations": annotations,
        "entries": entries,
        "links": links,
        "conflicts": conflicts,
        "duplicates": duplicates,
        "missing": missing,
        "closed_loop": closed_loop,
        "search_index": {"entry_count": index.get("entry_count", 0),
                         "facets": index.get("facets") or {},
                         "postings_count": len(index.get("postings") or {}),
                         "entries": index.get("entries") or []},
        "operation_log": {
            "record": "operation_log.json",
            "stage_order": ["extract", "structure", "check", "assemble"],
            "closed_loop_steps": [c.get("step") for c in closed_loop],
            "replay_command": (op_work.get("replay") or {}).get("verify_command") or "",
        },
        "checks": checks_wrap.get("checks", []),
        "failed_hard": hard,
        "failed_soft": soft,
        "uncertainty": [m for m in missing] + [
            "未联网核验原文/文献元数据；批注类型、颜色与笔记语义由输入/Agent 判断，脚本只核验锚点、逐字引文与结构合法性。"],
        "sources": [{"doc_id": f.get("doc_id"), "path": f.get("path"), "type": f.get("type"),
                     "sha256": f.get("sha256"), "size": f.get("size"), "mode": f.get("mode"),
                     "permission": f.get("permission"), "source": f.get("source"),
                     "metadata": f.get("metadata"), "mtime_utc": f.get("mtime_utc"),
                     "directory": f.get("directory"), "depth": f.get("depth"),
                     "readable": f.get("readable")} for f in files],
        "change_records": [
            {"action": "normalized_annotations", "target": "annotations.json", "count": len(annotations),
             "source": annotation_source},
            {"action": "structured_notes", "target": "entries.json", "count": len(entries),
             "claims": claim_total},
            {"action": "linked_entries", "target": "entries.json#links", "count": len(links)},
            {"action": "built_search_index", "target": "index.json",
             "postings": len(index.get("postings") or {})},
            {"action": "computed_version_diffs", "target": "library_manifest.json",
             "count": sum(len(g.get("diffs") or []) for g in version_groups)},
        ],
        "result": {
            "files": len(files), "readable_files": sum(1 for f in files if f.get("readable")),
            "directories": len(directories), "all_input_files": len(all_input_files),
            "skipped_files": len(skipped_files),
            "duplicate_file_groups": len(lib.get("duplicate_files") or []),
            "version_groups": len(version_groups),
            "version_diffs": sum(len(g.get("diffs") or []) for g in version_groups),
            "annotations": len(annotations), "entries": len(entries), "claims": claim_total,
            "links": len(links), "links_basis_ok": sum(1 for l in links if l.get("basis_ok")),
            "conflicts": len(conflicts), "duplicates": len(duplicates), "missing": len(missing),
            "closed_loop_steps": len(closed_loop),
            "annotation_types": {t: sum(1 for a in annotations if a.get("type") == t)
                                 for t in C.ANNOTATION_TYPES},
            "files_generated": list(ALL_OUTPUT_FILES),
        },
    }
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
        else:
            result.setdefault(k, result["result"])

    os.makedirs(out, exist_ok=True)
    C.write_json(os.path.join(out, "result.json"), result)
    C.write_json(os.path.join(out, "knowledge_entries.json"), {
        "case_id": result["case_id"], "entries": entries, "links": links, "conflicts": conflicts,
        "duplicates": duplicates, "missing": missing})
    C.write_json(os.path.join(out, "search_index.json"), index)
    C.write_json(os.path.join(out, "library_manifest.json"), manifest)
    with open(os.path.join(out, "annotations.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["annotation_id", "doc_id", "doc_path", "page", "locator", "type", "color",
                    "tags", "quote", "note", "anchor_ok", "anchor_reason", "source", "source_file"])
        for a in annotations:
            w.writerow([a.get("annotation_id"), a.get("doc_id"), a.get("doc_path"), a.get("page"),
                        a.get("locator"), a.get("type"), a.get("color"), "|".join(a.get("tags") or []),
                        a.get("quote"), a.get("note"), a.get("anchor_ok"), a.get("anchor_reason"),
                        a.get("source"), a.get("source_file")])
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
             f"- 文件 {len(files)} 个 / 可读 {sum(1 for f in files if f.get('readable'))} 个 / 批注 {len(annotations)} 条 / 知识条目 {len(entries)} 条", ""]
    lines += ["## 目录层级与文件清单（含权限/来源元数据）", ""]
    if directory_tree:
        render_tree(directory_tree, lines)
    for f in files:
        perm = f.get("permission") or {}
        src = f.get("source") or {}
        lines.append(f"- `{f.get('path')}`（doc_id={f.get('doc_id')}, type={f.get('type')}, "
                     f"depth={f.get('depth')}, size={f.get('size')}, sha256={str(f.get('sha256'))[:12]}…, "
                     f"mode={f.get('mode')}, permission={perm}, source={src}, mtime={f.get('mtime_utc')}, "
                     f"readable={f.get('readable')}）")
    if skipped_files:
        lines.append(f"- 跳过（控制/示例/隐藏，不进入文档库）：{json.dumps(skipped_files, ensure_ascii=False)}")
    if lib.get("duplicate_files"):
        lines.append(f"- 重复文件组：{json.dumps(lib.get('duplicate_files'), ensure_ascii=False)}")
    if version_groups:
        lines.append("- 版本组与差异：")
        for g in version_groups:
            lines.append(f"  - `{g.get('version_stem')}` base={g.get('base_path')} paths={g.get('paths')}")
            for d in g.get("diffs") or []:
                lines.append(f"    - {d.get('from')} -> {d.get('to')}: {d.get('relationship')}, "
                             f"+{d.get('lines_added')}/-{d.get('lines_removed')} lines, "
                             f"chars_delta={d.get('chars_delta')}, diff={d.get('diff_preview')[:4]}")
    if annotation_source:
        lines.append(f"- 批注来源：{json.dumps(annotation_source, ensure_ascii=False)}")
    lines += ["", "## 批注清单（保留类型/颜色/页码/逐字）", ""]
    for a in annotations:
        lines.append(f"- **{a.get('annotation_id')}** [{a.get('type')} / color={a.get('color')} / page={a.get('page')} / {a.get('doc_path')}] "
                     f"「{a.get('quote')}」 note={a.get('note')} tags={a.get('tags')} anchor_ok={a.get('anchor_ok')} source={a.get('source')}")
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
    lines += ["", "## 闭环四步与操作记录", ""]
    for c in closed_loop:
        lines.append(f"- `{c.get('step')}` ({c.get('label')}): status={c.get('status')}, count={c.get('count')}"
                     + (f", claims={c.get('claims')}, linked_claims={c.get('linked_claims')}" if "claims" in c else "")
                     + (f", basis_ok={c.get('basis_ok')}" if "basis_ok" in c else "")
                     + (f", postings={c.get('postings')}" if "postings" in c else ""))
    lines.append(f"- 操作记录：`operation_log.json`，阶段顺序 `extract -> structure -> check -> assemble`；"
                 f"跳过 {len(skipped_files)} 项，失败 {len(failures)} 项，冲突 {len(conflicts_log)} 项，恢复/标注 {len(recoveries)} 项")
    lines.append(f"- 跳过清单：{json.dumps(skipped_files, ensure_ascii=False)}")
    lines.append(f"- 失败清单：{json.dumps(failures, ensure_ascii=False)}")
    lines.append(f"- 冲突清单：{json.dumps(conflicts_log, ensure_ascii=False)}")
    lines.append(f"- 恢复记录：{json.dumps(recoveries, ensure_ascii=False)}")
    lines.append(f"- 复跑校验：`{(op_work.get('replay') or {}).get('verify_command') or ''}`")
    lines += ["", "## 检索入口", "",
              f"- `search_index.json`：{index.get('entry_count', 0)} 条目，"
              f"{len(index.get('postings') or {})} 个 term；支持 `an_search.py --work <work> --query <词> [--tag/--topic]`",
              "", "## 核验检查", ""]
    lines += [f"- `{c['check']}`: {c['status']} ({c['detail']})" for c in result["checks"]]
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    # ---- finalize operation log: output hashes + replay record + assemble stage ----
    output_hashes = C.file_hashes(out, OUTPUT_FILES)
    replay = dict(op_work.get("replay") or {})
    replay.update({"outputs": output_hashes, "output_order": list(OUTPUT_FILES),
                   "record_self": "operation_log.json",
                   "note": "operation_log.json itself is excluded from outputs hashes; an_replay.py verifies the 7 deterministic outputs and reruns the four scripts"})
    C.append_stage(work, {
        "stage": "assemble", "label": "组装交付、写入清单与操作记录",
        "script": "an_assemble.py", "script_sha256": C.sha256_file(__file__),
        "started_at": t0, "finished_at": C.utc_now(),
        "status": "blocked" if status == "blocked" else "done",
        "artifact_dir": "out",
        "counts": {"outputs": len(ALL_OUTPUT_FILES), "outputs_hashed": len(output_hashes),
                   "closed_loop_steps": len(closed_loop),
                   "skipped": len(skipped_files), "failures": len(failures),
                   "conflicts": len(conflicts_log), "recoveries": len(recoveries)},
        "artifacts": output_hashes,
        "skipped": skipped_files, "failures": failures,
        "conflicts": conflicts_log, "recoveries": recoveries,
    })
    C.update_operation_log(work, case_id=result["case_id"],
                           closed_loop=closed_loop, skipped=skipped_files,
                           failures=failures, conflicts=conflicts_log,
                           recoveries=recoveries, replay=replay)
    final_log = C.read_json(os.path.join(work, "operation_log.json"), {}) or {}
    C.write_json(os.path.join(out, "operation_log.json"), final_log)

    print(json.dumps({"status": status, "case_id": result["case_id"],
                      "result": result["result"],
                      "checks_passed": sum(1 for c in result["checks"] if c["status"] == "pass"),
                      "checks_total": len(result["checks"]), "failed_hard": hard,
                      "failed_soft": soft}, ensure_ascii=False))
    return 0 if status != "blocked" else 2


if __name__ == "__main__":
    sys.exit(main())
