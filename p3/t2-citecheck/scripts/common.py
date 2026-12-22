#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared, dependency-free helpers for the citecheck Skill."""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata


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
            rel = os.path.relpath(p, root).replace("\\", "/")
            out.append((rel, p))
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
    if limit and len(txt) > limit:
        return txt[:limit]
    return txt


def norm_text(s):
    """For quote comparison: NFKC, unify quotes/dashes, collapse whitespace."""
    s = unicodedata.normalize("NFKC", str(s or ""))
    s = s.replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2014", "-").replace("\u2013", "-").replace("\u2212", "-")
    s = re.sub(r"\s+", " ", s).strip()
    s = s.lower()
    return s


def norm_loose(s):
    """Whitespace/punctuation-insensitive form for CJK + English substring matching."""
    s = norm_text(s)
    return re.sub(r"[\s,.;:!?，。；：！？、\"'()\[\]{}<>《》【】（）-]+", "", s)


def split_sentences(text):
    """Return list of {text, start, end} preserving offsets.

    Protect common abbreviations (p., pp., Fig., Eq., et al., vs.) from being
    treated as sentence ends; the replacement keeps the same character length
    so the recorded offsets stay valid.
    """
    text = text or ""
    prot = re.sub(r"\b(p|pp|fig|figs|eq|eqs|vs|al|no|dr|mr|ms|st)\.",
                  lambda m: m.group(1) + "\u0001", text, flags=re.I)
    out = []
    for m in re.finditer(r"[^。！？!?\n]+?(?:[。！？!?]+|\.(?=\s|$)|(?=\n)|$)", prot):
        piece = m.group(0)
        if not piece.strip():
            continue
        out.append({"text": piece.replace("\u0001", ".").strip(),
                    "start": m.start(), "end": m.start() + len(piece)})
    if not out and text.strip():
        out.append({"text": text.strip(), "start": 0, "end": len(text)})
    return out


def numbers_with_units(text):
    """Extract numeric tokens (including percentages, decimals, thousands)."""
    pat = r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?(?:\s*[eE][-+]?\d+)?\s*(?:%|％)?"
    vals = []
    for m in re.finditer(pat, text or ""):
        token = re.sub(r"\s+", "", m.group(0))
        if token and token not in vals:
            vals.append(token)
    return vals


def tokenize(text):
    """English word/number tokens + CJK character bigrams (plus unigrams)."""
    s = norm_text(text)
    tokens = set(re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", s))
    cjk = re.findall(r"[\u4e00-\u9fff]", s)
    tokens.update(cjk)
    tokens.update("".join(cjk[i:i + 2]) for i in range(max(0, len(cjk) - 1)))
    return tokens


def similarity(a, b):
    ta, tb = tokenize(a), tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def contract_field_names(case):
    """Best-effort read of output_contract field names; never invents one."""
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
    """Mirror declared contract fields at root; unresolved names stay null + named."""
    fields, where = contract_field_names(case)
    aliases = {
        "case_id": "case_id", "status": "status", "summary": "summary",
        "findings": "findings", "issues": "findings",
        "claims": "claims", "sources": "sources", "evidence": "evidence",
        "uncertainty": "uncertainty", "limitations": "uncertainty",
        "report": "report", "report_path": "report", "change_records": "change_records",
        "changes": "change_records", "verification": "checks", "checks": "checks",
        "counts": "summary", "statistics": "summary", "files": "output_files",
        "artifacts": "output_files", "inputs": "inputs", "input": "inputs",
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
    result["contract"] = {
        "declared_fields": fields,
        "contract_key": where,
        "unresolved": unresolved,
        "note": "declared fields mirrored from real computed sections; unresolved names are not fabricated",
    }
    return result
