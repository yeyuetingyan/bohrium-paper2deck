#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""an_common.py — deterministic primitives for annotation/knowledge packages."""
from __future__ import annotations
import hashlib
import json
import os
import re
import unicodedata

VERSION = "annotate/1.0"
ANNOTATION_TYPES = ["highlight", "underline", "margin", "handwriting", "other"]
ENTRY_STATUS = ["supported", "inference", "unresolved"]
LINK_BASES = ["shared_annotation", "shared_document", "explicit_note", "shared_topic"]
PAGE_MARK = re.compile(r"^\s*(?:---\s*page\s+(\d+)\s*---|<!--\s*page\s+(\d+)\s*-->|##\s*Page\s+(\d+))\s*$", re.I)


def read_json(path, default=None):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig", errors="replace"))
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8-sig", errors="replace")
    except Exception:
        return ""


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    except Exception:
        return None
    return h.hexdigest()


def norm(s):
    t = unicodedata.normalize("NFKC", str(s or "")).lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


def tokenize(text):
    """English words/numbers plus CJK 2-4 char n-grams (fixes Chinese query recall)."""
    t = str(text or "").lower()
    out = set()
    for m in re.finditer(r"[a-z0-9]+", t):
        w = m.group(0)
        if len(w) >= 2:
            out.add(w)
    for m in re.finditer(r"[\u4e00-\u9fff]+", t):
        s = m.group(0)
        if len(s) == 1:
            out.add(s)
        for n in (2, 3, 4):
            for i in range(0, len(s) - n + 1):
                out.add(s[i:i + n])
    return sorted(out)


def quote_in(quote, text):
    q, t = norm(quote), norm(text)
    return bool(q) and q in t


def split_pages_paragraphs(text):
    """Return paragraphs [{page, section, para_id, locator, text}] preserving page markers."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    segments = []
    page, buf = None, []
    for ln in lines:
        m = PAGE_MARK.match(ln)
        if m:
            body = "\n".join(buf).strip()
            if body:
                segments.append((page, body))
            page = int(next(g for g in m.groups() if g is not None))
            buf = []
        else:
            buf.append(ln)
    body = "\n".join(buf).strip()
    if body:
        segments.append((page, body))
    if not segments:
        segments = [(None, text or "")]
    out, idx = [], 0
    for pg, body in segments:
        blocks = []
        sec, cur = "body", []
        for ln in body.split("\n"):
            hm = re.match(r"^#{1,4}\s+(.+?)\s*$", ln.strip())
            if hm:
                b = "\n".join(cur).strip()
                if b:
                    blocks.append((sec, b))
                sec, cur = hm.group(1).strip(), []
            else:
                cur.append(ln)
        b = "\n".join(cur).strip()
        if b:
            blocks.append((sec, b))
        for secname, block in blocks:
            for p in re.split(r"\n\s*\n", block):
                p = p.strip()
                if not p:
                    continue
                idx += 1
                pid = "p%03d" % idx
                out.append({"page": pg, "section": secname, "para_id": pid,
                            "locator": pid, "text": p})
    return out


def find_doc(docs, doc_ref=""):
    ref = str(doc_ref or "")
    for d in docs or []:
        if ref in (d.get("doc_id"), d.get("path"), d.get("title")):
            return d
        if ref and os.path.basename(ref) in (os.path.basename(d.get("path", "")), d.get("title")):
            return d
    return None


def find_para_by_quote(doc, quote, page=None):
    if not doc:
        return None, "doc_not_found"
    matches = [p for p in doc.get("paragraphs", []) if quote_in(quote, p.get("text", ""))]
    if not matches:
        return None, "quote_not_verbatim"
    if page is not None:
        pm = [p for p in matches if p.get("page") == page]
        if pm:
            return pm[0], "ok"
        if any(p.get("page") is not None for p in matches):
            return None, "page_mismatch"
    return matches[0], "ok"


def resolve_evidence(docs, ev, annotations_by_id=None):
    """Resolve either direct evidence {doc_id,locator,page,quote} or {annotation_id}."""
    if not isinstance(ev, dict):
        return False, None, None, "evidence_not_object"
    ann = None
    if ev.get("annotation_id") and annotations_by_id is not None:
        ann = annotations_by_id.get(ev.get("annotation_id"))
        if not ann:
            return False, None, None, "annotation_not_found"
    doc_ref = ev.get("doc_id") or ev.get("doc") or ev.get("doc_path") or (ann or {}).get("doc_id")
    if not doc_ref and ann:
        doc_ref = ann.get("doc_ref")
    doc = find_doc(docs, doc_ref) if doc_ref else None
    if not doc and doc_ref:
        # allow doc_id stored on annotation after prep
        doc = find_doc(docs, str(doc_ref))
    if not doc:
        return False, None, None, "doc_not_found"
    quote = ev.get("quote") or (ann or {}).get("quote")
    if not quote:
        return False, doc, None, "quote_missing"
    page = ev.get("page") if ev.get("page") is not None else (ann or {}).get("page")
    loc = ev.get("locator") or ev.get("para_id")
    para = None
    if loc:
        for p in doc.get("paragraphs", []):
            if loc in (p.get("para_id"), p.get("locator")):
                para = p
                break
        if not para:
            return False, doc, None, "locator_not_found"
        if not quote_in(quote, para.get("text", "")):
            return False, doc, para, "quote_not_verbatim"
        if page is not None and para.get("page") is not None and para.get("page") != page:
            return False, doc, para, "page_mismatch"
        return True, doc, para, "ok"
    para, why = find_para_by_quote(doc, quote, page if isinstance(page, int) else None)
    if not para:
        return False, doc, None, why
    return True, doc, para, "ok"
