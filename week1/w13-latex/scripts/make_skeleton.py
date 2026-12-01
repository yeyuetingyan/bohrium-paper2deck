#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_skeleton —— 第三步：由采样结果**机器生成**骨架（不调用任何模型）。

用法：
    python make_skeleton.py --work /app/work [--out /app/work/skeleton.tex]

为什么要有这一步：骨架必须来自材料本身（主文件的导言区 + 材料里真实存在的章节标题），
而不是人手预设的"范文"。人预设的骨架会把答案一起带进来（题面明确禁止 prepared answers），
而机器骨架只带**结构与待填位置**：每个 `\\section` 后面跟一条 `% TODO(fill)` 标记，
写明这一节该用 sampling.json 里哪几类事实。

产出：
    skeleton.tex    可直接编译的空壳：材料自己的导言区 + 章节骨架 + TODO 标记
    skeleton.json   {schema, main_file, preamble_lines, sections[], todos, facts_available}

退出码：0 正常；2 缺采样结果或主文件（reason 写在 skeleton.json 的 reason 字段）。
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import texkit as tk  # noqa: E402

VERSION = "make_skeleton/1.0"
SCHEMA = "tex-skeleton/1.0"
BEGIN_DOC_RE = re.compile(r"\\begin\s*\{document\}")
SECTION_RE = re.compile(r"\\(section|subsection)\*?\s*\{\s*([^}]{0,120})\}")
END_DOC_RE = re.compile(r"\\end\s*\{document\}")


def load(work, name, default=None):
    path = os.path.join(work, name)
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def find_main(work, sampling):
    """files.json 里只存元信息（不含正文），所以这里返回记录 + 从磁盘读回的正文。"""
    files = load(work, "files.json", []) or []
    want = (sampling or {}).get("main_file") or ""
    rec = None
    for f in files:
        if f.get("rel") == want or os.path.basename(f.get("path", "")) == os.path.basename(want):
            rec = f
            break
    if rec is None:
        for f in files:
            if f.get("kind") == "tex":
                rec = f
                break
    if rec is None:
        return None, ""
    text, _note = tk.read_text_any(rec.get("path"))
    return rec, text or ""


def todo_for(section_title, categories, facts):
    """按标题里的关键词指路：这一节该翻 sampling.json 的哪几类。"""
    t = (section_title or "").lower()
    picks = []
    if any(k in t for k in ("method", "approach", "model", "algorithm", "方法")):
        picks += ["tex_math", "code", "data_files"]
    if any(k in t for k in ("result", "experiment", "evaluation", "结果", "实验")):
        picks += ["data_files", "tex_tables", "tex_figures", "logs"]
    if any(k in t for k in ("discussion", "conclusion", "limitation", "讨论", "结论")):
        picks += ["tex_figures", "bib_refs"]
    if any(k in t for k in ("related", "background", "introduction", "相关工作", "引言", "背景")):
        picks += ["bib_refs"]
    picks = [p for p in dict.fromkeys(picks) if (categories or {}).get(p, {}).get("used")]
    if not picks:
        picks = [c for c, v in (categories or {}).items() if v.get("used")][:3]
    counts = "，".join("%s(%d 条)" % (p, len([i for i in facts if i["category"] == p])) for p in picks)
    return ("%s：本节的事实只能从 sampling.json 的 %s 里取；找不到就写进 uncertainty，"
            "不要凭空补数字或引用。" % (section_title or "(无标题)", counts or "全部类别"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="由采样结果机器生成 LaTeX 骨架（第三步）")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None, help="骨架 .tex 输出路径（默认 <work>/skeleton.tex）")
    args = ap.parse_args(argv)

    out_tex = args.out or os.path.join(args.work, "skeleton.tex")
    doc = {"schema": SCHEMA, "version": VERSION, "status": "ok", "reason": None,
           "main_file": None, "preamble_lines": 0, "sections": [], "todos": 0,
           "facts_available": 0, "categories_used": []}

    sampling = load(args.work, "sampling.json")
    if not sampling:
        doc.update({"status": "failed", "reason": "no_sampling",
                    "hint": "先跑 tex_prep.py（可用 --sample-only）生成 sampling.json。"})
        tk.dump_json(os.path.join(args.work, "skeleton.json"), doc)
        print(tk.pjson(doc))
        return 2

    main_file, text = find_main(args.work, sampling)
    if not main_file or not text:
        doc.update({"status": "failed", "reason": "no_main_file",
                    "hint": "files.json 里找不到可读的主 .tex 文件。"})
        tk.dump_json(os.path.join(args.work, "skeleton.json"), doc)
        print(tk.pjson(doc))
        return 2

    clean = tk.strip_comments(text)
    begin = BEGIN_DOC_RE.search(clean)
    preamble = text[: begin.start()] if begin else text
    if not preamble.rstrip().endswith("\n"):
        preamble += "\n"

    facts = sampling.get("items") or []
    categories = sampling.get("categories") or {}
    # 章节来源：优先材料里真实的 \section（含 \input 进来的文件走 sampling 记录）
    sections = []
    for i in sampling.get("items") or []:
        if i.get("category") == "tex_body" and i.get("kind") == "section":
            sections.append({"title": i.get("value") or "", "source": i.get("source"),
                             "line": i.get("line")})
    if not sections:
        for m in SECTION_RE.finditer(clean):
            sections.append({"title": m.group(2).strip(), "source": main_file.get("rel"),
                             "line": tk.line_of_index(text, m.start())[0]})

    body = ["\\begin{document}"]
    todos = 0
    for s in sections:
        body.append("")
        body.append("%% source: %s %s" % (s.get("source") or main_file.get("rel"),
                                          s.get("line") or ""))
        body.append("\\section{%s}" % s["title"])
        body.append("%% TODO(fill) %s" % todo_for(s["title"], categories, facts))
        todos += 1
    if not sections:
        body.append("% TODO(fill) 材料里没有 \\section，按 sampling.json 的类别补正文结构。")
        todos += 1
    body.append("")
    body.append("\\end{document}")
    tex = preamble + "\n".join(body) + "\n"

    tk.dump_text(out_tex, tex)
    doc.update({
        "main_file": main_file.get("rel"),
        "preamble_lines": preamble.count("\n"),
        "sections": sections,
        "todos": todos,
        "facts_available": len(facts),
        "categories_used": sampling.get("categories_used") or [],
        "skeleton_path": out_tex,
        "skeleton_lines": tex.count("\n"),
        "numbers_in_skeleton": tk.numbers(tex),
    })
    tk.dump_json(os.path.join(args.work, "skeleton.json"), doc)
    print(tk.pjson({k: doc[k] for k in ("status", "main_file", "preamble_lines", "todos",
                                        "facts_available", "skeleton_lines")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
