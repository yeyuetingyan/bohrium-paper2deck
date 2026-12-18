#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scan_placeholders.py — 残留占位符扫描（最终 deck / 计划 / result.json）。

为什么单开一条检查
------------------
"把这页的图换成真图"之后忘了删模板里的 `lorem ipsum`、`TODO`、`[insert ...]`、
`<placeholder>` —— 文件能打开、页数对、溢出也没超，版面体检全部放行，
但交付出去的是一份**带着占位符的半成品**。所以占位符残留必须单独、可成对断言地查：
干净产物 pass，往任意一处塞一个 `TODO` / `lorem ipsum` / `xxx` / `[insert]` /
`<placeholder>` 都必须 fail，并点名是哪一页、哪个字段、命中了哪个模式。

扫描范围（只看会出现在交付物里的文本）
--------------------------------------
* deck（.pptx）：`ppt/slides/slideN.xml` 的每个段落（含表格单元格里的 `a:t`）
  + 该页 `notesSlide` 的讲稿。**不扫版式/母版** —— 版式里 `Click to edit ...`
  是模板自带的引导语，不是成品页上的残留（扫了会永远红）。
* plan（.json）：标题 / 副标题 / 主张 / 要点 / placeholders / notes /
  figure.label・caption / table.rows / columns / deck.mainline・short_title。
  **不扫 evidence.quote** —— 那是论文原文的引文，不是页面文字。
* result（.json）：`content_map[].claim`（交付结果对外声称的页级主张）。

★ 为什么用 zipfile + ElementTree 而不是 python-pptx：
  容器里可能没有 python-pptx，而"成品有没有残留占位符"不该因为缺库就答不上来。
  pptx 就是一个 zip，读 `a:t` 是纯 stdlib，确定性且无依赖；缺库时照样能查。

用法
----
  python scan_placeholders.py --deck out/presentation.pptx --plan plan.json \\
      --result out/result.json --json out/placeholder_scan.json
  python scan_placeholders.py --plan plan.json        # 只扫计划（构建前）

退出码：0 = 无残留；1 = 发现残留；2 = 输入缺失/打不开（**不是通过**）。
"""
from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "{%s}" % A_NS
P = "{%s}" % P_NS
R = "{%s}" % R_NS

# 顺序有意义：先具体（[insert] / <placeholder> / {{...}}）后泛词，
# 同一段文本里重叠的命中只保留一条（见 find_hits）。
PATTERNS = [
    {"id": "lorem_ipsum", "regex": r"(?i)\blorem\s+ipsum\b",
     "note": "Lorem ipsum 占位正文"},
    {"id": "insert_bracket", "regex": r"(?i)\[\s*insert[^\]\n]{0,80}\]",
     "note": "[insert ...] 占位指令"},
    {"id": "placeholder_tag", "regex": r"(?i)<\s*(?:placeholder|insert[^>]*|todo|tbd|xxx)[^>]{0,80}>",
     "note": "<placeholder> / <TODO> 一类尖括号占位标记"},
    {"id": "mustache", "regex": r"\{\{[^{}\n]{0,80}\}\}",
     "note": "{{...}} 模板变量未替换"},
    {"id": "todo", "regex": r"(?i)\bTODO\b", "note": "TODO 待办未清理"},
    {"id": "tbd", "regex": r"(?i)\bTBD\b", "note": "TBD（to be decided）未定"},
    {"id": "tbc", "regex": r"(?i)\bTBC\b", "note": "TBC（to be confirmed）未确认"},
    {"id": "fixme", "regex": r"(?i)\bFIXME\b", "note": "FIXME 待修复"},
    {"id": "placeholder_word", "regex": r"(?i)\bPLACEHOLDER\b",
     "note": "PLACEHOLDER 字样"},
    {"id": "xxx", "regex": r"(?i)(?<![A-Za-z0-9_])x{3,}(?![A-Za-z0-9_])",
     "note": "xxx 占位符"},
    {"id": "zh_placeholder",
     "regex": r"(待填写|待补充|待完善|待替换|此处填写|在此填写|请填写|请补充|"
              r"点击输入|单击此处添加|单击此处编辑|点击此处添加|单击添加标题|单击添加文本)",
     "note": "中文占位/待填文案（含起始稿件的“待替换”）"},
]
_COMPILED = [(p["id"], re.compile(p["regex"]), p["note"]) for p in PATTERNS]

MAX_PREVIEW_HITS = 12


class InputError(Exception):
    """输入缺失或打不开 —— 调用方按 rc=2 处理，不算通过。"""


def find_hits(text):
    """一段文本里命中的所有 (pattern_id, matched)；重叠命中只留最长/最靠前的一条。"""
    if not text:
        return []
    raw = []
    for pid, rx, _ in _COMPILED:
        for m in rx.finditer(text):
            raw.append((m.start(), m.end(), pid, m.group(0)))
    raw.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    picked = []
    for s, e, pid, mt in raw:
        if any(not (e <= ps or s >= pe) for ps, pe, _, _ in picked):
            continue
        picked.append((s, e, pid, mt))
    picked.sort(key=lambda x: x[0])
    return [(pid, mt) for _, _, pid, mt in picked]


def _scan_text(text, source, slide, field, hits, counter):
    if not isinstance(text, str) or not text.strip():
        return
    counter["texts"] += 1
    for pid, mt in find_hits(text):
        hits.append({
            "source": source,
            "slide": slide,
            "field": field,
            "pattern": pid,
            "match": mt,
            "context": text.strip().replace("\n", " ")[:160],
        })


# ---------------------------------------------------------------- deck（纯 stdlib）
def _slide_order(zf):
    """按 presentation.xml 的 sldIdLst 还原放映顺序；读不到就按文件名数字排。"""
    names = set(zf.namelist())
    ordered = []
    try:
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        rels = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
        rmap = {}
        for rel in rels:
            if rel.tag.endswith("Relationship"):
                rmap[rel.get("Id")] = rel.get("Target") or ""
        for sid in pres.iter(P + "sldId"):
            rid = sid.get(R + "id")
            target = rmap.get(rid)
            if not target:
                continue
            part = posixpath.normpath(posixpath.join("ppt", target.lstrip("/")))
            if part in names and part not in ordered:
                ordered.append(part)
    except Exception:
        ordered = []
    if ordered:
        return ordered
    rest = []
    for n in names:
        m = re.match(r"^ppt/slides/slide(\d+)\.xml$", n)
        if m:
            rest.append((int(m.group(1)), n))
    return [n for _, n in sorted(rest)]


def _notes_part_for(zf, slide_part):
    """slide part → notesSlide part（通过 slide 自己的 rels 找，不猜编号一致）。"""
    d, b = posixpath.split(slide_part)
    rel_part = d + "/_rels/" + b + ".rels"
    if rel_part not in zf.namelist():
        return None
    try:
        rels = ET.fromstring(zf.read(rel_part))
    except Exception:
        return None
    for rel in rels:
        if not rel.tag.endswith("Relationship"):
            continue
        if (rel.get("Type") or "").rsplit("/", 1)[-1] != "notesSlide":
            continue
        target = rel.get("Target") or ""
        part = posixpath.normpath(posixpath.join(d, target))
        if part in zf.namelist():
            return part
    return None


def _paragraph_texts(xml_bytes):
    """xml 里每个 a:p 的文本（join 所有 a:t）—— 跨 run 拆开的 TODO/lorem 也能拼回来。"""
    root = ET.fromstring(xml_bytes)
    out = []
    for p in root.iter(A + "p"):
        s = "".join((t.text or "") for t in p.iter(A + "t"))
        if s.strip():
            out.append(s)
    return out


def scan_deck_file(deck_path, counter=None):
    """扫描 pptx 的页文本与讲稿，返回 hits 列表；打不开抛 InputError。"""
    counter = counter if counter is not None else {"texts": 0, "slides": 0}
    if not os.path.exists(deck_path):
        raise InputError("deck not found: %s" % deck_path)
    hits = []
    try:
        zf = zipfile.ZipFile(deck_path)
    except Exception as e:
        raise InputError("deck is not a readable pptx zip: %s (%s: %s)"
                         % (deck_path, type(e).__name__, e))
    try:
        slides = _slide_order(zf)
        if not slides:
            raise InputError("deck has no ppt/slides/slideN.xml: %s" % deck_path)
        for no, part in enumerate(slides, 1):
            counter["slides"] += 1
            for j, text in enumerate(_paragraph_texts(zf.read(part))):
                _scan_text(text, "deck", no, "slide text[%d] (%s)" % (j, posixpath.basename(part)),
                           hits, counter)
            notes = _notes_part_for(zf, part)
            if notes:
                for j, text in enumerate(_paragraph_texts(zf.read(notes))):
                    _scan_text(text, "deck", no, "notes[%d]" % j, hits, counter)
    except InputError:
        raise
    except Exception as e:
        raise InputError("deck unreadable: %s (%s: %s)" % (deck_path, type(e).__name__, e))
    finally:
        zf.close()
    return hits


# ---------------------------------------------------------------- plan / result
def _iter_plan_texts(plan):
    deck = plan.get("deck") or {}
    if isinstance(deck, dict):
        for k in ("title", "short_title", "subtitle"):
            v = deck.get(k)
            if isinstance(v, str):
                yield None, "plan:deck.%s" % k, v
        ml = deck.get("mainline") or {}
        if isinstance(ml, dict):
            for k, v in ml.items():
                if isinstance(v, str):
                    yield None, "plan:deck.mainline.%s" % k, v
    for i, sl in enumerate(plan.get("slides") or [], 1):
        if not isinstance(sl, dict):
            continue
        base = "plan:slides[%d]" % (i - 1)
        for k in ("title", "subtitle", "claim", "notes"):
            v = sl.get(k)
            if isinstance(v, str) and v.strip():
                yield i, "%s.%s" % (base, k), v
        for j, b in enumerate(sl.get("bullets") or []):
            t = b.get("text") if isinstance(b, dict) else b
            if isinstance(t, str) and t.strip():
                yield i, "%s.bullets[%d].text" % (base, j), t
        ph = sl.get("placeholders") or {}
        if isinstance(ph, dict):
            for k, v in ph.items():
                if isinstance(v, str) and v.strip():
                    yield i, "%s.placeholders[%s]" % (base, k), v
        fig = sl.get("figure") or {}
        if isinstance(fig, dict):
            for k in ("label", "caption"):
                v = fig.get(k)
                if isinstance(v, str) and v.strip():
                    yield i, "%s.figure.%s" % (base, k), v
        tab = sl.get("table") or {}
        if isinstance(tab, dict):
            for ri, row in enumerate(tab.get("rows") or []):
                for ci, cell in enumerate(row if isinstance(row, list) else [row]):
                    if isinstance(cell, str) and cell.strip():
                        yield i, "%s.table.rows[%d][%d]" % (base, ri, ci), cell
            for k in ("caption", "title"):
                v = tab.get(k)
                if isinstance(v, str) and v.strip():
                    yield i, "%s.table.%s" % (base, k), v
        for ci, col in enumerate(sl.get("columns") or []):
            if isinstance(col, dict):
                if isinstance(col.get("title"), str) and col["title"].strip():
                    yield i, "%s.columns[%d].title" % (base, ci), col["title"]
                for j, it in enumerate(col.get("items") or []):
                    if isinstance(it, str) and it.strip():
                        yield i, "%s.columns[%d].items[%d]" % (base, ci, j), it


def scan_plan_obj(plan, counter=None):
    counter = counter if counter is not None else {"texts": 0}
    hits = []
    for slide, field, text in _iter_plan_texts(plan or {}):
        _scan_text(text, "plan", slide, field, hits, counter)
    return hits


def scan_result_obj(result, counter=None):
    counter = counter if counter is not None else {"texts": 0}
    hits = []
    for i, c in enumerate((result or {}).get("content_map") or [], 1):
        if isinstance(c, dict) and isinstance(c.get("claim"), str):
            _scan_text(c["claim"], "result", i, "result:content_map[%d].claim" % (i - 1),
                       hits, counter)
    return hits


def _load_json(path, what):
    if not os.path.exists(path):
        raise InputError("%s not found: %s" % (what, path))
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception as e:
        raise InputError("%s unreadable: %s (%s: %s)" % (what, path, type(e).__name__, e))


def _detail(hits, texts_scanned, inputs):
    if not hits:
        return ("已扫描 %d 段文本（%s），无残留占位符（模式 %d 个）"
                % (texts_scanned, " / ".join(inputs), len(PATTERNS)))
    shown = []
    for h in hits[:6]:
        where = "%s" % h["source"]
        if h.get("slide"):
            where += " slide %s" % h["slide"]
        shown.append("%s: %r（%s）" % (where, h["match"], h["field"]))
    more = "；另有 %d 处见 hits" % (len(hits) - 6) if len(hits) > 6 else ""
    return ("发现 %d 处残留占位符：%s%s —— 交付前必须替换成真实内容或删除"
            % (len(hits), "；".join(shown), more))


def scan(deck_path=None, plan_path=None, result_path=None):
    """扫描给定输入，返回报告 dict；输入打不开抛 InputError。"""
    hits = []
    counter = {"texts": 0, "slides": 0}
    inputs = []
    scanned = {}
    if deck_path:
        hits += scan_deck_file(deck_path, counter)
        scanned["deck"] = deck_path
        scanned["deck_slides"] = counter.get("slides", 0)
        inputs.append("deck")
    if plan_path:
        hits += scan_plan_obj(_load_json(plan_path, "plan"), counter)
        scanned["plan"] = plan_path
        inputs.append("plan")
    if result_path:
        hits += scan_result_obj(_load_json(result_path, "result"), counter)
        scanned["result"] = result_path
        inputs.append("result")
    scanned["texts"] = counter["texts"]
    ok = not hits
    report = {
        "schema": "placeholder-scan/v1",
        "status": "pass" if ok else "fail",
        "patterns": [{"id": p["id"], "regex": p["regex"], "note": p["note"]}
                     for p in PATTERNS],
        "scanned": scanned,
        "hit_count": len(hits),
        "hits": hits,
        "compliance_checks": [{
            "check": "placeholder_residue",
            "status": "pass" if ok else "fail",
            "detail": _detail(hits, counter["texts"], inputs),
            "severity": "hard",
        }],
        "note": ("扫描范围：deck 页文本+讲稿（不扫母版/版式引导语）、plan 页面可见字段"
                 "（不扫 evidence.quote）、result.content_map[].claim。"
                 "若某个命中确实属于原文引用，请在计划里改写/注明后重跑，不要直接忽略。"),
    }
    return report


def _error_report(reason):
    return {
        "schema": "placeholder-scan/v1",
        "status": "error",
        "reason": str(reason),
        "patterns": [{"id": p["id"], "regex": p["regex"], "note": p["note"]}
                     for p in PATTERNS],
        "scanned": {"texts": 0},
        "hit_count": 0,
        "hits": [],
        "compliance_checks": [{
            "check": "placeholder_residue", "status": "fail",
            "detail": "占位符扫描未完成：%s —— 未核，不构成通过" % reason,
            "severity": "hard",
        }],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False,
                                 description="scan final deck / plan / result for leftover placeholders")
    ap.add_argument("--deck", default=None, help="最终 pptx（扫页文本 + 讲稿）")
    ap.add_argument("--plan", default=None, help="页计划 plan.json")
    ap.add_argument("--result", default=None, help="输出 result.json（扫 content_map[].claim）")
    ap.add_argument("--json", dest="json_out", default=None, help="报告写入路径")
    args = ap.parse_args(argv)

    if not (args.deck or args.plan or args.result):
        rep = _error_report("至少要给 --deck / --plan / --result 之一")
        print(json.dumps(rep, ensure_ascii=False))
        return 2
    try:
        rep = scan(deck_path=args.deck, plan_path=args.plan, result_path=args.result)
        rc = 0 if rep["status"] == "pass" else 1
    except InputError as e:
        rep = _error_report(e)
        rc = 2

    out = json.dumps(rep, ensure_ascii=False, indent=1)
    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)) or ".", exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8", newline="\n") as f:
            f.write(out + "\n")
    summary = {
        "status": rep["status"],
        "hit_count": rep.get("hit_count", 0),
        "texts_scanned": (rep.get("scanned") or {}).get("texts", 0),
        "matches": sorted({h.get("match") for h in rep.get("hits") or []})[:10],
        "reason": rep.get("reason"),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
