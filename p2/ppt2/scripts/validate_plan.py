#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate plan.json before building, so errors surface early.

Checks page-level claim discipline, bullet density, evidence anchors, notes
quality (notes must add information, not repeat the slide), and file paths.

模板对齐（--template-map）：
给 `template_autopsy.py` 产出的模板地图后，额外核两件事 ——
  1. 每页声明的 `layout` 是不是模板里**真实存在的版式名**（不许自己发明）；
  2. 每页声明的 `placeholders` 的 idx 是不是**该版式真实拥有的占位符**。
这两条是「模板是否被真实套用」的可查证据链的第一环，所以放在构建之前。

Usage:
  python validate_plan.py plan.json [--paper paper.json] [--template-map tmap.json]
                                    [--case case.json] [--json report.json] [--strict]

  --case case.json：读其中的固定页数（slide_count / num_slides / page_count / slides /
  页数，或 dict.count），要求计划页数**精确相等**（题面的 fixed slide count 是硬约束）；
  deck.slide_count 若声明也按精确相等核对；max_slides 仍作为上限核对。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

TYPES = {"title", "section", "bullets", "figure", "table", "comparison", "closing"}
KINDS = {"figure", "table", "section", "text", "equation"}


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False, )
    ap.add_argument("plan")
    ap.add_argument("--paper", default=None)
    ap.add_argument("--template-map", dest="template_map", default=None,
                    help="template_autopsy.py 的地图；给了就核对版式名与占位符 idx")
    ap.add_argument("--case", default=None,
                    help="case.json；给了就按其中的固定页数（slide_count 等）做精确相等核对")
    ap.add_argument("--json", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    with open(args.plan, encoding="utf-8") as f:
        plan = json.load(f)
    base = os.path.dirname(os.path.abspath(args.plan))
    deck = plan.get("deck", {})
    slides = plan.get("slides", [])
    errors, warnings = [], []

    # ---- 模板地图：版式名 → 该版式合法占位符 idx 集合
    layout_ph = {}      # layout_name -> set(idx)
    layout_names = []
    if args.template_map:
        if not os.path.exists(args.template_map):
            errors.append("template map not found: %s" % args.template_map)
        else:
            try:
                with open(args.template_map, encoding="utf-8") as f:
                    tmap = json.load(f)
                for lay in tmap.get("layouts", []):
                    name = lay.get("name")
                    if name is None:
                        continue
                    layout_names.append(name)
                    layout_ph[name] = set(
                        p.get("idx") for p in (lay.get("placeholders") or [])
                        if p.get("idx") is not None)
                if not layout_names:
                    warnings.append("template map has no layouts; 版式核对已跳过")
            except Exception as e:
                errors.append("template map unreadable: %r" % e)

    if not slides:
        errors.append("plan has no slides")
    max_slides = int(deck.get("max_slides", 0) or 0)
    if max_slides and len(slides) > max_slides:
        errors.append(f"{len(slides)} slides exceed max_slides={max_slides}")

    # ---- 固定页数（题面 fixed slide count 是硬约束）：case.json 优先，精确相等
    case = {}
    if args.case:
        if not os.path.exists(args.case):
            warnings.append("case file not found: %s（固定页数未核）" % args.case)
        else:
            try:
                with open(args.case, encoding="utf-8-sig") as f:
                    case = json.load(f)
            except Exception as e:
                warnings.append("case file unreadable: %r（固定页数未核）" % e)
                case = {}
    case_declared = None
    if isinstance(case, dict):
        for k in ("slide_count", "num_slides", "page_count", "slides", "页数"):
            v = case.get(k)
            if isinstance(v, int) and not isinstance(v, bool):
                case_declared = v
                break
            if isinstance(v, dict):
                c = v.get("count")
                if isinstance(c, int) and not isinstance(c, bool):
                    case_declared = c
                    break
    deck_declared = deck.get("slide_count")
    if isinstance(deck_declared, bool) or not isinstance(deck_declared, int):
        deck_declared = None
    if case_declared is not None and len(slides) != case_declared:
        errors.append(
            f"{len(slides)} slides != case slide_count={case_declared} "
            f"（fixed slide count 是硬约束：计划必须恰好 {case_declared} 页）")
    if deck_declared is not None and len(slides) != deck_declared:
        errors.append(
            f"{len(slides)} slides != deck.slide_count={deck_declared} "
            f"（计划声明的固定页数必须精确相等）")

    pages = None
    if args.paper and os.path.exists(args.paper):
        with open(args.paper, encoding="utf-8") as f:
            pages = json.load(f).get("meta", {}).get("pages")

    seen_ids = set()
    for i, sl in enumerate(slides):
        tag = sl.get("id") or f"#{i+1}"
        if tag in seen_ids:
            errors.append(f"{tag}: duplicate slide id")
        seen_ids.add(tag)
        kind = sl.get("type", "")
        if kind not in TYPES:
            errors.append(f"{tag}: unknown type '{kind}'")
        title = (sl.get("title") or "").strip()
        if not title:
            errors.append(f"{tag}: empty title")
        elif len(title) > 58:
            warnings.append(f"{tag}: title {len(title)} chars, may wrap")
        if kind not in ("title", "closing", "section"):
            if not (sl.get("claim") or "").strip():
                errors.append(f"{tag}: content slide without claim")
            ev = sl.get("evidence") or []
            if not ev:
                errors.append(f"{tag}: no evidence anchor")
            for e in ev:
                if e.get("kind") not in KINDS:
                    warnings.append(f"{tag}: evidence kind '{e.get('kind')}' unusual")
                if not isinstance(e.get("page"), int):
                    errors.append(f"{tag}: evidence without integer page")
                elif pages and not (1 <= e["page"] <= pages):
                    errors.append(f"{tag}: evidence page {e['page']} outside 1..{pages}")
        notes = (sl.get("notes") or "").strip()
        if kind not in ("title", "closing") and not notes:
            errors.append(f"{tag}: missing speaker notes")
        if notes and title and notes == title:
            warnings.append(f"{tag}: notes duplicate the title")
        bullets = sl.get("bullets") or []
        if len(bullets) > 5:
            warnings.append(f"{tag}: {len(bullets)} bullets, >5 hurts readability")
        for b in bullets:
            t = (b.get("text") or "").strip()
            if len(t) > 72:
                warnings.append(f"{tag}: bullet of {len(t)} chars may wrap twice")
            if int(b.get("level", 0)) > 1:
                warnings.append(f"{tag}: bullet level {b.get('level')} too deep")
        for key in ("figure", "table"):
            obj = sl.get(key)
            if isinstance(obj, dict) and obj.get("path"):
                p = obj["path"] if os.path.isabs(obj["path"]) else os.path.join(base, obj["path"])
                if not os.path.exists(p):
                    errors.append(f"{tag}: {key} file not found: {obj['path']}")
        # ---- 图表诚实性（题面：不许放假图 / 不许凭空生成曲线）
        # 二选一，必须明说，且**不许两头都占**：
        #   (a) 有真实图片：figure.path 指向一个真的存在的文件；
        #   (b) 拿不到就如实说：figure.unavailable_reason 写明为什么没有，
        #       这时不许再造一个占位图冒充"还原"。
        fig = sl.get("figure") or {}
        if kind == "figure":
            path = (fig.get("path") or "").strip()
            reason = (fig.get("unavailable_reason") or "").strip()
            if path and reason:
                errors.append(f"{tag}: figure 同时给了 path 与 unavailable_reason —— "
                              f"必须二选一：要么有真图，要么明说拿不到")
            elif not path and not reason:
                errors.append(f"{tag}: figure 页既没有真实图片 path，也没有 "
                              f"unavailable_reason —— 不许留空让构建器自己编")
            elif reason and len(reason) < 6:
                errors.append(f"{tag}: unavailable_reason 只有 {len(reason)} 字，"
                              f"说明不了为什么拿不到")
            if fig.get("redrawn") and not (fig.get("data_source") or "").strip():
                errors.append(f"{tag}: figure.redrawn=true 但没给 data_source —— "
                              f"重绘必须指到数据来源（表 N / 第 M 页数值），否则等同编造")
            if not path and reason:
                warnings.append(f"{tag}: 图表未还原（{reason}）；"
                                f"页面上必须如实标注，不许放占位曲线")
        if kind == "table" and not (sl.get("table") or {}):
            errors.append(f"{tag}: table slide without table")
        if kind == "comparison" and len(sl.get("columns") or []) < 2:
            warnings.append(f"{tag}: comparison with fewer than 2 columns")

        # ---- 模板对齐核对（有地图才做）----
        if layout_names:
            lay = sl.get("layout")
            if not lay:
                warnings.append(f"{tag}: 未声明 layout；模板套用无法逐页核对")
            elif lay not in layout_ph:
                errors.append(f"{tag}: layout '{lay}' 不在模板里；模板可用版式："
                              f"{', '.join(sorted(set(layout_names)))}")
            else:
                want = sl.get("placeholders") or {}
                for k in want:
                    try:
                        idx = int(k)
                    except (TypeError, ValueError):
                        errors.append(f"{tag}: placeholders 键 '{k}' 不是整数 idx")
                        continue
                    if idx not in layout_ph[lay]:
                        errors.append(f"{tag}: 版式 '{lay}' 没有 idx={idx} 的占位符"
                                      f"（该版式实际有 {sorted(layout_ph[lay])}）")

    result = {"schema": "plan-check/v1", "status": "fail" if errors else "pass",
              "slides": len(slides),
              "case": os.path.basename(args.case) if args.case else None,
              "case_slide_count": case_declared,
              "deck_slide_count": deck_declared,
              "template_map_used": bool(layout_names),
              "template_layouts": sorted(set(layout_names)) if layout_names else None,
              "errors": errors, "warnings": warnings}
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    return 0 if (not errors and (not args.strict or not warnings)) else 1


if __name__ == "__main__":
    sys.exit(main())
