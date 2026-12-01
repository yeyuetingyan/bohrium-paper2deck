#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/selfcheck.py —— 现场自检：真跑五环链路，并逐类注入故障。

跑法：
    python scripts/selfcheck.py [--json execution/results/selfcheck.json] [-v]

  A 基线   预处理 → **采样清单** → **机器骨架** → 填稿 → 编译 → 交付，断言每环的产物与形状；
  B 对照   同一份材料，按完整清单采样 vs 只读正文与文献采样，断言前者拿到的**事实严格更多**
           （这是"证据先行"相对"照着正文写"的增益证据，不是自述）；
  C 反例   逐类注入故障（采样类别没做判断、骨架里塞材料外数字、删掉修订稿、伪造来源引文、
           诊断里留一条 high 未处置），断言对应核验项必须变红——机制真在跑；
  D 降级   缺 case / 材料无 .tex / 空工作目录 / 空产物目录，断言退出码与状态。

"填稿"这一步由本脚本用确定性规则完成（删占位标记、收起未闭合的 itemize、内联 \\input、
修 \\cref 与 \\cite 的键、修表格多出的单元格），模拟 Agent 按骨架与采样清单写稿：
**只用材料里真的有的东西**。只用标准库；没有 LaTeX 引擎时 A 段的编译断言转为跳过并如实标注。
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = HERE
EXAMPLES = os.path.join(ROOT, "examples")
PY = sys.executable or "python"

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail})
    return bool(ok)


def run(args, cwd=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run([PY] + args, cwd=cwd, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return (proc.returncode, proc.stdout.decode("utf-8", "replace").strip(),
            proc.stderr.decode("utf-8", "replace").strip())


def last_json(text):
    whole = (text or "").strip()
    if whole.startswith("{"):
        try:
            data = json.loads(whole)
            if isinstance(data, dict) and data:
                return data
        except ValueError:
            pass
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


def load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def dump(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return fh.read()
    except (IOError, OSError):
        return ""


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


# ───────────────────────────────────────────────────────── 材料与填稿（第四环）

def material_case(tmp):
    """把示例工程拷到临时目录：材料与 case.json 都放在那里，模拟 work 目录。"""
    src = os.path.join(EXAMPLES, "sample_project")
    dst = os.path.join(tmp, "case")
    shutil.copytree(src, dst, dirs_exist_ok=True)
    return os.path.join(dst, "case.json")


def fill_revised(case_path):
    r"""确定性「填稿」：只做结构修复与键名纠正，不新增任何材料外的事实。

    终稿把 `\\input{sections/method}` 内联进来（交付稿自包含，装配阶段不必再 staging
    子文件）；内联带进来的数值属于"改动后新增"，所以这条改动要把内联后的正文记进
    `after`，让核验能把它跟 `\input` 对应起来（这就是 `changes.jsonl` 存在的意义）。
    """
    case_dir = os.path.dirname(case_path)
    main = read_text(os.path.join(case_dir, "main.tex"))
    method = read_text(os.path.join(case_dir, "sections", "method.tex")).strip()
    log = []
    text = main

    if "\\input{sections/method}" in text:
        text = text.replace("\\input{sections/method}", method)
        log.append({"file": "main.tex", "line": 32, "before": "\\input{sections/method}",
                    "after": method, "kind": "structure",
                    "reason": "终稿自包含：把子文件正文内联进来，不再依赖包含树"})

    # 1) 删掉残留的占位标记（连同它带进来的不配对花括号）
    m = re.search(r"^\{?TODO:.*$", text, re.M)
    if m:
        text = text[:m.start()] + text[m.end():]
        log.append({"file": "main.tex", "line": 29, "before": m.group(0)[:60],
                    "after": "(删除该行)", "kind": "structure",
                    "reason": "残留占位标记不可交付，且它带来的花括号不配对"})
    # 2) 未闭合的 itemize 收口
    if text.count("\\begin{itemize}") > text.count("\\end{itemize}"):
        text = text.replace("\\item suppressed ion migration",
                            "\\item suppressed ion migration\n\\end{itemize}")
        log.append({"file": "main.tex", "line": 59, "before": "\\item suppressed ion migration",
                    "after": "\\item suppressed ion migration\n\\end{itemize}",
                    "kind": "structure", "reason": "itemize 环境未闭合"})
    # 3) 交叉引用键写错
    if "\\cref{sec:discussion}" in text:
        text = text.replace("\\cref{sec:discussion}", "\\cref{sec:discussions}")
        log.append({"file": "main.tex", "line": 36, "before": "\\cref{sec:discussion}",
                    "after": "\\cref{sec:discussions}", "kind": "reference",
                    "reason": "标签实际是 sec:discussions"})
    # 4) 引用键不在文献库里 → 换成材料里真实存在的键
    if "\\cite{chen2019}" in text:
        text = text.replace("\\cite{chen2019}", "\\cite{li2020}")
        log.append({"file": "main.tex", "line": 27, "before": "\\cite{chen2019}",
                    "after": "\\cite{li2020}", "kind": "citation",
                    "reason": "chen2019 不在 references.bib 里"})
    # 5) 表格行多出格子：按声明的列数逐行收口（样例里有两处，一处在上、一处在下）
    text, table_fixes = fix_table_rows(text)
    log.extend(table_fixes)
    return text, log


TABLE_SPEC_RE = re.compile(r"\\begin\{tabular\}\s*\{([^}]*)\}")
COLSPEC_RE = re.compile(r"[lcr]|p\s*\{[^}]*\}|m\s*\{[^}]*\}|b\s*\{[^}]*\}|@\s*\{[^}]*\}|[|>\s]")


def count_cols(spec):
    """列声明 → 列数（忽略 |、间距、@{} 与 >{}/<{} 前后缀里的内容）。"""
    cleaned = re.sub(r"[<>]\s*\{[^}]*\}", "", spec)
    return len([m.group(0) for m in COLSPEC_RE.finditer(cleaned)
                if m.group(0).strip() and m.group(0).strip() not in ("|",)])


def fix_table_rows(text):
    """表格行的两类确定性修复，返回 (新文本, 改动清单)。

    (a) 行缺少 `\\\\` 终止符：下一行会被并进同一行，编译时报
        "Extra alignment tab"（行数正确但列数爆掉）；
    (b) 一行给出的格子多于声明列数：裁到声明列数。
    只有真的声明了列数（`\\begin{tabular}{...}`）时才动手。
    """
    lines = text.splitlines()

    def walk(step):
        out, fixes, ncols = [], [], None
        for i, line in enumerate(lines):
            m = TABLE_SPEC_RE.search(line)
            if m and "\\end{tabular}" not in line:
                ncols = count_cols(m.group(1)) or None
                out.append(line)
                continue
            if ncols and "\\end{tabular}" in line:
                ncols = None
                out.append(line)
                continue
            if ncols and "&" in line:
                out.append(step(line, i, ncols, lines, fixes))
                continue
            out.append(line)
        return out, fixes

    def add_terminator(line, i, ncols, ls, fixes):
        stripped = line.rstrip()
        nxt = ls[i + 1].strip() if i + 1 < len(ls) else ""
        if not stripped.endswith("\\\\") and "&" in nxt and "\\end{tabular}" not in nxt:
            new = stripped + " \\\\"
            fixes.append({"file": "main.tex", "line": i + 1, "before": stripped,
                          "after": new, "kind": "table",
                          "reason": "本行缺少 \\\\ 行终止符，下一行会被并进同一行"})
            return new
        return line

    def trim_cells(line, i, ncols, ls, fixes):
        stripped = line.rstrip()
        if not stripped.endswith("\\\\"):
            return line
        body = stripped[:-2]
        parts = body.split("&")
        if len(parts) > ncols:
            new = "&".join(parts[:ncols]).rstrip() + " \\\\"
            fixes.append({"file": "main.tex", "line": i + 1, "before": stripped,
                          "after": new, "kind": "table",
                          "reason": "tabular 声明 %d 列，本行有 %d 格" % (ncols, len(parts))})
            return new
        return line

    lines, fixes_a = walk(add_terminator)
    lines, fixes_b = walk(trim_cells)
    trailing = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + trailing, fixes_a + fixes_b


def write_deliverables(work, case_path):
    """按骨架与采样清单产出六份产物写进 work（模拟第四环：Agent 填稿）。

    平台与装配脚本的约定：**Agent 的产物先落在工作目录**，`tex_assemble.py`
    从 work 里取 revised/changes/diagnosis/checklist/source_map/compile_plan，
    核验并编译后把最终物写进 out。
    """
    os.makedirs(work, exist_ok=True)
    revised, log = fill_revised(case_path)
    write_text(os.path.join(work, "revised.tex"), revised)
    with open(os.path.join(work, "changes.jsonl"), "w", encoding="utf-8") as fh:
        for i, c in enumerate(log, 1):
            c = dict(c)
            c["change_id"] = "c%02d" % i
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")

    issues = []
    ipath = os.path.join(work, "issues.jsonl")
    if os.path.exists(ipath):
        with open(ipath, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    issues.append(json.loads(line))
    kind_to_change = {"brace_unbalanced": "c02", "unclosed_env": "c03", "placeholder_left": "c02",
                      "undefined_ref": "c04", "undefined_citation": "c05",
                      "table_column_mismatch": "c06", "package_order": None}
    items = []
    for it in issues:
        kind = str(it.get("kind") or "")
        cid = kind_to_change.get(kind, "c01")
        if str(it.get("level")) == "high":
            state = "fixed" if cid else "accepted"
            items.append({"kind": kind, "level": "high", "state": state,
                          "file": it.get("file"), "line": it.get("line"),
                          "detail": it.get("detail"), "evidence": cid or "保留并在 review.md 说明",
                          "reason": "确定性可修" if cid else "需人工确认，不擅自改"})
        else:
            items.append({"kind": kind, "level": it.get("level", "low"), "state": "accepted",
                          "file": it.get("file"), "line": it.get("line"),
                          "detail": it.get("detail"), "evidence": "见 review.md",
                          "reason": "不影响交付结论"})
    dump(os.path.join(work, "diagnosis.json"),
         {"engine": "pdflatex", "items": items})

    draft = load(os.path.join(work, "checklist_draft.json"), {}) or {}
    dump(os.path.join(work, "checklist.json"),
         {"documentclass": draft.get("documentclass"), "items": draft.get("items") or []})
    dump(os.path.join(work, "source_map.json"), {"items": [
        {"item": "champion efficiency", "kind": "number", "value": "23.5",
         "quote": "power conversion efficiency of 23.5\\%", "source": "main.tex"},
        {"item": "retention", "kind": "number", "value": "78", "quote": "retained 78\\%", "source": "main.tex"},
        {"item": "smith2021", "kind": "citation", "value": "smith2021",
         "source": "main.tex", "quote": "\\cite{smith2021}"},
        {"item": "li2020", "kind": "citation", "value": "li2020",
         "source": "main.tex", "quote": "\\cite{li2020}"},
        {"item": "tab:stability", "kind": "label", "value": "tab:stability",
         "source": "main.tex", "quote": "\\label{tab:stability}"},
    ]})
    dump(os.path.join(work, "compile_plan.json"),
         {"engine": "pdflatex", "commands": ["pdflatex -interaction=nonstopmode revised.tex",
                                             "bibtex revised", "pdflatex ×2"],
          "passes": 4, "expected_artifacts": ["revised.pdf", "revised.log"]})
    return revised


# ───────────────────────────────────────────────────────────────────── 链路

def chain(tmp, engine_ok=True, compile_it=True):
    """跑完整五环；返回各自的结果字典。"""
    case = material_case(tmp)
    work = os.path.join(tmp, "work")
    out = os.path.join(tmp, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    r = {}
    rc, so, se = run([os.path.join(SCRIPTS, "tex_prep.py"), "--case", case, "--out", work])
    r["prep"] = (rc, last_json(so), se, work)
    rc, so, se = run([os.path.join(SCRIPTS, "tex_prep.py"), "--case", case, "--out", work,
                      "--sample-only"])
    r["sample"] = (rc, last_json(so), se)
    rc, so, se = run([os.path.join(SCRIPTS, "make_skeleton.py"), "--work", work])
    r["skeleton"] = (rc, last_json(so), se)
    write_deliverables(work, case)
    args = [os.path.join(SCRIPTS, "tex_assemble.py"), "--case", case, "--work", work, "--out", out]
    if not compile_it:
        args.append("--no-compile")
    rc, so, se = run(args)
    r["assemble"] = (rc, last_json(so), se, out)
    rc, so, se = run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", case,
                      "--out", out, "--work", work])
    r["answer"] = (rc, last_json(so), se)
    r["paths"] = {"case": case, "work": work, "out": out}
    return r


def verification(out):
    return load(os.path.join(out, "verification.json"), {}) or {}


def check_state(doc, name):
    for c in (doc.get("checks") or []):
        if c.get("name") == name:
            return c
    return {}


# ───────────────────────────────────────────────────────────────────── 断言

def main(argv=None):
    ap = argparse.ArgumentParser(description="写作13 Skill 的现场自检（五环链路 + 故障注入）")
    ap.add_argument("--json", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    tmp = tempfile.mkdtemp(prefix="w13-selfcheck-")
    log = []

    def note(msg):
        log.append(msg)
        if args.verbose:
            print(msg)

    try:
        # ── A 基线 ────────────────────────────────────────────────────────
        r = chain(tmp)
        prep_rc, prep, _se, work = r["prep"]
        prep_doc = load(os.path.join(work, "prep.json"), {}) or {}
        counts = prep_doc.get("counts") or {}
        check("A1_prep_ok", prep_rc == 0 and prep_doc.get("status") == "ok"
              and counts.get("facts", 0) > 0,
              "tex_prep rc=%s status=%s facts=%s" % (prep_rc, prep_doc.get("status"),
                                                     counts.get("facts")))
        sampling = load(os.path.join(work, "sampling.json"), {}) or {}
        cats = sampling.get("categories") or {}
        check("A2_sampling_recorded",
              sampling.get("schema") == "tex-sampling/1.0" and len(cats) == 9
              and not sampling.get("unrecorded"),
              "schema=%s categories=%d unrecorded=%s" % (sampling.get("schema"), len(cats),
                                                         sampling.get("unrecorded")))
        check("A3_every_category_decided",
              all(v.get("used") in (True, False) and (v.get("used") or v.get("reason"))
                  for v in cats.values()),
              "每类都有「用了没 + 理由」：%s" % ", ".join(sorted(cats)))

        s_rc, s_out, _se2 = r["sample"]
        check("A4_sample_only_step", s_rc == 0 and s_out.get("step") == "sample"
              and s_out.get("facts", 0) > 0
              and os.path.exists(os.path.join(work, "sampling.md")),
              "sample-only rc=%s facts=%s" % (s_rc, s_out.get("facts")))

        k_rc, k_out, _se3 = r["skeleton"]
        skel = load(os.path.join(work, "skeleton.json"), {}) or {}
        check("A5_skeleton_machine_made", k_rc == 0 and skel.get("status") == "ok"
              and (skel.get("todos") or 0) >= 1,
              "make_skeleton rc=%s status=%s todos=%s" % (k_rc, skel.get("status"),
                                                          skel.get("todos")))
        skel_tex = read_text(os.path.join(work, "skeleton.tex"))
        material_text = "".join(read_text(os.path.join(os.path.dirname(r["paths"]["case"]), f))
                                for f in ("main.tex", "references.bib", "factsheet.md",
                                          "sections/method.tex"))
        stray = [n for n in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w])", skel_tex)
                 if len(n) > 1 and n not in material_text]
        check("A6_skeleton_has_no_foreign_numbers", not stray and "TODO(fill)" in skel_tex,
              "骨架里材料外数字：%s；待填标记：%s" % (stray[:5] or "无", "TODO(fill)" in skel_tex))

        a_rc, a_out, _se4, out = r["assemble"]
        check("A7_assemble_ok", a_rc == 0 and os.path.exists(os.path.join(out, "check.json"))
              and os.path.exists(os.path.join(out, "compile.json")),
              "tex_assemble rc=%s" % a_rc)
        c_rc, c_out, c_se = r["answer"]
        result = load(os.path.join(out, "result.json"), {}) or {}
        revised_field = result.get("revised")
        check("A8_contract_is_content",
              c_rc in (0, 2) and isinstance(revised_field, dict)
              and bool(str(revised_field.get("text") or "").strip()),
              "revised 字段是内容：%s（%s 行）" % (isinstance(revised_field, dict),
                                                  len(str((revised_field or {}).get("text") or "").splitlines())))
        ver = verification(out)
        check("A9_verification_written", bool(ver.get("checks"))
              and ver.get("total", 0) >= 16,
              "核验 %s/%s 项，checks=%d" % (ver.get("passed"), ver.get("total"),
                                            len(ver.get("checks") or [])))
        check("A10_no_hard_failure", not (ver.get("hard_failed") or []),
              "hard_failed=%s" % (ver.get("hard_failed") or "无"))
        compile_status = result.get("compile_status")
        engine_seen = bool(skel.get("main_file")) and compile_status is not None
        check("A11_dual_status_honest",
              compile_status in ("ok", "failed", "not_attempted") and result.get("case_status") in
              ("complete", "incomplete", "blocked", "failed"),
              "compile_status=%s case_status=%s" % (compile_status, result.get("case_status")))
        check("A12_case_status_complete", result.get("case_status") == "complete",
              "case_status=%s（编译 %s）" % (result.get("case_status"), compile_status))
        check("A13_sampling_in_delivery",
              isinstance(result.get("sampling"), dict)
              and (result["sampling"].get("totals") or {}).get("items", 0) > 0,
              "交付里的 sampling：%s" % json.dumps(
                  (result.get("sampling") or {}).get("use_counts"), ensure_ascii=False))
        check("A14_skeleton_in_delivery",
              isinstance(result.get("skeleton"), dict) and (result["skeleton"].get("todos") or 0) >= 1,
              "交付里的 skeleton todos=%s" % (result.get("skeleton") or {}).get("todos"))

        # ── B 对照：完整清单 vs 只读正文与文献 ─────────────────────────────
        rich = os.path.join(tmp, "rich")
        shutil.copytree(os.path.join(EXAMPLES, "sample_project"), rich, dirs_exist_ok=True)
        write_text(os.path.join(rich, "data", "measurements.csv"), "sample,T80\nuntreated,300\nPEAI,1000\n")
        write_text(os.path.join(rich, "build.log"),
                   "! LaTeX Error: File `nope.sty' not found.\nLaTeX Warning: Reference undefined.\n")
        write_text(os.path.join(rich, "analyze.py"), "import csv\nprint('ok')\n")
        write_text(os.path.join(rich, "appendix.tex"), "\\section{Appendix}\nExtra details.\n")
        sys.path.insert(0, SCRIPTS)
        import tex_prep as tp  # noqa: E402
        import texkit as tk  # noqa: E402

        case_rich = os.path.join(rich, "case.json")
        _case_doc, ctx = tk.load_case(case_rich)
        rich_paths = [p for p in (os.path.join(rich, rel) for rel in (
            "main.tex", "sections/method.tex", "references.bib", "factsheet.md",
            "data/measurements.csv", "build.log", "analyze.py", "appendix.tex"))
            if os.path.exists(p)]
        files = tp.read_project(rich_paths)
        readable = [f for f in files if f["text"]]
        main_file = tp.pick_main(readable, ctx)
        bib = []
        for f in readable:
            if f["kind"] == "bib":
                for e in tk.bib_entries(f["text"]):
                    e["source_file"] = f["rel"]
                    bib.append(e)
        project = {"main": main_file["rel"], "case_id": ctx.get("case_id") or "selfcheck-rich"}
        full = tp.sample_sources(readable, project, {"issues": []}, bib)
        text_only = tp.sample_sources(readable, project, {"issues": []}, bib,
                                      categories=("tex_body", "tex_tables", "tex_figures",
                                                  "tex_math", "bib_refs"))
        check("B1_more_facts_than_text_only",
              full["totals"]["items"] > text_only["totals"]["items"],
              "完整清单 %d 条 vs 只读正文 %d 条" % (full["totals"]["items"],
                                                    text_only["totals"]["items"]))
        check("B2_more_categories_than_text_only",
              full["use_counts"]["used"] > text_only["use_counts"]["used"],
              "取到内容的类别 %d vs %d" % (full["use_counts"]["used"],
                                          text_only["use_counts"]["used"]))
        check("B3_baseline_records_skipped_categories",
              set(text_only["unrecorded"]) == {"data_files", "logs", "code", "appendix"},
              "对照臂未采集的类别如实登记：%s" % sorted(text_only["unrecorded"]))

        # ── C 反例：机制必须变红 ──────────────────────────────────────────
        c_tmp = os.path.join(tmp, "falsify")
        os.makedirs(c_tmp, exist_ok=True)
        r2 = chain(c_tmp)
        work2, out2 = r2["paths"]["work"], r2["paths"]["out"]

        # C1 采样某类没做"用了没"判断
        s_path = os.path.join(work2, "sampling.json")
        s_doc = load(s_path, {}) or {}
        s_doc["categories"]["data_files"]["used"] = None
        s_doc["unrecorded"] = ["data_files"]
        dump(s_path, s_doc)
        run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", r2["paths"]["case"],
             "--out", out2, "--work", work2])
        c1 = check_state(verification(out2), "sampling_recorded")
        check("C1_unrecorded_category_reddens", c1.get("ok") is False,
              "sampling_recorded -> ok=%s（%s）" % (c1.get("ok"), str(c1.get("detail"))[:80]))
        # 还原采样文件：重跑第二步，保证后续反例基于干净状态
        run([os.path.join(SCRIPTS, "tex_prep.py"), "--case", r2["paths"]["case"], "--out", work2,
             "--sample-only"])

        # C2 骨架里塞一个材料外的数字
        skel_path = os.path.join(work2, "skeleton.tex")
        write_text(skel_path, read_text(skel_path) + "\n% injected 999999\n")
        run([os.path.join(SCRIPTS, "make_skeleton.py"), "--work", work2])
        skel_doc = load(os.path.join(work2, "skeleton.json"), {}) or {}
        skel_doc["status"] = "ok"
        dump(os.path.join(work2, "skeleton.json"), skel_doc)
        write_text(skel_path, read_text(skel_path) + "\n% injected 999999\n")
        run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", r2["paths"]["case"],
             "--out", out2, "--work", work2])
        c2 = check_state(verification(out2), "skeleton_from_material")
        check("C2_foreign_number_in_skeleton_reddens", c2.get("ok") is False,
              "skeleton_from_material -> ok=%s（%s）" % (c2.get("ok"), str(c2.get("detail"))[:80]))

        # C3 删掉修订稿
        os.remove(os.path.join(out2, "revised.tex"))
        rc3, so3, _ = run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", r2["paths"]["case"],
                           "--out", out2, "--work", work2])
        c3 = check_state(verification(out2), "revised_delivered")
        check("C3_missing_revised_reddens", c3.get("ok") is False,
              "revised_delivered -> ok=%s，rc=%s" % (c3.get("ok"), rc3))

        # C4 伪造来源引文
        write_deliverables(work2, r2["paths"]["case"])
        run([os.path.join(SCRIPTS, "tex_assemble.py"), "--case", r2["paths"]["case"],
             "--work", work2, "--out", out2])
        smap = load(os.path.join(out2, "source_map.json"), {}) or {}
        smap["items"] = list(smap.get("items") or []) + [
            {"item": "forged", "kind": "number", "value": "42",
             "quote": "we measured exactly 42 units of nothing", "source": "main.tex"}]
        dump(os.path.join(out2, "source_map.json"), smap)
        run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", r2["paths"]["case"],
             "--out", out2, "--work", work2])
        c4 = check_state(verification(out2), "source_map_verbatim")
        check("C4_forged_quote_reddens", c4.get("ok") is False,
              "source_map_verbatim -> ok=%s（%s）" % (c4.get("ok"), str(c4.get("detail"))[:80]))

        # C5 诊断里留一条 high 未处置
        write_deliverables(work2, r2["paths"]["case"])
        run([os.path.join(SCRIPTS, "tex_assemble.py"), "--case", r2["paths"]["case"],
             "--work", work2, "--out", out2])
        diag = load(os.path.join(out2, "diagnosis.json"), {}) or {}
        items = diag.get("items") or []
        for it in items:
            if str(it.get("level")) == "high":
                it["state"] = "open"
                break
        dump(os.path.join(out2, "diagnosis.json"), diag)
        run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", r2["paths"]["case"],
             "--out", out2, "--work", work2])
        c5 = check_state(verification(out2), "errors_addressed")
        check("C5_unhandled_high_reddens", c5.get("ok") is False,
              "errors_addressed -> ok=%s（%s）" % (c5.get("ok"), str(c5.get("detail"))[:80]))

        # ── D 降级 ────────────────────────────────────────────────────────
        d = os.path.join(tmp, "degrade")
        os.makedirs(d, exist_ok=True)
        rc, so, _ = run([os.path.join(SCRIPTS, "tex_prep.py"),
                         "--case", os.path.join(d, "nope.json"), "--out", d])
        check("D1_missing_case_rc2", rc == 2 and last_json(so).get("reason") == "no_case",
              "rc=%s reason=%s" % (rc, last_json(so).get("reason")))
        no_tex = os.path.join(d, "no_tex")
        os.makedirs(no_tex, exist_ok=True)
        write_text(os.path.join(no_tex, "notes.md"), "# 只有笔记，没有 .tex\n")
        dump(os.path.join(no_tex, "case.json"), {"case_id": "no-tex",
                                                 "material_files": ["notes.md"]})
        rc, so, _ = run([os.path.join(SCRIPTS, "tex_prep.py"),
                         "--case", os.path.join(no_tex, "case.json"), "--out", no_tex])
        check("D2_no_tex_rc2", rc == 2 and last_json(so).get("reason") == "no_tex",
              "rc=%s reason=%s" % (rc, last_json(so).get("reason")))
        empty = os.path.join(d, "empty_work")
        os.makedirs(empty, exist_ok=True)
        rc, so, _ = run([os.path.join(SCRIPTS, "make_skeleton.py"), "--work", empty])
        check("D3_skeleton_without_sampling_rc2", rc == 2
              and last_json(so).get("reason") == "no_sampling",
              "rc=%s reason=%s" % (rc, last_json(so).get("reason")))
        rc, so, _ = run([os.path.join(SCRIPTS, "answer_contract.py"),
                         "--case", r["paths"]["case"], "--out", os.path.join(d, "nope")])
        check("D4_missing_out_dir_rc2", rc == 2
              and last_json(so).get("reason") == "out_dir_missing",
              "rc=%s reason=%s" % (rc, last_json(so).get("reason")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for c in CHECKS if c["ok"])
    report = {"schema": "tex-selfcheck/1.0", "checks_total": len(CHECKS), "checks_passed": passed,
              "failed": [c["name"] for c in CHECKS if not c["ok"]],
              "checks": CHECKS, "note": "五环链路真跑；编译依赖本机 LaTeX，无引擎时编译结论如实为 not_attempted"}
    if args.json:
        dump(args.json, report)
    print(json.dumps({k: report[k] for k in ("checks_total", "checks_passed", "failed")},
                     ensure_ascii=False))
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
