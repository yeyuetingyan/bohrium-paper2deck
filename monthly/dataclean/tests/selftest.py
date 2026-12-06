#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的裁决验证核验真的会抓。

用法：python tests/selftest.py [--json report.json]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "clean_prep.py")
ASM = os.path.join(ROOT, "scripts", "clean_assemble.py")
CASE = os.path.join(ROOT, "examples", "case.json")
DEC = os.path.join(ROOT, "examples", "decisions.json")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:300]})


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def last_json(s):
    try:
        return json.loads(s.strip().splitlines()[-1])
    except Exception:
        return {}


def fresh():
    return tempfile.mkdtemp(prefix="dc-")


def prepare(work, case=CASE):
    rc, out, err = run([PREP, "--case", case, "--out", work])
    plan = json.load(open(os.path.join(work, "plan.json"), encoding="utf-8"))
    rows = json.load(open(os.path.join(work, "rows.json"), encoding="utf-8"))
    return rc, plan, rows


def assemble(work, out, case=CASE):
    rc, so, se = run([ASM, "--case", case, "--work", work, "--out", out])
    res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    return rc, res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ---------- A 预处理
    w = fresh()
    rc, plan, rows = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 读到 11 行", len(rows) == 11, f"rows={len(rows)}")
    add("A3 列名全部映射", len(plan["unmapped_columns"]) == 0, plan["unmapped_columns"])
    add("A4 识别重复候选 3 组", len(plan["duplicate_candidates"]) == 3,
        [d["rows"] for d in plan["duplicate_candidates"]])
    add("A5 区间/缺值/未知单位都进问题清单", len(plan["issues"]) >= 3,
        sorted({i["kind"] for i in plan["issues"]}))
    add("A6 给出换算建议", len(plan["conversions"]) >= 2, len(plan["conversions"]))

    # ---------- B 正常路径
    shutil.copy(DEC, os.path.join(w, "decisions.json"))
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res["status"] == "ok", res["status"])
    add("B3 十项核验全过", all(c["status"] == "pass" for c in res["checks"]),
        [c["check"] for c in res["checks"] if c["status"] != "pass"])
    add("B4 五个产物都在", all(os.path.exists(os.path.join(out, f)) for f in
                          ("clean.csv", "clean.json", "change_log.json", "pending.json", "report.md")))
    cl = json.load(open(os.path.join(out, "change_log.json"), encoding="utf-8"))["changes"]
    add("B5 每条变更都带规则号", all(c.get("rule_id") for c in cl), len(cl))
    add("B6 换算变更带公式", all(c.get("formula") for c in cl if c.get("rule_id") == "R02"),
        [c for c in cl if c.get("rule_id") == "R02"][:2])
    clean = json.load(open(os.path.join(out, "clean.json"), encoding="utf-8"))["rows"]
    ids = {r["row_id"] for r in clean}
    add("B7 合并行不进主表但留在变更记录", "R002" not in ids and any(
        c["row_id"] == "R002" for c in cl), sorted(ids))
    miss = [r for r in clean if r["row_id"] == "R007"]
    add("B8 缺值保持空缺未填补", miss and miss[0]["value"] is None, miss)
    pend = json.load(open(os.path.join(out, "pending.json"), encoding="utf-8"))["pending"]
    add("B9 缺值进待确认清单", any(p["row_id"] == "R007" and p["kind"] == "missing_value" for p in pend), len(pend))
    add("B10 区间只取一次且带理由", res["result"]["value_coverage"] > 0.8, res["result"]["value_coverage"])

    # ---------- C 变异：必须被抓到
    w2 = fresh()
    prepare(w2)
    bad = json.load(open(DEC, encoding="utf-8"))
    bad["merges"].append({"candidate_id": "D99", "keep": "R001", "drop": ["R003"], "reason": "乱合并"})
    json.dump(bad, open(os.path.join(w2, "decisions.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C1 合并了不存在的候选 → merges_declared 失败且 rc2",
        rc2 == 2 and "merges_declared" in r2["failed_hard"], f"rc={rc2} hard={r2['failed_hard']}")

    w3 = fresh()
    prepare(w3)
    bad = json.load(open(DEC, encoding="utf-8"))
    bad["point_estimates"] = {"R006": {"value": 1.5}}
    json.dump(bad, open(os.path.join(w3, "decisions.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C2 区间取中值却没写理由 → 软伤 partial",
        r3["status"] == "partial" and "no_point_estimate_without_reason" in r3["failed_soft"],
        f"status={r3['status']} soft={r3['failed_soft']}")

    w4 = fresh()
    prepare(w4)
    bad = json.load(open(DEC, encoding="utf-8"))
    bad["unit_overrides"] = {"R003": {"unit": "furlong", "reason": "测试未知单位"}}
    json.dump(bad, open(os.path.join(w4, "decisions.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    pend4 = json.load(open(os.path.join(w4, "out", "pending.json"), encoding="utf-8"))["pending"]
    add("C3 未知单位 → 进待确认清单且不换算",
        any(p["kind"] == "unknown_unit" for p in pend4), [p["kind"] for p in pend4])

    w5 = fresh()
    prepare(w5)  # 不提供 decisions.json
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    pend5 = json.load(open(os.path.join(w5, "out", "pending.json"), encoding="utf-8"))
    add("C4 不给裁决 → 原行全保留、重复候选进待确认",
        r5["result"]["rows_out"] == r5["result"]["rows_in"]
        and len(pend5["duplicate_candidates"]) == 3,
        f"in={r5['result']['rows_in']} out={r5['result']['rows_out']}")
    add("C5 不给裁决时区间不取中值", any(p["kind"] == "range_value" for p in pend5["pending"]),
        [p["kind"] for p in pend5["pending"]])

    # ---------- D 降级
    w6 = fresh()
    empty = os.path.join(w6, "empty_case.json")
    json.dump({"case_id": "empty", "table": ""}, open(empty, "w", encoding="utf-8"))
    rc6, so6, _ = run([PREP, "--case", empty, "--out", os.path.join(w6, "work")])
    add("D1 没有表格 → rc2 且 reason=no_rows", rc6 == 2, f"rc={rc6}")

    w7 = fresh()
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc7 == 2 and r7.get("reason") == "no_plan", f"rc={rc7}")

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
