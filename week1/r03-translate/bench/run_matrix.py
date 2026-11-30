#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bench/run_matrix.py — 对照矩阵：本 Skill 的三步流程 vs 朴素基线，同输入同判据。

两个臂：

  A  skill    prep → 用 examples 的逐段译文与锁定术语表 → assemble → answer_contract
  B  baseline 同一份 prep，但译文直接**照抄原文**（不做翻译），术语表只用草稿（未锁定）
              → 同一套 assemble / answer_contract

两臂共用同一份样例 PDF、同一版脚本、同一批判据；指标全部取自 `check.json.metrics` 与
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
CASE = os.path.join(EXAMPLES, "example_case.json")
PY = sys.executable or "python"

HIGHER_BETTER = ("coverage_rate", "invariant_pass_rate", "term_consistency_rate",
                 "negation_kept_rate", "terms_locked", "segments_translated")
LOWER_BETTER = ("missing_translations", "unknown_seg_ids_in_translations")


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


def copy_source_translations(segments_path, out_path):
    """朴素基线两件套：

    1. 译文 = 原文照抄（等于没翻）——`invariant_pass_rate` 会掉，因为它把原文里的
       数字/公式/引用也当成"译文里的不变量"，而术语译名一个都没出现；
    2. 术语表只用**未锁定**的草稿（`glossary_draft.tsv` 的 zh 列为空）——等于没有锁定术语。
    """
    segs = load(segments_path, {}) or {}
    items = segs.get("segments") or segs.get("items") or []
    tr = {}
    for s in items:
        sid = s.get("seg_id")
        if not sid:
            continue
        tr[sid] = {"zh": s.get("source") or s.get("text") or ""}
    dump(out_path, {"translations": tr})
    return len(tr)


def draft_glossary(prep_dir, out_path):
    """把 prep 出来的 glossary_draft.tsv 变成"草稿术语表"：只留 term 列，zh 列留空。"""
    src = os.path.join(prep_dir, "glossary_draft.tsv")
    lines = []
    try:
        with open(src, "r", encoding="utf-8-sig") as fh:
            for line in fh:
                if line.startswith("#") or not line.strip():
                    continue
                parts = line.rstrip("\n").split("\t")
                term = parts[0].strip()
                if term:
                    lines.append("%s\t" % term)
    except (IOError, OSError):
        pass
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("# term<TAB>zh（草稿：zh 未填，等于没有锁定术语）\n")
        fh.write("\n".join(lines) + "\n")
    return len(lines)


def arm(tag, work, out, translations, glossary):
    os.makedirs(out, exist_ok=True)
    prep = os.path.join(work, "prep_%s" % tag)
    if not os.path.isdir(prep):
        os.makedirs(prep, exist_ok=True)
        pdf = os.path.join(work, "sample.pdf")
        rc0, so0, se0 = run([os.path.join(EXAMPLES, "make_sample_paper.py"), pdf])
        if rc0 != 0:
            return {"tag": tag, "prep_rc": rc0, "error": "sample_pdf_failed",
                    "detail": (se0 or so0)[:200]}
        rc0, so0, se0 = run([os.path.join(SCRIPTS, "translate_prep.py"),
                             "--case", CASE, "--pdf", pdf, "--out", prep,
                             "--glossary", os.path.join(EXAMPLES, "example_glossary.txt")])
        if rc0 != 0:
            return {"tag": tag, "prep_rc": rc0, "error": "prep_failed",
                    "detail": (se0 or so0)[:200]}

    t0 = time.time()
    rc_asm, so, se = run([os.path.join(SCRIPTS, "translate_assemble.py"),
                          "--case", CASE,
                          "--segments", os.path.join(prep, "segments.json"),
                          "--translations", translations,
                          "--glossary", glossary,
                          "--out", out])
    rc_ans, so2, se2 = run([os.path.join(SCRIPTS, "answer_contract.py"),
                            "--case", CASE, "--out", out])
    check = load(os.path.join(out, "check.json"), {}) or {}
    verify = load(os.path.join(out, "verification.json"), {}) or {}
    result = load(os.path.join(out, "result.json"), {}) or {}
    return {
        "tag": tag,
        "assemble_rc": rc_asm,
        "answer_rc": rc_ans,
        "wall_time_s": round(time.time() - t0, 2),
        "metrics": check.get("metrics") or {},
        "translation_status": result.get("translation_status"),
        "case_status": result.get("case_status"),
        "checks_passed": len([c for c in (verify.get("checks") or [])
                              if c.get("status") == "pass"]),
        "checks_total": len(verify.get("checks") or []),
        "hard_failed": [c.get("check") for c in (verify.get("checks") or [])
                        if c.get("status") != "pass" and c.get("hard")],
        "missing_translations": len(check.get("missing_translations") or []),
        "unknown_seg_ids_in_translations":
            len(check.get("unknown_seg_ids_in_translations") or
                check.get("unknown_seg_ids") or []),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="对照矩阵：三步流程 vs 照抄原文")
    ap.add_argument("--out", default=os.path.join(HERE, "runs"))
    ap.add_argument("--json", default=os.path.join(HERE, "result.json"))
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)

    work = tempfile.mkdtemp(prefix="r03bench-")
    try:
        for d in (os.path.join(args.out, "A"), os.path.join(args.out, "B")):
            shutil.rmtree(d, ignore_errors=True)

        # A 需要先有 prep 才能生成 B 的"照抄"译文，故先跑 A 的 prep
        pdf = os.path.join(work, "sample.pdf")
        rc, so, se = run([os.path.join(EXAMPLES, "make_sample_paper.py"), pdf])
        if rc != 0:
            print(json.dumps({"verdict": "blocked", "reason": "sample_pdf_failed",
                              "detail": (se or so)[:200]}, ensure_ascii=False))
            return 2
        prep_shared = os.path.join(work, "prep_shared")
        rc, so, se = run([os.path.join(SCRIPTS, "translate_prep.py"),
                          "--case", CASE, "--pdf", pdf, "--out", prep_shared,
                          "--glossary", os.path.join(EXAMPLES, "example_glossary.txt")])
        if rc != 0:
            print(json.dumps({"verdict": "blocked", "reason": "prep_failed",
                              "detail": (se or so)[:200]}, ensure_ascii=False))
            return 2

        naive_tr = os.path.join(work, "B_translations.json")
        n = copy_source_translations(os.path.join(prep_shared, "segments.json"), naive_tr)

        a = arm("A", work, os.path.join(args.out, "A"),
                os.path.join(EXAMPLES, "example_translations.json"),
                os.path.join(EXAMPLES, "example_glossary.txt"))
        naive_gloss = os.path.join(work, "B_glossary.tsv")
        draft_glossary(prep_shared, naive_gloss)
        b = arm("B", work, os.path.join(args.out, "B"), naive_tr, naive_gloss)

        rows = []
        for key in HIGHER_BETTER + LOWER_BETTER:
            av, bv = a["metrics"].get(key), b["metrics"].get(key)
            if key == "missing_translations":
                av, bv = a.get(key), b.get(key)
            if key == "unknown_seg_ids_in_translations":
                av, bv = a.get(key), b.get(key)
            try:
                delta = None if (av is None or bv is None) else round(float(av) - float(bv), 4)
            except (TypeError, ValueError):
                delta = None
            rows.append({"metric": key, "skill": av, "baseline": bv, "delta": delta})

        gains = [r for r in rows if r["metric"] in HIGHER_BETTER
                 and r["delta"] is not None and r["delta"] > 0]
        losses = [r for r in rows if r["metric"] in HIGHER_BETTER
                  and r["delta"] is not None and r["delta"] < 0]
        a_ok = a.get("case_status") == "complete"
        if losses:
            verdict = "no_gain"
        elif a_ok and b.get("case_status") != "complete" and gains:
            verdict = "gain_verified"
        elif len(gains) >= 3:
            verdict = "gain_verified"
        elif a_ok == (b.get("case_status") == "complete"):
            verdict = "parity"
        else:
            verdict = "no_gain"

        report = {
            "schema": "translate-bench/1.0",
            "case": os.path.relpath(CASE, ROOT).replace("\\", "/"),
            "naive_translations": n,
            "arms": {"A_skill": a, "B_baseline": b},
            "rows": rows,
            "verdict": verdict,
            "note": "同一份样例论文与同一版脚本；B 的译文就是原文（照抄），术语表只用未锁定的草稿。",
        }
        dump(args.json, report)
        print(json.dumps({"verdict": verdict,
                          "A": {"case_status": a.get("case_status"),
                                "checks": "%s/%s" % (a.get("checks_passed"), a.get("checks_total"))},
                          "B": {"case_status": b.get("case_status"),
                                "checks": "%s/%s" % (b.get("checks_passed"), b.get("checks_total"))}},
                         ensure_ascii=False))
        for r in rows:
            print("  %-30s skill=%-10s baseline=%-10s delta=%s"
                  % (r["metric"], r["skill"], r["baseline"], r["delta"]))
        return 0 if verdict == "gain_verified" else 1
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
