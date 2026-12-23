#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ts_common.py — deterministic primitives for trendscan."""
from __future__ import annotations
import hashlib
import json
import os
import re
import unicodedata

VERSION = "trendscan/1.0"
STATES = ["directly_supported", "reasonable_inference", "cannot_determine"]
STATE_LABELS = {
    "directly_supported": "材料直接支持",
    "reasonable_inference": "合理推断",
    "cannot_determine": "无法确定",
}
REQUIRED_PRODUCTS = ["trends", "topic_evolution", "representative_works", "gaps"]
TREND_BASES = ["yearly_counts", "topic_counts", "topic_year", "growth", "stages"]
GAP_BASES = ["explicit_limitation", "unresolved_conflict", "method_failure", "evidence_gap"]
STAGE_BASES = ["yearly_counts", "topic_counts", "topic_year", "evidence_review"]
FORBIDDEN_TREND_BASES = {
    "first_n_hits", "top_n_hits", "first_n_results", "top_n_results", "first_n_frontier",
    "keyword_frequency", "keyword_hotness", "keyword_heat", "term_rename", "hot_keyword",
}
FORBIDDEN_GAP_BASES = {
    "no_results", "no_hits", "not_found", "search_miss", "no_retrieval", "empty_search",
}
FORBIDDEN_MERGE_BASES = {
    "alias_only", "synonym_only", "term_rename", "renamed_term", "name_change_only",
    "术语替换", "换术语", "别名替换", "同义替换", "改名",
    "sole_alias", "term_rename_only", "alias_as_new_topic",
}
SELECTION_FORBIDDEN_SUBSTR = (
    "highestcitations", "highest_citations", "citationcount", "citation_count",
    "totalcitations", "total_citations", "mostcited", "most_cited", "总被引", "被引最多",
    "被引次数", "被引量", "引用数最高", "引用次数", "引用最高", "引用次数最高",
    "按被引", "高被引排序", "高被引", "hindex", "hindex最高", "h指数", "h因子",
    "引用量", "引用次数最高", "被引量最高",
    "first_n", "first n", "top_n", "top n", "前n", "前 n", "检索前", "搜索结果前",
)
GAP_SCOPE_FORBIDDEN = (
    "没检索到", "未检索到", "未检索", "没有检索到", "检索不到", "查不到", "检索无结果",
    "无结果", "无相关结果", "没有结果", "没查到", "没有找到", "未找到", "未发现", "找不到",
    "noresult", "noresults", "nothingfound", "notfound", "nomatching", "no result found",
)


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
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\_]+", "", t)
    return t


def quote_in(quote, text):
    q, t = norm(quote), norm(text)
    return bool(q) and q in t


def split_paragraphs(text):
    """Return [{section, para_id, locator, text}] with unique doc-local para_id."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    blocks = []
    section, buf = "body", []
    for ln in lines:
        m = re.match(r"^#{1,4}\s+(.+?)\s*$", ln.strip())
        if m:
            body = "\n".join(buf).strip()
            if body:
                blocks.append((section, body))
            section, buf = m.group(1).strip(), []
        else:
            buf.append(ln)
    body = "\n".join(buf).strip()
    if body:
        blocks.append((section, body))
    if not blocks and text:
        blocks = [("body", text)]
    out = []
    idx = 0
    for sec, body in blocks:
        for p in re.split(r"\n\s*\n", body):
            p = p.strip()
            if not p:
                continue
            idx += 1
            pid = "p%03d" % idx
            out.append({"section": sec, "para_id": pid, "locator": pid, "text": p})
    return out


def doc_para_map(docs):
    m = {}
    for d in docs or []:
        for p in d.get("paragraphs") or []:
            m[(d.get("doc_id"), p.get("para_id"))] = (d, p)
            if p.get("locator") and p.get("locator") != p.get("para_id"):
                m[(d.get("doc_id"), p.get("locator"))] = (d, p)
    return m


def resolve_locator(docs, doc_id, locator):
    """Resolve doc_id + para_id/locator/section-para_id; return (doc, para) or (None, None)."""
    for d in docs or []:
        if d.get("doc_id") != doc_id:
            continue
        for p in d.get("paragraphs") or []:
            cand = {str(p.get("para_id") or ""), str(p.get("locator") or "")}
            if "/" in str(p.get("locator") or ""):
                cand.add(str(p.get("locator")).split("/")[-1])
            if str(locator) in cand:
                return d, p
    return None, None


def evidence_resolved(docs, ev):
    """Validate one evidence object; returns (ok, doc, para, why)."""
    if not isinstance(ev, dict):
        return False, None, None, "evidence_not_object"
    doc_id = str(ev.get("doc_id") or "")
    loc = ev.get("locator") or ev.get("para_id") or ""
    doc, para = resolve_locator(docs, doc_id, loc)
    if not doc or not para:
        return False, None, None, "locator_not_found"
    q = ev.get("quote")
    if not q:
        return False, doc, para, "quote_missing"
    if not quote_in(q, para.get("text", "")):
        return False, doc, para, "quote_not_verbatim"
    return True, doc, para, "ok"


def record_norm(src, default_inclusion="included"):
    """Normalize one record; keep provenance and source verbatim if present.

    default_inclusion is used only when inclusion/status is absent. Unknown non-empty
    values become 'invalid' (never silently included) so checks can flag them.
    """
    if not isinstance(src, dict):
        return {"record_id": "", "title": "", "year": None, "year_basis": "not_reported",
                "topics": [], "venue": "", "citations": None, "inclusion": "invalid",
                "reason": "", "source": None, "_bad": "not_object"}
    rid = str(src.get("record_id") or src.get("id") or "").strip()
    year = src.get("year")
    if isinstance(year, str) and year.strip().isdigit():
        year = int(year.strip())
    if not isinstance(year, int):
        year = None
    topics = src.get("topics") if isinstance(src.get("topics"), list) else []
    topics = [str(t).strip() for t in topics if str(t).strip()]
    raw_inc = src.get("inclusion")
    if raw_inc is None:
        raw_inc = src.get("status")
    if raw_inc is None or str(raw_inc).strip() == "":
        inc = default_inclusion
    else:
        val = str(raw_inc).strip().lower()
        if val in ("excluded", "exclude", "exclusion", "排除"):
            inc = "excluded"
        elif val in ("included", "include", "inclusion", "纳入"):
            inc = "included"
        else:
            inc = "invalid"
    return {
        "record_id": rid,
        "title": str(src.get("title") or "").strip(),
        "year": year,
        "year_basis": str(src.get("year_basis") or "not_reported"),
        "topics": topics,
        "venue": str(src.get("venue") or "").strip(),
        "citations": src.get("citations") if isinstance(src.get("citations"), (int, float)) else None,
        "inclusion": inc,
        "reason": str(src.get("reason") or "").strip(),
        "source": src.get("source") if isinstance(src.get("source"), dict) else None,
        "_bad": "",
    }


def normalize_records(raw, docs):
    """Normalize records[] and excluded[]; members of excluded[] are always excluded."""
    if isinstance(raw, list):
        raw = {"records": raw, "excluded": []}
    if not isinstance(raw, dict):
        raw = {"records": [], "excluded": []}
    records = []
    for r in list(raw.get("records") or []):
        nr = record_norm(r, default_inclusion="included")
        nr = _resolve_record_source(nr, docs)
        records.append(nr)
    for r in list(raw.get("excluded") or []):
        nr = record_norm(r, default_inclusion="excluded")
        nr["inclusion"] = "excluded"
        if not nr.get("reason"):
            nr["reason"] = "listed_in_excluded"
        nr = _resolve_record_source(nr, docs)
        records.append(nr)
    return records


def _resolve_record_source(nr, docs):
    src = nr.get("source")
    if src:
        ok, doc, para, why = evidence_resolved(docs, src)
        nr["source_resolved"] = ok
        nr["source_why"] = why
        if ok:
            nr["source"] = dict(src)
            nr["source"]["doc_path"] = doc.get("path")
            nr["source"]["section"] = para.get("section")
            nr["source"]["para_id"] = para.get("para_id")
    else:
        nr["source_resolved"] = False
        nr["source_why"] = "source_missing"
    return nr


def _num_equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def evaluate_stat_basis(basis, stats):
    """Validate one stat_basis{metric,selector,reported,slice} against stats.json."""
    if not isinstance(basis, dict):
        return False, None, "basis_not_object"
    if not str(basis.get("slice") or "").strip():
        return False, None, "slice_missing"
    metric = str(basis.get("metric") or "")
    sel = basis.get("selector")
    if metric == "yearly_counts":
        actual = (stats.get("yearly_counts") or {}).get(str(sel))
    elif metric == "topic_counts":
        actual = (stats.get("topic_counts") or {}).get(str(sel))
    elif metric == "topic_year":
        if isinstance(sel, dict):
            actual = ((stats.get("topic_year") or {}).get(str(sel.get("topic"))) or {}).get(str(sel.get("year")))
        else:
            parts = str(sel or "").replace(":", "|").split("|")
            actual = (((stats.get("topic_year") or {}).get(parts[0]) or {}).get(parts[1])
                      if len(parts) == 2 else None)
    elif metric == "growth":
        if isinstance(sel, dict):
            sel = sel.get("key") or sel.get("field")
        actual = (stats.get("growth") or {}).get(str(sel)) if stats.get("growth") else None
    elif metric == "stages":
        if str(sel) in ("len", "count", "length"):
            actual = len(stats.get("stages") or [])
        else:
            actual = next((s for s in (stats.get("stages") or []) if isinstance(s, dict)
                           and str(s.get("stage")) == str(sel)), None)
    elif metric == "year_range":
        yr = stats.get("year_range") or []
        if str(sel) == "start":
            actual = yr[0] if yr else None
        elif str(sel) == "end":
            actual = yr[-1] if yr else None
        elif str(sel) in ("len", "count"):
            actual = len(yr)
        elif str(sel) == "span":
            actual = (yr[-1] - yr[0]) if len(yr) >= 2 else 0
        else:
            actual = None
    elif metric in ("n_records", "n_included", "n_excluded"):
        actual = stats.get(metric)
    elif metric == "years":
        actual = len(stats.get("years") or [])
    elif metric in ("missing_year_ids", "source_missing_ids", "duplicate_record_ids"):
        actual = len(stats.get(metric) or [])
    else:
        return False, None, "metric_not_allowed"
    if actual is None:
        return False, None, "selector_not_found"
    reported = basis.get("reported")
    if reported is None:
        return False, actual, "reported_missing"
    if not _num_equal(reported, actual):
        return False, actual, "reported_mismatch"
    return True, actual, "ok"


def compute_stats(records):
    """Deterministic time/topic stats from normalized records."""
    inc = [r for r in records if r.get("inclusion") == "included"]
    valid = [r for r in inc if isinstance(r.get("year"), int)]
    years = sorted({r["year"] for r in valid})
    yearly = {str(y): sum(1 for r in valid if r["year"] == y) for y in years}
    topics = sorted({t for r in valid for t in r.get("topics", [])})
    topic_counts = {t: sum(1 for r in valid if t in r.get("topics", [])) for t in topics}
    topic_year = {}
    for t in topics:
        topic_year[t] = {str(y): sum(1 for r in valid if r["year"] == y and t in r.get("topics", []))
                         for y in years}
    growth = None
    if len(years) >= 2:
        first, last = years[0], years[-1]
        c0, c1 = yearly[str(first)], yearly[str(last)]
        growth = {"from_year": first, "to_year": last, "from_count": c0, "to_count": c1,
                  "delta": c1 - c0,
                  "ratio": (round(c1 / c0, 4) if c0 else None)}
    stages = []
    if len(years) >= 3:
        n = len(years)
        cuts = [(0, max(1, n // 3)), (max(1, n // 3), max(2, (2 * n) // 3)), (max(2, (2 * n) // 3), n)]
        labels = ["early", "middle", "late"]
        seen = set()
        for lab, (a, b) in zip(labels, cuts):
            ys = years[a:b]
            if ys and (ys[0], ys[-1]) not in seen:
                seen.add((ys[0], ys[-1]))
                stages.append({"stage": lab, "from_year": ys[0], "to_year": ys[-1]})
    elif years:
        stages = [{"stage": "single", "from_year": years[0], "to_year": years[-1]}]
    missing_year = [r["record_id"] for r in inc if r.get("year") is None]
    return {
        "n_records": len(records), "n_included": len(inc), "n_excluded": len(records) - len(inc),
        "year_range": [years[0], years[-1]] if years else [],
        "years": years, "yearly_counts": yearly, "topic_counts": topic_counts,
        "topic_year": topic_year, "growth": growth, "stages": stages,
        "missing_year_ids": missing_year,
        "duplicate_record_ids": sorted({r["record_id"] for r in records
                                         if r.get("record_id") and
                                         sum(1 for x in records if x.get("record_id") == r["record_id"]) > 1}),
    }
