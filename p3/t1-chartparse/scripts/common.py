#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the chartparse Skill (stdlib core, optional Pillow)."""
from __future__ import annotations

import binascii
import hashlib
import json
import os
import re
import struct
import unicodedata
import zlib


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
    return txt[:limit] if limit and len(txt) > limit else txt


# ---------------- PNG decoder (pure stdlib fallback) ----------------

def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def png_decode(path):
    """Decode non-interlaced 8-bit PNG (gray/RGB/RGBA) to (w, h, rows of RGB bytes)."""
    raw = open(path, "rb").read()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not_png")
    pos = 8
    idat = []
    w = h = bit = ctype = interlace = None
    while pos + 8 <= len(raw):
        ln = struct.unpack(">I", raw[pos:pos + 4])[0]
        typ = raw[pos + 4:pos + 8]
        data = raw[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bit, ctype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", data)
        elif typ == b"IDAT":
            idat.append(data)
        elif typ == b"IEND":
            break
    if w is None or interlace != 0 or bit != 8:
        raise ValueError("unsupported_png")
    nch = {0: 1, 2: 3, 4: 2, 6: 4}.get(ctype)
    if nch is None:
        raise ValueError("unsupported_color_type")
    raw_data = zlib.decompress(b"".join(idat))
    stride = w * nch
    rows = []
    prev = bytearray(stride)
    p = 0
    for _ in range(h):
        ft = raw_data[p]
        p += 1
        line = bytearray(raw_data[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(nch, stride):
                line[i] = (line[i] + line[i - nch]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                left = line[i - nch] if i >= nch else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                left = line[i - nch] if i >= nch else 0
                up = prev[i]
                ul = prev[i - nch] if i >= nch else 0
                line[i] = (line[i] + _paeth(left, up, ul)) & 0xFF
        elif ft != 0:
            raise ValueError("bad_filter")
        prev = line
        if nch == 3:
            rows.append(bytes(line))
        elif nch == 4:
            rows.append(bytes(b for i, b in enumerate(line) if i % 4 != 3))
        elif nch == 1:
            rows.append(bytes(v for v in line for _ in range(3)))
        elif nch == 2:
            rows.append(bytes(v for i, v in enumerate(line) if i % 2 == 0 for _ in range(3)))
    return w, h, rows


def load_rgb(path):
    """Return (width, height, rows of RGB bytes, engine) or raises."""
    try:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        w, h = im.size
        buf = im.tobytes()
        rows = [buf[y * w * 3:(y + 1) * w * 3] for y in range(h)]
        return w, h, rows, "pillow"
    except ImportError:
        pass
    if os.path.splitext(path)[1].lower() == ".png":
        w, h, rows = png_decode(path)
        return w, h, rows, "stdlib-png"
    raise ValueError("image_decoder_unavailable")


def px(rgb, x, y, w):
    off = x * 3
    return rgb[y][off], rgb[y][off + 1], rgb[y][off + 2]


def analyze_image(path, rel_path=None):
    """Measure dimensions, readability issues and coarse color/axis evidence."""
    facts = {
        "path": rel_path or path, "bytes": os.path.getsize(path) if os.path.exists(path) else None,
        "sha256": sha256_file(path) if os.path.isfile(path) else None,
        "width": None, "height": None, "readable": False,
        "issues": [], "quality_warnings": [], "engine": None,
        "background_rgb": None, "n_dark_pixels": 0, "n_colored_pixels": 0,
        "non_background_ratio": 0.0, "color_clusters": [],
        "axis_like": {"rows": [], "cols": []}, "plot_bbox": None,
    }
    if not os.path.isfile(path):
        facts["issues"].append("missing_file")
        return facts
    if facts["bytes"] == 0:
        facts["issues"].append("empty_file")
        return facts
    try:
        w, h, rows, engine = load_rgb(path)
    except Exception as exc:
        facts["issues"].append("decode_failed:%s" % type(exc).__name__)
        return facts
    facts.update({"width": w, "height": h, "engine": engine})
    if w < 160 or h < 120:
        facts["issues"].append("too_small:%dx%d" % (w, h))
    if w < 300 or h < 240:
        facts["quality_warnings"].append("low_resolution:%dx%d" % (w, h))

    # sample/count pixels; charts are usually <= a few megapixels
    total = w * h
    counts = {}
    dark = 0
    colored = 0
    non_bg = 0
    # estimate background as most common color from a coarse grid
    for y in range(0, h, max(1, h // 120)):
        row = rows[y]
        for x in range(0, w, max(1, w // 160)):
            r, g, b = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
            key = (r // 16, g // 16, b // 16)
            counts[key] = counts.get(key, 0) + 1
    if counts:
        bg_key = max(counts, key=counts.get)
        bg = (bg_key[0] * 16 + 8, bg_key[1] * 16 + 8, bg_key[2] * 16 + 8)
    else:
        bg = (255, 255, 255)
    facts["background_rgb"] = list(bg)
    clusters = {}
    axis_rows = set()
    axis_cols = set()
    # dark pixel runs per row/col using every pixel (downsample large images by 2)
    step = 1 if total <= 600000 else 2
    n_s = 0
    for y in range(0, h, step):
        row = rows[y]
        dark_run = 0
        max_run = 0
        row_dark = 0
        for x in range(0, w, step):
            r, g, b = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
            n_s += 1
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            is_dark = lum < 90
            is_col = (max(r, g, b) - min(r, g, b)) >= 25 and lum < 245
            if is_dark:
                dark += 1
                row_dark += 1
                dark_run += 1
                if dark_run > max_run:
                    max_run = dark_run
            else:
                dark_run = 0
            if is_col:
                colored += 1
                key = (r // 24, g // 24, b // 24)
                cl = clusters.setdefault(key, {"count": 0, "sum": [0, 0, 0],
                                               "bbox": [x, y, x, y]})
                cl["count"] += 1
                cl["sum"][0] += r; cl["sum"][1] += g; cl["sum"][2] += b
                bb = cl["bbox"]
                bb[0] = min(bb[0], x); bb[1] = min(bb[1], y)
                bb[2] = max(bb[2], x); bb[3] = max(bb[3], y)
            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 45:
                non_bg += 1
        if max_run >= 0.35 * w / step and row_dark >= 0.35 * w / step:
            axis_rows.add(y)
    for x in range(0, w, step):
        max_run = 0
        run = 0
        for y in range(0, h, step):
            r, g, b = rows[y][x * 3], rows[y][x * 3 + 1], rows[y][x * 3 + 2]
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if lum < 90:
                run += 1
                if run > max_run:
                    max_run = run
            else:
                run = 0
        if max_run >= 0.35 * h / step:
            axis_cols.add(x)
    facts["n_dark_pixels"] = int(dark * (total / float(n_s or 1)))
    facts["n_colored_pixels"] = int(colored * (total / float(n_s or 1)))
    facts["non_background_ratio"] = round(non_bg / float(n_s or 1), 5)
    facts["axis_like"] = {"rows": sorted(axis_rows)[:20], "cols": sorted(axis_cols)[:20]}
    if axis_rows and axis_cols:
        facts["plot_bbox"] = [min(axis_cols), min(axis_rows), max(axis_cols), max(axis_rows)]
    clist = []
    for key, cl in clusters.items():
        if cl["count"] < 3:
            continue
        mean = [int(cl["sum"][i] / cl["count"]) for i in range(3)]
        clist.append({"rgb": mean, "count": cl["count"],
                      "bbox": cl["bbox"]})
    clist.sort(key=lambda x: -x["count"])
    facts["color_clusters"] = clist[:12]
    if facts["non_background_ratio"] < 0.003 or (facts["n_dark_pixels"] + facts["n_colored_pixels"]) < 20:
        facts["issues"].append("blank_or_low_contrast")
    if not axis_rows and not axis_cols and not facts["color_clusters"]:
        facts["issues"].append("no_axis_or_data")
    if facts["non_background_ratio"] < 0.02 and "blank_or_low_contrast" not in facts["issues"]:
        facts["quality_warnings"].append("low_ink_ratio")
    facts["readable"] = not any(i.split(":")[0] in
                                ("missing_file", "empty_file", "decode_failed",
                                 "too_small", "blank_or_low_contrast", "no_axis_or_data")
                                for i in facts["issues"])
    return facts


def parse_table_file(path, rel_path):
    """Parse CSV/TSV/JSON/Markdown tables; return list of table records."""
    ext = os.path.splitext(path)[1].lower()
    tables = []
    try:
        if ext in (".csv", ".tsv", ".tab"):
            import csv
            raw = read_text(path)
            delim = "\t" if ext in (".tsv", ".tab") else ","
            if ext == ".csv":
                try:
                    delim = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t|").delimiter
                except Exception:
                    delim = ","
            rows = list(csv.reader(raw.splitlines(), delimiter=delim))
            rows = [r for r in rows if any(str(c).strip() for c in r)]
            if rows:
                header = [str(c).strip() for c in rows[0]]
                cols = [h or ("col_%d" % (i + 1)) for i, h in enumerate(header)]
                data = []
                for r in rows[1:]:
                    rr = list(r) + [""] * (len(cols) - len(r))
                    data.append({cols[i]: rr[i] for i in range(len(cols))})
                tables.append({"table_id": os.path.splitext(os.path.basename(rel_path))[0],
                               "path": rel_path, "format": ext.lstrip("."),
                               "sha256": sha256_file(path), "columns": cols,
                               "rows": data, "n_rows": len(data), "n_cols": len(cols),
                               "locator": {"path": rel_path, "start_line": 1}})
        elif ext == ".json":
            obj = read_json(path)
            rows = None
            if isinstance(obj, list):
                rows = obj
            elif isinstance(obj, dict):
                for k in ("rows", "data", "records", "table", "values"):
                    if isinstance(obj.get(k), list):
                        rows = obj[k]
                        break
            if isinstance(rows, list) and rows and all(isinstance(x, dict) for x in rows):
                cols = []
                for r in rows:
                    for k in r.keys():
                        if k not in cols:
                            cols.append(k)
                tables.append({"table_id": os.path.splitext(os.path.basename(rel_path))[0],
                               "path": rel_path, "format": "json",
                               "sha256": sha256_file(path), "columns": cols,
                               "rows": rows, "n_rows": len(rows), "n_cols": len(cols),
                               "locator": {"path": rel_path}})
        elif ext in (".md", ".markdown", ".txt"):
            lines = read_text(path).splitlines()
            i = 0
            while i + 2 < len(lines):
                line = lines[i].strip()
                if "|" in line and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
                    header = [c.strip() for c in line.strip("|").split("|")]
                    data = []
                    j = i + 2
                    while j < len(lines) and "|" in lines[j] and lines[j].strip():
                        cells = [c.strip() for c in lines[j].strip("|").split("|")]
                        cells += [""] * (len(header) - len(cells))
                        data.append({header[k]: cells[k] for k in range(len(header))})
                        j += 1
                    tables.append({"table_id": "%s_table_%d" % (os.path.splitext(os.path.basename(rel_path))[0], len(tables) + 1),
                                   "path": rel_path, "format": "markdown",
                                   "sha256": sha256_file(path), "columns": header,
                                   "rows": data, "n_rows": len(data), "n_cols": len(header),
                                   "locator": {"path": rel_path, "start_line": i + 1}})
                    i = j
                    continue
                i += 1
    except Exception as exc:
        tables.append({"table_id": os.path.splitext(os.path.basename(rel_path))[0],
                       "path": rel_path, "format": ext.lstrip("."),
                       "error": "%s: %s" % (type(exc).__name__, exc),
                       "n_rows": 0, "n_cols": 0, "rows": [], "columns": []})
    return tables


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
        "figures": "figures", "charts": "figures", "chart": "figures",
        "tables": "tables", "parsed_chart": "figures", "series": "figures",
        "evidence": "evidence", "provenance": "evidence", "sources": "sources",
        "uncertainty": "uncertainty", "limitations": "uncertainty",
        "not_verified": "not_verified", "checks": "checks",
        "report": "report", "change_records": "change_records",
        "output_files": "output_files", "inputs": "inputs", "input": "inputs",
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
