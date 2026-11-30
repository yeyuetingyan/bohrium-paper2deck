#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bench/run_matrix.py — 对照矩阵：本 Skill 的知识图谱交付 vs 朴素基线，同输入同判据。

两个臂：

  A  skill     kg_prep → 用 examples 的实体/关系/合并/查询（关系在受控词表内、证据逐字、
               条件与冲突照实记录）→ kg_assemble → answer_contract
  B  baseline  同一份 prep 结果，但关系由脚本"敷衍"生成：关系名用词表外的 `related_to`、
               证据引文掏空、条件与冲突全部抹掉，合并一律不裁决 → 同一套 kg_assemble /
               answer_contract（同一批硬判据，B 想过也过不了）

两臂共用同一份样例语料、同一版脚本、同一批判据；指标取自 `check.json.metrics` 与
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
CORPUS_MAKER = os.path.join(EXAMPLES, "make_sample_corpus.py")
PY = sys.executable or "python"

HIGHER_BETTER = ("relation_vocab_rate", "evidence_verified_rate",
                 "conditions_kept_rate", "merge_addressed",
                 "queries_with_results", "queries_with_evidence")
LOWER_BETTER = ("issues_high", "issues_medium")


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
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def read_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def naive_relations(prep_dir, out_path):
    """朴素基线：关系名取自"想到哪写到哪"，证据引文掏空，条件全丢。"""
    rows = read_jsonl(os.path.join(prep_dir, "relations_candidates.jsonl"))
    out = []
    for i, r in enumerate(rows):
        subj = (r.get("subject") or {}).get("label") or (r.get("subject") or {}).get("key")
        obj = (r.get("object") or {}).get("label") or (r.get("object") or {}).get("key")
        if not subj or not obj:
            continue
        out.append({
            "relation_id": "b%03d" % (i + 1),
            "relation": "related_to",                       # 词表外
            "subject": subj,
            "object": obj,
            "source_id": r.get("source_id"),
            "paragraph_id": r.get("paragraph_id"),
            "evidence_kind": "direct",
            "quote": "",                                     # 引文掏空
            "conditions": [],                                # 条件丢失
        })
    dump(out_path, out)
    return len(out)


def metrics_of(out_dir):
    check = load(os.path.join(out_dir, "check.json"), {}) or {}
    verify = load(os.path.join(out_dir, "verification.json"), {}) or {}
    result = load(os.path.join(out_dir, "result.json"), {}) or {}
    checks = verify.get("checks") or []
    return (dict(check.get("metrics") or {}), result,
            {"checks": checks,
             "passed": len([c for c in checks if c.get("status") == "pass"]),
             "total": len(checks)})


def arm(tag, case, work, out, entities, relations, merges, queries):
    os.makedirs(out, exist_ok=True)
    rc_a, so_a, se_a = run([os.path.join(SCRIPTS, "kg_assemble.py"),
                            "--case", case, "--work", work,
                            "--entities", entities, "--relations", relations,
                            "--merges", merges, "--queries", queries, "--out", out])
    rc_b, so_b, se_b = run([os.path.join(SCRIPTS, "answer_contract.py"),
                            "--case", case, "--work", out, "--out", out])
    m, res, v = metrics_of(out)
    return {"tag": tag, "assemble_rc": rc_a, "answer_rc": rc_b,
            "assemble_tail": (so_a.strip().splitlines() or [""])[-1][:200],
            "answer_tail": (so_b.strip().splitlines() or [""])[-1][:200],
            "graph_status": res.get("graph_status"), "case_status": res.get("case_status"),
            "metrics": m, "checks_passed": v["passed"], "checks_total": v["total"],
            "failed_checks": [c.get("check") for c in v["checks"]
                              if c.get("status") == "fail"],
            "stderr_tail": se_a[-200:] if rc_a else ""}


def main(argv=None):
    ap = argparse.ArgumentParser(description="对照矩阵：本 Skill vs 朴素基线。")
    ap.add_argument("--out", default=os.path.join(HERE, "runs"))
    ap.add_argument("--json", default=os.path.join(HERE, "result.json"))
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="kgbench-")
    try:
        corpus = os.path.join(tmp, "corpus")
        os.makedirs(corpus, exist_ok=True)
        rc_c, so_c, se_c = run([CORPUS_MAKER, corpus])
        case = os.path.join(corpus, "case.json")
        if rc_c != 0 or not os.path.exists(case):
            print(json.dumps({"status": "failed", "stage": "corpus", "rc": rc_c,
                              "stderr": se_c[-300:]}, ensure_ascii=False))
            return 2
        work = os.path.join(tmp, "work")
        os.makedirs(work, exist_ok=True)
        rc, so, se = run([os.path.join(SCRIPTS, "kg_prep.py"),
                          "--case", case, "--out", work])
        if rc != 0:
            print(json.dumps({"status": "failed", "stage": "prep", "rc": rc,
                              "stderr": se[-300:]}, ensure_ascii=False))
            return 2

        naive_rel = os.path.join(tmp, "naive_relations.json")
        n_naive = naive_relations(work, naive_rel)
        naive_merges = os.path.join(EXAMPLES, "example_merges.json")
        naive_queries = os.path.join(tmp, "naive_queries.json")
        dump(naive_queries, {"queries": (load(os.path.join(EXAMPLES, "example_queries.json"),
                                              {}) or {}).get("queries") or []})

        runs = os.path.abspath(args.out)
        a = arm("A", case, work, os.path.join(runs, "A"),
                os.path.join(EXAMPLES, "example_entities.json"),
                os.path.join(EXAMPLES, "example_relations.json"),
                os.path.join(EXAMPLES, "example_merges.json"),
                os.path.join(EXAMPLES, "example_queries.json"))
        b = arm("B", case, work, os.path.join(runs, "B"),
                os.path.join(EXAMPLES, "example_entities.json"),
                naive_rel, naive_merges, naive_queries)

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
        losses = []
        for r in rows:
            if r["delta"] is None:
                continue
            if r["metric"] in HIGHER_BETTER and r["delta"] < 0:
                losses.append(r["metric"])
            if r["metric"] in LOWER_BETTER and r["delta"] > 0:
                losses.append(r["metric"])

        if a["case_status"] != "complete":
            verdict, why = "no_gain", "A 臂本身没到 complete，先修 A"
        elif losses:
            verdict, why = "no_gain", "有主指标变差：" + ", ".join(losses)
        elif b["case_status"] != "complete" and gains:
            verdict, why = "gain_verified", "A 交付 complete、B 为 %s，主指标更高项数 %d" % (
                b["case_status"], len(gains))
        elif len(gains) >= 3:
            verdict, why = "gain_verified", "主指标严格更高的项数 %d（≥3）" % len(gains)
        else:
            verdict, why = "no_gain", "提升不足：严格更高的项数仅 %d" % len(gains)

        report = {
            "schema": "kg-bench/1.0",
            "case": "examples/make_sample_corpus.py → corpus/case.json",
            "naive_relations": n_naive,
            "arms": {"A_skill": a, "B_baseline": b},
            "rows": rows,
            "verdict": verdict,
            "why": why,
            "wall_time_s": round(time.time() - t0, 1),
            "note": "同一份 prep 结果与同一版脚本、同一批合并裁决；差别只在关系与证据：B 的关系名在受控词表外（related_to）、引文掏空、条件全丢。",
        }
        dump(args.json, report)
        print(json.dumps({"verdict": verdict, "why": why,
                          "A": {"case_status": a["case_status"],
                                "checks": "%s/%s" % (a["checks_passed"], a["checks_total"])},
                          "B": {"case_status": b["case_status"],
                                "checks": "%s/%s" % (b["checks_passed"], b["checks_total"])}},
                         ensure_ascii=False))
        return 0 if verdict == "gain_verified" else 1
    finally:
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
