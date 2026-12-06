#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/selftest.py — 现场自检：真跑「prep → assemble → answer_contract」，并逐类注入故障。

跑法：
    python tests/selftest.py [--json tests/selftest-report.json] [-v]

它做的事：
  A 基线    用 examples/ 的冻结样例跑一遍完整流水线，断言产出与核验结果；
  B 正例    断言交付形态（合同字段是内容、根上镜像、四条证据链都在）；
  C 反例    逐类注入故障（伪造引文、引用落空、分组缺维度、空白无引用、贡献无锚点、
            缺节、无证据），断言对应核验项必须变红——机制真的在跑，而不是写死的 ok；
  D 降级    空目录 / 缺 case 等边界，断言退出码与状态。

只用标准库；不写 __pycache__（PYTHONDONTWRITEBYTECODE=1）。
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

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail})
    return bool(ok)


def run(args, cwd=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run([PY] + args, cwd=cwd, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out = proc.stdout.decode("utf-8", "replace").strip()
    err = proc.stderr.decode("utf-8", "replace").strip()
    return proc.returncode, out, err


def last_json(text):
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line)
        except ValueError:
            continue
    return {}


def load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def dump(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return fh.read()
    except (IOError, OSError):
        return ""


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def pipeline(work, out):
    """跑 prep + assemble，返回 (rc, assemble 输出)。"""
    os.makedirs(out, exist_ok=True)
    prep = os.path.join(work, "prep")
    os.makedirs(prep, exist_ok=True)
    rc, so, se = run([os.path.join(SCRIPTS, "intro_prep.py"),
                      "--case", CASE, "--out", prep])
    if rc != 0:
        return rc, {"error": se or so}
    rc, so, se = run([os.path.join(SCRIPTS, "intro_assemble.py"),
                      "--case", CASE, "--work", prep,
                      "--introduction", os.path.join(EXAMPLES, "example_introduction.md"),
                      "--claims", os.path.join(EXAMPLES, "example_claims.json"),
                      "--contributions", os.path.join(EXAMPLES, "example_contributions.json"),
                      "--groups", os.path.join(EXAMPLES, "example_groups.json"),
                      "--citation-map", os.path.join(EXAMPLES, "example_citation_map.json"),
                      "--gaps", os.path.join(EXAMPLES, "example_gaps.json"),
                      "--out", out])
    return rc, last_json(so)


def answer(out, extra=None):
    args = [os.path.join(SCRIPTS, "answer_contract.py"), "--case", CASE, "--out", out]
    if extra:
        args += extra
    rc, so, se = run(args)
    return rc, last_json(so), se


def fresh(prefix):
    d = tempfile.mkdtemp(prefix=prefix)
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    t0 = time.time()
    tmps = []

    # ---------------------------------------------------------------- A 基线
    work = fresh("w08-base-")
    tmps.append(work)
    out = os.path.join(work, "out")
    rc, pre = pipeline(work, out)
    check("A1 prep+assemble 成功", rc == 0 and pre.get("status") == "ok",
          "rc=%s status=%s" % (rc, pre.get("status")))
    check("A2 assembly 无 high 问题", pre.get("high", 1) == 0, "high=%s" % pre.get("high"))

    rc, ans, err = answer(out)
    check("A3 answer_contract 退出码 0（完整案例）", rc == 0, "rc=%s err=%s" % (rc, err[:120]))
    check("A4 case_status=complete", ans.get("case_status") == "complete",
          "case_status=%s hard_failed=%s" % (ans.get("case_status"), ans.get("hard_failed")))
    check("A5 全部核验项通过", ans.get("checks_passed") == ans.get("checks_total") and
          (ans.get("checks_total") or 0) >= 10,
          "%s/%s" % (ans.get("checks_passed"), ans.get("checks_total")))
    check("A6 合同字段数 ≥ 6", (ans.get("contract_fields") or 0) >= 6,
          "contract_fields=%s" % ans.get("contract_fields"))

    # ------------------------------------------------- 预检与对照（现场可复算）
    rc_v, so_v, _ = run([os.path.join(SCRIPTS, "verify_intro.py"),
                         "--introduction", os.path.join(EXAMPLES, "example_introduction.md"),
                         "--claims", os.path.join(EXAMPLES, "example_claims.json"),
                         "--citation-map", os.path.join(EXAMPLES, "example_citation_map.json"),
                         "--groups", os.path.join(EXAMPLES, "example_groups.json"),
                         "--material", os.path.join(EXAMPLES, "example_material.md"),
                         "--json", os.path.join(HERE, "precheck-report.json")])
    pre = last_json(so_v)
    check("A8 写作侧预检对成稿全过", rc_v == 0 and pre.get("ok") is True,
          "rc=%s errors=%s" % (rc_v, (pre.get("errors") or [])[:1]))

    bench_json = os.path.join(work, "bench.json")
    rc_b, so_b, _ = run([os.path.join(ROOT, "bench", "run_matrix.py"),
                         "--out", os.path.join(work, "runs"), "--json", bench_json])
    bench = load(bench_json, {}) or {}
    check("A9 对照矩阵可复算且判定增益", rc_b == 0 and bench.get("verdict") == "gain_verified",
          "rc=%s verdict=%s" % (rc_b, bench.get("verdict")))
    rows = {r["metric"]: r for r in (bench.get("rows") or [])}
    check("A10 对照是真对照（基线确有更差处）",
          (rows.get("claims_source_verified_rate", {}).get("baseline") == 0.0) and
          (rows.get("issues_high", {}).get("baseline") or 0) > 0,
          "baseline evidence=%s issues_high=%s"
          % (rows.get("claims_source_verified_rate", {}).get("baseline"),
             rows.get("issues_high", {}).get("baseline")))

    # ---------------------------------------------------------------- B 正例
    doc = load(os.path.join(out, "result.json"), {}) or {}
    intro = doc.get("introduction")
    check("B1 introduction 交付的是内容不是文件名",
          isinstance(intro, dict) and len((intro or {}).get("text") or "") > 200,
          "type=%s len=%s" % (type(intro).__name__,
                              len((intro if isinstance(intro, dict) else {}).get("text") or "")))
    present = (intro or {}).get("sections_present") or {}
    check("B2 四节都可定位", len([k for k, v in present.items() if v]) == 4, json.dumps(present))
    claims = doc.get("claims") or {}
    first_claim = (claims.get("items") or [{}])[0]
    check("B3 论断带逐字证据", bool((first_claim.get("evidence") or {}).get("quote")),
          str((first_claim.get("evidence") or {}).get("quote"))[:60])
    cmap = doc.get("citation_map") or {}
    check("B4 引用表按 key 落内容", (cmap.get("count") or 0) >= 10,
          "count=%s" % cmap.get("count"))
    check("B5 verification.json 落盘",
          os.path.isfile(os.path.join(out, "verification.json")))
    check("B6 双状态都在", doc.get("writing_status") in ("ok", "partial", "failed")
          and doc.get("case_status") in ("complete", "incomplete", "blocked", "failed"),
          "%s / %s" % (doc.get("writing_status"), doc.get("case_status")))
    check("B7 合同字段在根上镜像", isinstance(doc.get("citation_map"), dict)
          and isinstance(doc.get("claims"), dict), "root mirrors ok")

    # ---------------------------------------------------------------- C 反例
    def mutate(tag, fn, expect_red):
        d = fresh("w08-%s-" % tag)
        tmps.append(d)
        o = os.path.join(d, "out")
        os.makedirs(o, exist_ok=True)
        for name in os.listdir(out):
            shutil.copy2(os.path.join(out, name), os.path.join(o, name))
        fn(o)
        rc2, ans2, _ = answer(o)
        red = next((c for c in (load(os.path.join(o, "verification.json"), {}) or {})
                    .get("checks", []) if c["name"] == expect_red), None)
        ok = bool(red) and not red["ok"]
        check("C-%s %s 被检出" % (tag, expect_red), ok,
              (red or {}).get("detail", "check 不存在"))
        return ans2

    def drop_claim_quote(o):
        rows = [json.loads(l) for l in read_text(os.path.join(o, "claims.jsonl")).splitlines() if l.strip()]
        rows[0]["source"]["quote"] = "this sentence never appears in the material at all"
        write_text(os.path.join(o, "claims.jsonl"),
                   "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    mutate("b1", drop_claim_quote, "evidence_quote_verbatim")

    def break_citation(o):
        data = load(os.path.join(o, "citation_map.json"), [])
        data = data[:-3] if isinstance(data, list) else data
        dump(os.path.join(o, "citation_map.json"), data)

    mutate("b2", break_citation, "citations_resolve")

    def weaken_group(o):
        rows = [json.loads(l) for l in read_text(os.path.join(o, "groups.jsonl")).splitlines() if l.strip()]
        rows[0].pop("dimension", None)
        write_text(os.path.join(o, "groups.jsonl"),
                   "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    mutate("b3", weaken_group, "groups_comparative")

    def strip_gap_refs(o):
        rows = [json.loads(l) for l in read_text(os.path.join(o, "gaps.jsonl")).splitlines() if l.strip()]
        rows[0]["from_refs"] = []
        write_text(os.path.join(o, "gaps.jsonl"),
                   "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    mutate("b4", strip_gap_refs, "gaps_cited")

    def strip_anchor(o):
        rows = [json.loads(l) for l in read_text(os.path.join(o, "contributions.jsonl")).splitlines() if l.strip()]
        rows[0]["anchors"] = []
        write_text(os.path.join(o, "contributions.jsonl"),
                   "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    mutate("b5", strip_anchor, "contributions_anchored")

    def drop_section(o):
        txt = read_text(os.path.join(o, "introduction.md"))
        lines = [l for l in txt.splitlines() if "Contributions" not in l and "贡献" not in l]
        write_text(os.path.join(o, "introduction.md"), "\n".join(lines))

    mutate("b6", drop_section, "introduction_sections_present")

    def drop_all_quotes(o):
        rows = [json.loads(l) for l in read_text(os.path.join(o, "claims.jsonl")).splitlines() if l.strip()]
        for r in rows:
            (r.get("source") or {}).pop("quote", None)
        write_text(os.path.join(o, "claims.jsonl"),
                   "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    ans_c7 = mutate("b7", drop_all_quotes, "claims_have_evidence")
    check("C-b7 反例后 case_status 不是 complete",
          ans_c7.get("case_status") != "complete", "case_status=%s" % ans_c7.get("case_status"))

    # ---------------------------------------------------------------- D 降级
    d = fresh("w08-empty-")
    tmps.append(d)
    empty = os.path.join(d, "out")
    os.makedirs(empty, exist_ok=True)
    rc_e, so_e, _ = run([os.path.join(SCRIPTS, "answer_contract.py"),
                         "--case", CASE, "--out", empty])
    check("D1 空产物目录 → 退出码 2", rc_e == 2, "rc=%s" % rc_e)
    doc_e = load(os.path.join(empty, "result.json"), {}) or {}
    check("D2 空产物目录 → case_status=failed", doc_e.get("case_status") == "failed",
          "case_status=%s" % doc_e.get("case_status"))

    rc_m, so_m, _ = run([os.path.join(SCRIPTS, "answer_contract.py"),
                         "--case", os.path.join(d, "nope.json"), "--out", out])
    check("D3 case 文件不存在 → 退出码 2 且不静默成功", rc_m == 2, "rc=%s" % rc_m)

    rc_o, so_o, _ = run([os.path.join(SCRIPTS, "answer_contract.py"),
                         "--case", CASE, "--out", os.path.join(d, "missing-out")])
    check("D4 产物目录不存在 → 退出码 2", rc_o == 2, "rc=%s" % rc_o)

    # ---------------------------------------------------------------- 汇总
    passed = sum(1 for c in CHECKS if c["ok"])
    report = {
        "schema": "introkit-selftest/1.0",
        "version": "introkit/answer/1.0",
        "case": os.path.relpath(CASE, ROOT).replace("\\", "/"),
        "checks": CHECKS,
        "summary": {"total": len(CHECKS), "passed": passed,
                    "failed": len(CHECKS) - passed},
        "wall_time_s": round(time.time() - t0, 2),
    }
    if args.verbose:
        for c in CHECKS:
            print(("PASS " if c["ok"] else "FAIL ") + c["name"] + " | " + str(c["detail"])[:120])
    print(json.dumps({"checks": len(CHECKS), "passed": passed,
                      "failed": len(CHECKS) - passed,
                      "ok": passed == len(CHECKS)}, ensure_ascii=False))
    if args.json:
        dump(args.json, report)
    for d in tmps:
        shutil.rmtree(d, ignore_errors=True)
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
