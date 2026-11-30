#!/usr/bin/env python3
"""r15 交付层自检：真跑 kg_prep → kg_assemble → answer_contract，
再逐条制造故障，确认交付核验真的会报错，而不是永远说 ok。

跑法：python scripts/selftest.py [--json report.json]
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


def run(args):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run([PY] + args, capture_output=True, text=True,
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
    summary = {}
    for cand in reversed((proc.stdout or "").strip().splitlines()):
        if cand.startswith("{"):
            try:
                summary = json.loads(cand)
            except json.JSONDecodeError:
                summary = {}
            break
    return proc.returncode, summary, (proc.stderr or "")[-400:]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    args, _unknown = ap.parse_known_args(argv)
    t0 = time.time()

    tmp = tempfile.mkdtemp(prefix="r15-selftest-")
    try:
        corpus = os.path.join(tmp, "corpus")
        work = os.path.join(tmp, "work")
        out = os.path.join(tmp, "out")
        os.makedirs(corpus, exist_ok=True)

        print("[1/4] 现场生成两篇样例材料与抽取")
        p = run([os.path.join(EXAMPLES, "make_sample_corpus.py"), corpus])
        case = os.path.join(corpus, "case.json")
        record("A0 生成样例语料与 case.json", p.returncode == 0 and os.path.exists(case),
               (p.stderr or "")[-200:])
        p = run([os.path.join(SCRIPTS, "kg_prep.py"), "--case", case, "--out", work])
        prep = json.loads((p.stdout or "{}").strip().splitlines()[-1]) if p.stdout.strip() else {}
        record("A1 抽取两篇论文且切出 26 段",
               prep.get("papers") == 2 and prep.get("paragraphs") == 26,
               json.dumps(prep, ensure_ascii=False)[:200])

        print("[2/4] 装配图谱与查询")
        p = run([os.path.join(SCRIPTS, "kg_assemble.py"), "--case", case, "--work", work,
                 "--entities", os.path.join(EXAMPLES, "example_entities.json"),
                 "--relations", os.path.join(EXAMPLES, "example_relations.json"),
                 "--merges", os.path.join(EXAMPLES, "example_merges.json"),
                 "--queries", os.path.join(EXAMPLES, "example_queries.json"),
                 "--out", out])
        asm = json.loads((p.stdout or "{}").strip().splitlines()[-1]) if p.stdout.strip() else {}
        record("A2 装配 status=ok（19 节点 / 9 关系 / 7 查询）",
               asm.get("status") == "ok" and asm.get("nodes") == 19
               and asm.get("edges") == 9 and asm.get("queries") == 7,
               json.dumps(asm, ensure_ascii=False)[:240])
        pristine = os.path.join(tmp, "pristine")
        shutil.copytree(out, pristine)

        print("[3/4] 交付核验：基线")
        rc, sm, err = call_contract(case, work, out)
        result = load(os.path.join(out, "result.json"))
        ver = load(os.path.join(out, "verification.json"))
        record("B1 交付成功 case_status=complete 且退出码 0",
               rc == 0 and sm.get("case_status") == "complete", f"rc={rc} {err}")
        record("B2 五个合同字段全部交付", sm.get("contract_fields") == 5,
               str(sm.get("contract_fields")))
        record("B3 十项核验全过", sm.get("checks_passed") == sm.get("checks_total") == 10,
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))
        g = result.get("graph")
        record("B4 graph 交付的是图内容（nodes/edges 列表）而不是文件名",
               isinstance(g, dict) and isinstance(g.get("nodes"), list)
               and isinstance(g.get("edges"), list) and len(g["nodes"]) == 19,
               type(g).__name__)
        record("B5 entities / relations 交付为列表且条数正确",
               isinstance(result.get("entities"), list) and len(result["entities"]) == 19
               and isinstance(result.get("relations"), list) and len(result["relations"]) == 9,
               f'{len(result.get("entities") or [])}/{len(result.get("relations") or [])}')
        record("B6 queries 交付为带答案的查询结果列表",
               isinstance(result.get("queries"), list) and len(result["queries"]) == 7
               and all(q.get("rows") or q.get("answer") for q in result["queries"]),
               str(len(result.get("queries") or [])))
        record("B7 两个状态都在且值独立",
               result.get("graph_status") == "ok" and result.get("case_status") == "complete",
               f'{result.get("graph_status")}/{result.get("case_status")}')
        record("B8 verification.json 落盘且十项",
               len(ver.get("checks") or []) == 10, str(len(ver.get("checks") or [])))
        record("B9 evidence 每条都带 source_id/paragraph_id/quote",
               all(e.get("source_id") and e.get("paragraph_id") and e.get("quote")
                   for e in result.get("evidence") or []),
               str(len(result.get("evidence") or [])))

        print("[4/4] 交付核验：反例与降级")

        def reset():
            shutil.rmtree(out, ignore_errors=True)
            shutil.copytree(pristine, out)

        # C1 词表外关系
        reset()
        doc = load(os.path.join(out, "graph.json"))
        doc["edges"][0]["relation"] = "uses_something_new"
        dump(os.path.join(out, "graph.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C1 词表外关系被判 relations_in_vocab",
               "relations_in_vocab" in (sm.get("failed_checks") or []),
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C2 关系没有证据
        reset()
        doc = load(os.path.join(out, "graph.json"))
        doc["edges"][0]["evidence"] = []
        dump(os.path.join(out, "graph.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C2 关系缺证据被判 edge_evidence_bound",
               "edge_evidence_bound" in (sm.get("failed_checks") or []),
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C3 伪造证据引文
        reset()
        doc = load(os.path.join(out, "graph.json"))
        doc["edges"][1]["evidence"][0]["quote"] = "This sentence never appears in either paper."
        dump(os.path.join(out, "graph.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        ver2 = load(os.path.join(out, "verification.json"))
        qitem = [c for c in ver2["checks"] if c["check"] == "evidence_quote_verbatim"]
        record("C3 伪造引文被判 evidence_quote_verbatim",
               qitem and qitem[0]["status"] == "fail"
               and any(u.get("why") == "quote_not_in_material" for u in qitem[0].get("unverified") or []),
               json.dumps(qitem, ensure_ascii=False)[:200])

        # C4 节点缺 label
        reset()
        doc = load(os.path.join(out, "graph.json"))
        doc["nodes"][0]["label"] = ""
        dump(os.path.join(out, "graph.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C4 节点缺 label 被判 node_fields_complete",
               "node_fields_complete" in (sm.get("failed_checks") or []),
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C5 查询没有结果
        reset()
        doc = load(os.path.join(out, "query_results.json"))
        for q in doc["results"]:
            q["rows"] = []
            q.pop("answer", None)
        dump(os.path.join(out, "query_results.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C5 查询无结果被判 queries_answered",
               "queries_answered" in (sm.get("failed_checks") or []),
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C6 合并候选未裁决
        reset()
        doc = load(os.path.join(out, "check.json"))
        doc["merge_decisions"]["unaddressed"] = 2
        dump(os.path.join(out, "check.json"), doc)
        rc, sm, _ = call_contract(case, work, out)
        record("C6 合并候选未处理被判 merges_resolved",
               "merges_resolved" in (sm.get("failed_checks") or []),
               json.dumps(sm.get("failed_checks"), ensure_ascii=False))

        # C7 判断题合同字段没答 → blocked + 退出码 2
        reset()
        case2 = os.path.join(tmp, "case_question.json")
        cdoc = load(case)
        cdoc["output_contract"]["graph_quality_note"] = {"type": "text", "default": None}
        dump(case2, cdoc)
        rc, sm, _ = call_contract(case2, work, out)
        res2 = load(os.path.join(out, "result.json"))
        reasons = [m.get("reason") for m in res2.get("missing_information") or []]
        record("C7 判断题缺答 → question_not_answered + blocked + rc2",
               rc == 2 and sm.get("case_status") == "blocked" and "question_not_answered" in reasons,
               f"rc={rc} reasons={reasons}")

        # C8 补上答案后回 complete
        answers = os.path.join(tmp, "answers.json")
        dump(answers, {"answers": {"graph_quality_note": "两篇材料的同名指标条件不同，已按 keep_separate 保留来源。"}})
        rc, sm, _ = call_contract(case2, work, out, answers=answers)
        res3 = load(os.path.join(out, "result.json"))
        record("C8 补齐答案后回 complete 且字段真的写进结果",
               rc == 0 and sm.get("case_status") == "complete"
               and str(res3.get("graph_quality_note", "")).startswith("两篇材料"),
               f'rc={rc} note={str(res3.get("graph_quality_note"))[:40]}')

        # C9 合同里有产物映射不了的字段
        reset()
        case3 = os.path.join(tmp, "case_unknown.json")
        cdoc = load(case)
        cdoc["output_contract"]["zzz_metric"] = {"type": "number", "default": None}
        dump(case3, cdoc)
        rc, sm, _ = call_contract(case3, work, out)
        res4 = load(os.path.join(out, "result.json"))
        reasons = [m.get("reason") for m in res4.get("missing_information") or []]
        record("C9 无法映射的字段 → no_artifact_maps_to_field 且 blocked",
               "no_artifact_maps_to_field" in reasons and sm.get("case_status") == "blocked",
               f"rc={rc} reasons={reasons}")

        # D 对照矩阵：本 Skill vs「抽完就交」基线
        bdir = os.path.join(tmp, "bench")
        os.makedirs(bdir, exist_ok=True)
        bjson = os.path.join(bdir, "result.json")
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "bench", "run_matrix.py"),
             "--out", os.path.join(bdir, "runs"), "--json", bjson],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        bench = load(bjson) or {}
        record("D1 对照矩阵可复算且判定增益",
               proc.returncode == 0 and bench.get("verdict") == "gain_verified",
               f"rc={proc.returncode} verdict={bench.get('verdict')}")
        arms = bench.get("arms") or {}
        am = (arms.get("A_skill") or {}).get("metrics") or {}
        bm = (arms.get("B_baseline") or {}).get("metrics") or {}
        record("D2 对照是真对照（基线词表命中与引文回查均为 0）",
               bm.get("relation_vocab_rate") == 0.0
               and bm.get("evidence_verified_rate") == 0.0
               and am.get("relation_vocab_rate") == 1.0
               and am.get("evidence_verified_rate") == 1.0,
               f"A vocab={am.get('relation_vocab_rate')} B vocab={bm.get('relation_vocab_rate')} "
               f"B ev={bm.get('evidence_verified_rate')}")
        record("D3 条数不是主指标（基线条数并不更少）",
               (bm.get("relation_count") or 0) >= (am.get("relation_count") or 0),
               f"A rel={am.get('relation_count')} B rel={bm.get('relation_count')}")
        cjson = os.path.join(bdir, "compare.json")
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "compare_baseline.py"),
             os.path.join(bdir, "runs", "A"), os.path.join(bdir, "runs", "B"),
             "--json", cjson, "--truth", os.path.join(ROOT, "examples", "example_case.json")],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        cmp_doc = load(cjson) or {}
        record("D4 compare_baseline 判定与矩阵一致",
               proc.returncode == 0 and cmp_doc.get("gain_verified") is True,
               f"rc={proc.returncode}")
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "compare_baseline.py"),
             os.path.join(bdir, "runs", "A"), os.path.join(bdir, "runs", "B")],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        record("D5 无真值时拒绝自证增益", proc.returncode == 1,
               f"rc={proc.returncode}")

        # C10 空产物目录 → failed + 退出码 2
        empty = os.path.join(tmp, "empty")
        os.makedirs(empty, exist_ok=True)
        rc, sm, _ = call_contract(case, work, empty)
        record("C10 无任何产物 → case_status=failed 且 rc2",
               rc == 2 and sm.get("case_status") in ("failed",), f"rc={rc} {sm}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for c in checks if c["status"] == "pass")
    report = {"schema": "literature-kg-selftest/1.0", "checks": checks,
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
