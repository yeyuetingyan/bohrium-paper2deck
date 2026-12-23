#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/selftest.py — trendscan self-test: 3 fixtures, negative injection, mutation, hygiene."""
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


def build_fixture(root, boundary=False, bad_gap=False, bad_quote=False, bad_pattern=None):
    inp = os.path.join(root, "input")
    w(os.path.join(inp, "case.json"), json.dumps({
        "case_id": "selftest-" + ("boundary" if boundary else "good"),
        "output_contract": {"trends": None, "topic_evolution": None,
                            "representative_works": None, "gaps": None,
                            "evidence_matrix": None, "uncertainty": None}}, ensure_ascii=False))
    w(os.path.join(inp, "task.md"), "# 任务\n对材料做研究前沿与趋势分析。\n")
    notes = """# 自检材料

## 2020

2020 年，R1 采用界面钝化，报告效率 18%。

## 2021

2021 年，R2 研究长期稳定性，报告 500 小时保持 82%。

## 2022

2022 年，R3 指出缺少统一老化协议与长期户外数据。
"""
    w(os.path.join(inp, "materials", "notes.md"), notes)
    if boundary:
        w(os.path.join(inp, "materials", "z_missing_notes.txt"), "")
    recs = {"records": [
        {"record_id": "R1", "title": "R1 passivation", "year": 2020, "topics": ["passivation"],
         "inclusion": "included", "source": {"doc_id": "D001", "locator": "p001",
         "quote": "2020 年，R1 采用界面钝化，报告效率 18%。"}},
        {"record_id": "R2", "title": "R2 stability", "year": 2021, "topics": ["stability"],
         "inclusion": "included", "source": {"doc_id": "D001", "locator": "p002",
         "quote": "2021 年，R2 研究长期稳定性，报告 500 小时保持 82%。"}},
        {"record_id": "R3", "title": "R3 protocol gap", "year": 2022, "topics": ["protocol"],
         "inclusion": "included", "source": {"doc_id": "D001", "locator": "p003",
         "quote": "2022 年，R3 指出缺少统一老化协议与长期户外数据。"}}], "excluded": []}
    if boundary:
        recs["excluded"] = [{"record_id": "S1", "title": "excluded unrelated record",
                             "year": 2019, "topics": ["cathode"]}]  # deliberately omits inclusion + source
    jwrite(os.path.join(inp, "records.json"), recs)
    q1 = "2020 年，R1 采用界面钝化，报告效率 18%。"
    if bad_quote:
        q1 = "2020 年，R1 采用界面钝化，报告效率 19%。"
    gap_ex = [] if bad_gap else [{"doc_id": "D001", "locator": "p003",
                                  "quote": "2022 年，R3 指出缺少统一老化协议与长期户外数据。"}]
    ana = {
        "question": "2020–2022 界面钝化/稳定性趋势与空白是什么？",
        "scope": {"time_range": [2020, 2022], "inclusion_rules": ["主题相关"], "exclusion_rules": ["无关"]},
        "search_protocol": "给定材料全部记录，按年份/主题统计并逐条回定位。",
        "trends": [
            {"trend_id": "T1", "statement": "2020–2022 每年 1 条纳入记录，年度产出平稳。",
             "state": "directly_supported", "topic": "all",
             "trend_basis": "yearly_counts",
             "stat_basis": [{"metric": "yearly_counts", "selector": "2020", "reported": 1,
                             "slice": "自检记录 R1–R3 按年统计"}],
             "evidence": [{"doc_id": "D001", "locator": "p001", "quote": q1}]},
            {"trend_id": "T2", "statement": "主题从钝化转向稳定性与评测协议。",
             "state": "reasonable_inference", "topic": "stability",
             "trend_basis": "topic_counts",
             "stat_basis": [{"metric": "topic_counts", "selector": "stability", "reported": 1,
                             "slice": "自检记录 R1–R3 主题计数"}],
             "evidence": [{"doc_id": "D001", "locator": "p002",
                           "quote": "2021 年，R2 研究长期稳定性，报告 500 小时保持 82%。"}]}],
        "topic_evolution": [
            {"evolution_id": "E1", "topic": "stability", "canonical_topic": "stability",
             "merge_basis": "topic_terms_from_records：按记录 topics 字段归并",
             "stage": "growth", "stage_basis": "topic_year",
             "statement": "稳定性在 2021 出现并延续。", "state": "directly_supported",
             "evidence": [{"doc_id": "D001", "locator": "p002",
                           "quote": "2021 年，R2 研究长期稳定性，报告 500 小时保持 82%。"}]}],
        "representative_works": [
            {"rep_id": "RP1", "record_id": "R1", "stage": "early",
             "selection_basis": "method_first + stage_cover", "state": "directly_supported",
             "evidence": [{"doc_id": "D001", "locator": "p001", "quote": q1}]},
            {"rep_id": "RP2", "record_id": "R2", "stage": "middle",
             "selection_basis": "stability milestone + stage_cover", "state": "directly_supported",
             "evidence": [{"doc_id": "D001", "locator": "p002",
                           "quote": "2021 年，R2 研究长期稳定性，报告 500 小时保持 82%。"}]},
            {"rep_id": "RP3", "record_id": "R3", "stage": "late",
             "selection_basis": "protocol gap report + stage_cover", "state": "directly_supported",
             "evidence": [{"doc_id": "D001", "locator": "p003",
                           "quote": "2022 年，R3 指出缺少统一老化协议与长期户外数据。"}]}],
        "gaps": [
            {"gap_id": "G1", "statement": "缺少统一老化协议与长期户外数据。",
             "state": "directly_supported", "gap_basis": "explicit_limitation",
             "search_scope": "材料全部段落",
             "stat_basis": [{"metric": "topic_counts", "selector": "protocol", "reported": 1,
                             "slice": "自检记录主题计数"}],
             "evidence": [{"doc_id": "D001", "locator": "p003",
                           "quote": "2022 年，R3 指出缺少统一老化协议与长期户外数据。"}],
             "exclusion_evidence": gap_ex}],
        "conflicts": [],
        "uncertainty": ["仅有 3 条示例记录，不外推总体趋势；材料未提供检索数据库。"],
    }
    if boundary:
        ana["conflicts"] = [{"conflict_id": "C1", "statement": "材料对统一协议是否已存在表述相互矛盾。",
                             "evidence": [{"doc_id": "D001", "locator": "p003",
                                           "quote": "2022 年，R3 指出缺少统一老化协议与长期户外数据。"}]}]
        ana["uncertainty"].append("materials/z_missing_notes.txt 为空，无法纳入；保留为缺失输入。")
    if bad_pattern == "first_n":
        ana["trends"][0]["trend_basis"] = "first_n_hits"
    elif bad_pattern == "first_n_cn":
        ana["trends"][0]["trend_basis"] = "前N条当前沿"
    elif bad_pattern == "keyword_hot":
        ana["trends"][0]["trend_basis"] = "keyword_frequency"
    elif bad_pattern == "term_rename":
        ana["topic_evolution"][0]["merge_basis"] = "alias_only"
    elif bad_pattern == "term_rename_phrase":
        ana["topic_evolution"][0]["merge_basis"] = "把旧称用新术语替换后作为新兴主题"
    elif bad_pattern == "canonical_empty":
        ana["topic_evolution"][0]["canonical_topic"] = ""
    elif bad_pattern == "highest_citations":
        ana["representative_works"][0]["selection_basis"] = "highest_citations"
    elif bad_pattern == "highest_citations_natural":
        ana["representative_works"][0]["selection_basis"] = "被引次数最高"
    elif bad_pattern == "no_results":
        ana["gaps"][0]["gap_basis"] = "no_results"
        ana["gaps"][0]["search_scope"] = "检索不到结果"
    elif bad_pattern == "no_results_natural":
        ana["gaps"][0]["gap_basis"] = "evidence_gap"
        ana["gaps"][0]["search_scope"] = "未检索到相关文献"
    elif bad_pattern == "bad_stat":
        ana["trends"][0]["stat_basis"][0]["reported"] = 0
    jwrite(os.path.join(inp, "analysis.json"), ana)
    return inp


def pipeline(inp, work, out, script_dir=SCRIPTS, check_script=None):
    rcs, outs = [], []
    for name, args in [
        ("ts_prep.py", ["--input", inp, "--work", work]),
        ("ts_compute.py", ["--work", work]),
        ("ts_check.py", ["--work", work]),
        ("ts_assemble.py", ["--work", work, "--out", out]),
    ]:
        rc, so, se = run([os.path.join(script_dir, name)] + args)
        rcs.append(rc); outs.append((so, se))
    return rcs, outs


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
    with tempfile.TemporaryDirectory(prefix="ts-selftest-") as td:
        # A good fixture
        a = os.path.join(td, "good"); inp = build_fixture(a)
        work, out = os.path.join(a, "work"), os.path.join(a, "out")
        rcs, outs = pipeline(inp, work, out)
        res = jread(os.path.join(out, "result.json"))
        add("A1 prep/compute/check/assemble rc0", rcs == [0, 0, 0, 0], rcs)
        add("A2 status ok and 16/16 checks pass", res.get("status") == "ok" and
            all(c["status"] == "pass" for c in res.get("checks", [])) and len(res.get("checks", [])) == 16,
            (res.get("status"), res.get("failed_hard")))
        add("A3 four products present", set(res["products"].keys()) == {"trends", "topic_evolution", "representative_works", "gaps"} and
            all(len(res["products"][k]) >= 1 for k in res["products"]), {k: len(v) for k, v in res["products"].items()})
        add("A4 evidence matrix rows with quote_verified", len(res.get("evidence_matrix", [])) >= 5 and
            all(r.get("quote_verified") for r in res.get("evidence_matrix", [])), len(res.get("evidence_matrix", [])))
        add("A5 output contract mirrors root fields", all(k in res for k in ("trends", "topic_evolution", "representative_works", "gaps", "evidence_matrix", "uncertainty")),
            [k for k in ("trends", "topic_evolution", "representative_works", "gaps", "evidence_matrix", "uncertainty") if k not in res])
        add("A6 8 required output files", all(os.path.exists(os.path.join(out, f)) for f in
            ("result.json", "evidence_matrix.csv", "evidence_matrix.json", "trends.json", "topic_evolution.json",
             "representative_works.json", "gaps.json", "report.md")), sorted(os.listdir(out)))
        stats = res.get("stats", {})
        add("A7 stats yearly counts and growth", stats.get("yearly_counts") == {"2020": 1, "2021": 1, "2022": 1} and
            stats.get("year_range") == [2020, 2022] and stats.get("growth", {}).get("delta") == 0,
            (stats.get("yearly_counts"), stats.get("growth")))
        add("A8 search protocol/time slice/rules present and stage coverage",
            "protocol_and_scope_present" in [c["check"] for c in res.get("checks", []) if c["status"] == "pass"] and
            "representative_stage_coverage" in [c["check"] for c in res.get("checks", []) if c["status"] == "pass"],
            [c["check"] for c in res.get("checks", []) if c["check"] in
             ("protocol_and_scope_present", "representative_stage_coverage")])
        stale_ana = jread(os.path.join(work, "analysis.json"))
        stale_ana["trends"][0]["trend_basis"] = "first_n_hits"
        jwrite(os.path.join(work, "analysis.json"), stale_ana)
        rc_st, so_st, _ = run([os.path.join(SCRIPTS, "ts_assemble.py"), "--work", work,
                               "--out", os.path.join(a, "out_stale")])
        add("A9 stale checks blocked when analysis changes after check",
            rc_st == 2 and "stale_checks" in so_st and "analysis.json" in so_st, (rc_st, so_st))

        # B boundary missing + conflict fixture
        b = os.path.join(td, "boundary"); inp_b = build_fixture(b, boundary=True)
        wb, ob = os.path.join(b, "work"), os.path.join(b, "out")
        rcs_b, _ = pipeline(inp_b, wb, ob)
        res_b = jread(os.path.join(ob, "result.json"))
        add("B1 boundary pipeline rc0 (prep/compute/check/assemble)", rcs_b == [0, 0, 0, 0], rcs_b)
        add("B2 missing input named and status partial", res_b.get("status") == "partial" and
            any("z_missing_notes.txt" in str(m) for m in res_b.get("missing_inputs", [])), (res_b.get("status"), res_b.get("missing_inputs")))
        add("B3 conflict explicitly preserved", len(res_b.get("conflicts", [])) == 1 and
            res_b["conflicts"][0].get("conflict_id") == "C1", res_b.get("conflicts"))
        add("B4 missing/conflict checks pass", all(c["status"] == "pass" for c in res_b.get("checks", [])),
            [c for c in res_b.get("checks", []) if c["status"] != "pass"])
        sb = res_b.get("stats", {})
        add("B5 excluded[] without inclusion stays excluded (no 2019/topic leak)",
            sb.get("n_included") == 3 and sb.get("n_excluded") == 1 and
            "2019" not in sb.get("yearly_counts", {}) and "cathode" not in sb.get("topic_counts", {}) and
            any(r.get("record_id") == "S1" and r.get("inclusion") == "excluded" for r in res_b.get("records", [])),
            (sb.get("n_included"), sb.get("n_excluded"), sb.get("yearly_counts"), sb.get("topic_counts")))

        # C negative injection: quote tamper -> quotes locator check fails and names T1
        c = os.path.join(td, "badquote"); inp_c = build_fixture(c, bad_quote=True)
        wc, oc = os.path.join(c, "work"), os.path.join(c, "out")
        rcs_c, _ = pipeline(inp_c, wc, oc)
        chk_c = jread(os.path.join(wc, "checks.json"))
        res_c = jread(os.path.join(oc, "result.json"))
        add("C1 quote injection blocks and names evidence_locators_verbatim+T1", rcs_c[2] == 1 and rcs_c[3] == 2 and
            "evidence_locators_verbatim" in chk_c.get("hard_failed", []) and res_c.get("status") == "blocked" and
            "T1" in json.dumps(chk_c, ensure_ascii=False), (rcs_c, chk_c.get("hard_failed")))
        add("C2 blocked result keeps uncertainty/check evidence", "evidence_locators_verbatim" in res_c.get("failed_hard", []) and
            any("quote_not_verbatim" in str(x) for x in res_c.get("checks", [])), res_c.get("failed_hard"))

        # D mutation: disable gap exclusion rule; invalid fixture must flip from fail to pass
        d = os.path.join(td, "badgap"); inp_d = build_fixture(d, bad_gap=True)
        wd, od = os.path.join(d, "work"), os.path.join(d, "out")
        rcs_d, _ = pipeline(inp_d, wd, od)
        chk_d = jread(os.path.join(wd, "checks.json"))
        add("D1 missing gap exclusion caught and names gap_exclusion_evidence/G1", rcs_d[2] == 1 and
            "gap_exclusion_evidence" in chk_d.get("hard_failed", []) and
            "G1" in json.dumps(chk_d, ensure_ascii=False), (rcs_d, chk_d.get("hard_failed")))
        mut = os.path.join(td, "mut")
        shutil.copytree(SCRIPTS, os.path.join(mut, "scripts"))
        p = os.path.join(mut, "scripts", "ts_check.py")
        txt = open(p, encoding="utf-8").read()
        assert "REQUIRE_GAP_EXCLUSION = True" in txt
        open(p, "w", encoding="utf-8", newline="\n").write(txt.replace("REQUIRE_GAP_EXCLUSION = True", "REQUIRE_GAP_EXCLUSION = False", 1))
        mwork = os.path.join(d, "mut_work")
        os.makedirs(mwork, exist_ok=True)
        # reuse the same pre-check work inputs, re-run mutant check only
        for f in ("corpus.json", "records.json", "records_normalized.json", "stats.json", "analysis.json"):
            shutil.copyfile(os.path.join(wd, f), os.path.join(mwork, f))
        rc_m, _, _ = run([os.path.join(mut, "scripts", "ts_check.py"), "--work", mwork])
        chk_m = jread(os.path.join(mwork, "checks.json"))
        add("D2 mutation REQUIRE_GAP_EXCLUSION=False flips rc1 -> rc0", rc_m == 0 and
            "gap_exclusion_evidence" not in chk_m.get("failed_hard", []), (rc_m, chk_m.get("failed_hard")))

        # F anti-pattern guards: all five official errors + stat mismatch must fail red
        pattern_cases = [
            ("first_n", "first_n_frontier", "anti_pattern_guards"),
            ("first_n_cn", "first_n_frontier", "anti_pattern_guards"),
            ("keyword_hot", "keyword_hotness_trend", "anti_pattern_guards"),
            ("term_rename", "term_rename_topic", "anti_pattern_guards"),
            ("term_rename_phrase", "term_rename_topic", "anti_pattern_guards"),
            ("canonical_empty", "term_rename_topic", "anti_pattern_guards"),
            ("highest_citations", "highest_citations_rep", "anti_pattern_guards"),
            ("highest_citations_natural", "highest_citations_rep", "anti_pattern_guards"),
            ("no_results", "no_results_gap", "anti_pattern_guards"),
            ("no_results_natural", "no_results_gap", "anti_pattern_guards"),
            ("bad_stat", "reported_mismatch", "statistical_support"),
        ]
        for tag, marker, check_name in pattern_cases:
            root = os.path.join(td, "pat_" + tag)
            inp_p = build_fixture(root, bad_pattern=tag)
            wp, op = os.path.join(root, "work"), os.path.join(root, "out")
            rcs_p, _ = pipeline(inp_p, wp, op)
            chk_p = jread(os.path.join(wp, "checks.json"))
            res_p = jread(os.path.join(op, "result.json"))
            add("F-%s must fail red naming %s/%s" % (tag, check_name, marker),
                rcs_p[2] == 1 and rcs_p[3] == 2 and res_p.get("status") == "blocked" and
                check_name in chk_p.get("hard_failed", []) and
                marker in json.dumps(chk_p, ensure_ascii=False),
                (rcs_p, chk_p.get("hard_failed"), chk_p.get("detail", "")[:120]))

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
