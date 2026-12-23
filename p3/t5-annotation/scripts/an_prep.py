#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_prep.py — inventory files/tree/metadata/permissions, parse pages, versions, annotations."""
from __future__ import annotations
import argparse
import difflib
import html
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an_common as C  # noqa: E402

SKIP = {"case.json", "task.md", "annotations.json", "notes.json"}
ROOT_EXAMPLE_DOCS = {"README.md", "sample_output.md"}


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        if data and data.strip():
            self.parts.append(data.strip())


def read_doc(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        try:
            import fitz  # type: ignore
            doc = fitz.open(path)
            return "\n\n".join(page.get_text("text") for page in doc), True, ""
        except Exception as e:
            return "", False, "pdf_parser_unavailable_or_unreadable:" + type(e).__name__
    if ext == ".docx":
        try:
            with zipfile.ZipFile(path) as z:
                data = z.read("word/document.xml")
            root = ET.fromstring(data)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras = []
            for p in root.findall(".//w:p", ns):
                texts = [t.text or "" for t in p.findall(".//w:t", ns)]
                if texts:
                    paras.append("".join(texts))
            txt = "\n\n".join(paras)
            return (txt, True, "") if txt.strip() else ("", False, "empty_or_unreadable")
        except Exception as e:
            return "", False, "docx_unreadable:" + type(e).__name__
    if ext in (".html", ".htm"):
        try:
            raw = C.read_text(path)
            if not raw.strip():
                return "", False, "empty_or_unreadable"
            p = _HTMLText()
            p.feed(raw)
            txt = html.unescape("\n".join(p.parts)) if p.parts else raw
            return (txt, True, "") if txt.strip() else ("", False, "empty_or_unreadable")
        except Exception as e:
            return "", False, "html_unreadable:" + type(e).__name__
    if ext not in (".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".log"):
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


def mtime_utc(st):
    try:
        return datetime.fromtimestamp(st.st_mtime, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except Exception:
        return ""


def fallback_markdown_annotations(doc, text):
    """Optional fallback: blockquote lines in a markdown/txt doc become highlight annotations."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*>\s?(.+?)\s*$", line)
        if m and len(m.group(1).strip()) >= 6:
            q = m.group(1).strip()
            para, _ = C.find_para_by_quote(doc, q)
            if para:
                out.append({"annotation_id": "auto_%s_%d" % (doc["doc_id"], len(out) + 1),
                            "doc_ref": doc["path"], "doc_id": doc["doc_id"], "page": para.get("page"),
                            "locator": para.get("para_id"), "quote": q, "type": "highlight",
                            "color": "unknown", "note": "", "tags": [], "source": "markdown_blockquote",
                            "source_file": doc["path"], "source_sha256": doc.get("sha256")})
    return out


def build_directory_tree(input_dir, all_infos, extra_dirs=None):
    root_name = os.path.basename(os.path.normpath(input_dir)) or "input"
    root = {"path": ".", "name": root_name, "type": "directory", "depth": 0, "children": [],
            "direct_file_count": 0, "file_count": 0, "subdir_count": 0}
    dirs = {".": root}
    dir_paths = {"."}
    for rel in (extra_dirs or []):
        parts = str(rel).strip("/").split("/")
        if not parts or not parts[0] or parts[0] == ".":
            continue
        for i in range(1, len(parts) + 1):
            dir_paths.add("/".join(parts[:i]))
    for info in all_infos:
        parts = info["path"].split("/")
        for i in range(1, len(parts)):
            dir_paths.add("/".join(parts[:i]))
    for dp in sorted((d for d in dir_paths if d != "."), key=lambda x: (x.count("/"), x)):
        node = {"path": dp, "name": dp.split("/")[-1], "type": "directory",
                "depth": dp.count("/") + 1, "children": [],
                "direct_file_count": 0, "file_count": 0, "subdir_count": 0}
        dirs[dp] = node
    for dp in sorted((d for d in dirs if d != "."), key=lambda x: -x.count("/")):
        parent = dp.rsplit("/", 1)[0] if "/" in dp else "."
        dirs[parent]["children"].append(dirs[dp])
        dirs[parent]["subdir_count"] += 1
    for info in sorted(all_infos, key=lambda x: x["path"]):
        rel = info["path"]
        parts = rel.split("/")
        parent = "/".join(parts[:-1]) if len(parts) > 1 else "."
        node = {"path": rel, "name": parts[-1], "type": "file", "depth": len(parts),
                "role": info.get("role"), "included_in_inventory": bool(info.get("included_in_inventory")),
                "size": info.get("size"), "file_type": info.get("type"), "sha256": info.get("sha256")}
        dirs[parent]["children"].append(node)
        dirs[parent]["direct_file_count"] += 1

    def sort_fill(node):
        node["children"].sort(key=lambda c: (0 if c.get("type") == "directory" else 1, c.get("name", "")))
        total = node.get("direct_file_count", 0)
        for c in node["children"]:
            if c.get("type") == "directory":
                sort_fill(c)
                total += c.get("file_count", 0)
        node["file_count"] = total

    sort_fill(root)
    flat = []
    for dp in sorted(dirs, key=lambda x: (0 if x == "." else 1, x.count("/") if x != "." else 0, x)):
        n = dirs[dp]
        flat.append({"path": n["path"], "name": n["name"], "depth": n["depth"],
                     "direct_file_count": n["direct_file_count"], "file_count": n["file_count"],
                     "subdir_count": n["subdir_count"],
                     "subdirs": [c["path"] for c in n["children"] if c.get("type") == "directory"],
                     "files": [c["path"] for c in n["children"] if c.get("type") == "file"]})
    return root, flat


def build_version_groups(files, docs):
    by_stem, docs_by_path = {}, {}
    for d in docs:
        docs_by_path[d["path"]] = d
    for f in files:
        by_stem.setdefault(f["version_stem"], []).append(f)
    groups = []
    for stem in sorted(by_stem):
        fs = sorted(by_stem[stem], key=lambda x: (x.get("mtime_utc") or "", x["path"]))
        if len(fs) < 2:
            continue
        versions = []
        for f in fs:
            d = docs_by_path.get(f["path"], {})
            txt = d.get("text") or ""
            versions.append({"path": f["path"], "doc_id": f.get("doc_id"), "type": f.get("type"),
                             "size": f.get("size"), "sha256": f.get("sha256"),
                             "mtime_utc": f.get("mtime_utc"), "mode": f.get("mode"),
                             "readable": f.get("readable"),
                             "paragraph_count": len(d.get("paragraphs") or []),
                             "line_count": len(txt.splitlines()), "char_count": len(txt)})
        diffs = []
        base = versions[0]
        for other in versions[1:]:
            same = base["sha256"] == other["sha256"]
            if same:
                added = removed = 0
                chars_delta = line_delta = para_delta = 0
                preview = []
                diff = []
                relationship = "identical_copy"
            else:
                a = (docs_by_path.get(base["path"], {}) or {}).get("text") or ""
                b = (docs_by_path.get(other["path"], {}) or {}).get("text") or ""
                diff = list(difflib.unified_diff(a.splitlines(), b.splitlines(),
                                                 fromfile=base["path"], tofile=other["path"], lineterm=""))
                added = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
                removed = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
                body = [x for x in diff if not x.startswith(("+++", "---", "@@"))]
                preview = [x[:240] for x in body[:20]]
                chars_delta = len(b) - len(a)
                line_delta = other["line_count"] - base["line_count"]
                para_delta = other["paragraph_count"] - base["paragraph_count"]
                relationship = "content_changed"
            diffs.append({"from": base["path"], "to": other["path"], "same_sha256": same,
                          "relationship": relationship, "lines_added": added, "lines_removed": removed,
                          "chars_delta": chars_delta, "line_count_delta": line_delta,
                          "paragraph_count_delta": para_delta, "diff_preview": preview,
                          "diff_truncated": (len(body) > len(preview)) if not same else False})
        groups.append({"version_stem": stem, "paths": [v["path"] for v in versions],
                       "base_path": base["path"], "versions": versions, "diffs": diffs})
    return groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    t0 = C.utc_now()
    os.makedirs(args.work, exist_ok=True)
    input_dir = os.path.abspath(args.input)
    case = C.read_json(os.path.join(input_dir, "case.json"), {}) or {}
    if not isinstance(case, dict):
        case = {}
    case_id = case.get("case_id") or case.get("id") or os.path.basename(input_dir)
    contract = case.get("output_contract") or {}
    task = C.read_text(os.path.join(input_dir, "task.md"))

    raw_paths, raw_dirs = [], []
    for dp, dn, fn in os.walk(input_dir):
        dn[:] = sorted(d for d in dn if d not in ("__pycache__", ".git"))
        rel_dp = os.path.relpath(dp, input_dir).replace("\\", "/")
        if rel_dp not in (".", ""):
            raw_dirs.append(rel_dp)
        for f in sorted(fn):
            raw_paths.append(os.path.join(dp, f))

    all_infos, material_infos, skipped_files = [], [], []
    for path in sorted(raw_paths):
        rel = os.path.relpath(path, input_dir).replace("\\", "/")
        base = os.path.basename(path)
        if base in SKIP:
            role, reason = "control", "control_file"
        elif rel in ROOT_EXAMPLE_DOCS:
            role, reason = "example", "root_example_doc"
        elif base.startswith("."):
            role, reason = "skipped", "hidden_file"
        else:
            role, reason = "material", ""
        ext = os.path.splitext(path)[1].lower().lstrip(".") or "text"
        st = None
        try:
            st = os.stat(path)
        except Exception:
            st = None
        size = int(getattr(st, "st_size", 0) or 0) if st else 0
        mode = oct(st.st_mode & 0o777) if st else "unknown"
        mtime = mtime_utc(st) if st else ""
        symlink = os.path.islink(path)
        symlink_target = None
        if symlink:
            try:
                symlink_target = os.readlink(path)
            except Exception:
                symlink_target = None
        perm_readable = bool(os.access(path, os.R_OK))
        perm_writable = bool(os.access(path, os.W_OK))
        sha = C.sha256_file(path) if perm_readable else None
        if perm_readable and sha is None:
            # os.access can return True on Windows while the open still fails; record actual readability.
            perm_readable = False
        parent = rel.rsplit("/", 1)[0] if "/" in rel else "."
        permission = {"mode": mode, "readable": perm_readable, "writable": perm_writable,
                      "is_symlink": symlink}
        source = {"kind": "filesystem", "input_rel": rel, "relative_path": rel,
                  "symlink": symlink, "symlink_target": symlink_target}
        metadata = {"extension": ext, "size_bytes": size, "modified_utc": mtime,
                    "permission_mode": mode, "is_symlink": symlink,
                    "readable": perm_readable, "sha256": sha}
        info = {"path": rel, "name": base, "type": ext, "extension": ext,
                "size": size, "sha256": sha, "mode": mode, "permission": permission,
                "source": source, "metadata": metadata, "mtime_utc": mtime,
                "directory": parent, "depth": len(rel.split("/")),
                "role": role, "skip_reason": reason, "included_in_inventory": role == "material"}
        all_infos.append(info)
        if role != "material":
            skipped_files.append({"path": rel, "role": role, "reason": reason})
        else:
            material_infos.append(info)

    docs, files, missing = [], [], []
    for info in material_infos:
        path = os.path.join(input_dir, info["path"])
        if not info["permission"]["readable"]:
            txt, ok, why = "", False, "permission_denied"
        else:
            txt, ok, why = read_doc(path)
        idx = len(files) + 1
        doc_id = "D%03d" % idx
        paras = C.split_pages_paragraphs(txt) if ok else []
        readable = bool(ok and txt.strip())
        doc = dict(info)
        doc.update({"doc_id": doc_id, "title": os.path.splitext(info["name"])[0],
                    "readable": readable, "reason": why,
                    "paragraphs": paras, "text": txt if ok else ""})
        f = dict(info)
        f.update({"doc_id": doc_id, "readable": readable, "reason": why,
                  "version_stem": version_stem(path)})
        docs.append(doc)
        files.append(f)
        if not readable:
            missing.append({"kind": "file", "path": info["path"], "doc_id": doc_id,
                            "reason": why or "unavailable"})

    directories_tree, directories = build_directory_tree(input_dir, all_infos, raw_dirs)
    by_sha = {}
    for f in files:
        if f["sha256"]:
            by_sha.setdefault(f["sha256"], []).append(f)
    duplicate_files = []
    for h, fs in sorted(by_sha.items()):
        if len(fs) > 1:
            duplicate_files.append({"sha256": h, "paths": [x["path"] for x in fs],
                                    "doc_ids": [x.get("doc_id") for x in fs],
                                    "type": fs[0].get("type"), "size": fs[0].get("size"),
                                    "action": "保留一份主文件，副本标重复与哈希，不静默删除"})
    version_groups = build_version_groups(files, docs)

    ann_src = find_control(input_dir, "annotations.json")
    raw_ann = C.read_json(ann_src, None) if ann_src else None
    if isinstance(raw_ann, dict):
        raw_ann = raw_ann.get("annotations") or []
    annotations = []
    fallback_used = False
    if isinstance(raw_ann, list):
        ann_rel = os.path.relpath(ann_src, input_dir).replace("\\", "/") if ann_src else None
        ann_sha = C.sha256_file(ann_src) if ann_src else None
        for i, a in enumerate(raw_ann):
            if not isinstance(a, dict):
                continue
            ref = a.get("doc_id") or a.get("doc") or a.get("doc_ref") or a.get("document") or a.get("file") or a.get("path") or ""
            doc = C.find_doc(docs, ref)
            annotations.append({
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
                "source_file": ann_rel, "source_sha256": ann_sha,
            })
        annotation_source = {"path": ann_rel, "sha256": ann_sha, "format": "json",
                             "raw_count": len(annotations), "fallback_used": False}
    else:
        if raw_ann is None:
            fallback_used = True
            fallback_paths, fallback_hashes = [], []
            for d in docs:
                if d["type"] in ("md", "txt") and d["readable"]:
                    anns = fallback_markdown_annotations(d, d["text"])
                    if anns:
                        fallback_paths.append(d["path"])
                        fallback_hashes.append({"path": d["path"], "sha256": d.get("sha256")})
                        annotations += anns
            annotation_source = {"path": ";".join(fallback_paths) if fallback_paths else None,
                                 "sha256": None, "format": "markdown_blockquote",
                                 "raw_count": len(annotations), "fallback_used": True,
                                 "doc_paths": fallback_paths, "doc_hashes": fallback_hashes}
        else:
            annotation_source = {"path": None, "sha256": None, "format": "none",
                                 "raw_count": 0, "fallback_used": False}

    annotations_source = [{"annotation_id": a.get("annotation_id"), "doc_ref": a.get("doc_ref"),
                           "quote": a.get("quote"), "type": a.get("type"), "color": a.get("color"),
                           "tags": a.get("tags"), "note": a.get("note"), "page": a.get("page"),
                           "source_file": a.get("source_file")}
                          for a in annotations]
    C.write_json(os.path.join(args.work, "annotations_source.json"), annotations_source)

    unresolved_ann = []
    for a in annotations:
        a["page_reported"] = a.get("page")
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
            # page must match the file's page markers; unmarked text resolves to null, not a guessed input page
            a["page"] = para.get("page")
            a["locator"] = para.get("para_id")

    groups = {}
    for a in annotations:
        if a.get("anchor_ok"):
            groups.setdefault((a.get("doc_id"), C.norm(a.get("quote"))), []).append(a["annotation_id"])
    duplicate_annotations = [{"doc_id": k[0], "quote_norm": k[1], "annotation_ids": v,
                              "action": "保留主批注，重复副本单独标注"}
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
        "links": [{"link_id": "L1", "from": "K1", "to": "K2",
                   "basis": "shared_annotation|shared_document|shared_topic|explicit_note",
                   "evidence": [{"annotation_id": "A1"}]}],
        "conflicts": [{"conflict_id": "CF1", "statement": "...", "entry_ids": ["K1", "K2"], "evidence": []}],
        "duplicates": [{"duplicate_id": "D1", "annotation_ids": ["A1", "A2"], "reason": "..."}],
        "missing": [{"missing_id": "M1", "path": "...", "reason": "..."}],
    })

    by_type = {}
    for f in files:
        by_type[f["type"]] = by_type.get(f["type"], 0) + 1
    version_diff_count = sum(len(g.get("diffs") or []) for g in version_groups)
    coverage = {
        "file_count": len(files), "readable_files": sum(1 for f in files if f.get("readable")),
        "file_types": by_type, "directories": len(directories),
        "max_depth": max([f.get("depth", 0) for f in files] or [0]),
        "duplicate_file_groups": len(duplicate_files),
        "duplicate_annotation_groups": len(duplicate_annotations),
        "version_groups": len(version_groups), "version_diffs": version_diff_count,
        "skipped_files": len(skipped_files),
        "permission_recorded": sum(1 for f in files if isinstance(f.get("permission"), dict)),
        "source_recorded": sum(1 for f in files if isinstance(f.get("source"), dict)),
        "metadata_recorded": sum(1 for f in files if isinstance(f.get("metadata"), dict)),
    }
    lib = {"schema": C.VERSION, "case_id": case_id, "task": task[:4000], "output_contract": contract,
           "files": files, "docs": [{"doc_id": d["doc_id"], "path": d["path"], "title": d["title"],
                                      "type": d["type"], "extension": d["extension"],
                                      "sha256": d["sha256"], "mode": d["mode"],
                                      "permission": d["permission"], "source": d["source"],
                                      "metadata": d["metadata"], "mtime_utc": d["mtime_utc"],
                                      "directory": d["directory"], "depth": d["depth"],
                                      "readable": d["readable"], "reason": d["reason"],
                                      "paragraphs": d["paragraphs"]} for d in docs],
           "annotations": annotations, "unresolved_annotations": unresolved_ann,
           "annotation_source": annotation_source,
           "all_input_files": all_infos, "skipped_files": skipped_files,
           "directory_tree": directories_tree, "directories": directories,
           "duplicate_files": duplicate_files, "duplicate_annotations": duplicate_annotations,
           "version_groups": version_groups, "missing_inputs": missing, "coverage": coverage}
    C.write_json(os.path.join(args.work, "library.json"), lib)
    C.write_json(os.path.join(args.work, "plan.json"), {
        "schema": C.VERSION, "case_id": case_id, "output_contract": contract,
        "files": [{"doc_id": f["doc_id"], "path": f["path"], "sha256": f["sha256"],
                   "mode": f["mode"], "readable": f["readable"], "directory": f["directory"],
                   "depth": f["depth"], "permission": f["permission"], "source": f["source"]}
                  for f in files],
        "directories": directories, "skipped_files": skipped_files,
        "duplicate_files": duplicate_files, "duplicate_annotations": duplicate_annotations,
        "version_groups": version_groups, "annotations": len(annotations),
        "unresolved_annotations": unresolved_ann,
        "next": "read library.json, write work/notes.json, then run an_build.py"})

    # operation log + replay skeleton (input/script hashes are recorded before downstream stages)
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    prep_recoveries = []
    if fallback_used and annotations:
        prep_recoveries.append({"recovery_id": "RC_fallback_markdown", "trigger": "annotations_json_absent",
                                "action": "从 Markdown 引用块（> 行）生成 highlight 批注并标 source=markdown_blockquote",
                                "status": "recovered_fallback"})
    for i, m in enumerate(missing, 1):
        prep_recoveries.append({"recovery_id": "RC_file_%d" % i, "trigger": m.get("reason"),
                                "target": m.get("path"),
                                "action": "保留文件元数据与失败原因，纳入 missing/uncertainty，不中断可读材料处理",
                                "status": "partial_continues"})
    for i, u in enumerate(unresolved_ann, 1):
        prep_recoveries.append({"recovery_id": "RC_ann_%d" % i, "trigger": u.get("reason"),
                                "target": u.get("annotation_id"),
                                "action": "保留原批注与 source 快照，标 anchor_ok=false 并纳入 unresolved_annotations",
                                "status": "flagged_unresolved"})
    C.init_operation_log(args.work, case_id)
    replay = {
        "commands": [
            "python -B scripts/an_prep.py --input <input> --work <work>",
            "python -B scripts/an_build.py --work <work>",
            "python -B scripts/an_check.py --work <work>",
            "python -B scripts/an_assemble.py --work <work> --out <out>",
        ],
        "verify_command": "python -B scripts/an_replay.py --input <input> --work <work> --out <out>",
        "input_hashes": [{"path": i["path"], "sha256": i["sha256"], "size": i["size"]}
                         for i in all_infos],
        "script_hashes": C.script_hashes(scripts_dir),
        "deterministic_outputs": ["result.json", "knowledge_entries.json", "knowledge_entries.csv",
                                  "annotations.csv", "search_index.json", "library_manifest.json",
                                  "report.md"],
        "environment": {"python": sys.version.split()[0], "platform": sys.platform, "schema": C.VERSION},
    }
    C.update_operation_log(args.work, case_id=case_id, replay=replay)
    C.append_stage(args.work, {
        "stage": "extract", "label": "批注抽取、资料盘点、目录/权限/版本清点",
        "script": "an_prep.py", "script_sha256": C.sha256_file(__file__),
        "started_at": t0, "finished_at": C.utc_now(), "status": "done", "artifact_dir": "work",
        "counts": {"files": len(files), "readable_files": coverage["readable_files"],
                   "annotations": len(annotations), "unresolved_annotations": len(unresolved_ann),
                   "skipped_files": len(skipped_files), "duplicate_files": len(duplicate_files),
                   "duplicate_annotations": len(duplicate_annotations),
                   "version_groups": len(version_groups), "version_diffs": version_diff_count,
                   "directories": len(directories)},
        "artifacts": C.file_hashes(args.work, ["library.json", "annotations.json",
                                               "annotations_source.json", "plan.json"]),
        "skipped": skipped_files,
        "failures": [{"kind": "file", "path": m.get("path"), "doc_id": m.get("doc_id"),
                      "reason": m.get("reason")} for m in missing] +
                    [{"kind": "annotation", "annotation_id": u.get("annotation_id"),
                      "reason": u.get("reason")} for u in unresolved_ann],
        "recoveries": prep_recoveries,
    })

    print(json.dumps({"status": "ok" if any(d["readable"] for d in docs) else "blocked",
                      "case_id": case_id, "files": len(files),
                      "readable_files": coverage["readable_files"],
                      "directories": len(directories), "skipped_files": len(skipped_files),
                      "annotations": len(annotations), "unresolved_annotations": len(unresolved_ann),
                      "duplicate_files": len(duplicate_files), "duplicate_annotations": len(duplicate_annotations),
                      "version_groups": len(version_groups), "version_diffs": version_diff_count,
                      "missing_inputs": missing}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
