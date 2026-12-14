#!/usr/bin/env python3
"""tests/check_skill_md.py —— 一致性核验：SKILL.md 点名的检查名必须在代码里真的存在。

这是"写不出验证方式的断言就别写"这条铁律的自动闸门：
SKILL.md 里凡是被反引号包起来、看起来像检查名的标识符，都必须能在
viz_check.HARD（硬检查）或代码里 hard=False 的软检查里找到；
反过来，HARD 里的每条检查也必须在 SKILL.md 的判据表里被点名。

用法：python tests/check_skill_md.py [--json report.json]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import viz_check as C  # noqa: E402

CHECK_RE = re.compile(r"^[a-z][a-z0-9_]{5,}$")


def soft_names():
    src = open(os.path.join(ROOT, "scripts", "viz_check.py"), encoding="utf-8").read()
    return set(re.findall(r'"([a-z_]+)"[^)]*hard=False', src))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()
    md = open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read()

    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:400]})

    m = re.match(r"^---\n(.*?)\n---\n", md, re.S)
    add("frontmatter 存在且在最前面", bool(m),
        (m.group(1)[:120] if m else md[:80]))
    fm = m.group(1) if m else ""
    add("frontmatter 有 name", bool(re.search(r"^name:\s*\S", fm, re.M)),
        re.search(r"^name:.*$", fm, re.M).group(0) if re.search(r"^name:", fm, re.M) else "")
    desc = re.search(r"^description:\s*(.+)$", fm, re.M)
    add("frontmatter 有 description 且长度 ≥ 80 字符",
        bool(desc) and len(desc.group(1)) >= 80,
        f"len={len(desc.group(1)) if desc else 0}")
    if desc:
        triggers = ["可视化", "出图", "画图", "图注", "导出", "配色"]
        add("description 写明了触发场景（含多个触发词）",
            sum(1 for t in triggers if t in desc.group(1)) >= 4,
            f"hits={[t for t in triggers if t in desc.group(1)]}")

    hard = set(C.HARD)
    soft = soft_names()
    known = hard | soft

    # 候选一：**"检查"列**里的名字（只有表头带「检查」两字的表才是判据表；
    # 只认这一列，避免把图型名/字段名/错误码当成检查名）。
    def tables(text):
        rows, cur = [], []
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("|") and s.endswith("|"):
                cur.append([c.strip() for c in s.strip("|").split("|")])
            else:
                if cur:
                    rows.append(cur)
                cur = []
        if cur:
            rows.append(cur)
        return rows

    table_checks, seen_tables = set(), 0
    for tb in tables(md):
        if len(tb) < 3:
            continue
        header = tb[0]
        if "检查" not in header:
            continue
        seen_tables += 1
        idx = header.index("检查")
        for row in tb[2:]:
            if idx >= len(row):
                continue
            for tok in re.findall(r"`([a-z][a-z0-9_]+)`", row[idx]):
                if CHECK_RE.match(tok):
                    table_checks.add(tok)
    add("找到了判据表（表头含「检查」列）", seen_tables >= 1, f"tables={seen_tables}")
    unknown = sorted(t for t in table_checks if t not in known)
    add("判据表里点名的检查名全部在代码里存在（无凭空断言）", not unknown,
        f"unknown={unknown} n_table_checks={len(table_checks)}")

    not_documented = sorted(hard - table_checks)
    add("HARD 里的每条硬检查都在判据表里被点名过", not not_documented,
        f"missing_in_table={not_documented}")

    # 候选二：SKILL.md 里点名的**拒绝原因字符串**必须在渲染器里真的抛出来
    code_all = ""
    for fn in ("viz_prep.py", "viz_render.py", "viz_check.py", "viz_assemble.py"):
        code_all += open(os.path.join(ROOT, "scripts", fn), encoding="utf-8").read()
    reasons = sorted(t for t in set(re.findall(r"`([a-z][a-z0-9_]*_[a-z0-9_]+)`", md))
                     if t.endswith(("_x", "_bin", "_columns", "_rows", "_groups",
                                    "_failed", "_column", "_chart"))
                     and t not in known)
    missing_reason = [r for r in reasons if r not in code_all]
    add("SKILL.md 里点名的拒绝原因/错误码在代码里真的存在", not missing_reason,
        f"checked={reasons} missing={missing_reason}")

    tables = md.count("|---")
    add("SKILL.md 含判据表与失败模式表", tables >= 4 and "| 症状 | 动作 |" in md,
        f"tables={tables}")
    add("SKILL.md 写明三个状态与退出码",
        md.count("blocked") >= 2 and ("rc 2" in md or "退出码 2" in md)
        and "partial" in md and "status = ok" in md, "status section")
    add("SKILL.md 有明确的边界（不支持清单）",
        "不做" in md and "双纵轴" in md, "boundary section")

    rep = {"schema": "viz-skill-md-check/v1",
           "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
           "checks_total": len(checks),
           "failed": [c["check"] for c in checks if c["status"] == "fail"],
           "hard_checks_in_code": len(hard), "soft_checks_in_code": len(soft),
           "items": checks}
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
            f.write("\n")
    for c in checks:
        print(f"[{'PASS' if c['status'] == 'pass' else 'FAIL'}] {c['check']}"
              + (f"  —— {c['detail']}" if c["status"] == "fail" else ""))
    print(json.dumps({"passed": rep["checks_passed"], "total": rep["checks_total"],
                      "failed": rep["failed"]}))
    return 0 if not rep["failed"] else 1


if __name__ == "__main__":
    sys.exit(main())
