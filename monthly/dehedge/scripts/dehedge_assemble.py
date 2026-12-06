#!/usr/bin/env python3
"""dehedge_assemble.py —— 确定性核验 + 交付。

Agent 把改写结果写成 `work/revised.md`（可选 `work/edits.json`），本脚本：
  1. 核验"没改坏"：数字不许伪造或丢失、必须保留的边界/阴性结果/限制必须还在；
  2. 核验"改到位"：防御性线索词应减少；先立后否的写法应被处置；
  3. 核验"说明齐全"：每处大改动要有理由；
  4. 交付 `/app/output/result.json`（case_id / result.text / evidence / status / uncertainties）
     与 `verification.json`；
  5. 硬伤 → status=blocked 且退出码 2（不静默成功）。

用法：
    python scripts/dehedge_assemble.py --case /input/case.json --work /app/work --out /app/output
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dehedge_kit as K  # noqa: E402

HARD = ("revised_present", "text_complete", "no_invented_numbers", "protected_preserved", "numbers_preserved")


def load_revised(work):
    """优先 work/revised.md；其次 work/result.json 里的 result.text / text。"""
    p = os.path.join(work, "revised.md")
    if os.path.exists(p):
        return K.read_text(p).strip(), "work/revised.md"
    rj = K.read_json(os.path.join(work, "result.json"), default=None)
    if isinstance(rj, dict):
        for key in ("revised", "text", "result"):
            v = rj.get(key)
            if isinstance(v, str) and len(v.strip()) > 40:
                return v.strip(), f"work/result.json:{key}"
            if isinstance(v, dict) and isinstance(v.get("text"), str) and len(v["text"].strip()) > 40:
                return v["text"].strip(), f"work/result.json:{key}.text"
    return "", ""


def load_edits(work):
    for name in ("edits.json", "changes.json"):
        p = os.path.join(work, name)
        if os.path.exists(p):
            data = K.read_json(p, default=None)
            if isinstance(data, dict):
                for k in ("edits", "changes", "rows", "items"):
                    if isinstance(data.get(k), list):
                        return data[k], p
                return [], p
            if isinstance(data, list):
                return data, p
    return [], ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    case = K.read_json(args.case, default={}) or {}
    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    if not isinstance(plan, dict) or plan.get("status") != "ok":
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan",
            "result": {"text": "", "status": "failed"},
            "evidence": [], "uncertainties": ["plan.json 缺失或不可用：请先运行 dehedge_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    draft_text = K.read_text(os.path.join(args.work, "draft.md"))
    revised, revised_src = load_revised(args.work)
    edits, edits_src = load_edits(args.work)

    mats = {}
    base = os.path.dirname(os.path.abspath(args.case))
    for pat in ("*.md", "*.txt", "*.json"):
        for p in __import__("glob").glob(os.path.join(base, "materials", pat)):
            mats[p] = K.read_text(p)
    material_text = "\n".join(mats.values())
    sources_md = K.read_text(os.path.join(args.work, "sources.md"))
    source_text = (sources_md or (draft_text + "\n" + material_text))

    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail", "detail": detail, "hard": hard})

    # 1 稿件存在
    add("revised_present", bool(revised), f"src={revised_src} chars={len(revised)}", True)

    # 2 完整性：不能只剩一小段
    ratio = (len(K.norm(revised)) / max(1, len(K.norm(draft_text))))
    add("text_complete", ratio >= 0.55, f"retained={ratio:.2f} of draft (>=0.55)", True)

    # 3 数字守恒：不许出现材料里没有的数字
    src_nums = set(K.num_signature(source_text))
    rev_nums = set(K.num_signature(revised))
    invented = sorted(rev_nums - src_nums)
    add("no_invented_numbers", not invented, f"invented={invented[:8]}", True)

    # 4 必须保留的句子（边界 / 限制 / 阴性结果 / 数据）
    rev_norm = K.norm(revised)
    lost = []
    for item in plan.get("protected", []):
        anchors = [a for a in item.get("anchors", []) if a]
        hit_anchors = [a for a in anchors if K.norm(a) and K.norm(a) in rev_norm]
        enough = len(hit_anchors) >= min(2, len(anchors)) if anchors else True
        if not (K.survives(item["text"], rev_norm, need=0.5) and enough):
            lost.append({"id": item["id"], "kind": item["kind"],
                         "missing_anchors": [a for a in anchors if a not in hit_anchors][:6],
                         "text": item["text"][:90]})
    add("protected_preserved", not lost, f"lost={lost[:5]}", True)

    # 5 数字类保留：原稿里每个数字都应还活着（允许单位改写但值要留）
    draft_vals = {v for v, _ in K.numbers(draft_text)}
    rev_vals = {v for v, _ in K.numbers(revised)}
    missing_vals = sorted(draft_vals - rev_vals)
    add("numbers_preserved", not missing_vals, f"missing={missing_vals[:8]}", True)

    # 6 防御性表达应减少
    def cue_count(text):
        low = text.lower()
        return sum(low.count(c.lower()) for c in K.HEDGE_CUES)

    c0, c1 = cue_count(draft_text), cue_count(revised)
    over_left = [c for c in K.OVERCLAIM_CUES if c.lower() in revised.lower()]
    add("defensive_reduced", c1 < c0 or (c0 == 0 and not over_left),
        f"hedge_cues {c0} -> {c1}; overclaim_left={over_left[:5]}")

    # 7 先立强主张再否认的写法
    deny_pairs = [c for c in plan.get("candidates", []) if c.get("type") == "overclaim_then_deny"]
    unresolved = [c["id"] for c in deny_pairs
                  if any(oc.lower() in revised.lower() for oc in c.get("cues", []))
                  and any(d in revised for d in K.DENY_CUES)]
    add("overclaim_addressed", not unresolved, f"still_overclaim_and_deny={unresolved}")

    # 8 改动说明
    changed = [d for d in difflib.ndiff(K.sentences(draft_text), K.sentences(revised)) if d.startswith("- ")]
    n_declared = len([e for e in edits if isinstance(e, dict) and (e.get("reason") or e.get("why"))])
    ok_declared = (len(changed) <= 2) or (n_declared >= min(3, len(changed)))
    add("edits_declared", ok_declared, f"removed_sentences={len(changed)} declared={n_declared} src={edits_src or 'none'}")

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]

    if not revised or hard_failed:
        status = "blocked"
    elif soft_failed:
        status = "partial"
    else:
        status = "ok"

    uncertainties = []
    if not revised:
        uncertainties.append("没有检测到改写结果：work/revised.md 缺失")
    if invented:
        uncertainties.append(f"改写稿里出现材料中没有的数字：{invented[:5]}")
    if lost:
        uncertainties.append("以下必须保留的内容在改写稿里找不到充分对应：" + "; ".join(f"{x['id']}({x['kind']})" for x in lost[:5]))
    if missing_vals:
        uncertainties.append(f"原稿数字在改写稿中消失：{missing_vals[:6]}")
    if not ok_declared:
        uncertainties.append("删改较多但 edits.json 的说明不足")
    if c1 >= c0 and c0 > 0:
        uncertainties.append("防御性线索词数量没有下降，可能仍需人工复核")
    if not uncertainties:
        uncertainties.append("未做人工语义复核；本结果只保证数字、边界与阴性结果未被破坏")

    evidence = []
    for item in plan.get("protected", [])[:12]:
        evidence.append({"kind": "protected:" + item["kind"], "id": item["id"],
                         "quote": item["text"][:160]})
    for e in edits[:12]:
        if isinstance(e, dict) and e.get("before") and e.get("after"):
            evidence.append({"kind": "edit", "before": str(e["before"])[:120],
                             "after": str(e["after"])[:120], "reason": str(e.get("reason") or "")[:160]})

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "result": {"text": revised, "status": status},
        "summary": {
            "sentences_draft": len(K.sentences(draft_text)),
            "sentences_revised": len(K.sentences(revised)),
            "hedge_cues_before": c0,
            "hedge_cues_after": c1,
            "protected_total": len(plan.get("protected", [])),
            "edits_declared": n_declared,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
    }
    os.makedirs(args.out, exist_ok=True)
    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "verification.json"), {
        "schema": K.VERSION, "case_id": result["case_id"], "status": status,
        "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed,
    })

    print(json.dumps({
        "status": status,
        "case_id": result["case_id"],
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
        "checks_total": len(checks),
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
        "hedge_cues": [c0, c1],
    }, ensure_ascii=False))

    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
