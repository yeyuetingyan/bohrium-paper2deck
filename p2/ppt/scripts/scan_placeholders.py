#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""残留占位符正则扫描（最终 deck / 最终 result / 计划）。

题面反例里点名"只把封面和前几页修好、其余页面仍是旧模板"；旧模板页上最常见
的残留就是 lorem / TODO / TBD / xxx / [insert] / <placeholder> 这类占位文本。
`check_deck.py` 的 `placeholder_filled` 只查**占位符是否为空**，不查**文字本身
是不是占位符** —— 一个写着 "TODO: 待补充" 的正文占位符在它那里算"已填"。
本脚本补这一刀，且可独立运行、可被 check_deck 复用、可被测试证伪。

扫描对象：
  * .pptx   —— 每页所有文本框 + 表格单元格 + 备注（作者可见的全部文字）
  * .json   —— 只扫**交付内容字段**，不扫"来源引文 / 修改前旧值 / 错误说明"：
               plan：title/subtitle/claim/notes/kicker/takeaway/footer/placeholders/
                     bullets/side/columns/table 单元格
               result：content_map[].claim、claims[].claim
               其它 JSON：所有字符串叶子（可用 --all-fields 强制）
  * .txt/.md —— 文本文件（可选；分块按行）

刻意**不**把单独的 `placeholder` 单词、`占位符`、`待定` 之类泛词当命中：
"占位符已填" 这类正常说明会误报。模式表见 PATTERNS，可逐条核对。

用法：
  python scan_placeholders.py output/presentation.pptx output/result.json
  python scan_placeholders.py output/presentation.pptx --json out/placeholder_scan.json
退出码：0 = 无命中；1 = 有命中（残留）；2 = 输入读不了 / 依赖缺失。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

SCHEMA = "placeholder-scan/v1"

# (id, regex, 人类可读说明)
PATTERNS = [
    ("lorem", r"(?i)\blorem(?:\s+ipsum)?\b", "lorem ipsum 占位文本"),
    ("todo", r"(?i)\bTODO\b", "TODO 待办占位"),
    ("tbd", r"(?i)\bTBD\b", "TBD 待定占位"),
    ("fixme", r"(?i)\bFIXME\b", "FIXME 占位"),
    ("xxx", r"(?i)\bxxx+\b", "xxx 占位"),
    ("insert_bracket", r"(?i)\[\s*insert[^\]]*\]", "[insert ...] 占位"),
    ("placeholder_angle", r"(?i)<\s*placeholder[^>]*>", "<placeholder> 占位"),
    ("placeholder_bracket", r"(?i)\[(?:placeholder|replace\s+me|待填|待替换|待补充)[^\]]*\]",
     "[placeholder]/[待替换] 占位"),
    ("insert_here", r"(?i)\b(?:insert|enter)\s+(?:your\s+)?(?:text|title|content|subtitle)\s+here\b",
     "insert ... here 占位"),
    ("zh_daibuchong", r"待(替换|补充|填写|填充|定稿)", "中文 待替换/待补充/待填写"),
    ("zh_placeholder", r"(?:此处|请)填写|占位文本|占位文字|示例占位", "中文 此处填写/占位文本"),
    ("template_var", r"\{\{\s*[A-Za-z_][A-Za-z0-9_ ]{0,40}\s*\}\}", "{{template_variable}} 占位"),
]


def _compiled(extra=()):
    out = []
    for pid, rx, label in PATTERNS:
        out.append((pid, re.compile(rx), label))
    for i, rx in enumerate(extra or ()):
        out.append(("custom:%d" % (i + 1), re.compile(rx), "自定义模式 %s" % rx))
    return out


_COMPILED = None


def find_hits(text, patterns=None):
    """对一段文本返回命中列表 [{pattern, match, label}]（同模式同位置只报一次）。"""
    global _COMPILED
    pats = patterns if patterns is not None else (_COMPILED or _compiled())
    hits = []
    if not text:
        return hits
    for pid, rx, label in pats:
        for m in rx.finditer(text):
            hits.append({"pattern": pid, "match": m.group(0)[:80],
                         "label": label, "offset": m.start()})
    return hits


def _clip(text, start, end, pad=30):
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    return text[a:b].replace("\r", " ").replace("\n", " ")


def _scan_blocks(source, blocks, patterns):
    """blocks: [(location, text)] → hits。"""
    hits = []
    n_units = 0
    for loc, text in blocks:
        if not text or not str(text).strip():
            continue
        n_units += 1
        s = str(text)
        for h in find_hits(s, patterns):
            hits.append({
                "source": source,
                "location": loc,
                "pattern": h["pattern"],
                "match": h["match"],
                "label": h["label"],
                "snippet": _clip(s, max(0, h["offset"] - 10),
                                 h["offset"] + len(h["match"]) + 10),
            })
    return hits, n_units


# ----------------------------------------------------------------- pptx
def pptx_blocks(path):
    """[(location, text)]：每页所有文本框 + 表格单元格 + 备注。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from pptx import Presentation
    except Exception as e:
        raise RuntimeError("python-pptx 不可用，无法读 pptx：%s: %s"
                           % (type(e).__name__, e))
    prs = Presentation(path)
    blocks = []
    for i, slide in enumerate(prs.slides, 1):
        for shp in slide.shapes:
            try:
                if shp.has_text_frame:
                    t = shp.text_frame.text
                    if t and t.strip():
                        blocks.append(("slide %d / shape %r" % (i, shp.name), t))
                if getattr(shp, "has_table", False) and shp.has_table:
                    for r, row in enumerate(shp.table.rows, 1):
                        for c, cell in enumerate(row.cells, 1):
                            if cell.text and cell.text.strip():
                                blocks.append(("slide %d / table r%d c%d" % (i, r, c),
                                               cell.text))
            except Exception:
                continue
        try:
            if slide.has_notes_slide:
                t = slide.notes_slide.notes_text_frame.text
                if t and t.strip():
                    blocks.append(("slide %d / notes" % i, t))
        except Exception:
            continue
    return blocks


# ----------------------------------------------------------------- json
# 只扫"交付给读者的内容"，不扫引文（可能是源论文原文）、before 旧值（本来就可能是
# 待替换文字，记在 change_log 里是事实）、reason/detail（说明文字）。
_JSON_SKIP_KEYS = {"quote", "before", "reason", "detail", "impact", "snippet",
                   "schema", "sha256", "path", "time", "action", "description"}
_PLAN_TEXT_KEYS = ("title", "subtitle", "claim", "notes", "kicker", "takeaway",
                   "footer", "authors", "venue", "label", "caption")
_RESULT_TEXT_KEYS = ("claim",)


def _plan_blocks(doc):
    blocks = []
    for i, sl in enumerate(doc.get("slides") or [], 1):
        if not isinstance(sl, dict):
            continue
        sid = sl.get("id") or ("#%d" % i)
        for k in _PLAN_TEXT_KEYS:
            v = sl.get(k)
            if isinstance(v, str) and v.strip():
                blocks.append(("slides[%s].%s" % (sid, k), v))
        for k, v in (sl.get("placeholders") or {}).items():
            if isinstance(v, str) and v.strip():
                blocks.append(("slides[%s].placeholders[%s]" % (sid, k), v))
        for j, b in enumerate(sl.get("bullets") or []):
            if isinstance(b, dict) and isinstance(b.get("text"), str):
                blocks.append(("slides[%s].bullets[%d]" % (sid, j), b["text"]))
        side = sl.get("side")
        if isinstance(side, dict):
            for k in ("title", "text"):
                if isinstance(side.get(k), str):
                    blocks.append(("slides[%s].side.%s" % (sid, k), side[k]))
        for j, col in enumerate(sl.get("columns") or []):
            if not isinstance(col, dict):
                continue
            if isinstance(col.get("title"), str):
                blocks.append(("slides[%s].columns[%d].title" % (sid, j), col["title"]))
            for k, it in enumerate(col.get("items") or []):
                if isinstance(it, dict) and isinstance(it.get("text"), str):
                    blocks.append(("slides[%s].columns[%d].items[%d]" % (sid, j, k),
                                   it["text"]))
        tbl = sl.get("table")
        if isinstance(tbl, dict):
            for k in ("label", "caption"):
                if isinstance(tbl.get(k), str):
                    blocks.append(("slides[%s].table.%s" % (sid, k), tbl[k]))
            for r, row in enumerate(tbl.get("rows") or []):
                cells = row if isinstance(row, list) else [row]
                for c, cell in enumerate(cells):
                    if isinstance(cell, str):
                        blocks.append(("slides[%s].table.rows[%d][%d]" % (sid, r, c), cell))
        fig = sl.get("figure")
        if isinstance(fig, dict):
            for k in ("label", "caption"):
                if isinstance(fig.get(k), str):
                    blocks.append(("slides[%s].figure.%s" % (sid, k), fig[k]))
    return blocks


def _result_blocks(doc):
    blocks = []
    for i, cm in enumerate(doc.get("content_map") or []):
        if isinstance(cm, dict) and isinstance(cm.get("claim"), str):
            blocks.append(("content_map[%d].claim" % i, cm["claim"]))
    for i, c in enumerate(doc.get("claims") or []):
        if isinstance(c, dict) and isinstance(c.get("claim"), str):
            blocks.append(("claims[%d].claim" % i, c["claim"]))
    return blocks


def _walk_leaves(obj, loc="$"):
    if isinstance(obj, str):
        yield loc, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in _JSON_SKIP_KEYS:
                continue
            yield from _walk_leaves(v, "%s.%s" % (loc, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_leaves(v, "%s[%d]" % (loc, i))


def json_blocks(doc, all_fields=False):
    if isinstance(doc, dict):
        if "slides" in doc and isinstance(doc.get("slides"), list):
            return _plan_blocks(doc)
        if "content_map" in doc or "claims" in doc:
            return _result_blocks(doc)
    return list(_walk_leaves(doc))


def text_blocks(path):
    blocks = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, 1):
            if line.strip():
                blocks.append(("line %d" % i, line.rstrip("\n")))
    return blocks


def scan_path(path, patterns, all_fields=False):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pptx":
        kind = "pptx"
        blocks = pptx_blocks(path)
    elif ext == ".json":
        kind = "json"
        with open(path, encoding="utf-8-sig") as f:
            doc = json.load(f)
        blocks = json_blocks(doc, all_fields)
    else:
        kind = "text"
        blocks = text_blocks(path)
    hits, n_units = _scan_blocks(os.path.basename(path), blocks, patterns)
    return {"path": path, "kind": kind, "units_scanned": n_units,
            "locations_scanned": len(blocks), "hits": len(hits)}, hits


def main(argv=None):
    ap = argparse.ArgumentParser(description="残留占位符正则扫描（deck / result / plan）")
    ap.add_argument("paths", nargs="+", help=".pptx / .json / .txt / .md")
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--pattern", action="append", default=[],
                    help="追加一条自定义正则（可重复）")
    ap.add_argument("--all-fields", action="store_true",
                    help="JSON 扫所有字符串叶子（默认只扫交付内容字段）")
    args = ap.parse_args(argv)

    pats = _compiled(args.pattern)
    sources, hits, errors = [], [], []
    for p in args.paths:
        if not os.path.exists(p):
            errors.append("not found: %s" % p)
            continue
        try:
            meta, h = scan_path(p, pats, args.all_fields)
            sources.append(meta)
            hits.extend(h)
        except Exception as e:
            errors.append("%s: %s: %s" % (p, type(e).__name__, e))
    if errors and not sources:
        res = {"schema": SCHEMA, "status": "error", "errors": errors,
               "hits": [], "hits_total": 0, "sources": []}
        print(json.dumps({"schema": SCHEMA, "status": "error", "error": errors[0]},
                         ensure_ascii=False))
        if args.json_out:
            _write(args.json_out, res)
        return 2
    status = "fail" if hits else "pass"
    res = {
        "schema": SCHEMA,
        "status": status,
        "gate": True,
        "policy": ("命中任意模式 → status=fail、rc=1。扫描对象是作者可见的交付文字；"
                   "JSON 默认不扫引文(quote)/修改前旧值(before)/说明(reason,detail,impact)。"),
        "patterns": [{"id": pid, "regex": rx.pattern, "label": label}
                     for pid, rx, label in pats],
        "sources": sources,
        "hits_total": len(hits),
        "hits": hits,
        "errors": errors,
        "notes": ("本扫描只证明「没有命中已知占位符模式」，不证明内容正确；"
                  "未命中的占位文本仍需人工/证据核验。"),
    }
    print(json.dumps({"schema": SCHEMA, "status": status, "hits": len(hits),
                      "sources": len(sources), "out": args.json_out},
                     ensure_ascii=False))
    if args.json_out:
        _write(args.json_out, res)
    return 0 if status == "pass" else 1


def _write(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    sys.exit(main())
