#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""schematic_prep.py — 确定性预处理：把案例材料切成「可核验的实体 / 关系 / 数值候选」

只做两件事：
  1. 读真材料（不假设来源标签，读不到就如实记 missing/unreadable）
  2. 从材料里抽出**带原文锚点**的候选：实体、关系（含方向线索）、数值与单位

不做的事：不决定布局、不画图、不下最终科学结论 —— 那些交给 Agent，
并由 schematic_assemble.py 逐条核验。

用法：
  python schematic_prep.py --input /input --work /app/work
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schematic_kit import (  # noqa: E402
    DIRECTIONAL, RELATION_GRAMMAR, collect_materials, cue_hits, find_values,
    load_json, negation_hits, norm, opposite_hits, sentence_at, sha256_file,
    value_tokens, write_json,
)

# 实体候选：全大写基因/蛋白/通路名、带连字符的复合名、以及材料里显式列出的术语
GENE_RE = re.compile(r"(?<![\w-])([A-Z][A-Z0-9]{1,7}(?:-[A-Z0-9]{1,6})?)(?![\w-])")
MIXED_RE = re.compile(r"(?<![\w-])([A-Za-z]+[A-Z]\d+[A-Za-z0-9-]*)(?![\w-])")
STOP = {
    "DNA", "RNA", "MRNA", "CDNA", "ATP", "ADP", "NAD", "FAD", "PH", "CNS", "PBS",
    "SDS", "PCR", "QPCR", "WB", "IF", "ELISA", "SEM", "TEM", "WT", "KO", "OE",
    "SD", "SE", "CI", "NS", "AND", "OR", "THE", "WITH", "FROM", "FOR", "NOT",
    "AI", "ID", "OK", "NA", "N", "T", "FIG", "TABLE",
}
# 「不是实体」的常见整句词：避免把标题词当成实体
ENTITY_MAX_LEN = 40


def candidate_entities(materials):
    """候选实体 = 材料原文里逐字出现过的名字（带出处与引文）。"""
    found = {}
    for m in materials:
        if not m["readable"]:
            continue
        text = m["text"]
        for rx, kind in ((GENE_RE, "gene_or_protein"), (MIXED_RE, "variant_or_complex")):
            for mm in rx.finditer(text):
                raw = mm.group(1)
                if raw.upper() in STOP or len(raw) < 2 or len(raw) > ENTITY_MAX_LEN:
                    continue
                rec = found.setdefault(raw, {"label": raw, "kind": kind, "mentions": []})
                sent = sentence_at(text, mm.start())
                if len(rec["mentions"]) < 6:
                    rec["mentions"].append({
                        "material": m["id"], "quote": norm(sent["text"])[:240],
                        "offset": sent["offset"], "token_offset": mm.start(),
                    })
    # 出现次数多的排前面（更可能是主实体）；同频按字母序，保证确定性
    out = []
    for i, (label, rec) in enumerate(
        sorted(found.items(), key=lambda kv: (-len(kv[1]["mentions"]), kv[0]))
    ):
        rec["id"] = f"E{i + 1:02d}"
        out.append(rec)
    return out


def candidate_relations(materials, entities):
    """候选关系 = **同一句**里同时出现方向线索与两个实体（句子级，避免整段错配）。"""
    names = sorted({e["label"] for e in entities}, key=len, reverse=True)
    rels = []
    rid = 0
    for m in materials:
        if not m["readable"]:
            continue
        text = m["text"]
        from schematic_kit import sentences  # 局部导入，避免顶层循环
        for sent in sentences(text):
            para = sent["text"]
            if not para.strip():
                continue
            base = sent["offset"]
            for rtype in RELATION_GRAMMAR:
                cues = cue_hits(para, rtype)
                if not cues:
                    continue
                opp = opposite_hits(para, rtype)
                hits = []
                for name in names:
                    for mm in re.finditer(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", para):
                        hits.append((mm.start(), name))
                hits.sort()
                seq, seen = [], set()
                for pos, name in hits:
                    if name not in seen:
                        seq.append((pos, name))
                        seen.add(name)
                if len(seq) < 2:
                    continue
                a, b = seq[0][1], seq[1][1]
                neg = negation_hits(para)
                rid += 1
                rels.append({
                    "id": f"R{rid:02d}",
                    "subject": a,
                    "object": b,
                    "type": rtype,
                    "directional": rtype in DIRECTIONAL,
                    "evidence": [{
                        "material": m["id"], "quote": norm(para)[:260],
                        "offset": base, "cue_hits": cues,
                        "opposite_hits": opp, "negation": neg,
                    }],
                    "direction_risk": bool(opp) and rtype in DIRECTIONAL,
                    "negated": bool(neg),
                    "drawable": not bool(neg),
                })
    return rels


def candidate_numbers(materials):
    out = []
    for m in materials:
        if not m["readable"]:
            continue
        seen = set()
        for v in find_values(m["text"]):
            key = (v["value"], v["unit"])
            if key in seen:
                continue
            seen.add(key)
            sent = sentence_at(m["text"], v["span"][0])
            out.append({
                "token": v["value"] + (v["unit"] or ""),
                "value": v["value"], "unit": v["unit"],
                "material": m["id"], "quote": norm(sent["text"])[:240],
                "offset": sent["offset"],
            })
    return out


def _find_input(input_dir: Path):
    case_p = input_dir / "case.json"
    task_p = input_dir / "task.md"
    case = load_json(case_p, {}) or {}
    task = task_p.read_text(encoding="utf-8", errors="replace") if task_p.exists() else ""
    return case, task


def material_roots(input_dir: Path, case: dict):
    """材料可能散在若干目录；按存在的候选目录收集。"""
    roots = []
    for name in ("materials", "material", "corpus", "corpus-manifest", "data", "sources", "input"):
        p = input_dir / name
        if p.exists():
            roots.append(p)
    for key in ("materials", "material_paths", "source_paths", "files"):
        v = case.get(key)
        if isinstance(v, list):
            for item in v:
                if isinstance(item, str):
                    p = (input_dir / item) if not Path(item).is_absolute() else Path(item)
                    if p.exists():
                        roots.append(p if p.is_dir() else p.parent)
    if not roots:
        roots.append(input_dir)
    # 去重保序
    out, seen = [], set()
    for r in roots:
        k = str(r.resolve())
        if k not in seen:
            out.append(r)
            seen.add(k)
    return out

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default=None, help="显式指定输出路径（默认 <work>/workplan.json）")
    args = ap.parse_args(argv)

    input_dir = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    case, task = _find_input(input_dir)
    case_id = case.get("case_id") or case.get("id") or case.get("name") or "unknown_case"
    case_p = input_dir / "case.json"
    task_p = input_dir / "task.md"

    materials = []
    for root in material_roots(input_dir, case):
        got = collect_materials(root)
        if root.resolve() == input_dir.resolve():
            # 从 /input 直接扫时只认目录型材料，避免把 task.md 当成素材
            got = [g for g in got if not (input_dir / g["path"]).name == "task.md"]
        materials.extend(got)
    # 去重（按 resolved 路径）
    seen, mats = set(), []
    for m in materials:
        k = m["path"]
        if k in seen:
            continue
        seen.add(k)
        mats.append(m)

    degraded = []
    if not mats:
        degraded.append("no_material")
    elif not any(m["readable"] for m in mats):
        degraded.append("unreadable_material")
    elif not any(m["text"].strip() for m in mats if m["readable"]):
        degraded.append("empty_material")

    entities = candidate_entities(mats)
    relations = candidate_relations(mats, entities)
    numbers = candidate_numbers(mats)

    out_path = Path(args.out) if args.out else work / "workplan.json"
    plan = {
        "schema": "editable_schematic/workplan/1.0",
        "case_id": case_id,
        "source": {
            "case_json": str(case_p).replace("\\", "/"),
            "case_json_sha256": sha256_file(case_p) if case_p.exists() else "",
            "task_md": str(task_p).replace("\\", "/"),
            "task_md_sha256": sha256_file(task_p) if task_p.exists() else "",
            "task_excerpt": norm(task)[:600],
        },
        "contract": case.get("output_contract") or case.get("contract") or {},
        "case_meta": {k: v for k, v in case.items() if k not in {"materials", "data"}},
        "materials": [{k: v for k, v in m.items() if k != "text"} | {"chars": len(m["text"])} for m in mats],
        "number_tokens_in_source": sorted(
            {n["token"] for n in numbers} | set().union(*[value_tokens(m["text"]) for m in mats if m["readable"]])
            if mats and any(m["readable"] for m in mats) else set()
        ),
        "entity_candidates": entities,
        "relation_candidates": relations,
        "drawable_relations": [r for r in relations if r.get("drawable", True)],
        "withheld_relations": [r for r in relations if not r.get("drawable", True)],
        "number_candidates": numbers,
        "status": "ok" if not degraded else "degraded",
        "degraded_reasons": degraded,
        "next": [
            "Agent：从 entity_candidates / relation_candidates 里做科学裁决，产出 figure.json",
            "Agent：不许新增候选之外的实体；新增必须有材料锚点",
            "运行 schematic_assemble.py 生成 SVG/PNG/PDF 与核验报告",
        ],
        "hint": {
            "relation_types": {k: v["zh"] for k, v in RELATION_GRAMMAR.items()},
            "rule": "图里的每个实体、每条关系、每个数值都必须能回到上面某条 evidence 的 quote",
        },
    }
    write_json(out_path, plan)

    summary = {
        "case_id": case_id,
        "materials": len(mats),
        "readable": sum(1 for m in mats if m["readable"]),
        "entities": len(entities),
        "relations": len(relations),
        "direction_risky": sum(1 for r in relations if r["direction_risk"]),
        "numbers": len(numbers),
        "status": plan["status"],
        "out": str(out_path).replace("\\", "/"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 2 if plan["status"] == "degraded" else 0


if __name__ == "__main__":
    raise SystemExit(main())
