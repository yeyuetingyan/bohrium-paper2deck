#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_intro.py — 写作侧预检：装配之前先自查，别把明显的问题带进产物。

这一层只做四件事，全部对着**写手手里的文件**跑，不需要先装配：

  1. 四节齐备     introduction.md 里有 Background / Related Work / Gaps / Contributions
  2. 引用闭环     正文里的每个引用标记都能在 citation_map 的 by_key 里找到
  3. 论断带证据   claims.jsonl 每条都有 evidence[].quote，且能在材料里逐字找到
  4. 分组可比     groups.jsonl 每组有 dimension / compare_on 和至少一个成员

用法：
    python scripts/verify_intro.py --introduction /app/work/introduction.md \
        --claims /app/work/claims.jsonl --citation-map /app/work/citation_map.json \
        --groups /app/work/groups.jsonl --material /input/material.md [--json out.json]

退出码：0 = 全过（允许有 warning）；1 = 有 error。
"""

import argparse
import json
import os
import re
import sys

SECTIONS = [
    ("background", ("background", "背景")),
    ("related_work", ("related work", "related works", "相关工作", "前人工作")),
    ("gaps", ("gap", "gaps", "open problem", "研究空白", "不足", "缺口")),
    ("contributions", ("contribution", "contributions", "本文贡献", "主要贡献")),
]

CITE_RE = re.compile(r"\[([0-9,\s\-]+)\]|\\cite[tp]?\{([^}]+)\}|@([A-Za-z][\w:.\-]+)")

PUNCT = "，。、；：！？（）《》“”‘’·—…,.;:!?()[]{}<>\"'`~_-/\\|+*=@#$%^&"


def norm(s):
    out = []
    for ch in (s or ""):
        if ch.isspace() or ch in PUNCT:
            continue
        out.append(ch.lower())
    return "".join(out)


def read_text(path):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except (UnicodeDecodeError, LookupError):
            continue
        except (IOError, OSError):
            return ""
    return ""


def load(path, default=None):
    txt = read_text(path)
    if not txt.strip():
        return default
    try:
        return json.loads(txt)
    except ValueError:
        pass
    rows = []
    for line in txt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows or default


def records(data, keys):
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in tuple(keys) + ("items", "records", "rows", "entries"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
    return []


def citation_keys(marker):
    """把一条引用标记拆成 key 列表。数字编号（[1] / n:1）按编号处理，不算 key。"""
    if marker[0]:
        return []
    raw = marker[1] or marker[2] or ""
    out = []
    for part in re.split(r"[,\s]+", raw):
        part = part.strip()
        if not part or re.fullmatch(r"n?:\d+", part) or re.fullmatch(r"\d+", part):
            continue          # n:1 / 1 这类是编号，走 citation_map.by_number
        out.append(part)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="写作侧预检：四节 / 引用 / 证据 / 分组。")
    ap.add_argument("--introduction", required=True)
    ap.add_argument("--claims", default=None)
    ap.add_argument("--citation-map", default=None)
    ap.add_argument("--groups", default=None)
    ap.add_argument("--material", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    intro = read_text(args.introduction)
    errors, warnings = [], []

    if not intro.strip():
        errors.append({"check": "introduction_present", "detail": "引言文件缺失或为空"})

    # 1 四节
    low = intro.lower()
    missing_sections = [name for name, keys in SECTIONS
                        if not any(k in low for k in keys)]
    if missing_sections:
        errors.append({"check": "sections_present",
                       "detail": "缺节：%s" % ", ".join(missing_sections)})

    # 2 引用闭环
    cmap = load(args.citation_map, {}) if args.citation_map else {}
    by_key = {}
    if isinstance(cmap, dict):
        by_key = cmap.get("by_key") or {}
    else:
        for rec in records(cmap, ()):
            key = rec.get("key") or rec.get("citation_key") or rec.get("id")
            if key:
                by_key[str(key)] = rec
    markers = CITE_RE.findall(intro) if intro else []
    unresolved = []
    for m in markers:
        for key in citation_keys(m):
            if key not in by_key:
                unresolved.append(key)
    if unresolved:
        errors.append({"check": "citations_resolve",
                       "detail": "引用表里没有：%s" % ", ".join(sorted(set(unresolved))[:10])})
    if markers and not by_key:
        warnings.append({"check": "citation_map_empty",
                         "detail": "正文有 %d 处引用，但没有引用表内容" % len(markers)})

    # 3 论断带证据
    claims = records(load(args.claims, []) if args.claims else [], ("claims",))
    needle = norm(read_text(args.material)) if args.material else ""
    bad_evidence = []
    for c in claims:
        cid = str(c.get("claim_id") or c.get("id") or c.get("claim") or "?")
        ev = c.get("evidence") or c.get("sources")
        if not ev and isinstance(c.get("source"), (dict, list)):
            ev = c.get("source")
        if isinstance(ev, dict):
            ev = [ev]
        if not ev:
            bad_evidence.append(cid + ":无证据")
            continue
        for e in ev:
            quote = str((e or {}).get("quote") or (e or {}).get("text") or "").strip()
            if not quote:
                bad_evidence.append(cid + ":引文为空")
                break
            if needle and norm(quote) not in needle:
                bad_evidence.append(cid + ":引文不在材料里")
                break
    if bad_evidence:
        errors.append({"check": "claims_have_evidence",
                       "detail": "；".join(bad_evidence[:8])})

    # 4 分组可比
    groups = records(load(args.groups, []) if args.groups else [], ("groups", "items"))
    weak = []
    for g in groups:
        dim = str(g.get("dimension") or g.get("dim") or "").strip()
        cmp_on = str(g.get("compare_on") or g.get("comparison") or "").strip()
        members = g.get("members") or g.get("refs") or []
        if not dim or not cmp_on or not members:
            weak.append(str(g.get("id") or dim or "?"))
    if weak:
        errors.append({"check": "groups_comparative",
                       "detail": "缺维度/对照/成员：%s" % ", ".join(weak[:8])})
    if groups and len(groups) < 2:
        warnings.append({"check": "groups_few",
                         "detail": "只有 %d 个分组，通常不足以覆盖相关工作" % len(groups)})

    report = {
        "schema": "intro-precheck/1.0",
        "introduction": os.path.basename(args.introduction or ""),
        "sections_missing": missing_sections,
        "citations_total": len(markers),
        "citations_unresolved": sorted(set(unresolved)),
        "claims": len(claims),
        "claims_bad_evidence": len(bad_evidence),
        "groups": len(groups),
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
    }
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
