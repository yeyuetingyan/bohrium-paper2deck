#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic self-check for a generated deck.

Checks that can be verified without PowerPoint:
  * slide count vs. max_slides
  * every content slide has a title, speaker notes and an evidence line
  * estimated text overflow (real font metrics, per text frame)
  * minimum font size, image presence, table dimensions
  * evidence pages exist in the source PDF page range (optional)

模板对齐（--template-map / --plan）：
  * 每一页用的版式名是否真的存在于模板里
  * 每一页占位符是否都填了内容（`placeholder_filled`，硬检查）
  * 整册「页脚 / 页码 / 标题位置」是否一致（批量一致性）
  * 图片是否等比（不许拉伸变形）
  * 字号阶梯是否单调、是否低于下限

Usage:
  python check_deck.py deck.pptx --plan plan.json [--paper paper.json]
                                  [--template-map tmap.json]
                                  [--json report.json] [--strict]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_deck import wrap_count  # noqa: E402

import _deps  # noqa: E402

# ★ 软导入：容器里没有 python-pptx 时，体检器要说"我做不到"，不能崩在 import 行。
#   Emu 只是算术用的（EMU=1/914400 in），缺库时给个等价替身即可。
try:
    from pptx import Presentation
    from pptx.util import Emu
    _PPTX_ERROR = None
except Exception as _e:                                   # noqa: BLE001
    Presentation = None
    Emu = None
    _PPTX_ERROR = "%s: %s" % (type(_e).__name__, _e)
    _deps.add("python-pptx", _PPTX_ERROR, "版面体检能力不可用（未运行），不是「跑过了」")

MIN_FONT_PT_DEFAULT = 10.0


def inches(v):
    return v / 914400.0


A_NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
P_NS = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}


def _sz_from_txbody(txbody, level):
    """从 <a:txBody> 里按 level 取 defRPr/@sz（pt）。取不到返回 None，不猜。"""
    if txbody is None:
        return None
    for lvl in range(level, -1, -1):
        for xpath in (".//a:lvl%dpPr/a:defRPr" % (lvl + 1),
                      ".//a:lvl%dpPr/a:defRPr" % lvl):
            try:
                el = txbody.find(xpath, A_NS)
            except Exception:
                el = None
            if el is not None and el.get("sz"):
                try:
                    return int(el.get("sz")) / 100.0
                except ValueError:
                    pass
    return None


def _sz_from_txstyles(master, level, is_title):
    """从母版 txStyles 的 titleStyle/bodyStyle 里按 level 取字号。"""
    try:
        styles = master.element.find(".//p:txStyles", P_NS)
        if styles is None:
            return None
        node = styles.find("p:titleStyle" if is_title else "p:bodyStyle", P_NS)
        if node is None:
            node = styles.find("p:otherStyle", P_NS)
        if node is None:
            return None
        return _sz_from_txbody(node, level)
    except Exception:
        return None


def resolve_inherited_size(slide, shape, prs, level=0):
    """解析某个占位符**实际会用的字号**（pt），沿继承链往上找。

    ★ 为什么必须这么做：
      就地编辑时我们只写文本、不写 `sz`，字号由版式/母版的 `txStyles` 决定
      （实测母版 bodyStyle 是 28pt）。而旧实现一律按 `default=12` 估，
      比真实值小一半以上 —— 于是 9 条长要点明明溢出画布，
      `overflow` 却是空的，`check pass`、`result ok`。
      这不是"估得不准"，是**这道体检在主要路径上根本没跑**。

    查找顺序：shape 自己的 run 字号（调用方已试过）→
             slide 版式上同 idx 占位符的 defRPr →
             母版 txStyles（titleStyle/bodyStyle）→ None（**记为未知，不假装知道**）
    """
    if shape is None:
        return None
    try:
        is_title = shape.is_placeholder and shape.placeholder_format.type in (1, 3)
    except Exception:
        is_title = False

    # ① 版式上同 idx 的占位符
    try:
        if shape.is_placeholder:
            idx = shape.placeholder_format.idx
            lay = slide.slide_layout
            if lay is not None:
                for ph in lay.placeholders:
                    if ph.placeholder_format.idx == idx:
                        got = _sz_from_txbody(ph.text_frame._txBody, level)
                        if got:
                            return got
                        break
    except Exception:
        pass

    # ② 母版 txStyles
    try:
        for m in prs.slide_masters:
            got = _sz_from_txstyles(m, level, is_title)
            if got:
                return got
    except Exception:
        pass
    return None


def _spacing_from_txbody(txbody, level):
    """按 level 取 (行距倍数, 段前pt, 段后pt)。取不到写 None，不猜。"""
    if txbody is None:
        return None, None, None
    for lvl in range(level, -1, -1):
        try:
            pPr = txbody.find(".//a:lvl%dpPr" % (lvl + 1), A_NS)
            if pPr is None:
                pPr = txbody.find(".//a:lvl%dpPr" % lvl, A_NS)
        except Exception:
            pPr = None
        if pPr is None:
            continue
        ls = spb = spa = None
        try:
            ln = pPr.find("a:lnSpc", A_NS)
            if ln is not None:
                pct = ln.find("a:spcPct", A_NS)
                pts = ln.find("a:spcPts", A_NS)
                if pct is not None and pct.get("val"):
                    ls = int(pct.get("val")) / 100000.0
                elif pts is not None and pts.get("val"):
                    ls = ("pts", int(pts.get("val")) / 100.0)
            for tag, name in (("a:spcBef", "bef"), ("a:spcAft", "aft")):
                el = pPr.find(tag, A_NS)
                if el is None:
                    continue
                pts = el.find("a:spcPts", A_NS)
                if pts is not None and pts.get("val"):
                    v = int(pts.get("val")) / 100.0
                    if name == "bef":
                        spb = v
                    else:
                        spa = v
        except Exception:
            pass
        if ls is not None or spb is not None or spa is not None:
            return ls, spb, spa
    return None, None, None


def resolve_spacing(slide, shape, prs, level=0):
    """解析占位符**实际会用的**行距与段间距（沿 shape → layout → master txStyles）。

    ★ 为什么必须解析而不是用常数：
      旧实现一律按 `1.12` 估行高、且**完全不计**母版 `spcBef/spcAft`，
      系统误差约 12% —— 而溢出判据的容忍度恰好也是 1.12，两边正好抵消，
      于是"文字排到画布外、末行被切"的页面被判成 pass（独立盲验实测）。
      现在把真实行距与段间距读出来算，容忍度也就不需要再留那 12% 的余量。
    """
    # ① 版式上同 idx 的占位符
    try:
        if shape is not None and shape.is_placeholder:
            idx = shape.placeholder_format.idx
            lay = slide.slide_layout
            if lay is not None:
                for ph in lay.placeholders:
                    if ph.placeholder_format.idx == idx:
                        got = _spacing_from_txbody(ph.text_frame._txBody, level)
                        if any(g is not None for g in got):
                            return got
                        break
    except Exception:
        pass
    # ② 母版 txStyles
    try:
        is_title = (shape is not None and shape.is_placeholder
                    and shape.placeholder_format.type in (1, 3))
        for m in prs.slide_masters:
            styles = m.element.find(".//%stxStyles" % P_NS)
            if styles is None:
                continue
            for key in (("p:titleStyle" if is_title else "p:bodyStyle"), "p:otherStyle"):
                node = styles.find(key, P_NS)
                if node is None:
                    continue
                got = _spacing_from_txbody(node, level)
                if any(g is not None for g in got):
                    return got
    except Exception:
        pass
    # ③ 形状自己的
    try:
        if shape is not None:
            return _spacing_from_txbody(shape.text_frame._txBody, level)
    except Exception:
        pass
    return None, None, None


def para_need(paragraph, width_in, default_size=None, default_ls=None,
              space_before=None, space_after=None):
    """(lines, height_in, size_pt, size_known) needed by one paragraph.

    `default_size` / `default_ls` / `space_*` 是沿继承链解析出来的值；
    给 None 时**明确标注为未知**，不再悄悄按 12pt / 1.12 假装算过。
    """
    text = "".join(r.text for r in paragraph.runs)
    if not text.strip():
        return 0, 0.0, default_size, default_size is not None
    run_sizes = [r.font.size.pt for r in paragraph.runs if r.font.size]
    if run_sizes:
        size, known = max(run_sizes), True
    elif default_size:
        size, known = default_size, True
    else:
        size, known = 12.0, False
    bold = any(r.font.bold for r in paragraph.runs)

    # 行距：段落自己的优先；其次解析出来的；都没有就用 1.12 这个**安全默认**。
    # ★ 注意：行距"没有显式值"≠"未知"。绝大多数模板根本不写 lnSpc，
    #   而 1.12 是合理的单倍行距近似。旧版把这种情况也标成"未知"，
    #   结果整块溢出判定被跳过 —— 实测那页需要 7.47in、可用 4.85in，
    #   却因为 known=False 而不报。**未知只保留给"字号解析不出"**。
    ls = paragraph.line_spacing
    ls_explicit = ls is not None
    if ls is None:
        if isinstance(default_ls, tuple) and default_ls[0] == "pts":
            ls = (default_ls[1] / size) if size else 1.12        # 固定行距（pt）
        elif default_ls:
            ls = default_ls
        else:
            ls = 1.12
    if isinstance(ls, float) and ls < 0.5:      # pptx stores exact spacing in Pt/float
        ls = 1.12

    indent = float(paragraph._p.pPr.get("marL", 0)) / 914400.0 if paragraph._p.pPr is not None else 0
    lines = wrap_count(text, size, max(10, (width_in - indent) * 72), bold)
    h = lines * size * ls / 72.0

    # 段后：段落自己的 → 解析出来的 → 0；段前只在非首段时计入（调用方按 index 传）
    sa = paragraph.space_after.pt / 72.0 if paragraph.space_after else \
        ((space_after or 0) / 72.0)
    sb = paragraph.space_before.pt / 72.0 if paragraph.space_before else \
        ((space_before or 0) / 72.0)
    # known 只由**字号**决定：行距缺省有合理默认，不算未知。
    return lines, h + sa + sb, size, known


def placeholder_audit(slide):
    """每页占位符的填充情况：返回 (filled, unfilled)。

    页脚/日期/页码是版式可选 chrome：空着并不代表正文缺失，也不应由
    build_deck 强行写入（模板通常不给它们每页启用）。正文/标题/副标题等
    内容占位符空着才是真正的未填。
    """
    filled, unfilled = [], []
    for ph in slide.placeholders:
        ptype = str(ph.placeholder_format.type).upper()
        if any(k in ptype for k in ("FOOTER", "SLIDE_NUMBER", "DATE")):
            continue
        t = (ph.text_frame.text or "").strip() if ph.has_text_frame else ""
        rec = {"idx": ph.placeholder_format.idx,
               "type": str(ph.placeholder_format.type),
               "name": ph.name}
        if t:
            rec["chars"] = len(t)
            filled.append(rec)
        else:
            unfilled.append(rec)
    return filled, unfilled


def footer_signature(slide):
    """取该页的「页脚/页码」类占位符的几何与文本，用于整册一致性核对。"""
    sig = {}
    for ph in slide.placeholders:
        pt = ph.placeholder_format.type
        name = str(pt)
        if "FOOTER" in name or "SLIDE_NUMBER" in name or "DATE" in name:
            key = name.split(" ")[0]
            sig[key] = {
                "idx": ph.placeholder_format.idx,
                "left_in": round(inches(ph.left), 3) if ph.left is not None else None,
                "top_in": round(inches(ph.top), 3) if ph.top is not None else None,
                "text": (ph.text_frame.text or "").strip() if ph.has_text_frame else "",
            }
    return sig


def title_signature(slide):
    """标题占位符的摆放。结构与 footer_signature 一致（外层按类型分组），
    这样批量一致性的分组逻辑可以共用。"""
    for ph in slide.placeholders:
        if ph.placeholder_format.type in (1, 3) or ph.placeholder_format.idx == 0:  # TITLE / CENTER_TITLE
            key = str(ph.placeholder_format.type).split(" ")[0] or "TITLE"
            return {key: {"idx": ph.placeholder_format.idx,
                          "left_in": round(inches(ph.left), 3) if ph.left is not None else None,
                          "top_in": round(inches(ph.top), 3) if ph.top is not None else None}}
    return None


def _rect_of(shape):
    """形状在页面坐标系里的矩形（英寸）；没有几何的形状返回 None。"""
    try:
        if shape.left is None or shape.top is None:
            return None
        return (inches(shape.left), inches(shape.top),
                inches(shape.left) + inches(shape.width or 0),
                inches(shape.top) + inches(shape.height or 0))
    except Exception:
        return None


# ★ 名字不能叫 `A_NS`：文件顶部已经有一个 `A_NS = {"a": ".../main"}` 的**命名空间字典**，
#   字号解析链（_sz_from_txbody / _sz_from_txstyles）全靠它做 find()。
#   我第一版 R1 补丁用同名常量把它覆盖了，于是**每一页的字号都解析不出来**、
#   min_font_floor 全变 unknown、溢出估算跟着走样 —— 一个常量名撞掉半个体检器。
A_NS_STR = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _bodypr_anchor(el):
    """从形状/占位符元素里读 bodyPr@anchor（读不到返回 None，不猜）。"""
    try:
        bp = el.find(".//" + A_NS_STR + "bodyPr")
    except Exception:
        return None
    if bp is None:
        return None
    a = bp.get("anchor")
    if a is None:
        return None
    return a if a in ("t", "ctr", "b", "just", "dist") else "__invalid__"


def inherited_vertical_anchor(slide, shape, prs):
    """文字竖直锚点：'t' / 'ctr' / 'b' / 'just' / 'dist'；**判不了时返回 None**。

    取值顺序（DrawingML 的继承链）：形状自身 → 同 idx 的版式占位符 → 母版占位符。
    整条链都"没写"时返回 `t` —— 那是 DrawingML 的规范默认值，不是我们的假设。
    只有读到**非法值**或读取抛异常才返回 None（= unknown，后面不许判 pass）。

    ★ 为什么必须有这个函数：`no_shape_overlap` 原先按"文字从形状框顶部开始"算高度，
      而锚点是可以改的。母版实测（python-pptx 内置模板）是：**标题位 `ctr`、正文位
      不写（规范默认 `t`）**；`Section Header` / `Comparison` 两个版式的正文位写的是 `b`；
      另外 deck 可以在形状上**显式**写 `ctr`。所以"图压在文字上"的页面只要碰上
      「正文被显式设成居中」或「用了 `b` 的版式」，就会被判成"无重叠" ——
      盲验正是给产物加一个 MIDDLE 属性打穿的（判据即失效，渲染出来压字）。
    """
    own = _bodypr_anchor(shape._element)
    if own == "__invalid__":
        return None
    if own:
        return own
    try:
        idx = shape.placeholder_format.idx
    except Exception:
        return "t" if own is None else None
    for holder in (getattr(slide, "slide_layout", None),
                   getattr(getattr(slide, "slide_layout", None), "slide_master", None)):
        if holder is None:
            continue
        try:
            for ph in holder.placeholders:
                if ph.placeholder_format.idx != idx:
                    continue
                a = _bodypr_anchor(ph._element)
                if a == "__invalid__":
                    return None
                if a:
                    return a
        except Exception:
            return None
    return "t"


def text_extent(slide, shape, prs):
    """文字**实际占用的**区域 → (rect|None, anchor|None, state)。

    state='unknown' 表示判不了（锚点非法 / 字号解析失败 / 框读不到）——
      调用方必须把它当"未核"，**不许判 pass**。
    """
    r = _rect_of(shape)
    if not r or not shape.has_text_frame:
        return r, None, "ok"
    if not (shape.text_frame.text or "").strip():
        return r, None, "ok"                    # 空的：不占地方
    used = 0.0
    try:
        for para in shape.text_frame.paragraphs:
            lvl = getattr(para, "level", 0) or 0
            size = resolve_inherited_size(slide, shape, prs, lvl)
            need = para_need(para, max(0.5, r[2] - r[0]), default_size=size)
            used += float(need[1]) if isinstance(need, (tuple, list)) else float(need)
    except Exception:
        return r, None, "unknown"
    if used <= 0:
        return r, None, "unknown"
    anchor = inherited_vertical_anchor(slide, shape, prs)
    if anchor is None:
        return r, None, "unknown"
    height = max(0.0, r[3] - r[1])
    if anchor == "ctr":
        top = r[1] + max(0.0, (height - used) / 2.0)
    elif anchor == "b":
        top = r[3] - min(used, height)
    elif anchor in ("just", "dist"):
        top = r[1]                           # 两端对齐/DIST：占满整框，按框算最保守
        used = height
    else:
        top = r[1]
    top = min(max(top, r[1]), max(r[1], r[3] - used))
    return (r[0], top, r[2], min(r[3], top + used)), anchor, "ok"


def shape_overlaps(prs, tol=0.02):
    """找同页形状重叠 → (overlaps, unknowns)。

    判据：交集面积 / 两形状中**较小**的面积 > tol（默认 2%）。
    文字按 `text_extent()` 的**真实占用**算（考虑竖直锚点）；算不出来的形状进 unknowns，
    调用方必须把 unknowns 当"未核"而不是"无重叠"。
    """
    bad, unknowns = [], []
    for idx, slide in enumerate(prs.slides):
        boxes = []
        for shp in slide.shapes:
            r = _rect_of(shp)
            if not r:
                continue
            has_text = bool(shp.has_text_frame and shp.text_frame.text.strip())
            is_pic = getattr(shp, "image", None) is not None
            if not (has_text or is_pic):
                continue
            area = max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])
            if area < 0.02:
                continue
            anchor = None
            if has_text:
                te, anchor, state = text_extent(slide, shp, prs)
                if state == "unknown":
                    unknowns.append({"slide": idx + 1, "shape": shp.name,
                                     "why": "文字实际占用高度/竖直锚点判不出来"})
                    continue
                if te:
                    r = te
                    area = max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])
                    if area < 0.02:
                        continue
            boxes.append((shp.name, r, area, "text" if has_text else "image", anchor))
        for a in range(len(boxes)):
            for b in range(a + 1, len(boxes)):
                (n1, r1, a1, k1, an1), (n2, r2, a2, k2, an2) = boxes[a], boxes[b]
                ox = min(r1[2], r2[2]) - max(r1[0], r2[0])
                oy = min(r1[3], r2[3]) - max(r1[1], r2[1])
                if ox <= 0 or oy <= 0:
                    continue
                inter = ox * oy
                if inter / max(1e-9, min(a1, a2)) > tol:
                    bad.append({"slide": idx + 1, "a": n1, "b": n2, "kinds": [k1, k2],
                                "anchor": an1 or an2,
                                "overlap_in2": round(inter, 3),
                                "smaller_in2": round(min(a1, a2), 3),
                                "ratio": round(inter / max(1e-9, min(a1, a2)), 3),
                                "text_bbox_in": [round(v, 2) for v in (r1 if k1 == "text"
                                                                       else r2)]})
    return bad, unknowns



def main():
    ap = argparse.ArgumentParser(allow_abbrev=False, )
    ap.add_argument("pptx")
    ap.add_argument("--plan", default=None)
    ap.add_argument("--paper", default=None)
    ap.add_argument("--template-map", dest="template_map", default=None)
    ap.add_argument("--min-font", type=float, default=MIN_FONT_PT_DEFAULT,
                    help="正文字号下限（pt），低于此值记 hard 违约")
    ap.add_argument("--overflow-tolerance", dest="overflow_tolerance", type=float,
                    default=1.02,
                    help="溢出判据的余量倍数（默认 1.02）。旧值 1.12 恰好吞掉"
                         "行高常数误差，会让真溢出的页面通过")
    ap.add_argument("--json", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    if Presentation is None:
        rep = {"status": "not_available",
               "reason": "python-pptx 不可用：%s —— 版面体检**未核**，不得据此声称合规"
                         % _PPTX_ERROR,
               "degraded": _deps.degraded(), "compliance_checks": [],
               "errors": [], "warnings": []}
        if args.json:
            os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
            with open(args.json, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({k: rep[k] for k in ("status", "reason")}, ensure_ascii=False))
        return 3

    prs = Presentation(args.pptx)
    plan = {}
    if args.plan and os.path.exists(args.plan):
        with open(args.plan, encoding="utf-8") as f:
            plan = json.load(f)
    slides_plan = plan.get("slides", [])
    max_slides = int(plan.get("deck", {}).get("max_slides", 0) or 0)

    template_layouts = None
    if args.template_map and os.path.exists(args.template_map):
        try:
            with open(args.template_map, encoding="utf-8") as f:
                tmap = json.load(f)
            template_layouts = set((tmap.get("numbers") or {}).get("layout_names") or [])
        except Exception as e:
            print(json.dumps({"status": "error",
                              "reason": "template map unreadable: %r" % e},
                             ensure_ascii=False))
            return 2

    errors, warnings, hard, soft, per_slide = [], [], [], [], []
    if max_slides and len(prs.slides) > max_slides:
        hard.append({"check": "slide_count_within_max", "status": "fail",
                     "detail": "slide count %d > max_slides %d" % (len(prs.slides), max_slides),
                     "severity": "hard"})
        errors.append("slide count %d exceeds max_slides %d" % (len(prs.slides), max_slides))
    else:
        hard.append({"check": "slide_count_within_max", "status": "pass",
                     "detail": "%d 页" % len(prs.slides), "severity": "hard"})

    # ★ 题面的 `fixed slide count` 是硬约束：产物实际页数必须等于计划页数。
    #   只查 max_slides 是不够的 —— 起始稿件尾部残留会让产物**多于**计划，
    #   而那种情况下 `slide_count > max_slides` 也可能恰好不触发。
    if slides_plan:
        planned = len(slides_plan)
        actual = len(prs.slides)
        if actual != planned:
            hard.append({"check": "slide_count_matches_plan", "status": "fail",
                         "detail": "产物实际 %d 页 != 计划 %d 页（fixed slide count 是硬约束）"
                                   % (actual, planned), "severity": "hard"})
            errors.append("slide count %d != planned %d" % (actual, planned))
        else:
            hard.append({"check": "slide_count_matches_plan", "status": "pass",
                         "detail": "%d 页与计划一致" % actual, "severity": "hard"})

    footer_seen, title_seen = [], []
    all_ok_layers = True

    for idx, slide in enumerate(prs.slides):
        no = idx + 1
        info = {"slide": no, "text_boxes": 0, "images": 0, "min_font": None,
                "overflow": [], "chars": 0,
                "layout_in_template": None, "placeholders_filled": 0,
                "placeholders_unfilled": []}
        notes = ""
        if slide.has_notes_slide:
            notes = (slide.notes_slide.notes_text_frame.text or "").strip()
        info["notes_chars"] = len(notes)

        title_text = ""
        for shp in slide.shapes:
            if shp.has_text_frame:
                info["text_boxes"] += 1
                for p in shp.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.size:
                            info["min_font"] = min(info["min_font"] or 99, r.font.size.pt)
                        info["chars"] += len(r.text)
                if not title_text:
                    t = shp.text_frame.text.strip()
                    if t and len(t) < 120:
                        title_text = t
            if shp.shape_type == 13 or getattr(shp, "image", None):
                info["images"] += 1

        # ---- 版式是否真在模板里
        lay_name = slide.slide_layout.name if slide.slide_layout else None
        info["layout"] = lay_name
        if template_layouts:
            info["layout_in_template"] = lay_name in template_layouts
            if not info["layout_in_template"]:
                all_ok_layers = False
                errors.append("slide %d: layout %r 不在模板里" % (no, lay_name))
        elif slides_plan and idx < len(slides_plan) and slides_plan[idx].get("layout"):
            want = slides_plan[idx]["layout"]
            if want != lay_name:
                warnings.append("slide %d: 计划声明版式 %r，实际 %r" % (no, want, lay_name))

        # ---- 占位符填充
        filled, unfilled = placeholder_audit(slide)
        info["placeholders_filled"] = len(filled)
        info["placeholders_unfilled"] = unfilled

        # ---- 溢出估计（按**解析出来的继承字号与行距**算，解析不到就记未知）
        size_unknown_shapes = []
        fit_detail = []
        for shp in slide.shapes:
            if not shp.has_text_frame:
                continue
            tf = shp.text_frame
            w = inches(shp.width) - inches(tf.margin_left) - inches(tf.margin_right)
            h_avail = inches(shp.height) - inches(tf.margin_top) - inches(tf.margin_bottom)
            need = 0.0
            any_unknown = False
            sizes_seen, ls_seen = [], []
            for pi, p in enumerate(tf.paragraphs):
                lv = 0
                try:
                    lv = int(p.level or 0)
                except Exception:
                    lv = 0
                dsz = resolve_inherited_size(slide, shp, prs, lv)
                dls, dspb, dspa = resolve_spacing(slide, shp, prs, lv)
                # 段前只在非首段计入
                n_lines, ph, sz, known = para_need(
                    p, w, dsz, dls,
                    space_before=(dspb if pi else 0), space_after=dspa)
                need += ph
                if sz:
                    sizes_seen.append(sz)
                if dls is not None:
                    ls_seen.append(dls if not isinstance(dls, tuple) else dls[1])
                if not known and "".join(r.text for r in p.runs).strip():
                    any_unknown = True
            fit_detail.append({
                "shape": shp.name,
                "need_in": round(need, 2),
                "have_in": round(h_avail, 2),
                "size_pt": (max(sizes_seen) if sizes_seen else None),
                "line_spacing": (ls_seen[0] if ls_seen else None),
                "unknown": any_unknown,
            })
            if any_unknown:
                size_unknown_shapes.append(shp.name)
            # ★ 容忍度收到 1.02：旧值 1.12 恰好把"行高常数误差 ≈12%"吞掉，
            #   于是溢出画布的页面被判 pass（独立盲验实测）。现在行距与段间距
            #   都按真实值算，就不需要再留这么大的余量。
            if not any_unknown and need > h_avail * args.overflow_tolerance + 0.02 \
                    and h_avail > 0.15:
                info["overflow"].append({
                    "shape": shp.name,
                    "need_in": round(need, 2),
                    "have_in": round(h_avail, 2),
                    "text": tf.text[:60],
                })
        info["text_fit"] = fit_detail
        info["size_unresolved_shapes"] = size_unknown_shapes
        if info["overflow"]:
            # ★ 溢出进 errors：题面把版心约束与 fixed slide count 并列，
            #   而旧实现只记 warning —— 于是溢出页 `check pass`、`result ok`，
            #   盲验实测到"9 条要点溢出画布，结果却是 ok"。估算不是精确测量，
            #   所以 detail 里明说"按字体度量估算"，并留 --overflow-tolerance。
            over_text = "; ".join("%s need %.2f > have %.2f"
                                  % (o["shape"], o["need_in"], o["have_in"])
                                  for o in info["overflow"])
            errors.append("slide %d: 文本溢出（按字体度量估算）：%s" % (no, over_text))
            warnings.append("slide %d: possible text overflow in %d shape(s)"
                            % (no, len(info["overflow"])))
        if size_unknown_shapes:
            # ★ 解析不出字号 → **不得**当作"没溢出"。如实标未知并进合规项。
            warnings.append("slide %d: %d 个文本框的继承字号解析不出（%s），"
                            "溢出估计**未做**，不构成通过"
                            % (no, len(size_unknown_shapes),
                               ", ".join(size_unknown_shapes[:3])))

        # ---- 字号下限（就地编辑模式下 run 级没有 sz，所以还要看继承字号）
        eff_min = info["min_font"]
        for shp in slide.shapes:
            if not shp.has_text_frame:
                continue
            for p in shp.text_frame.paragraphs:
                if not "".join(r.text for r in p.runs).strip():
                    continue
                lv = 0
                try:
                    lv = int(p.level or 0)
                except Exception:
                    lv = 0
                s2 = resolve_inherited_size(slide, shp, prs, lv)
                if s2:
                    eff_min = min(eff_min, s2) if eff_min else s2
        info["effective_min_font"] = eff_min
        if eff_min is None:
            soft.append({"check": "min_font_floor", "status": "unknown",
                         "detail": "slide %d: 字号无法解析，未核下限" % no,
                         "severity": "soft"})
        elif eff_min < args.min_font - 1e-6:
            msg = ("slide %d: 有效最小字号 %.1fpt < %.1fpt 下限"
                   % (no, eff_min, args.min_font))
            warnings.append(msg)
            soft.append({"check": "min_font_floor", "status": "fail",
                         "detail": msg, "severity": "soft"})
        else:
            soft.append({"check": "min_font_floor", "status": "pass",
                         "detail": "slide %d: 有效最小字号 %.1fpt" % (no, eff_min),
                         "severity": "soft"})
        # ---- 图片等比（记录原始比例与实际比例）
        for shp in slide.shapes:
            img = getattr(shp, "image", None)
            if img is None:
                continue
            try:
                nat = img.size
                if not nat[0] or not nat[1]:
                    continue
                want = nat[0] / nat[1]
                got = shp.width / shp.height if shp.height else 0
                if got and abs(want - got) / want > 0.02:
                    msg = ("slide %d: 图片 %r 被拉伸（原始比例 %.3f，实际 %.3f）"
                           % (no, shp.name, want, got))
                    errors.append(msg)
                    all_ok_layers = False
            except Exception:
                pass

        if plan and slides_plan:
            kind = slides_plan[idx].get("type") if idx < len(slides_plan) else ""
            if kind not in ("title", "closing") and not notes:
                warnings.append("slide %d: missing speaker notes" % no)

        fs = footer_signature(slide)
        if fs:
            fs2 = dict(fs)
            fs2["_layout"] = lay_name
            footer_seen.append((no, fs2))
        ts = title_signature(slide)
        if ts:
            ts2 = dict(ts)
            ts2["_layout"] = lay_name
            title_seen.append((no, ts2))
        per_slide.append(info)

    # ---- 批量一致性：页脚/页码与标题的摆放，**按版式分组**比较。
    #      不同版式本来就有不同的标题/页脚位置（封面页 vs 内容页），跨版式差异
    #      是模板的设计，不是套排失误；只有**同一版式内**摆放不一致才算问题。
    def group_by_layout(pairs):
        groups = {}
        for no, lay, sig in pairs:
            key = (lay, tuple(sorted((k, v.get("left_in"), v.get("top_in"))
                                     for k, v in sig.items())))
            groups.setdefault(lay or "(unknown)", {}).setdefault(key, []).append(no)
        return groups

    # 页脚签名带上版式名
    footer_sig = [(no, fs.pop("_layout", None), fs) for no, fs in footer_seen]
    title_sig = [(no, ts.pop("_layout", None), ts) for no, ts in title_seen]

    for label, pairs in (("footer", footer_sig), ("title", title_sig)):
        if len(pairs) < 2:
            continue
        groups = group_by_layout(pairs)
        bad = {lay: list(g.values()) for lay, g in groups.items() if len(g) > 1}
        check_name = ("%s_geometry_consistent" % label)
        if bad:
            soft.append({"check": check_name, "status": "fail",
                         "detail": "同一版式内摆放不一致：%s" % bad,
                         "severity": "soft"})
            warnings.append("同版式内%s摆放不一致：%s" % (label, bad))
        else:
            soft.append({"check": check_name, "status": "pass",
                         "detail": "按版式分组后每组一致（版式数 %d，共 %d 页）"
                                   % (len(groups), len(pairs)),
                         "severity": "soft"})
        # 跨版式的差异只记录，不报警
        distinct = set(k for g in groups.values() for k in g)
        if len(distinct) > 1 and len(groups) > 1:
            soft.append({"check": "%s_geometry_span_layouts" % label, "status": "pass",
                         "detail": "跨版式有 %d 种摆放（模板设计，非缺陷）" % len(distinct),
                         "severity": "soft"})

    # ---- 硬检查汇总
    hard.append({"check": "every_slide_layout_exists_in_template",
                 "status": ("pass" if (all_ok_layers and template_layouts)
                            else ("fail" if template_layouts else "unknown")),
                 "detail": ("全部版式可追溯" if (all_ok_layers and template_layouts)
                            else ("有版式不在模板内" if template_layouts
                                  else "未提供模板地图，**未核对** —— "
                                       "不得据此声称已套用模板")),
                 "severity": "hard"})
    unfilled_total = sum(len(s["placeholders_unfilled"]) for s in per_slide)
    hard.append({"check": "placeholder_filled",
                 "status": "pass" if unfilled_total == 0 else "fail",
                 "detail": ("全部占位符已填" if unfilled_total == 0
                            else "%d 个占位符为空" % unfilled_total),
                 "severity": "hard"})

    # ★ 溢出估计的前提是"字号能解析出来"。解析不出就**不算核过** ——
    #   旧实现在这种情况下按 12pt 假装算，于是溢出的页面显示 pass。
    unknown_pages = [s["slide"] for s in per_slide if s.get("size_unresolved_shapes")]
    hard.append({"check": "overflow_estimatable",
                 "status": "pass" if not unknown_pages else "unknown",
                 "detail": ("全部文本框字号可解析，溢出估计有效" if not unknown_pages
                            else "第 %s 页有文本框字号解析不出，溢出估计**未做**；"
                                 "不得据此判为通过" % unknown_pages),
                 "severity": "hard"})
    overflow_pages = [s["slide"] for s in per_slide if s.get("overflow")]
    hard.append({"check": "no_text_overflow",
                 "status": "pass" if not overflow_pages else "fail",
                 "detail": ("无溢出" if not overflow_pages
                            else "第 %s 页有文本溢出（按字体度量估算，非精确测量）"
                                 % overflow_pages),
                 "severity": "hard"})

    if args.paper and os.path.exists(args.paper) and plan:
        with open(args.paper, encoding="utf-8") as f:
            paper = json.load(f)
        n_pages = paper.get("meta", {}).get("pages", 999)
        for sl in slides_plan:
            for e in sl.get("evidence", []) or []:
                pg = e.get("page")
                if isinstance(pg, int) and (pg < 1 or pg > n_pages):
                    errors.append("%s: evidence page %d outside 1..%d"
                                  % (sl.get("id"), pg, n_pages))

    overlaps, overlap_unknowns = shape_overlaps(prs)
    if overlap_unknowns:
        # ★ 判不了就是判不了：unknown **不许**算 pass（盲验要求）。
        hard.append({"check": "no_shape_overlap", "status": "fail",
                     "detail": ("%d 处文字占用范围/竖直锚点判不出来，重叠**未核**（"
                                "不许据此判为无重叠）：%s"
                                % (len(overlap_unknowns), overlap_unknowns[:3])),
                     "severity": "hard"})
        errors.append("slide(s) %s: text extent unknown, overlap not checked %s"
                      % (sorted({o["slide"] for o in overlap_unknowns}),
                         overlap_unknowns[:2]))
    else:
        hard.append({"check": "no_shape_overlap",
                     "status": "pass" if not overlaps else "fail",
                     "detail": ("无形状重叠（文字按实际占用范围与竖直锚点计算）"
                                if not overlaps else
                                "%d 处形状重叠（文字压在图上/字压在字上，这一页基本废了）：%s"
                                % (len(overlaps), overlaps[:3])),
                     "severity": "hard"})
        if overlaps:
            errors.append("slide(s) %s: shape overlap %s"
                          % (sorted({o["slide"] for o in overlaps}), overlaps[:2]))

    result = {"schema": "deck-check/v1", "status": "fail" if errors else "pass",
              "slides": len(prs.slides), "errors": errors,
              "warnings": warnings, "per_slide": per_slide,
              "compliance_checks": hard + soft,
              "template_map_used": bool(template_layouts),
              "degraded": _deps.degraded(),
              "min_font_limit_pt": args.min_font}
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    ok = not errors and (not args.strict or not warnings)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
