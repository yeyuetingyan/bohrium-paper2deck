#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2: normalize work/plan.json into a renderable draft with claim anchors.

The agent writes plan.json after reading materials.json (or copies the template
for a skeleton). This step resolves evidence_ids/citations against the material
index, extracts inline citation markers and numeric tokens, and renders an
editable Markdown draft. It does not judge support; pw_check does that.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import rubric_contract as R  # noqa: E402
import trace_log as T  # noqa: E402

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

INLINE_RE = re.compile(r"\[([A-Za-z][A-Za-z0-9_.:-]*)(?:\s*,\s*(?:pp?\.?|page)\s*(\d+)(?:\s*[-–]\s*\d+)?)?\]")


def extract_inline(text):
    out = []
    for m in INLINE_RE.finditer(text or ""):
        key = m.group(1)
        # skip non-reference brackets like [page 1] or [sic]
        if key.lower() in ("sic", "page") or key.isdigit() and len(key) > 3:
            continue
        page = int(m.group(2)) if m.group(2) else None
        out.append({"key": key, "page": page, "quote": None, "raw": m.group(0),
                    "from": "inline_marker"})
    return out


def merge_citations(existing, inline):
    out = []
    seen = set()
    for c in list(existing or []) + list(inline or []):
        if isinstance(c, str):
            c = {"key": c}
        key = str(c.get("key") or c.get("id") or "")
        page = c.get("page")
        sig = (key, page, c.get("quote"))
        if sig in seen:
            continue
        seen.add(sig)
        c = dict(c)
        c["key"] = key
        c.setdefault("from", "claim")
        out.append(c)
    return out


def normalize_caption_items(items, prefix):
    out = []
    for i, item in enumerate(items or []):
        if isinstance(item, str):
            item = {"caption": item}
        if not isinstance(item, dict):
            continue
        label = item.get("label") or item.get("number") or item.get("id") or ("%s %d" % (prefix, i + 1))
        caption = item.get("caption") or item.get("title") or item.get("text") or ""
        out.append({
            "label": str(label), "caption": str(caption),
            "section": item.get("section") or item.get("after_section"),
            "source": item.get("source"),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    materials_doc = C.read_json(os.path.join(work, "materials.json"))
    if not isinstance(materials_doc, dict):
        print("pw_draft: missing materials.json; run pw_prep.py first", file=sys.stderr)
        return 2
    plan_path = os.path.join(work, "plan.json")
    warnings = []
    plan_missing = False
    if not os.path.exists(plan_path):
        plan_missing = True
        tpl = os.path.join(work, "plan_template.json")
        if os.path.exists(tpl):
            shutil.copyfile(tpl, plan_path)
            warnings.append("plan_missing_used_empty_template")
        else:
            C.write_json(plan_path, {"title": "Untitled manuscript", "sections": []})
            warnings.append("plan_missing_created_empty")
    plan = C.read_json(plan_path, default={})
    if not isinstance(plan, dict):
        plan = {}
    mats = {str(m["id"]): m for m in materials_doc.get("materials") or []}
    cits = {str(c["key"]): c for c in materials_doc.get("citations") or []}
    sections = []
    paragraphs = []
    claims = []
    figures = normalize_caption_items(plan.get("figures") or plan.get("figure_captions"), "Figure")
    tables = normalize_caption_items(plan.get("tables") or plan.get("table_captions"), "Table")
    citation_format = (plan.get("citation_format") or plan.get("citation_style") or
                       (materials_doc.get("case") or {}).get("citation_format") or
                       "preserve_input_markers")
    p_idx = c_idx = 0
    title = plan.get("title") or "Untitled manuscript"
    for sec in plan.get("sections") or []:
        if isinstance(sec, str):
            sec = {"heading": sec, "paragraphs": []}
        heading = sec.get("heading") or sec.get("title") or "Section"
        try:
            level = max(1, min(4, int(sec.get("level", 1))))
        except Exception:
            level = 1
        paras_out = []
        for para in sec.get("paragraphs") or []:
            p_idx += 1
            if isinstance(para, str):
                para = {"text": para, "claims": []}
            pid = para.get("paragraph_id") or ("P%d" % p_idx)
            para_claims = []
            para_inline = extract_inline(para.get("text") or "")
            for claim in para.get("claims") or []:
                c_idx += 1
                if isinstance(claim, str):
                    claim = {"text": claim}
                cid = claim.get("claim_id") or ("C%d" % c_idx)
                ctext = claim.get("text") or para.get("text") or ""
                eids = claim.get("evidence_ids") or claim.get("evidence") or claim.get("materials") or []
                if isinstance(eids, str):
                    eids = [eids]
                eids = [str(x) for x in eids]
                ev = []
                for eid in eids:
                    m = mats.get(eid)
                    ev.append({
                        "id": eid, "found": m is not None,
                        "available": bool(m.get("available")) if m else False,
                        "missing_reason": (m or {}).get("missing_reason"),
                        "path": (m or {}).get("path"), "page": (m or {}).get("page"),
                        "locator": (m or {}).get("locator"),
                        "title": (m or {}).get("title"),
                    })
                inline = extract_inline(ctext)
                if not inline and not claim.get("citations"):
                    inline = para_inline
                c_list = merge_citations(claim.get("citations"), inline)
                cit_out = []
                for c in c_list:
                    key = str(c.get("key") or "")
                    cfound = key in cits
                    cit_out.append({
                        "key": key, "found": cfound, "page": c.get("page"),
                        "quote": c.get("quote"),
                        "source_page": (cits.get(key) or {}).get("page") if cfound else None,
                        "full_text_available": (cits.get(key) or {}).get("full_text_available") if cfound else None,
                        "from": c.get("from") or "claim",
                    })
                declared_numbers = claim.get("numbers") or []
                if isinstance(declared_numbers, str):
                    declared_numbers = [declared_numbers]
                number_tokens = []
                for n in C.numbers_with_units(C.strip_citations(ctext)) + [str(x) for x in declared_numbers]:
                    if n and n not in number_tokens:
                        number_tokens.append(n)
                rec = {
                    "claim_id": cid, "paragraph_id": pid, "section": heading,
                    "text": ctext, "evidence": ev, "evidence_ids": eids,
                    "citations": cit_out, "number_tokens": number_tokens,
                    "verified": claim.get("verified") if isinstance(claim.get("verified"), bool) else None,
                    "suggestion": claim.get("suggestion"),
                }
                para_claims.append(rec)
                claims.append(rec)
            ptext = para.get("text")
            if ptext is None:
                ptext = " ".join(c["text"] for c in para.get("claims") or [] if isinstance(c, dict) and c.get("text"))
            paragraphs.append({"paragraph_id": pid, "section": heading, "text": ptext,
                               "claim_ids": [c["claim_id"] for c in para_claims]})
            paras_out.append({"paragraph_id": pid, "text": ptext,
                              "claim_ids": [c["claim_id"] for c in para_claims]})
        sections.append({"heading": heading, "level": level, "paragraphs": paras_out,
                         "markdown_heading": ("#" * min(level + 1, 6)) + " " + str(heading)})
    # place figures/tables after their requested section (or at end when section is omitted)
    def caption_lines(items, prefix):
        return ["**%s.** %s" % (x["label"], x["caption"]) if x["caption"] else "**%s.**" % x["label"]
                for x in items]
    md_lines = ["# " + str(title), ""]
    for sec in sections:
        md_lines.append(sec["markdown_heading"])
        md_lines.append("")
        for p in sec["paragraphs"]:
            if p.get("text"):
                md_lines.append(p["text"])
                md_lines.append("")
        for kind, items in (("figures", figures), ("tables", tables)):
            for line in caption_lines([x for x in items if x.get("section") == sec["heading"]], kind):
                md_lines.append(line)
                md_lines.append("")
    tail = [x for x in figures + tables if not x.get("section") or
            x.get("section") not in [s["heading"] for s in sections]]
    if tail:
        for x in tail:
            md_lines.append("**%s.** %s" % (x["label"], x["caption"]) if x["caption"] else "**%s.**" % x["label"])
            md_lines.append("")
    markdown = "\n".join(md_lines).rstrip() + "\n"
    draft = {
        "case_id": materials_doc.get("case_id"), "title": title,
        "sections": sections, "paragraphs": paragraphs, "claims": claims,
        "figures": figures, "tables": tables,
        "citation_format": citation_format,
        "manuscript_markdown": markdown,
        "warnings": warnings,
        "status": "partial" if warnings else "ok",
    }
    C.write_json(os.path.join(work, "draft.json"), draft)
    with open(os.path.join(work, "manuscript.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(markdown)
    contract = R.build_contract(materials_doc, draft, BASE_DIR)
    C.write_json(os.path.join(work, "rubric_contract.json"), contract)
    if plan_missing:
        T.append(work, "draft", "fail", "pw_draft.py",
                 outputs=["draft.json", "manuscript.md", "plan_template.json", "rubric_contract.json"],
                 evidence_locator="work:draft.json#warnings",
                 raw_error="plan_missing_used_empty_template",
                 fix="按 references/plan-schema.md 填写 work/plan.json 的章节/段落/claims/evidence_ids/citations/numbers 后重跑 pw_draft.py",
                 command="python scripts/pw_draft.py --work %s" % work)
    else:
        T.append(work, "draft", "ok", "pw_draft.py",
                 outputs=["draft.json", "manuscript.md", "rubric_contract.json"],
                 evidence_locator="work:draft.json#claims",
                 command="python scripts/pw_draft.py --work %s" % work,
                 rerun_reading="sections=%d paragraphs=%d claims=%d" % (
                     len(sections), len(paragraphs), len(claims)),
                 extra={"n_claims": len(claims)})
    print("pw_draft: %d sections, %d paragraphs, %d claims, warnings=%d" % (
        len(sections), len(paragraphs), len(claims), len(warnings)))
    for w in warnings:
        print("WARN", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
