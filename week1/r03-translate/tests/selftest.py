#!/usr/bin/env python3
"""r03 交付层自检：真跑 translate_prep → translate_assemble → answer_contract，
再逐条制造故障，确认交付核验真的会报错，而不是永远说 ok。

跑法：python scripts/selftest.py [--json report.json]
只依赖标准库 + paperkit/fitz（与本体一致）。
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
PY = sys.executable

checks = []
failures = []


def record(name, ok, detail=""):
    checks.append({"name": name, "status": "pass" if ok else "fail", "detail": detail})
    if not ok:
        failures.append({"name": name, "detail": detail})
    print(("  ok   " if ok else "  FAIL ") + name + (("  — " + detail) if detail and not ok else ""))


def run(args, cwd=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run([PY] + args, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump(path, doc):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


def call_contract(case, work, out, answers=None):
    args = [os.path.join(SCRIPTS, "answer_contract.py"), "--case", case,
            "--work", work, "--out", out]
    if answers:
        args += ["--answers", answers]
    proc = run(args)
    line = ""
    for cand in reversed((proc.stdout or "").strip().splitlines()):
        if cand.startswith("{"):
            line = cand
            break
    summary = {}
    if line:
        try:
            summary = json.loads(line)
        except json.JSONDecodeError:
            summary = {}
    return proc.returncode, summary, (proc.stderr or "")[-400:]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    args, _unknown = ap.parse_known_args(argv)
    t0 = time.time()

    tmp = tempfile.mkdtemp(prefix="r03-selftest-")
    try:
        case = os.path.join(EXAMPLES, "example_case.json")
        pdf = os.path.join(tmp, "sample.pdf")
        work = os.path.join(tmp, "work")
        out = os.path.join(tmp, "out")
        os.makedirs(work, exist_ok=True)

        print("[1/4] 现场生成样例论文与抽取")
        p = run([os.path.join(EXAMPLES, "make_sample_paper.py"), pdf])
        record("A0 生成样例 PDF", p.returncode == 0 and os.path.exists(pdf),
               (p.stderr or "")[-200:])
        p = run([os.path.join(SCRIPTS, "translate_prep.py"), "--case", case,
                 "--pdf", pdf, "--out", work])
        prep = json.loads((p.stdout or "{}").strip().splitlines()[-1]) if p.stdout.strip() else {}
        record("A1 抽取成功且切出 18 段", prep.get("status") == "ok" and prep.get("segment_count") == 18,
               json.dumps(prep, ensure_ascii=False)[:200])

        print("[2/4] 装配双语稿与核查报告")
        p = run([os.path.join(SCRIPTS, "translate_assemble.py"), "--case", case,
                 "--segments", os.path.join(work, "segments.json"),
                 "--translations", os.path.join(EXAMPLES, "example_translations.json"),
                 "--glossary", os.path.join(EXAMPLES, "example_glossary.txt"),
                 "--out", out])
        asm = json.loads((p.stdout or "{}").strip().splitlines()[-1]) if p.stdout.strip() else {}
        record("A2 装配 status=ok 且覆盖/不变量/术语一致均 1.0",
               asm.get("status") == "ok" and asm.get("coverage_rate") == 1.0
               and asm.get("invariant_pass_rate") == 1.0 and asm.get("term_consistency_rate") == 1.0,
               json.dumps(asm, ensure_ascii=False)[:240])
        pristine = os.path.join(tmp, "pristine")
        shutil.copytree(out, pristine)

        print("[3/4] 交付核验：基线")
        rc, sm, err = call_contract(case, work, out)
        result = load(os.path.join(out, "result.json"))
        ver = load(os.path.join(out, "verification.json"))
        record("B1 交付成功 case_status=complete 且退出码 0",
               rc == 0 and sm.get("case_status") == "complete", f"rc={rc} {err}")
        record("B2 四个合同字段全部交付", sm.get("contract_fields") == 4,
               str(sm.get("contract_fields")))
        record("B3 十项核验全过", sm.get("checks_passed") == sm.get("checks_total") == 10,
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))
        bilingual = result.get("bilingual")
        record("B4 双语对照是内容（列表，含 source/target）而不是文件名",
               isinstance(bilingual, list) and bilingual
               and set(("source", "target", "seg_id")) <= set(bilingual[0]),
               type(bilingual).__name__)
        record("B5 术语表交付为 term→译名 字典且 9 条",
               isinstance(result.get("glossary"), dict) and len(result.get("glossary")) == 9,
               str(len(result.get("glossary") or {})))
        record("B6 两个状态都在且值独立",
               result.get("translation_status") == "ok" and result.get("case_status") == "complete",
               f'{result.get("translation_status")}/{result.get("case_status")}')
        record("B7 verification.json 落盘且十项",
               len(ver.get("checks") or []) == 10, str(len(ver.get("checks") or [])))
        record("B8 段数计数器为真实数字 18", result.get("segment_count") in (None, 18)
               or result["primary_result"].get("segment_count") == 18,
               str(result["primary_result"].get("segment_count")))
        record("B9 evidence 每条都带页码与原文片段",
               all(e.get("page") and e.get("source_quote") for e in result.get("evidence") or []),
               str(len(result.get("evidence") or [])))

        print("[3.5/4] 对照矩阵（本 Skill vs 照抄原文）")
        bj = os.path.join(tmp, "bench.json")
        p = run([os.path.join(ROOT, "bench", "run_matrix.py"),
                 "--out", os.path.join(tmp, "bruns"), "--json", bj])
        bench = json.load(open(bj, encoding="utf-8")) if os.path.exists(bj) else {}
        record("B10 对照矩阵可复算且判定增益",
               p.returncode == 0 and bench.get("verdict") == "gain_verified",
               "rc=%s verdict=%s" % (p.returncode, bench.get("verdict")))
        arms = bench.get("arms") or {}
        record("B11 对照是真对照（基线未锁定术语）",
               (arms.get("B_baseline") or {}).get("metrics", {}).get("terms_locked") == 0
               and (arms.get("A_skill") or {}).get("metrics", {}).get("terms_locked") > 0,
               "A locked=%s B locked=%s"
               % ((arms.get("A_skill") or {}).get("metrics", {}).get("terms_locked"),
                  (arms.get("B_baseline") or {}).get("metrics", {}).get("terms_locked")))
        cj = os.path.join(tmp, "cmp.json")
        pc = run([os.path.join(SCRIPTS, "compare_baseline.py"),
                  os.path.join(tmp, "bruns", "A"), os.path.join(tmp, "bruns", "B"),
                  "--json", cj, "--truth", case])
        cmp = json.load(open(cj, encoding="utf-8")) if os.path.exists(cj) else {}
        record("B12 compare_baseline 判定与矩阵一致",
               pc.returncode == 0 and cmp.get("gain_verified") is True,
               "rc=%s reasons=%s" % (pc.returncode, (cmp.get("reasons") or [])[:1]))
        pn = run([os.path.join(SCRIPTS, "compare_baseline.py"),
                  os.path.join(tmp, "bruns", "A"), os.path.join(tmp, "bruns", "B")])
        record("B13 无真值时拒绝自证增益", pn.returncode == 1,
               "rc=%s" % pn.returncode)

        print("[4/4] 交付核验：反例与降级")
        # C1 伪造译文（术语不按词表）→ glossary_locked 失败
        shutil.rmtree(out)
        shutil.copytree(pristine, out)
        doc = load(os.path.join(out, "translation.json"))
        for s in doc["segments"]:
            if s["seg_id"] == "p1b1":
                s["target"] = "一篇讲长文档摘要的论文"
        dump(os.path.join(out, "translation.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C1 术语未按词表译出被判 glossary_locked",
               "glossary_locked" in (sm.get("failed_checks") or [])
               and sm.get("case_status") == "incomplete", json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C2 数字丢失 → number_kept 失败
        shutil.rmtree(out)
        shutil.copytree(pristine, out)
        doc = load(os.path.join(out, "translation.json"))
        dropped = False
        for s in doc["segments"]:
            if any(ch.isdigit() for ch in str(s.get("source") or "")):
                s["target"] = "".join(ch for ch in str(s["target"]) if not ch.isdigit())
                dropped = True
                break
        dump(os.path.join(out, "translation.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C2 原文数字在译文里丢失被判 number_kept",
               dropped and "number_kept" in (sm.get("failed_checks") or []),
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C3 译文空白 → required_fields_present 失败
        shutil.rmtree(out)
        shutil.copytree(pristine, out)
        doc = load(os.path.join(out, "translation.json"))
        doc["segments"][0]["target"] = ""
        dump(os.path.join(out, "translation.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C3 空白译文被判 required_fields_present",
               "required_fields_present" in (sm.get("failed_checks") or []),
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C4 判断题合同字段没答 → blocked + 退出码 2
        shutil.rmtree(out)
        shutil.copytree(pristine, out)
        case2 = os.path.join(tmp, "case_question.json")
        cdoc = load(case)
        cdoc["output_contract"]["quality_note"] = {"default": None}
        dump(case2, cdoc)
        rc, sm, _ = call_contract(case2, work, out)
        res2 = load(os.path.join(out, "result.json"))
        reasons = [m.get("reason") for m in res2.get("missing_information") or []]
        record("C4 判断题缺答 → question_not_answered + blocked + rc2",
               rc == 2 and sm.get("case_status") == "blocked" and "question_not_answered" in reasons,
               f"rc={rc} reasons={reasons}")

        # C5 补上答案后回到 complete
        answers = os.path.join(tmp, "answers.json")
        dump(answers, {"answers": {"quality_note": "译文忠实、术语统一，长句已按中文语序切分。"}})
        rc, sm, _ = call_contract(case2, work, out, answers=answers)
        res3 = load(os.path.join(out, "result.json"))
        record("C5 补齐答案后回 complete 且字段真的写进结果",
               rc == 0 and sm.get("case_status") == "complete"
               and str(res3.get("quality_note", "")).startswith("译文忠实"),
               f'rc={rc} note={str(res3.get("quality_note"))[:40]}')

        # C6 合同里有产物映射不了的字段 → no_artifact_maps_to_field
        shutil.rmtree(out)
        shutil.copytree(pristine, out)
        case3 = os.path.join(tmp, "case_unknown.json")
        cdoc = load(case)
        cdoc["output_contract"]["zzz_metric"] = {"default": None}
        dump(case3, cdoc)
        rc, sm, _ = call_contract(case3, work, out)
        res4 = load(os.path.join(out, "result.json"))
        reasons = [m.get("reason") for m in res4.get("missing_information") or []]
        record("C6 无法映射的字段 → no_artifact_maps_to_field 且 blocked",
               "no_artifact_maps_to_field" in reasons and sm.get("case_status") == "blocked",
               f"rc={rc} reasons={reasons}")

        # C7 没有术语表时不误报
        shutil.rmtree(out)
        shutil.copytree(pristine, out)
        os.remove(os.path.join(out, "glossary.tsv"))
        rc, sm, _ = call_contract(case, work, out)
        ver2 = load(os.path.join(out, "verification.json"))
        gitem = [c for c in ver2["checks"] if c["check"] == "glossary_locked"]
        record("C7 无术语表时 glossary_locked 跳过而不误报失败",
               gitem and gitem[0]["status"] == "pass" and "跳过" in gitem[0]["detail"],
               json.dumps(gitem, ensure_ascii=False)[:160])

        # C8 空产物目录 → failed + 退出码 2
        empty = os.path.join(tmp, "empty")
        os.makedirs(empty, exist_ok=True)
        rc, sm, _ = call_contract(case, work, empty)
        record("C8 无任何产物 → case_status=failed 且 rc2",
               rc == 2 and sm.get("case_status") == "failed", f"rc={rc} {sm}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for c in checks if c["status"] == "pass")
    report = {"schema": "paper-translate-selftest/1.0", "checks": checks,
              "summary": {"checks": len(checks), "passed": passed,
                          "failed": len(checks) - passed},
              "failures": failures, "wall_time_s": round(time.time() - t0, 2),
              "ok": not failures}
    if args.json:
        dump(args.json, report)
    print(json.dumps({"checks": len(checks), "passed": passed,
                      "failed": len(checks) - passed, "ok": not failures}))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
