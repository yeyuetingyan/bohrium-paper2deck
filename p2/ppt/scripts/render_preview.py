#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render a PPTX to PDF + per-slide PNG previews.

Order of preference:
  1. LibreOffice / soffice on PATH (also common install paths)
  2. WPS Presentation via COM on Windows
  3. give up honestly and report renderer=missing

PDF -> PNG prefers PyMuPDF (pymupdf or legacy fitz) and falls back to
poppler's pdftoppm when PyMuPDF is unavailable.

Usage:
  python render_preview.py deck.pptx --out previews [--dpi 110] [--json render.json]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys


def find_soffice():
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    for p in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/usr/bin/soffice", "/usr/local/bin/soffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ):
        if os.path.exists(p):
            return p
    return None


def convert_soffice(pptx, outdir):
    exe = find_soffice()
    if not exe:
        return None
    cmd = [exe, "--headless", "--norestore", "--convert-to", "pdf",
           "--outdir", outdir, pptx]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
    if os.path.exists(pdf):
        return pdf
    return None


def convert_wps(pptx, outdir):
    """Windows-only fallback through WPS/PowerPoint COM.

    The file is staged under an ASCII temporary path first: COM/PowerShell
    argument passing mangles non-ASCII paths on some systems.
    """
    if os.name != "nt":
        return None
    import tempfile
    stage = tempfile.mkdtemp(prefix="deck_render_")
    src = os.path.join(stage, "deck.pptx")
    shutil.copyfile(pptx, src)
    pdf_stage = os.path.join(stage, "deck.pdf")
    ps = (
        "$ErrorActionPreference='Stop';"
        "$app=New-Object -ComObject Kwpp.Application;$app.Visible=$true;"
        "Start-Sleep -Seconds 2;"
        f"$p=$app.Presentations.Open('{src}');"
        f"$p.SaveAs('{pdf_stage}',32);$p.Close();$app.Quit();"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True, timeout=600)
    except Exception:
        return None
    if not os.path.exists(pdf_stage):
        return None
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
    shutil.move(pdf_stage, pdf)
    return pdf


def canonical_pdf_target(pptx, outdir, pdf_out=None):
    """Return the canonical (root) PDF path, or None to keep the PDF in outdir."""
    if pdf_out:
        return os.path.abspath(pdf_out)
    if os.path.basename(os.path.normpath(outdir)).lower() in ("preview", "previews"):
        stem = os.path.splitext(os.path.basename(pptx))[0]
        return os.path.join(os.path.dirname(os.path.abspath(outdir)), stem + ".pdf")
    return None


def pdf_to_png(pdf, outdir, dpi=110):
    """Rasterize PDF pages to slide-XX.png.

    PyMuPDF is preferred (importable as either ``pymupdf`` or the legacy
    ``fitz`` name); when it is absent fall back to poppler's ``pdftoppm``
    when that binary is installed. If neither is available, raise a clear
    error so the caller can keep the PDF and report previews as unverified.
    """
    mod = None
    for name in ("pymupdf", "fitz"):
        try:
            mod = __import__(name)
            break
        except Exception:
            mod = None
    if mod is not None:
        doc = mod.open(pdf)
        pages = []
        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            name = f"slide-{i+1:02d}.png"
            path = os.path.join(outdir, name)
            pix.save(path)
            pages.append(name)
        doc.close()
        return pages
    exe = shutil.which("pdftoppm")
    if not exe:
        raise RuntimeError("no PDF rasterizer (PyMuPDF/fitz or pdftoppm) available")
    prefix = os.path.join(outdir, ".slide-raster")
    for old in glob.glob(prefix + "*.png"):
        try:
            os.remove(old)
        except OSError:
            pass
    subprocess.run([exe, "-png", "-r", str(dpi), pdf, prefix],
                   capture_output=True, text=True, timeout=600)
    produced = sorted(glob.glob(prefix + "*.png"))
    if not produced:
        raise RuntimeError("pdftoppm produced no PNG files")
    pages = []
    for i, src in enumerate(produced, 1):
        name = f"slide-{i:02d}.png"
        dst = os.path.join(outdir, name)
        shutil.move(src, dst)
        pages.append(name)
    return pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--out", default="previews")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--pdf-out", dest="pdf_out", default=None,
                    help="canonical PDF path (e.g. /app/output/presentation.pdf); "
                         "when omitted and --out is a preview* directory, also copy "
                         "the PDF beside it as <pptx-stem>.pdf")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    pptx = os.path.abspath(args.pptx)
    pdf = convert_soffice(pptx, args.out)
    renderer = "libreoffice"
    if not pdf:
        pdf = convert_wps(pptx, args.out)
        renderer = "wps-com"
    if not pdf:
        result = {"status": "no_renderer", "renderer": None,
                  "reason": "LibreOffice/soffice not found and WPS COM unavailable",
                  "previews": []}
        print(json.dumps(result, ensure_ascii=False))
        if args.json:
            json.dump(result, open(args.json, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
        return 3

    pages = []
    preview_error = None
    try:
        pages = pdf_to_png(pdf, args.out, args.dpi)
    except Exception as e:
        preview_error = "%s: %s" % (type(e).__name__, e)
    pdf_src = pdf
    pdf_out = canonical_pdf_target(pptx, args.out, args.pdf_out)
    canonical_pdf = pdf_src
    if pdf_out:
        pdf_out = os.path.abspath(pdf_out)
        try:
            if os.path.abspath(pdf_src) != pdf_out:
                os.makedirs(os.path.dirname(pdf_out) or ".", exist_ok=True)
                shutil.copyfile(pdf_src, pdf_out)
            canonical_pdf = pdf_out
        except Exception as e:
            preview_error = ((preview_error + "; ") if preview_error else "") + \
                "pdf copy failed: %s" % e
    result = {"status": "ok" if pages else "no_previews", "renderer": renderer,
              "pdf": canonical_pdf, "previews": pages, "out": args.out,
              "pdf_preview": pdf_src if os.path.abspath(pdf_src) != os.path.abspath(canonical_pdf) else None}
    if preview_error:
        result["preview_error"] = preview_error
        result["reason"] = preview_error
    print(json.dumps(result, ensure_ascii=False))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    return 0 if pages else 1


if __name__ == "__main__":
    sys.exit(main())
