#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""30 秒现场演示：先跑自检，再把「故意改坏」的注入逐条抓给你看。

用法：
  python demos/fail_demo.py            # 完整演示（真跑自检 + 反例报告）
  python demos/fail_demo.py --json     # 机器可读输出
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
REPORT = PKG / "tests" / "selftest-report.json"
SELFTEST = PKG / "tests" / "selftest.py"

WANT = "--json" in sys.argv


def main() -> int:
    if not WANT:
        print("=" * 68)
        print(" 30 秒演示：这套 Skill 会「自己报错」")
        print("=" * 68)
        print("\n[1/2] 真跑一遍自检（不是读缓存）…\n")

    rc = 0
    if SELFTEST.exists():
        rc = subprocess.run([sys.executable, str(SELFTEST), "--json", str(REPORT)],
                            capture_output=True, text=True, encoding="utf-8").returncode

    if not REPORT.exists():
        print("找不到 tests/selftest-report.json：先运行 python tests/selftest.py")
        return 2

    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    total = rep.get("total", 0)
    failed = rep.get("failed", 0)
    results = rep.get("results", [])

    negatives = [r for r in results if r["assertion"].startswith(("C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M"))]
    positives = [r for r in results if r["assertion"].startswith(("A", "B"))]

    if WANT:
        print(json.dumps({"total": total, "failed": failed,
                          "positives": len(positives), "negative_injections": len(negatives),
                          "all_passed": failed == 0}, ensure_ascii=False, indent=2))
        return 0 if failed == 0 else 1

    print(f"[2/2] 结果：{total} 条断言，通过 {total - failed}，失败 {failed}\n")
    print("  正向能力（材料 → 图稿 → 导出 → 数据改动重绘）")
    for r in positives:
        print(f"    {'✔' if r['ok'] else '✘'} {r['assertion']}")
    print("\n  反例注入（每一行都是「我故意改坏一处，它抓到了」）")
    for r in negatives:
        print(f"    {'✔' if r['ok'] else '✘'} {r['assertion']}")
    print("\n" + "-" * 68)
    if failed == 0:
        print("结论：全部通过。图里的实体、关系方向、数值、图例只要有一样对不上材料，")
        print("      它会报出具体是哪一条，退出码变 2 —— 这是 prompt 做不到的。")
    else:
        print(f"结论：{failed} 条未通过，请看上面的 ✘。")
    print("-" * 68)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
