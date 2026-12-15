#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解剖一个 PPTX 模板，产出机器可读的「模板地图」。

这一步是整条流水线的地基：后面「选哪个版式」「占位符填哪个」「字号阶梯用哪套」
全部只认这份地图，**不靠猜、不靠"看起来像标题的那个"**。

产出（template_map.json）
------------------------
  canvas      版心尺寸（英寸 / EMU）、安全边距
  theme       主题字体（major/minor）与主题色（accent1..6 / dk1 / lt1）
  masters[]   每个母版：名称、版式清单、母版上的形状名
  layouts[]   每个版式：所属母版、占位符（idx / type / name / 几何）、
                        该版式自带的形状名、可容纳内容的估算面积
  numbers     统计量（版式数、占位符数…）

读不到的一律写 null 并在 warnings 里说明 —— **本脚本不猜任何东西**。

用法:
  python template_autopsy.py tpl.pptx --out template_map.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

import _deps

# ★ 软导入：缺 python-pptx 就明说"解剖不了"（rc=3），不崩在 import 行。
try:
    from pptx import Presentation
    from pptx.util import Emu
    _PPTX_ERROR = None
except Exception as _e:                                   # noqa: BLE001
    Presentation = None
    Emu = None
    _PPTX_ERROR = "%s: %s" % (type(_e).__name__, _e)
    _deps.add("python-pptx", _PPTX_ERROR, "模板解剖不可用（未运行）；下游的模板硬错判据因此未核")

EMU_PER_IN = 914400.0
A_NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


def inch(emu):
    return None if emu is None else round(emu / EMU_PER_IN, 4)


def theme_of(master):
    """从 master 的 theme part 读主题字体与主题色。读不到就是 None。"""
    out = {"major_font": None, "minor_font": None,
           "accent1": None, "accent2": None, "accent3": None,
           "accent4": None, "accent5": None, "accent6": None,
           "dk1": None, "lt1": None, "source": None}
    try:
        theme_part = None
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                theme_part = rel.target_part
                break
        if theme_part is None:
            return out
        root = ET.fromstring(theme_part.blob)
        out["source"] = "master theme part"
        for tag, key in (("majorFont", "major_font"), ("minorFont", "minor_font")):
            el = root.find(f".//a:{tag}/a:latin", A_NS)
            if el is not None:
                out[key] = el.get("typeface")
        for name in ("accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
                     "dk1", "lt1"):
            el = root.find(f".//a:clrScheme/a:{name}", A_NS)
            if el is None:
                continue
            srgb = el.find("a:srgbClr", A_NS)
            sysel = el.find("a:sysClr", A_NS)
            if srgb is not None:
                out[name] = srgb.get("val")
            elif sysel is not None:
                out[name] = sysel.get("lastClr")
    except Exception as e:
        out["source"] = "unreadable: %s" % type(e).__name__
    return out


def shape_boxes(shapes):
    out = []
    for shp in shapes:
        try:
            out.append({
                "name": shp.name,
                "shape_type": str(shp.shape_type),
                "is_placeholder": bool(getattr(shp, "is_placeholder", False)),
                "left_in": inch(getattr(shp, "left", None)),
                "top_in": inch(getattr(shp, "top", None)),
                "width_in": inch(getattr(shp, "width", None)),
                "height_in": inch(getattr(shp, "height", None)),
            })
        except Exception:
            out.append({"name": getattr(shp, "name", "?"), "shape_type": "unreadable"})
    return out


def layout_info(prs, master, master_idx, layout):
    phs = []
    for ph in layout.placeholders:
        geom = ph.placeholder_format
        phs.append({
            "idx": geom.idx,
            "type": str(geom.type),
            "name": ph.name,
            "left_in": inch(ph.left),
            "top_in": inch(ph.top),
            "width_in": inch(ph.width),
            "height_in": inch(ph.height),
            "prompt": None,
        })
        try:
            if ph.has_text_frame:
                phs[-1]["prompt"] = (ph.text_frame.text or "")[:80] or None
        except Exception:
            pass

    # 该版式自己的形状（不含从母版继承的）
    own = [s for s in shape_boxes(layout.shapes)]
    fillable = [p for p in phs if p["width_in"] and p["height_in"]]
    content_area = round(sum(p["width_in"] * p["height_in"] for p in fillable), 3)

    return {
        "name": layout.name,
        "master_index": master_idx,
        "master_name": getattr(master, "name", None),
        "placeholder_count": len(phs),
        "placeholders": phs,
        "own_shapes": own,
        "fillable_placeholder_area_in2": content_area,
    }


def main() -> int:
    ap = argparse.ArgumentParser(allow_abbrev=False, )
    ap.add_argument("template", help="模板 pptx / potx")
    ap.add_argument("--out", default="template_map.json")
    args = ap.parse_args()

    if Presentation is None:
        res = {"status": "not_available",
               "reason": "python-pptx 不可用：%s —— 模板结构**未核**" % _PPTX_ERROR,
               "degraded": _deps.degraded(),
               "warnings": ["无法解剖模板；下游不得声称已按模板排版"]}
        print(json.dumps(res, ensure_ascii=False))
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
            with open(args.out, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
        return 3

    warnings = []
    if not args.template or not os.path.exists(args.template):
        res = {"status": "failed", "reason": "template_not_found",
               "path": args.template,
               "warnings": ["模板路径不存在，无法解剖；后续步骤应退到内置版式并如实说明"]}
        print(json.dumps(res, ensure_ascii=False))
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        return 2

    try:
        prs = Presentation(args.template)
    except Exception as e:
        res = {"status": "failed", "reason": "template_unreadable",
               "error": "%s: %s" % (type(e).__name__, e),
               "warnings": ["模板打不开；不要声称已按模板排版"]}
        print(json.dumps(res, ensure_ascii=False))
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        return 2

    masters, layouts = [], []
    for mi, master in enumerate(prs.slide_masters):
        th = theme_of(master)
        masters.append({
            "index": mi,
            "name": getattr(master, "name", None),
            "layout_names": [l.name for l in master.slide_layouts],
            "master_shapes": [s["name"] for s in shape_boxes(master.shapes)],
            "theme": th,
        })
        if th.get("major_font") is None and th.get("source") is None:
            warnings.append("母版 %d 的主题读不出来（没有 theme part）" % mi)
        for layout in master.slide_layouts:
            layouts.append(layout_info(prs, master, mi, layout))

    # 主题字号阶梯：从版式的占位符里能读到多少就记多少（读不到不补）
    sizes = {}
    for info in layouts:
        for ph in info["placeholders"]:
            key = str(ph["type"])
            sizes.setdefault(key, []).append(ph.get("height_in"))

    canvas = {
        "width_in": inch(prs.slide_width),
        "height_in": inch(prs.slide_height),
        "orientation": ("landscape" if (prs.slide_width or 0) >= (prs.slide_height or 0)
                        else "portrait"),
        "width_emu": prs.slide_width,
        "height_emu": prs.slide_height,
    }
    if canvas["width_in"] is None or canvas["height_in"] is None:
        warnings.append("画布尺寸读不出")

    result = {
        "status": "ok",
        "template": os.path.basename(args.template),
        "template_bytes": os.path.getsize(args.template),
        "canvas": canvas,
        "masters": masters,
        "layouts": layouts,
        "numbers": {
            "master_count": len(masters),
            "layout_count": len(layouts),
            "placeholder_count": sum(l["placeholder_count"] for l in layouts),
            "layout_names": [l["name"] for l in layouts],
        },
        "warnings": warnings,
        "degraded": _deps.degraded(),
        "notes": ("本文件只陈述从模板里真实读到的结构。选版式、填占位符都以它为准；"
                  "它读不到的东西写 null，不做推断。"),
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print(json.dumps({"status": "ok", "out": args.out,
                      "layouts": len(layouts), "masters": len(masters),
                      "canvas": "%sx%s in (%s)" % (canvas["width_in"], canvas["height_in"],
                                                   canvas["orientation"]),
                      "theme_major": masters[0]["theme"]["major_font"] if masters else None,
                      "warnings": len(warnings)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
