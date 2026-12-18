#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建前 layout budget：在 build_deck 之前估一遍每页文字是否会溢出。

为什么要有它：`check_deck.py` 是**构建后**对产成的 pptx 量溢出；那时文案已经写死，
超了只能回头改计划。本脚本在**构建前**对 slot_plan 做同一方向的估算（按真实字体
度量：有 Pillow + 字体文件时走 `build_deck.text_width_pt`，没有就退到字符宽度
近似并在 font_metrics 里如实写明），落一份 `layout_budget.json` 让人看得见
「构建前已估」。它**不阻断构建**，只把风险页点出来：`status=warn` + rc=0；
加 `--strict` 时风险页会让 rc=1（可选闸门）。

估算依据（都在输出里写清，不藏）：
  * 字号：没给模板字号时的默认阶梯（title 28 / subtitle 16 / body 18 / sub 15.5 /
    table 11 / caption 12 pt）；有 template_map 时按占位符类型取同一套阶梯。
  * 文本框：有 template_map 且该页声明了 layout 时，用版式里对应占位符的
    width_in / height_in；否则用内置 16:9 安全区（左右各 0.62in 边距）。
  * 行高系数 1.22，文本框内边距 0.1in；`fill_ratio = needed / available`，
    > 1.0 记 overflow_risk（与 check_deck 的 1.02 容差同向，这里更保守取 1.0）。
     这是**估算**不是渲染测量：最终以 check_deck / 渲染复核为准。

用法：
  python layout_budget.py work/slot_plan.json --template-map work/template_map.json \
      --out work/layout_budget.json
退出码：0 = 估算完成（pass 或 warn）；1 = --strict 且存在风险页；2 = 计划读不了。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SCHEMA = "layout-budget/v1"
DEFAULT_CANVAS = (13.333, 7.5)
MARGIN_IN = 0.62
INSET_IN = 0.10
LINE_FACTOR = 1.22
TITLE_PT, SUBTITLE_PT, BODY_PT, BODY_SUB_PT = 28.0, 16.0, 18.0, 15.5
TABLE_PT, CAPTION_PT, SECTION_PT = 11.0, 12.0, 16.0

_TEXT_WIDTH = None
_WRAP_COUNT = None
_METRICS_ENGINE = "char-width fallback (CJK=1.0em, latin=0.55em)"
try:                                    # 复用构建器的真实字体度量；不可用则退到近似
    from build_deck import text_width_pt as _TEXT_WIDTH
    from build_deck import wrap_count as _WRAP_COUNT
    _METRICS_ENGINE = "build_deck.text_width_pt / wrap_count (Pillow+font when available)"
except Exception as _e:                 # pragma: no cover - 依赖缺失时的诚实降级
    _METRICS_ENGINE = "char-width fallback (%s: %s)" % (type(_e).__name__, _e)


def text_width_pt(text, size_pt, bold=False):
    """文本宽度（pt）。优先真实字体度量，失败退到字符宽度近似。"""
    if _TEXT_WIDTH is not None:
        try:
            return _TEXT_WIDTH(text, size_pt, bold)
        except Exception:
            pass
    total = 0.0
    for ch in str(text or ""):
        total += size_pt * 1.0 if ord(ch) > 0x2E7F else size_pt * 0.55
    return total


def wrap_lines(text, size_pt, width_pt, bold=False):
    """按宽度折行后的行数（空行也占一行）。"""
    if _WRAP_COUNT is not None:
        try:
            return sum(max(1, int(_WRAP_COUNT(seg, size_pt, width_pt, bold)))
                       for seg in str(text or "").split("\n"))
        except Exception:
            pass
    lines = 0
    for para in str(text or "").split("\n"):
        if not para:
            lines += 1
            continue
        cur, n = 0.0, 1
        for ch in para:
            w = size_pt if ord(ch) > 0x2E7F else size_pt * 0.55
            if cur + w > width_pt and cur > 0:
                n += 1
                cur = w
            else:
                cur += w
        lines += n
    return max(1, lines)


def _block(name, text, font_pt, box_w, box_h, bold=False):
    """估一个文本块。返回块字典（不修改输入）。"""
    if box_w is None or box_h is None or box_w <= 0 or box_h <= 0:
        return {"block": name, "chars": len(str(text or "")), "font_pt": font_pt,
                "box_in": {"w": box_w, "h": box_h}, "est_lines": None,
                "needed_in": None, "available_in": None, "fill_ratio": None,
                "overflow_risk": False, "note": "无可用几何，未估"}
    w_pt = max(1.0, (box_w - 2 * INSET_IN) * 72.0)
    h_pt = max(0.0, (box_h - 2 * INSET_IN) * 72.0)
    lines = wrap_lines(text, font_pt, w_pt, bold) if str(text or "").strip() else 0
    need_pt = lines * font_pt * LINE_FACTOR
    ratio = round(need_pt / h_pt, 3) if h_pt > 0 else None
    return {"block": name, "chars": len(str(text or "")), "font_pt": font_pt,
            "box_in": {"w": round(box_w, 3), "h": round(box_h, 3)},
            "est_lines": lines, "needed_in": round(need_pt / 72.0, 3),
            "available_in": round(h_pt / 72.0, 3),
            "fill_ratio": ratio,
            "overflow_risk": bool(ratio is not None and ratio > 1.0)}


def _multi_block(name, items, box_w, box_h):
    """多段文本（要点/表格行/分栏）。items: [(text, font_pt, bold, indent_in)]。"""
    if box_w is None or box_h is None or box_w <= 0 or box_h <= 0:
        return _block(name, "".join(str(i[0] or "") for i in items), 12.0, box_w, box_h)
    need_pt, lines, chars = 0.0, 0, 0
    for text, font_pt, bold, indent in items:
        if not str(text or "").strip():
            continue
        chars += len(str(text))
        w_pt = max(1.0, (box_w - 2 * INSET_IN - indent) * 72.0)
        n = wrap_lines(text, font_pt, w_pt, bold)
        lines += n
        need_pt += n * font_pt * LINE_FACTOR
    h_pt = max(0.0, (box_h - 2 * INSET_IN) * 72.0)
    ratio = round(need_pt / h_pt, 3) if h_pt > 0 else None
    fonts = sorted(set(i[1] for i in items)) or [0]
    return {"block": name, "chars": chars, "font_pt": fonts[0],
            "font_pts": fonts, "box_in": {"w": round(box_w, 3), "h": round(box_h, 3)},
            "est_lines": lines, "needed_in": round(need_pt / 72.0, 3),
            "available_in": round(h_pt / 72.0, 3), "fill_ratio": ratio,
            "overflow_risk": bool(ratio is not None and ratio > 1.0)}


def _layout_placeholders(tmap, layout_name):
    if not tmap or not layout_name:
        return {}
    for lay in tmap.get("layouts") or []:
        if lay.get("name") == layout_name:
            out = {}
            for ph in lay.get("placeholders") or []:
                if ph.get("idx") is None:
                    continue
                if ph.get("width_in") and ph.get("height_in"):
                    out[int(ph["idx"])] = ph
            return out
    return {}


def _ph_font(ph):
    t = str(ph.get("type") or "").upper()
    if "TITLE" in t:
        return TITLE_PT, True
    if "SUBTITLE" in t:
        return SUBTITLE_PT, False
    if "BODY" in t or "OBJECT" in t:
        return BODY_PT, False
    if "TABLE" in t:
        return TABLE_PT, False
    return SECTION_PT, False


def _find_ph(phs, *needles):
    for idx in sorted(phs):
        t = str(phs[idx].get("type") or "").upper()
        if any(n in t for n in needles):
            return idx, phs[idx]
    return None, None


def _default_regions(canvas_w, canvas_h):
    cw = max(1.0, canvas_w - 2 * MARGIN_IN)
    title = (MARGIN_IN, 0.35, cw, 0.95)
    subtitle = (MARGIN_IN, 1.35, cw, 0.55)
    body = (MARGIN_IN, 2.05, cw, max(1.0, canvas_h - 2.05 - 0.50))
    return title, subtitle, body


def estimate(plan, template_map_path=None, template_map=None):
    """按 plan 估算每页版面预算，返回 JSON 可序列化的对象。"""
    tmap = template_map
    if tmap is None and template_map_path and os.path.exists(template_map_path):
        try:
            with open(template_map_path, encoding="utf-8") as f:
                tmap = json.load(f)
        except Exception:
            tmap = None
    canvas = DEFAULT_CANVAS
    if tmap:
        c = tmap.get("canvas") or {}
        if c.get("width_in") and c.get("height_in"):
            canvas = (float(c["width_in"]), float(c["height_in"]))
    canvas_w, canvas_h = canvas
    title_box, subtitle_box, body_box = _default_regions(canvas_w, canvas_h)
    slides = plan.get("slides") or []
    per_slide = []
    total_blocks = 0
    for i, sl in enumerate(slides, 1):
        if not isinstance(sl, dict):
            continue
        sid = sl.get("id") or ("s%d" % i)
        lay_name = sl.get("layout")
        phs = _layout_placeholders(tmap, lay_name)
        blocks = []
        placeholders = sl.get("placeholders") or {}
        if placeholders:
            # 模板模式：实际渲染的是占位符内容 → 按对应版式占位符几何逐块估
            for k, text in placeholders.items():
                try:
                    idx = int(k)
                except (TypeError, ValueError):
                    idx = None
                ph = phs.get(idx) if idx is not None else None
                if ph is not None:
                    font_pt, bold = _ph_font(ph)
                    blocks.append(_block("placeholder[idx=%s]" % k, text, font_pt,
                                         ph.get("width_in"), ph.get("height_in"), bold))
                else:
                    font_pt, bold = (TITLE_PT, True) if str(k) == "0" else (BODY_PT, False)
                    box = title_box if str(k) == "0" else body_box
                    blocks.append(_block("placeholder[idx=%s]" % k, text, font_pt,
                                         box[2], box[3], bold))
        else:
            # 内置版式：标题 / 副标题 / 正文按 slide type 估
            _, tph = _find_ph(phs, "TITLE")
            if tph is not None:
                tb = (tph.get("left_in"), tph.get("top_in"),
                      tph.get("width_in"), tph.get("height_in"))
            else:
                tb = title_box
            if sl.get("title"):
                blocks.append(_block("title", sl.get("title"), TITLE_PT, tb[2], tb[3], True))
            sub = sl.get("subtitle") or sl.get("claim")
            if sub:
                blocks.append(_block("subtitle", sub, SUBTITLE_PT,
                                     subtitle_box[2], subtitle_box[3]))
            _, bph = _find_ph(phs, "BODY", "OBJECT")
            if bph is not None:
                bb = (bph.get("left_in"), bph.get("top_in"),
                      bph.get("width_in"), bph.get("height_in"))
            else:
                bb = body_box
            kind = sl.get("type")
            if kind == "bullets":
                items = []
                for b in (sl.get("bullets") or []):
                    if isinstance(b, dict):
                        txt = b.get("text") or ""
                        try:
                            lv = int(b.get("level", 0) or 0)
                        except (TypeError, ValueError):
                            lv = 0
                    else:
                        txt, lv = str(b or ""), 0
                    items.append((txt, BODY_SUB_PT if lv > 0 else BODY_PT,
                                  False, 0.25 * max(0, lv)))
                if items:
                    blocks.append(_multi_block("bullets", items, bb[2], bb[3]))
                side = sl.get("side")
                if isinstance(side, dict) and (side.get("text") or side.get("title")):
                    blocks.append(_block("side", (side.get("title") or "") + "\n"
                                         + (side.get("text") or ""), 15.0,
                                         min(4.0, bb[2] * 0.4), bb[3]))
            elif kind == "comparison":
                cols = sl.get("columns") or []
                n = max(1, len(cols))
                gap = 0.15
                col_w = max(0.8, (bb[2] - gap * (n - 1)) / n)
                for ci, col in enumerate(cols, 1):
                    items = [((col.get("title") or ""), SECTION_PT, True, 0.0)]
                    for it in (col.get("items") or []):
                        items.append(((it.get("text") if isinstance(it, dict) else str(it)) or "",
                                      BODY_SUB_PT, False, 0.15))
                    blocks.append(_multi_block("column[%d]" % ci, items, col_w, bb[3]))
            elif kind == "table":
                tbl = sl.get("table") or {}
                rows = tbl.get("rows") or []
                ncols = max([len(r) for r in rows if isinstance(r, list)] or [1])
                items = []
                for r in rows:
                    cells = r if isinstance(r, list) else [r]
                    for c in cells:
                        items.append((str(c or ""), TABLE_PT, False, 0.0))
                if items:
                    blocks.append(_multi_block("table", items,
                                               bb[2] / max(1, ncols), bb[3]))
                if tbl.get("caption"):
                    blocks.append(_block("table.caption", tbl.get("caption"), CAPTION_PT,
                                         bb[2], 0.45))
            elif kind == "figure":
                fig = sl.get("figure") or {}
                if fig.get("caption"):
                    blocks.append(_block("figure.caption", fig.get("caption"), CAPTION_PT,
                                         bb[2], 0.45))
                fb = sl.get("bullets") or []
                if fb:
                    items = [((b.get("text") if isinstance(b, dict) else str(b)) or "",
                              BODY_SUB_PT, False, 0.0) for b in fb]
                    blocks.append(_multi_block("figure.bullets", items,
                                               bb[2] * 0.42, bb[3]))
            elif kind == "closing" and sl.get("footer"):
                blocks.append(_block("footer", sl.get("footer"), CAPTION_PT,
                                     subtitle_box[2], subtitle_box[3]))
        total_blocks += len(blocks)
        risk = any(b.get("overflow_risk") for b in blocks)
        ratios = [b["fill_ratio"] for b in blocks if b.get("fill_ratio") is not None]
        per_slide.append({
            "slide": i, "id": sid, "type": sl.get("type"), "layout": lay_name,
            "blocks": blocks,
            "max_fill_ratio": max(ratios) if ratios else None,
            "overflow_risk": risk,
            "notes_chars": len(str(sl.get("notes") or "")),
            "note": ("讲稿(notes)不进版面，不计入预算" if sl.get("notes") else None),
        })
    at_risk = [s["slide"] for s in per_slide if s["overflow_risk"]]
    all_ratios = [s["max_fill_ratio"] for s in per_slide
                  if s.get("max_fill_ratio") is not None]
    return {
        "schema": SCHEMA,
        "status": "warn" if at_risk else "pass",
        "stage": "pre_build",
        "template_map_used": bool(tmap and (tmap.get("layouts") or [])),
        "canvas_in": {"w": round(canvas_w, 3), "h": round(canvas_h, 3)},
        "font_metrics": {"engine": _METRICS_ENGINE,
                         "line_height_factor": LINE_FACTOR,
                         "box_inset_in": INSET_IN},
        "policy": {"min_font_pt": BODY_SUB_PT,
                   "default_fonts_pt": {"title": TITLE_PT, "subtitle": SUBTITLE_PT,
                                        "body": BODY_PT, "body_sub": BODY_SUB_PT,
                                        "table": TABLE_PT, "caption": CAPTION_PT},
                   "overflow_rule": "fill_ratio = needed_in / available_in > 1.0 → overflow_risk",
                   "blocking": False,
                   "note": "估算而非渲染测量；构建后以 check_deck / 渲染复核为准"},
        "slides": per_slide,
        "summary": {"slides": len(per_slide), "blocks": total_blocks,
                    "blocks_over_budget": sum(1 for s in per_slide for b in s["blocks"]
                                              if b.get("overflow_risk")),
                    "slides_at_risk": at_risk,
                    "max_fill_ratio": max(all_ratios) if all_ratios else None},
        "notes": ("本文件是**构建前**的版面预算估算（lay out budget），由 "
                  "layout_budget.py 生成 / build_deck.py --budget-out 落盘。"
                  "它不阻断构建；风险页应在构建前改文案或减少要点，而不是事后缩字号。"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="构建前 layout budget（估算每页文字是否溢出）")
    ap.add_argument("plan", help="slot_plan.json")
    ap.add_argument("--template-map", dest="template_map", default=None)
    ap.add_argument("--out", default="layout_budget.json")
    ap.add_argument("--strict", action="store_true",
                    help="存在 overflow_risk 页时返回 rc=1（默认只告警不阻断）")
    args = ap.parse_args(argv)

    if not os.path.exists(args.plan):
        print(json.dumps({"schema": SCHEMA, "status": "error",
                          "reason": "plan not found: %s" % args.plan},
                         ensure_ascii=False))
        return 2
    try:
        with open(args.plan, encoding="utf-8-sig") as f:
            plan = json.load(f)
    except Exception as e:
        print(json.dumps({"schema": SCHEMA, "status": "error",
                          "reason": "plan unreadable: %s: %s" % (type(e).__name__, e)},
                         ensure_ascii=False))
        return 2
    res = estimate(plan, template_map_path=args.template_map)
    if args.template_map and not os.path.exists(args.template_map):
        res["warnings"] = ["template map not found: %s（用内置安全区估算）"
                           % args.template_map]
        res["template_map_used"] = False
    out = args.out
    d = os.path.dirname(os.path.abspath(out))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({"schema": SCHEMA, "status": res["status"], "out": out,
                      "slides": res["summary"]["slides"],
                      "slides_at_risk": res["summary"]["slides_at_risk"],
                      "max_fill_ratio": res["summary"]["max_fill_ratio"]},
                     ensure_ascii=False))
    if args.strict and res["status"] == "warn":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
