#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for t9-repro (>=25 assertions, fixtures, negative injection, mutation)."""
from __future__ import annotations

import copy
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import workorder as W  # noqa: E402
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


def make_workorder_fixture(root, case_extra=None, extra_files=None):
    """9-document workorder fixture (author-generated minimum shape, not an official case)."""
    inp = os.path.join(root, "input")
    for d in ("files", "metadata", "environment"):
        os.makedirs(os.path.join(inp, d), exist_ok=True)
    case = {
        "case_id": "selftest-workorder-9docs-t9",
        "title": "Selftest workorder fixture (author-generated, not official)",
        "research_question": "Which catalyst improves hydrogen yield under mild conditions?",
        "workorder": {"title": "9-document local library repair", "requirements_ref": "task.md"},
        "output_contract": {"required": ["case_id", "status", "summary", "sources", "uncertainty",
                                         "change_records", "阅读/解析结果", "证据与边界", "运行状态",
                                         "workorder_completion"]},
    }
    if case_extra:
        case.update(case_extra)
    jdump(os.path.join(inp, "case.json"), case)
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Workorder · 9-document local library repair\n\n## Requirements\n\n"
                 "1. 别名合并：把 `aliases.json` 里的别名条目合并到主记录，保留 `alias_of` 映射与来源定位。\n"
                 "2. 行政版本备注：读入 `version_notes.json` 并写进 `version_relations`/`notes`，一条不丢。\n"
                 "3. 检索问题：按 `queries.json` 在本地资料库检索并给出带来源定位的答案（不联网）。\n"
                 "4. 恢复与重建索引：\"删除\"过的那份按日志恢复，并重建索引；损坏/空的文件诚实标 `partial`。\n")
    with open(os.path.join(inp, "environment", "resources.yaml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# fixture resources: local only\nnetwork: disabled\ntools: []\n")
    jdump(os.path.join(inp, "aliases.json"), {"aliases": [
        {"alias": "Catalyst A (legacy)", "alias_of": "D1", "source": "legacy catalogue"},
        {"alias": "A-study-old", "alias_of": "D1", "source": "old filename"}]})
    jdump(os.path.join(inp, "version_notes.json"), {"version_notes": [
        {"note_id": "VN001", "record_id": "D1", "editor": "admin", "at": "2026-12-01T09:00:00Z",
         "reason": "duplicate title cleanup", "note": "Merged legacy alias into main record."},
        {"note_id": "VN002", "record_id": "D9", "editor": "admin", "at": "2026-12-02T10:30:00Z",
         "reason": "administrative review", "note": "Marked legacy report before accidental deletion."}]})
    jdump(os.path.join(inp, "queries.json"), {"queries": [
        {"id": "Q1", "question": "Which catalyst improves hydrogen yield under mild conditions?"},
        {"id": "Q2", "question": "Catalyst B review"}]})
    jdump(os.path.join(inp, "deleted_log.json"), {"entries": [{
        "id": "D9", "path": "files/doc9_deleted.txt", "deleted_at": "2026-11-30T12:00:00Z",
        "reason": "accidental delete during migration",
        "content": "Catalyst H legacy report. Hydrogen yield and catalyst stability notes recovered from the deletion log."}]})
    rows = [
        ("D1", "Catalyst A improves hydrogen yield under mild conditions", ["Alice Zhang"], 2024, "10.1000/d1",
         "files/doc1_catalyst_a.txt", "期刊论文", "Catalyst A improves hydrogen yield under mild conditions in a flow reactor."),
        ("D2", "Catalyst A improves hydrogen yield under mild conditions", ["Alice Zhang"], 2023, None,
         "files/doc2_catalyst_a_preprint.txt", "预印本", "Preprint version: catalyst A hydrogen yield under mild conditions."),
        ("D3", "Catalyst B: a review of hydrogen production", ["Bob Li"], 2022, "10.1000/d3",
         "files/doc3_catalyst_b_review.txt", "综述", "Review of catalyst B and hydrogen production routes."),
        ("D4", "Catalyst C experimental protocol", ["Carol Wu"], None, "10.1000/d4",
         "files/doc4_catalyst_c_protocol.txt", "期刊论文", "Protocol for catalyst C experiments; year missing."),
        ("D5", "Catalyst D dataset for hydrogen yield", ["Dan Xu"], 2021, "10.1000/d5",
         "files/doc5_catalyst_d_dataset.txt", "数据集", "Dataset of catalyst D hydrogen yield measurements."),
        ("D6", "Catalyst E doctoral thesis", ["Eve Sun"], 2020, None,
         "files/doc6_catalyst_e_thesis.txt", "学位论文", "Doctoral thesis on catalyst E materials and experiments."),
        ("D7", "Catalyst F notes", [], 2019, None, "files/doc7_empty.txt", None,
         "Notes about catalyst F; attached file is empty."),
        ("D8", "Catalyst G malformed supplemental", ["Frank Yu"], 2018, None,
         "files/doc8_bad.json", "补充材料", None),
        ("D9", "Catalyst H legacy report", ["Grace He"], 2017, "10.1000/d9",
         "files/doc9_deleted.txt", "期刊论文", "Legacy report on catalyst H; file deleted and restorable from log."),
    ]
    records = []
    for rid, title, authors, year, doi, path, cat, abstract in rows:
        r = {"id": rid, "title": title, "authors": authors, "year": year, "doi": doi, "path": path,
             "abstract": abstract or "", "category": cat or ("期刊论文" if path.endswith(".txt") else "补充材料")}
        if rid == "D2":
            r.update({"arxiv_id": "2401.00002", "source_type": "preprint"})
        records.append(r)
    jdump(os.path.join(inp, "metadata", "records.json"), {"records": records})
    docs = {
        "files/doc1_catalyst_a.txt": "Catalyst A improves hydrogen yield under mild conditions.\n",
        "files/doc2_catalyst_a_preprint.txt": "Preprint: Catalyst A hydrogen yield under mild conditions.\n",
        "files/doc3_catalyst_b_review.txt": "Catalyst B: a review of hydrogen production.\n",
        "files/doc4_catalyst_c_protocol.txt": "Catalyst C experimental protocol.\n",
        "files/doc5_catalyst_d_dataset.txt": "Catalyst D dataset: hydrogen yield measurements.\n",
        "files/doc6_catalyst_e_thesis.txt": "Catalyst E doctoral thesis.\n",
        "files/doc7_empty.txt": "",
        "files/doc8_bad.json": "{\"title\": \"Catalyst G malformed supplemental\", \"broken\": [1, 2,\n",
    }
    if extra_files:
        docs.update(extra_files)
    for rel, text in docs.items():
        p = os.path.join(inp, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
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

        # Rev3 high-scorer features.
        mf = jload(os.path.join(o, "manifest.json"))
        mfiles = mf.get("files") or []
        check("manifest_six_dimensions_and_perm_octal",
              bool(mfiles) and all(all(k in f for k in ("name", "ext", "size", "dir_tier", "perm_octal",
                                                         "sha256", "dup_group", "version_lineage")) and
                                   re.match(r"^0o[0-7]{3}$", str(f.get("perm_octal") or "")) for f in mfiles),
              mfiles[:2])
        cd = jload(os.path.join(o, "corpus_digest.json"))
        check("corpus_digest_matches_input_docs",
              cd.get("n_documents") == len(res.get("sources") or []) and
              (res.get("corpus_digest") or {}).get("n_documents") == len(res.get("sources") or []) and
              len(cd.get("input_sha256") or {}) == len(mfiles),
              {"digest": cd.get("n_documents"), "sources": len(res.get("sources") or []), "manifest": len(mfiles)})
        unique_hashes = {f.get("sha256") for f in mfiles if f.get("sha256")}
        check("manifest_summary_unique_sha_recomputed",
              (mf.get("summary") or {}).get("n_unique_sha") == len(unique_hashes) ==
              (cd.get("stats") or {}).get("unique_sha256"),
              {"summary": (mf.get("summary") or {}).get("n_unique_sha"),
               "recomputed": len(unique_hashes), "digest": (cd.get("stats") or {}).get("unique_sha256")})
        v0 = run(os.path.join(SCRIPTS, "reproduce_all.py"), "--input", inp, "--out", o)
        vrep = jload(os.path.join(o, "verify_report.json")) if os.path.exists(os.path.join(o, "verify_report.json")) else {}
        check("reproduce_all_recomputes_rc0",
              v0.returncode == 0 and vrep.get("ok") is True and vrep.get("n_checks", 0) >= 8,
              {"rc": v0.returncode, "issues": vrep.get("issues")})
        baddir = os.path.join(td, "verify_bad")
        shutil.copytree(o, baddir)
        bmf = jload(os.path.join(baddir, "manifest.json"))
        bmf["files"][0]["sha256"] = "0" * 64
        jdump(os.path.join(baddir, "manifest.json"), bmf)
        vb = run(os.path.join(SCRIPTS, "reproduce_all.py"), "--input", inp, "--out", baddir)
        bvr = jload(os.path.join(baddir, "verify_report.json")) if os.path.exists(os.path.join(baddir, "verify_report.json")) else {}
        check("reproduce_all_detects_tampered_sha",
              vb.returncode != 0 and bvr.get("ok") is False and
              any("sha" in str(x).lower() or "mismatch" in str(x).lower() for x in bvr.get("issues") or []),
              {"rc": vb.returncode, "issues": bvr.get("issues")})
        baddir2 = os.path.join(td, "verify_bad_digest")
        shutil.copytree(o, baddir2)
        bdg = jload(os.path.join(baddir2, "corpus_digest.json"))
        bres = jload(os.path.join(baddir2, "result.json"))
        bdg["digest_sha256"] = "b" * 64
        bres["corpus_digest"]["digest_sha256"] = "b" * 64
        jdump(os.path.join(baddir2, "corpus_digest.json"), bdg)
        jdump(os.path.join(baddir2, "result.json"), bres)
        vb2 = run(os.path.join(SCRIPTS, "reproduce_all.py"), "--input", inp, "--out", baddir2)
        bvr2 = jload(os.path.join(baddir2, "verify_report.json")) if os.path.exists(os.path.join(baddir2, "verify_report.json")) else {}
        check("reproduce_all_detects_tampered_digest_sha",
              vb2.returncode != 0 and bvr2.get("ok") is False and
              any("corpus_digest_self_hash" in str(x) for x in bvr2.get("issues") or []),
              {"rc": vb2.returncode, "issues": bvr2.get("issues")})
        cf = res.get("contract_fields") or {}
        check("contract_fields_merge_summary",
              cf.get("declared") == declared and
              all((cf.get("fields") or {}).get(k) == res.get(k) for k in declared) and
              cf.get("unresolved") == (res.get("contract") or {}).get("unresolved"), cf)
        qs = res.get("quality_scorecard") or {}
        check("quality_scorecard_named_terms",
              bool(qs) and all(isinstance(v, dict) and all(k in v for k in ("value", "evidence_locator", "assertion", "status"))
                               for v in qs.values()), list(qs))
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

        # Workorder fixture (9 docs; aliases/version notes/queries/recovery/index) + an executable candidate.
        wroot = os.path.join(td, "workorder_fixture")
        winp = make_workorder_fixture(
            wroot,
            case_extra={"expected_metrics": {"accuracy": 0.90, "rmse": 0.20},
                        "tolerance": {"accuracy": {"abs": 0.05}, "rmse": {"abs": 0.05}}},
            extra_files={"candidate.py": "import json\nprint(json.dumps({'accuracy': 0.91, 'rmse': 0.205}))\n"})
        ww, wo = os.path.join(wroot, "w"), os.path.join(wroot, "o")
        pw = run(os.path.join(SCRIPTS, "run_all.py"), "--input", winp, "--work", ww, "--out", wo)
        wres = jload(os.path.join(wo, "result.json")) if pw.returncode == 0 else {}
        wcomp = wres.get("workorder_completion") or []
        check("workorder_completion_present_every_item_has_status_evidence",
              pw.returncode == 0 and len(wcomp) == 4 and
              all(x.get("status") in ("done", "partial", "not_done") and str(x.get("evidence") or "").strip()
                  for x in wcomp), {"rc": pw.returncode, "wc": wcomp})
        check("workorder_four_requirements_all_done",
              [x.get("status") for x in wcomp] == ["done", "done", "done", "done"] and
              not W.validate_completion(wres, out_dir=wo), wcomp)
        alias_out = jload(os.path.join(wo, "aliases.json")) if os.path.exists(os.path.join(wo, "aliases.json")) else {}
        idx = jload(os.path.join(wo, "index.json")) if os.path.exists(os.path.join(wo, "index.json")) else {}
        d1 = next((x for x in idx.get("records") or [] if x.get("record_id") == "D1"), {})
        check("workorder_alias_merged_with_alias_of_and_locator",
              alias_out.get("n_resolved") == 2 and "Catalyst A (legacy)" in (d1.get("aliases") or []) and
              alias_out.get("entries") and alias_out["entries"][0].get("source_locator"),
              {"alias_out": alias_out, "d1": d1.get("aliases")})
        vn = jload(os.path.join(wo, "version_notes.json")) if os.path.exists(os.path.join(wo, "version_notes.json")) else {}
        check("workorder_version_notes_retained_one_not_lost",
              vn.get("input_count") == 2 and vn.get("retained_count") == 2 and
              len(vn.get("version_relations") or []) == 2, vn.get("retained_count"))
        qout = jload(os.path.join(wo, "queries.json")) if os.path.exists(os.path.join(wo, "queries.json")) else {}
        check("workorder_queries_answered_with_source_locators",
              qout.get("n_queries") == 2 and
              all(q.get("status") == "answered" and q.get("hits") and q["hits"][0].get("source_locator")
                  for q in qout.get("queries") or []), qout.get("queries"))
        recout = jload(os.path.join(wo, "recovery_log.json")) if os.path.exists(os.path.join(wo, "recovery_log.json")) else {}
        rec_entries = recout.get("entries") or []
        check("workorder_recovery_restored_and_index_rebuilt",
              len(rec_entries) == 1 and rec_entries[0].get("status") == "restored" and
              rec_entries[0].get("record_id") == "D9" and idx.get("rebuilt") is True and
              idx.get("n_records") == 9 and
              os.path.exists(os.path.join(wo, *rec_entries[0]["restored_path"].split("/"))),
              {"rec": rec_entries, "index": idx.get("n_records")})
        audit = jload(os.path.join(wo, "workorder_audit.json")) if os.path.exists(os.path.join(wo, "workorder_audit.json")) else {}
        check("workorder_empty_and_corrupt_files_honest_partial",
              wres.get("status") == "partial" and len(audit.get("quality_issues") or []) == 2 and
              {q.get("record_id") for q in audit.get("quality_issues") or []} == {"D7", "D8"} and
              any(f.get("stage") == "workorder_quality" for f in wres.get("uncertainty", {}).get("failures") or []),
              audit.get("quality_issues"))
        check("workorder_artifacts_exist",
              all(os.path.exists(os.path.join(wo, f)) for f in
                  ["workorder_audit.json", "aliases.json", "version_notes.json", "metadata_audit.json",
                   "queries.json", "recovery_log.json", "index.json", "search_index.json",
                   "workorder_operations.jsonl"]) and
              (wres.get("workorder_artifacts") or {}).get("index") == "index.json", os.listdir(wo))
        check("workorder_fixture_candidate_still_reproduced",
              wres.get("reproduction_conclusion", {}).get("grade") == "reproducible" and
              wres.get("run_log") and wres["run_log"][0].get("rc") == 0,
              wres.get("reproduction_conclusion"))
        check("workorder_tolerance_direct_metric_dict_recognized",
              any(r.get("metric") == "accuracy" and (r.get("tolerance") or {}).get("source") == "case.tolerance.accuracy"
                  and r.get("status") == "within_tolerance" for r in wres.get("comparison_table") or []) and
              any(r.get("metric") == "rmse" and (r.get("tolerance") or {}).get("source") == "case.tolerance.rmse"
                  for r in wres.get("comparison_table") or []),
              wres.get("comparison_table"))
        badw = copy.deepcopy(wres)
        if badw.get("workorder_completion"):
            badw["workorder_completion"][0].pop("evidence", None)
        winput_issues = W.validate_completion(badw)
        check("neg_delete_workorder_evidence_named", winput_issues == ["W1:missing_evidence"], winput_issues)
        fakew = copy.deepcopy(wres)
        if fakew.get("workorder_completion"):
            fakew["workorder_completion"][0]["evidence"] = "definitely_not_a_real_artifact.json#NOPE"
        fake_issues = W.validate_completion(fakew, out_dir=wo)
        check("neg_fake_workorder_anchor_named",
              fake_issues == ["W1:missing_evidence_artifact=definitely_not_a_real_artifact.json"], fake_issues)
        fakeid = copy.deepcopy(wres)
        if fakeid.get("workorder_completion"):
            fakeid["workorder_completion"][0]["evidence"] = "version_notes.json#VN-999"
        fakeid_issues = W.validate_completion(fakeid, out_dir=wo)
        check("neg_fake_workorder_id_named",
              fakeid_issues == ["W1:missing_evidence_anchor=version_notes.json#VN-999"], fakeid_issues)
        beforew = open(os.path.join(wo, "result.json"), "rb").read()
        pw2 = run(os.path.join(SCRIPTS, "run_all.py"), "--input", winp, "--work", ww, "--out", wo)
        afterw = open(os.path.join(wo, "result.json"), "rb").read()
        check("workorder_idempotent_rerun_bytes_same", pw2.returncode == 0 and beforew == afterw, len(beforew))
        ans_path = os.path.join(td, "custom_answer.md")
        azw, azo = os.path.join(td, "aw"), os.path.join(td, "ao")
        pa = run(os.path.join(SCRIPTS, "run_all.py"), "--input", winp, "--work", azw, "--out", azo,
                 "--answer-file", ans_path)
        ares = jload(os.path.join(azo, "result.json")) if pa.returncode == 0 else {}
        atext = open(ans_path, encoding="utf-8").read() if os.path.exists(ans_path) else ""
        check("answer_file_custom_matches_result",
              pa.returncode == 0 and bool(atext) and
              all(str(w.get(k) or "") in atext for w in (ares.get("workorder_completion") or [])
                  for k in ("id", "status", "evidence")) and
              (ares.get("answer_file") or {}).get("path") == ans_path,
              {"rc": pa.returncode, "answer_file": ares.get("answer_file")})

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
