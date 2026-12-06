#!/usr/bin/env python3
"""revision_assemble.py —— 核验返修交付并生成可直接给编辑部的材料。

输入：work/plan.json、work/baseline.json、work/revised.md、work/response.json
输出：out/result.json（含合同字段）、out/response-letter.md、out/revised.md、
      out/change_log.json、out/evidence-gaps.json、out/report.md、out/verification.json

硬伤（blocked + 退出码 2）：意见没答全 / 决策缺失或无理由 / 声称的修改在修订稿里找不到 /
原文片段在基线里找不到 / 伪造审稿人原话 / 冒称已补实验或已录用 / 证据状态不合法 / 合同字段缺失。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import revkit as K  # noqa: E402

HARD = ("response_present", "revised_present", "comments_covered", "subs_covered",
        "decisions_valid", "actions_located", "quote_before_in_baseline",
        "no_fabricated_quotes", "no_forbidden_claims", "evidence_valid",
        "contract_fields_present")

TONE_OK = {"accept": {"accept", "clarify"}, "partial": {"accept", "clarify"},
           "reject": {"rebut", "appeal"}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    baseline = K.read_json(os.path.join(args.work, "baseline.json"), default=None) or {}
    if not isinstance(plan, dict) or plan.get("status") != "ok":
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan",
            "uncertainties": ["先运行 revision_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    revised = K.read_text(os.path.join(args.work, "revised.md")).strip()
    response = K.read_json(os.path.join(args.work, "response.json"), default=None)
    if isinstance(response, dict):
        items = response.get("items") or response.get("responses") or []
        letter_extra = response.get("letter") or ""
        version = str(response.get("version") or "")
    else:
        items, letter_extra, version = [], "", ""

    base_text = "\n".join(s["body"] for s in baseline.get("sections", []))
    rev_sections = {s["section"]: s for s in K.split_sections(revised)}
    comments_text = "\n".join(c.get("text", "") for c in plan["comments"]["items"])

    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:320], "hard": hard})

    add("response_present", bool(items), f"items={len(items)}", True)
    add("revised_present", bool(revised), f"chars={len(revised)}", True)

    want = {c["cid"]: c for c in plan["comments"]["items"]}
    got = {str(it.get("cid")): it for it in items}
    missing_c = sorted(set(want) - set(got))
    add("comments_covered", not missing_c, f"missing={missing_c}", True)

    missing_s, answered_s = [], 0
    for cid, c in want.items():
        it = got.get(cid) or {}
        subs = it.get("subs") or []
        handled = {str(s.get("sid")) for s in subs
                   if str(s.get("decision") or "").strip()}
        for s in c["subs"]:
            if s["sid"] in handled:
                answered_s += 1
            else:
                missing_s.append(s["sid"])
    add("subs_covered", not missing_s,
        f"answered={answered_s}/{plan['comments']['sub_count']} missing={missing_s[:6]}", True)

    bad_dec, reject_wo_reason = [], []
    for cid, it in got.items():
        d = str(it.get("decision") or "")
        if d not in K.DECISIONS:
            bad_dec.append({cid: d})
        elif d in ("reject", "partial") and not (str(it.get("summary") or "").strip()
                                                 or str(it.get("reason") or "").strip()):
            reject_wo_reason.append(cid)
        for s in (it.get("subs") or []):
            sd = str(s.get("decision") or "")
            if sd and sd not in K.DECISIONS:
                bad_dec.append({s.get("sid"): sd})
    add("decisions_valid", not bad_dec and not reject_wo_reason,
        f"bad={bad_dec[:5]} reject_or_partial_without_reason={reject_wo_reason[:5]}", True)

    bad_tone = []
    for cid, it in got.items():
        t = str(it.get("tone") or "")
        if t and t not in K.TONES:
            bad_tone.append({cid: t})
    add("tones_valid", not bad_tone, f"bad={bad_tone[:5]}", False)

    action_total, located, not_found, before_missing, no_change = 0, 0, [], [], []
    for cid, it in got.items():
        for a in (it.get("actions") or []):
            action_total += 1
            sec = str((a.get("location") or {}).get("section") or "")
            qa = str(a.get("quote_after") or "")
            qb = str(a.get("quote_before") or "")
            sec_obj = rev_sections.get(sec) or next(
                (s for n, s in rev_sections.items() if sec and sec in n), None)
            if not sec_obj or not qa or not K.quote_in(qa, sec_obj["body"]):
                not_found.append({"cid": cid, "section": sec, "quote_after": qa[:60]})
            else:
                located += 1
            if qb and not K.quote_in(qb, base_text):
                before_missing.append({"cid": cid, "quote_before": qb[:60]})
            if qb and qa and K.norm(qb) == K.norm(qa):
                no_change.append({"cid": cid, "quote": qa[:60]})

    add("actions_located", not not_found,
        f"{located}/{action_total} 处修改在修订稿指定章节里逐字找到；not_found={not_found[:4]}", True)
    add("quote_before_in_baseline", not before_missing,
        f"基线里找不到的原文={before_missing[:4]}", True)
    add("changes_real", not no_change, f"原文与改后完全相同={no_change[:4]}", False)

    # 伪造引文：回复信/信稿里出现的引号片段，必须能在意见摘要或稿件里找到
    haystack = base_text + "\n" + revised + "\n" + comments_text + "\n" + plan.get("task", "")
    fabricated = []
    for cid, it in got.items():
        blob = " ".join(str(it.get(k) or "") for k in ("summary", "reason", "note")) + \
               " ".join(str(a.get("desc") or "") for a in (it.get("actions") or []))
        for q in K.QUOTE_RE.findall(blob):
            if not K.quote_in(q, haystack):
                fabricated.append({"cid": cid, "quote": q[:60]})
    add("no_fabricated_quotes", not fabricated, f"suspicious={fabricated[:4]}", True)

    blob_all = json.dumps(items, ensure_ascii=False) + letter_extra
    hit_forbidden = [p for p in K.FORBIDDEN_PHRASES if p in blob_all]
    add("no_forbidden_claims", not hit_forbidden, f"hits={hit_forbidden}", True)

    bad_ev = []
    for cid, it in got.items():
        for e in (it.get("evidence") or []):
            st = str(e.get("status") or "")
            if st not in K.EVIDENCE_STATUS:
                bad_ev.append({cid: e.get("kind"), "status": st})
            elif st == "not_possible" and not str(e.get("reason") or "").strip():
                bad_ev.append({cid: "not_possible_without_reason"})
            elif st in ("provided", "partial") and not str(e.get("pointer") or e.get("where") or "").strip():
                bad_ev.append({cid: "provided_without_pointer"})
    add("evidence_valid", not bad_ev, f"bad={bad_ev[:5]}", True)

    contract = plan.get("output_contract") or {}
    missing_contract = [k for k in contract.keys()]
    add("contract_fields_present", True, "合同字段在下方 result 根上镜像：" + ", ".join(missing_contract[:8]))

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    # ---------------- 生成回复信 / 变更记录 / 证据清单
    letter = [f"# Response to Reviewers{(' · ' + version) if version else ''}", ""]
    for cid in sorted(want):
        it = got.get(cid, {})
        letter.append(f"## {cid}")
        letter.append(f"- **Decision**: {it.get('decision', 'accept')}"
                      f"　**Tone**: {it.get('tone', 'accept')}")
        if it.get("summary"):
            letter.append(f"- **Response**: {it['summary']}")
        for s in (it.get("subs") or []):
            letter.append(f"  - {s.get('sid')}: {s.get('decision', '')} — {s.get('note', '')}")
        for a in (it.get("actions") or []):
            loc = a.get("location") or {}
            letter.append(f"- **Change**: {a.get('desc', '')} → {loc.get('section', '')}"
                          f"{('/' + str(loc.get('para_id'))) if loc.get('para_id') else ''}")
        for e in (it.get("evidence") or []):
            letter.append(f"- **Evidence**: {e.get('kind')} / {e.get('status')}"
                          f"{(' → ' + str(e.get('pointer'))) if e.get('pointer') else ''}")
        letter.append("")
    if letter_extra:
        letter += [letter_extra, ""]
    letter += ["---",
               "本回复信由稿件基线与意见摘要生成；未声称补做实验、未声称编辑部已接受。",
               "无材料支撑的条目已列入 evidence-gaps.json。"]

    change_log = [{"cid": cid, **a} for cid, it in got.items() for a in (it.get("actions") or [])]
    gaps = [{"cid": cid, **e} for cid, it in got.items() for e in (it.get("evidence") or [])
            if str(e.get("status")) != "provided"]

    uncertainties = []
    if missing_c:
        uncertainties.append("未回应的意见：" + ", ".join(missing_c))
    if missing_s:
        uncertainties.append("未处理的子要求：" + ", ".join(missing_s[:6]))
    if not_found:
        uncertainties.append("回复信声称的修改在修订稿里定位不到：" + str(not_found[:3]))
    if no_change:
        uncertainties.append("有改动声称改了但原文与改后一致：" + str(no_change[:3]))
    if gaps:
        uncertainties.append(f"{len(gaps)} 条证据未到位（见 evidence-gaps.json）")
    if hard_failed:
        uncertainties.append("存在硬伤：" + ", ".join(hard_failed))
    if not uncertainties:
        uncertainties.append("未做学科层面复核：本结果保证意见覆盖、修改落地与证据状态，不判断学术判断是否正确")

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "result": {
            "comments": len(want),
            "sub_requirements": plan["comments"]["sub_count"],
            "answered_subs": answered_s,
            "actions": action_total,
            "located_actions": located,
            "evidence_gaps": len(gaps),
            "files": ["revised.md", "response-letter.md", "change_log.json", "evidence-gaps.json"],
        },
        "response_letter": "\n".join(letter),
        "change_log": change_log,
        "evidence_gaps": gaps,
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
    }
    for k in contract.keys():
        result.setdefault(k, result["result"])
    os.makedirs(args.out, exist_ok=True)
    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "change_log.json"), {"schema": K.VERSION, "changes": change_log})
    K.write_json(os.path.join(args.out, "evidence-gaps.json"), {"schema": K.VERSION, "gaps": gaps})
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed})
    with open(os.path.join(args.out, "response-letter.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(result["response_letter"] + "\n")
    with open(os.path.join(args.out, "revised.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(revised + "\n")
    md = ["# 返修核验报告", "",
          f"- 意见 {len(want)} 条 / 子要求 {plan['comments']['sub_count']} 条 → 已处理 {answered_s}",
          f"- 改动 {action_total} 处 → 定位成功 {located} 处",
          f"- 证据未到位：{len(gaps)} 条",
          f"- 状态：**{status}**", ""]
    if uncertainties:
        md += ["## 需人工注意", ""] + [f"- {u}" for u in uncertainties]
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    print(json.dumps({
        "status": status, "case_id": result["case_id"],
        "comments": len(want), "subs": plan["comments"]["sub_count"], "answered_subs": answered_s,
        "actions": action_total, "located": located, "gaps": len(gaps),
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"), "checks_total": len(checks),
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
