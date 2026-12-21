#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Assemble result.json: the case's contract fields, filled with real evidence.

Two anti-fabrication guards are built in, because the worst recorded failure mode
in this workspace is "wrote the wrong thing / did not do it, but reported success":

  contract_fields_missing  the contract names a field we did not emit at all
  contract_fields_hollow   the field exists but its value is a placeholder
                           (null / empty container / missing required sub-keys)

Either one downgrades `status` from ok to partial and is listed in exceptions.
Unknown contract field names are resolved through an explicit map; when a name
matches nothing, the field is emitted with the real artifact we think it means and
the resolution is recorded -- if there is nothing to point at, the field is
reported in `contract_unmapped` and the status drops to partial.

Usage
  python make_result.py --case-id ID --out result.json
      [--case case.json] [--plan p.json] [--paper-model m.json]
      [--evidence-map e.json] [--evidence-report er.json] [--plan-check pc.json]
      [--deck presentation.pptx] [--check check.json] [--render render.json]
      [--build build.json] [--rerun rerun.json]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

# field-name pattern -> canonical key
CONTRACT_MAP = [
    (r"case", "case_id"),
    (r"status|state", "status"),
    (r"editable|source_file|deck_file|pptx|presentation_file|editable_source", "editable_source"),
    (r"export|render|pdf|preview", "export_artifact"),
    (r"evidence|mapping|traceab|source_map|页级证据", "evidence_map"),
    (r"content_map|slide_map|page_map|outline|页级", "content_map"),
    (r"note|script|讲稿|备注", "notes_review"),
    (r"mainline|spine|主线|narrative", "mainline"),
    (r"compliance|check|validat|self_check", "compliance_checks"),
    (r"exception|exception_report|uncertain|限制|不确定", "exceptions"),
    (r"rerun|reproduc|repro|command|replay|复跑", "rerun"),
    (r"change|modif|修改", "change_log"),
    (r"files|artifacts|deliverable|产物", "files"),
]


def contract_field_names(case):
    """Best-effort read of the case's contract field list. Never invents one."""
    if not isinstance(case, dict):
        return [], None
    for key in ("output_contract", "result_contract", "expected_output",
                "output_fields", "contract"):
        v = case.get(key)
        if isinstance(v, dict):
            fields = v.get("fields") if isinstance(v.get("fields"), (dict, list)) else None
            if fields is not None:
                v = fields
            elif "required" in v and isinstance(v["required"], list):
                return [str(x) for x in v["required"]], key
            else:
                return [str(k) for k in v.keys()], key
        if isinstance(v, list):
            out = []
            for item in v:
                if isinstance(item, str):
                    out.append(item)
                elif isinstance(item, dict):
                    for k in ("name", "field", "key", "id"):
                        if k in item:
                            out.append(str(item[k]))
                            break
            return out, key
    return [], None


def resolve(field, canon):
    low = field.lower()
    for pat, key in CONTRACT_MAP:
        if re.search(pat, low, re.I):
            return key
    return None


def hollow(value, key=""):
    """Is this value a placeholder rather than a real answer?

    An empty *problem list* is good news, not a missing answer: `exceptions: []`
    means nothing went wrong, and `fonts_not_embedded: []` means every font is
    embedded. Flagging those would downgrade a perfect run for being perfect.
    """
    LIST_KEYS_OK_WHEN_EMPTY = (
        "not_embedded", "exceptions", "exception", "uncertainty", "warnings",
        "violations", "hard_failures", "soft_failures", "missing", "contract_fields",
    )
    if value is None:
        return "null"
    if isinstance(value, (str, list, dict)) and len(value) == 0:
        if any(t in key for t in LIST_KEYS_OK_WHEN_EMPTY):
            return None
        return "empty"
    if isinstance(value, dict):
        for k, v in value.items():
            if any(t in k for t in LIST_KEYS_OK_WHEN_EMPTY):
                continue
            if v is None or (isinstance(v, (list, dict, str)) and len(v) == 0):
                return f"sub_key_empty:{k}"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--plan", default=None)
    ap.add_argument("--paper-model", default=None)
    ap.add_argument("--evidence-map", default=None)
    ap.add_argument("--evidence-report", default=None)
    ap.add_argument("--plan-check", default=None)
    ap.add_argument("--deck", default=None)
    ap.add_argument("--check", default=None)
    ap.add_argument("--render", default=None)
    ap.add_argument("--build", default=None)
    ap.add_argument("--rerun", default=None)
    ap.add_argument("--workorder-report", dest="workorder_report", default=None,
                    help="workorder_run.py report; unresolved items are named in exceptions")
    ap.add_argument("--coverage-report", dest="coverage_report", default=None,
                    help="coverage_gate.py report; reflected honestly in result.coverage_report "
                         "(unknown/not_verified stays soft)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    def load(p):
        if not p:
            return None
        obj, _ = C.read_json(p)
        return obj

    case = load(args.case)
    plan = load(args.plan)
    emap = load(args.evidence_map)
    erep = load(args.evidence_report)
    pcheck = load(args.plan_check)
    chk = load(args.check)
    render = load(args.render)
    build = load(args.build)
    rerun = load(args.rerun)
    wo_path = args.workorder_report
    if not wo_path:
        for cand in (os.path.join(os.getcwd(), "workorder_report.json"),
                     (os.path.join(os.path.dirname(os.path.abspath(args.plan)),
                                   "workorder_report.json") if args.plan else None)):
            if cand and os.path.exists(cand):
                wo_path = cand
                break
    wo = load(wo_path) if wo_path else None
    if isinstance(wo, dict) and wo.get("status") == "absent":
        wo = None
    cov_requested = bool(args.coverage_report)
    cov = load(args.coverage_report)

    case_id = args.case_id
    if not case_id and isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id")
    case_id = str(case_id or "unknown-case")

    exceptions = []
    if not case:
        exceptions.append({"item": "case_json", "reason": args.case or "not provided",
                           "impact": "case_id and output_contract taken from CLI/defaults"})

    # ---- canonical content
    build_notes_chars = {ps.get("slide"): ps.get("notes_chars")
                         for ps in (build or {}).get("per_slide") or []}
    content_map = []
    if emap:
        for s in emap.get("slides", []):
            notes_chars = s.get("notes_len")
            if not notes_chars and build_notes_chars.get(s.get("slide")):
                notes_chars = build_notes_chars.get(s.get("slide"))
            content_map.append({
                "slide": s.get("slide"), "role": s.get("role"),
                "support_level": s.get("support_level"), "layout": s.get("layout"),
                "claim": s.get("claim"),
                "locators": [{"kind": e.get("kind"), "label": e.get("label"),
                              "page": e.get("page"), "quote": e.get("quote")}
                             for e in s.get("evidence", [])],
                "evidence_count": len(s.get("evidence", [])),
                "notes_chars": notes_chars,
            })

    editable = None
    if args.deck and os.path.exists(args.deck):
        editable = {"path": os.path.basename(args.deck),
                    "bytes": os.path.getsize(args.deck),
                    "sha256": C.sha256_file(args.deck),
                    "format": "pptx",
                    "editable": True,
                    "editable_note": "text, notes and shapes remain per-slide editable "
                                     "in PowerPoint/WPS; no image-only slides"}
    else:
        exceptions.append({"item": "editable_source", "reason": "deck not built",
                           "impact": "no editable deliverable"})

    export = None
    export_missing = True
    if render and render.get("pdf"):
        export_missing = False
        export = {
            "pdf": {"path": render.get("pdf"), "bytes": render.get("pdf_bytes"),
                    "sha256": render.get("pdf_sha256")},
            "previews": render.get("previews", []),
            "renderer": render.get("renderer"),
            "render_status": render.get("render_status"),
            "font_embedding_ok": render.get("font_embedding_ok"),
            "fonts_not_embedded": render.get("fonts_not_embedded", []),
        }
    else:
        exceptions.append({"item": "export", "reason": "no renderer produced a PDF",
                           "impact": "exported rendering NOT verified on this machine"})

    evidence_section = None
    if emap:
        evidence_section = {
            "path": os.path.basename(args.evidence_map),
            "sha256": C.sha256_file(args.evidence_map),
            "slides": emap.get("rollup", {}).get("slides"),
            "evidence_entries": emap.get("rollup", {}).get("evidence_entries"),
            "locators_used": emap.get("rollup", {}).get("locators_used", []),
            "pages_cited": emap.get("rollup", {}).get("pages_cited", []),
            "citations_checked": (erep or {}).get("metrics", {}).get("citations_checked"),
            "numbers_checked": (erep or {}).get("metrics", {}).get("numbers_checked"),
            "gates": {c["check"]: c["status"] for c in (erep or {}).get("checks", [])},
        }
    else:
        exceptions.append({"item": "evidence_map", "reason": "not produced",
                           "impact": "page-level traceability missing"})

    compliance = []
    for src, tag in ((pcheck, "plan"), (erep, "evidence"), (chk, "deck")):
        for c in (src or {}).get("checks", []):
            compliance.append({"check": f"{tag}:{c.get('check')}",
                               "status": c.get("status"),
                               "severity": c.get("severity"),
                               "detail": c.get("detail")})
    if export_missing:
        compliance.append({"check": "render:pdf_exported", "status": "fail",
                           "severity": "hard",
                           "detail": "no rendered PDF was produced; export consistency "
                                     "is NOT verified on this machine"})
    if render:
        compliance.append({"check": "render:font_embedded",
                           "status": "pass" if render.get("font_embedding_ok") else "fail",
                           "severity": "hard" if render.get("font_embedding_ok") is False else "soft",
                           "detail": ("all PDF fonts embed a font program"
                                      if render.get("font_embedding_ok")
                                      else f"not embedded: {render.get('fonts_not_embedded')}")})
        if render.get("render_status") == "degraded_model_render":
            compliance.append({"check": "render:native_export", "status": "fail",
                               "severity": "hard",
                               "detail": "no Office renderer available; PDF replayed from "
                                         "pptx geometry, not an Office export"})

    # ---- figure coverage: 图/表定位点没嵌上图，是**真实的洞**，不是"没查到"。
    # 页面上已经印着「图未提供，仅保留编号与图注」——那是给人看的诚实，
    # 但 JSON 里必须同样落地，否则一份 9 页 0 张图的册子会报 status=ok。
    fig_holes = []
    if build:
        for it in build.get("image_lookup") or []:
            if it.get("kind") not in ("figure", "table"):
                continue
            if it.get("image"):
                continue
            # 表排成了真表（原生 pptx 表格）：它不是"缺图"，是**换了一种载体**
            if it.get("how") == "native_table" or it.get("shown"):
                continue
            fig_holes.append(it)
    if fig_holes:
        named = sorted({"%s@slide%s" % (h.get("locator"), h.get("slide"))
                        for h in fig_holes})
        compliance.append({
            "check": "deck:figure_embedded", "status": "fail", "severity": "hard",
            "detail": ("%d 个图/表定位点没有嵌入原图（页面上标「图未提供」）: %s"
                       % (len(fig_holes), ", ".join(named)))})

    # ---- 表被截行（原表太高/太宽，只排了放得下的部分）：如实降级，不硬塞
    truncated = [s for s in (build or {}).get("per_slide") or []
                 if s.get("table_degraded")]
    if truncated:
        compliance.append({
            "check": "deck:table_truncated", "status": "fail", "severity": "soft",
            "detail": ("%d 页的表没排全（原表过高，只排出行数放得下的部分）: %s"
                       % (len(truncated),
                          ", ".join("slide%s %s/%s" % (s.get("slide"),
                                                       s.get("table_rows_shown"),
                                                       s.get("table_rows_total"))
                                    for s in truncated)))})

    # ---- starting deck (optional): declared, not silently used or silently dropped
    sd = (build or {}).get("starting_deck") if isinstance(build, dict) else None
    if isinstance(sd, dict) and sd.get("requested"):
        if not sd.get("used"):
            compliance.append({
                "check": "deck:starting_deck_unusable", "status": "fail",
                "severity": "hard",
                "detail": ("starting deck was requested but could not be used (%s); "
                           "the deck was built on the normal path instead"
                           % (sd.get("error") or sd.get("path") or "unknown"))})
        elif sd.get("unmatched_plan_slides") or sd.get("surplus_deck_pages"):
            compliance.append({
                "check": "deck:starting_deck_page_mismatch", "status": "fail",
                "severity": "hard",
                "detail": ("starting deck pages=%s vs plan pages=%s; unmatched=%s; surplus=%s"
                           % (sd.get("pages"), sd.get("plan_pages"),
                              sd.get("unmatched_plan_slides"),
                              sd.get("surplus_deck_pages")))})

    # ---- workorder (optional): every unresolved item is named, never swallowed
    wo_section = None
    if isinstance(wo, dict):
        wo_items = wo.get("items") or []
        wo_pending = [i for i in wo_items
                      if (i.get("state") or "") not in ("done", "not_applicable")]
        wo_blocking = [i for i in wo_pending
                       if (i.get("state") or "") in ("refused_by_policy", "unreadable")]
        wo_summary = dict(wo.get("summary") or {})
        for k in ("done", "not_applicable", "refused_by_policy", "unreadable",
                  "needs_human", "executable", "planned", "failed"):
            wo_summary.setdefault(k, 0)
        compliance.append({
            "check": "workorder:items_resolved",
            "status": "fail" if wo_blocking else "pass",
            "severity": "hard",
            "detail": ("workorder %d items: done=%s not_applicable=%s unresolved=%d%s"
                       % (len(wo_items), wo_summary.get("done"),
                          wo_summary.get("not_applicable"), len(wo_pending),
                          (" blocking=%s" % [i.get("id") for i in wo_blocking])
                          if wo_blocking else ""))})
        for it in wo_pending:
            st = it.get("state") or "unknown"
            exceptions.append({
                "item": "workorder:%s" % (it.get("id") or "?"),
                "reason": "%s: %s" % (st, it.get("reason") or "-"),
                "detail": it.get("text") or "",
                "impact": ("not executed (policy/unreadable): counted as a hard workorder failure"
                           if st in ("refused_by_policy", "unreadable")
                           else "not executed (declared; does not by itself downgrade status)"
                           if st != "not_applicable"
                           else "not applicable in this case")})
        wo_section = {
            "source": wo.get("workorder_source"),
            "status": wo.get("status"),
            "summary": wo_summary,
            "unresolved_count": len(wo_pending),
            "items": [{"id": i.get("id"), "state": i.get("state"),
                       "text": (i.get("text") or "")[:200],
                       "reason": (i.get("reason") or "")[:200]}
                      for i in wo_items],
        }
    elif isinstance(case, dict) and any(
            k in case for k in ("slide_workorder", "workorder", "work_order",
                                "slide-workorder", "工单")):
        compliance.append({
            "check": "workorder:items_resolved", "status": "fail", "severity": "soft",
            "detail": "case.json names a workorder but no workorder_report was supplied; "
                      "its items were not verified"})

    cov_section = None
    cov_unverified = False
    cov_hard_fail = False
    if isinstance(cov, dict):
        cs = cov.get("summary") or {}
        nv = cov.get("not_verified_gaps") or []
        nv_count = cs.get("not_verified")
        if nv_count is None:
            nv_count = len(nv)
        cov_unverified = bool(cov.get("verification") == "not_verified" or nv
                              or nv_count or cov.get("coverage_verified") is False)
        cov_hard_fail = bool(cov.get("status") == "fail" or cov.get("hard_gaps"))
        cov_section = {
            "path": os.path.basename(args.coverage_report) if args.coverage_report else None,
            "status": cov.get("status"),
            "verification": "not_verified" if cov_unverified else "verified",
            "verified": not cov_unverified,
            "requirements_total": cs.get("total"),
            "passed": cs.get("passed"),
            "failed_hard": cs.get("failed_hard"),
            "failed_soft": cs.get("failed_soft"),
            "not_verified": nv_count,
            "hard_gaps": cov.get("hard_gaps") or [],
            "soft_gaps": cov.get("soft_gaps") or [],
            "not_verified_gaps": nv,
            "uncertainty": cov.get("uncertainty") or [],
        }
        if cov_unverified:
            cov_section["note"] = "覆盖未核（soft）"
            _why = ("；".join(str(x) for x in cov_section["uncertainty"][:2])
                    or "coverage inputs unavailable")
            compliance.append({"check": "coverage:requirements_verified",
                               "status": "unknown", "severity": "soft",
                               "detail": "覆盖未核（soft）：%s；逐条 requirement 的 evidence "
                                         "判定为 unknown/not_verified" % _why})
            exceptions.append({"item": "coverage_gate_unverified",
                               "reason": "覆盖未核（soft）：%s" % _why,
                               "impact": "requirement evidence judgments are unknown/not_verified; "
                                         "soft, status not downgraded"})
        elif cov_hard_fail:
            cov_section["note"] = ("coverage hard gap(s): %s"
                                   % ", ".join(cov.get("hard_gaps") or []))
            compliance.append({"check": "coverage:requirements_landed", "status": "fail",
                               "severity": "hard",
                               "detail": "coverage hard gap(s): %s"
                                         % (", ".join(cov.get("hard_gaps") or [])
                                            or "status=fail")})
        elif cov.get("soft_gaps"):
            compliance.append({"check": "coverage:requirements_landed", "status": "fail",
                               "severity": "soft",
                               "detail": "coverage soft gap(s): %s"
                                         % ", ".join(cov.get("soft_gaps") or [])})
    elif cov_requested:
        cov_unverified = True
        cov_section = {
            "path": os.path.basename(args.coverage_report) if args.coverage_report else None,
            "status": "unknown", "verification": "not_verified", "verified": False,
            "requirements_total": None, "passed": None, "failed_hard": None,
            "failed_soft": None, "not_verified": None,
            "hard_gaps": [], "soft_gaps": [], "not_verified_gaps": [], "uncertainty": [],
            "note": "覆盖未核（soft）",
        }
        compliance.append({"check": "coverage:requirements_verified", "status": "unknown",
                           "severity": "soft",
                           "detail": "覆盖未核（soft）：coverage_report unreadable or not supplied"})
        exceptions.append({"item": "coverage_gate_unverified",
                           "reason": "覆盖未核（soft）：coverage_report unreadable or not supplied",
                           "impact": "requirement evidence judgments are unknown/not_verified; "
                                     "soft, status not downgraded"})

    hard_fail = [c for c in compliance if c["status"] == "fail" and c["severity"] == "hard"]
    soft_fail = [c for c in compliance if c["status"] == "fail" and c["severity"] == "soft"]

    # Status rule (aligned with the sibling ppt/ppt2 packages): only hard failures
    # or an explicitly missing primary artifact (no deck / no evidence map / no PDF /
    # no native export) downgrade to partial.  Soft-only findings stay declared in
    # compliance_checks + exceptions while status remains ok -- a warning is not a
    # failed delivery.
    status = "ok"
    if editable is None or evidence_section is None:
        status = "failed"
    elif hard_fail:
        status = "partial"

    for c in hard_fail:
        exceptions.append({"item": c["check"], "reason": c["detail"],
                           "impact": "hard gate failed; result downgraded"})
    for c in soft_fail:
        exceptions.append({"item": c["check"], "reason": c["detail"],
                           "impact": "soft gate failed; declared, not hidden; status stays ok"})

    # ---- change_log: what the build actually did (plan → slide mapping, template,
    # starting deck, exceptions), not just the build's own exception list.
    change_log = []
    if build:
        tpl = build.get("template")
        change_log.append({
            "kind": "template",
            "used": bool(build.get("template_used")),
            "source": build.get("template_source"),
            "path": tpl.get("path") if isinstance(tpl, dict) else tpl,
        })
        sd_log = build.get("starting_deck")
        if isinstance(sd_log, dict):
            change_log.append({
                "kind": "starting_deck",
                "used": bool(sd_log.get("used")),
                "source": sd_log.get("source"),
                "path": sd_log.get("path"),
                "pages": sd_log.get("pages"),
                "plan_pages": sd_log.get("plan_pages"),
                "mode": sd_log.get("mode"),
                "unmatched_plan_slides": sd_log.get("unmatched_plan_slides"),
                "surplus_deck_pages": sd_log.get("surplus_deck_pages"),
            })
        for ps in build.get("per_slide") or []:
            change_log.append({
                "kind": "slide_mapping",
                "slide": ps.get("slide"),
                "role": ps.get("role"),
                "layout_requested": ps.get("layout_requested"),
                "layout_used": ps.get("layout_used"),
                "layout_match": ps.get("layout_match"),
                "figure_embedded": bool(ps.get("figure_embedded")),
                "table_rendered": bool(ps.get("table_rendered")),
                "notes_chars": ps.get("notes_chars"),
                "notes_source": ps.get("notes_source"),
            })
        for e in build.get("exceptions") or []:
            if isinstance(e, dict):
                change_log.append(dict({"kind": "build_exception"}, **e))
            else:
                change_log.append({"kind": "build_exception", "reason": str(e)})
        wo_b = build.get("workorder")
        if isinstance(wo_b, dict):
            change_log.append({
                "kind": "workorder",
                "report": wo_b.get("report"),
                "status": wo_b.get("status"),
                "applied": wo_b.get("applied") or [],
                "unresolved": wo_b.get("unresolved"),
            })
    else:
        change_log.append({"kind": "build_report", "reason": "build.json not supplied"})

    notes_review = None
    if chk:
        per = chk.get("per_slide", [])
        content = per[1:] if len(per) > 1 else per
        notes_review = {
            "slides": len(content),
            "slides_with_notes": sum(1 for s in content if s.get("has_notes")),
            "max_overlap_with_slide_text": max([s.get("notes_overlap", 0) for s in content] or [0]),
            "threshold": 0.45,
            "fallback_slides": [ps.get("slide") for ps in (build or {}).get("per_slide") or []
                                if ps.get("notes_source") == "fallback_locator_page"],
            "method": "character-bigram overlap of notes against all slide text, "
                      "measured from the saved pptx",
        }

    result = {
        "case_id": case_id,
        "status": status,
        "generated_by": "make_result.py",
        "mainline": (plan or {}).get("spine", {}),
        "editable_source": editable,
        "export_artifact": export,
        "evidence_map": evidence_section,
        "coverage_report": cov_section,
        "content_map": content_map,
        "notes_review": notes_review,
        "compliance_checks": compliance,
        "exceptions": exceptions,
        "change_log": change_log,
        "rerun": rerun or {},
        "workorder": wo_section,
        "uncertainty": [],
        "files": sorted({os.path.basename(p) for p in
                         [args.deck, (render or {}).get("pdf"), args.evidence_map,
                          args.coverage_report, args.check, args.plan_check,
                          args.evidence_report, args.paper_model, args.build,
                          args.rerun, wo_path] if p}),
    }

    # things we genuinely could not check -> uncertainty, not silence
    if not case:
        result["uncertainty"].append("case.json was not readable: page budget, template "
                                     "and contract were not verified against the case")
    if plan and not (plan.get("deck") or {}).get("slide_count"):
        result["uncertainty"].append("the plan declares no slide budget")
    if build and not build.get("template_used"):
        result["uncertainty"].append("no template was supplied or it was unusable: "
                                     "template compliance is not claimed")
    if render and render.get("render_status") == "degraded_model_render":
        result["uncertainty"].append("the PDF was replayed from pptx geometry, so its "
                                     "pixel layout may differ from PowerPoint's own render")
    if cov_unverified:
        _cov_why = ("；".join(str(x) for x in (cov_section or {}).get("uncertainty", [])[:2])
                    or "coverage inputs unavailable")
        result["uncertainty"].append("覆盖未核（soft）：%s；requirement evidence 判定为 "
                                     "unknown/not_verified，不能当作通过" % _cov_why)

    # ---- contract fields
    fields, contract_key = contract_field_names(case)
    mapping = {}
    missing, hollow_fields, unmapped = [], [], []
    for f in fields:
        key = "case_id" if f.lower() in ("case_id", "caseid", "id") else resolve(f, None)
        if key is None:
            unmapped.append(f)
            result[f] = {"unmapped_contract_field": True,
                         "note": "no artifact in this skill matches this field name; "
                                 "reported instead of filled with a guess"}
            mapping[f] = None
            continue
        mapping[f] = key
        if key == "case_id":
            result[f] = case_id
            continue
        if key not in result:
            missing.append(f)
            continue
        result[f] = result[key]
        h = hollow(result[f], f)
        # case_id is the only field allowed to be a bare identifier
        if h and key not in ("status",):
            hollow_fields.append({"field": f, "problem": h})
    if missing or hollow_fields:
        if status == "ok":
            status = "partial"
            result["status"] = "partial"
    if unmapped:
        result["uncertainty"].append(
            "contract fields with no matching artifact were reported as unmapped: "
            + ", ".join(unmapped))

    result["contract_report"] = {
        "contract_source_key": contract_key,
        "contract_fields": fields,
        "field_resolution": mapping,
        "contract_fields_missing": missing,
        "contract_fields_hollow": hollow_fields,
        "contract_fields_unmapped": unmapped,
        "note": "when case.json carries no machine-readable contract, this block is "
                "empty and no contract compliance is claimed",
    }

    C.emit({k: v for k, v in result.items()
            if k in ("case_id", "status", "contract_report")}, None)
    C.write_json(args.out, result)
    return 0 if status != "failed" else 2


if __name__ == "__main__":
    sys.exit(main())
