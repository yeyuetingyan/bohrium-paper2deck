#!/usr/bin/env python3
"""run_parse.py — 一条命令完成「解析 → 按合同作答 → 逐条核验」。

    python scripts/run_parse.py --case /input/case.json --out /app/output
    python scripts/run_parse.py --case /input/case.json --out /app/output --answers /app/work/answers.json

做三件事：

1. `parse_document.py`：把 PDF 解析成 `document.md` / `blocks.json` / `tables.json` / `parse_check.json`；
2. `answer_case.py`：逐条读 `output_contract`，结构类字段由确定性规则填（带来源页与逐字引用），
   判断类字段用 `--answers` 里的 Agent 答案；答不出来的显式写 `missing_information`；
3. 写 `result.json` + `verification.json`：合同字段按真实内容镜像到根上，逐条核验（页码 / 逐字引用 /
   数字溯源 / 表格行列值 / 缺失声明）。

退出码：`0` = `complete`/`incomplete`；`2` = `blocked`/`failed`（解析失败或缺必填答案）。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def run_step(script, args, timeout=600):
    cmd = [sys.executable, os.path.join(HERE, script)] + args
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=timeout)


def main(argv=None):
    ap = argparse.ArgumentParser(description="解析 → 作答 → 核验（一条命令）")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--pdf", default=None, help="直接指定 PDF（默认按 case.json 找）")
    ap.add_argument("--answers", default=None, help="Agent 写的 answers.json")
    ap.add_argument("--max-pages", type=int, default=60)
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    steps = {}

    parse_args = ["--case", args.case, "--out", args.out, "--max-pages", str(args.max_pages)]
    if args.pdf:
        parse_args += ["--pdf", args.pdf]
    pr = run_step("parse_document.py", parse_args)
    steps["parse"] = {"rc": pr.returncode, "stdout": pr.stdout[-1500:]}
    if pr.returncode != 0:
        summary = {"status": "failed", "reason": "parse_failed", "steps": steps,
                   "stderr": pr.stderr[-1500:]}
        print(json.dumps(summary, ensure_ascii=False))
        return 2

    ans_args = ["--case", args.case, "--work", args.out]
    answers_path = args.answers or os.path.join(args.out, "answers.json")
    if os.path.exists(answers_path):
        ans_args += ["--answers", answers_path]
    ar = run_step("answer_case.py", ans_args)
    steps["answer"] = {"rc": ar.returncode, "stdout": ar.stdout[-1500:]}

    result = load_json(os.path.join(args.out, "result.json"), {}) or {}
    verification = load_json(os.path.join(args.out, "verification.json"), {}) or {}
    checks = verification.get("checks") or verification.get("items") or []
    summary = {
        "parse_status": result.get("parse_status") or (result.get("parse") or {}).get("status"),
        "case_status": result.get("case_status"),
        "answers": len((result.get("answers") or {}).get("items") or []) if isinstance(result.get("answers"), dict) else None,
        "checks_passed": sum(1 for c in checks
                             if isinstance(c, dict)
                             and (c.get("result") or ("pass" if c.get("pass", c.get("ok")) else "fail")) == "pass"),
        "checks_total": len(checks),
        "steps": {k: v.get("rc") for k, v in steps.items()},
        "outputs": sorted(os.listdir(args.out)),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if ar.returncode == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
