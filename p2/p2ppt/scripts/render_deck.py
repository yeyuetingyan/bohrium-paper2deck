#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export the deck to PDF + per-slide PNG and prove what the PDF really contains.

Renderer chain, in order of fidelity:
  1. LibreOffice / soffice     -- a real Office-layout render
  2. WPS Presentation COM      -- Windows, real render
  3. PowerPoint COM            -- Windows, real render
  4. model_renderer            -- replay of the pptx geometry through PyMuPDF.
                                 NOT an Office export. It re-wraps text with the
                                 same real font metrics and embeds the same font
                                 files, so overflow and font embedding can still
                                 be measured -- but it is reported as
                                 `render_status = degraded_model_render`, never
                                 as an Office export, because it is not one.

The font-embedding gate is measured on the produced PDF: every font referenced by
a page must have its program embedded, otherwise "换台机器打开字体被替换" is a
real risk and saying "exported fine" would be a lie.

Usage
  python render_deck.py deck.pptx --out preview --json render.json [--dpi 110]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import layout_metrics as LM  # noqa: E402

EMU_IN = 914400
SOFFICE_PATHS = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice", "/usr/local/bin/soffice", "/opt/libreoffice/program/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)


def find_soffice():
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    for p in SOFFICE_PATHS:
        if os.path.exists(p):
            return p
    return None


def convert_native(pptx, outdir, timeout=600):
    """Try every real renderer; return (pdf_path, renderer, notes)."""
    notes = []
    exe = find_soffice()
    if exe:
        cmd = [exe, "--headless", "--norestore", "--convert-to", "pdf",
               "--outdir", outdir, pptx]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except Exception as e:
            notes.append(f"soffice_failed: {type(e).__name__}: {e}")
        pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
        if os.path.exists(pdf) and os.path.getsize(pdf) > 0:
            return pdf, "libreoffice", notes
        notes.append("soffice_present_but_no_pdf")
    else:
        notes.append("soffice_not_installed")

    if os.name == "nt":
        for progid, label in (("Kwpp.Application", "wps-com"),
                              ("PowerPoint.Application", "powerpoint-com")):
            stage = os.path.join(outdir, "_stage")
            os.makedirs(stage, exist_ok=True)
            src = os.path.join(stage, "deck.pptx")
            dst = os.path.join(stage, "deck.pdf")
            try:
                shutil.copyfile(pptx, src)
                if os.path.exists(dst):
                    os.remove(dst)
                ps = (f"$ErrorActionPreference='Stop';"
                      f"$app=New-Object -ComObject {progid};$app.Visible=$true;"
                      f"$p=$app.Presentations.Open('{src}' ,$false,$false,$false);"
                      f"$p.SaveAs('{dst}',32);$p.Close();$app.Quit();")
                r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                                   capture_output=True, text=True, timeout=timeout)
                if os.path.exists(dst) and os.path.getsize(dst) > 0:
                    out = os.path.join(outdir,
                                       os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
                    shutil.move(dst, out)
                    return out, label, notes
                notes.append(f"{label}_unavailable_or_failed")
            except Exception as e:
                notes.append(f"{label}_failed: {type(e).__name__}: {e}")
    else:
        notes.append("no_windows_com_available")
    return None, None, notes


def rgb_of(color_format, default=(0x22, 0x22, 0x22)):
    try:
        if color_format is not None and color_format.type is not None:
            rgb = color_format.rgb
            return (rgb[0], rgb[1], rgb[2])
    except Exception:
        pass
    return default


def model_render(pptx, pdf_out, dpi):
    """Replay the deck geometry through PyMuPDF. Degraded, but honest."""
    import pymupdf as fitz
    from pptx import Presentation

    prs = Presentation(pptx)
    W = prs.slide_width / EMU_IN * 72.0
    H = prs.slide_height / EMU_IN * 72.0
    font_cjk, _ = C.find_font(prefer_cjk=True)
    font_latin, _ = C.find_font(prefer_cjk=False)
    doc = fitz.open()
    page_map = []

    for si, slide in enumerate(prs.slides, start=1):
        page = doc.new_page(width=W, height=H)
        page.draw_rect(fitz.Rect(0, 0, W, H), color=None, fill=(1, 1, 1))
        for sh in slide.shapes:
            x0 = sh.left / EMU_IN * 72.0
            y0 = sh.top / EMU_IN * 72.0
            w = sh.width / EMU_IN * 72.0
            h = sh.height / EMU_IN * 72.0
            rect = fitz.Rect(x0, y0, x0 + w, y0 + h)
            if not sh.has_text_frame or not (sh.text_frame.text or "").strip():
                # fill of the evidence card / any decoration
                try:
                    if sh.fill.type is not None and str(sh.fill.type) == "MSO_FILL_TYPE.SOLID (1)":
                        c = rgb_of(sh.fill.fore_color, (255, 255, 255))
                        page.draw_rect(rect, color=None,
                                       fill=(c[0] / 255, c[1] / 255, c[2] / 255))
                except Exception:
                    pass
                continue
            if sh.shape_type is not None and "PICTURE" in str(sh.shape_type):
                try:
                    img = sh.image
                    page.insert_image(rect, stream=img.blob)
                except Exception:
                    pass
                continue
            cur_y = y0 + 3.6
            for p in sh.text_frame.paragraphs:
                runs = [r for r in p.runs if r.text]
                if not runs:
                    continue
                size = max([r.font.size.pt for r in runs if r.font.size is not None] or [18.0])
                line = "".join(r.text for r in runs)
                color = rgb_of(runs[0].font.color, (0x22, 0x22, 0x22))
                fpath = font_cjk if any("\u4e00" <= ch <= "\u9fff" for ch in line) else font_latin
                lines = LM.wrap(line, fpath, size, max(6.0, w - 14.4))
                for ln in lines:
                    if not ln.strip():
                        cur_y += size * 1.2
                        continue
                    kwargs = {"fontsize": size, "color": (color[0] / 255, color[1] / 255,
                                                         color[2] / 255)}
                    if fpath:
                        kwargs["fontfile"] = fpath
                        kwargs["fontname"] = "cjk" if fpath == font_cjk else "lat"
                    try:
                        page.insert_text(fitz.Point(x0 + 7.2, cur_y + size * 0.85),
                                         ln, **kwargs)
                    except Exception:
                        page.insert_text(fitz.Point(x0 + 7.2, cur_y + size * 0.85), ln,
                                         fontsize=size)
                    cur_y += size * 1.2
                    if cur_y > H:
                        break
        page_map.append({"slide": si})
    doc.save(pdf_out, garbage=3, deflate=True)
    doc.close()
    return page_map


def pdf_to_png(pdf, outdir, dpi=110):
    import pymupdf as fitz
    doc = fitz.open(pdf)
    names = []
    for i, page in enumerate(doc, start=1):
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        name = f"slide-{i:02d}.png"
        pix.save(os.path.join(outdir, name))
        names.append(name)
    doc.close()
    return names


def font_embedding(pdf):
    """Per font: is its program embedded?  Measured, not assumed."""
    import pymupdf as fitz
    doc = fitz.open(pdf)
    seen = {}
    for pno in range(len(doc)):
        for f in doc.get_page_fonts(pno, full=True):
            xref, ext, ftype, basefont = f[0], f[1], f[2], f[3]
            if basefont in seen:
                seen[basefont]["pages"].add(pno + 1)
                if seen[basefont]["source"] == "predefined_no_embed":
                    # a predefined-but-absent base font shows no xref
                    pass
                continue
            embedded = False
            subtype = ftype
            if xref:
                try:
                    info = doc.extract_font(xref)
                    # (basename, extension, type, buffer)
                    embedded = bool(info and info[3])
                    subtype = info[2] or ftype
                except Exception:
                    embedded = False
            seen[basefont] = {"basefont": basefont, "type": subtype, "ext": ext,
                              "pages": {pno + 1}, "embedded": embedded,
                              "source": "extract_font" if xref else "predefined_no_embed"}
    doc.close()
    out = []
    for v in seen.values():
        v["pages"] = sorted(v["pages"])
        out.append(v)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("--out", default="preview")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--json", default=None)
    ap.add_argument("--pdf", default=None)
    args = ap.parse_args()

    if not os.path.exists(args.deck):
        C.die(f"deck_not_found: {args.deck}")
    os.makedirs(args.out, exist_ok=True)
    notes = []
    pdf, renderer, notes = convert_native(os.path.abspath(args.deck), os.path.abspath(args.out))
    render_status = "ok"
    if not pdf:
        pdf_out = args.pdf or os.path.join(
            args.out, os.path.splitext(os.path.basename(args.deck))[0] + ".pdf")
        try:
            model_render(os.path.abspath(args.deck), pdf_out, args.dpi)
            pdf = pdf_out
            renderer = "model_renderer"
            render_status = "degraded_model_render"
            notes.append("no Office-compatible renderer on this machine: the PDF was "
                         "replayed from the pptx geometry, so it reproduces text "
                         "wrapping and font embedding but NOT the original theme "
                         "rendering. Do not present it as an Office export.")
        except Exception as e:
            C.emit({"status": "no_renderer", "renderer": None,
                    "reason": "; ".join(notes + [f"model_render_failed: {e}"]),
                    "pdf": None, "previews": [], "font_embedding": []}, args.json)
            return 3

    pngs = pdf_to_png(pdf, args.out, args.dpi)
    if args.pdf and os.path.abspath(args.pdf) != os.path.abspath(pdf):
        try:
            shutil.copyfile(pdf, args.pdf)
            notes.append(f"pdf also written to {os.path.basename(args.pdf)}")
            pdf = args.pdf
        except Exception as e:
            notes.append(f"pdf_copy_failed: {type(e).__name__}: {e}")
    fonts = font_embedding(pdf)
    not_embedded = [f for f in fonts if not f["embedded"]]
    res = {
        "status": "ok",
        "render_status": render_status,
        "renderer": renderer,
        "renderer_notes": notes,
        "pdf": os.path.basename(pdf),
        "pdf_bytes": os.path.getsize(pdf),
        "pdf_sha256": C.sha256_file(pdf),
        "pages": len(pngs),
        "previews": pngs,
        "font_embedding": fonts,
        "font_embedding_ok": not not_embedded,
        "fonts_not_embedded": not_embedded,
        "metric_source": LM.metric_source(C.find_font(prefer_cjk=True)[0]),
    }
    print(C.json.dumps({k: v for k, v in res.items() if k != "font_embedding"},
                       ensure_ascii=False, indent=1))
    C.write_json(args.json, res) if args.json else None
    return 0 if not not_embedded else 1


if __name__ == "__main__":
    sys.exit(main())
