#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的回复验证核验真的会抓。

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
PREP = os.path.join(ROOT, "scripts", "revision_prep.py")
ASM = os.path.join(ROOT, "scripts", "revision_assemble.py")
EX = os.path.join(ROOT, "examples")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:320]})


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def fresh():
    return tempfile.mkdtemp(prefix="rev-")


def prepare(work, input_dir=EX):
    rc, out, err = run([PREP, "--input", input_dir, "--out", work])
    plan_p = os.path.join(work, "plan.json")
    plan = json.load(open(plan_p, encoding="utf-8")) if os.path.exists(plan_p) else {}
    return rc, plan


def assemble(work, out):
    rc, so, se = run([ASM, "--work", work, "--out", out])
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else {}
    return rc, res


def with_fixture(base_dir, revised=None, response=None):
    w = fresh()
    prepare(w)
    shutil.copy(os.path.join(EX, "revised.md"), os.path.join(w, "revised.md"))
    shutil.copy(os.path.join(EX, "response.json"), os.path.join(w, "response.json"))
    if revised is not None:
        open(os.path.join(w, "revised.md"), "w", encoding="utf-8", newline="\n").write(revised)
    if response is not None:
        json.dump(response, open(os.path.join(w, "response.json"), "w", encoding="utf-8"),
                  ensure_ascii=False)
    return w


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    base = json.load(open(os.path.join(EX, "response.json"), encoding="utf-8"))
    revised_text = open(os.path.join(EX, "revised.md"), encoding="utf-8").read()

    # ---------- A 预处理
    w = fresh()
    rc, plan = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 拆出 3 条意见", plan.get("comments", {}).get("count") == 3,
        plan.get("comments", {}).get("count"))
    add("A3 拆出 6 个子要求", plan.get("comments", {}).get("sub_count") == 6,
        plan.get("comments", {}).get("sub_count"))
    add("A4 稿件切成 4 节", len(plan.get("manuscript", {}).get("sections", [])) == 4,
        [s["section"] for s in plan.get("manuscript", {}).get("sections", [])])
    add("A5 读到合同字段", len(plan.get("output_contract", {})) == 4, plan.get("output_contract"))

    # ---------- B 正常路径
    shutil.copy(os.path.join(EX, "revised.md"), os.path.join(w, "revised.md"))
    shutil.copy(os.path.join(EX, "response.json"), os.path.join(w, "response.json"))
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res.get("status") == "ok", res.get("status"))
    add("B3 十三项核验全过", all(c["status"] == "pass" for c in res.get("checks", [])),
        [c["check"] for c in res.get("checks", []) if c["status"] != "pass"])
    add("B4 产物齐全", all(os.path.exists(os.path.join(out, f)) for f in
                        ("result.json", "verification.json", "response-letter.md",
                         "revised.md", "change_log.json", "evidence-gaps.json")))
    add("B5 子要求全部有决策", res["result"]["answered_subs"] == 6, res["result"])
    add("B6 每处改动都定位成功", res["result"]["located_actions"] == res["result"]["actions"],
        f"{res['result']['located_actions']}/{res['result']['actions']}")
    add("B7 未到位证据进清单", len(res["evidence_gaps"]) == 1 and
        res["evidence_gaps"][0]["status"] == "not_possible", res["evidence_gaps"])
    add("B8 回复信含每条意见编号", all(f"## {c}" in res["response_letter"] for c in ("C01", "C02", "C03")))
    add("B9 回复信带免责声明", "未声称补做实验" in res["response_letter"])

    # ---------- C 变异
    m1 = copy.deepcopy(base)
    m1["items"] = [x for x in m1["items"] if x["cid"] != "C03"]
    w1 = with_fixture(w, response=m1)
    rc1, r1 = assemble(w1, os.path.join(w1, "out"))
    add("C1 漏答一条意见 → comments_covered 失败且 rc2",
        rc1 == 2 and "comments_covered" in r1["failed_hard"], f"rc={rc1} hard={r1['failed_hard']}")

    m2 = copy.deepcopy(base)
    m2["items"][0]["subs"] = [s for s in m2["items"][0]["subs"] if s["sid"] != "C01.1"]
    w2 = with_fixture(w, response=m2)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C2 漏答一个子要求 → subs_covered 失败",
        "subs_covered" in r2["failed_hard"], r2["failed_hard"])

    m3 = copy.deepcopy(base)
    m3["items"][0]["decision"] = "maybe"
    w3 = with_fixture(w, response=m3)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C3 决策不在三选一 → decisions_valid 失败",
        "decisions_valid" in r3["failed_hard"], r3["failed_hard"])

    m4 = copy.deepcopy(base)
    m4["items"][1]["actions"][0]["quote_after"] = "这段文字在修订稿里并不存在。"
    w4 = with_fixture(w, response=m4)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    add("C4 声称的修改在修订稿里找不到 → actions_located 失败",
        "actions_located" in r4["failed_hard"], r4["failed_hard"])

    m5 = copy.deepcopy(base)
    m5["items"][1]["actions"][0]["quote_before"] = "基线里没有这句话。"
    w5 = with_fixture(w, response=m5)
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    add("C5 原文片段在基线里找不到 → quote_before_in_baseline 失败",
        "quote_before_in_baseline" in r5["failed_hard"], r5["failed_hard"])

    m6 = copy.deepcopy(base)
    m6["items"][0]["summary"] = "审稿人写道「请补做三年随访实验」并质疑我们的统计方法。"
    w6 = with_fixture(w, response=m6)
    rc6, r6 = assemble(w6, os.path.join(w6, "out"))
    add("C6 伪造审稿人原话 → no_fabricated_quotes 失败",
        "no_fabricated_quotes" in r6["failed_hard"], r6["failed_hard"])

    m7 = copy.deepcopy(base)
    m7["items"][0]["summary"] = "我们已补做实验并已全部完成修改。"
    w7 = with_fixture(w, response=m7)
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("C7 冒称已补实验 → no_forbidden_claims 失败",
        "no_forbidden_claims" in r7["failed_hard"], r7["failed_hard"])

    m8 = copy.deepcopy(base)
    m8["items"][0]["evidence"][0].pop("reason", None)
    m8["items"][0]["evidence"][0]["status"] = "not_possible"
    w8 = with_fixture(w, response=m8)
    rc8, r8 = assemble(w8, os.path.join(w8, "out"))
    add("C8 not_possible 不写原因 → evidence_valid 失败",
        "evidence_valid" in r8["failed_hard"], r8["failed_hard"])

    m9 = copy.deepcopy(base)
    same = "干预组接受每日一次干预，对照组接受安慰剂。"
    m9["items"][1]["actions"][0] = {
        "desc": "声称修改了干预描述",
        "location": {"section": "方法", "para_id": "p002"},
        "quote_before": same,
        "quote_after": same,
    }
    w9 = with_fixture(w, response=m9)
    rc9, r9 = assemble(w9, os.path.join(w9, "out"))
    add("C9 声称改了但原文未变 → 软伤 partial",
        r9.get("status") == "partial" and "changes_real" in r9.get("failed_soft", []),
        f"status={r9.get('status')} soft={r9.get('failed_soft')}")

    # ---------- D 降级
    empty = tempfile.mkdtemp(prefix="empty-")
    w10 = fresh()
    rc10, plan10 = prepare(w10, input_dir=empty)
    add("D1 没有稿件与意见 → rc2 且 reason=no_manuscript",
        rc10 == 2 and plan10.get("reason") == "no_manuscript", f"rc={rc10} reason={plan10.get('reason')}")

    w11 = fresh()
    rc11, r11 = assemble(w11, os.path.join(w11, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc11 == 2 and r11.get("reason") == "no_plan", f"rc={rc11}")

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
