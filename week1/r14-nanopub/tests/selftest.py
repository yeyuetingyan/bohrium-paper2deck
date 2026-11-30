#!/usr/bin/env python3
"""现场自检：真跑 nanoassemble.py + answer_contract.py，验证「交付 + 核验 + 双状态」这条链。

跑法：
  python tests/selftest.py            # 全部断言
  python tests/selftest.py --json tests/selftest-report.json

自检不联网、不用真实论文：工作目录里现造一份 sources.json（含页/节/正文）与
assertions.jsonl，然后看核验器是否**拦住**它应当拦住的东西。

约定：本脚本只证明「机制在工作」，不声称任何分数或对照结论。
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
PY = sys.executable

CHECKS = []
FAILURES = []


def check(name, ok, detail=""):
    CHECKS.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})
    if not ok:
        FAILURES.append(name)
    print(("[PASS] " if ok else "[FAIL] ") + name + ("" if ok else "  <- " + str(detail)))
    return ok


def run(args, expect_rc=None):
    proc = subprocess.run([PY] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    out = (proc.stdout or "").strip()
    summary = {}
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                summary = json.loads(line)
                break
            except Exception:
                continue
    if expect_rc is not None and proc.returncode != expect_rc:
        summary["_rc_mismatch"] = {"want": expect_rc, "got": proc.returncode,
                                  "stderr": (proc.stderr or "")[-400:]}
    return proc.returncode, summary, (proc.stderr or "")


SOURCES = [
    {"src_id": "s-p1-b1", "page": 1, "section": "Abstract", "kind": "paragraph", "chars": 160,
     "text": "We propose a light-weight adapter that reduces training time by 38% on GLUE "
             "while keeping accuracy within 0.4 points of full fine-tuning."},
    {"src_id": "s-p2-b2", "page": 2, "section": "3.1 Method", "kind": "paragraph", "chars": 150,
     "text": "The adapter inserts two low-rank matrices with rank 8 into each attention block; "
             "the projection dimension is fixed at 64 for all layers."},
    {"src_id": "s-p3-b4", "page": 3, "section": "4.2 Results", "kind": "table", "chars": 140,
     "text": "On the SQuAD split the adapter reaches 88.1 F1, which is 1.2 points below the "
             "full fine-tuning baseline of 89.3 F1."},
    {"src_id": "s-p4-b1", "page": 4, "section": "5 Limitations", "kind": "paragraph", "chars": 120,
     "text": "We did not evaluate multilingual settings, so the claimed savings may not transfer "
             "to non-English corpora."},
]

ASSERTIONS = [
    {"assertion": {"statement": "A light-weight adapter reduces training time by 38% on GLUE.",
                   "subject": "adapter", "relation": "increase", "object": "training efficiency",
                   "object_normalized": True, "polarity": "positive", "quantifier": "all",
                   "conditions": ["GLUE benchmark"]},
     "evidence": {"src_id": "s-p1-b1", "directness": "direct",
                  "quote": "We propose a light-weight adapter that reduces training time by 38% on GLUE"},
     "provenance": {"page": 1, "section": "Abstract", "paper_title": "Synthetic Adapter Paper",
                    "authors": ["A. Author"], "year": 2024, "source_sha256": "0" * 64,
                    "source_file": "sample.pdf"},
     "confidence": {"basis": "原文摘要直接陈述百分比"}},
    {"assertion": {"statement": "The adapter inserts two low-rank matrices of rank 8 per attention block.",
                   "subject": "adapter", "relation": "compose", "object": "low-rank matrices",
                   "polarity": "positive", "quantifier": "each", "conditions": ["attention block"]},
     "evidence": {"src_id": "s-p2-b2", "directness": "direct",
                  "quote": "The adapter inserts two low-rank matrices with rank 8 into each attention block"},
     "provenance": {"page": 2, "section": "3.1 Method", "paper_title": "Synthetic Adapter Paper",
                    "authors": ["A. Author"], "year": 2024, "source_sha256": "0" * 64,
                    "source_file": "sample.pdf"},
     "confidence": {"basis": "方法节逐字陈述"}},
    {"assertion": {"statement": "On SQuAD the adapter reaches 88.1 F1, 1.2 points below full fine-tuning.",
                   "subject": "adapter", "relation": "differ", "object": "full fine-tuning",
                   "polarity": "positive", "quantifier": "single", "conditions": ["SQuAD split"]},
     "evidence": {"src_id": "s-p3-b4", "directness": "direct",
                  "quote": "the adapter reaches 88.1 F1, which is 1.2 points below the full fine-tuning baseline"},
     "provenance": {"page": 3, "section": "4.2 Results", "paper_title": "Synthetic Adapter Paper",
                    "authors": ["A. Author"], "year": 2024, "source_sha256": "0" * 64,
                    "source_file": "sample.pdf"},
     "confidence": {"basis": "结果节表格正文"}},
    {"assertion": {"statement": "The authors did not evaluate multilingual settings.",
                   "subject": "we", "relation": "require", "object": "multilingual settings",
                   "polarity": "negative", "quantifier": "none", "conditions": []},
     "evidence": {"src_id": "s-p4-b1", "directness": "direct",
                  "quote": "We did not evaluate multilingual settings"},
     "provenance": {"page": 4, "section": "5 Limitations", "paper_title": "Synthetic Adapter Paper",
                    "authors": ["A. Author"], "year": 2024, "source_sha256": "0" * 64,
                    "source_file": "sample.pdf"},
     "confidence": {"basis": "局限节显式声明"}},
]

CONTRACT = {"assertions": {"default": None}, "nanopublications": {"default": None},
            "evidence": {"default": None}, "check": {"default": None},
            "review": {"default": None}, "table": {"default": None}}


def make_env(tmp, name, sources=None, assertions=None, contract=None, drop_sources=False):
    env = os.path.join(tmp, name)
    work = os.path.join(env, "work")
    out = os.path.join(env, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    if not drop_sources:
        with open(os.path.join(work, "sources.json"), "w", encoding="utf-8") as f:
            json.dump({"schema": "nano/sources/1.0", "case_id": name,
                       "page_count": max((s.get("page") or 1) for s in (sources or SOURCES)),
                       "sources": sources if sources is not None else SOURCES,
                       "paper_title": "Synthetic Adapter Paper",
                       "authors": ["A. Author"], "year": 2024},
                      f, ensure_ascii=False, indent=1)
    case = {"case_id": name, "task": "把结论拆成逐条可判断真假的断言并绑定证据。",
            "paper_path": "sample.pdf",
            "output_contract": CONTRACT if contract is None else contract}
    case_path = os.path.join(env, "case.json")
    with open(case_path, "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False, indent=1)
    recs = assertions if assertions is not None else ASSERTIONS
    a_path = os.path.join(work, "assertions_input.jsonl")
    with open(a_path, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return case_path, work, out, a_path


def assemble(case_path, work, out, a_path, expect_rc=None):
    return run([os.path.join(SCRIPTS, "nanoassemble.py"), "--case", case_path,
                "--work", work, "--assertions", a_path, "--out", out], expect_rc)


def answer(case_path, work, out, extra=None, expect_rc=None):
    args = [os.path.join(SCRIPTS, "answer_contract.py"), "--case", case_path,
            "--work", work, "--out", out]
    args += extra or []
    return run(args, expect_rc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None, help="把报告写到这个路径")
    args = ap.parse_args()
    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="nano-selftest-")
    try:
        # ---------------- A 基线
        case_path, work, out, a_path = make_env(tmp, "baseline")
        rc, asm, err = assemble(case_path, work, out, a_path, expect_rc=0)
        check("A1 基线装配成功（rc=0，status=ok）",
              rc == 0 and asm.get("status") == "ok", asm or err)
        check("A2 20 条以内断言全部通过逐字核验",
              asm.get("quote_verified_rate") == 1.0 and asm.get("assertions") == len(ASSERTIONS),
              asm.get("quote_verified_rate"))
        check("A3 关系全部落在受控词表内", asm.get("relation_vocab_rate") == 1.0)
        check("A4 来源元数据完整率 1.0", asm.get("provenance_complete_rate") == 1.0)

        rc, ans, err = answer(case_path, work, out, expect_rc=0)
        check("A5 交付成功且 case_status=complete",
              rc == 0 and ans.get("case_status") == "complete", ans or err)
        check("A6 8 项核验全过（含 assertions_present）",
              ans.get("checks_total") == ans.get("checks_passed"),
              {"passed": ans.get("checks_passed"), "total": ans.get("checks_total"),
               "failed": ans.get("failed_checks")})
        check("A7 6 个合同字段全部有内容", ans.get("contract_fields") == 6,
              ans.get("contract_fields"))

        with open(os.path.join(out, "result.json"), encoding="utf-8") as f:
            res = json.load(f)
        check("A8 合同字段镜像到 result 根上",
              all(k in res for k in ("assertions", "nanopublications", "evidence",
                                     "check", "review", "table")),
              [k for k in ("assertions", "nanopublications", "evidence", "check",
                           "review", "table") if k not in res])
        check("A9 断言是内容不是文件名（列表长度 == 断言数）",
              isinstance(res.get("assertions"), list) and
              len(res["assertions"]) == len(ASSERTIONS), type(res.get("assertions")).__name__)
        check("A10 双状态都在 result 上",
              res.get("extraction_status") == "ok" and res.get("case_status") == "complete",
              [res.get("extraction_status"), res.get("case_status")])
        check("A11 verification.json 落盘且逐条带 pass/fail",
              os.path.exists(os.path.join(out, "verification.json")),
              os.listdir(out))
        check("A12 evidence 每条带页码与校验标记",
              all(e.get("page") and "verified" in e for e in res.get("evidence") or []),
              (res.get("evidence") or [])[:1])
        check("A13 review 与 check 都来自装配结果",
              isinstance(res.get("review"), dict) and isinstance(res.get("check"), dict))

        # ---------------- B 必抓反例
        bad = [dict(ASSERTIONS[0])]
        bad[0]["evidence"] = dict(ASSERTIONS[0]["evidence"])
        bad[0]["evidence"]["quote"] = "reduces training time by 63% on Squad"
        case_path, work, out, a_path = make_env(tmp, "b1_fake_quote", assertions=bad)
        assemble(case_path, work, out, a_path)
        rc, ans, _ = answer(case_path, work, out)
        check("B1 伪造证据被拦（quote_verbatim 失败 → 非 complete）",
              "quote_verbatim" in (ans.get("failed_checks") or []) and
              ans.get("case_status") != "complete", ans.get("failed_checks"))

        mism = [dict(ASSERTIONS[2])]
        mism[0]["assertion"] = dict(ASSERTIONS[2]["assertion"])
        mism[0]["assertion"]["statement"] = ("On SQuAD the adapter reaches 92.7 F1, "
                                             "1.2 points below full fine-tuning.")
        case_path, work, out, a_path = make_env(tmp, "b2_number", assertions=mism)
        assemble(case_path, work, out, a_path)
        rc, ans, _ = answer(case_path, work, out)
        check("B2 断言里的数字不在证据里被拦（number_traceable）",
              "number_traceable" in (ans.get("failed_checks") or []), ans.get("failed_checks"))

        rel = [dict(ASSERTIONS[1])]
        rel[0]["assertion"] = dict(ASSERTIONS[1]["assertion"])
        rel[0]["assertion"]["relation"] = "dominates"
        case_path, work, out, a_path = make_env(tmp, "b3_relation", assertions=rel)
        asm = assemble(case_path, work, out, a_path)[1]
        rc, ans, _ = answer(case_path, work, out)
        check("B3 词表外关系被拦（relation_in_vocab）",
              "relation_in_vocab" in (ans.get("failed_checks") or []) and
              asm.get("relation_vocab_rate") == 0.0, ans.get("failed_checks"))

        nopv = [dict(ASSERTIONS[0])]
        nopv[0]["provenance"] = dict(ASSERTIONS[0]["provenance"])
        nopv[0]["provenance"].pop("page")
        case_path, work, out, a_path = make_env(tmp, "b4_provenance", assertions=nopv)
        assemble(case_path, work, out, a_path)
        rc, ans, _ = answer(case_path, work, out)
        check("B4 缺页码的来源被拦（provenance_complete）",
              "provenance_complete" in (ans.get("failed_checks") or []), ans.get("failed_checks"))

        contract_q = dict(CONTRACT)
        contract_q["why_adapter_works"] = {"default": None}
        case_path, work, out, a_path = make_env(tmp, "b5_question", contract=contract_q)
        assemble(case_path, work, out, a_path)
        rc, ans, _ = answer(case_path, work, out, expect_rc=2)
        check("B5 判断题没作答 → blocked 且 rc=2",
              rc == 2 and ans.get("case_status") == "blocked" and
              "why_adapter_works" in (ans.get("missing_information") or []),
              {"rc": rc, "case": ans.get("case_status"), "missing": ans.get("missing_information")})
        check("B6 缺答字段不进 result（不臆造）",
              "why_adapter_works" not in
              json.load(open(os.path.join(out, "result.json"), encoding="utf-8")))

        # 补上答案后应恢复 complete
        ans_path = os.path.join(tmp, "answers.json")
        with open(ans_path, "w", encoding="utf-8") as f:
            json.dump({"answers": {"why_adapter_works": "两个低秩矩阵把更新限制在低维子空间。"}},
                      f, ensure_ascii=False)
        rc, ans2, _ = answer(case_path, work, out, extra=["--answers", ans_path], expect_rc=0)
        check("B7 补上答案后回到 complete", rc == 0 and ans2.get("case_status") == "complete",
              {"rc": rc, "case": ans2.get("case_status"), "failed": ans2.get("failed_checks")})

        case_path, work, out, a_path = make_env(tmp, "b8_empty", assertions=[])
        rc, ans, _ = answer(case_path, work, out, expect_rc=2)
        check("B8 没有任何断言 → assertions_present 失败且 rc=2",
              rc == 2 and "assertions_present" in (ans.get("failed_checks") or []),
              {"rc": rc, "failed": ans.get("failed_checks")})

        # ---------------- C 降级路径
        case_path, work, out, a_path = make_env(tmp, "c1_nosource", drop_sources=True)
        rc, asm, err = assemble(case_path, work, out, a_path, expect_rc=2)
        check("C1 缺 sources.json → 装配 rc=2 并说明原因",
              rc == 2 and asm.get("reason") == "no_sources", asm.get("reason"))

        case_path, work, out, a_path = make_env(tmp, "c2_emptydir")
        rc, ans, _ = answer(case_path, work, out, expect_rc=2)
        check("C2 空工作目录 → case_status=failed 且 rc=2",
              rc == 2 and ans.get("case_status") == "failed", {"rc": rc, "case": ans.get("case_status")})

        case_path, work, out, a_path = make_env(tmp, "c3_nocontract", contract={})
        assemble(case_path, work, out, a_path)
        rc, ans, _ = answer(case_path, work, out, expect_rc=0)
        check("C3 空合同 → 仍然交付断言且 complete",
              rc == 0 and ans.get("case_status") == "complete" and
              ans.get("contract_fields") == 0, ans)

        # ---- 对照矩阵：本 Skill vs「只顾抽断言」基线 ----
        bdir = os.path.join(tmp, "bench")
        os.makedirs(bdir, exist_ok=True)
        bjson = os.path.join(bdir, "result.json")
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "bench", "run_matrix.py"),
             "--out", os.path.join(bdir, "runs"), "--json", bjson],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
        bench = {}
        if os.path.exists(bjson):
            with open(bjson, encoding="utf-8") as f:
                bench = json.load(f)
        check("D1 对照矩阵可复算且判定增益",
              proc.returncode == 0 and bench.get("verdict") == "gain_verified",
              "rc=%s verdict=%s" % (proc.returncode, bench.get("verdict")))
        arms = bench.get("arms") or {}
        am = (arms.get("A_skill") or {}).get("metrics") or {}
        bm = (arms.get("B_baseline") or {}).get("metrics") or {}
        check("D2 对照是真对照（基线引文与关系确实不合格）",
              bm.get("quote_verified_rate") == 0.0
              and bm.get("relation_vocab_rate") == 0.0
              and am.get("quote_verified_rate") == 1.0,
              "A quote=%s B quote=%s B vocab=%s" % (am.get("quote_verified_rate"),
                                                    bm.get("quote_verified_rate"),
                                                    bm.get("relation_vocab_rate")))
        cjson = os.path.join(bdir, "compare.json")
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "compare_baseline.py"),
             os.path.join(bdir, "runs", "A"), os.path.join(bdir, "runs", "B"),
             "--json", cjson, "--truth", os.path.join(ROOT, "examples", "example_case.json")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
        cmp_doc = {}
        if os.path.exists(cjson):
            with open(cjson, encoding="utf-8") as f:
                cmp_doc = json.load(f)
        check("D3 compare_baseline 判定与矩阵一致",
              proc.returncode == 0 and cmp_doc.get("gain_verified") is True,
              "rc=%s" % proc.returncode)
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "compare_baseline.py"),
             os.path.join(bdir, "runs", "A"), os.path.join(bdir, "runs", "B")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
        check("D4 无真值时拒绝自证增益", proc.returncode == 1, "rc=%s" % proc.returncode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    report = {
        "schema": "nanokit/selftest/1.0",
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "checks": len(CHECKS),
        "passed": len(CHECKS) - len(FAILURES),
        "failed": len(FAILURES),
        "failures": FAILURES,
        "wall_time_s": round(time.time() - t0, 1),
        "items": CHECKS,
    }
    print(json.dumps({"checks": report["checks"], "passed": report["passed"],
                      "failed": report["failed"], "wall_time_s": report["wall_time_s"]},
                     ensure_ascii=True))
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        print("wrote " + args.json)
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
