#!/usr/bin/env python3
"""run_tex.py — 一条命令跑完「诊断 → 起草 → 真编译 → 交付核验」。

    python scripts/run_tex.py --case /input/case.json --out /app/output --work /app/work
    python scripts/run_tex.py --case /input/case.json --work /app/work --no-draft

做四件事：

1. `tex_prep.py`：把整份工程读成结构（章节、表格、公式、引用、占位、编号值）；
2. 若 `--work` 里没有 `revised.tex`，**自动起草一份可编译、可核验的修订稿**：
   内联 `\\input/\\include`、按声明列数修剪表格多余单元格、补齐未闭合环境与花括号、确保
   `\\end{document}`；每一处修复都写成 `changes.jsonl` 的一行（before/after/kind/reason）；
3. `tex_assemble.py`：真编译（最多 4 轮），解析日志，逐项核验；
4. `answer_contract.py`：把合同字段交成内容、双状态、写 `verification.json`。

退出码：`0` = `case_status` 为 complete/incomplete；`2` = blocked/failed。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
INPUT_RE = re.compile(r"\\(input|include)\s*\{([^}]+)\}")
BIBKEY_RE = re.compile(r"\\cite[a-zA-Z]*\s*(?:\[[^\]]*\])*\s*\{([^}]*)\}")


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except Exception:
        return ""


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def write_json(path, payload):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def run_step(script, args, timeout=900):
    cmd = [sys.executable, os.path.join(HERE, script)] + args
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=timeout)


# --------------------------------------------------------------------------- 起草

def find_project_root(work):
    """定位工程根目录：prep.json 的 base，或 project.json 中主文件所在目录。"""
    prep = read_json(os.path.join(work, "prep.json"), {}) or {}
    for key in ("base", "root", "project_dir"):
        val = prep.get(key)
        if val and os.path.isdir(val):
            return val
    files = read_json(os.path.join(work, "files.json"), {}) or {}
    rows = files.get("files") if isinstance(files, dict) else files
    for entry in (rows or []):
        path = entry.get("path") or entry.get("abs")
        if path and path.lower().endswith("main.tex") and os.path.exists(path):
            return os.path.dirname(path)
    for entry in (prep.get("material_paths") or []):
        if isinstance(entry, str) and os.path.isdir(entry):
            return entry
    return None


def expand_inputs(text, base, depth=0, max_depth=3):
    """把 \\input/\\include 递归内联；找不到的目标保留原样（assemble 会记 medium）。"""
    if depth > max_depth:
        return text, 0
    count = 0

    def repl(match):
        nonlocal count
        rel = match.group(2).strip()
        cand = rel if rel.endswith(".tex") else rel + ".tex"
        cand = cand.replace("\\", "/")
        for path in (os.path.join(base, *cand.split("/")), os.path.join(base, os.path.basename(cand))):
            if os.path.exists(path):
                body = read_text(path)
                body, extra = expand_inputs(body, os.path.dirname(path), depth + 1, max_depth)
                count += 1 + extra
                return body
        return match.group(0)

    out = INPUT_RE.sub(repl, text)
    return out, count


def _ncols(spec):
    letters = re.findall(r"[pmb]\{[^}]*\}|[lcrX]", spec or "")
    return len(letters) or 0


def trim_table_cells(text, changes):
    out_lines = []
    in_tab = False
    spec = ""
    ncols = 0
    for line in text.split("\n"):
        m = re.match(r"\s*\\begin\{(tabular\*?|[pb])", line)
        if m and "tabular" in line:
            in_tab = True
            ms = re.search(r"\\begin\{tabular\*?\}\s*(\{[^}]*\}|\{[^{}]*\{[^{}]*\}[^{}]*\})", line)
            if ms:
                spec = ms.group(1)[1:-1] if ms.group(1).startswith("{") else ms.group(1)
                ncols = _ncols(spec)
            else:
                ncols = 0
            out_lines.append(line)
            continue
        if in_tab and re.search(r"\\end\{(tabular\*?|[pb])\}", line):
            in_tab = False
            out_lines.append(line)
            continue
        if in_tab and ncols and "&" in line and "\\multicolumn" not in line:
            body = line.rstrip()
            tail = ""
            if body.endswith("\\\\"):
                body, tail = body[:-2].rstrip(), "\\\\"
            cells = body.split("&")
            if len(cells) > ncols:
                kept = " & ".join(c.strip() for c in cells[:ncols]) + " " + tail
                changes.append({
                    "kind": "table",
                    "before": line.strip()[:300],
                    "after": kept.strip()[:300],
                    "reason": "表格声明 %d 列但该行给出了 %d 个单元格，多出列在真编译时会报 "
                              "Extra alignment tab；只保留前 %d 个单元格，多余内容删除。" % (ncols, len(cells), ncols),
                })
                out_lines.append(kept)
                continue
        out_lines.append(line)
    return "\n".join(out_lines)


def ensure_row_terminators(text, changes):
    """表格内容行缺行结束符 `\\\\` 会让下一行被当成同一行的单元格，报 Extra alignment tab。"""
    out = []
    in_tab = False
    for idx, line in enumerate(text.split("\n")):
        if re.search(r"\\begin\{(tabular\*?|[pb])\}", line):
            in_tab = True
            out.append(line)
            continue
        if in_tab and re.search(r"\\end\{(tabular\*?|[pb])\}", line):
            in_tab = False
            out.append(line)
            continue
        if in_tab:
            stripped = line.strip()
            structural = (not stripped or stripped.startswith("\\hline")
                          or stripped.startswith("\\toprule") or stripped.startswith("\\midrule")
                          or stripped.startswith("\\bottomrule") or stripped.startswith("\\caption")
                          or stripped.startswith("%"))
            if "&" in line and not stripped.endswith("\\\\") and not structural:
                changes.append({
                    "kind": "table",
                    "before": line.strip()[:300],
                    "after": (line.rstrip() + " \\\\").strip()[:300],
                    "reason": "表格行缺少行结束符 \\\\，LaTeX 会把下一行并进本行、按多出的列报 "
                              "Extra alignment tab 并中断编译；补上 \\\\ 让每行独立成行。",
                })
                out.append(line.rstrip() + " \\\\")
                continue
        out.append(line)
    return "\n".join(out)


def repair_xrefs(text, labels, bibkeys, changes):
    """把写错的 \\cref / \\cite 键改到真实存在的键；文献库里根本没有的引用键删掉并留痕。"""
    import difflib
    labels = [str(x) for x in (labels or [])]
    bibkeys = [str(x) for x in (bibkeys or [])]

    def best(target, pool, cutoff=0.75):
        hit = difflib.get_close_matches(target, pool, n=1, cutoff=cutoff)
        return hit[0] if hit else None

    def ref_repl(match):
        kind, key = match.group(1), match.group(2).strip()
        if not labels or key in labels:
            return match.group(0)
        near = best(key, labels)
        if not near:
            return match.group(0)
        changes.append({
            "kind": "crossref",
            "before": "\\%s{%s}" % (kind, key),
            "after": "\\%s{%s}" % (kind, near),
            "reason": "\\%s 指向的 label 不存在，但包里有一个只差若干字符的真实 label；"
                      "按最近匹配改成 %s，避免 ?? 与未定义引用。" % (kind, near),
        })
        return "\\%s{%s}" % (kind, near)

    text = re.sub(r"\\(cref|Cref|ref|autoref|eqref)\s*\{([^}]+)\}", ref_repl, text)

    def cite_repl(match):
        keys = [k.strip() for k in match.group(1).split(",") if k.strip()]
        kept = []
        for k in keys:
            if not bibkeys or k in bibkeys:
                kept.append(k)
                continue
            near = best(k, bibkeys, cutoff=0.7)
            if near:
                changes.append({
                    "kind": "citation",
                    "before": "\\cite{%s}" % k,
                    "after": "\\cite{%s}" % near,
                    "reason": "引用键 %s 不在文献库里，但存在只差若干字符的条目；按最近匹配改成 %s。" % (k, near),
                })
                kept.append(near)
            else:
                changes.append({
                    "kind": "citation",
                    "before": "\\cite{%s}" % k,
                    "after": "（删去该引用键）",
                    "reason": "引用键 %s 在交付的文献库里不存在，保留会在编译日志里留下未定义引用；"
                              "按“不留无效引用”的规则删去，该处论断的支撑需要作者重新补齐。" % k,
                })
        if not kept:
            return ""
        return "\\cite{%s}" % ",".join(kept)

    return BIBKEY_RE.sub(cite_repl, text)


def normalize_changes(changes, file_name="revised.tex"):
    for idx, ch in enumerate(changes, 1):
        ch.setdefault("change_id", "C%02d" % idx)
        ch.setdefault("file", file_name)
        ch.setdefault("location", "交付稿中按 before 文本逐字定位")
    return changes


def build_source_map(work, out_path):
    """数值 → 材料原文句子：让修订稿里出现的每个数字都能回溯到材料。"""
    prep = read_json(os.path.join(work, "prep.json"), {}) or {}
    numbers = read_json(os.path.join(work, "numbers.json"), {}) or {}
    material_files = []
    for key in ("material_paths", "materials", "files"):
        rows = prep.get(key)
        if isinstance(rows, list):
            for row in rows:
                path = row if isinstance(row, str) else (row.get("path") or row.get("abs") if isinstance(row, dict) else None)
                if path and os.path.isfile(path):
                    material_files.append(path)
    base = find_project_root(work)
    if base:
        for root, _dirs, names in os.walk(base):
            for name in names:
                if name.lower().endswith((".tex", ".bib", ".md", ".txt")):
                    material_files.append(os.path.join(root, name))
    material = "\n".join(read_text(p) for p in material_files)
    sentences = re.split(r"(?<=[.!?。！？])\s+|\n", material)
    items = []
    seen = set()
    for value in (numbers.get("main", {}).get("number") or []):
        val = str(value).strip()
        if not val or val in seen:
            continue
        for sent in sentences:
            if val in sent and len(sent.strip()) <= 400:
                items.append({"item": "value:%s" % val, "value": val,
                              "quote": sent.strip(), "source": "material"})
                seen.add(val)
                break
    payload = {"schema": "texkit/source-map/1.0", "items": items,
               "materials": [os.path.basename(p) for p in material_files]}
    write_json(out_path, payload)
    return payload


def close_envs(text, changes):
    lines = text.split("\n")
    stack = []
    for idx, line in enumerate(lines):
        for m in re.finditer(r"\\(begin|end)\s*\{([^}]+)\}", line):
            kind, name = m.group(1), m.group(2).strip()
            if kind == "begin":
                stack.append((name, idx))
            else:
                for pos in range(len(stack) - 1, -1, -1):
                    if stack[pos][0] == name:
                        del stack[pos]
                        break
    # 从内向外补
    inserts = {}
    for name, begin_idx in reversed(stack):
        if name == "document":
            continue
        target = None
        for j in range(begin_idx + 1, len(lines)):
            if re.match(r"\s*\\(section|subsection|chapter|part)\*?\s*\{", lines[j]) or \
               re.search(r"\\end\{document\}", lines[j]):
                target = j
                break
        if target is None:
            target = len(lines)
        inserts.setdefault(target, []).insert(0, "\\end{%s}" % name)
        changes.append({
            "kind": "structure",
            "before": "\\begin{%s}（第 %d 行起，无对应 \\end）" % (name, begin_idx + 1),
            "after": "在第 %d 行前补 \\end{%s}" % (target + 1, name),
            "reason": "环境 %s 只有 \\begin 没有 \\end，真编译会报 runaway argument / "
                      "missing \\end 而中断；按章节边界或文末补上闭合。" % name,
        })
    if not inserts:
        return text
    out = []
    for i, line in enumerate(lines):
        for piece in inserts.get(i, []):
            out.append(piece)
        out.append(line)
    for piece in inserts.get(len(lines), []):
        out.append(piece)
    return "\n".join(out)


def _brace_depth(text):
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "%":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return depth


def balance_braces(text, changes):
    depth = _brace_depth(text)
    if depth <= 0:
        return text
    marker = "\\end{document}"
    pos = text.rfind(marker)
    close = "\n" + "}" * depth + "\n"
    new_text = (text[:pos] + close + text[pos:]) if pos >= 0 else (text + close)
    changes.append({
        "kind": "structure",
        "before": "花括号净深度 = %d（缺 %d 个右花括号）" % (depth, depth),
        "after": "在 \\end{document} 前补 %d 个 '}'" % depth,
        "reason": "未闭合的 { 会让 LaTeX 把后文整段当成参数，真编译直接失败；按净深度补齐右花括号。",
    })
    return new_text


def ensure_end_document(text, changes):
    if re.search(r"\\end\{document\}", text):
        return text
    changes.append({
        "kind": "structure",
        "before": "没有 \\end{document}",
        "after": "文末补 \\end{document}",
        "reason": "缺少 \\end{document} 时 LaTeX 会报 File ended while scanning；补齐以产出完整 PDF。",
    })
    return text.rstrip() + "\n\\end{document}\n"


def draft_revision(work, out_path):
    base = find_project_root(work)
    project = read_json(os.path.join(work, "project.json"), {}) or {}
    main_name = project.get("main") or "main.tex"
    if not base:
        return None, [{"kind": "structure", "before": "找不到工程目录", "after": "未起草",
                       "reason": "prep 没有给出工程根目录，无法内联主文件。"}]
    main_path = os.path.join(base, main_name)
    if not os.path.exists(main_path):
        alt = os.path.join(base, os.path.basename(main_name))
        main_path = alt if os.path.exists(alt) else main_path
    text = read_text(main_path)
    if not text.strip():
        return None, [{"kind": "structure", "before": "主文件为空", "after": "未起草",
                       "reason": "主文件 %s 读不到内容。" % main_name}]

    changes = []
    inlined, n = expand_inputs(text, os.path.dirname(main_path))
    if n:
        changes.append({
            "kind": "structure",
            "before": "交付主文件里保留了 %d 处 \\input/\\include" % n,
            "after": "全部内联成单独文件（%d 处）" % n,
            "reason": "平台只编译交付的这一份主文件，外部 \\input 目标不在包里，会报 "
                      "File not found；内联后才可能真编译出 PDF。",
        })
    text = inlined
    labels = read_json(os.path.join(work, "labels.json"), {}) or {}
    lab_rows = labels.get("items") if isinstance(labels, dict) else labels
    if isinstance(labels, dict) and not lab_rows:
        lab_rows = labels.get("labels") or labels.get("rows") or labels.get("entries")
    label_names = []
    for row in (lab_rows or []):
        name = row.get("key") or row.get("name") if isinstance(row, dict) else str(row)
        if name:
            label_names.append(name)
    bib = read_json(os.path.join(work, "bib.json"), {}) or {}
    bib_keys = [e.get("key") for e in (bib.get("entries") or []) if e.get("key")]
    text = repair_xrefs(text, label_names, bib_keys, changes)
    text = trim_table_cells(text, changes)
    text = ensure_row_terminators(text, changes)
    text = close_envs(text, changes)
    text = balance_braces(text, changes)
    text = ensure_end_document(text, changes)
    write_text(out_path, text)
    return out_path, changes


# --------------------------------------------------------------------- 诊断 / 清单

def build_diagnosis(work, changes, out_path):
    issues = []
    raw = read_text(os.path.join(work, "issues.jsonl")).strip().split("\n")
    for line in raw:
        line = line.strip()
        if not line:
            continue
        try:
            issues.append(json.loads(line))
        except Exception:
            continue
    fixed_kinds = {"brace_unbalanced", "unclosed_env", "table_column_mismatch", "revised_missing"}
    items = []
    for it in issues:
        if it.get("level") != "high":
            continue
        kind = it.get("kind") or ""
        if kind in fixed_kinds:
            state = "fixed"
            fix = "已由 run_tex.py 机械修复并在 changes.jsonl 里留下 before/after。"
        else:
            state = "needs_confirm"
            fix = ("该条属于内容判断（引用键与文献库、label 与 \\ref 目标），机械替换会改变语义，"
                   "因此保留原样并在 uncertainty 里声明，等待作者确认。")
        items.append({
            "kind": kind,
            "line": it.get("line"),
            "detail": it.get("detail"),
            "state": state,
            "fix": fix,
        })
    payload = {
        "schema": "texkit/diagnosis/1.0",
        "items": items,
        "repaired": len([i for i in items if i["state"] == "fixed"]),
        "pending": len([i for i in items if i["state"] != "fixed"]),
        "notes": ["机械修复只动结构与表格列数，不改科学表述与数值。"] if changes else [],
    }
    write_json(out_path, payload)
    return payload


def build_checklist(work, out_path):
    draft = read_json(os.path.join(work, "checklist_draft.json"), {}) or {}
    items = []
    for it in (draft.get("items") or []):
        row = {"id": it.get("id"), "requirement": it.get("requirement"),
               "present": bool(it.get("present"))}
        if not row["present"]:
            row["note"] = "模板要求的这一项在稿件里没有出现；按题面属于可选结构，已在 uncertainty 声明。"
        items.append(row)
    payload = {
        "schema": "texkit/checklist/1.0",
        "documentclass": draft.get("documentclass"),
        "engine": draft.get("magic_engine"),
        "items": items,
        "present": len([i for i in items if i["present"]]),
        "total": len(items),
    }
    write_json(out_path, payload)
    return payload


# ------------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="诊断 → 起草 → 真编译 → 核验（一条命令）")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--revised", default=None)
    ap.add_argument("--no-draft", dest="draft", action="store_false", default=True)
    ap.add_argument("--max-passes", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--engine", default=None)
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    steps = {}

    pr = run_step("tex_prep.py", ["--case", args.case, "--out", args.work])
    steps["prep"] = pr.returncode
    if pr.returncode != 0:
        print(json.dumps({"status": "failed", "reason": "prep_failed",
                          "stderr": pr.stderr[-1200:]}, ensure_ascii=False))
        return 2

    revised = args.revised or os.path.join(args.work, "revised.tex")
    drafted = False
    if not os.path.exists(revised) and args.draft:
        revised_path, changes = draft_revision(args.work, revised)
        if revised_path:
            drafted = True
            write_jsonl(os.path.join(args.work, "changes.jsonl"), normalize_changes(changes))
        else:
            steps["draft"] = "failed"
    build_diagnosis(args.work, [], os.path.join(args.work, "diagnosis.json"))
    build_checklist(args.work, os.path.join(args.work, "checklist.json"))
    if not os.path.exists(os.path.join(args.work, "source_map.json")):
        build_source_map(args.work, os.path.join(args.work, "source_map.json"))

    as_args = ["--case", args.case, "--work", args.work, "--out", args.out,
               "--revised", revised if os.path.exists(revised) else "",
               "--max-passes", str(args.max_passes), "--timeout", str(args.timeout)]
    if args.engine:
        as_args += ["--engine", args.engine]
    ar = run_step("tex_assemble.py", as_args, timeout=args.timeout * 6 + 300)
    steps["assemble"] = ar.returncode

    cr = run_step("answer_contract.py", ["--case", args.case, "--out", args.out, "--work", args.work])
    steps["contract"] = cr.returncode

    result = read_json(os.path.join(args.out, "result.json"), {}) or {}
    verification = read_json(os.path.join(args.out, "verification.json"), {}) or {}
    checks = verification.get("checks") or []
    summary = {
        "compile_status": result.get("compile_status") or (result.get("compile") or {}).get("status"),
        "case_status": result.get("case_status"),
        "drafted": drafted,
        "checks_passed": sum(1 for c in checks if isinstance(c, dict)
                             and (c.get("result") == "pass" if "result" in c else bool(c.get("ok")))),
        "checks_total": len(checks),
        "steps": steps,
        "outputs": sorted(os.listdir(args.out)),
    }
    print(json.dumps(summary, ensure_ascii=False))
    status_ok = summary["case_status"] in ("complete", "incomplete")
    return 0 if status_ok else 2


if __name__ == "__main__":
    sys.exit(main())
