#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_narrative.py — 核对「主线 → 页级主张 → 讲解顺序 → 讲稿」这条叙事链。

为什么单开
----------
`validate_plan.py` 管的是**字段在不在、格式对不对**（有没有 claim、证据锚点、
版式名是否真在模板里）。它管不了叙事：

  * 十页里有没有一页在讲"研究问题"？
  * "局限"是不是排到了"结果"前面？
  * 每页主张是**一句主张**，还是把摘要整段搬上来？
  * 讲稿（notes）是给嘴用的，还是把幻灯片上的字又抄了一遍？
  * 12 分钟的汇报，备注总量撑得住还是根本讲不完？

这些是题面第 1、2 项交付（主线 / 页级主张 / 讲解顺序）的判据，必须能红。

判据（每条都有 code，可被测试逐条断言）
----------------------------------------
hard  narrative_mainline_missing      deck.mainline 缺 question/method/results/limitations
hard  narrative_role_unknown          某页 role 不在词表里
hard  narrative_role_missing          内容页没写 role
hard  narrative_role_coverage         主线四要素里至少一项没有任何一页承担
hard  narrative_order_violation       问题→方法→结果→局限 的顺序被打乱
hard  narrative_cover_position        cover 不在第 1 页 / closing 出现在倒数第二页之前
hard  slide_overdense                 单页可见字数超过 density_limit（"把摘要塞进文本框"）
hard  claim_too_long                  页级主张超过 claim_limit 字（那是段落，不是主张）
hard  notes_missing                   内容页没有讲稿
hard  notes_too_short                 讲稿 < 12 字（等于没有）
hard  notes_over_budget               备注总量 > minutes × 语速 × over_ratio（讲不完）
hard  figure_caption_label_mismatch   图注写的"图 N"与 figure.label 的编号不一致
soft  notes_duplicates_slide          讲稿与幻灯片文字重合 ≥ 70%（念稿子，不加信息）
soft  notes_under_budget              备注总量 < minutes × 语速 × 0.25（空场）
soft  claim_not_a_claim               主张里没有任何断言性标记（全是名词堆叠）

语速口径写在 `--rate`（默认中文 240 字/分；`--lang en` 时默认 150 词/分）。
所有阈值都能从命令行改，改过的值会原样写进报告（`thresholds`），**不隐藏口径**。

用法
----
  python validate_narrative.py plan.json --json narrative_check.json
  python validate_narrative.py plan.json --rate 200 --density-limit 460 --json out.json

退出码：0 = 无 hard（非 strict 下也无 soft），1 = 有。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

# role 词表 → 主线四要素（mainline family）。映射是**显式**的，报告里会列出，
# 不允许"看起来像结果页就算结果"这种隐式判断。
ROLE_FAMILY = {
    "cover": "cover",
    "question": "question", "gap": "question", "motivation": "question",
    "method": "method", "design": "method", "setup": "method",
    "result": "result", "figure": "result", "table": "result",
    "comparison": "result", "evidence": "result",
    "limitation": "limitation", "threat": "limitation",
    "outlook": "outlook", "closing": "closing", "thanks": "closing",
}
MAINLINE_FAMILIES = ("question", "method", "result", "limitation")
REQUIRED_ORDER = ["question", "method", "result", "limitation"]
COVER_KINDS = ("title", "closing", "section")

# 断言性标记（中英）：主张里至少要有这些里的一个，否则更像"标题党名词堆"
CLAIM_MARKERS = ("因为", "因此", "表明", "显示", "验证", "支持", "优于", "提高", "降低",
                 "达到", "导致", "说明", "证明", "不一致", "显著", "首次",
                 "shows", "suggests", "because", "than", "improves", "reduces",
                 "enables", "reveals", "indicates", "≈", "=", "→", "vs")

WS_RE = re.compile(r"\s+")


def norm(s):
    return WS_RE.sub("", s or "")


def visible_text(sl):
    parts = [sl.get("title") or "", sl.get("subtitle") or "", sl.get("claim") or ""]
    for b in sl.get("bullets") or []:
        parts.append((b or {}).get("text") if isinstance(b, dict) else str(b))
    for c in sl.get("columns") or []:
        if isinstance(c, dict):
            parts.append(c.get("title") or "")
            parts.extend(str(i) for i in (c.get("items") or []))
    tab = sl.get("table") or {}
    for row in tab.get("rows") or []:
        parts.extend("" if v is None else str(v) for v in row)
    fig = sl.get("figure") or {}
    parts.append(fig.get("caption") or "")
    return "\n".join(p for p in parts if p)


def char_count(text):
    """可见字数：去空白后按字符数（中文一个字算一个；英文按字符近似，见 --lang）。"""
    return len(norm(text))


def word_count(text):
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", text or ""))


def overlap_ratio(a, b):
    """a 的可拆 n-gram 有多大比例也出现在 b 里（中文不分词，用 4-gram）。"""
    a, b = norm(a), norm(b)
    if len(a) < 8:
        return 0.0
    n = 4
    grams = [a[i:i + n] for i in range(0, len(a) - n + 1)]
    if not grams:
        return 0.0
    hit = sum(1 for g in grams if g in b)
    return hit / len(grams)


def figure_number(text):
    m = re.search(r"(?:图|fig\.?|figure)\s*([0-9]+)", text or "", re.IGNORECASE)
    return m.group(1) if m else None


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False, description="validate the narrative chain of a deck plan")
    ap.add_argument("plan")
    ap.add_argument("--lang", choices=["zh", "en"], default="zh")
    ap.add_argument("--rate", type=float, default=None,
                    help="讲稿语速（字/分 或 词/分）；默认 zh 240，en 150")
    ap.add_argument("--density-limit", type=float, default=520.0,
                    help="单页可见字数上限，默认 520")
    ap.add_argument("--claim-limit", type=int, default=60,
                    help="页级主张字数上限，默认 60")
    ap.add_argument("--over-ratio", type=float, default=2.5,
                    help="备注总量 / 时间预算 超过这个倍数算讲不完，默认 2.5")
    ap.add_argument("--json", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)

    rate = args.rate if args.rate else (240.0 if args.lang == "zh" else 150.0)

    with open(args.plan, encoding="utf-8") as f:
        plan = json.load(f)
    deck = plan.get("deck") or {}
    slides = plan.get("slides") or []

    errors, warnings, checks = [], [], []

    def err(code, detail, slide=None):
        errors.append(detail)
        checks.append({"check": code, "status": "fail", "detail": detail, "slide": slide,
                       "severity": "hard"})

    def warn(code, detail, slide=None):
        warnings.append(detail)
        checks.append({"check": code, "status": "fail", "detail": detail, "slide": slide,
                       "severity": "soft"})

    def ok(code, detail, slide=None, severity="hard"):
        checks.append({"check": code, "status": "pass", "detail": detail, "slide": slide,
                       "severity": severity})

    # ---- 1. 主线四要素声明
    ml = deck.get("mainline") or {}
    missing_ml = [k for k in ("question", "method", "results", "limitations") if not ml.get(k)]
    if not ml:
        err("narrative_mainline_missing",
            "plan.deck.mainline 缺失 —— 题面第 1 项交付（研究问题/方法/结果/局限形成主线）没有落地")
    elif missing_ml:
        err("narrative_mainline_missing",
            "plan.deck.mainline 缺少 %s —— 主线四要素必须逐项写出，不能只写一句总述"
            % ", ".join(missing_ml))
    else:
        ok("narrative_mainline_missing", "主线四要素齐备（question/method/results/limitations）")

    # ---- 2. role 词表与覆盖
    families = []          # (index, family, role, slide_id)
    for i, sl in enumerate(slides):
        sid = str(sl.get("id") or "#%d" % (i + 1))
        role = (sl.get("role") or "").strip()
        kind = (sl.get("type") or "").strip()
        if not role:
            if kind in COVER_KINDS:
                err("narrative_role_missing", "%s: 封面/结语页也请写明 role（cover/closing）" % sid, sid)
            else:
                err("narrative_role_missing",
                    "%s: 内容页没有 role —— 每页承担的叙事角色必须写明" % sid, sid)
            continue
        if role not in ROLE_FAMILY:
            err("narrative_role_unknown",
                "%s: role '%s' 不在词表 %s 内" % (sid, role, sorted(ROLE_FAMILY)), sid)
            continue
        families.append((i, ROLE_FAMILY[role], role, sid))

    covered = {f for _, f, _, _ in families}
    lacking = [f for f in MAINLINE_FAMILIES if f not in covered]
    if lacking:
        err("narrative_role_coverage",
            "主线要素 %s 没有任何一页承担 —— 稿子讲不全 问题/方法/结果/局限" % lacking)
    else:
        ok("narrative_role_coverage", "主线四要素各有页面承担：%s"
           % {f: [sid for _, fam, _, sid in families if fam == f] for f in MAINLINE_FAMILIES})

    # ---- 3. 讲解顺序（按 family 首次出现的页序）
    first = {}
    for idx, fam, _, _ in families:
        first.setdefault(fam, idx)
    positions = [(fam, first[fam]) for fam in REQUIRED_ORDER if fam in first]
    viol = []
    for a, b in zip(positions, positions[1:]):
        if a[1] > b[1]:
            viol.append("%s(第 %d 页) 排在 %s(第 %d 页) 之后"
                        % (a[0], a[1] + 1, b[0], b[1] + 1))
    if viol:
        err("narrative_order_violation",
            "讲解顺序被打乱：%s —— 听众会先听到结论再听到问题" % "；".join(viol))
    else:
        ok("narrative_order_violation",
           "顺序符合 问题→方法→结果→局限：%s"
           % " → ".join("%s(第 %d 页)" % (f, i + 1) for f, i in positions))

    cover_pos = [idx for idx, fam, _, _ in families if fam == "cover"]
    close_pos = [idx for idx, fam, _, _ in families if fam == "closing"]
    cover_bad = [i for i in cover_pos if i != 0]
    close_bad = [i for i in close_pos if i < max(0, len(slides) - 2)]
    if cover_bad or close_bad:
        err("narrative_cover_position",
            "封面页位置不对（出现在第 %s 页）/ 结语页出现得太早（第 %s 页，共 %d 页）"
            % ([i + 1 for i in cover_bad], [i + 1 for i in close_bad], len(slides)))
    else:
        ok("narrative_cover_position", "封面在首、结语在末尾两页内")

    # ---- 4. 密度 / 主张 / 讲稿
    density_limit = args.density_limit
    notes_total = 0
    for i, sl in enumerate(slides):
        sid = str(sl.get("id") or "#%d" % (i + 1))
        kind = (sl.get("type") or "").strip()
        n = char_count(visible_text(sl))
        if n > density_limit:
            err("slide_overdense",
                "%s: 可见文字 %d 字 > 上限 %g —— 这是「把段落塞进文本框」的形状，请删到要点"
                % (sid, n, density_limit), sid)
        claim = (sl.get("claim") or "").strip()
        if claim:
            if len(claim) > args.claim_limit:
                err("claim_too_long",
                    "%s: 页级主张 %d 字 > %d —— 主张要一句话，长的是解释，应该进讲稿"
                    % (sid, len(claim), args.claim_limit), sid)
            elif not any(k in claim for k in CLAIM_MARKERS):
                warn("claim_not_a_claim",
                     "%s: 主张里没有任何断言性用词，读起来像标题堆叠：%r"
                     % (sid, claim[:40]), sid)
        notes = (sl.get("notes") or "").strip()
        notes_total += len(notes)
        if kind not in ("title", "closing") and not notes:
            err("notes_missing", "%s: 内容页没有讲稿 —— 题面要求「必要讲稿/备注」" % sid, sid)
        elif notes and len(notes) < 12:
            err("notes_too_short", "%s: 讲稿只有 %d 字 —— 等于没写" % (sid, len(notes)), sid)
        elif notes:
            r = overlap_ratio(notes, visible_text(sl))
            if r >= 0.7:
                warn("notes_duplicates_slide",
                     "%s: 讲稿与页面文字重合 %.0f%% —— 讲稿应补衔接/证据/取舍，不是念稿"
                     % (sid, r * 100), sid)

    # ---- 5. 时间预算
    # ★ 逐页判据要在**通过时也留痕**：只有失败才写 checks 的报告，
    #   外面无法区分"核过了、都过"和"根本没核"。聚合一条 pass 记录，
    #   让自检的 baseline（好产物）能读到 pass —— 否则负向注入的成对断言无法成立。
    per_slide_codes = ("slide_overdense", "claim_too_long", "notes_missing",
                       "notes_too_short", "notes_duplicates_slide", "claim_not_a_claim")
    for code in per_slide_codes:
        fails = [c for c in checks if c["check"] == code and c["status"] == "fail"]
        if not fails:
            ok(code, "逐页核对：%s 无违约（共 %d 页）" % (code, len(slides)),
               severity="soft" if code in ("notes_duplicates_slide", "claim_not_a_claim")
               else "hard")

    minutes = deck.get("minutes")
    budget_upper = budget_lower = None
    if isinstance(minutes, (int, float)) and minutes > 0:
        planned_words = minutes * rate
        budget_upper = planned_words * args.over_ratio
        budget_lower = planned_words * 0.25
        if notes_total > budget_upper:
            err("notes_over_budget",
                "讲稿 %d 字，%g 分钟 × %g 字/分 = %.0f 字，超过上限 %.0f —— 讲不完，需删或改时"
                % (notes_total, minutes, rate, planned_words, budget_upper))
        elif notes_total < budget_lower:
            warn("notes_under_budget",
                 "讲稿 %d 字，预算约 %.0f 字，低于下限 %.0f —— 会空场"
                 % (notes_total, planned_words, budget_lower))
        else:
            ok("notes_over_budget",
               "讲稿 %d 字 / 预算 %.0f 字（%g 分钟 × %g 字/分，允许 %.1f 倍）"
               % (notes_total, planned_words, minutes, rate, args.over_ratio))
    else:
        warn("notes_over_budget",
             "deck.minutes 未给出 —— 无法核对「固定时长」是否撑得住（讲稿 %d 字）" % notes_total)

    # ---- 6. 图注编号 vs figure.label（"图注和图上标注对不上"）
    fig_checked = 0
    for i, sl in enumerate(slides):
        sid = str(sl.get("id") or "#%d" % (i + 1))
        fig = sl.get("figure") or {}
        lbl_num = (re.sub(r"^(?:figure|fig\.?|table)\s*", "",
                          str(fig.get("label") or ""), flags=re.IGNORECASE).strip()
                   or None)
        cap_num = figure_number(fig.get("caption"))
        if lbl_num and cap_num:
            fig_checked += 1
            if lbl_num != cap_num:
                err("figure_caption_label_mismatch",
                    "%s: 图注写的是「图 %s」，而 figure.label 是「%s」—— 图号必须一致"
                    % (sid, cap_num, fig.get("label")), sid)
    if fig_checked:
        ok("figure_caption_label_mismatch", "%d 页的图注编号与 label 一致" % fig_checked)

    status = "fail" if errors else ("warn" if (warnings and args.strict) else "pass")
    report = {
        "schema": "narrative-check/v1",
        "status": "fail" if errors else "pass",
        "slides": len(slides),
        "role_map": [{"slide": sid, "role": role, "family": fam, "index": idx + 1}
                     for idx, fam, role, sid in families],
        "mainline_covered": {f: [sid for _, fam, _, sid in families if fam == f]
                             for f in MAINLINE_FAMILIES},
        "notes_total_chars": notes_total,
        "thresholds": {"rate": rate, "lang": args.lang, "density_limit": density_limit,
                       "claim_limit": args.claim_limit, "over_ratio": args.over_ratio,
                       "minutes": minutes},
        "errors": errors, "warnings": warnings, "compliance_checks": checks,
        "limits": [
            "role 到主线要素的映射是显式词表（见 ROLE_FAMILY），不做语义判断。",
            "字数密度用字符数近似，中英混排时偏保守；阈值可用 --density-limit 改。",
            "讲稿重合度用 4-gram，中文不分词，短句可能偏低。",
        ],
    }
    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            f.write(out + "\n")
    print(json.dumps({"status": report["status"], "slides": len(slides),
                      "notes_total_chars": notes_total,
                      "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 0 if (not errors and (not args.strict or not warnings)) else 1


if __name__ == "__main__":
    sys.exit(main())
