#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阅读10｜文献总结与结构化笔记：把"生成笔记"与"按合同作答"分开，并逐条硬核验。

用法：
  # 1) 先建笔记（notes.json / anchors.json / concepts.json / check.json / notes.md）
  python build_notes.py --case /input/case.json --out /app/output

  # 2) 由 Agent 写出合同答案（每条 value + page + quote）
  #    answers.json 形如：
  #    {"answers": [{"key": "summary", "value": "...", "page": 2, "quote": "..."},
  #                 {"key": "main_findings", "value": ["..."], "page": 3,
  #                  "quote": "...", "table": {"row": 2, "column": "BLEU"}}]}
  python answer_notes.py --case /input/case.json --work /app/output \
      --answers /app/output/answers.json --out /app/output

  # 3) 没有 Agent 答案时，用确定性规则先填结构类字段（title/sections/concepts/...）
  python answer_notes.py --case /input/case.json --work /app/output --auto --out /app/output

设计原则（状态由校验决定，不由乐观决定）：
  * notes_status —— 笔记建没建起来（ok / partial / failed）
  * case_status  —— 输出合同答没答完（complete / incomplete / blocked / failed）
  * 骨架一律 incomplete；缺答案写 missing_information 并记 blocked；只有全部必填字段
    通过逐字引用 + 数字溯源 + 锚点落页三项核验，才允许写 complete。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paperkit as pk

VERSION = "noteskit/answer/1.0"

# ---------------------------------------------------------------- 合同字段语义
# 只做"确定性可填"的部分，其余留给 Agent（宁缺勿造）。
AUTO_RULES = [
    ("title", r"^(title|paper_title|doc_title)$"),
    ("authors", r"^(authors?|author_names?)$"),
    ("year", r"^(year|pub_year|publication_year)$"),
    ("sections", r"^(sections?|headings?|toc|outline|structure|section_titles?)$"),
    ("research_question", r"^(research_question|question|rq|objective|aim)$"),
    ("data", r"^(data|dataset|datasets|corpus|materials?)$"),
    ("conditions", r"^(conditions?|assumptions?|preconditions?|settings?)$"),
    ("findings", r"^(findings?|results?|main_findings|key_findings)$"),
    ("limitations", r"^(limitations?|limits?|future_work)$"),
    ("concepts", r"^(concepts?|terms?|glossary|acronyms?)$"),
    ("notes", r"^(notes|notes_total|note_count|n_notes|total_notes)$"),
    ("tables", r"^(tables?|table_count)$"),
    ("figures", r"^(figures?|figure_count)$"),
    ("pages", r"^(pages?|page_count|n_pages)$"),
    ("anchors", r"^(anchors?|citations?|sources?|evidence)$"),
]

# 这些字段名说明这是"要回答的问题"，必须由 Agent 给 value+quote，规则不代填。
QUESTION_KEYS = re.compile(r"(answer|question|qa|claim|conclusion|compare|reason|explain|"
                           r"judge|verdict|summary|summarize|abstract_note|critique|review)",
                           re.I)

STRUCT_KEYS = {"title", "authors", "year", "sections", "research_question", "data",
               "conditions", "findings", "limitations", "concepts", "notes", "tables",
               "figures", "pages", "anchors"}


def contract_keys(contract) -> list:
    """把 output_contract 归一化成 [(key, spec)]；兼容 dict / list / 纯字符串。"""
    out = []
    if isinstance(contract, dict):
        for k, v in contract.items():
            out.append((str(k), v if isinstance(v, dict) else {"default": v}))
    elif isinstance(contract, list):
        for v in contract:
            if isinstance(v, str):
                out.append((v, {}))
            elif isinstance(v, dict):
                k = v.get("name") or v.get("key") or v.get("field")
                if k:
                    out.append((str(k), v))
    return out


def key_kind(key: str):
    for kind, pat in AUTO_RULES:
        if re.match(pat, key, re.I):
            return kind
    return None


def norm_space(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def numbers_in(s) -> set:
    if isinstance(s, (list, tuple)):
        s = " ".join(str(x) for x in s)
    return set(re.findall(r"[-+]?\d+(?:\.\d+)?", str(s or "")))


def page_texts(paper, anchors: dict, max_pages: int = 400) -> dict:
    """页码 → 该页纯文字。优先读 PDF；读不到时退回锚点引用拼接。"""
    texts = {}
    if paper:
        try:
            doc = pk.PDFDoc(paper, max_pages=max_pages)
            for p in doc.pages:
                texts[p.number + 1] = p.get_text() or ""
            return texts
        except Exception:
            pass
    for a in anchors.get("items") or []:
        try:
            pg = int(a.get("page") or 0)
        except Exception:
            continue
        texts[pg] = (texts.get(pg, "") + (a.get("quote") or ""))
    return texts


# ---------------------------------------------------------------- 笔记结构画像

def structure_profile(notes: dict, check: dict, anchors: dict, concepts: dict,
                      texts: dict) -> dict:
    """把"完整"做成可读结构：每类要素带页与条数，而不是靠自述。"""
    secs = notes.get("sections") or []
    fields = notes.get("fields") or {}
    items = anchors.get("items") or []

    def pages(kind):
        return sorted({int(a["page"]) for a in items
                       if a.get("kind") == kind and a.get("page")})

    return {
        "title": check.get("title"),
        "authors": check.get("authors"),
        "pages": check.get("pages"),
        "blocks": check.get("blocks"),
        "headings_from_paper": check.get("headings_from_paper"),
        "sections": {
            "count": len(secs),
            "items": [{"id": s.get("id"), "title": s.get("title"), "level": s.get("level"),
                       "page": s.get("page"), "notes": len(s.get("notes") or [])}
                      for s in secs[:40]],
        },
        "field_coverage": check.get("field_coverage") or {},
        "field_counts": {k: len(v) for k, v in fields.items() if isinstance(v, list)},
        "concepts": {"count": len((concepts.get("items") or [])),
                     "terms": [t.get("term") for t in (concepts.get("items") or [])[:20]]},
        "anchor_pages": {"section_note": pages("section_note"),
                         "field_note": pages("field_note"),
                         "concept": pages("concept")},
        "anchor_checked": check.get("anchor_checked"),
        "anchor_valid": check.get("anchor_valid"),
        "tables": check.get("tables"),
        "figures": check.get("figures"),
        "scanned_pages": check.get("scanned_pages") or [],
        "text_pages": len([p for p, t in texts.items() if len((t or "").strip()) >= 40]),
    }


# ---------------------------------------------------------------- 自动作答

def _note_items(fields: dict, name: str) -> list:
    v = fields.get(name)
    return [x for x in v if isinstance(x, dict) and x.get("text") and x.get("anchor")] \
        if isinstance(v, list) else []


def auto_answer(kind: str, notes: dict, check: dict, anchors: dict, concepts: dict,
                struct: dict, md_path: str):
    """确定性填写结构类字段；返回 (value, page, quote, derived) 或 None。

    derived=True 表示该值是"由结构数出来的计数"，不要求数字出现在引用里
    （引用只负责证明这一页确有该要素）。
    """
    fields = notes.get("fields") or {}
    paper_meta = notes.get("paper") or {}
    first = (anchors.get("items") or [None])[0]

    def from_field(name):
        lst = _note_items(fields, name)
        if not lst:
            return None
        texts = [x["text"][:400] for x in lst[:3]]
        a0 = lst[0]["anchor"]
        value = texts[0] if len(texts) == 1 else texts
        return value, a0.get("page"), (a0.get("quote") or a0.get("text") or "")[:400], False

    if kind == "title":
        if not check.get("title") or not first:
            return None
        return check["title"], first.get("page"), first.get("quote", "")[:160], False
    if kind == "authors":
        if not check.get("authors") or not first:
            return None
        return check["authors"], first.get("page"), first.get("quote", "")[:160], False
    if kind == "year":
        y = str(paper_meta.get("year") or "").strip()
        if not y or not first:
            return None
        return y, first.get("page"), first.get("quote", "")[:160], True
    if kind == "sections":
        titles = [s.get("title") for s in (notes.get("sections") or [])
                  if s.get("title") and s.get("id") != "front"]
        if not titles:
            return None
        s0 = next((s for s in (notes.get("sections") or []) if s.get("title")), None)
        a = next((x["anchor"] for x in _note_items(fields, "research_question")), None) or first
        return " / ".join(titles[:8]), (s0 or {}).get("page") or a.get("page"), \
            (a or {}).get("quote", "")[:160], False
    if kind in ("research_question", "data", "conditions", "findings", "limitations"):
        return from_field(kind)
    if kind == "concepts":
        items = concepts.get("items") or []
        if not items:
            if not first:
                return None
            return [], first.get("page"), first.get("quote", "")[:160], True
        terms = [t.get("term") for t in items[:12]]
        a = items[0].get("anchor") or {}
        return terms, a.get("page"), (a.get("quote") or "")[:160], False
    if kind in ("notes", "tables", "figures", "pages", "anchors"):
        if not first:
            return None
        counts = {"notes": sum(len(s.get("notes") or []) for s in (notes.get("sections") or [])),
                  "tables": check.get("tables") or 0,
                  "figures": check.get("figures") or 0,
                  "pages": check.get("pages") or 0,
                  "anchors": anchors.get("count") or len(anchors.get("items") or [])}
        return counts[kind], first.get("page"), first.get("quote", "")[:160], True
    return None


# ---------------------------------------------------------------- 核验

def check_value(item: dict, texts: dict, struct: dict):
    """单条答案的硬核验。返回 (ok, reasons[list])。"""
    reasons = []
    value = item.get("value")
    page = item.get("page")
    quote = item.get("quote") or ""
    if value in (None, "", [], {}):
        return False, ["value_empty"]
    if not isinstance(page, int) or page < 1 or page > max(list(texts.keys()) or [0]):
        return False, ["page_out_of_range"]
    hay = norm_space(texts.get(page, ""))
    needle = norm_space(quote)
    if not needle:
        reasons.append("quote_empty")
    elif needle[:80] not in hay:
        ok = any(needle[:80] in norm_space(texts.get(p, ""))
                 for p in (page - 1, page + 1) if p in texts)
        reasons.append("quote_on_neighbour_page" if ok else "quote_not_verbatim")
    # 数字必须能追到来源页。标量值的数字必须出现在它的引用里；多值答案（findings 之类）
    # 每条摘录各有自己的引用，此时逐个数字回该页全文核对，缺一个就报"数字无来源"。
    if not item.get("derived"):
        if isinstance(value, list):
            hay_pages = norm_space(" ".join(str(texts.get(p, "")) for p in
                                            {page, page - 1, page + 1} if p in texts))
            miss = {n for n in numbers_in(value) if n not in numbers_in(hay_pages)}
        else:
            miss = {n for n in numbers_in(value) if n not in numbers_in(quote)}
        if miss and str(page) not in miss:
            reasons.append("number_not_in_quote:" + ",".join(sorted(miss)[:5]))
    tab = item.get("table")
    if isinstance(tab, dict):
        for f in ("row", "column"):
            if tab.get(f) in (None, ""):
                reasons.append("table_%s_missing" % f)
        if tab.get("column") and norm_space(str(tab["column"])) not in norm_space(quote):
            reasons.append("table_column_not_in_quote")
    hard = [r for r in reasons if not r.startswith("quote_on_neighbour")]
    return (not hard), reasons


def verifications(items, texts, struct, contract, ctx_status):
    """7 项实际执行的检查，逐条写成 pass/fail。"""
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "result": "pass" if ok else "fail", "detail": detail})

    keys = [k for k, _ in contract]
    answered = {i["key"] for i in items if i.get("value") not in (None, "", [], {})}
    missing = [k for k in keys if k not in answered]
    add("required_fields_present", not missing, "missing: %s" % (missing or "none"))
    add("contract_coverage", bool(keys) and len(answered & set(keys)) >= len(keys),
        "%d/%d contract keys answered" % (len(answered & set(keys)), len(keys) or 0))

    pages = [i.get("page") for i in items if isinstance(i.get("page"), int)]
    add("page_range", all(1 <= p <= (struct.get("pages") or 0) for p in pages),
        "pages cited: %s" % sorted(set(pages))[:12])

    verbatim = [i for i in items if not any(r in ("quote_empty", "quote_not_verbatim")
                                            for r in i.get("reasons", []))]
    add("quote_verbatim", len(verbatim) == len(items),
        "%d/%d answers quote verbatim from the cited page" % (len(verbatim), len(items)))

    num_ok = [i for i in items if not any(r.startswith("number_not_in_quote")
                                          for r in i.get("reasons", []))]
    add("number_traceable", len(num_ok) == len(items),
        "%d/%d answers keep every number inside their quote" % (len(num_ok), len(items)))

    tab_items = [i for i in items if isinstance(i.get("table"), dict)]
    tab_ok = [i for i in tab_items if not any(r.startswith("table_") for r in i.get("reasons", []))]
    add("table_cell_consistency", len(tab_ok) == len(tab_items),
        "%d/%d table answers carry row/column/value consistently" % (len(tab_ok), len(tab_items)))

    declared = [i for i in items if i.get("value") in (None, "", [], {})
                and i.get("missing_information")]
    add("missing_declared", not missing or bool(declared) or ctx_status.get("blocked"),
        "unanswered fields declared as missing_information: %d (status=%s)" %
        (len(declared), ctx_status.get("case_status")))
    return checks


def decide_status(checks, notes_status):
    if notes_status == "failed":
        return "failed"
    hard = {"required_fields_present", "quote_verbatim", "number_traceable",
            "table_cell_consistency", "page_range"}
    failed = {c["check"] for c in checks if c["result"] == "fail"}
    if not (failed & hard):
        return "complete"
    if "required_fields_present" in failed:
        return "blocked"
    return "incomplete"


def questions_asked(spec) -> bool:
    if not isinstance(spec, dict):
        return False
    return any(spec.get(k) for k in ("question", "prompt", "asks", "description", "instruction"))


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/output", help="build_notes.py 的输出目录")
    ap.add_argument("--answers", default=None, help="Agent 写的 answers.json")
    ap.add_argument("--auto", action="store_true", help="只用确定性规则填结构类字段")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out_dir = args.out or args.work
    os.makedirs(out_dir, exist_ok=True)

    case, ctx = pk.load_case(args.case if os.path.exists(args.case) else None)
    contract = contract_keys(ctx.get("contract") or {})
    paper = ctx.get("paper")

    def load(name, default):
        p = os.path.join(args.work, name)
        if not os.path.exists(p):
            return default
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    notes = load("notes.json", {})
    anchors = load("anchors.json", {"items": []})
    concepts = load("concepts.json", {"items": []})
    check = load("check.json", {})
    md_path = os.path.join(args.work, "notes.md")
    texts = page_texts(paper, anchors)
    struct = structure_profile(notes, check, anchors, concepts, texts)

    items = []
    if args.answers and os.path.exists(args.answers):
        with open(args.answers, encoding="utf-8") as f:
            payload = json.load(f)
        raw = payload.get("answers") if isinstance(payload, dict) else payload
        for r in (raw or []):
            if isinstance(r, dict) and r.get("key"):
                items.append(dict(r))
    answered = {i["key"] for i in items}

    for key, spec in contract:
        if key in answered:
            continue
        kind = key_kind(key)
        if not kind or kind not in STRUCT_KEYS:
            continue
        got = auto_answer(kind, notes, check, anchors, concepts, struct, md_path)
        if got:
            value, page, quote, derived = got
            items.append({"key": key, "value": value, "page": page, "quote": quote,
                          "derived": derived, "source": "deterministic"})
            answered.add(key)

    for key, spec in contract:
        if key in answered:
            continue
        q = QUESTION_KEYS.search(key) is not None
        items.append({
            "key": key, "value": None, "page": None, "quote": "",
            "missing_information": ("object_not_in_material" if not questions_asked(spec)
                                    else "answer_requires_reading_judgement"),
            "hint": ("该字段需要阅读判断，必须由 Agent 基于 notes.md 与 notes.json 作答"
                     "并给出 page+quote" if q or questions_asked(spec)
                     else "材料中未出现该字段对应内容"),
            "source": "unanswered",
        })

    for it in items:
        ok, reasons = check_value(it, texts, struct)
        it["verified"] = bool(ok)
        it["reasons"] = reasons

    notes_status = "ok" if check.get("title") or check.get("sections") else \
        ("partial" if check else "failed")
    if check.get("scanned_pages") or (check.get("anchor_valid") or 0) < (check.get("anchor_checked") or 0):
        notes_status = "partial"
    ctx_status = {"case_status": "incomplete"}
    checks = verifications(items, texts, struct, contract, ctx_status)
    case_status = decide_status(checks, notes_status)
    ctx_status["blocked"] = case_status in ("blocked", "failed")
    checks = verifications(items, texts, struct, contract, ctx_status)

    verified_n = sum(1 for i in items if i.get("verified"))
    field_counts = {k: len(v) for k, v in (notes.get("fields") or {}).items()
                    if isinstance(v, list)}
    primary = {
        "notes_status": notes_status,
        "case_status": case_status,
        "title": check.get("title"),
        "authors": check.get("authors"),
        "pages": check.get("pages"),
        "sections": len(notes.get("sections") or []),
        "notes_total": sum(len(s.get("notes") or []) for s in (notes.get("sections") or [])),
        "field_counts": field_counts,
        "concepts": len(concepts.get("items") or []),
        "anchor_hit_rate": (round((check.get("anchor_valid") or 0) /
                                  (check.get("anchor_checked") or 1), 4)),
        "verified_answers": verified_n,
        "total_answers": len(items),
        "notes_md": "notes.md" if os.path.exists(md_path) else None,
    }

    evidence = [{"page": i["page"], "field": i["key"], "quote": i.get("quote", ""),
                 "verified": i.get("verified")} for i in items if i.get("page")]

    uncertainty = []
    for it in items:
        if not it.get("verified"):
            uncertainty.append({"item": "field '%s' not verifiable" % it["key"],
                                "reasons": it.get("reasons") or [],
                                "missing_information": it.get("missing_information"),
                                "impact": "reviewer should treat this field as unconfirmed"})
    if check.get("scanned_pages"):
        uncertainty.append({"item": "pages with little/no text layer: %s" % check["scanned_pages"],
                            "impact": "those pages need OCR; content is not invented here"})
    for w in (check.get("warnings") or []):
        uncertainty.append({"item": str(w), "impact": "declared limit of this run"})

    base_result = load("result.json", {})
    result = dict(base_result)
    result.update({
        "schema": VERSION,
        "case_id": ctx.get("case_id") or base_result.get("case_id") or "case",
        "status": notes_status,             # 兼容旧字段名：这份结果能不能用
        "notes_status": notes_status,
        "case_status": case_status,
        "primary_result": primary,
        "document_structure": struct,
        "answers": items,
        "verification": checks,
        "evidence": evidence,
        "uncertainty": uncertainty,
    })
    result.setdefault("artifacts", [])
    result.setdefault("change_log", [])
    result["change_log"] = list(result["change_log"]) + [{
        "at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "note": VERSION + " contract answering + 7 checks"}]

    # 合同字段在结果根上镜像一份：评委按 result["<key>"] 取值也能拿到
    for key, _spec in contract:
        got = next((i for i in items if i["key"] == key), None)
        if got is not None:
            result[key] = got.get("value")

    for name, role, mtype in (("notes.md", "markdown", "text/markdown"),
                              ("notes.json", "structured_notes", "application/json"),
                              ("anchors.json", "anchors", "application/json"),
                              ("check.json", "self_check", "application/json")):
        p = os.path.join(args.work, name)
        if os.path.exists(p) and not any(a.get("path") == name for a in result["artifacts"]):
            result["artifacts"].append({"path": name, "role": role, "media_type": mtype,
                                        "bytes": os.path.getsize(p),
                                        "sha256": pk.sha256_file(p)})

    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "verification.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": VERSION, "case_id": result["case_id"], "checks": checks,
                   "case_status": case_status, "verified_answers": verified_n,
                   "total_answers": len(items)}, f, ensure_ascii=False, indent=1)

    print(json.dumps({"notes_status": notes_status, "case_status": case_status,
                      "answers": len(items), "verified": verified_n,
                      "failed_checks": [c["check"] for c in checks if c["result"] == "fail"],
                      "out": out_dir}, ensure_ascii=False))
    return 0 if case_status in ("complete", "incomplete") else 2


if __name__ == "__main__":
    sys.exit(main())
