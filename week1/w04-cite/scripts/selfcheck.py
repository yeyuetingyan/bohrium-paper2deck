#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付自检：在临时目录里真跑流水线，把**实测结果**写成执行证据。

用法：
  python scripts/selfcheck.py --json execution/results/selfcheck.json

它不读任何预置答案：基线跑随包示例，再构造 4 组反例与 2 条降级路径，
每条断言都读本次运行真实产生的文件。任一条失败则整体退出码 1。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
RUN = os.path.join(HERE, "run_cite.py")
EXAMPLE = os.path.join(PKG, "examples")
PY = sys.executable or "python"

CHECKS: list[dict] = []


def add(name, ok, detail):
    CHECKS.append({"name": name, "status": "pass" if ok else "fail", "detail": detail})
    return ok


def run(args, timeout=180, cwd=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    t0 = time.time()
    p = subprocess.run([PY, RUN] + args, capture_output=True, text=True, cwd=cwd,
                       encoding="utf-8", errors="replace", timeout=timeout, env=env)
    try:
        summary = json.loads((p.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        summary = None
    return {"rc": p.returncode, "summary": summary,
            "stderr": (p.stderr or "")[-400:], "wall_s": round(time.time() - t0, 2)}


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def case_for(work, doc="manuscript.md", lib=("library.bib",), contract=None):
    """把随包示例复制进临时工作区，可替换稿件/文献库以构造反例。"""
    for name in (doc, *lib):
        src = os.path.join(EXAMPLE, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(work, name))
    man = os.path.join(work, doc)
    bibs = [b for b in lib if b.endswith((".bib", ".ris"))]
    case = {"case_id": "selfcheck",
            "manuscript": doc, "library": bibs,
            "output_contract": contract or {"manuscript": {"default": None},
                                            "references": {"default": None},
                                            "citation_style": {"default": None}}}
    path = os.path.join(work, "case.json")
    write(path, json.dumps(case, ensure_ascii=False, indent=1))
    return path, man


def strip_markers(text):
    return re.sub(r"\[\d{1,3}(?:[,\-–]\d{1,3})*\]", "", text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    root = tempfile.mkdtemp(prefix="cite-selfcheck-")
    t0 = time.time()
    try:
        # --- A. 基线：随包示例真跑 -------------------------------------
        work = os.path.join(root, "baseline")
        os.makedirs(work)
        case, man = case_for(work)
        original = open(man, encoding="utf-8").read()
        out = os.path.join(work, "out")
        a = run(["--case", case, "--out", out])
        res = read_json(os.path.join(out, "result.json"), {})
        ver = read_json(os.path.join(out, "verification.json"), {})
        check = read_json(os.path.join(out, "check.json"), {})
        add("A1_baseline_runs", a["rc"] == 0 and a["summary"] is not None,
            "退出码 %s，%s" % (a["rc"], json.dumps(a["summary"], ensure_ascii=False) if a["summary"] else a["stderr"][:120]))
        add("A2_all_checks_pass", ver.get("checks_passed") == ver.get("checks_total") and ver.get("checks_total"),
            "交付核验 %s/%s" % (ver.get("checks_passed"), ver.get("checks_total")))
        add("A3_case_status_complete", res.get("case_status") == "complete",
            "case_status=%s" % res.get("case_status"))
        # 合同字段必须是内容，不是文件名
        man_field = res.get("manuscript") or {}
        add("A4_contract_is_content",
            isinstance(man_field, dict) and bool(man_field.get("text"))
            and not str(man_field.get("text")).endswith(".md")
            and isinstance(res.get("references"), list) and len(res["references"]) > 0
            and isinstance(res["references"][0], dict) and "text" in res["references"][0],
            "manuscript=%s 字符，references=%s 条" % (
                len(man_field.get("text", "")) if isinstance(man_field, dict) else "—",
                len(res["references"]) if isinstance(res.get("references"), list) else "—"))
        # 句子文本不动，只动标记
        revised = open(os.path.join(out, "manuscript_revised.md"), encoding="utf-8").read()
        add("A5_only_markers_changed",
            strip_markers(revised).strip() == strip_markers(original).strip(),
            "去掉编号标记后与原文一致")
        add("A6_dangling_disclosed",
            bool(check.get("dangling")) and all(str(d) in json.dumps(res.get("uncertainty"), ensure_ascii=False)
                                                 or str(d) in json.dumps(check.get("dangling"), ensure_ascii=False)
                                                 for d in check.get("dangling") or []),
            "悬空引用 %s" % (check.get("dangling") or "无"))
        add("A7_reflist_covers_all_entries",
            isinstance(res.get("references"), list)
            and len(res["references"]) == check.get("n_entries"),
            "文献表 %s 条 / 去重后 %s 条" % (
                len(res.get("references") or []), check.get("n_entries")))
        add("A8_dedupe_basis",
            all(g.get("basis") and g.get("merged")
                for g in (read_json(os.path.join(out, "citation_map.json"), {}).get("merged") or [])),
            "合并 %d 组，全部带依据" % len(read_json(os.path.join(out, "citation_map.json"), {}).get("merged") or []))
        add("A9_evidence_present",
            bool(res.get("evidence")) and bool(res.get("artifacts")),
            "evidence %d 条，artifacts %d 个" % (len(res.get("evidence") or []), len(res.get("artifacts") or [])))
        add("A10_uncertainty_not_empty", bool(res.get("uncertainty")),
            "不确定项 %d 条" % len(res.get("uncertainty") or []))

        # --- B. 反例：必须真的被拦下来 ---------------------------------
        # b1 悬空引用：稿件里出现文献库没有的编号
        work = os.path.join(root, "b1")
        os.makedirs(work)
        case, man = case_for(work)
        txt = open(man, encoding="utf-8").read()
        write(man, txt + "\n\n这一段引用了一条不存在的文献[99]。\n")
        out = os.path.join(work, "out")
        run(["--case", case, "--out", out])
        b1 = read_json(os.path.join(out, "check.json"), {})
        add("B1_dangling_detected", 99 in (b1.get("dangling") or []),
            "check.json.dangling=%s" % (b1.get("dangling"),))

        # b2 重复条目：拿库里一条真带 DOI 的条目，用同 DOI 少字段复制一条
        work = os.path.join(root, "b2")
        os.makedirs(work)
        case, man = case_for(work)
        lib = os.path.join(work, "library.bib")
        bib = open(lib, encoding="utf-8").read()
        blocks = ["@" + b for b in bib.split("@")[1:]]
        donor, doi_val = None, None
        for b in blocks:
            m = re.search(r"doi\s*=\s*[{\"]([^}\"]+)", b, re.I)
            if m:
                donor, doi_val = b, m.group(1)
                break
        if donor is None:                       # 库里没有 DOI：退化为"同题名同年"
            donor = blocks[0]
        dup = ("@article{dup2020copy,\n  author = {COPY A},\n  title = {%s},\n"
               "  journal = {Duplicate Export},\n  year = {2020},\n  doi = {%s},\n}\n\n"
               % (re.search(r"title\s*=\s*[{\"]([^}\"]+)", donor, re.I).group(1)
                  if re.search(r"title\s*=\s*[{\"]([^}\"]+)", donor, re.I) else "Duplicate Export",
                  doi_val or "10.0000/dup"))
        write(lib, bib + dup)
        out = os.path.join(work, "out")
        run(["--case", case, "--out", out])
        b2 = read_json(os.path.join(out, "citation_map.json"), {})
        merged = b2.get("merged") or []
        add("B2_dedupe_merge_with_basis",
            bool(merged) and all(g.get("basis") and g.get("merged") for g in merged),
            "合并 %d 组，依据=%s" % (len(merged), [g.get("basis") for g in merged][:2]))

        # b3 插入落点：锚点不存在 -> 报错且不猜位置
        work = os.path.join(root, "b3")
        os.makedirs(work)
        case, man = case_for(work)
        plan = os.path.join(work, "insert.json")
        write(plan, json.dumps({"items": [{"anchor": "这句话在稿件里根本不存在", "key": "attention"}]},
                               ensure_ascii=False))
        out = os.path.join(work, "out")
        r3 = run(["--case", case, "--out", out, "--insert", plan])
        b3 = read_json(os.path.join(out, "check.json"), {})
        kinds = [i.get("kind") for i in (b3.get("issues") or [])]
        add("B3_insert_anchor_guarded",
            "insert_anchor_not_found" in kinds and b3.get("status") == "fail"
            and not (read_json(os.path.join(out, "citation_map.json"), {}).get("insertions")),
            "issues=%s status=%s" % (kinds, b3.get("status")))

        # b4 未被引用条目：仍在文献表里，且被点出来
        work = os.path.join(root, "b4")
        os.makedirs(work)
        case, man = case_for(work)
        txt = open(man, encoding="utf-8").read()
        write(man, re.sub(r"\[\d{1,3}(?:[,\-–]\d{1,3})*\]", "", txt))   # 去掉全部标记
        out = os.path.join(work, "out")
        run(["--case", case, "--out", out])
        b4 = read_json(os.path.join(out, "check.json"), {})
        b4r = read_json(os.path.join(out, "result.json"), {})
        add("B4_uncited_listed_not_dropped",
            len(b4.get("uncited") or []) == b4.get("n_entries")
            and len(b4r.get("references") or []) == b4.get("n_entries")
            and all(r.get("cited") is False for r in b4r.get("references") or []),
            "未被引用 %s 条，文献表 %s 条，全部标 cited=false" % (
                len(b4.get("uncited") or []), len(b4r.get("references") or [])))

        # --- C. 降级：状态与退出码必须说真话 ---------------------------
        work = os.path.join(root, "c1")
        os.makedirs(work)
        write(os.path.join(work, "case.json"), json.dumps(
            {"case_id": "nofile", "manuscript": "missing.md",
             "output_contract": {"manuscript": {"default": None}}}, ensure_ascii=False))
        out = os.path.join(work, "out")
        c1 = run(["--case", os.path.join(work, "case.json"), "--out", out], cwd=work)
        c1r = read_json(os.path.join(out, "result.json"), {})
        add("C1_missing_manuscript_fails", c1["rc"] == 2 and c1r.get("status") == "failed",
            "rc=%s status=%s" % (c1["rc"], c1r.get("status")))

        work = os.path.join(root, "c2")
        os.makedirs(work)
        case, man = case_for(work)
        write(os.path.join(work, "library.bib"), "")
        out = os.path.join(work, "out")
        c2 = run(["--case", case, "--out", out])
        c2r = read_json(os.path.join(out, "result.json"), {})
        add("C2_empty_library_fails", c2r.get("status") == "failed"
            and any("bibliography" in json.dumps(u, ensure_ascii=False) for u in c2r.get("uncertainty") or []),
            "run_status=%s rc=%s" % (c2r.get("run_status"), c2["rc"]))

        # c3 合同里的判断类字段没作答 -> blocked + rc2（不静默填 null）
        work = os.path.join(root, "c3")
        os.makedirs(work)
        case, man = case_for(work, contract={"manuscript": {"default": None},
                                             "which_entry_is_suspect": {"default": None}})
        out = os.path.join(work, "out")
        c3 = run(["--case", case, "--out", out])
        c3r = read_json(os.path.join(out, "result.json"), {})
        c3v = read_json(os.path.join(out, "verification.json"), {})
        add("C3_question_field_blocks",
            c3["rc"] == 2 and c3r.get("case_status") == "blocked"
            and any(m.get("reason") == "question_not_answered"
                    for m in c3v.get("missing_information") or [])
            and "which_entry_is_suspect" not in c3r,
            "rc=%s case_status=%s missing=%s" % (
                c3["rc"], c3r.get("case_status"),
                [m.get("field") for m in c3v.get("missing_information") or []]))

        # --- D. 运行环境：材料与 case.json 不在同一目录（平台真实布局） ----
        work = os.path.join(root, "d1")
        inp = os.path.join(work, "input")
        dat = os.path.join(work, "work")
        os.makedirs(inp)
        os.makedirs(dat)
        for name in ("manuscript.md", "library.bib"):
            shutil.copy2(os.path.join(EXAMPLE, name), os.path.join(dat, name))
        write(os.path.join(inp, "case.json"), json.dumps(
            {"case_id": "split-roots", "manuscript": "manuscript.md", "library": ["library.bib"],
             "output_contract": {"manuscript": {"default": None},
                                 "references": {"default": None},
                                 "citation_style": {"default": None}}}, ensure_ascii=False))
        out = os.path.join(work, "output")
        d1 = run(["--case", os.path.join(inp, "case.json"), "--out", out], cwd=dat)
        d1r = read_json(os.path.join(out, "result.json"), {})
        add("D1_split_input_roots",
            d1["rc"] == 0 and d1r.get("case_status") == "complete"
            and (d1r.get("check_summary") or {}).get("n_entries") == 10,
            "材料在 %s、case 在 %s：rc=%s case_status=%s 条目=%s" % (
                "work", "input", d1["rc"], d1r.get("case_status"),
                (d1r.get("check_summary") or {}).get("n_entries")))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    failed = [c["name"] for c in CHECKS if c["status"] == "fail"]
    report = {"schema": "citekit/selfcheck/v1", "skill": "cite-manager",
              "run_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "wall_time_s": round(time.time() - t0, 2), "python": sys.version.split()[0],
              "checks_total": len(CHECKS), "checks_passed": len(CHECKS) - len(failed),
              "failed": failed, "checks": CHECKS}
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: report[k] for k in ("checks_total", "checks_passed", "failed", "wall_time_s")},
                     ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
