#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2: dedupe source records, merge versions, compare prior snapshot and emit delta + alerts."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lw_common as C  # noqa: E402
import rubric_contract as R  # noqa: E402
import trace_log as T  # noqa: E402

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def arxiv_base(v):
    s = C.norm_arxiv(v)
    if not s:
        return None
    return s.split("v")[0] if "v" in s[2:] else s


def version_hash(rec, work_id):
    parts = [work_id, rec.get("doi") or "", arxiv_base(rec.get("arxiv_id")) or "",
             C.norm_title(rec.get("title")) or "", rec.get("published_date") or "",
             rec.get("updated_date") or "", rec.get("journal") or "", rec.get("version") or "",
             rec.get("status") or "active"]
    return C.sha256_text("|".join(str(x) for x in parts))[:20]


def status_priority(v):
    s = str(v.get("status") or "active")
    return 2 if s == "retracted" else (1 if s == "correction" else 0)


def prior_index(prior):
    works = prior.get("works") if isinstance(prior, dict) else None
    out = {}
    if isinstance(works, dict):
        for k, v in works.items():
            if isinstance(v, dict):
                out[k] = v
            elif isinstance(v, list):
                out[k] = {"version_hashes": v}
    elif isinstance(works, list):
        for v in works:
            if isinstance(v, dict):
                k = v.get("work_id") or v.get("id") or v.get("doi") or v.get("title")
                if k:
                    out[str(k)] = v
    return out


def find_prior(work, pidx):
    keys = [work["work_id"]]
    for ident in work.get("identities") or []:
        keys.append(ident)
        keys.append(ident.replace("doi:", "doi:"))
    for k in keys:
        if k in pidx:
            return pidx[k]
    # match by doi/arxiv/title aliases stored inside prior entries
    for k, v in pidx.items():
        if work.get("doi") and v.get("doi") == work.get("doi"):
            return v
        if work.get("arxiv_id") and v.get("arxiv_id") == work.get("arxiv_id"):
            return v
        if work.get("title_norm") and v.get("title_norm") == work.get("title_norm"):
            return v
    return None


def build_window_coverage(prior_win, sub_start, sub_end):
    """Return contiguous coverage segments: prior W1 (only on gap), gap catch-up windows, current."""
    prior_win = prior_win if isinstance(prior_win, dict) else {}
    prev_start = C.parse_ts(prior_win.get("start"))
    prev_end = C.parse_ts(prior_win.get("end"))
    window_valid = bool(sub_start and sub_end and sub_start < sub_end)
    has_gap = bool(window_valid and prev_end and prev_end < sub_start)
    coverage = []
    prior_id = None
    if has_gap:
        if prev_start and prev_end and prev_start < prev_end:
            prior_id = "W1"
            coverage.append({"window_id": prior_id, "start": C.iso(prev_start), "end": C.iso(prev_end),
                             "scanned": True, "new": 0, "delayed_index": 0})
        cur = prev_end
        while cur < sub_start:
            nxt = min(cur + dt.timedelta(days=30), sub_start)
            coverage.append({"window_id": "W%d" % (len(coverage) + 1), "start": C.iso(cur),
                             "end": C.iso(nxt), "scanned": True, "new": 0, "delayed_index": 0})
            cur = nxt
    current_id = "W%d" % (len(coverage) + 1)
    coverage.append({"window_id": current_id, "start": C.iso(sub_start), "end": C.iso(sub_end),
                     "scanned": window_valid, "new": 0, "delayed_index": 0})
    return coverage, has_gap, prev_start, prev_end, prior_id, current_id


def window_id_for(event_dt, coverage, prior_id, current_id, sub_start, sub_end):
    if not event_dt:
        return None
    for seg in coverage:
        if seg.get("window_id") == prior_id:
            continue
        s, e = C.parse_ts(seg.get("start")), C.parse_ts(seg.get("end"))
        if not (s and e):
            continue
        if seg.get("window_id") == current_id:
            if sub_start <= event_dt <= sub_end:
                return current_id
        elif s <= event_dt < e:
            return seg.get("window_id")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    library = C.read_json(os.path.join(work, "library.json"), default={})
    rec_doc = C.read_json(os.path.join(work, "records.json"), default={})
    sub = C.read_json(os.path.join(work, "subscription.json"), default={})
    prior = C.read_json(os.path.join(work, "snapshot_prev.json"), default={})
    if not isinstance(sub, dict):
        sub = {}
    if not isinstance(prior, dict):
        prior = {}
    if isinstance(rec_doc, list):
        rec_doc = {"records": rec_doc}
    if not isinstance(rec_doc, dict):
        rec_doc = {"records": []}
    raw_records = [r for r in (rec_doc.get("records") or []) if isinstance(r, dict)]

    files = library.get("files") or []
    file_names = {f.get("path") for f in files}
    warnings, failures = [], []
    for u in library.get("unsupported") or []:
        failures.append({"stage": "prep", **u})
    win_cfg = sub.get("window") if isinstance(sub.get("window"), dict) else {}
    start = C.parse_ts(win_cfg.get("start"))
    end = C.parse_ts(win_cfg.get("end"))
    sub_start, sub_end = start, end
    window_valid = bool(start and end and start < end)
    prior_win_cfg = prior.get("window") if isinstance(prior.get("window"), dict) else {}
    coverage, has_gap, prev_start, prev_end, prior_wid, current_wid = build_window_coverage(
        prior_win_cfg, sub_start, sub_end)
    scan_start = prev_end if (has_gap and prev_end) else sub_start
    errors = []
    if not window_valid:
        errors.append("subscription_window_invalid_or_missing")
    if not str(sub.get("query") or "").strip():
        errors.append("subscription_query_missing")
    if not sub.get("subscription_id"):
        errors.append("subscription_id_missing")

    # Normalize records lightweight extras.
    recs = []
    for i, r in enumerate(raw_records):
        r = dict(r)
        r.setdefault("record_id", "R%04d" % (i + 1))
        r["title_norm"] = C.norm_title(r.get("title"))
        r["doi"] = C.norm_doi(r.get("doi"))
        r["arxiv_id"] = C.norm_arxiv(r.get("arxiv_id"))
        r["first_author"] = C.first_author(r.get("authors"))
        r["_idx"] = i
        recs.append(r)

    # Union-find over records for DOI / arXiv / title+year (+ explicit related DOI).
    parent = list(range(len(recs)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    def year(rec):
        d = C.parse_ts(rec.get("published_date") or rec.get("updated_date") or rec.get("imported_at"))
        return d.year if d else None

    by_doi, by_arxiv, by_title = {}, {}, {}
    for i, r in enumerate(recs):
        if r["doi"]:
            if r["doi"] in by_doi:
                union(by_doi[r["doi"]], i)
            else:
                by_doi[r["doi"]] = i
        if r["arxiv_id"]:
            ab = arxiv_base(r["arxiv_id"])
            if ab in by_arxiv:
                union(by_arxiv[ab], i)
            else:
                by_arxiv[ab] = i
        if r["title_norm"]:
            tk = (r["title_norm"], year(r), r["first_author"])
            if tk in by_title:
                union(by_title[tk], i)
            else:
                by_title[tk] = i
        if r.get("related_doi") and C.norm_doi(r.get("related_doi")) in by_doi:
            union(by_doi[C.norm_doi(r.get("related_doi"))], i)
    # second pass explicit related DOI now that all dois are indexed
    for i, r in enumerate(recs):
        rd = C.norm_doi(r.get("related_doi"))
        if rd and rd in by_doi:
            union(by_doi[rd], i)

    groups = {}
    for i, r in enumerate(recs):
        groups.setdefault(find(i), []).append(r)

    works = []
    duplicate_records = []
    conflicts = []
    for gi, grp in enumerate(groups.values()):
        dois = sorted({r["doi"] for r in grp if r.get("doi")})
        arx = sorted({arxiv_base(r.get("arxiv_id")) for r in grp if r.get("arxiv_id")})
        title_norm = next((r["title_norm"] for r in grp if r.get("title_norm")), None)
        doi = dois[0] if dois else None
        arxiv_id = arx[0] if arx else None
        if doi:
            wid = "doi:" + doi
        elif arxiv_id:
            wid = "arxiv:" + arxiv_id
        else:
            wid = "title:" + C.sha256_text("%s|%s" % (title_norm or "", next((year(r) for r in grp), "")))[:12]

        # choose best metadata record: publisher with journal/doi > arxiv > others
        def meta_score(r):
            s = 0
            if r.get("journal"):
                s += 3
            if r.get("doi"):
                s += 3
            st = str(r.get("source_type") or "").lower()
            if "publisher" in st or "journal" in st or "crossref" in st:
                s += 2
            if r.get("authors"):
                s += 1
            if r.get("published_date"):
                s += 1
            return s
        best = sorted(grp, key=lambda r: (-meta_score(r), r.get("_idx", 0)))[0]
        # group versions by version hash (same content across duplicate sources becomes one version)
        vmap = {}
        for r in grp:
            vh = version_hash(r, wid)
            if vh not in vmap:
                vmap[vh] = {"version_hash": vh, "records": [], "work_id": wid}
            vmap[vh]["records"].append(r)
        versions = []
        for vi, (vh, vobj) in enumerate(sorted(vmap.items())):
            vrecs = sorted(vobj["records"], key=lambda r: r.get("_idx", 0))
            prim = sorted(vrecs, key=lambda r: (-meta_score(r), r.get("_idx", 0)))[0]
            status = "retracted" if any(str(r.get("status") or "").lower().startswith("retract") for r in vrecs) else (
                "correction" if any("correct" in str(r.get("status") or "").lower() or "errat" in str(r.get("status") or "").lower() for r in vrecs) else "active")
            pub = C.parse_ts(prim.get("published_date"))
            upd = C.parse_ts(prim.get("updated_date"))
            imp = C.parse_ts(prim.get("imported_at"))
            event_dt = imp or pub or upd
            versions.append({
                "version_id": "V%d" % (vi + 1), "version_hash": vh,
                "title": prim.get("title"), "doi": prim.get("doi"),
                "arxiv_id": prim.get("arxiv_id"), "journal": prim.get("journal"),
                "authors": prim.get("authors") or [], "published_date": prim.get("published_date"),
                "updated_date": prim.get("updated_date"), "imported_at": prim.get("imported_at"),
                "event_date": C.iso(event_dt), "status": status,
                "source_type": prim.get("source_type"),
                "source_records": [{"source_file": r.get("_source_file"),
                                    "source_sha256": r.get("_source_sha256"),
                                    "record_id": r.get("record_id"),
                                    "source_index": r.get("_source_index"),
                                    "source_type": r.get("source_type"),
                                    "record_status": r.get("status")} for r in vrecs],
                "source_files": sorted({r.get("_source_file") for r in vrecs if r.get("_source_file")}),
            })
            if len(vrecs) > 1:
                duplicate_records.append({"work_id": wid, "version_hash": vh,
                                          "n_records": len(vrecs),
                                          "record_ids": [r.get("record_id") for r in vrecs],
                                          "source_files": sorted({r.get("_source_file") for r in vrecs})})
        versions.sort(key=lambda v: (v.get("event_date") or "", status_priority(v),
                                     v.get("version_hash") or ""))
        for i, v in enumerate(versions):
            v["version_id"] = "V%d" % (i + 1)
        vhashes = [v["version_hash"] for v in versions]
        has_pre = any(v.get("arxiv_id") and not v.get("doi") for v in versions)
        has_pub = any(v.get("doi") and (v.get("journal") or "publisher" in str(v.get("source_type") or "")) for v in versions)
        merge_relation = "preprint_to_published" if (has_pre and has_pub) else "single_version"
        # conflict flags
        titles = {C.norm_title(v.get("title")) for v in versions if v.get("title")}
        if len(titles) > 1:
            conflicts.append({"type": "title_conflict", "work_id": wid, "titles": sorted(t for t in titles if t)})
        pubs = {v.get("published_date")[:10] for v in versions if v.get("published_date") and has_pre and has_pub}
        if len(pubs) > 1:
            conflicts.append({"type": "preprint_published_date_differs", "work_id": wid, "dates": sorted(pubs)})
        wdoc = {
            "work_id": wid, "identities": [x for x in (
                ("doi:" + doi) if doi else None, ("arxiv:" + arxiv_id) if arxiv_id else None,
                ("title:" + title_norm) if title_norm else None) if x],
            "doi": doi, "arxiv_id": arxiv_id, "title_norm": title_norm,
            "title": best.get("title"), "authors": best.get("authors") or [],
            "journal": best.get("journal"), "published_date": best.get("published_date"),
            "updated_date": best.get("updated_date"), "source_type": best.get("source_type"),
            "versions": versions, "version_hashes": vhashes,
            "merge_relation": merge_relation,
            "duplicate_records_merged": sum(1 for d in duplicate_records if d.get("work_id") == wid),
        }
        works.append(wdoc)

    # prior comparison
    pidx = prior_index(prior)
    prev_end = C.parse_ts((prior.get("window") or {}).get("end")) if isinstance(prior.get("window"), dict) else None
    delivered_prior = set(prior.get("delivered_alert_keys") or [])
    new_items, newly_indexed, updates, retractions, corrections = [], [], [], [], []
    unchanged, excluded, missing_metadata, missing_date = [], [], [], []
    work_views = []
    for w in works:
        pw = find_prior(w, pidx)
        prior_hashes = set((pw or {}).get("version_hashes") or [])
        prior_status = (pw or {}).get("status")
        # Merge prior snapshot versions into the same work so a preprint from the previous
        # window and its published version from this window form one version chain.
        if pw and pw.get("versions"):
            cur_hashes = {v.get("version_hash") for v in w["versions"]}
            prior_file = None
            prior_sha = None
            for lf in files:
                if lf.get("path") in ("prior_snapshot.json", "snapshot_prev.json", "snapshot.json"):
                    prior_file, prior_sha = lf.get("path"), lf.get("sha256")
                    break
            for pv in pw.get("versions") or []:
                if pv.get("version_hash") in cur_hashes or not pv.get("version_hash"):
                    continue
                nv = {k: pv.get(k) for k in (
                    "version_hash", "title", "doi", "arxiv_id", "journal", "authors",
                    "published_date", "updated_date", "imported_at", "event_date",
                    "status", "source_type")}
                nv["from_prior_snapshot"] = True
                nv["source_records"] = [{
                    "source_file": prior_file or "prior_snapshot.json",
                    "source_sha256": prior_sha,
                    "record_id": "prior:" + str(pv.get("version_hash")),
                    "source_index": None, "source_type": "prior_snapshot",
                    "record_status": pv.get("status"), "from_prior_snapshot": True,
                }]
                nv["source_files"] = [prior_file or "prior_snapshot.json"]
                w["versions"].append(nv)
            w["versions"].sort(key=lambda v: (v.get("event_date") or "", status_priority(v),
                                              v.get("version_hash") or ""))
            for i, v in enumerate(w["versions"]):
                v["version_id"] = "V%d" % (i + 1)
            w["version_hashes"] = [v["version_hash"] for v in w["versions"]]
            has_pre = any(v.get("arxiv_id") and not v.get("doi") for v in w["versions"])
            has_pub = any(v.get("doi") for v in w["versions"])
            if has_pre and has_pub:
                w["merge_relation"] = "preprint_to_published"
            pubs = {v.get("published_date")[:10] for v in w["versions"]
                    if v.get("published_date") and has_pre and has_pub}
            if len(pubs) > 1 and not any(c.get("type") == "preprint_published_date_differs" and
                                         c.get("work_id") == w["work_id"] for c in conflicts):
                conflicts.append({"type": "preprint_published_date_differs", "work_id": w["work_id"],
                                  "dates": sorted(pubs)})
        added = [v for v in w["versions"] if v["version_hash"] not in prior_hashes]
        # event date of newly added versions (or latest if new work)
        cand_versions = added if added else w["versions"]
        event_dts = [C.parse_ts(v.get("event_date")) for v in cand_versions if v.get("event_date")]
        event_dt = max(event_dts) if event_dts else None
        pub_dts = [C.parse_ts(v.get("published_date")) for v in w["versions"] if v.get("published_date")]
        published_dt = min(pub_dts) if pub_dts else None
        in_window = bool(window_valid and event_dt and scan_start <= event_dt <= end)
        published_before = bool(published_dt and scan_start and published_dt < scan_start)
        wid = window_id_for(event_dt, coverage, prior_wid, current_wid, sub_start, sub_end)
        current_status = "retracted" if any(v.get("status") == "retracted" for v in added or w["versions"]) else (
            "correction" if any(v.get("status") == "correction" for v in added or w["versions"]) else "active")
        if not event_dt:
            missing_date.append({"work_id": w["work_id"], "title": w.get("title"),
                                 "reason": "missing_event_date"})
        # metadata check
        miss = []
        if not w.get("title"):
            miss.append("title")
        if not w.get("authors"):
            miss.append("authors")
        if not (w.get("journal") or w.get("arxiv_id") or w.get("source_type") in ("preprint", "arxiv")):
            miss.append("journal_or_preprint_source")
        if not w.get("published_date"):
            miss.append("published_date")
        if miss:
            missing_metadata.append({"work_id": w["work_id"], "title": w.get("title"), "missing": miss})

        change_type = "unchanged"
        if current_status == "retracted" and prior_status != "retracted":
            change_type = "retraction"
        elif current_status == "correction" and not added and prior_status != "correction" and w["versions"] and w["versions"][-1].get("status") == "correction":
            change_type = "correction"
        elif not pw:
            if not event_dt:
                change_type = "excluded"
                excluded.append({"work_id": w["work_id"], "reason": "missing_date", "title": w.get("title")})
            elif not in_window:
                change_type = "excluded"
                excluded.append({"work_id": w["work_id"], "reason": "out_of_window",
                                 "event_date": C.iso(event_dt), "title": w.get("title")})
            elif published_before:
                change_type = "delayed_index"
            else:
                change_type = "new"
        elif added:
            if current_status == "retracted":
                change_type = "retraction"
            elif current_status == "correction":
                change_type = "correction"
            elif any(v.get("doi") for v in added) and any(v.get("arxiv_id") and not v.get("doi") for v in w["versions"]):
                change_type = "preprint_to_published"
            elif any(v.get("status") == "correction" for v in added):
                change_type = "correction"
            else:
                change_type = "version_update"
        else:
            change_type = "unchanged"

        base_item = {
            "work_id": w["work_id"], "window_id": wid, "title": w.get("title"), "doi": w.get("doi"),
            "arxiv_id": w.get("arxiv_id"), "authors": w.get("authors"), "journal": w.get("journal"),
            "published_date": w.get("published_date"), "updated_date": w.get("updated_date"),
            "event_date": C.iso(event_dt), "is_new_in_window": in_window,
            "change_type": change_type, "merge_relation": w.get("merge_relation"),
            "n_versions": len(w["versions"]),
            "version_hashes": w["version_hashes"],
            "new_version_hashes": [v["version_hash"] for v in added],
            "source_locators": [{"source_file": sr.get("source_file"), "source_sha256": sr.get("source_sha256"),
                                 "record_id": sr.get("record_id"), "version_id": v["version_id"]}
                                for v in (added or w["versions"]) for sr in (v.get("source_records") or [])],
            "metadata_status": "complete" if not miss else "missing:" + ",".join(miss),
        }
        w["change_type"] = change_type
        w["window_id"] = wid
        w["event_date"] = C.iso(event_dt)
        w["is_new_in_window"] = in_window
        w["prior_known"] = bool(pw)
        w["new_version_hashes"] = [v["version_hash"] for v in added]
        work_views.append({k: w[k] for k in ("work_id", "window_id", "title", "doi", "arxiv_id", "authors", "journal",
                                              "published_date", "updated_date", "event_date",
                                              "is_new_in_window", "change_type", "merge_relation",
                                              "version_hashes", "new_version_hashes", "prior_known")})
        if change_type == "new":
            new_items.append(base_item)
        elif change_type == "delayed_index":
            it = dict(base_item)
            it["reason"] = "published_before_window_but_indexed_in_window"
            newly_indexed.append(it)
        elif change_type in ("preprint_to_published", "version_update"):
            updates.append(base_item)
        elif change_type == "retraction":
            retractions.append(base_item)
        elif change_type == "correction":
            corrections.append(base_item)
        elif change_type == "excluded":
            pass
        else:
            unchanged.append({"work_id": w["work_id"], "title": w.get("title"),
                              "change_type": change_type})

    out_of_scope = [w["work_id"] for w in works if w.get("change_type") == "excluded"]

    # Count catch-up/current segments for window_coverage (prior segment stays 0 here).
    by_id = {seg["window_id"]: seg for seg in coverage}
    for it in new_items:
        wid_i = it.get("window_id")
        if wid_i in by_id:
            by_id[wid_i]["new"] += 1
    for it in newly_indexed:
        wid_i = it.get("window_id")
        if wid_i in by_id:
            by_id[wid_i]["delayed_index"] += 1

    # Window continuity (catch-up closes a gap by scanning contiguous subwindows).
    if prev_end is None:
        continuity = "first_window"
    elif sub_start and end and sub_start == prev_end:
        continuity = "continuous"
    elif sub_start and prev_end and sub_start < prev_end:
        continuity = "overlap"
    elif sub_start and prev_end and sub_start > prev_end:
        continuity = "gap"
    else:
        continuity = "unknown"
    continuity_note = str(sub.get("continuity_note") or "").strip()
    if has_gap:
        continuity = "continuous"
        if not continuity_note:
            continuity_note = "catch-up scanned contiguous subwindows from prior window to current window"
    window_obj = {
        "start": C.iso(scan_start), "end": C.iso(end), "timezone": win_cfg.get("timezone") or "UTC",
        "subscription_start": C.iso(sub_start), "subscription_end": C.iso(end),
        "previous_end": C.iso(prev_end), "continuity_status": continuity,
        "continuity_ok": continuity in ("first_window", "continuous") or bool(continuity_note),
        "continuity_note": continuity_note,
        "catch_up": has_gap, "current_window_id": current_wid,
        "window_coverage": coverage,
        "boundary_rule": "[start,end] inclusive UTC; delayed index explicitly separated",
        "window_valid": window_valid,
    }

    # Alerts + suppression
    alert_cfg = sub.get("alerts") if isinstance(sub.get("alerts"), dict) else {}
    allowed_types = set(alert_cfg.get("types") or ["new_paper", "preprint_to_published",
                                                   "version_update", "retraction", "correction"])
    max_alerts = int(alert_cfg.get("max_per_window") or 20)
    suppress_delayed = bool(alert_cfg.get("suppress_delayed_index", True))
    sub_id = str(sub.get("subscription_id") or "")
    win_end_s = C.iso(end) or ""
    candidates, suppressed = [], []
    type_map = {"new": "new_paper", "preprint_to_published": "preprint_to_published",
                "version_update": "version_update", "retraction": "retraction", "correction": "correction"}

    def add_candidates(items, ch):
        for it in items:
            atype = type_map[ch]
            key_src = "|".join([sub_id, win_end_s, it["work_id"], atype,
                                ",".join(sorted(it.get("new_version_hashes") or it.get("version_hashes") or []))])
            akey = C.sha256_text(key_src)[:24]
            item = {"alert_key": akey, "type": atype, "work_id": it["work_id"], "title": it.get("title"),
                    "change_type": ch, "window": {"start": C.iso(start), "end": C.iso(end)},
                    "summary": "%s: %s" % (atype, it.get("title")),
                    "metadata": {"doi": it.get("doi"), "arxiv_id": it.get("arxiv_id"),
                                 "authors": it.get("authors"), "journal": it.get("journal"),
                                 "published_date": it.get("published_date")},
                    "source_locators": it.get("source_locators") or []}
            if it.get("alert_key") in delivered_prior or akey in delivered_prior:
                suppressed.append({**item, "reason": "already_delivered_idempotent"})
            elif atype not in allowed_types:
                suppressed.append({**item, "reason": "alert_type_not_enabled"})
            else:
                candidates.append(item)

    add_candidates(new_items, "new")
    add_candidates([x for x in updates if x.get("change_type") == "preprint_to_published"], "preprint_to_published")
    add_candidates([x for x in updates if x.get("change_type") == "version_update"], "version_update")
    add_candidates(retractions, "retraction")
    add_candidates(corrections, "correction")
    priority = {"retraction": 0, "correction": 1, "preprint_to_published": 2, "new_paper": 3, "version_update": 4}
    candidates.sort(key=lambda a: (priority.get(a["type"], 9), a["work_id"], a["alert_key"]))
    alerts = []
    for i, a in enumerate(candidates):
        if i >= max_alerts:
            suppressed.append({**a, "reason": "max_per_window_exceeded"})
            continue
        alerts.append({**a, "alert_id": "AL%d" % (i + 1),
                       "delivery": {"channel": "digest", "status": "queued", "delivered_at": None,
                                    "idempotency_key": a["alert_key"]}})
    delivery_record = [{"alert_id": a["alert_id"], "alert_key": a["alert_key"], "work_id": a["work_id"],
                        "type": a["type"], "channel": "digest", "status": "queued",
                        "idempotency_key": a["alert_key"]} for a in alerts]
    if suppress_delayed and newly_indexed:
        for it in newly_indexed:
            suppressed.append({"alert_key": C.sha256_text("%s|%s|%s|delayed_index" % (
                sub_id, win_end_s, it["work_id"]))[:24],
                "type": "new_paper", "work_id": it["work_id"], "title": it.get("title"),
                "change_type": "delayed_index", "reason": "delayed_index_suppressed"})

    # Snapshot next
    prior_delivered = list(prior.get("delivered_alert_keys") or [])
    snap_works = {}
    for wk in works:
        snap_works[wk["work_id"]] = {
            "work_id": wk["work_id"], "doi": wk.get("doi"), "arxiv_id": wk.get("arxiv_id"),
            "title_norm": wk.get("title_norm"), "version_hashes": wk["version_hashes"],
            "latest_version_hash": wk["versions"][-1]["version_hash"] if wk["versions"] else None,
            "status": "retracted" if any(v.get("status") == "retracted" for v in wk["versions"]) else (
                "correction" if any(v.get("status") == "correction" for v in wk["versions"]) else "active"),
            "versions": [{k: v.get(k) for k in (
                "version_hash", "title", "doi", "arxiv_id", "journal", "authors",
                "published_date", "updated_date", "imported_at", "event_date",
                "status", "source_type")} for v in wk["versions"]],
        }
    # Carry forward prior snapshot works not returned in this window so multi-window
    # comparisons never forget known works or re-report them as delayed/new.
    prior_works_map = prior.get("works") if isinstance(prior.get("works"), dict) else {}
    current_hashes = {v.get("version_hash") for wk in works for v in wk.get("versions") or []
                      if v.get("version_hash")}
    current_ids = {wk.get("work_id") for wk in works}
    for pid, pv in prior_works_map.items():
        if pid in snap_works or pid in current_ids or not isinstance(pv, dict):
            continue
        pversions = pv.get("versions") if isinstance(pv.get("versions"), list) else []
        vhashes = pv.get("version_hashes") or [v.get("version_hash") for v in pversions if isinstance(v, dict)]
        vhashes = [h for h in vhashes if h]
        if not vhashes:
            continue
        # Skip prior works already merged into a current work (shared version hash or arxiv/doi identity).
        if set(vhashes) & current_hashes:
            continue
        if pv.get("doi") and any(wk.get("doi") == pv.get("doi") for wk in works):
            continue
        if pv.get("arxiv_id") and any(wk.get("arxiv_id") == pv.get("arxiv_id") for wk in works):
            continue
        snap_works[pid] = {
            "work_id": pv.get("work_id") or pid, "doi": pv.get("doi"),
            "arxiv_id": pv.get("arxiv_id"), "title_norm": pv.get("title_norm"),
            "version_hashes": vhashes,
            "latest_version_hash": pv.get("latest_version_hash") or vhashes[-1],
            "status": pv.get("status") or "active",
            "versions": [{k: v.get(k) for k in (
                "version_hash", "title", "doi", "arxiv_id", "journal", "authors",
                "published_date", "updated_date", "imported_at", "event_date",
                "status", "source_type")} for v in pversions if isinstance(v, dict)],
            "carried_forward": True,
        }
    snapshot_next = {
        "subscription_id": sub_id,
        "window": {"start": C.iso(start), "end": C.iso(end), "timezone": win_cfg.get("timezone") or "UTC"},
        "works": snap_works,
        "delivered_alert_keys": sorted(set(prior_delivered + [a["alert_key"] for a in alerts])),
        "alert_policy": alert_cfg,
        "query": sub.get("query"),
        "updated_marker": C.iso(end),
    }

    source_files = [{"path": f.get("path"), "sha256": f.get("sha256"), "bytes": f.get("bytes"),
                     "records_parsed": f.get("records_parsed", 0)} for f in files]
    source_snapshot = {
        "files": source_files,
        "n_source_files": len(source_files),
        "n_source_records": len(recs),
        "n_deduped_versions": sum(len(w["versions"]) for w in works),
        "records_json_sha256": C.sha256_file(os.path.join(work, "records.json")),
        "subscription_sha256": C.sha256_file(os.path.join(work, "subscription.json")),
        "prior_snapshot_sha256": C.sha256_file(os.path.join(work, "snapshot_prev.json")),
        "dedupe_keys": ["doi", "arxiv_id", "title_norm+year+first_author",
                        "related_doi/preprint_of"],
    }
    failures_out = list(failures)
    if not window_valid:
        failures_out.append({"stage": "scan", "reason": "window_invalid", "detail": errors})
    if not recs:
        failures_out.append({"stage": "scan", "reason": "no_records_parsed"})
    recoveries = []
    if not pidx:
        recoveries.append({"stage": "scan", "reason": "first_window_no_prior_snapshot",
                           "action": "treat in-window works as new and write snapshot_next baseline"})
    if duplicate_records:
        recoveries.append({"stage": "scan", "reason": "duplicate_records_merged",
                           "count": len(duplicate_records),
                           "action": "same work/version hash merged; all sources kept in source_records"})
    if newly_indexed:
        recoveries.append({"stage": "scan", "reason": "delayed_index_separated",
                           "count": len(newly_indexed),
                           "action": "reported under newly_indexed, not new_items/alerts"})
    if window_valid and not (new_items or updates or retractions or corrections):
        recoveries.append({"stage": "scan", "reason": "empty_window_explicit",
                           "action": "no new/update/retraction/correction in this window"})
    if has_gap:
        recoveries.append({"stage": "scan", "reason": "catch_up_scanned",
                           "windows": [seg["window_id"] for seg in coverage],
                           "action": "scanned contiguous subwindows from prior window end to current window end"})

    # Task-facing selection basis: every candidate (included or filtered) gets a reason/rank/score.
    type_prio = {"retraction": 0, "correction": 1, "preprint_to_published": 2, "version_update": 3,
                 "new": 4, "delayed_index": 5, "unchanged": 6, "excluded": 7}
    q = str(sub.get("query") or "").strip()
    topic = str(sub.get("topic") or "").strip()
    qnorm = C.norm_title(q) or ""
    q_tokens = [tok for tok in q.lower().split() if len(tok) >= 3]
    included_types = {"new", "delayed_index", "preprint_to_published", "version_update",
                      "retraction", "correction"}
    ex_by_id = {e.get("work_id"): e for e in excluded}
    cand_rows = []
    for w in works:
        ct = w.get("change_type")
        inc = ct in included_types
        tnorm = w.get("title_norm") or ""
        matched = bool((qnorm and tnorm and qnorm in tnorm) or
                       any(tok in tnorm for tok in q_tokens))
        meta_ok = bool(w.get("title") and w.get("authors") and (w.get("journal") or w.get("arxiv_id")))
        score = round((0.4 if matched else 0.0) + (0.2 if meta_ok else 0.0) + (0.4 if inc else 0.0), 4)
        if inc:
            reason = "included: change_type=%s event_date=%s window_id=%s" % (
                ct, w.get("event_date"), w.get("window_id"))
        elif ct == "excluded":
            ex = ex_by_id.get(w.get("work_id")) or {}
            reason = "filtered: reason=%s event_date=%s outside_scan_window=[%s,%s]" % (
                ex.get("reason") or "excluded", ex.get("event_date") or w.get("event_date"),
                C.iso(scan_start), C.iso(end))
        else:
            reason = "filtered: unchanged against prior snapshot (same version hashes)"
        rel_reason = ("标题/主题词项比对%s；query=%s；topic=%s；title=%s" % (
            "命中" if matched else "未命中", q, topic, w.get("title")))
        cand_rows.append({"work_id": w.get("work_id"), "title": w.get("title"),
                          "change_type": ct, "window_id": w.get("window_id"),
                          "event_date": w.get("event_date"), "included": inc,
                          "rank": 0, "score": score,
                          "relevance_reason": rel_reason, "filter_reason": reason})
    cand_rows.sort(key=lambda c: (0 if c["included"] else 1, type_prio.get(c.get("change_type"), 9),
                                  c.get("event_date") or "", c.get("work_id") or ""))
    for i, c in enumerate(cand_rows):
        c["rank"] = i + 1
    selection_basis = {
        "query": q, "scope": "topic=%s; query=%s; scan_window=%s..%s; sources=%s" % (
            topic, q, C.iso(scan_start), C.iso(end), ",".join(sub.get("sources") or [])),
        "sources": sub.get("sources") or [],
        "criteria": [
            {"name": "相关性", "rule": "标题/主题词项与订阅 query/topic 比对；每个候选保留 relevance_reason"},
            {"name": "时间窗", "rule": "事件日期须在连续扫描窗口（含回溯子窗）内；窗口外或缺失日期进入 excluded 并注明"},
            {"name": "版本去重", "rule": "按 DOI/arXiv/标题归一化合并同一作品，保留全部来源定位"},
            {"name": "提醒规则", "rule": "仅启用类型且未投递过的变更生成提醒；延迟入库单列并抑制提醒"},
        ],
        "ranking_rule": "先按 included 在前，再按 change_type 优先级 retraction>correction>preprint_to_published>version_update>new>delayed_index>unchanged>excluded，同优先级按 event_date 升序、work_id 字典序；rank 从 1 连续编号，可复算",
        "candidates": cand_rows,
    }

    fail_texts = [json.dumps(f, ensure_ascii=False).lower() for f in failures_out]
    perm_fails = [failures_out[i] for i, t in enumerate(fail_texts)
                  if re.search(r"\b(permission|forbidden|unauthorized|auth)\b|40[13]", t)]
    api_fails = [f for f in failures_out if f not in perm_fails]
    om_where = "%s..%s" % (C.iso(scan_start), C.iso(end))
    omissions = [
        {"kind": "空窗口", "where": om_where,
         "what": ("本窗口没有窗口内新增（new_items=0；空窗口已显式记录）" if not new_items else
                  "本窗口有 %d 条窗口内新增，非空窗口" % len(new_items)),
         "why": "按当前窗口与输入材料判定", "impact": "空窗口不推论全域无新论文" if not new_items else "无"},
        {"kind": "无结果", "where": om_where,
         "what": ("本次未找到符合条件的窗口内新增/更新/撤稿/更正" if not (new_items or updates or retractions or corrections)
                  else "本次未找到除已列出候选外的其他可确认记录"),
         "why": "输入记录与查询/窗口筛选后的结果", "impact": "遗漏仅限未覆盖来源与失败项"},
        {"kind": "来源未覆盖", "where": ",".join(sub.get("sources") or []) or "input",
         "what": "仅覆盖输入材料中的本地响应/快照与记录；未实时访问外部数据库或全文",
         "why": "Skill 离线读取 /input，不发起网络请求", "impact": "外部数据库/全文中的文献可能未纳入"},
        {"kind": "权限失败", "where": "input/sources",
         "what": ("输入报告权限/认证失败：%s" % json.dumps(perm_fails, ensure_ascii=False) if perm_fails
                  else "输入未报告权限/认证失败（无权限失败记录）"),
         "why": "按输入材料与失败记录如实列出", "impact": "若存在权限失败，对应来源内容未覆盖"},
        {"kind": "接口失败", "where": "input/sources",
         "what": ("输入报告解析/接口失败：%s" % json.dumps(api_fails, ensure_ascii=False) if api_fails
                  else "输入未报告解析/接口失败（无接口失败记录）"),
         "why": "按输入材料与失败记录如实列出", "impact": "失败来源的记录未解析，不补造"},
    ]

    delta = {
        "schema": C.VERSION,
        "subscription": sub, "window": window_obj, "query": sub.get("query"),
        "topic": sub.get("topic"), "sources": sub.get("sources") or [],
        "dedupe_keys": source_snapshot["dedupe_keys"],
        "source_snapshot": source_snapshot,
        "records": recs, "works": works, "work_views": work_views,
        "new_items": new_items, "newly_indexed": newly_indexed, "updates": updates,
        "retractions": retractions, "corrections": corrections,
        "unchanged": unchanged, "excluded": excluded,
        "duplicate_records": duplicate_records,
        "missing_metadata": missing_metadata, "missing_date": missing_date,
        "conflicts": conflicts, "failures": failures_out, "recoveries": recoveries,
        "default_fills": library.get("default_fills") or [],
        "selection_basis": selection_basis, "omissions": omissions,
        "window_coverage": coverage,
        "alerts": alerts, "suppressed": suppressed, "delivery_record": delivery_record,
        "alert_policy": alert_cfg, "snapshot_next": snapshot_next,
        "errors": errors, "warnings": warnings,
        "closed_loop": [
            {"step": "subscription_config", "label": "订阅配置", "status": "done" if sub else "missing",
             "artifact": "subscription.json"},
            {"step": "windowed_search", "label": "按时间窗检索", "status": "done" if window_valid else "fail",
             "count": len(recs), "artifact": "source_snapshot.files"},
            {"step": "snapshot_compare", "label": "与上一次快照比对", "status": "done" if window_valid else "fail",
             "count": len(works), "artifact": "works"},
            {"step": "new_items_list", "label": "产出新增清单", "status": "done" if window_valid else "fail",
             "count": len(new_items), "artifact": "new_items"},
            {"step": "rule_alerts", "label": "按规则提醒", "status": "done" if window_valid else "fail",
             "count": len(alerts), "artifact": "alerts"},
            {"step": "delivery_record", "label": "提醒投递记录", "status": "done" if window_valid else "fail",
             "count": len(delivery_record), "artifact": "delivery_record"},
        ],
        "status": "ok" if window_valid and not errors else "partial",
    }
    replay = {
        "commands": [
            "python scripts/lw_prep.py --input /input --work /app/work",
            "python scripts/lw_scan.py --work /app/work",
            "python scripts/lw_check.py --work /app/work",
            "python scripts/lw_assemble.py --input /input --work /app/work --out /app/output",
            "python scripts/lw_replay.py --input /input --work /app/work --out /app/output",
        ],
        "input_hashes": {f["path"]: f["sha256"] for f in files},
        "subscription_sha256": source_snapshot["subscription_sha256"],
        "records_sha256": source_snapshot["records_json_sha256"],
        "prior_snapshot_sha256": source_snapshot["prior_snapshot_sha256"],
        "query": sub.get("query"),
        "window": {"start": window_obj["start"], "end": window_obj["end"],
                   "previous_end": window_obj["previous_end"], "timezone": window_obj["timezone"]},
        "dedupe_keys": source_snapshot["dedupe_keys"],
        "source_snapshot": [{"path": f["path"], "sha256": f["sha256"]} for f in files],
        "alert_policy": alert_cfg,
        "delivery_record": delivery_record,
        "replay_scope": "deterministic: same records/subscription/prior snapshot -> identical delta.json",
    }
    delta["replay"] = replay
    contract = R.build_contract(delta, BASE_DIR)
    delta["scoring_contract"] = contract
    C.write_json(os.path.join(work, "delta.json"), delta)
    if window_valid and not errors:
        T.append(work, "scan", "ok", "lw_scan.py", outputs=["delta.json"],
                 evidence_locator="work:delta.json#new_items",
                 command="python scripts/lw_scan.py --work %s" % work,
                 rerun_reading="works=%d new=%d updates=%d alerts=%d suppressed=%d" % (
                     len(works), len(new_items), len(updates), len(alerts), len(suppressed)),
                 extra={"n_works": len(works), "n_new": len(new_items), "n_alerts": len(alerts)})
    else:
        T.append(work, "scan", "fail", "lw_scan.py", outputs=["delta.json"],
                 evidence_locator="work:delta.json#errors",
                 raw_error="; ".join(errors) or "scan_failed",
                 fix="补全 subscription.json 的 topic/query/window（start<end）后重跑 lw_scan.py",
                 command="python scripts/lw_scan.py --work %s" % work)
    print("lw_scan: status=%s works=%d new=%d newly_indexed=%d updates=%d retractions=%d corrections=%d alerts=%d suppressed=%d" % (
        delta["status"], len(works), len(new_items), len(newly_indexed), len(updates),
        len(retractions), len(corrections), len(alerts), len(suppressed)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
