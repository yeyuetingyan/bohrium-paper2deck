#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""变异测试：把 F1（从 PDF 裁图）/ F2（figure 大图版式）改回旧行为，断言自检必须红。

为什么要有它：自检里那几条断言如果怎么改都是绿的，就只是装饰。这里把能力
**真的拿掉**（改包副本里的一行），再跑同一份自检，看它是不是当场抓住。

    python tests/mutation_f1f2.py            # 跑两个变异
    python tests/mutation_f1f2.py --keep     # 保留变异副本

退出码：0 = 两个变异都被抓住；1 = 有变异没被抓住（断言是假的）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
PY = os.environ.get("EVAL_PYTHON") or sys.executable

#: (名字, 文件, 原文, 改后, 期望红掉的断言名)
MUTATIONS = [
    ("F1_crop_from_pdf_removed",
     os.path.join("scripts", "paper_extract.py"),
     "crops = crop_from_pdf(model, path, figdir, dpi=args.dpi)",
     'crops = {"status": "disabled_by_mutation"}',
     ["extract_crops_figures_from_pdf", "figures_enter_without_figure_dir"]),
    ("F2_figure_layout_removed",
     os.path.join("scripts", "build_deck.py"),
     "            if fig_pick:",
     "            if False and fig_pick:",
     ["figure_page_is_a_real_figure_page", "figure_page_uses_figure_layout"]),
    #: 真表版式：拿掉之后表只能退回贴图（或干脆没有）
    ("T1_native_table_removed",
     os.path.join("scripts", "build_deck.py"),
     "            if tbl_pick:",
     "            if False and tbl_pick:",
     ["table_rendered_without_figure_dir", "table_is_a_native_pptx_table"]),
]


def run_selftest(root):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([PY, "-B", os.path.join(root, "tests", "selftest.py")],
                       cwd=root, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    results, ok_all = [], True
    base = tempfile.mkdtemp(prefix="p2ppt_mut_")
    try:
        for name, rel, old, new, expect_red in MUTATIONS:
            root = os.path.join(base, name)
            shutil.copytree(SKILL, root)
            target = os.path.join(root, rel)
            src = open(target, encoding="utf-8").read()
            if old not in src:
                results.append({"mutation": name, "caught": False,
                                "reason": f"anchor not found in {rel}: {old!r}"})
                ok_all = False
                continue
            open(target, "w", encoding="utf-8").write(src.replace(old, new, 1))
            rc, out = run_selftest(root)
            failed = sorted(set(re.findall(r"FAILED: (\w+)", out)))
            caught = rc != 0 and any(n in failed for n in expect_red)
            ok_all = ok_all and caught
            results.append({"mutation": name, "anchor": old[:60],
                            "selftest_rc": rc, "failed_checks": failed,
                            "expected_red": expect_red, "caught": caught})
            print("[%s] rc=%s caught=%s failed=%s"
                  % (name, rc, caught, failed[:6]))
    finally:
        if args.keep:
            print("mutants kept: %s" % base)
        else:
            shutil.rmtree(base, ignore_errors=True)

    print(json.dumps({"all_caught": ok_all, "results": results},
                     ensure_ascii=False, indent=1))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
