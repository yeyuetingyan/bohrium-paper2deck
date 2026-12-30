#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for Skill scripts (stdlib only; deterministic JSON output)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

VERSION = "1.2-2026-12-30"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def read_text(path, limit=4_000_000):
    try:
        with open(path, "rb") as fh:
            data = fh.read(limit)
        return data.decode("utf-8-sig", errors="replace")
    except Exception:
        return ""


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")


def append_text(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def parse_ts(value):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        import datetime as dt
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d
    except Exception:
        m = re.match(r"^(\d{4})(?:[-/](\d{1,2}))?(?:[-/](\d{1,2}))?", s)
        if not m:
            return None
        try:
            import datetime as dt
            return dt.datetime(int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1),
                               tzinfo=dt.timezone.utc)
        except Exception:
            return None


def iso(d):
    if d is None:
        return None
    if isinstance(d, str):
        d = parse_ts(d)
    if d is None:
        return None
    try:
        return d.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return str(d)


def norm_doi(value):
    if not value:
        return None
    s = str(value).strip().lower()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s or None


def norm_arxiv(value):
    if not value:
        return None
    s = str(value).strip().lower()
    s = re.sub(r"^arxiv:\s*", "", s)
    s = re.sub(r"^https?://arxiv\.org/(abs|pdf)/", "", s)
    s = re.sub(r"\.pdf$", "", s)
    return s or None


def norm_title(value):
    if not value:
        return ""
    s = str(value).strip().lower()
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", s).strip()


def first_author(authors):
    if not authors:
        return ""
    if isinstance(authors, str):
        s = authors.strip()
        return s.split(";")[0].strip() if ";" in s else s.split(",")[0].strip()
    if isinstance(authors, list) and authors:
        a = authors[0]
        if isinstance(a, dict):
            return str(a.get("name") or a.get("full_name") or a.get("family") or "")
        return str(a).strip()
    return ""


def slug(value, maxlen=60):
    s = str(value or "").strip().lower()
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", s).strip("-")
    return s[:maxlen] or "untitled"


def case_id_of(case):
    if not isinstance(case, dict):
        case = {}
    return str(case.get("case_id") or case.get("caseId") or case.get("id") or "unknown-case")


def list_input_files(root):
    out = []
    if not os.path.isdir(root):
        return out
    for base, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            p = os.path.join(base, name)
            rel = os.path.relpath(p, root).replace("\\", "/")
            out.append((rel, p))
    return out


def declared_fields(case):
    if not isinstance(case, dict):
        return []
    oc = case.get("output_contract")
    names = []

    def add(x):
        if isinstance(x, str) and x.strip() and x.strip() not in names:
            names.append(x.strip())
        elif isinstance(x, dict):
            for k in ("name", "key", "field", "id"):
                if isinstance(x.get(k), str) and x[k].strip() and x[k].strip() not in names:
                    names.append(x[k].strip())

    def walk(x, depth=0):
        if depth > 4 or x is None:
            return
        if isinstance(x, str):
            add(x)
        elif isinstance(x, list):
            for it in x:
                walk(it, depth + 1)
        elif isinstance(x, dict):
            for k in ("required", "fields", "properties", "keys", "items"):
                if k in x:
                    walk(x[k], depth + 1)
            if "schema" in x:
                walk(x["schema"], depth + 1)
            if not any(k in x for k in ("required", "fields", "properties", "keys", "items", "schema")):
                for k in x:
                    add(k)

    walk(oc)
    return names


ALIASES = {
    "sources": ["sources", "source_files", "source_locators", "来源"],
    "source_files": ["source_files", "sources"],
    "uncertainty": ["uncertainty", "不确定性", "limits"],
    "change_records": ["change_records", "changes", "操作日志"],
    "summary": ["summary"],
    "status": ["status", "运行状态"],
    "case_id": ["case_id"],
    "items": ["items", "records", "files", "candidates", "new_items"],
    "files": ["files", "items", "records"],
    "records": ["records", "items"],
    "candidates": ["candidates", "items", "records"],
    "evidence": ["evidence", "evidence_matrix", "证据矩阵"],
    "evidence_matrix": ["evidence_matrix", "evidence", "证据矩阵"],
    "selection_basis": ["selection_basis"],
    "omissions": ["omissions"],
    "reproducible_basis": ["reproducible_basis"],
    "检索结果": ["检索结果"],
    "证据记录": ["证据记录"],
    "状态说明": ["状态说明"],
    "资料结果": ["资料结果"],
    "操作证据": ["操作证据"],
    "失败与恢复": ["失败与恢复"],
    "研究产物": ["研究产物"],
    "证据矩阵": ["证据矩阵"],
    "不确定性": ["不确定性"],
    "阅读/解析结果": ["阅读/解析结果", "阅读解析结果", "reading_result"],
    "证据与边界": ["证据与边界", "证据与边界说明"],
    "运行状态": ["运行状态"],
    "workorder_completion": ["workorder_completion", "工单完成情况"],
}


def mirror_contract(case, result, extra=None):
    fields = declared_fields(case)
    extra = extra if isinstance(extra, dict) else {}
    unresolved = []
    for f in fields:
        if f in result:
            if result.get(f) is None:
                unresolved.append(f)
            continue
        val = None
        found = False
        for cand in ALIASES.get(f, []) + [f]:
            if cand in result:
                val, found = result.get(cand), True
                break
            if cand in extra:
                val, found = extra.get(cand), True
                break
        result[f] = val if found else None
        if not found or val is None:
            unresolved.append(f)
    result["case_id"] = case_id_of(case)
    result["contract"] = {
        "declared_fields": fields,
        "unresolved": unresolved,
        "note": "declared fields mirrored verbatim; missing values stay null and are listed in unresolved",
    }
    result["contract_fields"] = {
        "declared": fields,
        "fields": {f: result.get(f) for f in fields},
        "resolved": [f for f in fields if f not in unresolved],
        "unresolved": unresolved,
        "note": "output_contract merge: every declared field is copied verbatim to the top level",
    }
    return result


def _norm_rel(p):
    s = str(p or "").replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def _perm_octal(path):
    try:
        mode = os.stat(path).st_mode & 0o777
    except Exception:
        mode = 0
    return "0o%03o" % mode


def build_manifest(input_dir, records=None):
    """Six-dimensional manifest for every input file: name/ext/size/dir_tier/perm_octal/sha256/dup_group/version_lineage."""
    files = list_input_files(input_dir)
    sha_map, size_map = {}, {}
    for rel, path in files:
        try:
            sha_map[rel] = sha256_file(path)
            size_map[rel] = os.path.getsize(path)
        except Exception:
            sha_map[rel] = None
            size_map[rel] = 0
    counts = {}
    for s in sha_map.values():
        if s:
            counts[s] = counts.get(s, 0) + 1
    dup_ids, n = {}, 0
    for s in sorted([k for k, v in counts.items() if v > 1]):
        n += 1
        dup_ids[s] = "D%03d" % n
    # Version lineage from record metadata (DOI / arXiv / title+year / title), plus optional explicit override.
    recs_by_rel, explicit_lineage = {}, {}
    for r in records or []:
        if not isinstance(r, dict):
            continue
        p = _norm_rel(r.get("path") or r.get("file") or r.get("filename") or r.get("source_file") or "")
        if p not in sha_map and p:
            bn = os.path.basename(p)
            match = [rel for rel in sha_map if os.path.basename(rel) == bn]
            if match:
                p = match[0]
        if not p:
            continue
        recs_by_rel.setdefault(p, []).append(r)
        if isinstance(r.get("version_lineage"), list):
            explicit_lineage[p] = sorted(set(str(x) for x in r["version_lineage"] if x))
    def _vkey(r):
        doi = norm_doi(r.get("doi"))
        if doi:
            return "doi:" + doi
        ar = norm_arxiv(r.get("arxiv_id") or r.get("arxiv"))
        if ar:
            return "arxiv:" + ar
        title = norm_title(r.get("title") or r.get("name") or "")
        year = str(r.get("year") or r.get("published_date") or "")[:4]
        if title and year:
            return "titleyear:%s|%s" % (title, year)
        if title:
            return "title:" + title
        return None
    groups = {}
    for rel, rs in recs_by_rel.items():
        for r in rs:
            k = _vkey(r)
            if k:
                groups.setdefault(k, set()).add(rel)
    lineage = {rel: [] for rel in sha_map}
    for k, rels in groups.items():
        rels = sorted(rels)
        if len(rels) > 1:
            for rel in rels:
                lineage[rel] = sorted(x for x in rels if x != rel)
    for rel, vals in explicit_lineage.items():
        lineage[rel] = vals
    entries = []
    for rel, path in files:
        parts = rel.split("/")
        s = sha_map.get(rel)
        entries.append({
            "name": os.path.basename(rel),
            "path": rel,
            "ext": os.path.splitext(rel)[1].lower(),
            "size": size_map.get(rel, 0),
            "dir_tier": len(parts),
            "perm_octal": _perm_octal(path),
            "sha256": s,
            "dup_group": dup_ids.get(s) if s else None,
            "version_lineage": lineage.get(rel, []),
            "readable": True,
        })
    summary = {
        "n_files": len(entries),
        "n_unique_sha": len({s for s in sha_map.values() if s}),
        "n_duplicate_groups": len(dup_ids),
        "n_version_groups": len({tuple(sorted([rel] + lineage.get(rel, []))) for rel in lineage if lineage.get(rel)}),
        "perm_octal_format": "0o%03o",
        "six_dimensions": ["name", "ext", "size", "dir_tier", "perm_octal", "sha256", "dup_group", "version_lineage"],
    }
    return {"files": entries, "entries": entries, "summary": summary,
            "input_sha256": {rel: sha_map.get(rel) for rel, _ in files},
            "note": "every input file carries six-dimensional manifest fields; sha256 recomputable from /input"}


def seal_digest(digest):
    """Attach a deterministic self-hash over the digest content (excluding the hash itself)."""
    tmp = dict(digest)
    tmp.pop("digest_sha256", None)
    digest["digest_sha256"] = sha256_text(json.dumps(tmp, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return digest


def write_answer(result, path, label="W5"):
    """Human-readable final reply derived verbatim from result.json (workorder item by item)."""
    result = result if isinstance(result, dict) else {}
    lines = ["# 最终答复（%s）" % label, "",
             "- case_id: %s" % result.get("case_id"),
             "- status: %s" % result.get("status"),
             "- script_version: %s" % VERSION, ""]
    summary = result.get("summary") or {}
    lines.append("- summary: " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
    lines += ["", "## 工单逐条回答", ""]
    rows = result.get("workorder_completion") or []
    if not rows:
        lines.append("- 本输入没有单独列出的工单要求（workorder_completion=[]）。")
    for r in rows:
        lines.append("- [%s] %s :: %s" % (r.get("id"), r.get("status"), r.get("requirement")))
        lines.append("  - verb: %s | object: %s" % (r.get("verb"), r.get("object")))
        lines.append("  - evidence: %s" % r.get("evidence"))
        lines.append("  - uncertainty: %s" % (r.get("uncertainty") or "无"))
    lines += ["", "## 主要产物与结论", ""]
    digest = result.get("corpus_digest") or {}
    if digest:
        lines.append("- corpus_digest: n_documents=%s, type_distribution=%s" % (
            digest.get("n_documents"), json.dumps(digest.get("type_distribution") or {}, ensure_ascii=False, sort_keys=True)))
    for key in ("资料结果", "研究产物", "证据矩阵", "阅读/解析结果", "证据与边界", "运行状态"):
        if isinstance(result.get(key), dict):
            lines.append("- %s: 已写入 result.json（%s）" % (key, ",".join(sorted(result[key].keys())[:8])))
    unc = result.get("uncertainty") if isinstance(result.get("uncertainty"), dict) else result.get("不确定性") or {}
    for lim in (unc.get("limitations") or [])[:5]:
        lines.append("- 边界: " + str(lim))
    text = "\n".join(lines) + "\n"
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return {"path": os.path.basename(path), "sha256": sha256_text(text),
            "bytes": len(text.encode("utf-8"))}


def verify_base(input_dir, out_dir):
    """Shared independent recomputation checks for verify_*.py (reads /input + output only)."""
    checks, issues = [], []

    def ck(name, cond, detail=None):
        checks.append({"check": name, "ok": bool(cond), "detail": "" if cond else str(detail)})
        if not cond:
            issues.append("%s:%s" % (name, detail))

    result = read_json(os.path.join(out_dir, "result.json"), default={}) or {}
    ck("result_exists", isinstance(result, dict) and bool(result), "result.json missing")
    manifest = read_json(os.path.join(out_dir, "manifest.json"), default={}) or {}
    files = manifest.get("files") if isinstance(manifest, dict) else []
    files = files if isinstance(files, list) else []
    ck("manifest_has_files", bool(files), "manifest files empty")
    req = ("name", "ext", "size", "dir_tier", "perm_octal", "sha256", "dup_group", "version_lineage")
    bad = [str(e.get("path")) for e in files if not isinstance(e, dict) or
           any(k not in e for k in req) or
           not re.match(r"^0o[0-7]{3}$", str(e.get("perm_octal") or ""))]
    ck("manifest_six_dimensions", not bad, bad[:5])
    mism = []
    for e in files:
        if not isinstance(e, dict):
            continue
        rel = _norm_rel(e.get("path"))
        fp = os.path.join(input_dir, *rel.split("/")) if rel else ""
        if not rel or not os.path.exists(fp):
            mism.append((rel, "missing_input"))
        elif sha256_file(fp) != e.get("sha256") or os.path.getsize(fp) != e.get("size"):
            mism.append((rel, "sha_or_size_mismatch"))
    ck("manifest_sha256_size_recomputed", not mism, mism[:5])
    digest = read_json(os.path.join(out_dir, "corpus_digest.json"), default={}) or {}
    ck("corpus_digest_file_valid", isinstance(digest, dict) and digest.get("n_documents") is not None,
       "corpus_digest.json invalid")
    rd = result.get("corpus_digest") if isinstance(result, dict) else None
    ck("result_corpus_digest_matches_file",
       isinstance(rd, dict) and isinstance(digest, dict) and rd.get("n_documents") == digest.get("n_documents") and
       rd.get("digest_sha256") == digest.get("digest_sha256"),
       {"result": (rd or {}).get("n_documents"), "file": digest.get("n_documents")})
    dh = digest.get("input_sha256") if isinstance(digest, dict) else {}
    dm = []
    for rel, h in (dh or {}).items():
        fp = os.path.join(input_dir, *str(rel).split("/"))
        if not os.path.exists(fp) or sha256_file(fp) != h:
            dm.append(rel)
    ck("corpus_digest_input_hashes_recomputed", not dm, dm[:5])
    dtmp = dict(digest) if isinstance(digest, dict) else {}
    claimed = dtmp.pop("digest_sha256", None)
    dcalc = sha256_text(json.dumps(dtmp, ensure_ascii=False, sort_keys=True, separators=(",", ":"))) if dtmp else None
    ck("corpus_digest_self_hash_recomputed", bool(claimed) and claimed == dcalc,
       {"claimed": claimed, "recomputed": dcalc})
    cf = result.get("contract_fields") if isinstance(result, dict) else {}
    declared = (cf or {}).get("declared") or []
    ck("contract_fields_summary_matches",
       isinstance(cf, dict) and all(result.get(f) == (cf.get("fields") or {}).get(f) for f in declared) and
       (cf.get("unresolved") or []) == ((result.get("contract") or {}).get("unresolved") or []),
       {"declared": declared})
    try:
        import workorder as W
        wo_issues = W.validate_completion(result, out_dir=out_dir)
    except Exception as exc:
        wo_issues = ["workorder_validator_error:%s" % exc]
    ck("workorder_evidence_anchors", not wo_issues, wo_issues)
    ans_path = os.path.join(out_dir, "answer.md")
    try:
        _af_probe = result.get("answer_file") if isinstance(result, dict) else None
        if isinstance(_af_probe, dict) and _af_probe.get("path"):
            _p = str(_af_probe["path"])
            ans_path = _p if os.path.isabs(_p) else os.path.join(out_dir, *_p.split("/"))
    except Exception:
        pass
    ans = read_text(ans_path) if os.path.exists(ans_path) else ""
    ck("answer_file_exists", bool(ans.strip()), "answer.md missing")
    ans_bad = []
    for r in (result.get("workorder_completion") or []):
        for k in ("id", "status", "evidence"):
            if str(r.get(k) or "") not in ans:
                ans_bad.append("%s:%s" % (r.get("id"), k))
    ck("answer_file_matches_workorder", not ans_bad, ans_bad[:8])
    af = result.get("answer_file") if isinstance(result, dict) else {}
    ck("answer_file_hash_matches",
       isinstance(af, dict) and af.get("sha256") == sha256_text(ans) if ans else bool(af),
       {"answer_file": af})
    return {"ok": not issues, "checks": checks, "issues": issues,
            "case_id": result.get("case_id") if isinstance(result, dict) else None,
            "n_manifest_files": len(files), "n_checks": len(checks)}


def jsonl_write(path, rows):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def jsonl_read(path):
    rows = []
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            rows.append(obj)
                    except Exception:
                        pass
    except Exception:
        pass
    return rows
