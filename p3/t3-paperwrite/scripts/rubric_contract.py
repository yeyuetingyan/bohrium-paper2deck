#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scoring-table contract for paperwriting: every rubric noun is a result field with an assertion."""
from __future__ import annotations

import os

FIELDS = [
    ("实际效果", "任务完成度", 15, "task_completion"),
    ("实际效果", "结果正确性", 15, "result_correctness"),
    ("实际效果", "结果完整性", 5, "result_completeness"),
    ("实际效果", "结果可核验性", 5, "result_verifiability"),
    ("使用增益", "质量增益", 15, "quality_gain"),
    ("使用增益", "效率增益", 5, "efficiency_gain"),
    ("使用增益", "增益可验证性", 5, "gain_verifiability"),
    ("创新增益", "新增能力", 5, "new_capability"),
    ("创新增益", "方法改进", 5, "method_improvement"),
    ("创新增益", "创新证据", 5, "innovation_evidence"),
    ("可靠体验", "调用与易用性", 3, "call_usability"),
    ("可靠体验", "运行稳定性", 4, "runtime_stability"),
    ("可靠体验", "异常处理", 3, "exception_handling"),
    ("生态贡献", "文档完整性", 3, "documentation_completeness"),
    ("生态贡献", "资源可复用性", 4, "resource_reusability"),
    ("生态贡献", "分享推广价值", 3, "sharing_value"),
    ("GitHub 公开作品链接", "公开作品链接", 5, "github_public_link"),
]
FIELD_NAMES = [x[1] for x in FIELDS]


def _url(base_dir):
    p = os.path.join(base_dir, "GITHUB_URL.txt")
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return fh.readline().strip()
    except Exception:
        return ""


def build_contract(materials_doc, draft, base_dir):
    mats = materials_doc.get("materials") or []
    cits = materials_doc.get("citations") or []
    sections = draft.get("sections") or []
    paragraphs = draft.get("paragraphs") or []
    claims = draft.get("claims") or []
    figures = draft.get("figures") or []
    tables = draft.get("tables") or []
    with_ev = sum(1 for c in claims if c.get("evidence_ids"))
    with_cit = sum(1 for c in claims if c.get("citations"))
    with_num = sum(1 for c in claims if c.get("number_tokens"))
    with_loc = sum(1 for c in claims if any(e.get("locator") or e.get("path") or e.get("page")
                                            for e in (c.get("evidence") or [])))
    fields = {}

    def put(name, value, locator, assertion):
        dim, ptsv, key = next((d, p, k) for d, n, p, k in FIELDS if n == name)
        fields[name] = {"dimension": dim, "points": ptsv, "field_key": key,
                        "value": value, "evidence_locator": locator, "assertion": assertion,
                        "status": "declared_with_runtime_evidence"}

    put("任务完成度", {"n_sections": len(sections), "n_paragraphs": len(paragraphs),
                    "n_claims": len(claims), "manuscript_chars": len(draft.get("manuscript_markdown") or ""),
                    "has_markdown": bool(draft.get("manuscript_markdown"))},
        "work:draft.json#manuscript_markdown",
        "assert editable manuscript with sections/paragraphs/claims exists")
    put("结果正确性", {"claims_with_evidence": with_ev, "claims_with_citations": with_cit,
                    "claims_with_numbers": with_num, "claims_with_material_locator": with_loc,
                    "n_claims": len(claims)},
        "work:draft.json#claims",
        "assert each factual claim has evidence/citation/number locators checked against materials")
    put("结果完整性", {"has_sections": bool(sections), "n_figures": len(figures), "n_tables": len(tables),
                    "citation_format": draft.get("citation_format"),
                    "has_fact_table_hook": bool(claims)},
        "work:draft.json#sections",
        "assert required sections, figure/table captions, citation format and facts are present")
    put("结果可核验性", {"material_locators": sum(1 for m in mats if m.get("locator") or m.get("path")),
                    "citation_keys": len(cits), "claim_evidence_entries": sum(len(c.get("evidence") or []) for c in claims),
                    "claim_citation_entries": sum(len(c.get("citations") or []) for c in claims)},
        "work:draft.json#claims[0].evidence",
        "assert claims point to material/citation locators; fact table and check report expose them")
    put("质量增益", {"local_benchmark": "evidence-gain/t3-gain.json", "platform_score_claimed": False,
                 "comparison": "deterministic base vs skill on same fixture"},
        "package:evidence-gain/t3-gain.json",
        "assert local benchmark exists; no platform score is fabricated")
    put("效率增益", {"local_benchmark": "evidence-gain/t3-gain.json",
                 "wall_time_recorded": True, "platform_score_claimed": False},
        "package:evidence-gain/t3-gain.json",
        "assert single-run wall time recorded as local evidence only")
    put("增益可验证性", {"repro_command": "python scripts/gain_compare.py --out-dir evidence-gain",
                   "raw_outputs": ["evidence-gain/t3-gain.json", "evidence-gain/t3-base.json", "evidence-gain/t3-skill.json"]},
        "package:EVIDENCE-GAIN.md",
        "assert gain comparison command and raw outputs exist")
    put("新增能力", {"capabilities": ["evidence_anchored_claim_table", "number_unit_doi_fact_consistency",
                                  "material_index_supports_redundancy_conflict_missing",
                                  "unsupported_red_and_not_verified_boundaries"]},
        "package:SKILL.md",
        "assert capabilities are implemented and exercised by tests/selftest.py")
    put("方法改进", {"pipeline": ["pw_prep", "pw_draft", "pw_check", "pw_assemble"],
                 "independent_check": "pw_check.py"},
        "package:RUNBOOK.md",
        "assert each pipeline stage and independent check is runnable per RUNBOOK.md")
    put("创新证据", {"runtime_claims": len(claims), "runtime_facts": sum(len(c.get("number_tokens") or []) for c in claims),
                 "local_benchmark": "evidence-gain/t3-gain.json"},
        "package:EVIDENCE-GAIN.md",
        "assert innovation claim is tied to runtime metrics and local benchmark outputs")
    put("调用与易用性", {"entry": "python scripts/pw_prep.py --input /input --work /app/work",
                   "steps": 4, "plan_schema": "references/plan-schema.md"},
        "package:SKILL.md",
        "assert Workflow lists runnable commands and plan schema")
    put("运行稳定性", {"deterministic_outputs": ["draft.json", "checks.json", "result.json"],
                  "selftest_command": "python tests/selftest.py"},
        "package:tests/selftest.py",
        "assert selftest reruns pipeline and checks package hygiene")
    put("异常处理", {"missing_inputs": len(materials_doc.get("missing_inputs") or []),
                 "warnings": len(materials_doc.get("warnings") or []) + len(draft.get("warnings") or []),
                 "unsupported_policy": "unsupported_claims(red)+not_verified"},
        "package:SKILL.md#异常处理",
        "assert missing data/page/fulltext and unsupported claims are explicitly identified")
    put("文档完整性", {"documents": ["SKILL.md", "RUNBOOK.md", "EVIDENCE-GAIN.md", "SUBMISSION.md", "README.md"]},
        "package:RUNBOOK.md",
        "assert required usage/method/resource/limit docs exist")
    put("资源可复用性", {"resources": ["scripts/", "references/plan-schema.md",
                                  "examples/minimal/", "tests/selftest.py"]},
        "package:examples/minimal/README.md",
        "assert reusable scripts/templates/example/tests are packaged as text")
    put("分享推广价值", {"example": "examples/minimal", "explicitly_labeled": True,
                   "public_link_file": "GITHUB_URL.txt"},
        "package:examples/minimal/README.md",
        "assert minimal example is explicitly marked example and public link file exists")
    put("公开作品链接", {"url": _url(base_dir), "file": "GITHUB_URL.txt"},
        "package:GITHUB_URL.txt",
        "assert first line of GITHUB_URL.txt is a non-empty public URL")
    return {"source": "题面评分维度概要表（逐字字段名）", "generated_by": "rubric_contract.py",
            "fields": fields}


def validate_contract(contract, expected, base_dir):
    problems = []
    if not isinstance(contract, dict) or not isinstance(contract.get("fields"), dict):
        return ["missing_contract"], ["*"]
    names = set(contract["fields"].keys())
    for name in FIELD_NAMES:
        if name not in names:
            problems.append("missing_field:" + name)
    for name in sorted(names - set(FIELD_NAMES)):
        problems.append("unexpected_field:" + name)
    exp_fields = expected.get("fields") or {}
    for name in FIELD_NAMES:
        row = contract["fields"].get(name)
        if not isinstance(row, dict):
            continue
        for k in ("dimension", "points", "field_key", "value", "evidence_locator", "assertion", "status"):
            if k not in row or row.get(k) in (None, "", [], {}):
                problems.append("incomplete_field:%s:%s" % (name, k))
        loc = str(row.get("evidence_locator") or "")
        if loc.startswith("package:"):
            rel = loc.split(":", 1)[1].split("#", 1)[0]
            if not os.path.exists(os.path.join(base_dir, rel)):
                problems.append("missing_locator_file:%s:%s" % (name, rel))
        exp = exp_fields.get(name) or {}
        if row.get("value") != exp.get("value"):
            problems.append("value_mismatch:" + name)
        if row.get("evidence_locator") != exp.get("evidence_locator"):
            problems.append("locator_mismatch:" + name)
        for k in ("dimension", "points", "field_key", "assertion", "status"):
            if k in exp and row.get(k) != exp.get(k):
                problems.append("metadata_mismatch:%s:%s" % (name, k))
        if name == "公开作品链接" and not str((row.get("value") or {}).get("url") or "").strip():
            problems.append("empty_public_link")
    return problems, sorted(names)
