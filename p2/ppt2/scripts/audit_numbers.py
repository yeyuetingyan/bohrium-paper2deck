#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_numbers.py — 逐条核对页面上每个数字，能否在源材料里找到**同一个**数字。

为什么要单开一个脚本
--------------------
题面点名的第一号失败是「关键数字从正文抄错或按印象取整」。现有两道检查都不管它：

  * `check_deck.py` 只看版式：字号、溢出、占位符、等比；
  * `verify_evidence.py` 只看引文**这句话**是否出现在所声明的页上。

于是出现一种谁都不管的情况：引文是真的（整句抄对），但页面上的**数字**被改成了
`≈ 92%` 或 `约 3 倍`，引文核验照样 pass。本脚本补的就是这一格。

判据（三级，全部可追溯）
------------------------
对每个数字 token：

  numeric_verified          源材料里能找到同一个数（记录它出现在哪几页）
  numeric_not_found    high 源材料里根本没有这个数
  numeric_rounding      high 源材料里有相对差 < 2% 的数 —— 疑似四舍五入（"按印象取整"）
  numeric_scale         high 存在恰好 10/100/1000 倍的数 —— 疑似单位或小数点搬错
  numeric_mismatch    medium 同数量级但数字不同 —— 疑似抄错（保留给人看）

**没给源材料时本脚本返回 `not_checked`，绝不返回 pass** —— 不核不能当成核过。

声明式例外
----------
模板页脚年份、章节编号这类"不在正文里的合法数字"，用
`plan.deck.number_exceptions = [{"token": "2026", "reason": "模板页脚年份"}]`
逐条声明。每条都会进报告（`declared_exceptions`），**reason 为空直接算错误**，
不允许用例外清单把问题静默吞掉。

用法
----
  python audit_numbers.py plan.json --paper paper.json --json numbers_check.json
  python audit_numbers.py plan.json --source material.md --json numbers_check.json
  python audit_numbers.py plan.json --paper paper.json --deck out.pptx --json numbers_check.json
  python audit_numbers.py plan.json --paper paper.json --strict     # medium 也算不过

退出码：0 = 无 high（非 strict 下也无 medium），2 = 有问题，3 = 没有源材料可核。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _deps  # noqa: E402

# 数字 token：允许千分位逗号与小数点。前后不接数字/小数点，避免从 1.2.3 里切出半截。
NUM_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![\d])")
# 引用型数字：图 3 / 表 2 / Fig. 4 / Table 1 / p.12 / §3.1
REF_PREFIX_RE = re.compile(r"(图|表|Fig\.?|Figure|Table|Tab\.?|p\.|pp\.|§|第|Section)\s*$",
                           re.IGNORECASE)
WS_RE = re.compile(r"\s+")

SOFT_HYPHEN = "\u00ad"
FW_DIGITS = str.maketrans("０１２３４５６７８９．，", "0123456789.,")


def norm_text(s: str) -> str:
    """全角转半角 + 去空白（PDF 会在数字中间断行）。"""
    s = unicodedata.normalize("NFKC", s or "")
    s = s.translate(FW_DIGITS)
    s = s.replace(SOFT_HYPHEN, "")
    return WS_RE.sub("", s)


def to_float(tok: str):
    t = tok.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def tokens_of(text: str):
    """返回 [(raw, value)]，raw 保留原始写法（含千分位）。"""
    out = []
    for m in NUM_RE.finditer(norm_text(text)):
        raw = m.group(1)
        v = to_float(raw)
        if v is not None:
            out.append((raw, v))
    return out


# ----------------------------------------------------------------- corpus
def corpus_from_paper(path):
    with open(path, encoding="utf-8") as f:
        paper = json.load(f)
    pages = paper.get("page_text") or []
    if isinstance(pages, dict):
        items = sorted(pages.items(), key=lambda kv: int(kv[0]))
        pages = [v for _, v in items]
    pages = [p if isinstance(p, str) else str(p) for p in pages]
    return pages, os.path.basename(path)


def corpus_from_source(path):
    """纯文本材料：允许用换页符 \\f 分页（PDF 文本导出的常见形态）。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        raw = f.read()
    pages = raw.split("\f")
    if len(pages) == 1:
        pages = [raw]
    return pages, os.path.basename(path)


def build_index(pages):
    """每页建一个 (raw, value) 列表 + 全局去重索引。"""
    per_page = []
    for i, txt in enumerate(pages):
        toks = tokens_of(txt)
        per_page.append(toks)
    return per_page


def find_number(tok_value, tok_raw, per_page):
    """在源材料里找一个数。返回 (state, pages, detail)。

    精度：先比字面（去掉千分位），再比数值；都不中才谈"疑似取整"。
    """
    raw_flat = tok_raw.replace(",", "")
    exact_pages = []
    for pi, toks in enumerate(per_page):
        for raw, v in toks:
            if raw.replace(",", "") == raw_flat:
                exact_pages.append(pi + 1)
                break
    if exact_pages:
        return "numeric_verified", exact_pages, None

    near_equal = []
    for pi, toks in enumerate(per_page):
        for raw, v in toks:
            if abs(v - tok_value) <= 1e-9 * max(1.0, abs(tok_value)):
                near_equal.append(pi + 1)
                break
    if near_equal:
        return "numeric_verified", near_equal, "按数值相等（写法不同）"

    # 取整嫌疑 / 数量级嫌疑 / 抄错嫌疑
    best_round = None      # (reldiff, page, raw)
    best_scale = None      # (reldiff, page, raw, factor)
    best_same = None       # (reldiff, page, raw)
    for pi, toks in enumerate(per_page):
        for raw, v in toks:
            if v == 0:
                continue
            rel = abs(tok_value - v) / max(abs(v), 1e-12)
            if rel < 0.02 and tok_value != v:
                if best_round is None or rel < best_round[0]:
                    best_round = (rel, pi + 1, raw)
            for factor in (10.0, 100.0, 1000.0, 0.1, 0.01, 0.001):
                if v * factor != 0 and abs(tok_value - v * factor) <= 1e-9 * max(1.0, abs(v * factor)):
                    if best_scale is None:
                        best_scale = (factor, pi + 1, raw)
            if 0.02 <= rel < 0.25:
                if best_same is None or rel < best_same[0]:
                    best_same = (rel, pi + 1, raw)

    if best_round:
        rel, page, raw = best_round
        return ("numeric_rounding", [page],
                "源材料为 %s（相对差 %.2f%%）—— 疑似按印象取整" % (raw, rel * 100))
    if best_scale:
        factor, page, raw = best_scale
        return ("numeric_scale", [page],
                "源材料为 %s ×%g —— 疑似单位/小数点搬错" % (raw, factor))
    if best_same:
        rel, page, raw = best_same
        return ("numeric_mismatch", [page], "源材料附近为 %s（相对差 %.1f%%）" % (raw, rel * 100))
    return "numeric_not_found", [], "源材料里找不到该数字"


# ----------------------------------------------------------------- plan side
def slide_text_fields(sl):
    """页面上**看得见**的文本 + 它属于哪个字段（讲稿 notes 不算，备注不上屏）。"""
    out = []
    for key in ("title", "subtitle", "claim"):
        val = sl.get(key)
        if isinstance(val, str) and val.strip():
            out.append((key, val))
    for i, b in enumerate(sl.get("bullets") or []):
        t = (b or {}).get("text") if isinstance(b, dict) else str(b)
        if t:
            out.append(("bullets[%d]" % i, t))
    for i, c in enumerate(sl.get("columns") or []):
        if not isinstance(c, dict):
            continue
        if c.get("title"):
            out.append(("columns[%d].title" % i, c["title"]))
        for j, it in enumerate(c.get("items") or []):
            if it:
                out.append(("columns[%d].items[%d]" % (i, j), str(it)))
    tab = sl.get("table") or {}
    for r, row in enumerate(tab.get("rows") or []):
        for c, cell in enumerate(row):
            if cell is not None and str(cell).strip():
                out.append(("table.rows[%d][%d]" % (r, c), str(cell)))
    fig = sl.get("figure") or {}
    for key in ("caption", "label"):
        if fig.get(key):
            out.append(("figure.%s" % key, str(fig[key])))
    for i, e in enumerate(sl.get("evidence") or []):
        lab = (e or {}).get("label")
        if lab:
            out.append(("evidence[%d].label" % i, str(lab)))
    return out


def is_reference_number(normed_text, m):
    """`图 3` / `p.12` / `§3.1` 这类数字是定位符，不是测量值 —— 单独归类。

    ★ 必须传**已经 norm 过的文本**：m.start() 是 norm 后文本里的下标，
      拿它去切原文会错位（旧实现就切错了，于是"图 1"被当成测量值报 high）。
    """
    prefix = normed_text[:m.start()][-12:]
    return bool(REF_PREFIX_RE.search(prefix))


# 元素符号表（够用即可：判"这段字母是不是化学式"不需要全表，需要的是**每个字母块**
# 都必须是合法元素符号 —— 这一条就能把 "PCE42%" 这种挡在门外，因为 E 不是元素）。
ELEMENTS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si",
    "P", "S", "Cl", "Ar", "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni",
    "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr", "Nb",
    "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er",
    "Tm", "Yb", "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl",
    "Pb", "Bi", "Th", "U",
}
ELEMENT_CHUNK_RE = re.compile(r"[A-Z][a-z]?")


def chemical_subscript_formula(normed_text, m):
    """这个数字是不是**化学式下标**？返回 (是否, 式样, 理由)。

    ★ 旧判据是"数字前面一个字符是 ASCII 字母就算化学式"，于是
      `钝化组初始 PCE99.9%` 里的 99.9 被当成"化学式里的数字"**既不判过也不判错** ——
      一个编造的效率值就这样整链逃逸（盲验实测：issues={0,0,0}、status=pass）。
      更糟的是它连**正常写法**也吃：`PCE 22.4%` 去空白后是 `PCE22.4%`，
      真值 22.4 也变成"化学式数字"，于是报告只写 verified=25 却看不出有 9 个数根本没核。

    现在的判据（三条同时成立才算化学式下标）：
      1. 数字是**纯整数**（带小数点的 99.9 一定不是下标）；
      2. 紧邻前面的字母串能切成 `[A-Z][a-z]?` 块，且**每一块都是合法元素符号**
         （`SnO2` → Sn+O ✓；`PCE` → P+C+E，E 不是元素 ✗）；
      3. 数字后面不能紧跟 `.`/`%`/数字/单位字母，即它得是一个下标的**结尾**。
    另：下标不超过 3 位（SnO2 / C60 / LiFePO4 够用，`PCE1234` 不该靠"是化学式"混过去）。
    """
    i, j = m.start(), m.end()
    raw = m.group(1).replace(",", "")
    if "." in raw or len(raw) > 3:
        return False, None, "带小数点或过长，不可能是化学式下标"
    if j < len(normed_text) and normed_text[j] in ".%0123456789":
        return False, None, "数字后紧跟 . % 或数字，不构成下标结尾"
    letters = ""
    k = i - 1
    while k >= 0 and normed_text[k].isascii() and normed_text[k].isalpha():
        letters = normed_text[k] + letters
        k -= 1
    if not letters:
        return False, None, "数字前没有字母"
    chunks, pos = [], 0
    while pos < len(letters):
        mm = ELEMENT_CHUNK_RE.match(letters, pos)
        if not mm:
            return False, None, "字母串 %r 切不出元素块（不是化学式）" % letters
        chunks.append(mm.group(0))
        pos = mm.end()
    bad = [c for c in chunks if c not in ELEMENTS]
    if bad:
        return False, None, ("只出现 ASCII 字母但 %r 不是元素符号 —— 按普通数字核"
                             % ("".join(bad)))
    return True, "%s%s" % (letters, raw), "化学式下标（%s）" % "+".join(chunks)


# ----------------------------------------------------------------- deck side
def deck_numbers(path, short_title=""):
    """产物里每页出现的数字集合（用来抓"计划里没有、却出现在片子上"的数）。"""
    from pptx import Presentation
    prs = Presentation(path)
    out = []
    for slide in prs.slides:
        toks = []
        for shp in slide.shapes:
            if not shp.has_text_frame:
                continue
            for p in shp.text_frame.paragraphs:
                line = "".join(r.text for r in p.runs)
                if not line.strip():
                    continue
                # chrome：页脚短标题、页码 "n / total"、证据行 "来源：…"
                if short_title and norm_text(line).replace(" ", "") == norm_text(short_title):
                    continue
                if re.fullmatch(r"\s*\d+\s*/\s*\d+\s*", line):
                    continue
                if norm_text(line).startswith("来源") or norm_text(line).lower().startswith("source"):
                    toks.extend(["__ref__%s" % t for t, _ in tokens_of(line)])
                    continue
                toks.extend(t for t, _ in tokens_of(line))
        out.append(toks)
    return out


# ----------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False, description="audit every on-slide number against the source material")
    ap.add_argument("plan")
    ap.add_argument("--paper", default=None, help="extract_paper.py 的 paper.json（用 page_text）")
    ap.add_argument("--source", default=None, help="纯文本材料（\\f 分页）")
    ap.add_argument("--deck", default=None,
                    help="产物 pptx：额外核对「计划里没有的数字不许出现在片子上」")
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--strict", action="store_true", help="medium 也算不过")
    args = ap.parse_args(argv)

    with open(args.plan, encoding="utf-8") as f:
        plan = json.load(f)
    deck_meta = plan.get("deck") or {}
    slides = plan.get("slides") or []

    if args.paper:
        pages, src_name = corpus_from_paper(args.paper)
    elif args.source:
        pages, src_name = corpus_from_source(args.source)
    else:
        report = {"schema": "numbers-check/v1", "status": "not_checked",
                  "reason": "未提供源材料（--paper / --source），数字未核 —— 不得据此声称数字正确",
                  "numbers_total": 0, "numbers_verified": 0,
                  "issues": {"high": 0, "medium": 0, "low": 0}, "by_number": []}
        if args.json_out:
            with open(args.json_out, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({"status": report["status"], "reason": report["reason"]},
                         ensure_ascii=False))
        return 3

    per_page = build_index(pages)
    n_pages = len(pages)

    exceptions = {}
    scoped_exceptions = {}
    bad_exceptions = []
    for i, ex in enumerate(deck_meta.get("number_exceptions") or []):
        tok = str((ex or {}).get("token") or "").strip()
        reason = str((ex or {}).get("reason") or "").strip()
        scope = (ex or {}).get("slides") or []
        if not tok or len(reason) < 4:
            bad_exceptions.append({"index": i, "token": tok, "reason": reason})
            continue
        key = tok.replace(",", "")
        exceptions[key] = reason
        if scope:
            scoped_exceptions[key] = {str(s) for s in scope}

    entries = []
    counts = {"high": 0, "medium": 0, "low": 0}
    verified = 0
    total = 0
    formula_tokens = 0
    # ★ 声明例外**不是"核过"**：它只是"经人工声明、不进失败计数"。
    #   旧实现把它也 `verified += 1`，于是报告里出现"38 个数字 26 个可溯源"，
    #   而其中 1 个其实是例外 —— 数字必须对得上它自己的名字。
    declared_ok = 0

    for si, sl in enumerate(slides):
        sid = str(sl.get("id") or "#%d" % (si + 1))
        ev_pages = sorted({e.get("page") for e in (sl.get("evidence") or [])
                           if isinstance(e.get("page"), int)})
        for field, text in slide_text_fields(sl):
            nt = norm_text(text)
            for m in NUM_RE.finditer(nt):
                raw = m.group(1)
                val = to_float(raw)
                if val is None:
                    continue
                total += 1
                flat = raw.replace(",", "")
                if flat in exceptions and (flat not in scoped_exceptions
                                           or sid in scoped_exceptions[flat]):
                    declared_ok += 1
                    entries.append({"slide": sid, "field": field, "token": raw,
                                    "state": "declared_exception",
                                    "reason": exceptions[flat],
                                    "scoped_to": sorted(scoped_exceptions.get(flat, [])) or None,
                                    "pages": []})
                    continue
                if is_reference_number(nt, m):
                    entries.append({"slide": sid, "field": field, "token": raw,
                                    "state": "reference_number",
                                    "reason": "定位符（图/表/页码/章节），由 verify_evidence 另行核对",
                                    "pages": ev_pages})
                    continue
                is_formula, formula_id, why = chemical_subscript_formula(nt, m)
                # ★ 化学式下标（SnO2 的 2）**单独列出来**，但不参与"编造数字"的判定：
                #   它不是测量值，去源材料里找"2"没有意义。
                #   关键是它必须**逐条可见**（state + formula_id + reason 三件套都进报告），
                #   而不是像旧版那样混进"既不判过也不判错"的黑箱，让 9 个未核数字
                #   在 `verified=25` 背后消失。
                if is_formula:
                    formula_tokens += 1
                    entries.append({"slide": sid, "field": field, "token": raw,
                                    "state": "formula_subscript",
                                    "formula": formula_id,
                                    "reason": why,
                                    "pages": []})
                    continue
                if m.start() > 0 and nt[m.start() - 1:m.start()].isascii() \
                        and nt[m.start() - 1:m.start()].isalpha():
                    # 前面有 ASCII 字母但**不是**化学式 → 按普通数字照核，并把"为什么不是化学式"记下来
                    entries.append({"slide": sid, "field": field, "token": raw,
                                    "state": "literal_letters_prefixed",
                                    "reason": why,
                                    "pages": []})
                    state, found_pages, detail = find_number(val, raw, per_page)
                    entries[-1]["state"] = state
                    entries[-1]["detail"] = detail or ""
                    if state == "numeric_verified":
                        verified += 1
                        if ev_pages and found_pages and not (set(found_pages) & set(ev_pages)):
                            entries[-1]["level"] = "low"
                            counts["low"] += 1
                    else:
                        level = "medium" if state == "numeric_mismatch" else "high"
                        entries[-1]["level"] = level
                        counts[level] += 1
                    continue
                state, found_pages, detail = find_number(val, raw, per_page)
                entry = {"slide": sid, "field": field, "token": raw, "state": state,
                         "pages": found_pages, "evidence_pages": ev_pages}
                if detail:
                    entry["detail"] = detail
                if state == "numeric_verified":
                    verified += 1
                    if ev_pages and found_pages and not (set(found_pages) & set(ev_pages)):
                        entry["state"] = "numeric_verified_off_declared_pages"
                        entry["level"] = "low"
                        counts["low"] += 1
                        entry["detail"] = ("该数字出现在源材料 p.%s，但本页声明的证据页是 %s"
                                           % (found_pages, ev_pages))
                else:
                    level = "medium" if state == "numeric_mismatch" else "high"
                    entry["level"] = level
                    counts[level] += 1
                entries.append(entry)

    # ---- 反向核对：片子上不该有"计划里没有的数字"
    deck_extra = []
    deck_unchecked = False
    if args.deck and os.path.exists(args.deck):
        try:
            per_slide_deck = deck_numbers(args.deck, deck_meta.get("short_title") or "")
        except Exception as e:
            # ★ 缺 python-pptx 时**不能崩**：源材料侧的审计照跑，只是"片上反向核"未做，
            #   并且要明确记下来，不许默默当成"片子上没有多余数字"。
            _deps.note("python-pptx", "读不了产物（%s: %s）" % (type(e).__name__, e),
                       "deck 反向核验**未做**（不是通过）；页面上多余的数字未被发现不代表没有")
            per_slide_deck = []
            deck_unchecked = True
        # 封面副标题可能由工单从 plan.deck.minutes 派生（`受众 · N 分钟`），
        # 该数字是案例约束而非论文数据；只允许出现在封面，不进论文数字审计。
        minutes_allowed = set()
        _mins = deck_meta.get("minutes")
        if isinstance(_mins, (int, float)) and not isinstance(_mins, bool):
            minutes_allowed = {t.replace(",", "") for t, _ in
                               tokens_of("%g" % float(_mins))}
        for si, toks in enumerate(per_slide_deck):
            plan_toks = set()
            if si < len(slides):
                for _, text in slide_text_fields(slides[si]):
                    plan_toks |= {t.replace(",", "") for t, _ in tokens_of(text)}
            for t in toks:
                if t.startswith("__ref__"):
                    continue
                if t.replace(",", "") in plan_toks:
                    continue
                if si == 0 and t.replace(",", "") in minutes_allowed:
                    continue
                deck_extra.append({"slide": si + 1, "token": t})
        if deck_extra:
            counts["high"] += len(deck_extra)

    status = "fail" if (counts["high"] or bad_exceptions) else (
        "warn" if (counts["medium"] or (args.strict and counts["low"])) else "pass")
    # ★ 片上的反向核没做（缺 python-pptx），"pass" 就不成立 —— 只能到 warn：
    #   源材料侧核过了，但"页面上多出来的数字"这一维是空的。
    if deck_unchecked and status == "pass":
        status = "warn"

    report = {
        "schema": "numbers-check/v1",
        "status": status,
        "source": src_name,
        "pages_in_source": n_pages,
        "slides": len(slides),
        "numbers_total": total,
        "numbers_verified": verified,
        "declared_exception_count": declared_ok,
        "formula_tokens": formula_tokens,
        "numbers_unchecked": (total - verified - declared_ok - formula_tokens
                              - sum(1 for e in entries
                                    if e.get("state") == "reference_number")),
        "issues": counts,
        "declared_exceptions": [{"token": k, "reason": v} for k, v in exceptions.items()],
        "invalid_exceptions": bad_exceptions,
        "deck_numbers_not_in_plan": deck_extra,
        "deck_reverse_check": "not_checked" if deck_unchecked else (
            "checked" if (args.deck and os.path.exists(args.deck)) else "no_deck"),
        "degraded": _deps.degraded(),
        # ★ 被"化学式下标"豁免的数字必须**逐条可见**：谁也不能拿"是化学式"当免检牌。
        #   `make_result` 会把这份清单原样放进 numbers_traceable 的 detail 里，
        #   于是报告读者能一眼数出"到底有几个数没走溯源、分别是什么、为什么"。
        "formula_subscripts": [
            {"token": e.get("token"), "formula": e.get("formula"),
             "reason": e.get("reason"), "slide": e.get("slide"),
             "field": e.get("field")}
            for e in entries if e.get("state") == "formula_subscript"
        ],
        "by_number": entries,
        "limits": [
            "只比对**数字本身**是否出现在源材料里，不判断这个数在该语境下是否被正确引用"
            "（同一页可能有多个相近的数）。",
            "不处理中文数字、罗马数字、区间写法（3–5 会拆成 3 与 5 两个 token 各自核对）。",
            "只有**真化学式下标**（SnO2 / C60 / TiO2：纯整数、前面的字母块每个都是元素符号、"
            "数字是下标结尾）才记 `formula_subscript`，逐条带 `formula` 与 `reason` 出现在报告里；"
            "`PCE99.9%` 这种**不是**化学式，按普通数字照核（旧版靠「前面有字母」放过，"
            "编造的数字会整链逃逸 —— 盲验实测打穿过）。",
            "`numbers_unchecked` = 总数 − 已核 − 声明例外 − 化学式下标 − 定位符。"
            "它**应该恒为 0**：不为 0 说明有数字既没核也没归类，那是判据漏了。",
            "声明式例外可加 slides 作用域（只对该页生效），不加则对整个 deck 生效。",
            "源材料若是扫描件且未 OCR，本检查会给出 not_found —— 那是 OCR 问题，不是页面问题，"
            "请在 result.json 的 exceptions 里写明。",
            "reference_number（图 3 / p.12）只归类不算通过，由 verify_evidence.py 核。",
        ],
    }
    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)) or ".", exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8", newline="\n") as f:
            f.write(out + "\n")
    print(json.dumps({"status": status, "numbers_total": total,
                      "numbers_verified": verified,
                      "declared_exception_count": declared_ok, "issues": counts,
                      "deck_reverse_check": report["deck_reverse_check"],
                      "degraded": len(report["degraded"]),
                      "deck_numbers_not_in_plan": len(deck_extra)},
                     ensure_ascii=False))
    ok = (status == "pass") or (status == "warn" and not args.strict)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
