#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for paperwrite: supported + unsupported(red) + missing page/data
(not_verified), negative injection, threshold mutation, package hygiene."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(PKG, "scripts")
PY = sys.executable
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")


def jload(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def jsave(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def run(script, *args, cwd=None):
    return subprocess.run([PY, "-B", script] + [str(a) for a in args],
                          cwd=cwd, env=ENV, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def make_fixture(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp, exist_ok=True)
    jsave(os.path.join(inp, "case.json"), {
        "case_id": "selftest-paper-001",
        "task": "依据材料写 Results 段，逐条保留证据锚点；未支持项标红，缺页/缺数据标 not_verified。",
        "output_contract": ["case_id", "status", "manuscript_markdown", "sections",
                            "claims", "evidence_claims", "unsupported_claims",
                            "not_verified", "checks", "report", "custom_lens"],
    })
    open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write(
        "# 任务\n写 Results 段；每条事实论断要有材料锚点；缺页/缺数据必须标 not_verified；不要编造引用。\n")
    open(os.path.join(inp, "notes.md"), "w", encoding="utf-8").write(
        "Treatment increased yield by 25% compared with the control (n = 40; p = 0.01).\n")
    jsave(os.path.join(inp, "materials.json"), {
        "materials": [
            {"id": "M1", "title": "Yield notes", "path": "notes.md", "page": 2,
             "available": True,
             "text": "Treatment increased yield by 25% compared with the control (n = 40; p = 0.01)."},
            {"id": "M2", "title": "Table 2 subgroup breakdown", "path": "table2.csv",
             "page": None, "available": False, "missing_reason": "missing_page"},
            {"id": "M3", "title": "Table 3 raw values", "path": "table3.csv", "page": 3,
             "available": False, "missing_reason": "data_missing"},
        ],
        "conflicts": ["M1 vs M2: subgroup page missing while main notes report page 2"],
        "citations": [
            {"key": "S1", "title": "Synthetic yield trial", "authors": "Demo Author",
             "year": 2024, "journal": "Demo Journal", "doi": "10.0000/demo.s1", "page": 2,
             "quote": "Treatment increased yield by 25% compared with the control."},
        ],
    })
    jsave(os.path.join(inp, "plan.json"), {
        "title": "Synthetic Results draft (selftest fixture; not a real case)",
        "citation_format": "inline bracket key + page [S1, p. 2]",
        "figures": [{"label": "Figure 1", "caption": "Synthetic yield comparison.", "section": "Results"}],
        "tables": [{"label": "Table 1", "caption": "Synthetic subgroup summary."}],
        "sections": [{
            "heading": "Results", "level": 1, "paragraphs": [
                {"paragraph_id": "P1",
                 "text": "Treatment increased yield by 25% compared with the control (n = 40; p = 0.01) [S1].",
                 "claims": [{"claim_id": "C1",
                             "text": "Treatment increased yield by 25% compared with the control [S1, p. 2].",
                             "evidence_ids": ["M1"],
                             "citations": [{"key": "S1", "page": 2}],
                             "numbers": ["25%", "n = 40", "p = 0.01"]}]},
                {"paragraph_id": "P2",
                 "text": "The treatment doubled yield to 90% in all samples.",
                 "claims": [{"claim_id": "C2",
                             "text": "The treatment doubled yield to 90% in all samples.",
                             "evidence_ids": ["M1"]}]},
                {"paragraph_id": "P3", "text": "Table 2 reports the subgroup breakdown.",
                 "claims": [{"claim_id": "C3", "text": "Table 2 reports the subgroup breakdown.",
                             "evidence_ids": ["M2"]}]},
                {"paragraph_id": "P4", "text": "Table 3 raw values support the normalization baseline.",
                 "claims": [{"claim_id": "C4", "text": "Table 3 raw values support the normalization baseline.",
                             "evidence_ids": ["M3"]}]},
                {"paragraph_id": "P5",
                 "text": "Prior work reported 7.5% helium in lunar samples [S404].",
                 "claims": [{"claim_id": "C5",
                             "text": "Prior work reported 7.5% helium in lunar samples."}]},
                {"paragraph_id": "P6", "text": "Bananas are rich in potassium.",
                 "claims": [{"claim_id": "C6", "text": "Bananas are rich in potassium.",
                             "evidence_ids": ["M1"]}]},
                {"paragraph_id": "P7",
                 "text": "Treatment increased yield by [90%] compared with the control.",
                 "claims": [{"claim_id": "C7",
                             "text": "Treatment increased yield by [90%] compared with the control.",
                             "evidence_ids": ["M1"]}]},
            ],
        }, {
            "heading": "Subgroup limitation", "level": 2, "paragraphs": [],
        }],
    })
    return inp


def make_citation_probe(root, case_id, plan_claim, plan_citation):
    inp = os.path.join(root, "input")
    os.makedirs(inp, exist_ok=True)
    jsave(os.path.join(inp, "case.json"), {"case_id": case_id})
    open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write("# 任务\n核验引用。\n")
    jsave(os.path.join(inp, "materials.json"), {
        "materials": [],
        "citations": [{"key": "S1", "title": "Synthetic source", "page": 4,
                       "quote": "Yield was 92.4% in the treated group."}],
    })
    plan = {"title": "probe", "sections": [{"heading": "Results", "paragraphs": [
        {"paragraph_id": "P1", "text": plan_claim,
         "claims": [{"claim_id": "C1", "text": plan_claim, "evidence_ids": [],
                     "citations": [plan_citation]}]}]}]}
    jsave(os.path.join(inp, "plan.json"), plan)
    return inp


def run_fixture(td, name, inp):
    work, out = os.path.join(td, name + "_work"), os.path.join(td, name + "_out")
    os.makedirs(work, exist_ok=True)
    shutil.copyfile(os.path.join(inp, "plan.json"), os.path.join(work, "plan.json"))
    all_ok = True
    detail = ""
    for script, args in [
        ("pw_prep.py", ["--input", inp, "--work", work]),
        ("pw_draft.py", ["--work", work]),
        ("pw_check.py", ["--work", work]),
        ("pw_assemble.py", ["--input", inp, "--work", work, "--out", out]),
    ]:
        p = run(os.path.join(SCRIPTS, script), *args)
        if p.returncode != 0:
            all_ok = False
            detail += "%s rc=%s %s" % (script, p.returncode, (p.stdout + p.stderr)[-200:])
    chk = jload(os.path.join(work, "checks.json")) if os.path.exists(os.path.join(work, "checks.json")) else {}
    return all_ok, detail, chk


def main():
    failures, checks = [], []

    def check(name, cond, detail=""):
        checks.append(name)
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(detail)) if detail and not cond else ""))
        if not cond:
            failures.append((name, detail))

    with tempfile.TemporaryDirectory(prefix="paperwrite-selftest-") as td:
        inp = make_fixture(td)
        work, out = os.path.join(td, "work"), os.path.join(td, "out")
        for script, args in [
            ("pw_prep.py", ["--input", inp, "--work", work]),
            ("pw_check.py", ["--work", work]),  # expected to fail until draft exists? skip order
        ]:
            if script == "pw_check.py":
                continue
            p = run(os.path.join(SCRIPTS, script), *args)
            check("prep_rc0", p.returncode == 0, p.stdout[-300:] + p.stderr[-300:])
        # copy plan into work (agent would write work/plan.json after reading materials)
        shutil.copyfile(os.path.join(inp, "plan.json"), os.path.join(work, "plan.json"))
        for script, args in [
            ("pw_draft.py", ["--work", work]),
            ("pw_check.py", ["--work", work]),
            ("pw_assemble.py", ["--input", inp, "--work", work, "--out", out]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            check("pipeline_%s_rc0" % script, p.returncode == 0, p.stdout[-400:] + p.stderr[-400:])

        mats = jload(os.path.join(work, "materials.json"))
        checks_doc = jload(os.path.join(work, "checks.json"))
        result = jload(os.path.join(out, "result.json"))
        rows = {r["claim_id"]: r for r in checks_doc["claims"]}
        check("prep_missing_inputs",
              len(mats["missing_inputs"]) == 2 and
              {x["reason"] for x in mats["missing_inputs"]} == {"missing_page", "data_missing"},
              mats["missing_inputs"])
        check("C1_supported",
              rows["C1"]["status"] == "supported" and rows["C1"]["severity"] == "none" and
              rows["C1"]["locators"],
              rows["C1"])
        dtoks = [c.get("number_tokens") for c in jload(os.path.join(work, "draft.json"))["claims"]][0]
        check("inline_citation_page_not_counted_as_body_number",
              "2" not in rows["C1"].get("missing_numbers", []) and
              "2" not in dtoks and not any(t in ("p. 2", "p = 2") for t in dtoks),
              dtoks)
        check("C2_unsupported_red_named",
              rows["C2"]["status"] == "unsupported" and rows["C2"]["severity"] == "red" and
              any(x["code"] == "number_not_in_materials" for x in rows["C2"]["reasons"]),
              rows["C2"])
        check("C3_missing_page_not_verified",
              rows["C3"]["status"] == "not_verified" and
              any(x.get("reason") == "missing_page" for x in rows["C3"]["reasons"]),
              rows["C3"])
        check("C4_missing_data_not_verified",
              rows["C4"]["status"] == "not_verified" and
              any(x.get("reason") == "data_missing" for x in rows["C4"]["reasons"]),
              rows["C4"])
        check("C5_fabricated_citation_red_named",
              rows["C5"]["status"] == "unsupported" and rows["C5"]["severity"] == "red" and
              any(x["code"] == "fabricated_citation" for x in rows["C5"]["reasons"]),
              rows["C5"])
        check("C6_weak_support_red_named",
              rows["C6"]["status"] == "unsupported" and rows["C6"]["severity"] == "red" and
              any(x["code"] == "weak_support" for x in rows["C6"]["reasons"]),
              rows["C6"])
        check("C7_bracket_number_not_stripped",
              rows["C7"]["status"] == "unsupported" and rows["C7"]["severity"] == "red" and
              "90%" in rows["C7"].get("missing_numbers", []) and
              any(x["code"] == "number_not_in_materials" for x in rows["C7"]["reasons"]),
              rows["C7"])
        official_ok = (
            any(f.get("fact_type") == "sample_size" and f.get("token") == "n = 40" and
                f.get("status") == "verified" and f.get("source_locator")
                for f in result.get("fact_consistency") or []) and
            any(f.get("fact_type") == "doi" and f.get("value") == "10.0000/demo.s1" and
                f.get("source_locator") for f in result.get("fact_consistency") or []) and
            any(f.get("fact_type") == "statistical" and f.get("token") == "p = 0.01"
                for f in result.get("fact_consistency") or []) and
            result.get("citation_format") == "inline bracket key + page [S1, p. 2]" and
            result.get("figures") and result.get("tables") and
            "**Figure 1.**" in (result.get("manuscript_markdown") or "") and
            "**Table 1.**" in (result.get("manuscript_markdown") or "") and
            "### Subgroup limitation" in (result.get("manuscript_markdown") or "") and
            isinstance((result.get("material_index") or {}).get("materials"), list) and
            all(all(k in m for k in ("supports", "redundancy", "conflict", "missing"))
                for m in (result.get("material_index") or {}).get("materials") or []) and
            any("C1" in (m.get("supports_claim_ids") or [])
                for m in (result.get("material_index") or {}).get("materials") or []) and
            any(m.get("missing") and m.get("missing_reason") == "missing_page"
                for m in (result.get("material_index") or {}).get("materials") or []) and
            bool((result.get("material_index") or {}).get("conflicts"))
        )
        check("official_fact_table_and_material_index", official_ok,
              {"facts": result.get("fact_consistency"),
               "material_index": result.get("material_index"),
               "citation_format": result.get("citation_format"),
               "figures": result.get("figures"), "tables": result.get("tables"),
               "md_tail": (result.get("manuscript_markdown") or "")[-400:]})
        unsup_ids = {r["claim_id"] for r in result["unsupported_claims"]}
        check("result_lists_red_claims",
              {"C2", "C5", "C6"} <= unsup_ids and
              all(r["severity"] == "red" for r in result["unsupported_claims"]),
              unsup_ids)
        check("result_not_verified_records_gaps",
              any(x.get("reason") == "missing_page" for x in result["not_verified"]) and
              any(x.get("reason") == "data_missing" for x in result["not_verified"]),
              result["not_verified"])
        check("result_partial_and_contract",
              result["status"] == "partial" and result["case_id"] == "selftest-paper-001" and
              "custom_lens" in result and result["contract"]["unresolved"] == ["custom_lens"],
              (result["status"], result.get("contract")))
        sc_fields = ((result.get("scoring_contract") or {}).get("fields") or {})
        required_terms = ["任务完成度", "结果正确性", "结果完整性", "结果可核验性",
                          "质量增益", "效率增益", "增益可验证性",
                          "新增能力", "方法改进", "创新证据",
                          "调用与易用性", "运行稳定性", "异常处理",
                          "文档完整性", "资源可复用性", "分享推广价值", "公开作品链接"]
        check("scoring_contract_exact_chinese_fields",
              all(t in sc_fields for t in required_terms) and
              all((sc_fields.get(t) or {}).get("value") is not None and
                  (sc_fields.get(t) or {}).get("evidence_locator") and
                  (sc_fields.get(t) or {}).get("assertion") for t in required_terms),
              sorted(sc_fields.keys()))
        tr = result.get("trace") or {}
        check("trace_steps_map_to_artifacts",
              [s.get("step") for s in tr.get("steps") or []] == ["prep", "draft", "check", "assemble"] and
              all(s.get("outputs") and s.get("evidence_locator") for s in tr.get("steps") or []) and
              "trace.jsonl" in (result.get("output_files") or []),
              tr.get("steps"))
        check("manuscript_editable_markdown",
              "## Results" in open(os.path.join(out, "manuscript.md"), encoding="utf-8").read() and
              "25%" in result["manuscript_markdown"] and
              result["manuscript"]["sections"][0]["heading"] == "Results")
        rep = open(os.path.join(out, "report.md"), encoding="utf-8").read()
        check("report_names_red_and_not_verified",
              "RED C2" in rep and "RED C5" in rep and "C3" in rep and "missing_page" in rep and
              "data_missing" in rep)
        check("check_status_pass", checks_doc["status"] == "pass" and not checks_doc["hard_failures"])

        # Negative injection: mark unsupported C2 as verified=true in a copy; pw_check must fail naming C2.
        bad_work = os.path.join(td, "bad_work")
        shutil.copytree(work, bad_work)
        d = jload(os.path.join(bad_work, "draft.json"))
        for c in d["claims"]:
            if c["claim_id"] == "C2":
                c["verified"] = True
        jsave(os.path.join(bad_work, "draft.json"), d)
        p = run(os.path.join(SCRIPTS, "pw_check.py"), "--work", bad_work)
        out_txt = p.stdout + p.stderr
        check("neg_verified_flag_contradiction_caught",
              p.returncode != 0 and "verified_flags_match_checks" in out_txt and "C2" in out_txt,
              "rc=%s out=%s" % (p.returncode, out_txt[-400:]))
        # Real failure -> recovery: restore C2 verified flag, rerun check + assemble.
        for c in d["claims"]:
            if c["claim_id"] == "C2":
                c["verified"] = None
        jsave(os.path.join(bad_work, "draft.json"), d)
        p_fix = run(os.path.join(SCRIPTS, "pw_check.py"), "--work", bad_work)
        out_bad = os.path.join(td, "out_badfix")
        p_asm = run(os.path.join(SCRIPTS, "pw_assemble.py"), "--input", inp, "--work", bad_work, "--out", out_bad)
        fix_res = jload(os.path.join(out_bad, "result.json")) if p_asm.returncode == 0 else {}
        recs = (fix_res.get("trace") or {}).get("recoveries") or []
        check("failure_then_recovery_recorded",
              p.returncode != 0 and p_fix.returncode == 0 and p_asm.returncode == 0 and
              any(r.get("step") == "check" and "verified_flags_match_checks" in str(r.get("raw_error")) and
                  r.get("fix") and r.get("rerun_reading") for r in recs),
              {"fail_rc": p.returncode, "fix_rc": p_fix.returncode, "asm_rc": p_asm.returncode,
               "recoveries": recs})

        # Negative injection: remove one rubric field from the contract; check must name it.
        b_rub = os.path.join(td, "bad_rubric")
        shutil.copytree(work, b_rub)
        rc_rub = jload(os.path.join(b_rub, "rubric_contract.json"))
        rc_rub["fields"].pop("结果可核验性", None)
        jsave(os.path.join(b_rub, "rubric_contract.json"), rc_rub)
        p_rub = run(os.path.join(SCRIPTS, "pw_check.py"), "--work", b_rub)
        out_rub = p_rub.stdout + p_rub.stderr
        check("neg_missing_scoring_field_named",
              p_rub.returncode != 0 and "scoring_contract_fields" in out_rub and "结果可核验性" in out_rub,
              "rc=%s out=%s" % (p_rub.returncode, out_rub[-400:]))

        # Mutation: lower SUPPORT_THRESHOLD to 0; C6 (no numbers, low lexical overlap) flips to supported.
        mut_pkg = os.path.join(td, "mut_pkg")
        shutil.copytree(PKG, mut_pkg)
        cpath = os.path.join(mut_pkg, "scripts", "pw_check.py")
        src = open(cpath, encoding="utf-8").read()
        src2 = src.replace("SUPPORT_THRESHOLD = 0.35", "SUPPORT_THRESHOLD = 0.0")
        open(cpath, "w", encoding="utf-8", newline="\n").write(src2)
        mut_work = os.path.join(td, "mut_work")
        shutil.copytree(work, mut_work)
        p = run(os.path.join(mut_pkg, "scripts", "pw_check.py"), "--work", mut_work)
        mut_checks = jload(os.path.join(mut_work, "checks.json"))
        mut_c6 = [r for r in mut_checks["claims"] if r["claim_id"] == "C6"][0]
        check("mutation_threshold0_flips_C6_supported",
              p.returncode == 0 and mut_c6["status"] == "supported",
              "mutant C6=%s" % mut_c6["status"])

        # P0 regressions: forged plan quote and wrong citation page must be caught.
        fq_in = make_citation_probe(
            os.path.join(td, "fakequote"), "selftest-fakequote-001",
            "Yield was 99.9% in the treated group.",
            {"key": "S1", "page": 4, "quote": "Yield was 99.9% in the treated group."})
        ok_fq, det_fq, chk_fq = run_fixture(td, "fakequote", fq_in)
        fq_row = (chk_fq.get("claims") or [{}])[0]
        check("forged_plan_quote_caught",
              ok_fq and fq_row.get("status") == "unsupported" and fq_row.get("severity") == "red" and
              any(x.get("code") == "quote_mismatch" for x in fq_row.get("reasons", [])),
              (ok_fq, det_fq, fq_row))
        wp_in = make_citation_probe(
            os.path.join(td, "wrongpage"), "selftest-wrongpage-001",
            "Yield was 92.4% in the treated group.",
            {"key": "S1", "page": 99})
        ok_wp, det_wp, chk_wp = run_fixture(td, "wrongpage", wp_in)
        wp_row = (chk_wp.get("claims") or [{}])[0]
        check("wrong_citation_page_caught",
              ok_wp and wp_row.get("status") == "unsupported" and wp_row.get("severity") == "red" and
              any(x.get("code") == "citation_page_mismatch" for x in wp_row.get("reasons", [])),
              (ok_wp, det_wp, wp_row))

        # Package hygiene
        files, total, maxf, bad_ext, pycache, symlinks = [], 0, (None, 0), [], [], []
        for dp, dn, fn in os.walk(PKG):
            if "__pycache__" in dn:
                pycache.append(dp)
            for f in fn:
                pth = os.path.join(dp, f)
                rel = os.path.relpath(pth, PKG).replace("\\", "/")
                files.append(rel)
                sz = os.path.getsize(pth)
                total += sz
                if sz > maxf[1]:
                    maxf = (rel, sz)
                if os.path.islink(pth):
                    symlinks.append(rel)
                if os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp",
                                                      ".bmp", ".tif", ".tiff", ".pdf", ".pptx",
                                                      ".docx", ".xlsx", ".pyc", ".zip"):
                    bad_ext.append(rel)
        check("pkg_count_le_50", len(files) <= 50, len(files))
        check("pkg_total_le_2mb", total <= 2 * 1024 * 1024, total)
        check("pkg_single_le_500kb", maxf[1] <= 500 * 1024, maxf)
        check("pkg_text_only_no_pycache", not bad_ext and not pycache and not symlinks,
              (bad_ext, pycache, symlinks))

    print("\n%d/%d checks passed%s" % (
        len(checks) - len(failures), len(checks),
        "" if not failures else " :: FAILED=" + ", ".join(x[0] for x in failures)))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
