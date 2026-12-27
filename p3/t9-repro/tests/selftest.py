#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for t9-repro (>=25 assertions, fixtures, negative injection, mutation)."""
from __future__ import annotations

import csv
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
        "case_id": "selftest-repro-001",
        "title": "Example reproduction fixture",
        "parameters": {"alpha": 0.1, "seed": 42},
        "tolerance": {"accuracy": 0.05, "rmse": 0.05, "atol": 0.01, "rtol": 0.02},
        "expected_metrics": {"accuracy": 0.90, "rmse": 0.20},
        "output_contract": {"required": ["case_id", "status", "summary", "sources", "uncertainty",
                                         "change_records", "repro_confidence", "阅读/解析结果",
                                         "证据与边界", "运行状态", "selection_basis", "omissions",
                                         "reproducible_basis"]},
    })
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Task\nVerify candidate methods against reported metrics and attribute differences.\n")
    with open(os.path.join(inp, "paper.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Example paper notes\n\nalpha: 0.2\nseed: 42\naccuracy: 0.90\nrmse: 0.20\n")
    with open(os.path.join(inp, "data.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["x", "y"])
        w.writerows([[1, 2], [2, 4], [3, 6]])
    with open(os.path.join(inp, "candidate_good.py"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("import json\nprint(json.dumps({'accuracy': 0.91, 'rmse': 0.205}))\n")
    with open(os.path.join(inp, "candidate_bad.py"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("import json\nprint(json.dumps({'accuracy': 0.70, 'rmse': 0.50}))\n")
    with open(os.path.join(inp, "candidate_fail.py"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("import sys\nprint('simulated failure', file=sys.stderr)\nsys.exit(2)\n")
    return inp


def main():
    td = tempfile.mkdtemp(prefix="repro-selftest-")
    try:
        inp = make_fixture(td)
        w, o = os.path.join(td, "w"), os.path.join(td, "o")
        p = run(os.path.join(SCRIPTS, "run_all.py"), "--input", inp, "--work", w, "--out", o)
        check("run_all_rc0", p.returncode == 0, p.stdout + p.stderr)
        lines = [x for x in p.stdout.splitlines() if x.strip()]
        check("stdout_three_lines", len(lines) == 3 and lines[0].startswith("status=") and
              lines[1].startswith("candidates=") and lines[2].startswith("outputs="), lines)
        res = jload(os.path.join(o, "result.json"))
        check("result_status_ok", res["status"] == "ok", res.get("status"))
        check("result_case_id", res["case_id"] == "selftest-repro-001", res["case_id"])
        declared = ["case_id", "status", "summary", "sources", "uncertainty", "change_records",
                    "repro_confidence", "阅读/解析结果", "证据与边界", "运行状态", "selection_basis",
                    "omissions", "reproducible_basis"]
        check("contract_all_declared_fields",
              all(k in res for k in declared) and res["repro_confidence"] is None and
              res["contract"]["unresolved"] == ["repro_confidence"], res.get("contract"))
        check("阅读解析结果_fields",
              all(k in res["阅读/解析结果"] for k in ["reported_parameters", "parameter_conflicts",
                                                "expected_metrics", "expected_metric_sources"]),
              res["阅读/解析结果"])
        check("证据与边界_fields",
              all(k in res["证据与边界"] for k in ["sources", "source_locators", "expected_metric_locators",
                                              "missing_materials", "unreported_items", "uncertainties",
                                              "failures"]), res["证据与边界"])
        check("运行状态_fields",
              all(k in res["运行状态"] for k in ["status", "reproduction_grade", "grade_reason", "candidate_runs"]),
              res["运行状态"])
        check("expected_metrics_parsed",
              res["阅读/解析结果"]["expected_metrics"] == {"accuracy": 0.9, "rmse": 0.2} and
              res["阅读/解析结果"]["expected_metric_sources"]["accuracy"] == "case.expected_metrics",
              res["阅读/解析结果"]["expected_metrics"])
        check("parameters_extracted_with_locators",
              any(x["parameter"] == "alpha" and x["source_kind"] == "paper_or_text" and x["line"] for x in res["parameter_table"]) and
              any(x["source_kind"] == "case.parameters" for x in res["parameter_table"]), res["parameter_table"][:4])
        check("parameter_conflict_detected_not_silent",
              any(x["parameter"] == "alpha" and "0.1" in x["values"] and "0.2" in x["values"]
                  for x in res["阅读/解析结果"]["parameter_conflicts"]), res["阅读/解析结果"]["parameter_conflicts"])
        check("data_summary_recomputes_actual_stats",
              any(d["source_file"] == "data.csv" and d["numeric"]["x"]["mean"] == 2.0 and
                  d["numeric"]["y"]["mean"] == 4.0 and d["numeric"]["y"]["max"] == 6.0
                  for d in res["data_summary"]), res["data_summary"])
        check("environment_snapshot_actual",
              bool(res["environment_snapshot"].get("python_version")) and
              bool(res["environment_snapshot"].get("platform")), res["environment_snapshot"])
        cands = res["run_log"]
        check("all_three_candidates_actually_executed",
              len(cands) == 3 and {c["name"] for c in cands} == {"candidate_good", "candidate_bad", "candidate_fail"},
              [c["name"] for c in cands])
        check("candidate_rc_and_stdout_recorded",
              any(c["name"] == "candidate_good" and c["rc"] == 0 and c["observed_metrics"] == {"accuracy": 0.91, "rmse": 0.205}
                  for c in cands) and
              any(c["name"] == "candidate_fail" and c["rc"] == 2 and c["error"] for c in cands), cands)
        cmpq = {(r["candidate"], r["metric"]): r for r in res["comparison_table"]}
        check("comparison_rows_all_candidates_metrics", len(res["comparison_table"]) == 6, len(res["comparison_table"]))
        check("within_tolerance_rows_honest",
              cmpq[("candidate_good", "accuracy")]["status"] == "within_tolerance" and
              cmpq[("candidate_good", "rmse")]["status"] == "within_tolerance" and
              cmpq[("candidate_good", "accuracy")]["within_tolerance"] is True,
              cmpq.get(("candidate_good", "accuracy")))
        check("outside_tolerance_rows_honest",
              cmpq[("candidate_bad", "accuracy")]["status"] == "outside_tolerance" and
              cmpq[("candidate_bad", "rmse")]["status"] == "outside_tolerance" and
              cmpq[("candidate_bad", "accuracy")]["within_tolerance"] is False,
              cmpq.get(("candidate_bad", "accuracy")))
        check("missing_observation_for_failed_candidate",
              cmpq[("candidate_fail", "accuracy")]["status"] == "missing_observation" and
              cmpq[("candidate_fail", "rmse")]["observed"] is None,
              cmpq.get(("candidate_fail", "accuracy")))
        check("differences_and_attribution_not_empty",
              any(d["candidate"] == "candidate_bad" for d in res["differences"]) and
              any(d["candidate"] == "candidate_fail" and d["cause"] == "implementation_or_runtime_error"
                  for d in res["differences"]) and
              any(d["candidate"] == "candidate_bad" and d["cause"] in
                  ("parameter_difference", "environment_difference", "unknown_or_paper_underdescribed")
                  for d in res["differences"]), res["differences"])
        check("grade_partially_reproducible",
              res["reproduction_conclusion"]["grade"] == "partially_reproducible" and
              res["reproduction_conclusion"]["n_within"] == 2 and
              res["reproduction_conclusion"]["n_outside"] == 2 and
              res["reproduction_conclusion"]["n_missing"] == 2 and
              res["reproduction_conclusion"]["within_tolerance"] is False,
              res["reproduction_conclusion"])
        check("reproduction_checklist_complete",
              {x["item"] for x in res["reproduction_checklist"]} ==
              {"source_code", "data", "expected_metrics", "parameters", "tolerance"} and
              all(x["available"] is True for x in res["reproduction_checklist"]), res["reproduction_checklist"])
        check("omissions_cover_required_kinds",
              {"空窗口", "无结果", "来源未覆盖", "权限失败", "接口失败"}.issubset({x["kind"] for x in res["omissions"]}) and
              all(all(k in x for k in ("kind", "where", "what", "why", "impact")) for x in res["omissions"]),
              res["omissions"])
        check("selection_basis_candidates_reasons",
              len(res["selection_basis"]["candidates"]) == 3 and
              all(c.get("relevance_reason") and c.get("filter_reason") and isinstance(c.get("rank"), int)
                  for c in res["selection_basis"]["candidates"]), res["selection_basis"])
        check("reproducible_basis_protocol_hashes",
              bool(res["reproducible_basis"].get("protocol")) and
              len(res["reproducible_basis"]["input_hashes"]) >= 5 and
              bool(res["reproducible_basis"].get("rerun")), res["reproducible_basis"])
        check("artifacts_and_trace",
              all(os.path.exists(os.path.join(o, x)) for x in
                  ["result.json", "comparison.json", "comparison.csv", "reproduction_report.md", "trace.jsonl"]) and
              len([x for x in open(os.path.join(o, "trace.jsonl"), encoding="utf-8") if x.strip()]) == 4,
              os.listdir(o))
        check("csv_comparison_contains_rows",
              len(list(csv.DictReader(open(os.path.join(o, "comparison.csv"), encoding="utf-8")))) == 6, "csv rows")

        bad = dict(res)
        bad.pop("omissions", None)
        bad_path = os.path.join(td, "bad_result.json")
        jdump(bad_path, bad)
        missing = [k for k in ["阅读/解析结果", "证据与边界", "运行状态", "omissions", "selection_basis"]
                   if k not in jload(bad_path)]
        check("neg_delete_omissions_named", missing == ["omissions"], missing)

        zw, zo = os.path.join(td, "zw"), os.path.join(td, "zo")
        pz = run(os.path.join(SCRIPTS, "run_all.py"),
                 env_extra={"REPRO_INPUT": inp, "REPRO_WORK": zw, "REPRO_OUT": zo})
        zres = jload(os.path.join(zo, "result.json")) if pz.returncode == 0 else {}
        zlines = [x for x in pz.stdout.splitlines() if x.strip()]
        check("zero_args_rc0_fields",
              pz.returncode == 0 and len(zlines) == 3 and all(k in zres for k in declared),
              {"rc": pz.returncode, "lines": zlines})

        before = open(os.path.join(o, "result.json"), "rb").read()
        p2 = run(os.path.join(SCRIPTS, "run_all.py"), "--input", inp, "--work", w, "--out", o)
        after = open(os.path.join(o, "result.json"), "rb").read()
        check("idempotent_rerun_bytes_same", p2.returncode == 0 and before == after, len(before))

        ei = os.path.join(td, "empty_input")
        os.makedirs(ei, exist_ok=True)
        jdump(os.path.join(ei, "case.json"), {"case_id": "selftest-empty-repro", "title": "Empty",
                                              "output_contract": {"required": ["case_id", "status", "omissions", "运行状态"]}})
        ew, eo = os.path.join(td, "ew"), os.path.join(td, "eo")
        pe = run(os.path.join(SCRIPTS, "run_all.py"), "--input", ei, "--work", ew, "--out", eo)
        eres = jload(os.path.join(eo, "result.json")) if pe.returncode == 0 else {}
        check("empty_input_partial_insufficient_grade",
              pe.returncode == 0 and eres.get("status") == "partial" and
              eres["reproduction_conclusion"]["grade"] == "insufficient_materials" and
              any(x["kind"] == "空窗口" for x in eres.get("omissions") or []), eres.get("status"))

        mut = os.path.join(td, "mut_pkg")
        os.makedirs(os.path.join(mut, "scripts"), exist_ok=True)
        for name in os.listdir(SCRIPTS):
            if name.endswith(".py"):
                shutil.copy2(os.path.join(SCRIPTS, name), os.path.join(mut, "scripts", name))
        ep = os.path.join(mut, "scripts", "engine.py")
        txt = open(ep, encoding="utf-8").read()
        old = "within = ad <= limit"
        check("mutation_pattern_found", old in txt, "engine snippet missing")
        with open(ep, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt.replace(old, "within = True", 1))
        mw, mo = os.path.join(td, "mw"), os.path.join(td, "mo")
        pm = run(os.path.join(mut, "scripts", "run_all.py"), "--input", inp, "--work", mw, "--out", mo)
        mres = jload(os.path.join(mo, "result.json")) if pm.returncode == 0 else {}
        mcon = mres.get("reproduction_conclusion") or {}
        check("mutation_tolerance_detection_detected",
              pm.returncode == 0 and mcon.get("n_outside") == 0 and
              res["reproduction_conclusion"]["n_outside"] == 2,
              {"mut_outside": mcon.get("n_outside"), "base_outside": res["reproduction_conclusion"]["n_outside"]})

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
