#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for Skill scripts (stdlib only; deterministic JSON output)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

VERSION = "1.1-2026-12-28"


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
    return result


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
