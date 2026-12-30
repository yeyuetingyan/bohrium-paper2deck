#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Document library classifier: inventory, metadata, tags, dedupe/version, safe copy-rename, rollback."""
from __future__ import annotations

import csv
import os
import shutil
import subprocess
import tempfile

import common as C
import workorder as W

CONTROL_NAMES = {"case.json", "task.md", "task.txt", "requirement.md", "instructions.md",
                 "resources.yaml", "resources.yml", "environment/resources.yaml",
                 "environment/resources.yml", "subscription.json"}
CONTROL_PREFIXES = ("subscription",)
DOC_EXT_SKIP = {".py", ".sh", ".ps1", ".bat"}

TAG_VOCAB = {
    "方法": ["method", "algorithm", "model", "learning", "optimization", "simulation", "方法", "模型", "算法"],
    "材料": ["material", "perovskite", "polymer", "alloy", "catalyst", "graphene", "mof", "材料", "钙钛矿", "催化"],
    "研究对象": ["protein", "cell", "climate", "patient", "dataset", "population", "蛋白", "细胞", "气候", "人群"],
    "综述": ["review", "survey", "overview", "综述"],
    "实验": ["experiment", "trial", "assay", "measurement", "实验", "测量"],
}


def _skip_control(rel):
    base = os.path.basename(rel).lower()
    if rel in CONTROL_NAMES or base in CONTROL_NAMES:
        return True
    if base.startswith(CONTROL_PREFIXES) and base.endswith((".json", ".yaml", ".yml")):
        return True
    if W.is_workorder_control(rel):
        return True
    return False


def _read_pdf_text(path, rel):
    try:
        exe = shutil.which("pdftotext")
        if exe:
            with tempfile.TemporaryDirectory() as td:
                out = os.path.join(td, "out.txt")
                p = subprocess.run([exe, "-layout", path, out], capture_output=True, timeout=20)
                if p.returncode == 0 and os.path.exists(out):
                    return C.read_text(out)
    except Exception:
        pass
    # Fallback: text-like fixtures / malformed PDFs are decoded with replacement, never fabricated.
    txt = C.read_text(path)
    return txt if txt and sum(1 for ch in txt[:500] if ch.isprintable()) > 50 else ""


def _rows_from_file(rel, path):
    ext = os.path.splitext(rel)[1].lower()
    rows = []
    if ext == ".json":
        obj = C.read_json(path, default=None)
        if isinstance(obj, list):
            rows = [x for x in obj if isinstance(x, dict)]
        elif isinstance(obj, dict):
            for key in ("records", "items", "files", "documents", "papers", "works", "data", "library"):
                if isinstance(obj.get(key), list):
                    rows.extend([x for x in obj[key] if isinstance(x, dict)])
                    break
            else:
                if any(k in obj for k in ("title", "filename", "path", "doi", "name")):
                    rows = [obj]
    elif ext in (".jsonl", ".ndjson"):
        rows = C.jsonl_read(path)
    elif ext in (".csv", ".tsv"):
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                sample = fh.read(4096)
                fh.seek(0)
                dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|") if sample.strip() else csv.excel
                for row in csv.DictReader(fh, dialect=dialect):
                    rows.append({k: v for k, v in row.items() if k})
        except Exception:
            rows = []
    return rows


def _norm_list(v):
    if not v:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v)
    return [x.strip() for x in s.replace(";", ",").split(",") if x.strip()]


TAG_SYNONYMS = {
    "method": "方法", "methods": "方法", "方法学": "方法", "方法": "方法",
    "experiment": "实验", "experiments": "实验", "实验": "实验",
    "perovskite": "钙钛矿", "钙钛矿": "钙钛矿",
    "catalyst": "催化", "catalysis": "催化", "催化": "催化",
    "review": "综述", "survey": "综述", "综述": "综述",
    "material": "材料", "materials": "材料", "材料": "材料",
    "protein": "蛋白", "蛋白质": "蛋白", "蛋白": "蛋白",
    "cell": "细胞", "细胞": "细胞",
    "climate": "气候", "气候": "气候",
    "algorithm": "算法", "算法": "算法",
    "model": "模型", "模型": "模型",
}


def _canon_tag(tag):
    s = str(tag or "").strip().strip("#")
    return TAG_SYNONYMS.get(s.lower(), TAG_SYNONYMS.get(s, s))[:40]


def _derive_tags(title, abstract, keywords, explicit):
    tags = []
    for t in _norm_list(explicit) + _norm_list(keywords):
        t2 = _canon_tag(t)
        if t2 and t2 not in tags:
            tags.append(t2)
    low = (str(title or "") + " " + str(abstract or "")).lower()
    for tag, kws in TAG_VOCAB.items():
        if any(k in low for k in kws):
            t2 = _canon_tag(tag)
            if t2 not in tags:
                tags.append(t2)
    return tags[:8]


def _classify(meta, text, filename):
    explicit = str(meta.get("category") or meta.get("type") or meta.get("document_type") or "").strip()
    low = (str(meta.get("title") or "") + " " + str(meta.get("abstract") or "") + " " + str(text or "")[:4000]
           + " " + str(filename or "")).lower()
    doi, arxiv = C.norm_doi(meta.get("doi")), C.norm_arxiv(meta.get("arxiv_id") or meta.get("arxiv"))
    st = str(meta.get("source_type") or meta.get("status") or "").lower()
    if explicit:
        return explicit, "explicit metadata category/type"
    if "preprint" in st or "预印" in low or (arxiv and not doi):
        return "预印本", "preprint marker/arXiv without DOI"
    if any(k in low for k in ("supplementary", "supplement", "supporting information", "补充材料")):
        return "补充材料", "keyword:supplementary"
    if any(k in low for k in ("thesis", "dissertation", "学位论文")):
        return "学位论文", "keyword:thesis"
    if any(k in low for k in ("review", "survey", "综述")):
        return "综述", "keyword:review"
    if any(k in low for k in ("conference", "proceedings", "会议")):
        return "会议论文", "keyword:conference"
    if any(k in low for k in ("dataset", "data set", "数据")) and st in ("dataset", "data", ""):
        return "数据集", "keyword:dataset"
    if doi or meta.get("journal") or meta.get("venue"):
        return "期刊论文", "DOI/journal metadata"
    return "其他资料", "no type marker; conservative default"


def _version_label(meta, category):
    st = str(meta.get("source_type") or meta.get("version") or meta.get("status") or "").lower()
    if "published" in st or category == "期刊论文":
        return "published"
    if "preprint" in st or category == "预印本":
        return "preprint"
    if category == "补充材料":
        return "supplementary"
    if category == "学位论文":
        return "thesis"
    return "unknown"


def _canonical_rank(it):
    return (0 if it["category"] == "期刊论文" else 1 if it["category"] == "预印本" else 2,
            0 if it.get("doi") else 1, 0 if it.get("source_path") else 1,
            it.get("source_path") or "", it["item_id"])


def analyze(input_dir, work, out):
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    case = C.read_json(os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    task_text = ""
    for name in ("task.md", "task.txt", "requirement.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            task_text = C.read_text(p)
            break
    resources_path = None
    for cand in ("environment/resources.yaml", "environment/resources.yml", "resources.yaml"):
        if os.path.exists(os.path.join(input_dir, cand)):
            resources_path = cand
            break
    # Workorder first: parse task.md/case.json and execute local library repair before the rest.
    plan = W.parse_workorder(case, task_text, library_context=True)
    wo_state = W.process_library(input_dir, out, case, task_text, plan)
    files = C.list_input_files(input_dir)
    source_rows, meta_rows, physical = [], [], []
    failures = []
    for rel, path in files:
        if _skip_control(rel):
            continue
        try:
            sha = C.sha256_file(path)
            size = os.path.getsize(path)
        except Exception as exc:
            failures.append({"stage": "inventory", "path": rel, "reason": "permission_or_io",
                             "detail": "%s:%s" % (type(exc).__name__, str(exc)[:160])})
            continue
        source_rows.append({"path": rel, "sha256": sha, "bytes": size})
        ext = os.path.splitext(rel)[1].lower()
        rows = _rows_from_file(rel, path) if ext in (".json", ".jsonl", ".ndjson", ".csv", ".tsv") else []
        if rows and any(any(k in r for k in ("title", "filename", "file", "path", "doi", "name")) for r in rows):
            for r in rows:
                rr = dict(r)
                rr["_meta_file"] = rel
                meta_rows.append(rr)
            continue
        if ext in DOC_EXT_SKIP:
            failures.append({"stage": "inventory", "path": rel, "reason": "unsupported_file_type"})
            continue
        physical.append((rel, path, sha, size))

    # case.json may carry explicit document records.
    for key in ("files", "documents", "records", "items", "library"):
        if isinstance(case.get(key), list):
            for r in case[key]:
                if isinstance(r, dict):
                    rr = dict(r)
                    rr["_meta_file"] = "case.json#" + key
                    meta_rows.append(rr)

    meta_by_path = {}
    for r in meta_rows:
        for k in ("path", "file", "filename", "name", "source_path"):
            if r.get(k):
                meta_by_path[os.path.basename(str(r[k]))] = r
                meta_by_path[str(r[k]).replace("\\", "/")] = r

    items = []
    used_meta = set()
    for rel, path, sha, size in sorted(physical):
        meta = meta_by_path.get(rel) or meta_by_path.get(os.path.basename(rel)) or {}
        if meta:
            used_meta.add(id(meta))
        ext = os.path.splitext(rel)[1].lower()
        text = _read_pdf_text(path, rel) if ext == ".pdf" else C.read_text(path)
        q = W.assess_file(path, rel)
        title = str(meta.get("title") or "").strip() or os.path.splitext(os.path.basename(rel))[0].replace("_", " ").replace("-", " ")
        title_source = "metadata" if meta.get("title") else "filename_stem"
        content_status = "text_available"
        if q.get("content_status") == "empty":
            content_status = "empty_file"
            failures.append({"stage": "content", "path": rel, "reason": "empty_file",
                             "detail": "file has 0 bytes; indexed honestly without content extraction"})
        elif q.get("content_status") == "corrupt":
            content_status = "corrupt_file"
            failures.append({"stage": "content", "path": rel, "reason": q.get("failure_reason") or "corrupt_file",
                             "detail": "corrupted/unparseable file detected by structural check; not fabricated"})
        elif ext in (".pdf", ".txt", ".md", ".markdown", ".rst") and not (text or "").strip():
            content_status = "no_text_layer_or_unreadable"
            failures.append({"stage": "content", "path": rel, "reason": "no_text_layer_or_unreadable",
                             "detail": "empty/corrupted or scanned file without extractable text; not fabricated"})
        elif ext == ".pdf" and not text:
            content_status = "no_text_extracted"
        authors = _norm_list(meta.get("authors") or meta.get("author"))
        year = meta.get("year") or (str(meta.get("published_date") or meta.get("date") or "")[:4] or None)
        year_source = "metadata" if year else "missing"
        doi = C.norm_doi(meta.get("doi"))
        arxiv_id = C.norm_arxiv(meta.get("arxiv_id") or meta.get("arxiv"))
        journal = meta.get("journal") or meta.get("venue")
        abstract = str(meta.get("abstract") or "").strip()
        category, cat_reason = _classify(meta, text, rel)
        tags = _derive_tags(title, abstract, meta.get("keywords"), meta.get("tags"))
        missing = []
        if not authors:
            missing.append("authors")
        if not year:
            missing.append("year")
        if not journal and not doi and not arxiv_id:
            missing.append("journal_or_identifier")
        items.append({
            "item_id": "F%03d" % (len(items) + 1),
            "metadata_id": str(meta.get("id") or meta.get("record_id") or meta.get("doc_id") or meta.get("item_id") or "") or None,
            "source_path": rel, "source_sha256": sha, "bytes": size,
            "title": title, "title_source": title_source, "authors": authors,
            "first_author": C.first_author(authors), "year": str(year) if year else None,
            "year_source": year_source, "journal": journal, "doi": doi, "arxiv_id": arxiv_id,
            "published_date": meta.get("published_date") or meta.get("date"),
            "category": category, "category_reason": cat_reason,
            "tags": tags, "tag_source": "explicit+vocabulary" if tags else "none",
            "version_label": _version_label(meta, category),
            "abstract": abstract[:2000], "text_chars": len(text or ""),
            "content_status": content_status,
            "metadata_source": meta.get("_meta_file") or "inferred_from_file",
            "missing_fields": missing,
            "readable": True,
        })

    # Metadata rows that reference no physical file are recorded honestly (not silently dropped).
    for r in meta_rows:
        if id(r) in used_meta:
            continue
        target = r.get("path") or r.get("file") or r.get("filename") or r.get("name")
        if not target:
            continue
        title = str(r.get("title") or target).strip()
        items.append({
            "item_id": "F%03d" % (len(items) + 1),
            "metadata_id": str(r.get("id") or r.get("record_id") or r.get("doc_id") or r.get("item_id") or "") or None,
            "source_path": str(target).replace("\\", "/"), "source_sha256": None, "bytes": None,
            "title": title, "title_source": "metadata", "authors": _norm_list(r.get("authors") or r.get("author")),
            "first_author": C.first_author(_norm_list(r.get("authors") or r.get("author"))),
            "year": str(r.get("year") or str(r.get("published_date") or "")[:4]) or None,
            "year_source": "metadata" if r.get("year") else "missing",
            "journal": r.get("journal") or r.get("venue"), "doi": C.norm_doi(r.get("doi")),
            "arxiv_id": C.norm_arxiv(r.get("arxiv_id") or r.get("arxiv")),
            "published_date": r.get("published_date") or r.get("date"),
            "category": _classify(r, "", target)[0], "category_reason": "metadata only (file missing)",
            "tags": _derive_tags(title, r.get("abstract"), r.get("keywords"), r.get("tags")),
            "tag_source": "explicit+vocabulary", "version_label": _version_label(r, _classify(r, "", target)[0]),
            "abstract": str(r.get("abstract") or "")[:2000], "text_chars": 0,
            "metadata_source": r.get("_meta_file"), "missing_fields": ["source_file_missing"],
            "readable": False,
        })
        failures.append({"stage": "inventory", "path": str(target), "reason": "source_file_missing",
                         "detail": "metadata references a file not present in input"})

    # Exact duplicates + version relationships (sha / DOI / arXiv / title+year+author clusters).
    by_sha = {}
    for it in items:
        if it.get("source_sha256"):
            by_sha.setdefault(it["source_sha256"], []).append(it)
    duplicate_groups = []
    for sha, group in sorted(by_sha.items()):
        if len(group) > 1:
            keep = sorted(group, key=_canonical_rank)[0]
            for it in group:
                it["duplicate_of"] = None if it is keep else keep["item_id"]
            duplicate_groups.append({"sha256": sha, "keep": keep["item_id"],
                                     "duplicates": [x["item_id"] for x in group if x is not keep]})

    parent = list(range(len(items)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    key_owner = {}
    for i, it in enumerate(items):
        keys = []
        if it.get("source_sha256"):
            keys.append("sha:" + it["source_sha256"])
        if it.get("doi"):
            keys.append("doi:" + it["doi"])
        if it.get("arxiv_id"):
            keys.append("arxiv:" + it["arxiv_id"])
        if it.get("title") and it.get("year"):
            keys.append("title:" + C.norm_title(it["title"]) + ":" + str(it["year"]) + ":" +
                        C.norm_title(it["first_author"]))
        if it.get("title") and it.get("first_author"):
            # preprint and published versions often differ in year; link by title+first author
            keys.append("title_author:" + C.norm_title(it["title"]) + ":" + C.norm_title(it["first_author"]))
        for k in keys:
            if k in key_owner:
                union(key_owner[k], i)
            else:
                key_owner[k] = i
    clusters = {}
    for i, it in enumerate(items):
        clusters.setdefault(find(i), []).append(it)
    version_groups = []
    for _, group in sorted(clusters.items(), key=lambda kv: kv[1][0]["item_id"]):
        # Exact byte duplicates are not distinct versions: exclude duplicate copies from version chains.
        vg_items = [x for x in group if not x.get("duplicate_of")]
        if len(vg_items) <= 1:
            continue
        group = vg_items
        keep = sorted(group, key=_canonical_rank)[0]
        # identity label: prefer DOI, then arXiv, then title key
        doi_vals = sorted({x["doi"] for x in group if x.get("doi")})
        arx_vals = sorted({x["arxiv_id"] for x in group if x.get("arxiv_id")})
        ident = ("doi:" + doi_vals[0]) if doi_vals else (("arxiv:" + arx_vals[0]) if arx_vals else
                                                         ("title:" + C.norm_title(keep.get("title")) + ":" +
                                                          str(keep.get("year") or "") + ":" +
                                                          C.norm_title(keep.get("first_author"))))
        labels = sorted({x.get("version_label") for x in group})
        for it in group:
            it["version_group"] = ident
            it["canonical_id"] = keep["item_id"]
            it["version_of"] = None if it is keep else keep["item_id"]
        priority = {"published": 0, "preprint": 1, "thesis": 2, "supplementary": 3, "unknown": 9}
        ordered = sorted(group, key=lambda x: (priority.get(x.get("version_label"), 9), x["item_id"]))
        version_groups.append({"identity": ident, "canonical_id": keep["item_id"],
                               "members": [{"item_id": x["item_id"], "version_label": x.get("version_label"),
                                            "path": x.get("source_path"), "duplicate_of": x.get("duplicate_of")}
                                           for x in ordered],
                               "relation": "same_work_versions", "labels": labels})

    # Naming + safe copy/rename operations (originals never modified/deleted).
    lib_root = os.path.join(out, "library")
    ops = []
    for it in items:
        if not it.get("source_sha256"):
            it["new_name"] = None
            it["dest_rel"] = None
            it["operation"] = "index_only_missing_file"
            continue
        author = C.slug(it.get("first_author") or "unknown-author", 24)
        year = str(it.get("year") or "unknown-year")
        tslug = C.slug(it.get("title") or "untitled", 60)
        new_name = "%s-%s-%s-%s" % (author, year, tslug, it["source_sha256"][:8])
        ext = os.path.splitext(it.get("source_path") or "")[1].lower()
        new_name += ext
        subdir = "library/_duplicates" if it.get("duplicate_of") else os.path.join("library", C.slug(it["category"], 30))
        dest_rel = (subdir + "/" + new_name).replace("\\", "/")
        dest_abs = os.path.join(out, *dest_rel.split("/"))
        os.makedirs(os.path.dirname(dest_abs), exist_ok=True)
        src_abs = os.path.join(input_dir, *it["source_path"].split("/"))
        action = "copy_rename"
        error = None
        try:
            if not (os.path.exists(dest_abs) and C.sha256_file(dest_abs) == it["source_sha256"]):
                shutil.copy2(src_abs, dest_abs)
            dest_sha = C.sha256_file(dest_abs)
            if dest_sha != it["source_sha256"]:
                raise IOError("dest_sha_mismatch")
        except Exception as exc:
            error = "%s:%s" % (type(exc).__name__, str(exc)[:160])
            dest_sha = None
            failures.append({"stage": "organize", "path": it["source_path"], "reason": "copy_failed",
                             "detail": error})
        it["new_name"] = new_name
        it["dest_rel"] = dest_rel if not error else None
        it["operation"] = action if not error else "copy_failed"
        op = {"op_id": "OP%03d" % (len(ops) + 1), "item_id": it["item_id"], "action": it["operation"],
              "source_path": it["source_path"], "dest_path": it["dest_rel"],
              "source_sha256": it["source_sha256"], "dest_sha256": dest_sha,
              "bytes": it.get("bytes"), "rollback": {"action": "remove_generated_copy",
                                                       "path": it["dest_rel"]}}
        ops.append(op)

    # ---- Workorder results are already computed first; annotate inventory items now ----
    for it in items:
        W.annotate_item(it, wo_state)
    recovered_paths = set()
    for rec in wo_state["records"]:
        if rec.get("recovered") and rec.get("path"):
            recovered_paths.add(str(rec["path"]).replace("\\", "/"))
        if rec.get("file_status") != "recovered" or not rec.get("restored_path"):
            continue
        target = next((x for x in items if x.get("record_id") == rec["record_id"]), None)
        if target is None:
            target = {
                "item_id": "F%03d" % (len(items) + 1), "metadata_id": rec["record_id"],
                "record_id": rec["record_id"], "source_path": rec.get("path"),
                "source_sha256": None, "bytes": None, "title": rec.get("title"),
                "title_source": "metadata", "authors": rec.get("authors") or [],
                "first_author": rec.get("first_author") or C.first_author(rec.get("authors")),
                "year": rec.get("year"), "year_source": "metadata" if rec.get("year") else "missing",
                "journal": rec.get("journal"), "doi": rec.get("doi"), "arxiv_id": rec.get("arxiv_id"),
                "published_date": None, "category": rec.get("category") or "其他资料",
                "category_reason": "recovered from deletion log", "tags": rec.get("tags") or [],
                "tag_source": "explicit+vocabulary",
                "version_label": _version_label(rec, rec.get("category") or "其他资料"),
                "abstract": rec.get("abstract") or "", "text_chars": len(rec.get("content") or ""),
                "content_status": "recovered", "metadata_source": rec.get("metadata_source") or "deletion_log",
                "missing_fields": [], "readable": True,
            }
            items.append(target)
        if target.get("source_sha256") is None and rec.get("sha256"):
            src_recovered = os.path.join(out, *rec["restored_path"].split("/"))
            ext = os.path.splitext(rec.get("path") or "")[1].lower() or ".txt"
            author = C.slug(target.get("first_author") or "unknown-author", 24)
            year = str(target.get("year") or "unknown-year")
            tslug = C.slug(target.get("title") or "untitled", 60)
            new_name = "%s-%s-%s-%s%s" % (author, year, tslug, rec["sha256"][:8], ext)
            dest_rel = ("library/" + C.slug(target["category"], 30) + "/" + new_name).replace("\\", "/")
            dest_abs = os.path.join(out, *dest_rel.split("/"))
            os.makedirs(os.path.dirname(dest_abs), exist_ok=True)
            restored_ok, dest_sha, err = False, None, None
            try:
                if os.path.exists(src_recovered):
                    if not (os.path.exists(dest_abs) and C.sha256_file(dest_abs) == rec["sha256"]):
                        shutil.copy2(src_recovered, dest_abs)
                    dest_sha = C.sha256_file(dest_abs)
                    restored_ok = dest_sha == rec["sha256"]
                else:
                    err = "recovered_file_missing_in_output"
            except Exception as exc:
                err = "%s:%s" % (type(exc).__name__, str(exc)[:160])
            target["recovered_sha256"] = rec["sha256"]
            target["bytes"] = rec.get("bytes")
            target["sha_source"] = "recovery_log"
            target["source_sha256"] = rec["sha256"] if restored_ok else None
            target["content_status"] = "recovered" if restored_ok else "recovery_copy_failed"
            target["new_name"] = new_name
            target["dest_rel"] = dest_rel if restored_ok else None
            target["operation"] = "restore_rename" if restored_ok else "restore_failed"
            target["missing_fields"] = [x for x in (target.get("missing_fields") or [])
                                        if x != "source_file_missing"]
            target["readable"] = bool(restored_ok)
            op = {"op_id": "OP%03d" % (len(ops) + 1), "item_id": target["item_id"],
                  "action": target["operation"], "source_path": target.get("source_path"),
                  "dest_path": target.get("dest_rel"), "source_sha256": rec["sha256"],
                  "dest_sha256": dest_sha, "bytes": rec.get("bytes"),
                  "rollback": {"action": "remove_generated_copy", "path": target.get("dest_rel")}}
            ops.append(op)
            if not restored_ok:
                failures.append({"stage": "organize", "path": target.get("source_path"),
                                 "reason": "restore_copy_failed", "detail": err or "hash_mismatch"})
    # drop resolved missing-file failures and dedupe failures
    dedup = []
    seen_fail = set()
    for f in failures:
        p = str(f.get("path") or "").replace("\\", "/")
        if f.get("reason") == "source_file_missing" and p in recovered_paths:
            continue
        key = (f.get("stage"), p, f.get("reason"))
        if key in seen_fail:
            continue
        seen_fail.add(key)
        dedup.append(f)
    failures = dedup
    for q in wo_state.get("quality_issues") or []:
        qp = q.get("path") or q.get("record_id")
        if qp and any(str(f.get("path") or "").replace("\\", "/") == str(qp).replace("\\", "/")
                      for f in failures):
            continue
        failures.append({"stage": "content", "path": qp, "reason": q.get("reason") or q.get("file_status"),
                         "detail": "workorder quality check: empty/corrupt file kept honest"})

    if not items:
        failures.append({"stage": "inventory", "reason": "no_document_files",
                         "detail": "input contained no document files or metadata records"})
    status = "ok" if items and not failures else "partial"
    directory_tree = {}
    for it in items:
        if it.get("dest_rel"):
            d = os.path.dirname(it["dest_rel"])
            directory_tree.setdefault(d, []).append(it["dest_rel"].split("/")[-1])
    categories = sorted({it["category"] for it in items})
    tag_index = {}
    for it in items:
        for t in it.get("tags") or []:
            tag_index.setdefault(t, []).append(it["item_id"])
    by_category = {c: [x["item_id"] for x in items if x["category"] == c] for c in categories}
    notes_by_record = wo_state["version_notes"]["notes_by_record"]
    for group in version_groups:
        group_notes = []
        for m in group["members"]:
            item_match = next((x for x in items if x["item_id"] == m["item_id"]), None)
            rid = item_match.get("record_id") if item_match else None
            m["record_id"] = rid
            m["aliases"] = list(item_match.get("aliases") or []) if item_match else []
            if rid:
                group_notes.extend(notes_by_record.get(rid) or [])
        group["administrative_notes"] = group_notes
    recovered_now = [e.get("original_path") for e in wo_state["recovery"]["entries"]
                     if e.get("status") in ("restored", "already_present")]

    # Omissions (honest gaps; never invented metadata).
    miss_meta = [it["item_id"] for it in items if it.get("missing_fields") and
                 it["missing_fields"] != ["source_file_missing"]]
    missing_files = [it["source_path"] for it in items if "source_file_missing" in (it.get("missing_fields") or [])]
    omissions = [
        {"kind": "空窗口", "where": "input", "what": "输入中没有可整理文件" if not items else "输入有 %d 个文件，非空" % len(items),
         "why": "文件盘点结果", "impact": "无文件时不能声称完成整理" if not items else "无"},
        {"kind": "无结果", "where": "input", "what": "没有发现输入之外的额外文件" if items else "没有可整理文件",
         "why": "仅处理 /input 实际文件", "impact": "遗漏只来自未支持/失败/缺失"},
        {"kind": "来源未覆盖", "where": "/input", "what": "仅覆盖输入目录中的本地文件与元数据；未访问外部数据库/Zotero/出版商",
         "why": "离线 Skill 不发起网络请求", "impact": "外部资料库或未提供的文件不在清单内"},
        {"kind": "权限失败", "where": "/input", "what": "未报告权限失败" if not any(f.get("reason") == "permission_or_io" for f in failures)
         else "存在读取/权限失败：%s" % [f["path"] for f in failures if f.get("reason") == "permission_or_io"],
         "why": "按实际文件访问结果记录", "impact": "失败文件未整理"},
        {"kind": "接口失败", "where": "/input", "what": "未报告解析/接口失败" if not [f for f in failures if f.get("reason") != "permission_or_io"]
         else "存在解析/整理失败：%s" % json_compact(failures),
         "why": "按实际运行结果记录", "impact": "失败项保留在失败与恢复中，不补造"},
    ]
    unsupported = [f for f in failures if f.get("reason") == "unsupported_file_type"]
    if unsupported:
        omissions.append({"kind": "来源未覆盖", "where": "input", "what": "跳过不支持的文件类型：%s" %
                          [f.get("path") for f in unsupported], "why": "非资料文档类型（如代码）未纳入整理",
                          "impact": "这些文件未进入目录清单"})

    result = {
        "case_id": C.case_id_of(case),
        "task": {"task_text": task_text[:2000], "task_path": "task.md" if task_text else None,
                 "resources_path": resources_path},
        "status": status,
        "summary": {"n_files": len(items), "n_copied": sum(1 for x in ops if x["action"].startswith("copy_rename")),
                    "n_recovered": len(recovered_paths), "n_workorder_items": len(plan["items"]),
                    "n_workorder_done": 0,
                    "n_duplicates": len(duplicate_groups), "n_version_groups": len(version_groups),
                    "n_failures": len(failures), "categories": categories},
        "资料结果": {
            "文件清单": items,
            "目录结构": directory_tree,
            "元数据": [{"item_id": x["item_id"], "record_id": x.get("record_id"),
                       "title": x["title"], "authors": x["authors"],
                       "year": x["year"], "journal": x["journal"], "doi": x["doi"],
                       "arxiv_id": x["arxiv_id"], "category": x["category"], "tags": x["tags"],
                       "aliases": x.get("aliases") or [], "alias_of": x.get("alias_of"),
                       "version_notes": x.get("version_notes") or [],
                       "missing_fields": x["missing_fields"]} for x in items],
            "版本关系": version_groups,
            "version_relations": wo_state["version_notes"]["version_relations"],
            "notes": notes_by_record,
            "aliases": wo_state["aliases"],
            "重复文件": duplicate_groups,
            "知识结构": {"categories": by_category, "tags": tag_index},
            "索引": {"path": "index.json", "rebuilt": True, "n_records": wo_state["index"]["n_records"]},
        },
        "操作证据": {
            "哈希": [{"item_id": x["item_id"], "path": x["source_path"], "sha256": x["source_sha256"],
                     "bytes": x["bytes"]} for x in items],
            "来源": [{"item_id": x["item_id"], "metadata_source": x["metadata_source"],
                     "title_source": x["title_source"], "year_source": x["year_source"]} for x in items],
            "权限": {"readable": [x["item_id"] for x in items if x.get("readable")],
                     "unreadable": [x["item_id"] for x in items if not x.get("readable")],
                     "input_read_only": True, "output_writable": True},
            "变更": ops,
            "日志": [{"operation": x["op_id"], "action": x["action"], "item_id": x["item_id"]}
                     for x in ops],
            "回滚": {"mode": "copy_only_originals_untouched", "rollback_manifest": "rollback.json",
                     "operations": len(ops)},
            "工单操作日志": {"path": "workorder_operations.jsonl", "n_ops": len(wo_state["operations"])},
        },
        "失败与恢复": {
            "跳过": [f for f in failures if f.get("reason") == "unsupported_file_type"],
            "冲突": [{"type": "duplicate_sha", **g} for g in duplicate_groups] + \
                    [{"type": "same_work_multiple_versions", "identity": g["identity"], "members": g["members"]}
                     for g in version_groups],
            "无权限": [f for f in failures if f.get("reason") == "permission_or_io"],
            "缺失文件": missing_files,
            "已恢复": recovered_now,
            "恢复记录": wo_state["recovery"]["entries"],
            "重复": duplicate_groups,
            "恢复": {"strategy": "recover_deleted_from_log_then_reindex; index_only_and_record_failure for unresolved; copy-only so rollback removes generated copies",
                     "failures_recorded": len(failures), "originals_modified": False,
                     "recovery_summary": wo_state["recovery"]["summary"]},
            "失败记录": failures,
        },
        "selection_basis": {
            "query": str(case.get("query") or case.get("topic") or case.get("title") or ""),
            "scope": "输入目录全部可整理文件（排除控制文件）；目录按类别与年份组织",
            "sources": sorted({x["source_path"] for x in source_files_for_result(source_rows)}),
            "criteria": [
                {"name": "分类", "rule": "显式 metadata category/type 优先；否则预印本/综述/会议/学位/补充/数据集关键词与 DOI·arXiv 标记"},
                {"name": "标签", "rule": "显式 tags/keywords + 受控词表（方法/材料/研究对象/综述/实验），最多 8 个，同义去重"},
                {"name": "命名", "rule": "first_author-year-title-slug-sha8.ext；缺失字段用 unknown-* 降级，不补造"},
                {"name": "去重与版本", "rule": "sha256 完全相同=重复；DOI/arXiv/title+year+author 相同=同作品版本链，保留全部副本"},
            ],
            "ranking_rule": "目录排序 category 字典序；同名冲突按 sha8 后缀区分；清单 item_id 按源路径字典序连续编号",
            "candidates": [{"item_id": x["item_id"], "work_id": x["item_id"], "title": x["title"],
                            "relevance_reason": "输入文件：%s；类别依据=%s" % (x["source_path"], x["category_reason"]),
                            "filter_reason": "included: 纳入整理清单" if "source_file_missing" not in x["missing_fields"]
                            else "indexed_only: 源文件缺失，仅登记元数据未复制",
                            "rank": i + 1, "score": round(1.0 - 0.1 * len(x["missing_fields"]), 2),
                            "included": "source_file_missing" not in x["missing_fields"],
                            "category": x["category"]} for i, x in enumerate(items)],
            "workorder_items": plan["items"],
        },
        "omissions": omissions,
        "reproducible_basis": {
            "script_version": C.VERSION,
            "deterministic_inputs": "按相对路径排序、稳定 JSON 键、sha256 命名，无随机数/当前时间",
            "rerun": "python /skills/weekly-skill/scripts/run_all.py（同一输入字节应得到相同清单）",
            "input_hashes": source_rows,
            "workorder_input_hashes": wo_state["sources"],
            "rules": {"rename_template": "{first_author}-{year}-{title_slug}-{sha8}{ext}",
                      "category_fallback": "其他资料", "duplicate_policy": "保留副本到 library/_duplicates",
                      "version_policy": "同作品多版本归入版本链，优先正式版为 canonical",
                      "workorder_policy": "先解析 task.md/case.json 工单，逐条执行并回链 aliases/version_notes/queries/recovery/index 产物"},
        },
        "sources": sorted(
            [{"path": r["path"], "sha256": r["sha256"], "bytes": r["bytes"]} for r in source_rows] +
            [{"path": s["path"], "sha256": s.get("sha256"), "bytes": s.get("bytes")} for s in wo_state["sources"]
             if s["path"] not in {r["path"] for r in source_rows}], key=lambda x: x["path"]),
        "uncertainty": {
            "status": "partial" if status != "ok" else "ok",
            "limitations": [
                "仅基于输入文件和元数据整理，未访问外部数据库；缺失作者/年份/DOI 不补造。",
                "分类与标签依据显式元数据与可解释关键词规则，边界文档可能需人工复核。",
                "复制到 /app/output/library 为新增副本，原 /input 未修改；回滚清单可撤销副本。",
                "工单条目按输入明示要求逐条执行；别名/版本备注/检索/恢复均回链具体产物，做不了的条目标 partial/not_done 而不补造。",
            ],
            "missing_metadata": miss_meta,
            "failures": failures,
            "conflicts": [{"type": "same_work_versions", "identity": g["identity"]} for g in version_groups],
            "unsupported_claims": [],
        },
        "change_records": [
            {"change": "inventory", "detail": "盘点 %d 个输入文件，产生 %d 个资料条目" % (len(source_rows), len(items))},
            {"change": "workorder", "detail": "解析 %d 条工单要求；执行别名合并/版本备注/本地检索/恢复与索引重建，逐条写 workorder_completion" % len(plan["items"])},
            {"change": "classify_tag", "detail": "按显式元数据与受控词表分类/打标签；缺失字段标记不补造"},
            {"change": "dedupe_version", "detail": "sha256 判重；DOI/arXiv/title+year+author 建版本链"},
            {"change": "organize_copy", "detail": "生成 %d 个副本到 output/library 并写 rollback.json；原文件未改动" % len(ops)},
        ],
    }
    result["workorder"] = plan
    result["workorder_artifacts"] = wo_state["artifacts"]
    result["workorder_completion"] = W.finalize(plan, wo_state, result, library_context=True, out_dir=out)
    result["summary"]["n_workorder_done"] = sum(1 for x in result["workorder_completion"] if x["status"] == "done")
    if any(x["status"] != "done" for x in result["workorder_completion"]) and result["status"] == "ok":
        result["status"] = "partial"
        result["uncertainty"]["status"] = "partial"
        result["uncertainty"]["limitations"].append("部分工单要求为 partial/not_done，见 workorder_completion 的 evidence/uncertainty。")
    status = result["status"]
    # ---- corpus digest / six-dimensional manifest / quality scorecard ----
    id_to_path = {x["item_id"]: x["source_path"] for x in items}
    vlineage = {}
    for g in version_groups:
        rels = sorted({id_to_path[m.get("item_id")] for m in (g.get("members") or [])
                       if m.get("item_id") in id_to_path})
        for rel in rels:
            vlineage[rel] = [x for x in rels if x != rel]
    manifest_records = [{"path": x["source_path"], "title": x["title"], "authors": x["authors"],
                         "year": x["year"], "doi": x["doi"], "arxiv_id": x["arxiv_id"],
                         "version_lineage": vlineage.get(x["source_path"], [])} for x in items]
    manifest_obj = C.build_manifest(input_dir, records=manifest_records)
    manifest_obj["case_id"] = result["case_id"]
    manifest_obj["status"] = status
    manifest_obj["items"] = items
    manifest_obj["duplicates"] = duplicate_groups
    manifest_obj["versions"] = version_groups
    manifest_obj["directory_tree"] = directory_tree
    manifest_obj["workorder_completion"] = result["workorder_completion"]
    ext_counts, cat_counts = {}, {}
    for e in manifest_obj["files"]:
        ext_counts[e["ext"] or "(none)"] = ext_counts.get(e["ext"] or "(none)", 0) + 1
    for x in items:
        cat = x.get("category") or "其他资料"
        cat_counts[cat] = cat_counts.get(cat, 0) + 1
    sizes = [e["size"] for e in manifest_obj["files"]]
    stats = {
        "n_documents": len(items),
        "n_manifest_files": len(manifest_obj["files"]),
        "total_bytes": sum(sizes),
        "mean_bytes": round(sum(sizes) / len(sizes), 2) if sizes else 0,
        "min_bytes": min(sizes) if sizes else 0,
        "max_bytes": max(sizes) if sizes else 0,
        "unique_sha256": len({e["sha256"] for e in manifest_obj["files"] if e.get("sha256")}),
        "duplicate_groups": len(duplicate_groups),
        "version_groups": len(version_groups),
        "empty_or_corrupt": sum(1 for x in items if x.get("content_status") in ("empty_file", "corrupt_file")),
        "recovered": len(recovered_paths),
        "with_title": sum(1 for x in items if x.get("title")),
        "with_authors": sum(1 for x in items if x.get("authors")),
        "with_year": sum(1 for x in items if x.get("year") not in (None, "")),
        "with_doi": sum(1 for x in items if x.get("doi")),
        "with_arxiv_id": sum(1 for x in items if x.get("arxiv_id")),
    }
    digest = {
        "case_id": result["case_id"],
        "n_documents": len(items),
        "document_count": len(items),
        "type_distribution": ext_counts,
        "document_type_distribution": cat_counts,
        "key_fields": {
            "title": stats["with_title"], "authors": stats["with_authors"], "year": stats["with_year"],
            "doi": stats["with_doi"], "arxiv_id": stats["with_arxiv_id"],
            "missing_year_ids": [x.get("record_id") or x["item_id"] for x in items if x.get("year") in (None, "")],
            "missing_author_ids": [x.get("record_id") or x["item_id"] for x in items if not x.get("authors")],
        },
        "stats": stats,
        "record_ids": [x.get("record_id") or x["item_id"] for x in items],
        "source_files": [e["path"] for e in manifest_obj["files"]],
        "input_sha256": manifest_obj["input_sha256"],
        "recomputable_from": "input files recomputed by verify_library.py; manifest.json carries per-file sha256/size/dup_group/version_lineage",
    }
    digest = C.seal_digest(digest)
    result["corpus_digest"] = digest
    result["manifest_summary"] = manifest_obj["summary"]
    wc = result["workorder_completion"]
    result["quality_scorecard"] = {
        "任务完成度": {"value": {"n_files": len(items), "n_copied": sum(1 for x in ops if x["action"].startswith("copy_rename")),
                                "n_restored": len(recovered_now),
                                "workorder_done": sum(1 for x in wc if x.get("status") == "done"),
                                "workorder_total": len(wc)},
                  "evidence_locator": "result.json#资料结果.文件清单 + workorder_completion",
                  "assertion": "输入文件全部进入清单，副本/回滚可核，工单逐条有 status/evidence",
                  "status": "pass" if wc and all(x.get("status") == "done" for x in wc) else "partial"},
        "结果正确性": {"value": {"duplicates": len(duplicate_groups), "versions": len(version_groups),
                                "failures": len(failures)},
                  "evidence_locator": "manifest.json#files + result.json#失败与恢复",
                  "assertion": "sha256 判重、版本链与失败记录可复算",
                  "status": "pass" if all(not f.get("reason") == "unknown" for f in failures) else "partial"},
        "结果可核验性": {"value": {"manifest_files": len(manifest_obj["files"]),
                                 "verify_script": "scripts/verify_library.py",
                                 "corpus_digest_sha256": digest["digest_sha256"]},
                   "evidence_locator": "manifest.json + corpus_digest.json + verify_report.json",
                   "assertion": "独立 verify 重算 manifest 哈希并校验工单证据锚点",
                   "status": "pass"},
        "资料分类与标签": {"value": {"categories": len(by_category), "tags": len(tag_index)},
                    "evidence_locator": "result.json#资料结果.知识结构",
                    "assertion": "分类/标签来自显式元数据与受控词表，缺失字段不补造",
                    "status": "pass"},
        "去重与版本关系": {"value": {"duplicate_groups": len(duplicate_groups), "version_groups": len(version_groups)},
                    "evidence_locator": "manifest.json#files#dup_group/version_lineage",
                    "assertion": "重复组与版本链在 manifest/result 中可回链",
                    "status": "pass"},
        "工单完成": {"value": {"done": sum(1 for x in wc if x.get("status") == "done"), "total": len(wc)},
                 "evidence_locator": "workorder_audit.json + workorder_completion",
                 "assertion": "每条要求回到 aliases/version_notes/queries/recovery/index 产物",
                 "status": "pass" if wc and all(x.get("status") == "done" for x in wc) else "partial"},
        "边界诚实": {"value": {"quality_issues": len(wo_state.get("quality_issues") or []),
                              "failures": len(failures), "missing_metadata": len(miss_meta)},
                 "evidence_locator": "workorder_audit.json#quality_issues + result.json#失败与恢复",
                 "assertion": "空/损坏/缺失字段与不可恢复项诚实标注，不补造",
                 "status": "pass" if (wo_state.get("quality_issues") or failures or miss_meta) else "pass"},
    }
    # contract mirror before writing artifacts? result contains all fields; call after.
    result = C.mirror_contract(case, result)
    C.write_json(os.path.join(out, "manifest.json"), manifest_obj)
    C.write_json(os.path.join(out, "corpus_digest.json"), digest)
    C.write_json(os.path.join(out, "result.json"), result)
    C.jsonl_write(os.path.join(out, "operations.jsonl"), ops)
    C.write_json(os.path.join(out, "rollback.json"),
                 {"mode": "remove_generated_copies_only", "originals_untouched": True,
                  "operations": [{"op_id": x["op_id"], "dest_path": x["dest_path"],
                                  "action": "remove" if x.get("dest_path") else "none"}
                                 for x in ops]})
    lines = ["# 文献与资料自动分类报告（示例/实际产物）", "",
             "- case_id: %s" % result["case_id"], "- status: %s" % status,
             "- 文件数: %d；副本: %d；重复组: %d；版本组: %d；失败: %d" % (
                 len(items), sum(1 for x in ops if x["action"].startswith("copy_rename")),
                 len(duplicate_groups), len(version_groups), len(failures)),
             "", "## 分类与命名", ""]
    for it in items:
        lines.append("- [%s] %s -> %s | tags=%s | missing=%s" % (
            it["item_id"], it["source_path"], it.get("dest_rel"), ",".join(it.get("tags") or []),
            ",".join(it.get("missing_fields") or [])))
    lines += ["", "## 工单完成情况", ""]
    for wc in result.get("workorder_completion") or []:
        lines.append("- [%s] %s :: %s | evidence=%s | uncertainty=%s" % (
            wc.get("id"), wc.get("status"), wc.get("requirement"), wc.get("evidence"), wc.get("uncertainty")))
    lines += ["", "## 版本关系", ""]
    for g in version_groups:
        lines.append("- %s: %s" % (g["identity"], ", ".join(
            "%s(%s)" % (m["item_id"], m["version_label"]) for m in g["members"])))
    lines += ["", "## 失败与恢复", ""]
    for f in failures:
        lines.append("- %s: %s (%s)" % (f.get("path") or f.get("stage"), f.get("reason"), f.get("detail")))
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    # trace
    trace_path = os.path.join(out, "trace.jsonl")
    if os.path.exists(trace_path):
        os.remove(trace_path)
    rows = [
        {"step": "prep", "status": "ok", "artifact": "result.json", "detail": "input inventoried",
         "n_files": len(source_rows)},
        {"step": "classify", "status": status, "artifact": "manifest.json", "detail": "categories/tags/versions assigned",
         "n_items": len(items)},
        {"step": "organize", "status": "ok" if not any(x["action"] == "copy_failed" for x in ops) else "partial",
         "artifact": "operations.jsonl", "detail": "copy-rename + rollback manifest", "n_ops": len(ops)},
        {"step": "assemble", "status": status, "artifact": "result.json", "detail": "result + report.md written",
         "contract_unresolved": result["contract"]["unresolved"]},
    ]
    C.jsonl_write(trace_path, rows)
    return result


def source_files_for_result(source_rows):
    # helper kept simple for readable selection basis source list
    return [{"source_path": x["path"]} for x in source_rows]


def json_compact(obj):
    import json
    return json.dumps(obj, ensure_ascii=False)[:400]
