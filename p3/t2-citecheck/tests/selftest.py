#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的审查单验证核验真的会抓。

用法：python tests/selftest.py [--json report.json]
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "audit_prep.py")
ASM = os.path.join(ROOT, "scripts", "audit_assemble.py")
EX = os.path.join(ROOT, "examples")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:320]})


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def fresh():
    return tempfile.mkdtemp(prefix="audit-")


def prepare(work, input_dir=EX):
    rc, out, err = run([PREP, "--input", input_dir, "--out", work])
    p = os.path.join(work, "plan.json")
    plan = json.load(open(p, encoding="utf-8-sig")) if os.path.exists(p) else {}
    return rc, plan


def assemble(work, out):
    rc, so, se = run([ASM, "--work", work, "--out", out])
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp, encoding="utf-8-sig")) if os.path.exists(rp) else {}
    return rc, res


F0 = {
    "category": "citation_support", "severity": "major",
    "location": {"section": "摘要", "para_id": "p001"},
    "quote": "本研究证明界面钝化可将钙钛矿电池效率提升 30%[1]",
    "claim_id": "CL001",
    "citation_record": {"kind": "resolved", "ref_number": "1", "support_level": "partially_supported"},
    "detail": "引文未支持 30% 的相对提升",
    "suggestion": "把「证明」改为「提示」，并把 30% 改为引文报告的实际数值",
    "evidence": "[1] 未报告 30% 量级",
}
BASE = {
    "findings": [copy.deepcopy(F0)],
    "unresolved": [{"claim_id": "CL010", "reason": "文献表缺 [6]"}],
    "coverage": {"checked_sections": ["摘要", "方法", "结果", "讨论", "参考文献"]},
    "notes": "本报告只对给定稿件做核验，未联网核实文献真实性。",
}


def with_audit(data):
    w = fresh()
    prepare(w)
    json.dump(data, open(os.path.join(w, "audit.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return w


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ---------- A 预处理
    w = fresh()
    rc, plan = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 切成 5 节（含参考文献）", len(plan.get("manuscript", {}).get("sections", [])) == 5,
        [s["section"] for s in plan.get("manuscript", {}).get("sections", [])])
    add("A3 抽出 7 个带引用句子（参考文献表不算正文；修自 BLIND-T2-merge-2026-12-23 口径/行为问题 2）",
        len(plan.get("claims_with_citations", [])) == 7,
        len(plan.get("claims_with_citations", [])))
    add("A4 文献表解析 5 条", plan.get("bibliography", {}).get("entries") == 5,
        plan.get("bibliography"))
    add("A5 发现引而未列 [6]",
        plan["citation_resolution"]["cited_but_missing_in_bib"] == ["6"],
        plan["citation_resolution"])
    add("A6 合同字段读入", len(plan.get("output_contract", {})) == 3, plan.get("output_contract"))

    # ---------- B 正常路径
    w = with_audit(BASE)
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res.get("status") == "ok", res.get("status"))
    add("B3 十一项核验全过", all(c["status"] == "pass" for c in res.get("checks", [])),
        [c["check"] for c in res.get("checks", []) if c["status"] != "pass"])
    add("B4 产物齐全", all(os.path.exists(os.path.join(out, f)) for f in
                        ("result.json", "verification.json", "findings.md", "findings.csv",
                         "citation-audit.json", "report.md")))
    add("B5 待复核保留", len(res.get("unresolved", [])) == 1, res.get("unresolved"))
    add("B6 findings.csv 表头 + 1 行",
        len(open(os.path.join(out, "findings.csv"), encoding="utf-8").read().strip().splitlines()) == 2)

    # ---------- C 变异
    m1 = copy.deepcopy(BASE)
    m1["findings"][0]["location"] = {"section": "摘要", "para_id": "p099"}
    w1 = with_audit(m1)
    rc1, r1 = assemble(w1, os.path.join(w1, "out"))
    add("C1 定位到不存在的段 → findings_located 失败且 rc2",
        rc1 == 2 and "findings_located" in r1["failed_hard"], f"rc={rc1} hard={r1['failed_hard']}")

    m2 = copy.deepcopy(BASE)
    m2["findings"][0]["quote"] = "这句话在原文里并不存在。"
    w2 = with_audit(m2)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C2 引文对不上 → quotes_verbatim 失败",
        "quotes_verbatim" in r2["failed_hard"], r2["failed_hard"])

    m3 = copy.deepcopy(BASE)
    m3["findings"][0]["category"] = "style"
    w3 = with_audit(m3)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C3 类别越界 → categories_valid 失败",
        "categories_valid" in r3["failed_hard"], r3["failed_hard"])

    m4 = copy.deepcopy(BASE)
    m4["findings"][0]["severity"] = "critical"
    w4 = with_audit(m4)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    add("C4 严重度越界 → severities_valid 失败", "severities_valid" in r4["failed_hard"], r4["failed_hard"])

    m5 = copy.deepcopy(BASE)
    m5["findings"][0].pop("citation_record")
    w5 = with_audit(m5)
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    add("C5 引用类发现缺引用记录 → citations_valid 失败",
        "citations_valid" in r5["failed_hard"], r5["failed_hard"])

    m6 = copy.deepcopy(BASE)
    m6["findings"][0]["citation_record"]["ref_number"] = "99"
    w6 = with_audit(m6)
    rc6, r6 = assemble(w6, os.path.join(w6, "out"))
    add("C6 引用编号不在文献表 → citations_valid 失败",
        "citations_valid" in r6["failed_hard"], r6["failed_hard"])

    m7 = copy.deepcopy(BASE)
    m7["findings"][0]["suggestion"] = "建议加强论证"
    w7 = with_audit(m7)
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("C7 空泛建议 → suggestions_executable 失败",
        "suggestions_executable" in r7["failed_hard"], r7["failed_hard"])

    m8 = copy.deepcopy(BASE)
    m8["notes"] = "已联网核实全部引用，并已完成全文审查。"
    w8 = with_audit(m8)
    rc8, r8 = assemble(w8, os.path.join(w8, "out"))
    add("C8 冒称已联网核实 → no_forbidden_claims 失败",
        "no_forbidden_claims" in r8["failed_hard"], r8["failed_hard"])

    m9 = copy.deepcopy(BASE)
    m9["notes"] = "本报告未联网核实全部引用的真实性，也未声称完成全文审查。"
    w9 = with_audit(m9)
    rc9, r9 = assemble(w9, os.path.join(w9, "out"))
    add("C9 诚实否认不误报（否定语境跳过）",
        "no_forbidden_claims" not in r9.get("failed_hard", []), r9.get("failed_hard"))

    m10 = copy.deepcopy(BASE)
    m10["findings"].append({
        "category": "norms", "severity": "major",
        "location": {"section": "参考文献", "para_id": "p001"},
        "quote": "[1] Zhang et al. Interface passivation for perovskite solar cells. Nature Energy, 2023.",
        "citation_record": {"kind": "resolved", "ref_number": "1", "support_level": "no_judgement"},
        "detail": "参考文献缺 DOI", "suggestion": "补充 DOI 与卷期页码",
        "evidence": "文献表无 DOI",
    })
    w10 = with_audit(m10)
    rc10, r10 = assemble(w10, os.path.join(w10, "out"))
    add("C10 规范类问题判 major → 软伤 partial",
        r10.get("status") == "partial" and "severity_category_coherent" in r10.get("failed_soft", []),
        f"status={r10.get('status')} soft={r10.get('failed_soft')}")

    # ---------- D 降级
    empty = tempfile.mkdtemp(prefix="empty-")
    w11 = fresh()
    rc11, plan11 = prepare(w11, input_dir=empty)
    add("D1 没有稿件 → rc2 且 reason=no_manuscript",
        rc11 == 2 and plan11.get("reason") == "no_manuscript", f"rc={rc11} reason={plan11.get('reason')}")

    w12 = fresh()
    rc12, r12 = assemble(w12, os.path.join(w12, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc12 == 2 and r12.get("reason") == "no_plan", f"rc={rc12}")

    passed = sum(1 for c in checks if c["status"] == "pass")
    report = {"checks": checks, "total": len(checks), "passed": passed,
              "failed": len(checks) - passed, "ok": passed == len(checks)}
    print(json.dumps({"total": len(checks), "passed": passed, "failed": len(checks) - passed,
                      "ok": passed == len(checks)}, ensure_ascii=False))
    for c in checks:
        if c["status"] != "pass":
            print("FAIL:", c["check"], "|", c["detail"])
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
