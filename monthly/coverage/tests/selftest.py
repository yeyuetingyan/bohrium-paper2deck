#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的覆盖率报告验证核验真的会抓。

用法：python tests/selftest.py [--json report.json]
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "coverage_prep.py")
ASM = os.path.join(ROOT, "scripts", "coverage_assemble.py")
EX = os.path.join(ROOT, "examples")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

BASE_REPORT = {
    "verdicts": [
        {"ref_id": "K003", "status": "miss", "cause": "query_term_gap",
         "evidence": {"query_id": "Q01", "field": "title,abstract", "note": "查询式未含 interface/passivation 同义词"}},
        {"ref_id": "K004", "status": "miss", "cause": "field_restriction",
         "evidence": {"query_id": "Q02", "field": "title", "note": "中文题名未在标题字段覆盖"}},
    ],
    "iterations": [
        {"iteration": 1, "queries_added": ["Q01", "Q02"], "new_hits": ["K001", "K002", "K005"]},
        {"iteration": 2, "queries_added": ["Q03", "Q04"], "new_hits": ["K006"]},
    ],
    "coverage_after": 0.8333,
    "notes": "补检新增 1 条命中；残余遗漏已归因。",
}

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:320]})


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def fresh():
    return tempfile.mkdtemp(prefix="cov-")


def prepare(work, input_dir=EX):
    rc, out, err = run([PREP, "--input", input_dir, "--out", work])
    plan_p = os.path.join(work, "plan.json")
    plan = json.load(open(plan_p, encoding="utf-8-sig")) if os.path.exists(plan_p) else {}
    return rc, plan


def assemble(work, out):
    rc, so, se = run([ASM, "--work", work, "--out", out])
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp, encoding="utf-8-sig")) if os.path.exists(rp) else {}
    return rc, res


def with_report(report):
    w = fresh()
    prepare(w)
    json.dump(report, open(os.path.join(w, "report.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    return w


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ---------- A 预处理
    w = fresh()
    rc, plan = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 参考集 6 条 / 结果 5 条 / 查询 4 次",
        plan["frozen"]["reference_set_size"] == 6 and plan["frozen"]["results_size"] == 5
        and plan["frozen"]["queries_size"] == 4, plan.get("frozen"))
    add("A3 命中 4 / 覆盖率 0.6667",
        plan["stats"]["hits"] == 4 and abs(plan["stats"]["coverage"] - 0.6667) < 1e-3, plan["stats"])
    add("A4 漏检 K003 K004 被保留", [m["ref_id"] for m in plan["misses"]] == ["K003", "K004"],
        [m["ref_id"] for m in plan["misses"]])
    add("A5 参考集冻结哈希存在且 64 位",
        len(plan["frozen"]["reference_set_sha256"]) == 64)
    add("A6 DOI 归一命中（K001 走 exact_doi）",
        plan["matrix"][0]["match"]["kind"] == "exact_doi", plan["matrix"][0]["match"])

    # ---------- B 正常路径
    w = with_report(BASE_REPORT)
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res.get("status") == "ok", res.get("status"))
    add("B3 十项核验全过", all(c["status"] == "pass" for c in res.get("checks", [])),
        [c["check"] for c in res.get("checks", []) if c["status"] != "pass"])
    add("B4 产物齐全", all(os.path.exists(os.path.join(out, f)) for f in
                        ("result.json", "verification.json", "coverage.md", "misses.csv",
                         "iteration-effect.json", "report.md")))
    add("B5 覆盖率前后都记录", res["result"]["coverage_before"] == 0.6667
        and res["result"]["coverage_after"] == 0.8333, res["result"])
    add("B6 归因分布统计", res["result"]["cause_breakdown"] == {"query_term_gap": 1, "field_restriction": 1},
        res["result"]["cause_breakdown"])
    add("B7 misses.csv 含两行漏检",
        len(open(os.path.join(out, "misses.csv"), encoding="utf-8").read().strip().splitlines()) == 3)

    # ---------- C 变异
    m1 = copy.deepcopy(BASE_REPORT)
    m1["verdicts"] = [v for v in m1["verdicts"] if v["ref_id"] != "K004"]
    w1 = with_report(m1)
    rc1, r1 = assemble(w1, os.path.join(w1, "out"))
    add("C1 漏掉一条未归类 → misses_covered 失败且 rc2",
        rc1 == 2 and "misses_covered" in r1["failed_hard"], f"rc={rc1} hard={r1['failed_hard']}")

    m2 = copy.deepcopy(BASE_REPORT)
    m2["verdicts"][0]["cause"] = "database_coverage"
    w2 = with_report(m2)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C2 原因不在受控词表 → causes_valid 失败",
        "causes_valid" in r2["failed_hard"], r2["failed_hard"])

    m3 = copy.deepcopy(BASE_REPORT)
    m3["verdicts"][0]["evidence"] = {}
    w3 = with_report(m3)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C3 归因没证据 → cause_evidence_present 失败",
        "cause_evidence_present" in r3["failed_hard"], r3["failed_hard"])

    m4 = copy.deepcopy(BASE_REPORT)
    m4["iterations"][1]["new_hits"] = ["K999"]
    w4 = with_report(m4)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    add("C4 新命中不在参考集 → new_hits_from_refset 失败",
        "new_hits_from_refset" in r4["failed_hard"], r4["failed_hard"])

    m5 = copy.deepcopy(BASE_REPORT)
    m5["iterations"][1]["new_hits"] = []
    w5 = with_report(m5)
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    add("C5 补检无实质新增却报告 → iteration_has_new_hits 失败",
        "iteration_has_new_hits" in r5["failed_hard"], r5["failed_hard"])

    m6 = copy.deepcopy(BASE_REPORT)
    m6["notes"] = "本检索已实时覆盖全部数据库，无遗漏。"
    w6 = with_report(m6)
    rc6, r6 = assemble(w6, os.path.join(w6, "out"))
    add("C6 冒称全库实时覆盖 → no_forbidden_claims 失败",
        "no_forbidden_claims" in r6["failed_hard"], r6["failed_hard"])

    m7 = copy.deepcopy(BASE_REPORT)
    m7["notes"] = "本报告未声称实时覆盖全部数据库，也不承诺无遗漏。"
    w7 = with_report(m7)
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("C7 诚实否认表述不误报（否定语境跳过）",
        "no_forbidden_claims" not in r7.get("failed_hard", []), r7.get("failed_hard"))

    m8 = copy.deepcopy(BASE_REPORT)
    m8["reference_set"] = [{"ref_id": "K001"}]  # 事后缩小分母
    w8 = with_report(m8)
    rc8, r8 = assemble(w8, os.path.join(w8, "out"))
    add("C8 分母被事后改动 → refset_unchanged 失败",
        "refset_unchanged" in r8["failed_hard"], r8["failed_hard"])

    # ---------- D 降级
    empty = tempfile.mkdtemp(prefix="empty-")
    w9 = fresh()
    rc9, plan9 = prepare(w9, input_dir=empty)
    add("D1 没有参考集 → rc2 且 reason=no_reference_set",
        rc9 == 2 and plan9.get("reason") == "no_reference_set", f"rc={rc9} reason={plan9.get('reason')}")

    w10 = fresh()
    rc10, r10 = assemble(w10, os.path.join(w10, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc10 == 2 and r10.get("reason") == "no_plan", f"rc={rc10}")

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
