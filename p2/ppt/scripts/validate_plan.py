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

页数约束（--case）：
题面里的 `fixed slide count` 是**精确页数**。给 `--case case.json` 后，从 case 读
`slide_count`（或 `slides` / `num_slides` / `page_count` 的整数值）并与计划页数核对：
**多页仍是硬错；少页只记 warning，由 build_deck.py 在构建时自动补页**（不再让
“少一页”直接 rc=1 把旧版能交付的输入钉死）。`deck.max_slides` 仍只作上限。

Usage:
  python validate_plan.py plan.json [--paper paper.json] [--case case.json]
                                    [--template-map tmap.json] [--json report.json]
                                    [--strict]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

TYPES = {"title", "section", "bullets", "figure", "table", "comparison", "closing"}
KINDS = {"figure", "table", "section", "text", "equation"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--paper", default=None)
    ap.add_argument("--case", default=None,
                    help="case.json；多页按硬错、少页记 warning（构建时自动补页）")
    ap.add_argument("--template-map", dest="template_map", default=None,
                    help="template_autopsy.py 的地图；给了就核对版式名与占位符 idx")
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

    # ---- 案例固定页数：--case 给了就做 exact slide_count 核对（硬约束）
    case = {}
    if args.case:
        if not os.path.exists(args.case):
            errors.append("case file not found: %s" % args.case)
        else:
            try:
                with open(args.case, "rb") as f:
                    case = json.loads(f.read().decode("utf-8-sig", errors="replace")) or {}
                if not isinstance(case, dict):
                    errors.append("case file is not a JSON object: %s" % args.case)
                    case = {}
            except Exception as e:
                errors.append("case file unreadable: %r" % e)

    def _as_int(v):
        return v if isinstance(v, int) and not isinstance(v, bool) else None

    case_slide_count = None
    for k in ("slide_count", "slides", "num_slides", "page_count"):
        v = case.get(k)
        if _as_int(v) is not None:
            case_slide_count = v
            break
        if isinstance(v, dict) and _as_int(v.get("count")) is not None:
            case_slide_count = v["count"]
            break
    declared_slide_count = _as_int(deck.get("slide_count"))
    auto_pad_slides = 0
    if case_slide_count is not None:
        if len(slides) < case_slide_count:
            auto_pad_slides = case_slide_count - len(slides)
            warnings.append(
                "plan has %d slides but case.json requires %d; build_deck will "
                "auto-pad %d slide(s) at build time (not a hard error)"
                % (len(slides), case_slide_count, auto_pad_slides))
        elif len(slides) > case_slide_count:
            errors.append(
                "plan has %d slides but case.json requires only %d "
                "(slide_count is a fixed hard constraint; trim %d slide(s))"
                % (len(slides), case_slide_count, len(slides) - case_slide_count))
    elif declared_slide_count is not None:
        if len(slides) < declared_slide_count:
            auto_pad_slides = declared_slide_count - len(slides)
            warnings.append(
                "plan has %d slides but deck.slide_count=%d; build_deck will "
                "auto-pad %d slide(s) at build time (not a hard error)"
                % (len(slides), declared_slide_count, auto_pad_slides))
        elif len(slides) > declared_slide_count:
            errors.append("plan has %d slides but deck.slide_count=%d"
                          % (len(slides), declared_slide_count))
    case_max_slides = _as_int(case.get("max_slides"))
    if case_max_slides and len(slides) > case_max_slides:
        errors.append(f"{len(slides)} slides exceed case.json max_slides={case_max_slides}")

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
        if kind == "figure" and not (sl.get("figure") or {}).get("path"):
            errors.append(f"{tag}: figure slide without figure path")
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
              "case_used": bool(args.case),
              "case_slide_count": case_slide_count,
              "slide_count_matches_case": (len(slides) == case_slide_count
                                           if case_slide_count is not None else None),
              "auto_pad_slides": auto_pad_slides,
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
