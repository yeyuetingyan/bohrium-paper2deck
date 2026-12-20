#!/usr/bin/env python3
"""run_case.py —— 一条命令跑完 stats_prep → auto_analyze → stats_assemble。

    python scripts/run_case.py --input /input --work /app/work --out /app/output

如果 Agent 需要手写/修改 analysis.json，仍可单独运行三步；本脚本只是把
默认的确定性流程串起来，减少 Agent 在固定三案例上漏跑步骤或手填数字的风险。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    py = sys.executable
    steps = [
        [os.path.join(here, "stats_prep.py"), "--input", args.input, "--out", args.work],
        [os.path.join(here, "auto_analyze.py"), "--work", args.work],
        [os.path.join(here, "stats_assemble.py"), "--work", args.work, "--out", args.out],
    ]
    for cmd in steps:
        p = subprocess.run([py, "-X", "utf8"] + cmd, env=env)
        if p.returncode != 0:
            return p.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
