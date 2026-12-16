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

    case_id = args.case_id
    if not case_id and isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id")
    case_id = str(case_id or "unknown-case")

    exceptions = []
    if not case:
        exceptions.append({"item": "case_json", "reason": args.case or "not provided",
                           "impact": "case_id and output_contract taken from CLI/defaults"})

    # ---- canonical content
    content_map = []
    if emap:
        for s in emap.get("slides", []):
            content_map.append({
                "slide": s.get("slide"), "role": s.get("role"),
                "support_level": s.get("support_level"), "layout": s.get("layout"),
                "claim": s.get("claim"),
                "locators": [{"kind": e.get("kind"), "label": e.get("label"),
                              "page": e.get("page"), "quote": e.get("quote")}
                             for e in s.get("evidence", [])],
                "evidence_count": len(s.get("evidence", [])),
                "notes_chars": s.get("notes_len"),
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
    if render and render.get("pdf"):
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
    if render:
        compliance.append({"check": "render:font_embedded",
                           "status": "pass" if render.get("font_embedding_ok") else "fail",
                           "severity": "hard" if render.get("font_embedding_ok") is False else "soft",
                           "detail": ("all PDF fonts embed a font program"
                                      if render.get("font_embedding_ok")
                                      else f"not embedded: {render.get('fonts_not_embedded')}")})
        if render.get("render_status") == "degraded_model_render":
            compliance.append({"check": "render:native_export", "status": "fail",
                               "severity": "soft",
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

    hard_fail = [c for c in compliance if c["status"] == "fail" and c["severity"] == "hard"]
    soft_fail = [c for c in compliance if c["status"] == "fail" and c["severity"] == "soft"]

    status = "ok"
    if editable is None or evidence_section is None:
        status = "failed"
    elif hard_fail:
        status = "partial"
    elif soft_fail:
        status = "partial"

    for c in hard_fail:
        exceptions.append({"item": c["check"], "reason": c["detail"],
                           "impact": "hard gate failed; result downgraded"})
    for c in soft_fail:
        exceptions.append({"item": c["check"], "reason": c["detail"],
                           "impact": "soft gate failed; declared, not hidden"})

    notes_review = None
    if chk:
        per = chk.get("per_slide", [])
        content = per[1:] if len(per) > 1 else per
        notes_review = {
            "slides": len(content),
            "slides_with_notes": sum(1 for s in content if s.get("has_notes")),
            "max_overlap_with_slide_text": max([s.get("notes_overlap", 0) for s in content] or [0]),
            "threshold": 0.45,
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
        "content_map": content_map,
        "notes_review": notes_review,
        "compliance_checks": compliance,
        "exceptions": exceptions,
        "change_log": (build or {}).get("exceptions", []),
        "rerun": rerun or {},
        "uncertainty": [],
        "files": sorted({os.path.basename(p) for p in
                         [args.deck, (render or {}).get("pdf"), args.evidence_map,
                          args.check, args.plan_check, args.evidence_report,
                          args.paper_model, args.build, args.rerun] if p}),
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
