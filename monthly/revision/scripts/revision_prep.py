#!/usr/bin/env python3
"""revision_prep.py —— 读稿件基线与意见摘要，拆意见、切稿件、给定位骨架。

不调用模型。输出：
  work/plan.json   意见条目（含子要求）、稿件结构（节/段/偏移）、待补证据清单骨架、合同字段
  work/baseline.json 稿件逐节逐段全文（供引文逐字核验）

用法：
    python scripts/revision_prep.py --input /input --out /app/work
    python scripts/revision_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import revkit as K  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input")
    ap.add_argument("--case")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    input_dir = os.path.abspath(args.input or os.path.dirname(os.path.abspath(args.case)))
    case = {}
    case_path = args.case or os.path.join(input_dir, "case.json")
    if os.path.exists(case_path):
        case = K.read_json(case_path, default={}) or {}
    if not isinstance(case, dict):
        case = {}

    ms_path = K.find_material(input_dir, ["manuscript-baseline.md", "manuscript.md", "baseline.md"])
    cm_path = K.find_material(input_dir, ["reviewer-comments.md", "comments.md", "reviewer.md"])
    task_path = K.find_material(input_dir, ["task.md"])

    manuscript = K.read_text(ms_path) if ms_path else ""
    comments = K.read_text(cm_path) if cm_path else ""
    task = K.read_text(task_path) if task_path else ""

    case_id = case.get("case_id") or case.get("id") or os.path.basename(input_dir)
    contract = case.get("output_contract") or case.get("contract") or {}

    if not manuscript.strip() or not comments.strip():
        K.write_json(os.path.join(args.out, "plan.json"), {
            "status": "failed",
            "reason": "no_manuscript" if not manuscript.strip() else "no_comments",
            "case_id": case_id,
        })
        print(json.dumps({"status": "failed",
                          "reason": "no_manuscript" if not manuscript.strip() else "no_comments"},
                         ensure_ascii=False))
        return 2

    sections = K.split_sections(manuscript)
    items = K.parse_comments(comments)
    total_subs = sum(len(i["subs"]) for i in items)

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "task": task[:2000],
        "output_contract": contract,
        "manuscript": {
            "path": os.path.relpath(ms_path, input_dir) if ms_path else "",
            "chars": len(manuscript),
            "sections": [{"section": s["section"], "paragraphs": len(s["paragraphs"])} for s in sections],
        },
        "comments": {
            "path": os.path.relpath(cm_path, input_dir) if cm_path else "",
            "count": len(items),
            "sub_count": total_subs,
            "items": items,
        },
        "evidence_skeleton": [
            {"cid": i["cid"], "needs_evidence": bool(
                any(k in i["text"] for k in ("实验", "数据", "文献", "分析", "补充")))}
            for i in items
        ],
        "rules": [
            "P01 每条意见的每个子要求都要有决策：accept / partial / reject（reject 必须给理由）",
            "P02 每处'已修改'必须给 location + quote_before（基线里存在）+ quote_after（修订稿里逐字存在）",
            "P03 补实验/补数据/补文献做不到时写 not_possible + 原因 + 替代说明，不糊过去",
            "P04 不得伪造审稿人逐字原话；引用意见时必须能在意见摘要里找到",
            "P05 语气只能是 accept / clarify / rebut / appeal，且与决策一致",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "baseline.json"),
                 {"case_id": case_id, "sections": sections})

    print(json.dumps({
        "status": "ok",
        "case_id": case_id,
        "sections": len(sections),
        "comments": len(items),
        "sub_requirements": total_subs,
        "contract_fields": list(contract.keys()),
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
