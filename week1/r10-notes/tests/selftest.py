#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阅读10｜文献总结与结构化笔记：现场自检（真跑 build → answer → verify）。

用法：
  python tests/selftest.py [--json tests/selftest-report.json]

覆盖：
  A. 笔记基线（章节对齐 / 字段覆盖 / 锚点命中 / notes.md 结构）
  B. 合同作答与核验正例（结构字段确定性填 + Agent 答案，7 项检查全过）
  C. 反例：伪造引用 / 数字无来源 / 缺必填答案（blocked）/ 页码越界 / 表格列不匹配
  D. 降级：缺笔记产物、缺 PDF、空合同
退出码：0 全过；1 有断言失败。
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
ROOT = os.path.dirname(HERE)
PY = sys.executable

CHECKS = []


def record(name, ok, detail=""):
    CHECKS.append({"check": name, "result": "pass" if ok else "fail", "detail": detail})
    print(("[PASS] " if ok else "[FAIL] ") + name + ((" :: " + detail) if detail and not ok else ""))


def run(script, *args):
    cmd = [PY, os.path.join(ROOT, "scripts", script)] + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8",
                                PYTHONDONTWRITEBYTECODE="1"))
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


CONTRACT = {
    "title": {"type": "string"},
    "authors": {"type": "string"},
    "sections": {"type": "array"},
    "research_question": {"type": "string"},
    "data": {"type": "string"},
    "conditions": {"type": "array"},
    "findings": {"type": "array"},
    "limitations": {"type": "array"},
    "concepts": {"type": "array"},
    "notes_total": {"type": "integer"},
    "summary": {"type": "string", "question": "用三句话总结这篇论文"},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=os.path.join(HERE, "selftest-report.json"))
    args = ap.parse_args()
    t0 = time.time()

    work = os.path.join(tempfile.mkdtemp(prefix="pn-selftest-"), "case")
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, "out")

    subprocess.run([PY, os.path.join(ROOT, "examples", "make_sample_pdf.py"),
                    os.path.join(work, "sample.pdf")], check=True,
                   capture_output=True, text=True, encoding="utf-8")
    case = os.path.join(work, "case.json")
    dump(case, {"case_id": "selftest-notes", "paper_path": "sample.pdf",
                "max_pages": 5, "language": "en", "output_contract": CONTRACT})

    # ---- A. 笔记基线
    rc, o, e = run("build_notes.py", "--case", case, "--out", out)
    record("A1 build exit 0", rc == 0, e[-300:])
    check = load(os.path.join(out, "check.json"))
    notes = load(os.path.join(out, "notes.json"))
    anchors = load(os.path.join(out, "anchors.json"))
    record("A2 sections follow the paper", len(notes.get("sections") or []) >= 4,
           "sections=%d" % len(notes.get("sections") or []))
    record("A3 notes extracted", sum(len(s.get("notes") or [])
                                     for s in notes.get("sections") or []) >= 8,
           "notes=%d" % sum(len(s.get("notes") or []) for s in notes.get("sections") or []))
    record("A4 anchors verified one by one",
           check.get("anchor_checked") and check.get("anchor_valid") == check.get("anchor_checked"),
           "%s/%s" % (check.get("anchor_valid"), check.get("anchor_checked")))
    record("A5 field coverage reported",
           all(v for v in (check.get("field_coverage") or {}).values()),
           str(check.get("field_coverage")))
    record("A6 notes.md carries page markers", bool(re.search(r"p\d", 
           open(os.path.join(out, "notes.md"), encoding="utf-8").read())))
    record("A7 anchors file keeps page+quote+hash",
           all(a.get("page") and a.get("quote") and a.get("hash")
               for a in (anchors.get("items") or [])[:5]))

    # ---- B. 正例
    rq = next((x for x in ((notes.get("fields") or {}).get("research_question") or [])
               if x.get("anchor")), None)
    if rq is None:
        record("B0 research-question note exists", False, "no anchored RQ note")
        rq = {"text": "", "anchor": {"page": 1, "quote": ""}}
    quote = rq["anchor"]["quote"]
    page = rq["anchor"]["page"]
    answers = {"answers": [{"key": "summary", "value": "论文研究稀疏路由能否匹配全自注意力。",
                            "page": page, "quote": quote}]}
    apath = os.path.join(work, "answers.json")
    dump(apath, answers)
    rc, o, e = run("answer_notes.py", "--case", case, "--work", out,
                   "--answers", apath, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("B1 answer exit 0", rc == 0, e[-300:])
    record("B2 case_status complete", res.get("case_status") == "complete", str(res.get("case_status")))
    record("B3 all seven checks pass",
           all(c["result"] == "pass" for c in res["verification"]),
           str([c["check"] for c in res["verification"] if c["result"] != "pass"]))
    record("B4 contract keys mirrored at root",
           all(k in res for k in CONTRACT), str([k for k in CONTRACT if k not in res]))
    record("B5 deterministic fields are not null",
           all(res.get(k) not in (None, "", [], {}) for k in
               ("title", "authors", "sections", "research_question", "notes_total")),
           str({k: res.get(k) for k in ("title", "notes_total")}))
    record("B6 document_structure keeps anchor pages",
           bool(res["document_structure"]["anchor_pages"]["section_note"]),
           str(res["document_structure"]["anchor_pages"]))
    record("B7 verification.json written", os.path.exists(os.path.join(out, "verification.json")))

    # ---- C1 伪造引用
    bad = json.loads(json.dumps(answers))
    bad["answers"][0]["quote"] = "这句话在论文任何一页都不存在，纯属编造。"
    dump(apath, bad)
    run("answer_notes.py", "--case", case, "--work", out, "--answers", apath, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C1 fabricated quote caught",
           res["case_status"] != "complete" and
           any(c["check"] == "quote_verbatim" and c["result"] == "fail"
               for c in res["verification"]), str(res["case_status"]))

    # ---- C2 数字无来源
    bad = json.loads(json.dumps(answers))
    bad["answers"][0]["value"] = "该模型报告了 987654.321 的 BLEU 提升。"
    dump(apath, bad)
    run("answer_notes.py", "--case", case, "--work", out, "--answers", apath, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C2 untraceable number caught",
           any(c["check"] == "number_traceable" and c["result"] == "fail"
               for c in res["verification"]), str(res["case_status"]))

    # ---- C3 缺必填答案 → blocked
    dump(apath, {"answers": []})
    rc, o, e = run("answer_notes.py", "--case", case, "--work", out,
                   "--answers", apath, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C3 missing answer → blocked + exit 2",
           res["case_status"] == "blocked" and rc == 2,
           "%s rc=%d" % (res["case_status"], rc))
    record("C4 missing field declared with reason",
           any(a.get("missing_information") for a in res["answers"]),
           str([a.get("missing_information") for a in res["answers"]]))

    # ---- C5 页码越界
    bad = json.loads(json.dumps(answers))
    bad["answers"][0]["page"] = 999
    dump(apath, bad)
    run("answer_notes.py", "--case", case, "--work", out, "--answers", apath, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C5 page out of range caught",
           any(c["check"] == "page_range" and c["result"] == "fail"
               for c in res["verification"]), str(res["case_status"]))

    # ---- C6 表格列名与引用不一致
    bad = json.loads(json.dumps(answers))
    bad["answers"][0]["table"] = {"row": 2, "column": "A_COLUMN_NOT_IN_QUOTE"}
    dump(apath, bad)
    run("answer_notes.py", "--case", case, "--work", out, "--answers", apath, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C6 table column mismatch caught",
           any(c["check"] == "table_cell_consistency" and c["result"] == "fail"
               for c in res["verification"]), str(res["case_status"]))

    # ---- D. 降级
    rc, o, e = run("answer_notes.py", "--case", case, "--work",
                   os.path.join(work, "no-such-dir"), "--auto", "--out",
                   os.path.join(work, "out-d1"))
    record("D1 no note artifacts → blocked + exit 2", rc == 2, "rc=%d" % rc)

    missing_dir = os.path.join(work, "only-case")
    os.makedirs(missing_dir, exist_ok=True)
    missing = os.path.join(missing_dir, "case.json")
    dump(missing, {"case_id": "d2", "paper_path": "nope.pdf",
                   "output_contract": {"title": {"type": "string"}}})
    rc, o, e = run("build_notes.py", "--case", missing, "--out", os.path.join(work, "out-d2"))
    r2 = load(os.path.join(work, "out-d2", "result.json"))
    record("D2 missing pdf → failed + exit 2",
           rc == 2 and r2.get("status") == "failed",
           "%s rc=%d" % (r2.get("status"), rc))

    empty = os.path.join(work, "case-empty.json")
    dump(empty, {"case_id": "d3", "paper_path": "sample.pdf", "output_contract": {}})
    rc, o, e = run("answer_notes.py", "--case", empty, "--work", out, "--auto", "--out",
                   os.path.join(work, "out-d3"))
    r3 = load(os.path.join(work, "out-d3", "result.json"))
    record("D3 empty contract → complete with 0 answers",
           rc == 0 and r3.get("case_status") == "complete" and
           r3["primary_result"]["total_answers"] == 0,
           "%s rc=%d" % (r3.get("case_status"), rc))

    passed = sum(1 for c in CHECKS if c["result"] == "pass")
    report = {
        "schema": "paper-notes-selftest/1.0",
        "generated_by": "tests/selftest.py",
        "python": sys.version.split()[0],
        "wall_time_s": round(time.time() - t0, 2),
        "summary": {"checks": len(CHECKS), "passed": passed,
                    "failed": len(CHECKS) - passed},
        "checks": CHECKS,
    }
    dump(args.json, report)
    print(json.dumps(report["summary"], ensure_ascii=False))
    shutil.rmtree(os.path.dirname(work), ignore_errors=True)
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
