#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_check.py — independent checks for annotation/knowledge output."""
from __future__ import annotations
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402

REQUIRE_EVIDENCE_QUOTE = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    t0 = C.utc_now()
    work = args.work
    lib = C.read_json(os.path.join(work, "library.json"), {}) or {}
    built = C.read_json(os.path.join(work, "entries.json"), {}) or {}
    index = C.read_json(os.path.join(work, "index.json"), {}) or {}
    docs = lib.get("docs") or []
    anns = lib.get("annotations") or []
    ann_by_id = {a.get("annotation_id"): a for a in anns}
    checks = []

    def add(name, ok, detail="", hard=True):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:360], "hard": hard})

    files = lib.get("files") or []
    bad_files = [f.get("path") for f in files
                 if not isinstance(f.get("size"), int) or "mode" not in f or
                 "readable" not in f or "sha256" not in f or
                 (f.get("readable") and not f.get("sha256")) or
                 (not f.get("readable") and not str(f.get("reason") or "").strip())]
    add("inventory_integrity", bool(files) and not bad_files, "files=%d bad=%s" % (len(files), bad_files[:5]))

    # ---- directory hierarchy + metadata / permission / source coverage ----
    tree = lib.get("directory_tree")
    dirs_flat = lib.get("directories") or []
    all_input = lib.get("all_input_files") or []
    bad_tree = []
    dir_nodes, file_nodes = {}, {}

    def walk_tree(node, parent_path=None):
        if not isinstance(node, dict):
            bad_tree.append("directory_node_not_object")
            return
        if node.get("type") == "directory":
            dp = node.get("path")
            if dp in dir_nodes:
                bad_tree.append("duplicate_directory_node:" + str(dp))
            dir_nodes[dp] = node
            if parent_path is None:
                if node.get("depth") != 0:
                    bad_tree.append("root_depth_not_0")
            else:
                expect_parent = dp.rsplit("/", 1)[0] if "/" in str(dp) else "."
                if expect_parent != parent_path:
                    bad_tree.append("directory_parent_mismatch:" + str(dp))
                if node.get("depth") != (str(dp).count("/") + 1):
                    bad_tree.append("directory_depth_mismatch:" + str(dp))
            for ch in node.get("children") or []:
                walk_tree(ch, dp)
        elif node.get("type") == "file":
            fp = node.get("path")
            if fp in file_nodes:
                bad_tree.append("duplicate_file_node:" + str(fp))
            file_nodes[fp] = node
            expect_parent = str(fp).rsplit("/", 1)[0] if "/" in str(fp) else "."
            if parent_path != expect_parent:
                bad_tree.append("file_parent_mismatch:" + str(fp))
            if node.get("depth") != len(str(fp).split("/")):
                bad_tree.append("file_depth_mismatch:" + str(fp))
        else:
            bad_tree.append("unknown_tree_node_type:" + str(node.get("type")))

    if not isinstance(tree, dict) or not tree.get("children"):
        bad_tree.append("directory_tree_missing")
    else:
        walk_tree(tree)
    if not dir_nodes or "." not in dir_nodes:
        bad_tree.append("root_missing")
    for info in all_input:
        if info.get("path") not in file_nodes:
            bad_tree.append("input_file_not_in_tree:" + str(info.get("path")))
    for f in files:
        node = file_nodes.get(f.get("path"))
        if not node:
            bad_tree.append("inventory_file_not_in_tree:" + str(f.get("path")))
        elif node.get("role") != "material" or not node.get("included_in_inventory"):
            bad_tree.append("material_role_mismatch:" + str(f.get("path")))
    for d in dirs_flat:
        node = dir_nodes.get(d.get("path"))
        if not node:
            bad_tree.append("flat_dir_not_in_tree:" + str(d.get("path")))
        elif node.get("depth") != d.get("depth") or node.get("file_count") != d.get("file_count"):
            bad_tree.append("flat_dir_mismatch:" + str(d.get("path")))
    if dir_nodes.get(".", {}).get("file_count") != len(all_input):
        bad_tree.append("root_file_count_mismatch")
    add("directory_tree_complete", not bad_tree, "dirs=%d files=%d bad=%s" %
        (len(dir_nodes), len(file_nodes), bad_tree[:6]))

    bad_meta = []
    for f in files:
        for k in ("path", "type", "extension", "size", "sha256", "mode", "permission", "source",
                  "metadata", "mtime_utc", "directory", "depth", "readable", "reason"):
            if k not in f:
                bad_meta.append({"path": f.get("path"), "why": "missing_metadata:" + k})
            elif k not in ("reason", "sha256") and f.get(k) is None:
                bad_meta.append({"path": f.get("path"), "why": "missing_metadata:" + k})
        if f.get("readable") and not f.get("sha256"):
            bad_meta.append({"path": f.get("path"), "why": "readable_without_sha256"})
        if not f.get("readable") and not str(f.get("reason") or "").strip():
            bad_meta.append({"path": f.get("path"), "why": "unreadable_without_reason"})
        perm = f.get("permission") if isinstance(f.get("permission"), dict) else {}
        for k in ("mode", "readable", "writable", "is_symlink"):
            if k not in perm:
                bad_meta.append({"path": f.get("path"), "why": "permission_field_missing:" + k})
        if perm.get("mode") not in (None, f.get("mode")):
            bad_meta.append({"path": f.get("path"), "why": "permission_mode_mismatch"})
        src = f.get("source") if isinstance(f.get("source"), dict) else {}
        for k in ("kind", "input_rel", "relative_path"):
            if not str(src.get(k) or "").strip():
                bad_meta.append({"path": f.get("path"), "why": "source_field_missing:" + k})
        meta = f.get("metadata") if isinstance(f.get("metadata"), dict) else {}
        for k in ("extension", "size_bytes", "modified_utc", "permission_mode", "is_symlink"):
            if k not in meta:
                bad_meta.append({"path": f.get("path"), "why": "metadata_field_missing:" + k})
        path_parts = str(f.get("path") or "").split("/")
        expected_parent = "/".join(path_parts[:-1]) if len(path_parts) > 1 else "."
        if f.get("directory") != expected_parent:
            bad_meta.append({"path": f.get("path"), "why": "directory_not_parent"})
    ann_src = lib.get("annotation_source") if isinstance(lib.get("annotation_source"), dict) else {}
    if not ann_src or ann_src.get("format") not in ("json", "markdown_blockquote", "none") or "sha256" not in ann_src:
        bad_meta.append({"annotation_source": "missing_or_invalid"})
    elif ann_src.get("format") == "json" and (not ann_src.get("path") or not ann_src.get("sha256")):
        bad_meta.append({"annotation_source": "json_source_missing_hash_or_path"})
    elif ann_src.get("format") == "markdown_blockquote" and not ann_src.get("doc_hashes") and anns:
        bad_meta.append({"annotation_source": "markdown_source_missing_doc_hashes"})
    for a in anns:
        if not str(a.get("source") or "").strip() or not a.get("source_file"):
            bad_meta.append({"annotation_id": a.get("annotation_id"), "why": "annotation_source_missing"})
    coverage = lib.get("coverage") if isinstance(lib.get("coverage"), dict) else {}
    for k in ("file_count", "readable_files", "file_types", "directories", "version_groups",
              "version_diffs", "permission_recorded", "source_recorded", "metadata_recorded"):
        if k not in coverage:
            bad_meta.append({"coverage": "missing_" + k})
    if coverage and (coverage.get("permission_recorded") != len(files) or
                     coverage.get("source_recorded") != len(files) or
                     coverage.get("metadata_recorded") != len(files)):
        bad_meta.append({"coverage": "recorded_count_mismatch"})
    add("metadata_permission_coverage", bool(files) and not bad_meta, "bad=%s" % (bad_meta[:6],))

    # ---- version groups must carry real version lists and diff summaries ----
    bad_ver = []
    for g in lib.get("version_groups") or []:
        if not isinstance(g, dict) or len(g.get("paths") or []) < 2:
            bad_ver.append({"group": (g or {}).get("version_stem"), "why": "group_not_multi_version"})
            continue
        versions = g.get("versions") or []
        diffs = g.get("diffs") or []
        if len(versions) != len(g.get("paths") or []) or not diffs:
            bad_ver.append({"group": g.get("version_stem"), "why": "versions_or_diffs_missing"})
            continue
        by_path = {v.get("path"): v for v in versions if isinstance(v, dict)}
        for p in g.get("paths") or []:
            if p not in by_path or not by_path[p].get("sha256"):
                bad_ver.append({"group": g.get("version_stem"), "path": p, "why": "version_metadata_missing"})
        for d in diffs:
            if not isinstance(d, dict) or not d.get("from") or not d.get("to"):
                bad_ver.append({"group": g.get("version_stem"), "why": "diff_endpoint_missing"})
                continue
            if d.get("from") not in by_path or d.get("to") not in by_path:
                bad_ver.append({"group": g.get("version_stem"), "why": "diff_endpoint_not_in_versions"})
            for k in ("same_sha256", "relationship", "lines_added", "lines_removed",
                      "chars_delta", "diff_preview"):
                if k not in d:
                    bad_ver.append({"group": g.get("version_stem"), "why": "diff_field_missing:" + k})
            a, b = by_path.get(d.get("from"), {}), by_path.get(d.get("to"), {})
            same = a.get("sha256") == b.get("sha256")
            if bool(d.get("same_sha256")) != same:
                bad_ver.append({"group": g.get("version_stem"), "why": "same_sha256_mismatch"})
            if same and (d.get("relationship") != "identical_copy" or d.get("lines_added") or d.get("lines_removed")):
                bad_ver.append({"group": g.get("version_stem"), "why": "identical_diff_invalid"})
            if not same and d.get("relationship") != "content_changed":
                bad_ver.append({"group": g.get("version_stem"), "why": "content_change_relationship_wrong"})
    add("version_diffs_recorded", not bad_ver, "version_groups=%d bad=%s" %
        (len(lib.get("version_groups") or []), bad_ver[:6]))

    # ---- operation log vs actual artifacts + replay manifest ----
    op_log = C.read_json(os.path.join(work, "operation_log.json"), None)
    bad_log = []
    if not isinstance(op_log, dict):
        bad_log.append("operation_log_missing")
        op_log = {}
    stages = [s for s in (op_log.get("stages") or []) if isinstance(s, dict)]
    stages_by = {s.get("stage"): s for s in stages}
    for stg in ("extract", "structure"):
        s = stages_by.get(stg)
        if not s:
            bad_log.append("stage_missing:" + stg)
            continue
        for k in ("script", "script_sha256", "started_at", "finished_at", "status", "counts"):
            if k not in s:
                bad_log.append("stage_field_missing:%s:%s" % (stg, k))
        if s.get("status") != "done":
            bad_log.append("stage_not_done:" + stg)
        arts = s.get("artifacts") if isinstance(s.get("artifacts"), dict) else {}
        if not arts:
            bad_log.append("stage_artifacts_missing:" + stg)
        for name, h in arts.items():
            p = os.path.join(work, name)
            if not os.path.isfile(p) or C.sha256_file(p) != h:
                bad_log.append("artifact_hash_mismatch:%s:%s" % (stg, name))
    replay = op_log.get("replay") if isinstance(op_log.get("replay"), dict) else {}
    if not isinstance(replay.get("commands"), list) or len(replay.get("commands") or []) < 4:
        bad_log.append("replay_commands_missing")
    if not replay.get("verify_command"):
        bad_log.append("replay_verify_command_missing")
    inp = replay.get("input_hashes") if isinstance(replay.get("input_hashes"), list) else []
    lib_inputs = [{"path": i.get("path"), "sha256": i.get("sha256"), "size": i.get("size")}
                  for i in all_input]
    if inp != lib_inputs:
        bad_log.append("replay_input_hashes_mismatch")
    sh = replay.get("script_hashes") if isinstance(replay.get("script_hashes"), dict) else {}
    for name in ("an_prep.py", "an_build.py", "an_check.py", "an_assemble.py", "an_replay.py"):
        if name not in sh:
            bad_log.append("script_hash_missing:" + name)
    det = replay.get("deterministic_outputs") if isinstance(replay.get("deterministic_outputs"), list) else []
    for name in ("result.json", "knowledge_entries.json", "knowledge_entries.csv",
                 "annotations.csv", "search_index.json", "library_manifest.json", "report.md"):
        if name not in det:
            bad_log.append("deterministic_output_missing:" + name)
    add("operation_log_recorded", not bad_log, "stages=%s bad=%s" %
        ([s.get("stage") for s in stages], bad_log[:6]))

    readable = [d for d in docs if d.get("readable") and d.get("paragraphs")]
    add("library_has_docs", bool(readable), "readable_docs=%d docs=%d" % (len(readable), len(docs)))

    bad_type = []
    source_anns = C.read_json(os.path.join(work, "annotations_source.json"), None)
    if not isinstance(source_anns, list):
        bad_type.append({"why": "annotations_source_missing"})
        source_anns = []
    source_by = {a.get("annotation_id"): a for a in source_anns if isinstance(a, dict)}
    for a in anns:
        if str(a.get("type")) not in C.ANNOTATION_TYPES:
            bad_type.append({"id": a.get("annotation_id"), "type": a.get("type")})
        if "color" not in a or not isinstance(a.get("tags"), list):
            bad_type.append({"id": a.get("annotation_id"), "why": "color_or_tags_missing"})
        src = source_by.get(a.get("annotation_id"))
        if not src:
            bad_type.append({"id": a.get("annotation_id"), "why": "source_snapshot_missing"})
        else:
            for field in ("type", "color", "quote"):
                if str(a.get(field)) != str(src.get(field)):
                    bad_type.append({"id": a.get("annotation_id"), "why": field + "_changed_vs_source",
                                     "expected": src.get(field), "actual": a.get(field)})
    add("annotation_types_preserved", bool(anns) and not bad_type,
        "annotations=%d bad=%s" % (len(anns), bad_type[:5]))

    bad_anchor = []
    for a in anns:
        if not a.get("anchor_ok"):
            bad_anchor.append({"id": a.get("annotation_id"), "why": a.get("anchor_reason")})
            continue
        ok, doc, para, why = C.resolve_evidence(docs, {"annotation_id": a.get("annotation_id")}, ann_by_id)
        if not ok:
            bad_anchor.append({"id": a.get("annotation_id"), "why": why})
    if lib.get("unresolved_annotations"):
        bad_anchor += [{"id": u.get("annotation_id"), "why": u.get("reason")} for u in lib.get("unresolved_annotations")]
    add("annotation_anchors_verbatim", not bad_anchor, "bad=%s" % (bad_anchor[:5],))

    entries = built.get("entries") or []
    bad_struct = []
    for e in entries:
        if not e.get("entry_id") or not e.get("title") or not e.get("summary") or not e.get("claims"):
            bad_struct.append(e.get("entry_id") or "?")
    add("entries_structured", bool(entries) and not bad_struct,
        "entries=%d bad=%s" % (len(entries), bad_struct[:5]))

    bad_state = []
    for e in entries:
        if e.get("status") not in C.ENTRY_STATUS:
            bad_state.append({"entry": e.get("entry_id"), "status": e.get("status")})
        for c in e.get("claims", []):
            if c.get("status") not in C.ENTRY_STATUS:
                bad_state.append({"claim": c.get("claim_id"), "status": c.get("status")})
    add("entry_states_valid", not bad_state, "bad=%s" % (bad_state[:5],))

    bad_ev = []
    for e in entries:
        for c in e.get("claims", []):
            evs = c.get("evidence") or []
            if not evs:
                bad_ev.append({"claim": c.get("claim_id"), "why": "evidence_missing"})
                continue
            for ev in evs:
                ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
                if not ok:
                    if not REQUIRE_EVIDENCE_QUOTE and doc is not None and para is not None:
                        continue
                    bad_ev.append({"claim": c.get("claim_id"), "why": why,
                                   "doc_id": ev.get("doc_id"), "locator": ev.get("locator")})
    add("entry_evidence_verbatim", not bad_ev, "bad=%s" % (bad_ev[:5],))

    # links
    entry_ids = {e.get("entry_id") for e in entries}
    bad_link = []
    for l in built.get("links") or []:
        lid = l.get("link_id") or "link"
        if not l.get("from_exists") or not l.get("to_exists"):
            bad_link.append({"id": lid, "why": "entry_not_found"})
        if str(l.get("basis")) not in C.LINK_BASES:
            bad_link.append({"id": lid, "why": "basis_invalid"})
        if not l.get("basis_ok"):
            bad_link.append({"id": lid, "why": "basis_not_supported",
                             "reason": l.get("basis_reason")})
        evs = l.get("evidence") or []
        if not evs:
            bad_link.append({"id": lid, "why": "link_evidence_missing"})
        for ev in evs:
            ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
            if not ok and not (not REQUIRE_EVIDENCE_QUOTE and doc is not None and para is not None):
                bad_link.append({"id": lid, "why": why})
    add("links_explainable", not bad_link, "bad=%s" % (bad_link[:5],))

    # conflicts from built must be structurally valid; preserve explicit ones
    bad_cf = []
    for cf in built.get("conflicts") or []:
        if not cf.get("conflict_id") or not cf.get("statement"):
            bad_cf.append({"id": cf.get("conflict_id"), "why": "statement_missing"})
            continue
        if not cf.get("evidence"):
            bad_cf.append({"id": cf.get("conflict_id"), "why": "evidence_missing"})
        for ev in cf.get("evidence") or []:
            ok, doc, para, why = C.resolve_evidence(docs, ev, ann_by_id)
            if not ok and not (not REQUIRE_EVIDENCE_QUOTE and doc is not None and para is not None):
                bad_cf.append({"id": cf.get("conflict_id"), "why": why})
    add("conflicts_flagged", not bad_cf, "bad=%s" % (bad_cf[:5],))

    # duplicates: every duplicate annotation/file/entry group must be fully covered
    dup = built.get("duplicates") or []
    covered_ann, covered_paths, covered_entries = set(), set(), set()
    for d in dup:
        covered_ann.update(d.get("annotation_ids") or [])
        covered_paths.update(d.get("paths") or [])
        covered_entries.update(d.get("entry_ids") or [])
    bad_dup = []
    for g in lib.get("duplicate_annotations") or []:
        ids = g.get("annotation_ids") or []
        if ids and not set(ids).issubset(covered_ann):
            bad_dup.append({"group": ids, "why": "duplicate_annotations_not_flagged"})
    for g in lib.get("duplicate_files") or []:
        ps = g.get("paths") or []
        if ps and not set(ps).issubset(covered_paths):
            bad_dup.append({"paths": ps, "why": "duplicate_files_not_flagged"})
    entry_groups = []
    for field in ("title", "summary"):
        groups = {}
        for e in entries:
            key = C.norm(e.get(field) or "")
            if key:
                groups.setdefault(key, []).append(e.get("entry_id"))
        for ids in groups.values():
            if len(ids) > 1 and ids not in [g[1] for g in entry_groups]:
                entry_groups.append((field, ids))
    for field, ids in entry_groups:
        if not set(ids).issubset(covered_entries):
            bad_dup.append({"entry_ids": ids, "why": "duplicate_entries_not_flagged:" + field})
    add("duplicates_flagged", not bad_dup, "duplicates=%d bad=%s" % (len(dup), bad_dup[:5]))

    # missing: library missing_inputs + unresolved annotations must be in built.missing
    missing_blob = json.dumps(built.get("missing") or [], ensure_ascii=False)
    bad_missing = []
    for m in lib.get("missing_inputs") or []:
        if str(m.get("path")) not in missing_blob:
            bad_missing.append({"path": m.get("path")})
    for u in lib.get("unresolved_annotations") or []:
        if str(u.get("annotation_id")) not in missing_blob:
            bad_missing.append({"annotation_id": u.get("annotation_id")})
    add("missing_flagged", not bad_missing, "bad=%s" % (bad_missing[:5],))

    idx_entries = {e.get("entry_id") for e in (index.get("entries") or [])}
    add("search_index_present", bool(index.get("postings")) and idx_entries == entry_ids and bool(entry_ids),
        "index_entries=%d entries=%d postings=%d" % (len(idx_entries), len(entry_ids), len(index.get("postings") or {})))

    # ---- closed loop: annotations -> structured notes -> links -> index ----
    bad_loop = []
    claim_total = linked_claims = 0
    for e in entries:
        for c in e.get("claims") or []:
            claim_total += 1
            if any(str(aid) in ann_by_id for aid in (c.get("annotation_ids") or [])):
                linked_claims += 1
    if not anns:
        bad_loop.append("annotations_empty")
    if not entries or claim_total == 0:
        bad_loop.append("entries_or_claims_empty")
    if linked_claims == 0:
        bad_loop.append("no_claim_links_to_extracted_annotation")
    if not isinstance(built.get("links"), list):
        bad_loop.append("links_missing")
    elif len(entries) >= 2 and not built.get("links"):
        bad_loop.append("links_empty_for_multi_entry")
    if not index.get("entry_count") and entries:
        bad_loop.append("index_entry_count_missing")
    if index.get("entry_count") != len(entries) or idx_entries != entry_ids:
        bad_loop.append("index_entries_mismatch")
    if not index.get("postings"):
        bad_loop.append("index_postings_empty")
    ext_stage = stages_by.get("extract") or {}
    str_stage = stages_by.get("structure") or {}
    if (ext_stage.get("counts") or {}).get("annotations") != len(anns):
        bad_loop.append("extract_count_mismatch")
    if (str_stage.get("counts") or {}).get("entries") != len(entries):
        bad_loop.append("structure_entry_count_mismatch")
    if (str_stage.get("counts") or {}).get("links") != len(built.get("links") or []):
        bad_loop.append("structure_link_count_mismatch")
    add("closed_loop_complete", not bad_loop,
        "annotations=%d claims=%d linked_claims=%d entries=%d links=%d index=%d bad=%s" %
        (len(anns), claim_total, linked_claims, len(entries), len(built.get("links") or []),
         len(index.get("postings") or {}), bad_loop[:6]))

    # optional soft: contract declared
    add("contract_declared", isinstance(lib.get("output_contract"), dict),
        "output_contract=%s" % list((lib.get("output_contract") or {}).keys()), hard=False)

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    missing_any = bool(built.get("missing") or lib.get("missing_inputs") or lib.get("unresolved_annotations"))
    status = "blocked" if hard_failed else ("partial" if (soft_failed or missing_any) else "ok")
    C.write_json(os.path.join(work, "checks.json"), {
        "schema": C.VERSION, "checks": checks, "hard_failed": hard_failed,
        "soft_failed": soft_failed, "status": status,
    })
    C.append_stage(work, {
        "stage": "check", "label": "独立核验（锚点/证据/关联/覆盖/闭环/操作记录）",
        "script": "an_check.py", "script_sha256": C.sha256_file(__file__),
        "started_at": t0, "finished_at": C.utc_now(),
        "status": "blocked" if hard_failed else "done", "artifact_dir": "work",
        "counts": {"checks_total": len(checks),
                   "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
                   "hard_failed": len(hard_failed), "soft_failed": len(soft_failed)},
        "artifacts": C.file_hashes(work, ["checks.json"]),
        "skipped": [], "failures": [{"kind": "hard_check", "check": x} for x in hard_failed],
        "recoveries": [],
    })
    print(json.dumps({"status": status,
                      "checks_total": len(checks), "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
                      "failed_hard": hard_failed, "failed_soft": soft_failed}, ensure_ascii=False))
    return 1 if hard_failed else 0


if __name__ == "__main__":
    sys.exit(main())
