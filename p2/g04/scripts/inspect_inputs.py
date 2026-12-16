#!/usr/bin/env python3
"""inspect_inputs.py -- read the case contract and mine it for label edits.

    python scripts/inspect_inputs.py --input /input --work /app/work

Reads (all optional, but /input/original.png and /input/task.md are expected):
    case.json, task.md, capability_scope.json, font_rules.json, terms.json

Writes:
    work/inputs.json       machine-readable contract + hashes + rule text
    work/task_hints.json   candidate (old -> new) pairs mined from task.md
    work/inputs_report.md  a human/agent-readable digest (read this first)

Nothing is guessed silently: every unreadable file is recorded with the exact
reason, and the language requirement is only reported when the text says so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True


HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CN_KEYS = {
    "language": ["语言版本", "language", "output_language", "lang", "版本"],
    "font": ["字体", "font", "typeface"],
}

LANG_PATTERNS = [
    ("bilingual", [r"中英双语", r"双语", r"bilingual", r"both\s+chinese\s+and\s+english",
                   r"中文\s*[/、+和]\s*英文", r"中英文"]),
    ("zh", [r"中文版", r"简体中文", r"中文", r"chinese", r"\bzh\b", r"zh-CN"]),
    ("en", [r"英文版", r"英文", r"english", r"\ben\b", r"en-US"]),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path):
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read(), enc
        except UnicodeDecodeError:
            continue
        except OSError as exc:
            return None, str(exc)
    return None, "decode_failed"


def load_json(path):
    txt, enc = read_text(path)
    if txt is None:
        return None, {"path": path, "error": enc, "bytes": os.path.getsize(path) if os.path.exists(path) else 0}
    try:
        return json.loads(txt), {"path": path, "bytes": len(txt.encode("utf-8")), "encoding": enc}
    except Exception as exc:
        return None, {"path": path, "error": "json_parse_failed: %s" % exc}


# ---------------------------------------------------------------------------
# language detection
# ---------------------------------------------------------------------------


def detect_language(*texts):
    """Return (language, evidence) where evidence is the matched snippet."""
    blob = "\n".join(t for t in texts if t)
    low = blob.lower()
    for lang, pats in LANG_PATTERNS:
        for p in pats:
            m = re.search(p, low, flags=re.IGNORECASE)
            if m:
                start = max(0, m.start() - 40)
                snippet = blob[start:m.end() + 40].replace("\n", " ").strip()
                return lang, {"pattern": p, "snippet": snippet}
    return None, {"note": "no language requirement found in task.md / case.json"}


# ---------------------------------------------------------------------------
# task.md mining
# ---------------------------------------------------------------------------

QUOTES = "「」『』“”\"'`《》"


def _strip_quotes(s):
    s = s.strip()
    for pair in ("「」", "『』", "“”", "**", "`", "'", '"', "《》"):
        if len(s) >= 2 and s[0] in pair and s[-1] in pair:
            s = s[1:-1].strip()
    return s.strip(" :：,，。;；")


def _clean(s):
    s = str(s).strip()
    s = re.sub(r"^\s*[-*+]\s*", "", s)          # markdown bullets
    s = re.sub(r"^\s*\d+[.)、]\s*", "", s)      # numbering
    s = re.sub(r"\*\*|__|`", "", s)             # emphasis
    return s.strip()


HEADER_WORDS = ("原文字", "原标签", "原文", "错误", "修正后", "改成", "修改后", "正确文字",
                "original", "corrected", "replacement", "old text", "new text",
                "where", "位置", "标签", "figure", "text")


def _looks_like_header(old, new):
    o, n = old.strip().lower(), new.strip().lower()
    for w in HEADER_WORDS:
        if o == w.lower() or n == w.lower():
            return True
    if re.fullmatch(r"[-:—\s]+", o) or re.fullmatch(r"[-:—\s]+", n):
        return True
    return False


def _valid_entry(old, new, mid=""):
    """Reject table cells that mention a file instead of a label."""
    for v in (old, new, mid):
        if re.search(r"\.(png|jpg|jpeg|tif|tiff|pdf|svg|docx|pptx)\b", str(v), re.I):
            return False
    if re.search(r"original\.?png|source image|原图文件", str(old), re.I):
        return False
    if len(str(old)) > 120 or len(str(new)) > 200 or not str(old) or not str(new):
        return False
    return True


def _split_pair(line):
    """Find an (old -> new) pair inside one line of prose or a table row."""
    if "|" in line:
        cells = [_strip_quotes(_clean(c)) for c in line.strip().strip("|").split("|")]
        cells = [c for c in cells if c]
        if len(cells) >= 2 and not set(cells[0]) <= set("-: "):
            return cells[0], cells[1], cells[2] if len(cells) > 2 else ""
    for arrow in ("→", "->", "=>", "⇒", "改成", "改为", "替换为", "纠正为",
                  "修正为", "换为", "换成", "replace with", "replace by", "->"):
        if arrow in line:
            a, b = line.split(arrow, 1)
            a = _strip_quotes(_clean(a))
            b = _strip_quotes(_clean(b))
            # trim trailing location clause off the new text
            b = re.split(r"[（(]\s*(?:位置|位于|在|located|at|position)", b)[0].strip()
            if a and b:
                return a, b, ""
    m = re.search(r"(?:原文|错误|错字|当前|原标签|from|old)\s*[:：]?\s*[「“\"'`]?([^」”\"'`\n]{1,80})[」”\"'`]?"
                  r".*?(?:改为|应为|正确|修正为|新文本|to|new)\s*[:：]?\s*[「“\"'`]?([^」”\"'`\n]{1,120})",
                  line, flags=re.IGNORECASE)
    if m:
        return _strip_quotes(_clean(m.group(1))), _strip_quotes(_clean(m.group(2))), ""
    return None


def _location_hint(line):
    m = re.search(r"(左上角|左下角|右上角|右下角|正上方|正下方|上方|下方|顶部|底部|中间偏|"
                  r"左侧|右侧|左边|右边|中央|居中|"
                  r"子图\s*[（(]?[a-zA-Z0-9][)）]?|子图\s*[a-zA-Z]|"
                  r"[（(]\s*x\s*[=:]\s*\d+[^)]*[)）])", line)
    if m:
        return m.group(0)
    m = re.search(r"(?:位置|位于|坐标|bbox|box)\s*[:：]?\s*"
                  r"[（(\[]?\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)", line)
    if m:
        return "bbox:%s,%s,%s,%s" % m.groups()
    return ""


def _location_boxes(line):
    """Explicit pixel rectangles inside the line, as [[x0,y0,x1,y1], ...].

    An agent upgrading plan_auto can drop `[[x0,y0,x1,y1]]` into the task text
    (or set `location_hint_boxes` in a plan seed) and the matcher will only look
    inside it.  No OCR is involved and nothing is invented here.
    """
    out = []
    for m in re.finditer(r"\[\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)\s*\]", line):
        out.append([int(v) for v in m.groups()])
    return out


_REMOVE_VERB = re.compile(r"(删除|去掉|移除|抹掉|抹去|erase|remove)", re.I)
_QUOTED = re.compile(r"[`「『“\"']([^`」』”\"'\n]{1,120})[`」』”\"']")


def mine_removals(md):
    """Labels the task wants GONE rather than re-worded.

    The verb can be followed by a description ("删除图下方的阈值注释：`T > 300 K`"),
    so the label itself is taken from the quoted span when there is one, and the
    descriptive prefix is stripped only when there is not.

    The description is then scanned for a PLACE WORD (图下方 / 右上角 / …), which
    is the only thing that lets the matcher tell two similar-shaped annotations
    apart.  A pixel rectangle anywhere in the sentence wins over the place word.
    """
    out = []
    lines = [ln.strip() for ln in (md or "").splitlines()]
    for i, line in enumerate(lines):
        if not line or not _REMOVE_VERB.search(line):
            continue
        hit = None
        quoted = _QUOTED.findall(line)
        if quoted:
            hit = max((q.strip() for q in quoted), key=len)
        else:
            rest = line[_REMOVE_VERB.search(line).end():]
            rest = re.split(r"[（(]", rest)[0]
            rest = re.split(r"[：:]", rest)[-1]
            hit = rest.strip(" `'\"　:：,，。;；")
        if not hit:
            continue
        hit = hit.strip(" `'\"　:：,，。;；")
        # the pixel rectangle, when the task gives one, is the strongest hint;
        # otherwise a place word from this line, or from the line that follows
        # (a task often says "删除 X。" and then "它大致位于像素矩形 [..] 内。")
        boxes = _location_boxes(line)
        hint = _location_hint(line)
        if i + 1 < len(lines):
            nxt = lines[i + 1]
            if nxt and not _REMOVE_VERB.search(nxt):
                if not boxes:
                    boxes = _location_boxes(nxt)
                if not hint:
                    hint = _location_hint(nxt)
        if 0 < len(hit) <= 120:
            out.append({"old": hit, "new": "", "action": "remove",
                        "location_hint": hint or ("pixel box" if boxes else ""),
                        "location_hint_boxes": boxes,
                        "source_line": line})
    return out


def mine_task(md):
    """Mine (old, new, hint) triples plus language / font sentences."""
    entries, lang_lines, font_lines, removal = [], [], [], []
    for raw in (md or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.search(r"(语言版本|language|版本要求|中英双语|双语|中文版|英文版)", line, re.I):
            lang_lines.append(line)
        if re.search(r"(字体|font|typeface|宋体|黑体|Arial|Times|Noto|DejaVu)", line, re.I):
            font_lines.append(line)
        if re.search(r"(删除|去掉|移除|erase|remove)", line, re.I):
            removal.append(line)
        pair = _split_pair(line)
        if pair:
            old, new, third = pair
            if _looks_like_header(old, new) or not _valid_entry(old, new, third):
                continue
            if 0 < len(old) <= 120 and 0 < len(new) <= 200 and old != new:
                hit = _location_hint(line)
                if not hit and third:
                    hit = third
                boxes = _location_boxes(line)
                entries.append({"old": old, "new": new, "location_hint": hit,
                                "location_hint_boxes": boxes, "source_line": line})
    # de-duplicate, preferring longer `new`
    seen, uniq = {}, []
    for e in entries:
        k = (e["old"], e["new"])
        if k in seen:
            continue
        seen[k] = 1
        uniq.append(e)
    uniq.sort(key=lambda e: -len(e["new"]))
    return uniq, lang_lines, font_lines, removal


# ---------------------------------------------------------------------------
# generic rule scanning
# ---------------------------------------------------------------------------


def walk_json(obj, path=""):
    """Yield (dotted path, value) over a nested json document."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_json(v, "%s.%s" % (path, k) if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_json(v, "%s[%d]" % (path, i))
    else:
        yield path, obj


def scan_font_rules(doc):
    """Pull font-ish facts out of whatever shape font_rules.json has."""
    facts = {"required_families": [], "min_size_pt": None, "max_size_pt": None,
             "line_spacing": None, "notes": [], "raw_keys": []}
    if not isinstance(doc, (dict, list)):
        return facts
    for path, val in walk_json(doc):
        leaf = path.split(".")[-1].split("[")[0].lower()
        facts["raw_keys"].append(path)
        if isinstance(val, str):
            if any(t in leaf for t in ("font", "family", "typeface", "face")):
                if val.strip() and val.strip().lower() not in ("auto", "default"):
                    facts["required_families"].append(val.strip())
        if isinstance(val, (int, float)):
            if "min" in leaf and ("size" in leaf or "pt" in leaf):
                facts["min_size_pt"] = float(val)
            elif "max" in leaf and ("size" in leaf or "pt" in leaf):
                facts["max_size_pt"] = float(val)
            elif "spacing" in leaf or "leading" in leaf or "gap" in leaf:
                facts["line_spacing"] = float(val)
        if isinstance(val, str) and any(w in leaf for w in ("note", "rule", "requirement", "hint")):
            facts["notes"].append("%s: %s" % (path, val))
    # de-dup families preserving order
    out, seen = [], set()
    for f in facts["required_families"]:
        if f.lower() in seen:
            continue
        seen.add(f.lower())
        out.append(f)
    facts["required_families"] = out
    facts["raw_keys"] = facts["raw_keys"][:40]
    return facts


def scan_capability_scope(doc):
    facts = {"forbidden": [], "allowed": [], "language": None, "notes": [], "raw_keys": []}
    if not isinstance(doc, (dict, list)):
        return facts
    for path, val in walk_json(doc):
        leaf = path.split(".")[-1].split("[")[0].lower()
        facts["raw_keys"].append(path)
        if isinstance(val, str):
            if any(t in leaf for t in ("lang", "language", "output_lang")):
                facts["language"] = val
            if any(t in leaf for t in ("note", "rule", "constraint", "limit", "boundary")):
                facts["notes"].append("%s: %s" % (path, val))
            if "forbid" in leaf or "not_allow" in leaf or "prohibit" in leaf:
                facts["forbidden"].append(val)
            if "allow" in leaf or "support" in leaf:
                facts["allowed"].append(val)
        elif isinstance(val, list):
            flat = [str(v) for v in val if isinstance(v, (str, int, float))]
            if "forbid" in leaf or "not_allow" in leaf or "prohibit" in leaf:
                facts["forbidden"].extend(flat)
            elif "allow" in leaf or "support" in leaf:
                facts["allowed"].extend(flat)
    facts["raw_keys"] = facts["raw_keys"][:40]
    return facts


# ---------------------------------------------------------------------------
# contract
# ---------------------------------------------------------------------------


def normalise_contract(case):
    """Return (fields, source) where fields = [(name, type, required, value)]."""
    fields = []
    if not isinstance(case, dict):
        return fields, "no_case_json"
    for key in ("output_contract", "contract", "output_spec", "outputs"):
        oc = case.get(key)
        if isinstance(oc, dict):
            for name, spec in oc.items():
                if isinstance(spec, dict):
                    fields.append({
                        "name": name,
                        "type": spec.get("type", "path"),
                        "required": bool(spec.get("required", True)),
                        "value": spec.get("value"),
                    })
                else:
                    fields.append({"name": name, "type": "path", "required": True, "value": spec})
            return fields, key
    return fields, "none_found"


def declared_inputs(case):
    """Basenames the case itself declares in `input_files`.

    The difference matters for honesty.  `terms.json` is documented as OPTIONAL
    and only one of the four real cases ships one, so its absence is normal and
    must not be reported as if something were wrong -- while a file the case
    explicitly declares and which is then absent IS a real gap.  Without a
    declaration there is no way to tell the two apart, so the caller falls back
    to treating every absent file as missing.
    """
    if not isinstance(case, dict):
        return set()
    out = set()
    for entry in (case.get("input_files") or []):
        if isinstance(entry, dict):
            p = entry.get("path") or entry.get("name") or ""
        else:
            p = entry
        if isinstance(p, str) and p.strip():
            out.add(os.path.basename(p.strip().replace("\\", "/")))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    inp = args.input
    work = args.work
    os.makedirs(work, exist_ok=True)

    report = {"input_dir": os.path.abspath(inp), "files": {}, "missing": [],
              "absent_optional": [], "problem": []}
    case, case_note = load_json(os.path.join(inp, "case.json"))
    task_md, task_enc = read_text(os.path.join(inp, "task.md"))
    scope, scope_note = load_json(os.path.join(inp, "capability_scope.json"))
    frules, frules_note = load_json(os.path.join(inp, "font_rules.json"))
    terms, terms_note = load_json(os.path.join(inp, "terms.json"))
    img_path = os.path.join(inp, "original.png")

    # `input_files` is the case's own declaration of what this run needs.  When
    # it is present, only a declared-and-absent file is "missing"; a file that is
    # simply not part of this case (terms.json in three of the four real cases)
    # is recorded as absent-optional and kept out of the uncertainty list.  When
    # there is no declaration to go on, every absent file stays "missing", which
    # is the conservative reading.
    declared = declared_inputs(case)
    for name, note in (("case.json", case_note), ("task.md", {"encoding": task_enc, "path": os.path.join(inp, "task.md")}),
                       ("capability_scope.json", scope_note), ("font_rules.json", frules_note),
                       ("terms.json", terms_note)):
        p = os.path.join(inp, name)
        if os.path.exists(p):
            rec = dict(note or {})
            rec["bytes"] = os.path.getsize(p)
            rec["sha256"] = sha256(p)
            report["files"][name] = rec
        elif declared and name not in declared:
            report["absent_optional"].append(name)
        else:
            report["missing"].append(name)

    if not os.path.exists(img_path):
        report["problem"].append("original.png_missing")
        img_info = None
    else:
        try:
            sys.path.insert(0, HERE)
            import imagekit
            arr = imagekit.load_rgb(img_path)
            img_info = {"path": img_path, "bytes": os.path.getsize(img_path),
                        "size": [int(arr.shape[1]), int(arr.shape[0])], "mode": "RGB",
                        "sha256": sha256(img_path)}
        except Exception as exc:
            report["problem"].append("original_unreadable: %s" % exc)
            img_info = {"path": img_path, "error": str(exc),
                        "bytes": os.path.getsize(img_path)}
    report["files"]["original.png"] = img_info or {"error": "missing"}

    contract, contract_src = normalise_contract(case)
    report["contract"] = contract
    report["contract_source"] = contract_src
    if contract_src == "no_case_json":
        # fall back to the convention stated in the task statement
        contract = [
            {"name": "figure", "type": "path", "required": True, "value": "figure.png"},
            {"name": "labels_check", "type": "path", "required": True, "value": "labels_check.json"},
        ]
        report["contract"] = contract
        report["contract_source"] = "task_statement_fallback"

    case_id = None
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id")
    report["case_id"] = case_id

    lang_md, lang_ev = detect_language(task_md or "", json.dumps(case, ensure_ascii=False) if case else "")
    scope_facts = scan_capability_scope(scope)
    lang = None
    lang_source = None
    if scope_facts.get("language"):
        cand = str(scope_facts["language"]).lower()
        if "双" in cand or "bi" in cand:
            lang = "bilingual"
        elif cand.startswith("zh") or "中" in cand:
            lang = "zh"
        elif cand.startswith("en") or "英" in cand:
            lang = "en"
        lang_source = "capability_scope.json"
    if lang is None and lang_md:
        lang, lang_source = lang_md, "task.md"
    report["language"] = lang
    report["language_source"] = lang_source
    report["language_evidence"] = lang_ev
    report["capability_scope"] = scope_facts
    report["capability_scope_raw"] = scope
    report["font_rules"] = scan_font_rules(frules)
    report["font_rules_raw"] = frules
    if terms is not None:
        report["terms_keys"] = (list(terms.keys())[:20] if isinstance(terms, dict) else
                                "list[%d]" % len(terms))

    entries, lang_lines, font_lines, removal = mine_task(task_md)
    entries = entries + mine_removals(task_md)
    report["task_md_chars"] = len(task_md or "")
    report["task_md_excerpt"] = (task_md or "")[:4000]

    # term table -> bilingual pairs
    term_pairs = []
    if isinstance(terms, dict):
        flat = list(walk_json(terms))
        str_pairs = [(p, v) for p, v in flat if isinstance(v, str)]
        # heuristics: key holds the English term, value the Chinese one (or vice versa)
        for p, v in str_pairs:
            leaf = re.split(r"[.\[]", p)[-1]
            if re.search(r"[\u4e00-\u9fff]", v) and not re.search(r"[\u4e00-\u9fff]", leaf):
                term_pairs.append({"en": leaf.replace("_", " "), "zh": v})
            elif re.search(r"[\u4e00-\u9fff]", leaf) and not re.search(r"[\u4e00-\u9fff]", v):
                term_pairs.append({"zh": leaf, "en": v})
    report["term_pairs"] = term_pairs[:60]

    hints = {
        "entries": entries,
        "language_lines": lang_lines[:12],
        "font_lines": font_lines[:12],
        "removal_lines": removal[:8],
        "term_pairs": term_pairs[:60],
    }
    with open(os.path.join(work, "inputs.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(work, "task_hints.json"), "w", encoding="utf-8") as fh:
        json.dump(hints, fh, ensure_ascii=False, indent=1)

    lines = ["# /input digest", ""]
    lines.append("- case_id: `%s`" % case_id)
    lines.append("- canvas: %s" % (img_info.get("size") if img_info else "unreadable"))
    lines.append("- language: **%s** (from %s)" % (lang, lang_source))
    lines.append("- contract: %s -> %s" % (report["contract_source"],
                                          ", ".join("%s:%s" % (c["name"], c["value"]) for c in contract)))
    if report["missing"]:
        lines.append("- MISSING: %s" % ", ".join(report["missing"]))
    if report["problem"]:
        lines.append("- PROBLEM: %s" % "; ".join(report["problem"]))
    if report["font_rules"]["required_families"]:
        lines.append("- required font families: %s" % report["font_rules"]["required_families"])
    if report["font_rules"]["min_size_pt"] is not None:
        lines.append("- min font size: %s pt" % report["font_rules"]["min_size_pt"])
    if report["capability_scope"]["forbidden"]:
        lines.append("- forbidden: %s" % report["capability_scope"]["forbidden"][:5])
    if report["capability_scope"]["notes"]:
        lines.append("- scope notes: %s" % report["capability_scope"]["notes"][:5])
    lines += ["", "## mined label pairs (%d)" % len(entries)]
    for e in entries[:40]:
        lines.append("- `%s` -> `%s`  %s" % (e["old"], e["new"], ("@" + e["location_hint"]) if e["location_hint"] else ""))
    if term_pairs:
        lines += ["", "## term table (%d)" % len(term_pairs)]
        for t in term_pairs[:30]:
            lines.append("- %s = %s" % (t.get("en", "?"), t.get("zh", "?")))
    lines += ["", "## task.md (verbatim, first 4000 chars)", "", "```", (task_md or "(missing)")[:4000], "```"]
    with open(os.path.join(work, "inputs_report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print("inputs: case=%s lang=%s(%s) contract=%s canvas=%s" % (
        case_id, lang, lang_source, report["contract_source"],
        img_info.get("size") if img_info else "UNREADABLE"))
    if report["missing"]:
        print("missing:", report["missing"])
    if report["problem"]:
        print("problem:", report["problem"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
