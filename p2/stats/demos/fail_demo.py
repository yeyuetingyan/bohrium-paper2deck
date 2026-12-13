#!/usr/bin/env python3
"""30 秒演示：真跑一遍自检，并把"故意改坏"的那几条被抓的现场打出来。

这不是录像、不是截图 —— 每次运行都重新执行自检脚本（prep → 交付 → 核验），
再从未通过/反例类条目里挑出证据打印。所以数字永远和 tests/selftest-report.json 一致。

用法：
    python demos/fail_demo.py           # 全量
    python demos/fail_demo.py --brief   # 只打结论
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

# Windows 控制台默认 GBK，会直接打死 print（UnicodeEncodeError）。
# 这里把自身输出改成 utf-8 + replace —— 只是让演示在窄编码终端上也能跑完，不改任何结论。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                            # noqa: BLE001
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CANDIDATES = [os.path.join(ROOT, "tests", "selftest.py"), os.path.join(ROOT, "scripts", "selftest.py")]
SELFTEST = next((p for p in CANDIDATES if os.path.exists(p)), CANDIDATES[0])
REPORT = os.path.join(ROOT, os.path.dirname(os.path.relpath(SELFTEST, ROOT)), "selftest-report.json")

MUT_RE = re.compile(
    r"(mut|mutation|fake|fabricat|反例|伪造|变异|degrade|降级|caught|blocked|rc=2|cannot|"
    r"no_|_missing|missing_answer|C\d|D\d)",
    re.I,
)


def is_ok(c):
    """兼容多种报告写法。布尔字段优先 —— 有的报告里 "status" 指的是流水线状态（ok/partial），
    不是"这项检查有没有通过"。"""
    for key in ("pass", "passed", "ok"):
        if key in c and isinstance(c[key], bool):
            return c[key]
    for key in ("status", "result"):
        v = c.get(key)
        if isinstance(v, str):
            return v.lower() in ("pass", "passed", "ok", "true")
    return False


def pick(checks):
    out = []
    for c in checks:
        name = str(c.get("check") or c.get("name") or "")
        detail = str(c.get("detail") or "")
        if MUT_RE.search(name + " " + detail):
            out.append((name, is_ok(c), detail))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(SELFTEST):
        print("没有找到 tests/selftest.py —— 这个包没有可跑的自检")
        return 2

    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    print("▶ 第 1 步：真跑自检（prep → 交付 → 核验，秒级）")
    p = subprocess.run([sys.executable, SELFTEST, "--json", REPORT],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    if p.returncode == 2 and "unrecognized arguments" in (p.stderr or ""):
        # 有的自检脚本自己写报告、不接受 --json
        p = subprocess.run([sys.executable, SELFTEST],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
    tail = (p.stdout or "").strip().splitlines()
    summary = tail[-1] if tail else "{}"
    print("  " + summary)
    if p.returncode not in (0, 1):
        print("  自检异常退出，stderr 末行：" + ((p.stderr or "").strip().splitlines() or ["-"])[-1])
        return p.returncode

    if not os.path.exists(REPORT):
        print("  没生成报告文件")
        return 2
    with open(REPORT, encoding="utf-8-sig") as f:
        rep = json.load(f)

    checks = rep.get("checks")
    if not isinstance(checks, list):
        # 有的报告只给汇总数字（{"checks": 28, "passed": 28}），没有逐条明细
        n = rep.get("checks") if isinstance(rep.get("checks"), int) else rep.get("total")
        passed = rep.get("passed")
        if isinstance(n, int) and isinstance(passed, int):
            print(f"▶ 该报告只给汇总：{passed}/{n} 通过（逐条明细见 tests/selftest.py 输出）")
            return 0 if passed == n else 1
        checks = []
    muts = pick(checks)
    caught = [m for m in muts if not m[1]]
    ok_ones = [m for m in muts if m[1]]

    total_ok = rep.get("ok")
    if total_ok is None:
        total_ok = all(is_ok(c) for c in checks) if checks else True

    if args.brief:
        print("▶ 结论：" + ("全部通过" if total_ok else "有失败项"))
        print(f"  反例/降级条目 {len(muts)} 条，其中失败 {len(caught)} 条")
        return 0 if total_ok else 1

    print(f"▶ 第 2 步：反例与降级条目共 {len(muts)} 条（这些是「故意改坏」的用例）")
    for name, ok, detail in muts[:8]:
        flag = "✓ 被抓到" if ok else "✗ 漏掉"
        print(f"  {flag}  {name[:46]:<46} {detail[:90]}")
    if len(muts) > 8:
        print(f"  … 其余 {len(muts) - 8} 条见 tests/selftest-report.json")

    print("▶ 第 3 步：结论")
    if total_ok:
        print("  自检全过：正常路径通过，且每个「改坏」的用例都被对应核验项抓到了。")
    else:
        print("  有失败项：" + ", ".join(n for n, _, _ in caught))
    print("\n（想手工试：把 examples/ 里对应字段改坏，再按 README 的流程跑一遍 assemble 类脚本）")
    return 0 if total_ok else 1


if __name__ == "__main__":
    sys.exit(main())
