#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Leave a record that lets someone else reproduce the same layout.

The task statement's third criterion is literally "由他人按记录复跑出同一版式".
Byte-identical OOXML is NOT achievable -- pptx parts carry timestamps and
relationship ids, so two correct runs differ as bytes. What IS reproducible is the
**layout fingerprint**: the ordered per-slide text, geometry, font sizes and notes.
So that is what we record and compare.

Modes
  record  write rerun.json (commands, input hashes, output hashes, versions,
          layout fingerprint)
  verify  recompute the fingerprint of a freshly built deck and compare

Usage
  python record_rerun.py --mode record --out rerun.json \
      --input paper=paper.pdf --input plan=deck_plan.json \
      --output deck=out/presentation.pptx --output pdf=out/presentation.pdf \
      --command "python paper_extract.py ..." [--command ...]
  python record_rerun.py --mode verify --record rerun.json --deck out/presentation.pptx
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

EMU_IN = 914400


def layout_fingerprint(deck_path):
    """Stable digest of what a reader actually sees: text + geometry + notes."""
    from pptx import Presentation
    prs = Presentation(deck_path)
    w = round(prs.slide_width / EMU_IN, 3)
    h = round(prs.slide_height / EMU_IN, 3)
    lines = [f"canvas:{w}x{h}"]
    for si, slide in enumerate(prs.slides, start=1):
        items = []
        for sh in slide.shapes:
            stype = getattr(sh, "shape_type", None)
            rec = [str(stype) if stype is not None else "?",
                   round((sh.left or 0) / EMU_IN, 3), round((sh.top or 0) / EMU_IN, 3),
                   round((sh.width or 0) / EMU_IN, 3), round((sh.height or 0) / EMU_IN, 3)]
            if sh.has_text_frame:
                txt = C.norm(sh.text_frame.text)
                sizes = sorted({round(p.runs[0].font.size.pt, 1)
                                for p in sh.text_frame.paragraphs
                                if p.runs and p.runs[0].font.size is not None})
                rec += [txt, sizes]
            items.append(rec)
        items.sort(key=lambda r: json.dumps(r, ensure_ascii=False, sort_keys=True))
        try:
            notes = C.norm(slide.notes_slide.notes_text_frame.text)
        except Exception:
            notes = ""
        lines.append(f"slide{si}:" + hashlib.sha256(
            json.dumps(items, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
            + ":notes=" + hashlib.sha256(notes.encode()).hexdigest()[:12])
    return hashlib.sha256("\n".join(lines).encode()).hexdigest(), lines


def versions():
    out = {"python": sys.version.split()[0]}
    for mod in ("pptx", "pymupdf", "PIL", "lxml"):
        try:
            m = __import__(mod)
            out[mod] = getattr(m, "__version__", "unknown")
        except Exception:
            out[mod] = "missing"
    return out


def renderer_facts():
    import shutil
    found = {"soffice": bool(shutil.which("soffice") or shutil.which("libreoffice"))}
    if os.name == "nt":
        found["wps_or_powerpoint_com"] = "attempted_at_render_time"
    fonts = C.font_report()
    return {"renderer_available": found,
            "font_files": {"cjk": fonts["cjk"], "latin": fonts["latin"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("record", "verify"), default="record")
    ap.add_argument("--out", default="rerun.json")
    ap.add_argument("--record", default=None, help="rerun.json for verify mode")
    ap.add_argument("--input", action="append", default=[],
                    help="name=path, repeatable")
    ap.add_argument("--output", action="append", default=[],
                    help="name=path, repeatable")
    ap.add_argument("--command", action="append", default=[],
                    help="one canonical command line, repeatable, in run order")
    ap.add_argument("--deck", default=None, help="deck for fingerprint/verify")
    ap.add_argument("--case-id", default=None)
    args = ap.parse_args()

    if args.mode == "verify":
        rec, err = C.read_json(args.record or "")
        if rec is None:
            C.die(f"record_unreadable: {err}")
        if not args.deck:
            C.die("verify needs --deck")
        fp, lines = layout_fingerprint(args.deck)
        ok = fp == rec.get("layout_fingerprint")
        detail = {"recorded": rec.get("layout_fingerprint"), "rebuilt": fp,
                  "match": ok}
        if not ok:
            detail["diff"] = [l for l in lines
                              if l not in (rec.get("layout_lines") or [])][:8]
        C.emit({"status": "ok" if ok else "mismatch", **detail})
        return 0 if ok else 1

    inputs = []
    for spec in args.input:
        name, _, path = spec.partition("=")
        facts = C.file_facts(path)
        inputs.append({"name": name or os.path.basename(path), **facts})
    outputs = []
    for spec in args.output:
        name, _, path = spec.partition("=")
        facts = C.file_facts(path)
        outputs.append({"name": name or os.path.basename(path), **facts})

    fp, lines = (None, [])
    if args.deck and os.path.exists(args.deck):
        fp, lines = layout_fingerprint(args.deck)

    rec = {
        "case_id": args.case_id,
        "status": "ok" if fp else "partial",
        "note": "pptx bytes are NOT reproducible (OOXML carries timestamps); the "
                "layout fingerprint below is. Re-run the commands, then verify with "
                "`record_rerun.py --mode verify --record rerun.json --deck <new deck>`.",
        "versions": versions(),
        "environment": renderer_facts(),
        "commands": args.command,
        "inputs": inputs,
        "outputs": outputs,
        "layout_fingerprint": fp,
        "layout_lines": lines,
        "verify_command": "python scripts/record_rerun.py --mode verify "
                          f"--record {os.path.basename(args.out)} --deck <deck.pptx>",
    }
    C.emit({"status": rec["status"], "layout_fingerprint": fp,
            "inputs": len(inputs), "outputs": len(outputs),
            "commands": len(args.command)}, None)
    C.write_json(args.out, rec)
    return 0


if __name__ == "__main__":
    sys.exit(main())
