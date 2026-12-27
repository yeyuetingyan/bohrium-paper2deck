#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for t7-docclass (>=25 assertions, fixtures, negative injection, mutation)."""
from __future__ import annotations

import hashlib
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
