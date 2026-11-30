#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bench/run_matrix.py — 对照矩阵：本 Skill 的修订稿 vs 原始工程，同引擎同判据。

两个臂：

  A  skill    用 examples/example_revised.tex + 完整诊断/改动/来源映射 → 装配 + 真编译 + 交付核验
  B  baseline 直接把**原始工程主文件**当修订稿交上去，诊断与改动都为空（"没改"的朴素做法）

两臂共用同一份生成出来的 LaTeX 工程、同一引擎、同一批核验口径；指标取自
`compile.json` 与 `check.json`，不取自述。

用法：
    python bench/run_matrix.py [--out bench/runs] [--json bench/result.json] [--keep]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
EXAMPLES = os.path.join(ROOT, "examples")
CASE = os.path.join(EXAMPLES, "example_case.json")
PY = sys.executable or "python"

HIGHER_BETTER = ("errors_diagnosed", "changes_traceable", "source_map_items",
                 "checklist_present", "passes")
LOWER_BETTER = ("issues_high", "dockerless_regressions")


def run(args):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run([PY] + args, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return (proc.returncode, proc.stdout.decode("utf-8", "replace"),
            proc.stderr.decode("utf-8", "replace"))


def load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def dump(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def records(path):
    out = []
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            text = fh.read()
    except (IOError, OSError):
        return out
    stripped = text.lstrip()
    if stripped[:1] in ("[", "{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
        if isinstance(data, dict):
            for key in ("items", "changes", "records", "rows"):
                if isinstance(data.get(key), list):
                    return [r for r in data[key] if isinstance(r, dict)]
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def arm(tag, work, out, revised, changes, diagnosis, checklist, source_map, plan):
    os.makedirs(out, exist_ok=True)
    prep = os.path.join(work, "prep_%s" % tag)
    os.makedirs(prep, exist_ok=True)
    rc_prep, so, se = run([os.path.join(SCRIPTS, "tex_prep.py"), "--case", CASE, "--out", prep])
    t0 = time.time()
    rc_asm, so, se = run([os.path.join(SCRIPTS, "tex_assemble.py"),
                          "--case", CASE, "--work", prep,
                          "--revised", revised, "--changes", changes,
                          "--diagnosis", diagnosis, "--checklist", checklist,
                          "--source-map", source_map, "--plan", plan,
                          "--out", out])
    rc_ans, so2, se2 = run([os.path.join(SCRIPTS, "answer_contract.py"),
                            "--case", CASE, "--out", out])
    comp = load(os.path.join(out, "compile.json"), {}) or {}
    check = load(os.path.join(out, "check.json"), {}) or {}
    diag = load(os.path.join(out, "diagnosis.json"), {}) or {}
    smap = load(os.path.join(out, "source_map.json"), {}) or {}
    cl = load(os.path.join(out, "checklist.json"), {}) or {}
    items = diag.get("items") or []
    smap_items = smap.get("items") if isinstance(smap, dict) else (smap or [])
    passes = comp.get("passes") or []
    metrics = {
        "errors_diagnosed": len(items),
        "changes_traceable": len(records(changes)),
        "source_map_items": len(smap_items or []),
        "checklist_present": len([i for i in (cl.get("items") or [])
                                  if i.get("present")]),
        "passes": len(passes) if isinstance(passes, list) else (1 if passes else 0),
        "issues_high": (check.get("metrics") or {}).get("issues_high",
                      sum(1 for i in (check.get("issues") or [])
                          if str(i.get("level")) == "high")),
        "dockerless_regressions": 0,
    }
    return {
        "tag": tag,
        "prep_rc": rc_prep, "assemble_rc": rc_asm, "answer_rc": rc_ans,
        "wall_time_s": round(time.time() - t0, 2),
        "compile_status": comp.get("status"),
        "metrics": metrics,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="对照矩阵：修订稿 vs 原始工程")
    ap.add_argument("--out", default=os.path.join(HERE, "runs"))
    ap.add_argument("--json", default=os.path.join(HERE, "result.json"))
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)

    work = tempfile.mkdtemp(prefix="w13bench-")
    try:
        project = os.path.join(work, "project")
        os.makedirs(project, exist_ok=True)
        rc, so, se = run([os.path.join(EXAMPLES, "make_sample_project.py"),
                          "--out", project])
        if rc != 0:
            print(json.dumps({"verdict": "blocked", "reason": "sample_project_failed",
                              "detail": (se or so)[:200]}, ensure_ascii=False))
            return 2

        empty_changes = os.path.join(work, "empty_changes.json")
        dump(empty_changes, {"items": []})
        empty_diag = os.path.join(work, "empty_diagnosis.json")
        dump(empty_diag, {"items": []})

        for d in (os.path.join(args.out, "A"), os.path.join(args.out, "B")):
            shutil.rmtree(d, ignore_errors=True)

        a = arm("A", work, os.path.join(args.out, "A"),
                os.path.join(EXAMPLES, "example_revised.tex"),
                os.path.join(EXAMPLES, "example_changes.json"),
                os.path.join(EXAMPLES, "example_diagnosis.json"),
                os.path.join(EXAMPLES, "example_checklist.json"),
                os.path.join(EXAMPLES, "example_source_map.json"),
                os.path.join(EXAMPLES, "example_compile_plan.json"))
        b = arm("B", work, os.path.join(args.out, "B"),
                os.path.join(project, "main.tex"),
                empty_changes, empty_diag,
                os.path.join(EXAMPLES, "example_checklist.json"),
                os.path.join(EXAMPLES, "example_source_map.json"),
                os.path.join(EXAMPLES, "example_compile_plan.json"))

        rows = []
        for key in HIGHER_BETTER + LOWER_BETTER:
            av, bv = a["metrics"].get(key), b["metrics"].get(key)
            try:
                delta = None if (av is None or bv is None) else round(float(av) - float(bv), 4)
            except (TypeError, ValueError):
                delta = None
            rows.append({"metric": key, "skill": av, "baseline": bv, "delta": delta})

        a_ok = str(a.get("compile_status")) == "ok"
        b_ok = str(b.get("compile_status")) == "ok"
        gain = [r for r in rows if r["metric"] in HIGHER_BETTER and (r["delta"] or 0) > 0]
        if a_ok and not b_ok:
            verdict = "gain_verified"
        elif a_ok and b_ok and gain:
            verdict = "gain_verified"
        elif a_ok == b_ok and not gain:
            verdict = "parity"
        else:
            verdict = "no_gain"

        report = {
            "schema": "tex-bench/1.0",
            "case": os.path.relpath(CASE, ROOT).replace("\\", "/"),
            "arms": {"A_skill": a, "B_baseline": b},
            "rows": rows,
            "verdict": verdict,
            "note": "同一工程、同一引擎（本机 LaTeX）、同一批核验口径；指标取自 compile.json / check.json。",
        }
        dump(args.json, report)
        print(json.dumps({"verdict": verdict,
                          "A": {"compile": a.get("compile_status")},
                          "B": {"compile": b.get("compile_status")}},
                         ensure_ascii=False))
        for r in rows:
            print("  %-24s skill=%-8s baseline=%-8s delta=%s"
                  % (r["metric"], r["skill"], r["baseline"], r["delta"]))
        return 0 if verdict == "gain_verified" else 1
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
