#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compare_baseline.py — 按登记口径比较两份 LaTeX 交付目录。

口径写在 `docs/BASELINE_PROTOCOL.md`：同工程、同引擎、同判据，先登记后跑，事后不许改。
这里只做执行：读两边的 `compile.json` / `check.json` / `verification.json`，算差、下判定。

用法：
    python scripts/compare_baseline.py <skill_out> <baseline_out> [--json out.json] [--truth x.json]

没有 `--truth` 时脚本**拒绝**自证增益（只报数字与差异）——自评"我改得更好"不算证据。
"""

import argparse
import json
import os
import sys


HIGHER_BETTER = ("errors_diagnosed", "changes_traceable", "source_map_items",
                 "checklist_present", "passes")
LOWER_BETTER = ("issues_high",)


def load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def count_records(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            text = fh.read()
    except (IOError, OSError):
        return 0
    stripped = text.lstrip()
    if stripped[:1] in ("[", "{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, list):
            return len([r for r in data if isinstance(r, dict)])
        if isinstance(data, dict):
            for key in ("items", "changes", "records", "rows"):
                if isinstance(data.get(key), list):
                    return len(data[key])
    return len([l for l in text.splitlines() if l.strip() and not l.strip().startswith("#")])


def metrics_of(out_dir):
    comp = load(os.path.join(out_dir, "compile.json"), {}) or {}
    check = load(os.path.join(out_dir, "check.json"), {}) or {}
    verify = load(os.path.join(out_dir, "verification.json"), {}) or {}
    diag = load(os.path.join(out_dir, "diagnosis.json"), {}) or {}
    cl = load(os.path.join(out_dir, "checklist.json"), {}) or {}
    smap = load(os.path.join(out_dir, "source_map.json"), {}) or {}
    if isinstance(smap, dict):
        smap_items = smap.get("items") or []
    else:
        smap_items = smap or []
    passes = comp.get("passes") or []
    return {
        "errors_diagnosed": len(diag.get("items") or []),
        "changes_traceable": count_records(os.path.join(out_dir, "changes.jsonl")),
        "source_map_items": len(smap_items),
        "checklist_present": len([i for i in (cl.get("items") or []) if i.get("present")]),
        "passes": len(passes) if isinstance(passes, list) else (1 if passes else 0),
        "issues_high": (check.get("metrics") or {}).get(
            "issues_high",
            sum(1 for i in (check.get("issues") or []) if str(i.get("level")) == "high")),
    }, comp, verify


def main(argv=None):
    ap = argparse.ArgumentParser(description="按登记口径比较两份 LaTeX 交付目录。")
    ap.add_argument("skill_out")
    ap.add_argument("baseline_out")
    ap.add_argument("--json", default=None)
    ap.add_argument("--truth", default=None)
    args = ap.parse_args(argv)

    a, ca, va = metrics_of(args.skill_out)
    b, cb, vb = metrics_of(args.baseline_out)

    rows = []
    for key in HIGHER_BETTER + LOWER_BETTER:
        av, bv = a.get(key), b.get(key)
        try:
            delta = None if (av is None or bv is None) else round(float(av) - float(bv), 4)
        except (TypeError, ValueError):
            delta = None
        rows.append({"metric": key, "skill": av, "baseline": bv, "delta": delta})

    a_ok = str(ca.get("status")) == "ok"
    b_ok = str(cb.get("status")) == "ok"
    gains = [r for r in rows if r["metric"] in HIGHER_BETTER and (r["delta"] or 0) > 0]
    harms = [r for r in rows if r["metric"] in LOWER_BETTER and (r["delta"] or 0) > 0]

    reasons = []
    if not args.truth:
        verdict = False
        reasons.append("未提供 --truth：按口径不允许自证增益")
    elif harms:
        verdict = False
        reasons.append("有指标变差：%s" % ", ".join(r["metric"] for r in harms))
    elif a_ok and not b_ok:
        verdict = True
        reasons.append("本 Skill 编译通过，基线编译失败")
    elif gains and len(gains) >= 2:
        verdict = True
        reasons.append("主指标严格更高的项数 %d（≥2）" % len(gains))
    else:
        verdict = False
        reasons.append("提升不足：严格更高的项数仅 %d" % len(gains))

    report = {
        "schema": "tex-baseline-compare/1.0",
        "skill_out": os.path.basename(os.path.abspath(args.skill_out)),
        "baseline_out": os.path.basename(os.path.abspath(args.baseline_out)),
        "rows": rows,
        "skill_compile": ca.get("status"),
        "baseline_compile": cb.get("status"),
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
