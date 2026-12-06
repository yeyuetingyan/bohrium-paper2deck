#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bench/run_matrix.py — 对照矩阵：本 Skill vs 朴素基线，同输入同判据，结果可复算。

两个臂：

  A  skill    prep → assemble（用 examples 的成稿）→ answer_contract
  B  baseline prep → assemble（用脚本生成的朴素稿：论断无证据、引用不闭环、分组缺维度）
              → answer_contract

两臂共用同一份 `case.json` 与材料、同一版脚本、同一批判据；指标全部从
`check.json.metrics` 与 `verification.json` 读，不取自述。

用法：
    python bench/run_matrix.py [--out bench/runs] [--json bench/result.json] [--keep]

产物：
    bench/runs/A/{check.json,result.json,verification.json}
    bench/runs/B/...
    bench/RESULTS.md    （--write-md 时更新，默认只打印）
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

HIGHER_BETTER = ("claims_source_verified_rate", "cited_grouped_rate",
                 "citation_map_entries", "contributions_with_anchor", "gaps",
                 "sections_present")
LOWER_BETTER = ("citations_unresolved", "numbers_not_in_material", "boilerplate_hits",
                "references_uncited", "issues_high", "issues_medium")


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


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def read_text(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except (UnicodeDecodeError, LookupError):
            continue
        except (IOError, OSError):
            return ""
    return ""


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def naive_answers(work):
    """生成"朴素写手"的六件稿：结构在，但证据/引用/分组都是敷衍的。"""
    intro = read_text(os.path.join(EXAMPLES, "example_introduction.md"))
    material = read_text(os.path.join(EXAMPLES, "example_material.md"))
    first_sentence = ""
    for line in material.splitlines():
        line = line.strip()
        if len(line) > 40 and not line.startswith("#"):
            first_sentence = line
            break

    # 引言：保留结构但正文大段照抄材料，不写贡献与缺口
    naive_intro = intro
    if first_sentence:
        naive_intro = "# 引言\n\n## Background\n\n%s\n\n## Related Work\n\n见材料。\n" % first_sentence

    claims = load(os.path.join(EXAMPLES, "example_claims.json"), {}) or {}
    items = claims.get("items") if isinstance(claims, dict) else claims
    naive_claims = []
    for i, c in enumerate(items or []):
        row = dict(c)
        row["evidence"] = []          # 无证据
        row["id"] = row.get("id") or "c%02d" % (i + 1)
        naive_claims.append(row)

    cite = load(os.path.join(EXAMPLES, "example_citation_map.json"), {}) or {}
    naive_cite = {"by_key": {}}        # 引用表空 → 引用不闭环

    groups = load(os.path.join(EXAMPLES, "example_groups.json"), {}) or {}
    gitems = groups.get("items") if isinstance(groups, dict) else groups
    naive_groups = []
    for i, g in enumerate(gitems or []):
        row = dict(g)
        row.pop("dimension", None)     # 缺维度
        row.pop("compare_on", None)
        row["id"] = row.get("id") or "g%02d" % (i + 1)
        naive_groups.append(row)

    paths = {}
    p = os.path.join(work, "B_introduction.md")
    write_text(p, naive_intro)
    paths["introduction"] = p
    p = os.path.join(work, "B_claims.json")
    write_json(p, {"items": naive_claims})
    paths["claims"] = p
    p = os.path.join(work, "B_citation_map.json")
    write_json(p, naive_cite)
    paths["citation_map"] = p
    p = os.path.join(work, "B_groups.json")
    write_json(p, {"items": naive_groups})
    paths["groups"] = p
    for key, name in (("contributions", "example_contributions.json"),
                      ("gaps", "example_gaps.json")):
        paths[key] = os.path.join(EXAMPLES, name)
    return paths


def arm(tag, work, out, answers):
    os.makedirs(out, exist_ok=True)
    prep = os.path.join(work, "prep_%s" % tag)
    os.makedirs(prep, exist_ok=True)
    rc_prep, so, se = run([os.path.join(SCRIPTS, "intro_prep.py"), "--case", CASE, "--out", prep])
    t0 = time.time()
    rc_asm, so, se = run([os.path.join(SCRIPTS, "intro_assemble.py"),
                          "--case", CASE, "--work", prep,
                          "--introduction", answers["introduction"],
                          "--claims", answers["claims"],
                          "--contributions", answers["contributions"],
                          "--groups", answers["groups"],
                          "--citation-map", answers["citation_map"],
                          "--gaps", answers["gaps"],
                          "--out", out])
    rc_ans, so2, se2 = run([os.path.join(SCRIPTS, "answer_contract.py"),
                            "--case", CASE, "--out", out])
    check = load(os.path.join(out, "check.json"), {}) or {}
    verify = load(os.path.join(out, "verification.json"), {}) or {}
    result = load(os.path.join(out, "result.json"), {}) or {}
    metrics = dict(check.get("metrics") or {})
    metrics["sections_present"] = len(metrics.get("sections_found") or [])
    return {
        "tag": tag,
        "prep_rc": rc_prep,
        "assemble_rc": rc_asm,
        "answer_rc": rc_ans,
        "wall_time_s": round(time.time() - t0, 2),
        "metrics": metrics,
        "issues_high": len([i for i in (check.get("issues") or [])
                            if str(i.get("level")) == "high"]),
        "writing_status": result.get("writing_status"),
        "case_status": result.get("case_status"),
        "checks_passed": verify.get("passed"),
        "checks_total": verify.get("total"),
        "hard_failed": verify.get("hard_failed") or [],
    }


def compare(a, b, keys):
    rows = []
    for key in keys:
        av = a["metrics"].get(key, a.get(key))
        bv = b["metrics"].get(key, b.get(key))
        try:
            delta = None if (av is None or bv is None) else round(float(av) - float(bv), 4)
        except (TypeError, ValueError):
            delta = None
        rows.append({"metric": key, "skill": av, "baseline": bv, "delta": delta})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="对照矩阵：skill vs 朴素基线")
    ap.add_argument("--out", default=os.path.join(HERE, "runs"))
    ap.add_argument("--json", default=os.path.join(HERE, "result.json"))
    ap.add_argument("--keep", action="store_true", help="保留临时目录")
    args = ap.parse_args(argv)

    work = tempfile.mkdtemp(prefix="w08bench-")
    try:
        out_a = os.path.join(args.out, "A")
        out_b = os.path.join(args.out, "B")
        for d in (out_a, out_b):
            shutil.rmtree(d, ignore_errors=True)

        examples = {k: os.path.join(EXAMPLES, v) for k, v in (
            ("introduction", "example_introduction.md"),
            ("claims", "example_claims.json"),
            ("contributions", "example_contributions.json"),
            ("groups", "example_groups.json"),
            ("citation_map", "example_citation_map.json"),
            ("gaps", "example_gaps.json"))}

        a = arm("A", work, out_a, examples)
        b = arm("B", work, out_b, naive_answers(work))

        rows = compare(a, b, HIGHER_BETTER) + compare(a, b, LOWER_BETTER)
        gain = [r for r in rows
                if r["metric"] in HIGHER_BETTER and (r["delta"] or 0) > 0]
        loss = [r for r in rows
                if r["metric"] in HIGHER_BETTER and (r["delta"] or 0) < 0]
        problem_delta = sum((r["delta"] or 0) for r in rows
                            if r["metric"] in LOWER_BETTER)
        if a["case_status"] == "complete" and b["case_status"] != "complete":
            verdict = "gain_verified"
        elif gain and problem_delta <= 0:
            verdict = "gain_verified"
        elif not loss and problem_delta <= 0 and a["case_status"] == b["case_status"]:
            verdict = "parity"
        else:
            verdict = "no_gain"

        report = {
            "schema": "intro-bench/1.0",
            "case": os.path.relpath(CASE, ROOT).replace("\\", "/"),
            "arms": {"A_skill": a, "B_baseline": b},
            "rows": rows,
            "verdict": verdict,
            "note": "同一 case 与材料、同一版脚本、同一批判据；指标取自 check.json.metrics。",
        }
        write_json(args.json, report)
        print(json.dumps({"verdict": verdict,
                          "A": {"case_status": a["case_status"],
                                "checks": "%s/%s" % (a["checks_passed"], a["checks_total"])},
                          "B": {"case_status": b["case_status"],
                                "checks": "%s/%s" % (b["checks_passed"], b["checks_total"])}},
                         ensure_ascii=False))
        for r in rows:
            print("  %-26s skill=%-8s baseline=%-8s delta=%s"
                  % (r["metric"], r["skill"], r["baseline"], r["delta"]))
        return 0 if verdict == "gain_verified" else 1
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
