#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pptx_minimal：只有 Python 标准库时的最小降级构建器。

什么时候走这里：运行环境**没有** python-pptx / Pillow（`build_deck.py` 的第三方
import 失败）时，不直接崩溃，而是从 slot_plan.json 生成一份**能打开、可编辑**的
独立 16:9 PPTX（标题 + 正文/要点文本框），并在输出里如实记：

  * `mode = "pptx_minimal"`；
  * `degraded`：缺的库与异常原文；
  * `inheritance_verified = false`：**没有模板、没有母版/版式继承**（不声称套了模板）；
  * `notes_embedded = false`：讲稿留在 slot_plan.json，本降级路径不写入备注；
  * 需要 python-pptx 的检查（template_autopsy / check_deck / check_inheritance）
    在本环境都跑不了，必须在具备依赖的环境重跑并复核。

它**不是**正式路径的替代：正常环境请走 build_deck.py（模板继承 / 就地编辑 /
溢出度量 / 工单执行 / 备注都在那边）。这里只保证"缺库时仍能交出可打开的最小
演示稿 + 诚实的降级记录"，不让整条链断在 ImportError 上。

生成的包结构（纯 OOXML，zipfile 写入）：
  [Content_Types].xml
  _rels/.rels
  ppt/presentation.xml + _rels/presentation.xml.rels
  ppt/slideMasters/slideMaster1.xml (+rels)
  ppt/slideLayouts/slideLayout1.xml (+rels)
  ppt/theme/theme1.xml
  ppt/slides/slideN.xml (+rels)

用法：
  python pptx_minimal.py work/slot_plan.json --out output/presentation.pptx \
      [--map-out output/content_map.json] [--evidence output/evidence.json] \
      [--reason "python-pptx: No module named 'pptx'"]
也可被 build_deck.py 在 import 失败时自动调用（`build_minimal_from_plan`）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from xml.sax.saxutils import escape as _esc

EMU_PER_IN = 914400
SLIDE_W = 12192000          # 13.333 in
SLIDE_H = 6858000           # 7.5 in
MARGIN_IN = 0.62
TITLE_TOP_IN = 0.35
TITLE_H_IN = 1.0
BODY_TOP_IN = 1.75
BODY_H_IN = 5.1
BOX_W_IN = SLIDE_W / EMU_PER_IN - 2 * MARGIN_IN

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_PRES = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
CT_SLIDE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
CT_LAYOUT = "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"
CT_MASTER = "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"
CT_THEME = "application/vnd.openxmlformats-officedocument.theme+xml"
REL_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
REL_LAYOUT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"
REL_MASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster"
REL_THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"
REL_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"

XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


# ------------------------------------------------------------------ text fit
def _char_em(ch):
    return 1.0 if ord(ch) > 0x2E7F else 0.55


def _est_lines(text, size_pt, width_pt):
    lines = 0
    for para in str(text or "").split("\n"):
        if not para:
            lines += 1
            continue
        cur, n = 0.0, 1
        for ch in para:
            w = _char_em(ch) * size_pt
            if cur + w > width_pt and cur > 0:
                n += 1
                cur = w
            else:
                cur += w
        lines += n
    return max(1, lines)


def _fit_font(text, box_h_in, start, floor, width_in=None, min_lines_gap=1.18):
    """从 start 往下试，找到能放进 box_h_in 的最大字号（pt）。"""
    width_in = BOX_W_IN - 0.2 if width_in is None else width_in
    w_pt = max(1.0, width_in * 72.0)
    h_pt = max(1.0, box_h_in * 72.0)
    for sz in range(int(start), int(floor) - 1, -1):
        lines = _est_lines(text, sz, w_pt)
        if lines * sz * min_lines_gap <= h_pt:
            return float(sz)
    return float(floor)


# ------------------------------------------------------------------ xml parts
def _slide_boxes(title, body_lines, page_no, total):
    boxes = []
    title_sz = _fit_font(title, TITLE_H_IN, 28, 18)
    boxes.append({
        "id": 2, "name": "Title %d" % page_no, "x_in": MARGIN_IN,
        "y_in": TITLE_TOP_IN, "w_in": BOX_W_IN, "h_in": TITLE_H_IN,
        "paras": [(title or "", title_sz, True)],
    })
    body_text = "\n".join(b for b in body_lines if b and b.strip())
    if body_text.strip():
        body_sz = _fit_font(body_text, BODY_H_IN, 18, 11)
        boxes.append({
            "id": 3, "name": "Body %d" % page_no, "x_in": MARGIN_IN,
            "y_in": BODY_TOP_IN, "w_in": BOX_W_IN, "h_in": BODY_H_IN,
            "paras": [(ln, body_sz, False) for ln in body_lines if ln and ln.strip()],
        })
    # 页脚：页号 + 总页数（minimal 也要有最基本的整册定位）
    boxes.append({
        "id": 4, "name": "Footer %d" % page_no, "x_in": MARGIN_IN,
        "y_in": 6.95, "w_in": BOX_W_IN, "h_in": 0.38,
        "paras": [("%d / %d · pptx_minimal (no template inheritance)" % (page_no, total),
                   10.0, False)],
    })
    return boxes


def _para_xml(text, size_pt, bold):
    sz = int(round(size_pt * 100))
    b = "1" if bold else "0"
    if not text:
        return '<a:p><a:endParaRPr lang="zh-CN"/></a:p>'
    return ('<a:p><a:r><a:rPr lang="zh-CN" altLang="en-US" sz="%d" b="%s" dirty="0"/>'
            '<a:t>%s</a:t></a:r><a:endParaRPr lang="zh-CN"/></a:p>'
            % (sz, b, _esc(text, {'"': "&quot;"})))


def _shape_xml(box):
    x = int(round(box["x_in"] * EMU_PER_IN))
    y = int(round(box["y_in"] * EMU_PER_IN))
    cx = int(round(box["w_in"] * EMU_PER_IN))
    cy = int(round(box["h_in"] * EMU_PER_IN))
    paras = "".join(_para_xml(t, sz, bold) for t, sz, bold in box["paras"])
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr txBox="1"/><p:nvPr/>'
        '</p:nvSpPr><p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        '<p:txBody><a:bodyPr wrap="square" lIns="91440" tIns="45720" rIns="91440" '
        'bIns="45720" anchor="t"><a:normAutofit/></a:bodyPr><a:lstStyle/>%s</p:txBody></p:sp>'
        % (box["id"], _esc(box["name"], {'"': "&quot;"}), x, y, cx, cy, paras))


def _slide_xml(boxes):
    tree = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
    return (XML_HEAD + '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>%s%s'
            '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
            % (NS_A, NS_R, NS_P, tree, "".join(_shape_xml(b) for b in boxes)))


def _master_xml():
    tree = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
    return (
        XML_HEAD + '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
        '<p:cSld><p:bg><p:bgPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill>'
        '<a:effectLst/></p:bgPr></p:bg><p:spTree>%s</p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
        'accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" '
        'accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        '<p:txStyles><p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="2800" b="1"/></a:lvl1pPr>'
        '</p:titleStyle><p:bodyStyle><a:lvl1pPr algn="l"><a:defRPr sz="1800"/></a:lvl1pPr>'
        '</p:bodyStyle><p:otherStyle><a:defRPr sz="1800"/></p:otherStyle></p:txStyles>'
        '</p:sldMaster>' % (NS_A, NS_R, NS_P, tree))


def _layout_xml():
    tree = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
    return (XML_HEAD + '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="blank" '
            'preserve="1"><p:cSld name="Blank"><p:spTree>%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
            % (NS_A, NS_R, NS_P, tree))


THEME_XML = (
    XML_HEAD + '<a:theme xmlns:a="%s" name="Minimal">'
    '<a:themeElements><a:clrScheme name="Minimal">'
    '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
    '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
    '<a:dk2><a:srgbClr val="1F497D"/></a:dk2><a:lt2><a:srgbClr val="EEECE1"/></a:lt2>'
    '<a:accent1><a:srgbClr val="4F81BD"/></a:accent1>'
    '<a:accent2><a:srgbClr val="C0504D"/></a:accent2>'
    '<a:accent3><a:srgbClr val="9BBB59"/></a:accent3>'
    '<a:accent4><a:srgbClr val="8064A2"/></a:accent4>'
    '<a:accent5><a:srgbClr val="4BACC6"/></a:accent5>'
    '<a:accent6><a:srgbClr val="F79646"/></a:accent6>'
    '<a:hlink><a:srgbClr val="0000FF"/></a:hlink>'
    '<a:folHlink><a:srgbClr val="800080"/></a:folHlink></a:clrScheme>'
    '<a:fontScheme name="Minimal"><a:majorFont><a:latin typeface="Calibri"/>'
    '<a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
    '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/>'
    '<a:cs typeface=""/></a:minorFont></a:fontScheme>'
    '<a:fmtScheme name="Minimal"><a:fillStyleLst>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
    '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    '<a:ln w="25400"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    '<a:ln w="38100"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
    '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle>'
    '<a:effectStyle><a:effectLst/></a:effectStyle>'
    '<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
    '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
    '</a:fmtScheme></a:themeElements></a:theme>' % NS_A
)


def _presentation_xml(n):
    ids = "".join('<p:sldId id="%d" r:id="rId%d"/>' % (256 + i, i + 2) for i in range(n))
    return (
        XML_HEAD + '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst>%s</p:sldIdLst><p:sldSz cx="%d" cy="%d"/>'
        '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
        % (NS_A, NS_R, NS_P, ids, SLIDE_W, SLIDE_H))


def _rels(items):
    body = "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, typ, tgt)
                   for rid, typ, tgt in items)
    return XML_HEAD + '<Relationships xmlns="%s">%s</Relationships>' % (NS_PKG_REL, body)


def _content_types(n):
    over = ['<Override PartName="/ppt/presentation.xml" ContentType="%s"/>' % CT_PRES,
            '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="%s"/>' % CT_MASTER,
            '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="%s"/>' % CT_LAYOUT,
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="%s"/>' % CT_THEME]
    for i in range(1, n + 1):
        over.append('<Override PartName="/ppt/slides/slide%d.xml" ContentType="%s"/>'
                    % (i, CT_SLIDE))
    return (XML_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>%s</Types>'
            % "".join(over))


# ------------------------------------------------------------------ plan → slides
def _slide_title_body(sl, page_no):
    """从 plan 的一个 slide 抽出标题与正文行（降级模式只取要点文字）。"""
    title = sl.get("title") or ""
    ph = sl.get("placeholders") or {}
    if not title and isinstance(ph, dict) and ph.get("0"):
        title = str(ph.get("0"))
    lines = []
    if isinstance(ph, dict):
        for k in sorted(ph, key=lambda x: (str(x) != "0", str(x))):
            if str(k) == "0":
                continue
            v = str(ph[k] or "")
            for ln in v.split("\n"):
                if ln.strip():
                    lines.append(ln.strip())
    else:
        ph = {}
    if not lines:
        if sl.get("subtitle"):
            lines.append(str(sl["subtitle"]))
        if sl.get("claim") and sl.get("claim") != title:
            lines.append(str(sl["claim"]))
        for b in (sl.get("bullets") or []):
            t = b.get("text") if isinstance(b, dict) else str(b)
            if t:
                lv = int(b.get("level", 0) or 0) if isinstance(b, dict) else 0
                lines.append(("  " * max(0, lv)) + "• " + str(t))
        for col in (sl.get("columns") or []):
            if isinstance(col, dict):
                if col.get("title"):
                    lines.append(str(col["title"]))
                for it in (col.get("items") or []):
                    t = it.get("text") if isinstance(it, dict) else str(it)
                    if t:
                        lines.append("• " + str(t))
        tbl = sl.get("table")
        if isinstance(tbl, dict):
            for row in (tbl.get("rows") or []):
                cells = row if isinstance(row, list) else [row]
                lines.append(" | ".join(str(c) for c in cells))
        fig = sl.get("figure")
        if isinstance(fig, dict) and fig.get("caption"):
            lines.append(str(fig["caption"]))
        if sl.get("footer"):
            lines.append(str(sl["footer"]))
    if not title:
        title = "Slide %d" % page_no
    return title, lines


def build_minimal_from_plan(plan, out, reason=None, map_out=None, evidence_out=None):
    """生成最小可编辑 PPTX（无模板/无继承），返回结果摘要（不 print）。"""
    slides = plan.get("slides") or []
    if not slides:
        return {"status": "error", "reason": "no_slides",
                "mode": "pptx_minimal", "out": out}
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    n = len(slides)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _content_types(n))
        z.writestr("_rels/.rels", _rels([("rId1", REL_OFFICE, "ppt/presentation.xml")]))
        z.writestr("ppt/presentation.xml", _presentation_xml(n))
        pres_rels = [("rId1", REL_MASTER, "slideMasters/slideMaster1.xml")]
        for i in range(n):
            pres_rels.append(("rId%d" % (i + 2), REL_SLIDE, "slides/slide%d.xml" % (i + 1)))
        z.writestr("ppt/_rels/presentation.xml.rels", _rels(pres_rels))
        z.writestr("ppt/slideMasters/slideMaster1.xml", _master_xml())
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels",
                   _rels([("rId1", REL_LAYOUT, "../slideLayouts/slideLayout1.xml"),
                          ("rId2", REL_THEME, "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", _layout_xml())
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels",
                   _rels([("rId1", REL_MASTER, "../slideMasters/slideMaster1.xml")]))
        z.writestr("ppt/theme/theme1.xml", THEME_XML)
        for i, sl in enumerate(slides, 1):
            sl = sl if isinstance(sl, dict) else {}
            title, lines = _slide_title_body(sl, i)
            boxes = _slide_boxes(title, lines, i, n)
            z.writestr("ppt/slides/slide%d.xml" % i, _slide_xml(boxes))
            z.writestr("ppt/slides/_rels/slide%d.xml.rels" % i,
                       _rels([("rId1", REL_LAYOUT, "../slideLayouts/slideLayout1.xml")]))
    result = {
        "status": "ok",
        "mode": "pptx_minimal",
        "out": out,
        "slides": n,
        "output_pages": n,
        "pages_match_plan": True,
        "template_supplied": False,
        "inheritance_verified": False,
        "notes_embedded": False,
        "degraded": [{"library": "python-pptx / Pillow",
                      "reason": reason or "import failed",
                      "impact": ("本次走 pptx_minimal 最小降级：生成独立 16:9 可编辑 PPTX，"
                                 "**未套用模板、无母版/版式继承、未写入讲稿备注**；"
                                 "template_autopsy / check_deck / check_inheritance 需在"
                                 "具备依赖的环境重跑并复核")}],
        "warnings": ["pptx_minimal 降级：没有模板继承/就地编辑/溢出度量/工单执行/讲稿备注",
                     "不得声称已按模板排版或已通过继承核验；须在具备 python-pptx 的环境重跑"],
        "layout": "builtin_minimal_16x9",
    }
    # 证据映射（与 build_deck --evidence 同形）
    ev = {}
    for i, sl in enumerate(slides, 1):
        if isinstance(sl, dict):
            ev[sl.get("id", "")] = {"page": sl.get("page"),
                                    "claim": sl.get("claim", ""),
                                    "evidence": sl.get("evidence", [])}
    if evidence_out:
        _write_json(evidence_out, {"schema": "evidence-map/v1", "slides": ev})
    if map_out:
        _write_json(map_out, {
            "schema": "content-map/v1", "mode": "pptx_minimal",
            "starting_deck": None,
            "slides": [{"slide": i, "layout": "builtin_minimal_16x9", "placeholders": []}
                       for i in range(1, n + 1)],
            "change_log": {"mode": "pptx_minimal", "edited": [], "unmatched": [],
                           "output_pages": n, "planned_pages": n,
                           "degraded": result["degraded"]},
        })
    return result


def _write_json(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def main(argv=None):
    ap = argparse.ArgumentParser(description="stdlib-only 最小 PPTX 降级构建器")
    ap.add_argument("plan")
    ap.add_argument("--out", required=True)
    ap.add_argument("--map-out", dest="map_out", default=None)
    ap.add_argument("--evidence", default=None)
    ap.add_argument("--reason", default=None,
                    help="降级原因（缺库时的异常原文）")
    args = ap.parse_args(argv)
    try:
        with open(args.plan, encoding="utf-8-sig") as f:
            plan = json.load(f)
    except Exception as e:
        print(json.dumps({"status": "error", "mode": "pptx_minimal",
                          "reason": "plan unreadable: %s: %s"
                                    % (type(e).__name__, e)}, ensure_ascii=False))
        return 2
    res = build_minimal_from_plan(plan, args.out, reason=args.reason,
                                  map_out=args.map_out, evidence_out=args.evidence)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("status") == "ok" else 2


if __name__ == "__main__":
    sys.exit(main())
