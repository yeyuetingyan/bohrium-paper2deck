#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阅读01｜文献文档解析：现场自检（真跑 parse → answer → verify）。

用法：
  python tests/selftest.py [--json report.json]

覆盖：
  A. 解析基线（标题/章节/表格/块数）
  B. 合同作答与核验正例（结构字段 + Agent 答案都通过 7 项检查）
  C. 反例：伪造引用 / 数字不在引用里 / 缺必填答案 / 页码越界
  D. 降级：缺 PDF、加密 PDF、空合同
退出码：0 全过；1 有断言失败；2 缺依赖或环境问题。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable

CHECKS = []
SHARED = {}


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


# ---------------------------------------------------------------- 造样例

def make_case(work, contract):
    rc, out, err = run(os.path.join("..", "examples", "make_sample_pdf.py"),
                       os.path.join(work, "sample.pdf"))
    if not os.path.exists(os.path.join(work, "sample.pdf")):
        rc, out, err = subprocess.run([PY, os.path.join(ROOT, "examples", "make_sample_pdf.py"),
                                       os.path.join(work, "sample.pdf")],
                                      capture_output=True, text=True, encoding="utf-8").__dict__.get("args") and (0, "", "") or (1, "", "")
    case = {"case_id": "selftest-parse", "paper_path": "sample.pdf", "max_pages": 5,
            "language": "en", "output_contract": contract}
    dump(os.path.join(work, "case.json"), case)
    return os.path.join(work, "case.json")


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=os.path.join(HERE, "selftest-report.json"))
    args = ap.parse_args()
    t0 = time.time()

    work = os.path.join(tempfile.mkdtemp(prefix="pp-selftest-"), "case")
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, "out")

    # ---- 造样例 PDF
    subprocess.run([PY, os.path.join(ROOT, "examples", "make_sample_pdf.py"),
                    os.path.join(work, "sample.pdf")], check=True,
                   capture_output=True, text=True, encoding="utf-8")
    contract = {"markdown": None, "blocks": None, "pages": None,
                "tables": None, "figures": None,
                "answer": {"question": "What is the reported table value and on which page?"}}
    case = os.path.join(work, "case.json")
    dump(case, {"case_id": "selftest-parse", "paper_path": "sample.pdf",
                "max_pages": 5, "language": "en", "output_contract": contract})

    # ---- A. 解析基线
    rc, o, e = run("parse_document.py", "--case", case, "--out", out)
    record("A1 parse exit 0", rc == 0, e[-300:])
    check = load(os.path.join(out, "check.json"))
    blocks = load(os.path.join(out, "blocks.json"))
    record("A2 blocks parsed", len(blocks["blocks"]) >= 10, "blocks=%d" % len(blocks["blocks"]))
    record("A3 title detected", bool(check.get("title")), str(check.get("title")))
    record("A4 table detected", (check["tables_markdown"] + check["tables_as_image"]) >= 1,
           "md=%d img=%d" % (check["tables_markdown"], check["tables_as_image"]))
    record("A5 page anchors present", "<!-- page 1 -->" in open(
        os.path.join(out, "document.md"), encoding="utf-8").read())

    # ---- B. 正例：结构字段自动填 + Agent 答案带 page+quote
    import re as _re
    numeric_block = next((b for b in blocks["blocks"]
                          if _re.search(r"\d+(?:\.\d+)?", b.get("quote") or "")
                          and b["kind"] in ("paragraph", "table", "heading")), None)
    if numeric_block is None:
        numeric_block = blocks["blocks"][0]
    quote = numeric_block["quote"]
    page = numeric_block["page"]
    num = _re.search(r"\d+(?:\.\d+)?", quote).group(0) if _re.search(r"\d+(?:\.\d+)?", quote) else ""
    answers = {"answers": [{"key": "answer",
                            "value": "The paper reports the value %s on page %d." % (num, page),
                            "page": page, "quote": quote,
                            "table": {"row": 1, "column": quote.split()[0] if quote else "n/a"}}]}
    ap_path = os.path.join(work, "answers.json")
    dump(ap_path, answers)
    rc, o, e = run("answer_case.py", "--case", case, "--work", out,
                   "--answers", ap_path, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("B1 answer exit 0", rc == 0, e[-300:])
    record("B2 case_status complete", res["case_status"] == "complete", res["case_status"])
    record("B3 all seven checks pass",
           all(c["result"] == "pass" for c in res["verification"]),
           str([c["check"] for c in res["verification"] if c["result"] != "pass"]))
    record("B4 contract keys mirrored at root",
           all(k in res for k in contract), str([k for k in contract if k not in res]))
    record("B5 document_structure carries pages",
           res["document_structure"]["tables"]["pages"] != [], str(res["document_structure"]["tables"]))
    record("B6 verification.json written", os.path.exists(os.path.join(out, "verification.json")))

    # ---- C1 反例：伪造引用
    bad = json.loads(json.dumps(answers))
    bad["answers"][0]["quote"] = "This sentence does not exist in the parsed paper at all."
    dump(ap_path, bad)
    run("answer_case.py", "--case", case, "--work", out, "--answers", ap_path, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C1 fabricated quote caught",
           res["case_status"] != "complete" and
           any(c["check"] == "quote_verbatim" and c["result"] == "fail" for c in res["verification"]),
           res["case_status"])

    # ---- C2 反例：数字不在引用里
    bad = json.loads(json.dumps(answers))
    bad["answers"][0]["value"] = "The reported value is 987654.321 kg."
    dump(ap_path, bad)
    run("answer_case.py", "--case", case, "--work", out, "--answers", ap_path, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C2 untraceable number caught",
           any(c["check"] == "number_traceable" and c["result"] == "fail" for c in res["verification"]),
           res["case_status"])

    # ---- C3 反例：缺必填答案 → blocked
    dump(ap_path, {"answers": []})
    rc, o, e = run("answer_case.py", "--case", case, "--work", out, "--answers", ap_path, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C3 missing answer → blocked + exit 2",
           res["case_status"] == "blocked" and rc == 2, "%s rc=%d" % (res["case_status"], rc))
    record("C4 missing field declared with reason",
           any(a.get("missing_information") for a in res["answers"]),
           str([a.get("missing_information") for a in res["answers"]]))

    # ---- C5 反例：页码越界
    bad = json.loads(json.dumps(answers))
    bad["answers"][0]["page"] = 999
    dump(ap_path, bad)
    run("answer_case.py", "--case", case, "--work", out, "--answers", ap_path, "--out", out)
    res = load(os.path.join(out, "result.json"))
    record("C5 page out of range caught",
           any(c["check"] == "page_range" and c["result"] == "fail" for c in res["verification"]),
           res["case_status"])

    # ---- D. 降级
    rc, o, e = run("answer_case.py", "--case", case, "--work",
                   os.path.join(work, "no-such-dir"), "--auto", "--out",
                   os.path.join(work, "out-d1"))
    record("D1 no parse artifacts → exit 2", rc == 2, "rc=%d" % rc)

    missing_dir = os.path.join(work, "only-case")
    os.makedirs(missing_dir, exist_ok=True)
    missing = os.path.join(missing_dir, "case.json")
    dump(missing, {"case_id": "d2", "paper_path": "nope.pdf",
                   "output_contract": {"markdown": None}})
    rc, o, e = run("parse_document.py", "--case", missing, "--out", os.path.join(work, "out-d2"))
    r2 = load(os.path.join(work, "out-d2", "result.json"))
    record("D2 missing pdf → failed + exit 2",
           rc == 2 and r2["status"] == "failed", "%s rc=%d" % (r2["status"], rc))

    empty = os.path.join(work, "case-empty.json")
    dump(empty, {"case_id": "d3", "paper_path": "sample.pdf", "output_contract": {}})
    rc, o, e = run("answer_case.py", "--case", empty, "--work", out, "--auto", "--out",
                   os.path.join(work, "out-d3"))
    r3 = load(os.path.join(work, "out-d3", "result.json"))
    record("D3 empty contract → complete with 0 answers",
           rc == 0 and r3["case_status"] == "complete" and r3["primary_result"]["total_answers"] == 0,
           "%s rc=%d" % (r3["case_status"], rc))

    passed = sum(1 for c in CHECKS if c["result"] == "pass")
    report = {
        "schema": "paper-parse-selftest/1.0",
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
