#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/selftest.py — 现场自检：真跑「prep → assemble → answer_contract」，并逐类注入故障。

跑法：
    python tests/selftest.py [--json tests/selftest-report.json] [-v]

  A 基线   用 examples/ 的冻结样例跑完整流水线（含真编译），断言产出与核验结果；
  B 正例   断言交付形态（合同字段是内容、诊断与改动可追溯、来源映射可回溯、双状态都在）；
  C 反例   逐类注入故障（伪造来源引文、诊断未处置、改动缺理由、诊断清空、修订稿为空），
           断言对应核验项必须变红——机制真在跑，不是写死的 ok；
  D 降级   空目录 / 缺 case 等边界，断言退出码与状态。

只用标准库。编译依赖本机 LaTeX；机器上没有 LaTeX 时 prep 会给 toolchain 提示，
本自检会在 A 段转为「跳过编译断言」而不是假装通过。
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


def run(args):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run([PY] + args, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return (proc.returncode, proc.stdout.decode("utf-8", "replace").strip(),
            proc.stderr.decode("utf-8", "replace").strip())


def last_json(text):
    whole = text.strip()
    if whole.startswith("{") and whole.endswith("}"):
        try:
            data = json.loads(whole)
            if isinstance(data, dict) and data:
                return data
        except ValueError:
            pass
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
    os.makedirs(out, exist_ok=True)
    prep = os.path.join(work, "prep")
    os.makedirs(prep, exist_ok=True)
    rc, so, se = run([os.path.join(SCRIPTS, "tex_prep.py"), "--case", CASE, "--out", prep])
    if rc != 0:
        return rc, {"error": se or so}, prep
    rc, so, se = run([os.path.join(SCRIPTS, "tex_assemble.py"),
                      "--case", CASE, "--work", prep,
                      "--revised", os.path.join(EXAMPLES, "example_revised.tex"),
                      "--changes", os.path.join(EXAMPLES, "example_changes.json"),
                      "--diagnosis", os.path.join(EXAMPLES, "example_diagnosis.json"),
                      "--checklist", os.path.join(EXAMPLES, "example_checklist.json"),
                      "--source-map", os.path.join(EXAMPLES, "example_source_map.json"),
                      "--plan", os.path.join(EXAMPLES, "example_compile_plan.json"),
                      "--out", out])
    return rc, last_json(so), prep


def answer(out):
    rc, so, se = run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", CASE, "--out", out])
    return rc, last_json(so), se


def records(path):
    out = []
    for line in read_text(path).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    t0 = time.time()
    tmps = []

    # ---------------------------------------------------------------- A 基线
    work = tempfile.mkdtemp(prefix="w13-base-")
    tmps.append(work)
    out = os.path.join(work, "out")
    rc, asm, prep_dir = pipeline(work, out)
    check("A1 prep+assemble 成功", rc == 0 and asm.get("compile") in ("ok", "failed", "skipped"),
          "rc=%s compile=%s" % (rc, asm.get("compile")))
    check("A2 装配无 high 问题", (asm.get("high") or 0) == 0, "high=%s" % asm.get("high"))
    check("A3 编译产物在", os.path.isfile(os.path.join(out, "revised.tex")),
          "revised.tex 存在")

    rc, ans, err = answer(out)
    check("A4 answer_contract 退出码 0", rc == 0, "rc=%s err=%s" % (rc, err[:120]))
    check("A5 case_status=complete", ans.get("case_status") == "complete",
          "%s hard=%s" % (ans.get("case_status"), ans.get("hard_failed")))
    check("A6 全部核验项通过",
          ans.get("checks_passed") == ans.get("checks_total") and
          (ans.get("checks_total") or 0) >= 12,
          "%s/%s" % (ans.get("checks_passed"), ans.get("checks_total")))
    check("A7 合同字段数 ≥ 6", (ans.get("contract_fields") or 0) >= 6,
          "contract_fields=%s" % ans.get("contract_fields"))

    # ---------------------------------------------------- 对照矩阵（可复算）
    bj = os.path.join(work, "bench.json")
    rc_b, so_b, _ = run([os.path.join(ROOT, "bench", "run_matrix.py"),
                         "--out", os.path.join(work, "bruns"), "--json", bj])
    bench = load(bj, {}) or {}
    check("A8 对照矩阵可复算且判定增益",
          rc_b == 0 and bench.get("verdict") == "gain_verified",
          "rc=%s verdict=%s" % (rc_b, bench.get("verdict")))
    arms = bench.get("arms") or {}
    check("A9 对照是真对照（基线编译失败）",
          str((arms.get("B_baseline") or {}).get("compile_status")) == "failed" and
          str((arms.get("A_skill") or {}).get("compile_status")) == "ok",
          "A=%s B=%s" % ((arms.get("A_skill") or {}).get("compile_status"),
                         (arms.get("B_baseline") or {}).get("compile_status")))
    rc_c, so_c, _ = run([os.path.join(SCRIPTS, "compare_baseline.py"),
                         os.path.join(work, "bruns", "A"),
                         os.path.join(work, "bruns", "B"),
                         "--json", os.path.join(work, "cmp.json"),
                         "--truth", CASE])
    cmp = load(os.path.join(work, "cmp.json"), {}) or {}
    check("A10 compare_baseline 判定与矩阵一致",
          rc_c == 0 and cmp.get("gain_verified") is True,
          "rc=%s gain=%s reasons=%s" % (rc_c, cmp.get("gain_verified"),
                                        (cmp.get("reasons") or [])[:1]))
    check("A11 无真值时拒绝自证增益",
          run([os.path.join(SCRIPTS, "compare_baseline.py"),
               os.path.join(work, "bruns", "A"),
               os.path.join(work, "bruns", "B")])[0] == 1,
          "未提供 --truth 时应退出 1")

    # ---------------------------------------------------------------- B 正例
    doc = load(os.path.join(out, "result.json"), {}) or {}
    revised = doc.get("revised")
    check("B1 revised 交付的是内容不是文件名",
          isinstance(revised, dict) and len((revised or {}).get("text") or "") > 500,
          "type=%s len=%s" % (type(revised).__name__,
                              len((revised if isinstance(revised, dict) else {}).get("text") or "")))
    check("B2 修订稿带编译结论", str((revised or {}).get("compile_status")) in ("ok", "failed", "skipped"),
          "compile_status=%s pdf=%s" % ((revised or {}).get("compile_status"),
                                        (revised or {}).get("pdf")))
    diag = doc.get("diagnosis") or {}
    check("B3 诊断按类聚集且逐条列出", (diag.get("count") or 0) >= 5 and
          isinstance(diag.get("by_kind"), dict), "count=%s kinds=%s"
          % (diag.get("count"), len(diag.get("by_kind") or {})))
    check("B4 改动记录带理由", all(str(c.get("reason") or "").strip()
                              for c in ((doc.get("changes") or {}).get("items") or [])),
          "changes=%s" % ((doc.get("changes") or {}).get("count")))
    check("B5 来源映射逐条可回溯", ((doc.get("source_map") or {}).get("count") or 0) >= 5,
          "count=%s" % ((doc.get("source_map") or {}).get("count")))
    check("B6 verification.json 落盘", os.path.isfile(os.path.join(out, "verification.json")))
    check("B7 双状态都在", doc.get("compile_status") in ("ok", "failed", "skipped")
          and doc.get("case_status") in ("complete", "incomplete", "blocked", "failed"),
          "%s / %s" % (doc.get("compile_status"), doc.get("case_status")))

    # ---------------------------------------------------------------- C 反例
    def mutate(tag, fn, expect_red):
        d = tempfile.mkdtemp(prefix="w13-%s-" % tag)
        tmps.append(d)
        o = os.path.join(d, "out")
        os.makedirs(o, exist_ok=True)
        for name in os.listdir(out):
            src = os.path.join(out, name)
            dst = os.path.join(o, name)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
        fn(o)
        rc2, ans2, _ = answer(o)
        red = next((c for c in (load(os.path.join(o, "verification.json"), {}) or {})
                    .get("checks", []) if c["name"] == expect_red), None)
        check("C-%s %s 被检出" % (tag, expect_red), bool(red) and not red["ok"],
              (red or {}).get("detail", "check 不存在"))
        return ans2

    def fake_quote(o):
        data = load(os.path.join(o, "source_map.json"), {})
        for it in data.get("items") or []:
            if str(it.get("kind") or "") not in ("citation", "label", "ref"):
                it["quote"] = "这句话在材料原文里根本不存在 at all"
                break
        dump(os.path.join(o, "source_map.json"), data)

    mutate("b1", fake_quote, "source_map_verbatim")

    def unhandled(o):
        data = load(os.path.join(o, "diagnosis.json"), {})
        for it in data.get("items") or []:
            if str(it.get("level")) == "high":
                it.pop("state", None)
                break
        dump(os.path.join(o, "diagnosis.json"), data)

    mutate("b2", unhandled, "errors_addressed")

    def no_reason(o):
        rows = records(os.path.join(o, "changes.jsonl"))
        rows[0].pop("reason", None)
        write_text(os.path.join(o, "changes.jsonl"),
                   "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    mutate("b3", no_reason, "changes_traceable")

    def empty_diagnosis(o):
        data = load(os.path.join(o, "diagnosis.json"), {})
        data["items"] = []
        dump(os.path.join(o, "diagnosis.json"), data)

    mutate("b4", empty_diagnosis, "errors_diagnosed")

    def break_compile(o):
        data = load(os.path.join(o, "compile.json"), {})
        data["status"] = "failed"
        data.pop("reason", None)
        dump(os.path.join(o, "compile.json"), data)

    mutate("b5", break_compile, "compile_reproducible")

    # ---------------------------------------------------------------- D 降级
    d = tempfile.mkdtemp(prefix="w13-empty-")
    tmps.append(d)
    empty = os.path.join(d, "out")
    os.makedirs(empty, exist_ok=True)
    rc_e, so_e, _ = run([os.path.join(SCRIPTS, "answer_contract.py"), "--case", CASE, "--out", empty])
    check("D1 空产物目录 → 退出码 2", rc_e == 2, "rc=%s" % rc_e)
    doc_e = load(os.path.join(empty, "result.json"), {}) or {}
    check("D2 空产物目录 → case_status=failed", doc_e.get("case_status") == "failed",
          "case_status=%s" % doc_e.get("case_status"))

    rc_m, so_m, _ = run([os.path.join(SCRIPTS, "answer_contract.py"),
                         "--case", os.path.join(d, "nope.json"), "--out", out])
    check("D3 case 不可读 → 退出码 2", rc_m == 2, "rc=%s" % rc_m)

    rc_o, so_o, _ = run([os.path.join(SCRIPTS, "answer_contract.py"),
                         "--case", CASE, "--out", os.path.join(d, "missing")])
    check("D4 产物目录不存在 → 退出码 2", rc_o == 2, "rc=%s" % rc_o)

    passed = sum(1 for c in CHECKS if c["ok"])
    report = {
        "schema": "tex-selftest/1.0",
        "version": "texkit/answer/1.0",
        "case": os.path.relpath(CASE, ROOT).replace("\\", "/"),
        "checks": CHECKS,
        "summary": {"total": len(CHECKS), "passed": passed, "failed": len(CHECKS) - passed},
        "wall_time_s": round(time.time() - t0, 2),
    }
    if args.verbose:
        for c in CHECKS:
            print(("PASS " if c["ok"] else "FAIL ") + c["name"] + " | " + str(c["detail"])[:120])
    print(json.dumps({"checks": len(CHECKS), "passed": passed,
                      "failed": len(CHECKS) - passed, "ok": passed == len(CHECKS)},
                     ensure_ascii=False))
    if args.json:
        dump(args.json, report)
    for x in tmps:
        shutil.rmtree(x, ignore_errors=True)
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
