#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""写作04｜参考文献与引用管理：正文—文献库一致性核验与重排。

用法：
  python run_cite.py --case /input/case.json --out /app/output
  python run_cite.py --manuscript paper.md --library refs.bib --out out

产物：
  manuscript_revised.*   重排编号后的稿件（numeric 样式；其余样式原样保留并说明）
  references_gbt7714.txt 按 GB/T 7714—2015 生成的文末表（按新编号排序）
  references_deduped.bib 去重后的 BibTeX（便于回填文献管理器）
  citation_map.json      旧编号 → 新编号、key → 序号、合并记录
  check.json             悬空引用、未被引用、重复 DOI、字段缺失、待补引用候选
  result.json            结构化结果
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import citekit as ck
import paperkit as pk

DOC_KEYS = ("manuscript_path", "manuscript", "doc", "document", "paper_path", "paper", "draft")
LIB_KEYS = ("library_path", "library", "bibliography", "bib", "refs", "references")


def read_docx_text(path):
    """不依赖 python-docx：直接读 word/document.xml 的段落文本。"""
    out = []
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        texts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", para, re.S)
        if texts:
            out.append(pk.norm("".join(texts)))
    return "\n\n".join(out)


def load_manuscript(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return read_docx_text(path), "md", "docx"
    text = open(path, encoding="utf-8", errors="replace").read()
    out_ext = {".md": "md", ".tex": "tex", ".txt": "txt"}.get(ext, "txt")
    return text, out_ext, ext.lstrip(".")


def input_roots(ctx):
    """候选根目录：case 文件所在目录 → 当前工作目录 → 平台的固定工作目录。

    case.json 里的相对路径在不同运行环境下含义不同（平台把案例材料放在 /app/work，
    而 case.json 在 /input），只认 case 目录会让"材料明明在眼前"的运行白白失败。
    """
    roots = []
    for r in (ctx.get("base"), os.getcwd(), "/app/work", "/input", "/app"):
        if r and r not in roots and os.path.isdir(r):
            roots.append(r)
    return roots


def find_inputs(ctx):
    case = ctx.get("case") or {}
    roots = input_roots(ctx)
    doc = None
    for k in DOC_KEYS:
        v = case.get(k) or (case.get("input") or {}).get(k) if isinstance(case.get("input"), dict) else case.get(k)
        if isinstance(v, str) and v:
            for root in roots if not os.path.isabs(v) else [""]:
                cand = v if os.path.isabs(v) else os.path.join(root, v)
                if os.path.exists(cand):
                    doc = cand
                    break
        if doc:
            break
    libs = []
    for k in LIB_KEYS:
        v = case.get(k)
        items = [v] if isinstance(v, str) else (v if isinstance(v, list) else [])
        for item in items:
            if not isinstance(item, str) or not item:
                continue
            for root in roots if not os.path.isabs(item) else [""]:
                cand = item if os.path.isabs(item) else os.path.join(root, item)
                if os.path.exists(cand) and cand not in libs:
                    libs.append(cand)
                    break
    if not doc:
        for root in roots:
            cands = pk.find_files(root, (".md", ".txt", ".tex", ".docx"))
            cands = [c for c in cands if not c.lower().endswith((".bib", ".ris"))]
            if cands:
                doc = cands[0]
                break
    if not libs:
        for root in roots:
            cands = pk.find_files(root, (".bib", ".ris"))
            if cands:
                libs = cands
                break
        if not libs:
            for root in roots:
                cands = [p for p in pk.find_files(root, (".txt",))
                         if re.search(r"^\s*\[?\d{1,3}[\].、]",
                                      open(p, encoding="utf-8", errors="replace").read(), re.M)]
                if cands:
                    libs = cands[:1]
                    break
    return doc, libs


def candidate_sentences(text):
    """带数字/比较断言、却没有引用标记的句子——提示人工确认是否漏引。"""
    out = []
    for m in re.finditer(r"[^。\n]{0,160}(?:\d+(?:\.\d+)?%?|显著|提高|降低|优于|significantly|increase|decrease|outperform)[^。\n]{0,160}[。.]", text):
        s = pk.norm(m.group(0))
        if len(s) < 20 or ck.AY_CITE_RE.search(s) or ck.NUM_CITE_RE.search(s) or ck.TEX_CITE_RE.search(s):
            continue
        out.append({"offset": m.start(), "sentence": s[:220]})
        if len(out) >= 30:
            break
    return out


SENT_END = "。．.!?！？"


def apply_insertions(text, plan, by_key, by_old, style):
    """按**人工/Agent 提供的**插入计划把引用标记落到句末。

    工具只做机械动作（定位句末、合并已有标记、写改动记录），
    "这句该不该引、引哪篇"始终由调用方决定——计划里给什么就插什么。
    """
    inserted, missed = [], []
    for i, item in enumerate(plan or []):
        anchor = (item.get("anchor") or "").strip()
        key = (item.get("key") or "").strip()
        old = item.get("old")
        if not anchor or (not key and old is None):
            missed.append({"index": i, "reason": "anchor/key missing"})
            continue
        pos = text.find(anchor)
        if pos < 0:
            missed.append({"index": i, "anchor": anchor[:80], "reason": "anchor not found"})
            continue
        if text.find(anchor, pos + 1) >= 0:
            missed.append({"index": i, "anchor": anchor[:80], "reason": "anchor not unique"})
            continue
        entry = by_key.get(key) if key else by_old.get(old)
        if not entry:
            missed.append({"index": i, "key": key, "old": old, "reason": "reference not in library"})
            continue
        # 落点：anchor 之后的第一个句末标点之前；没有句末标点则用 anchor 结尾
        end = pos + len(anchor)
        cut = len(text)
        for j in range(end, len(text)):
            if text[j] in SENT_END:
                cut = j
                break
        before = text[max(0, cut - 60):cut + 1]
        if style == "latex":
            marker = "\\cite{%s}" % entry.get("key")
            tail = text[cut - 12:cut]
            if tail.rstrip().endswith("}"):        # 已有 \cite{}
                already = re.search(r"\\cite\{([^}]*)\}\s*$", text[:cut])
                if already:
                    new_block = "\\cite{%s,%s}" % (already.group(1), entry.get("key"))
                    text = text[:cut - len(already.group(0))] + new_block + text[cut:]
                else:
                    text = text[:cut] + marker + text[cut:]
            else:
                text = text[:cut] + marker + text[cut:]
        else:
            old_idx = entry.get("old_index")
            already = re.search(r"\[([\d,\s\-–]+)\]\s*$", text[:cut])
            if already:
                nums = [n.strip() for n in already.group(1).split(",") if n.strip()]
                if str(old_idx) not in nums:
                    nums.append(str(old_idx))
                new_block = "[%s]" % ",".join(nums)
                text = text[:cut - len(already.group(0))] + new_block + text[cut:]
            else:
                text = text[:cut] + "[%d]" % old_idx + text[cut:]
        after = text[max(0, cut - 60):cut + 14]
        inserted.append({"anchor": anchor[:80], "key": entry.get("key"),
                         "old": entry.get("old_index"), "before": before, "after": after})
    return text, inserted, missed


# ---------------------------------------------------------------------------
# 交付层：把 output_contract 的字段交成**内容**，而不是文件名
# ---------------------------------------------------------------------------
DELIVERY_VERSION = "citekit/delivery/1.0"

CONTRACT_EXACT = {
    "manuscript": "manuscript", "revised_manuscript": "manuscript",
    "manuscript_revised": "manuscript", "document": "manuscript",
    "paper": "manuscript", "revised": "manuscript", "draft": "manuscript",
    "references": "references", "bibliography": "references",
    "reference_list": "references", "entries": "references",
    "reference_entries": "references", "bibliography_entries": "references",
    "citation_style": "style", "style": "style", "reference_style": "style",
    "check": "check", "checks": "check", "report": "check", "issues": "check",
    "citation_map": "map", "mapping": "map", "renumbering": "map",
    "uncited": "uncited", "uncited_entries": "uncited", "unused_entries": "uncited",
    "dangling": "dangling", "dangling_citations": "dangling",
    "duplicates": "merged", "merged": "merged", "dedupe_log": "merged",
    "candidates": "candidates", "candidates_needing_citation": "candidates",
    "review": "review", "notes": "review", "summary": "review",
    "change_log": "changelog", "changes": "changelog", "diff": "changelog",
}

# 必须由调用方作答（工具不替人做学术判断）的字段
QUESTION_RE = re.compile(r"answer|question|qa\b|verdict|judge|explain|why\b|reason|rationale|"
                         r"critique|comment|assessment|recommend|justif|\bwhich\b|\bwho\b|"
                         r"suspect|wrong|needs?_citation|should_be_cited|opinion", re.I)


def resolve_key(key):
    """合同字段名 → 交付物类别；返回 None 表示无从映射。"""
    k = re.sub(r"[^a-z0-9_]+", "_", str(key).strip().lower()).strip("_")
    if k in CONTRACT_EXACT:
        return CONTRACT_EXACT[k]
    if QUESTION_RE.search(k):
        return "question"
    for token, kind in sorted(CONTRACT_EXACT.items(), key=lambda kv: -len(kv[0])):
        if token in k:
            return kind
    return None


def review_text(ctx):
    """一页纸的人类可读结论（交付物之一）。"""
    r = ctx["report"]
    lines = [f"# 引用核验结论（case `{ctx['case_id']}`）", ""]
    lines.append(f"- 文献条目：{ctx['n_in']} 条 → 去重后 {ctx['n_entries']} 条"
                 f"（合并 {len(ctx['groups'])} 组）")
    lines.append(f"- 引用标记：{ctx['n_cites']} 处；重排编号 {len(ctx['map_rows'])} 条")
    lines.append(f"- 悬空引用：{r.get('dangling') or '无'}；未被引用条目：{r.get('uncited') or '无'}")
    lines.append(f"- 结果文件：`{ctx['revised_name']}`、`{ctx['refs_name']}`、"
                 f"`references_deduped.bib`、`citation_map.json`、`check.json`")
    lines.append(f"- 运行状态：`{ctx['status']}`；交付状态：`{ctx['case_status']}`")
    lines.append("")
    lines.append("## 需要人工确认")
    for u in ctx["uncertainty"]:
        lines.append(f"- {u.get('item')}（{u.get('impact')}）")
    return "\n".join(lines) + "\n"


def build_content(kind, ctx):
    if kind == "manuscript":
        return {"path": ctx["revised_name"], "format": ctx["out_ext"],
                "chars": len(ctx["revised"]), "markers_renumbered": len(ctx["map_rows"]),
                "text": ctx["revised"]}
    if kind == "references":
        return ctx["ref_records"]
    if kind == "style":
        return {"style": ctx["style"], "target_spec": ctx["spec"],
                "numeric_sequential": ctx["style"] == "numeric",
                "compressed_ranges": bool(ctx["report"].get("compressed_ranges"))}
    if kind == "check":
        r = ctx["report"]
        return {"status": r.get("status"), "n_entries": r.get("n_entries"),
                "n_cited": r.get("n_cited"), "dangling": r.get("dangling"),
                "uncited": r.get("uncited"), "n_duplicates_merged": r.get("n_duplicates_merged"),
                "issues": r.get("issues", [])[:50]}
    if kind == "map":
        return {"renumbered": ctx["map_rows"], "merged": ctx["groups"],
                "unresolved": ctx["unresolved"], "insertions": ctx["insertions"]}
    if kind == "uncited":
        return ctx["report"].get("uncited") or []
    if kind == "dangling":
        return ctx["report"].get("dangling") or []
    if kind == "merged":
        return ctx["groups"]
    if kind == "candidates":
        return ctx["candidates"]
    if kind == "changelog":
        return ctx["map_rows"] + [{"kind": "insert", **i} for i in ctx["insertions"]]
    if kind == "review":
        return {"path": "review.md", "text": review_text(ctx)}
    raise KeyError(kind)


def deliver_contract(contract, ctx, answers):
    """按合同逐字段交付内容。返回 (交付物, 缺答字段, 无从映射字段)。"""
    delivered, missing, unmapped = {}, [], []
    for key, spec in (contract or {}).items():
        if key in ctx["base_result"]:
            continue
        kind = resolve_key(key)
        if kind in (None, "question"):
            if key in answers:
                delivered[key] = answers[key]
                continue
            row = {"field": key, "reason": "question_not_answered" if kind == "question"
                   else "no_artifact_maps_to_field"}
            if kind == "question":
                missing.append(row)
            else:
                unmapped.append(row)
            continue
        delivered[key] = build_content(kind, ctx)
    return delivered, missing, unmapped


def verify_delivery(contract, delivered, ctx, missing, unmapped):
    """交付核验：每一项都真跑在已有产物上，不猜、不自证。"""
    checks = []
    r = ctx["report"]

    def add(name, ok, detail):
        checks.append({"name": name, "status": "pass" if ok else "fail", "detail": detail})

    keys = list((contract or {}).keys())
    produced = set(delivered) | {k for k in keys if k in ctx["base_result"]}
    add("required_fields_present", not missing,
        "缺答字段：%s" % ([m["field"] for m in missing] or "无"))
    add("contract_coverage",
        bool(keys) and len(produced) == len(keys),
        "合同字段 %d 个，交付 %d 个" % (len(keys), len(produced)))
    man = delivered.get([k for k in keys if resolve_key(k) == "manuscript"][0], None) if any(
        resolve_key(k) == "manuscript" for k in keys) else None
    add("manuscript_delivered",
        isinstance(man, dict) and bool(man.get("text")) and man.get("text") != man.get("path"),
        "manuscript 字段是正文内容（%s 字符）" % (len(man.get("text", "")) if isinstance(man, dict) else 0))
    refs = None
    for k in keys:
        if resolve_key(k) == "references":
            refs = delivered.get(k)
            break
    add("references_match_entries",
        isinstance(refs, list) and len(refs) == ctx["n_entries"],
        "文献表 %s 条 / 去重后 %d 条" % (len(refs) if isinstance(refs, list) else "—", ctx["n_entries"]))
    markers = sorted({int(m) for m in re.findall(r"\[(\d{1,3})\]", ctx["revised"])})
    dangling = set(r.get("dangling") or [])
    unknown = [m for m in markers if m > ctx["n_entries"] and m not in dangling]
    add("markers_traceable", not unknown,
        "无归属编号：%s" % (unknown or "无"))
    ns = sorted(set(ctx["mapping"].values()))
    add("numbers_continuous",
        (not ns) or ns == list(range(1, len(ns) + 1)),
        "新编号 %s" % (("1..%d" % len(ns)) if ns == list(range(1, len(ns) + 1)) else ns))
    add("dedupe_basis_recorded",
        all(g.get("basis") and g.get("merged") for g in ctx["groups"]),
        "合并 %d 组，全部带依据" % len(ctx["groups"]) if all(
            g.get("basis") and g.get("merged") for g in ctx["groups"]) else "有合并缺依据")
    add("dangling_disclosed",
        all(any(str(d) in json.dumps(u, ensure_ascii=False) for u in ctx["uncertainty"])
            or str(d) in json.dumps(r.get("dangling"), ensure_ascii=False) for d in dangling),
        "悬空引用 %s 已在 check.json 中披露" % (sorted(dangling) or "无"))
    add("missing_declared", not unmapped or bool(ctx["uncertainty"]),
        "无从映射字段：%s" % ([u["field"] for u in unmapped] or "无"))
    hard = {"required_fields_present", "contract_coverage", "manuscript_delivered",
            "references_match_entries", "markers_traceable", "numbers_continuous"}
    passed = [c for c in checks if c["status"] == "pass"]
    case_status = "complete"
    if missing:
        case_status = "blocked"
    elif any(c["status"] == "fail" for c in checks if c["name"] in hard):
        case_status = "incomplete"
    elif len(passed) < len(checks):
        case_status = "incomplete"
    return checks, case_status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--manuscript", default=None)
    ap.add_argument("--library", action="append", default=None)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--format", default="gbt7714", choices=["gbt7714", "plain"])
    ap.add_argument("--insert", default=None,
                    help="插入计划 json：{\"items\":[{\"anchor\":\"句子片段\",\"key\":\"bib key\"}]}")
    ap.add_argument("--answers", default=None,
                    help="只用于合同的判断类字段：{\"answers\":{\"字段名\":\"作答内容\"}}")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    case_path = args.case if args.case and os.path.exists(args.case) else None
    _, ctx = pk.load_case(case_path) if case_path else ({}, {"case_id": "case", "contract": {}, "base": os.getcwd()})
    contract = ctx.get("contract") or {}
    case_id = ctx.get("case_id", "case")

    doc_path, lib_paths = (args.manuscript, args.library or []) if args.manuscript else find_inputs(ctx)
    if not doc_path or not os.path.exists(doc_path):
        pk.emit_result(os.path.join(args.out, "result.json"), case_id, "failed",
                       {"reason": "no_manuscript", "searched": ctx.get("base")},
                       uncertainty=[{"item": "manuscript not found", "impact": "nothing to check"}],
                       contract=contract)
        return 2

    text, out_ext, in_ext = load_manuscript(doc_path)
    entries = ck.load_library(lib_paths)
    uncertainty = []
    if not entries:
        uncertainty.append({"item": "no bibliography parsed",
                            "impact": "citation resolution impossible; numbers left untouched"})

    merged, groups = ck.dedupe(entries) if entries else ([], [])
    by_key = {e.get("key"): e for e in entries if e.get("key")}
    by_old = {e.get("old_index"): e for e in entries}
    insertions, insert_missed = [], []
    if args.insert:
        try:
            plan = json.load(open(args.insert, encoding="utf-8"))
        except (OSError, ValueError) as e:
            plan = {"items": []}
            insert_missed = [{"index": -1, "reason": "insert plan unreadable: %s" % e}]
        pre_style = "latex" if re.search(r"\\cite\{", text) else "numeric"
        text, insertions, insert_missed = apply_insertions(
            text, plan.get("items") or plan.get("insert") or [], by_key, by_old, pre_style)
    cits = ck.scan_citations(text)
    styles = sorted({c["kind"] for c in cits})
    style = "numeric" if "numeric" in styles else ("latex" if "latex" in styles else
                                                   ("author-year" if "author-year" in styles else "none"))

    mapping, unresolved, order = {}, [], []
    revised, map_rows = text, []
    by_old = {}
    for e in merged:
        for a in (e.get("aliases") or []):
            if a:
                by_old[a] = e
    if style == "numeric" and merged:
        revised, mapping, unresolved, order = ck.renumber(text, cits, by_old)
        for idx, new in sorted(mapping.items(), key=lambda kv: kv[1]):
            e = merged[idx - 1]
            map_rows.append({"old": e.get("old_index"), "new": new, "key": e.get("key"),
                             "title": e["fields"].get("title", "")[:90]})
    elif style == "latex" and merged:
        by_key = {e.get("key"): e for e in merged}
        for c in cits:
            for k in c.get("keys", []):
                if k not in by_key:
                    unresolved.append(k)
                elif k not in mapping:
                    mapping[k] = len(order) + 1
                    order.append(k)
    elif style == "author-year" and merged:
        for c in cits:
            surname, year = c["authors"][0].lower(), c["year"]
            hit = [e for e in merged
                   if year == str(e["fields"].get("year", ""))
                   and surname in (e["fields"].get("author", "") or "").lower()]
            if not hit:
                unresolved.append(f"{c['authors'][0]} {year}")
            elif hit[0]["index"] not in mapping.values():
                mapping[hit[0]["index"]] = len(order) + 1
                order.append(hit[0]["index"])

    # 输出稿件
    revised_path = os.path.join(args.out, f"manuscript_revised.{out_ext}")
    with open(revised_path, "w", encoding="utf-8") as f:
        f.write(revised)

    # 文末表：numeric/latex 按新编号排序，其余保持原序
    if style in ("numeric", "latex") and order:
        if style == "numeric":
            ordered = [merged[i - 1] for i in order]
        else:
            by_key = {e.get("key"): e for e in merged}
            ordered = [by_key[k] for k in order if k in by_key]
    # 文献表覆盖**全部条目**：被引的按新编号排序，未被引用的另起一段保留（不丢条目）
    cited_ids = {id(merged[i - 1]) for i in mapping
                 if isinstance(i, int) and 1 <= i <= len(merged)}
    if style == "numeric" and order:
        ordered = [merged[i - 1] for i in order]
    elif style == "latex" and order:
        by_key = {e.get("key"): e for e in merged}
        ordered = [by_key[k] for k in order if k in by_key]
    elif style == "author-year":
        ordered = merged                      # 著者-出版年制按库序保留，不做编号重排
    else:
        ordered = []                          # 数字制但正文一个标记都没有：全部按未引用处理
    uncited_entries = [e for e in merged if id(e) not in {id(e2) for e2 in ordered}]

    def ref_line(e):
        if args.format == "gbt7714":
            return ck.format_gbt7714(e)
        return (f"{e['fields'].get('author','')}. {e['fields'].get('title','')}. "
                f"{e['fields'].get('journal','')}, {e['fields'].get('year','')}.")

    # 文献表覆盖**全部条目**：被引的按新编号排序，未被引用的另起一段保留（不丢条目）
    ref_lines, ref_records = [], []
    for i, e in enumerate(ordered, 1):
        line = ref_line(e)
        ref_lines.append(f"[{i}] {line}")
        ref_records.append({"index": i, "key": e.get("key"),
                            "title": (e["fields"].get("title") or "")[:120],
                            "doi": e["fields"].get("doi") or "",
                            "cited": True, "text": line})
    if uncited_entries:
        ref_lines.append("")
        ref_lines.append("# 以下条目在正文中没有引用标记，保留在表内以便人工处置（不参与编号）")
        for e in uncited_entries:
            line = ref_line(e)
            ref_lines.append(f"— {line}")
            ref_records.append({"index": None, "key": e.get("key"),
                                "title": (e["fields"].get("title") or "")[:120],
                                "doi": e["fields"].get("doi") or "",
                                "cited": False, "text": line})
    refs_path = os.path.join(args.out, "references_gbt7714.txt" if args.format == "gbt7714" else "references.txt")
    with open(refs_path, "w", encoding="utf-8") as f:
        f.write("\n".join(ref_lines) + "\n")

    bib_path = os.path.join(args.out, "references_deduped.bib")
    with open(bib_path, "w", encoding="utf-8") as f:
        for e in ordered + uncited_entries:
            f.write(render_bib(e) + "\n\n")

    report = ck.check_entries(merged, cits, mapping, unresolved, groups)
    for m in insert_missed:
        report["issues"].append({"level": "error", "kind": "insert_anchor_not_found",
                                 "detail": m})
    if insert_missed:
        report["status"] = "fail"
    report["style"] = style
    report["input_format"] = in_ext
    report["candidates_needing_citation"] = candidate_sentences(text)
    map_path = os.path.join(args.out, "citation_map.json")
    with open(map_path, "w", encoding="utf-8") as f:
        json.dump({"style": style, "renumbered": map_rows, "merged": groups,
                   "order": order, "unresolved": unresolved,
                   "insertions": insertions, "insert_missed": insert_missed},
                  f, ensure_ascii=False, indent=1)

    check = {"schema": "citekit/check/v1", **report}
    check_path = os.path.join(args.out, "check.json")
    with open(check_path, "w", encoding="utf-8") as f:
        json.dump(check, f, ensure_ascii=False, indent=1)

    if style == "docx" or in_ext == "docx":
        uncertainty.append({"item": "docx input converted to Markdown, original .docx not rewritten",
                            "impact": "apply the revised text back in Word; numbering map is provided"})
    if style == "author-year":
        uncertainty.append({"item": "author-year style kept as-is",
                            "impact": "no renumbering; only resolution check performed"})
    if style == "latex":
        uncertainty.append({"item": "LaTeX \\cite keys kept; numbering left to the bibliography style",
                            "impact": "use references_deduped.bib and citation_map.json to update the .bbl"})
    # 两条恒定限制：不联网、不做挂载判断。始终写明，避免"没有不确定项"的错误印象。
    uncertainty.append({"item": "DOI existence not verified online",
                        "impact": "only format and cross-entry consistency were checked"})
    uncertainty.append({"item": "which claim needs a citation is a scholarly judgement",
                        "impact": "candidates are listed in check.json but never inserted automatically"})

    status = "ok"
    if not merged:
        status = "failed"
    elif report["status"] == "fail" or unresolved:
        status = "partial"

    evidence = [{"kind": "renumber", "old": r["old"], "new": r["new"],
                 "title": r["title"]} for r in map_rows[:20]]
    evidence += [{"kind": "dedupe", "kept": g.get("kept"), "merged": g.get("merged"),
                  "basis": g.get("basis")} for g in groups[:10]]
    evidence += [{"kind": "insert", "anchor": r["anchor"], "key": r["key"],
                  "old": r["old"], "before": r["before"], "after": r["after"]}
                 for r in insertions[:20]]

    # ---- 交付层：合同字段交内容 + 交付核验 + 两个独立状态 ----
    answers = {}
    if args.answers and os.path.exists(args.answers):
        try:
            raw = json.load(open(args.answers, encoding="utf-8"))
            answers = raw.get("answers") if isinstance(raw, dict) and "answers" in raw else raw
            answers = answers if isinstance(answers, dict) else {}
        except (OSError, ValueError) as e:
            uncertainty.append({"item": "answers file unreadable: %s" % e,
                               "impact": "question fields were left unanswered"})

    base_result = {}
    ctx = {"case_id": case_id, "status": status, "style": style,
           "spec": "GB/T 7714-2015" if args.format == "gbt7714" else "plain",
           "revised": revised, "revised_name": os.path.basename(revised_path),
           "refs_name": os.path.basename(refs_path), "out_ext": out_ext,
           "report": report, "entries": entries, "merged": merged, "groups": groups,
           "map_rows": map_rows, "insertions": insertions, "unresolved": unresolved,
           "candidates": report["candidates_needing_citation"], "uncertainty": uncertainty,
           "ordered": ordered, "ref_lines": ref_lines, "ref_records": ref_records,
           "uncited_entries": uncited_entries, "mapping": mapping,
           "n_entries": len(merged), "n_in": len(entries), "n_cites": len(cits),
           "case_status": "incomplete", "base_result": base_result}

    delivered, missing, unmapped = deliver_contract(contract, ctx, answers)
    checks, case_status = verify_delivery(contract, delivered, ctx, missing, unmapped)
    ctx["case_status"] = case_status
    if missing:
        uncertainty.append({"item": "contract fields not answered: %s"
                                    % ", ".join(m["field"] for m in missing),
                            "impact": "those fields carry no result and must be answered by the caller"})
    if unmapped:
        uncertainty.append({"item": "contract fields with no artifact to map: %s"
                                    % ", ".join(m["field"] for m in unmapped),
                            "impact": "listed so the reviewer can see what was not produced"})

    review_path = os.path.join(args.out, "review.md")
    with open(review_path, "w", encoding="utf-8") as f:
        f.write(review_text(ctx))
    if "review" not in delivered and any(resolve_key(k) == "review" for k in (contract or {})):
        delivered["review"] = {"path": "review.md", "text": review_text(ctx)}

    verification = {"schema": "citekit/verification/v1", "version": DELIVERY_VERSION,
                    "case_id": case_id, "case_status": case_status,
                    "run_status": status,
                    "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
                    "checks_total": len(checks), "checks": checks,
                    "missing_information": missing, "unmapped_fields": unmapped}
    ver_path = os.path.join(args.out, "verification.json")
    with open(ver_path, "w", encoding="utf-8") as f:
        json.dump(verification, f, ensure_ascii=False, indent=1)

    artifacts = [(revised_path, "manuscript", "text/markdown"),
                 (refs_path, "bibliography", "text/plain"),
                 (bib_path, "bibliography_bibtex", "text/plain"),
                 (map_path, "citation_map", "application/json"),
                 (check_path, "self_check", "application/json"),
                 (review_path, "review", "text/markdown"),
                 (ver_path, "verification", "application/json")]

    result = pk.emit_result(os.path.join(args.out, "result.json"), case_id, status,
                            {"entries_in": len(entries),
                             "entries_after_dedupe": len(merged),
                             "duplicates_merged": len(groups),
                             "citations": len(cits),
                             "renumbered": len(map_rows),
                             "inserted": len(insertions),
                             "insert_missed": len(insert_missed),
                             "unresolved": len(unresolved),
                             "uncited": report["uncited"]},
                            evidence=evidence,
                            uncertainty=uncertainty,
                            artifacts=artifacts,
                            contract=None,
                            extra_top={"run_status": status, "case_status": case_status,
                                       "verification": verification,
                                       "check_summary": {k: report[k] for k in
                                                         ("status", "n_entries", "n_cited", "dangling")}})
    # 合同字段一律交内容（在 emit_result 写出后再补，避免被 default 覆盖）
    result.update(delivered)
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print(json.dumps({"run_status": status, "case_status": case_status, "style": style,
                      "entries": len(entries), "after_dedupe": len(merged),
                      "citations": len(cits), "renumbered": len(map_rows),
                      "checks": "%d/%d" % (verification["checks_passed"],
                                           verification["checks_total"]),
                      "issues": len(report["issues"])}, ensure_ascii=False))
    if missing:
        return 2
    return 0


def render_bib(e):
    f = dict(e.get("fields") or {})
    f.pop("_text", None)
    etype = e.get("type") or "misc"
    key = e.get("key") or "ref"
    lines = [f"@{etype}{{{key},"]
    for k, v in f.items():
        if v:
            lines.append(f"  {k} = {{{v}}},")
    lines.append("}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
