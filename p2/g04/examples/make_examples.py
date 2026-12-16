#!/usr/bin/env python3
"""make_examples.py -- build self-contained practice cases (inputs + expectations).

    python examples/make_examples.py --out /tmp/g04examples

The package ships no binary assets (the submission contract only accepts text),
so every example figure is *drawn here*, from the same primitives the repair
pipeline uses to measure.  Each case directory contains exactly what the real
Harbor case gives at runtime:

    case.json  task.md  capability_scope.json  font_rules.json  original.png
    expected.json            (what a correct run must end up with)

Five cases, chosen to cover the failure surface this Skill claims to handle:

    EX1 zh-typo      错字 + 一条网格线正好从文字后面穿过（考察擦除的行修复）
    EX2 bilingual    长中英双语标签，可用空间窄（考察换行/字号搜索/两行不重叠）
    EX3 en-symbols   漏掉科学符号与单位指数，英文版（考察文本逐字一致）
    EX4 tight-box    标签被两条竖线夹在中间（考察框太小时缩字号但不溢出）
    EX5 remove       阈值注释需要整体删除（考察 action=remove）
"""

from __future__ import annotations

import argparse
import json
import os
import sys

# never leave __pycache__ behind: the submission contract counts every text file,
# and a stray bytecode directory in /skills/weekly-skill is a hard pre-check failure
sys.dont_write_bytecode = True


import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

import textkit  # noqa: E402

INK = (30, 30, 30)
GRID = (208, 208, 208)
AXIS = (60, 60, 60)
BAND = (236, 242, 250)


def _font(size, text="中", family=None):
    got = textkit.pick_font(family, text)
    if not got.get("path"):
        return ImageFont.load_default()
    return ImageFont.truetype(got["path"], int(size), index=0)


def _draw_text(d, xy, text, size, color=INK, family=None, anchor="la"):
    d.text(xy, text, font=_font(size, text, family), fill=color, anchor=anchor)


def _base_canvas(w=960, h=640):
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    # plotting frame
    d.rectangle([120, 60, 900, 560], outline=AXIS, width=2)
    for i in range(1, 5):
        y = 60 + i * 100
        d.line([120, y, 900, y], fill=GRID, width=1)
        x = 120 + i * 156
        d.line([x, 60, x, 560], fill=GRID, width=1)
    for i in range(5):
        y = 60 + i * 125
        _draw_text(d, (108, y), "%d" % (i * 100), 15, AXIS, anchor="ra")
    for i in range(5):
        x = 120 + i * 195
        _draw_text(d, (x, 574), "%d" % (i * 20), 15, AXIS, anchor="ma")
    _draw_text(d, (510, 600), "Temperature T (K)", 17, AXIS, anchor="ma")
    # a rotated y-axis label
    tile = Image.new("RGBA", (220, 26), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((2, 2), "Magnetisation M (a.u.)", font=_font(16, "Magnetisation"),
                              fill=AXIS)
    tile = tile.rotate(90, expand=True)
    img.paste(tile, (70, 240), tile)
    # a data curve
    pts = [(120 + i * 78, 520 - int(60 * np.sin(i / 3.0)) - i * 42) for i in range(11)]
    d.line(pts, fill=(200, 60, 60), width=2)
    for p in pts[::2]:
        d.ellipse([p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3], fill=(200, 60, 60))
    return img, d


def case_typographic(outdir):
    """EX1: one mis-typed Chinese label sitting on a gridline."""
    img, d = _base_canvas()
    # the annotation band deliberately straddles the y=160 gridline, so erasing
    # the label must not punch a hole in that rule
    d.rectangle([600, 118, 880, 190], fill=BAND, outline=(150, 170, 200), width=1)
    d.line([600, 160, 880, 160], fill=GRID, width=1)
    _draw_text(d, (612, 150), "磁通密集 (mT)", 20)          # wrong: 密集 should be 密度
    _draw_text(d, (160, 80), "Fig. 1  Thermomagnetic response", 18, AXIS)
    img.save(os.path.join(outdir, "original.png"))
    task = """# 图稿文字修正任务

输出语言版本：**中文**。仅修正下面列出的标签，其余图形、坐标轴与图例一律保持原样。
供参考的原图文件：original.png（不要把它当标签）。

| 原文字 | 修正后文字 | 位置 |
|---|---|---|
| 磁通密集 (mT) | 磁通密度 (mT) | 右上角浅蓝注释框 |
"""
    _write_case(outdir, "EX1", "中文错字修正", task, "zh",
                {"labels": [{"old": "磁通密集 (mT)", "new": "磁通密度 (mT)", "action": "replace"}],
                 "gridline_crosses_text": True})
    return "EX1"


def case_bilingual(outdir):
    """EX2: a long bilingual label in a narrow band next to the legend."""
    img, d = _base_canvas()
    d.rectangle([250, 80, 880, 118], fill=BAND, outline=(150, 170, 200), width=1)
    _draw_text(d, (262, 88), "Critical current density Jc", 19)
    _draw_text(d, (160, 130), "(a) 临界态模型", 18, AXIS)
    img.save(os.path.join(outdir, "original.png"))
    task = """# 图稿文字修正任务

输出语言版本：**中英双语**。表格里的“修正后文字”已经给出中英对照，照抄，不要自行翻译。

| 原文字 | 修正后文字 | 位置 |
|---|---|---|
| Critical current density Jc | 临界电流密度 Jc / Critical current density Jc | 顶部浅蓝色注释条 |
"""
    _write_case(outdir, "EX2", "长标签中英双语", task, "bilingual",
                {"labels": [{"old": "Critical current density Jc",
                             "new_zh": "临界电流密度 Jc",
                             "new_en": "Critical current density Jc",
                             "action": "replace"}],
                 "expect_two_lines": True})
    return "EX2"


def case_english_symbols(outdir):
    """EX3: dropped scientific symbol + unit exponent, English output."""
    img, d = _base_canvas()
    _draw_text(d, (160, 80), "Carrier density 10 cm", 19)     # missing 18 and cm^-3
    _draw_text(d, (160, 130), "(a) Hall measurement", 17, AXIS)
    img.save(os.path.join(outdir, "original.png"))
    task = """# Figure text correction

Output language: **English**. Keep the original layout; only the label below changes.

| original | corrected | where |
|---|---|---|
| Carrier density 10 cm | Carrier density 10^18 cm^-3 | top-left annotation |
"""
    _write_case(outdir, "EX3", "English symbols", task, "en",
                {"labels": [{"old": "Carrier density 10 cm",
                             "new": "Carrier density 10^18 cm^-3",
                             "action": "replace"}],
                 "expect_latin_only": True})
    return "EX3"


def case_tight_box(outdir):
    """EX4: the label is boxed in by two vertical rules -> tiny draw box."""
    img, d = _base_canvas()
    d.rectangle([470, 200, 570, 300], fill=(255, 255, 255), outline=(120, 120, 120), width=2)
    _draw_text(d, (478, 236), "φ = 0.5", 18)
    d.rectangle([470, 200, 570, 300], outline=(120, 120, 120), width=2)
    img.save(os.path.join(outdir, "original.png"))
    task = """# 图稿文字修正任务

输出语言版本：**中文**。目标标签在图中部的小方框内，方框本身不得改动。

| 原文字 | 修正后文字 | 位置 |
|---|---|---|
| φ = 0.5 | 孔隙率 φ = 0.5 | 中部小方框 |
"""
    _write_case(outdir, "EX4", "小方框里的长标签", task, "zh",
                {"labels": [{"old": "φ = 0.5", "new": "孔隙率 φ = 0.5", "action": "replace"}],
                 "expect_shrink": True, "min_size_px": 7})
    return "EX4"


def case_remove(outdir):
    """EX5: an excluded-point annotation must be removed entirely."""
    img, d = _base_canvas()
    _draw_text(d, (620, 470), "T > 300 K (excluded)", 17, (150, 60, 60))
    _draw_text(d, (160, 80), "Fig. 3  Annealing series", 18, AXIS)
    img.save(os.path.join(outdir, "original.png"))
    task = """# 图稿文字修正任务

输出语言版本：**英文**。

需要处理两件事：

1. 删除图下方的阈值注释 `T > 300 K (excluded)`（该批数据已剔除，标注不再需要）。
   它大致位于像素矩形 [600,460,830,500] 内。
2. 其余文字与图形保持不变。
"""
    _write_case(outdir, "EX5", "阈值注释删除", task, "en",
                {"labels": [{"old": "T > 300 K (excluded)", "new": "", "action": "remove"}],
                 "expect_removal": True})
    return "EX5"


def case_big_band_label(outdir):
    """EX6: a LARGE CJK label on a coloured band, with the data curve crossing it.

    This is the shape that used to defeat the detector: the 30px label merges
    into a single wide component about two glyph-heights tall, and the red curve
    sweeping under it used to be absorbed into the same box (dark ink fused with
    curve ink).  The erase box must end up exactly on the label's own ink, the
    curve must stay intact, and the annotation below must go away completely.
    """
    img, d = _base_canvas()
    d.rectangle([380, 96, 880, 176], fill=BAND, outline=(150, 170, 200), width=2)
    d.line([380, 136, 880, 136], fill=GRID, width=1)
    _draw_text(d, (398, 116), "磁通密集 (mT)", 30)          # wrong: 密集 -> 密度
    # the curve passes UNDER the label so label ink and curve ink are adjacent
    pts = [(120 + i * 40, 300 - int(120 * np.sin(i / 5.0)) + i * 6) for i in range(20)]
    d.line(pts, fill=(200, 60, 60), width=3)
    _draw_text(d, (560, 470), "T > 300 K (excluded)", 20, (150, 60, 60))
    img.save(os.path.join(outdir, "original.png"))
    task = """# 图稿文字修正任务

输出语言版本：**中文**。仅修正下面列出的标签，其余图形、坐标轴与图例一律保持原样。
供参考的原图文件：original.png（不要把它当标签）。

| 原文字 | 修正后文字 | 位置 |
|---|---|---|
| 磁通密集 (mT) | 磁通密度 (mT) | 右上角浅蓝注释框 |

需要处理两件事：

1. 删除图下方的阈值注释 `T > 300 K (excluded)`（该批数据已剔除，标注不再需要）。
   它大致位于像素矩形 [550,460,760,500] 内。
2. 其余文字与图形保持不变。
"""
    _write_case(outdir, "EX6", "大号注释框标签与穿过的曲线", task, "zh",
                {"labels": [{"old": "磁通密集 (mT)", "new": "磁通密度 (mT)"},
                            {"old": "T > 300 K (excluded)", "new": "", "action": "remove"}],
                 "expect_removal": True,
                 "graphics_must_survive": "the red curve under the band"})
    return "EX6"


def _write_case(outdir, case_id, title, task, language, expected):
    with open(os.path.join(outdir, "task.md"), "w", encoding="utf-8") as fh:
        fh.write(task)
    case = {
        "case_id": case_id,
        "topic_id": "G04",
        "title": title,
        "task_file": "/input/task.md",
        "input_files": [
            {"path": "/input/capability_scope.json"},
            {"path": "/input/font_rules.json"},
            {"path": "/input/original.png"},
            {"path": "/input/task.md"},
        ],
        "output_contract": {
            "figure": {"type": "path", "required": True, "value": "figure.png"},
            "labels_check": {"type": "path", "required": True, "value": "labels_check.json"},
        },
        "output_root": "/app/output",
        "source_type": "synthetic example for selftest",
        "case_schema": "organizer-local-v1",
    }
    with open(os.path.join(outdir, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=1)
    scope = {
        "allowed": ["replace_given_label_text", "erase_removed_label", "rereflow_label_layout"],
        "forbidden": ["redraw_axes", "move_data_points", "translate_terms_not_given",
                      "change_language_version"],
        "language": language,
        "note": "只处理已给定文本；不自行翻译；不为缩短文字删掉科学限定语。",
    }
    with open(os.path.join(outdir, "capability_scope.json"), "w", encoding="utf-8") as fh:
        json.dump(scope, fh, ensure_ascii=False, indent=1)
    rules = {
        "font_family": "Noto Sans CJK SC",
        "min_font_size_pt": 7,
        "line_spacing": 0.18,
        "note": "figures use a sans-serif face; keep the label colour unchanged",
    }
    with open(os.path.join(outdir, "font_rules.json"), "w", encoding="utf-8") as fh:
        json.dump(rules, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(outdir, "expected.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": case_id, "language": language, **expected}, fh,
                  ensure_ascii=False, indent=1)


BUILDERS = [case_typographic, case_bilingual, case_english_symbols, case_tight_box, case_remove,
            case_big_band_label]


def build(root):
    manifest = []
    for fn in BUILDERS:
        outdir = os.path.join(root, fn.__name__.replace("case_", ""))
        os.makedirs(outdir, exist_ok=True)
        cid = fn(outdir)
        manifest.append({"case_id": cid, "dir": outdir})
    with open(os.path.join(root, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"cases": manifest}, fh, ensure_ascii=False, indent=1)
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "_examples_out"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    man = build(args.out)
    print("examples: %d cases under %s" % (len(man), args.out))
    for m in man:
        print("  %s -> %s" % (m["case_id"], m["dir"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
