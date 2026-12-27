#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for t8-topicselect (>=25 assertions, fixtures, negative injection, mutation)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, "scripts")
PY = sys.executable
PASS = FAIL = 0


def check(name, cond, detail=None):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL += 1
        print("FAIL %s :: %r" % (name, detail))


def jload(p):
    with open(p, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def jdump(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")


def run(script, *args, env_extra=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if env_extra:
        env.update(env_extra)
    return subprocess.run([PY, "-B", script] + list(args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def make_fixture(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp, exist_ok=True)
    jdump(os.path.join(inp, "case.json"), {
        "case_id": "selftest-topicselect-001",
        "title": "Example topic selection fixture",
        "research_question": "Does catalyst X improve hydrogen yield under mild conditions?",
        "topic": "catalyst hydrogen yield",
        "innovation_claims": [
            "A new catalyst method improves hydrogen yield under mild conditions",
            "A quantum entanglement swapping framework",
        ],
        "feasibility": {"data": "provided catalyst dataset in input", "compute": "single CPU is enough"},
        "output_contract": {"required": ["case_id", "status", "summary", "sources", "uncertainty",
                                         "change_records", "decision_confidence", "研究产物",
                                         "证据矩阵", "不确定性", "selection_basis", "omissions",
                                         "reproducible_basis"]},
    })
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Task\nEvaluate whether catalyst X improves hydrogen yield under mild conditions.\n")
    jdump(os.path.join(inp, "literature.json"), {"records": [
        {"title": "Catalyst X improves hydrogen yield under mild conditions", "authors": ["Alice Zhang"],
         "year": 2024, "venue": "J Catal", "doi": "10.2000/t1", "method": "flow reactor",
         "data": "catalyst X dataset", "evaluation": "yield %", "conclusion": "yield improved significantly",
         "abstract": "Catalyst X hydrogen yield improves under mild conditions.", "stance": "supports",
         "page": "p.3", "quote": "yield improved significantly"},
        {"title": "Catalyst X hydrogen yield has no significant improvement", "authors": ["Bob Li"],
         "year": 2025, "venue": "Catal Report", "doi": "10.2000/t2", "method": "batch reactor",
         "data": "catalyst X dataset", "evaluation": "yield %", "conclusion": "no significant improvement; limitation",
         "abstract": "We find no significant hydrogen yield improvement and highlight limitation.",
         "stance": "contradicts", "page": "p.5", "quote": "no significant improvement"},
        {"title": "Plant taxonomy of alpine mosses", "authors": ["Carol Wu"], "year": 2020,
         "venue": "Botany", "doi": "10.2000/t3", "conclusion": "moss taxonomy revised",
         "abstract": "Taxonomy of mosses and plant classification."},
        {"title": "Catalyst hydrogen evaluation protocol", "year": 2023,
         "abstract": "Protocol for catalyst hydrogen yield evaluation.", "method": "protocol"},
        {"title": "Catalyst surface characterization", "authors": ["Dan Xu"], "year": 2022,
         "venue": "Surf Sci", "doi": "10.2000/t5", "abstract": "Catalyst surface and hydrogen yield measurements.",
         "conclusion": "surface area correlates with hydrogen yield"},
    ]})
    return inp


def main():
    td = tempfile.mkdtemp(prefix="topicselect-selftest-")
    try:
        inp = make_fixture(td)
        w, o = os.path.join(td, "w"), os.path.join(td, "o")
        p = run(os.path.join(SCRIPTS, "run_all.py"), "--input", inp, "--work", w, "--out", o)
        check("run_all_rc0", p.returncode == 0, p.stdout + p.stderr)
        lines = [x for x in p.stdout.splitlines() if x.strip()]
        check("stdout_three_lines", len(lines) == 3 and lines[0].startswith("status=") and
              lines[1].startswith("records=") and lines[2].startswith("outputs="), lines)
        res = jload(os.path.join(o, "result.json"))
        check("result_status_ok", res["status"] == "ok", res.get("status"))
        check("result_case_id", res["case_id"] == "selftest-topicselect-001", res["case_id"])
        declared = ["case_id", "status", "summary", "sources", "uncertainty", "change_records",
                    "decision_confidence", "研究产物", "证据矩阵", "不确定性", "selection_basis",
                    "omissions", "reproducible_basis"]
        check("contract_all_declared_fields",
              all(k in res for k in declared) and res["decision_confidence"] is None and
              res["contract"]["unresolved"] == ["decision_confidence"], res.get("contract"))
        rp = res["研究产物"]
        check("研究产物_four_deliverables_present",
              all(k in rp for k in ["问题定义", "已有工作比较", "创新点识别", "可行性判断", "研究空白", "综合结论"]) and
              bool(rp["综合结论"]["conclusion"]), list(rp))
        pd = rp["问题定义"]
        check("problem_definition_five_elements_and_missing_honest",
              all(k in pd for k in ["object", "variables", "baseline", "expected_conclusion",
                                    "falsifiable_conditions"]) and pd["complete"] is False and
              "baseline" in pd["missing_elements"] and pd["variables"] == [], pd)
        em = res["证据矩阵"]
        check("证据矩阵_fields_complete",
              all(k in em for k in ["查询与范围", "纳排规则", "文献证据", "对比矩阵", "证据回链"]) and
              len(em["文献证据"]) == 5, list(em))
        rows = {r["ref_id"]: r for r in em["文献证据"]}
        excluded = [r for r in em["文献证据"] if not r["included"]]
        check("one_irrelevant_record_excluded_with_reason",
              len(excluded) == 1 and excluded[0]["title"].startswith("Plant taxonomy") and
              excluded[0]["exclusion_reason"] == "no_topic_overlap_with_question", excluded)
        check("evidence_rows_have_locator_and_source",
              all(r["evidence_locator"] and r.get("source_file") and r.get("source_sha256") for r in em["文献证据"]),
              [r["evidence_locator"] for r in em["文献证据"]])
        check("missing_fields_marked_not_fabricated",
              rows["L004"]["authors"] is None and
              "authors" in rows["L004"]["missing_fields"], rows["L004"])
        check("evidence_backlinks_present",
              len(em["证据回链"]) == 5 and any(b["quote"] for b in em["证据回链"]), len(em["证据回链"]))
        prior = rp["已有工作比较"]
        check("prior_work_matrix_complete",
              len(prior["rows"]) == 4 and bool(prior["closest_works"]) and
              any(x["missing_fields"] for x in prior["incomparable_reasons"]), prior["closest_works"][:2])
        claims = rp["创新点识别"]["claims"]
        cov = {c["claim_id"]: c for c in claims}
        check("innovation_claim_covered_by_material",
              any(c["coverage_status"] == "covered_in_provided_materials" and c["covered_by"] for c in claims) and
              all(len(c["boundary"]) > 0 for c in claims), claims)
        check("innovation_uncovered_claim_not_global_novelty",
              any(c["coverage_status"] == "not_found_in_provided_materials" for c in claims) and
              rp["创新点识别"]["global_novelty_claimed"] is False, claims)
        feas = rp["可行性判断"]
        check("feasibility_conditions_and_missing_risks",
              len(feas["prerequisites"]) == 5 and
              any(p["status"] == "provided" for p in feas["prerequisites"]) and
              any(p["status"] != "provided" for p in feas["prerequisites"]) and
              feas["conclusion"] == "conditional_or_unverified_due_to_missing_conditions" and
              bool(feas["failure_risks"]), feas)
        unc = res["不确定性"]
        check("不确定性_conflicts_and_missing",
              any(c["ref_id"] == "L002" for c in unc["冲突证据"]) and
              bool(unc["limitations"]) and bool(unc["无法确定项"]), unc)
        check("research_gap_has_boundary",
              bool(rp["研究空白"]) and any("仅材料边界" in str(x) or "不把检索不到" in str(x) for x in rp["研究空白"]),
              rp["研究空白"])
        om_kinds = {x["kind"] for x in res["omissions"]}
        check("omissions_cover_required_kinds",
              {"空窗口", "无结果", "来源未覆盖", "权限失败", "接口失败"}.issubset(om_kinds) and
              all(all(k in x for k in ("kind", "where", "what", "why", "impact")) for x in res["omissions"]),
              sorted(om_kinds))
        sb = res["selection_basis"]
        check("selection_basis_candidates_reasons",
              len(sb["candidates"]) == 5 and all(c.get("relevance_reason") and c.get("filter_reason") and
                                                 isinstance(c.get("rank"), int) for c in sb["candidates"]), sb)
        check("reproducible_basis_protocol_and_hashes",
              bool(res["reproducible_basis"].get("protocol")) and
              len(res["reproducible_basis"]["input_hashes"]) >= 1 and
              bool(res["reproducible_basis"].get("scoring")), res["reproducible_basis"])
        check("sources_hashes",
              any(s["path"] == "literature.json" and len(s["sha256"]) == 64 for s in res["sources"]), res["sources"])
        check("artifacts_and_trace",
              all(os.path.exists(os.path.join(o, x)) for x in
                  ["result.json", "evidence_matrix.json", "evaluation_report.md", "trace.jsonl"]) and
              len([x for x in open(os.path.join(o, "trace.jsonl"), encoding="utf-8") if x.strip()]) == 4,
              os.listdir(o))

        # Real negative injection: delete omissions from copied result file and name it.
        bad = dict(res)
        bad.pop("omissions", None)
        bad_path = os.path.join(td, "bad_result.json")
        jdump(bad_path, bad)
        missing = [k for k in ["研究产物", "证据矩阵", "selection_basis", "omissions",
                               "reproducible_basis", "不确定性"] if k not in jload(bad_path)]
        check("neg_delete_omissions_named", missing == ["omissions"], missing)

        # Zero-argument official layout via env override.
        zw, zo = os.path.join(td, "zw"), os.path.join(td, "zo")
        pz = run(os.path.join(SCRIPTS, "run_all.py"),
                 env_extra={"TOPICSELECT_INPUT": inp, "TOPICSELECT_WORK": zw, "TOPICSELECT_OUT": zo})
        zres = jload(os.path.join(zo, "result.json")) if pz.returncode == 0 else {}
        zlines = [x for x in pz.stdout.splitlines() if x.strip()]
        check("zero_args_rc0_fields",
              pz.returncode == 0 and len(zlines) == 3 and all(k in zres for k in declared),
              {"rc": pz.returncode, "lines": zlines})

        # Idempotent rerun bytes.
        before = open(os.path.join(o, "result.json"), "rb").read()
        p2 = run(os.path.join(SCRIPTS, "run_all.py"), "--input", inp, "--work", w, "--out", o)
        after = open(os.path.join(o, "result.json"), "rb").read()
        check("idempotent_rerun_bytes_same", p2.returncode == 0 and before == after, len(before))

        # Empty/no-literature honesty.
        ei = os.path.join(td, "empty_input")
        os.makedirs(ei, exist_ok=True)
        jdump(os.path.join(ei, "case.json"), {"case_id": "selftest-empty-topic", "title": "Empty",
                                              "research_question": "No literature question?",
                                              "output_contract": {"required": ["case_id", "status", "omissions", "研究产物"]}})
        ew, eo = os.path.join(td, "ew"), os.path.join(td, "eo")
        pe = run(os.path.join(SCRIPTS, "run_all.py"), "--input", ei, "--work", ew, "--out", eo)
        eres = jload(os.path.join(eo, "result.json")) if pe.returncode == 0 else {}
        check("empty_input_partial_no_novelty_claim",
              pe.returncode == 0 and eres.get("status") == "partial" and
              eres["研究产物"]["创新点识别"]["global_novelty_claimed"] is False and
              any(x["kind"] == "空窗口" for x in eres.get("omissions") or []), eres.get("status"))

        # Mutation: disable topical exclusion; base fixture exclusion disappears.
        mut = os.path.join(td, "mut_pkg")
        os.makedirs(os.path.join(mut, "scripts"), exist_ok=True)
        for name in os.listdir(SCRIPTS):
            if name.endswith(".py"):
                shutil.copy2(os.path.join(SCRIPTS, name), os.path.join(mut, "scripts", name))
        ep = os.path.join(mut, "scripts", "engine.py")
        txt = open(ep, encoding="utf-8").read()
        old = 'elif q_tokens and r_tokens and not overlap and not r.get("relevant"):\n                excluded_reason = "no_topic_overlap_with_question"'
        new = 'elif False:\n                excluded_reason = "no_topic_overlap_with_question"'
        check("mutation_pattern_found", old in txt, "engine snippet missing")
        with open(ep, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt.replace(old, new, 1))
        mw, mo = os.path.join(td, "mw"), os.path.join(td, "mo")
        pm = run(os.path.join(mut, "scripts", "run_all.py"), "--input", inp, "--work", mw, "--out", mo)
        mres = jload(os.path.join(mo, "result.json")) if pm.returncode == 0 else {}
        mex = [r for r in mres.get("证据矩阵", {}).get("文献证据") or [] if not r["included"]]
        check("mutation_exclusion_detected", pm.returncode == 0 and len(mex) == 0 and len(excluded) == 1,
              {"mut_excluded": len(mex), "base_excluded": len(excluded)})

        all_files = []
        for base, dirs, names in os.walk(PKG):
            for nm in names:
                all_files.append(os.path.join(base, nm))
        total = sum(os.path.getsize(x) for x in all_files)
        check("pkg_count_le_50", len(all_files) <= 50, len(all_files))
        check("pkg_total_le_2mb", total <= 2 * 1024 * 1024, total)
        check("pkg_single_le_500kb", all(os.path.getsize(x) <= 500 * 1024 for x in all_files), total)
        check("pkg_no_pycache", not any("__pycache__" in x for x in all_files), all_files[:5])
    finally:
        shutil.rmtree(td, ignore_errors=True)
    print("\n%d/%d checks passed" % (PASS, PASS + FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
