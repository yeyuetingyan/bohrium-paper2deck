#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the editable deck from a validated plan.

Design rules that are deliberate, not incidental:

* one claim per slide goes into the title slot; bullets are phrases, never
  paragraphs -- the validator has already refused anything longer
* every bullet that has a figure/table source gets a visible locator marker
  (〔图2〕) so the audience can find the evidence without the notes
* speaker notes come from the plan; when a slide arrives without notes, an
  anchored fallback uses that slide's real locator + paper page -- never the slide text
* font sizes are FITTED with real metrics and never auto-shrunk by the viewer:
  auto-fit is the mechanism that turns "long sentence in a narrow box" into
  "unreadable 6pt text", which the task statement names as a failure
* the template, when present, keeps its theme/layouts/footers; we only fill it

Output: <out>.pptx plus a build report (geometry, chosen sizes, chosen layouts).
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import layout_metrics as LM  # noqa: E402

EMU_IN = 914400
DEFAULT_W, DEFAULT_H = 13.333, 7.5
MARGIN = 0.55
FOOTER_H = 0.42


def emu(v):
    return int(round(v * EMU_IN))


def set_font(run, name, size_pt, bold=False, color=None, italic=False):
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    run.font.name = name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    if color:
        run.font.color.rgb = RGBColor(*color)


def set_cjk_font(run, name):
    """python-pptx only sets latin; CJK needs the ea face or PowerPoint substitutes."""
    from pptx.oxml.ns import qn
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = rPr.makeelement(qn(tag), {})
            rPr.append(el)
        el.set("typeface", name)


def set_bullet_char(paragraph, char="•", indent_in=0.22, hang_in=0.22):
    """Real PowerPoint bullet (buChar), so the file stays editable as a list."""
    from pptx.oxml.ns import qn
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("marL", str(int(indent_in * EMU_IN)))
    pPr.set("indent", str(int(-hang_in * EMU_IN)))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    bu = pPr.makeelement(qn("a:buChar"), {"char": char})
    pPr.append(bu)


def no_bullet(paragraph):
    from pptx.oxml.ns import qn
    pPr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    pPr.append(pPr.makeelement(qn("a:buNone"), {}))


def kill_autofit(tf):
    """Never let the viewer shrink text: what we measured is what will render."""
    from pptx.enum.text import MSO_AUTO_SIZE
    try:
        tf.auto_size = MSO_AUTO_SIZE.NONE
    except Exception:
        pass
    tf.word_wrap = True


def rect(slide, x, y, w, h, fill=None, line=None, radius=None):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
        emu(x), emu(y), emu(w), emu(h))
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(*fill)
    else:
        shape.fill.background()
    if line:
        shape.line.color.rgb = RGBColor(*line)
        shape.line.width = Pt(1)
    else:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def theme_colors(prs):
    """Accent/text colours straight from the theme, with honest defaults."""
    out = {"accent1": (0x1F, 0x4E, 0x79), "accent2": (0xC0, 0x50, 0x4D),
           "text": (0x22, 0x22, 0x22), "muted": (0x66, 0x66, 0x66),
           "source": "default"}
    try:
        from pptx.oxml.ns import qn
        part = prs.slide_masters[0].part.part_related_by(
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme")
        root = part.blob.decode("utf-8") if isinstance(part.blob, bytes) else ""
        import re
        m = re.search(r'<a:accent1>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', root)
        if m:
            out["accent1"] = tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
            out["source"] = "theme"
        m = re.search(r'<a:accent2>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', root)
        if m:
            out["accent2"] = tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        pass
    return out


def pick_layout(prs, want):
    """Best-effort layout choice by name, reported honestly when it falls back."""
    names = []
    for layout in prs.slide_layouts:
        names.append(layout.name)
    want_low = (want or "").lower()
    alias = {
        "title": ("title slide", "标题幻灯片", "title"),
        "title_bullets": ("title and content", "标题和内容", "content", "正文"),
        "title_table": ("title and content", "标题和内容", "content", "正文"),
        "section": ("section header", "节标题"),
        "blank": ("blank", "空白"),
    }.get(want_low, ())
    for cand in alias:
        for layout in prs.slide_layouts:
            if layout.name.strip().lower() == cand:
                return layout, "name_match"
    for cand in alias:
        for layout in prs.slide_layouts:
            if cand in layout.name.strip().lower():
                return layout, "name_contains"
    return prs.slide_layouts[0], "fallback_first_layout"


def make_display_labels(prs_plan, model):
    """Turn internal locators into things an audience can actually follow.

    A section id (S10) is meaningless on a slide; the section title plus page is
    what a listener needs to find it again. Figure/table labels stay as 图2/表1.
    """
    sec = {}
    if model:
        for s in model.get("sections", []):
            if s.get("title") and s.get("title") != "front":
                sec[s["id"]] = s
    disp = {}
    for sl in prs_plan.get("slides", []):
        for b in (sl.get("bullets") or []):
            for e in ((b.get("evidence") if isinstance(b, dict) else None) or []):
                if not isinstance(e, dict):
                    continue
                lab = str(e.get("label") or "")
                if e.get("kind") == "section" or re.match(r"^S\d+$", lab):
                    s = sec.get(lab)
                    disp[lab] = ("§" + s["title"]) if s else lab
                else:
                    disp[lab] = lab
    return disp


_FIG_NUM_RE = re.compile(r"^\s*(?:图|圖|Figure|Fig\.?)\s*([0-9]{1,2})", re.I)
_TAB_NUM_RE = re.compile(r"^\s*(?:表|Table|Tab\.?)\s*([0-9]{1,2})", re.I)
_EQ_NUM_RE = re.compile(r"^\s*(?:式|公式|Eq(?:uation)?\.?)\s*\(?\s*([0-9]{1,2})", re.I)


def locator_family(lab, kind=None):
    """这个定位标记到底是谁的编号：figure / table / equation / section。

    以前这里靠 `re.sub(r"\\D", "", lab)` 硬剥数字，于是 `S2`（章节）剥出 `2`
    去贴 `fig2.png`、`表1` 剥出 `1` 去贴 `fig1.png` —— 证据卡片张冠李戴。
    判定必须**按前缀**，不能按"串里有没有数字"。
    """
    if kind in ("table", "equation"):
        return kind
    if kind == "section":
        return "section"
    s = str(lab or "")
    if _TAB_NUM_RE.match(s):
        return "table"
    if _EQ_NUM_RE.match(s):
        return "equation"
    if _FIG_NUM_RE.match(s):
        return "figure"
    if re.match(r"^S\d+$", s) or re.match(r"^§", s):
        return "section"
    return kind or "unknown"


def find_source_image(figure_dir, kind, lab, model=None):
    """给一个定位标记找它**自己的**图，找不到就说找不到。

    返回 (path_or_None, how)。how 是给报告用的、可核对的短标签：
      exact_label   —— 文件名就是标签（`图1.png`）
      canonical_num —— 常规图号（`fig1.png`）
      caption_slug  —— 图注前若干字（给中文标签用；`图1.png` 在 Windows 上也能存，
                       但换个文件系统/导出流程就未必，这条是保底）
      section_none  —— 章节定位**不配图**（以前这里会贴错图）
      not_found     —— 真没有
      none          —— 没给图目录
    """
    fam = locator_family(lab, kind)
    if not figure_dir:
        # 没有外部图目录时，退回 paper_model 里裁好的那张（paper_extract 从 PDF 本体裁的）
        got = _model_image(model, lab)
        if got:
            return got, "pdf_crop"
        return None, "none"
    if fam not in ("figure", "table"):
        # 章节/公式定位没有"自己的图"。以前这里会按数字尾巴去贴一张别人的图，
        # 那正是"讲到某一页时引用的其实是不存在的图"的同构错误。
        return None, "section_none" if fam != "figure" else "not_found"
    candidates = []
    if fam == "figure":
        m = _FIG_NUM_RE.match(str(lab) or "")
        if m:
            n = m.group(1)
            # 剥掉前导零，让 图1 / 图01 都能命中同一张
            candidates += [("fig%s.png" % n, "canonical_num"),
                           ("fig%s.jpg" % n, "canonical_num"),
                           ("fig%s.jpeg" % n, "canonical_num"),
                           ("fig%s.pdf" % n, "canonical_num"),
                           ("fig%s.svg" % n, "canonical_num")]
    elif fam == "table":
        m = _TAB_NUM_RE.match(str(lab) or "")
        if m:
            n = m.group(1)
            candidates += [("tab%s.png" % n, "canonical_num"),
                           ("table%s.png" % n, "canonical_num"),
                           ("表%s.png" % n, "exact_label")]
    # 标签本身（`图1.png` / `表1.png`）永远先试：它最精确
    candidates.insert(0, ("%s.png" % lab, "exact_label"))
    candidates.insert(1, ("%s.jpg" % lab, "exact_label"))
    for name, how in candidates:
        fp = os.path.join(figure_dir, name)
        if os.path.exists(fp):
            return fp, how
    # 保底：按图注前 12 个可用字找
    if model:
        cap = ""
        for coll in ("figures", "tables"):
            for it in model.get(coll) or []:
                if it.get("label") == lab:
                    cap = it.get("caption") or ""
        slug = re.sub(r"[^\w\u4e00-\u9fff]+", "", cap)[:12]
        if slug:
            for ext in (".png", ".jpg", ".jpeg"):
                fp = os.path.join(figure_dir, slug + ext)
                if os.path.exists(fp):
                    return fp, "caption_slug"
    # 外部目录里没有这张：退到 paper_extract 从 PDF 本体裁下来的那张，而不是直接放弃
    got = _model_image(model, lab)
    if got:
        return got, "pdf_crop"
    return None, "not_found"


def _model_image(model, lab):
    """paper_model 里这张图裁好的绝对路径（paper_extract.crop_from_pdf 写的）。"""
    if not model:
        return None
    for coll in ("figures", "tables"):
        for it in model.get(coll) or []:
            if it.get("label") != lab:
                continue
            name = it.get("image")
            if not name:
                return None
            d = it.get("image_dir")
            if d and os.path.isabs(d):
                p = os.path.join(d, os.path.basename(name))
            else:
                base = (model.get("source") or {}).get("path") or ""
                p = os.path.join(os.path.dirname(os.path.abspath(base)), name) if base \
                    else os.path.abspath(name)
            return p if os.path.exists(p) else None
    return None


def short_label(lab):
    """图2 / 表1 —— 证据卡和页面上的短名（章节定位不给短名）。"""
    fam = locator_family(lab)
    if fam in ("figure", "table", "equation"):
        return str(lab)
    return ""


def figure_facts(model, lab):
    """(caption, page, kind) for one locator, straight out of the paper model."""
    if not model:
        return "", None, locator_family(lab)
    for coll, kind in (("figures", "figure"), ("tables", "table")):
        for it in model.get(coll) or []:
            if it.get("label") == lab:
                return (it.get("caption") or "").strip(), it.get("page"), kind
    return "", None, locator_family(lab)


def place_picture(slide, img, x, y, avail_w, avail_h):
    """Fit an image into a box, preserving aspect; returns (area_in2, w, h)."""
    from PIL import Image
    with Image.open(img) as im:
        iw, ih = im.size
    if not iw or not ih:
        return 0.0, 0.0, 0.0
    scale = min(avail_w / iw, avail_h / ih)
    w, h = iw * scale, ih * scale
    slide.shapes.add_picture(img, emu(x), emu(y), emu(w), emu(h))
    return round(w * h, 2), w, h


def table_facts(model, lab):
    """(rows, caption, page) for a table locator; rows may be empty."""
    if not model:
        return [], "", None
    for t in model.get("tables") or []:
        if t.get("label") == lab:
            rows = [[str(c) for c in (r.get("cells") or [])] for r in (t.get("rows") or [])]
            rows = [r for r in rows if any(c.strip() for c in r)]
            return rows, (t.get("caption") or "").strip(), t.get("page")
    return [], "", None


def layout_notes_anchors(layout, model):
    """Real (locator, page) pairs cited by one slide, in first-seen order."""
    anchors, seen = [], set()
    for b in layout.get("bullets") or []:
        ev = (b.get("evidence") if isinstance(b, dict) else None) or []
        if isinstance(ev, dict):
            ev = [ev]
        for e in ev:
            if not isinstance(e, dict):
                continue
            lab = C.norm(e.get("label"))
            if not lab:
                continue
            page = C.locator_page(model, lab, e.get("quote"))
            key = (lab, str(page))
            if key not in seen:
                seen.add(key)
                anchors.append({"label": lab, "page": page})
    if not anchors and model and layout.get("role") == "title":
        secs = [sec for sec in model.get("sections") or []
                if isinstance(sec, dict) and sec.get("id")]
        ordered = ([s for s in secs if str(s.get("title") or "").strip().lower() != "front"]
                   + [s for s in secs if str(s.get("title") or "").strip().lower() == "front"])
        for sec in ordered:
            anchors.append({"label": sec.get("id"),
                            "page": sec.get("page") or C.locator_page(model, sec.get("id"))})
            break
    return anchors


def fallback_notes_for(layout, model):
    """Notes for a plan slide that arrived without notes: anchored, not echo."""
    return C.fallback_notes(layout.get("role"), layout_notes_anchors(layout, model),
                            title=(layout.get("role") == "title"))


def _col_weights(rows, n_cols):
    """Column widths proportional to the longest cell in each column."""
    w = []
    for c in range(n_cols):
        longest = max([C.cjk_len(r[c]) for r in rows if c < len(r)] or [1])
        w.append(max(1.0, min(6.0, longest)))
    total = sum(w) or 1.0
    return [x / total for x in w]


def plan_table(rows, avail_w, avail_h, font_path=None, min_pt=8.0, max_pt=13.0):
    """量一张表：列宽、字号、能排几行、总高。不画任何东西。

    宽度按每列最长单元格加权分配；行高按**真实字体度量**折行估算；放不下就逐级
    降字号，降到 `min_pt` 仍放不下时**只排放得下的行**并把 `degraded=True`
    交出去 —— 绝不把 30 行硬塞到看不清。
    """
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if not rows:
        return {"rendered": False, "reason": "no_rows"}
    n_cols = max(len(r) for r in rows)
    rows = [r + [""] * (n_cols - len(r)) for r in rows]
    weights = _col_weights(rows, n_cols)
    col_w = [round(avail_w * w, 3) for w in weights]
    col_w[-1] = round(avail_w - sum(col_w[:-1]), 3)

    def height_for(pt, upto):
        total = 0.0
        for r in rows[:upto]:
            h = 0.0
            for c, cell in enumerate(r):
                h = max(h, LM.text_height_in(cell, font_path, pt,
                                             max(0.4, col_w[c] - 0.14),
                                             line_spacing=1.05))
            total += h + 0.10        # cell margins
        return total

    pt = None
    shown = len(rows)
    # 正文级字号起步（13pt），放不下才逐级降；表头比正文大 1.5pt
    for cand in [x / 2.0 for x in range(int(max_pt * 2), int(min_pt * 2) - 1, -1)]:
        if height_for(cand, len(rows)) <= avail_h:
            pt = cand
            break
    if pt is None:
        # 降到底也放不下：保住表头 + 能放的行，如实标降级
        pt = min_pt
        shown = 1
        while shown < len(rows) and height_for(pt, shown + 1) <= avail_h:
            shown += 1
        if shown < 2:
            return {"rendered": False, "reason": "rows_too_tall",
                    "rows_total": len(rows), "cols": n_cols}

    # 行高下限 0.5in：三行的小表不该缩成一张邮票贴在页角，读起来要像一页表
    h_total = min(avail_h, max(height_for(pt, shown) + 0.02, shown * 0.50))
    return {"rendered": True, "rows": rows, "rows_total": len(rows), "rows_shown": shown,
            "cols": n_cols, "pt": pt, "col_w": col_w, "h_in": round(h_total, 3),
            "w_in": round(avail_w, 2),
            "degraded": shown < len(rows) or pt <= min_pt,
            "reason": "" if shown == len(rows) else "rows_truncated"}


def draw_native_table(slide, rows, x, y, avail_w, avail_h, font_latin, font_cjk,
                      font_path=None, min_pt=8.0, max_pt=13.0,
                      accent=(0x1F, 0x4E, 0x79)):
    """Render `rows` as a real PowerPoint table. Returns a report dict.

    真表而不是贴图：单元格可编辑、评审能在 PowerPoint 里改；表头加粗、隔行浅底。
    几何全部来自 `plan_table()`（真实字体度量），这里只负责画。
    """
    rep = plan_table(rows, avail_w, avail_h, font_path=font_path,
                     min_pt=min_pt, max_pt=max_pt)
    if not rep.get("rendered"):
        return rep
    rows, n_cols, pt = rep["rows"], rep["cols"], rep["pt"]
    shown, col_w, h_total = rep["rows_shown"], rep["col_w"], rep["h_in"]
    shape = slide.shapes.add_table(shown, n_cols, emu(x), emu(y),
                                   emu(avail_w), emu(h_total))
    tbl = shape.table
    for c, w in enumerate(col_w):
        tbl.columns[c].width = emu(w)
    # 行高按内容比例分（PowerPoint 会自动撑开，这里给的是下限）
    per_row = h_total / max(1, shown)
    for r in range(shown):
        tbl.rows[r].height = emu(per_row)
    for r in range(shown):
        for c in range(n_cols):
            cell = tbl.cell(r, c)
            cell.margin_left = emu(0.06)
            cell.margin_right = emu(0.06)
            cell.margin_top = emu(0.02)
            cell.margin_bottom = emu(0.02)
            tf = cell.text_frame
            tf.word_wrap = True
            tf.clear()
            p = tf.paragraphs[0]
            run = p.add_run()
            run.text = rows[r][c]
            is_head = (r == 0)
            set_font(run, font_latin, (pt + 1.5) if is_head else pt, bold=is_head,
                     color=(0xFF, 0xFF, 0xFF) if is_head else (0x22, 0x22, 0x22))
            set_cjk_font(run, font_cjk)
            try:
                from pptx.dml.color import RGBColor
                cell.fill.solid()
                cell.fill.fore_color.rgb = (
                    RGBColor(*accent) if is_head else
                    RGBColor(0xF4, 0xF7, 0xFA) if r % 2 == 0 else
                    RGBColor(0xFF, 0xFF, 0xFF))
            except Exception:
                pass
    out = {k: v for k, v in rep.items() if k != "rows"}
    return out


def placeholder_by_idx(layout, idx):
    for ph in layout.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def fill_title(slide, text, size_pt, font_latin, font_cjk, color, box):
    """Put the claim in the layout's title placeholder when there is one."""
    from pptx.util import Emu
    ph = None
    try:
        ph = slide.shapes.title
    except Exception:
        ph = None
    if ph is not None:
        ph.left, ph.top, ph.width, ph.height = (Emu(emu(box[0])), Emu(emu(box[1])),
                                                Emu(emu(box[2])), Emu(emu(box[3])))
        tf = ph.text_frame
    else:
        tf = slide.shapes.add_textbox(emu(box[0]), emu(box[1]),
                                     emu(box[2]), emu(box[3])).text_frame
    kill_autofit(tf)
    tf.clear()
    p = tf.paragraphs[0]
    no_bullet(p)
    r = p.add_run()
    r.text = text
    set_font(r, font_latin, size_pt, bold=True, color=color)
    set_cjk_font(r, font_cjk)
    return tf


def bullets_text_frame(slide, box, plan_bullets, font_latin, font_cjk, size_pt,
                       text_color, accent, disp=None):
    disp = disp or {}
    from pptx.util import Emu, Pt
    tf = slide.shapes.add_textbox(emu(box[0]), emu(box[1]),
                                  emu(box[2]), emu(box[3])).text_frame
    kill_autofit(tf)
    tf.clear()
    first = True
    for b in plan_bullets:
        text = C.norm(b.get("text") if isinstance(b, dict) else b)
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        set_bullet_char(p)
        p.space_after = Pt(8)
        p.line_spacing = 1.15
        r = p.add_run()
        r.text = text
        set_font(r, font_latin, size_pt, color=text_color)
        set_cjk_font(r, font_cjk)
        # visible locator marker: the audience must be able to find the source
        labels = sorted({e.get("label") for e in
                         ((b.get("evidence") if isinstance(b, dict) else None) or [])
                         if isinstance(e, dict) and e.get("label")})
        if labels:
            mr = p.add_run()
            mr.text = "〔" + "·".join(disp.get(l, l) for l in labels) + "〕"
            set_font(mr, font_latin, max(10, size_pt - 6), color=accent)
            set_cjk_font(mr, font_cjk)
    return tf


def _placeholder_of(slide, ptypes=(), idxs=()):
    """First placeholder on `slide` whose idx/type matches; None when absent."""
    try:
        from pptx.enum.shapes import PP_PLACEHOLDER
    except Exception:
        PP_PLACEHOLDER = None
    for ph in list(getattr(slide, "placeholders", []) or []):
        try:
            pf = ph.placeholder_format
            if pf.idx in idxs:
                return ph
            if PP_PLACEHOLDER is not None and pf.type in ptypes:
                return ph
        except Exception:
            continue
    return None


def _fit_text_into_shape(shape, text, font_path, font_latin, font_cjk, min_pt, max_pt,
                         bold=False, color=None, bullet=False):
    """Replace a placeholder's text in place, fitting the font to ITS existing box."""
    w_in = max(0.3, shape.width / EMU_IN - 0.2)
    h_in = max(0.2, shape.height / EMU_IN - 0.1)
    size = LM.fit_font_size(text, font_path, w_in, h_in,
                            min_pt=min_pt, max_pt=max_pt) or min_pt
    tf = shape.text_frame
    kill_autofit(tf)
    tf.clear()
    p = tf.paragraphs[0]
    if not bullet:
        no_bullet(p)
    r = p.add_run()
    r.text = text
    set_font(r, font_latin, size, bold=bold, color=color)
    set_cjk_font(r, font_cjk)
    return size


def _marker_for(b, disp):
    labels = sorted({e.get("label") for e in
                     ((b.get("evidence") if isinstance(b, dict) else None) or [])
                     if isinstance(e, dict) and e.get("label")})
    if not labels:
        return ""
    return "〔" + "·".join(disp.get(l, l) for l in labels) + "〕"


def _fill_bullets_into_shape(shape, bullets, font_path, font_latin, font_cjk,
                             min_pt, max_pt, text_color, accent, disp):
    """Write bullets (with visible locator markers) into an existing placeholder."""
    from pptx.util import Pt
    disp = disp or {}
    bullet_txt = "\n".join(
        C.norm(b.get("text") if isinstance(b, dict) else b) + _marker_for(b, disp)
        for b in bullets)
    w_in = max(0.3, shape.width / EMU_IN - 0.2)
    h_in = max(0.2, shape.height / EMU_IN - 0.1)
    size = LM.fit_font_size(bullet_txt, font_path, w_in, h_in,
                            min_pt=min_pt, max_pt=max_pt) or min_pt
    tf = shape.text_frame
    kill_autofit(tf)
    tf.clear()
    for bi, b in enumerate(bullets):
        text = C.norm(b.get("text") if isinstance(b, dict) else b)
        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        p.line_spacing = 1.15
        r = p.add_run()
        r.text = text
        set_font(r, font_latin, size, color=text_color)
        set_cjk_font(r, font_cjk)
        labels = sorted({e.get("label") for e in
                         ((b.get("evidence") if isinstance(b, dict) else None) or [])
                         if isinstance(e, dict) and e.get("label")})
        if labels:
            mr = p.add_run()
            mr.text = "〔" + "·".join(disp.get(l, l) for l in labels) + "〕"
            set_font(mr, font_latin, max(10, size - 6), color=accent)
            set_cjk_font(mr, font_cjk)
    need = LM.text_height_in(bullet_txt, font_path, size, w_in, 1.15)
    return size, need


def _place_image_in_slide(slide, img, body_ph, body_geom, need):
    """Insert a figure without moving template placeholders.

    Order: existing PICTURE placeholder → free space below the measured body text
    inside the body placeholder (top-anchored only).  If neither is safe, the
    image is not placed and the caller records that honestly.
    """
    try:
        from pptx.enum.shapes import PP_PLACEHOLDER
    except Exception:
        PP_PLACEHOLDER = None
    if PP_PLACEHOLDER is not None:
        pph = _placeholder_of(slide, (PP_PLACEHOLDER.PICTURE,), ())
        if pph is not None:
            try:
                area, _, _ = place_picture(slide, img, pph.left / EMU_IN,
                                           pph.top / EMU_IN, pph.width / EMU_IN,
                                           pph.height / EMU_IN)
                try:
                    pph._element.getparent().remove(pph._element)
                except Exception:
                    pass
                return True, "starting_deck_placeholder", area
            except Exception:
                pass
    if body_ph is not None and body_geom is not None:
        anchor = None
        try:
            anchor = body_ph.text_frame.vertical_anchor
        except Exception:
            anchor = None
        top_anchored = anchor is None or str(anchor).upper().endswith("TOP")
        free_h = (body_geom[3] - 0.1) - need - 0.12
        if top_anchored and free_h >= 0.8:
            try:
                area, _, _ = place_picture(
                    slide, img, body_geom[0] + 0.1,
                    body_geom[1] + 0.1 + need + 0.12,
                    body_geom[2] - 0.2, free_h)
                return True, "starting_deck_below_body", area
            except Exception:
                pass
    return False, "starting_deck_no_space", 0.0


def _place_table_in_slide(slide, rows, body_ph, body_geom, need,
                          font_latin, font_cjk, font_path, accent):
    """Insert a native pptx table into a TABLE placeholder or below body text."""
    try:
        from pptx.enum.shapes import PP_PLACEHOLDER
    except Exception:
        PP_PLACEHOLDER = None
    trep = None
    if PP_PLACEHOLDER is not None:
        tph = _placeholder_of(slide, (PP_PLACEHOLDER.TABLE,), ())
        if tph is not None:
            try:
                trep = draw_native_table(
                    slide, rows, tph.left / EMU_IN, tph.top / EMU_IN,
                    tph.width / EMU_IN, tph.height / EMU_IN,
                    font_latin, font_cjk, font_path=font_path, accent=accent)
                if trep.get("rendered"):
                    try:
                        tph._element.getparent().remove(tph._element)
                    except Exception:
                        pass
                    return trep, "starting_deck_table_placeholder"
            except Exception:
                trep = None
    if body_ph is not None and body_geom is not None:
        anchor = None
        try:
            anchor = body_ph.text_frame.vertical_anchor
        except Exception:
            anchor = None
        top_anchored = anchor is None or str(anchor).upper().endswith("TOP")
        free_h = (body_geom[3] - 0.1) - need - 0.12
        if top_anchored and free_h >= 1.2:
            try:
                trep = draw_native_table(
                    slide, rows, body_geom[0] + 0.1,
                    body_geom[1] + 0.1 + need + 0.12,
                    body_geom[2] - 0.2, free_h,
                    font_latin, font_cjk, font_path=font_path, accent=accent)
                if trep.get("rendered"):
                    return trep, "starting_deck_below_body"
            except Exception:
                trep = None
    return None, "starting_deck_no_space"


def edit_existing_slide(slide, layout, idx, ctx):
    """Fill one existing starting-deck slide in place.  Returns (track, page_log)."""
    from pptx.enum.shapes import PP_PLACEHOLDER, MSO_SHAPE_TYPE
    model = ctx["model"]
    args = ctx["args"]
    disp = ctx["disp"]
    kind_map = ctx["kind_map"]
    W, H = ctx["W"], ctx["H"]
    accent, muted, text_color = ctx["accent"], ctx["muted"], ctx["text_color"]
    font_path = ctx["font_cjk_path"]
    font_latin, font_cjk = ctx["font_latin"], ctx["font_cjk"]
    lookup = ctx["lookup"]
    exc = ctx["exc"]

    n = layout.get("n")
    if n is None:
        n = idx + 1
    role = layout.get("role")
    claim = C.norm(layout.get("claim"))
    bl = layout.get("bullets") or []
    want = layout.get("layout") or ("title" if role == "title" else "title_bullets")
    track = {"slide": n, "role": role, "layout_requested": want,
             "layout_used": slide.slide_layout.name,
             "layout_match": "starting_deck_existing",
             "fonts": {}, "boxes": {}, "notes_chars": 0,
             "starting_deck_slide": idx + 1}
    page_log = {"slide": n, "role": role, "changes": []}
    labels = sorted({e.get("label") for b in bl
                     for e in ((b.get("evidence") if isinstance(b, dict) else None) or [])
                     if isinstance(e, dict) and e.get("label")})

    # ---- title placeholder (never moved/resized)
    title_ph = None
    try:
        title_ph = slide.shapes.title
    except Exception:
        title_ph = None
    if title_ph is None:
        title_ph = _placeholder_of(slide, (PP_PLACEHOLDER.TITLE,
                                           PP_PLACEHOLDER.CENTER_TITLE), (0,))
    if title_ph is not None and claim:
        before = title_ph.text_frame.text or ""
        size = _fit_text_into_shape(
            title_ph, claim, font_path, font_latin, font_cjk,
            min_pt=18 if role == "title" else 20, max_pt=34,
            bold=True, color=accent, bullet=False)
        track["fonts"]["title"] = size
        track["boxes"]["title"] = [
            round(title_ph.left / EMU_IN, 2), round(title_ph.top / EMU_IN, 2),
            round(title_ph.width / EMU_IN, 2), round(title_ph.height / EMU_IN, 2)]
        page_log["changes"].append({"kind": "title", "placeholder": True,
                                    "before": before[:160], "after": claim[:160],
                                    "font_pt": size})
    elif claim:
        box = (MARGIN, 0.40, W - 2 * MARGIN, 1.02)
        size = LM.fit_font_size(claim, font_path, box[2] - 0.2, box[3] - 0.1,
                                min_pt=20, max_pt=30) or 20
        fill_title(slide, claim, size, font_latin, font_cjk, accent, box)
        track["fonts"]["title"] = size
        track["boxes"]["title"] = list(box)
        page_log["changes"].append({"kind": "title", "placeholder": False,
                                    "after": claim[:160], "font_pt": size})

    body_ph, body_geom, need = None, None, 0.0
    if role == "title":
        sub = C.norm(layout.get("subtitle") or "")
        sub_ph = _placeholder_of(slide, (PP_PLACEHOLDER.SUBTITLE,), (1,))
        if sub_ph is not None and sub_ph is not title_ph:
            if sub:
                before = sub_ph.text_frame.text or ""
                ssize = _fit_text_into_shape(
                    sub_ph, sub, font_path, font_latin, font_cjk,
                    min_pt=12, max_pt=20, bold=False, color=muted, bullet=False)
                track["fonts"]["subtitle"] = ssize
                page_log["changes"].append({"kind": "subtitle", "placeholder": True,
                                            "before": before[:120], "after": sub[:120],
                                            "font_pt": ssize})
        elif sub:
            sbox = (MARGIN, 3.95, W - 2 * MARGIN, 0.6)
            ssize = LM.fit_font_size(sub, font_path, sbox[2] - 0.2, sbox[3] - 0.1,
                                     min_pt=12, max_pt=18) or 12
            tf = slide.shapes.add_textbox(emu(sbox[0]), emu(sbox[1]),
                                          emu(sbox[2]), emu(sbox[3])).text_frame
            kill_autofit(tf)
            tf.clear()
            p = tf.paragraphs[0]
            no_bullet(p)
            r = p.add_run()
            r.text = sub
            set_font(r, font_latin, ssize, color=muted)
            set_cjk_font(r, font_cjk)
            track["fonts"]["subtitle"] = ssize
            page_log["changes"].append({"kind": "subtitle", "placeholder": False,
                                        "after": sub[:120], "font_pt": ssize})
    elif bl:
        body_ph = _placeholder_of(slide, (PP_PLACEHOLDER.BODY,
                                          PP_PLACEHOLDER.OBJECT,
                                          PP_PLACEHOLDER.VERTICAL_BODY), (1,))
        if body_ph is title_ph:
            body_ph = None
        if body_ph is not None:
            before = body_ph.text_frame.text or ""
            bsize, need = _fill_bullets_into_shape(
                body_ph, bl, font_path, font_latin, font_cjk,
                min_pt=max(10.0, min(args.min_body, 14.0)), max_pt=args.max_body,
                text_color=text_color, accent=accent, disp=disp)
            body_geom = (body_ph.left / EMU_IN, body_ph.top / EMU_IN,
                         body_ph.width / EMU_IN, body_ph.height / EMU_IN)
            track["fonts"]["body"] = bsize
            track["boxes"]["body"] = [round(v, 2) for v in body_geom]
            page_log["changes"].append({
                "kind": "bullets", "placeholder": True, "before": before[:200],
                "bullets": len(bl), "font_pt": bsize,
                "after": " | ".join(C.norm(b.get("text")) for b in bl)[:200]})
        else:
            bbox = (MARGIN, 1.55, W - 2 * MARGIN, H - 1.55 - FOOTER_H - 0.35)
            bullet_txt = "\n".join(
                C.norm(b.get("text") if isinstance(b, dict) else b) + _marker_for(b, disp)
                for b in bl)
            bsize = LM.fit_font_size(
                bullet_txt, font_path, bbox[2] - 0.3, bbox[3] - 0.1,
                min_pt=max(10.0, min(args.min_body, 14.0)),
                max_pt=args.max_body) or args.min_body
            need = LM.text_height_in(bullet_txt, font_path, bsize, bbox[2] - 0.3,
                                     1.15, space_after_pt=6.0, n_paragraphs=len(bl))
            bbox = (bbox[0], bbox[1], bbox[2], round(min(bbox[3], need + 0.2), 3))
            bullets_text_frame(slide, bbox, bl, font_latin, font_cjk, bsize,
                               text_color, accent, disp)
            body_geom = tuple(bbox)
            track["fonts"]["body"] = bsize
            track["boxes"]["body"] = list(bbox)
            page_log["changes"].append({"kind": "bullets", "placeholder": False,
                                        "bullets": len(bl), "font_pt": bsize})

    # ---- figures / tables already on the slide, in a placeholder, or below text
    has_pic = has_tbl = False
    for sh in slide.shapes:
        try:
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                has_pic = True
            if getattr(sh, "has_table", False):
                has_tbl = True
        except Exception:
            pass
    fig_done = tbl_done = False
    for lab in labels:
        kind = kind_map.get(lab) or locator_family(lab)
        fam = locator_family(lab, kind_map.get(lab))
        rec = {"slide": n, "locator": lab, "kind": kind}
        if fam in ("section", "equation"):
            rec.update({"image": None,
                        "how": "section_none" if fam == "section" else "text_only",
                        "shown": False})
            lookup.append(rec)
            continue
        if fam == "figure":
            if has_pic and not fig_done:
                fig_done = True
                rec.update({"image": "starting_deck_existing",
                            "how": "starting_deck_existing", "shown": True})
                lookup.append(rec)
                page_log["changes"].append({"kind": "figure", "label": lab,
                                            "how": "starting_deck_existing",
                                            "shown": True})
                continue
            img, how = find_source_image(args.figure_dir, kind_map.get(lab), lab, model)
            if img and not fig_done:
                placed, how_used, area = _place_image_in_slide(
                    slide, img, body_ph, body_geom, need)
                if placed:
                    fig_done = True
                    track["figure_embedded"] = True
                    track["figure_area_in2"] = area
                    track["figure_image"] = os.path.basename(img)
                    track["figure_how"] = how_used
                    track["figure_locator"] = lab
                    fcap, fpage, _ = figure_facts(model, lab)
                    if fpage:
                        track["figure_page"] = fpage
                        track["figure_caption"] = fcap
                    rec.update({"image": os.path.basename(img),
                                "how": how_used, "shown": True})
                    lookup.append(rec)
                    page_log["changes"].append({"kind": "figure", "label": lab,
                                                "how": how_used, "shown": True,
                                                "area_in2": area})
                    continue
            rec.update({"image": os.path.basename(img) if img else None,
                        "how": "starting_deck_no_space" if img else how,
                        "shown": False})
            lookup.append(rec)
            page_log["changes"].append({"kind": "figure", "label": lab,
                                        "how": rec["how"], "shown": False})
        elif fam == "table":
            rows, tcap, tpage = table_facts(model, lab)
            if has_tbl and not tbl_done:
                tbl_done = True
                rec.update({"image": "starting_deck_existing",
                            "how": "starting_deck_existing", "shown": True})
                lookup.append(rec)
                page_log["changes"].append({"kind": "table", "label": lab,
                                            "how": "starting_deck_existing",
                                            "shown": True})
                continue
            trep = None
            how_used = None
            if rows and len(rows) >= 2 and not tbl_done:
                trep, how_used = _place_table_in_slide(
                    slide, rows, body_ph, body_geom, need,
                    font_latin, font_cjk, font_path, accent)
            if trep is not None and trep.get("rendered"):
                tbl_done = True
                track["table_rendered"] = True
                track["table_rows_shown"] = trep.get("rows_shown")
                track["table_rows_total"] = trep.get("rows_total")
                track["table_cols"] = trep.get("cols")
                track["table_pt"] = trep.get("pt")
                track["table_degraded"] = bool(trep.get("degraded"))
                track["figure_locator"] = lab
                if tpage:
                    track["figure_page"] = tpage
                    track["figure_caption"] = tcap
                rec.update({"image": "native_table", "how": "native_table",
                            "shown": True, "rows_shown": trep.get("rows_shown")})
                lookup.append(rec)
                page_log["changes"].append({"kind": "table", "label": lab,
                                            "how": "native_table", "shown": True})
                continue
            img, how = find_source_image(args.figure_dir, kind_map.get(lab), lab, model)
            if img and not tbl_done:
                placed, how_img, area = _place_image_in_slide(
                    slide, img, body_ph, body_geom, need)
                if placed:
                    tbl_done = True
                    track["figure_embedded"] = True
                    track["figure_area_in2"] = area
                    track["figure_image"] = os.path.basename(img)
                    track["figure_how"] = how_img
                    track["figure_locator"] = lab
                    if tpage:
                        track["figure_page"] = tpage
                        track["figure_caption"] = tcap
                    rec.update({"image": os.path.basename(img),
                                "how": how_img, "shown": True})
                    lookup.append(rec)
                    page_log["changes"].append({"kind": "table", "label": lab,
                                                "how": how_img, "shown": True})
                    continue
            rec.update({"image": os.path.basename(img) if img else None,
                        "how": "starting_deck_no_space" if img else how,
                        "shown": False})
            lookup.append(rec)
            page_log["changes"].append({"kind": "table", "label": lab,
                                        "how": rec["how"], "shown": False})

    # ---- page number: keep an existing SLIDE_NUMBER placeholder, else add one
    pn = str(n)
    has_page = False
    snp = _placeholder_of(slide, (PP_PLACEHOLDER.SLIDE_NUMBER,), ())
    if snp is not None:
        try:
            snp.text_frame.text = pn
            has_page = True
        except Exception:
            pass
    if not has_page:
        for sh in slide.shapes:
            if getattr(sh, "has_text_frame", False) and (sh.text_frame.text or "").strip() == pn:
                has_page = True
                break
    if not has_page:
        pbox = (W - MARGIN - 0.75, H - FOOTER_H - 0.05, 0.75, 0.3)
        tfp = slide.shapes.add_textbox(emu(pbox[0]), emu(pbox[1]),
                                       emu(pbox[2]), emu(pbox[3])).text_frame
        kill_autofit(tfp)
        tfp.clear()
        pp = tfp.paragraphs[0]
        no_bullet(pp)
        pp.alignment = 2
        rp = pp.add_run()
        rp.text = pn
        set_font(rp, font_latin, 10, color=muted)
        set_cjk_font(rp, font_cjk)
        track["boxes"]["page_number"] = pbox

    # ---- notes: plan text wins; an omitted note gets an anchored fallback
    notes = C.norm(layout.get("notes"))
    if notes:
        track["notes_source"] = "plan"
    else:
        notes = C.norm(fallback_notes_for(layout, ctx.get("model")))
        track["notes_source"] = "fallback_locator_page"
    if notes:
        try:
            before_n = slide.notes_slide.notes_text_frame.text or ""
        except Exception:
            before_n = ""
        slide.notes_slide.notes_text_frame.text = notes
        track["notes_chars"] = round(C.cjk_len(notes), 1)
        page_log["changes"].append({"kind": "notes", "before": before_n[:120],
                                    "after": notes[:120],
                                    "source": track.get("notes_source")})
    track["evidence_card_labels"] = labels
    return track, page_log


def fill_existing_deck(prs, plan, ctx):
    """Edit every plan slide on the starting deck in place (no add/remove pages)."""
    plan_slides = plan.get("slides") or []
    deck_slides = list(prs.slides)
    slides_report, edited = [], []
    surplus = [{"page": i + 1,
                "reason": "starting_deck_has_more_pages_than_plan",
                "impact": "kept untouched; output page count exceeds the plan"}
               for i in range(len(plan_slides), len(deck_slides))]
    unmatched = []
    for i, sl in enumerate(plan_slides):
        if i >= len(deck_slides):
            unmatched.append({"slide": sl.get("n"), "slide_id": sl.get("id"),
                              "reason": "starting_deck_has_no_such_page",
                              "impact": "plan slide not placed; starting deck page "
                                        "count preserved"})
            continue
        track, page_log = edit_existing_slide(deck_slides[i], sl, i, ctx)
        slides_report.append(track)
        edited.append(page_log)
    return slides_report, unmatched, surplus, edited


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default=None)
    ap.add_argument("--case", default=None,
                    help="case.json used for template/starting-deck discovery")
    ap.add_argument("--starting-deck", dest="starting_deck", default=None,
                    help="optional starting deck: edit it in place, preserving "
                         "layout and page count")
    ap.add_argument("--workorder-report", dest="workorder_report", default=None,
                    help="workorder_run.py report; executable overrides are applied "
                         "to the plan before building")
    ap.add_argument("--paper-model", default=None)
    ap.add_argument("--figure-dir", default=None,
                    help="optional directory holding 图1.png / fig1.png etc.")
    ap.add_argument("--font", default=None)
    ap.add_argument("--min-body", type=float, default=14.0)
    ap.add_argument("--max-body", type=float, default=20.0)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    from pptx import Presentation
    from pptx.util import Pt

    plan, err = C.read_json(args.plan)
    if plan is None:
        C.die(f"plan_unreadable: {err}")
    model = None
    if args.paper_model:
        model, merr = C.read_json(args.paper_model)
        if model is None:
            C.die(f"paper_model_unreadable: {merr}")

    font_cjk_path, font_src = C.find_font(prefer_cjk=True, override=args.font)
    font_latin_path, _ = C.find_font(prefer_cjk=False, override=None)
    font_cjk = os.path.splitext(os.path.basename(font_cjk_path))[0] if font_cjk_path else "Arial"
    font_latin = os.path.splitext(os.path.basename(font_latin_path))[0] if font_latin_path else "Arial"
    # PowerPoint family names differ from file names for the Office fonts
    if font_cjk.lower().startswith("simhei"):
        font_cjk = "SimHei"
    elif font_cjk.lower().startswith("msyh"):
        font_cjk = "Microsoft YaHei"
    elif font_cjk.lower().startswith("simsun"):
        font_cjk = "SimSun"
    if font_latin.lower().startswith("arial"):
        font_latin = "Arial"
    elif font_latin.lower().startswith("calibri"):
        font_latin = "Calibri"

    # ---- template / starting-deck discovery (no --template required)
    case_obj, case_path_used = None, None
    if args.case and os.path.exists(args.case):
        case_obj, _ = C.read_json(args.case)
        case_path_used = args.case
    elif os.path.isfile("/input/case.json"):
        case_obj, _ = C.read_json("/input/case.json")
        case_path_used = "/input/case.json"

    tpl_path, tpl_source = C.discover_template(
        args.template, plan=plan, case=case_obj, case_path=case_path_used,
        plan_path=args.plan)
    start_path, start_source = C.discover_starting_deck(
        args.starting_deck, plan=plan, case=case_obj, case_path=case_path_used,
        plan_path=args.plan)

    exc = []
    workorder_info = {"report": os.path.basename(args.workorder_report)
                      if args.workorder_report else None,
                      "applied": [], "unresolved": 0, "status": None}
    if args.workorder_report:
        if os.path.exists(args.workorder_report):
            wrep, werr = C.read_json(args.workorder_report)
            if isinstance(wrep, dict):
                applied, unresolved = C.apply_workorder(plan, wrep)
                C.write_json(args.workorder_report, wrep)
                workorder_info.update({"applied": applied,
                                       "unresolved": len(unresolved),
                                       "status": wrep.get("status")})
            else:
                exc.append({"item": "workorder_report", "reason": str(werr),
                            "impact": "workorder overrides not applied"})
        else:
            exc.append({"item": "workorder_report_missing",
                        "reason": args.workorder_report,
                        "impact": "workorder overrides not applied"})
    template_used = None
    tpl_prs = None
    if tpl_path and os.path.exists(tpl_path):
        try:
            tpl_prs = Presentation(tpl_path)
            template_used = tpl_path
        except Exception as e:
            exc.append({"item": "template_open", "reason": f"{type(e).__name__}: {e}",
                        "impact": "fell back to the built-in 16:9 layout; template "
                                  "inheritance is NOT claimed"})
    elif tpl_path:
        exc.append({"item": "template_missing", "reason": tpl_path,
                    "impact": "built-in layout used; do not claim template compliance"})

    starting_info = {
        "requested": bool(start_path), "source": start_source,
        "path": os.path.basename(start_path) if start_path else None,
        "used": False, "pages": None,
        "plan_pages": len(plan.get("slides") or []),
        "mode": None, "error": None,
        "unmatched_plan_slides": [], "surplus_deck_pages": [], "edited": [],
    }
    start_prs = None
    if start_path:
        if os.path.exists(start_path):
            try:
                start_prs = Presentation(start_path)
                if len(start_prs.slides) == 0:
                    raise ValueError("starting deck has 0 slides")
                starting_info.update({"used": True, "pages": len(start_prs.slides),
                                      "mode": "in_place"})
            except Exception as e:
                start_prs = None
                starting_info["error"] = f"{type(e).__name__}: {e}"
                exc.append({"item": "starting_deck_open", "reason": starting_info["error"],
                            "impact": "fell back to the normal build path; starting deck "
                                      "layout/page count NOT preserved"})
        else:
            starting_info["error"] = "not_found"
            exc.append({"item": "starting_deck_missing", "reason": start_path,
                        "impact": "normal build path used; no starting deck to edit"})

    if start_prs is not None:
        prs = start_prs
    elif tpl_prs is not None:
        prs = tpl_prs
    else:
        prs = Presentation()
    if not template_used and start_prs is None:
        prs.slide_width, prs.slide_height = emu(DEFAULT_W), emu(DEFAULT_H)
    W = prs.slide_width / EMU_IN
    H = prs.slide_height / EMU_IN

    colors = theme_colors(prs)
    accent, muted = colors["accent1"], colors["muted"]
    text_color = colors["text"]
    disp = make_display_labels(plan, model)
    kind_map, snippet_map, kind_of_figure = {}, {}, {}
    if model:
        for f in model.get("figures", []):
            kind_of_figure[f["label"]] = f.get("kind")
    for sl in plan.get("slides", []):
        for b in (sl.get("bullets") or []):
            for e in ((b.get("evidence") if isinstance(b, dict) else None) or []):
                if isinstance(e, dict) and e.get("label"):
                    kind_map.setdefault(e["label"], e.get("kind"))
                    if e.get("kind") == "section":
                        snippet_map.setdefault(e["label"], C.norm(e.get("quote")))

    fig_index = {}
    if model:
        fig_index = {(f["kind"], f["number"]): f for f in model.get("figures", [])}
        for t in model.get("tables", []):
            fig_index[("table", t["number"])] = t

    slides_report = []
    #: 逐条记「卡片写的出处 ↔ 实际嵌进去的图」。这是本轮新加的账本：
    #: 证据卡片贴错图曾经能被所有自动闸门放行（卡片文字自己是对的），
    #: 只有把这两件事**分别**记下来才可能对账。
    lookup: list = []
    edited_log = []
    if starting_info["used"]:
        ctx = {"model": model, "args": args, "disp": disp, "kind_map": kind_map,
               "snippet_map": snippet_map, "kind_of_figure": kind_of_figure,
               "W": W, "H": H, "accent": accent, "muted": muted,
               "text_color": text_color, "font_cjk_path": font_cjk_path,
               "font_latin": font_latin, "font_cjk": font_cjk,
               "lookup": lookup, "exc": exc}
        srep, unmatched, surplus, edited_log = fill_existing_deck(prs, plan, ctx)
        slides_report.extend(srep)
        starting_info["unmatched_plan_slides"] = unmatched
        starting_info["surplus_deck_pages"] = surplus
        starting_info["edited"] = edited_log

    # normal build path (skipped when a starting deck was edited in place)
    for layout in ([] if starting_info["used"] else plan.get("slides", [])):
        want = layout.get("layout") or ("title" if layout.get("role") == "title"
                                        else "title_bullets")
        lay, how = pick_layout(prs, want)
        slide = prs.slides.add_slide(lay)

        claim = C.norm(layout.get("claim"))
        is_title = (layout.get("role") == "title")
        track = {"slide": layout.get("n"), "role": layout.get("role"),
                 "layout_requested": want, "layout_used": lay.name,
                 "layout_match": how, "fonts": {}, "boxes": {}, "notes_chars": 0}

        if is_title:
            tbox = (MARGIN, 2.05, W - 2 * MARGIN, 1.75)
            size = LM.fit_font_size(claim, font_cjk_path, tbox[2], tbox[3],
                                    min_pt=22, max_pt=36) or 22
            fill_title(slide, claim, size, font_latin, font_cjk, accent, tbox)
            track["fonts"]["title"] = size
            sub = C.norm(layout.get("subtitle") or "")
            if sub:
                sbox = (MARGIN, 3.95, W - 2 * MARGIN, 0.6)
                ssize = LM.fit_font_size(sub, font_cjk_path, sbox[2], sbox[3],
                                         min_pt=13, max_pt=18) or 13
                tf = slide.shapes.add_textbox(emu(sbox[0]), emu(sbox[1]),
                                              emu(sbox[2]), emu(sbox[3])).text_frame
                kill_autofit(tf)
                tf.clear()
                p = tf.paragraphs[0]
                no_bullet(p)
                r = p.add_run()
                r.text = sub
                set_font(r, font_latin, ssize, color=muted)
                set_cjk_font(r, font_cjk)
                track["fonts"]["subtitle"] = ssize
        else:
            tbox = (MARGIN, 0.40, W - 2 * MARGIN, 1.02)
            tsize = LM.fit_font_size(claim, font_cjk_path, tbox[2], tbox[3],
                                     min_pt=20, max_pt=30) or 20
            fill_title(slide, claim, tsize, font_latin, font_cjk, accent, tbox)
            track["boxes"]["title"] = tbox
            track["fonts"]["title"] = tsize

            bl = layout.get("bullets") or []
            labels = []
            for b in bl:
                for e in ((b.get("evidence") if isinstance(b, dict) else None) or []):
                    if isinstance(e, dict) and e.get("label"):
                        labels.append(e["label"])
            labels = sorted(set(labels))
            has_card = bool(labels)
            card_w = 3.55 if has_card else 0.0
            body_w = W - 2 * MARGIN - (card_w + 0.35 if has_card else 0.0)
            body_h = H - 0.40 - 1.02 - 0.20 - FOOTER_H - 0.50
            body_box = (MARGIN, 1.55, body_w, body_h)

            # ---- 图页：这一页挂着能贴出来的图/表时，图是主角，不是右边的小卡片。
            # 旧版每个内容页都是「要点 + 右栏证据卡」，一张图只占 3.55in 宽的卡片
            # （实测单图 7.09 in²）；这里给它一个整页版式：大图 + 图注 + 来源，
            # 要点退到右侧栏目。图上不去时**不静默** —— 返回的是 not_found，
            # 后面的证据卡会照实写「图未提供」。
            fig_pick = None
            for lab in labels:
                # 有行数据的表：排在真表里（可编辑、不糊），不该退化成一张贴图
                if locator_family(lab) == "table" and table_facts(model, lab)[0]:
                    continue
                img, how = find_source_image(args.figure_dir, kind_map.get(lab), lab, model)
                if img:
                    fig_pick = (lab, img, how)
                    break
            if fig_pick:
                flab, fimg, fhow = fig_pick
                fcap, fpage, fkind = figure_facts(model, flab)
                side_w = 4.30
                body_w = side_w
                cap_h = 0.72
                img_h = max(1.2, body_h - cap_h - 0.06)
                area, iw_in, ih_in = place_picture(
                    slide, fimg, MARGIN, 1.55, W - 2 * MARGIN - side_w - 0.38, img_h)
                body_box = (W - MARGIN - side_w, 1.62, side_w, body_h)
                track["figure_embedded"] = True
                track["figure_area_in2"] = area
                track["figure_image"] = os.path.basename(fimg)
                track["figure_how"] = fhow
                track["figure_locator"] = flab
                track["layout_used"] = "figure"
                # 图注贴在图的下面（不是塞进卡片里截断到 64 字）
                cbox = (MARGIN, 1.55 + img_h + 0.05, W - 2 * MARGIN - side_w - 0.38, cap_h)
                tfc = slide.shapes.add_textbox(emu(cbox[0]), emu(cbox[1]),
                                               emu(cbox[2]), emu(cbox[3])).text_frame
                kill_autofit(tfc)
                tfc.clear()
                pc = tfc.paragraphs[0]
                no_bullet(pc)
                rl = pc.add_run()
                rl.text = str(disp.get(flab, flab))
                set_font(rl, font_latin, 11.5, bold=True, color=accent)
                set_cjk_font(rl, font_cjk)
                if fcap:
                    rc = pc.add_run()
                    rc.text = "  " + fcap[:120]
                    set_font(rc, font_latin, 11.5, color=muted)
                    set_cjk_font(rc, font_cjk)
                # 同一页还引了别的编号/章节：必须印出来，否则「出处印在页上」的闸门查不到
                others = [l for l in labels if l != flab]
                if others:
                    po = tfc.add_paragraph()
                    no_bullet(po)
                    ro = po.add_run()
                    ro.text = "另见：" + "·".join(disp.get(l, l) for l in others)
                    set_font(ro, font_latin, 10.0, color=muted)
                    set_cjk_font(ro, font_cjk)
                if fpage:
                    track["figure_caption"] = fcap
                    track["figure_page"] = fpage
                # 图页也要进 image_lookup —— 否则"缺图要如实记账"在第 6 步之后
                # 就再也看不到这些页有没有插图了
                for lab2 in labels:
                    img2, how2 = find_source_image(args.figure_dir,
                                                   kind_map.get(lab2), lab2, model)
                    lookup.append({"slide": layout.get("n"), "locator": lab2,
                                   "kind": kind_map.get(lab2) or locator_family(lab2),
                                   "image": (os.path.basename(img2) if img2 else None),
                                   "how": how2,
                                   "shown": bool(img2) and lab2 == flab})
                # 图页不再叠证据卡：图注 + 「另见」已经承担了出处
                has_card = False
                card_w = 0.0

            # ---- 表页：这一页挂着有数据的表时，把 `tables[].rows` **排成真表**
            # （原生 pptx 表格，单元格可编辑），而不是贴一张图、更不是写「图未提供」。
            tbl_pick = None
            if not fig_pick:
                for lab in labels:
                    if locator_family(lab) != "table":
                        continue
                    rows, tcap, tpage = table_facts(model, lab)
                    if len(rows) >= 2:
                        tbl_pick = (lab, rows, tcap, tpage)
                        break
            if tbl_pick:
                tlab, trows, tcap2, tpage2 = tbl_pick
                side_w = 4.30 if bl else 0.0
                body_w = side_w if bl else (W - 2 * MARGIN)
                cap_h = 0.72
                tbl_w = W - 2 * MARGIN - (side_w + 0.38 if bl else 0.0)
                tbl_h = max(1.2, body_h - cap_h - 0.06)
                # 先量一次"表本身多高"，再决定它和表注的纵位置：小表不该顶在最上面
                # 留一大片空白，也不该把表注推到页面底部
                probe = plan_table(trows, tbl_w, tbl_h, font_path=font_cjk_path)
                probe_h = float(probe.get("h_in") or 0.0)
                table_y = 1.55 + max(0.0, (tbl_h - probe_h) / 2.0)
                trep = draw_native_table(
                    slide, trows, MARGIN, table_y, tbl_w, tbl_h,
                    font_latin, font_cjk, font_path=font_cjk_path,
                    accent=accent)
                if trep.get("rendered"):
                    if bl:
                        body_box = (W - MARGIN - side_w, 1.62, side_w, body_h)
                    track["table_rendered"] = True
                    track["table_rows_shown"] = trep.get("rows_shown")
                    track["table_rows_total"] = trep.get("rows_total")
                    track["table_cols"] = trep.get("cols")
                    track["table_pt"] = trep.get("pt")
                    track["table_degraded"] = bool(trep.get("degraded"))
                    track["layout_used"] = "table"
                    track["figure_locator"] = tlab
                    if tpage2:
                        track["figure_page"] = tpage2
                    cbox = (MARGIN, table_y + float(trep.get("h_in") or 0.0) + 0.10,
                            tbl_w, cap_h)
                    tfc = slide.shapes.add_textbox(emu(cbox[0]), emu(cbox[1]),
                                                   emu(cbox[2]), emu(cbox[3])).text_frame
                    kill_autofit(tfc)
                    tfc.clear()
                    pc = tfc.paragraphs[0]
                    no_bullet(pc)
                    rl = pc.add_run()
                    rl.text = str(disp.get(tlab, tlab))
                    set_font(rl, font_latin, 11.5, bold=True, color=accent)
                    set_cjk_font(rl, font_cjk)
                    if tcap2:
                        rc = pc.add_run()
                        rc.text = "  " + tcap2[:120]
                        set_font(rc, font_latin, 11.5, color=muted)
                        set_cjk_font(rc, font_cjk)
                    if track["table_degraded"]:
                        po = tfc.add_paragraph()
                        no_bullet(po)
                        ro = po.add_run()
                        ro.text = ("仅排出行 %d/%d（原表过高，未硬塞）"
                                   % (track["table_rows_shown"], track["table_rows_total"]))
                        set_font(ro, font_latin, 10.0, italic=True,
                                 color=(0x8A, 0x8A, 0x8A))
                        set_cjk_font(ro, font_cjk)
                    for lab2 in labels:
                        img2, how2 = find_source_image(args.figure_dir,
                                                       kind_map.get(lab2), lab2, model)
                        lookup.append({"slide": layout.get("n"), "locator": lab2,
                                       "kind": kind_map.get(lab2) or locator_family(lab2),
                                       "image": (os.path.basename(img2) if img2 else None),
                                       "how": ("native_table" if lab2 == tlab else how2),
                                       "shown": lab2 == tlab,
                                       "rows_shown": (track.get("table_rows_shown")
                                                      if lab2 == tlab else None)})
                    has_card = False
                    card_w = 0.0

            def marker_for(b):
                labels = sorted({e.get("label") for e in
                                 ((b.get("evidence") if isinstance(b, dict) else None) or [])
                                 if isinstance(e, dict) and e.get("label")})
                if not labels:
                    return ""
                return "〔" + "·".join(disp.get(l, l) for l in labels) + "〕"

            # measure with the *real* marker text, not a placeholder: the marker
            # is part of the line and an under-measured line is exactly how
            # "long sentence in a narrow box" sneaks past the gate
            bullet_txt = "\n".join(
                C.norm(b.get("text") if isinstance(b, dict) else b) + marker_for(b)
                for b in bl)
            bsize = LM.fit_font_size(bullet_txt, font_cjk_path, body_w - 0.3, body_h,
                                     min_pt=args.min_body,
                                     # 图页的要点在 4.3in 窄栏里排：字号上限压到 20pt，
                                     # 否则 24pt 的 CJK 句子会被切得更碎（断词报警变多）
                                     max_pt=min(args.max_body, 20.0) if fig_pick
                                     else args.max_body) or args.min_body
            track["fonts"]["body"] = bsize
            # centre the bullet block vertically: a three-line slide pinned to the
            # top of a 5in box reads as an unfinished deck
            need = LM.text_height_in(bullet_txt, font_cjk_path, bsize, body_w - 0.3, 1.15,
                                     space_after_pt=8.0, n_paragraphs=len(bl))
            top = body_box[1] + max(0.0, (body_h - need) / 2.0)
            body_box = (body_box[0], round(top, 3), body_box[2], round(min(body_h, need + 0.15), 3))
            track["boxes"]["body"] = body_box
            bullets_text_frame(slide, body_box, bl, font_latin, font_cjk, bsize,
                               text_color, accent, disp)

            if has_card:
                cx = W - MARGIN - card_w
                card_box = (cx, 1.55, card_w, body_h)
                track["boxes"]["evidence_card"] = card_box
                rect(slide, cx, 1.55, card_w, body_h,
                     fill=(0xF4, 0xF7, 0xFA), line=accent, radius=True)
                tf = slide.shapes.add_textbox(emu(cx + 0.16), emu(1.62),
                                              emu(card_w - 0.32),
                                              emu(body_h - 0.16)).text_frame
                kill_autofit(tf)
                tf.clear()
                head = tf.paragraphs[0]
                no_bullet(head)
                hr = head.add_run()
                hr.text = "证据定位"
                set_font(hr, font_latin, 11, bold=True, color=accent)
                set_cjk_font(hr, font_cjk)
                shown = 0
                for lab in labels:
                    if shown >= 3:
                        break
                    shown += 1
                    cap = ""
                    page = None
                    if model:
                        for f in model.get("figures", []):
                            if f["label"] == lab:
                                cap, page = f.get("caption", ""), f.get("page")
                        for t in model.get("tables", []):
                            if t["label"] == lab:
                                cap, page = t.get("caption", ""), t.get("page")
                    # For a figure/table the caption is the useful anchor. For a
                    # section the caption is just its title (already shown as
                    # "§引言"), so the *quoted sentence* is what tells the reader
                    # where the claim comes from.
                    sub = cap
                    kind = kind_map.get(lab)
                    if kind == "section":
                        sub = snippet_map.get(lab, "")
                    elif kind == "figure" and kind_of_figure.get(lab) == "schematic":
                        sub = "示意图（非实验数据）：" + cap
                    p = tf.add_paragraph()
                    no_bullet(p)
                    p.space_before = Pt(8)
                    r = p.add_run()
                    r.text = f"{disp.get(lab, lab)}" + (f"（p.{page}）" if page else "")
                    set_font(r, font_latin, 11.5, bold=True, color=text_color)
                    set_cjk_font(r, font_cjk)
                    if sub:
                        p2 = tf.add_paragraph()
                        no_bullet(p2)
                        r2 = p2.add_run()
                        r2.text = sub[:64]
                        set_font(r2, font_latin, 10, color=muted)
                        set_cjk_font(r2, font_cjk)
                    img, how = find_source_image(args.figure_dir, kind, lab, model)
                    lookup.append({"slide": layout.get("n"), "locator": lab,
                                   "kind": kind, "image": (os.path.basename(img)
                                                           if img else None),
                                   "how": how})
                    p3 = tf.add_paragraph()
                    no_bullet(p3)
                    r3 = p3.add_run()
                    if img:
                        r3.text = "原图已嵌入" if kind != "table" else "表图已嵌入"
                    elif kind == "section":
                        r3.text = "定位：章节 + 原文引用"
                    elif kind in ("figure", "table", "equation"):
                        # a real locator we could not illustrate: say exactly that,
                        # instead of the generic "图未提供" that hid a wrong image
                        r3.text = "图未提供，仅保留编号与图注"
                    else:
                        r3.text = "图未提供，仅保留编号与图注"
                    set_font(r3, font_latin, 10, italic=True,
                             color=(0x8A, 0x8A, 0x8A))
                    set_cjk_font(r3, font_cjk)
                    # 只要这一页还没贴过图，就把找到的图画上去 —— 以前写成
                    # `shown == 1`，而 shown 是按 sorted(set(labels)) 递增的序号，
                    # "S2" 永远排在 "图1" 前面，于是「章节 + 图」同页时那张真实存在的
                    # 图会被静默丢掉，卡片还写着"原图已嵌入"。
                    if img and not track.get("figure_embedded"):
                        try:
                            from PIL import Image
                            with Image.open(img) as im:
                                iw, ih = im.size
                            avail_w = card_w - 0.34
                            avail_h = body_h - 1.5
                            scale = min(avail_w / iw, avail_h / ih)
                            slide.shapes.add_picture(img, emu(cx + 0.17),
                                                     emu(1.55 + body_h - avail_h - 0.1),
                                                     emu(iw * scale), emu(ih * scale))
                            track["figure_embedded"] = True
                        except Exception as e:
                            exc.append({"item": "figure_embed", "reason": str(e),
                                        "impact": f"{lab} shown as caption only"})
                track["evidence_card_labels"] = labels

        # ---- footer + page number (template placeholders when they exist)
        short = C.norm((plan.get("deck") or {}).get("footer") or
                       (plan.get("deck") or {}).get("title") or "")[:36]
        # 图页的页脚写「来源：图 2 · p.4」—— 与页面上的图注互相印证
        if track.get("figure_locator"):
            src = str(track["figure_locator"])
            if track.get("figure_page"):
                src += " · p.%s" % track["figure_page"]
            short = "来源：" + src
        fbox = (MARGIN, H - FOOTER_H - 0.05, W - 2 * MARGIN - 0.9, 0.3)
        tf = slide.shapes.add_textbox(emu(fbox[0]), emu(fbox[1]),
                                      emu(fbox[2]), emu(fbox[3])).text_frame
        kill_autofit(tf)
        tf.clear()
        p = tf.paragraphs[0]
        no_bullet(p)
        r = p.add_run()
        r.text = short
        set_font(r, font_latin, 10, color=muted)
        set_cjk_font(r, font_cjk)
        pbox = (W - MARGIN - 0.75, H - FOOTER_H - 0.05, 0.75, 0.3)
        tfp = slide.shapes.add_textbox(emu(pbox[0]), emu(pbox[1]),
                                       emu(pbox[2]), emu(pbox[3])).text_frame
        kill_autofit(tfp)
        tfp.clear()
        pp = tfp.paragraphs[0]
        no_bullet(pp)
        pp.alignment = 2  # right
        rp = pp.add_run()
        rp.text = str(layout.get("n"))
        set_font(rp, font_latin, 10, color=muted)
        track["boxes"]["footer"] = fbox
        track["boxes"]["page_number"] = pbox
        track["footer_text"] = short

        # ---- notes: plan text wins; never copy slide text; omitted -> anchored fallback
        notes = C.norm(layout.get("notes"))
        if notes:
            track["notes_source"] = "plan"
        else:
            notes = C.norm(fallback_notes_for(layout, model))
            track["notes_source"] = "fallback_locator_page"
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
            track["notes_chars"] = round(C.cjk_len(notes), 1)

        if not track.get("evidence_card_labels"):
            track["evidence_card_labels"] = []
        slides_report.append(track)

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    prs.save(args.out)

    report = {
        "status": "ok",
        "deck": os.path.basename(args.out),
        "deck_bytes": os.path.getsize(args.out),
        "deck_sha256": C.sha256_file(args.out),
        "slides": len(slides_report),
        "canvas_in": [round(W, 3), round(H, 3)],
        "template": C.file_facts(tpl_path) if tpl_path else None,
        "template_used": bool(template_used),
        "template_source": tpl_source if tpl_path else None,
        "template_path": tpl_path,
        "starting_deck": starting_info,
        "starting_deck_used": bool(starting_info["used"]),
        "workorder": workorder_info,
        "theme": {"accent1": "#%02X%02X%02X" % accent, "source": colors["source"]},
        "fonts": {"latin_face": font_latin, "cjk_face": font_cjk,
                  "cjk_file": font_cjk_path, "found": font_src,
                  "metric_source": LM.metric_source(font_cjk_path)},
        "autofit": "disabled (MSO_AUTO_SIZE.NONE) - text is fitted by measurement",
        "per_slide": slides_report,
        "image_lookup": lookup,
        "exceptions": exc,
    }
    C.emit(report, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
