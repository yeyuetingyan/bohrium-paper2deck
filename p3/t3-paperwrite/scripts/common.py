#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the paperwrite Skill (stdlib only)."""
from __future__ import annotations

import hashlib
import json
import os
import re


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_input_files(root):
    out = []
    if not root or not os.path.isdir(root):
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", "work", "output"))
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            if os.path.islink(p):
                continue
            out.append((os.path.relpath(p, root).replace("\\", "/"), p))
    return out


def read_text(path, limit=None):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    else:
        txt = raw.decode("utf-8", errors="replace")
    return txt[:limit] if limit and len(txt) > limit else txt


def norm_text(s):
    s = (s or "").lower()
    s = re.sub(r"[\s\u3000]+", " ", s)
    return s.strip()


def norm_loose(s):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff%]+", "", (s or "").lower())


def tokenize(s):
    return re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u4e00-\u9fff]", (s or "").lower())


def similarity(a, b):
    ta, tb = tokenize(a), tokenize(b)
    if not ta or not tb:
        return 0.0
    sa, sb = set(ta), set(tb)
    inter = len(sa & sb)
    return (2.0 * inter / (len(sa) + len(sb))) if (len(sa) + len(sb)) else 0.0


def split_sentences(text):
    text = text or ""
    out = []
    for m in re.finditer(r"[^。！？!?\n]+?(?:[。！？!?]+|\.(?=\s|$)|(?=\n)|$)", text):
        p = m.group(0).strip()
        if p:
            out.append(p)
    return out


BRACKET_RE = re.compile(r"\[([^\[\]]{1,120})\]")
CIT_BODY_RE = re.compile(
    r"^(?:[A-Za-z0-9_.:-]+)(?:\s*,\s*(?:(?:pp?\.?|page)\s*)?\d+(?:\s*[-–]\s*\d+)?)*"
    r"(?:\s*[,;]\s*[A-Za-z0-9_.:-]+(?:\s*,\s*(?:(?:pp?\.?|page)\s*)?\d+(?:\s*[-–]\s*\d+)?)*)*$")


def _strip_bracket_marker(m):
    body = m.group(1).strip()
    if not body or "%" in body or not re.search(r"[A-Za-z]", body):
        # pure numeric brackets such as [90%], [95, 96, 97] are data, not citations
        return m.group(0)
    return " " if CIT_BODY_RE.match(body) else m.group(0)


def strip_citations(text):
    """Remove citation-like markers before numeric extraction / lexical scoring.

    Only citation-shaped bracket markers ([S1], [S1, p. 2], [1,2]) are removed;
    arbitrary brackets such as [90%] stay so their numbers are still audited.
    """
    s = text or ""
    s = BRACKET_RE.sub(_strip_bracket_marker, s)
    s = re.sub(r"\([^()]{1,120}\d{4}[a-z]?\)", " ", s)
    s = re.sub(r"（[^（）]{1,80}，\s*\d{4}[a-z]?）", " ", s)
    s = re.sub(r"@[A-Za-z0-9_.:-]+", " ", s)
    return s


def numbers_with_units(text):
    """Extract numeric tokens with optional units/percent; conservative."""
    text = text or ""
    pat = re.compile(
        r"(?<![A-Za-z0-9])(?:[nN]\s*=\s*|p\s*[<=>]\s*)?\d+(?:\.\d+)?"
        r"(?:\s*(?:%|‰|°C|K|eV|keV|MeV|nm|µm|um|mm|cm|km|mg|kg|g|mL|ml|L|min|h|s|ms|"
        r"Hz|kHz|MHz|GHz|Pa|kPa|MPa|GPa|V|mV|A|mA|W|mW|J|kJ|mol|mM|µM|uM|nM|"
        r"n|N|p|rpm|Da|kDa|bp|kb|x|times)(?![A-Za-z]))?"
    )
    out = []
    for m in pat.finditer(text):
        tok = m.group(0).strip()
        if not re.search(r"\d", tok):
            continue
        # normalize spaces inside n = 40 / p = 0.01
        tok = re.sub(r"\s+", " ", tok)
        tok = tok.strip(",.;:()[]")
        if tok and tok not in out:
            out.append(tok)
    return out


def number_present(num, text):
    n = re.sub(r"[\s%％]", "", str(num or "")).lower()
    t = re.sub(r"[\s%％]", "", (text or "")).lower()
    if not n:
        return True
    if n in t:
        return True
    try:
        if n.endswith("%") and n[:-1] + "percent" in t:
            return True
    except Exception:
        pass
    return False


def contract_field_names(case):
    if not isinstance(case, dict):
        return [], None
    for key in ("output_contract", "result_contract", "expected_output",
                "output_fields", "contract"):
        v = case.get(key)
        if isinstance(v, dict):
            if isinstance(v.get("fields"), (dict, list)):
                v = v["fields"]
            elif isinstance(v.get("required"), list):
                return [str(x) for x in v["required"]], key
            else:
                return [str(k) for k in v.keys()], key
        if isinstance(v, list):
            out = []
            for item in v:
                if isinstance(item, str):
                    out.append(item)
                elif isinstance(item, dict):
                    for k in ("name", "field", "key", "id"):
                        if k in item:
                            out.append(str(item[k]))
                            break
            return out, key
    return [], None


def mirror_contract(case, result):
    fields, where = contract_field_names(case)
    aliases = {
        "case_id": "case_id", "status": "status", "summary": "summary",
        "manuscript": "manuscript_markdown", "manuscript_markdown": "manuscript_markdown",
        "sections": "sections", "paragraphs": "paragraphs",
        "claims": "claims", "evidence": "evidence", "evidence_claims": "evidence_claims",
        "evidence_claim_table": "evidence_claims",
        "unsupported_claims": "unsupported_claims",
        "not_verified": "not_verified", "uncertainty": "uncertainty",
        "checks": "checks", "references": "references", "sources": "sources",
        "change_records": "change_records", "report": "report",
        "output_files": "output_files", "inputs": "input_files",
    }
    unresolved = []
    for f in fields:
        if f in result:
            continue
        target = aliases.get(str(f).lower())
        if target and target in result:
            result[f] = result[target]
        else:
            result[f] = None
            unresolved.append(f)
    result["contract"] = {"declared_fields": fields, "contract_key": where,
                          "unresolved": unresolved,
                          "note": "declared fields mirrored from computed sections; unresolved not fabricated"}
    return result
