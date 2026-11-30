#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compare_baseline.py — 按登记口径比较两份图谱交付目录。

口径写在 `docs/BASELINE_PROTOCOL.md`：同输入、同版本、同判据，先登记后跑，事后不许改。
这里只做执行：读两边 `check.json` / `verification.json` / `result.json`，算差、下判定。

用法：
    python scripts/compare_baseline.py <skill_out> <baseline_out> [--json out.json] [--truth x.json]

没有 `--truth` 时脚本**拒绝**自证增益——自评"我画得更好"不算证据。
"""

import argparse
import json
import os
import sys

HIGHER_BETTER = ("relation_vocab_rate", "evidence_verified_rate",
                 "conditions_kept_rate", "merge_addressed",
                 "queries_with_results", "queries_with_evidence")
LOWER_BETTER = ("issues_high", "issues_medium")


def load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def metrics_of(out_dir):
    check = load(os.path.join(out_dir, "check.json"), {}) or {}
    verify = load(os.path.join(out_dir, "verification.json"), {}) or {}
    result = load(os.path.join(out_dir, "result.json"), {}) or {}
    checks = verify.get("checks") or []
    return (dict(check.get("metrics") or {}), result,
            {"checks": checks,
             "passed": len([c for c in checks if c.get("status") == "pass"]),
             "total": len(checks)})


def main(argv=None):
    ap = argparse.ArgumentParser(description="按登记口径比较两份图谱交付目录。")
    ap.add_argument("skill_out")
    ap.add_argument("baseline_out")
    ap.add_argument("--json", default=None)
    ap.add_argument("--truth", default=None)
    args = ap.parse_args(argv)

    a, ra, va = metrics_of(args.skill_out)
    b, rb, vb = metrics_of(args.baseline_out)

    rows = []
    for key in HIGHER_BETTER + LOWER_BETTER:
        av, bv = a.get(key), b.get(key)
        try:
            delta = None if (av is None or bv is None) else round(float(av) - float(bv), 4)
        except (TypeError, ValueError):
            delta = None
        rows.append({"metric": key, "skill": av, "baseline": bv, "delta": delta})

    gains = [r for r in rows if r["metric"] in HIGHER_BETTER
             and r["delta"] is not None and r["delta"] > 0]
    losses = []
    for r in rows:
        if r["delta"] is None:
            continue
        if r["metric"] in HIGHER_BETTER and r["delta"] < 0:
            losses.append(r["metric"])
        if r["metric"] in LOWER_BETTER and r["delta"] > 0:
            losses.append(r["metric"])
    a_complete = ra.get("case_status") == "complete"

    reasons = []
    if not args.truth:
        verdict = False
        reasons.append("未提供 --truth：按口径不允许自证增益")
    elif losses:
        verdict = False
        reasons.append("主指标变差：%s" % ", ".join(losses))
    elif a_complete and rb.get("case_status") != "complete" and gains:
        verdict = True
        reasons.append("本 Skill 交付 complete，基线 %s，主指标更高项数 %d"
                       % (rb.get("case_status"), len(gains)))
    elif len(gains) >= 3:
        verdict = True
        reasons.append("主指标严格更高的项数 %d（≥3）" % len(gains))
    else:
        verdict = False
        reasons.append("提升不足：严格更高的项数仅 %d" % len(gains))

    report = {
        "schema": "kg-baseline-compare/1.0",
        "skill_out": os.path.basename(os.path.abspath(args.skill_out)),
        "baseline_out": os.path.basename(os.path.abspath(args.baseline_out)),
        "rows": rows,
        "skill_case_status": ra.get("case_status"),
        "baseline_case_status": rb.get("case_status"),
        "skill_checks": "%s/%s" % (va["passed"], va["total"]),
        "baseline_checks": "%s/%s" % (vb["passed"], vb["total"]),
        "gain_verified": bool(verdict),
        "reasons": reasons,
    }
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())
