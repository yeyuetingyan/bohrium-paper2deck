#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tex_prep —— LaTeX 工程的第一步与第二步：确定性解析 + 采样清单（不调用任何模型）。

用法：
    python tex_prep.py --case /input/case.json --out /app/work
    python tex_prep.py --case /input/case.json --out /app/work --sample-only

产出（全部写进 --out 目录）：
    files.json        工程文件清单（角色、大小、行数、编码）
    project.json      工程结构：documentclass、宏包与顺序、\\input 树、环境、表格、数学区域
    labels.json       标签与引用对账
    citations.json    引用与文献库对账
    bib.json          文献库条目
    numbers.json      不可变成分（数值/引用/标签/公式/URL/DOI）
    issues.jsonl      确定性发现的问题（带文件、行号、证据、建议）
    checklist_draft.json  模板必填项候选
    toolchain.json    TeX 工具链探测结果
    sampling.json     第二步：按清单采到的可引用事实（每类"用了没、为什么"）
    sampling.md       同上的可读版
    structure.md      人/Agent 读的工程概览（含必须保留的成分与问题清单）
    prep.json         {status, reason?, hint?, counts, next_step}
    prep_check.json   抽取自检

退出码：0 正常；2 材料不可用（reason 写在 prep.json）。

`--sample-only` 只跑第二步（解析 + 采样）并立即返回，用于"先摸清材料再动笔"。
"""

import argparse
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import texkit as tk  # noqa: E402

VERSION = "tex_prep/1.0"

ENV_ISSUE_LEVEL = {"unclosed_env": "high", "end_without_begin": "high"}

TEMPLATE_FIELDS = {
    "title": r"\\title\s*\{",
    "author": r"\\author\s*\{",
    "abstract": r"\\begin\s*\{abstract\}",
    "keywords": r"\\(keywords|begin\s*\{keywords\})",
    "maketitle": r"\\maketitle",
    "section": r"\\section\s*[\*{]?",
    "bibliography": r"\\(bibliography|addbibresource|begin\s*\{thebibliography\})",
}

PLACEHOLDER_RE = re.compile(r"\b(TODO|FIXME|XXX|TBD|待补|待定|占位)\b")
# 论文里常见的 `\newcommand\todo{...}` / `\todo{...}` 宏是作者自己的批注工具，不是占位符；
# 大写 TODO 才算占位标记（原先用 re.I，把 `\newcommand\todo` 也算了进去）。
PLACEHOLDER_IGNORE_RE = re.compile(r"\\newcommand\s*\\?(?:todo|fixme|tbd)\b")
HYPERREF_ORDER_NOTE = (
    "hyperref 通常应最后加载；cleveref 应在 hyperref 之后加载，否则交叉引用格式会失效。",
)

# ── 采样清单（第二步）：材料里"可以被引用的事实"分几类、从哪里取 ─────────────────────
SAMPLING_CATEGORIES = (
    ("tex_body", "正文段落与章节标题", "主文件与 \\input 进来的 .tex 正文"),
    ("tex_tables", "表格（table/tabular 与列数）", "\\begin{tabular} 环境、列格式、行数"),
    ("tex_figures", "图与题注", "figure 环境、\\caption、\\includegraphics 文件名"),
    ("tex_math", "公式（行内与编号）", "$...$ / \\begin{equation} 区域"),
    ("bib_refs", "文献条目", ".bib / .bbl / thebibliography 里的每一条"),
    ("data_files", "数据文件", ".csv/.tsv/.json/.dat 等数据表的行列或键"),
    ("logs", "运行日志与输出", ".log/.out 与含日志标记的文本里的错误行"),
    ("code", "脚本与代码", ".py/.m/.R/.sh/.jl 等可复现脚本"),
    ("appendix", "附录与补充材料", "\\appendix 或 Appendix/Supplementary 小节"),
)
DATA_EXTS = (".csv", ".tsv", ".tab", ".dat", ".json", ".yaml", ".yml", ".npy", ".npz", ".xlsx", ".xls")
CODE_EXTS = (".py", ".m", ".r", ".jl", ".sh", ".c", ".cpp", ".f90", ".ipynb")
LOG_EXTS = (".log", ".out", ".err", ".blg")
LOG_LINE_RE = re.compile(r"(^!|\bError\b|\berror\b|not found|Undefined control sequence|"
                         r"LaTeX Warning|\bWarning\b)", re.M)
APPENDIX_RE = re.compile(r"\\appendix\b|\\section\*?\s*\{\s*(Appendix|附录|Supplementary)", re.I)
FIGURE_CAPTION_RE = re.compile(r"\\caption\s*\{\s*([^}]{0,160})")
INCLUDEGRAPHICS_RE = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{\s*([^}]+)\}")
SECTION_RE = re.compile(r"\\(section|subsection)\*?\s*\{\s*([^}]{0,120})\}")
SAMPLING_SCHEMA = "tex-sampling/1.0"


def read_project(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _dirs, names in os.walk(p):
                for n in sorted(names):
                    files.append(os.path.join(root, n))
        elif os.path.exists(p):
            files.append(p)
    seen = set()
    out = []
    for f in files:
        ap = os.path.abspath(f)
        if ap in seen:
            continue
        seen.add(ap)
        ext = os.path.splitext(f)[1].lower()
        text, note = ("", "")
        if ext in tk.TEXT_EXTS:
            text, note = tk.read_text_any(f)
        elif ext not in (".tex", ".bib", ".bbl", ".cls", ".sty", ".bst", ".png", ".jpg", ".jpeg",
                         ".pdf", ".eps", ".svg", ".log", ".aux", ".blg", ".gz", ".zip"):
            # 其它扩展名（.docx/.doc/.odt…）走通用读取，失败时给出 unreadable 说明，
            # 否则这类文件会被当成“无 note 的空文件”，把 unreadable 误判成 empty。
            text, note = tk.read_text_any(f)
        if not text and not note and os.path.getsize(ap) > 0:
            note = "unreadable:no_extractor"
        out.append({
            "path": ap,
            "rel": os.path.relpath(ap, os.path.dirname(paths[0]) if paths else ap),
            "ext": ext,
            "kind": ("tex" if ext == ".tex" else "bib" if ext == ".bib" else "bbl" if ext == ".bbl" else
                     "cls" if ext == ".cls" else "sty" if ext == ".sty" else
                     "log" if ext == ".log" else "other"),
            "text": text,
            "note": note,
            "lines": (text.count("\n") + 1) if text else 0,
        })
    return out


def pick_main(files, ctx):
    tex = [f for f in files if f["kind"] == "tex"]
    if not tex:
        return None
    # 0) case 明确指定了主文件（真实工程的主文件常常不叫 main.tex）
    want = (ctx or {}).get("main_file") or ""
    if want:
        wn = os.path.basename(want).lower()
        for f in tex:
            if os.path.basename(f["path"]).lower() == wn or f["rel"].replace("\\", "/").lower() == want.replace("\\", "/").lower():
                return f
    # 1) magic root 2) 含 \documentclass 3) 名字像 main 4) 最长
    for f in tex:
        if tk.magic_root(f["text"]):
            root = tk.magic_root(f["text"])
            for g in tex:
                if os.path.basename(g["path"]) == os.path.basename(root):
                    return g
    with_dc = [f for f in tex if "\\documentclass" in f["text"]]
    if with_dc:
        with_dc.sort(key=lambda f: (-len(f["text"])))
        return with_dc[0]
    named = [f for f in tex if os.path.basename(f["path"]).lower() in
             ("main.tex", "paper.tex", "manuscript.tex", "article.tex", "document.tex", "ms.tex")]
    if named:
        return named[0]
    tex.sort(key=lambda f: -len(f["text"]))
    return tex[0]


def walk_inputs(main, files):
    """按 \\input/\\include 展开包含树，返回 (tree, missing)。"""
    by_name = {}
    for f in files:
        by_name[os.path.basename(f["path"])] = f
        by_name[os.path.splitext(os.path.basename(f["path"]))[0]] = f
    tree = []
    missing = []
    seen = set()

    def rec(node, depth):
        if depth > 8 or node["path"] in seen:
            return
        seen.add(node["path"])
        tree.append({"path": node["rel"], "depth": depth})
        for inc in tk.inputs(node["text"]):
            t = inc["target"]
            cand = by_name.get(os.path.basename(t)) or by_name.get(os.path.splitext(os.path.basename(t))[0])
            if not cand:
                missing.append({"target": t, "from": node["rel"], "line": inc["line"]})
                continue
            rec(cand, depth + 1)

    rec(main, 0)
    return tree, missing


def check_package_order(pkgs):
    names = [p["name"] for p in pkgs]
    issues = []
    if "hyperref" in names:
        idx = names.index("hyperref")
        after = [n for n in names[idx + 1:] if n in ("cleveref", "nameref")]
        if after:
            issues.append({"kind": "package_order", "level": "medium",
                           "detail": "%s 在 hyperref 之后加载" % "、".join(after),
                           "hint": HYPERREF_ORDER_NOTE[0]})
        later = [n for n in names[idx + 1:] if n in ("geometry", "babel", "polyglossia", "fontenc")]
        if later:
            issues.append({"kind": "package_order", "level": "low",
                           "detail": "%s 加载在 hyperref 之后" % "、".join(later),
                           "hint": "这些宏包建议放在 hyperref 之前，避免选项被覆盖。"})
    if "graphicx" not in names and "\\includegraphics" in "":
        pass
    return issues


def check_tables(files):
    issues = []
    for f in files:
        if f["kind"] != "tex" or not f["text"]:
            continue
        src = tk.strip_comments(f["text"])
        for t in tk.tables(f["text"]):
            if t["ncols"] and t["rows"]:
                # 用这张表**自己的**正文（别重新 search 整个文件，否则会拿到第一张表的正文）
                body = t.get("body")
                if body:
                    bad = []
                    for i, row in enumerate(re.split(r"\\\\", body), 1):
                        row = row.strip()
                        if not row or row.startswith("\\hline") or row.startswith("\\toprule") or "&" not in row:
                            continue
                        n = tk.count_cells(row)
                        # LaTeX 只在"单元格**多于**声明列数"时报 Extra alignment tab；
                        # 少给几格是合法的（后面自动留空），真实论文里到处都是，
                        # 所以只报"多"，不报"少"。
                        if n > t["ncols"]:
                            bad.append({"row": i, "cells": n})
                    if bad:
                        issues.append({"kind": "table_column_mismatch", "level": "high",
                                       "file": f["rel"], "line": t["line"],
                                       "detail": "%s 声明 %d 列，但有行给出更多单元格：%s" %
                                                 (t["env"], t["ncols"], bad[:5]),
                                       "hint": "多余单元格会让 LaTeX 报 'Extra alignment tab'；补齐列声明或合并多余 &。"})
            if not t["has_hlines"]:
                issues.append({"kind": "table_no_rules", "level": "low", "file": f["rel"], "line": t["line"],
                               "detail": "%s 没有 \\hline/\\toprule 等横线" % t["env"],
                               "hint": "学术表格一般用三线表（booktabs 的 \\toprule/\\midrule/\\bottomrule）。"})
    return issues


def check_math(files):
    issues = []
    for f in files:
        if f["kind"] != "tex" or not f["text"]:
            continue
        src = tk.strip_comments(f["text"])
        dollars = len(re.findall(r"(?<!\\)\$", src))
        if dollars % 2:
            issues.append({"kind": "unbalanced_math", "level": "high", "file": f["rel"],
                           "detail": "$ 数量为奇数（%d），数学模式可能未闭合" % dollars,
                           "hint": "检查缺失的 $，或用 \\[ \\] / equation 环境替代。"})
        for m in tk.math_regions(f["text"]):
            if m["kind"] == "environment" and m["numbered"]:
                seg = src[m["line"]: m["line"] + 400] if m["line"] else ""
                head = src.split("\n")[max(0, (m["line"] or 1) - 1): (m["line"] or 1) + 30]
                if "\\label" not in "\n".join(head):
                    issues.append({"kind": "numbered_equation_without_label", "level": "medium",
                                   "file": f["rel"], "line": m["line"],
                                   "detail": "带编号的 %s 环境没有 \\label，正文无法引用" % m["env"],
                                   "hint": "给公式加 \\label{eq:...} 并在正文用 \\eqref 引用。"})
    return issues


def check_tex_files(files):
    issues = []
    for f in files:
        if f["kind"] != "tex" or not f["text"]:
            continue
        for b in tk.brace_balance(f["text"]):
            issues.append({"kind": "brace_unbalanced", "level": "high", "file": f["rel"],
                           "line": b.get("line"), "col": b.get("col"), "char": b.get("char"),
                           "detail": "花括号不配对（%s，depth=%s）" % (b.get("char"), b.get("depth")),
                           "hint": "按行号定位，补齐或删除多余的 { }。"})
        _envs, problems = tk.environments(f["text"])
        for p in problems:
            issues.append({"kind": p["kind"], "level": ENV_ISSUE_LEVEL.get(p["kind"], "high"),
                           "file": f["rel"], "line": p.get("line"), "env": p.get("env"),
                           "detail": "环境 %s 未正确配对" % p.get("env"),
                           "hint": "每个 \\begin{env} 必须有对应的 \\end{env}。"})
        clean_src = tk.strip_comments(f["text"])
        for ph in PLACEHOLDER_RE.finditer(clean_src):
            ln, _ = tk.line_of_index(f["text"], ph.start())
            line_txt = f["text"].split("\n")[max(0, ln - 1)] if ln else ""
            if PLACEHOLDER_IGNORE_RE.search(line_txt):
                continue
            issues.append({"kind": "placeholder_left", "level": "medium", "file": f["rel"], "line": ln,
                           "detail": "残留占位标记 %s" % ph.group(1), "hint": "交付前清掉占位或改成正式内容。"})
    return issues


def check_refs_cites(files, bib_entries):
    labels, refs, cites = [], [], []
    for f in files:
        if f["kind"] != "tex" or not f["text"]:
            continue
        for l in tk.labels(f["text"]):
            l["file"] = f["rel"]
            labels.append(l)
        for r in tk.refs(f["text"]):
            r["file"] = f["rel"]
            refs.append(r)
        for c in tk.citations(f["text"]):
            c["file"] = f["rel"]
            cites.append(c)
    label_keys = {l["key"] for l in labels}
    bib_keys = {e["key"] for e in bib_entries}
    cited = {c["key"] for c in cites}
    used = {r["key"] for r in refs}
    issues = []
    for r in refs:
        if r["key"] not in label_keys:
            issues.append({"kind": "undefined_ref", "level": "high", "file": r["file"], "line": r["line"],
                           "detail": "\\%s{%s} 引用了不存在的 label" % (r["command"], r["key"]),
                           "hint": "补 \\label{%s} 或修正键名。" % r["key"]})
    for c in cites:
        if c["key"] not in bib_keys:
            issues.append({"kind": "undefined_citation", "level": "high", "file": c["file"], "line": c["line"],
                           "detail": "\\%s{%s} 在文献库里找不到" % (c["command"], c["key"]),
                           "hint": "补 bib 条目或修正键名。"})
    for l in labels:
        if l["key"] not in used:
            issues.append({"kind": "unused_label", "level": "low", "file": l["file"], "line": l["line"],
                           "detail": "label %s 没有被任何地方引用" % l["key"], "hint": "删除或补引用。"})
    for e in bib_entries:
        if e["key"] not in cited:
            issues.append({"kind": "uncited_bib_entry", "level": "low", "file": "references.bib",
                           "line": e.get("line"),
                           "detail": "文献 %s 未被正文引用" % e["key"], "hint": "引用它，或从库里删除。"})
    return {"labels": labels, "refs": refs, "citations": cites,
            "issues": issues,
            "summary": {"labels": len(labels), "refs": len(refs), "citations": len(cites),
                        "bib_entries": len(bib_entries),
                        "undefined_refs": len([i for i in issues if i["kind"] == "undefined_ref"]),
                        "undefined_citations": len([i for i in issues if i["kind"] == "undefined_citation"])}}


def check_template(files, main):
    src = main["text"] if main else ""
    items = []
    for name, pat in TEMPLATE_FIELDS.items():
        found = bool(re.search(pat, tk.strip_comments(src)))
        items.append({"id": name, "requirement": name, "present": found,
                      "evidence": "" if not found else "matched: %s" % pat})
    cls = tk.document_class(src) if main else None
    engine = tk.magic_engine(src) if main else None
    return {"documentclass": cls, "magic_engine": engine, "items": items,
            "missing": [i["requirement"] for i in items if not i["present"]]}


def check_encoding(files, main, engine):
    """只报真正会编译失败的情形：CJK 字符却没有 ctex/xeCJK/fontspec，或明确声明了不支持该字符的引擎。

    现代 pdfLaTeX（TeX Live 2018+ / MiKTeX 同代）默认 UTF-8 输入，`°C`、`±`、`ε`（数学模式或文本）
    这类 Latin-1/希腊字母不会再报错，因此**不**把它们当问题——避免把好稿子判错。
    """
    suspects = []
    for f in files:
        if f["kind"] != "tex" or not f["text"]:
            continue
        src = tk.strip_comments(f["text"])
        cjk = re.findall(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]", src)
        if not cjk:
            continue
        pkgs = {p["name"] for p in tk.packages(f["text"])}
        if pkgs & {"ctex", "xeCJK", "fontspec", "CJK", "ctexart"}:
            continue
        suspects.append({"file": f["rel"], "sample": "".join(sorted(set(cjk))[:8])})
    if not suspects:
        return []
    eng = (engine or "").lower()
    hint = ("检测到中文字符但未加载中文支持：改用 XeLaTeX/LuaLaTeX + xeCJK/fontspec，"
            "或加载 ctex 宏包（当前推荐引擎 %s）。" % (eng or "未声明"))
    return [{"kind": "cjk_without_support", "level": "high", "file": s["file"],
             "detail": "出现中文字符（%s）但未加载 ctex/xeCJK/fontspec" % s["sample"], "hint": hint}
            for s in suspects]


def recommend_engine(main, files, ctx):
    magic = tk.magic_engine(main["text"]) if main else None
    if magic:
        return {"engine": magic, "reason": "源码里的 %!TEX program 指定", "source": "magic"}
    if ctx.get("engine"):
        return {"engine": ctx["engine"], "reason": "case.json 指定", "source": "case"}
    joined = "\n".join(f["text"] for f in files if f["kind"] == "tex" and f["text"])
    pkgs = {p["name"] for p in tk.packages(joined)}
    if pkgs & {"fontspec", "xeCJK"} or re.search(r"[\u4e00-\u9fff]", joined):
        return {"engine": "xelatex", "reason": "用了 fontspec/xeCJK 或含中文", "source": "heuristic"}
    return {"engine": "pdflatex", "reason": "纯 ASCII 常规稿件", "source": "heuristic"}


def build_structure_md(main, files, project, refs_info, template, toolchain, issues, engine):
    out = []
    out.append("# LaTeX 工程概览\n")
    out.append("主文件：`%s`（%d 行）" % (main["rel"] if main else "(未找到)", main["lines"] if main else 0))
    out.append("工程文件：")
    for f in files:
        out.append("- `%s`  %s  %d B  %d 行%s" % (f["rel"], f["kind"], os.path.getsize(f["path"]),
                                                  f["lines"], ("  [%s]" % f["note"]) if f["note"] else ""))
    dc = project.get("documentclass")
    out.append("\n## 导言区")
    out.append("- documentclass：%s%s" % ((dc or {}).get("name", "（无）"),
                                          (" [%s]" % dc.get("options")) if dc and dc.get("options") else ""))
    names = [p["name"] for p in project.get("packages") or []]
    out.append("- 宏包（按加载顺序）：%s" % ("、".join(names) if names else "（无）"))
    out.append("- 推荐引擎：**%s**（%s）" % (engine.get("engine"), engine.get("reason")))
    out.append("\n## 结构")
    out.append("- 包含树：%s" % (project.get("include_tree") or "（无 \\input）"))
    out.append("- 环境 %d 个，表格 %d 个，数学区域 %d 处，标签 %d，引用 %d，文献条目 %d"
               % (len(project.get("environments") or []), len(project.get("tables") or []),
                  len(project.get("math_regions") or []), refs_info["summary"]["labels"],
                  refs_info["summary"]["citations"], refs_info["summary"]["bib_entries"]))
    out.append("\n## 工具链")
    out.append("- 可用引擎：%s" % (", ".join(toolchain.get("engines", {}).keys()) or "（本机无 TeX 引擎）"))
    out.append("- 文献工具：%s" % (", ".join(toolchain.get("bib_tools", {}).keys()) or "（无）"))
    out.append("\n## 模板必填项")
    for it in template["items"]:
        out.append("- [%s] %s" % ("x" if it["present"] else " ", it["requirement"]))
    out.append("\n## 必须原样保留的成分（改写时不得动）")
    out.append("- 数值与单位、`\\cite{...}`、`\\ref{...}`/`\\eqref{...}`、`\\label{...}`、公式、URL/DOI")
    out.append("\n## 确定性发现的问题（%d 条）" % len(issues))
    for i in issues[:80]:
        out.append("- [%s] %s%s %s：%s" % (i.get("level"), i.get("kind"),
                                           (" %s:%s" % (i.get("file"), i.get("line"))) if i.get("line") else "",
                                           "", i.get("detail")))
    out.append("\n## 下一步（Agent 要产出的六件交付物）")
    out.append("1. `revised.tex`：改好的主文件全文（可直接编译）")
    out.append("2. `changes.jsonl`：每处改动 {change_id, file, kind, before, after, reason, source}")
    out.append("3. `diagnosis.json`：每个问题的根因、修法与状态（fixed/accepted/needs_confirm）")
    out.append("4. `checklist.json`：模板必填项逐条对照")
    out.append("5. `source_map.json`：数值/引用/论断的来源定位")
    out.append("6. `compile_plan.json`：引擎、命令、轮次与预期产物")
    return "\n".join(out) + "\n"


def _count_lines(text):
    return text.count("\n") + 1 if text else 0


def _data_shape(path, text):
    """数据文件的"形状"：CSV 给行列，JSON 给键数，其它给行数。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv", ".tab", ".dat") and text:
        rows = [r for r in text.splitlines() if r.strip()]
        cols = max((len(re.split(r"[,\t;]", r)) for r in rows[:50]), default=0)
        return {"rows": len(rows), "columns": cols}
    if ext in (".json", ".yaml", ".yml") and text:
        try:
            obj = json.loads(text)
        except Exception:
            return {"rows": len([r for r in text.splitlines() if r.strip()]), "columns": 0}
        if isinstance(obj, dict):
            return {"keys": len(obj), "rows": len(obj)}
        if isinstance(obj, list):
            return {"rows": len(obj), "columns": 0}
        return {"rows": 1, "columns": 0}
    return {"rows": _count_lines(text), "columns": 0}


def sample_sources(files, project, refs_info, bib_entries, categories=None):
    """第二步：按清单逐类采样，把材料里的可引用事实连"出处"一起点出来。

    `categories=None` 走完整清单；传入受限清单时只采这几类——自检用它跑
    "只读正文与文献"的对照臂，证明按清单采样确实比随手读多拿到事实。

    返回的每一类都带 `used` 与 `reason`：**没用也要写清楚是"材料里没有"还是"有但没取到"**。
    """
    cats = list(categories) if categories else [c for c, _l, _w in SAMPLING_CATEGORIES]
    items = []
    seen_sources = set()

    def add(cat, source, where, value, kind, line=None):
        if cat not in cats:
            return
        items.append({"category": cat, "source": source, "where": where,
                      "value": value, "kind": kind, "line": line})
        seen_sources.add(source)

    for f in files:
        if not f.get("text"):
            continue
        rel, text, ext = f["rel"], f["text"], f["ext"]
        if f["kind"] == "tex":
            for m in SECTION_RE.finditer(tk.strip_comments(text)):
                add("tex_body", rel, "L%d" % tk.line_of_index(text, m.start())[0],
                    m.group(2).strip(), "section")
            for t in tk.tables(text):
                ncols = t.get("ncols") or 0
                line = t.get("line") or 0
                add("tex_tables", rel, "L%d" % line,
                    "tabular %s（%s 列）" % (t.get("env") or "tabular", ncols or "未知"),
                    "table", line)
            for m in FIGURE_CAPTION_RE.finditer(tk.strip_comments(text)):
                add("tex_figures", rel, "L%d" % tk.line_of_index(text, m.start())[0],
                    m.group(1).strip()[:120] or "(空题注)", "caption")
            for m in INCLUDEGRAPHICS_RE.finditer(tk.strip_comments(text)):
                add("tex_figures", rel, "L%d" % tk.line_of_index(text, m.start())[0],
                    os.path.basename(m.group(1).strip()), "graphic")
            for r in tk.math_regions(text):
                add("tex_math", rel, "L%d" % r.get("line", 0),
                    r.get("body", "")[:80], "math")
            if APPENDIX_RE.search(tk.strip_comments(text)):
                add("appendix", rel, "L1", "含附录/补充材料小节", "appendix")
        elif f["kind"] in ("bib", "bbl"):
            for e in tk.bib_entries(text) if f["kind"] == "bib" else tk.bbl_entries(text):
                add("bib_refs", rel, e.get("key", ""), e.get("key", ""), "bibkey")
        elif ext in DATA_EXTS:
            shape = _data_shape(rel, text)
            add("data_files", rel, "L1",
                "%s%s" % (rel, ("（%s 行 × %s 列）" % (shape.get("rows"), shape.get("columns"))
                                if "rows" in shape else "（%d 键）" % shape.get("keys", 0))), "data")
        elif ext in LOG_EXTS or (ext == ".txt" and LOG_LINE_RE.search(text or "")):
            hits = LOG_LINE_RE.findall(text or "")
            add("logs", rel, "L1", "%s（%d 条日志行）" % (rel, len(hits)), "log")
        elif ext in CODE_EXTS:
            add("code", rel, "L1", "%s（%d 行）" % (rel, _count_lines(text)), "code")
    # 附录也可能写在主文件之外的名字里（appendix.tex / supplement.tex）
    for f in files:
        base = os.path.basename(f["rel"]).lower()
        if base.startswith(("appendix", "supplement", "supplementary")) and f.get("text"):
            add("appendix", f["rel"], "L1", "补充材料文件 %s" % f["rel"], "appendix")

    per_cat = {}
    for cat, label, where in SAMPLING_CATEGORIES:
        rows = [i for i in items if i["category"] == cat]
        available = bool(rows)
        if cat not in cats:
            per_cat[cat] = {"label": label, "where": where, "items": 0,
                            "used": None, "reason": "本次运行未采集该类（对照臂）",
                            "available": available}
        elif available:
            per_cat[cat] = {"label": label, "where": where, "items": len(rows),
                            "used": True, "reason": "", "available": True}
        else:
            per_cat[cat] = {"label": label, "where": where, "items": 0, "used": False,
                            "reason": "材料里没有这类来源（已检查：%s）" % where,
                            "available": False}
    used = [c for c, v in per_cat.items() if v["used"] is True]
    skipped = [c for c, v in per_cat.items() if v["used"] is False]
    unrecorded = [c for c, v in per_cat.items() if v["used"] is None]
    return {
        "schema": SAMPLING_SCHEMA,
        "version": VERSION,
        "case_id": (project or {}).get("case_id"),
        "main_file": (project or {}).get("main"),
        "categories": per_cat,
        "items": items,
        "use_counts": {"used": len(used), "total": len([c for c in per_cat if per_cat[c]["used"] is not None])},
        "categories_used": used,
        "categories_absent": skipped,
        "unrecorded": unrecorded,
        "totals": {"items": len(items), "sources_used": len(seen_sources),
                   "files_read": len([f for f in files if f.get("text")])},
    }


def build_sampling_md(sampling):
    out = ["# 采样清单（第二步）", ""]
    t = sampling["totals"]
    out.append("材料里共采到 **%d** 条可引用事实，来自 **%d** 个文件；"
               "清单 %d 类中 **%d** 类取到内容。" % (t["items"], t["sources_used"],
                                                sampling["use_counts"]["total"],
                                                sampling["use_counts"]["used"]))
    out.append("")
    out.append("| 类别 | 说明 | 取到条数 | 用了没 | 备注 |")
    out.append("|---|---|---|---|---|")
    for cat, label, where in SAMPLING_CATEGORIES:
        v = sampling["categories"][cat]
        mark = {True: "✅ 用了", False: "❌ 没用", None: "—（未采集）"}[v["used"]]
        out.append("| `%s` | %s | %d | %s | %s |" % (cat, label, v["items"], mark,
                                                    v["reason"] or where))
    out.append("")
    out.append("## 逐条事实（写稿时每条数字/引用都要回到这里）")
    out.append("")
    for cat, label, _w in SAMPLING_CATEGORIES:
        rows = [i for i in sampling["items"] if i["category"] == cat]
        if not rows:
            continue
        out.append("### %s（%d）" % (label, len(rows)))
        out.append("")
        for i in rows[:40]:
            out.append("- `%s` %s — %s" % (i["source"], i["where"], str(i["value"])[:120]))
        if len(rows) > 40:
            out.append("- …（同类还有 %d 条，见 sampling.json）" % (len(rows) - 40))
        out.append("")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="LaTeX 工程确定性解析（第一步）")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--material", action="append", default=None)
    ap.add_argument("--out", default="/app/work")
    ap.add_argument("--max-files", type=int, default=300)
    ap.add_argument("--sample-only", action="store_true",
                    help="只跑第二步（解析 + 采样清单）并返回，不产出下一步任务清单")
    args = ap.parse_args(argv)

    out = args.out
    os.makedirs(out, exist_ok=True)
    prep = {"version": VERSION, "status": "ok", "reason": None, "hint": None, "counts": {},
            "next_step": []}
    if not os.path.exists(args.case):
        prep.update({"status": "failed", "reason": "no_case",
                     "hint": "找不到 case 文件：%s" % args.case})
        tk.dump_json(os.path.join(out, "prep.json"), prep)
        print(tk.pjson(prep))
        return 2

    case, ctx = tk.load_case(args.case)
    paths = list(args.material or []) or list(ctx.get("material_paths") or [])
    if not paths:
        prep.update({"status": "failed", "reason": "no_material",
                     "hint": "case.json 里没有材料文件，且目录下也没有 main.tex。"})
        tk.dump_json(os.path.join(out, "prep.json"), prep)
        print(tk.pjson(prep))
        return 2

    files = read_project(paths[: args.max_files])
    readable = [f for f in files if f["text"]]
    if not files:
        prep.update({"status": "failed", "reason": "no_material", "hint": "材料路径都读不到文件。"})
        tk.dump_json(os.path.join(out, "prep.json"), prep)
        print(tk.pjson(prep))
        return 2
    if not readable:
        # 语义分工：**空 = 文件里没有内容；unreadable = 有字节但抽不出文字层**。
        # read_project 给的 note 才是判据（'empty' / 'unreadable:...'），别用 text 是否为空反推。
        notes = [f.get("note") or "" for f in files]
        blanks = [f for f in files if (f.get("note") or "") == "empty"]
        if blanks and not any(n.startswith(("unreadable", "failed", "error")) for n in notes):
            names = "、".join(os.path.basename(f["path"]) for f in blanks[:3])
            prep.update({"status": "failed", "reason": "empty_material",
                         "hint": "材料文件是空的（%s）；补上正文内容再跑。" % names})
        else:
            shown = sorted({n for n in notes if n})
            prep.update({"status": "failed", "reason": "unreadable_material",
                         "hint": "材料存在但都没读出文字层：%s" % "；".join(shown[:3])})
        tk.dump_json(os.path.join(out, "prep.json"), prep)
        print(tk.pjson(prep))
        return 2
    if not [f for f in readable if f["kind"] == "tex"]:
        prep.update({"status": "failed", "reason": "no_tex",
                     "hint": "材料里没有 .tex 源码，无法进行 LaTeX 写作与编译。"})
        tk.dump_json(os.path.join(out, "prep.json"), prep)
        print(tk.pjson(prep))
        return 2

    main_stage = {}
    main_file = pick_main(readable, ctx)
    if main_file is None or "\\documentclass" not in main_file["text"]:
        # 仍继续，但记 high 问题
        main_stage["no_documentclass"] = True

    bib_files = [f for f in readable if f["kind"] == "bib"]
    bib_entries = []
    seen_bib_keys = set()
    for bf in bib_files:
        for e in tk.bib_entries(bf["text"]):
            e["source_file"] = bf["rel"]
            if e["key"] in seen_bib_keys:
                continue
            seen_bib_keys.add(e["key"])
            bib_entries.append(e)
    # `.bbl`（bibtex 产物）与正文里的 thebibliography：arXiv 源码包很常见，必须认，
    # 否则整篇引用会被判成"文献库里找不到"。
    for bf in readable:
        if bf["kind"] not in ("bbl", "tex") or not bf["text"]:
            continue
        for e in tk.bbl_entries(bf["text"], source=bf["rel"]):
            if e["key"] in seen_bib_keys:
                continue
            seen_bib_keys.add(e["key"])
            e["source_file"] = bf["rel"]
            bib_entries.append(e)
    # 也接受 case 内联 bib
    inline_bib = tk._first(case, ("bib", "bibtex", "bibliography")) if isinstance(case, dict) else None
    if isinstance(inline_bib, str) and "@" in inline_bib:
        for e in tk.bib_entries(inline_bib):
            e["source_file"] = "case.json:inline"
            if e["key"] in seen_bib_keys:
                continue
            seen_bib_keys.add(e["key"])
            bib_entries.append(e)

    include_tree, missing_inputs = walk_inputs(main_file, readable) if main_file else ([], [])
    project = {
        "main": main_file["rel"] if main_file else None,
        "documentclass": tk.document_class(main_file["text"]) if main_file else None,
        "packages": tk.packages(main_file["text"]) if main_file else [],
        "include_tree": include_tree,
        "missing_inputs": missing_inputs,
        "environments": tk.environments(main_file["text"])[0] if main_file else [],
        "tables": tk.tables(main_file["text"]) if main_file else [],
        "math_regions": tk.math_regions(main_file["text"]) if main_file else [],
        "bibliography_directives": tk.bibliography_directives(main_file["text"]) if main_file else {},
    }

    issues = []
    issues += check_tex_files(readable)
    issues += check_package_order(project["packages"])
    issues += check_tables(readable)
    issues += check_math(readable)
    for mi in missing_inputs:
        issues.append({"kind": "missing_input", "level": "high", "file": mi["from"], "line": mi["line"],
                       "detail": "\\input{%s} 对应的文件不在工程里" % mi["target"],
                       "hint": "补上被包含的文件，或把内容合并进主文件。"})
    if main_stage.get("no_documentclass"):
        issues.append({"kind": "no_documentclass", "level": "high",
                       "file": main_file["rel"] if main_file else "",
                       "detail": "找不到带 \\documentclass 的主文件", "hint": "确认主文件与 magic root 设置。"})
    refs_info = check_refs_cites(readable, bib_entries)
    issues += refs_info["issues"]
    sampling = sample_sources(
        readable,
        {"main": main_file["rel"] if main_file else None,
         "case_id": (case or {}).get("case_id") if isinstance(case, dict) else None},
        refs_info, bib_entries)
    template = check_template(readable, main_file)
    engine = recommend_engine(main_file, readable, ctx)
    issues += check_encoding(readable, main_file, engine.get("engine"))
    toolchain = tk.detect_toolchain()
    if not toolchain.get("available"):
        issues.append({"kind": "no_tex_engine", "level": "low", "file": "",
                       "detail": "本机未找到 TeX 引擎，无法在此环境编译",
                       "hint": "在有 TeX 的环境（或平台沙箱的 latex-compiler）里编译；本 Skill 会如实标注未编译。"})

    numbers = tk.protected_spans("".join(f["text"] for f in readable if f["kind"] == "tex"))
    by_file = {}
    for f in readable:
        if f["kind"] == "tex":
            by_file[f["rel"]] = tk.protected_spans(f["text"])
    numbers_doc = {
        "schema": "tex-numbers/1.0",
        "main_file": main_file["rel"] if main_file else None,
        "main": by_file.get(main_file["rel"], {}) if main_file else {},
        "by_file": by_file,
        "all": numbers,
    }

    tk.dump_json(os.path.join(out, "files.json"), [
        {k: v for k, v in f.items() if k != "text"} for f in files])
    tk.dump_json(os.path.join(out, "project.json"), project)
    tk.dump_json(os.path.join(out, "labels.json"), {"labels": refs_info["labels"], "refs": refs_info["refs"],
                                                    "summary": refs_info["summary"]})
    tk.dump_json(os.path.join(out, "citations.json"), {
        "citations": refs_info["citations"],
        "bib_keys": sorted({e["key"] for e in bib_entries}),
        "cited_keys": sorted({c["key"] for c in refs_info["citations"]}),
        "summary": refs_info["summary"]})
    tk.dump_json(os.path.join(out, "bib.json"), {"entries": bib_entries})
    tk.dump_json(os.path.join(out, "numbers.json"), numbers_doc)
    tk.dump_jsonl(os.path.join(out, "issues.jsonl"), issues)
    tk.dump_json(os.path.join(out, "checklist_draft.json"), template)
    tk.dump_json(os.path.join(out, "toolchain.json"), toolchain)
    tk.dump_json(os.path.join(out, "sampling.json"), sampling)
    tk.dump_text(os.path.join(out, "sampling.md"), build_sampling_md(sampling))

    if args.sample_only:
        prep["counts"] = {
            "files": len(files), "files_read": sampling["totals"]["files_read"],
            "facts": sampling["totals"]["items"], "sources_used": sampling["totals"]["sources_used"],
            "categories_used": sampling["use_counts"]["used"],
            "categories_checked": sampling["use_counts"]["total"],
            "categories_absent": len(sampling["categories_absent"]),
        }
        prep["next_step"] = [
            "读 sampling.md / sampling.json，逐类确认材料里能用的事实",
            "运行 make_skeleton.py 生成机器骨架（skeleton.tex / skeleton.json）",
            "按骨架逐节填写：每条数字、术语、引用都必须来自 sampling.json 里的条目",
        ]
        tk.dump_json(os.path.join(out, "prep.json"), prep)
        print(tk.pjson({"step": "sample", **prep["counts"]}))
        return 0

    levels = {"high": 0, "medium": 0, "low": 0}
    for i in issues:
        levels[i.get("level", "low")] = levels.get(i.get("level", "low"), 0) + 1
    prep["counts"] = {
        "files": len(files), "tex_files": len([f for f in files if f["kind"] == "tex"]),
        "bib_entries": len(bib_entries), "labels": refs_info["summary"]["labels"],
        "refs": refs_info["summary"]["refs"], "citations": refs_info["summary"]["citations"],
        "environments": len(project["environments"]), "tables": len(project["tables"]),
        "math_regions": len(project["math_regions"]), "issues": len(issues), "issues_by_level": levels,
        "engine": engine.get("engine"), "engine_source": engine.get("source"),
        "toolchain_available": bool(toolchain.get("available")),
        "facts": sampling["totals"]["items"], "sources_used": sampling["totals"]["sources_used"],
        "categories_used": sampling["use_counts"]["used"],
        "categories_checked": sampling["use_counts"]["total"],
    }
    prep["next_step"] = [
        "（第一步）读 structure.md 与 issues.jsonl，理解工程结构与全部问题",
        "（第二步）读 sampling.md：逐类确认材料里能用的事实，别凭印象写数字",
        "（第三步）python make_skeleton.py --work <out>：机器生成骨架，不由人预设",
        "（第四步）按骨架逐节填写，产出 revised.tex / changes.jsonl / diagnosis.json / "
        "checklist.json / source_map.json / compile_plan.json",
        "（第五步）运行 tex_assemble.py 核验与真编译，再用 answer_contract.py 交付合同字段",
    ]
    tk.dump_json(os.path.join(out, "prep.json"), prep)
    tk.dump_text(os.path.join(out, "structure.md"),
                 build_structure_md(main_file, files, project, refs_info, template, toolchain, issues, engine))
    tk.dump_json(os.path.join(out, "prep_check.json"), {
        "main_found": bool(main_file and "\\documentclass" in main_file["text"]),
        "bib_found": bool(bib_entries),
        "include_missing": len(missing_inputs),
        "issues_high": levels.get("high", 0),
        "engine_recommended": engine.get("engine"),
        "notes": ctx.get("notes") or [],
    })
    print(tk.pjson(prep["counts"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
