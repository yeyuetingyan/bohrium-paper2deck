#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的矩阵验证核验真的会抓。

用法：python tests/selftest.py [--json report.json]
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "compare_prep.py")
ASM = os.path.join(ROOT, "scripts", "compare_assemble.py")
EX = os.path.join(ROOT, "examples")
MATRIX = os.path.join(EX, "matrix.json")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:300]})


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def fresh():
    return tempfile.mkdtemp(prefix="cmp-")


def prepare(work, input_dir=EX):
    rc, out, err = run([PREP, "--input", input_dir, "--out", work])
    plan_p = os.path.join(work, "plan.json")
    plan = json.load(open(plan_p, encoding="utf-8")) if os.path.exists(plan_p) else {}
    corpus_p = os.path.join(work, "corpus.json")
    corpus = json.load(open(corpus_p, encoding="utf-8")) if os.path.exists(corpus_p) else {}
    return rc, plan, corpus


def assemble(work, out):
    rc, so, se = run([ASM, "--work", work, "--out", out])
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else {}
    return rc, res


def with_matrix(data):
    w = fresh()
    prepare(w)
    json.dump(data, open(os.path.join(w, "matrix.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return w


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    base = json.load(open(MATRIX, encoding="utf-8"))

    # ---------- A 预处理
    w = fresh()
    rc, plan, corpus = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 读到 3 篇文档 9 段", len(plan.get("documents", [])) == 3
        and sum(d["paragraphs"] for d in plan["documents"]) == 9,
        [(d["doc_id"], d["paragraphs"]) for d in plan.get("documents", [])])
    add("A3 抽到候选数值", plan.get("candidate_count", 0) >= 10, plan.get("candidate_count"))
    add("A4 段号可用作定位", all("paragraph_id" in p for v in corpus.values() for p in v["paragraphs"]))
    add("A5 工单字段被读入", len(plan.get("fields", [])) >= 6, plan.get("fields"))

    # ---------- B 正常路径
    shutil.copy(MATRIX, os.path.join(w, "matrix.json"))
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res.get("status") == "ok", res.get("status"))
    add("B3 十项核验全过", all(c["status"] == "pass" for c in res.get("checks", [])),
        [c["check"] for c in res.get("checks", []) if c["status"] != "pass"])
    add("B4 产物齐全", all(os.path.exists(os.path.join(out, f)) for f in
                        ("result.json", "verification.json", "matrix.csv", "report.md")))
    add("B5 每个单元格都带来源与段号",
        all(c.get("source_document_id") and c.get("paragraph_id") for c in res["matrix"]))
    add("B6 不可比与未报告都保留",
        len(res.get("noncomparable", [])) == 1 and len(res.get("unreported", [])) == 3,
        f"noncmp={len(res.get('noncomparable', []))} unrep={len(res.get('unreported', []))}")
    add("B7 可比性结论带六个维度", all(
        set(d.lower() for d in c.get("dims_checked", [])) >=
        {"task", "metric", "units", "material", "pollutant", "budget"} for c in res["comparisons"]))

    # ---------- C 变异：必须被抓到
    m1 = copy.deepcopy(base)
    m1["cells"][3]["quote"] = "这句话在原文里根本不存在，降解率达到 99%"
    w1 = with_matrix(m1)
    rc1, r1 = assemble(w1, os.path.join(w1, "out"))
    add("C1 伪造引文 → quote_verbatim 失败且 rc2",
        rc1 == 2 and "quote_verbatim" in r1.get("failed_hard", []),
        f"rc={rc1} hard={r1.get('failed_hard')}")

    m2 = copy.deepcopy(base)
    m2["cells"][3]["value"] = "95"
    w2 = with_matrix(m2)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C2 数值与引文不符 → numbers_in_quote 失败",
        "numbers_in_quote" in r2.get("failed_hard", []), r2.get("failed_hard"))

    m3 = copy.deepcopy(base)
    m3["cells"] = [c for c in m3["cells"] if c.get("paper") != "paper-C"]
    m3["noncomparable"] = []
    m3["unreported"] = [x for x in m3["unreported"] if x.get("paper") != "paper-C"]
    m3["comparisons"] = [c for c in m3["comparisons"] if "paper-C" not in (c.get("papers") or [])]
    w3 = with_matrix(m3)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C3 漏掉一篇论文 → docs_covered 失败",
        "docs_covered" in r3.get("failed_hard", []), r3.get("failed_hard"))

    m4 = copy.deepcopy(base)
    m4["comparisons"][0]["dims_checked"] = ["task", "metric", "units"]
    w4 = with_matrix(m4)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    add("C4 可比性只查了 3 个维度 → comparability_tested 失败",
        "comparability_tested" in r4.get("failed_hard", []), r4.get("failed_hard"))

    m5 = copy.deepcopy(base)
    m5["comparisons"][1]["cause"] = "vibes"
    w5 = with_matrix(m5)
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    add("C5 归因不在受控词表 → verdicts_valid 失败",
        "verdicts_valid" in r5.get("failed_hard", []), r5.get("failed_hard"))

    m6 = copy.deepcopy(base)
    m6["comparisons"] = []
    w6 = with_matrix(m6)
    rc6, r6 = assemble(w6, os.path.join(w6, "out"))
    add("C6 完全不给比较结论 → comparability_tested 失败",
        "comparability_tested" in r6.get("failed_hard", []), r6.get("failed_hard"))

    m7 = copy.deepcopy(base)
    m7["cells"].append({"field": "不存在的字段", "paper": "paper-A", "value": "1", "unit": "个",
                        "source_document_id": "paper-A", "paragraph_id": "p002", "quote": "在 300 W 氙灯"})
    w7 = with_matrix(m7)
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("C7 字段不在工单里 → fields_in_schema 失败",
        "fields_in_schema" in r7.get("failed_hard", []), r7.get("failed_hard"))

    # ---------- D 降级
    empty = fresh()
    rc8, plan8, _ = prepare(empty, input_dir=tempfile.mkdtemp(prefix="empty-"))
    add("D1 没有工单 → rc2 且 reason=no_workorder",
        rc8 == 2 and plan8.get("reason") == "no_workorder", f"rc={rc8} reason={plan8.get('reason')}")

    w9 = fresh()
    rc9, r9 = assemble(w9, os.path.join(w9, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc9 == 2 and r9.get("reason") == "no_plan", f"rc={rc9}")

    passed = sum(1 for c in checks if c["status"] == "pass")
    report = {"checks": checks, "total": len(checks), "passed": passed,
              "failed": len(checks) - passed, "ok": passed == len(checks)}
    print(json.dumps({"total": len(checks), "passed": passed, "failed": len(checks) - passed,
                      "ok": passed == len(checks)}, ensure_ascii=False))
    for c in checks:
        if c["status"] != "pass":
            print("FAIL:", c["check"], "|", c["detail"])
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
