#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mutate.py — 负向注入：把**好的**产物/计划改坏，用来证明每条断言真的会红。

自检如果只跑"正向链路全绿"，它证明的是"这条路能走通"，不是"这条检查有用"。
一个永远返回 pass 的检查也能让它全绿。所以每条断言都要配一个**坏产物**：

  基线（好产物）→ 该检查 pass
  注入（坏产物）→ 该检查 fail，且 fail 的原因**就是**我们注入的那个

本模块只负责"把东西改坏"，不负责判断。判断在 tests/selftest.py 里。

约束：所有注入都只写进临时目录，**绝不改包内文件**。
"""
from __future__ import annotations

import copy
import io
import json
import os
import shutil


# ---------------------------------------------------------------- 文件级
def copy_file(src, dst):
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    shutil.copyfile(src, dst)
    return dst


def truncate_file(src, dst, mode="zero"):
    """把一份**好产物**改坏：`zero` = 0 字节，`garbage` = 非本格式的字节流。

    模拟传输截断 / 写盘失败 —— 比"文件被删掉"常见得多，而"路径存在"永远成立。
    """
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    if mode == "zero":
        open(dst, "wb").close()
    else:
        with open(dst, "wb") as f:
            f.write(b"this is not a valid Office/PDF payload " * 60)
    return dst


def shrink_deck(src, dst, pages=2):
    """把产物换成**更少页数**的合法 pptx：文件是合法的、能打开，但不是被检查过的那份。

    ★ 页表在 `presentation.xml` 的 `p:sldIdLst` 里，不在 slide part 内部：
      对 `slide._element` 调 getparent().remove() 会拿到 None（根节点没有父节点），
      抛出来的正是 `AttributeError: 'NoneType' object has no attribute 'remove'`。
      正确做法是删 `sldIdLst` 里的 `p:sldId` 并 drop 对应的关系。
    """
    from pptx import Presentation
    prs = Presentation(src)
    sldIdLst = prs.slides._sldIdLst
    ids = list(sldIdLst)
    for sldId in ids[pages:]:
        rId = sldId.get(
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        if rId:
            prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    prs.save(dst)
    return dst


def set_vertical_anchor(src, dst, anchor="MIDDLE"):
    """把页里每个占位符文字的竖直锚点改掉 —— 用来打"判据偷偷假设顶对齐"这件事。

    正文一旦竖直居中，文字的**实际**位置就不再等于形状框顶部：
    按顶对齐算出来的"文字占了多少"会少算一半，于是压字判据会放行一张压字页面。
    """
    from pptx.enum.text import MSO_ANCHOR
    from pptx import Presentation
    want = {"MIDDLE": MSO_ANCHOR.MIDDLE, "BOTTOM": MSO_ANCHOR.BOTTOM,
            "TOP": MSO_ANCHOR.TOP}[anchor]
    prs = Presentation(src)
    for slide in prs.slides:
        for shp in slide.shapes:
            if shp.has_text_frame:
                shp.text_frame.vertical_anchor = want
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    prs.save(dst)
    return dst


def write_json(obj, dst):
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    return dst


def _solid_png(w=120, h=90, color=(180, 40, 40)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def add_center_image(prs, i, frac=0.34):
    """在正文占位符的**竖直中段**放一张图 —— 只与"居中文字"相交的那一条带。

    ★ 这是为 R1 量身做的注入：占位符按 `anchor="ctr"` 竖直居中时，文字实际坐在框中段。
      把图放在中段 → 真重叠；而按"文字从框顶开始"算的旧判据会以为文字只在顶部，
      于是**看不见这次重叠**。图只占框高的 frac（默认 34%），确保避开顶部那条带。
    """
    from pptx.util import Inches
    s = slide(prs, i)
    for ph in s.placeholders:
        if ph.placeholder_format.idx == 1:
            top = ph.top / 914400.0
            height = ph.height / 914400.0
            ih = max(0.5, height * frac)
            y = top + (height - ih) / 2.0
            stream = io.BytesIO(_solid_png())
            s.shapes.add_picture(stream, Inches(ph.left / 914400.0 + 0.2), Inches(y),
                                 Inches(min(6.0, ph.width / 914400.0 - 0.4)), Inches(ih))
            return prs
    return prs


def break_vertical_anchor(src, dst, value="zzz"):
    """把正文占位符的 `bodyPr@anchor` 改成**非法值** —— 让判据只能报 unknown。

    用途：证明"判不出来"这条路**不是**默认通过。合法值只有 t/ctr/b/just/dist；
    读到非法值时判据必须记 unknown 并让 `no_shape_overlap` 红，而不是当成"无重叠"。
    """
    from pptx import Presentation
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    prs = Presentation(src)
    touched = 0
    for s in prs.slides:
        for shp in s.shapes:
            if not shp.has_text_frame:
                continue
            bp = shp._element.find(".//" + A + "bodyPr")
            if bp is None:
                continue
            bp.set("anchor", value)
            touched += 1
            break
        if touched:
            break
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    prs.save(dst)
    return dst


def plan_variant(src, dst, fn):
    """读 plan → fn(plan) 就地改 → 另存。返回新路径。"""
    with open(src, encoding="utf-8") as f:
        plan = json.load(f)
    plan = copy.deepcopy(plan)
    fn(plan)
    return write_json(plan, dst)


def pptx_variant(src, dst, fn):
    from pptx import Presentation
    prs = Presentation(src)
    fn(prs)
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    prs.save(dst)
    return dst


def pdf_variant(src, dst, fn):
    import pymupdf
    doc = pymupdf.open(src)
    fn(doc)
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    doc.save(dst)
    doc.close()
    return dst


# ---------------------------------------------------------------- pptx 注入
def slide(prs, i):
    return list(prs.slides)[i]


def body_shape(slide_obj, idx=1):
    for ph in slide_obj.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def clear_body(prs, i):
    """把正文占位符清空 —— 模拟"占位符没填"。"""
    ph = body_shape(slide(prs, i))
    if ph is not None:
        ph.text_frame.text = ""
    return prs


def long_title(prs, i, n=90):
    """把标题撑到远超版心 —— 模拟"把段落塞进标题"造成的溢出。"""
    s = slide(prs, i)
    for ph in s.placeholders:
        if ph.placeholder_format.idx == 0:
            ph.text_frame.text = "超长标题" * (n // 4)
            break
    return prs


def append_slide(prs):
    """多加一页 —— 模拟"就地编辑时页数漂了"（fixed slide count 是硬约束）。"""
    prs.slides.add_slide(prs.slide_layouts[1])
    return prs


def set_run_size(prs, i, pt):
    """把某页第一个文字的 run 字号压到 pt —— 模拟"缩字号硬塞"。"""
    s = slide(prs, i)
    for shp in s.shapes:
        if not shp.has_text_frame:
            continue
        for p in shp.text_frame.paragraphs:
            for r in p.runs:
                if r.text.strip():
                    r.font.size = __import__("pptx.util", fromlist=["Pt"]).Pt(pt)
                    return prs
    return prs


def stretch_picture(prs, i, factor=1.6):
    """把图片横向拉宽 —— 模拟"图被拉伸变形"。"""
    for shp in slide(prs, i).shapes:
        if getattr(shp, "image", None) is not None:
            shp.width = int(shp.width * factor)
            return prs
    return prs


def inject_text_on_slide(prs, i, text):
    """往页面上塞一段文字 —— 用来证明"片子上出现了计划里没有的数字"。"""
    from pptx.util import Inches
    slide(prs, i).shapes.add_textbox(Inches(0.5), Inches(6.4), Inches(4), Inches(0.4)) \
        .text_frame.text = text
    return prs


def overlap_textbox(prs, i, text="一段压在标题上的文字"):
    """把一个文本框**放在标题占位符的中段** —— 模拟"文字压在字上"。

    这类页面在文本层、版心、字号、字体上全都合法（谁都在版心内），
    只有"形状之间重叠"这一条判据能抓 —— 所以它必须有注入用例。
    真实成因见过两种：后加的文本框默认落在原位；或图片是后加的形状、
    默认画在占位符上面（本包 build_deck 就地编辑时踩过后者）。

    ★ 位置必须落在标题**文字实际所在的带**里：母版标题 `anchor="ctr"`，
      文字坐在框的竖直中段；把文本框放在框顶只压到中段带的上沿，
      按真实占用算的重叠比例会掉到 2% 以下（假通过）。放在 45%~85% 这段最稳。
    """
    s = slide(prs, i)
    for ph in s.placeholders:
        if ph.placeholder_format.idx == 0:
            from pptx.util import Inches as _In
            top_in = ph.top / 914400.0
            h_in = ph.height / 914400.0
            box = s.shapes.add_textbox(ph.left, _In(top_in + h_in * 0.45),
                                       ph.width, _In(h_in * 0.4))
            box.text_frame.text = text
            return prs
    return prs


# ---------------------------------------------------------------- pdf 注入
def delete_page(doc, i):
    doc.delete_page(i)
    return doc


def resize_page(doc, i, dh=120):
    """把页面高度拉长 —— 模拟"导出时页面被重排/裁切"（宽高比变了）。"""
    r = doc[i].rect
    doc[i].set_mediabox(__import__("pymupdf").Rect(0, 0, r.width, r.height + dh))
    return doc


def insert_out_of_page_text(doc, i, text="OVERFLOW_BEYOND_PAGE_EDGE"):
    """在页面右下角贴边写一行 —— 文字包围盒必然跨出页面。

    ★ 试过两种更"直观"的写法，都不行，记下来免得后人再踩：
      · 把起点放在页面外（width+40, height+40）：MuPDF **不提取**页面外的文字，
        于是"注入成功但检查看不见"，断言假绿 —— 这正是负向注入要防的假绿。
      · 起点放在页面内、只超右边界一点点：bbox 只多出 1.3pt，
        撞上检查里 1.0pt 的容差，同样抓不到。
      现在贴右下角写，bbox 两个方向都明显越界（实测 [690, 525.1, 724, 541.6] vs 720×540）。
    """
    r = doc[i].rect
    doc[i].insert_text((r.width - 30, r.height - 2), text, fontsize=12)
    return doc


def redact_page_text(doc, i):
    """把一页的文字全部删掉 —— 模拟"渲染出空白页 / 内容丢失"。"""
    pg = doc[i]
    pg.add_redact_annot(pg.rect, fill=None)
    pg.apply_redactions()
    return doc


def insert_base14_text(doc, i, text="UNEMBEDDED"):
    """插入一段用 base-14 字体（不内嵌）的文字 —— 模拟"字体没内嵌"。"""
    doc[i].insert_text((36, 36), text, fontname="helv", fontsize=9)
    return doc


def insert_clipped_image(doc, i, w=80, h=50):
    """放一张超出页面的图 —— 模拟"图片被裁掉"。"""
    import pymupdf
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "PNG")
    r = doc[i].rect
    doc[i].insert_image(pymupdf.Rect(r.width - 20, r.height - 20,
                                     r.width + 60, r.height + 30), stream=buf.getvalue())
    return doc


def rename_font(doc, needle, newname="ZZZAAA+NotDeclaredFont"):
    """改字体表里的 BaseFont 名 —— 模拟"渲染时字体被替换"（声明 Calibri，出来别的）。"""
    for xref in range(1, doc.xref_length()):
        try:
            kind, val = doc.xref_get_key(xref, "BaseFont")
        except Exception:
            continue
        if kind == "name" and needle.lower() in (val or "").lower():
            doc.xref_set_key(xref, "BaseFont", "/" + newname)
    return doc


def blank_deck(src, dst):
    """把产物清成"页数对、内容全空"：每页文字清空、图片移除，页数**一个不动**。

    ★ 这是 F4 的注入：可打开、页数一致、体积非零 —— 旧版 make_result 的每条判据都过，
      于是 status=ok，而 content_map 里还写着 7 条页级主张。
      "页数对"从来不是"内容在"的证明。
    """
    from pptx import Presentation
    prs = Presentation(src)
    for slide in prs.slides:
        for shp in list(slide.shapes):
            try:
                if getattr(shp, "has_text_frame", False) and shp.has_text_frame:
                    shp.text_frame.clear()
            except Exception:
                pass
            try:
                if getattr(shp, "image", None) is not None:
                    shp._element.getparent().remove(shp._element)
            except Exception:
                pass
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    prs.save(dst)
    return dst


def stub_missing_module(dirpath, name="pymupdf"):
    """造一个"装了但 import 时炸"的模块目录，用 PYTHONPATH 提前劫持。

    ★ 容器里缺库时，脚本必须**说出"我做不到"**而不是崩在 import 行 ——
      但本机把这些库都装着，没法自然复现。于是做一个同名 stub：
      `import <name>` 时直接抛 ImportError，等价于"这个库在容器里不存在"。
    """
    os.makedirs(dirpath, exist_ok=True)
    path = os.path.join(dirpath, name + ".py")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('raise ImportError("%s 不可用（自检注入：模拟容器缺库）")\n' % name)
    return dirpath


def stub_missing_wps(dirpath):
    """造一个"没有 WPS/COM"的环境标记（Windows 上靠 os.name 判不了，用 stub 模块）。"""
    return stub_missing_module(dirpath, "win32com")


def strip_evidence_markers(prs):
    """Delete all `来源：…` locators from slide notes and page text."""
    for sl in prs.slides:
        try:
            notes = sl.notes_slide.notes_text_frame
            lines = [ln for ln in (notes.text or "").splitlines()
                     if "来源：" not in ln and "来源:" not in ln]
            notes.text = "\n".join(lines).strip()
        except Exception:
            pass
        for shp in sl.shapes:
            try:
                if not getattr(shp, "has_text_frame", False) or not shp.has_text_frame:
                    continue
                tf = shp.text_frame
                if "来源：" not in (tf.text or "") and "来源:" not in (tf.text or ""):
                    continue
                for p in tf.paragraphs:
                    line = "".join(r.text for r in p.runs)
                    if "来源：" in line or "来源:" in line:
                        for r in p.runs:
                            r.text = ""
            except Exception:
                pass


def strip_formula_summary(numbers_json, dst):
    """把 numbers 报告里的 `formula_subscripts` 清单删掉，只留计数。

    ★ 这就是"豁免不可见"的形态：`formula_tokens=3` 还在，但读者再也没法知道
      被豁免的是哪三个数、凭什么豁免。make_result 必须把它判成不可信。
    """
    with open(numbers_json, encoding="utf-8") as f:
        rep = json.load(f)
    rep.pop("formula_subscripts", None)
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
    return dst


def _wo_rewrite(src, dst, transform):
    with open(src, encoding="utf-8") as f:
        rep = json.load(f)
    items = rep.get("items") or []
    transform(items)
    counts = {}
    for it in items:
        st = it.get("state")
        counts[st] = counts.get(st, 0) + 1
    rep["items"] = items
    rep["summary"] = counts
    rep["unresolved_count"] = sum(1 for i in items if i.get("state") != "done")
    rep["status"] = "ok" if rep["unresolved_count"] == 0 else "partial"
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
    return dst


def workorder_all_done(src, dst):
    """把工单报告改成"每条都执行了"—— 用来证明干净工单下 result 不报工单问题。"""
    def t(items):
        for it in items:
            it["state"] = "done"
            it["applied"] = True
    return _wo_rewrite(src, dst, t)


def workorder_only_not_applicable(src, dst, reason="本案不适用（自检注入）"):
    """把所有条目改成 not_applicable —— 证明"正当不适用"如实记但**不降 status**。"""
    def t(items):
        for it in items:
            it["state"] = "not_applicable"
            it["reason"] = reason
            it["action"] = None
            it["applied"] = False
    return _wo_rewrite(src, dst, t)
