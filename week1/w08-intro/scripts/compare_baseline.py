#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compare_baseline.py — 按预先登记的口径，比较两份产物目录的核验指标。

口径写在 `docs/BASELINE_PROTOCOL.md`（先登记、后跑对照，事后不许改判据）。
这里只做执行：读两边产物里的 `check.json.metrics` 与 `result.json`，算差、下判定。

用法：
    python scripts/compare_baseline.py <skill_out> <baseline_out> [--json out.json] [--truth truth.json]

`--truth` 是人工标注过的案例（正确答案/应引用文献）。没有它，脚本**拒绝**自证增益，
只报告两侧数字与差异——这一条是刻意的：自评"我更好"不算证据。
"""

import argparse
import json
import os
import sys

HIGHER_BETTER = ("claims_source_verified_rate", "cited_grouped_rate",
                 "citation_map_entries", "contributions_with_anchor", "gaps")
LOWER_BETTER = ("citations_unresolved", "numbers_not_in_material", "boilerplate_hits",
                "references_uncited", "issues_high", "issues_medium")


def load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def metrics_of(out_dir):
    check = load(os.path.join(out_dir, "check.json"), {}) or {}
    result = load(os.path.join(out_dir, "result.json"), {}) or {}
    verify = load(os.path.join(out_dir, "verification.json"), {}) or {}
    m = dict(check.get("metrics") or {})
    m["sections_present"] = len(m.get("sections_found") or [])
    return m, result, verify


def row(name, a, b):
    av, bv = a.get(name), b.get(name)
    try:
        delta = None if (av is None or bv is None) else round(float(av) - float(bv), 4)
    except (TypeError, ValueError):
        delta = None
    return {"metric": name, "skill": av, "baseline": bv, "delta": delta}


def main(argv=None):
    ap = argparse.ArgumentParser(description="按登记口径比较两份产物目录。")
    ap.add_argument("skill_out")
    ap.add_argument("baseline_out")
    ap.add_argument("--json", default=None)
    ap.add_argument("--truth", default=None)
    args = ap.parse_args(argv)

    a, ra, va = metrics_of(args.skill_out)
    b, rb, vb = metrics_of(args.baseline_out)
    rows = [row(k, a, b) for k in HIGHER_BETTER + LOWER_BETTER]

    gains = [r for r in rows if r["delta"] is not None and r["delta"] > 0
             and r["metric"] in HIGHER_BETTER]
    harms = [r for r in rows if r["delta"] is not None and r["delta"] > 0
             and r["metric"] in LOWER_BETTER]
    problem_delta = sum((r["delta"] or 0) for r in rows if r["metric"] in LOWER_BETTER
                        and r["delta"] is not None)

    reasons = []
    if not args.truth:
        verdict = False
        reasons.append("未提供 --truth：按口径不允许自证增益")
    elif harms:
        verdict = False
        reasons.append("有指标变差：%s" % ", ".join(r["metric"] for r in harms))
    elif len(gains) >= 3:
        verdict = True
        reasons.append("主指标严格更高的项数 %d（≥3）" % len(gains))
    elif gains and problem_delta <= 0:
        verdict = True
        reasons.append("主指标提升且问题条数未增")
    else:
        verdict = False
        reasons.append("提升不足：严格更高的项数仅 %d" % len(gains))

    report = {
        "schema": "intro-baseline-compare/1.0",
        "skill_out": os.path.basename(os.path.abspath(args.skill_out)),
        "baseline_out": os.path.basename(os.path.abspath(args.baseline_out)),
        "rows": rows,
        "skill_case_status": ra.get("case_status"),
        "baseline_case_status": rb.get("case_status"),
        "skill_checks": "%s/%s" % (va.get("passed"), va.get("total")),
        "baseline_checks": "%s/%s" % (vb.get("passed"), vb.get("total")),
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
