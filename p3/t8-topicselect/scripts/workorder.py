#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Workorder parser and local file-library repair helpers (stdlib only, deterministic).

The official task arrives as /input/task.md and/or /input/case.json with a workorder.
This module parses each requirement, performs the locally-supported library-repair
operations, writes evidence artifacts, and maps every requirement to done/partial/not_done.
It never invents missing metadata, deleted content, search results or external retrieval.
"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil

import common as C

VERSION = "1.2-2026-12-30"
STATUS_VALUES = ("done", "partial", "not_done")

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "by", "with", "from", "as", "at",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had", "its", "their", "our",
    "this", "that", "these", "those", "it", "they", "we", "you", "which", "who", "what", "when",
    "where", "why", "how", "under", "into", "over", "per", "than", "then", "not", "no", "can",
    "could", "may", "might", "should", "would", "does", "do", "did", "about", "between", "within",
}

VERB_TOKENS = [
    ("合并", "合并"), ("merge", "合并"), ("consolidate", "合并"), ("合并到", "合并"),
    ("去重", "去重"), ("deduplicate", "去重"), ("dedupe", "去重"),
    ("恢复", "恢复"), ("recover", "恢复"), ("restore", "恢复"),
    ("重建索引", "重建索引"), ("reindex", "重建索引"), ("rebuild", "重建"), ("重建", "重建"),
    ("索引", "建索引"), ("index", "建索引"),
    ("回答", "回答"), ("answer", "回答"), ("检索", "检索"), ("search", "检索"),
    ("查询", "检索"), ("query", "检索"), ("查找", "检索"), ("查找", "检索"),
    ("读取", "读取"), ("read", "读取"), ("读入", "读取"),
    ("记录", "记录"), ("record", "记录"), ("写进", "写入"), ("写入", "写入"), ("write", "写入"),
    ("保留", "保留"), ("preserve", "保留"), ("retain", "保留"),
    ("标注", "标注"), ("annotate", "标注"), ("分类", "分类"), ("classify", "分类"),
    ("打标签", "打标签"), ("tag", "打标签"), ("重命名", "重命名"), ("改名", "重命名"), ("rename", "重命名"),
    ("更新", "更新"), ("update", "更新"), ("修正", "修正"), ("correct", "修正"),
    ("补全", "补全"), ("补充", "补充"), ("整理", "整理"), ("organize", "整理"),
    ("修复", "修复"), ("repair", "修复"), ("fix", "修复"),
    ("比较", "比较"), ("compare", "比较"), ("评估", "评估"), ("evaluate", "评估"),
    ("assess", "评估"), ("识别", "识别"), ("identify", "识别"), ("判断", "判断"),
    ("运行", "运行"), ("run", "运行"), ("执行", "执行"), ("execute", "执行"),
    ("复现", "复现"), ("reproduce", "复现"), ("验证", "验证"), ("verify", "验证"),
    ("提取", "提取"), ("extract", "提取"), ("解析", "解析"), ("parse", "解析"),
    ("输出", "输出"), ("产出", "产出"), ("生成", "生成"), ("generate", "生成"),
    ("报告", "报告"), ("report", "报告"), ("检查", "检查"), ("check", "检查"),
]
VERB_TOKENS = sorted(VERB_TOKENS, key=lambda x: (-len(x[0]), x[0]))

CAP_ORDER = ("alias", "version_notes", "metadata", "query", "recovery", "classify", "topic", "repro")
LIB_CAPS = {"alias", "version_notes", "metadata", "query", "recovery", "classify"}
ARTIFACT_REF_WORDS = (
    "aliases.json", "alias_of", "别名", "version_notes.json", "version_notes", "版本备注",
    "queries.json", "queries", "recovery_log.json", "恢复日志", "删除日志", "index.json",
    "重建索引", "资料库", "file library", "library repair", "修复资料库",
)


def _lower(s):
    return str(s or "").strip().lower()


def _clean_requirement(s):
    text = str(s or "").strip()
    text = re.sub(r"^[\s\-*+>\u2022]+", "", text)
    text = re.sub(r"^(?:\d+[.)、]|[（(]\d+[)）]|[①②③④⑤⑥⑦⑧⑨⑩])\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _looks_like_id(s):
    return bool(re.match(r"^[A-Za-z][A-Za-z0-9_.:-]{0,40}$", str(s or "").strip()))


def _infer_verb_object(requirement):
    text = str(requirement or "")
    low = text.lower()
    best = None
    for token, canon in VERB_TOKENS:
        idx = low.find(token.lower())
        if idx < 0:
            continue
        if best is None or idx < best[0] or (idx == best[0] and len(token) > best[2]):
            best = (idx, canon, len(token), token)
    if best is None:
        return "", text[:80]
    idx, canon, tlen, _ = best
    tail = text[idx + tlen:]
    tail = re.split(r"[，。；;:\n]", tail, maxsplit=1)[0].strip()
    tail = re.sub(r"^(?:把|将|对|为|the|a|an|to)\s*", "", tail, flags=re.I).strip()
    if not tail:
        tail = text[:80]
    return canon, tail[:100]


def _capabilities(text, library_context=False):
    low = _lower(text)
    caps = set()
    alias = bool(re.search(r"(别名|alias_of|aliases?\.json|合并.*(?:主记录|条目)|主记录|canonical|merge duplicate|duplicate merge)", low))
    version = bool(re.search(r"(版本备注|行政|version_notes?|version note|administrative|修订备注|editor.*(?:何时|why|reason))", low))
    metadata = bool(re.search(r"(元数据|metadata|补全.*(?:年份|doi|作者)|修正.*(?:年份|doi|作者)|更新.*(?:年份|doi|作者))", low))
    query = bool(re.search(r"(检索|搜索|queries\.json|\bqueries?\b|\bquery\b|\bsearch\b|查找|回答问题|带来源定位|answer the question)", low))
    recovery = bool(re.search(r"(恢复|recover|restore|重建索引|reindex|rebuild index|repair library|修复资料库|删除|deleted|trash|removed|索引|\bindex\b)", low))
    classify = bool(re.search(r"(分类|classify|标签|\btags?\b|命名|rename|整理|organize|目录|去重|dedupe|duplicate)", low))
    topic = bool(re.search(r"(选题|创新|novelty|可行性|feasibility|研究空白|research gap|问题定义|problem definition|proposal)", low))
    repro = bool(re.search(r"(复现|reproduc|指标|metric|容差|tolerance|参数|parameter|candidate|attribution|归因|环境快照|environment snapshot)", low))
    if library_context:
        for name, flag in (("alias", alias), ("version_notes", version), ("metadata", metadata),
                           ("query", query), ("recovery", recovery), ("classify", classify)):
            if flag:
                caps.add(name)
    else:
        explicit_ref = any(w in low for w in ARTIFACT_REF_WORDS)
        # Without library inputs, only explicit artifact/verb combinations count as library work.
        if alias and (explicit_ref or "合并" in low or "merge" in low):
            caps.add("alias")
        if version and (explicit_ref or "version_notes" in low):
            caps.add("version_notes")
        if query and (explicit_ref or "queries.json" in low or "queries" in low):
            caps.add("query")
        if recovery and (explicit_ref or "恢复" in low or "recover" in low or "重建索引" in low):
            caps.add("recovery")
        if classify and (explicit_ref or "整理" in low or "修复资料库" in low):
            caps.add("classify")
        if metadata and (explicit_ref or "元数据" in low and any(v in low for v in ("补全", "修正", "更新", "读取", "写入"))):
            caps.add("metadata")
    if topic:
        caps.add("topic")
    if repro:
        caps.add("repro")
    return [c for c in CAP_ORDER if c in caps] or ["general"]


def _sentence_split(text):
    parts = re.split(r"(?<=[。.!?；;])\s+|\n+", str(text or ""))
    return [_clean_requirement(p) for p in parts if len(_clean_requirement(p)) >= 6]


def _task_section(task_text):
    lines = str(task_text or "").splitlines()
    start, end, level0 = 0, len(lines), 0
    heading_at = None
    heading_level = None
    for i, line in enumerate(lines):
        m = re.match(r"^\s*(#{1,6})\s*(.*?)\s*$", line)
        if m and re.search(r"(workorder|work order|工单|任务要求|本次任务|current task|requirements)", m.group(2), re.I):
            heading_at, heading_level = i, len(m.group(1))
            break
    if heading_at is not None:
        start = heading_at + 1
        for j in range(start, len(lines)):
            m = re.match(r"^\s*(#{1,6})\s+", lines[j])
            if m and len(m.group(1)) <= heading_level:
                end = j
                break
    return lines, start, end, level0


def _task_workorder_items(task_text, library_context=False):
    lines, start, end, _ = _task_section(task_text)
    candidates = []
    for lineno in range(start, end):
        raw = lines[lineno]
        m = re.match(r"^(\s*)(?:[-*+]|\d+[.)、]|[（(]\d+[)）]|[①②③④⑤⑥⑦⑧⑨⑩])\s+(.+?)\s*$", raw)
        if m:
            text = _clean_requirement(m.group(2))
            if len(text) >= 4:
                candidates.append((len(m.group(1).replace("\t", "  ")), text, lineno + 1))
        else:
            h = re.match(r"^\s*#{2,6}\s+(?:\d+[.)、]|第[一二三四五六七八九十\d]+[条项])\s*(.+?)\s*$", raw)
            if h:
                text = _clean_requirement(h.group(1))
                if len(text) >= 4:
                    candidates.append((0, text, lineno + 1))
    # Keep the outermost list level only (avoid nested sub-bullets becoming extra requirements).
    if candidates:
        min_indent = min(x[0] for x in candidates)
        candidates = [x for x in candidates if x[0] <= min_indent + 1]
    if not candidates:
        section_text = "\n".join(lines[start:end])
        for s in _sentence_split(section_text):
            if _capabilities(s, library_context) != ["general"] or re.search(
                    r"(读取|写入|记录|报告|整理|检查|输出|生成|保留|补全|标注|修复)", s):
                candidates.append((0, s, None))
    items = []
    seen = set()
    for indent, text, lineno in candidates:
        key = _lower(text)
        if key in seen:
            continue
        seen.add(key)
        verb, obj = _infer_verb_object(text)
        locator = "task.md#L%s" % lineno if lineno else "task.md"
        items.append({
            "id": "W%d" % (len(items) + 1), "requirement": text, "verb": verb, "object": obj,
            "capabilities": _capabilities(text, library_context), "source_locator": locator,
        })
    return items


def _items_from_value(value, locator, library_context=False, seen_obj=None):
    items = []
    if value is None:
        return items
    if isinstance(value, str):
        # numbered lines inside a string
        numbered = []
        for line in value.splitlines():
            m = re.match(r"^\s*(?:\d+[.)、]|[（(]\d+[)）]|[-*+])\s+(.+?)\s*$", line)
            if m:
                numbered.append(_clean_requirement(m.group(1)))
        chunks = numbered if numbered else _sentence_split(value)
        for chunk in chunks:
            if len(chunk) >= 4:
                verb, obj = _infer_verb_object(chunk)
                items.append({"requirement": chunk, "verb": verb, "object": obj,
                              "capabilities": _capabilities(chunk, library_context),
                              "source_locator": locator})
        return items
    if isinstance(value, list):
        for i, row in enumerate(value):
            loc = "%s[%d]" % (locator, i)
            if isinstance(row, dict):
                req = None
                for k in ("requirement", "text", "description", "instruction", "action", "statement",
                          "task", "title", "prompt", "request", "step"):
                    if isinstance(row.get(k), str) and row.get(k).strip():
                        req = row.get(k).strip()
                        break
                if not req:
                    continue
                verb = str(row.get("verb") or row.get("operation") or "").strip()
                obj = str(row.get("object") or row.get("target") or "").strip()
                if not verb or not obj:
                    v2, o2 = _infer_verb_object(req)
                    verb, obj = verb or v2, obj or o2
                raw_id = str(row.get("id") or row.get("workorder_id") or row.get("task_id") or
                             row.get("item_id") or "").strip()
                caps = _capabilities(req, library_context)
                explicit_cap = str(row.get("capability") or row.get("type") or "").strip().lower()
                if explicit_cap:
                    for c in CAP_ORDER:
                        if explicit_cap == c or explicit_cap == c.replace("_", " "):
                            if c not in caps:
                                caps.append(c)
                    caps = [c for c in CAP_ORDER if c in caps] or ["general"]
                items.append({"id": raw_id or None, "requirement": _clean_requirement(req),
                              "verb": verb, "object": obj, "capabilities": caps,
                              "source_locator": loc})
            elif isinstance(row, str):
                items.extend(_items_from_value(row, loc, library_context))
            elif isinstance(row, dict) and isinstance(row.get("items"), list):
                items.extend(_items_from_value(row.get("items"), loc, library_context))
        return items
    if isinstance(value, dict):
        for key in ("items", "requirements", "tasks", "steps", "orders", "entries", "workorders"):
            if key in value:
                items.extend(_items_from_value(value.get(key), locator + "#" + key, library_context))
                if items:
                    return items
        has_req = any(isinstance(value.get(k), str) and value.get(k).strip()
                      for k in ("requirement", "text", "description", "instruction", "action", "statement", "task"))
        if has_req:
            return _items_from_value([value], locator, library_context)
        # mapping id -> requirement/dict
        structural = {"title", "scope", "source", "requirements_ref", "note", "notes", "description",
                      "summary", "version", "id", "kind", "type"}
        for k in sorted(value.keys()):
            if str(k).strip().lower() in structural:
                continue
            v = value[k]
            if isinstance(v, str) and len(v.strip()) >= 4 and (_looks_like_id(k) or str(k).strip().isdigit()):
                items.append({"id": str(k).strip() if _looks_like_id(k) else None,
                              "requirement": _clean_requirement(v),
                              "verb": _infer_verb_object(v)[0], "object": _infer_verb_object(v)[1],
                              "capabilities": _capabilities(v, library_context),
                              "source_locator": "%s#%s" % (locator, k)})
            elif isinstance(v, (dict, list)):
                sub = _items_from_value(v, "%s#%s" % (locator, k), library_context)
                for s in sub:
                    if not s.get("id"):
                        s["id"] = k if _looks_like_id(k) else None
                items.extend(sub)
    return items


def parse_workorder(case, task_text, library_context=False):
    """Parse workorder items from case.json first, then task.md."""
    items = []
    source = None
    if isinstance(case, dict):
        for key in ("workorder", "work_order", "workorder_items", "work_order_items"):
            if key in case:
                items = _items_from_value(case.get(key), "case.json#" + key, library_context)
                if items:
                    source = "case.json#" + key
                    break
    if not items:
        items = _task_workorder_items(task_text, library_context)
        if items:
            source = "task.md"
    # stable ids + verb/object defaults + de-dup
    out = []
    seen = set()
    for it in items:
        req = _clean_requirement(it.get("requirement"))
        if not req or _lower(req) in seen:
            continue
        seen.add(_lower(req))
        verb, obj = it.get("verb") or "", it.get("object") or ""
        if not verb or not obj:
            v2, o2 = _infer_verb_object(req)
            verb, obj = verb or v2, obj or o2
        out.append({
            "id": str(it.get("id") or "W%d" % (len(out) + 1)),
            "requirement": req,
            "verb": verb,
            "object": obj,
            "capabilities": it.get("capabilities") or _capabilities(req, library_context),
            "source_locator": it.get("source_locator") or (source or "unknown"),
        })
    if not out and task_text:
        # Last resort: one explicit requirement from the first substantive sentence.
        for s in _sentence_split(task_text):
            if len(s) >= 8:
                verb, obj = _infer_verb_object(s)
                out.append({"id": "W01", "requirement": s, "verb": verb, "object": obj,
                            "capabilities": _capabilities(s, library_context),
                            "source_locator": "task.md#first_sentence"})
                source = "task.md"
                break
    return {"source": source, "n_items": len(out), "items": out,
            "note": "workorder items parsed verbatim; every item must end with done/partial/not_done and an evidence pointer"}


def is_workorder_control(rel):
    base = os.path.basename(str(rel or "")).lower()
    rel2 = str(rel or "").replace("\\", "/").lower()
    exact = {"aliases.json", "alias.json", "alias_map.json", "version_notes.json",
             "administrative_notes.json", "queries.json", "questions.json",
             "metadata_corrections.json", "metadata_updates.json"}
    if base in exact:
        return True
    if re.match(r"^(aliases|alias_map|version_notes|administrative_notes|queries|questions)\.(jsonl|ndjson|csv|tsv|ya?ml)$", base):
        return True
    if re.match(r"^(recover|recovery|deleted|deletion|delete|trash|removed|recycle|restore).*\.(json|jsonl|ndjson|csv|tsv|ya?ml)$", base):
        return True
    if rel2.startswith("environment/") and base in ("resources.yaml", "resources.yml"):
        return True
    return False


def library_inputs_present(input_dir):
    for rel, _p in C.list_input_files(input_dir):
        if is_workorder_control(rel):
            return True
        if rel.replace("\\", "/").lower().startswith("metadata/"):
            return True
    return False


def _read_text_lossy(path, limit=4000000):
    try:
        with open(path, "rb") as fh:
            data = fh.read(limit)
    except Exception:
        return "", False, 0
    if b"\x00" in data[:4096]:
        return data.decode("utf-8", errors="replace"), True, len(data)
    try:
        text = data.decode("utf-8-sig")
        bad = False
    except Exception:
        text = data.decode("utf-8-sig", errors="replace")
        bad = text.count("\ufffd") > max(1, len(text) // 20)
    return text, bad, len(data)


def assess_file(path, rel):
    """Return content status (present/empty/corrupt) with honest text decoding."""
    ext = os.path.splitext(rel)[1].lower()
    text, bad, size = _read_text_lossy(path)
    status = "present"
    reason = None
    if size == 0:
        status, reason = "empty", "empty_file"
    elif ext == ".pdf":
        try:
            with open(path, "rb") as fh:
                head = fh.read(8)
        except Exception:
            head = b""
        if head.lstrip().startswith(b"%PDF"):
            status, reason = "present", None
        else:
            status, reason = "corrupt", "invalid_pdf_header"
        if bad and status == "present":
            # binary PDFs may contain NULs; header validity is the deciding check for PDFs
            text = C.read_text(path) if ext == ".pdf" else text
    elif bad:
        status, reason = "corrupt", "undecodable_or_binary_content"
    elif ext == ".json":
        try:
            json.loads(C.read_text(path))
        except Exception:
            status, reason = "corrupt", "invalid_json"
    elif ext in (".jsonl", ".ndjson"):
        try:
            for line in C.read_text(path).splitlines():
                if line.strip():
                    json.loads(line)
        except Exception:
            status, reason = "corrupt", "invalid_jsonl"
    return {"content_status": status, "failure_reason": reason, "text": text,
            "bytes": size, "sha256": C.sha256_file(path) if os.path.exists(path) else None}


def _rows_from_any(path):
    """Best-effort rows from json/jsonl/csv/tsv/yaml (stdlib only)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        obj = C.read_json(path, default=None)
        if isinstance(obj, list):
            return [x for x in obj if isinstance(x, dict)]
        if isinstance(obj, dict):
            for key in ("records", "items", "documents", "files", "papers", "works", "library",
                        "metadata", "entries", "rows", "data"):
                if isinstance(obj.get(key), list):
                    return [x for x in obj[key] if isinstance(x, dict)]
            return []
        return []
    if ext in (".jsonl", ".ndjson"):
        return C.jsonl_read(path)
    if ext in (".csv", ".tsv"):
        rows = []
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
    if ext in (".yaml", ".yml"):
        return _simple_yaml_rows(C.read_text(path))
    return []


def _simple_yaml_rows(text):
    rows, cur = [], None
    for raw in str(text or "").splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue
        if re.match(r"^\s*-\s+", line):
            if cur:
                rows.append(cur)
            cur = {}
            line = re.sub(r"^\s*-\s+", "", line)
        if cur is not None and ":" in line:
            k, v = line.split(":", 1)
            k, v = k.strip(), v.strip()
            if not k:
                continue
            if v.startswith("[") or v.startswith("{"):
                try:
                    cur[k] = json.loads(v)
                except Exception:
                    cur[k] = v
            elif v == "":
                cur[k] = ""
            else:
                cur[k] = v.strip("'\"")
    if cur:
        rows.append(cur)
    return rows


def _docs_dirs(input_dir):
    dirs = set()
    for base, dnames, _names in os.walk(input_dir):
        for d in dnames:
            if d.lower() in ("files", "documents", "docs", "papers", "attachments", "library"):
                rel = os.path.relpath(os.path.join(base, d), input_dir).replace("\\", "/")
                dirs.add(rel)
    return sorted(dirs)


def _is_doc_file(rel, doc_dirs):
    rel2 = rel.replace("\\", "/")
    low = rel2.lower()
    if is_workorder_control(rel2):
        return False
    if low.startswith("environment/") or low in ("case.json", "task.md", "task.txt", "requirement.md",
                                                 "instructions.md", "subscription.json"):
        return False
    if low.startswith("metadata/") or "/metadata/" in low:
        return False
    if doc_dirs:
        return any(low == d.lower() or low.startswith(d.lower() + "/") for d in doc_dirs)
    return True


def _metadata_paths(input_dir):
    out = []
    for base, dirs, names in os.walk(input_dir):
        dirs.sort()
        for nm in sorted(names):
            rel = os.path.relpath(os.path.join(base, nm), input_dir).replace("\\", "/")
            low = rel.lower()
            base_low = nm.lower()
            if low.startswith("metadata/") and os.path.splitext(base_low)[1] in (".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".yaml", ".yml"):
                out.append((rel, os.path.join(base, nm)))
    for nm in ("metadata.json", "catalog.json", "documents.json", "library.json", "records.json"):
        p = os.path.join(input_dir, nm)
        if os.path.exists(p) and not any(r == nm for r, _ in out):
            out.append((nm, p))
    return out


def _metadata_rows_from_obj(obj):
    rows = []
    if isinstance(obj, list):
        for x in obj:
            if isinstance(x, dict):
                rows.append(dict(x))
    elif isinstance(obj, dict):
        for key in ("records", "items", "documents", "files", "papers", "works", "library", "metadata", "entries"):
            if isinstance(obj.get(key), list):
                for x in obj[key]:
                    if isinstance(x, dict):
                        rows.append(dict(x))
                break
        else:
            if any(k in obj for k in ("id", "record_id", "title", "path", "filename", "file", "doi")):
                rows.append(dict(obj))
            else:
                for k in sorted(obj.keys()):
                    v = obj[k]
                    if isinstance(v, dict):
                        rr = dict(v)
                        rr.setdefault("id", k)
                        rows.append(rr)
    return rows


def _norm_authors(v):
    if not v:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in re.split(r"[;，,]", str(v)) if x.strip()]


def _first_author(authors):
    if not authors:
        return ""
    a = authors[0]
    if isinstance(a, dict):
        return str(a.get("name") or a.get("full_name") or a.get("family") or "")
    return str(a).strip()


def _infer_category(row, text=""):
    explicit = str(row.get("category") or row.get("type") or row.get("document_type") or "").strip()
    if explicit:
        return explicit
    low = " ".join(str(row.get(k) or "") for k in ("title", "abstract", "journal", "source_type", "status")) + " " + str(text or "")[:3000]
    low = low.lower()
    doi, arxiv = C.norm_doi(row.get("doi")), C.norm_arxiv(row.get("arxiv_id") or row.get("arxiv"))
    if "preprint" in low or "预印" in low or (arxiv and not doi):
        return "预印本"
    if any(k in low for k in ("supplementary", "supplement", "supporting information", "补充材料")):
        return "补充材料"
    if any(k in low for k in ("thesis", "dissertation", "学位论文")):
        return "学位论文"
    if any(k in low for k in ("review", "survey", "综述")):
        return "综述"
    if any(k in low for k in ("conference", "proceedings", "会议")):
        return "会议论文"
    if any(k in low for k in ("dataset", "data set", "数据集")) and str(row.get("source_type") or "").lower() in ("dataset", "data", ""):
        return "数据集"
    if doi or row.get("journal") or row.get("venue"):
        return "期刊论文"
    return "其他资料"


def _infer_tags(row, text=""):
    tags = []
    explicit = row.get("tags") or row.get("keywords")
    if isinstance(explicit, str):
        explicit = re.split(r"[,;，；]", explicit)
    if isinstance(explicit, list):
        for t in explicit:
            t = str(t).strip()
            if t and t not in tags:
                tags.append(t)
    low = (str(row.get("title") or "") + " " + str(row.get("abstract") or "") + " " + str(text or "")[:2000]).lower()
    vocab = {
        "方法": ["method", "algorithm", "model", "方法", "模型", "算法"],
        "材料": ["material", "catalyst", "perovskite", "材料", "催化", "钙钛矿"],
        "研究对象": ["protein", "cell", "dataset", "population", "蛋白", "细胞", "人群"],
        "综述": ["review", "survey", "综述"],
        "实验": ["experiment", "assay", "measurement", "实验", "测量"],
    }
    for tag, kws in vocab.items():
        if any(k in low for k in kws) and tag not in tags:
            tags.append(tag)
    return tags[:8]


def _missing_fields(rec):
    miss = []
    if not rec.get("title"):
        miss.append("title")
    if not rec.get("authors"):
        miss.append("authors")
    if not rec.get("year"):
        miss.append("year")
    if not rec.get("journal") and not rec.get("doi") and not rec.get("arxiv_id"):
        miss.append("journal_or_identifier")
    return miss


def _build_records(input_dir, doc_dirs):
    records = []
    by_id = {}
    by_path = {}
    by_basename = {}

    def add_record(rec, overwrite=False):
        rid = str(rec.get("record_id") or rec.get("id") or "").strip()
        if not rid:
            stem = os.path.splitext(os.path.basename(rec.get("path") or rec.get("filename") or ""))[0]
            rid = stem or "M%03d" % (len(records) + 1)
        rid = re.sub(r"[^A-Za-z0-9_.:-]+", "_", rid)[:80] or "M%03d" % (len(records) + 1)
        base = rid
        n = 2
        while rid in by_id and by_id[rid] is not rec:
            rid = "%s_%d" % (base, n)
            n += 1
        rec["record_id"] = rid
        if rid in by_id:
            old = by_id[rid]
            for k, v in rec.items():
                if k not in old or old.get(k) in (None, "", []):
                    old[k] = v
            return old
        rec.setdefault("source_locators", [])
        records.append(rec)
        by_id[rid] = rec
        p = str(rec.get("path") or rec.get("filename") or "").replace("\\", "/")
        if p:
            by_path[p] = rec
            by_basename.setdefault(os.path.basename(p), rec)
        return rec

    # metadata records first (ids are the merge targets)
    for rel, path in _metadata_paths(input_dir):
        obj = C.read_json(path, default=None) if os.path.splitext(path)[1].lower() == ".json" else None
        rows = _metadata_rows_from_obj(obj) if obj is not None else _rows_from_any(path)
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            rid = row.get("id") or row.get("record_id") or row.get("doc_id") or row.get("item_id")
            p = row.get("path") or row.get("file") or row.get("filename") or row.get("source_path")
            rec = {
                "id": str(rid) if rid else None, "record_id": str(rid) if rid else None,
                "title": str(row.get("title") or row.get("name") or "").strip(),
                "authors": _norm_authors(row.get("authors") or row.get("author")),
                "year": str(row.get("year") or str(row.get("published_date") or row.get("date") or "")[:4]) or None,
                "journal": row.get("journal") or row.get("venue"),
                "doi": C.norm_doi(row.get("doi")), "arxiv_id": C.norm_arxiv(row.get("arxiv_id") or row.get("arxiv")),
                "abstract": str(row.get("abstract") or ""), "path": str(p).replace("\\", "/") if p else None,
                "category": str(row.get("category") or row.get("type") or "").strip() or None,
                "tags": row.get("tags") or row.get("keywords") or [],
                "source_type": row.get("source_type") or row.get("status"),
                "metadata_source": rel, "metadata_row": i + 1,
                "source_locators": ["%s#row%d" % (rel, i + 1)],
            }
            for k in ("version", "published_date", "notes", "correction_basis"):
                if k in row:
                    rec[k] = row[k]
            add_record(rec)

    # physical files
    file_rows = []
    for rel, path in C.list_input_files(input_dir):
        if not _is_doc_file(rel, doc_dirs):
            continue
        info = assess_file(path, rel)
        file_rows.append((rel, info))
        rec = by_path.get(rel) or by_basename.get(os.path.basename(rel))
        if rec is None:
            rec = add_record({"record_id": None, "title": "", "authors": [], "path": rel,
                              "source_locators": [rel]})
            if rec.get("record_id") in by_path:
                pass
        rec["path"] = rel
        rec["file_status"] = info["content_status"]
        rec["sha256"] = info["sha256"]
        rec["bytes"] = info["bytes"]
        rec["content"] = info["text"]
        rec["failure_reason"] = info["failure_reason"]
        rec["file_source"] = "files"
        if not rec.get("title"):
            rec["title"] = os.path.splitext(os.path.basename(rel))[0].replace("_", " ").replace("-", " ")
        by_path[rel] = rec
        by_basename.setdefault(os.path.basename(rel), rec)
        if info["failure_reason"]:
            rec.setdefault("file_failures", []).append(info["failure_reason"])

    # metadata records without files remain missing (honest)
    for rec in records:
        if rec.get("file_status") in (None, ""):
            if not rec.get("path"):
                # try to use title as pseudo-name only for display; no file is fabricated
                rec["path"] = None
            rec["file_status"] = "missing"
            rec["sha256"] = None
            rec["bytes"] = None
    # final normalization
    for rec in records:
        rec["title"] = str(rec.get("title") or "").strip()
        rec["authors"] = _norm_authors(rec.get("authors"))
        rec["first_author"] = _first_author(rec["authors"])
        rec["category"] = _infer_category(rec, rec.get("content") or "")
        rec["tags"] = _infer_tags(rec, rec.get("content") or "")
        rec["missing_fields"] = _missing_fields(rec)
        rec["aliases"] = list(rec.get("aliases") or [])
        rec["alias_of"] = rec.get("alias_of")
        rec["version_notes"] = list(rec.get("version_notes") or [])
        rec["notes"] = list(rec.get("notes") or [])
        rec["source_locators"] = sorted(set(rec.get("source_locators") or []))
        rec.setdefault("content", "")
    records.sort(key=lambda r: r["record_id"])
    return records, by_id, by_path, file_rows


def _resolve_record_id(value, records, by_path, by_basename):
    s = str(value or "").strip()
    if not s:
        return None
    for r in records:
        if r["record_id"] == s:
            return r["record_id"]
    p = s.replace("\\", "/")
    if p in by_path:
        return by_path[p]["record_id"]
    if os.path.basename(p) in by_basename:
        return by_basename[os.path.basename(p)]["record_id"]
    low = _lower(C.norm_title(s))
    for r in records:
        if low and low == _lower(C.norm_title(r.get("title"))):
            return r["record_id"]
    return None


def _alias_entries(obj, locator):
    out = []
    if obj is None:
        return out
    if isinstance(obj, str):
        s = obj.strip()
        for sep in ("->", "=>", "=", "→"):
            if sep in s:
                a, b = s.split(sep, 1)
                out.append({"alias": a.strip(), "target": b.strip(), "source_locator": locator})
                break
        return out
    if isinstance(obj, list):
        for i, row in enumerate(obj):
            loc = "%s#%d" % (locator, i + 1)
            if isinstance(row, str):
                out.extend(_alias_entries(row, loc))
            elif isinstance(row, dict):
                alias = row.get("alias") or row.get("alias_name") or row.get("old_name") or row.get("name") or row.get("from")
                target = (row.get("alias_of") or row.get("target") or row.get("main") or row.get("main_id") or
                          row.get("canonical") or row.get("to") or row.get("record_id") or row.get("id"))
                if alias and target:
                    out.append({"alias": str(alias).strip(), "target": str(target).strip(),
                                "source_locator": loc, "raw": row})
        return out
    if isinstance(obj, dict):
        for key in ("aliases", "alias_map", "mapping", "entries", "items", "aliases_list"):
            if key in obj and isinstance(obj[key], (list, dict, str)):
                out.extend(_alias_entries(obj[key], locator + "#" + key))
        keys = [k for k in obj.keys() if k not in ("aliases", "alias_map", "mapping", "entries", "items",
                                                   "aliases_list", "note", "notes", "source", "description")]
        for k in sorted(keys):
            v = obj[k]
            if isinstance(v, str):
                out.append({"alias": str(k), "target": v.strip(), "source_locator": "%s#%s" % (locator, k)})
            elif isinstance(v, dict):
                target = (v.get("alias_of") or v.get("target") or v.get("main") or v.get("main_id") or
                          v.get("canonical") or v.get("to") or v.get("record_id") or v.get("id"))
                if target:
                    out.append({"alias": str(k), "target": str(target).strip(),
                                "source_locator": "%s#%s" % (locator, k), "raw": v})
    return out


def _load_alias_inputs(input_dir):
    entries, sources = [], []
    for rel, path in C.list_input_files(input_dir):
        base = os.path.basename(rel).lower()
        if not (base in ("aliases.json", "alias.json", "alias_map.json") or
                re.match(r"^(aliases|alias_map)\.(jsonl|ndjson|csv|tsv|ya?ml)$", base) or
                rel.replace("\\", "/").lower().startswith("aliases/")):
            continue
        try:
            sha = C.sha256_file(path)
        except Exception:
            sha = None
        sources.append({"path": rel, "sha256": sha})
        ext = os.path.splitext(rel)[1].lower()
        if ext == ".json":
            obj = C.read_json(path, default=None)
            entries.extend(_alias_entries(obj, rel))
        elif ext in (".jsonl", ".ndjson"):
            for i, row in enumerate(C.jsonl_read(path)):
                entries.extend(_alias_entries(row, "%s#%d" % (rel, i + 1)))
        elif ext in (".csv", ".tsv", ".yaml", ".yml"):
            rows = _rows_from_any(path)
            entries.extend(_alias_entries(rows, rel))
    # normalize and make ids
    out = []
    for i, e in enumerate(entries):
        alias = str(e.get("alias") or "").strip()
        target = str(e.get("target") or "").strip()
        if not alias or not target:
            continue
        out.append({"alias_id": "A%03d" % (len(out) + 1), "alias": alias, "alias_of": target,
                    "source_locator": e.get("source_locator") or "aliases.json"})
    return out, sources


def _load_version_note_inputs(input_dir):
    rows, sources = [], []
    for rel, path in C.list_input_files(input_dir):
        base = os.path.basename(rel).lower()
        if not (base in ("version_notes.json", "administrative_notes.json") or
                re.match(r"^(version_notes|administrative_notes)\.(jsonl|ndjson|csv|tsv|ya?ml)$", base) or
                rel.replace("\\", "/").lower().startswith("version_notes/")):
            continue
        try:
            sha = C.sha256_file(path)
        except Exception:
            sha = None
        sources.append({"path": rel, "sha256": sha})
        ext = os.path.splitext(rel)[1].lower()
        obj = None
        if ext == ".json":
            obj = C.read_json(path, default=None)
        elif ext in (".jsonl", ".ndjson"):
            obj = C.jsonl_read(path)
        elif ext in (".csv", ".tsv", ".yaml", ".yml"):
            obj = _rows_from_any(path)
        if obj is None:
            continue
        if isinstance(obj, list):
            for i, r in enumerate(obj):
                if isinstance(r, dict):
                    rows.append((r, "%s#row%d" % (rel, i + 1), None))
                elif isinstance(r, str) and r.strip():
                    rows.append(({"note": r.strip()}, "%s#row%d" % (rel, i + 1), None))
        elif isinstance(obj, dict):
            for key in ("notes", "version_notes", "items", "records", "entries"):
                if isinstance(obj.get(key), list):
                    for i, r in enumerate(obj[key]):
                        if isinstance(r, dict):
                            rows.append((r, "%s#%s[%d]" % (rel, key, i + 1), None))
                        elif isinstance(r, str) and r.strip():
                            rows.append(({"note": r.strip()}, "%s#%s[%d]" % (rel, key, i + 1), None))
                    break
            else:
                if any(k in obj for k in ("record_id", "doc_id", "editor", "edited_by", "at", "reason", "note", "comment")):
                    rows.append((obj, "%s#row1" % rel, None))
                else:
                    for rid in sorted(obj.keys()):
                        v = obj[rid]
                        if isinstance(v, dict):
                            rows.append((v, "%s#%s" % (rel, rid), rid))
                        elif isinstance(v, list):
                            for i, r in enumerate(v):
                                if isinstance(r, dict):
                                    rows.append((r, "%s#%s[%d]" % (rel, rid, i + 1), rid))
                                elif isinstance(r, str) and r.strip():
                                    rows.append(({"note": r.strip()}, "%s#%s[%d]" % (rel, rid, i + 1), rid))
                        elif isinstance(v, str) and v.strip():
                            rows.append(({"note": v.strip()}, "%s#%s" % (rel, rid), rid))
    return rows, sources


def _load_query_inputs(input_dir):
    queries, sources = [], []
    for rel, path in C.list_input_files(input_dir):
        base = os.path.basename(rel).lower()
        if not (base in ("queries.json", "questions.json") or
                re.match(r"^(queries|questions)\.(jsonl|ndjson|csv|tsv|ya?ml)$", base)):
            continue
        try:
            sha = C.sha256_file(path)
        except Exception:
            sha = None
        sources.append({"path": rel, "sha256": sha})
        if rel.lower().endswith(".json"):
            obj = C.read_json(path, default=None)
        elif rel.lower().endswith((".jsonl", ".ndjson")):
            obj = C.jsonl_read(path)
        else:
            obj = _rows_from_any(path)
        if obj is None:
            continue
        raw = []
        if isinstance(obj, list):
            raw = obj
        elif isinstance(obj, dict):
            for key in ("queries", "questions", "items", "entries"):
                if isinstance(obj.get(key), list):
                    raw = obj[key]
                    break
            else:
                for qid in sorted(obj.keys()):
                    v = obj[qid]
                    if isinstance(v, str):
                        raw.append({"id": qid, "question": v})
                    elif isinstance(v, dict):
                        rr = dict(v)
                        rr.setdefault("id", qid)
                        raw.append(rr)
        for i, row in enumerate(raw):
            if isinstance(row, str):
                qid, qtext = "Q%02d" % (len(queries) + 1), row
            elif isinstance(row, dict):
                qid = str(row.get("id") or row.get("query_id") or row.get("qid") or
                          "Q%02d" % (len(queries) + 1))
                qtext = str(row.get("question") or row.get("query") or row.get("text") or row.get("q") or "").strip()
            else:
                continue
            if qtext:
                queries.append({"query_id": qid, "question": qtext, "source_locator": "%s#%s" % (rel, qid)})
    return queries, sources


def _is_recovery_file(rel):
    base = os.path.basename(rel).lower()
    return bool(re.match(r"^(recover|recovery|deleted|deletion|delete|trash|removed|recycle|restore).*\.(json|jsonl|ndjson|csv|tsv|ya?ml)$", base))


def _load_recovery_entries(input_dir):
    entries, sources = [], []
    for rel, path in C.list_input_files(input_dir):
        if _is_recovery_file(rel):
            try:
                sha = C.sha256_file(path)
            except Exception:
                sha = None
            sources.append({"path": rel, "sha256": sha})
            if rel.lower().endswith(".json"):
                obj = C.read_json(path, default=None)
            elif rel.lower().endswith((".jsonl", ".ndjson")):
                obj = C.jsonl_read(path)
            else:
                obj = _rows_from_any(path)
            rows = []
            if isinstance(obj, list):
                rows = obj
            elif isinstance(obj, dict):
                for key in ("entries", "deleted", "deleted_files", "records", "items", "files", "log"):
                    if isinstance(obj.get(key), list):
                        rows = obj[key]
                        break
                else:
                    if any(k in obj for k in ("path", "file", "filename", "content", "deleted_at")):
                        rows = [obj]
            for i, row in enumerate(rows):
                if not isinstance(row, dict):
                    continue
                action = _lower(row.get("action") or row.get("operation") or row.get("status") or row.get("state"))
                flag = row.get("deleted") is True or action in ("delete", "deleted", "remove", "removed", "trash", "trashed")
                if not flag and not ("deleted_at" in row or "recovery" in os.path.basename(rel).lower()
                                      or "delet" in os.path.basename(rel).lower()
                                      or "trash" in os.path.basename(rel).lower()
                                      or "remov" in os.path.basename(rel).lower()):
                    continue
                if action in ("create", "created", "add", "added", "update", "updated", "read"):
                    continue
                entries.append({"raw": row, "source_locator": "%s#row%d" % (rel, i + 1)})
    # files physically named *.deleted / *.trash / *.removed are also recovery candidates
    for rel, path in C.list_input_files(input_dir):
        base = os.path.basename(rel)
        if re.search(r"\.(deleted|trash|removed|bak)$", base, re.I):
            entries.append({"raw": {"path": re.sub(r"\.(deleted|trash|removed|bak)$", "", rel, flags=re.I),
                                    "backup_path": rel, "reason": "suffix_marked_deleted"},
                            "source_locator": rel})
    out = []
    for i, e in enumerate(entries):
        raw = e["raw"]
        p = raw.get("path") or raw.get("file") or raw.get("filename") or raw.get("original_path") or raw.get("name")
        rid = raw.get("record_id") or raw.get("doc_id") or raw.get("item_id") or raw.get("id")
        content = raw.get("content")
        if content is None:
            content = raw.get("text")
        if content is None:
            content = raw.get("body")
        if content is None:
            content = raw.get("snapshot")
        backup = raw.get("backup_path") or raw.get("backup") or raw.get("source_file") or raw.get("copy_from")
        out.append({"recovery_id": "REC%03d" % (len(out) + 1),
                    "raw": raw, "record_id": str(rid) if rid else None,
                    "original_path": str(p).replace("\\", "/") if p else None,
                    "content": content if isinstance(content, str) else (json.dumps(content, ensure_ascii=False) if content is not None else None),
                    "backup_path": str(backup).replace("\\", "/") if backup else None,
                    "deleted_at": raw.get("deleted_at") or raw.get("at") or raw.get("date"),
                    "reason": raw.get("reason") or raw.get("why") or raw.get("note"),
                    "source_locator": e["source_locator"]})
    # sort deterministically, then renumber
    out.sort(key=lambda x: (x.get("record_id") or "", x.get("original_path") or "", x.get("source_locator") or ""))
    for i, e in enumerate(out):
        e["recovery_id"] = "REC%03d" % (i + 1)
    return out, sources


def _simple_query_tokens(text):
    s = str(text or "")
    low = s.lower()
    words = set(re.findall(r"[a-z0-9]{2,}", low)) - STOPWORDS
    zh_runs = re.findall(r"[\u4e00-\u9fff]{2,}", s)
    for run in zh_runs:
        words.add(run)
        for i in range(len(run) - 1):
            words.add(run[i:i + 2])
    return sorted(w for w in words if len(w) >= 2)


def _record_search_text(rec):
    return " ".join(str(rec.get(k) or "") for k in ("title", "abstract", "content", "category")) + " " + \
        " ".join(rec.get("aliases") or []) + " " + " ".join(
            str(n.get("note") or n.get("reason") or "") for n in (rec.get("version_notes") or []) if isinstance(n, dict))


def _snippet(text, terms, width=240):
    s = str(text or "")
    if not s:
        return ""
    low = s.lower()
    pos = None
    # terms arrive ordered by specificity (rare first); use the first actually occurring term
    for t in terms:
        p = low.find(str(t).lower())
        if p >= 0:
            pos = p
            break
    if pos is None:
        pos = 0
    start = max(0, pos - width // 3)
    end = min(len(s), start + width)
    snip = s[start:end].replace("\n", " ").replace("\r", " ").strip()
    return ("..." if start > 0 else "") + snip + ("..." if end < len(s) else "")


def _hit_locator(rec, matched_terms):
    """Choose a source locator that actually contains the matched answer text."""
    matched = [str(t).lower() for t in (matched_terms or []) if str(t)]
    content = str(rec.get("content") or "").lower()
    if matched and any(t in content for t in matched):
        if rec.get("restored_path"):
            return rec["restored_path"]
        if rec.get("path"):
            return rec["path"]
    title_abs = (str(rec.get("title") or "") + " " + str(rec.get("abstract") or "")).lower()
    if matched and any(t in title_abs for t in matched):
        locs = [x for x in (rec.get("source_locators") or [])
                if "metadata" in str(x).lower() or str(x).lower().startswith("catalog")]
        if locs:
            return locs[0]
    alias_text = " ".join(rec.get("aliases") or []).lower()
    if matched and any(t in alias_text for t in matched):
        return "aliases.json"
    notes_text = " ".join(str(n.get("note") or n.get("reason") or "")
                          for n in (rec.get("version_notes") or []) if isinstance(n, dict)).lower()
    if matched and any(t in notes_text for t in matched):
        ids = [str(n.get("note_id")) for n in (rec.get("version_notes") or [])
               if isinstance(n, dict) and n.get("note_id")]
        return "version_notes.json#" + (",".join(ids) if ids else "notes")
    locs = rec.get("source_locators") or []
    return locs[0] if locs else (rec.get("restored_path") or rec.get("path") or rec["record_id"])


def _answer_queries(queries, records):
    answers = []
    for q in queries:
        terms = _simple_query_tokens(q["question"])
        # Detect an explicit request for a numbered document that is not in the local library.
        ref_nums = []
        for m in re.finditer(r"(?:document|doc|file|paper|source)\s*#?\s*(\d+)", q["question"], re.I):
            ref_nums.append(int(m.group(1)))
        for m in re.finditer(r"第\s*(\d+)\s*(?:份|篇|个)?", q["question"]):
            ref_nums.append(int(m.group(1)))
        missing_ref = None
        for n in sorted(set(ref_nums)):
            if n < 1 or n > len(records):
                missing_ref = "问题引用第 %d 份文档，但本地资料库只有 %d 条记录" % (n, len(records))
                break
        hits = []
        whole = _lower(q["question"])
        # rare query terms are more useful for a short extractive snippet than generic ones
        doc_freq = {t: sum(1 for rec in records if t in _record_search_text(rec).lower()) for t in terms}
        for rec in records:
            hay = _record_search_text(rec)
            low = hay.lower()
            matched = [t for t in terms if t in low]
            if not matched and terms:
                continue
            score = len(set(matched))
            if whole and len(whole) >= 4 and whole in low:
                score += 5
            if score <= 0:
                continue
            loc = _hit_locator(rec, matched)
            snippet_terms = sorted(set(matched), key=lambda t: (doc_freq.get(t, 999), -len(t), t))
            hits.append({"record_id": rec["record_id"], "title": rec.get("title"),
                         "score": score, "matched_terms": sorted(set(matched))[:12],
                         "source_locator": loc,
                         "snippet": _snippet(hay, snippet_terms or terms or [whole])})
        hits.sort(key=lambda h: (-h["score"], h["record_id"]))
        hits = hits[:5]
        if hits:
            top = hits[0]
            answer = "本地资料库检索到 %d 条来源；最高分来源 %s《%s》：%s（定位：%s）" % (
                len(hits), top["record_id"], top.get("title") or "", top.get("snippet") or "", top.get("source_locator"))
            status = "answered"
        else:
            answer = "本地资料库中未找到与问题词项匹配的来源；不补造答案，需补充材料后再检索。"
            status = "no_match"
        if missing_ref:
            status = "partial"
            answer = "【证据边界】%s；以下仅为现有本地资料命中，不能代替未提供文档：" % missing_ref + answer
        answers.append({"query_id": q["query_id"], "question": q["question"], "status": status,
                        "answer": answer, "hits": hits,
                        "source_locator": q.get("source_locator"),
                        "missing_reference": missing_ref,
                        "method": "local_exact_and_token_match; no network"})
    return answers


def _metadata_audit(records, input_dir, out):
    changes = []
    # optional metadata_corrections.json: apply only when an explicit basis is present
    for rel, path in C.list_input_files(input_dir):
        base = os.path.basename(rel).lower()
        if "metadata_correction" not in base and "metadata_update" not in base:
            continue
        rows = _rows_from_any(path)
        for i, row in enumerate(rows):
            rid = row.get("record_id") or row.get("id") or row.get("doc_id")
            field = row.get("field") or row.get("key")
            new = row.get("new") if "new" in row else row.get("new_value", row.get("value"))
            old = row.get("old") if "old" in row else row.get("old_value")
            basis = row.get("basis") or row.get("source") or row.get("reason")
            rec = next((r for r in records if r["record_id"] == str(rid)), None)
            if not (rec and field and new is not None and basis):
                changes.append({"record_id": rid, "field": field, "old": old, "new": new,
                                "basis": basis, "status": "not_applied_missing_record_field_or_basis",
                                "source_locator": "%s#row%d" % (rel, i + 1)})
                continue
            before = rec.get(str(field))
            rec[str(field)] = new
            changes.append({"record_id": rid, "field": field, "old": before, "new": new,
                            "basis": basis, "status": "applied", "source_locator": "%s#row%d" % (rel, i + 1)})
    audit = {"records": [{"record_id": r["record_id"], "title": r.get("title"),
                          "authors": r.get("authors"), "year": r.get("year"),
                          "journal": r.get("journal"), "doi": r.get("doi"),
                          "arxiv_id": r.get("arxiv_id"), "category": r.get("category"),
                          "tags": r.get("tags"), "missing_fields": r.get("missing_fields"),
                          "metadata_source": r.get("metadata_source"),
                          "source_locators": r.get("source_locators")} for r in records],
             "changes": changes, "note": "missing metadata is kept null and listed; corrections apply only with a stated basis"}
    C.write_json(os.path.join(out, "metadata_audit.json"), audit)
    return audit


def _restore_recovery(entries, records, by_id, input_dir, out):
    log = []
    recovered_dir = os.path.join(out, "recovered")
    os.makedirs(recovered_dir, exist_ok=True)
    for e in entries:
        raw = e["raw"]
        target_path = e.get("original_path") or ""
        rid = e.get("record_id")
        rec = by_id.get(str(rid)) if rid else None
        if rec is None and target_path:
            rec = next((r for r in records if (r.get("path") or "").replace("\\", "/") == target_path), None)
            if rec is None:
                bn = os.path.basename(target_path)
                rec = next((r for r in records if os.path.basename(r.get("path") or "") == bn), None)
        content = e.get("content")
        data = None
        if content is not None:
            data = str(content).encode("utf-8")
        elif e.get("backup_path"):
            bp = os.path.join(input_dir, *e["backup_path"].split("/"))
            if os.path.exists(bp):
                try:
                    with open(bp, "rb") as fh:
                        data = fh.read()
                except Exception:
                    data = None
        status = "not_recovered"
        restored_rel = None
        sha = None
        if data is not None:
            name = os.path.basename(target_path) if target_path else ((rid or e["recovery_id"]) + ".txt")
            name = re.sub(r"[^A-Za-z0-9_.\-]+", "_", name) or (e["recovery_id"] + ".txt")
            if any(x.get("restored_path") == "recovered/" + name for x in log):
                name = e["recovery_id"] + "_" + name
            restored_rel = "recovered/" + name
            dest = os.path.join(out, "recovered", name)
            try:
                with open(dest, "wb") as fh:
                    fh.write(data)
                sha = C.sha256_file(dest)
                status = "restored"
            except Exception:
                status = "not_recovered"
                restored_rel, sha = None, None
        else:
            # maybe the file is actually present somewhere in input
            if target_path:
                cand = os.path.join(input_dir, *target_path.split("/"))
                if os.path.exists(cand):
                    status = "already_present"
                    sha = C.sha256_file(cand)
            if status != "already_present":
                e["uncertainty"] = "no content/backup found in deletion log; recovery not fabricated"
        if rec is not None and status in ("restored", "already_present"):
            if status == "restored":
                try:
                    with open(os.path.join(out, *restored_rel.split("/")), "rb") as fh:
                        rec["content"] = fh.read().decode("utf-8-sig", errors="replace")
                except Exception:
                    rec["content"] = ""
                rec["sha256"] = sha
                rec["bytes"] = len(data or b"")
            rec["file_status"] = "recovered" if status == "restored" else "present"
            rec["recovered"] = True
            rec["restored_path"] = restored_rel
            rec["recovery_source"] = e.get("source_locator")
            rec["recovery_reason"] = e.get("reason")
            rec["recovery_at"] = e.get("deleted_at")
            rec["source_locators"] = sorted(set((rec.get("source_locators") or []) + [e.get("source_locator")]))
        elif rec is not None and status == "not_recovered":
            rec["file_status"] = "deleted_unrecovered"
        log.append({"recovery_id": e["recovery_id"], "record_id": rec["record_id"] if rec else rid,
                    "original_path": target_path or None, "restored_path": restored_rel,
                    "status": status, "sha256": sha, "bytes": len(data) if data is not None else None,
                    "deleted_at": e.get("deleted_at"), "reason": e.get("reason"),
                    "source_locator": e.get("source_locator"),
                    "uncertainty": e.get("uncertainty", "")})
    summary = {"detected": len(log), "restored": sum(1 for x in log if x["status"] == "restored"),
               "already_present": sum(1 for x in log if x["status"] == "already_present"),
               "not_recovered": sum(1 for x in log if x["status"] == "not_recovered")}
    return {"entries": log, "summary": summary}


def process_library(input_dir, out, case, task_text, plan):
    """Execute local library repair and write evidence artifacts; return internal work dict."""
    os.makedirs(out, exist_ok=True)
    records, by_id, by_path, file_rows = _build_records(input_dir, _docs_dirs(input_dir))
    sources = []
    for rel, path in C.list_input_files(input_dir):
        if rel.replace("\\", "/") in ("case.json", "task.md", "task.txt", "requirement.md", "instructions.md"):
            continue
        if rel.replace("\\", "/").lower().startswith("environment/"):
            continue
        try:
            sources.append({"path": rel, "sha256": C.sha256_file(path), "bytes": os.path.getsize(path)})
        except Exception:
            pass
    sources.sort(key=lambda x: x["path"])
    ops = []

    # aliases
    alias_in, alias_sources = _load_alias_inputs(input_dir)
    resolved_aliases = []
    alias_of_map = {}
    unresolved = []
    for e in alias_in:
        target_id = _resolve_record_id(e["alias_of"], records, by_path, {os.path.basename(p): r for p, r in by_path.items()})
        if target_id:
            alias_of_map[e["alias"]] = target_id
            main = by_id.get(target_id)
            if main and e["alias"] not in main["aliases"]:
                main["aliases"].append(e["alias"])
                main["alias_source_locators"] = sorted(set((main.get("alias_source_locators") or []) +
                                                          [e["source_locator"]]))
            alias_rec = next((r for r in records if r["record_id"] == e["alias"]), None)
            if alias_rec is not None and alias_rec["record_id"] != target_id:
                alias_rec["alias_of"] = target_id
                alias_rec["merged_into"] = target_id
            resolved_aliases.append({"alias_id": e["alias_id"], "alias": e["alias"],
                                     "alias_of": target_id, "status": "resolved",
                                     "source_locator": e["source_locator"]})
            ops.append({"op_id": "WOP%03d" % (len(ops) + 1), "action": "alias_merge",
                        "target": target_id, "detail": "%s -> %s" % (e["alias"], target_id),
                        "artifact": "aliases.json", "locator": "aliases.json#%s" % e["alias_id"]})
        else:
            unresolved.append({"alias_id": e["alias_id"], "alias": e["alias"], "alias_of": e["alias_of"],
                               "status": "unresolved_target", "source_locator": e["source_locator"]})
    aliases_out = {"input_sources": alias_sources, "n_input": len(alias_in),
                   "n_resolved": len(resolved_aliases), "n_unresolved": len(unresolved),
                   "entries": resolved_aliases, "unresolved": unresolved,
                   "alias_of": alias_of_map,
                   "note": "aliases are merged into the target record; alias_of mapping and source locators are preserved"}
    C.write_json(os.path.join(out, "aliases.json"), aliases_out)

    # administrative version notes
    note_rows, note_sources = _load_version_note_inputs(input_dir)
    notes = []
    unlinked_notes = []
    for i, (raw, locator, mapped_id) in enumerate(note_rows):
        rid = mapped_id or raw.get("record_id") or raw.get("doc_id") or raw.get("item_id") or raw.get("document_id")
        if not rid:
            candidate = raw.get("id")
            if candidate and str(candidate) in by_id:
                rid = candidate
        note = {
            "note_id": str(raw.get("note_id") or raw.get("id") or "VN%03d" % (i + 1)),
            "record_id": str(rid) if rid else None,
            "editor": raw.get("editor") or raw.get("edited_by") or raw.get("actor") or raw.get("who") or raw.get("operator"),
            "at": raw.get("at") or raw.get("timestamp") or raw.get("date") or raw.get("when"),
            "reason": raw.get("reason") or raw.get("why") or raw.get("purpose"),
            "note": raw.get("note") or raw.get("comment") or raw.get("memo") or raw.get("remark"),
            "source_locator": locator,
        }
        note["missing_admin_fields"] = [k for k in ("editor", "at", "reason", "note") if not note.get(k)]
        note["raw"] = raw
        rec = by_id.get(str(rid)) if rid else None
        if rec is not None:
            rec["version_notes"].append(note)
            text = "; ".join(str(x) for x in (note.get("editor"), note.get("at"), note.get("reason"), note.get("note")) if x)
            if text and text not in rec["notes"]:
                rec["notes"].append(text)
            note["status"] = "linked"
        else:
            note["status"] = "unlinked_record"
            unlinked_notes.append(note)
        notes.append(note)
        ops.append({"op_id": "WOP%03d" % (len(ops) + 1), "action": "version_note_retain",
                    "target": str(rid) if rid else note["note_id"], "detail": "note retained verbatim",
                    "artifact": "version_notes.json", "locator": "version_notes.json#%s" % note["note_id"]})
    groups = {}
    for n in notes:
        groups.setdefault(n.get("record_id") or "unlinked", []).append(n)
    version_relations = [{"record_id": k, "notes": groups[k]} for k in sorted(groups.keys())]
    notes_by_record = groups
    version_out = {"input_sources": note_sources, "input_count": len(note_rows),
                   "retained_count": len(notes), "notes": notes,
                   "version_relations": version_relations,
                   "notes_by_record": notes_by_record, "unlinked_notes": unlinked_notes,
                   "note": "every input note row is preserved (raw + normalized) and linked by record_id; missing admin fields are listed, never invented"}
    C.write_json(os.path.join(out, "version_notes.json"), version_out)

    # metadata audit / optional corrections
    metadata_audit = _metadata_audit(records, input_dir, out)
    for rec in records:
        ops.append({"op_id": "WOP%03d" % (len(ops) + 1), "action": "metadata_read",
                    "target": rec["record_id"], "detail": "missing=%s" % ",".join(rec.get("missing_fields") or []),
                    "artifact": "metadata_audit.json", "locator": "metadata_audit.json#%s" % rec["record_id"]})

    # deletion recovery + index
    rec_entries, rec_sources = _load_recovery_entries(input_dir)
    recovery_out = _restore_recovery(rec_entries, records, by_id, input_dir, out)
    for en in recovery_out["entries"]:
        ops.append({"op_id": "WOP%03d" % (len(ops) + 1), "action": "recover", "target": en.get("record_id"),
                    "detail": "%s -> %s" % (en["status"], en.get("restored_path") or ""),
                    "artifact": "recovery_log.json", "locator": "recovery_log.json#%s" % en["recovery_id"]})
    C.write_json(os.path.join(out, "recovery_log.json"),
                 {"input_sources": rec_sources, **recovery_out})

    # queries (search only local library)
    queries, query_sources = _load_query_inputs(input_dir)
    answers = _answer_queries(queries, records)
    for a in answers:
        top = a["hits"][0]["source_locator"] if a["hits"] else a["query_id"]
        ops.append({"op_id": "WOP%03d" % (len(ops) + 1), "action": "query_answer", "target": a["query_id"],
                    "detail": "%s; hits=%d" % (a["status"], len(a["hits"])),
                    "artifact": "queries.json", "locator": "queries.json#%s" % a["query_id"]})
    queries_out = {"input_sources": query_sources, "n_queries": len(queries), "queries": answers,
                   "search_scope": {"record_count": len(records), "network": False,
                                    "fields": ["title", "abstract", "content", "aliases", "version_notes", "category"]},
                   "note": "answers are extractive and carry source locators; no-match is stated honestly"}
    C.write_json(os.path.join(out, "queries.json"), queries_out)

    # rebuild index + search index
    index_records = []
    for r in sorted(records, key=lambda x: x["record_id"]):
        index_records.append({k: r.get(k) for k in (
            "record_id", "title", "authors", "first_author", "year", "journal", "doi", "arxiv_id",
            "category", "tags", "abstract", "path", "file_status", "sha256", "bytes", "aliases",
            "alias_of", "alias_source_locators", "version_notes", "notes", "missing_fields", "metadata_source",
            "source_locators", "restored_path", "recovery_source", "failure_reason")})
    index_obj = {"case_id": C.case_id_of(case), "rebuilt": True, "n_records": len(records),
                 "records": index_records, "alias_map": alias_of_map,
                 "version_relations": version_relations,
                 "counts": {"records": len(records), "aliases": len(resolved_aliases),
                            "version_notes": len(notes), "queries": len(queries),
                            "recovered": recovery_out["summary"]["restored"],
                            "empty_or_corrupt_files": sum(1 for r in records if r.get("file_status") in ("empty", "corrupt"))},
                 "input_hashes": sources,
                 "recovery_summary": recovery_out["summary"],
                 "generated_by": "workorder.py"}
    C.write_json(os.path.join(out, "index.json"), index_obj)
    search_index = {}
    for r in records:
        for t in _simple_query_tokens(_record_search_text(r)):
            search_index.setdefault(t, []).append(r["record_id"])
    search_index = {k: sorted(set(v)) for k, v in sorted(search_index.items())}
    C.write_json(os.path.join(out, "search_index.json"),
                 {"note": "token -> record_ids; built from local records only", "n_terms": len(search_index),
                  "terms": search_index})
    ops.append({"op_id": "WOP%03d" % (len(ops) + 1), "action": "reindex", "target": "index.json",
                "detail": "rebuilt %d records" % len(records), "artifact": "index.json",
                "locator": "index.json#records"})
    C.jsonl_write(os.path.join(out, "workorder_operations.jsonl"), ops)

    quality_issues = []
    for r in records:
        if r.get("file_status") in ("empty", "corrupt"):
            quality_issues.append({"record_id": r["record_id"], "path": r.get("path"),
                                   "file_status": r.get("file_status"),
                                   "reason": r.get("failure_reason") or r.get("file_status")})
    artifacts = {"workorder_audit": "workorder_audit.json", "aliases": "aliases.json",
                 "version_notes": "version_notes.json", "metadata_audit": "metadata_audit.json",
                 "queries": "queries.json", "recovery_log": "recovery_log.json",
                 "index": "index.json", "search_index": "search_index.json",
                 "operations": "workorder_operations.jsonl"}
    work = {"records": records, "by_id": by_id, "by_path": by_path, "file_rows": file_rows,
            "sources": sources, "alias_sources": alias_sources, "note_sources": note_sources,
            "query_sources": query_sources, "recovery_sources": rec_sources,
            "aliases": aliases_out, "version_notes": version_out, "metadata_audit": metadata_audit,
            "queries": queries_out, "recovery": recovery_out,
            "index": index_obj, "operations": ops, "quality_issues": quality_issues,
            "artifacts": artifacts, "counts": index_obj["counts"]}
    return work


def annotate_item(item, work):
    """Attach library record annotations to an engine item and return that record (or None)."""
    if not work or not isinstance(item, dict):
        return None
    rid = item.get("metadata_id") or item.get("record_id") or item.get("id")
    rec = work["by_id"].get(str(rid)) if rid else None
    if rec is None:
        p = str(item.get("source_path") or item.get("path") or "").replace("\\", "/")
        rec = work["by_path"].get(p)
        if rec is None and p:
            bn = os.path.basename(p)
            rec = next((x for x in work["records"] if os.path.basename(x.get("path") or "") == bn), None)
    if rec is None and item.get("title"):
        nt = _lower(C.norm_title(item.get("title")))
        rec = next((x for x in work["records"] if _lower(C.norm_title(x.get("title"))) == nt), None)
    if rec is None:
        return None
    item["record_id"] = rec["record_id"]
    item["aliases"] = list(rec.get("aliases") or [])
    item["alias_of"] = rec.get("alias_of")
    item["version_notes"] = list(rec.get("version_notes") or [])
    item["notes"] = list(rec.get("notes") or [])
    item["file_status"] = rec.get("file_status")
    item["recovered"] = bool(rec.get("recovered"))
    item["restored_path"] = rec.get("restored_path")
    item["recovery_source"] = rec.get("recovery_source")
    return rec


def _capability_result(cap, item, work, result, library_context):
    req = item.get("requirement") or ""
    conditional = bool(re.search(r"(如有|若有|如果存在|if\s+(?:any|present|available)|when\s+present)", req, re.I))
    audit_ev = "workorder_audit.json#%s" % item["id"]
    if cap == "alias":
        if not work or work["aliases"]["n_input"] == 0:
            if conditional:
                return "done", "aliases.json#empty", "输入未提供别名表；按条件要求未合并条目"
            return "not_done", audit_ev, "输入未提供 aliases.json 或 alias 字段，无法执行别名合并"
        if work["aliases"]["n_unresolved"]:
            ids = ",".join(e["alias_id"] for e in work["aliases"]["entries"]) or "unresolved"
            ev = "aliases.json#%s + workorder_operations.jsonl#alias_merge" % ids
            return "partial", ev, "%d 个别名无法解析目标记录" % work["aliases"]["n_unresolved"]
        ids = ",".join(e["alias_id"] for e in work["aliases"]["entries"])
        return "done", "aliases.json#%s + workorder_operations.jsonl#alias_merge" % ids, ""
    if cap == "version_notes":
        if not work or not work["note_sources"]:
            if conditional:
                return "done", "version_notes.json#empty", "输入未提供版本备注表；按条件要求未写入备注"
            return "not_done", audit_ev, "输入未提供 version_notes.json，无法读取/写入行政版本备注"
        n = work["version_notes"]
        if n["retained_count"] != n["input_count"]:
            return "partial", "version_notes.json#notes + workorder_operations.jsonl#version_note_retain", \
                "输入 %d 条备注，仅保留 %d 条" % (n["input_count"], n["retained_count"])
        note_ids = ",".join(str(x["note_id"]) for x in n["notes"]) or "empty"
        uncertainty = ""
        missing = [x["note_id"] for x in n["notes"] if x.get("missing_admin_fields")]
        if missing:
            uncertainty = "部分备注缺少行政字段（保留原样，不补造）：%s" % ",".join(missing[:5])
        return "done", "version_notes.json#%s + workorder_operations.jsonl#version_note_retain" % note_ids, uncertainty
    if cap == "metadata":
        if not work or not work["metadata_audit"]["records"]:
            if conditional:
                return "done", "metadata_audit.json#empty", "输入未提供元数据；按条件要求未补写"
            return "not_done", audit_ev, "输入未提供元数据记录，无法读取/补全元数据"
        recs = work["metadata_audit"]["records"]
        failed = [c for c in work["metadata_audit"]["changes"] if c.get("status") != "applied"]
        ev = "metadata_audit.json#%s + workorder_operations.jsonl#metadata_read" % recs[0]["record_id"]
        if failed:
            return "partial", ev, "%d 条元数据修改缺少字段/依据，未应用" % len(failed)
        return "done", ev, "缺失元数据保持 null 并列入 missing_fields，不补造"
    if cap == "query":
        if not work or work["queries"]["n_queries"] == 0:
            if conditional:
                return "done", "queries.json#empty", "输入未提供检索问题；按条件要求未执行检索"
            return "not_done", audit_ev, "输入未提供 queries.json/questions，无法回答检索问题"
        qs = work["queries"]["queries"]
        with_hits = [q for q in qs if q["status"] == "answered"]
        qids = ",".join(str(q["query_id"]) for q in qs)
        ev = "queries.json#%s + workorder_operations.jsonl#query_answer" % qids
        if len(with_hits) == len(qs):
            return "done", ev, ""
        if with_hits:
            return "partial", ev, "部分问题在本地资料库无匹配来源：%s" % ",".join(q["query_id"] for q in qs if q["status"] != "answered")
        return "partial", ev, "本地资料库无匹配来源，答案已诚实标 no_match，不补造"
    if cap == "recovery":
        low = _lower(req)
        wants_recover = bool(re.search(r"(恢复|recover|restore|删除|deleted|trash|removed)", low))
        wants_index = bool(re.search(r"(索引|index|reindex|重建|rebuild|修复资料库|repair library)", low))
        if not work:
            return "not_done", audit_ev, "未提供可本地修复的资料库"
        idx_ok = bool(work["index"].get("rebuilt")) and work["index"].get("n_records", 0) > 0
        rec = work["recovery"]["summary"]
        if wants_recover:
            rec_status = ("done" if rec["detected"] and rec["not_recovered"] == 0 else
                          "partial" if rec["detected"] and rec["restored"] + rec["already_present"] > 0 else
                          "not_done")
        else:
            rec_status = "done" if idx_ok else "not_done"
        idx_status = "done" if idx_ok else "not_done"
        if wants_recover and wants_index:
            if rec_status == "done" and idx_status == "done":
                rec_ids = ",".join(x["recovery_id"] for x in work["recovery"]["entries"]) or "empty"
                ev = "recovery_log.json#%s + index.json#records" % rec_ids
                return "done", ev, ""
            if rec_status == "partial" or (rec_status == "done" and idx_status != "done") or (rec_status != "done" and idx_status == "done"):
                ev = "recovery_log.json#entries + index.json#records"
                return "partial", ev, "恢复或索引仅部分完成"
            return "not_done", "recovery_log.json#empty + index.json#records", \
                "未发现删除日志/条目，无法按日志恢复（索引已重建=%s）" % idx_ok
        if wants_recover:
            if rec_status == "done":
                rec_ids = ",".join(x["recovery_id"] for x in work["recovery"]["entries"]) or "empty"
                return "done", "recovery_log.json#%s" % rec_ids, ""
            if rec_status == "partial":
                return "partial", "recovery_log.json#entries", "仅部分删除条目可恢复"
            return "not_done", "recovery_log.json#empty", "未发现可恢复的删除日志/条目"
        if idx_status == "done":
            return "done", "index.json#records", ""
        return "not_done", "index.json#records", "未能重建含记录的索引"
    if cap == "classify":
        if not work:
            return "not_done", audit_ev, "未提供可整理的资料库"
        if work["index"].get("n_records", 0) > 0:
            return "done", "index.json#records + workorder_operations.jsonl#reindex", ""
        return "not_done", "index.json#records", "没有可分类/索引的记录"
    if cap == "topic":
        rp = (result or {}).get("研究产物") if isinstance(result, dict) else None
        if isinstance(rp, dict) and rp:
            need = ["问题定义", "已有工作比较", "创新点识别", "可行性判断"]
            missing = [k for k in need if k not in rp]
            if not missing:
                return "done", "result.json#研究产物", ""
            return "partial", "result.json#研究产物", "缺少：%s" % ",".join(missing)
        return "not_done", audit_ev, "结果中没有研究产物"
    if cap == "repro":
        if isinstance(result, dict) and (result.get("运行状态") or {}).get("candidate_runs") is not None:
            if result.get("run_log") and result.get("comparison_table"):
                return "done", "result.json#运行状态 + comparison.json", ""
            return "partial", "result.json#运行状态", "候选运行或指标比较不完整"
        return "not_done", audit_ev, "结果中没有运行状态/比较"
    # general fallback
    if isinstance(result, dict) and result.get("status") in ("ok", "partial") and (
            result.get("sources") or (work and work["index"].get("n_records", 0) > 0)):
        return "done", "result.json#status + workorder_audit.json#%s" % item["id"], ""
    return "partial", audit_ev, "没有可回链的产物，按 partial 记录"


def finalize(plan, work, result, library_context=False, out_dir=None):
    """Map every parsed requirement to done/partial/not_done with concrete evidence; write audit."""
    plan = plan or {"source": None, "n_items": 0, "items": []}
    completion = []
    for item in plan.get("items", []):
        caps = item.get("capabilities") or ["general"]
        cap_results = []
        for cap in caps:
            status, evidence, uncertainty = _capability_result(cap, item, work, result, library_context)
            cap_results.append({"capability": cap, "status": status, "evidence": evidence,
                                "uncertainty": uncertainty})
        statuses = [x["status"] for x in cap_results]
        if all(s == "done" for s in statuses):
            status = "done"
        elif any(s in ("partial", "done") for s in statuses) and not all(s == "not_done" for s in statuses):
            status = "partial"
        else:
            status = "not_done"
        evidence = " + ".join(x["evidence"] for x in cap_results if x["evidence"])
        uncertainties = [x["uncertainty"] for x in cap_results if x["uncertainty"]]
        if status != "done" and not uncertainties:
            uncertainties = ["要求未完全实现，见 capability_checks"]
        completion.append({
            "id": item["id"], "requirement": item["requirement"], "verb": item.get("verb"),
            "object": item.get("object"), "capabilities": caps,
            "status": status, "evidence": evidence,
            "uncertainty": "; ".join(uncertainties),
            "capability_checks": cap_results,
            "source_locator": item.get("source_locator"),
        })
    audit = {"case_id": C.case_id_of(result or {}), "plan": plan,
             "completion": completion,
             "sources": (work or {}).get("sources") or [],
             "artifact_paths": (work or {}).get("artifacts") or {},
             "counts": (work or {}).get("counts") or {},
             "quality_issues": (work or {}).get("quality_issues") or [],
             "note": "each requirement is linked to a concrete artifact locator; not_done/partial is never disguised as done"}
    if out_dir:
        C.write_json(os.path.join(out_dir, "workorder_audit.json"), audit)
    return completion


def validate_completion(result, require_evidence=True, out_dir=None):
    """Validation helper used by selftests/negative-injection checks; returns named issues.

    When out_dir is given, every evidence segment must also name an existing artifact file.
    """
    issues = []
    rows = (result or {}).get("workorder_completion")
    if not isinstance(rows, list):
        return ["workorder_completion:missing_or_not_list"]
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            issues.append("item%d:not_object" % (i + 1))
            continue
        rid = row.get("id") or "item%d" % (i + 1)
        if row.get("status") not in STATUS_VALUES:
            issues.append("%s:bad_status=%r" % (rid, row.get("status")))
        ev = str(row.get("evidence") or "").strip()
        if require_evidence and not ev:
            issues.append("%s:missing_evidence" % rid)
        if out_dir and ev:
            for part in [x.strip() for x in ev.split("+") if x.strip()]:
                artifact = part.split("#", 1)[0].strip()
                fragment = part.split("#", 1)[1].strip() if "#" in part else ""
                if artifact and "." in artifact and not os.path.isabs(artifact):
                    apath = os.path.join(out_dir, artifact)
                    if not os.path.exists(apath):
                        issues.append("%s:missing_evidence_artifact=%s" % (rid, artifact))
                    elif fragment and re.match(r"^[A-Za-z]{1,4}[-_]?\d+(?:,[A-Za-z]{1,4}[-_]?\d+)*$", fragment):
                        try:
                            txt = open(apath, "r", encoding="utf-8", errors="replace").read()
                        except Exception:
                            txt = ""
                        for fid in fragment.split(","):
                            if fid not in txt:
                                issues.append("%s:missing_evidence_anchor=%s#%s" % (rid, artifact, fid))
    return issues


def quality_issue_count(work):
    return len((work or {}).get("quality_issues") or [])
