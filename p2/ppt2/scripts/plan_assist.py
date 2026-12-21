#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a deterministic plan.json skeleton from paper.json.

The narrative step still belongs to the model, but everything that can be derived
from the paper — page order, per-slide claims taken from real sentences, figure
and table pages with verbatim captions, evidence anchors with page numbers —
is cheap to derive and easy to get wrong by hand. This script produces a plan
that already validates, so the model only has to sharpen the wording.

Every `evidence[].quote` is verified to be a literal substring of the source
page text; a quote that cannot be verified is dropped and recorded in the report
instead of being invented.

Usage:
  python plan_assist.py paper.json --out plan.json [--case case.json]
                                   [--max-slides 10] [--json assist.json]

  --case case.json 里的固定页数（slide_count / num_slides / page_count / slides / 页数，
  或 dict.count）会被读作页数预算，并写入 deck.slide_count（题面 fixed slide count 是硬约束）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_paper import norm, dehyphen  # noqa: E402

SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")

PRIORITY_SECTIONS = [
    ("problem", ("abstract", "introduction", "background", "motivation")),
    ("method", ("method", "methods", "approach", "methodology", "model",
                "architecture", "framework", "system", "proposed")),
    ("results", ("experiment", "experiments", "evaluation", "results",
                 "analysis", "ablation", "comparison")),
    ("limits", ("limitation", "limitations", "discussion", "conclusion",
                "conclusions", "future work")),
]

CLAIM_VERBS = re.compile(
    r"\b(we|this paper|this work|our|the (?:paper|model|method|approach))\b", re.I)
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\s*%|\bF1\b|\bBLEU\b|\baccuracy\b|\bEM\b", re.I)
HEADING_WORD_SET = {
    "abstract", "introduction", "related work", "background", "method",
    "methods", "methodology", "approach", "experiments", "experimental setup",
    "results", "results and discussion", "discussion", "analysis",
    "conclusion", "conclusions", "limitations", "future work", "model",
    "architecture", "framework", "system", "proposed", "evaluation",
    "ablation studies", "training", "pre-training",
}


def load_json(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def case_slide_count(case):
    """Read the fixed slide count from case.json (never guesses)."""
    if not isinstance(case, dict):
        return None
    for k in ("slide_count", "num_slides", "page_count", "slides", "页数"):
        v = case.get(k)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        if isinstance(v, dict):
            c = v.get("count")
            if isinstance(c, int) and not isinstance(c, bool):
                return c
    return None


def case_minutes(case):
    """Read the fixed duration from case.json across common field names.

    The public case fixture uses `minutes`; other organizers write
    `duration_min` / `duration` / `time_limit` / Chinese `时长`.  Missing the
    value silently made the skeleton claim 12 minutes, so a 4-minute talk was
    checked against a 12-minute budget.
    """
    if not isinstance(case, dict):
        return None
    for k in ("minutes", "duration_min", "duration", "time_limit",
              "time_limit_min", "minutes_total", "时长", "汇报时长"):
        v = case.get(k)
        if isinstance(v, dict):
            for sub in ("value", "minutes", "count"):
                if isinstance(v.get(sub), (int, float)) and not isinstance(v.get(sub), bool):
                    return float(v[sub]) if not float(v[sub]).is_integer() else int(v[sub])
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            return float(v) if not float(v).is_integer() else int(v)
        if isinstance(v, str):
            m = re.search(r"\d+(?:\.\d+)?", v)
            if m:
                x = float(m.group(0))
                if x > 0:
                    return int(x) if x.is_integer() else x
    return None


def case_audience(case):
    """Read the fixed audience from case.json without inventing one."""
    if not isinstance(case, dict):
        return ""
    for k in ("audience", "target_audience", "audience_text", "听众", "受众", "对象"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict):
            bits = [str(v.get(x) or "").strip() for x in
                    ("name", "label", "description", "text", "value", "受众", "名称")]
            bits = [b for b in bits if b]
            if bits:
                return " ".join(dict.fromkeys(bits))
        if isinstance(v, list):
            bits = [str(x).strip() for x in v if str(x).strip()]
            if bits:
                return "、".join(bits)
    return ""


def _first(d, keys, default=None):
    if not isinstance(d, dict):
        return default
    for k in keys:
        v = d.get(k)
        if isinstance(v, str):
            if v.strip():
                return v.strip()
        elif v is not None:
            return v
    return default


def normalize_paper(paper, base_dir=None):
    """Normalize common `material.json` shapes into extract_paper's paper.json.

    Organizers may provide `page_text` as a list, a page-number dict, or
    `{"page": n, "text": ...}` records; sections may use `heading/content`
    instead of `title/text`; figures may use `path`/`file` instead of `image`.
    The old `page_index()` assumed `.items()` and crashed on list input.  All
    values kept here are the input's own text — nothing is synthesized as a
    scientific claim.
    """
    if not isinstance(paper, dict):
        return {}
    out = dict(paper)
    # ---- page_text: dict / list / single string -> {str(page): text}
    raw_pages = out.get("page_text")
    pages = {}
    if isinstance(raw_pages, dict):
        for k, v in raw_pages.items():
            try:
                pno = int(k)
            except (TypeError, ValueError):
                m = re.search(r"\d+", str(k))
                if not m:
                    continue
                pno = int(m.group(0))
            if isinstance(v, dict):
                v = _first(v, ("text", "content", "body", "page_text", "texts"), "")
                if isinstance(v, list):
                    v = "\n".join(str(x) for x in v)
            pages[pno] = str(v or "")
    elif isinstance(raw_pages, list):
        for i, v in enumerate(raw_pages, 1):
            if isinstance(v, dict):
                pno = _first(v, ("page", "page_no", "page_number", "pnum", "index"), i)
                try:
                    pno = int(pno)
                except (TypeError, ValueError):
                    pno = i
                body = _first(v, ("text", "content", "body", "page_text"), "")
                if isinstance(body, list):
                    body = "\n".join(str(x) for x in body)
                pages[pno] = str(body or "")
            else:
                pages[i] = str(v or "")
    elif isinstance(raw_pages, str):
        pages[1] = raw_pages
    if pages:
        out["page_text"] = {str(k): pages[k] for k in sorted(pages)}

    # ---- sections: list/dict with title/text aliases
    raw_secs = out.get("sections")
    secs = []
    if isinstance(raw_secs, dict):
        for k, v in raw_secs.items():
            if isinstance(v, dict):
                d = dict(v)
            elif isinstance(v, str):
                d = {"text": v}
            else:
                continue
            title = _first(d, ("title", "heading", "name", "section",
                               "section_title", "标题"), str(k))
            text = _first(d, ("text", "content", "body", "paragraphs", "summary",
                              "内容", "正文"), "")
            if isinstance(text, list):
                text = "\n".join(str(x) for x in text)
            page = _first(d, ("page", "page_no", "start_page", "pnum", "页码"), 1)
            try:
                page = int(page)
            except (TypeError, ValueError):
                page = 1
            level = _first(d, ("level", "depth"), 1)
            try:
                level = int(level)
            except (TypeError, ValueError):
                level = 1
            secs.append({"title": str(title), "text": str(text), "page": page,
                         "level": level})
    elif isinstance(raw_secs, list):
        for i, v in enumerate(raw_secs, 1):
            if isinstance(v, dict):
                d = dict(v)
            elif isinstance(v, str):
                d = {"title": "", "text": v}
            else:
                continue
            title = _first(d, ("title", "heading", "name", "section",
                               "section_title", "标题"), "Section %d" % i)
            text = _first(d, ("text", "content", "body", "paragraphs", "summary",
                              "内容", "正文"), "")
            if isinstance(text, list):
                text = "\n".join(str(x) for x in text)
            page = _first(d, ("page", "page_no", "start_page", "pnum", "页码"), 1)
            try:
                page = int(page)
            except (TypeError, ValueError):
                page = 1
            level = _first(d, ("level", "depth"), 1)
            try:
                level = int(level)
            except (TypeError, ValueError):
                level = 1
            secs.append({"title": str(title), "text": str(text), "page": page,
                         "level": level})
    out["sections"] = secs

    # ---- fallback: only page_text was supplied -> use pages as sections so
    # plan_assist still produces a verifiable framing instead of an empty deck.
    if not out["sections"] and pages:
        synth = []
        for pno in sorted(pages):
            lines = [ln.strip() for ln in pages[pno].splitlines() if ln.strip()]
            title = lines[0] if lines and len(lines[0]) <= 80 else "Page %d" % pno
            synth.append({"title": title, "text": pages[pno], "page": pno,
                          "level": 1})
        out["sections"] = synth
        out["_sections_from_pages"] = True

    # ---- figures/tables: list or dict, image/path/file aliases
    for key in ("figures", "tables"):
        raw = out.get(key)
        items = []
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("id", str(k))
                else:
                    continue
                items.append(d)
        elif isinstance(raw, list):
            items = [dict(v) if isinstance(v, dict) else {"caption": str(v)}
                     for v in raw]
        norm_items = []
        for i, d in enumerate(items, 1):
            img = _first(d, ("image", "path", "file", "src", "image_path", "图片"), "")
            if isinstance(img, str) and img:
                if base_dir and not os.path.isabs(img):
                    cand = os.path.normpath(os.path.join(base_dir, img))
                    if os.path.exists(cand):
                        img = cand
            d["image"] = img
            if not d.get("label"):
                d["label"] = _first(d, ("name", "id"), "%s %d" % (
                    "Figure" if key == "figures" else "Table", i))
            if not d.get("caption"):
                d["caption"] = _first(d, ("text", "title", "description", "说明"), "")
            if key == "tables" and d.get("rows") is None:
                rows = _first(d, ("data", "cells", "matrix"), None)
                if rows is not None:
                    d["rows"] = rows
            if key == "tables":
                rows = d.get("rows") or []
                if isinstance(rows, list) and rows:
                    d.setdefault("n_rows", len(rows))
                    d.setdefault("n_cols", max((len(r) for r in rows
                                                if isinstance(r, (list, tuple))), default=0))
            try:
                d["page"] = int(_first(d, ("page", "page_no", "pnum"), 1))
            except (TypeError, ValueError):
                d["page"] = 1
            if not d.get("id"):
                d["id"] = "%s_%d" % ("fig" if key == "figures" else "tab", i)
            norm_items.append(d)
        out[key] = norm_items

    meta = dict(out.get("meta") or {})
    if not meta.get("title"):
        t = _first(out, ("title", "paper_title"), "")
        if not t and pages.get(1):
            lines = [ln.strip() for ln in pages[1].splitlines() if ln.strip()]
            if len(lines) >= 2:
                cand = lines[0]
                low = cand.lower()
                looks_title = (6 <= len(cand) <= 120 and "。" not in cand
                               and not low.startswith(("abstract", "摘要", "introduction")))
                if looks_title:
                    t = cand
        if t:
            meta["title"] = t
        elif not meta.get("pdf_title"):
            meta["title"] = ""
    if pages and not meta.get("pages"):
        meta["pages"] = len(pages)
    out["meta"] = meta
    return out


def page_index(paper):
    """{page_no: normalized text} plus a whitespace-free variant for glued PDFs."""
    pages, flat = {}, {}
    for k, v in (paper.get("page_text") or {}).items():
        try:
            pno = int(k)
        except (TypeError, ValueError):
            continue
        body = norm(v)
        pages[pno] = body
        flat[pno] = re.sub(r"\s+", "", body)
    return pages, flat


def _page_order(pages, hint):
    return sorted(pages, key=lambda p: (abs(p - hint), p))


def find_quote(text, pages, flat, hint=1, min_chars=40):
    """Locate `text` (or a shorter prefix of it) on a real page.

    Returns (page, exact_quote) or None. Nothing is returned unless the string
    really occurs in that page's text, so a returned quote is always verifiable.
    """
    if not text:
        return None
    cand = [text]
    words = text.split()
    for cut in (30, 24, 18, 12, 8):
        if len(words) > cut:
            cand.append(" ".join(words[:cut]))
    seen = set()
    for frag in cand:
        frag = norm(frag).rstrip("…,;:")
        if len(frag) < min_chars and frag != cand[0]:
            continue
        if len(frag) < 24 or frag in seen:
            continue
        seen.add(frag)
        flat_frag = re.sub(r"\s+", "", frag)
        for pno in _page_order(pages, hint):
            if frag in pages[pno]:
                return pno, frag
        for pno in _page_order(pages, hint):
            if len(flat_frag) >= 24 and flat_frag in flat[pno]:
                return pno, frag
    return None


def sentences(text):
    text = norm(dehyphen(text))
    return [s.strip() for s in SENT_SPLIT.split(text) if len(s.strip()) > 25]


def pick_quote(section, pages, flat, limit=160):
    """Longest verified sentence from the section, anchored to its true page."""
    best = None
    for sent in sentences(section.get("text", "")):
        for cand in ([sent] if len(sent) <= limit
                     else [sent[:limit].rsplit(" ", 1)[0]]):
            hit = find_quote(cand, pages, flat, section.get("page", 1))
            if hit and (best is None or len(hit[1]) > len(best[1])):
                best = hit
    if best:
        return best
    return find_quote(norm(section.get("text", ""))[:limit], pages, flat,
                      section.get("page", 1))


SKIP_SECTIONS = ("references", "reference", "bibliography", "acknowledgments",
                 "acknowledgements", "附录", "参考文献", "致谢")
MIN_SECTION_CHARS = 40
LEAD_NUM_RE = re.compile(r"^\d+(?:\.\d+)+")
URL_RE = re.compile(r"https?://|www\.")


def classify(section):
    low = section["title"].lower().strip(" .:0123456789")
    if any(k in low for k in SKIP_SECTIONS):
        return "other"
    for tag, keys in PRIORITY_SECTIONS:
        for k in keys:
            if k in low:
                return tag
    return "other"


def useful_sections(sections):
    """Drop author fragments and other noise, keep sections worth a slide."""
    out = []
    for s in sections:
        low = s["title"].lower().strip()
        if any(k in low for k in SKIP_SECTIONS):
            continue
        body = (s.get("text") or "").strip()
        if len(body) < MIN_SECTION_CHARS:
            # keep only genuine structural headings with little text
            if not (low.strip(" .:0123456789") in HEADING_WORD_SET
                    or re.match(r"^\d+(\.\d+)?\s", s["title"])
                    or re.match(r"^\d+(?:\.\d+)+", s["title"])):
                continue
        if s["title"].endswith(".") and not re.match(r"^[\d.\s]", s["title"]):
            continue
        out.append(s)
    return out


def best_by_tag(sections):
    """One representative section per narrative role (prefer the fullest one)."""
    out = {}
    for s in sections:
        tag = classify(s)
        if tag == "other":
            continue
        cur = out.get(tag)
        if cur is None:
            out[tag] = s
        else:
            # prefer a level-1 section, then the one with the most body text
            key_new = (0 if s.get("level", 1) == 1 else 1, -len(s.get("text") or ""))
            key_cur = (0 if cur.get("level", 1) == 1 else 1, -len(cur.get("text") or ""))
            if key_new < key_cur:
                out[tag] = s
    return out


CLAUSE_SPLIT = re.compile(r"(?<=[;,])\s+(?=(?:and|but|while|whereas|which|that|yet|so)\b|[A-Z])")


def clause_candidates(sent, limit):
    """Long abstract sentences still yield a usable slide line: cut at a clause."""
    parts = [p for p in CLAUSE_SPLIT.split(sent) if len(p) >= 30]
    out = []
    for p in parts:
        if len(p) <= limit:
            out.append(p)
        else:
            cut = p[:limit].rsplit(" ", 1)[0]
            if len(cut) >= 30:
                out.append(cut)
    return out


def bullets_from(section, pages, flat, n=4, limit=76):
    """Short, verifiable phrases taken from the section's own text."""
    out = []
    for sent in sentences(section.get("text", "")):
        if len(sent) < 30 or URL_RE.search(sent):
            continue
        if LEAD_NUM_RE.match(sent):        # "4.1 GLUE The General ..." 小节标记
            continue
        pieces = [sent] if len(sent.split()) <= 28 else clause_candidates(sent, limit)
        for piece in pieces:
            body = piece if len(piece) <= limit else piece[:limit].rsplit(" ", 1)[0]
            body = body.lstrip("•·-–—*▪ ").strip()
            body = re.sub(r"^\d{1,2}(?=[A-Z])", "", body).strip()   # 上标脚注编号
            if len(body) < 24:
                continue
            # a fragment that starts mid-sentence reads as an accident on a slide
            if body[0].islower() and not re.match(r"^[a-z]+\(|^[A-Z]{2,}", body):
                continue
            # verify the text as it appears in the paper, before adding the cut
            # mark: the ellipsis we append is not in the source and never matches
            if not find_quote(body, pages, flat, section.get("page", 1)):
                continue
            text = body if body == sent else body.rstrip(" ,;:.") + "…"
            if any(text == b["text"] for b in out):
                continue
            out.append({"text": text, "level": 0})
            if len(out) >= n:
                return out
    return out


def claim_from(section, fallback):
    for sent in sentences(section.get("text", "")):
        if CLAIM_VERBS.search(sent) and 40 <= len(sent) <= 170:
            return sent[:150]
    for sent in sentences(section.get("text", "")):
        if 40 <= len(sent) <= 170:
            return sent[:150]
    return fallback


def notes_for(kind, title, evidence):
    """Draft speaker notes: transition + emphasis + likely question."""
    ev = evidence[0] if evidence else {}
    where = ("%s（p.%s）" % (ev.get("label") or ev.get("kind", ""), ev.get("page", ""))
             if ev else "论文正文")
    return ("过渡：上一页交代了背景，这一页落到%s。强调：这里只陈述论文自身给出的"
            "内容，依据见 %s；如有追问，先回到该页原文再回答，不要替作者补充未报告的"
            "实验或数值。" % (title, where))


def fallback_method(sections, taken):
    """A paper often names the method section after its own model (e.g. "BERT")."""
    taken_ids = {id(s) for s in taken}
    cands = []
    for s in sections:
        if id(s) in taken_ids or classify(s) != "other":
            continue
        low = s["title"].lower().strip()
        if any(k in low for k in SKIP_SECTIONS) or len(s.get("text") or "") < 800:
            continue
        if s.get("level", 1) != 1:
            continue
        cands.append(s)
    if not cands:
        return None
    # prefer a section on the early pages (method usually follows related work)
    cands.sort(key=lambda s: (0 if 2 <= s["page"] <= 8 else 1, -len(s.get("text") or "")))
    return cands[0]


def shorten(text, n):
    """Cut at a word boundary and mark the cut, instead of chopping mid-word."""
    text = norm(text)
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0].rstrip(" ,;:.")
    return (cut or text[:n].rstrip()) + "…"


def _fmt_minutes(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(x)) if x.is_integer() else ("%g" % x)


def compose_cover_subtitle(audience, minutes, language="zh"):
    """Compose the cover subtitle from case facts only (no invented venue)."""
    if not audience or minutes in (None, ""):
        return ""
    lang = str(language or "").strip().lower()
    en = lang.startswith("en") or (not lang and all(ord(c) < 128 for c in audience))
    if en:
        return "%s · %s min" % (audience, _fmt_minutes(minutes))
    return "%s · %s 分钟" % (audience, _fmt_minutes(minutes))


def build(paper, case, max_slides, want_figures, want_tables):
    paper = normalize_paper(paper)
    meta = paper.get("meta", {})
    pages, flat = page_index(paper)
    sections = paper.get("sections", [])
    figures = paper.get("figures", [])
    tables = paper.get("tables", [])
    title = meta.get("title") or meta.get("pdf_title") or "未命名论文"
    fixed_count = case_slide_count(case)
    case_min = case_minutes(case)
    case_aud = case_audience(case)
    language = str(case.get("language") or "zh")
    cover_subtitle = _first(case, ("cover_subtitle", "subtitle", "副标题"), "")
    if not cover_subtitle and case_aud and case_min is not None:
        cover_subtitle = compose_cover_subtitle(case_aud, case_min, language)

    by_tag = best_by_tag(useful_sections(sections))

    slides = []
    warnings = []
    used_quotes = []

    def add(slide):
        slides.append(slide)

    arxiv = ""
    m = re.search(r"(\d{4}\.\d{4,5})", os.path.basename(meta.get("path", "")) or "")
    if m:
        arxiv = "arXiv:%s" % m.group(1)

    add({"id": "s1", "role": "cover", "type": "title", "title": title,
         "subtitle": cover_subtitle, "authors": meta.get("authors", ""), "venue": arxiv,
         "takeaway": "", "evidence": []})

    problem = by_tag.get("problem")
    if problem:
        ev = []
        hit = pick_quote(problem, pages, flat)
        if hit:
            ev.append({"page": hit[0], "kind": "section",
                       "label": problem["title"], "quote": hit[1]})
            used_quotes.append(hit)
        add({"id": "s2", "role": "question", "type": "bullets", "kicker": "01 · 问题",
             "title": problem["title"][:58],
             "claim": claim_from(problem, "本页说明论文要解决的问题与动机。"),
             "bullets": bullets_from(problem, pages, flat, 4),
             "notes": notes_for("problem", "研究问题", ev), "evidence": ev})
    else:
        warnings.append("未识别到摘要/引言章节，问题页由模型补写")

    method = by_tag.get("method") or fallback_method(sections, list(by_tag.values()))
    if method:
        ev = []
        hit = pick_quote(method, pages, flat)
        if hit:
            ev.append({"page": hit[0], "kind": "section",
                       "label": method["title"], "quote": hit[1]})
            used_quotes.append(hit)
        add({"id": "s3", "role": "method", "type": "bullets", "kicker": "02 · 方法",
             "title": method["title"][:58],
             "claim": claim_from(method, "本页说明论文采用的方法主线。"),
             "bullets": bullets_from(method, pages, flat, 4),
             "notes": notes_for("method", "方法", ev), "evidence": ev})
    else:
        warnings.append("未识别到方法章节，方法页由模型补写")

    # an overview figure belongs right after the method framing
    def fig_score(f):
        cap = (f.get("caption") or "").lower()
        s = 0
        for kw in ("overview", "architecture", "framework", "illustration",
                   "procedure", "pipeline", "schematic", "workflow", "model"):
            if kw in cap:
                s += 2
        if f.get("label", "").lower().endswith("1"):
            s += 1
        return -s

    figs = sorted(figures, key=fig_score)[:want_figures]
    figs.sort(key=lambda f: f["page"])
    for i, f in enumerate(figs, start=1):
        cap = norm(f.get("caption") or "")
        ev = []
        hit = find_quote(cap[:200], pages, flat, f["page"], min_chars=30)
        if hit:
            ev.append({"page": hit[0], "kind": "figure", "label": f.get("label", ""),
                       "quote": hit[1]})
            used_quotes.append(hit)
        else:
            warnings.append("%s 的图注无法在页文本中逐字定位（evidence 留空，请人工核对）"
                            % (f.get("label") or f.get("id")))
        # the title already carries the caption head: don't repeat it as subtitle
        head = shorten(cap, 60)
        fig_title = (f.get("label") or "图") + "｜" + (head or "论文插图")
        subtitle = ""
        if head and not fig_title.replace("…", "").endswith(head.replace("…", "")):
            subtitle = head
        add({"id": "f%d" % i, "role": "figure", "type": "figure", "kicker": "03 · 证据",
             "title": fig_title, "subtitle": subtitle,
             "claim": cap[:120] or "本页展示论文原图，按图注陈述。",
             "figure": {"path": f["image"], "label": f.get("label", ""), "caption": cap,
                        "clip": f.get("clip"), "page_size": f.get("page_size")},
             "bullets": [],
             "notes": notes_for("figure", f.get("label", "图"), ev), "evidence": ev})

    # tables without a locatable caption are dropped: an unverifiable table page
    # is worse than a missing one
    tabs = sorted(tables, key=lambda t: -(t.get("n_cols", 0) * t.get("n_rows", 0)))
    tabs = tabs[:max(want_tables * 3, want_tables)]
    tabs.sort(key=lambda t: t["page"])
    picked_tabs = []
    for t in tabs:
        cap = norm(t.get("caption") or "")
        ev = []
        hit = find_quote(cap[:200], pages, flat, t["page"], min_chars=30)
        if hit:
            ev.append({"page": hit[0], "kind": "table", "label": t.get("label", ""),
                       "quote": hit[1]})
        elif t.get("rows"):
            first = " ".join(c for c in t["rows"][0] if c)[:120]
            hit = find_quote(first, pages, flat, t["page"], min_chars=20)
            if hit:
                ev.append({"page": hit[0], "kind": "table", "label": t.get("label", ""),
                           "quote": hit[1]})
        if not ev:
            warnings.append("%s 的表注无法在页文本中逐字定位，已跳过该表页"
                            % (t.get("label") or t.get("id")))
            continue
        used_quotes.append(hit)
        picked_tabs.append((t, cap, ev))
        if len(picked_tabs) >= want_tables:
            break
    for i, (t, cap, ev) in enumerate(picked_tabs, start=1):
        add({"id": "t%d" % i, "role": "table", "type": "figure", "kicker": "04 · 结果",
             "title": (t.get("label") or "表") + "｜" + (shorten(cap, 52) or "论文结果表"),
             "claim": cap[:120] or "本页展示论文结果表，数值按原表照录。",
             "figure": {"path": t.get("image") or "", "label": t.get("label", ""),
                        "caption": cap},
             "bullets": [],
             "notes": notes_for("table", t.get("label", "表"), ev), "evidence": ev})

    results = by_tag.get("results")
    if results:
        ev = []
        hit = pick_quote(results, pages, flat)
        if hit:
            ev.append({"page": hit[0], "kind": "section",
                       "label": results["title"], "quote": hit[1]})
            used_quotes.append(hit)
        add({"id": "s4", "role": "result", "type": "bullets", "kicker": "05 · 结果",
             "title": results["title"][:58],
             "claim": claim_from(results, "本页汇总论文报告的主要结果。"),
             "bullets": bullets_from(results, pages, flat, 4),
             "notes": notes_for("results", "结果", ev), "evidence": ev})

    limits = by_tag.get("limits")
    if limits:
        ev = []
        hit = pick_quote(limits, pages, flat)
        if hit:
            ev.append({"page": hit[0], "kind": "section",
                       "label": limits["title"], "quote": hit[1]})
            used_quotes.append(hit)
        add({"id": "s5", "role": "limitation", "type": "bullets", "kicker": "06 · 局限",
             "title": limits["title"][:58],
             "claim": claim_from(limits, "本页列出论文自述的局限与讨论要点。"),
             "bullets": bullets_from(limits, pages, flat, 3),
             "notes": notes_for("limits", "局限", ev), "evidence": ev})
    else:
        warnings.append("未识别到讨论/结论章节，局限页由模型补写")

    add({"id": "s9", "role": "closing", "type": "closing", "title": "谢谢，欢迎讨论",
         "claim": "", "footer": (arxiv + " · " if arxiv else "") + title[:60],
         "notes": "收口：回到研究问题，用一页内的方式重申主要结果与适用边界，"
                  "再把时间交回给提问。",
         "evidence": []})

    if max_slides and len(slides) > max_slides:
        # keep the narrative skeleton: title, one framing slide, then evidence
        # slides, one discussion slide, then the closing
        order = ["title", "bullets", "figure", "closing"]
        ranked = []
        for want in order:
            for s in slides:
                if s["type"] == want and s not in ranked:
                    ranked.append(s)
        bullets = [s for s in ranked if s["type"] == "bullets"]
        figs_used = [s for s in ranked if s["type"] == "figure"]
        head = [s for s in ranked if s["type"] == "title"]
        tail = [s for s in ranked if s["type"] == "closing"]
        room = max_slides - len(head) - len(tail)
        keep_bullets = bullets[:1] + bullets[1:] if room <= 1 else bullets
        picked = []
        # interleave: framing slides first, then figures, keeping the last bullet
        if room >= 2 and len(bullets) >= 2:
            picked = bullets[:-1]
            room -= len(picked)
        if room > 0:
            picked += figs_used[:room]
            room -= len(picked)
        if room > 0:
            picked += bullets[-1:]
        slides = head + picked[:max_slides - len(head) - len(tail)] + tail
        if slides[-1]["type"] != "closing":
            slides = slides[:max_slides - 1] + tail
        warnings.append("按 max_slides=%d 截断，已保留标题/正文/图/结论页" % max_slides)

    if fixed_count is not None:
        if len(slides) < fixed_count:
            warnings.append(
                "case 要求固定 %d 页，骨架只有 %d 页 —— 模型需补足 %d 页"
                "（fixed slide count 是硬约束，不许改页数约束）"
                % (fixed_count, len(slides), fixed_count - len(slides)))
        if max_slides and max_slides != fixed_count:
            warnings.append(
                "case 要求固定 %d 页，但页数预算为 %d（--max-slides 覆盖了 case 页数）——"
                " validate_plan --case 会按 %d 页精确核对"
                % (fixed_count, max_slides, fixed_count))

    _mainline = {}
    for tag, key in (("problem", "question"), ("method", "method"),
                     ("results", "results"), ("limits", "limitations")):
        sec = by_tag.get(tag)
        if sec:
            excerpt = shorten(claim_from(sec, ""), 160)
            if not excerpt:
                excerpt = shorten(norm(sec.get("text", "")), 140)
            if excerpt:
                _mainline[key] = excerpt
    minutes_out = case_min if case_min is not None else None
    deck = {
        "short_title": shorten(title, 56),
        "kicker": case.get("kicker") or "论文汇报",
        "max_slides": max_slides or len(slides),
        "template": case.get("template_path") or case.get("template"),
        # Missing case facts stay missing (empty/None), never a plausible-looking
        # default: a derived workorder subtitle must not turn 12 min into a claim.
        "audience": case_aud,
        "minutes": minutes_out,
        "duration_min": minutes_out,
        "language": language,
        "source_paper": os.path.basename(meta.get("path", "")),
    }
    if all(k in _mainline for k in ("question", "method", "results", "limitations")):
        deck["mainline"] = _mainline
        deck["mainline_source"] = "plan_assist: verbatim section excerpts"
    if fixed_count is not None:
        deck["slide_count"] = fixed_count
    report = {
        "schema": "plan-assist/v1",
        "slides": len(slides),
        "case_slide_count": fixed_count,
        "case_minutes": case_min,
        "case_audience": case_aud,
        "deck_minutes": minutes_out,
        "cover_subtitle": cover_subtitle,
        "roles_assigned": sum(1 for s in slides if s.get("role")),
        "mainline_auto": "mainline" in deck,
        "sections_from_pages": bool(paper.get("_sections_from_pages")),
        "sections_seen": len(sections),
        "section_titles": [s.get("title") for s in sections],
        "figures_available": len(figures), "figures_used": len(figs),
        "tables_available": len(tables), "tables_used": len(tabs),
        "quotes_verified": len(used_quotes),
        "warnings": warnings,
        "next_steps": [
            "确认 title 页的 subtitle/takeaway（subtitle 已按 case 的受众与时长自动填入，"
            "缺少 case 事实时留空，不要编造）",
            "逐页把 bullets 改写成可讲述的短语（每条 ≤60 字），保留论文里的数字与单位",
            "逐页把 notes 改写成过渡 + 强调 + 追问预案（不要复述页面文字）",
            "确认每页 evidence 的页码与图/表编号，删掉与本页无关的锚点",
            "按 template_map 补 layout/placeholders；role/mainline 已从论文章节派生，可改但不要删",
            "python scripts/validate_plan.py plan.json --paper paper.json --case case.json 必须 status=pass",
        ],
    }
    return {"deck": deck, "slides": slides}, report


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False, )
    ap.add_argument("paper")
    ap.add_argument("--out", default="plan.json")
    ap.add_argument("--case", default=None)
    ap.add_argument("--max-slides", type=int, default=0)
    ap.add_argument("--figures", type=int, default=3)
    ap.add_argument("--tables", type=int, default=2)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    paper = load_json(args.paper)
    if paper:
        paper = normalize_paper(paper, os.path.dirname(os.path.abspath(args.paper)))
    if not paper:
        print(json.dumps({"status": "error", "reason": "paper_json_missing",
                          "path": args.paper}, ensure_ascii=False))
        return 2
    case = load_json(args.case) if args.case else {}
    fixed_count = case_slide_count(case)
    max_slides = args.max_slides or fixed_count or int(case.get("max_slides") or 0)
    plan, report = build(paper, case, max_slides, args.figures, args.tables)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    print(json.dumps({"status": "ok", "out": args.out, **{k: report[k] for k in
                      ("slides", "figures_used", "tables_used", "quotes_verified")}},
                     ensure_ascii=False))
    if report["warnings"]:
        for w in report["warnings"]:
            print("warning:", w)
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
