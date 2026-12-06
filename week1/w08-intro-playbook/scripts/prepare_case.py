#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""prepare_case.py — turn a case into the three files a writer actually needs.

Deterministic, no model calls, standard library only.

    python scripts/prepare_case.py --case /input/case.json --work /app/work

Writes into --work:

    case_view.json    task / audience / genre / language / format_constraints / contract keys
    bibliography.json {entries:[{key,type,title,authors,year,venue,doi,raw}], count}
    facts.md          the research material as numbered lines + where it came from
    prep.json         what was read, what was missing, what the next step is

Exit codes: 0 ok (possibly with warnings), 2 the case or the material could not be read.
Missing material is reported, never invented: `prep.json` carries reason + hint.
"""

import argparse
import json
import os
import re
import sys
import zipfile

SEARCH_ROOTS = ("{case_dir}", ".", "/app/work", "/input", "/app", "..")
TEXT_EXTS = (".md", ".txt", ".tex", ".rst", ".csv", ".json", ".yml", ".yaml")
MATERIAL_KEYS = ("material_path", "material", "manuscript_path", "manuscript",
                 "paper_path", "paper", "source_path", "input_path", "materials")
BIB_KEYS = ("bibliography_path", "bibliography", "bib_path", "bib", "library", "references")

FIELD_RE = re.compile(r"^\s*([A-Za-z_][\w\-]*)\s*=\s*[{\(\"]?(.*?)[}\)\"]?\s*,?\s*$")
ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", re.S)


def read_text(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except (UnicodeDecodeError, LookupError):
            continue
        except (IOError, OSError):
            return ""
    return ""


def read_docx(path):
    """Paragraph text out of a .docx, standard library only."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception:
        return ""
    out = []
    for para in xml.split("<w:p"):
        chunk = []
        for m in re.finditer(r"<w:t[^>]*>(.*?)</w:t>", para, re.S):
            chunk.append(m.group(1))
        line = re.sub(r"<[^>]+>", "", "".join(chunk)).strip()
        if line:
            out.append(line)
    return "\n\n".join(out)


def read_pdf(path):
    """Best-effort PDF text: decompress Flate streams, pull Tj/TJ strings.

    Deliberately conservative: if nothing legible comes out, the caller treats the
    material as unreadable and says so instead of pretending.
    """
    import zlib
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except (IOError, OSError):
        return ""
    pieces = []
    for m in re.finditer(rb"stream\r?\n", data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            continue
        raw = data[start:end]
        for candidate in (raw, raw.rstrip(b"\r\n")):
            try:
                text = zlib.decompress(candidate)
                break
            except Exception:
                text = b""
        if not text:
            continue
        body = text.decode("latin-1")
        for tm in re.finditer(r"\((?:\\.|[^\\()])*\)", body):
            s = tm.group(0)[1:-1]
            s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
            pieces.append(s)
    joined = " ".join(pieces)
    joined = re.sub(r"\s{2,}", " ", joined).strip()
    return joined if len(joined) > 40 else ""


def read_any(path):
    low = path.lower()
    if low.endswith(".docx"):
        return read_docx(path)
    if low.endswith(".pdf"):
        return read_pdf(path)
    return read_text(path)


def resolve(rel, base_dirs):
    """Find a case-relative path under any candidate root (split-root layouts)."""
    if not rel or not isinstance(rel, str):
        return None
    if os.path.isabs(rel) and os.path.exists(rel):
        return rel
    for root in base_dirs:
        cand = os.path.normpath(os.path.join(root, rel))
        if os.path.exists(cand) and os.path.isfile(cand):
            return cand
    return None


def parse_bib(text):
    entries = []
    for m in ENTRY_RE.finditer(text or ""):
        etype, key = m.group(1).lower(), m.group(2).strip()
        depth, i = 1, m.end()
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[m.end():i - 1]
        fields = {}
        for raw_line in re.split(r",\s*\n", body):
            fm = FIELD_RE.match(raw_line.replace("\n", " "))
            if fm:
                fields[fm.group(1).lower()] = fm.group(2).strip()
        authors = fields.get("author", "")
        entries.append({
            "key": key,
            "type": etype,
            "title": fields.get("title", ""),
            "authors": authors,
            "year": (fields.get("year", "") or "").strip(),
            "venue": fields.get("journal") or fields.get("booktitle") or fields.get("publisher", ""),
            "doi": fields.get("doi", ""),
            "raw": re.sub(r"\s+", " ", body).strip()[:400],
        })
    return entries


def number_lines(text, width=100):
    rows = []
    for n, line in enumerate((text or "").splitlines(), 1):
        stripped = line.rstrip()
        rows.append("%4d| %s" % (n, stripped[:width]))
    return "\n".join(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deterministic case preparation for paper-intro.")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args(argv)

    case_path = args.case
    if not os.path.exists(case_path):
        for root in (".", "/input", "/app/work", "/app"):
            cand = os.path.join(root, os.path.basename(args.case))
            if os.path.exists(cand):
                case_path = cand
                break
    if not os.path.exists(case_path):
        print(json.dumps({"status": "failed", "reason": "no_case",
                          "detail": "case file not found: %s" % args.case}, ensure_ascii=False))
        return 2

    raw = read_text(case_path)
    try:
        case = json.loads(raw)
    except ValueError as exc:
        print(json.dumps({"status": "failed", "reason": "case_unreadable", "detail": str(exc)},
                         ensure_ascii=False))
        return 2
    if not isinstance(case, dict):
        case = {"case": case}

    case_dir = os.path.dirname(os.path.abspath(case_path))
    roots = [case_dir, os.getcwd()] + [r for r in SEARCH_ROOTS if not r.startswith("{")]
    work = args.work
    os.makedirs(work, exist_ok=True)

    contract = case.get("output_contract") or {}
    case_view = {
        "case_id": case.get("case_id") or case.get("id") or os.path.splitext(os.path.basename(case_path))[0],
        "task": case.get("task") or case.get("instruction") or "",
        "audience": case.get("audience", ""),
        "genre": case.get("genre", ""),
        "language": case.get("language", ""),
        "format_constraints": case.get("format_constraints") or [],
        "contract_keys": sorted(contract.keys()) if isinstance(contract, dict) else [],
        "contract": contract if isinstance(contract, dict) else {},
        "case_path": os.path.abspath(case_path),
    }

    # material
    material_text, material_files, missing = "", [], []
    cand = []
    for key in MATERIAL_KEYS:
        val = case.get(key)
        if isinstance(val, str):
            cand.append(val)
        elif isinstance(val, list):
            cand += [v for v in val if isinstance(v, str)]
    inline = case.get("material_text")
    if isinstance(inline, str) and inline.strip():
        material_text = inline
        material_files.append({"path": "<inline material_text>", "chars": len(inline)})
    for rel in cand:
        path = resolve(rel, roots)
        if not path:
            missing.append({"kind": "material", "path": rel, "hint": "not found under any of: %s"
                            % ", ".join(roots)})
            continue
        text = read_any(path)
        if not text.strip():
            missing.append({"kind": "material_unreadable", "path": path,
                            "hint": "no text extracted (scanned PDF or binary format)"})
            continue
        material_files.append({"path": path, "chars": len(text)})
        material_text += ("\n\n" if material_text else "") + text

    # bibliography
    bib_entries, bib_files = [], []
    bib_cand = []
    for key in BIB_KEYS:
        val = case.get(key)
        if isinstance(val, str):
            bib_cand.append(val)
        elif isinstance(val, list):
            bib_cand += [v for v in val if isinstance(v, str)]
    if isinstance(case.get("bibliography"), list):
        for item in case["bibliography"]:
            if isinstance(item, dict) and item.get("key"):
                bib_entries.append(item)
    for rel in bib_cand:
        path = resolve(rel, roots)
        if not path:
            missing.append({"kind": "bibliography", "path": rel, "hint": "not found"})
            continue
        bib_entries += parse_bib(read_any(path))
        bib_files.append(path)

    facts = ["# Facts (read this before writing)", "",
             "- case: %s" % case_view["case_id"],
             "- task: %s" % (case_view["task"] or "(none given in case.json)"),
             "- audience: %s | genre: %s | language: %s"
             % (case_view["audience"] or "?", case_view["genre"] or "?", case_view["language"] or "?"),
             "- material files: %s" % (", ".join(f["path"] for f in material_files) or "(none read)"),
             "- bibliography entries: %d" % len(bib_entries), ""]
    if case_view["format_constraints"]:
        facts += ["## Format constraints", ""]
        facts += ["- %s" % c for c in case_view["format_constraints"]] + [""]
    facts += ["## Research material (line numbers are for quoting)", "", "```text",
              number_lines(material_text), "```", "",
              "Quote from these lines only. A sentence the material does not support must be deleted",
              "or reported as missing — it must not be written."]

    # Raw material, no line numbers: this is the corpus a verbatim quote is checked
    # against. facts.md keeps the numbered view for a human/agent reading along.
    with open(os.path.join(work, "material.txt"), "w", encoding="utf-8") as fh:
        fh.write(material_text)

    with open(os.path.join(work, "case_view.json"), "w", encoding="utf-8") as fh:
        json.dump(case_view, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(work, "bibliography.json"), "w", encoding="utf-8") as fh:
        json.dump({"entries": bib_entries, "count": len(bib_entries)}, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(work, "facts.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(facts))

    status = "ok" if material_text.strip() else "partial"
    prep = {
        "schema": "intro-prep/1.0",
        "status": status,
        "case_id": case_view["case_id"],
        "material_files": material_files,
        "material_chars": len(material_text),
        "bibliography_files": bib_files,
        "bibliography_entries": len(bib_entries),
        "contract_keys": case_view["contract_keys"],
        "missing": missing,
        "next_step": ("Write introduction.md plus claims.json / contributions.json / groups.json / "
                      "citation_map.json / gaps.json into --work, then run scripts/verify_intro.py "
                      "and scripts/deliver.py."),
    }
    with open(os.path.join(work, "prep.json"), "w", encoding="utf-8") as fh:
        json.dump(prep, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"status": status, "case_id": case_view["case_id"],
                      "material_chars": len(material_text),
                      "bibliography_entries": len(bib_entries),
                      "contract_keys": len(case_view["contract_keys"]),
                      "missing": len(missing)}, ensure_ascii=False))
    return 0 if status == "ok" else 2


if __name__ == "__main__":
    sys.exit(main())
