#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_render.py — 把导出的 PDF **重新打开**，核对它到底是导成什么样。

题面点名的失败里有一类是"导出之后才知道坏了"：

  * 导出 PDF 后**字体被替换**（本机有那个字体，别的机器没有）；
  * 文字**溢出边界**（版心估算说没事，导出后跑出画布）；
  * 图片**被裁掉**（容器给窄了，导出把图切了）。

`render_preview.py` 只负责"导出成功、生成了 PNG"。它不看导出物内部，
所以"我们打算导成什么"和"实际导成了什么"之间没有任何证人。本脚本就是那个证人：

**它从磁盘上重新打开 PDF**，读页面尺寸、字体表、文字包围盒、图片摆放框，
再和 pptx 自己的画布尺寸 / 页数 / 图片数比。

判据
----
hard  render_pdf_present                 找不到 PDF（status=not_rendered，rc=3，不算通过）
hard  render_page_count_matches_deck     PDF 页数 != 幻灯片页数
hard  render_page_size_matches_canvas    PDF 页面宽高比 != 画布宽高比（版式被重排/裁切）
hard  render_text_within_page            有文字包围盒超出页面（文字溢出边界）
hard  render_text_not_empty              某页一个文字块都没有（空白页 = 导出失败）
hard  render_fonts_embedded              有字体**没有内嵌**（换台机器打开就会被替换）
hard  render_images_not_clipped          有图片摆放框超出页面（图片被裁掉）
soft  render_image_count_matches_deck    渲染出的图片数 != pptx 里的图片数
soft  render_font_substituted            声明的字体在渲染结果里不存在（已记明替成了什么）

组装口径：字体名先去掉子集前缀（`ABCDEF+SimSun` → `SimSun`）与字重后缀，
再按兼容组比对（Arial≈ArialMT≈Liberation Sans，Calibri≈Carlito …）。
**CJK 回退是合法现象**（主题写 Calibri、中文实际用 SimSun），所以它记 soft 并写进
`font_substitutions`，不判 hard —— 但"没内嵌"是 hard，那是换机器一定丢。

用法
----
  python check_render.py out.pptx --pdf out/preview/presentation.pdf --json render_check.json
  python check_render.py out.pptx --render render.json --json render_check.json

退出码：0 = 全过，1 = 有 hard 未过，3 = 没有 PDF 可查。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _deps  # noqa: E402

SUBSET_RE = re.compile(r"^[A-Z]{6}\+")
ALNUM_RE = re.compile(r"[^a-z0-9]")

# 兼容组：同一组内的字体在版面上等价（去掉子集前缀与字重后缀后比对）
COMPAT = [
    {"arial", "arialmt", "liberationsans", "helvetica", "helv", "nimbussans"},
    {"calibri", "carlito", "calibrii"},
    {"timesnewroman", "timesnewromanpsmt", "timesroman", "times", "liberationserif"},
    {"couriernew", "couriernewpsmt", "courier", "liberationmono"},
    {"cambria", "caladea"},
    {"simsun", "songti", "nsimsun", "stsong"},
    {"microsoftyahei", "msyh", "microsoftyaheiui"},
    {"simhei", "heiti", "stheiti"},
    {"kaiti", "stkaiti", "kaitisc"},
    {"dejavusans", "verdana", "tahoma"},
    {"segoeui", "segoeuisymbol"},
    {"cambri", "cambria"},
]


def norm_font(name: str) -> str:
    n = SUBSET_RE.sub("", name or "")
    n = n.split(",")[0].split("-")[0]          # Arial-BoldMT / ABCDEF+Arial
    for suf in ("bolditalic", "boldoblique", "italic", "oblique", "bold", "mt", "psmt",
                "regular", "light", "medium", "semibold"):
        if n.lower().endswith(suf) and len(n) > len(suf) + 1:
            n = n[: -len(suf)]
    return ALNUM_RE.sub("", n.lower())


def compat_key(name: str) -> str:
    n = norm_font(name)
    for group in COMPAT:
        if n in group:
            return sorted(group)[0]
    return n


def font_embedded(entry) -> bool:
    """PyMuPDF get_fonts(full=True) 的第 2 项是嵌入扩展名；'n/a' = 未内嵌。"""
    try:
        ext = (entry[1] or "").strip().lower()
    except Exception:
        return False
    return ext not in ("", "n/a", "none")


def pptx_declared_fonts(pptx_path):
    """pptx 侧声明的字体：显式 run 字体 + 主题 latin/ea（用 zipfile 直接读 theme XML）。"""
    import zipfile
    from pptx import Presentation
    from xml.etree import ElementTree as ET

    declared = set()
    prs = Presentation(pptx_path)
    for slide in prs.slides:
        for shp in slide.shapes:
            if not shp.has_text_frame:
                continue
            for p in shp.text_frame.paragraphs:
                for r in p.runs:
                    nm = getattr(r.font, "name", None)
                    if nm:
                        declared.add(nm)
                    # 东亚字体写在 rPr 的 ea 上，python-pptx 不直接暴露
                    rPr = r._r.find(
                        "{http://schemas.openxmlformats.org/drawingml/2006/main}rPr")
                    if rPr is not None:
                        for tag in ("latin", "ea", "cs"):
                            el = rPr.find("{http://schemas.openxmlformats.org/"
                                          "drawingml/2006/main}" + tag)
                            if el is not None and el.get("typeface"):
                                declared.add(el.get("typeface"))
    theme_fonts = []
    try:
        with zipfile.ZipFile(pptx_path) as z:
            for nm in z.namelist():
                if nm.startswith("ppt/theme/theme") and nm.endswith(".xml"):
                    root = ET.fromstring(z.read(nm))
                    for el in root.iter():
                        if el.tag.endswith("}latin") or el.tag.endswith("}ea") \
                                or el.tag.endswith("}cs"):
                            tf = el.get("typeface")
                            if tf and tf.strip():
                                theme_fonts.append(tf.strip())
    except Exception:
        pass
    return declared, theme_fonts


def pptx_expected(pptx_path):
    from pptx import Presentation
    prs = Presentation(pptx_path)
    n_pics = 0
    for slide in prs.slides:
        for shp in slide.shapes:
            if getattr(shp, "image", None) is not None:
                n_pics += 1
    return {
        "slides": len(prs.slides),
        "canvas_w": prs.slide_width,
        "canvas_h": prs.slide_height,
        "ratio": (prs.slide_width / prs.slide_height) if prs.slide_height else 0,
        "pictures": n_pics,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False, description="re-open the exported PDF and verify it")
    ap.add_argument("pptx")
    ap.add_argument("--pdf", default=None, help="导出 PDF；不给则试 --render 里的路径")
    ap.add_argument("--render", default=None, help="render_preview.py 的 render.json")
    ap.add_argument("--json", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)

    pdf = args.pdf
    renderer = None
    if not pdf and args.render and os.path.exists(args.render):
        with open(args.render, encoding="utf-8") as f:
            rj = json.load(f)
        renderer = rj.get("renderer")
        pdf = rj.get("pdf")

    checks, errors, warnings, per_page = [], [], [], []

    def add(check, ok, detail, severity="hard"):
        st = "pass" if ok else "fail"
        checks.append({"check": check, "status": st, "detail": detail, "severity": severity})
        if not ok:
            (errors if severity == "hard" else warnings).append("%s: %s" % (check, detail))

    if not pdf or not os.path.exists(pdf):
        rep = {"schema": "render-check/v1", "status": "not_rendered",
               "reason": "没有可查的 PDF（--pdf/--render 都没给出存在文件）—— "
                         "导出件一致性**未核**，不得据此声称渲染无误",
               "compliance_checks": [], "errors": [], "warnings": []}
        if args.json:
            os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
            with open(args.json, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({"status": rep["status"], "reason": rep["reason"]}, ensure_ascii=False))
        return 3

    # ★ 软导入：没有 PyMuPDF 就没法"重开 PDF 读它"，那这一步就是**未核**，
    #   不是通过。rc=3 + status=not_available，让 result.json 记成未验证。
    pymupdf = _deps.require("pymupdf")
    if pymupdf is None:
        # Older PyMuPDF releases/installations expose only the legacy `fitz`
        # import name; both expose the same open()/document API.
        pymupdf = _deps.require("fitz")
    if pymupdf is None:
        rep = {"schema": "render-check/v1", "status": "not_available",
               "reason": "PyMuPDF 不可用，无法重开 PDF 读字体/尺寸/包围盒 —— "
                         "导出件内部**未核**，不得据此声称渲染无误",
               "degraded": _deps.degraded(),
               "compliance_checks": [], "errors": [], "warnings": []}
        if args.json:
            os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
            with open(args.json, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({"status": rep["status"], "reason": rep["reason"]},
                         ensure_ascii=False))
        return 3

    try:
        exp = pptx_expected(args.pptx)
    except Exception as e:
        # 连幻灯片本身都打不开：页数/画布无从比对，只能如实说未核。
        rep = {"schema": "render-check/v1", "status": "not_available",
               "reason": "打不开 pptx，无法确定应有的页数/画布：%s: %s"
                         % (type(e).__name__, e),
               "degraded": _deps.degraded(),
               "compliance_checks": [], "errors": [], "warnings": []}
        if args.json:
            os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
            with open(args.json, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({"status": rep["status"], "reason": rep["reason"]},
                         ensure_ascii=False))
        return 3
    try:
        declared, theme_fonts = pptx_declared_fonts(args.pptx)
    except Exception as e:
        # 只影响"字体替换"这一条：其余几何判据照跑，但字体替换记未核。
        declared, theme_fonts = set(), []
        _deps.note("python-pptx", "读不到 pptx 声明的字体：%s: %s"
                   % (type(e).__name__, e),
                   "字体替换核验**未核**（不是通过）")

    doc = pymupdf.open(pdf)
    n_pages = doc.page_count

    add("render_pdf_present", True, "已重新打开 %s（%d 页，renderer=%s）"
        % (os.path.basename(pdf), n_pages, renderer or "未记录"))

    add("render_page_count_matches_deck", n_pages == exp["slides"],
        "PDF %d 页 vs 幻灯片 %d 页" % (n_pages, exp["slides"]))

    ratios = []
    for pg in doc:
        r = pg.rect
        ratios.append((r.width / r.height) if r.height else 0)
    exp_ratio = exp["ratio"]
    bad_ratio = [(i + 1, round(v, 4)) for i, v in enumerate(ratios)
                 if exp_ratio and abs(v - exp_ratio) / exp_ratio > 0.005]
    add("render_page_size_matches_canvas", not bad_ratio,
        ("全部 %d 页宽高比 %.4f 与画布一致（%.3f x %.3f in）"
         % (n_pages, exp_ratio, exp["canvas_w"] / 914400, exp["canvas_h"] / 914400))
        if not bad_ratio else
        "第 %s 页宽高比与画布 %.4f 不符（差 >0.5%%）—— 页面被重排或裁切" % (bad_ratio, exp_ratio))

    rendered_fonts = {}      # page_no -> [base names]
    unembedded = []
    out_of_page_text = []
    empty_pages = []
    clipped_images = []
    image_count = 0

    for i, pg in enumerate(doc):
        no = i + 1
        pr = pg.rect
        fonts_here = []
        for f in pg.get_fonts(full=True):
            base = f[3] if len(f) > 3 else ""
            fonts_here.append(base)
            if not font_embedded(f):
                unembedded.append({"page": no, "font": base, "type": f[2] if len(f) > 2 else ""})
        rendered_fonts[no] = sorted(set(fonts_here))

        spans = 0
        for blk in pg.get_text("dict")["blocks"]:
            if blk.get("type") != 0:
                continue
            for line in blk.get("lines", []):
                for sp in line.get("spans", []):
                    if not (sp.get("text") or "").strip():
                        continue
                    spans += 1
                    x0, y0, x1, y1 = sp["bbox"]
                    if (x0 < -1.0 or y0 < -1.0
                            or x1 > pr.width + 1.0 or y1 > pr.height + 1.0):
                        out_of_page_text.append(
                            {"page": no, "text": sp["text"][:40],
                             "bbox": [round(v, 1) for v in sp["bbox"]],
                             "page_size": [round(pr.width, 1), round(pr.height, 1)]})
        if spans == 0:
            empty_pages.append(no)

        for info in pg.get_image_info():
            image_count += 1
            x0, y0, x1, y1 = info.get("bbox", (0, 0, 0, 0))
            if x0 < -0.5 or y0 < -0.5 or x1 > pr.width + 0.5 or y1 > pr.height + 0.5:
                clipped_images.append({"page": no, "bbox": [round(v, 1) for v in (x0, y0, x1, y1)],
                                       "page_size": [round(pr.width, 1), round(pr.height, 1)]})

        per_page.append({"page": no, "size_pt": [round(pr.width, 1), round(pr.height, 1)],
                         "fonts": rendered_fonts[no], "spans": spans,
                         "images": len(pg.get_image_info())})

    add("render_text_within_page", not out_of_page_text,
        "全部文字包围盒在页面内" if not out_of_page_text
        else "%d 处文字超出页面（例：%s）—— 导出后文字溢出边界"
             % (len(out_of_page_text), out_of_page_text[:2]))
    add("render_text_not_empty", not empty_pages,
        "每页都有文字" if not empty_pages
        else "第 %s 页一个文字块都没有（空白页 = 导出失败或内容丢失）" % empty_pages)
    add("render_fonts_embedded", not unembedded,
        "全部字体已内嵌（%s）" % sorted({f for fs in rendered_fonts.values() for f in fs})
        if not unembedded else
        "%d 个字体未内嵌，换台机器打开会被替换：%s" % (len(unembedded), unembedded[:3]))
    add("render_images_not_clipped", not clipped_images,
        "图片摆放框都在页面内（共 %d 张）" % image_count if not clipped_images
        else "有图片摆放框超出页面（被裁掉）：%s" % clipped_images[:2])
    add("render_image_count_matches_deck", image_count == exp["pictures"],
        "渲染图片 %d 张 vs pptx 图片 %d 张" % (image_count, exp["pictures"]), severity="soft")

    # ---- 字体替换：声明的字体在渲染结果里有没有对应（兼容组内算等价）
    rendered_keys = {compat_key(f) for fs in rendered_fonts.values() for f in fs}
    substitutions = []
    for want in sorted(declared | set(theme_fonts)):
        empty = want.strip().lower() in ("", "+mn-lt", "+mn-ea", "+mj-lt", "+mj-ea")
        if empty or want.startswith("+"):
            continue
        key = compat_key(want)
        if key not in rendered_keys:
            substitutions.append({"declared": want, "compat_key": key,
                                  "replacement": sorted({f for fs in rendered_fonts.values()
                                                         for f in fs})})
    add("render_font_substituted", not substitutions,
        "声明的字体在渲染结果里都有对应（%d 项）" % len(declared | set(theme_fonts))
        if not substitutions else
        "以下声明字体未出现在渲染结果里（多为 CJK 回退，已记明替代字体）：%s"
        % [s["declared"] for s in substitutions], severity="soft")
    if not (declared or theme_fonts):
        # 拿不到"声明字体"就没有比对基准：这条**未核**，不许留一个空 pass。
        checks[-1] = {"check": "render_font_substituted", "status": "unknown",
                      "detail": "读不到 pptx 声明的字体，无法比对是否被替换 —— **未核**",
                      "severity": "soft"}

    status = "fail" if errors else "pass"
    report = {
        "schema": "render-check/v1",
        "status": status,
        "pdf": pdf,
        "renderer": renderer,
        "pages": n_pages,
        "canvas_ratio": round(exp_ratio, 4),
        "declared_fonts": sorted(declared),
        "theme_fonts": sorted(set(theme_fonts)),
        "font_substitutions": substitutions,
        "unembedded_fonts": unembedded,
        "out_of_page_text": out_of_page_text,
        "clipped_images": clipped_images,
        "per_page": per_page,
        "errors": errors, "warnings": warnings,
        "compliance_checks": checks,
        "degraded": _deps.degraded(),
        "limits": [
            "只核对导出物**内部**的几何与字体表：不判断页面内容是否正确（那由 check_deck / "
            "audit_numbers / verify_evidence 负责）。",
            "字体替换按兼容组比对；组表是有限的（见 COMPAT），字体族里的少见字体可能被记为替换。",
            "CJK 回退（主题 Calibri → 实际 SimSun）算 soft：它不丢内容，但换台机器可能变样。",
        ],
    }
    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            f.write(out + "\n")
    print(json.dumps({"status": status, "pages": n_pages,
                      "hard_failed": [c["check"] for c in checks
                                      if c["status"] == "fail" and c["severity"] == "hard"],
                      "soft_failed": [c["check"] for c in checks
                                      if c["status"] == "fail" and c["severity"] == "soft"]},
                     ensure_ascii=False))
    return 0 if (status == "pass" and not (args.strict and warnings)) else 1


if __name__ == "__main__":
    sys.exit(main())
