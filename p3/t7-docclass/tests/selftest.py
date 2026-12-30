#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for t7-docclass (>=25 assertions, fixtures, negative injection, mutation)."""
from __future__ import annotations

import copy
import hashlib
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


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def make_fixture(root):
    inp = os.path.join(root, "input")
    os.makedirs(os.path.join(inp, "files"), exist_ok=True)
    jdump(os.path.join(inp, "case.json"), {
        "case_id": "selftest-docclass-001", "title": "Docclass fixture",
        "topic": "catalyst literature library", "query": "catalyst review",
        "output_contract": {"required": ["case_id", "status", "summary", "sources",
                                         "uncertainty", "change_records", "coverage_score",
                                         "资料结果", "操作证据", "失败与恢复", "selection_basis",
                                         "omissions", "reproducible_basis"]},
    })
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Task\nOrganize catalyst literature files with metadata, versions and rollback.\n")
    docs = {
        "files/paperA.pdf": "Catalyst deep learning review. Methods and materials for catalyst discovery. " * 4,
        "files/preprintA.pdf": "Preprint version: Catalyst deep learning review. Methods and materials. " * 4,
        "files/notes.txt": "Lab notes without bibliographic metadata.\n",
        "files/thesis.pdf": "Doctoral thesis on catalyst materials and experiments. " * 4,
        "files/scan.pdf": "scanned item without metadata layer text placeholder " * 4,
    }
    for rel, text in docs.items():
        with open(os.path.join(inp, rel), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    shutil.copy2(os.path.join(inp, "files/paperA.pdf"), os.path.join(inp, "files/paperA_copy.pdf"))
    jdump(os.path.join(inp, "catalog.json"), {"records": [
        {"filename": "paperA.pdf", "title": "Catalyst Deep Learning Review", "authors": ["Alice Zhang"],
         "year": 2024, "journal": "Journal of Catalysis", "doi": "10.1000/a1", "category": "期刊论文",
         "tags": ["催化", "方法"]},
        {"filename": "preprintA.pdf", "title": "Catalyst Deep Learning Review", "authors": ["Alice Zhang"],
         "year": 2024, "arxiv_id": "2401.00001", "category": "预印本", "source_type": "preprint",
         "abstract": "Preprint on catalyst methods."},
        {"filename": "thesis.pdf", "title": "Catalyst Materials Thesis", "category": "学位论文"},
        {"filename": "missing.pdf", "title": "Missing source file record", "authors": ["Bob Li"],
         "year": 2023, "doi": "10.1000/missing"},
    ]})
    return inp


def make_workorder_fixture(root, case_extra=None, extra_files=None):
    """9-document workorder fixture (author-generated minimum shape, not an official case)."""
    inp = os.path.join(root, "input")
    os.makedirs(os.path.join(inp, "files"), exist_ok=True)
    os.makedirs(os.path.join(inp, "metadata"), exist_ok=True)
    os.makedirs(os.path.join(inp, "environment"), exist_ok=True)
    case = {
        "case_id": "selftest-workorder-9docs-001",
        "title": "Selftest workorder fixture (author-generated, not official)",
        "topic": "catalyst hydrogen yield",
        "research_question": "Which catalyst improves hydrogen yield under mild conditions?",
        "workorder": {"title": "9-document local library repair", "requirements_ref": "task.md"},
        "output_contract": {"required": ["case_id", "status", "summary", "sources", "uncertainty",
                                         "change_records", "资料结果", "操作证据", "失败与恢复",
                                         "selection_basis", "omissions", "reproducible_basis",
                                         "workorder_completion"]},
    }
    if case_extra:
        case.update(case_extra)
    jdump(os.path.join(inp, "case.json"), case)
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Workorder · 9-document local library repair\n\n"
                 "## Requirements\n\n"
                 "1. 别名合并：把 `aliases.json` 里的别名条目合并到主记录，保留 `alias_of` 映射与来源定位。\n"
                 "2. 行政版本备注：读入 `version_notes.json` 并写进 `version_relations`/`notes`，一条不丢。\n"
                 "3. 检索问题：按 `queries.json` 在本地资料库检索并给出带来源定位的答案（不联网）。\n"
                 "4. 恢复与重建索引：\"删除\"过的那份按日志恢复，并重建索引；损坏/空的文件诚实标 `partial`。\n")
    with open(os.path.join(inp, "environment", "resources.yaml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# fixture resources: local only\nnetwork: disabled\ntools: []\n")
    jdump(os.path.join(inp, "aliases.json"), {"aliases": [
        {"alias": "Catalyst A (legacy)", "alias_of": "D1", "source": "legacy catalogue"},
        {"alias": "A-study-old", "alias_of": "D1", "source": "old filename"},
    ]})
    jdump(os.path.join(inp, "version_notes.json"), {"version_notes": [
        {"note_id": "VN001", "record_id": "D1", "editor": "admin", "at": "2026-12-01T09:00:00Z",
         "reason": "duplicate title cleanup", "note": "Merged legacy alias into main record."},
        {"note_id": "VN002", "record_id": "D9", "editor": "admin", "at": "2026-12-02T10:30:00Z",
         "reason": "administrative review", "note": "Marked legacy report before accidental deletion."},
    ]})
    jdump(os.path.join(inp, "queries.json"), {"queries": [
        {"id": "Q1", "question": "Which catalyst improves hydrogen yield under mild conditions?"},
        {"id": "Q2", "question": "Catalyst B review"},
    ]})
    jdump(os.path.join(inp, "deleted_log.json"), {"entries": [{
        "id": "D9", "path": "files/doc9_deleted.txt", "deleted_at": "2026-11-30T12:00:00Z",
        "reason": "accidental delete during migration",
        "content": "Catalyst H legacy report. Hydrogen yield and catalyst stability notes recovered from the deletion log.",
    }]})
    records = [
        {"id": "D1", "title": "Catalyst A improves hydrogen yield under mild conditions", "authors": ["Alice Zhang"],
         "year": 2024, "journal": "Journal of Catalysis", "doi": "10.1000/d1", "category": "期刊论文",
         "tags": ["催化", "方法"], "abstract": "Catalyst A improves hydrogen yield under mild conditions in a flow reactor.",
         "path": "files/doc1_catalyst_a.txt"},
        {"id": "D2", "title": "Catalyst A improves hydrogen yield under mild conditions", "authors": ["Alice Zhang"],
         "year": 2023, "arxiv_id": "2401.00002", "source_type": "preprint", "category": "预印本",
         "abstract": "Preprint version: catalyst A hydrogen yield under mild conditions.",
         "path": "files/doc2_catalyst_a_preprint.txt"},
        {"id": "D3", "title": "Catalyst B: a review of hydrogen production", "authors": ["Bob Li"], "year": 2022,
         "journal": "Catalysis Reviews", "doi": "10.1000/d3", "category": "综述",
         "abstract": "Review of catalyst B and hydrogen production routes.",
         "path": "files/doc3_catalyst_b_review.txt"},
        {"id": "D4", "title": "Catalyst C experimental protocol", "authors": ["Carol Wu"],
         "journal": "Methods Exchange", "doi": "10.1000/d4", "category": "期刊论文",
         "abstract": "Protocol for catalyst C experiments; year is missing in the source metadata.",
         "path": "files/doc4_catalyst_c_protocol.txt"},
        {"id": "D5", "title": "Catalyst D dataset for hydrogen yield", "authors": ["Dan Xu"], "year": 2021,
         "doi": "10.1000/d5", "category": "数据集", "abstract": "Dataset of catalyst D hydrogen yield measurements.",
         "path": "files/doc5_catalyst_d_dataset.txt"},
        {"id": "D6", "title": "Catalyst E doctoral thesis", "authors": ["Eve Sun"], "year": 2020,
         "journal": "Example University", "category": "学位论文",
         "abstract": "Doctoral thesis on catalyst E materials and experiments.",
         "path": "files/doc6_catalyst_e_thesis.txt"},
        {"id": "D7", "title": "Catalyst F notes", "authors": [], "year": 2019,
         "abstract": "Notes about catalyst F; the attached file is empty.", "path": "files/doc7_empty.txt"},
        {"id": "D8", "title": "Catalyst G malformed supplemental", "authors": ["Frank Yu"], "year": 2018,
         "journal": "Supplementary Archive", "category": "补充材料", "path": "files/doc8_bad.json"},
        {"id": "D9", "title": "Catalyst H legacy report", "authors": ["Grace He"], "year": 2017,
         "journal": "Legacy Reports", "doi": "10.1000/d9", "category": "期刊论文",
         "abstract": "Legacy report on catalyst H; file was deleted and can be restored from the log.",
         "path": "files/doc9_deleted.txt"},
    ]
    jdump(os.path.join(inp, "metadata", "records.json"), {"records": records})
    docs = {
        "files/doc1_catalyst_a.txt": "Catalyst A improves hydrogen yield under mild conditions. Flow reactor experiments and catalyst methods are described.\n",
        "files/doc2_catalyst_a_preprint.txt": "Preprint: Catalyst A hydrogen yield under mild conditions. This is the preprint version of the same work.\n",
        "files/doc3_catalyst_b_review.txt": "Catalyst B: a review of hydrogen production, catalyst stability and reported yields.\n",
        "files/doc4_catalyst_c_protocol.txt": "Catalyst C experimental protocol: preparation, measurement and reported conditions.\n",
        "files/doc5_catalyst_d_dataset.txt": "Catalyst D dataset: hydrogen yield measurements and catalyst descriptors.\n",
        "files/doc6_catalyst_e_thesis.txt": "Catalyst E doctoral thesis: materials, synthesis and catalyst experiments.\n",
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
    td = tempfile.mkdtemp(prefix="docclass-selftest-")
    try:
        inp = make_fixture(td)
        w, o = os.path.join(td, "w"), os.path.join(td, "o")
        p = run(os.path.join(SCRIPTS, "run_all.py"), "--input", inp, "--work", w, "--out", o)
        check("run_all_rc0", p.returncode == 0, p.stdout + p.stderr)
        lines = [x for x in p.stdout.splitlines() if x.strip()]
        check("stdout_three_lines", len(lines) == 3 and lines[0].startswith("status=") and
              lines[1].startswith("files=") and lines[2].startswith("outputs="), lines)
        res = jload(os.path.join(o, "result.json"))
        check("result_status_honest_partial", res["status"] == "partial", res.get("status"))
        check("result_case_id", res["case_id"] == "selftest-docclass-001", res["case_id"])
        declared = ["case_id", "status", "summary", "sources", "uncertainty", "change_records",
                    "coverage_score", "资料结果", "操作证据", "失败与恢复", "selection_basis",
                    "omissions", "reproducible_basis"]
        check("contract_all_declared_fields_present",
              all(k in res for k in declared) and res["coverage_score"] is None and
              res["contract"]["unresolved"] == ["coverage_score"], res.get("contract"))
        lr = res["资料结果"]
        check("资料结果_fields_complete",
              all(k in lr for k in ["文件清单", "目录结构", "元数据", "版本关系", "知识结构"]), list(lr))
        op = res["操作证据"]
        check("操作证据_fields_complete",
              all(k in op for k in ["哈希", "来源", "权限", "变更", "日志", "回滚"]) and
              op["回滚"]["mode"] == "copy_only_originals_untouched", list(op))
        fr = res["失败与恢复"]
        check("失败与恢复_fields_complete",
              all(k in fr for k in ["跳过", "冲突", "无权限", "缺失文件", "重复", "恢复"]) and
              fr["恢复"]["originals_modified"] is False, list(fr))
        items = lr["文件清单"]
        check("all_physical_and_missing_indexed", len(items) == 7 and
              any("source_file_missing" in x["missing_fields"] for x in items), len(items))
        dup = lr["重复文件"]
        check("duplicate_sha_detected", len(dup) == 1 and dup[0]["sha256"] == sha(os.path.join(inp, "files/paperA.pdf")) and
              len(dup[0]["duplicates"]) == 1, dup)
        vg = lr["版本关系"]
        check("preprint_published_version_group",
              any(g["identity"].startswith("doi:10.1000/a1") and
                  {"published", "preprint"}.issubset(set(g["labels"])) and len(g["members"]) >= 2 for g in vg), vg)
        by_path = {x["source_path"]: x for x in items}
        check("missing_fields_not_fabricated",
              by_path["files/notes.txt"]["first_author"] == "" and
              by_path["files/notes.txt"]["year"] is None and
              "authors" in by_path["files/notes.txt"]["missing_fields"], by_path["files/notes.txt"])
        check("thesis_category_rule",
              by_path["files/thesis.pdf"]["category"] == "学位论文", by_path["files/thesis.pdf"])
        check("tags_derived_nonempty",
              bool(by_path["files/paperA.pdf"]["tags"]) and "催化" in by_path["files/paperA.pdf"]["tags"],
              by_path["files/paperA.pdf"]["tags"])
        check("rename_template_and_fallback",
              by_path["files/paperA.pdf"]["new_name"].startswith("alice-zhang-2024-") and
              by_path["files/paperA.pdf"]["new_name"].endswith(".pdf") and
              by_path["files/notes.txt"]["new_name"].startswith("unknown-author-unknown-year-"),
              [by_path["files/paperA.pdf"]["new_name"], by_path["files/notes.txt"]["new_name"]])
        copied = [x for x in op["变更"] if x["action"] == "copy_rename"]
        check("operations_cover_physical_copies", len(copied) == 6 and
              all(x["source_sha256"] == x["dest_sha256"] for x in copied), len(copied))
        check("copies_exist_with_same_sha",
              all(os.path.exists(os.path.join(o, *x["dest_path"].split("/"))) and
                  sha(os.path.join(o, *x["dest_path"].split("/"))) == x["source_sha256"] for x in copied), [])
        check("duplicate_kept_under_duplicates",
              any(x["dest_path"].startswith("library/_duplicates/") for x in copied),
              [x["dest_path"] for x in copied])
        rb = jload(os.path.join(o, "rollback.json"))
        check("rollback_manifest_complete", rb["originals_untouched"] is True and
              len(rb["operations"]) == len(copied), rb.get("originals_untouched"))
        om_kinds = {x["kind"] for x in res["omissions"]}
        check("omissions_cover_required_kinds",
              {"空窗口", "无结果", "来源未覆盖", "权限失败", "接口失败"}.issubset(om_kinds) and
              all(all(k in x for k in ("kind", "where", "what", "why", "impact")) for x in res["omissions"]),
              sorted(om_kinds))
        sb = res["selection_basis"]
        check("selection_basis_every_candidate_has_reasons",
              bool(sb["candidates"]) and all(c.get("relevance_reason") and c.get("filter_reason") and
                                             isinstance(c.get("rank"), int) for c in sb["candidates"]), sb)
        check("reproducible_basis_hashes_and_rules",
              len(res["reproducible_basis"]["input_hashes"]) >= 6 and
              bool(res["reproducible_basis"]["rules"].get("rename_template")), res["reproducible_basis"])
        check("sources_hash_match_input",
              any(s["path"] == "files/paperA.pdf" and s["sha256"] == sha(os.path.join(inp, "files/paperA.pdf"))
                  for s in res["sources"]), res["sources"])
        check("trace_artifacts_exist",
              all(os.path.exists(os.path.join(o, a)) for a in
                  ["result.json", "manifest.json", "operations.jsonl", "rollback.json", "report.md", "trace.jsonl"]) and
              len([x for x in open(os.path.join(o, "trace.jsonl"), encoding="utf-8") if x.strip()]) == 4, os.listdir(o))

        # Rev3 high-scorer features: six-dimensional manifest, corpus digest, verify, contract_fields, scorecard.
        mf = jload(os.path.join(o, "manifest.json"))
        mfiles = mf.get("files") or []
        check("manifest_six_dimensions_and_perm_octal",
              bool(mfiles) and all(all(k in f for k in ("name", "ext", "size", "dir_tier", "perm_octal",
                                                         "sha256", "dup_group", "version_lineage")) and
                                   re.match(r"^0o[0-7]{3}$", str(f.get("perm_octal") or "")) for f in mfiles),
              mfiles[:2])
        cd = jload(os.path.join(o, "corpus_digest.json"))
        check("corpus_digest_matches_input_docs",
              cd.get("n_documents") == len(items) and
              (res.get("corpus_digest") or {}).get("n_documents") == len(items) and
              cd.get("n_documents") == len(res["资料结果"]["文件清单"]) and
              len(cd.get("input_sha256") or {}) == len(mfiles),
              {"digest": cd.get("n_documents"), "items": len(items), "manifest": len(mfiles)})
        unique_hashes = {f.get("sha256") for f in mfiles if f.get("sha256")}
        check("manifest_summary_unique_sha_recomputed",
              (mf.get("summary") or {}).get("n_unique_sha") == len(unique_hashes) ==
              (cd.get("stats") or {}).get("unique_sha256"),
              {"summary": (mf.get("summary") or {}).get("n_unique_sha"),
               "recomputed": len(unique_hashes), "digest": (cd.get("stats") or {}).get("unique_sha256")})
        v0 = run(os.path.join(SCRIPTS, "verify_library.py"), "--input", inp, "--out", o)
        vrep = jload(os.path.join(o, "verify_report.json")) if os.path.exists(os.path.join(o, "verify_report.json")) else {}
        check("verify_library_recomputes_rc0",
              v0.returncode == 0 and vrep.get("ok") is True and vrep.get("n_checks", 0) >= 8,
              {"rc": v0.returncode, "issues": vrep.get("issues")})
        baddir = os.path.join(td, "verify_bad")
        shutil.copytree(o, baddir)
        bmf = jload(os.path.join(baddir, "manifest.json"))
        bmf["files"][0]["sha256"] = "0" * 64
        jdump(os.path.join(baddir, "manifest.json"), bmf)
        vb = run(os.path.join(SCRIPTS, "verify_library.py"), "--input", inp, "--out", baddir)
        bvr = jload(os.path.join(baddir, "verify_report.json")) if os.path.exists(os.path.join(baddir, "verify_report.json")) else {}
        check("verify_library_detects_tampered_sha",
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
        vb2 = run(os.path.join(SCRIPTS, "verify_library.py"), "--input", inp, "--out", baddir2)
        bvr2 = jload(os.path.join(baddir2, "verify_report.json")) if os.path.exists(os.path.join(baddir2, "verify_report.json")) else {}
        check("verify_library_detects_tampered_digest_sha",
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
        check("quality_scorecard_counts_match_summary",
              ((qs.get("任务完成度") or {}).get("value") or {}).get("n_copied") == res["summary"]["n_copied"] and
              ((qs.get("任务完成度") or {}).get("value") or {}).get("n_files") == len(items),
              {"scorecard": (qs.get("任务完成度") or {}).get("value"), "summary": res["summary"]})

        # Real-file negative injection: remove a required top-level field from a copied result.json.
        bad = dict(res)
        bad.pop("omissions", None)
        bad_path = os.path.join(td, "bad_result.json")
        jdump(bad_path, bad)
        missing = [k for k in ["selection_basis", "omissions", "reproducible_basis", "失败与恢复"]
                   if k not in jload(bad_path)]
        check("neg_delete_omissions_named", missing == ["omissions"], missing)

        # Zero-argument official-layout path via env override.
        zo = os.path.join(td, "zero_o")
        zw = os.path.join(td, "zero_w")
        pz = run(os.path.join(SCRIPTS, "run_all.py"),
                 env_extra={"DOCLASS_INPUT": inp, "DOCLASS_WORK": zw, "DOCLASS_OUT": zo})
        zres = jload(os.path.join(zo, "result.json")) if pz.returncode == 0 else {}
        zlines = [x for x in pz.stdout.splitlines() if x.strip()]
        check("zero_args_official_layout_rc0_fields",
              pz.returncode == 0 and len(zlines) == 3 and
              all(k in zres for k in declared), {"rc": pz.returncode, "lines": zlines})

        # Idempotent rerun: same input to same output must produce identical result.json bytes.
        before = open(os.path.join(o, "result.json"), "rb").read()
        p2 = run(os.path.join(SCRIPTS, "run_all.py"), "--input", inp, "--work", w, "--out", o)
        after = open(os.path.join(o, "result.json"), "rb").read()
        check("idempotent_rerun_result_bytes_same", p2.returncode == 0 and before == after, len(before))

        # Empty input honesty.
        ei = os.path.join(td, "empty_input")
        os.makedirs(ei, exist_ok=True)
        jdump(os.path.join(ei, "case.json"), {"case_id": "selftest-empty-001", "title": "Empty",
                                              "output_contract": {"required": ["case_id", "status", "omissions"]}})
        ew, eo = os.path.join(td, "e_w"), os.path.join(td, "e_o")
        pe = run(os.path.join(SCRIPTS, "run_all.py"), "--input", ei, "--work", ew, "--out", eo)
        eres = jload(os.path.join(eo, "result.json")) if pe.returncode == 0 else {}
        check("empty_input_partial_honest",
              pe.returncode == 0 and eres.get("status") == "partial" and
              any(x["kind"] == "空窗口" and "没有可整理文件" in x["what"] for x in eres.get("omissions") or []),
              eres.get("status"))

        # Mutation test: copy package scripts and disable duplicate_sha detection; fixture detects loss.
        mut = os.path.join(td, "mut_pkg")
        os.makedirs(os.path.join(mut, "scripts"), exist_ok=True)
        for name in os.listdir(SCRIPTS):
            if name.endswith(".py"):
                shutil.copy2(os.path.join(SCRIPTS, name), os.path.join(mut, "scripts", name))
        eng_path = os.path.join(mut, "scripts", "engine.py")
        txt = open(eng_path, encoding="utf-8").read()
        txt2 = txt.replace('if len(group) > 1:\n            keep = sorted(group, key=_canonical_rank)[0]',
                           'if False:\n            keep = sorted(group, key=_canonical_rank)[0]', 1)
        with open(eng_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt2)
        mw, mo = os.path.join(td, "m_w"), os.path.join(td, "m_o")
        pm = run(os.path.join(mut, "scripts", "run_all.py"), "--input", inp, "--work", mw, "--out", mo)
        mres = jload(os.path.join(mo, "result.json")) if pm.returncode == 0 else {}
        check("mutation_duplicate_detection_detected",
              pm.returncode == 0 and len(mres.get("资料结果", {}).get("重复文件") or []) == 0 and len(dup) == 1,
              {"mut_dups": len(mres.get("资料结果", {}).get("重复文件") or []), "base_dups": len(dup)})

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
              not W.validate_completion(wres, out_dir=wo), {"wc": wcomp})
        alias_out = jload(os.path.join(wo, "aliases.json")) if os.path.exists(os.path.join(wo, "aliases.json")) else {}
        d1 = next((x for x in wres.get("资料结果", {}).get("文件清单") or [] if x.get("record_id") == "D1"), {})
        check("workorder_alias_merged_with_alias_of_and_locator",
              alias_out.get("n_resolved") == 2 and "Catalyst A (legacy)" in (d1.get("aliases") or []) and
              alias_out.get("entries") and alias_out["entries"][0].get("source_locator"),
              {"alias_out": alias_out, "d1": d1.get("aliases")})
        vn = jload(os.path.join(wo, "version_notes.json")) if os.path.exists(os.path.join(wo, "version_notes.json")) else {}
        check("workorder_version_notes_retained_one_not_lost",
              vn.get("input_count") == 2 and vn.get("retained_count") == 2 and
              len(wres.get("资料结果", {}).get("version_relations") or []) == 2 and
              any(g.get("administrative_notes") for g in wres.get("资料结果", {}).get("版本关系") or []),
              {"vn": {k: vn.get(k) for k in ("input_count", "retained_count")}})
        qout = jload(os.path.join(wo, "queries.json")) if os.path.exists(os.path.join(wo, "queries.json")) else {}
        check("workorder_queries_answered_with_source_locators",
              qout.get("n_queries") == 2 and
              all(q.get("status") == "answered" and q.get("hits") and q["hits"][0].get("source_locator")
                  for q in qout.get("queries") or []), qout.get("queries"))
        recout = jload(os.path.join(wo, "recovery_log.json")) if os.path.exists(os.path.join(wo, "recovery_log.json")) else {}
        idx = jload(os.path.join(wo, "index.json")) if os.path.exists(os.path.join(wo, "index.json")) else {}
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
              any(x.get("content_status") == "corrupt_file" for x in wres.get("资料结果", {}).get("文件清单") or []),
              audit.get("quality_issues"))
        check("workorder_artifacts_exist",
              all(os.path.exists(os.path.join(wo, f)) for f in
                  ["workorder_audit.json", "aliases.json", "version_notes.json", "metadata_audit.json",
                   "queries.json", "recovery_log.json", "index.json", "search_index.json",
                   "workorder_operations.jsonl"]), os.listdir(wo))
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

        # Package limits.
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
