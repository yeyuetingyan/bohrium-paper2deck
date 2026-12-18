#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py — 最小可跑示例：一份 6 页纯文本计划 → deck → 体检 → 占位符扫描。

这是**最小调用示例**，不是正式案例结果：
  输入：examples/minimal/plan.json（自检合成数据；与 examples/example_paper.json 同源）
  步骤：validate_narrative → build_deck（无模板，走内置版式）→ check_deck
        → scan_placeholders
  输出：<out>/presentation.pptx、narrative_check.json、check.json、
        placeholder_scan.json、minimal_output.json（本示例的示意输出）

完整链路（PDF 抽取、模板解剖、就地编辑、渲染核对、result.json 组装）
见 examples/README.md 与 tests/e2e.py。本示例刻意**不依赖真实论文、模板或渲染器**。

用法
----
  python examples/minimal/run_example.py --out D:/tmp/ppt2-minimal
  python examples/minimal/run_example.py            # 不给 --out 时写到系统临时目录并打印路径

退出码：0 = 三步全绿；3 = 环境缺 python-pptx（build_deck 报 not_available，未假装生成）；
        1 = 任一检查失败。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(PKG, "scripts")
PLAN = os.path.join(HERE, "plan.json")


def _run(script, args, cwd, out_json=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable, script] + [str(a) for a in args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, cwd=cwd)
    rep = {}
    for cand in ([out_json] if out_json else []):
        fp = cand if os.path.isabs(cand) else os.path.join(cwd, str(cand))
        if os.path.exists(fp):
            try:
                with open(fp, encoding="utf-8") as f:
                    rep = json.load(f)
                break
            except Exception:
                pass
    if not rep:
        for line in reversed((p.stdout or "").strip().splitlines()):
            if line.strip().startswith("{"):
                try:
                    rep = json.loads(line[line.find("{"):])
                    break
                except Exception:
                    continue
    return p.returncode, rep, (p.stderr or "").strip()[-400:]


def _display_input(plan):
    """示意输出里不写本机绝对路径：包内相对路径优先，包外只留文件名。"""
    ap = os.path.abspath(plan)
    try:
        rel = os.path.relpath(ap, PKG)
        if not rel.startswith(".."):
            return rel.replace("\\", "/")
    except Exception:
        pass
    return os.path.basename(ap)


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False,
                                 description="minimal runnable example: plan -> deck -> checks")
    ap.add_argument("--plan", default=PLAN,
                    help="计划 JSON（默认 examples/minimal/plan.json）")
    ap.add_argument("--out", default=None,
                    help="输出目录（默认系统临时目录 ppt2-minimal-example-*）")
    args = ap.parse_args(argv)

    plan = os.path.abspath(args.plan)
    out = os.path.abspath(args.out) if args.out else tempfile.mkdtemp(prefix="ppt2-minimal-example-")
    os.makedirs(out, exist_ok=True)
    steps = []

    rc, rep, err = _run(os.path.join(SCRIPTS, "validate_narrative.py"),
                        [plan, "--json", os.path.join(out, "narrative_check.json")],
                        out, os.path.join(out, "narrative_check.json"))
    steps.append({"step": "validate_narrative", "rc": rc, "status": rep.get("status"),
                  "errors": len(rep.get("errors") or []), "warnings": len(rep.get("warnings") or [])})

    rc_build, rep_build, err_build = _run(
        os.path.join(SCRIPTS, "build_deck.py"),
        [plan, "--out", os.path.join(out, "presentation.pptx"),
         "--map-out", os.path.join(out, "content_map.json")],
        out)
    steps.append({"step": "build_deck", "rc": rc_build, "status": rep_build.get("status"),
                  "mode": rep_build.get("mode"), "output_pages": rep_build.get("output_pages"),
                  "warnings": rep_build.get("warnings") or [],
                  "reason": rep_build.get("reason")})

    if rc_build != 0:
        status = "not_available" if rc_build == 3 else "failed"
        summary = {
            "_note": "最小示例的示意输出：输入为 examples/minimal/plan.json（自检合成数据，"
                     "非真实论文，非任何固定案例的结果）。",
            "status": status, "input": _display_input(plan),
            "steps": steps, "outputs": {}, "readings": {},
            "reason": rep_build.get("reason") or err_build or "build_deck rc=%s" % rc_build,
        }
        with open(os.path.join(out, "minimal_output.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
        print(json.dumps(summary, ensure_ascii=False))
        return 3 if status == "not_available" else 1

    deck = os.path.join(out, "presentation.pptx")
    rc, rep, err = _run(os.path.join(SCRIPTS, "check_deck.py"),
                        [deck, "--plan", plan, "--json", os.path.join(out, "check.json")],
                        out, os.path.join(out, "check.json"))
    steps.append({"step": "check_deck", "rc": rc, "status": rep.get("status"),
                  "errors": len(rep.get("errors") or []), "warnings": len(rep.get("warnings") or [])})

    rc_scan, rep_scan, err_scan = _run(
        os.path.join(SCRIPTS, "scan_placeholders.py"),
        ["--deck", deck, "--plan", plan, "--json", os.path.join(out, "placeholder_scan.json")],
        out, os.path.join(out, "placeholder_scan.json"))
    steps.append({"step": "scan_placeholders", "rc": rc_scan, "status": rep_scan.get("status"),
                  "hit_count": rep_scan.get("hit_count"),
                  "texts_scanned": (rep_scan.get("scanned") or {}).get("texts")})

    ok = all(s["rc"] == 0 for s in steps)
    summary = {
        "_note": "最小示例的示意输出：输入为 examples/minimal/plan.json（自检合成数据，"
                 "非真实论文，非任何固定案例的结果）。本示例只演示 计划→成稿→体检→占位符扫描；"
                 "完整核验链见 tests/e2e.py。",
        "status": "ok" if ok else "failed",
        "input": _display_input(plan),
        "steps": steps,
        "outputs": {
            "presentation.pptx": os.path.getsize(deck) if os.path.exists(deck) else None,
            "narrative_check.json": "narrative_check.json",
            "check.json": "check.json",
            "placeholder_scan.json": "placeholder_scan.json",
        },
        "readings": {
            "slides": rep_build.get("output_pages"),
            "narrative_status": steps[0].get("status"),
            "check_status": steps[2].get("status"),
            "check_hard_failed": [c.get("check") for c in (rep.get("compliance_checks") or [])
                                  if c.get("severity") == "hard" and c.get("status") == "fail"],
            "placeholder_scan_status": rep_scan.get("status"),
            "placeholder_hits": rep_scan.get("hit_count"),
            "texts_scanned_by_placeholder_scan": (rep_scan.get("scanned") or {}).get("texts"),
        },
    }
    with open(os.path.join(out, "minimal_output.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False))
    print("OUT_DIR=" + out, file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
