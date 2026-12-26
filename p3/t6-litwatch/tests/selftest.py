#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for t6-litwatch: two-window fixture, negative injections, mutation and hygiene."""
from __future__ import annotations

import json
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(PKG, "scripts")
PY = sys.executable


def jdump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def jload(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def run(script, *args, env_extra=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if env_extra:
        env.update(env_extra)
    return subprocess.run([PY, "-B", script] + list(args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def rec(rid, title, doi=None, arxiv=None, authors=None, journal=None, published=None,
        updated=None, imported=None, status="active", source_type=None, version=None, related_doi=None):
    d = {"record_id": rid, "title": title, "doi": doi, "arxiv_id": arxiv,
         "authors": authors if authors is not None else ["Alice Zhang"], "journal": journal,
         "published_date": published, "updated_date": updated, "imported_at": imported,
         "status": status, "source_type": source_type or ("publisher" if journal else "arxiv"),
         "version": version, "related_doi": related_doi, "url": "https://example.invalid/" + rid}
    return {k: v for k, v in d.items() if v is not None}


def make_sub(sid, start, end, topic="Selftest incremental literature watch"):
    return {
        "subscription_id": sid, "topic": topic,
        "query": "selftest incremental literature watch", "sources": ["crossref", "europepmc", "publisher"],
        "window": {"start": start, "end": end, "timezone": "UTC"},
        "watermark": start,
        "dedupe": {"key_priority": ["doi", "arxiv_id", "title_year_first_author"],
                   "title_normalization": "casefold_strip_punctuation", "preprint_published_merge": True},
        "alerts": {"types": ["new_paper", "preprint_to_published", "version_update", "retraction", "correction"],
                   "suppress_delayed_index": True, "max_per_window": 20,
                   "dedupe_key": "subscription_id+window.end+work_id+version"},
        "notes": "selftest fixture; not official case data",
    }


def make_window1(root):
    inp = os.path.join(root, "input1")
    os.makedirs(inp, exist_ok=True)
    jdump(os.path.join(inp, "case.json"), {"case_id": "selftest-litwatch-001",
                                           "title": "selftest two-window watch"})
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Selftest task\nTrack papers in 2026-11-20..2026-12-01 and later window.\n")
    jdump(os.path.join(inp, "subscription.json"), make_sub("sub-selftest", "2026-11-20T00:00:00Z",
                                                          "2026-12-01T00:00:00Z"))
    jdump(os.path.join(inp, "source1.json"), {"records": [
        rec("R1", "Preprint to published paper", arxiv="2612.00001", authors=["Alice Zhang"],
            published="2026-11-25", source_type="arxiv"),
        rec("R2", "Known stable paper", doi="https://doi.org/10.1000/known", authors=["Bob Li"],
            journal="Journal of Tests", published="2026-11-28", source_type="crossref"),
        rec("R3", "Paper to retract", doi="10.1000/retract", authors=["Carol Wu"],
            journal="Journal of Tests", published="2026-11-26", source_type="crossref"),
        rec("R4", "Paper with correction", doi="10.1000/correct", authors=["Dan Zhao"],
            journal="Journal of Tests", published="2026-11-27", source_type="crossref"),
        rec("R5", "Known version update paper", doi="10.1000/kupdate", authors=["Eve Sun"],
            journal="Journal of Tests", published="2026-11-29", source_type="crossref"),
    ]})
    return inp


def make_window2(root, prior_path):
    inp = os.path.join(root, "input2")
    os.makedirs(inp, exist_ok=True)
    jdump(os.path.join(inp, "case.json"), {"case_id": "selftest-litwatch-001"})
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Selftest task window 2\nNew window 2026-12-01..2026-12-08 with prior snapshot.\n")
    jdump(os.path.join(inp, "subscription.json"), make_sub("sub-selftest", "2026-12-01T00:00:00Z",
                                                          "2026-12-08T00:00:00Z"))
    # Add a prior-snapshot work that is not returned in this window; snapshot_next must carry it.
    prior = jload(prior_path)
    prior.setdefault("works", {})["doi:10.1000/carry"] = {
        "work_id": "doi:10.1000/carry", "doi": "10.1000/carry", "arxiv_id": None,
        "title_norm": "carried forward known paper",
        "version_hashes": ["carryhash_0001"], "latest_version_hash": "carryhash_0001",
        "status": "active",
        "versions": [{
            "version_hash": "carryhash_0001", "title": "Carried forward known paper",
            "doi": "10.1000/carry", "arxiv_id": None, "journal": "Journal of Tests",
            "authors": ["Carry Author"], "published_date": "2026-11-15T00:00:00Z",
            "updated_date": None, "imported_at": None, "event_date": "2026-11-15T00:00:00Z",
            "status": "active", "source_type": "publisher",
        }],
    }
    jdump(os.path.join(inp, "prior_snapshot.json"), prior)
    jdump(os.path.join(inp, "source1.json"), {"records": [
        rec("W1", "Preprint to published paper", doi="10.1000/pub1", authors=["Alice Zhang"],
            journal="Journal of Tests", published="2026-12-05", source_type="publisher"),
        rec("W2", "Known stable paper", doi="10.1000/known", authors=["Bob Li"],
            journal="Journal of Tests", published="2026-11-28", source_type="crossref"),
        rec("W3", "Paper to retract", doi="10.1000/retract", authors=["Carol Wu"],
            journal="Journal of Tests", published="2026-11-26", status="retracted", source_type="crossref"),
        rec("W4", "Paper with correction", doi="10.1000/correct", authors=["Dan Zhao"],
            journal="Journal of Tests", published="2026-11-27", status="correction", source_type="crossref"),
        rec("W5", "Known version update paper", doi="10.1000/kupdate", authors=["Eve Sun"],
            journal="Journal of Tests", published="2026-12-06", updated="2026-12-06", source_type="crossref"),
        rec("W6", "Brand new window paper", doi="10.1000/new2", authors=["Frank Gao"],
            journal="Journal of Tests", published="2026-12-03", source_type="publisher"),
        rec("W7", "Delayed indexing paper", doi="10.1000/delayed", authors=["Grace Hu"],
            journal="Journal of Tests", published="2026-10-15", imported="2026-12-03", source_type="publisher"),
        rec("W8", "Out of window paper", doi="10.1000/out", authors=["Henry Ma"],
            journal="Journal of Tests", published="2026-11-01", imported="2026-11-01", source_type="publisher"),
        rec("W9", "Paper missing authors", doi="10.1000/missingmeta", authors=[],
            journal="Journal of Tests", published="2026-12-04", source_type="publisher"),
        rec("W10", "Boundary start paper", doi="10.1000/boundary", authors=["Ivy Lin"],
            journal="Journal of Tests", published="2026-12-01T00:00:00Z", source_type="publisher"),
    ]})
    jdump(os.path.join(inp, "source2.json"), {"records": [
        rec("S1", "Brand new window paper", doi="10.1000/new2", authors=["Frank Gao"],
            journal="Journal of Tests", published="2026-12-03", source_type="crossref"),
    ]})
    return inp


def main():
    failures, checks = [], []

    def check(name, cond, detail=""):
        checks.append(name)
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(detail)) if detail and not cond else ""))
        if not cond:
            failures.append((name, detail))

    with tempfile.TemporaryDirectory(prefix="litwatch-selftest-") as td:
        inp1 = make_window1(td)
        w1, o1 = os.path.join(td, "w1"), os.path.join(td, "o1")
        p = run(os.path.join(SCRIPTS, "lw_prep.py"), "--input", inp1, "--work", w1)
        check("prep1_rc0", p.returncode == 0, p.stdout + p.stderr)
        p = run(os.path.join(SCRIPTS, "lw_scan.py"), "--work", w1)
        check("scan1_rc0", p.returncode == 0, p.stdout + p.stderr)
        p = run(os.path.join(SCRIPTS, "lw_check.py"), "--work", w1)
        check("check1_rc0", p.returncode == 0, p.stdout + p.stderr)
        p = run(os.path.join(SCRIPTS, "lw_assemble.py"), "--input", inp1, "--work", w1, "--out", o1)
        check("assemble1_rc0", p.returncode == 0, p.stdout + p.stderr)
        d1 = jload(os.path.join(w1, "delta.json"))
        check("window1_all_in_window_new",
              len(d1["new_items"]) == 5 and len(d1["alerts"]) == 5 and
              d1["window"]["continuity_status"] == "first_window",
              {"new": len(d1["new_items"]), "alerts": len(d1["alerts"])})

        inp2 = make_window2(td, os.path.join(o1, "snapshot_next.json"))
        w2, o2 = os.path.join(td, "w2"), os.path.join(td, "o2")
        for script, args in [
            ("lw_prep.py", ["--input", inp2, "--work", w2]),
            ("lw_scan.py", ["--work", w2]),
            ("lw_check.py", ["--work", w2]),
            ("lw_assemble.py", ["--input", inp2, "--work", w2, "--out", o2]),
            ("lw_replay.py", ["--input", inp2, "--work", w2, "--out", o2]),
        ]:
            p = run(os.path.join(SCRIPTS, script), *args)
            check("pipeline2_%s_rc0" % script, p.returncode == 0, p.stdout[-500:] + p.stderr[-500:])

        d2 = jload(os.path.join(w2, "delta.json"))
        res = jload(os.path.join(o2, "result.json"))
        checks_doc = jload(os.path.join(w2, "checks.json"))
        new_ids = {x["work_id"] for x in res["new_items"]}
        update_map = {x["work_id"]: x for x in res["updates"]}
        ret_ids = {x["work_id"] for x in res["retractions"]}
        corr_ids = {x["work_id"] for x in res["corrections"]}
        check("window2_new_in_window_only",
              "doi:10.1000/new2" in new_ids and "doi:10.1000/boundary" in new_ids and
              "doi:10.1000/missingmeta" in new_ids and
              "doi:10.1000/delayed" not in new_ids and "doi:10.1000/out" not in new_ids and
              len(res["new_items"]) == 3,
              {"new_ids": sorted(new_ids)})
        check("delayed_index_separated",
              any(x["work_id"] == "doi:10.1000/delayed" for x in res["newly_indexed"]) and
              any(x["work_id"] == "doi:10.1000/out" for x in res["excluded"] if x["reason"] == "out_of_window"),
              {"newly_indexed": [x["work_id"] for x in res["newly_indexed"]],
               "excluded": res["excluded"]})
        check("preprint_published_merged",
              "doi:10.1000/pub1" in update_map and update_map["doi:10.1000/pub1"]["merge_relation"] == "preprint_to_published" and
              update_map["doi:10.1000/pub1"]["n_versions"] == 2,
              update_map.get("doi:10.1000/pub1"))
        check("version_update_retraction_correction",
              "doi:10.1000/kupdate" in update_map and "doi:10.1000/retract" in ret_ids and
              "doi:10.1000/correct" in corr_ids,
              {"updates": sorted(update_map), "retractions": sorted(ret_ids), "corrections": sorted(corr_ids)})
        check("duplicate_records_merged",
              any(x["work_id"] == "doi:10.1000/new2" and x["n_records"] == 2 for x in res["duplicate_records"]) and
              sum(1 for w in res["works"] if w["work_id"] == "doi:10.1000/new2") == 1,
              res["duplicate_records"])
        check("missing_metadata_flagged_not_fabricated",
              any(x["work_id"] == "doi:10.1000/missingmeta" and "authors" in x["missing"]
                  for x in res["missing_metadata"]) and
              any(w["work_id"] == "doi:10.1000/missingmeta" and w["authors"] == [] for w in res["works"]),
              res["missing_metadata"])
        check("alerts_rules_and_suppression",
              all(a["alert_key"] not in {(d2.get("suppressed") or [{}])[0].get("alert_key")} for a in res["alerts"]) and
              any(s["reason"] == "delayed_index_suppressed" for s in res["suppressed"]) and
              len({a["alert_key"] for a in res["alerts"]}) == len(res["alerts"]) and
              len(res["delivery_record"]) == len(res["alerts"]),
              {"alerts": len(res["alerts"]), "suppressed": res["suppressed"]})
        check("window_continuous",
              res["window"]["continuity_status"] == "continuous" and
              res["window"]["previous_end"] == "2026-12-01T00:00:00Z",
              res["window"])
        check("snapshot_next_contract",
              {w["work_id"] for w in res["works"]}.issubset(set(res["snapshot_next"]["works"])) and
              {a["alert_key"] for a in res["alerts"]}.issubset(set(res["snapshot_next"]["delivered_alert_keys"])),
              res["snapshot_next"]["window"])
        check("snapshot_carries_forward_known_work",
              "doi:10.1000/carry" in res["snapshot_next"]["works"] and
              res["snapshot_next"]["works"]["doi:10.1000/carry"]["version_hashes"] == ["carryhash_0001"] and
              res["snapshot_next"]["works"]["doi:10.1000/carry"].get("carried_forward") is True and
              "arxiv:2612.00001" not in res["snapshot_next"]["works"],
              res["snapshot_next"]["works"].get("doi:10.1000/carry"))
        sc_fields = (res.get("scoring_contract") or {}).get("fields") or {}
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
        tr = res.get("trace") or {}
        check("trace_steps_map_to_artifacts",
              [s.get("step") for s in tr.get("steps") or []] == ["prep", "scan", "check", "assemble"] and
              all(s.get("outputs") and s.get("evidence_locator") for s in tr.get("steps") or []) and
              "replay.md" in (res.get("output_files") or []),
              tr.get("steps"))
        check("closed_loop_exact_labels",
              [x["step"] for x in res["closed_loop"]] ==
              ["subscription_config", "windowed_search", "snapshot_compare", "new_items_list",
               "rule_alerts", "delivery_record"] and
              [x["label"] for x in res["closed_loop"]] ==
              ["订阅配置", "按时间窗检索", "与上一次快照比对", "产出新增清单", "按规则提醒", "提醒投递记录"],
              res["closed_loop"])
        check("check_all_green", checks_doc["status"] == "pass" and not checks_doc["hard_failures"] and
              len(checks_doc["checks"]) == 14, checks_doc.get("summary"))

        # v5: result.json top-level selection_basis and omissions (task-required fields).
        sb = res.get("selection_basis") or {}
        cands = sb.get("candidates") or []
        omission_kinds = {o.get("kind") for o in res.get("omissions") or []}
        check("result_has_selection_basis_reasons_and_omissions",
              bool(sb.get("query")) and bool(sb.get("scope")) and bool(sb.get("sources")) and
              bool(sb.get("criteria")) and bool(sb.get("ranking_rule")) and bool(cands) and
              all(c.get("relevance_reason") and c.get("filter_reason") and
                  isinstance(c.get("rank"), int) and "score" in c and "included" in c for c in cands) and
              any(c.get("included") and c.get("work_id") in {x["work_id"] for x in res.get("new_items") or []}
                  for c in cands) and
              {"空窗口", "来源未覆盖", "权限失败", "接口失败", "无结果"}.issubset(omission_kinds) and
              all(all(k in o for k in ("kind", "where", "what", "why", "impact"))
                  for o in res.get("omissions") or []),
              {"n_candidates": len(cands), "omission_kinds": sorted(omission_kinds),
               "sample_candidate": cands[0] if cands else None})
        # Real file-level negative injection: delete top-level omissions from a copied result.json
        # and confirm a task-field validator names it as missing.
        bad_res_path = os.path.join(td, "bad_result_missing_omissions.json")
        bad_res = jload(os.path.join(o2, "result.json"))
        bad_res.pop("omissions", None)
        jdump(bad_res_path, bad_res)

        def missing_top_fields(path):
            doc = jload(path)
            return [k for k in ("selection_basis", "omissions", "window_coverage") if k not in doc]

        check("neg_delete_omissions_named",
              missing_top_fields(os.path.join(o2, "result.json")) == [] and
              missing_top_fields(bad_res_path) == ["omissions"],
              {"mutated_file": bad_res_path, "missing": missing_top_fields(bad_res_path)})

        # Negative injection 1: tamper excluded event into window; check must name delta_window_valid.
        bad = os.path.join(td, "bad_delta")
        shutil.copytree(w2, bad)
        d = jload(os.path.join(bad, "delta.json"))
        for ex in d["excluded"]:
            if ex["work_id"] == "doi:10.1000/out":
                ex["event_date"] = "2026-12-03T00:00:00Z"
        jdump(os.path.join(bad, "delta.json"), d)
        p = run(os.path.join(SCRIPTS, "lw_check.py"), "--work", bad)
        out = p.stdout + p.stderr
        check("neg_excluded_in_window_caught",
              p.returncode != 0 and "delta_window_valid" in out and "excluded_but_in_window" in out,
              "rc=%s out=%s" % (p.returncode, out[-400:]))

        # Negative injection 2: remove one scoring field; check must name the Chinese field.
        bad_rub = os.path.join(td, "bad_rubric")
        shutil.copytree(w2, bad_rub)
        d = jload(os.path.join(bad_rub, "delta.json"))
        d["scoring_contract"]["fields"].pop("结果可核验性", None)
        jdump(os.path.join(bad_rub, "delta.json"), d)
        p = run(os.path.join(SCRIPTS, "lw_check.py"), "--work", bad_rub)
        out = p.stdout + p.stderr
        check("neg_missing_scoring_field_named",
              p.returncode != 0 and "scoring_contract_fields" in out and "结果可核验性" in out,
              "rc=%s out=%s" % (p.returncode, out[-400:]))

        # Mutation: make check ignore excluded out_of_window logic; tampered delta then passes.
        mut_pkg = os.path.join(td, "mut_pkg")
        shutil.copytree(PKG, mut_pkg)
        cpath = os.path.join(mut_pkg, "scripts", "lw_check.py")
        src = open(cpath, encoding="utf-8").read()
        src2 = src.replace('if ex.get("reason") == "out_of_window":', 'if False:')
        open(cpath, "w", encoding="utf-8", newline="\n").write(src2)
        p = run(os.path.join(mut_pkg, "scripts", "lw_check.py"), "--work", bad)
        check("mutation_skip_excluded_check_loses_detection",
              p.returncode == 0, "mutant rc=%s out=%s" % (p.returncode, (p.stdout + p.stderr)[-400:]))

        # Real failure -> recovery: break subscription window, scan fails; fix and rerun.
        rec_work = os.path.join(td, "recover")
        shutil.copytree(w2, rec_work)
        sp = os.path.join(rec_work, "subscription.json")
        sub_bad = jload(sp)
        sub_good = json.loads(json.dumps(sub_bad))
        sub_bad["window"]["end"] = None
        jdump(sp, sub_bad)
        p_fail = run(os.path.join(SCRIPTS, "lw_scan.py"), "--work", rec_work)
        p_chk_fail = run(os.path.join(SCRIPTS, "lw_check.py"), "--work", rec_work)
        jdump(sp, sub_good)
        p_fix = run(os.path.join(SCRIPTS, "lw_scan.py"), "--work", rec_work)
        p_chk_fix = run(os.path.join(SCRIPTS, "lw_check.py"), "--work", rec_work)
        out_rec = os.path.join(td, "out_rec")
        p_asm = run(os.path.join(SCRIPTS, "lw_assemble.py"), "--input", inp2, "--work", rec_work, "--out", out_rec)
        rec_res = jload(os.path.join(out_rec, "result.json")) if p_asm.returncode == 0 else {}
        recs = (rec_res.get("trace") or {}).get("recoveries") or []
        check("failure_then_recovery_recorded",
              p_fail.returncode == 0 and p_chk_fail.returncode != 0 and
              p_fix.returncode == 0 and p_chk_fix.returncode == 0 and p_asm.returncode == 0 and
              any(r.get("step") == "scan" and "subscription_window_invalid_or_missing" in str(r.get("raw_error")) and
                  r.get("fix") and r.get("rerun_reading") for r in recs),
              {"fail_rc": p_fail.returncode, "chk_fail": p_chk_fail.returncode,
               "fix_rc": p_fix.returncode, "chk_fix": p_chk_fix.returncode,
               "asm_rc": p_asm.returncode, "recoveries": recs})

        # Idempotency: put new item's alert key into prior delivered keys; rerun scan suppresses it.
        idem_work = os.path.join(td, "idem")
        shutil.copytree(w2, idem_work)
        d = jload(os.path.join(idem_work, "delta.json"))
        key_new = next(a["alert_key"] for a in d["alerts"] if a["work_id"] == "doi:10.1000/new2")
        prior = jload(os.path.join(idem_work, "snapshot_prev.json"))
        prior["delivered_alert_keys"] = sorted(set(prior.get("delivered_alert_keys") or []) | {key_new})
        jdump(os.path.join(idem_work, "snapshot_prev.json"), prior)
        # Keep the prep-time prior snapshot hash in sync (as a fresh prep would record it).
        with open(os.path.join(idem_work, "snapshot_prev.json"), "rb") as fh:
            new_prior_sha = hashlib.sha256(fh.read()).hexdigest()
        lib = jload(os.path.join(idem_work, "library.json"))
        lib.setdefault("hashes", {})["prior_snapshot_sha256"] = new_prior_sha
        jdump(os.path.join(idem_work, "library.json"), lib)
        p = run(os.path.join(SCRIPTS, "lw_scan.py"), "--work", idem_work)
        p_chk = run(os.path.join(SCRIPTS, "lw_check.py"), "--work", idem_work)
        d_idem = jload(os.path.join(idem_work, "delta.json"))
        check("already_delivered_alert_suppressed_idempotent",
              p.returncode == 0 and p_chk.returncode == 0 and
              key_new not in {a["alert_key"] for a in d_idem["alerts"]} and
              any(s.get("alert_key") == key_new and s.get("reason") == "already_delivered_idempotent"
                  for s in d_idem["suppressed"]),
              {"alerts": len(d_idem["alerts"]), "suppressed": d_idem["suppressed"]})

        # Case.json-only fixture (Harbor contract: /input may contain only case.json + task.md).
        ci = os.path.join(td, "caseonly", "input")
        os.makedirs(ci, exist_ok=True)
        contract_fields = ["case_id", "status", "summary", "new_items", "alerts", "sources",
                           "uncertainty", "change_records", "custom_metric"]
        jdump(os.path.join(ci, "case.json"), {
            "case_id": "selftest-caseonly-001",
            "title": "Case.json-only selftest",
            "topic": "Case json only watch",
            "query": "case json only watch",
            "window": {"start": "2026-12-01T00:00:00Z", "end": "2026-12-08T00:00:00Z",
                       "timezone": "UTC"},
            "sources": ["crossref"],
            "output_contract": {"required": contract_fields},
        })
        cw, co = os.path.join(td, "caseonly", "work"), os.path.join(td, "caseonly", "out")
        p_prep = run(os.path.join(SCRIPTS, "lw_prep.py"), "--input", ci, "--work", cw)
        check("casejson_only_prep_rc0",
              p_prep.returncode == 0 and os.path.exists(os.path.join(cw, "subscription.json")) and
              os.path.exists(os.path.join(cw, "records.json")),
              p_prep.stdout + p_prep.stderr)
        p_scan = run(os.path.join(SCRIPTS, "lw_scan.py"), "--work", cw)
        p_chk = run(os.path.join(SCRIPTS, "lw_check.py"), "--work", cw)
        p_asm = run(os.path.join(SCRIPTS, "lw_assemble.py"), "--input", ci, "--work", cw, "--out", co)
        co_res = jload(os.path.join(co, "result.json")) if p_asm.returncode == 0 else {}
        check("casejson_only_pipeline_rc0",
              p_scan.returncode == 0 and p_chk.returncode == 0 and p_asm.returncode == 0 and
              (jload(os.path.join(cw, "checks.json")).get("status") == "pass"),
              {"scan": p_scan.returncode, "check": p_chk.returncode, "assemble": p_asm.returncode,
               "out": (p_scan.stdout + p_chk.stdout + p_asm.stdout)[-500:]})
        check("casejson_only_output_contract_mirrored",
              co_res.get("case_id") == "selftest-caseonly-001" and
              all(k in co_res for k in contract_fields) and
              co_res.get("custom_metric") is None and
              (co_res.get("contract") or {}).get("declared_fields") == contract_fields and
              (co_res.get("contract") or {}).get("unresolved") == ["custom_metric"],
              {"case_id": co_res.get("case_id"), "contract": co_res.get("contract"),
               "missing": [k for k in contract_fields if k not in co_res]})
        check("casejson_only_marks_empty_window_honestly",
              co_res.get("status") == "partial" and co_res.get("new_items") == [] and
              any(f.get("reason") == "no_records_parsed" for f in co_res.get("failures") or []) and
              any(r.get("reason") == "empty_window_explicit" for r in co_res.get("recoveries") or []),
              {"status": co_res.get("status"), "failures": co_res.get("failures")[:3],
               "recoveries": co_res.get("recoveries")})

        # Single-entry run_all.py: one command produces the full result with task-facing fields.
        rw, ro = os.path.join(td, "runall_w"), os.path.join(td, "runall_o")
        p_ra = run(os.path.join(SCRIPTS, "run_all.py"), "--input", inp2, "--work", rw, "--out", ro)
        ra_res = jload(os.path.join(ro, "result.json")) if p_ra.returncode == 0 else {}
        ra_lines = [ln for ln in p_ra.stdout.splitlines() if ln.strip()]
        check("run_all_single_entry_result_fields",
              p_ra.returncode == 0 and ra_res.get("case_id") == "selftest-litwatch-001" and
              all(k in ra_res for k in ["status", "sources", "uncertainty", "change_records",
                                        "检索结果", "证据记录", "状态说明"]) and
              all(k in (ra_res.get("检索结果") or {}) for k in ["候选文献", "排序筛选结果", "元数据", "来源定位"]) and
              all(k in (ra_res.get("证据记录") or {}) for k in ["查询", "筛选或追踪依据"]) and
              all(k in (ra_res.get("状态说明") or {}) for k in ["status", "空结果", "冲突", "权限或接口异常"]) and
              (ra_res.get("run_all") or {}).get("status") in ("complete", "partial"),
              {"rc": p_ra.returncode, "keys": sorted(ra_res.keys()),
               "run_all": ra_res.get("run_all")})
        check("run_all_stdout_le_6_lines_and_summary",
              len(ra_lines) == 3 and ra_lines[0].startswith("status=") and
              ra_lines[1].startswith("new_items=") and "updates=" in ra_lines[1] and
              "retracted=" in ra_lines[1] and ra_lines[2].startswith("outputs=") and
              all(f in ra_lines[2] for f in ("result.json", "report.md", "replay.md", "trace.jsonl")),
              {"n_lines": len(ra_lines), "lines": ra_lines})

        # run_all.py on case.json-only input (official Harbor shape): rc=0, honest partial, <=6 lines.
        caw, cao = os.path.join(td, "runall_caseonly_w"), os.path.join(td, "runall_caseonly_o")
        p_ca = run(os.path.join(SCRIPTS, "run_all.py"), "--input", ci, "--work", caw, "--out", cao)
        ca_res = jload(os.path.join(cao, "result.json")) if p_ca.returncode == 0 else {}
        ca_lines = [ln for ln in p_ca.stdout.splitlines() if ln.strip()]
        check("casejson_only_run_all_rc0_honest",
              p_ca.returncode == 0 and ca_res.get("case_id") == "selftest-caseonly-001" and
              ca_res.get("status") == "partial" and len(ca_lines) <= 6 and
              all(k in ca_res for k in contract_fields) and ca_res.get("custom_metric") is None and
              (ca_res.get("contract") or {}).get("unresolved") == ["custom_metric"] and
              "检索结果" in ca_res and "证据记录" in ca_res and "状态说明" in ca_res,
              {"rc": p_ca.returncode, "status": ca_res.get("status"), "lines": ca_lines,
               "contract": ca_res.get("contract")})

        # run_all.py tolerates a failing stage: no traceback, still writes result, rc=0.
        badci = os.path.join(td, "runall_badinput")
        os.makedirs(badci, exist_ok=True)
        jdump(os.path.join(badci, "case.json"), {
            "case_id": "selftest-runall-bad", "topic": "missing window case", "query": "missing window",
            "output_contract": {"required": ["case_id", "status", "new_items", "alerts", "sources"]},
        })
        bw2, bo2 = os.path.join(td, "runall_bad_w"), os.path.join(td, "runall_bad_o")
        p_badra = run(os.path.join(SCRIPTS, "run_all.py"), "--input", badci, "--work", bw2, "--out", bo2)
        badra_res = jload(os.path.join(bo2, "result.json")) if os.path.exists(os.path.join(bo2, "result.json")) else {}
        badra_lines = [ln for ln in p_badra.stdout.splitlines() if ln.strip()]
        check("run_all_tolerates_failure_without_stack",
              p_badra.returncode == 0 and bool(badra_res) and len(badra_lines) == 3 and
              badra_res.get("status") in ("partial", "failed") and
              "Traceback" not in (p_badra.stdout + p_badra.stderr) and
              bool((badra_res.get("run_all") or {}).get("failures")),
              {"rc": p_badra.returncode, "status": badra_res.get("status"),
               "n_lines": len(badra_lines), "lines": badra_lines,
               "run_all": badra_res.get("run_all")})

        # v4: zero-argument run_all via official-layout env defaults (partial case.json-only).
        zw, zo = os.path.join(td, "runall_zero_w"), os.path.join(td, "runall_zero_o")
        p_zero = run(os.path.join(SCRIPTS, "run_all.py"),
                     env_extra={"LITWATCH_INPUT": ci, "LITWATCH_WORK": zw, "LITWATCH_OUT": zo})
        zero_res = jload(os.path.join(zo, "result.json")) if p_zero.returncode == 0 else {}
        zero_lines = [ln for ln in p_zero.stdout.splitlines() if ln.strip()]
        check("run_all_zero_args_required_fields_complete",
              p_zero.returncode == 0 and len(zero_lines) == 3 and
              zero_res.get("case_id") == "selftest-caseonly-001" and
              zero_res.get("status") == "partial" and
              all(k in zero_res for k in ["case_id", "status", "sources", "uncertainty", "change_records",
                                          "检索结果", "证据记录", "状态说明"] + contract_fields) and
              (zero_res.get("contract") or {}).get("unresolved") == ["custom_metric"],
              {"rc": p_zero.returncode, "lines": zero_lines, "status": zero_res.get("status"),
               "contract": zero_res.get("contract")})

        # v4 shape 2: records.jsonl-only (no subscription.json / case.json / task.md).
        ri = os.path.join(td, "records_only", "input")
        os.makedirs(ri, exist_ok=True)
        with open(os.path.join(ri, "records.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
            for row in [
                rec("Q1", "Records only paper one", doi="10.2000/rec1", authors=["Ray One"],
                    journal="Records Journal", published="2026-12-02", source_type="crossref"),
                rec("Q2", "Records only paper two", doi="10.2000/rec2", authors=["Ray Two"],
                    journal="Records Journal", published="2026-12-03", source_type="crossref"),
            ]:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        rw2, ro2 = os.path.join(td, "records_only_w"), os.path.join(td, "records_only_o")
        p_ro = run(os.path.join(SCRIPTS, "run_all.py"), "--input", ri, "--work", rw2, "--out", ro2)
        ro_res = jload(os.path.join(ro2, "result.json")) if p_ro.returncode == 0 else {}
        ro_checks = jload(os.path.join(rw2, "checks.json")) if os.path.exists(os.path.join(rw2, "checks.json")) else {}
        ro_lines = [ln for ln in p_ro.stdout.splitlines() if ln.strip()]
        check("records_jsonl_only_run_all_rc0",
              p_ro.returncode == 0 and len(ro_lines) == 3 and ro_res.get("status") == "ok" and
              ro_checks.get("status") == "pass" and len(ro_res.get("new_items") or []) == 2 and
              bool(ro_res.get("default_fills")) and
              any(c.get("change") == "default_filled" for c in ro_res.get("change_records") or []) and
              any("默认值" in x or "default" in str(x) for x in (ro_res.get("uncertainty") or {}).get("limitations") or []),
              {"rc": p_ro.returncode, "status": ro_res.get("status"),
               "checks": (ro_checks.get("summary") or {}), "lines": ro_lines,
               "default_fills": ro_res.get("default_fills")})

        # v4 shape 3: case.json + prior_snapshot.json (no records, no subscription file).
        pci = os.path.join(td, "case_plus_prior", "input")
        os.makedirs(pci, exist_ok=True)
        jdump(os.path.join(pci, "case.json"), {
            "case_id": "selftest-case-prior-001", "topic": "Case plus prior",
            "query": "case plus prior", "sources": ["crossref"],
            "window": {"start": "2026-12-01T00:00:00Z", "end": "2026-12-08T00:00:00Z",
                       "timezone": "UTC"},
            "output_contract": {"required": ["case_id", "status", "new_items", "sources", "uncertainty"]},
        })
        jdump(os.path.join(pci, "prior_snapshot.json"), {
            "window": {"start": "2026-11-24T00:00:00Z", "end": "2026-12-01T00:00:00Z", "timezone": "UTC"},
            "works": {"doi:10.2000/prior1": {
                "work_id": "doi:10.2000/prior1", "doi": "10.2000/prior1", "arxiv_id": None,
                "title_norm": "prior known paper", "version_hashes": ["priorhash_0001"],
                "latest_version_hash": "priorhash_0001", "status": "active",
                "versions": [{"version_hash": "priorhash_0001", "title": "Prior known paper",
                              "doi": "10.2000/prior1", "arxiv_id": None, "journal": "Prior Journal",
                              "authors": ["Prior Author"], "published_date": "2026-11-27T00:00:00Z",
                              "updated_date": None, "imported_at": None,
                              "event_date": "2026-11-27T00:00:00Z", "status": "active",
                              "source_type": "publisher"}]}},
            "delivered_alert_keys": [],
        })
        pcp_w, pcp_o = os.path.join(td, "case_prior_w"), os.path.join(td, "case_prior_o")
        p_cp = run(os.path.join(SCRIPTS, "run_all.py"), "--input", pci, "--work", pcp_w, "--out", pcp_o)
        cp_res = jload(os.path.join(pcp_o, "result.json")) if p_cp.returncode == 0 else {}
        cp_checks = jload(os.path.join(pcp_w, "checks.json")) if os.path.exists(os.path.join(pcp_w, "checks.json")) else {}
        cp_lines = [ln for ln in p_cp.stdout.splitlines() if ln.strip()]
        check("case_plus_prior_run_all_rc0",
              p_cp.returncode == 0 and len(cp_lines) == 3 and cp_res.get("status") == "partial" and
              cp_checks.get("status") == "pass" and
              "doi:10.2000/prior1" in (cp_res.get("snapshot_next") or {}).get("works", {}) and
              cp_res.get("case_id") == "selftest-case-prior-001",
              {"rc": p_cp.returncode, "status": cp_res.get("status"),
               "checks": (cp_checks.get("summary") or {}), "lines": cp_lines})

        # v4 regression: explicit case.json nested window wins over the record time span.
        nwi = os.path.join(td, "nested_window", "input")
        os.makedirs(nwi, exist_ok=True)
        jdump(os.path.join(nwi, "case.json"), {
            "case_id": "selftest-nested-window-001", "topic": "Nested window precedence",
            "query": "nested window precedence", "sources": ["crossref"],
            "window": {"start": "2026-11-01T00:00:00Z", "end": "2026-11-08T00:00:00Z",
                       "timezone": "UTC"},
            "output_contract": {"required": ["case_id", "status", "new_items", "window"]},
        })
        with open(os.path.join(nwi, "records.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
            for row in [
                rec("E1", "Nested window inside paper", doi="10.3000/nestin", authors=["A One"],
                    journal="JW", published="2026-11-02", source_type="crossref"),
                rec("E2", "Nested window outside paper", doi="10.3000/nestout", authors=["A Two"],
                    journal="JW", published="2026-10-01", source_type="crossref"),
            ]:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        nww, nwo = os.path.join(td, "nested_window_w"), os.path.join(td, "nested_window_o")
        p_nw = run(os.path.join(SCRIPTS, "run_all.py"), "--input", nwi, "--work", nww, "--out", nwo)
        nw_res = jload(os.path.join(nwo, "result.json")) if p_nw.returncode == 0 else {}
        nw_doi = [w.get("doi") for w in nw_res.get("new_items") or []]
        check("case_nested_window_not_overridden_by_record_span",
              p_nw.returncode == 0 and nw_res.get("status") == "ok" and
              str((nw_res.get("window") or {}).get("start", "")).startswith("2026-11-01") and
              nw_doi == ["10.3000/nestin"],
              {"rc": p_nw.returncode, "status": nw_res.get("status"),
               "window": nw_res.get("window"), "new_dois": nw_doi})

        # v5 gap/catch-up fixture: prior snapshot covers W1, current window is W3,
        # records include one in the W2 gap and one in current W3.
        gpi = os.path.join(td, "gap_catchup", "input")
        os.makedirs(gpi, exist_ok=True)
        jdump(os.path.join(gpi, "case.json"), {
            "case_id": "selftest-gap-001", "topic": "Gap catch-up watch",
            "query": "gap catch-up watch", "sources": ["crossref"],
            "window": {"start": "2026-12-15T00:00:00Z", "end": "2026-12-22T00:00:00Z",
                       "timezone": "UTC"},
            "output_contract": {"required": ["case_id", "status", "new_items", "window_coverage",
                                             "selection_basis", "omissions"]},
        })
        jdump(os.path.join(gpi, "prior_snapshot.json"), {
            "window": {"start": "2026-12-01T00:00:00Z", "end": "2026-12-05T00:00:00Z",
                       "timezone": "UTC"},
            "works": {"doi:10.5000/prior": {
                "work_id": "doi:10.5000/prior", "doi": "10.5000/prior", "arxiv_id": None,
                "title_norm": "prior gap baseline", "version_hashes": ["gap_prior_hash"],
                "latest_version_hash": "gap_prior_hash", "status": "active",
                "versions": [{"version_hash": "gap_prior_hash", "title": "Prior gap baseline",
                              "doi": "10.5000/prior", "arxiv_id": None, "journal": "Gap J",
                              "authors": ["Gap Prior"], "published_date": "2026-12-03T00:00:00Z",
                              "updated_date": None, "imported_at": None,
                              "event_date": "2026-12-03T00:00:00Z", "status": "active",
                              "source_type": "publisher"}]}},
            "delivered_alert_keys": [],
        })
        with open(os.path.join(gpi, "records.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
            for row in [
                rec("G1", "Gap catch-up watch in W2", doi="10.5000/gap1", authors=["Gap One"],
                    journal="Gap J", published="2026-12-10", source_type="crossref"),
                rec("G2", "Gap catch-up watch current W3", doi="10.5000/cur1", authors=["Gap Two"],
                    journal="Gap J", published="2026-12-18", source_type="crossref"),
            ]:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        gw, go = os.path.join(td, "gap_w"), os.path.join(td, "gap_o")
        p_gap = run(os.path.join(SCRIPTS, "run_all.py"), "--input", gpi, "--work", gw, "--out", go)
        gap_res = jload(os.path.join(go, "result.json")) if p_gap.returncode == 0 else {}
        gap_checks = jload(os.path.join(gw, "checks.json")) if os.path.exists(os.path.join(gw, "checks.json")) else {}
        cov = gap_res.get("window_coverage") or []
        gap_new = {x.get("doi"): x for x in gap_res.get("new_items") or []}
        check("gap_window_coverage_contiguous_w1_w2_w3",
              p_gap.returncode == 0 and [c.get("window_id") for c in cov] == ["W1", "W2", "W3"] and
              all(c.get("scanned") is True for c in cov) and
              all(cov[i].get("end") == cov[i + 1].get("start") for i in range(len(cov) - 1)) and
              cov[1].get("new") == 1 and cov[2].get("new") == 1,
              {"rc": p_gap.returncode, "coverage": cov, "lines": p_gap.stdout.splitlines()})
        check("gap_catchup_new_items_window_ids_and_checks",
              gap_res.get("status") == "ok" and gap_checks.get("status") == "pass" and
              gap_new.get("10.5000/gap1", {}).get("window_id") == "W2" and
              gap_new.get("10.5000/cur1", {}).get("window_id") == "W3" and
              gap_res.get("window", {}).get("catch_up") is True and
              bool((gap_res.get("selection_basis") or {}).get("candidates")) and
              bool(gap_res.get("omissions")),
              {"status": gap_res.get("status"), "checks": gap_checks.get("summary"),
               "new": [{k: x.get(k) for k in ("doi", "window_id", "event_date", "change_type")}
                        for x in gap_res.get("new_items") or []],
               "window": gap_res.get("window")})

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
              {"bad_ext": bad_ext, "pycache": pycache, "symlinks": symlinks})

    print("\n%d/%d checks passed" % (len(checks) - len(failures), len(checks)))
    if failures:
        print("FAILED=" + ",".join(n for n, _ in failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
