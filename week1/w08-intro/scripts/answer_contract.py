#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""answer_contract.py — 把「引言与相关工作写作」的合同字段交付成内容，并做硬核验。

背景：intro_assemble.py 写 result.json 时，output_contract 里的
introduction / claims / contributions / groups / citation_map / check / review
一律填成**文件名**（如 "introduction.md"）。下游读者拿不到内容，也无法核对。
本脚本在装配之后运行，把每个合同字段替换成实际内容，并逐条核验：

  introduction_sections_present  四节（研究背景/相关工作/研究空白/贡献）齐全
  claims_have_evidence           每条论断都带来源（段号 + 逐字引文）
  evidence_quote_verbatim        引文能在材料原文里逐字找到
  citations_resolve              论断和正文里的引用都能落到 citation_map 上
  citation_map_complete          每条文献都有作者/年份/来源
  groups_comparative             每组相关工作都有比较维度和被比较成员
  gaps_cited                     每条研究空白都由已引文献推出
  contributions_anchored         每条贡献都有正文/图表/结果锚点
  contract_coverage              合同字段都有非空内容
  required_fields_present        必填字段齐全
  missing_declared               未满足项都写进 missing_information

两个状态：
  writing_status  intro_assemble.py 的核验结论（ok / partial / failed）
  case_status     本脚本核验之后的交付结论（complete / incomplete / blocked / failed）

用法：
  python answer_contract.py --case /input/case.json --out /app/output \
      [--work /app/work] [--strict]

退出码：0 = complete/incomplete；2 = blocked/failed（缺必填内容或没有产物）。
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import introkit as ik  # noqa: E402

VERSION = "introkit/answer/1.0"

# 合同字段 -> 装配产物文件名（与 introkit.CONTRACT_ALIASES 一致）
FIELD_FILES = {
    "introduction": "introduction.md",
    "claims": "claims.jsonl",
    "contributions": "contributions.jsonl",
    "groups": "groups.jsonl",
    "citation_map": "citation_map.json",
    "check": "check.json",
    "review": "review.md",
    "gaps": "gaps.jsonl",
    "terms": "terms.json",
}

# 合同的必填字段（缺内容即 blocked）
HARD_FIELDS = ("introduction", "claims", "contributions", "groups", "citation_map")

# 四节的识别词（英文 + 中文）
SECTION_PATTERNS = (
    ("background", r"research background|background|motivation|研究背景|背景"),
    ("related", r"related work|prior work|state of the art|相关工作|前人工作"),
    ("gaps", r"research gap|gap|open questions?|研究空白|空白|未解决的问题"),
    ("contributions", r"contributions?|our contributions?|贡献"),
)
SECTION_ORDER = ("background", "related", "gaps", "contributions")

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
BOLD_HEADING_RE = re.compile(r"^\*\*(.{2,80})\*\*\s*:?\s*$")
CITE_RE = re.compile(r"\[([0-9,\s\-–]+)\]")


# --------------------------------------------------------------------------- 读


def read_text(path):
    if not path or not os.path.isfile(path):
        return ""
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except (UnicodeDecodeError, LookupError):
            continue
    return ""


def read_records(path):
    """读 .jsonl 或 .json 数组，统一成 list[dict]。"""
    if not path or not os.path.isfile(path):
        return []
    txt = read_text(path)
    if not txt.strip():
        return []
    stripped = txt.lstrip()
    if stripped.startswith("[") or stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict):
            for key in ("items", "records", "rows", "claims", "contributions",
                        "groups", "gaps", "terms"):
                if isinstance(data.get(key), list):
                    return [r for r in data[key] if isinstance(r, dict)]
            return [data]
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
    out = []
    for line in txt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def read_json_any(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except ValueError:
        return default


# ------------------------------------------------------------------- 结构识别


def split_sections(text):
    """按 markdown 标题 / 粗体小标题把正文切段，返回 [{heading, body}]。"""
    lines = text.splitlines()
    marks = []
    for idx, line in enumerate(lines):
        m = HEADING_RE.match(line.strip())
        if m:
            marks.append((idx, m.group(2), len(m.group(1))))
            continue
        m = BOLD_HEADING_RE.match(line.strip())
        if m:
            marks.append((idx, m.group(1), 7))
    if not marks:
        return [{"heading": "", "body": text.strip()}]
    out = []
    for pos, (idx, title, _level) in enumerate(marks):
        end = marks[pos + 1][0] if pos + 1 < len(marks) else len(lines)
        out.append({"heading": title.strip(), "body": "\n".join(lines[idx + 1:end]).strip()})
    head = "\n".join(lines[:marks[0][0]]).strip()
    if head:
        out.insert(0, {"heading": "", "body": head})
    return out


def classify_sections(chunks):
    found = {}
    for chunk in chunks:
        heading = (chunk.get("heading") or "").lower()
        for sid, pattern in SECTION_PATTERNS:
            if sid in found:
                continue
            if re.search(pattern, heading):
                found[sid] = chunk
                break
    return found


def norm_text(s):
    return ik.norm_hard(s or "")


# --------------------------------------------------------------------- 核验项


def collect_material(ctx):
    text = ""
    mpath = ctx.get("material_path")
    if mpath and hasattr(ik, "_read_any_text"):
        try:
            text = ik._read_any_text(mpath) or ""
        except (TypeError, OSError, ValueError):
            text = ""
    if not text:
        text = ctx.get("material_text") or ""
    return text or ""


def citation_keys_of(records, intro_text):
    """收集论断与正文里出现的引用 key，统一成 citation_map 的键形态。"""
    keys = set()
    for rec in records:
        for c in (rec.get("citations") or []):
            k = str(c).strip()
            if k:
                keys.add(k)
    for raw in CITE_RE.findall(intro_text or ""):
        for part in re.split(r"[,\s]+", raw):
            part = part.strip()
            if not part:
                continue
            m = re.match(r"(\d+)\s*[-–]\s*(\d+)$", part)
            if m:
                lo, hi = int(m.group(1)), int(m.group(2))
                for n in range(lo, min(hi, lo + 60) + 1):
                    keys.add("n:%d" % n)
            elif part.isdigit():
                keys.add("n:%d" % int(part))
    return keys


def resolve_citation(key, by_key, by_bibtex):
    k = str(key).strip()
    cands = [k, k.lower(), "n:" + k] if k.isdigit() else [k, k.lower()]
    for cand in cands:
        if cand in by_key:
            return by_key[cand]
        if cand.lower() in by_bibtex:
            return by_bibtex[cand.lower()]
    return None


def verify(case, ctx, outdir):
    checks = []

    def add(name, ok, detail, hard=True):
        checks.append({"name": name, "ok": bool(ok), "hard": bool(hard), "detail": detail})
        return bool(ok)

    # 0 案例本身读不读得到：读不到就无法核验，必须明确报错而不是静默给 ok
    case_ok = bool(ctx.get("case_id") or ctx.get("contract") or ctx.get("material_text"))
    add("case_readable", case_ok,
        "案例已读取（%s）" % (ctx.get("case_id") or "无 case_id") if case_ok
        else "case 文件不可读或为空：%s" % (ctx.get("case_path") or "?"))
    if not case_ok:
        checks.append({"name": "missing_declared", "ok": True, "hard": False,
                       "detail": "case 不可读已声明为 missing_information"})
        return {"checks": checks, "parts": {
            "intro_text": "", "chunks": [], "found": {}, "claims": [], "contribs": [],
            "groups": [], "gaps": [], "entries": [], "check_raw": {}, "review_text": ""}}

    intro_path = os.path.join(outdir, FIELD_FILES["introduction"])
    intro_text = read_text(intro_path)
    claims = read_records(os.path.join(outdir, FIELD_FILES["claims"]))
    contribs = read_records(os.path.join(outdir, FIELD_FILES["contributions"]))
    groups = read_records(os.path.join(outdir, FIELD_FILES["groups"]))
    gaps = read_records(os.path.join(outdir, FIELD_FILES["gaps"]))
    cmap_raw = read_json_any(os.path.join(outdir, FIELD_FILES["citation_map"]), default=None)
    check_raw = read_json_any(os.path.join(outdir, FIELD_FILES["check"]), default={}) or {}
    review_text = read_text(os.path.join(outdir, FIELD_FILES["review"]))
    material = collect_material(ctx)

    # 1 四节齐全
    chunks = split_sections(intro_text)
    found = classify_sections(chunks)
    missing_sections = [s for s in SECTION_ORDER if s not in found]
    add("introduction_sections_present", not missing_sections,
        "四节齐全" if not missing_sections else "缺节：%s" % ", ".join(missing_sections))

    # 2 论断都带证据
    lacking = [r.get("claim_id") or "?" for r in claims
               if not ((r.get("source") or {}).get("quote") or "").strip()]
    add("claims_have_evidence", bool(claims) and not lacking,
        "%d 条论断全部带引文" % len(claims) if not lacking and claims
        else ("无论断记录" if not claims else "缺引文：%s" % ", ".join(lacking[:6])))

    # 3 引文逐字可查
    needle_text = norm_text(material)
    unverified = []
    verified = 0
    for rec in claims:
        quote = ((rec.get("source") or {}).get("quote") or "").strip()
        if not quote:
            continue
        if norm_text(quote) and norm_text(quote) in needle_text:
            verified += 1
        else:
            unverified.append(rec.get("claim_id") or "?")
    add("evidence_quote_verbatim", not unverified and verified > 0,
        "逐字命中 %d/%d" % (verified, verified + len(unverified))
        + ("" if not unverified else "；未命中：%s" % ", ".join(unverified[:6])))

    # 4 引用可落表
    by_key, by_bibtex = {}, {}
    if isinstance(cmap_raw, dict):
        entries = cmap_raw.get("items") or cmap_raw.get("entries") or cmap_raw.get("by_key")
        if isinstance(entries, dict):
            entries = [dict(v, key=k) for k, v in entries.items()]
    elif isinstance(cmap_raw, list):
        entries = cmap_raw
    else:
        entries = []
    entries = [e for e in (entries or []) if isinstance(e, dict)]
    for e in entries:
        for k in (e.get("key"), e.get("bibtex_key"), e.get("bib_key")):
            if k:
                by_key[str(k).strip()] = e
                by_key[str(k).strip().lower()] = e
        if e.get("bibtex_key"):
            by_bibtex[str(e["bibtex_key"]).strip().lower()] = e
    wanted = citation_keys_of(claims, intro_text)
    unresolved = sorted(k for k in wanted if not resolve_citation(k, by_key, by_bibtex))
    add("citations_resolve", bool(wanted) and not unresolved,
        "引用 %d 个全部落表" % len(wanted) if not unresolved and wanted
        else ("正文未出现引用" if not wanted else "无文献记录：%s" % ", ".join(unresolved[:8])))

    # 5 文献元数据完整
    bad_meta = []
    for e in entries:
        if not (str(e.get("authors") or "").strip()
                and str(e.get("year") or "").strip()
                and str(e.get("venue") or e.get("source") or e.get("title") or "").strip()):
            bad_meta.append(str(e.get("key") or e.get("bibtex_key") or "?"))
    add("citation_map_complete", bool(entries) and not bad_meta,
        "%d 条文献元数据齐全" % len(entries) if not bad_meta and entries
        else ("无文献记录" if not entries else "缺作者/年份/来源：%s" % ", ".join(bad_meta[:6])))

    # 6 分组有比较维度（单篇成组允许，但必须有维度与结论；多数组须含 ≥2 篇才算真比较）
    weak_groups = []
    multi = 0
    for g in groups:
        members = g.get("members") or []
        if isinstance(members, list) and len(members) >= 2:
            multi += 1
        if not (str(g.get("dimension") or "").strip()
                and str(g.get("compare_on") or "").strip()
                and isinstance(members, list) and len(members) >= 1
                and str(g.get("summary") or "").strip()):
            weak_groups.append(str(g.get("group_id") or "?"))
    add("groups_comparative", bool(groups) and not weak_groups,
        "%d 组都带比较维度" % len(groups) if not weak_groups and groups
        else ("无分组记录" if not groups else "比较信息不全：%s" % ", ".join(weak_groups[:6])))
    add("groups_have_comparison", bool(groups) and multi * 2 >= len(groups),
        "%d/%d 组在同一维度上比较了 ≥2 篇工作" % (multi, len(groups)) if groups
        else "无分组记录", hard=False)

    # 7 空白由已引文献推出
    weak_gaps = []
    for g in gaps:
        refs = g.get("from_refs") or g.get("citations") or []
        if not isinstance(refs, list) or len(refs) < 1:
            weak_gaps.append(str(g.get("gap_id") or "?"))
            continue
        if any(not resolve_citation(r, by_key, by_bibtex) for r in refs):
            weak_gaps.append(str(g.get("gap_id") or "?"))
    add("gaps_cited", bool(gaps) and not weak_gaps,
        "%d 条空白都带引用" % len(gaps) if not weak_gaps and gaps
        else ("无空白记录" if not gaps else "缺引用或引用不在表内：%s" % ", ".join(weak_gaps[:6])))

    # 8 贡献有锚点
    intro_norm = norm_text(intro_text)
    weak_contribs = []
    for c in contribs:
        anchors = c.get("anchors") or []
        good = False
        for a in anchors:
            if not isinstance(a, dict):
                continue
            quote = (a.get("quote") or "").strip()
            ref = str(a.get("ref") or "").strip()
            if not ref:
                continue
            if not quote or norm_text(quote) in intro_norm or norm_text(quote) in needle_text:
                good = True
                break
        if not good:
            weak_contribs.append(str(c.get("contrib_id") or "?"))
    add("contributions_anchored", bool(contribs) and not weak_contribs,
        "%d 条贡献都有锚点" % len(contribs) if not weak_contribs and contribs
        else ("无贡献记录" if not contribs else "锚点缺失或对不上：%s" % ", ".join(weak_contribs[:6])))

    return {
        "checks": checks,
        "parts": {
            "intro_text": intro_text, "chunks": chunks, "found": found,
            "claims": claims, "contribs": contribs, "groups": groups, "gaps": gaps,
            "entries": entries, "check_raw": check_raw, "review_text": review_text,
        },
    }


# ------------------------------------------------------------------ 交付内容


def build_content(parts, outdir, contract):
    found = parts["found"]
    intro_text = parts["intro_text"]

    intro_content = {
        "path": FIELD_FILES["introduction"],
        "text": intro_text.strip(),
        "sections": [
            {
                "id": sid,
                "heading": (found[sid].get("heading") or "").strip(),
                "text": (found[sid].get("body") or "").strip(),
            }
            for sid in SECTION_ORDER if sid in found
        ],
        "sections_present": {sid: (sid in found) for sid in SECTION_ORDER},
        "word_count": len(intro_text.split()),
    }

    claims_items = []
    for rec in parts["claims"]:
        src = rec.get("source") or {}
        claims_items.append({
            "claim_id": rec.get("claim_id"),
            "claim_kind": rec.get("claim_kind"),
            "text": rec.get("text"),
            "citations": rec.get("citations") or [],
            "evidence": {
                "para_id": src.get("para_id"),
                "quote": src.get("quote"),
                "verified": bool(norm_text(src.get("quote") or "")
                                 and norm_text(src.get("quote")) in norm_text("".join(
                                     (c.get("body") or "") for c in parts["chunks"])))
            } if src else None,
        })

    contrib_items = []
    for c in parts["contribs"]:
        contrib_items.append({
            "contrib_id": c.get("contrib_id"),
            "text": c.get("text"),
            "anchors": c.get("anchors") or [],
        })

    group_items = []
    for g in parts["groups"]:
        group_items.append({
            "group_id": g.get("group_id"),
            "dimension": g.get("dimension"),
            "compare_on": g.get("compare_on"),
            "members": g.get("members") or [],
            "summary": g.get("summary"),
        })

    gap_items = []
    for g in parts["gaps"]:
        gap_items.append({
            "gap_id": g.get("gap_id"),
            "statement": g.get("statement"),
            "from_refs": g.get("from_refs") or g.get("citations") or [],
            "how_filled": g.get("how_filled"),
        })

    by_key = {}
    for e in parts["entries"]:
        key = str(e.get("key") or e.get("bibtex_key") or "").strip()
        if not key:
            continue
        by_key[key] = {
            "bibtex_key": e.get("bibtex_key"),
            "authors": e.get("authors"),
            "year": e.get("year"),
            "venue": e.get("venue") or e.get("source"),
            "title": e.get("title"),
            "doi": e.get("doi"),
        }

    raw_check = parts["check_raw"] or {}
    check_content = {
        "status": raw_check.get("status"),
        "metrics": raw_check.get("metrics") or {},
        "issues": raw_check.get("issues") or [],
        "unresolved": raw_check.get("unresolved") or [],
        "counts": {
            "claims": len(parts["claims"]),
            "contributions": len(parts["contribs"]),
            "groups": len(parts["groups"]),
            "gaps": len(parts["gaps"]),
            "references": len(parts["entries"]),
        },
    }

    content = {
        "introduction": intro_content,
        "claims": {"count": len(claims_items), "items": claims_items},
        "contributions": {"count": len(contrib_items), "items": contrib_items},
        "groups": {"count": len(group_items), "items": group_items},
        "citation_map": {"count": len(by_key), "by_key": by_key},
        "check": check_content,
        "review": {"path": FIELD_FILES["review"], "text": (parts["review_text"] or "").strip()},
        "gaps": {"count": len(gap_items), "items": gap_items},
    }

    wanted = []
    for key in contract or {}:
        k = str(key).strip().lower()
        target = ik.CONTRACT_ALIASES.get(k)
        if target is None:
            continue
        wanted.append((key, target))
    return content, wanted


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


# ------------------------------------------------------------------------ 主流程


def main(argv=None):
    ap = argparse.ArgumentParser(description="把引言与相关工作写作的合同字段交付成内容，并做硬核验。")
    ap.add_argument("--case", default="/input/case.json", help="案例文件")
    ap.add_argument("--out", default="/app/output", help="introduction.md 等产物目录")
    ap.add_argument("--work", default="/app/work", help="prep 工作目录（可选）")
    ap.add_argument("--result", default=None, help="要改写的 result.json（默认 <out>/result.json）")
    ap.add_argument("--strict", action="store_true", help="有软核验未过也返回 2")
    args = ap.parse_args(argv)

    outdir = os.path.abspath(args.out)
    if not os.path.isdir(outdir):
        print(json.dumps({"status": "failed", "reason": "out_dir_missing",
                          "out": outdir}, ensure_ascii=False))
        return 2

    case, ctx = ik.load_case(args.case)
    result_path = args.result or os.path.join(outdir, "result.json")
    base_result = read_json_any(result_path, default={}) or {}
    if not isinstance(base_result, dict):
        base_result = {}

    verdict = verify(case, ctx, outdir)
    content, wanted = build_content(verdict["parts"], outdir, ctx.get("contract") or {})
    checks = verdict["checks"]

    # 合同覆盖：必填字段必须有非空内容
    uncovered = []
    for key, target in wanted:
        fname = os.path.basename(target)
        value = content.get(os.path.splitext(fname)[0])
        if is_empty(value):
            uncovered.append(str(key))
    required = [str(k) for k, spec in (ctx.get("contract") or {}).items()
                if isinstance(spec, dict) and spec.get("required")]
    missing_required = [k for k in required
                        if is_empty(content.get(os.path.splitext(
                            os.path.basename(ik.CONTRACT_ALIASES.get(k.strip().lower(), "") or ""))[0]))]
    checks.append({"name": "contract_coverage", "ok": not uncovered, "hard": True,
                   "detail": "合同 %d 个字段都有内容" % len(wanted) if not uncovered
                   else "无内容：%s" % ", ".join(uncovered)})
    checks.append({"name": "required_fields_present", "ok": not missing_required, "hard": True,
                   "detail": "必填 %d 项齐全" % len(required) if not missing_required
                   else "缺必填：%s" % ", ".join(missing_required)})

    hard_failed = [c["name"] for c in checks if c["hard"] and not c["ok"]]
    soft_failed = [c["name"] for c in checks if (not c["hard"]) and not c["ok"]]

    missing_information = []
    for name in hard_failed + soft_failed:
        detail = next((c["detail"] for c in checks if c["name"] == name), "")
        reason = "case_unreadable" if name == "case_readable" else "not_satisfied"
        missing_information.append({
            "check": name,
            "reason": reason,
            "detail": detail,
            "action": "读取正确案例后重跑；不要用占位内容充数。",
        })

    declared_ok = True
    covered = {m.get("check") for m in missing_information}
    for name in hard_failed + soft_failed:
        if name not in covered:
            declared_ok = False
    checks.append({"name": "missing_declared", "ok": declared_ok, "hard": False,
                   "detail": "未满足项都已声明" if declared_ok else "有未满足项未声明"})

    if "case_readable" in hard_failed:
        case_status = "blocked"
    elif not content["introduction"].get("text"):
        case_status = "failed"
    elif hard_failed:
        case_status = "blocked" if missing_required or uncovered else "incomplete"
    elif soft_failed:
        case_status = "incomplete"
    else:
        case_status = "complete"

    raw_status = str((content["check"].get("status") or base_result.get("status") or "")).strip()
    writing_status = raw_status if raw_status in ("ok", "partial", "failed") else (
        "ok" if not hard_failed else "partial")

    doc = dict(base_result)
    doc["schema"] = "introkit-result/1.0"
    doc["case_id"] = (base_result.get("case_id") or ctx.get("case_id"))
    doc["status"] = raw_status or case_status
    doc["writing_status"] = writing_status
    doc["case_status"] = case_status
    doc["answer_version"] = VERSION
    doc["verification"] = {
        "checks": checks,
        "passed": sum(1 for c in checks if c["ok"]),
        "total": len(checks),
        "hard_failed": hard_failed,
        "soft_failed": soft_failed,
    }
    doc["missing_information"] = missing_information

    # 合同字段：内容替换文件名，并在根上镜像
    for key, target in wanted:
        stem = os.path.splitext(os.path.basename(target))[0]
        value = content.get(stem)
        if value is None:
            continue
        doc[key] = value
        doc[stem] = value
    for stem, value in content.items():
        doc.setdefault(stem, value)
    doc.setdefault("gaps", content["gaps"])

    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "verification.json"), "w", encoding="utf-8") as fh:
        json.dump({"schema": "introkit-verification/1.0", "version": VERSION,
                   "case_id": doc.get("case_id"), "writing_status": writing_status,
                   "case_status": case_status,
                   "checks": checks,
                   "passed": sum(1 for c in checks if c["ok"]),
                   "total": len(checks),
                   "missing_information": missing_information}, fh, ensure_ascii=False, indent=2)

    summary = {
        "version": VERSION,
        "case_id": doc.get("case_id"),
        "writing_status": writing_status,
        "case_status": case_status,
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_total": len(checks),
        "hard_failed": hard_failed,
        "contract_fields": len(wanted),
        "result": result_path,
    }
    print(json.dumps(summary, ensure_ascii=False))
    if case_status in ("blocked", "failed"):
        return 2
    if args.strict and soft_failed:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
