#!/usr/bin/env python3
"""audit_prep.py —— 读论文/材料，切节切段、抽引用、解析参考文献表，生成审查骨架。

不调用模型。输出：
  work/plan.json        稿件结构（节/段/句）、候选主张（带引用的句子）、引用-文献解析表、缺号表、
                        待审类别清单、受控词表（类别/严重度/支持级别）
  work/manuscript.json  逐节逐段全文（供引文逐字核验）

用法：
    python scripts/audit_prep.py --input /input --out /app/work
    python scripts/audit_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auditkit as K  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input")
    ap.add_argument("--case")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    input_dir = os.path.abspath(args.input or os.path.dirname(os.path.abspath(args.case)))
    case = K.read_json(args.case or os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    case_id = case.get("case_id") or case.get("id") or os.path.basename(input_dir)
    contract = case.get("output_contract") or case.get("contract") or {}

    ms_path = K.find_file(input_dir, ["manuscript.md", "manuscript-baseline.md", "paper.md", "text.md"])
    bib_path = K.find_file(input_dir, ["references.md", "bibliography.md", "refs.md", "references.txt"])
    task_path = K.find_file(input_dir, ["task.md"])

    manuscript = K.read_text(ms_path) if ms_path else ""
    if not manuscript.strip():
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": "no_manuscript", "case_id": case_id})
        print(json.dumps({"status": "failed", "reason": "no_manuscript", "case_id": case_id},
                         ensure_ascii=False))
        return 2

    sections = K.split_sections(manuscript)
    bib_text = K.read_text(bib_path) if bib_path else ""
    # 参考文献表可能就在稿件末尾：取"参考文献/References"之后的部分
    if not bib_text:
        m = re_search = None
        import re as _re
        m = _re.search(r"\n#{1,4}\s*(参考文献|References|REFERENCES)\s*\n", manuscript)
        if m:
            bib_text = manuscript[m.end():]
    bib = K.parse_bibliography(bib_text) if bib_text else {"entries": {}, "order": [], "dois": {}}

    # 参考文献表这一节不是正文：不从中抽"带引用的主张"（否则条目自己开头的 [1][2] 会被当成引用，
    # 导致 in_bib_but_never_cited 永远为空、把"列而未引"掩盖掉）。见 BLIND-T2-merge-2026-12-23 §口径/行为问题 2。
    _BIB_HEADS = ("参考文献", "references", "bibliography", "参考书目", "文献列表", "refs")
    body_sections = [s for s in sections
                     if not any(h in (s.get("section") or "").strip().lower() for h in _BIB_HEADS)]
    claims = K.claims_with_citations(body_sections)
    cited_ids = sorted({i for c in claims for cite in c["citations"] for i in (cite.get("ids") or [])},
                       key=lambda x: int(x) if str(x).isdigit() else 9999)
    bib_ids = set(bib["entries"].keys())
    missing_refs = [i for i in cited_ids if bib_ids and i not in bib_ids]
    uncited_refs = [i for i in sorted(bib_ids - set(cited_ids), key=lambda x: int(x) if str(x).isdigit() else 9999)]

    categories_found = {}
    for sec in body_sections:
        hits = K.category_hints(sec["body"])
        for h in hits:
            categories_found[h] = categories_found.get(h, 0) + 1

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "output_contract": contract,
        "task": K.read_text(task_path)[:1500] if task_path else "",
        "manuscript": {
            "path": os.path.relpath(ms_path, input_dir) if ms_path else "",
            "chars": len(manuscript),
            "sections": [{"section": s["section"], "paragraphs": len(s["paragraphs"])} for s in sections],
            "sentence_count": sum(len(K.split_sentences(p["text"]))
                                  for s in sections for p in s["paragraphs"]),
        },
        "bibliography": {
            "path": os.path.relpath(bib_path, input_dir) if (bib_path and bib_text) else "(in-manuscript)",
            "entries": len(bib["entries"]),
            "with_doi": sum(1 for v in bib["dois"].values() if v),
        },
        "claims_with_citations": claims,
        "citation_resolution": {
            "cited_ids": cited_ids,
            "bibliography_ids": sorted(bib_ids, key=lambda x: int(x) if str(x).isdigit() else 9999),
            "cited_but_missing_in_bib": missing_refs,
            "in_bib_but_never_cited": uncited_refs,
        },
        "categories_hinted": categories_found,
        "controlled_vocab": {
            "categories": K.CATEGORIES,
            "severities": K.SEVERITIES,
            "support_levels": K.SUPPORT_LEVELS,
        },
        "rules": [
            "A01 每条发现必须带 location{section, para_id} 与逐字 quote",
            "A02 引用类发现必须带 citation_record（要么解析到文献表条目，要么标为 unresolved）",
            "A03 严重度只能取 major / minor / info，且不能与类型冲突（如格式问题标 major）",
            "A04 建议必须可执行：含动作动词（补充/改写/降级/删除/标注/核对…），不得写「建议加强论证」",
            "A05 判断不了的用 no_judgement 并给出 reason，进待复核清单，不凭空补结论",
            "A06 不得冒称'已联网核实全部引用''已完成全文审查'",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "manuscript.json"),
                 {"case_id": case_id, "sections": sections})

    print(json.dumps({
        "status": "ok", "case_id": case_id,
        "sections": len(sections), "claims_with_citations": len(claims),
        "bib_entries": len(bib["entries"]), "cited_but_missing": missing_refs[:8],
        "in_bib_never_cited": uncited_refs[:8],
        "contract_fields": list(contract.keys()),
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
