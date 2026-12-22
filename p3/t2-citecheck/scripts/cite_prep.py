#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1: read /input, split the manuscript into claims, and index cited sources.

No network access and no fabricated source text. PDF pages are read only when
PyMuPDF is available; otherwise the source is explicitly recorded as
full_text_available=false and later marked not_verified.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

CITATION_PATTERNS = [
    ("bracket", re.compile(r"\[([^\[\]]{1,80}?)\](?!\()")),
    ("author_year", re.compile(r"\(([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?)\)")),
    ("cn_author_year", re.compile(r"（([^（）]{1,40}?)，\s*(\d{4}[a-z]?)）")),
    ("at", re.compile(r"@([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)")),
]


def find_manuscript(input_dir, files, case):
    """Pick a manuscript candidate; explicit case fields win over heuristics."""
    for key in ("manuscript", "manuscript_path", "draft", "paper", "claim_file"):
        v = case.get(key) if isinstance(case, dict) else None
        if isinstance(v, str):
            p = v if os.path.isabs(v) else os.path.join(input_dir, v)
            if os.path.exists(p):
                return p
    if isinstance(case, dict) and (case.get("claims") or case.get("claims_md")):
        return None
    preferred = []
    for rel, p in files:
        low = rel.lower()
        base = os.path.basename(low)
        if not low.endswith((".md", ".txt", ".json", ".tex")):
            continue
        if any(x in base for x in ("task", "source", "reference", "refs", "library", "README".lower())):
            continue
        score = 0
        if any(x in base for x in ("manuscript", "draft", "paper", "claim", "article", "text")):
            score += 10
        if low.endswith(".md") or low.endswith(".txt") or low.endswith(".json"):
            score += 1
        preferred.append((score, rel, p))
    preferred.sort(key=lambda x: (-x[0], x[1]))
    return preferred[0][2] if preferred else None


def parse_reference_list(text):
    """Parse a Markdown/text References section into entry dicts."""
    out = []
    m = re.search(r"(?im)^#{0,6}\s*(references|bibliography|参考文献)\s*$", text or "")
    if not m:
        return out
    tail = text[m.end():]
    # stop at next heading if any
    stop = re.search(r"(?m)^#{1,6}\s+\S", tail)
    if stop:
        tail = tail[:stop.start()]
    for line in tail.splitlines():
        line = line.strip()
        if not line:
            continue
        mm = re.match(r"^\[(\^?\d+|[A-Za-z][\w.:-]*)\]\s*(.+)$", line)
        mm2 = re.match(r"^(\d+)[.)]\s+(.+)$", line)
        if mm:
            out.append({"key": mm.group(1), "text": mm.group(2).strip()})
        elif mm2:
            out.append({"key": mm2.group(1), "text": mm2.group(2).strip()})
    return out


def parse_citations(sentence):
    cites = []
    for kind, pat in CITATION_PATTERNS:
        for m in pat.finditer(sentence):
            raw = m.group(0)
            body = m.group(1)
            page = None
            if kind == "bracket":
                # [S1, p. 2] / [S1 p2] / [1,2]
                parts = [x.strip() for x in body.split(",")]
                page_m = None
                for part in parts:
                    pm = re.search(r"(?:p\.?|pp\.?|page)\s*(\d+)", part, re.I)
                    if pm:
                        page_m = pm
                if page_m:
                    page = int(page_m.group(1))
                    parts = [x for x in parts if not re.search(r"(?:p\.?|pp\.?|page)\s*\d+", x, re.I)]
                for key in re.split(r"[,;，；]\s*", ",".join(parts)):
                    key = key.strip()
                    if not key:
                        continue
                    key = re.sub(r"^\[|\]$", "", key)
                    if key:
                        cites.append({"raw": raw, "key": key, "kind": "bracket", "page": page})
            elif kind == "author_year":
                cites.append({"raw": raw, "key": body, "kind": kind, "page": None})
            elif kind == "cn_author_year":
                key = body + "，" + m.group(2)
                cites.append({"raw": raw, "key": key, "kind": kind, "page": None})
            else:
                cites.append({"raw": raw, "key": body, "kind": kind, "page": None})
    # de-duplicate identical raw/key pairs
    seen = set()
    uniq = []
    for c in cites:
        sig = (c["raw"], c["key"], c["page"])
        if sig not in seen:
            seen.add(sig)
            uniq.append(c)
    return uniq


def parse_manuscript_text(text, rel_path):
    """Split Markdown/text into sentence claims with citation markers."""
    refs = parse_reference_list(text)
    body = text or ""
    m = re.search(r"(?im)^#{0,6}\s*(references|bibliography|参考文献)\s*$", body)
    if m:
        body = body[:m.start()]
    claims = []
    # paragraph chunks (blank-line separated); keep line/paragraph locators
    paragraphs = re.split(r"\n\s*\n", body)
    para_no = 0
    for block in paragraphs:
        if not block.strip() or block.lstrip().startswith("#"):
            continue
        para_no += 1
        for s in C.split_sentences(block):
            stext = s["text"].strip()
            if len(stext) < 3:
                continue
            cites = parse_citations(stext)
            claims.append({
                "claim_id": "C%d" % (len(claims) + 1),
                "text": stext,
                "citations": cites,
                "locator": {"path": rel_path, "paragraph": para_no,
                            "char_start": s["start"], "char_end": s["end"],
                            "line": None},
            })
    return claims, refs


def parse_explicit_claims(obj, rel_path):
    raw = None
    if isinstance(obj, list):
        raw = obj
    elif isinstance(obj, dict):
        for k in ("claims", "claim_list", "statements", "assertions"):
            if isinstance(obj.get(k), list):
                raw = obj[k]
                break
    if raw is None:
        return None
    out = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        text = item.get("claim") or item.get("text") or item.get("statement") or ""
        cites = item.get("citations")
        if cites is None:
            cites = []
            for k in ("citation", "cite", "source", "sources", "reference"):
                v = item.get(k)
                if v:
                    cites = v if isinstance(v, list) else [v]
                    break
        norm_cites = []
        for c in cites if isinstance(cites, list) else [cites]:
            if isinstance(c, str):
                pm = re.search(r"(?:p\.?|page)\s*(\d+)", c, re.I)
                key = re.sub(r"\(.*?\)|\[|\]|p\.?\s*\d+", "", c).strip(" ,;")
                norm_cites.append({"raw": c, "key": key, "kind": "explicit",
                                   "page": int(pm.group(1)) if pm else None})
            elif isinstance(c, dict):
                norm_cites.append(dict(c))
        item_out = {
            "claim_id": item.get("id") or item.get("claim_id") or ("C%d" % (i + 1)),
            "text": text,
            "quote": item.get("quote") or item.get("quoted_text") or item.get("cited_quote"),
            "citations": norm_cites,
            "locator": item.get("locator") or {"path": rel_path, "paragraph": None,
                                                "char_start": None, "char_end": None,
                                                "line": item.get("line")},
        }
        for k in ("category", "categories", "problem_category", "suggestion", "severity_hint"):
            if item.get(k) is not None:
                item_out[k] = item.get(k)
        out.append(item_out)
    return out


def pages_from_text(text):
    if not text:
        return []
    # common explicit page separators
    markers = list(re.finditer(
        r"(?:^|\n)\s*(?:<!--\s*page\s*(\d+)\s*-->|\[\[page\s*(\d+)\]\]|"
        r"---+\s*page\s*(\d+)\s*---+|#{1,6}\s*page\s*(\d+)\s*$|\[page\s*(\d+)\])",
        text, re.I))
    if markers:
        pages = []
        first = text[:markers[0].start()]
        if first.strip():
            pages.append({"page": 1, "text": first.strip()})
        for i, m in enumerate(markers):
            num = next(g for g in m.groups() if g)
            start = m.end()
            end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
            pages.append({"page": int(num), "text": text[start:end].strip()})
        return pages
    if "\f" in text:
        return [{"page": i + 1, "text": part.strip()} for i, part in enumerate(text.split("\f")) if part.strip()]
    return [{"page": 1, "text": text.strip()}]


def read_pdf_pages(path):
    try:
        import fitz  # PyMuPDF
    except Exception:
        return None, "pymupdf_unavailable"
    try:
        doc = fitz.open(path)
        pages = []
        for i, p in enumerate(doc):
            pages.append({"page": i + 1, "text": p.get_text("text").strip()})
        doc.close()
        return pages, None
    except Exception as exc:
        return None, "pdf_error:%s" % type(exc).__name__


def normalize_source_entry(entry, input_dir, file_path=None, default_id=None, allow_file_path=False):
    """Return a source record with pages and a provenance hash when available.

    A JSON container file (sources.json/references.json) is never treated as
    the full text of each metadata entry; only explicit entry text/pages or a
    source-specific file/PDF path may populate pages. Metadata-only entries
    therefore stay full_text_available=False -> not_verified.
    """
    if not isinstance(entry, dict):
        entry = {"text": str(entry)}
    sid = str(entry.get("id") or entry.get("source_id") or entry.get("key") or
              entry.get("citation_key") or default_id or "")
    title = entry.get("title") or entry.get("name") or ""
    authors = entry.get("authors") or entry.get("author") or ""
    year = entry.get("year") or entry.get("date") or ""
    doi = entry.get("doi") or ""
    url = entry.get("url") or ""
    path = entry.get("path") or entry.get("file") or entry.get("pdf")
    if isinstance(path, str) and path and not os.path.isabs(path):
        cand = os.path.join(input_dir, path)
        if os.path.exists(cand):
            path = cand
    if not path and file_path and allow_file_path:
        path = file_path
    pages = entry.get("pages")
    norm_pages = []
    if isinstance(pages, dict):
        for k, v in pages.items():
            try:
                pn = int(k)
            except Exception:
                pn = k
            txt = v.get("text") if isinstance(v, dict) else str(v)
            norm_pages.append({"page": pn, "text": str(txt)})
    elif isinstance(pages, list):
        for i, v in enumerate(pages):
            if isinstance(v, dict):
                pn = v.get("page", i + 1)
                txt = v.get("text", v.get("content", ""))
            else:
                pn, txt = i + 1, str(v)
            norm_pages.append({"page": pn, "text": str(txt)})
    elif isinstance(entry.get("text"), str) or isinstance(entry.get("content"), str):
        norm_pages = pages_from_text(entry.get("text") or entry.get("content"))
    elif path:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".pdf":
            pp, err = read_pdf_pages(path)
            if pp is not None:
                norm_pages = pp
            else:
                entry.setdefault("warnings", []).append(err or "pdf_unreadable")
        elif ext in (".md", ".txt", ".tex", ".json", ".csv", ".tsv"):
            try:
                norm_pages = pages_from_text(C.read_text(path))
            except Exception:
                norm_pages = []
    full_text_available = any(str(p.get("text") or "").strip() for p in norm_pages)
    # provenance path: explicit source file, or the container that carries inline pages/text.
    # A metadata-only entry gets no file provenance and no fake full text.
    prov_path = path
    if not prov_path and file_path and (allow_file_path or full_text_available):
        prov_path = file_path
    rec = {
        "source_id": sid or (os.path.splitext(os.path.basename(prov_path))[0] if prov_path else ""),
        "title": title or (os.path.basename(prov_path) if prov_path else sid),
        "authors": authors, "year": year, "doi": doi, "url": url,
        "path": os.path.relpath(prov_path, input_dir).replace("\\", "/") if prov_path else None,
        "sha256": C.sha256_file(prov_path) if prov_path and os.path.isfile(prov_path) else None,
        "pages": norm_pages,
        "full_text_available": full_text_available,
        "metadata": {k: v for k, v in entry.items()
                     if k not in ("pages", "text", "content")},
        "origin": entry.get("origin") or (
            "inline" if full_text_available and not allow_file_path else
            ("file" if prov_path else "declared")),
    }
    return rec


def collect_sources(input_dir, files, case, manuscript_rel, refs):
    sources = []
    seen = set()

    def add(rec):
        key = rec.get("source_id") or rec.get("path") or rec.get("title")
        if not key or key in seen:
            return
        seen.add(key)
        sources.append(rec)

    # 1) explicit declarations in case.json
    if isinstance(case, dict):
        case_path = os.path.join(input_dir, "case.json")
        for key in ("sources", "references", "library", "reference_list"):
            val = case.get(key)
            if isinstance(val, dict):
                for k, v in val.items():
                    if isinstance(v, dict):
                        v = dict(v)
                        v.setdefault("id", k)
                    add(normalize_source_entry(v, input_dir, file_path=case_path, default_id=str(k)))
            elif isinstance(val, list):
                for i, v in enumerate(val):
                    add(normalize_source_entry(v, input_dir, file_path=case_path, default_id="S%d" % (i + 1)))

    # 2) standalone source/reference files
    for rel, p in files:
        base = os.path.basename(rel).lower()
        low = rel.lower()
        if low == manuscript_rel.lower() or base.startswith("task."):
            continue
        if not (any(tag in base for tag in ("source", "reference", "refs", "library", "corpus")) or
                low.endswith(".pdf")):
            continue
        ext = os.path.splitext(base)[1]
        if ext == ".json":
            obj = C.read_json(p)
            if isinstance(obj, list):
                for i, e in enumerate(obj):
                    add(normalize_source_entry(e, input_dir, file_path=p, default_id="S%d" % (i + 1)))
            elif isinstance(obj, dict):
                # dict keyed by source id, or one source object
                if any(k in obj for k in ("pages", "text", "content", "title", "doi")):
                    add(normalize_source_entry(obj, input_dir, file_path=p))
                else:
                    for k, e in obj.items():
                        if isinstance(e, dict):
                            e = dict(e)
                            e.setdefault("id", k)
                        else:
                            e = {"id": k, "text": str(e)}
                        add(normalize_source_entry(e, input_dir, file_path=p, default_id=str(k)))
        elif ext == ".pdf":
            add(normalize_source_entry({"id": os.path.splitext(base)[0],
                                        "title": os.path.splitext(base)[0]},
                                       input_dir, file_path=p, allow_file_path=True))
        elif ext in (".md", ".txt", ".tex"):
            add(normalize_source_entry({"id": os.path.splitext(base)[0],
                                        "title": os.path.splitext(base)[0]},
                                       input_dir, file_path=p, allow_file_path=True))

    # 3) bibliographic entries from the manuscript's reference list
    for r in refs or []:
        sid = str(r.get("key"))
        if sid and not any(s.get("source_id") == sid for s in sources):
            add({
                "source_id": sid,
                "title": (r.get("text") or "")[:200],
                "authors": "", "year": "", "doi": "", "url": "",
                "path": manuscript_rel, "sha256": None, "pages": [],
                "full_text_available": False,
                "metadata": {"reference_entry": r.get("text") or ""},
                "origin": "manuscript_reference_list",
            })
    return sources


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    input_dir, work = os.path.abspath(args.input), os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    case = C.read_json(os.path.join(input_dir, "case.json"), default={})
    if not isinstance(case, dict):
        case = {}
    task_text = ""
    for name in ("task.md", "task.txt", "requirement.md", "requirements.md", "instructions.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            task_text = C.read_text(p)
            break
    files = C.iter_input_files(input_dir)
    file_rows = []
    for rel, p in files:
        file_rows.append({"path": rel, "bytes": os.path.getsize(p),
                          "sha256": C.sha256_file(p),
                          "kind": os.path.splitext(rel)[1].lower().lstrip(".") or "none"})
    warnings = []
    ms_path = find_manuscript(input_dir, files, case)
    claims, refs = None, []
    ms_rel = None
    ms_sha = None
    if isinstance(case, dict) and (case.get("claims") or case.get("claims_md")):
        obj = case.get("claims") or case.get("claims_md")
        claims = parse_explicit_claims(obj, "case.json")
        refs = parse_reference_list(task_text)
        ms_rel, ms_sha = "case.json", C.sha256_file(os.path.join(input_dir, "case.json"))
    if ms_path:
        ms_rel = os.path.relpath(ms_path, input_dir).replace("\\", "/")
        ms_sha = C.sha256_file(ms_path)
        ext = os.path.splitext(ms_path)[1].lower()
        if ext == ".json":
            obj = C.read_json(ms_path)
            explicit = parse_explicit_claims(obj, ms_rel)
            if explicit is not None:
                claims = explicit
                refs = parse_reference_list(task_text)
            else:
                txt = C.read_text(ms_path)
                claims, refs = parse_manuscript_text(txt, ms_rel)
        else:
            txt = C.read_text(ms_path)
            claims, refs = parse_manuscript_text(txt, ms_rel)
    if claims is None:
        claims = []
        warnings.append("manuscript_not_found: no manuscript/claims file detected under input")
    if not task_text:
        warnings.append("task_md_not_found")
    sources = collect_sources(input_dir, files, case, ms_rel or "", refs)
    if not sources:
        warnings.append("sources_not_found: no source/reference text detected under input")
    # Attach full-text availability summary
    summary = {
        "n_files": len(file_rows), "n_claims": len(claims), "n_sources": len(sources),
        "n_sources_with_fulltext": sum(1 for s in sources if s.get("full_text_available")),
        "n_claims_with_citations": sum(1 for c in claims if c.get("citations")),
    }
    materials = {
        "case_id": str(case.get("case_id") or case.get("caseId") or case.get("id") or
                       ("unknown-case" if not isinstance(case, dict) else "unknown-case")),
        "input_dir": input_dir,
        "task_text": task_text,
        "files": file_rows,
        "manuscript": {"path": ms_rel, "sha256": ms_sha,
                       "claims": claims, "references": refs},
        "sources": sources,
        "summary": summary,
        "warnings": warnings,
    }
    C.write_json(os.path.join(work, "materials.json"), materials)
    print("cite_prep: %d files, %d claims, %d sources (fulltext %d)" % (
        len(file_rows), len(claims), len(sources), summary["n_sources_with_fulltext"]))
    if not claims:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
