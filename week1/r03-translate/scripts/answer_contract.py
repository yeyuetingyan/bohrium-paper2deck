#!/usr/bin/env python3
"""按 case.json 的 output_contract 交付翻译结果：双语对照、术语表、核查结果都以**内容**形式上根，
跑 8 项交付核验，并把「译得怎么样」和「这个案例能不能交」拆成两个状态。

用法：
  python scripts/answer_contract.py --case /input/case.json --work /app/work --out /app/output
  python scripts/answer_contract.py --case case.json --work work --out out --answers answers.json

不做的事：
  * 不改译文、不润色、不猜原意——只做交付与机械可核验的检查。
  * 合同里的判断类字段（评注/总结/verdict 之类）必须由 Agent 在 answers.json 里给，
    缺了就记 missing_information + case_status=blocked，并以退出码 2 结束。
"""

import argparse
import json
import os
import re
import sys

VERSION = "translatekit/answer/1.0"

EXACT = {
    "bilingual": "bilingual",
    "bilingual_pairs": "bilingual",
    "alignment": "bilingual",
    "pairs": "bilingual",
    "segments": "segments",
    "segment_index": "segments",
    "translation": "segments",
    "translations": "segments",
    "glossary": "glossary",
    "terms": "glossary",
    "terminology": "glossary",
    "check": "check",
    "checks": "check",
    "metrics": "check",
    "review": "review",
    "unresolved": "review",
    "target_text": "target_text",
    "plain": "target_text",
    "text": "target_text",
    "translation_text": "target_text",
    "count": "count",
    "segment_count": "count",
    "n": "count",
    "total": "count",
    "page_count": "count",
    "target_language": "meta",
    "language": "meta",
}

QUESTION_KEYS = re.compile(
    r"(answer|question|qa|verdict|judge|explain|why|reason|rationale|summary|summarize|"
    r"critique|comment|assessment|quality_note)$", re.I)

SKIP_KEYS = {"schema", "case_id", "status", "primary_result", "evidence", "uncertainty",
             "artifacts", "change_log", "contract", "version"}

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6,
          "七": 7, "八": 8, "九": 9, "十": 10}


def read_json(path, default=None):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, doc):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def numbers(text):
    """抽数字，做等价归一：千分位、全角、小数尾零。"""
    out = set()
    for raw in NUMBER_RE.findall(text or ""):
        s = raw.replace(",", "").replace("，", "")
        try:
            out.add(f"{float(s):g}")
        except ValueError:
            continue
    return out


def read_glossary(path):
    """glossary.tsv：term<TAB>zh<TAB>freq<TAB>pages<TAB>sections<TAB>status<TAB>note（首行 # 注释）。"""
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            cells = line.split("\t")
            if len(cells) < 2 or not cells[0].strip() or not cells[1].strip():
                continue
            rows.append({"term": cells[0].strip(), "zh": cells[1].strip(),
                         "status": (cells[5].strip() if len(cells) > 5 else ""),
                         "pages": (cells[3].strip() if len(cells) > 3 else "")})
    return rows


def load_segments(work, out):
    """优先取翻译产物（含 target），退回到 prep 的 segments"""
    doc = read_json(os.path.join(out, "translation.json"), None)
    if isinstance(doc, dict) and isinstance(doc.get("segments"), list):
        return doc["segments"], doc
    doc = read_json(os.path.join(work, "segments.json"), {}) or {}
    segs = doc.get("segments") if isinstance(doc, dict) else None
    return (segs or []), doc


def contract_keys(contract):
    return [k for k in (contract or {}) if k not in SKIP_KEYS]


def kind_of(key):
    low = key.lower()
    if low in EXACT:
        return EXACT[low]
    for token, kind in EXACT.items():
        if len(token) >= 4 and token in low:
            return kind
    return None


def build(segs, glossary_rows, metrics, unresolved, target_text):
    bilingual = []
    segments = []
    for s in segs:
        item = {
            "seg_id": s.get("seg_id"),
            "page": s.get("page"),
            "kind": s.get("kind"),
            "source": s.get("source"),
            "target": s.get("target"),
            "terms_locked": s.get("terms_locked") or [],
            "status": s.get("status"),
        }
        bilingual.append(item)
        segments.append(dict(item))
    glossary = {r["term"]: r["zh"] for r in glossary_rows}
    return {
        "bilingual": bilingual,
        "segments": segments,
        "glossary": glossary,
        "glossary_rows": glossary_rows,
        "check": metrics,
        "review": {"status": None, "items": unresolved},
        "target_text": target_text,
        "count": len(segs),
        "meta": None,
    }


def verify(segs, bundles, glossary_rows, metrics, contract, delivered):
    checks = []

    def add(name, ok, detail, **extra):
        item = {"check": name, "status": "pass" if ok else "fail", "detail": detail}
        item.update(extra)
        checks.append(item)

    add("segments_present", bool(segs),
        f"{len(segs)} 段" if segs else "没有可核验的译文段：先跑 translate_prep.py 与 translate_assemble.py")

    blank = [s.get("seg_id") for s in segs
             if not str(s.get("target") or "").strip() or not str(s.get("source") or "").strip()]
    add("required_fields_present", not blank,
        f"{len(blank)} 段缺原文或译文" if blank else f"{len(segs)} 段原文与译文都在",
        missing_segments=blank[:20])

    unanswered = [k for k in contract_keys(contract) if k not in delivered]
    add("contract_coverage", not unanswered,
        "未交付：" + ", ".join(unanswered) if unanswered else
        f"{len(contract_keys(contract))} 个合同字段全部有内容", unanswered=unanswered)

    # 术语锁定：原文出现锁定术语时，译名必须按词表落字
    locked = [r for r in glossary_rows if r["zh"] and r["term"]]
    drift = []
    for s in segs:
        src = str(s.get("source") or "")
        tgt = str(s.get("target") or "")
        if not src or not tgt:
            continue
        for row in locked:
            if row["term"].lower() in src.lower() and row["zh"] not in tgt:
                drift.append({"seg_id": s.get("seg_id"), "term": row["term"],
                              "expected": row["zh"]})
    add("glossary_locked", not drift,
        f"{len(drift)} 处锁定术语未按词表译出" if drift else
        (f"{len(locked)} 个术语全部按词表落字" if locked else "未提供术语表，跳过"),
        drifted=drift[:20])

    # 数字不丢：原文里的数字要出现在译文里（允许千分位/全角差异）
    lost = []
    for s in segs:
        src_nums = numbers(str(s.get("source") or ""))
        if not src_nums:
            continue
        tgt_nums = numbers(str(s.get("target") or ""))
        gone = sorted(src_nums - tgt_nums)
        if gone:
            lost.append({"seg_id": s.get("seg_id"), "numbers": gone})
    add("number_kept", not lost,
        f"{len(lost)} 段的数字在译文里找不到" if lost else "原文数字全部出现在译文里",
        lost=lost[:20])

    inv = metrics.get("invariant_pass_rate")
    add("invariants_pass", inv is None or float(inv) >= 1.0,
        f"不变量通过率 {inv}" if inv is not None else "上游未给不变量指标")

    tc = metrics.get("term_consistency_rate")
    add("term_consistency", tc is None or float(tc) >= 1.0,
        f"术语一致率 {tc}" if tc is not None else "上游未给术语一致指标")

    cov = metrics.get("coverage_rate")
    add("coverage_complete", cov is None or float(cov) >= 1.0,
        f"覆盖率 {cov}" if cov is not None else "上游未给覆盖率")

    unresolved = bundles["review"]["items"] or []
    add("missing_declared", True,
        f"{len(unresolved)} 条待确认项已随 review 一起交付" if unresolved else "没有未解决项")

    hard = {"segments_present", "required_fields_present", "contract_coverage",
            "glossary_locked", "number_kept"}
    failed_hard = [c["check"] for c in checks if c["status"] == "fail" and c["check"] in hard]
    failed_any = [c["check"] for c in checks if c["status"] == "fail"]
    return checks, failed_hard, failed_any


def main(argv=None):
    ap = argparse.ArgumentParser(description="按 output_contract 交付译文与术语表，并跑 8 项核验")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--answers", default=None, help="Agent 写的判断类字段答案")
    args, _unknown = ap.parse_known_args(argv)

    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    import paperkit as pk

    _case, ctx = pk.load_case(args.case)
    contract = ctx.get("contract") if isinstance(ctx.get("contract"), dict) else {}
    segs, seg_doc = load_segments(args.work, args.out)
    # 没有装配产物就没有可交付的译文：prep 的 segments 只是原文索引，不是交付物
    if not os.path.exists(os.path.join(args.out, "translation.json")):
        segs = []
    check = read_json(os.path.join(args.out, "check.json"), {}) or {}
    metrics = check.get("metrics") or {}
    unresolved = check.get("unresolved") or []
    translation_status = str(check.get("status") or ("ok" if segs else "failed"))
    glossary_rows = read_glossary(os.path.join(args.out, "glossary.tsv"))
    tgt_path = os.path.join(args.out, "translation.zh.md")
    target_text = ""
    if os.path.exists(tgt_path):
        with open(tgt_path, encoding="utf-8") as f:
            target_text = f.read()

    answers_doc = read_json(args.answers, {}) if args.answers else {}
    agent_answers = (answers_doc or {}).get("answers") if isinstance(answers_doc, dict) else {}
    agent_answers = agent_answers if isinstance(agent_answers, dict) else {}

    bundles = build(segs, glossary_rows, metrics, unresolved, target_text)

    delivered = {}
    unmapped = []
    for key in contract_keys(contract):
        kind = kind_of(key)
        if kind == "meta":
            delivered[key] = (seg_doc.get("target_language") if isinstance(seg_doc, dict) else None) \
                or ctx.get("language") or "zh"
        elif kind and kind in bundles and bundles[kind] is not None:
            delivered[key] = bundles[kind]
        elif key in agent_answers:
            delivered[key] = agent_answers[key]
        elif QUESTION_KEYS.search(key):
            continue
        else:
            unmapped.append(key)

    missing = []
    for key in contract_keys(contract):
        if key in delivered:
            continue
        missing.append({"field": key,
                        "reason": ("question_not_answered" if QUESTION_KEYS.search(key)
                                   else "no_artifact_maps_to_field")})

    checks, failed_hard, failed_any = verify(segs, bundles, glossary_rows, metrics,
                                             contract, delivered)
    if translation_status == "failed":
        case_status = "failed"
    elif "contract_coverage" in failed_hard:
        case_status = "blocked"
    elif failed_hard:
        case_status = "incomplete"
    elif failed_any or translation_status == "partial":
        case_status = "incomplete"
    else:
        case_status = "complete"
    checks.append({"check": "case_status", "status": "pass" if case_status == "complete" else "fail",
                   "detail": f"case_status={case_status}"})

    uncertainties = []
    for item in missing:
        uncertainties.append({"item": f"合同字段 `{item['field']}` 未给出答案",
                              "reason": item["reason"],
                              "impact": "该字段需要人或 Agent 依据原文作答；脚本不以猜测填充"})
    prev = read_json(os.path.join(args.out, "result.json"), {}) or {}
    for u in prev.get("uncertainty") or []:
        if isinstance(u, dict) and u.get("item") not in {x.get("item") for x in uncertainties}:
            uncertainties.append(u)
    if translation_status == "failed":
        uncertainties.append({"item": "抽取失败：本轮没有可用译文段",
                              "impact": "见 check.json 的 missing_translations 与 prep 的 reason"})
    if failed_any:
        uncertainties.append({"item": "交付核验未全过：" + ", ".join(failed_any),
                              "impact": "逐条细节见 verification.json"})

    result = {
        "schema": VERSION,
        "case_id": ctx.get("case_id") or "case",
        "status": translation_status,
        "translation_status": translation_status,
        "case_status": case_status,
        "target_language": delivered.get("target_language") or ctx.get("language") or "zh",
        "primary_result": {
            "bilingual": bundles["bilingual"],
            "glossary": bundles["glossary"],
            "check": metrics,
            "translation_status": translation_status,
            "case_status": case_status,
            "verification": checks,
            "segment_count": len(segs),
        },
        "verification": checks,
        "verification_summary": {
            "checks": len(checks),
            "passed": sum(1 for c in checks if c["status"] == "pass"),
            "failed": failed_any,
        },
        "evidence": [{"seg_id": s.get("seg_id"), "page": s.get("page"),
                      "source_quote": str(s.get("source") or "")[:200],
                      "target_excerpt": str(s.get("target") or "")[:200],
                      "terms": s.get("terms_locked") or []}
                     for s in segs[:200]],
        "uncertainty": uncertainties,
        "missing_information": missing,
        "artifacts": _artifacts(args.out),
        "contract_fields": sorted(delivered),
    }
    for key, value in delivered.items():
        if key in ("status", "case_id", "schema", "primary_result"):
            continue
        result[key] = value

    write_json(os.path.join(args.out, "result.json"), result)
    write_json(os.path.join(args.out, "verification.json"), {
        "schema": VERSION,
        "case_id": result["case_id"],
        "translation_status": translation_status,
        "case_status": case_status,
        "checks": checks,
        "missing_information": missing,
    })

    summary = {
        "schema": VERSION,
        "case_id": result["case_id"],
        "translation_status": translation_status,
        "case_status": case_status,
        "segments": len(segs),
        "glossary_terms": len(glossary_rows),
        "contract_fields": len(delivered),
        "checks_passed": result["verification_summary"]["passed"],
        "checks_total": len(checks),
        "failed_checks": failed_any,
        "missing_information": [m["field"] for m in missing],
    }
    print(json.dumps(summary, ensure_ascii=True))
    return 0 if case_status in ("complete", "incomplete") else 2


def _artifacts(out):
    keep = ("bilingual.md", "translation.zh.md", "translation.json", "glossary.tsv",
            "check.json", "review.md", "segments.json", "verification.json")
    found = []
    for name in keep:
        p = os.path.join(out, name)
        if os.path.exists(p):
            found.append({"path": name, "bytes": os.path.getsize(p)})
    return found


if __name__ == "__main__":
    sys.exit(main())
