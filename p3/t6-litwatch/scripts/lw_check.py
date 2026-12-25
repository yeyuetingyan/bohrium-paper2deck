#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 3: independent hard checks over subscription, window, dedupe, version chain, alerts and replay."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lw_common as C  # noqa: E402
import rubric_contract as R  # noqa: E402
import trace_log as T  # noqa: E402

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check_all(library, records_doc, sub, prior, delta, contract, trace_events, work):
    checks, hard = [], []

    def add(name, ok, detail, problems=None):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail,
                       "problems": problems or []})
        if not ok:
            hard.append(checks[-1])

    recs = records_doc.get("records") if isinstance(records_doc, dict) else records_doc
    recs = recs if isinstance(recs, list) else []
    works = delta.get("works") or []
    win = delta.get("window") or {}
    start = C.parse_ts(win.get("start"))
    end = C.parse_ts(win.get("end"))

    # 1 subscription config
    problems = []
    if not isinstance(sub, dict):
        sub = {}
    for k in ("subscription_id", "query"):
        if not sub.get(k):
            problems.append("missing:" + k)
    if not sub.get("topic"):
        problems.append("missing:topic")
    if not (isinstance(sub.get("sources"), list) and sub["sources"]):
        problems.append("missing:sources")
    if not isinstance(sub.get("window"), dict) or not (start and end and start < end):
        problems.append("invalid:window")
    dd = sub.get("dedupe") if isinstance(sub.get("dedupe"), dict) else {}
    if not dd.get("key_priority"):
        problems.append("missing:dedupe.key_priority")
    al = sub.get("alerts") if isinstance(sub.get("alerts"), dict) else {}
    if not al.get("types"):
        problems.append("missing:alerts.types")
    if not (isinstance(prior, dict) and isinstance(prior.get("works", {}), (dict, list))):
        problems.append("invalid:prior_snapshot")
    add("subscription_config", not problems,
        "bad=%s" % problems if problems else "subscription fields complete and window valid", problems)

    # 2 window continuity
    problems = []
    cont = win.get("continuity_status")
    prev_end = C.parse_ts(win.get("previous_end"))
    if cont not in ("first_window", "continuous", "overlap", "gap"):
        problems.append("unknown_continuity:%s" % cont)
    if cont in ("overlap", "gap") and not win.get("continuity_note"):
        problems.append("unexplained_" + str(cont))
    if prev_end and start and end and start != prev_end and cont == "continuous":
        problems.append("continuity_mismatch")
    if cont == "first_window" and (prior or {}).get("window", {}).get("end"):
        problems.append("first_window_but_prior_end_exists")
    if win.get("continuity_ok") is not True:
        problems.append("continuity_not_ok")
    add("window_continuous", not problems,
        "bad=%s" % problems if problems else "continuity=%s prev_end=%s start=%s" % (
            cont, win.get("previous_end"), win.get("start")), problems)

    # 3 records traceable to source hashes + unchanged metadata
    problems = []
    file_sha = {f.get("path"): f.get("sha256") for f in library.get("files") or []}
    rec_map = {(r.get("_source_file"), r.get("record_id")): r for r in recs}
    rec_by_sha = {(r.get("_source_sha256"), r.get("record_id")): r for r in recs}
    for w in works:
        for v in w.get("versions") or []:
            matched_any = False
            for sr in v.get("source_records") or []:
                sf = sr.get("source_file")
                if sf not in file_sha:
                    problems.append("%s:source_file_not_in_input:%s" % (w.get("work_id"), sf))
                    continue
                if sr.get("source_sha256") != file_sha.get(sf):
                    problems.append("%s:source_sha_mismatch:%s" % (w.get("work_id"), sf))
                if sr.get("from_prior_snapshot") or sr.get("source_type") == "prior_snapshot":
                    # Prior snapshot versions are provenance-bound by the snapshot file hash.
                    matched_any = True
                    continue
                src = rec_map.get((sf, sr.get("record_id"))) or rec_by_sha.get(
                    (sr.get("source_sha256"), sr.get("record_id")))
                if not src:
                    problems.append("%s:source_record_missing:%s/%s" % (
                        w.get("work_id"), sf, sr.get("record_id")))
                    continue
                ok_meta = True
                for key in ("title", "doi", "published_date", "status"):
                    vv, sv = v.get(key), src.get(key)
                    if key == "doi":
                        vv, sv = C.norm_doi(vv), C.norm_doi(sv)
                    elif key == "status":
                        sv = "retracted" if str(sv or "").startswith("retract") else (
                            "correction" if ("correct" in str(sv or "") or "errat" in str(sv or "")) else "active")
                    elif key == "title":
                        vv, sv = C.norm_title(vv), C.norm_title(sv)
                    if vv != sv:
                        ok_meta = False
                if ok_meta:
                    matched_any = True
            if v.get("source_records") and not matched_any:
                problems.append("%s:%s_metadata_no_source_match" % (w.get("work_id"), v.get("version_id")))
    add("records_traceable", not problems,
        "bad=%s" % problems[:10] if problems else "versions=%d records=%d source_hashes_match" % (
            sum(len(w.get("versions") or []) for w in works), len(recs)), problems)

    # 4 metadata accuracy / missing flagged
    problems = []
    missing_decl = {m.get("work_id"): set(m.get("missing") or []) for m in delta.get("missing_metadata") or []}
    for w in works:
        if w.get("change_type") not in ("new", "preprint_to_published", "version_update", "retraction",
                                        "correction", "delayed_index"):
            continue
        miss = []
        if not w.get("title"):
            miss.append("title")
        if not w.get("authors"):
            miss.append("authors")
        if not (w.get("journal") or w.get("arxiv_id") or w.get("source_type") in ("preprint", "arxiv")):
            miss.append("journal_or_preprint_source")
        if not w.get("published_date"):
            miss.append("published_date")
        declared = missing_decl.get(w["work_id"], set())
        if set(miss) != set(declared):
            problems.append("%s:missing_metadata_declared_mismatch:%s vs %s" % (
                w["work_id"], sorted(miss), sorted(declared)))
        if w.get("doi") and not str(w["doi"]).startswith("10."):
            problems.append("%s:doi_not_normalized" % w["work_id"])
        for it in delta.get("new_items") or []:
            if it.get("work_id") == w["work_id"]:
                if not it.get("source_locators"):
                    problems.append("%s:new_item_no_source_locator" % w["work_id"])
    add("metadata_accuracy", not problems,
        "bad=%s" % problems[:10] if problems else "missing_metadata=%d all flagged, normalized fields match sources" % (
            len(delta.get("missing_metadata") or [])), problems)

    # 5 dedupe merge
    problems = []
    seen = {}
    for w in works:
        for ident in w.get("identities") or []:
            if ident in seen:
                problems.append("duplicate_identity:%s:%s" % (ident, w.get("work_id")))
            seen[ident] = w.get("work_id")
        if w.get("merge_relation") == "preprint_to_published":
            if len(w.get("versions") or []) < 2:
                problems.append("%s:preprint_merge_but_single_version" % w.get("work_id"))
            if not any(v.get("arxiv_id") for v in w.get("versions") or []):
                problems.append("%s:preprint_merge_without_arxiv_version" % w.get("work_id"))
            if not any(v.get("doi") for v in w.get("versions") or []):
                problems.append("%s:preprint_merge_without_doi_version" % w.get("work_id"))
    for d in delta.get("duplicate_records") or []:
        if not any(w.get("work_id") == d.get("work_id") for w in works):
            problems.append("duplicate_record_work_missing:%s" % d.get("work_id"))
    # explicit related_doi records must not remain separate works
    by_doi = {w.get("doi"): w for w in works if w.get("doi")}
    for r in recs:
        rd = C.norm_doi(r.get("related_doi"))
        if rd and rd in by_doi:
            owner = by_doi[rd]
            if not any(any(sr.get("record_id") == r.get("record_id") for sr in v.get("source_records") or [])
                       for v in owner.get("versions") or []):
                problems.append("related_doi_not_merged:%s" % r.get("record_id"))
    add("dedupe_merge", not problems,
        "bad=%s" % problems[:10] if problems else "works=%d identities unique, duplicate_records=%d" % (
            len(works), len(delta.get("duplicate_records") or [])), problems)

    # 6 window delta valid
    problems = []
    for it in delta.get("new_items") or []:
        ev = C.parse_ts(it.get("event_date"))
        if not it.get("is_new_in_window"):
            problems.append("%s:new_item_flagged_not_in_window" % it.get("work_id"))
        if not (ev and start and end and start <= ev <= end):
            problems.append("%s:new_item_event_outside_window" % it.get("work_id"))
    for it in delta.get("newly_indexed") or []:
        if not it.get("event_date"):
            problems.append("%s:delayed_index_missing_event_date" % it.get("work_id"))
    for ex in delta.get("excluded") or []:
        if ex.get("reason") == "out_of_window":
            ev = C.parse_ts(ex.get("event_date"))
            if ev and start and end and start <= ev <= end:
                problems.append("%s:excluded_but_in_window" % ex.get("work_id"))
            if any(x.get("work_id") == ex.get("work_id") for x in delta.get("new_items") or []):
                problems.append("%s:both_excluded_and_new" % ex.get("work_id"))
    if not (win.get("window_valid") and delta.get("window", {}).get("start") and delta.get("window", {}).get("end")):
        problems.append("window_not_valid")
    for md in delta.get("missing_date") or []:
        if any(x.get("work_id") == md.get("work_id") for x in delta.get("new_items") or []):
            problems.append("%s:missing_date_but_new" % md.get("work_id"))
    add("delta_window_valid", not problems,
        "bad=%s" % problems[:10] if problems else "new=%d delayed_index=%d excluded=%d" % (
            len(delta.get("new_items") or []), len(delta.get("newly_indexed") or []),
            len(delta.get("excluded") or [])), problems)

    # 7 version chain
    problems = []
    n_multi = 0
    for w in works:
        vs = w.get("versions") or []
        if len(vs) > 1:
            n_multi += 1
        hashes = [v.get("version_hash") for v in vs]
        if len(set(hashes)) != len(hashes):
            problems.append("%s:duplicate_version_hash" % w.get("work_id"))
        if w.get("version_hashes") != hashes:
            problems.append("%s:version_hashes_mismatch" % w.get("work_id"))
        dates = [v.get("event_date") or "" for v in vs]
        if dates != sorted(dates):
            problems.append("%s:versions_not_sorted" % w.get("work_id"))
        for v in vs:
            if not v.get("source_records"):
                problems.append("%s:%s:no_source_records" % (w.get("work_id"), v.get("version_id")))
            if w.get("merge_relation") == "preprint_to_published" and v.get("status") not in ("active", "retracted", "correction"):
                problems.append("%s:bad_version_status" % w.get("work_id"))
    add("version_chain", not problems,
        "bad=%s" % problems[:10] if problems else "works=%d multi_version=%d" % (len(works), n_multi), problems)

    # 8 alerts suppression + idempotency
    problems = []
    alerts = delta.get("alerts") or []
    suppressed = delta.get("suppressed") or []
    apol = delta.get("alert_policy") or sub.get("alerts") or {}
    allowed = set(apol.get("types") or [])
    max_alerts = int(apol.get("max_per_window") or 20)
    if len(alerts) > max_alerts:
        problems.append("alerts_exceed_max_per_window")
    keys = [a.get("alert_key") for a in alerts]
    if len(set(keys)) != len(keys):
        problems.append("duplicate_alert_keys")
    prior_keys = set((prior or {}).get("delivered_alert_keys") or [])
    for a in alerts:
        if a.get("type") not in allowed:
            problems.append("%s:alert_type_not_enabled" % a.get("alert_id"))
        if a.get("alert_key") in prior_keys:
            problems.append("%s:already_delivered_alert_reissued" % a.get("alert_id"))
        win_end_s = C.iso(end) or ""
        w = next((x for x in works if x.get("work_id") == a.get("work_id")), None)
        if not w:
            problems.append("%s:work_missing" % a.get("alert_id"))
            continue
        if a.get("change_type") in ("new", "retraction", "correction", "version_update", "preprint_to_published"):
            if not w.get("new_version_hashes") and a.get("change_type") != "retraction":
                problems.append("%s:alert_for_unchanged_work" % a.get("alert_id"))
        if not (a.get("delivery") or {}).get("idempotency_key"):
            problems.append("%s:no_delivery_idempotency_key" % a.get("alert_id"))
    for s in suppressed:
        if not s.get("reason"):
            problems.append("suppressed_without_reason")
    delivery = delta.get("delivery_record") or []
    if len(delivery) != len(alerts):
        problems.append("delivery_record_count_mismatch")
    dmap = {d.get("alert_id"): d for d in delivery}
    for a in alerts:
        d = dmap.get(a.get("alert_id"))
        if not d or d.get("alert_key") != a.get("alert_key") or d.get("status") not in ("queued", "delivered"):
            problems.append("%s:delivery_record_missing" % a.get("alert_id"))
    for s in suppressed:
        if s.get("reason") == "already_delivered_idempotent" and s.get("alert_key") not in prior_keys:
            problems.append("suppressed_idempotent_key_not_in_prior")
    add("alerts_suppression", not problems,
        "bad=%s" % problems[:10] if problems else "alerts=%d suppressed=%d delivery=%d" % (
            len(alerts), len(suppressed), len(delivery)), problems)

    # 9 snapshot contract
    problems = []
    nxt = delta.get("snapshot_next") or {}
    if not isinstance(nxt.get("works"), dict):
        problems.append("snapshot_works_not_object")
    elif not {w.get("work_id") for w in works}.issubset(set(nxt["works"].keys())):
        problems.append("snapshot_works_mismatch")
    if (nxt.get("window") or {}).get("end") != win.get("end"):
        problems.append("snapshot_window_end_mismatch")
    if not set(keys).issubset(set(nxt.get("delivered_alert_keys") or [])):
        problems.append("snapshot_missing_delivered_keys")
    if not set((prior or {}).get("delivered_alert_keys") or []).issubset(
            set(nxt.get("delivered_alert_keys") or [])):
        problems.append("snapshot_lost_prior_delivered_keys")
    for wid, sw in (nxt.get("works") or {}).items():
        if not sw.get("version_hashes"):
            problems.append("%s:snapshot_no_version_hashes" % wid)
            continue
        if sw.get("latest_version_hash") not in (sw.get("version_hashes") or []):
            problems.append("%s:snapshot_latest_hash_invalid" % wid)
        w = next((x for x in works if x.get("work_id") == wid), None)
        if not w:
            continue
        if sw.get("version_hashes") != w.get("version_hashes"):
            problems.append("%s:snapshot_version_hashes_mismatch" % wid)
        if [v.get("version_hash") for v in sw.get("versions") or []] != w.get("version_hashes"):
            problems.append("%s:snapshot_version_content_mismatch" % wid)
    add("snapshot_contract", not problems,
        "bad=%s" % problems[:10] if problems else "snapshot works=%d delivered_keys=%d" % (
            len(nxt.get("works") or {}), len(nxt.get("delivered_alert_keys") or [])), problems)

    # 10 replay record complete
    problems = []
    rp = delta.get("replay") or {}
    file_sha = {f.get("path"): f.get("sha256") for f in library.get("files") or []}
    if not rp.get("commands"):
        problems.append("missing_commands")
    ih = rp.get("input_hashes") or {}
    if ih != file_sha:
        for k in set(ih) | set(file_sha):
            if ih.get(k) != file_sha.get(k):
                problems.append("input_hash_mismatch:" + str(k))
    if rp.get("subscription_sha256") != C.sha256_file(os.path.join(work, "subscription.json")):
        problems.append("subscription_hash_mismatch")
    if rp.get("records_sha256") != C.sha256_file(os.path.join(work, "records.json")):
        problems.append("records_hash_mismatch")
    if rp.get("prior_snapshot_sha256") != C.sha256_file(os.path.join(work, "snapshot_prev.json")):
        problems.append("prior_snapshot_hash_mismatch")
    lib_prior_sha = ((library.get("hashes") or {}).get("prior_snapshot_sha256")
                     if isinstance(library, dict) else None)
    if lib_prior_sha and rp.get("prior_snapshot_sha256") != lib_prior_sha:
        problems.append("prior_snapshot_hash_mismatch_vs_prep")
    if rp.get("query") != sub.get("query"):
        problems.append("query_mismatch")
    if not rp.get("dedupe_keys"):
        problems.append("missing_dedupe_keys")
    if not rp.get("alert_policy"):
        problems.append("missing_alert_policy")
    if not rp.get("replay_scope"):
        problems.append("missing_replay_scope")
    add("replay_record_complete", not problems,
        "bad=%s" % problems[:10] if problems else "commands=%d input_hashes=%d subscription/records bound" % (
            len(rp.get("commands") or []), len(ih)), problems)

    # 11 missing/conflict/failure records
    problems = []
    for key in ("missing_metadata", "missing_date", "conflicts", "failures", "recoveries"):
        if not isinstance(delta.get(key), list):
            problems.append("missing_list:" + key)
    for ex in delta.get("excluded") or []:
        if ex.get("reason") not in ("out_of_window", "missing_date"):
            problems.append("unknown_exclusion_reason:%s" % ex.get("reason"))
    for c in delta.get("conflicts") or []:
        if not c.get("type") or not c.get("work_id"):
            problems.append("conflict_missing_fields")
    for w in works:
        titles = {C.norm_title(v.get("title")) for v in w.get("versions") or [] if v.get("title")}
        if len(titles) > 1 and not any(c.get("type") == "title_conflict" and c.get("work_id") == w.get("work_id")
                                       for c in delta.get("conflicts") or []):
            problems.append("%s:unflagged_title_conflict" % w.get("work_id"))
    add("missing_conflict_flagged", not problems,
        "bad=%s" % problems[:10] if problems else "failures=%d recoveries=%d conflicts=%d missing_metadata=%d missing_date=%d" % (
            len(delta.get("failures") or []), len(delta.get("recoveries") or []),
            len(delta.get("conflicts") or []), len(delta.get("missing_metadata") or []),
            len(delta.get("missing_date") or [])), problems)

    # 12 closed loop + scoring contract
    problems = []
    loop = delta.get("closed_loop") or []
    expect_steps = [("subscription_config", "订阅配置"), ("windowed_search", "按时间窗检索"),
                    ("snapshot_compare", "与上一次快照比对"), ("new_items_list", "产出新增清单"),
                    ("rule_alerts", "按规则提醒"), ("delivery_record", "提醒投递记录")]
    if len(loop) != 6:
        problems.append("closed_loop_len:%d" % len(loop))
    else:
        for item, (st, label) in zip(loop, expect_steps):
            if item.get("step") != st or item.get("label") != label:
                problems.append("closed_loop_step_mismatch:" + st)
    add("closed_loop_complete", not problems,
        "bad=%s" % problems[:8] if problems else "6 closed-loop steps present with exact labels", problems)

    expected_contract = R.build_contract(delta, BASE_DIR)
    contract_problems, names = R.validate_contract(contract, expected_contract, BASE_DIR)
    add("scoring_contract_fields", not contract_problems,
        "bad=%s" % contract_problems[:12] if contract_problems else
        "%d rubric fields present and values re-derived" % len(names), contract_problems)

    # 13 trace
    problems = []
    steps = {}
    for ev in trace_events or []:
        if ev.get("status") in ("ok", "partial", "fail"):
            steps.setdefault(ev.get("step"), []).append(ev)
            if not ev.get("outputs"):
                problems.append("%s:no_outputs" % ev.get("step"))
            if not ev.get("evidence_locator"):
                problems.append("%s:no_evidence_locator" % ev.get("step"))
            if ev.get("step") in ("prep", "scan"):
                for out in ev.get("outputs") or []:
                    if not os.path.exists(os.path.join(work, out)):
                        problems.append("%s:missing_artifact:%s" % (ev.get("step"), out))
        elif ev.get("status") == "recovered":
            for k in ("raw_error", "fix", "rerun_reading", "recovers_seq"):
                if not ev.get(k):
                    problems.append("recovery_missing:" + k)
    for req in ("prep", "scan"):
        if req not in steps:
            problems.append("missing_step:" + req)
    add("trace_chain_complete", not problems,
        "bad=%s" % problems[:10] if problems else "steps=%s" % ",".join(sorted(steps.keys())), problems)

    status = "pass" if not hard else "fail"
    return {"checks": checks, "hard_failures": hard, "status": status,
            "summary": {"n_checks": len(checks), "n_failed": len(hard),
                        "n_works": len(works), "n_alerts": len(alerts)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    library = C.read_json(os.path.join(work, "library.json"))
    records_doc = C.read_json(os.path.join(work, "records.json"), default={})
    sub = C.read_json(os.path.join(work, "subscription.json"), default={})
    prior = C.read_json(os.path.join(work, "snapshot_prev.json"), default={})
    delta = C.read_json(os.path.join(work, "delta.json"))
    if not isinstance(delta, dict):
        print("lw_check: missing delta.json; run lw_scan.py first", file=sys.stderr)
        return 2
    # contract is embedded in delta.json
    contract = delta.get("scoring_contract")
    trace_events = T.read_events(work)
    report = check_all(library if isinstance(library, dict) else {}, records_doc if isinstance(records_doc, dict) else {},
                       sub if isinstance(sub, dict) else {}, prior if isinstance(prior, dict) else {},
                       delta, contract, trace_events, work)
    out = os.path.join(work, "checks.json") if not args.out else args.out
    C.write_json(out, report)
    print("lw_check: %d checks, %d failed" % (len(report["checks"]), len(report["hard_failures"])))
    for c in report["hard_failures"]:
        print("FAIL", c["check"], "::", c["detail"])
    raw = "\n".join("FAIL %s :: %s" % (c["check"], c["detail"]) for c in report["hard_failures"])
    if report["status"] == "pass":
        T.append(work, "check", "ok", "lw_check.py", outputs=["checks.json"],
                 evidence_locator="work:checks.json#checks",
                 command="python scripts/lw_check.py --work %s" % work,
                 rerun_reading="rc=0 checks=%d failed=0" % len(report["checks"]),
                 extra={"n_checks": len(report["checks"])})
    else:
        T.append(work, "check", "fail", "lw_check.py", outputs=["checks.json"],
                 evidence_locator="work:checks.json#hard_failures",
                 raw_error=raw or "hard_failures",
                 fix="按 FAIL 行修复 subscription/records/delta 对应字段后重跑 lw_scan.py 与 lw_check.py",
                 command="python scripts/lw_check.py --work %s" % work,
                 extra={"n_checks": len(report["checks"]), "n_failed": len(report["hard_failures"])})
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
