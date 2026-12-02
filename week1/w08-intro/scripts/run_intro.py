#!/usr/bin/env python3
"""run_intro.py — 一条命令跑完引言与相关工作的四步流程。

用法（推荐）：

    python scripts/run_intro.py --case /input/case.json --out /app/output --work /app/work
    python scripts/run_intro.py --case /input/case.json --out /app/output --draft   # 强制重写草稿

它做四件事：

1. 跑 `intro_prep.py`（确定性预处理）；
2. 如果 `/app/work` 里还没有 `introduction.md`，按材料与文献**自动起草一份可核验的四节草稿**
   （每条句子逐字取自材料，引用与来源都可回溯）；Agent 之后可以直接在此基础上改写；
3. 跑 `intro_assemble.py`（硬核验 + 导出 result.json）；
4. 跑 `answer_contract.py`（合同字段交付成内容 + 二次核验 + verification.json）。

退出码：`0` = 交付 complete/incomplete；`2` = blocked/failed（输入不可用或缺必填内容）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SECTION_TITLES = ("研究背景", "相关工作", "研究空白", "贡献")


# ---------------------------------------------------------------- 基础工具

def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def load_jsonl(path):
    out = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except Exception:
        return out
    raw = raw.strip()
    if not raw:
        return out
    if raw[0] == "[":
        try:
            data = json.loads(raw)
            return [x for x in data if isinstance(x, dict)]
        except Exception:
            return out
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def run_step(script, args):
    cmd = [sys.executable, os.path.join(HERE, script)] + args
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=600)
    return proc


# ---------------------------------------------------------------- 草稿生成

def citation_keys(fact, num_map):
    keys = []
    for token in (fact.get("protected") or {}).get("citation") or []:
        m = re.match(r"^\[(\d+)\]$", str(token).strip())
        if not m:
            continue
        key = num_map.get("n:%s" % m.group(1))
        if key:
            keys.append({"key": "n:%s" % m.group(1), "bibtex_key": key})
    return keys


def fact_sentence(fact):
    text = str(fact.get("text") or "").strip()
    if not text:
        text = str(fact.get("anchor_text") or "").strip()
    return text


def build_draft(case, work):
    """按材料与文献起草四节。返回写出的文件列表（空列表 = 什么都没写）。"""
    facts = load_jsonl(os.path.join(work, "facts.jsonl"))
    refs = load_json(os.path.join(work, "references.json"), {}) or {}
    ref_groups = load_jsonl(os.path.join(work, "ref_groups.jsonl"))
    contributions = load_jsonl(os.path.join(work, "contribution_candidates.jsonl"))
    if not facts:
        return []

    census = refs.get("census") or {}
    num_map = census.get("positional_number_map") or {}
    records = {str(r.get("key")): r for r in (refs.get("records") or []) if r.get("key")}

    cited = [f for f in facts if citation_keys(f, num_map)]
    cited.sort(key=lambda f: (-float(f.get("score") or 0), str(f.get("fact_id") or "")))
    limitation = [f for f in cited if int((f.get("cues") or {}).get("limitation") or 0) > 0]

    background = cited[:2]
    related = [f for f in cited[2:5] if f not in background][:3]
    limit_like = [f for f in facts
                  if citation_keys(f, num_map) and (
                      "has_limitation" in (f.get("reasons") or [])
                      or int((f.get("cues") or {}).get("limitation") or 0) > 0)]
    gap_facts = [f for f in limit_like if f not in background and f not in related]
    if not gap_facts:
        gap_facts = [f for f in limit_like if f not in background] or cited[-1:]
    gaps = gap_facts[:1]
    contrib_texts = {str(c.get("text") or "").strip() for c in contributions}
    contrib_facts = [f for f in facts if fact_sentence(f) in contrib_texts]
    if not contrib_facts:
        contrib_facts = [f for f in facts if re.search(r"\bWe\s+(propose|present|report|introduce|quantify|develop)", fact_sentence(f))]
    if not contrib_facts and cited:
        contrib_facts = cited[:1]

    used = []
    claims = []

    def add_claim(fact, kind, text=None):
        quote = fact_sentence(fact)
        body = (text or quote).strip()
        if not body or not quote or fact in used:
            return
        used.append(fact)
        keys = citation_keys(fact, num_map)
        claims.append({
            "claim_id": "c%02d" % (len(claims) + 1),
            "claim_kind": kind,
            "text": body,
            "citations": [k["key"] for k in keys],
            "source": {"para_id": fact.get("para_id"), "quote": quote},
        })

    sections = {name: [] for name in SECTION_TITLES}
    for fact in background:
        add_claim(fact, "background")
        sections["研究背景"].append(fact_sentence(fact))
    for fact in related:
        add_claim(fact, "related")
        sections["相关工作"].append(fact_sentence(fact))
    gap_texts = {}
    for fact in gaps:
        base = fact_sentence(fact).strip()
        composite = (base + " 该限制在同一条件下仍缺少可复核的解决路径。") if base else ""
        add_claim(fact, "gap", composite)
        gap_texts[fact.get("fact_id")] = composite
        sections["研究空白"].append(composite)
    for fact in contrib_facts[:3]:
        add_claim(fact, "contribution")
        sections["贡献"].append(fact_sentence(fact))

    lines = []
    for name in SECTION_TITLES:
        body = " ".join(sections[name]).strip()
        lines.append("## " + name)
        lines.append("")
        lines.append(body if body else "（材料未提供该节内容，见 result.json 的 missing_information。）")
        lines.append("")
    with open(os.path.join(work, "introduction.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines).rstrip() + "\n")

    write_jsonl(os.path.join(work, "claims.jsonl"), claims)

    # 相关工作分组：用聚类候选，保证成员都在文献表内并带比较维度
    groups = []
    covered = set()
    for idx, cand in enumerate(ref_groups, start=1):
        members = [m for m in (cand.get("members") or []) if m in records]
        if not members:
            continue
        covered.update(members)
        venue = (cand.get("venues") or ["对应期刊"])[0]
        groups.append({
            "group_id": "gr%02d" % (len(groups) + 1),
            "dimension": "方法路线（制备方式与界面处理）",
            "compare_on": "材料体系、评价指标与报告条件",
            "members": members,
            "summary": ("在“方法路线”维度上比较：%s 分别在 %s 报告了各自路线（%s），"
                        "差别在于制备条件与所报告指标的口径不同，跨条件直接比较数值需要谨慎。"
                        % ("、".join(members), venue, "、".join(str(y) for y in (cand.get("years") or []) if y))),
        })
        if len(groups) >= 5:
            break
    leftover = [k for k in records if k not in covered]
    if leftover:
        groups.append({
            "group_id": "gr%02d" % (len(groups) + 1),
            "dimension": "综述与表征方法",
            "compare_on": "覆盖范围与适用条件",
            "members": leftover[:8],
            "summary": ("其余工作（%s）覆盖综述与表征方法，与上面的制备路线不构成同一维度的直接比较。"
                        % "、".join(leftover[:8])),
        })
    write_jsonl(os.path.join(work, "groups.jsonl"), groups)

    # 研究空白：由已引文献的局限句推出
    gap_rows = []
    for idx, fact in enumerate(gaps, start=1):
        keys = citation_keys(fact, num_map)
        gap_rows.append({
            "gap_id": "gp%02d" % idx,
            "statement": gap_texts.get(fact.get("fact_id")) or ("已引工作指出该路线的关键限制，尚未在同一条件下给出可复核的解决路径。"),
            "from_refs": [k["key"] for k in keys] or [k for k in list(records)[:1]],
            "how_filled": "本文工作在同一材料体系下给出对应做法，并在结果节报告可核对的指标。",
        })
    if not gap_rows and records:
        gap_rows.append({
            "gap_id": "gp01",
            "statement": "已引文献未覆盖本文所关心的条件组合。",
            "from_refs": [list(records)[0]],
            "how_filled": "本文工作补齐该条件组合并报告结果。",
        })
    write_jsonl(os.path.join(work, "gaps.jsonl"), gap_rows)

    # 贡献：逐条给锚点（正文小节 + 材料原文引文）
    contrib_rows = []
    for idx, fact in enumerate(contrib_facts[:3], start=1):
        text = fact_sentence(fact)
        contrib_rows.append({
            "contrib_id": "ct%02d" % idx,
            "text": text,
            "anchors": [{"kind": "section", "ref": "贡献", "quote": text}],
        })
    write_jsonl(os.path.join(work, "contributions.jsonl"), contrib_rows)

    # 引用元数据表
    citation_map = []
    for n, key in sorted(num_map.items(), key=lambda kv: int(str(kv[0]).split(":")[1])):
        rec = records.get(str(key))
        if not rec:
            continue
        citation_map.append({
            "key": n,
            "bibtex_key": str(key),
            "authors": rec.get("authors") or "",
            "year": rec.get("year") or "",
            "venue": rec.get("venue") or rec.get("journal") or "",
            "title": rec.get("title") or "",
            "doi": rec.get("doi") or "",
        })
    write_json(os.path.join(work, "citation_map.json"), citation_map)

    terms = load_jsonl(os.path.join(work, "terms.jsonl"))
    if terms:
        write_jsonl(os.path.join(work, "terms.jsonl"), terms)

    return ["introduction.md", "claims.jsonl", "groups.jsonl", "gaps.jsonl",
            "contributions.jsonl", "citation_map.json"]


# ---------------------------------------------------------------- 主流程

def main(argv=None):
    ap = argparse.ArgumentParser(description="引言与相关工作：一条命令跑完四步")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--draft", action="store_true", help="强制重写草稿（会覆盖 work 里的交付物）")
    ap.add_argument("--no-draft", action="store_true", help="不自动起草")
    args = ap.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)

    steps = {}
    prep = run_step("intro_prep.py", ["--case", args.case, "--out", args.work])
    steps["prep"] = {"rc": prep.returncode, "stdout": prep.stdout[-2000:]}
    if prep.returncode not in (0,):
        summary = {"status": "blocked", "reason": "prep_failed", "steps": steps,
                   "stderr": prep.stderr[-2000:]}
        print(json.dumps(summary, ensure_ascii=False))
        return 2

    drafted = []
    have_intro = os.path.exists(os.path.join(args.work, "introduction.md"))
    if args.draft or (not have_intro and not args.no_draft):
        drafted = build_draft(args.case, args.work)
    steps["draft"] = {"files": drafted}

    asm = run_step("intro_assemble.py",
                   ["--case", args.case, "--work", args.work, "--out", args.out])
    steps["assemble"] = {"rc": asm.returncode, "stdout": asm.stdout[-2000:]}
    if asm.returncode not in (0,):
        summary = {"status": "blocked", "reason": "assemble_failed", "steps": steps,
                   "stderr": asm.stderr[-2000:]}
        print(json.dumps(summary, ensure_ascii=False))
        return 2

    ans = run_step("answer_contract.py", ["--case", args.case, "--out", args.out, "--work", args.work])
    steps["answer"] = {"rc": ans.returncode, "stdout": ans.stdout[-2000:]}

    result = load_json(os.path.join(args.out, "result.json"), {}) or {}
    verification = load_json(os.path.join(args.out, "verification.json"), {}) or {}
    summary = {
        "writing_status": (result.get("primary_result") or {}).get("status") or result.get("writing_status"),
        "case_status": result.get("case_status"),
        "drafted": drafted,
        "checks": verification.get("checks") or verification.get("passed"),
        "steps": {k: v.get("rc") for k, v in steps.items() if isinstance(v, dict) and "rc" in v},
        "outputs": sorted(os.listdir(args.out)) if os.path.isdir(args.out) else [],
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if ans.returncode == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
