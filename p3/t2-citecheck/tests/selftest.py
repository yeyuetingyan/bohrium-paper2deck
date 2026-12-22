#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for the citecheck Skill.

Runs the full pipeline on generated fixtures (positive + two required reverse
examples), performs negative output injections and a source-code mutation,
and checks package hygiene. Prints an assertion count and exits non-zero on any
failure.
"""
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
    p = subprocess.run([PY, "-B", script] + [str(a) for a in args],
                       cwd=cwd, env=ENV, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p


def make_fixture(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp, exist_ok=True)
    jsave(os.path.join(inp, "case.json"), {
        "case_id": "selftest-cite-001",
        "task": "核验每条 claim 的引用、页码与数字是否支持。",
        "output_contract": ["case_id", "status", "findings", "claims", "sources",
                            "summary", "uncertainty", "checks", "report", "custom_field"],
    })
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8") as f:
        f.write("# 任务\n逐条核验 manuscript.md 的引用支持、页码与数字。\n")
    with open(os.path.join(inp, "manuscript.md"), "w", encoding="utf-8") as f:
        f.write(
            "# Draft\n\n"
            "Treatment increased yield by 25% compared with the control [S1].\n\n"
            "A lunar sample contained 7.5% helium [S404].\n\n"
            "The catalyst reduced the activation energy by 0.4 eV [S2, p. 1].\n\n"
            "Bananas are rich in potassium [S1].\n"
        )
    jsave(os.path.join(inp, "sources.json"), [
        {"id": "S1", "title": "Synthetic yield trial", "authors": "Demo Author", "year": 2024,
         "pages": [{"page": 1,
                    "text": "Treatment increased yield by 25% compared with the control in the synthetic trial."}]},
        {"id": "S2", "title": "Synthetic catalyst study", "authors": "Demo Author", "year": 2025,
         "pages": [
             {"page": 1, "text": "The catalyst was prepared by calcination at 500 C."},
             {"page": 2, "text": "The catalyst reduced the activation energy by 0.4 eV relative to the blank."},
         ]},
    ])
    return inp


def make_meta_input(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp, exist_ok=True)
    jsave(os.path.join(inp, "case.json"), {"case_id": "selftest-meta-001"})
    open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write("# 任务\n核验引用。\n")
    open(os.path.join(inp, "manuscript.md"), "w", encoding="utf-8").write(
        "A lunar sample contained 7.5% helium [M1].\n")
    jsave(os.path.join(inp, "sources.json"), [
        {"id": "M1", "title": "Metadata only entry", "authors": "Demo Author", "year": 2020},
        {"id": "M2", "title": "Unrelated full text",
         "pages": [{"page": 1,
                    "text": "Treatment increased yield by 25% compared with the control."}]},
    ])
    return inp


def make_at_input(root):
    inp = os.path.join(root, "input")
    os.makedirs(inp, exist_ok=True)
    jsave(os.path.join(inp, "case.json"), {"case_id": "selftest-at-001"})
    open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write("# 任务\n核验 @key。\n")
    open(os.path.join(inp, "manuscript.md"), "w", encoding="utf-8").write(
        "Treatment increased yield by 25% compared with the control @S1.\n")
    jsave(os.path.join(inp, "sources.json"), [
        {"id": "S1", "title": "Synthetic yield trial",
         "pages": [{"page": 1,
                    "text": "Treatment increased yield by 25% compared with the control."}]},
    ])
    return inp


def make_sixcat_input(root):
    """Explicit six-category fixture: each official category must be judgeable."""
    inp = os.path.join(root, "input")
    os.makedirs(inp, exist_ok=True)
    cats = ["fact_check", "citation_support", "method_design",
            "statistical_reporting", "argument_chain", "academic_norms"]
    claims = [{
        "id": "K%d" % (i + 1),
        "text": "Claim %d reports a result [S1]." % (i + 1),
        "category": cat,
        "citations": [{"key": "S1", "page": 1}],
    } for i, cat in enumerate(cats)]
    jsave(os.path.join(inp, "case.json"), {
        "case_id": "selftest-sixcat-001",
        "claims": claims,
        "sources": [{"id": "S1", "title": "Six category source",
                     "pages": [{"page": 1, "text": "An unrelated statement about a different system."}]}],
    })
    open(os.path.join(inp, "task.md"), "w", encoding="utf-8").write("# 任务\n六类问题分类。\n")
    return inp


def main():
    failures = []
    checks = []

    def check(name, cond, detail=""):
        checks.append(name)
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(detail)) if detail and not cond else ""))
        if not cond:
            failures.append((name, detail))

    with tempfile.TemporaryDirectory(prefix="citecheck-selftest-") as td:
        inp = make_fixture(td)
        work = os.path.join(td, "work")
        out = os.path.join(td, "output")
        for script, args in [
            ("cite_prep.py", ["--input", inp, "--work", work]),
            ("cite_verify.py", ["--work", work]),
            ("cite_check.py", ["--work", work]),
            ("cite_assemble.py", ["--input", inp, "--work", work, "--out", out]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            check("pipeline_%s_rc0" % script, p.returncode == 0, p.stderr[-400:] + p.stdout[-200:])

        checklist = jload(os.path.join(work, "checklist.json"))
        result = jload(os.path.join(out, "result.json"))
        findings = {f["claim_id"]: f for f in checklist["findings"]}
        check("three_or_more_findings", len(findings) >= 4, len(findings))
        check("C1_supported", findings["C1"]["verdict"] == "supported" and
              findings["C1"]["page"] == 1 and "25%" in (findings["C1"]["quote"] or ""),
              findings["C1"])
        check("C2_fabricated_named",
              findings["C2"]["issue_type"] == "fabricated_citation" and
              findings["C2"]["verdict"] == "not_verified" and
              findings["C2"]["source"] == "S404",
              findings["C2"])
        check("C3_page_mismatch_named",
              findings["C3"]["issue_type"] == "page_mismatch" and
              findings["C3"]["verdict"] == "partially_supported" and
              findings["C3"]["evidence"].get("matched_page") == 2 and
              findings["C3"]["evidence"].get("cited_page") == 1,
              findings["C3"])
        check("C4_unsupported_named",
              findings["C4"]["verdict"] == "not_supported" and
              findings["C4"]["issue_type"] == "unsupported_claim",
              findings["C4"])
        check("result_status_ok", result.get("status") == "ok", result.get("status"))
        check("contract_fields_mirrored",
              result.get("case_id") == "selftest-cite-001" and
              "custom_field" in result and result.get("contract", {}).get("unresolved") == ["custom_field"],
              result.get("contract"))
        check("report_names_negative_claims",
              all(x in open(os.path.join(out, "report.md"), encoding="utf-8").read()
                  for x in ("lunar sample", "activation energy", "Bananas")),
              "report missing one of the negative claims")
        check("check_rc0", jload(os.path.join(work, "checks.json"))["status"] == "pass")
        official_fields = ("location", "original_text", "verdict", "severity", "suggestion",
                           "category", "categories", "citation_exists", "citation_supports",
                           "verbatim_quote")
        check("official_checklist_fields",
              all(all(k in f for k in official_fields) for f in checklist["findings"]) and
              findings["C1"]["citation_exists"] is True and findings["C1"]["citation_supports"] is True and
              findings["C2"]["citation_exists"] is False and findings["C2"]["citation_supports"] is False and
              findings["C3"]["citation_exists"] is True and findings["C3"]["citation_supports"] is False and
              len(result.get("itemized_checklist") or []) == len(checklist["findings"]) and
              all(x in open(os.path.join(out, "report.md"), encoding="utf-8").read()
                  for x in ("修改建议", "引用存在", "引用支持")),
              (findings["C1"], findings["C2"], findings["C3"], result.get("itemized_checklist")))

        # Official six-category fixture: summary must expose all six categories.
        six_in = make_sixcat_input(os.path.join(td, "six"))
        six_work = os.path.join(td, "sixwork")
        six_ok = True
        six_detail = ""
        for script, args in [
            ("cite_prep.py", ["--input", six_in, "--work", six_work]),
            ("cite_verify.py", ["--work", six_work]),
            ("cite_check.py", ["--work", six_work]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            if p.returncode != 0:
                six_ok = False
                six_detail += "%s rc=%s %s" % (script, p.returncode, (p.stdout + p.stderr)[-200:])
        six_cl = jload(os.path.join(six_work, "checklist.json")) if os.path.exists(
            os.path.join(six_work, "checklist.json")) else {}
        six_counts = (six_cl.get("summary") or {}).get("category_counts") or {}
        six_cats = ["fact_check", "citation_support", "method_design",
                    "statistical_reporting", "argument_chain", "academic_norms"]
        check("six_categories_all_judgeable",
              six_ok and all(six_counts.get(k, 0) >= 1 for k in six_cats) and
              all((six_cl.get("summary") or {}).get("categories", {}).get(k) for k in six_cats),
              (six_ok, six_detail, six_counts))

        # Negative injection 1: pretend the fabricated citation is supported.
        bad_work = os.path.join(td, "bad_work")
        shutil.copytree(work, bad_work)
        bad = jload(os.path.join(bad_work, "checklist.json"))
        for f in bad["findings"]:
            if f["claim_id"] == "C2":
                f["verdict"] = "supported"
                f["issue_type"] = "none"
        jsave(os.path.join(bad_work, "checklist.json"), bad)
        p = run(os.path.join(SCRIPTS, "cite_check.py"), "--work", bad_work)
        bad_out = p.stdout + p.stderr
        check("neg_injected_supported_fabricated_caught",
              p.returncode != 0 and "C2" in bad_out and
              ("supported_requires_real_evidence" in bad_out or
               "fabricated" in bad_out.lower() or "source_missing" in bad_out),
              "rc=%s out=%s" % (p.returncode, bad_out[-400:]))

        # Negative injection 2: remove the quote from a supported finding.
        bad2 = os.path.join(td, "bad_work2")
        shutil.copytree(work, bad2)
        b2 = jload(os.path.join(bad2, "checklist.json"))
        for f in b2["findings"]:
            if f["claim_id"] == "C1":
                f["quote"] = ""
        jsave(os.path.join(bad2, "checklist.json"), b2)
        p = run(os.path.join(SCRIPTS, "cite_check.py"), "--work", bad2)
        check("neg_injected_empty_quote_caught",
              p.returncode != 0 and "quote" in (p.stdout + p.stderr).lower(),
              "rc=%s out=%s" % (p.returncode, (p.stdout + p.stderr)[-300:]))

        # Mutation test: copy package, lower support threshold to 0; C4 must flip.
        mut_pkg = os.path.join(td, "mut_pkg")
        shutil.copytree(PKG, mut_pkg)
        vpath = os.path.join(mut_pkg, "scripts", "cite_verify.py")
        src = open(vpath, encoding="utf-8").read()
        src2 = src.replace("SUPPORT_THRESHOLD = 0.55", "SUPPORT_THRESHOLD = 0.0")
        src2 = src2.replace("PARTIAL_THRESHOLD = 0.30", "PARTIAL_THRESHOLD = 0.0")
        open(vpath, "w", encoding="utf-8", newline="\n").write(src2)
        mut_work = os.path.join(td, "mut_work")
        shutil.copytree(os.path.join(td, "work"), mut_work)
        # use fixture materials already generated; only re-run mutant verify
        p = run(os.path.join(mut_pkg, "scripts", "cite_verify.py"), "--work", mut_work)
        mut_checklist = jload(os.path.join(mut_work, "checklist.json"))
        mut_c4 = [f for f in mut_checklist["findings"] if f["claim_id"] == "C4"][0]
        check("mutation_threshold0_flips_C4_supported",
              p.returncode == 0 and mut_c4["verdict"] == "supported",
              "mutant C4=%s" % mut_c4["verdict"])

        # Regression: metadata-only sources.json entry must never read the JSON container as full text.
        meta_in = make_meta_input(os.path.join(td, "meta"))
        mwork, mout = os.path.join(td, "mwork"), os.path.join(td, "mout")
        okmeta = True
        mdetail = ""
        for script, args in [
            ("cite_prep.py", ["--input", meta_in, "--work", mwork]),
            ("cite_verify.py", ["--work", mwork]),
            ("cite_check.py", ["--work", mwork]),
            ("cite_assemble.py", ["--input", meta_in, "--work", mwork, "--out", mout]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            if p.returncode != 0:
                okmeta = False
                mdetail += "%s rc=%s %s" % (script, p.returncode, (p.stdout + p.stderr)[-200:])
        mtr = jload(os.path.join(mwork, "materials.json")) if os.path.exists(os.path.join(mwork, "materials.json")) else {}
        mcl = jload(os.path.join(mwork, "checklist.json")) if os.path.exists(os.path.join(mwork, "checklist.json")) else {}
        msrc = [s for s in mtr.get("sources") or [] if s["source_id"] == "M1"]
        msrc2 = [s for s in mtr.get("sources") or [] if s["source_id"] == "M2"]
        mfind = [f for f in mcl.get("findings") or [] if f.get("claim_id") == "C1"]
        check("metadata_only_source_not_read_as_container_text",
              okmeta and len(msrc) == 1 and msrc[0]["full_text_available"] is False and
              len(msrc2) == 1 and msrc2[0]["full_text_available"] is True and
              msrc2[0]["path"] == "sources.json" and bool(msrc2[0]["sha256"]) and
              len(mfind) == 1 and mfind[0]["issue_type"] == "source_text_missing" and
              mfind[0]["verdict"] == "not_verified",
              (okmeta, mdetail, msrc, msrc2, mfind))

        # Regression: trailing sentence period after @key must not become part of the key.
        at_in = make_at_input(os.path.join(td, "at"))
        awork = os.path.join(td, "awork")
        for script, args in [
            ("cite_prep.py", ["--input", at_in, "--work", awork]),
            ("cite_verify.py", ["--work", awork]),
            ("cite_check.py", ["--work", awork]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            check("atkey_%s_rc0" % script, p.returncode == 0, p.stdout[-200:] + p.stderr[-200:])
        amat = jload(os.path.join(awork, "materials.json"))
        akeys = [c["key"] for c in amat["manuscript"]["claims"][0]["citations"]]
        acl = jload(os.path.join(awork, "checklist.json"))
        check("atkey_trailing_period_not_in_key",
              akeys == ["S1"] and acl["findings"][0]["verdict"] == "supported",
              (akeys, acl.get("findings")))

        # Negative injection 3: supported quote moved to wrong reported page.
        bad3 = os.path.join(td, "bad_page")
        shutil.copytree(os.path.join(td, "work"), bad3)
        b3 = jload(os.path.join(bad3, "checklist.json"))
        for f in b3["findings"]:
            if f["claim_id"] == "C1":
                f["page"] = 2
        jsave(os.path.join(bad3, "checklist.json"), b3)
        p = run(os.path.join(SCRIPTS, "cite_check.py"), "--work", bad3)
        out = p.stdout + p.stderr
        check("neg_supported_wrong_page_caught",
              p.returncode != 0 and "reported_page_not_where_quote_occurs" in out and "C1" in out,
              "rc=%s out=%s" % (p.returncode, out[-300:]))

        # Negative injection 4: delete the fabricated-citation finding.
        bad4 = os.path.join(td, "bad_deleted")
        shutil.copytree(os.path.join(td, "work"), bad4)
        b4 = jload(os.path.join(bad4, "checklist.json"))
        b4["findings"] = [f for f in b4["findings"] if f["claim_id"] != "C2"]
        jsave(os.path.join(bad4, "checklist.json"), b4)
        p = run(os.path.join(SCRIPTS, "cite_check.py"), "--work", bad4)
        out = p.stdout + p.stderr
        check("neg_deleted_finding_caught",
              p.returncode != 0 and "claim_findings_complete" in out and "C2" in out,
              "rc=%s out=%s" % (p.returncode, out[-300:]))

        # Negative injection 5: claim-level severity/verdict drifts from findings.
        bad5 = os.path.join(td, "bad_claimagg")
        shutil.copytree(os.path.join(td, "work"), bad5)
        b5 = jload(os.path.join(bad5, "checklist.json"))
        for c in b5["claims"]:
            if c["claim_id"] == "C2":
                c["severity"] = "low"
        jsave(os.path.join(bad5, "checklist.json"), b5)
        p = run(os.path.join(SCRIPTS, "cite_check.py"), "--work", bad5)
        out = p.stdout + p.stderr
        check("neg_claim_severity_drift_caught",
              p.returncode != 0 and "claim_verdict_consistent" in out and "C2" in out,
              "rc=%s out=%s" % (p.returncode, out[-300:]))

        # Package hygiene (text only, limits, no pycache)
        files = []
        total = 0
        maxf = (None, 0)
        bad_ext = []
        pycache = []
        symlinks = []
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
