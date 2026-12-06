#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bench/run_matrix.py — 对照矩阵：本 Skill 的断言交付 vs 朴素基线，同输入同判据。

两个臂：

  A  skill    nanoextract → 用 examples 的 20 条断言（逐字证据 + 词表内关系）→ nanoassemble
              → answer_contract
  B  baseline 同一份抽取结果，但断言由脚本"敷衍"生成：证据引文掏空、关系用词表外的
              `related_to`、条件与量化词全部抹掉 → 同一套 nanoassemble / answer_contract

两臂共用同一份样例论文、同一版脚本、同一批判据；指标取自 `check.json.metrics` 与
`verification.json`，不取自述。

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
REFS = os.path.join(ROOT, "references")
CASE = os.path.join(EXAMPLES, "example_case.json")
PY = sys.executable or "python"

HIGHER_BETTER = ("assertion_count", "candidate_coverage", "quote_verified_rate",
                 "minimal_evidence_rate", "relation_vocab_rate",
                 "provenance_complete_rate")
LOWER_BETTER = ("duplicate_rate",)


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


def vocab_relations():
    v = load(os.path.join(REFS, "relation_vocab.json"), {}) or {}
    rel = v.get("relations") or {}
    return set(rel.keys()) if isinstance(rel, dict) else set(rel)


def naive_assertions(src, out_path, vocab):
    """朴素基线：结构还在，但证据被掏空、关系用词表外的写法、限定条件全丢。"""
    rows = load(src, []) or []
    items = rows.get("assertions") if isinstance(rows, dict) else rows
    bad_rel = "related_to"
    out = []
    for i, r in enumerate(items or []):
        a = dict(r.get("assertion") or {})
        a["relation"] = bad_rel                      # 词表外
        a["conditions"] = []                         # 条件丢失
        a["quantifier"] = "unspecified"
        ev = dict(r.get("evidence") or {})
        ev["quote"] = ""                             # 引文掏空
        ev.pop("char_start", None)
        ev.pop("char_end", None)
        out.append({"cand_id": r.get("cand_id") or "n%02d" % (i + 1),
                    "assertion": a, "evidence": ev,
                    "provenance": r.get("provenance") or {}})
    dump(out_path, out)
    return len(out)


def arm(tag, work, out, assertions):
    os.makedirs(out, exist_ok=True)
    prep = os.path.join(work, "prep_%s" % tag)
    if not os.path.isdir(prep):
        os.makedirs(prep, exist_ok=True)
        pdf = os.path.join(work, "sample.pdf")
        rc0, so0, se0 = run([os.path.join(EXAMPLES, "make_sample_paper.py"), pdf])
        if rc0 != 0:
            return {"tag": tag, "error": "sample_pdf_failed", "detail": (se0 or so0)[:200]}
        rc0, so0, se0 = run([os.path.join(SCRIPTS, "nanoextract.py"),
                             "--case", CASE, "--pdf", pdf, "--out", prep])
        if rc0 not in (0, 2):
            return {"tag": tag, "error": "extract_failed", "detail": (se0 or so0)[:200]}

    t0 = time.time()
    rc_asm, so, se = run([os.path.join(SCRIPTS, "nanoassemble.py"),
                          "--case", CASE, "--work", prep,
                          "--assertions", assertions, "--out", out])
    rc_ans, so2, se2 = run([os.path.join(SCRIPTS, "answer_contract.py"),
                            "--case", CASE, "--work", prep, "--out", out])
    check = load(os.path.join(out, "check.json"), {}) or {}
    verify = load(os.path.join(out, "verification.json"), {}) or {}
    result = load(os.path.join(out, "result.json"), {}) or {}
    checks = verify.get("checks") or []
    return {
        "tag": tag,
        "assemble_rc": rc_asm, "answer_rc": rc_ans,
        "wall_time_s": round(time.time() - t0, 2),
        "metrics": check.get("metrics") or {},
        "extraction_status": result.get("extraction_status"),
        "case_status": result.get("case_status"),
        "checks_passed": len([c for c in checks if c.get("status") == "pass"]),
        "checks_total": len(checks),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="对照矩阵：断言交付 vs 敷衍断言")
    ap.add_argument("--out", default=os.path.join(HERE, "runs"))
    ap.add_argument("--json", default=os.path.join(HERE, "result.json"))
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)

    work = tempfile.mkdtemp(prefix="r14bench-")
    try:
        for d in (os.path.join(args.out, "A"), os.path.join(args.out, "B")):
            shutil.rmtree(d, ignore_errors=True)

        vocab = vocab_relations()
        naive = os.path.join(work, "B_assertions.json")
        n = naive_assertions(os.path.join(EXAMPLES, "example_assertions.json"), naive, vocab)

        a = arm("A", work, os.path.join(args.out, "A"),
                os.path.join(EXAMPLES, "example_assertions.json"))
        b = arm("B", work, os.path.join(args.out, "B"), naive)

        rows = []
        for key in HIGHER_BETTER + LOWER_BETTER:
            av, bv = a["metrics"].get(key), b["metrics"].get(key)
            try:
                delta = None if (av is None or bv is None) else round(float(av) - float(bv), 4)
            except (TypeError, ValueError):
                delta = None
            rows.append({"metric": key, "skill": av, "baseline": bv, "delta": delta})

        gains = [r for r in rows if r["metric"] in HIGHER_BETTER
                 and r["delta"] is not None and r["delta"] > 0]
        losses = [r for r in rows if r["metric"] in HIGHER_BETTER
                  and r["delta"] is not None and r["delta"] < 0]
        if losses:
            verdict = "no_gain"
        elif (a.get("case_status") == "complete"
              and b.get("case_status") != "complete" and gains):
            verdict = "gain_verified"
        elif len(gains) >= 3:
            verdict = "gain_verified"
        elif a.get("case_status") == b.get("case_status") and not gains:
            verdict = "parity"
        else:
            verdict = "no_gain"

        report = {
            "schema": "nano-bench/1.0",
            "case": os.path.relpath(CASE, ROOT).replace("\\", "/"),
            "naive_assertions": n,
            "vocab_size": len(vocab),
            "arms": {"A_skill": a, "B_baseline": b},
            "rows": rows,
            "verdict": verdict,
            "note": "同一份抽取结果与同一版脚本；B 的断言引文为空、关系在词表外、条件全丢。",
        }
        dump(args.json, report)
        print(json.dumps({"verdict": verdict,
                          "A": {"case_status": a.get("case_status"),
                                "checks": "%s/%s" % (a.get("checks_passed"), a.get("checks_total"))},
                          "B": {"case_status": b.get("case_status"),
                                "checks": "%s/%s" % (b.get("checks_passed"), b.get("checks_total"))}},
                         ensure_ascii=False))
        for r in rows:
            print("  %-26s skill=%-10s baseline=%-10s delta=%s"
                  % (r["metric"], r["skill"], r["baseline"], r["delta"]))
        return 0 if verdict == "gain_verified" else 1
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
