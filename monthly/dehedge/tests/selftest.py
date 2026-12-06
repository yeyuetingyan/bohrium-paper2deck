#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意改坏"的稿子验证核验真的会抓。

用法：python tests/selftest.py [--json report.json]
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "dehedge_prep.py")
ASM = os.path.join(ROOT, "scripts", "dehedge_assemble.py")
CASE = os.path.join(ROOT, "examples", "case.json")
REV = os.path.join(ROOT, "examples", "example_revised.md")
EDITS = os.path.join(ROOT, "examples", "example_edits.json")

ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
checks = []


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def last_json(stdout):
    try:
        return json.loads(stdout.strip().splitlines()[-1])
    except Exception:
        return {}


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:400]})


def fresh():
    d = tempfile.mkdtemp(prefix="dehedge-")
    return d


def prepare(work):
    rc, out, err = run([PREP, "--case", CASE, "--out", work])
    plan = json.load(open(os.path.join(work, "plan.json"), encoding="utf-8"))
    return rc, last_json(out), plan


def assemble(case, work, out):
    rc, so, se = run([ASM, "--case", case, "--work", work, "--out", out])
    res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    return rc, last_json(so), res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ---------- A 预处理基线
    w = fresh()
    rc, summ, plan = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 切句>=6", len(plan.get("sentences", [])) >= 6, f"sentences={len(plan.get('sentences', []))}")
    add("A3 识别出可疑防御", len(plan.get("candidates", [])) >= 2, f"candidates={len(plan.get('candidates', []))}")
    add("A4 识别出必须保留项", len(plan.get("protected", [])) >= 3, f"protected={len(plan.get('protected', []))}")
    kinds = {p["kind"] for p in plan.get("protected", [])}
    add("A5 保留项含设计边界与阴性结果", {"design_boundary", "negative_result"} <= kinds, sorted(kinds))
    add("A6 无据疑虑没被误标为必要限定",
        all(p["kind"] != "design_boundary"
            or any(x in p["text"] for x in ("非随机", "样本量", "样品", "n =", "n=", "对照"))
            for p in plan.get("protected", [])),
        [(p["kind"], p["text"][:24]) for p in plan.get("protected", [])])

    # ---------- B 正常路径
    shutil.copy(REV, os.path.join(w, "revised.md"))
    shutil.copy(EDITS, os.path.join(w, "edits.json"))
    out = os.path.join(w, "out")
    rc, summ, res = assemble(CASE, w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 case_status=ok", res.get("status") == "ok", res.get("status"))
    add("B3 八项核验全过", all(c["status"] == "pass" for c in res["checks"]),
        [c["check"] for c in res["checks"] if c["status"] != "pass"])
    add("B4 交付正文非空", len(res["result"]["text"]) > 100, f"chars={len(res['result']['text'])}")
    add("B5 防御线索下降", res["summary"]["hedge_cues_after"] < res["summary"]["hedge_cues_before"],
        res["summary"])
    add("B6 verification.json 落盘且八项",
        os.path.exists(os.path.join(out, "verification.json"))
        and len(json.load(open(os.path.join(out, "verification.json"), encoding="utf-8"))["checks"]) == 8)
    add("B7 evidence 带类型与引文", len(res.get("evidence", [])) >= 3 and all("kind" in e for e in res["evidence"]),
        len(res.get("evidence", [])))
    add("B8 uncertainties 至少一条（诚实边界）", len(res.get("uncertainties", [])) >= 1,
        res.get("uncertainties"))

    # ---------- C 变异：必须被抓到
    draft = plan.get("sentences", [])
    draft_text = open(os.path.join(w, "draft.md"), encoding="utf-8").read()
    rev_text = open(REV, encoding="utf-8").read()

    def with_revised(text, edits=True, work=None):
        work = work or fresh()
        prepare(work)
        open(os.path.join(work, "revised.md"), "w", encoding="utf-8", newline="\n").write(text)
        if edits:
            shutil.copy(EDITS, os.path.join(work, "edits.json"))
        return work

    # C1 删掉设计边界句
    design_line = next((s["text"] for s in draft if "非随机" in s["text"]), "")
    w1 = with_revised(rev_text.replace(design_line, ""))
    rc1, _, r1 = assemble(CASE, w1, os.path.join(w1, "out"))
    add("C1 删设计边界 → protected_preserved 失败且 rc2",
        rc1 == 2 and "protected_preserved" in r1.get("failed_hard", []),
        f"rc={rc1} hard={r1.get('failed_hard')}")

    # C2 伪造数字
    w2 = with_revised(rev_text.replace("21.4%", "21.9%"))
    rc2, _, r2 = assemble(CASE, w2, os.path.join(w2, "out"))
    add("C2 伪造数字 → no_invented_numbers 失败",
        "no_invented_numbers" in r2.get("failed_hard", []), r2.get("failed_hard"))

    # C3 删阴性结果
    neg_line = next((s["text"] for s in draft if "未观察到显著衰减" in s["text"]), "")
    w3 = with_revised(rev_text.replace(neg_line, ""))
    rc3, _, r3 = assemble(CASE, w3, os.path.join(w3, "out"))
    add("C3 删阴性结果 → protected_preserved 失败",
        "protected_preserved" in r3.get("failed_hard", []), r3.get("failed_hard"))

    # C4 数字被抹掉（改成文字）
    w4 = with_revised(rev_text.replace("1.8 个百分点", "近两个百分点"))
    rc4, _, r4 = assemble(CASE, w4, os.path.join(w4, "out"))
    add("C4 抹掉数字 → numbers_preserved 失败",
        "numbers_preserved" in r4.get("failed_hard", []), r4.get("failed_hard"))

    # C5 一个字没改 → 防御表达没有下降，只能是 partial
    w5 = with_revised(draft_text, edits=False)
    rc5, _, r5 = assemble(CASE, w5, os.path.join(w5, "out"))
    add("C5 未清理 → defensive_reduced 失败且 status=partial",
        r5.get("status") == "partial" and "defensive_reduced" in r5.get("failed_soft", []),
        f"status={r5.get('status')} soft={r5.get('failed_soft')}")

    # C6 删改多但没写说明 → edits_declared 失败（软）
    w6 = with_revised(rev_text, edits=False)
    rc6, _, r6 = assemble(CASE, w6, os.path.join(w6, "out"))
    add("C6 无改动说明 → edits_declared 失败",
        "edits_declared" in r6.get("failed_soft", []), r6.get("failed_soft"))

    # ---------- D 降级
    w7 = fresh()
    rc7, s7, _ = run([ASM, "--case", CASE, "--work", w7, "--out", os.path.join(w7, "out")])
    res7 = json.load(open(os.path.join(w7, "out", "result.json"), encoding="utf-8"))
    add("D1 没有 plan → rc2 且 reason=no_plan",
        rc7 == 2 and res7.get("reason") == "no_plan", f"rc={rc7} reason={res7.get('reason')}")

    w8 = fresh()
    prepare(w8)
    rc8, _, res8 = assemble(CASE, w8, os.path.join(w8, "out"))
    add("D2 没有改写结果 → blocked rc2",
        rc8 == 2 and res8.get("status") == "blocked", f"rc={rc8} status={res8.get('status')}")

    w9 = fresh()
    rc9, s9, _ = run([PREP, "--case", os.path.join(HERE, "missing_case.json"), "--out", w9])
    add("D3 case 不存在 → rc2 且不静默成功", rc9 == 2, f"rc={rc9}")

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
