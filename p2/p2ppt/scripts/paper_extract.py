#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Turn a paper (PDF or plain text) into a machine-checkable paper model.

The model is the *only* source of truth for the later gates:
  - which figure / table / equation numbers really exist  (citation integrity)
  - which sentence each claim is grounded in              (numeric provenance)
  - whether a figure is a schematic or measured data      (schematic guard)

Nothing here writes into the deck or interprets the science; it only indexes.

Usage:
  python paper_extract.py PAPER --out paper_model.json [--json paper_model.json]
  PAPER may be .pdf / .txt / .md / .tex-ish plain text.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

SENT_END = "。！？!?；;"
HEADING_RE = re.compile(
    r"^\s*(?:第\s*)?(\d{1,2}(?:\.\d{1,2}){0,2})\s*[章节.、]?\s+?(\S.{0,60}?)\s*$")
NUM_HEADING_RE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,2})[.、]?\s*(\S.{0,60})\s*$")
FIG_CAP = re.compile(
    r"^\s*(?:图|圖|Figure|FIG\.?|Fig\.?)\s*([0-9]{1,2})\s*[.．:：、]?\s*(.*)$", re.I)
TAB_CAP = re.compile(
    r"^\s*(?:表|Table|TAB\.?)\s*([0-9]{1,2})\s*[.．:：、]?\s*(.*)$", re.I)
EQ_CAP = re.compile(
    r"^\s*(?:式|公式|Eq(?:uation)?\.?)\s*[（(]?\s*([0-9]{1,2})\s*[)）]?\s*[.．:：]?\s*(.*)$", re.I)

SECTION_WORDS = ("摘要", "Abstract", "引言", "Introduction", "绪论", "相关工作",
                 "方法", "Methods", "实验", "Experiments", "结果", "Results",
                 "讨论", "Discussion", "结论", "Conclusion", "结论与展望",
                 "参考文献", "References", "致谢", "Acknowledg", "附录", "Appendix")

SCHEMATIC_KEYS = ("示意", "流程", "方案", "机理", "原理图", "结构图", "装置图",
                  "schematic", "scheme", "workflow", "flowchart", "conceptual",
                  "diagram", "architecture", "device structure")
DATA_KEYS = ("随", "变化", "曲线", "谱", "衍射", "统计", "分布", "对比", "测量",
             "测试", "J-V", "JV", "EQE", "XRD", "SEM", "TEM", "XPS", "NMR",
             "versus", "vs.", "plot", "curve", "spectra", "spectrum", "measured",
             "distribution", "histogram", "yield", "efficiency", "performance",
             "追踪", "跟踪", "稳定性", "寿命", "衰减", "退火", "mapping",
             "tracking", "tracing", "stability", "lifetime", "degradation")


# ---------------------------------------------------------------- text sources

def load_pdf(path):
    try:
        import pymupdf as fitz
    except ImportError:  # pragma: no cover
        try:
            import fitz
        except ImportError:
            return None, "pdf_library_missing"
    try:
        doc = fitz.open(path)
    except Exception as e:  # encrypted / broken
        return None, f"pdf_open_failed: {type(e).__name__}: {e}"
    if getattr(doc, "needs_pass", False) or doc.is_encrypted:
        return None, "pdf_encrypted"
    pages = []
    empty = 0
    for page in doc:
        t = page.get_text("text") or ""
        if not t.strip():
            empty += 1
        pages.append(t)
    if not pages:
        return None, "pdf_no_pages"
    meta = {"pages": len(pages), "empty_pages": empty,
            "note": "text layer read with pymupdf; scanned pages would be empty"}
    if empty == len(pages):
        return None, "pdf_no_text_layer"   # must be OCR'd first; never invent text
    return pages, meta


def load_text(path):
    text, enc, err = C.read_text(path)
    if err:
        return None, err
    if not text.strip():
        return None, "text_empty"
    # explicit page fences win; otherwise the source has no page numbers and we
    # say so instead of inventing them.
    # (the leading newline is required: a fence on line 1 has no preceding \n,
    #  and dropping it silently shifted every page number by one)
    chunks = re.split(r"\n\s*<!--\s*page[: ]\s*(\d+)\s*-->\s*\n", "\n" + text)
    if len(chunks) > 1:
        pages, i = [], 1
        while i < len(chunks):
            pages.append(chunks[i + 1] if i + 1 < len(chunks) else "")
            i += 2
        return pages, {"pages": len(pages), "encoding": enc, "page_fenced": True}
    return [text], {"pages": 1, "encoding": enc, "page_fenced": False,
                    "note": "single logical page; page numbers are not asserted"}


# ---------------------------------------------------------------- parsing

def is_heading(line, prev_blank):
    s = line.strip()
    if not s or len(s) > 70:
        return None
    if s.endswith(("。", "，", ",", ";", "；", "：", ":")):
        return None
    if re.match(r"^(图|表|Figure|Table|Fig\.?|Tab\.?|式|Eq)", s, re.I):
        return None
    # explicit numbered heading, e.g. "2 方法" / "3.1 样品制备"
    m = NUM_HEADING_RE.match(s)
    if m and not re.search(r"\d\.\d{3}", s):
        title = m.group(2).strip().rstrip("。")
        if 1 <= len(title) <= 40 and not re.search(r"[。！？!?]", title):
            return (m.group(1), title)
    # bare section word on its own line
    for w in SECTION_WORDS:
        if s == w or s.startswith(w + "：") or s.startswith(w + ":"):
            return (None, s.rstrip("：:"))
    return None


def split_sentences(text):
    out, buf = [], ""
    for ch in text:
        buf += ch
        if ch in SENT_END:
            if buf.strip():
                out.append(buf.strip())
            buf = ""
    if buf.strip():
        out.append(buf.strip())
    return out


def classify_figure(caption, context):
    """Caption wins; the surrounding body text only rescues an unlabelled one.

    A caption that says "示意" is a diagram by the author's own words, so body
    keywords must never outvote it (the first version did exactly that: the
    caption of 图1 said 示意图 while the next figure's caption mentioned 衍射,
    and the schematic got relabelled as measured data — the very mistake the
    task statement names as a failure).
    """
    cap_low = (caption or "").lower()
    ctx_low = (context or "").lower()
    cap_sch = sum(1 for k in SCHEMATIC_KEYS if k.lower() in cap_low)
    cap_dat = sum(1 for k in DATA_KEYS if k.lower() in cap_low)
    ctx_sch = sum(1 for k in SCHEMATIC_KEYS if k.lower() in ctx_low)
    ctx_dat = sum(1 for k in DATA_KEYS if k.lower() in ctx_low)
    ev = {"caption_schematic_hits": cap_sch, "caption_data_hits": cap_dat,
          "context_schematic_hits": ctx_sch, "context_data_hits": ctx_dat}
    if cap_sch:
        return "schematic", ev
    if cap_dat:
        return "data", ev
    if ctx_sch and not ctx_dat:
        return "schematic", ev
    if ctx_dat:
        return "data", ev
    return "unknown", ev


def build(pages, meta, source_path):
    sections, figures, tables, equations, sentences, numbers = [], [], [], [], [], []
    warnings = []
    flat_lines = []          # (page, lineno_in_page, text)
    for pi, ptext in enumerate(pages, start=1):
        for li, line in enumerate(ptext.splitlines(), start=1):
            flat_lines.append((pi, li, line.rstrip()))

    # ---- sections
    sec_id = "S0"
    cur = {"id": sec_id, "number": None, "title": "front", "page": 1,
           "start_line": 0, "lines": []}
    prev_blank = True
    heading_idx = []
    for i, (pi, li, line) in enumerate(flat_lines):
        h = is_heading(line, prev_blank) if line.strip() else None
        if h:
            heading_idx.append(i)
            sections.append(cur)
            idx = len(sections)
            number, title = h
            cur = {"id": f"S{idx}", "number": number, "title": title,
                   "page": pi, "start_line": i, "lines": []}
        else:
            cur["lines"].append((pi, i, line))
        prev_blank = not line.strip()
    sections.append(cur)
    for s in sections:
        s["text"] = "\n".join(t for _, _, t in s["lines"]).strip()

    heading_set = set(heading_idx)
    sec_of_line = {}
    for s in sections:
        for _, i, _ in s["lines"]:
            sec_of_line[i] = s["id"]

    # ---- captions (line-anchored only: a body mention like "如图3所示" is not
    #      a caption, and must never be indexed as one)
    def is_caption_line(s):
        return bool(FIG_CAP.match(s) or TAB_CAP.match(s) or EQ_CAP.match(s))

    def context_after(i, n=4):
        """Body lines only: another figure's caption is not this figure's context."""
        out, j = [], i + 1
        while j < len(flat_lines) and len(out) < n:
            s = flat_lines[j][2].strip()
            if s and not is_caption_line(s):
                out.append(s)
            j += 1
        return " ".join(out)

    def context_before(i, n=2):
        out, j = [], i - 1
        while j >= 0 and len(out) < n:
            s = flat_lines[j][2].strip()
            if s and not is_caption_line(s):
                out.append(s)
            j -= 1
        return " ".join(reversed(out))

    for i, (pi, li, line) in enumerate(flat_lines):
        s = line.strip()
        if not s:
            continue
        m = FIG_CAP.match(s)
        if m and not re.match(r"^(图|表)\s*\d+\s*[)）]\s*$", s):
            cap = m.group(2).strip()
            ctx = (context_before(i) + " " + context_after(i)).strip()
            kind, ev = classify_figure(cap, ctx)
            figures.append({"number": int(m.group(1)), "label": f"图{m.group(1)}",
                            "caption": cap, "page": pi, "line": i,
                            "kind": kind, "kind_evidence": ev,
                            "section": sec_of_line.get(i, "S0")})
            continue
        m = TAB_CAP.match(s)
        if m and ("表" in s[:2] or s.lower().startswith(("table", "tab"))):
            tables.append({"number": int(m.group(1)), "label": f"表{m.group(1)}",
                           "caption": m.group(2).strip(), "page": pi, "line": i,
                           "section": sec_of_line.get(i, "S0")})
            continue
        m = EQ_CAP.match(s)
        if m:
            equations.append({"number": int(m.group(1)), "label": f"式{m.group(1)}",
                              "caption": m.group(2).strip(), "page": pi, "line": i})

    # ---- sentences + numbers
    for s in sections:
        per_page = {}
        for pi, i, line in s["lines"]:
            per_page.setdefault(pi, []).append(line)
        for pi, lines in per_page.items():
            block = " ".join(lines)
            for sent in split_sentences(block):
                if C.cjk_len(sent) < 6:
                    continue
                sid = f"{s['id']}-s{len(sentences):04d}"
                sentences.append({"sid": sid, "section": s["id"], "page": pi,
                                  "text": sent})
                for nu in C.numbers_with_units(sent):
                    numbers.append({"value": nu["value"], "unit": nu["unit"],
                                    "sid": sid, "page": pi, "section": s["id"]})

    # ---- table rows: numbers living inside a table body are evidence too, and
    #      they must stay reachable by a locator (table label + row number).
    for t in tables:
        rows, j = [], t["line"] + 1
        while j < len(flat_lines) and len(rows) < 40:
            s = flat_lines[j][2].strip()
            if not s:
                j += 1
                if rows:
                    break
                continue
            if is_caption_line(s) or is_heading(s, True):
                break
            if s.startswith("|"):
                # a PDF wraps a wide table row across physical lines; glue the
                # continuation back on, or the first data row looks like prose and
                # the whole table body is lost (it was, before this fix)
                buf, k = s, j
                while not buf.endswith("|") and k + 1 < len(flat_lines):
                    k += 1
                    buf += " " + flat_lines[k][2].strip()
                cells = [c.strip() for c in buf.strip("|").split("|")]
                if all(set(c) <= set("-: ") for c in cells):
                    j = k + 1
                    continue
                rows.append({"row": len(rows) + 1, "cells": cells, "line": j})
                j = k + 1
                continue
            elif "\t" in s:
                rows.append({"row": len(rows) + 1,
                             "cells": [c.strip() for c in s.split("\t")], "line": j})
            else:
                break
            j += 1
        t["rows"] = rows
        for r in rows:
            joined = " ".join(r["cells"])
            for nu in C.numbers_with_units(joined):
                numbers.append({"value": nu["value"], "unit": nu["unit"],
                                "sid": f"{t['label']}-r{r['row']}", "page": t["page"],
                                "section": t["section"], "table": t["label"],
                                "row": r["row"]})

    if not figures and not tables:
        warnings.append("no_figure_or_table_caption_found: deck evidence must then "
                        "cite sections only, and the citation gate will say so")
    if not sections or len(sections) < 3:
        warnings.append("weak_section_split: heading detection found <3 sections; "
                        "section-level locators are coarse")
    dup = [n for n in {f["number"] for f in figures}
           if sum(1 for f in figures if f["number"] == n) > 1]
    if dup:
        warnings.append(f"duplicate_figure_numbers: {sorted(dup)} (keep both, cite by page)")
    sch = [f["label"] for f in figures if f["kind"] == "schematic"]
    if sch:
        warnings.append(f"schematic_figures: {sch} are diagrams, NOT measured data; "
                        "the schematic guard rejects numeric claims citing them")

    full_text = "\n".join(t for _, _, t in flat_lines)
    return {
        "paper_id": os.path.splitext(os.path.basename(source_path))[0],
        "source": C.file_facts(source_path),
        "extract_meta": meta,
        "sections": [{"id": s["id"], "number": s["number"], "title": s["title"],
                      "page": s["page"], "text_sha256": C.sha256_text(s["text"])}
                     for s in sections],
        "section_text": {s["id"]: s["text"] for s in sections},
        "figures": figures,
        "tables": tables,
        "equations": equations,
        "sentences": sentences,
        "numbers": numbers,
        "full_text": full_text,
        "warnings": warnings,
        "locator_scheme": {
            "page": "1-based page index from the PDF text layer"
                    if meta.get("pages", 1) > 1 else
                    "page fence in the text source, else null",
            "grounding": "quote must be a whitespace-normalised substring of "
                         "full_text (or of one sentence)",
        },
    }


# ---------------------------------------------------------- figure crops (PDF)

CROP_MIN_W_PT = 70.0
CROP_MIN_H_PT = 45.0


def _text_lines_with_boxes(page):
    """Reading-order text lines carrying their PDF bbox (points)."""
    out = []
    try:
        d = page.get_text("dict")
    except Exception:
        return out
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        for ln in b.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
            if not txt.strip():
                continue
            x0, y0, x1, y1 = ln["bbox"]
            out.append({"text": txt.strip(), "bbox": (x0, y0, x1, y1)})
    out.sort(key=lambda l: (round(l["bbox"][1], 1), round(l["bbox"][0], 1)))
    return out


def _graphic_clusters(page, gap=12.0, min_side=6.0):
    """Union the vector drawings and raster blocks of one page into clusters.

    Journal PDFs draw figures with paths, so `get_drawings` is the load-bearing
    call; raster figures come back as image blocks. Both are returned as
    (x0, y0, x1, y1) in points and merged when they touch.
    """
    boxes = []
    try:
        for d in page.get_drawings():
            r = d.get("rect")
            if r is not None and r.width >= min_side and r.height >= min_side:
                boxes.append((r.x0, r.y0, r.x1, r.y1))
    except Exception:
        pass
    try:
        for b in page.get_text("dict").get("blocks", []):
            if b.get("type") == 1:
                x0, y0, x1, y1 = b["bbox"]
                if x1 - x0 >= min_side and y1 - y0 >= min_side:
                    boxes.append((x0, y0, x1, y1))
    except Exception:
        pass

    clusters = []
    for box in sorted(boxes, key=lambda b: b[1]):
        merged = False
        for c in clusters:
            if (box[1] <= c[3] + gap and box[3] >= c[1] - gap
                    and box[0] <= c[2] + gap and box[2] >= c[0] - gap):
                c[0], c[1] = min(c[0], box[0]), min(c[1], box[1])
                c[2], c[3] = max(c[2], box[2]), max(c[3], box[3])
                merged = True
                break
        if not merged:
            clusters.append([box[0], box[1], box[2], box[3]])
    # merging can make two clusters touch: fuse until stable
    changed = True
    while changed:
        changed = False
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                a, b = clusters[i], clusters[j]
                if (a[1] <= b[3] + gap and a[3] >= b[1] - gap
                        and a[0] <= b[2] + gap and a[2] >= b[0] - gap):
                    a[0], a[1] = min(a[0], b[0]), min(a[1], b[1])
                    a[2], a[3] = max(a[2], b[2]), max(a[3], b[3])
                    clusters.pop(j)
                    changed = True
                    break
            if changed:
                break
    return [tuple(c) for c in clusters]


def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def _pick_caption_region(clusters, cb):
    """The graphics cluster that belongs to this caption (above, else below).

    Horizontal overlap is required: a caption in column 1 must never grab the
    figure sitting in column 2, which is how a figure page ends up illustrating
    the wrong claim.
    """
    cx0, cy0, cx1, cy1 = cb
    cands = []
    for c in clusters:
        inter = _overlap(c[0], c[2], cx0 - 8, cx1 + 8)
        if inter < 0.5 * min(c[2] - c[0], cx1 - cx0 + 16):
            continue
        if cy0 - 340 <= c[3] <= cy0 + 8:
            cands.append((cy0 - c[3], c, "above"))
        elif cy1 - 8 <= c[1] <= cy1 + 340:
            cands.append((c[1] - cy1, c, "below"))
    cands.sort(key=lambda t: t[0])
    for _dist, c, side in cands:
        if c[2] - c[0] >= CROP_MIN_W_PT and c[3] - c[1] >= CROP_MIN_H_PT:
            return c, side
    return None, ""


def _caption_boxes(page, kinds):
    """{(kind, number): bbox} for the captions drawn on this page."""
    out = {}
    for ln in _text_lines_with_boxes(page):
        s = ln["text"]
        for kind, rx in kinds:
            m = rx.match(s)
            if m:
                out.setdefault((kind, int(m.group(1))), ln["bbox"])
    return out


def _crop(page, rect, out_path, dpi):
    import pymupdf as fitz
    rect = fitz.Rect(*rect) & page.rect
    if rect.width < CROP_MIN_W_PT or rect.height < CROP_MIN_H_PT:
        return None
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False)
    pix.save(out_path)
    return {"clip": [round(v, 1) for v in (rect.x0, rect.y0, rect.x1, rect.y1)],
            "width_px": pix.width, "height_px": pix.height}


def crop_from_pdf(model, pdf_path, out_dir, dpi=200):
    """Render the graphic region of every indexed figure/table into `out_dir`.

    每条图注都从 **PDF 本体** 里取它自己的那块画面：先按矢量簇/位图块求连通区域，
    再取与图注水平重叠、且最近的那一簇。图注拿不到区域时**不编造**，只标
    `crop_status=no_graphic_region`，让下游照实说「图未提供」。
    """
    try:
        import pymupdf as fitz
    except ImportError:  # pragma: no cover
        try:
            import fitz
        except ImportError:
            return {"status": "no_pdf_library"}
    doc = fitz.open(pdf_path)
    kinds = (("figure", FIG_CAP), ("table", TAB_CAP))
    os.makedirs(out_dir, exist_ok=True)
    cache = {}
    made = {"figure": 0, "table": 0}
    notes = []

    def page_of(pno):
        if pno not in cache:
            p = doc[pno - 1]
            cache[pno] = (p, _graphic_clusters(p), _caption_boxes(p, kinds))
        return cache[pno]

    for kind, coll in (("figure", model.get("figures") or []),
                       ("table", model.get("tables") or [])):
        for it in coll:
            pno = it.get("page")
            if not isinstance(pno, int) or not (1 <= pno <= len(doc)):
                it["crop_status"] = "page_out_of_range"
                continue
            page, clusters, caps = page_of(pno)
            cb = caps.get((kind, it.get("number")))
            if cb is None:
                # 图注的 bbox 认不出来：退回"整页里最大的一簇"，仍然只做一次
                it["crop_status"] = "caption_bbox_missing"
                notes.append(f"{it.get('label')} p.{pno}: 图注文本位置没有认出来")
                continue
            box, side = _pick_caption_region(clusters, cb)
            if box is None:
                it["crop_status"] = "no_graphic_region"
                notes.append(f"{it.get('label')} p.{pno}: 图注附近没有可裁的图形区域")
                continue
            stem = "%s%d" % ("fig" if kind == "figure" else "tab", it.get("number"))
            name = stem + ".png"
            k = 1
            while os.path.exists(os.path.join(out_dir, name)):
                k += 1
                name = "%s_%d.png" % (stem, k)
            got = _crop(page, (box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4),
                        os.path.join(out_dir, name), dpi)
            if got is None:
                it["crop_status"] = "region_too_small"
                notes.append(f"{it.get('label')} p.{pno}: 区域太小，没有裁")
                continue
            it.update({"image": name, "image_dir": os.path.abspath(out_dir),
                       "crop_status": "cropped", "caption_side": side,
                       "page_size": [round(page.rect.width, 1), round(page.rect.height, 1)],
                       "crop_source": "pdf_region"})
            it.update(got)
            made[kind] += 1
    doc.close()
    if notes:
        model.setdefault("warnings", []).append(
            "figure_crop_incomplete: " + "; ".join(notes[:6]))
    if made["figure"] or made["table"]:
        model.setdefault("warnings", []).append(
            "figure_images_cropped_from_pdf: %d 图 / %d 表 -> %s（外部 --figure-dir 仍优先）"
            % (made["figure"], made["table"], os.path.basename(os.path.abspath(out_dir))))
    return {"status": "ok" if (made["figure"] or made["table"]) else "no_region_found",
            "dir": os.path.abspath(out_dir),
            "figures_cropped": made["figure"], "tables_cropped": made["table"],
            "notes": notes[:10]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paper")
    ap.add_argument("--out", default=None)
    ap.add_argument("--figdir", default=None,
                    help="where to write cropped figure/table images "
                         "(default: <out dir>/figures when the source is a PDF)")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--no-crop", action="store_true",
                    help="index captions only; do not render their regions "
                         "(the gates still work, the deck then says 图未提供)")
    ap.add_argument("--keep-full-text", action="store_true",
                    help="keep full_text in the JSON (default keeps it; flag is a no-op alias)")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    path = args.paper
    if not os.path.exists(path):
        C.die(f"paper_not_found: {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        pages, meta = load_pdf(path)
        if pages is None:
            C.die(f"{meta}")
    else:
        pages, meta = load_text(path)
        if pages is None:
            C.die(f"{meta}")

    model = build(pages, meta, path)
    out = args.out or args.json or "paper_model.json"

    # ---- 图/表：从 PDF 本体里裁（外部图目录仍然优先，见 build_deck 的 --figure-dir）
    crops = {"status": "not_applicable", "reason": "text source has no page geometry"}
    if ext == ".pdf":
        if args.no_crop:
            crops = {"status": "disabled", "reason": "--no-crop"}
        else:
            figdir = args.figdir or os.path.join(os.path.dirname(os.path.abspath(out)),
                                                 "figures")
            crops = crop_from_pdf(model, path, figdir, dpi=args.dpi)

    C.write_json(out, model)
    summary = {
        "status": "ok",
        "out": os.path.basename(out),
        "pages": meta.get("pages"),
        "sections": len(model["sections"]),
        "figures": [f["label"] + ":" + f["kind"] for f in model["figures"]],
        "tables": [t["label"] for t in model["tables"]],
        "equations": [e["label"] for e in model["equations"]],
        "sentences": len(model["sentences"]),
        "numbers": len(model["numbers"]),
        "warnings": model["warnings"],
        "source_sha256": model["source"].get("sha256", "")[:16],
        "crops": {"status": crops.get("status"),
                  "figures": crops.get("figures_cropped", 0),
                  "tables": crops.get("tables_cropped", 0),
                  "dir": crops.get("dir")},
    }
    print(C.json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
