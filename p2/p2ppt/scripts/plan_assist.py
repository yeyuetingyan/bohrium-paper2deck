#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a deterministic p2ppt plan skeleton from paper_model.json.

The narrative judgement still belongs to the model; everything that can be
derived mechanically from the paper -- role order, claims taken from real
sentences, figure/table pages with verbatim captions, evidence anchors whose
quotes are literal substrings of the paper -- is cheap to derive and easy to
get wrong by hand.  This script emits a plan that already targets the p2ppt
gates (validate_plan.py + evidence_check.py), so the model only has to sharpen
the wording instead of starting from a blank page.

Every `evidence[].quote` is checked against the parsed paper text; anything
that cannot be grounded is dropped and recorded in the report instead of being
invented.

Usage:
  python plan_assist.py paper_model.json --out plan.json [--case case.json]
                         [--max-slides N] [--figures 2] [--tables 1]
                         [--json assist_report.json]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

MAX_CLAIM = 64.0
MAX_BULLET = 56.0

SEC_TAGS = [
    ("problem", ("摘要", "引言", "背景", "abstract", "introduction", "background",
                 "motivation")),
    ("method", ("方法", "材料", "实验", "制备", "表征", "method", "methods",
                "methodology", "experimental", "approach", "fabrication",
                "characterization")),
    ("results", ("结果", "讨论", "性能", "性质", "测试", "稳定", "result",
                 "results", "discussion", "characterization", "performance")),
    ("conclusion", ("结论", "总结", "小结", "conclusion", "conclusions",
                    "summary", "concluding")),
    ("limits", ("局限", "限制", "展望", "limitation", "limitations", "outlook",
                "future work")),
]
SKIP_TITLE_WORDS = ("references", "reference", "bibliography", "acknowledg",
                    "参考文献", "致谢", "附录")
CLAIM_VERBS = re.compile(
    r"(本文|我们|本工作|该工作|本策略|研究表明|结果表明|we |this work|this paper|"
    r"here we|our )", re.I)
BULLET_HINT = re.compile(
    r"(提高|提升|降低|抑制|显示|表明|达到|保持|优于|由|增至|延长|减少|形成|"
    r"改善|证实|说明|归因|存在|需要|未|仅|约|分别|同时)")


def ground_ok(q, model):
    q = C.norm(q)
    if not q:
        return False
    if q in C.norm(model.get("full_text")):
        return True
    qc = C.compact(q)
    return bool(qc) and qc in C.compact(model.get("full_text"))


def safe_cut(text, limit):
    """Cut `text` to <= limit weighted chars without leaving a dangling number."""
    text = C.norm(text)
    if C.cjk_len(text) <= limit:
        return text
    best = None
    for m in re.finditer(r"[，,；;。！？!?、：:]", text):
        frag = text[:m.start()].strip()
        if 8 <= C.cjk_len(frag) <= limit:
            best = frag
    if best:
        return best
    out = ""
    for ch in text:
        if C.cjk_len(out + ch) > limit:
            break
        out += ch
    out = out.rstrip(" ,，;；。.!！?？:：/+-")
    while out and (out[-1].isdigit() or
                   (out[-1].isascii() and (out[-1].isalpha() or out[-1] in ".%/+-"))):
        out = out[:-1].rstrip()
    return out


def clean_claim(text, limit=MAX_CLAIM):
    s = C.norm(text)
    s = re.sub(r"^(摘要|引言|结论|讨论|背景|abstract|introduction)[：:\s]*", "", s, flags=re.I)
    s = safe_cut(s, limit)
    s = s.strip(" ，,；;。.!！?？:：")
    s = s.replace("；", "，").replace(";", "，")
    # one_claim_per_slide rejects two sentence-end marks in one claim
    s = re.sub(r"[。！？!?]+", "，", s).strip("，")
    return s


def shorten_text(text, limit):
    s = C.norm(text)
    if C.cjk_len(s) <= limit:
        return s
    return safe_cut(s, limit)


def section_sentences(model, sid):
    """Grounded prose sentences of one section (table-row blobs excluded)."""
    out = []
    for s in model.get("sentences") or []:
        if s.get("section") != sid:
            continue
        t = C.norm(s.get("text"))
        if not t or "|" in t or len(t) > 260:
            continue
        if not ground_ok(t, model):
            continue
        out.append(t)
    return out


def all_sentences(model):
    out = []
    for s in model.get("sentences") or []:
        t = C.norm(s.get("text"))
        if t and "|" not in t and len(t) <= 260 and ground_ok(t, model):
            out.append(t)
    return out


def classify(title):
    low = (title or "").lower().strip(" .:0123456789")
    if any(k in low for k in SKIP_TITLE_WORDS):
        return "other"
    for tag, keys in SEC_TAGS:
        for k in keys:
            if k in low:
                return tag
    return "other"


def pick_sections(model):
    """Best section per narrative role, skipping empty headings and references."""
    secs = []
    for s in model.get("sections") or []:
        sid = s.get("id")
        text = (model.get("section_text") or {}).get(sid) or ""
        title = s.get("title") or ""
        if any(k in title.lower() for k in SKIP_TITLE_WORDS):
            continue
        if len(text.strip()) < 20:
            continue
        secs.append(s)
    by_tag = {}
    for s in secs:
        tag = classify(s.get("title"))
        if tag == "other":
            continue
        cur = by_tag.get(tag)
        if cur is None:
            by_tag[tag] = s
        else:
            # prefer a level-1 heading, then the fuller body
            def key(x):
                return (0 if x.get("number") and "." not in str(x.get("number")) else 1,
                        -len((model.get("section_text") or {}).get(x["id"]) or ""))
            if key(s) < key(cur):
                by_tag[tag] = s
    # positional fallbacks when a paper uses unusual headings
    body = [s for s in secs if s.get("title") not in ("front",)]
    if "problem" not in by_tag and body:
        by_tag["problem"] = body[0]
    if "method" not in by_tag and len(body) >= 2:
        by_tag["method"] = body[min(1, len(body) - 1)]
    if "results" not in by_tag:
        cands = [s for s in body if s not in by_tag.values()]
        if cands:
            by_tag["results"] = cands[len(cands) // 2]
    if "conclusion" not in by_tag:
        cands = [s for s in reversed(body)
                 if s not in by_tag.values()]
        if cands:
            by_tag["conclusion"] = cands[0]
    if "limits" not in by_tag and body:
        # a limitation slide only makes sense on a section that is NOT the
        # conclusion itself; otherwise the two slides would say the same thing
        cands = [s for s in reversed(body)
                 if s not in by_tag.values() and s is not by_tag.get("conclusion")]
        if cands:
            by_tag["limits"] = cands[0]
    return by_tag, secs


def bullets_from_sentences(sents, model, n=4, limit=MAX_BULLET):
    """Pick 2..n grounded bullets (verbatim fragments) with their source sentence."""
    out, seen = [], set()
    for sent in sents:
        cands = []
        if C.cjk_len(sent) <= limit:
            cands.append(sent)
        for part in re.split(r"[，,；;。！？!?]", sent):
            p = C.norm(part).strip(" ，,；;。！？!?：:")
            if 8 <= C.cjk_len(p) <= limit:
                cands.append(p)
        cut = safe_cut(sent, limit)
        if 8 <= C.cjk_len(cut) <= limit:
            cands.append(cut)
        # prefer informative fragments (numbers or result verbs), keep source order
        def score(x):
            return (2 if C.numbers_with_units(x) else 0) + \
                   (1 if BULLET_HINT.search(x) else 0) + \
                   (1 if 14 <= C.cjk_len(x) <= 48 else 0)
        cands = sorted(dict.fromkeys(cands), key=score, reverse=True)
        for c in cands:
            c = c.strip(" ，,；;。！？!?：:")
            if C.cjk_len(c) < 8 or C.cjk_len(c) > limit:
                continue
            if c in seen or not ground_ok(c, model):
                continue
            seen.add(c)
            out.append({"text": c, "source_sentence": sent})
            break
        if len(out) >= n:
            break
    return out


def claim_for(sents, fallback):
    """A <=64-char claim taken from a real sentence; returns (claim, source_sentence)."""
    cands = []
    for sent in sents:
        if C.cjk_len(sent) <= MAX_CLAIM:
            cands.append((sent, sent))
        for part in re.split(r"[，,；;。！？!?]", sent):
            p = C.norm(part).strip(" ，,；;。！？!?：:")
            if 10 <= C.cjk_len(p) <= MAX_CLAIM:
                cands.append((p, sent))
    # prefer claims without digits: every on-slide number must be grounded
    for c, src in cands:
        if not re.search(r"\d", c):
            return clean_claim(c), src
    for c, src in cands:
        if CLAIM_VERBS.search(c):
            return clean_claim(c), src
    for c, src in cands:
        return clean_claim(c), src
    return fallback, (sents[0] if sents else None)


def notes_for(role, label="", page=None, title=False):
    """Evidence-bearing notes: transition + emphasis + locator/page anchor."""
    return C.fallback_notes(role, [(label, page)] if label else [], title=title)


def make_section_slide(role, sid, title, sents, model, support, n=None):
    if not sents:
        return None
    claim, claim_src = claim_for(sents, "本页梳理「%s」的核心内容" % (title or "论文"))
    bl = bullets_from_sentences(sents, model, n=4)
    if not bl:
        return None
    bullets = []
    for i, b in enumerate(bl):
        ev = [{"kind": "section", "label": sid, "quote": b["source_sentence"]}]
        # make sure numbers printed in the claim are covered by this slide's quotes
        if i == 0 and claim_src and C.numbers_with_units(claim):
            if claim_src not in [e["quote"] for e in ev]:
                ev.append({"kind": "section", "label": sid, "quote": claim_src})
        bullets.append({"text": b["text"], "evidence": ev})
    page = C.locator_page(model, sid, sents[0] if sents else None)
    slide = {"role": role, "layout": "title_bullets", "support_level": support,
             "claim": claim, "bullets": bullets,
             "notes": notes_for(role, sid, page)}
    if n is not None:
        slide["n"] = n
    return slide


def make_figure_slide(fig, model, n=None, support="supporting"):
    label = fig.get("label") or "图"
    cap = C.norm(fig.get("caption") or "")
    sid = fig.get("section") or ""
    sec_sents = section_sentences(model, sid) if sid else []
    if not sec_sents:
        sec_sents = all_sentences(model)
    schematic = (fig.get("kind") == "schematic")
    grounded_cap = bool(cap) and ground_ok(cap, model) and C.cjk_len(cap) >= 8
    quote = cap if grounded_cap else (sec_sents[0] if sec_sents else None)
    if not quote:
        return None
    head = shorten_text(cap, max(12.0, MAX_CLAIM - C.cjk_len(label + "｜")))
    claim = clean_claim((label + "｜" + head) if head else (label + "｜论文原始图示"))
    bullets = []
    if schematic:
        # a schematic is not measured data: keep the bullet numeric-free
        btxt = "该图为示意图，展示器件结构与制备流程（非实验数据）"
        if C.bare_numbers(btxt):
            btxt = "该图为示意图，展示结构与流程（非实验数据）"
    else:
        btxt = shorten_text(cap, MAX_BULLET) if grounded_cap else shorten_text(quote, MAX_BULLET)
    if C.cjk_len(btxt) < 8:
        btxt = shorten_text(quote, MAX_BULLET)
    bullets.append({"text": btxt,
                    "evidence": [{"kind": "figure", "label": label, "quote": quote}]})
    # one prose bullet from the figure's own section adds context (section-grounded)
    for s in sec_sents[:2]:
        cand = bullets_from_sentences([s], model, n=1)
        if cand and cand[0]["text"] != btxt:
            bullets.append({"text": cand[0]["text"],
                            "evidence": [{"kind": "section", "label": sid or "S0",
                                          "quote": s}]})
            break
    page = fig.get("page") or C.locator_page(model, label, quote)
    slide = {"role": "evidence", "layout": "title_bullets", "support_level": support,
             "claim": claim, "bullets": bullets,
             "notes": notes_for("evidence", label, page)}
    if n is not None:
        slide["n"] = n
    return slide


def make_table_slide(tab, model, n=None, support="supporting"):
    label = tab.get("label") or "表"
    cap = C.norm(tab.get("caption") or "")
    sid = tab.get("section") or ""
    sec_sents = section_sentences(model, sid) if sid else []
    if not sec_sents:
        sec_sents = all_sentences(model)
    grounded_cap = bool(cap) and ground_ok(cap, model) and C.cjk_len(cap) >= 8
    quote = cap if grounded_cap else (sec_sents[0] if sec_sents else None)
    if not quote:
        return None
    head = shorten_text(cap, max(12.0, MAX_CLAIM - C.cjk_len(label + "｜")))
    claim = clean_claim((label + "｜" + head) if head else (label + "｜论文结果表"))
    btxt = shorten_text(cap, MAX_BULLET) if grounded_cap else shorten_text(quote, MAX_BULLET)
    if C.cjk_len(btxt) < 8:
        btxt = shorten_text(quote, MAX_BULLET)
    bullets = [{"text": btxt,
                "evidence": [{"kind": "table", "label": label, "quote": quote}]}]
    for s in sec_sents[:2]:
        cand = bullets_from_sentences([s], model, n=1)
        if cand and cand[0]["text"] != btxt:
            bullets.append({"text": cand[0]["text"],
                            "evidence": [{"kind": "section", "label": sid or "S0",
                                          "quote": s}]})
            break
    page = tab.get("page") or C.locator_page(model, label, quote)
    slide = {"role": "evidence", "layout": "title_table", "support_level": support,
             "claim": claim, "bullets": bullets,
             "notes": notes_for("evidence", label, page)}
    if n is not None:
        slide["n"] = n
    return slide


def build(paper, case, max_slides, want_figures, want_tables):
    warnings = []
    meta = paper.get("source") or {}
    title = ""
    full_lines = [ln.strip() for ln in (paper.get("full_text") or "").splitlines()
                  if ln.strip()]
    if full_lines:
        title = full_lines[0][:80]
    if not title:
        title = paper.get("paper_id") or "论文汇报"
    title = clean_claim(title, 80) or (paper.get("paper_id") or "论文汇报")

    by_tag, secs = pick_sections(paper)
    sent_by_sec = {}
    for s in secs:
        sent_by_sec[s["id"]] = section_sentences(paper, s["id"])
    any_sents = all_sentences(paper)
    if not any_sents:
        return None, {"status": "error", "reason": "paper_model_has_no_grounded_sentences",
                      "warnings": ["paper_model.json contains no grounded sentences; "
                                   "refusing to invent a plan"]}

    # ---- slide budget: case wins; otherwise default to 8 (>= required 5 roles)
    target = max_slides
    if not target and isinstance(case, dict):
        for k in ("slide_count", "slides", "num_slides", "page_count"):
            v = case.get(k)
            if isinstance(v, int):
                target = v
                break
            if isinstance(v, dict) and isinstance(v.get("count"), int):
                target = v["count"]
                break
    if not target:
        target = 8
    if target < 5:
        warnings.append("slide_count=%d < 5: the five required roles cannot all fit" % target)

    problem_sec = by_tag.get("problem")
    method_sec = by_tag.get("method")
    results_sec = by_tag.get("results")
    conclusion_sec = by_tag.get("conclusion") or results_sec
    limits_sec = by_tag.get("limits")
    if limits_sec is conclusion_sec or (limits_sec and conclusion_sec and
                                        limits_sec.get("id") == conclusion_sec.get("id")):
        limits_sec = None

    def sec_sents(sec):
        if not sec:
            return []
        return sent_by_sec.get(sec["id"]) or []

    # ---- content slides pool (evidence role)
    include_limits = target >= 6 and bool(limits_sec and sec_sents(limits_sec))
    evidence_slots = max(1, target - (5 if include_limits else 4))

    results_slide = None
    if results_sec and sec_sents(results_sec):
        results_slide = make_section_slide(
            "evidence", results_sec["id"], results_sec.get("title"),
            sec_sents(results_sec), paper, "main")
    if results_slide is None:
        # fall back to any section with sentences
        for s in secs:
            if s is problem_sec or s is method_sec or s is limits_sec:
                continue
            if sent_by_sec.get(s["id"]):
                results_slide = make_section_slide(
                    "evidence", s["id"], s.get("title"), sent_by_sec[s["id"]],
                    paper, "main")
                if results_slide:
                    break

    figures = sorted(paper.get("figures") or [],
                     key=lambda f: (1 if f.get("kind") == "schematic" else 0,
                                    f.get("page") or 0, f.get("number") or 0))
    tables = sorted(paper.get("tables") or [],
                    key=lambda t: (t.get("page") or 0, t.get("number") or 0))
    fig_slides = []
    for f in figures:
        sl = make_figure_slide(f, paper)
        if sl:
            fig_slides.append(sl)
    tab_slides = []
    for t in tables:
        sl = make_table_slide(t, paper)
        if sl:
            tab_slides.append(sl)

    pool = []
    if results_slide:
        pool.append(results_slide)
    pool.extend(fig_slides[:max(0, want_figures)])
    pool.extend(tab_slides[:max(0, want_tables)])
    pool.extend(fig_slides[max(0, want_figures):])
    pool.extend(tab_slides[max(0, want_tables):])
    if method_sec and sec_sents(method_sec):
        ms = make_section_slide("evidence", method_sec["id"], method_sec.get("title"),
                                sec_sents(method_sec), paper, "supporting")
        if ms:
            pool.append(ms)
    used_ids = {id(problem_sec), id(method_sec), id(results_sec), id(limits_sec)}
    for s in secs:
        if id(s) in used_ids:
            continue
        if sent_by_sec.get(s["id"]):
            sl = make_section_slide("evidence", s["id"], s.get("title"),
                                    sent_by_sec[s["id"]], paper, "supporting")
            if sl:
                pool.append(sl)
    # dedupe by (role, claim)
    seen = set()
    evidence_slides = []
    for sl in pool:
        key = (sl["role"], sl["claim"])
        if key in seen:
            continue
        seen.add(key)
        evidence_slides.append(sl)
        if len(evidence_slides) >= evidence_slots:
            break
    # if the paper is thin, repeat section slides with a different bullet slice
    if not evidence_slides:
        sl = make_section_slide("evidence", "S0", "论文内容", any_sents[:4], paper, "main")
        if sl:
            evidence_slides.append(sl)
    while len(evidence_slides) < evidence_slots and any_sents:
        # widen an existing section's bullets to fill the remaining pages honestly
        for s in secs:
            sents = sent_by_sec.get(s["id"]) or []
            if len(sents) > 4:
                extra = make_section_slide("evidence", s["id"], s.get("title"),
                                           sents[4:], paper, "supporting")
                if extra and (extra["role"], extra["claim"]) not in seen:
                    seen.add((extra["role"], extra["claim"]))
                    evidence_slides.append(extra)
                    break
        else:
            break
    if len(evidence_slides) < evidence_slots:
        warnings.append("only %d evidence slides could be grounded; case asks %d total"
                        % (len(evidence_slides), target))

    problem_sents = sec_sents(problem_sec) or any_sents[:4]
    method_sents = sec_sents(method_sec) or any_sents[:4]
    conclusion_sents = (sec_sents(conclusion_sec) or sec_sents(results_sec)
                        or any_sents[-4:])
    lim_sents = sec_sents(limits_sec) if limits_sec else []

    slides = []
    title_sub = ""
    if isinstance(case, dict):
        title_sub = case.get("audience") or case.get("subtitle") or ""
    first_sec = problem_sec or (secs[0] if secs else None)
    title_label = first_sec.get("id") if first_sec else ""
    title_page = C.locator_page(paper, title_label) if title_label else None
    title_notes = notes_for("title", title_label, title_page, title=True)
    slides.append({
        "n": 1, "role": "title", "layout": "title", "support_level": "main",
        "claim": title, "subtitle": title_sub or "论文汇报",
        "bullets": [],
        "notes": title_notes})

    ps = make_section_slide("problem", problem_sec["id"] if problem_sec else "S0",
                            problem_sec.get("title") if problem_sec else "问题",
                            problem_sents, paper, "main")
    if ps:
        slides.append(ps)
    ms = make_section_slide("method", method_sec["id"] if method_sec else "S0",
                            method_sec.get("title") if method_sec else "方法",
                            method_sents, paper, "main")
    if ms:
        slides.append(ms)
    slides.extend(evidence_slides)
    cs = make_section_slide("conclusion",
                            (conclusion_sec or results_sec or {}).get("id", "S0"),
                            (conclusion_sec or results_sec or {}).get("title", "结论"),
                            conclusion_sents, paper, "main")
    if cs:
        slides.append(cs)
    if include_limits:
        ls = make_section_slide("limitation", limits_sec["id"],
                                limits_sec.get("title"), lim_sents, paper, "supporting")
        if ls:
            slides.append(ls)

    # trim / pad to the requested count while keeping title + required roles
    if len(slides) > target:
        keep_roles = {"title", "problem", "method", "conclusion"}
        head = [s for s in slides if s["role"] in keep_roles]
        rest = [s for s in slides if s["role"] not in keep_roles]
        # preserve order from the original list
        kept = set(id(x) for x in head)
        room = max(0, target - len(head))
        chosen = []
        for s in slides:
            if id(s) in kept:
                chosen.append(s)
            elif room > 0:
                chosen.append(s)
                room -= 1
        slides = chosen[:target]
        warnings.append("trimmed to slide_count=%d, keeping the required roles" % target)
    elif len(slides) < target:
        # duplicate the last evidence slide's structure only if truly needed is NOT
        # honest; instead report the shortfall and keep the honest count
        warnings.append("generated %d slides, case asks %d (not padded with empty pages)"
                        % (len(slides), target))

    for i, s in enumerate(slides, start=1):
        s["n"] = i

    # ---- spine (four beats + limits), every item sourced from a real sentence
    def src_of(sec, sents):
        sid = sec["id"] if sec else "S0"
        q = sents[0] if sents else (any_sents[0] if any_sents else "")
        return {"kind": "section", "label": sid, "quote": q}

    p_claim, _ = claim_for(problem_sents, "论文要解决的问题")
    a_claim, _ = claim_for(method_sents, "论文采用的方法")
    c_claim, _ = claim_for(conclusion_sents, "论文的结论")
    ev_branch = []
    for sl in evidence_slides[:3]:
        if sl["bullets"]:
            b = sl["bullets"][0]
            e0 = (b.get("evidence") or [{}])[0]
            ev_branch.append({"text": b["text"],
                              "source": {"kind": e0.get("kind", "section"),
                                         "label": e0.get("label", "S0"),
                                         "quote": e0.get("quote", "")}})
    if not ev_branch and any_sents:
        ev_branch.append({"text": safe_cut(any_sents[0], MAX_BULLET),
                          "source": {"kind": "section", "label": "S0",
                                     "quote": any_sents[0]}})
    limits_branch = []
    if limits_sec and lim_sents:
        for sent in lim_sents[:2]:
            limits_branch.append({"text": safe_cut(sent, MAX_BULLET),
                                  "source": {"kind": "section",
                                             "label": limits_sec["id"], "quote": sent}})
    if not limits_branch:
        limits_branch = {"not_reported_by_paper": True,
                         "reason": "paper_model.json has no separate limitations section"}

    deck = {
        "title": title,
        "footer": title[:36],
        "audience": (case or {}).get("audience") or "同领域研究生与导师",
        "duration_min": (case or {}).get("duration_min") or 12,
        "slide_count": len(slides),
        "language": (case or {}).get("language") or "zh",
        "template": (case or {}).get("template_path") or (case or {}).get("template"),
    }
    plan = {
        "case_id": (case or {}).get("case_id") or (case or {}).get("id")
                   or paper.get("paper_id") or "unknown-case",
        "deck": deck,
        "spine": {
            "problem": {"text": p_claim, "source": src_of(problem_sec, problem_sents)},
            "approach": {"text": a_claim, "source": src_of(method_sec, method_sents)},
            "evidence": ev_branch,
            "conclusion": {"text": c_claim, "source": src_of(
                conclusion_sec or results_sec, conclusion_sents)},
            "limitations": limits_branch,
        },
        "slides": slides,
    }
    report = {
        "schema": "plan-assist/p2ppt-v1",
        "status": "ok",
        "slides": len(slides),
        "roles": [s["role"] for s in slides],
        "sections_seen": len(secs),
        "figures_available": len(figures), "figures_used": sum(
            1 for s in evidence_slides if any(
                e.get("kind") == "figure" for b in s["bullets"] for e in b["evidence"])),
        "tables_available": len(tables), "tables_used": sum(
            1 for s in evidence_slides if any(
                e.get("kind") == "table" for b in s["bullets"] for e in b["evidence"])),
        "bullets": sum(len(s.get("bullets") or []) for s in slides),
        "warnings": warnings,
        "next_steps": [
            "改写每页 claim 为可被反驳的主张句（保持 <=64 权重字符）",
            "把 bullets 改成可讲述的短语（<=56 权重字符），数字与单位照抄原文",
            "重写 notes 为过渡 + 强调 + 追问预案（不要复述页面文字）",
            "核对每页 evidence 的编号/页码，删掉与本页无关的锚点",
            "python scripts/validate_plan.py plan.json --paper-model paper_model.json "
            "--case case.json --json work/plan_check.json",
            "python scripts/evidence_check.py plan.json --paper-model paper_model.json "
            "--out out/evidence_map.json --json out/evidence_report.json",
        ],
    }
    return plan, report


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("paper_model")
    ap.add_argument("--out", default="deck_plan.json")
    ap.add_argument("--case", default=None)
    ap.add_argument("--max-slides", type=int, default=0)
    ap.add_argument("--figures", type=int, default=2)
    ap.add_argument("--tables", type=int, default=1)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    paper, err = C.read_json(args.paper_model)
    if not isinstance(paper, dict):
        C.die("paper_model_unreadable: %s" % err)
    case = {}
    if args.case and os.path.exists(args.case):
        case, _ = C.read_json(args.case)
        if not isinstance(case, dict):
            case = {}
    max_slides = args.max_slides
    if not max_slides and isinstance(case, dict):
        for k in ("slide_count", "slides", "num_slides", "page_count"):
            v = case.get(k)
            if isinstance(v, int):
                max_slides = v
                break
            if isinstance(v, dict) and isinstance(v.get("count"), int):
                max_slides = v["count"]
                break
    plan, report = build(paper, case, max_slides, args.figures, args.tables)
    if plan is None:
        C.emit(report, args.json)
        return 2
    C.write_json(args.out, plan)
    report["out"] = os.path.basename(args.out)
    C.emit(report, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
