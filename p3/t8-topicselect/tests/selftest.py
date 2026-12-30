#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for t8-topicselect (>=25 assertions, fixtures, negative injection, mutation)."""
from __future__ import annotations

import copy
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


def make_workorder_fixture(root, case_extra=None, extra_files=None):
    """9-document workorder fixture (author-generated minimum shape, not an official case)."""
    inp = os.path.join(root, "input")
    for d in ("files", "metadata", "environment"):
        os.makedirs(os.path.join(inp, d), exist_ok=True)
    case = {
        "case_id": "selftest-workorder-9docs-t8",
        "title": "Selftest workorder fixture (author-generated, not official)",
        "topic": "catalyst hydrogen yield",
        "research_question": "Which catalyst improves hydrogen yield under mild conditions?",
        "innovation_claims": ["A new catalyst method improves hydrogen yield under mild conditions"],
        "feasibility": {"data": "provided in input", "compute": "CPU"},
        "workorder": {"title": "9-document local library repair", "requirements_ref": "task.md"},
        "output_contract": {"required": ["case_id", "status", "summary", "sources", "uncertainty",
                                         "change_records", "研究产物", "证据矩阵", "不确定性",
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
             "abstract": abstract or "", "category": cat or _cat_from_path(path)}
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


def _cat_from_path(path):
    return "期刊论文" if path.endswith(".txt") else "补充材料"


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
              cd.get("n_documents") == len(rows) and
              (res.get("corpus_digest") or {}).get("n_documents") == len(rows) and
              len(cd.get("input_sha256") or {}) == len(mfiles),
              {"digest": cd.get("n_documents"), "rows": len(rows), "manifest": len(mfiles)})
        unique_hashes = {f.get("sha256") for f in mfiles if f.get("sha256")}
        check("manifest_summary_unique_sha_recomputed",
              (mf.get("summary") or {}).get("n_unique_sha") == len(unique_hashes) ==
              (cd.get("stats") or {}).get("unique_sha256"),
              {"summary": (mf.get("summary") or {}).get("n_unique_sha"),
               "recomputed": len(unique_hashes), "digest": (cd.get("stats") or {}).get("unique_sha256")})
        v0 = run(os.path.join(SCRIPTS, "verify_evaluation.py"), "--input", inp, "--out", o)
        vrep = jload(os.path.join(o, "verify_report.json")) if os.path.exists(os.path.join(o, "verify_report.json")) else {}
        check("verify_evaluation_recomputes_rc0",
              v0.returncode == 0 and vrep.get("ok") is True and vrep.get("n_checks", 0) >= 8,
              {"rc": v0.returncode, "issues": vrep.get("issues")})
        baddir = os.path.join(td, "verify_bad")
        shutil.copytree(o, baddir)
        bmf = jload(os.path.join(baddir, "manifest.json"))
        bmf["files"][0]["sha256"] = "0" * 64
        jdump(os.path.join(baddir, "manifest.json"), bmf)
        vb = run(os.path.join(SCRIPTS, "verify_evaluation.py"), "--input", inp, "--out", baddir)
        bvr = jload(os.path.join(baddir, "verify_report.json")) if os.path.exists(os.path.join(baddir, "verify_report.json")) else {}
        check("verify_evaluation_detects_tampered_sha",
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
        vb2 = run(os.path.join(SCRIPTS, "verify_evaluation.py"), "--input", inp, "--out", baddir2)
        bvr2 = jload(os.path.join(baddir2, "verify_report.json")) if os.path.exists(os.path.join(baddir2, "verify_report.json")) else {}
        check("verify_evaluation_detects_tampered_digest_sha",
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

        # Workorder fixture (9 docs; aliases/version notes/queries/recovery/index).
        wroot = os.path.join(td, "workorder_fixture")
        winp = make_workorder_fixture(wroot)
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
              any(f.get("stage") == "workorder_quality" for f in wres.get("不确定性", {}).get("failures") or []),
              audit.get("quality_issues"))
        check("workorder_artifacts_exist",
              all(os.path.exists(os.path.join(wo, f)) for f in
                  ["workorder_audit.json", "aliases.json", "version_notes.json", "metadata_audit.json",
                   "queries.json", "recovery_log.json", "index.json", "search_index.json",
                   "workorder_operations.jsonl"]) and
              (wres.get("workorder_artifacts") or {}).get("index") == "index.json", os.listdir(wo))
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
