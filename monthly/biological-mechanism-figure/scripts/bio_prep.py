#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bio_prep.py — 生物机制图的确定性预处理：机制材料 → 可核验的实体/相互作用/区室候选

只做三件事：
  1. 读真材料（读不到就降级，退出码 2，不硬画）
  2. 从材料里抽出**带原文锚点**的候选：生物实体（含命名分类与区室推断）、相互作用（含方向线索与否定语境）
  3. 把「命名规范问题」和「区室/膜拓扑风险」提前标出来，交给 Agent 裁决

不做的事：不决定最终布局、不画图、不下最终机制结论。

用法：
  python bio_prep.py --input /input --work /app/work
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schematic_kit import (  # noqa: E402
    collect_materials, find_values, load_json, norm, sentence_at, sentences,
    sha256_file, value_tokens, write_json,
)
from biokit import (  # noqa: E402
    COMPARTMENT_RANK, DIRECTIONAL, INTERACTION_GRAMMAR, classify_type,
    cue_hits, infer_compartments, naming_issues, negation_hits, normalize_symbol,
    opposite_hits, split_species_prefix,
)

# 生物实体候选的抽取模式
GENE_TOKEN = re.compile(r"(?<![\w-])((?:Hs|Mm|Rn|Dm|Ce|Sc|At)?[_\-]?[A-Z][A-Z0-9]{1,9}(?:-[A-Z0-9]{1,6})?)(?![\w-])")
MIXED_TOKEN = re.compile(r"(?<![\w-])([A-Za-z]{1,6}[\-]?[A-Z]\d+[A-Za-z0-9\-]*)(?![\w-])")
# 家族/复合物：要求每个实词首字母大写（专名），否则是通用名词，不是实体
FAMILY_TOKEN = re.compile(r"(?<![\w-])([A-Z][A-Za-z0-9\-]{1,20}\s+(?:[Cc]omplex|[Ff]amily|[Rr]eceptor|[Kk]inase|[Cc]hannel))(?![\w-])")
# 通用名词黑名单（出现即判为「不是生物实体」）
GENERIC_NOUNS = {
    "membrane receptor", "the kinase", "assembled complex", "the receptor", "ligand binding",
    "target gene", "downstream gene", "the complex", "the protein", "this protein",
    "cell membrane", "plasma membrane", "nuclear retention", "cytoplasmic tail",
}
# 明确不是实体的通用词
STOP = {
    "DNA", "RNA", "MRNA", "CDNA", "ATP", "ADP", "GTP", "GDP", "NAD", "NADH", "NADPH", "FAD",
    "PH", "CNS", "PBS", "SDS", "PCR", "QPCR", "WB", "IF", "ELISA", "SEM", "TEM", "WT", "KO",
    "OE", "SD", "SE", "CI", "NS", "AND", "OR", "THE", "WITH", "FROM", "FOR", "NOT", "BUT",
    "AI", "ID", "OK", "NA", "N", "T", "C", "G", "A", "FIG", "TABLE", "ER", "ROS", "CO",
    "II", "III", "IV", "VI", "VII", "M", "S", "H", "D", "E", "R", "I", "V", "K", "P",
}
MAX_ENTITY_LEN = 42


def _add_mention(store, label, kind, material, text, offset):
    rec = store.setdefault(label, {
        "label": label, "kind": kind, "mentions": [],
        "species": split_species_prefix(label)[0], "normalized": normalize_symbol(label),
    })
    if len(rec["mentions"]) >= 6:
        return
    sent = sentence_at(text, offset)
    rec["mentions"].append({
        "material": material, "quote": norm(sent["text"])[:260],
        "offset": sent["offset"], "token_offset": offset,
    })


def candidate_entities(materials):
    """候选实体 = 材料原文里逐字出现的名字（带出处与引文），并附命名分类与区室推断。"""
    store = {}
    for m in materials:
        if not m["readable"]:
            continue
        text = m["text"]
        for rx in (GENE_TOKEN, MIXED_TOKEN, FAMILY_TOKEN):
            for mm in rx.finditer(text):
                raw = norm(mm.group(1))
                if not raw or len(raw) < 2 or len(raw) > MAX_ENTITY_LEN:
                    continue
                if raw.upper() in STOP:
                    continue
                if raw.isdigit():
                    continue
                if raw.lower() in GENERIC_NOUNS:
                    continue
                # 单个字母/两字母的虚词不算实体
                if len(raw) < 3 and not raw.isupper():
                    continue
                # 纯小写普通名词不算实体（生物符号必然含大写或数字）
                if raw.islower() and raw.lower() not in {"fadd", "traf", "ripk"}:
                    continue
                _add_mention(store, raw, classify_type(raw), m["id"], text, mm.start())

    out = []
    for i, (label, rec) in enumerate(
        sorted(store.items(), key=lambda kv: (-len(kv[1]["mentions"]), kv[0]))
    ):
        rec["id"] = f"E{i + 1:02d}"
        # 区室推断：用**每个提及的局部窗口**（实体名前后 90 字符），而不是整句/整段 ——
        # "TNF is released into the extracellular space and binds the plasma membrane receptor TNFRSF1A"
        # 这类句子里，离实体名更近的线索才说明它自己的位置。
        allc = infer_compartments(label, _local_windows(label, rec["mentions"]))
        comp = allc[0][0] if allc else None
        rec["compartment"] = comp
        rec["compartment_cues"] = allc[0][1] if allc else []
        rec["compartment_candidates"] = [{"compartment": c, "cues": cs} for c, cs in allc]
        rec["shuttles"] = len(allc) > 1
        # 区分「材料明写的位置」与「按类型的保守默认」：前者灌进图谱，后者只作布局兜底
        cues0 = allc[0][1] if allc else []
        rec["compartment_source"] = (
            "explicit_in_material" if cues0 and not any(str(c).startswith("default:") for c in cues0)
            else "default_by_kind")
        out.append(rec)
    return out


def _local_windows(label: str, mentions, radius: int = 90):
    """取实体名在每个提及引文里的前后窗口，拼成推断用的上下文。"""
    windows = []
    for m in mentions:
        q = m.get("quote", "")
        i = q.find(label)
        if i < 0:
            i = q.lower().find(label.lower())
        if i < 0:
            continue
        lo = max(0, i - radius)
        hi = min(len(q), i + len(label) + radius)
        windows.append(q[lo:hi])
    return " ".join(windows)


def candidate_interactions(materials, entities):
    """候选相互作用 = **同一句**里同时出现方向线索与两个实体。"""
    names = sorted({e["label"] for e in entities}, key=len, reverse=True)
    rels = []
    rid = 0
    for m in materials:
        if not m["readable"]:
            continue
        text = m["text"]
        for sent in sentences(text):
            seg = sent["text"]
            if not seg.strip():
                continue
            base = sent["offset"]
            hits_all = []
            for name in names:
                for mm in re.finditer(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", seg):
                    hits_all.append((mm.start(), name))
            hits_all.sort()
            seq, seen = [], set()
            for pos, name in hits_all:
                if name not in seen:
                    seq.append((pos, name))
                    seen.add(name)
            if len(seq) < 2:
                continue
            neg = negation_hits(seg)
            for itype in INTERACTION_GRAMMAR:
                cues = cue_hits(seg, itype)
                if not cues:
                    continue
                opp = opposite_hits(seg, itype)
                # 一条句子可能同时出现多种线索（如 "phosphorylates ... and inhibits"）：
                # 只保留**线索最靠前**的那一类，避免同句被重复映射成多条平行关系
                a, b = seq[0][1], seq[1][1]
                first = min(seg.lower().find(c.lower()) for c in cues if c.lower() in seg.lower())
                rid += 1
                rels.append({
                    "id": f"R{rid:02d}", "subject": a, "object": b, "type": itype,
                    "directional": itype in DIRECTIONAL,
                    "cue_offset": first,
                    "evidence": [{
                        "material": m["id"], "quote": norm(seg)[:280], "offset": base,
                        "cue_hits": cues, "opposite_hits": opp, "negation": neg,
                    }],
                    "direction_risk": bool(opp) and itype in DIRECTIONAL,
                    "negated": bool(neg),
                    "drawable": not bool(neg),
                })
    # 同一对实体可能被同一句话映射出多条关系：把「线索位置最靠前、且没有方向风险」的那条标为主线，
    # 其余标为 alternatives —— 由 Agent 决定取舍，绝不自动全画。
    by_pair = {}
    for r in rels:
        by_pair.setdefault((r["subject"], r["object"]), []).append(r)
    for pair, group in by_pair.items():
        group.sort(key=lambda r: (r["direction_risk"], r["cue_offset"], r["type"]))
        for i, r in enumerate(group):
            r["is_primary"] = (i == 0)
            r["alternatives"] = [g["type"] for g in group[1:]]
    for r in rels:
        r.pop("cue_offset", None)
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
                "token": v["value"] + (v["unit"] or ""), "value": v["value"], "unit": v["unit"],
                "material": m["id"], "quote": norm(sent["text"])[:240], "offset": sent["offset"],
            })
    return out


def _find_input(input_dir: Path):
    case_p = input_dir / "case.json"
    task_p = input_dir / "task.md"
    case = load_json(case_p, {}) or {}
    task = task_p.read_text(encoding="utf-8", errors="replace") if task_p.exists() else ""
    return case, task


def material_roots(input_dir: Path, case: dict):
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
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    input_dir = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    case, task = _find_input(input_dir)
    case_id = case.get("case_id") or case.get("id") or "unknown_case"
    case_p, task_p = input_dir / "case.json", input_dir / "task.md"

    mats = []
    for root in material_roots(input_dir, case):
        mats.extend(collect_materials(root))
    seen, keep = set(), []
    for m in mats:
        if m["path"] in seen:
            continue
        seen.add(m["path"])
        keep.append(m)
    mats = keep

    degraded = []
    if not mats:
        degraded.append("no_material")
    elif not any(m["readable"] for m in mats):
        degraded.append("unreadable_material")
    elif not any(m["text"].strip() for m in mats if m["readable"]):
        degraded.append("empty_material")

    entities = candidate_entities(mats)
    interactions = candidate_interactions(mats, entities)
    numbers = candidate_numbers(mats)
    name_issues = naming_issues(entities)

    comp_counts = {}
    for e in entities:
        comp_counts[e.get("compartment") or "unknown"] = \
            comp_counts.get(e.get("compartment") or "unknown", 0) + 1

    out_path = Path(args.out) if args.out else work / "bioplan.json"
    plan = {
        "schema": "biomechanism/workplan/1.0",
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
        "materials": [{k: v for k, v in m.items() if k != "text"} | {"chars": len(m["text"])}
                      for m in mats],
        "number_tokens_in_source": sorted(set().union(
            *[value_tokens(m["text"]) for m in mats if m["readable"]]) ) if mats else [],
        "entity_candidates": entities,
        "interaction_candidates": interactions,
        "drawable_interactions": [r for r in interactions if r.get("drawable", True)],
        "withheld_interactions": [r for r in interactions if not r.get("drawable", True)],
        "naming_issues": name_issues,
        "compartment_summary": comp_counts,
        "compartment_order": sorted(COMPARTMENT_RANK, key=lambda k: COMPARTMENT_RANK[k]),
        "status": "ok" if not degraded else "degraded",
        "degraded_reasons": degraded,
        "next": [
            "Agent：从 entity_candidates / interaction_candidates 做机制裁决，产出 mechanism.json",
            "Agent：不得新增候选之外的实体（权威命名需在 authoritative_source 中给出处）",
            "Agent：区室归属必须与材料一致；跨膜实体归 membrane",
            "运行 bio_assemble.py 生成 SVG/PNG/PDF 与核验报告",
        ],
        "hint": {
            "interaction_types": {k: v["zh"] for k, v in INTERACTION_GRAMMAR.items()},
            "compartments": {k: v for k, v in COMPARTMENT_RANK.items()},
            "rule": "图上每个实体、每条相互作用、每个数值都必须能回到上面某条 evidence 的 quote；"
                    "否定语境里的关系一律不画；基因与蛋白书写必须按惯例区分",
        },
    }
    write_json(out_path, plan)

    print(json.dumps({
        "case_id": case_id,
        "materials": len(mats),
        "readable": sum(1 for m in mats if m["readable"]),
        "entities": len(entities),
        "interactions": len(interactions),
        "direction_risky": sum(1 for r in interactions if r["direction_risk"]),
        "withheld": len(plan["withheld_interactions"]),
        "naming_issues": len(name_issues),
        "compartments": comp_counts,
        "status": plan["status"],
        "out": str(out_path).replace("\\", "/"),
    }, ensure_ascii=False, indent=2))
    return 2 if plan["status"] == "degraded" else 0


if __name__ == "__main__":
    raise SystemExit(main())
