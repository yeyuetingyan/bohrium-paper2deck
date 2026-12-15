#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_package.py — 提交包体自查（平台预检那几条，自己先跑一遍）。

查什么（每条都会红）：
  1. 文件数 ≤ 50
  2. 单文件 ≤ 500KB
  3. 总计 ≤ 2MB
  4. **纯文本**：扩展名白名单 + 真实字节里不含 NUL（防止改了扩展名的二进制）
  5. **无 `__pycache__`**、无 `.pyc`、无软链接
  6. `SKILL.md` 的 YAML frontmatter 能被 YAML 解析器解析，且有非空 `name` / `description`
  7. 根目录有 `SUBMISSION.md`，且含「好任务 / 好作品 / 好效果」三块标题
  8. 不含账号/口令/令牌类字面量（AK、sk-、ghp_、password= 等）
  9. 不含 UTF-8 BOM（有的解析器会把 BOM 当成正文）

用法：
  python tests/check_package.py            # 检查本包
  python tests/check_package.py --dir X    # 检查另一个目录
退出码 0 = 全部通过，2 = 有问题（逐条打印）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ALLOWED_EXT = {"", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv",
               ".tex", ".py", ".sh", ".js", ".html", ".css", ".svg"}
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{12,}"
                       r"|password\s*[=:]\s*\S+|api[_-]?key\s*[=:]\s*\S+)", re.IGNORECASE)
REQUIRED_HEADINGS = ("好任务", "好作品", "好效果")


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False, description="submission package self-check")
    ap.add_argument("--dir", default=None)
    ap.add_argument("--json", dest="json_out", default=None)
    args = ap.parse_args(argv)
    root = os.path.abspath(args.dir or os.path.join(os.path.dirname(
        os.path.abspath(__file__)), ".."))

    files, problems, notes = [], [], []
    for dirpath, dirnames, filenames in os.walk(root):
        for d in list(dirnames):
            if d == "__pycache__":
                problems.append("发现 __pycache__ 目录：%s"
                                % os.path.relpath(os.path.join(dirpath, d), root))
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root).replace("\\", "/")
            if os.path.islink(p):
                problems.append("软链接不允许：%s" % rel)
                continue
            size = os.path.getsize(p)
            files.append({"path": rel, "bytes": size})
            ext = os.path.splitext(fn)[1].lower()
            if ext == ".pyc":
                problems.append("发现 .pyc：%s" % rel)
            if ext not in ALLOWED_EXT:
                problems.append("扩展名不在白名单：%s" % rel)
            if size > MAX_FILE_BYTES:
                problems.append("单文件超 500KB：%s (%.1f KB)" % (rel, size / 1024))
            with open(p, "rb") as f:
                head = f.read(4096)
            if b"\x00" in head:
                problems.append("文件内含 NUL 字节（像二进制改了扩展名）：%s" % rel)
            if head.startswith(b"\xef\xbb\xbf"):
                problems.append("含 UTF-8 BOM：%s" % rel)
            try:
                text = open(p, encoding="utf-8", errors="strict").read()
            except UnicodeDecodeError:
                problems.append("不是合法 UTF-8（平台按 UTF-8 文本收）：%s" % rel)
                continue
            # 本文件自身带着检测用的**模式串**（"password=" 之类），扫自己必然自报——
            # 只跳过这一个文件，且跳过的事实写在报告里，不静默。
            if rel.endswith("tests/check_package.py"):
                notes.append("已跳过对 tests/check_package.py 自身的凭据扫描"
                             "（里面是检测模式串，不是凭据）")
                continue
            m = SECRET_RE.search(text)
            if m:
                problems.append("疑似凭据字面量：%s → %r"
                                % (rel, m.group(0)[:12] + "…"))

    total = sum(f["bytes"] for f in files)
    if len(files) > MAX_FILES:
        problems.append("文件数 %d > %d" % (len(files), MAX_FILES))
    if total > MAX_TOTAL_BYTES:
        problems.append("总体积 %.2f MB > 2MB" % (total / 1024 / 1024))

    # ---- SKILL.md frontmatter
    skill = os.path.join(root, "SKILL.md")
    front = {}
    if not os.path.exists(skill):
        problems.append("缺 SKILL.md")
    else:
        raw = open(skill, encoding="utf-8").read()
        if not raw.startswith("---"):
            problems.append("SKILL.md 没有 YAML frontmatter（首行必须是 ---）")
        else:
            end = raw.find("\n---", 3)
            block = raw[3:end] if end > 0 else ""
            try:
                import yaml
                front = yaml.safe_load(block) or {}
            except Exception as e:
                problems.append("frontmatter 不是合法 YAML：%r" % e)
                front = {}
            for k in ("name", "description"):
                if not str((front or {}).get(k) or "").strip():
                    problems.append("frontmatter 缺非空 %s" % k)
            if len(str((front or {}).get("name") or "")) > 64:
                problems.append("name 超过 64 字符（平台常见上限）")

    # ---- SUBMISSION.md 三块
    sub = os.path.join(root, "SUBMISSION.md")
    if not os.path.exists(sub):
        problems.append("根目录缺 SUBMISSION.md（文件名固定，不得放子目录）")
    else:
        txt = open(sub, encoding="utf-8").read()
        for h in REQUIRED_HEADINGS:
            if h not in txt:
                problems.append("SUBMISSION.md 缺「%s」段" % h)

    report = {
        "schema": "package-check/v1",
        "status": "pass" if not problems else "fail",
        "root": root,
        "files": len(files),
        "total_bytes": total,
        "largest": sorted(files, key=lambda x: -x["bytes"])[:3],
        "frontmatter": {k: front.get(k) for k in ("name",)},
        "notes": notes,
        "problems": problems,
    }
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: report[k] for k in ("status", "files", "total_bytes",
                                             "largest", "notes", "problems")},
                     ensure_ascii=False))
    return 0 if not problems else 2


if __name__ == "__main__":
    sys.exit(main())
