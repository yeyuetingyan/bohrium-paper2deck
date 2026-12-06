#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阅读01｜文献文档解析：把"解析"与"答题"分开，并对每个答案做硬核验。

用法：
  # 1) 先解析（得到 document.md / blocks.json / check.json）
  python parse_document.py --case /input/case.json --out /app/output

  # 2) 由 Agent 写出答案（每个必填字段一条 value + page + quote）
  #    answers.json 形如：
  #    {"answers": [{"key": "answer", "value": "...", "page": 3, "quote": "..."},
  #                 {"key": "table_value", "value": "23.75", "page": 5, "quote": "...",
  #                  "table": {"row": 2, "column": "R@10"}}]}
  python answer_case.py --case /input/case.json --work /app/output \\
      --answers /app/output/answers.json --out /app/output

  # 3) 没有 Agent 答案时，用确定性规则先填出结构类字段（title/authors/sections/...）
  python answer_case.py --case /input/case.json --work /app/output --auto --out /app/output

设计原则（状态由校验决定，不由乐观决定）：
  * parse.status  —— 文档能不能读（ok / partial / failed）
  * case_status   —— 合同答没答完（complete / incomplete / blocked / failed）
  * 骨架一律 incomplete；缺答案写 missing_information 并记 blocked；只有全部必填字段
    通过逐字引用 + 数字溯源 + 行列一致三项核验，才允许写 complete。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paperkit as pk

VERSION = "paperkit/answer/1.0"

# ---------------------------------------------------------------- 合同字段语义
# 契约里的 key 可能叫 answer / summary / title ...；这里只做"确定性可填"的部分，
# 其余一律留给 Agent（宁缺勿造）。
AUTO_RULES = [
    ("title", r"^(title|paper_title|doc_title)$"),
    ("authors", r"^(authors?|author_names?)$"),
    ("abstract", r"^(abstract|summary|摘要)$"),
    ("sections", r"^(sections?|headings?|toc|outline|structure)$"),
    ("tables", r"^(tables?|table_list)$"),
    ("figures", r"^(figures?|figure_list)$"),
    ("references", r"^(references?|refs|bibliography)$"),
    ("page_count", r"^(pages?|page_count|n_pages)$"),
    ("markdown", r"^(markdown|document|md|full_text|text)$"),
    ("blocks", r"^(blocks?|n_blocks|block_count)$"),
]
# 这些字段名说明这是"要回答的问题"，必须由 Agent 给 value+quote，规则不代填。
QUESTION_KEYS = re.compile(r"(answer|question|qa|claim|conclusion|finding|result_value|"
                           r"compare|reason|explain|judge|verdict)", re.I)

STRUCT_KEYS = {"title", "authors", "abstract", "sections", "tables", "figures",
               "references", "page_count", "markdown", "blocks"}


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


def page_texts(paper: str, blocks: dict, max_pages: int = 400) -> dict:
    """页码 → 该页纯文字。优先读 PDF；没有 PyMuPDF 时退回块引用拼接。"""
    texts = {}
    try:
        doc = pk.PDFDoc(paper, max_pages=max_pages)
        for p in doc.pages:
            texts[p.number + 1] = p.get_text() or ""
        return texts
    except Exception:
        pass
    for b in blocks.get("blocks") or []:
        texts.setdefault(int(b.get("page") or 0), "")
        texts[int(b.get("page") or 0)] += (b.get("quote") or "")
    return texts


def numbers_in(s: str) -> set:
    return {n for n in re.findall(r"[-+]?\d+(?:\.\d+)?", s or "")}


# ---------------------------------------------------------------- 文档结构画像

def structure_profile(blocks: dict, texts: dict, check: dict) -> dict:
    """把"完整"做成可读结构：每类元素带页范围，而不是靠自述。"""
    items = blocks.get("blocks") or []

    def pages_of(kinds):
        return sorted({int(b["page"]) for b in items if b.get("kind") in kinds})

    heads = [b for b in items if b.get("kind") == "heading"]
    fig_pages = pages_of({"figure", "figure-image"})
    tab_pages = pages_of({"table", "table-image"})
    eq_pages = pages_of({"equation", "formula"})
    ref_pages = pages_of({"reference", "references"})
    return {
        "title": check.get("title"),
        "authors": check.get("authors"),
        "pages": check.get("pages"),
        "blocks": len(items),
        "abstract_present": any(
            "abstract" in (b.get("quote") or "").lower()[:200] for b in heads),
        "sections": {
            "count": len(heads),
            "items": [{"heading": b.get("quote", "")[:120], "page": b["page"],
                       "block": b.get("id")} for b in heads[:40]],
        },
        "figures": {"count": len(fig_pages), "pages": fig_pages},
        "tables": {"count": len(tab_pages), "pages": tab_pages,
                   "markdown": check.get("tables_markdown", 0),
                   "as_image": check.get("tables_as_image", 0)},
        "equations": {"count": len(eq_pages), "pages": eq_pages},
        "references": {"count": len(ref_pages), "pages": ref_pages},
        "running_head_lines_dropped": check.get("running_head_lines_dropped", 0),
        "scanned_pages": check.get("scanned_pages") or [],
        "text_pages": len([p for p, t in texts.items() if len((t or "").strip()) >= 40]),
    }


# ---------------------------------------------------------------- 自动作答

def auto_answer(kind: str, check: dict, blocks: dict, struct: dict, md_path: str):
    """确定性填写结构类字段；返回 (value, page, quote, derived) 或 None。

    derived=True 表示这个值是"由解析结构数出来的计数"，不再要求数字出现在引用里
    （引用只负责证明这一页确有该元素）。
    """
    items = blocks.get("blocks") or []

    def first_page(*kinds):
        for b in items:
            if b.get("kind") in kinds:
                return b
        return None

    head = items[0] if items else None

    if kind == "title":
        b = first_page("heading") or head
        if not check.get("title") or not b:
            return None
        return check["title"], b["page"], b.get("quote", "")[:160], False
    if kind == "authors":
        b = None
        for x in items[:12]:
            q = x.get("quote") or ""
            if "@" in q or re.search(r"[A-Z][a-z]+ [A-Z][a-z]+,", q):
                b = x
                break
        if not check.get("authors") or not b:
            return None
        return check["authors"], b["page"], b.get("quote", "")[:160], False
    if kind == "abstract":
        for x in items:
            if (x.get("quote") or "").lower().startswith("abstract"):
                return x["quote"][:600], x["page"], x["quote"][:160], False
        return None
    if kind == "sections":
        if not struct["sections"]["count"] or not head:
            return None
        top = [s["heading"] for s in struct["sections"]["items"][:8]]
        s0 = struct["sections"]["items"][0]
        return " / ".join(top), s0["page"], s0["heading"][:160], False
    if kind == "blocks":
        if not head:
            return None
        return struct.get("blocks", 0), head["page"], head.get("quote", "")[:160], True
    for kind_name, pref, key in (("tables", ("table", "table-image"), "tables"),
                                 ("figures", ("figure", "figure-image"), "figures"),
                                 ("references", ("reference", "references"), "references")):
        if kind == kind_name:
            group = struct[key]
            if not group["count"]:
                if not head:
                    return None
                return 0, head["page"], head.get("quote", "")[:160], True
            b = first_page(*pref) or head
            return group["count"], group["pages"][0], (b or {}).get("quote", "")[:160], True
    if kind == "page_count":
        if not check.get("pages") or not head:
            return None
        return check["pages"], head["page"], head.get("quote", "")[:160], True
    if kind == "markdown":
        if not head:
            return None
        return os.path.basename(md_path), head["page"], head.get("quote", "")[:160], False
    return None


# ---------------------------------------------------------------- 核验

def check_value(item: dict, texts: dict, struct: dict):
    """单条答案的硬核验。返回 (ok, reasons[list])。"""
    reasons = []
    key = item.get("key")
    value = item.get("value")
    page = item.get("page")
    quote = item.get("quote") or ""
    if value in (None, "", [], {}):
        return False, ["value_empty"]
    if not isinstance(page, int) or page < 1 or page > max(texts.keys() or [0]):
        reasons.append("page_out_of_range")
        return False, reasons
    hay = norm_space(texts.get(page, ""))
    needle = norm_space(quote)
    if not needle:
        reasons.append("quote_empty")
    elif needle[:80] not in hay:
        # 允许跨页续接
        ok = any(needle[:80] in norm_space(texts.get(p, ""))
                 for p in (page - 1, page + 1) if p in texts)
        if not ok:
            reasons.append("quote_not_verbatim")
        else:
            reasons.append("quote_on_neighbour_page")
    # 数字必须出现在引用里（否则就是"数字无来源"）；由结构数出来的计数豁免，
    # 页码本身已在 page 字段单独核验，不要求出现在引用文字里。
    if isinstance(value, str) and not item.get("derived"):
        miss = {n for n in numbers_in(value) if n not in numbers_in(quote)}
        miss = {n for n in miss if not any(n in numbers_in(x) for x in [quote])}
        miss = {n for n in miss if n not in numbers_in(str(page))}
        if miss:
            reasons.append("number_not_in_quote:" + ",".join(sorted(miss)[:5]))
    if isinstance(value, int) and not item.get("derived"):
        if str(value) not in numbers_in(quote):
            reasons.append("number_not_in_quote:%d" % value)
    # 表格题：row / column / value 三者一致
    tab = item.get("table")
    if isinstance(tab, dict):
        for f in ("row", "column"):
            if tab.get(f) in (None, ""):
                reasons.append("table_%s_missing" % f)
        if tab.get("column") and isinstance(value, str) and \
                norm_space(str(tab["column"])) not in norm_space(quote):
            reasons.append("table_column_not_in_quote")
    hard = [r for r in reasons if not r.startswith("quote_on_neighbour")]
    return (not hard), reasons


def verifications(items, texts, struct, contract, case_status_ctx):
    """7 项实际执行的检查，逐条写成 pass/fail。"""
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "result": "pass" if ok else "fail", "detail": detail})

    keys = [k for k, _ in contract]
    answered = {i["key"] for i in items if i.get("value") not in (None, "", [], {})}
    missing = [k for k in keys if k not in answered]
    add("required_fields_present", not missing,
        "missing: %s" % (missing or "none"))

    add("contract_coverage", bool(keys) and len(answered & set(keys)) >= len(keys),
        "%d/%d contract keys answered" % (len(answered & set(keys)), len(keys) or 0))

    pages = [i.get("page") for i in items if isinstance(i.get("page"), int)]
    add("page_range", all(1 <= p <= (struct.get("pages") or 0) for p in pages),
        "pages cited: %s" % sorted(set(pages))[:12])

    verbatim = [i for i in items if not any(r in ("quote_empty", "quote_not_verbatim")
                                            for r in i.get("reasons", []))]
    add("quote_verbatim", len(verbatim) == len(items),
        "%d/%d answers have a verbatim quote on the cited page" % (len(verbatim), len(items)))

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
    add("missing_declared", not missing or bool(declared) or case_status_ctx.get("blocked"),
        "unanswered fields declared as missing_information: %d (status=%s)" %
        (len(declared), case_status_ctx.get("case_status")))
    return checks


def decide_status(checks, parse_status):
    if parse_status == "failed":
        return "failed"
    hard = {"required_fields_present", "quote_verbatim", "number_traceable",
            "table_cell_consistency", "page_range"}
    failed = {c["check"] for c in checks if c["result"] == "fail"}
    if not (failed & hard):
        return "complete"
    if "required_fields_present" in failed:
        return "blocked"
    return "incomplete"


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/output", help="parse_document.py 的输出目录")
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

    blocks = load("blocks.json", {"blocks": []})
    check = load("check.json", {})
    md_path = os.path.join(args.work, "document.md")
    texts = page_texts(paper, blocks) if paper else {}

    struct = structure_profile(blocks, texts, check)

    # ---- 收集答案
    items = []
    if args.answers and os.path.exists(args.answers):
        with open(args.answers, encoding="utf-8") as f:
            payload = json.load(f)
        raw = payload.get("answers") if isinstance(payload, dict) else payload
        for r in (raw or []):
            if isinstance(r, dict) and r.get("key"):
                items.append(dict(r))
    answered_keys = {i["key"] for i in items}

    # 结构类字段用规则补（Agent 没给才补，绝不覆盖 Agent 的答案）
    for key, spec in contract:
        if key in answered_keys:
            continue
        kind = key_kind(key)
        if not kind or kind not in STRUCT_KEYS:
            continue
        got = auto_answer(kind, check, blocks, struct, md_path)
        if got:
            value, page, quote, derived = got
            items.append({"key": key, "value": value, "page": page,
                          "quote": quote, "derived": derived,
                          "source": "deterministic"})
            answered_keys.add(key)

    # 仍未答的必填字段：显式声明缺失原因，状态记 blocked
    for key, spec in contract:
        if key in answered_keys:
            continue
        q = QUESTION_KEYS.search(key) is not None
        items.append({
            "key": key,
            "value": None,
            "page": None,
            "quote": "",
            "missing_information": ("object_not_in_material" if not questions_asked(spec)
                                    else "answer_requires_reading_judgement"),
            "hint": ("该字段需要阅读判断，必须由 Agent 基于 document.md 作答并给出 page+quote"
                     if q or questions_asked(spec) else "材料中未出现该字段对应内容"),
            "source": "unanswered",
        })

    # ---- 逐条核验
    for it in items:
        ok, reasons = check_value(it, texts, struct)
        it["verified"] = bool(ok)
        it["reasons"] = reasons

    parse_status = "ok" if check.get("status") == "pass" else ("partial" if check else "failed")
    if check.get("scanned_pages"):
        parse_status = "partial"
    ctx_status = {"case_status": "incomplete"}
    checks = verifications(items, texts, struct, contract, ctx_status)
    case_status = decide_status(checks, parse_status)
    ctx_status["blocked"] = case_status in ("blocked", "failed")
    # 第二遍：让 missing_declared 反映真实状态
    checks = verifications(items, texts, struct, contract, ctx_status)

    verified_n = sum(1 for i in items if i.get("verified"))
    primary = {
        "parse_status": parse_status,
        "case_status": case_status,
        "answers": [{k: i.get(k) for k in ("key", "value", "page", "verified")}
                    for i in items],
        "verified_answers": verified_n,
        "total_answers": len(items),
        "markdown": "document.md" if os.path.exists(md_path) else None,
        "pages": check.get("pages"),
        "sections": struct["sections"]["count"],
        "tables": struct["tables"]["count"],
        "figures": struct["figures"]["count"],
        "title": check.get("title"),
        "authors": check.get("authors"),
    }

    evidence = [{"page": i["page"], "field": i["key"], "quote": i.get("quote", ""),
                 "verified": i.get("verified")} for i in items if i.get("page")]

    uncertainty = []
    for it in items:
        if not it.get("verified"):
            uncertainty.append({
                "item": "field '%s' not verifiable" % it["key"],
                "reasons": it.get("reasons") or [],
                "missing_information": it.get("missing_information"),
                "impact": "reviewer should treat this field as unconfirmed"})
    if check.get("scanned_pages"):
        uncertainty.append({"item": "pages with little/no text layer: %s" % check["scanned_pages"],
                            "impact": "those pages need OCR; content is not invented here"})

    result = {
        "schema": VERSION,
        "case_id": ctx.get("case_id", "case"),
        "status": parse_status,              # 兼容旧字段名：这份结果能不能用
        "parse": {"status": parse_status,
                  "pages": check.get("pages"),
                  "blocks": check.get("blocks"),
                  "empty_pages": check.get("empty_pages") or [],
                  "scanned_pages": check.get("scanned_pages") or []},
        "case_status": case_status,
        "primary_result": primary,
        "document_structure": struct,
        "answers": items,
        "verification": checks,
        "evidence": evidence,
        "uncertainty": uncertainty,
        "artifacts": [],
        "change_log": [{"at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
                        "note": VERSION + " verify pass"}],
    }

    # 合同字段在结果根上镜像一份：评委按 result["<key>"] 取值也能拿到
    for key, _spec in contract:
        got = next((i for i in items if i["key"] == key), None)
        if got is not None:
            result[key] = got.get("value")

    base = os.path.abspath(out_dir)
    for name, role, mtype in (("document.md", "markdown", "text/markdown"),
                              ("blocks.json", "block_anchors", "application/json"),
                              ("check.json", "self_check", "application/json")):
        p = os.path.join(args.work, name)
        if os.path.exists(p):
            result["artifacts"].append({"path": os.path.relpath(p, base).replace("\\", "/"),
                                        "role": role, "media_type": mtype,
                                        "bytes": os.path.getsize(p),
                                        "sha256": pk.sha256_file(p)})

    res_path = os.path.join(out_dir, "result.json")
    with open(res_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "verification.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": VERSION, "case_id": result["case_id"],
                   "checks": checks, "case_status": case_status,
                   "verified_answers": verified_n, "total_answers": len(items)}, f,
                  ensure_ascii=False, indent=1)

    print(json.dumps({"parse_status": parse_status, "case_status": case_status,
                      "answers": len(items), "verified": verified_n,
                      "failed_checks": [c["check"] for c in checks if c["result"] == "fail"],
                      "out": out_dir}, ensure_ascii=False))
    return 0 if case_status in ("complete", "incomplete") else 2


def questions_asked(spec: dict) -> bool:
    if not isinstance(spec, dict):
        return False
    for k in ("question", "prompt", "asks", "description", "instruction"):
        if spec.get(k):
            return True
    return False


if __name__ == "__main__":
    sys.exit(main())
