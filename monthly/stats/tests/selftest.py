#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的分析验证核验真的会抓。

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
PREP = os.path.join(ROOT, "scripts", "stats_prep.py")
ASM = os.path.join(ROOT, "scripts", "stats_assemble.py")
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
    return tempfile.mkdtemp(prefix="stats-")


def prepare(work, input_dir=EX):
    rc, out, err = run([PREP, "--input", input_dir, "--out", work])
    p = os.path.join(work, "plan.json")
    plan = json.load(open(p, encoding="utf-8-sig")) if os.path.exists(p) else {}
    return rc, plan


def assemble(work, out):
    rc, so, se = run([ASM, "--work", work, "--out", out])
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp, encoding="utf-8-sig")) if os.path.exists(rp) else {}
    return rc, res


BASE = {
    "missing_policy": "complete_case",
    "test": {"name": "welch_t", "groups": ["intervention", "control"], "alpha": 0.05,
             "statistic": 5.8069, "p_value": 0.0000022,
             "effect_size": {"name": "cohens_d", "value": 1.8363},
             "ci": {"level": 0.95, "low": 0.363, "high": 0.754},
             "multiple_comparison": {"corrected": False, "method": "none", "note": "单一主要终点"}},
    "assumptions": [{"name": "min_group_n", "ok": True, "note": "两组各 20 例"},
                    {"name": "missing_rate", "ok": True, "note": "1/41 缺失，按 complete_case 处理"},
                    {"name": "normality_hint", "ok": True, "note": "偏度 < 1"}],
    "conclusion": "干预组血糖下降幅度高于对照组（观察性设计，属关联性证据）",
}


def with_analysis(data):
    w = fresh()
    prepare(w)
    json.dump(data, open(os.path.join(w, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return w


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ---------- A 预处理
    w = fresh()
    rc, plan = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 读到 41 行、识别分组列与数值列",
        plan.get("data", {}).get("rows") == 41 and plan["data"]["guessed_group_key"] == "group"
        and plan["data"]["guessed_value_key"] == "glucose_drop", plan.get("data", {}).get("columns"))
    add("A3 两组各 20 例", {g: s["n"] for g, s in plan["descriptives"].items()} ==
        {"intervention": 20, "control": 20}, {g: s["n"] for g, s in plan["descriptives"].items()})
    add("A4 描述统计可复算（均值符合数据）",
        abs(plan["descriptives"]["intervention"]["mean"] - 1.099) < 0.01
        and abs(plan["descriptives"]["control"]["mean"] - 0.5405) < 0.01,
        {g: round(s["mean"], 4) for g, s in plan["descriptives"].items()})
    add("A5 缺失值被记录", plan["data"]["missing_by_column"].get("glucose_drop") == 1,
        plan["data"]["missing_by_column"])
    add("A6 前提体检项齐全（组内 n / 缺失 / 正态性提示）",
        {"min_group_n", "missing_rate"} <= {a["check"] for a in plan["assumptions"]},
        [a["check"] for a in plan["assumptions"]])

    # ---------- B 正常路径
    w = with_analysis(BASE)
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res.get("status") == "ok", res.get("status"))
    add("B3 十二项核验全过", all(c["status"] == "pass" for c in res.get("checks", [])),
        [c["check"] for c in res.get("checks", []) if c["status"] != "pass"])
    add("B4 产物齐全", all(os.path.exists(os.path.join(out, f)) for f in
                        ("result.json", "verification.json", "analysis.md",
                         "results-table.csv", "recompute.json", "report.md")))
    add("B5 统计量复算一致", res["recompute"]["checked"] and res["recompute"]["delta"] < 0.05,
        res["recompute"])
    add("B6 结果表两行（两组）",
        len(open(os.path.join(out, "results-table.csv"), encoding="utf-8").read().strip().splitlines()) == 3)

    # ---------- C 变异
    m1 = copy.deepcopy(BASE)
    m1["test"]["name"] = "magic_test"
    w1 = with_analysis(m1)
    rc1, r1 = assemble(w1, os.path.join(w1, "out"))
    add("C1 检验名越界 → test_valid 失败且 rc2",
        rc1 == 2 and "test_valid" in r1["failed_hard"], f"rc={rc1} hard={r1['failed_hard']}")

    m2 = copy.deepcopy(BASE)
    m2["test"]["statistic"] = 9.99
    w2 = with_analysis(m2)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C2 统计量与数据不符 → statistic_recomputes 失败",
        "statistic_recomputes" in r2["failed_hard"], r2["failed_hard"])

    m3 = copy.deepcopy(BASE)
    m3["test"].pop("effect_size")
    w3 = with_analysis(m3)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C3 只报 P 值不给效应量 → effect_size_present 失败",
        "effect_size_present" in r3["failed_hard"], r3["failed_hard"])

    m4 = copy.deepcopy(BASE)
    m4["test"].pop("ci")
    w4 = with_analysis(m4)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    add("C4 不给置信区间 → ci_present 失败", "ci_present" in r4["failed_hard"], r4["failed_hard"])

    m5 = copy.deepcopy(BASE)
    m5["assumptions"] = [{"name": "normality_hint", "ok": True, "note": "x"}]
    w5 = with_analysis(m5)
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    add("C5 未检查组内 n 与缺失 → assumptions_checked 失败",
        "assumptions_checked" in r5["failed_hard"], r5["failed_hard"])

    m6 = copy.deepcopy(BASE)
    m6["conclusion"] = "干预导致血糖下降，证明该疗法有效。"
    w6 = with_analysis(m6)
    rc6, r6 = assemble(w6, os.path.join(w6, "out"))
    add("C6 观察性设计用因果语言 → no_causal_overreach 失败",
        "no_causal_overreach" in r6["failed_hard"], r6["failed_hard"])

    m7 = copy.deepcopy(BASE)
    m7["conclusion"] = "本分析未证明因果关系，干预组与对照组的差异仅为关联性证据。"
    w7 = with_analysis(m7)
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("C7 诚实否认不误报（否定语境跳过）",
        "no_causal_overreach" not in r7.get("failed_hard", []), r7.get("failed_hard"))

    m8 = copy.deepcopy(BASE)
    m8["notes"] = "已完成全部统计，数据完整无缺失。"
    m8["test"]["multiple_comparison"] = None
    w8 = with_analysis(m8)
    rc8, r8 = assemble(w8, os.path.join(w8, "out"))
    add("C8 冒称统计完成 → no_forbidden_claims 失败",
        "no_forbidden_claims" in r8["failed_hard"], r8["failed_hard"])

    m9 = copy.deepcopy(BASE)
    m9.pop("missing_policy", None)
    w9 = with_analysis(m9)
    rc9, r9 = assemble(w9, os.path.join(w9, "out"))
    add("C9 数据有缺失却未声明策略 → 软伤 partial",
        r9.get("status") == "partial" and "missing_policy_declared" in r9.get("failed_soft", []),
        f"status={r9.get('status')} soft={r9.get('failed_soft')}")

    m10 = copy.deepcopy(BASE)
    m10["test"]["multiple_comparison"] = None
    w10 = with_analysis(m10)
    rc10, r10 = assemble(w10, os.path.join(w10, "out"))
    add("C10 未说明多重比较 → 软伤 partial",
        r10.get("status") == "partial" and "multiple_comparison_addressed" in r10.get("failed_soft", []),
        f"status={r10.get('status')} soft={r10.get('failed_soft')}")

    # ---------- D 降级
    empty = tempfile.mkdtemp(prefix="empty-")
    w11 = fresh()
    rc11, plan11 = prepare(w11, input_dir=empty)
    add("D1 没有数据 → rc2 且 reason=no_data",
        rc11 == 2 and plan11.get("reason") == "no_data", f"rc={rc11} reason={plan11.get('reason')}")

    w12 = fresh()
    rc12, r12 = assemble(w12, os.path.join(w12, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc12 == 2 and r12.get("reason") == "no_plan", f"rc={rc12}")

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
