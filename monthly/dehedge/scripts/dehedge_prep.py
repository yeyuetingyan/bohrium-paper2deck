#!/usr/bin/env python3
"""dehedge_prep.py —— 确定性预处理：定位稿件、切句、标出「可疑防御」与「必须保留」。

不调用模型。输出 `plan.json` 供 Agent 改写，输出 `draft.md` 便于人工对照。

用法：
    python scripts/dehedge_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dehedge_kit as K  # noqa: E402


def load_materials(case, case_path):
    """收集材料文本：case.json 内嵌 + 同目录 materials/ 下的文本文件。"""
    mats = {}
    base = os.path.dirname(os.path.abspath(case_path))
    for key in ("materials", "material", "study_record", "records", "sources"):
        v = case.get(key) if isinstance(case, dict) else None
        if isinstance(v, str) and len(v.strip()) > 20:
            mats[f"case.json:{key}"] = v
        elif isinstance(v, dict):
            for k2, v2 in v.items():
                if isinstance(v2, str) and len(v2.strip()) > 20:
                    mats[f"case.json:{key}.{k2}"] = v2
                elif isinstance(v2, dict) and isinstance(v2.get("content"), str):
                    mats[f"case.json:{key}.{k2}.content"] = v2["content"]
        elif isinstance(v, list):
            for i, item in enumerate(v):
                if isinstance(item, str) and len(item.strip()) > 20:
                    mats[f"case.json:{key}[{i}]"] = item
                elif isinstance(item, dict):
                    c = item.get("content") or item.get("text")
                    if isinstance(c, str) and len(c.strip()) > 20:
                        mats[f"case.json:{key}[{i}]"] = c
    for d in ("materials", os.path.join(base, "materials")):
        for pat in ("*.md", "*.txt", "*.json"):
            for p in glob.glob(os.path.join(d, pat)):
                txt = K.read_text(p)
                if len(txt.strip()) > 20:
                    mats[f"file:{os.path.relpath(p, base)}"] = txt
    return mats


def pick_draft(case, mats):
    """按名字找稿件；找不到就取最长的材料但当作文档时明确报告来源。"""
    if isinstance(case, dict):
        for key in ("draft", "manuscript", "draft_text", "text", "discussion", "draft_discussion", "body"):
            v = case.get(key)
            if isinstance(v, str) and len(v.strip()) > 80:
                return v, f"case.json:{key}"
        nested = K.find_text_fields(case, ["draft", "manuscript", "discussion", "text"])
        if nested:
            best = max(nested.items(), key=lambda kv: len(kv[1]))
            if len(best[1].strip()) > 80:
                return best[1], best[0]
    named = [k for k in mats if any(x in k.lower() for x in ("draft", "manuscript", "discussion", "稿件", "讨论"))]
    if named:
        best = max(named, key=lambda k: len(mats[k]))
        return mats[best], best
    if mats:
        best = max(mats, key=lambda k: len(mats[k]))
        return mats[best], best + " (fallback:longest)"
    return "", ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    case = K.read_json(args.case, default={}) or {}
    if not isinstance(case, dict):
        case = {"raw": case}
    case_id = case.get("case_id") or case.get("id") or os.path.basename(os.path.dirname(os.path.abspath(args.case)))

    mats = load_materials(case, args.case)
    draft, draft_src = pick_draft(case, mats)
    if not draft.strip():
        K.write_json(os.path.join(args.out, "plan.json"), {"status": "failed", "reason": "no_draft", "case_id": case_id})
        print(json.dumps({"status": "failed", "reason": "no_draft", "case_id": case_id}, ensure_ascii=False))
        return 2

    style = case.get("style") or case.get("register") or case.get("tone") or ""
    scope = case.get("scope") or case.get("requirements") or case.get("instruction") or ""

    segs, candidates, protected = [], [], []
    for i, s in enumerate(K.sentences(draft), 1):
        tags = K.classify(s)
        sid = f"S{i:02d}"
        kind = []
        if tags["hedge"]:
            kind.append("ungrounded_hedge")
        if tags["overclaim"]:
            kind.append("overclaim")
        if tags["design"] or tags["scope"] or tags["limit"]:
            kind.append("necessary_limit")
        if tags["negative"]:
            kind.append("negative_result")
        if tags["future"]:
            kind.append("future_suggestion")
        segs.append({
            "id": sid,
            "text": s,
            "cues": tags["hedge"] + tags["overclaim"],
            "has_deny": tags["deny"],
            "kinds": kind,
            "numbers": [f"{v}{u}" for v, u in K.numbers(s)],
        })
        if tags["hedge"]:
            candidates.append({"id": sid, "type": "ungrounded_hedge", "cues": tags["hedge"], "text": s})
        if tags["overclaim"] and tags["deny"]:
            candidates.append({"id": sid, "type": "overclaim_then_deny", "cues": tags["overclaim"], "text": s})
        if K.is_protected(tags, s):
            anchors = list(tags["design"]) + list(tags["scope"])
            if tags["limit"]:
                anchors += [c for c in K.LIMIT_CUES if c.lower() in s.lower()]
            if tags["neg_result"]:
                m = K.NEG_RESULT_RE.search(s)
                if m:
                    anchors.append(m.group(1))
            if tags["future"]:
                anchors += [c for c in K.FUTURE_CUES if c.lower() in s.lower()]
            anchors += [f"{v}{u}" for v, u in K.numbers(s)]
            protected.append({
                "id": sid,
                "kind": K.protected_reason(tags),
                "text": s,
                "keys": K.content_keys(s),
                "numbers": [f"{v}{u}" for v, u in K.numbers(s)],
                "anchors": sorted({a for a in anchors if a}),
            })

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "draft_source": draft_src,
        "style": style,
        "scope": scope,
        "materials": sorted(mats.keys()),
        "draft_chars": len(draft),
        "sentences": segs,
        "candidates": candidates,
        "protected": protected,
        "rules": [
            "删：无据疑虑、空泛退让、先立强主张再否认的写法",
            "留：数据与比较对象、阴性结果、设计边界、材料明确报告的限制、作者的后续建议",
            "改：任何改动都要在 edits.json 里写 before/after/reason",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "draft.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(draft if draft.endswith("\n") else draft + "\n")
    with open(os.path.join(args.out, "sources.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# draft\n\n" + draft + "\n")
        for name in sorted(mats):
            f.write(f"\n## {name}\n\n{mats[name]}\n")

    print(json.dumps({
        "status": "ok",
        "case_id": case_id,
        "draft_source": draft_src,
        "sentences": len(segs),
        "candidates": len(candidates),
        "protected": len(protected),
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
