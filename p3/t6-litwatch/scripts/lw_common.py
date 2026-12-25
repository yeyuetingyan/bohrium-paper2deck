#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for latest-literature discovery and tracking (litwatch)."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys

VERSION = "1.0-2026-12-23"


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def read_text(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except Exception:
            continue
    return ""


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def sha256_text(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def norm_doi(v):
    s = str(v or "").strip().lower()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    return s or None


def norm_arxiv(v):
    s = str(v or "").strip().lower()
    s = re.sub(r"^https?://arxiv\.org/(?:abs|pdf)/", "", s)
    s = re.sub(r"^arxiv:\s*", "", s)
    s = re.sub(r"\.pdf$", "", s)
    m = re.match(r"^([a-z\-]+/\d{7}|\d{4}\.\d{4,5})(v\d+)?$", s)
    if m:
        return m.group(1) + (m.group(2) or "")
    return s or None


def norm_title(v):
    s = str(v or "").lower()
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip() or None


def first_author(v):
    if isinstance(v, list):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("family") or v.get("name") or v.get("literal") or ""
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(v or "").lower())
    return s or None


def parse_date(v):
    if not v:
        return None
    if isinstance(v, (int, float)):
        try:
            return dt.datetime.fromtimestamp(v, dt.timezone.utc)
        except Exception:
            return None
    s = str(v).strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)
    try:
        return dt.datetime(y, mo, d, tzinfo=dt.timezone.utc)
    except Exception:
        return None


def parse_ts(v):
    if not v:
        return None
    s = str(v).strip().replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(dt.timezone.utc)
    except Exception:
        return parse_date(v)


def iso(d):
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def iter_input_files(input_dir):
    out = []
    for dp, dn, fn in os.walk(input_dir):
        dn[:] = sorted(d for d in dn if d not in ("__pycache__", ".git"))
        for f in sorted(fn):
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, input_dir).replace("\\", "/")
            out.append((rel, p))
    return out


def flat_authors(v):
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                out.append(str(x.get("family") or x.get("name") or x.get("literal") or "").strip())
            else:
                out.append(str(x).strip())
        return [x for x in out if x]
    if isinstance(v, dict):
        return [str(v.get("family") or v.get("name") or v.get("literal") or "").strip()]
    return [x.strip() for x in re.split(r"[;,]", str(v or "")) if x.strip()]


def normalize_record(raw, source_file="", source_sha="", source_index=0):
    if not isinstance(raw, dict):
        return None
    g = lambda *names: next((raw.get(n) for n in names if raw.get(n) not in (None, "")), None)
    title = g("title", "Title", "article_title", "name")
    doi = norm_doi(g("doi", "DOI", "DOI_URL", "doi_url"))
    arxiv = norm_arxiv(g("arxiv_id", "arxiv", "arxivId", "arXiv", "eprint"))
    authors = flat_authors(g("authors", "author", "author_list", "creator", "AuthorList"))
    journal = g("journal", "container_title", "journal_title", "venue", "Journal", "source_title", "publisher")
    published = g("published_date", "published", "date", "issued", "publication_date", "first_published")
    updated = g("updated_date", "updated", "last_updated", "revised")
    imported = g("imported_at", "first_indexed_at", "indexed_at", "first_seen", "created", "added_at")
    status = str(g("status", "record_status", "type", "update_type") or "active").strip().lower()
    source_type = str(g("source_type", "source", "database", "provider") or "").strip().lower()
    version = str(g("version", "version_label", "edition") or "").strip() or None
    related_doi = norm_doi(g("related_doi", "preprint_of", "is_version_of", "relation_doi"))
    record_id = g("record_id", "id", "ID", "recordId", "work_id")
    if not record_id:
        record_id = "R%04d" % (source_index + 1)
    url = g("url", "link", "URL", "DOI_URL")
    abstract = g("abstract", "summary")
    if not any([title, doi, arxiv]):
        return None
    return {
        "record_id": str(record_id), "title": title, "doi": doi, "arxiv_id": arxiv,
        "authors": authors, "journal": journal,
        "published_date": iso(parse_ts(published)), "updated_date": iso(parse_ts(updated)),
        "imported_at": iso(parse_ts(imported)), "status": status or "active",
        "source_type": source_type or None, "version": version,
        "related_doi": related_doi, "url": url, "abstract": abstract,
        "_source_file": source_file, "_source_sha256": source_sha,
        "_source_index": source_index,
    }


def extract_records_from_obj(obj, source_file="", source_sha="", counter=None):
    if counter is None:
        counter = [0]
    rows = []
    if isinstance(obj, list):
        for item in obj:
            rows.extend(extract_records_from_obj(item, source_file, source_sha, counter))
        return rows
    if not isinstance(obj, dict):
        return rows
    lists = []
    for key in ("records", "items", "results", "works", "documents", "data"):
        if isinstance(obj.get(key), list):
            lists.append(obj[key])
    if isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
        lists.append(obj["message"]["items"])
    if isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
        lists.append(obj["resultList"]["result"])
    if lists:
        for lst in lists:
            for item in lst:
                rows.extend(extract_records_from_obj(item, source_file, source_sha, counter))
        return rows
    rec = normalize_record(obj, source_file, source_sha, counter[0])
    if rec:
        rows.append(rec)
        counter[0] += 1
    return rows


def parse_records_file(path, rel, sha):
    ext = os.path.splitext(path)[1].lower()
    text = read_text(path)
    out = []
    counter = [0]
    if ext in (".json",):
        try:
            obj = json.loads(text)
            if isinstance(obj, list):
                for item in obj:
                    out.extend(extract_records_from_obj(item, rel, sha, counter))
            else:
                out.extend(extract_records_from_obj(obj, rel, sha, counter))
        except Exception:
            pass
    elif ext in (".jsonl", ".ndjson"):
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.extend(extract_records_from_obj(json.loads(line), rel, sha, counter))
            except Exception:
                continue
    elif ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        try:
            for row in csv.DictReader(text.splitlines(), delimiter=delim):
                rec = normalize_record(row, rel, sha, counter[0])
                if rec:
                    out.append(rec)
                    counter[0] += 1
        except Exception:
            pass
    return out


def contract_field_names(case):
    """Extract field names declared by case.json output_contract (mirrors T1/T3 behavior)."""
    if not isinstance(case, dict):
        return [], None
    for key in ("output_contract", "result_contract", "expected_output",
                "output_fields", "contract"):
        v = case.get(key)
        if isinstance(v, dict):
            if isinstance(v.get("fields"), (dict, list)):
                v = v["fields"]
            elif isinstance(v.get("required"), list):
                return [str(x) for x in v["required"]], key
            else:
                return [str(k) for k in v.keys()], key
        if isinstance(v, list):
            out = []
            for item in v:
                if isinstance(item, str):
                    out.append(item)
                elif isinstance(item, dict):
                    for k in ("name", "field", "key", "id"):
                        if k in item:
                            out.append(str(item[k]))
                            break
            return out, key
    return [], None


def mirror_contract(case, result):
    """Ensure every declared output_contract field exists; alias to computed values, else null."""
    fields, where = contract_field_names(case)
    aliases = {
        "case_id": "case_id", "status": "status", "summary": "summary",
        "results": "new_items", "result": "new_items", "new_items": "new_items",
        "items": "new_items", "new_items_list": "new_items", "candidates": "works",
        "works": "works", "papers": "works", "updates": "updates",
        "retractions": "retractions", "corrections": "corrections",
        "alerts": "alerts", "notifications": "alerts", "suppressed": "suppressed",
        "delivery_record": "delivery_record", "snapshot_next": "snapshot_next",
        "snapshot": "snapshot_next", "source_snapshot": "source_snapshot",
        "sources": "source_files", "evidence": "sources", "provenance": "source_snapshot",
        "uncertainty": "uncertainty", "limitations": "uncertainty",
        "evidence_gaps": "evidence_gaps", "change_records": "change_records",
        "output_files": "output_files", "report": "report", "replay": "replay",
        "trace": "trace", "checks": "checks", "subscription": "subscription",
        "window": "window", "query": "query", "task": "task",
        "scoring_contract": "scoring_contract", "closed_loop": "closed_loop",
    }
    unresolved = []
    for f in fields:
        if f in result:
            continue
        target = aliases.get(str(f).lower())
        if target == "sources":
            result[f] = result.get("source_files") or result.get("sources") or []
        elif target and target in result:
            result[f] = result[target]
        else:
            result[f] = None
            unresolved.append(f)
    result["contract"] = {
        "declared_fields": fields, "contract_key": where, "unresolved": unresolved,
        "note": "declared fields mirrored from computed sections; unresolved not fabricated",
    }
    return result
