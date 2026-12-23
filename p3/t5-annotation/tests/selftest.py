#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/selftest.py — annotation/knowledge self-test: 4 fixture instances/3 classes, negative injection, mutation, hygiene."""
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
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:360]})


def jread(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def jwrite(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def w(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run(args):
    p = subprocess.run([PY, "-B"] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


ARTICLE = """# 自检论文（合成材料）

--- page 1 ---

## Introduction

Alpha inhibitor reduced tumor growth by 45% in mice. Earlier reports described a weaker effect.

--- page 2 ---

## Methods

The trial enrolled 60 patients and measured progression-free survival for 12 months.

--- page 3 ---

## Discussion

The authors conclude that alpha inhibitor should replace standard care. Long-term safety data are still missing.
"""


def build_fixture(root, boundary=False, bad_annotation_quote=False, bad_evidence_quote=False):
    inp = os.path.join(root, "input")
    w(os.path.join(inp, "case.json"), json.dumps({
        "case_id": "selftest-" + ("boundary" if boundary else "good"),
        "output_contract": {"annotations": None, "entries": None, "links": None,
                            "conflicts": None, "duplicates": None, "search_index": None}}, ensure_ascii=False))
    w(os.path.join(inp, "task.md"), "# 任务\n把批注与笔记整理成可检索知识条目。\n")
    w(os.path.join(inp, "materials", "article.md"), ARTICLE)
    if boundary:
        w(os.path.join(inp, "materials", "article_copy.md"), ARTICLE)
        w(os.path.join(inp, "materials", "z_extra.txt"), "")
    anns = [
        {"annotation_id": "A1", "doc": "materials/article.md", "page": 1,
         "quote": "Alpha inhibitor reduced tumor growth by 45% in mice." if not bad_annotation_quote else "Alpha inhibitor reduced tumor growth by 46% in mice.",
         "type": "highlight", "color": "yellow", "note": "疗效主结果", "tags": ["efficacy", "mice"]},
        {"annotation_id": "A2", "doc": "materials/article.md", "page": 2,
         "quote": "The trial enrolled 60 patients and measured progression-free survival for 12 months.",
         "type": "underline", "color": "blue", "note": "方法/样本量", "tags": ["method", "trial"]},
        {"annotation_id": "A3", "doc": "materials/article.md", "page": 3,
         "quote": "The authors conclude that alpha inhibitor should replace standard care.",
         "type": "margin", "color": "gray", "note": "作者结论，需限定", "tags": ["discussion", "claim"]},
        {"annotation_id": "A4", "doc": "materials/article.md", "page": 3,
         "quote": "Long-term safety data are still missing.",
         "type": "handwriting", "color": "red", "note": "手写批注：安全数据缺失", "tags": ["gap", "safety"]},
    ]
    if boundary:
        anns.append({"annotation_id": "A5", "doc": "materials/article.md", "page": 3,
                     "quote": "The authors conclude that alpha inhibitor should replace standard care.",
                     "type": "highlight", "color": "blue", "note": "重复批注副本", "tags": ["discussion", "claim"]})
    jwrite(os.path.join(inp, "annotations.json"), anns)
    ev_bad = [{"doc_id": "D001", "locator": "p001", "page": 1,
               "quote": "This quote is not in the paragraph at all."}] if bad_evidence_quote else None
    notes = {
        "entries": [
            {"entry_id": "K1", "title": "Alpha inhibitor efficacy", "summary": "小鼠模型中 alpha inhibitor 使肿瘤生长降低 45%；患者试验纳入 60 人并测量 12 个月 PFS。",
             "topics": ["alpha", "efficacy"], "tags": ["efficacy", "trial"], "entities": ["alpha inhibitor"],
             "status": "supported",
             "claims": [
                 {"claim_id": "C1", "text": "小鼠模型中肿瘤生长降低 45%。", "annotation_ids": ["A1"], "status": "supported"},
                 {"claim_id": "C2", "text": "患者试验纳入 60 人并测量 12 个月 PFS。", "annotation_ids": ["A2"], "status": "supported"}]},
            {"entry_id": "K2", "title": "Safety evidence gap", "summary": "作者结论需限定，长期安全数据仍缺失。",
             "topics": ["safety", "gap"], "tags": ["gap", "safety"], "entities": ["alpha inhibitor"],
             "status": "inference",
             "claims": [
                 {"claim_id": "C3", "text": "作者结论超出长期安全数据范围，安全性仍待验证。",
                  "annotation_ids": ["A3", "A4"],
                  "evidence": ev_bad, "status": "inference"}]}],
        "links": [{"link_id": "L1", "from": "K1", "to": "K2", "basis": "shared_topic",
                   "evidence": [{"annotation_id": "A4"}]}],
        "conflicts": [],
        "duplicates": [],
        "missing": [],
    }
    if boundary:
        notes["conflicts"] = [{"conflict_id": "CF1", "statement": "批注对结论强度存在冲突：一条称可替代标准治疗，另一条提示安全数据缺失。",
                               "entry_ids": ["K1", "K2"],
                               "evidence": [{"annotation_id": "A3"}, {"annotation_id": "A4"}]}]
    jwrite(os.path.join(inp, "notes.json"), notes)
    return inp


def pipeline(inp, work, out):
    rcs = []
    for name, args in [
        ("an_prep.py", ["--input", inp, "--work", work]),
        ("an_build.py", ["--work", work]),
        ("an_check.py", ["--work", work]),
        ("an_assemble.py", ["--work", work, "--out", out]),
    ]:
        rc, _, _ = run([os.path.join(SCRIPTS, name)] + args)
        rcs.append(rc)
    return rcs


def count_files():
    n, total, mx, bad, pyc = 0, 0, 0, [], []
    for dp, dn, fn in os.walk(PKG):
        if "__pycache__" in dn:
            pyc.append(dp)
        for f in fn:
            p = os.path.join(dp, f); n += 1
            sz = os.path.getsize(p); total += sz; mx = max(mx, sz)
            if os.path.splitext(f)[1].lower() in (".png", ".jpg", ".pdf", ".docx", ".pptx", ".zip", ".pyc"):
                bad.append(os.path.relpath(p, PKG))
    return n, total, mx, bad, pyc


def main():
    with tempfile.TemporaryDirectory(prefix="an-selftest-") as td:
        # A good
        a = os.path.join(td, "good"); inp = build_fixture(a)
        work, out = os.path.join(a, "work"), os.path.join(a, "out")
        rcs = pipeline(inp, work, out)
        res = jread(os.path.join(out, "result.json"))
        add("A1 prep/build/check/assemble rc0", rcs == [0, 0, 0, 0], rcs)
        add("A2 status ok and 13/13 checks pass", res.get("status") == "ok" and
            all(c["status"] == "pass" for c in res.get("checks", [])), (res.get("status"), res.get("failed_hard")))
        add("A3 annotation types/colors preserved", res["result"]["annotation_types"] ==
            {"highlight": 1, "underline": 1, "margin": 1, "handwriting": 1, "other": 0},
            res["result"].get("annotation_types"))
        add("A4 entries/links/missing/conflicts counts", res["result"]["entries"] == 2 and res["result"]["links"] == 1 and
            res["result"]["missing"] == 0 and res["result"]["conflicts"] == 0, res["result"])
        add("A5 6 output files present", all(os.path.exists(os.path.join(out, f)) for f in
            ("result.json", "knowledge_entries.json", "knowledge_entries.csv", "annotations.csv", "search_index.json", "report.md")),
            sorted(os.listdir(out)))
        add("A6 contract root fields mirror", all(k in res for k in ("annotations", "entries", "links", "conflicts", "duplicates", "search_index")),
            [k for k in ("annotations", "entries", "links", "conflicts", "duplicates", "search_index") if k not in res])
        rc_s, so_s, _ = run([os.path.join(SCRIPTS, "an_search.py"), "--work", work, "--query", "efficacy"])
        search = json.loads(so_s) if so_s.strip().startswith("{") else {}
        rc_zh, so_zh, _ = run([os.path.join(SCRIPTS, "an_search.py"), "--work", work, "--query", "小鼠"])
        search_zh = json.loads(so_zh) if so_zh.strip().startswith("{") else {}
        add("A7 search (EN efficacy + ZH 小鼠) returns K1 with evidence",
            rc_s == 0 and any(h.get("entry_id") == "K1" for h in search.get("hits", [])) and
            rc_zh == 0 and any(h.get("entry_id") == "K1" for h in search_zh.get("hits", [])),
            (search.get("hits", [])[:1], search_zh.get("hits", [])[:1]))

        # B boundary: missing file + conflict + duplicate annotation/file
        b = os.path.join(td, "boundary"); inp_b = build_fixture(b, boundary=True)
        wb, ob = os.path.join(b, "work"), os.path.join(b, "out")
        rcs_b = pipeline(inp_b, wb, ob)
        res_b = jread(os.path.join(ob, "result.json"))
        add("B1 boundary pipeline rc0 and status partial", rcs_b == [0, 0, 0, 0] and res_b.get("status") == "partial",
            (rcs_b, res_b.get("status")))
        add("B2 missing input named", any("z_extra.txt" in str(m) for m in res_b.get("missing", [])), res_b.get("missing"))
        add("B3 conflict CF1 preserved with evidence", any(c.get("conflict_id") == "CF1" for c in res_b.get("conflicts", [])),
            res_b.get("conflicts"))
        dup = res_b.get("duplicates", [])
        add("B4 duplicate annotation and file groups flagged", any("A3" in (d.get("annotation_ids") or []) and "A5" in (d.get("annotation_ids") or []) for d in dup) and
            any(d.get("kind") == "file_duplicate" for d in dup), dup)
        add("B5 boundary checks all pass and checks/result status agree (partial)",
            all(c["status"] == "pass" for c in res_b.get("checks", [])) and
            jread(os.path.join(wb, "checks.json")).get("status") == "partial" and res_b.get("status") == "partial",
            ([c for c in res_b.get("checks", []) if c["status"] != "pass"], jread(os.path.join(wb, "checks.json")).get("status")))

        # C negative injection: bad annotation quote -> anchor check names A1
        c = os.path.join(td, "badann"); inp_c = build_fixture(c, bad_annotation_quote=True)
        wc, oc = os.path.join(c, "work"), os.path.join(c, "out")
        rcs_c = pipeline(inp_c, wc, oc)
        chk_c = jread(os.path.join(wc, "checks.json"))
        res_c = jread(os.path.join(oc, "result.json"))
        add("C1 annotation quote injection blocks and names A1/annotation_anchors_verbatim", rcs_c[2] == 1 and rcs_c[3] == 2 and
            res_c.get("status") == "blocked" and "annotation_anchors_verbatim" in chk_c.get("hard_failed", []) and
            "A1" in json.dumps(chk_c, ensure_ascii=False), (rcs_c, chk_c.get("hard_failed")))
        add("C2 blocked result keeps missing/uncertainty", any("A1" in str(x) for x in res_c.get("missing", [])), res_c.get("missing"))

        # D bad direct evidence quote; original check fails, mutated REQUIRE_EVIDENCE_QUOTE=False flips
        d = os.path.join(td, "badev"); inp_d = build_fixture(d, bad_evidence_quote=True)
        wd, od = os.path.join(d, "work"), os.path.join(d, "out")
        rcs_d = pipeline(inp_d, wd, od)
        chk_d = jread(os.path.join(wd, "checks.json"))
        add("D1 bad entry evidence quote caught and names C3/entry_evidence_verbatim", rcs_d[2] == 1 and
            "entry_evidence_verbatim" in chk_d.get("hard_failed", []) and "C3" in json.dumps(chk_d, ensure_ascii=False),
            (rcs_d, chk_d.get("hard_failed")))
        mut = os.path.join(td, "mut")
        shutil.copytree(SCRIPTS, os.path.join(mut, "scripts"))
        p = os.path.join(mut, "scripts", "an_check.py")
        txt = open(p, encoding="utf-8").read()
        assert "REQUIRE_EVIDENCE_QUOTE = True" in txt
        open(p, "w", encoding="utf-8", newline="\n").write(txt.replace("REQUIRE_EVIDENCE_QUOTE = True", "REQUIRE_EVIDENCE_QUOTE = False", 1))
        mwork = os.path.join(d, "mut_work")
        os.makedirs(mwork, exist_ok=True)
        for f in ("library.json", "entries.json", "index.json", "notes.json", "annotations.json", "annotations_source.json"):
            shutil.copyfile(os.path.join(wd, f), os.path.join(mwork, f))
        rc_m, _, _ = run([os.path.join(mut, "scripts", "an_check.py"), "--work", mwork])
        chk_m = jread(os.path.join(mwork, "checks.json"))
        add("D2 mutation REQUIRE_EVIDENCE_QUOTE=False flips rc1 -> rc0", rc_m == 0 and
            "entry_evidence_verbatim" not in chk_m.get("failed_hard", []), (rc_m, chk_m.get("failed_hard")))

        # E hygiene
        n, total, mx, bad, pyc = count_files()
        add("E1 package limits (<=50 files, <=500KB, <=2MB)", n <= 50 and mx <= 500 * 1024 and total <= 2 * 1024 * 1024,
            {"files": n, "total": total, "max": mx})
        add("E2 package pure text and no __pycache__", not bad and not pyc, {"bad": bad, "pycache": pyc})

    passed = sum(1 for c in checks if c["status"] == "pass")
    for c in checks:
        print(("PASS " if c["status"] == "pass" else "FAIL ") + c["check"] + ((" :: " + c["detail"]) if c["detail"] else ""))
    print(f"\n{passed}/{len(checks)} checks passed")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
