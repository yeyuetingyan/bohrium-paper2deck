#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fixtures.py — 现造一份**合成**案例输入（模板 / 起始稿件 / 材料 / 计划 / 工单）。

为什么现造而不是随包放文件
--------------------------
提交包只收文本类文件（pptx/png/pdf 都是二进制，平台预检会整单失败）。
所以自检与演示用的模板、起始稿件、论文材料、图，全部在临时目录里**现造**。

★ 这里的一切内容都是**自检合成样例**，不是真实研究数据，也不是任何固定案例的答案。
  要证明的是"这条链能跑、每条断言会红"，不是"我们读懂了某篇论文"。

用法
----
  python tests/fixtures.py --out D:/tmp/case          # 生成一份可复跑的演示输入
  python tests/fixtures.py --out DIR --break-numbers  # 故意把数字改成取整/编造版
"""
from __future__ import annotations

import argparse
import json
import os
import sys

# ---------------------------------------------------------------- 合成材料
# 4 页正文。数字是刻意选的：有小数、有区间、有重复出现的量。
PAGES = [
    # page 1 — 问题
    "Abstract\n"
    "自检合成样例（自造材料，非真实研究数据）。\n"
    "钙钛矿太阳电池的长期稳定性是产业化瓶颈。\n"
    "本研究提出一种界面钝化策略，并在湿热条件下考察器件的衰减行为。\n"
    "研究问题：在不牺牲初始效率的前提下，能否把湿热老化后的效率保持率提上去。",

    # page 2 — 方法
    "1. Methods\n"
    "方法：在 FTO 基底上旋涂 SnO2 电子传输层，150 °C 退火 30 min。\n"
    "器件有效面积 0.09 cm2，对照组不做界面钝化。\n"
    "加速老化条件为 85 °C / 85% RH，连续 1000 h。\n"
    "每组 12 个器件，取中位数报告。",

    # page 3 — 结果（含图 1 与表 1）
    "2. Results and Discussion\n"
    "结果：钝化组（目标组）的初始光电转换效率（PCE）为 22.4%，对照组为 20.1%。\n"
    "1000 h 老化后，钝化组效率保持初始值的 91.2%，对照组仅保持 78.5%。\n"
    "图 1 给出两组效率随老化时间的演化。\n"
    "表 1 列出三组器件的关键参数。",

    # page 4 — 局限
    "3. Limitations\n"
    "局限：本工作只在 0.09 cm2 的小面积器件上验证，未考察组件尺度的均匀性。\n"
    "1000 h 的加速老化不能等价于户外 25 年寿命。\n"
    "钝化层的长期化学稳定性尚未表征。",
]


def make_paper(figdir):
    """paper.json —— 与 extract_paper.py 的输出同形（page_text / figures / tables）。"""
    return {
        "meta": {"pages": len(PAGES), "source": "synthetic-self-test", "title":
                 "自检合成样例：界面钝化与湿热稳定性"},
        "page_text": PAGES,
        "figures": [{
            "label": "Figure 1", "id": "fig1", "page": 3,
            "caption": "图 1 两组器件效率随老化时间的演化",
            "image": os.path.join(os.path.basename(figdir), "fig1.png"),
        }],
        "tables": [{
            "label": "Table 1", "id": "tab1", "page": 3,
            "caption": "表 1 三组器件关键参数",
            "rows": [["组别", "初始 PCE (%)", "1000 h 保持率 (%)"],
                     ["钝化组", "22.4", "91.2"], ["对照组", "20.1", "78.5"]],
        }],
    }


def make_figure_png(path):
    """造一张**源图**（合成柱状图）：这是"论文里的图 1"，不是页面上的装饰。

    以后页面引用它时必须整张引用、等比缩放、不许改数据 —— 检查链就核这一条。
    """
    from PIL import Image, ImageDraw
    w, h = 800, 450
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([80, 60, w - 40, h - 70], outline=(120, 120, 120))
    for i, (lab, vals) in enumerate((("passivated", [22.4, 21.1, 20.4]),
                                     ("control", [20.1, 17.8, 15.8]))):
        for j, v in enumerate(vals):
            x = 150 + j * 190 + i * 70
            bh = int(v * 12)
            d.rectangle([x, h - 70 - bh, x + 52, h - 70],
                        fill=(40, 90, 170) if i == 0 else (190, 90, 60))
            d.text((x, h - 62), "%s %.1f" % (lab[0].upper(), v), fill=(20, 20, 20))
    d.text((90, 20), "Figure 1 (synthetic self-test figure, not real data)",
           fill=(20, 20, 20))
    im.save(path)


def make_source_pdf(path, fig_png=None):
    """把合成材料写成一份 PDF（4 页），用来跑 extract_paper.py → plan_assist.py 这一段。

    自检与演示都要能"从 PDF 开始"，否则 `extract_paper.py` 这条路从来没被真跑过，
    而题面的固定案例给的正是 PDF。

    第 3 页上放一张真图 + 一行 `Figure 1 ...` 的图注：`extract_paper.py` 靠图注
    定位它上方的图块并裁图，只有真放一张图，这条"图从哪来"的链路才算真跑过。
    """
    import pymupdf
    doc = pymupdf.open()
    for i, txt in enumerate(PAGES):
        page = doc.new_page(width=595, height=842)      # A4，单位 pt
        if i == 2 and fig_png and os.path.exists(fig_png):
            lines3 = txt.splitlines()
            head = "\n".join(lines3[:2])                # 结果正文前两行放在图上方
            page.insert_textbox(pymupdf.Rect(56, 56, 539, 250), head,
                               fontsize=11, fontname="china-s", lineheight=1.5)
            page.insert_image(pymupdf.Rect(120, 270, 475, 470), filename=fig_png)
            # ★ 图注必须带 "Figure 1" 前缀（extract_paper 靠它定位并裁图）；
            #   页面正文剩下的行**一行都不能丢** —— 早先这里手写了图注块，
            #   把"1000 h 老化后…91.2%/78.5%"那一行挤掉了，
            #   于是对着这份 PDF 核数字时正确值全被判成 mismatch。
            page.insert_textbox(pymupdf.Rect(56, 480, 539, 786),
                               "Figure 1 两组器件效率随老化时间的演化\n"
                               + "\n".join(lines3[2:]),
                               fontsize=11, fontname="china-s", lineheight=1.5)
        else:
            page.insert_textbox(pymupdf.Rect(56, 56, 539, 786), txt, fontsize=11,
                                fontname="china-s", lineheight=1.5)
    doc.save(path)
    doc.close()
    return path


def make_template(path, accent="AA3311"):
    """模板：python-pptx 内置模板 + 改一个主题色（改色后血缘才可区分）。"""
    import zipfile
    from pptx import Presentation
    raw = path + ".raw.pptx"
    Presentation().save(raw)
    with zipfile.ZipFile(raw) as zin, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("ppt/theme/") and item.filename.endswith(".xml"):
                data = data.decode("utf-8").replace("4F81BD", accent).encode("utf-8")
            zout.writestr(item, data)
    try:
        os.remove(raw)
    except OSError:
        pass
    return path


def make_starting_deck(template, out_path, n_pages):
    """起始稿件：组织方给的、要在它上面改的空壳稿（页数已经定死）。"""
    from pptx import Presentation
    prs = Presentation(template)
    for i in range(n_pages):
        s = prs.slides.add_slide(prs.slide_layouts[0 if i == 0 else 1])
        for ph in s.placeholders:
            if ph.placeholder_format.idx == 0:
                ph.text_frame.text = "待替换标题 %d" % (i + 1)
            elif ph.placeholder_format.idx == 1:
                ph.text_frame.text = "（待替换）第 %d 页" % (i + 1)
    prs.save(out_path)
    return n_pages


# ---------------------------------------------------------------- 计划
def _ph(title, bullets=None, subtitle=None):
    """placeholders 映射与页面文字**同源**，否则"片子上有、计划里没有"会被自己抓到。"""
    m = {"0": title}
    if subtitle is not None:
        m["1"] = subtitle
    elif bullets:
        m["1"] = "\n".join(b if isinstance(b, str) else b["text"] for b in bullets)
    return m


def make_plan(broken_numbers=False):
    """7 页计划：cover → question → method → result → figure → limitation → closing。"""
    n = (lambda good, bad: bad) if broken_numbers else (lambda good, bad: good)

    def bullets(*items):
        return [{"text": t, "level": 0} for t in items]

    slides = [
        {"id": "s1", "role": "cover", "type": "title", "layout": "Title Slide",
         "title": "界面钝化提升钙钛矿电池湿热稳定性",
         "subtitle": "自检合成样例 · 组会汇报（4 分钟）",
         "placeholders": _ph("界面钝化提升钙钛矿电池湿热稳定性",
                             subtitle="自检合成样例 · 组会汇报（4 分钟）"),
         "notes": "开场一句话：湿热衰减是产业化瓶颈，这页之后用三页给出方法、结果与边界。",
         "evidence": [{"page": 1, "kind": "section", "label": "Abstract",
                       "quote": "钙钛矿太阳电池的长期稳定性是产业化瓶颈"}]},

        {"id": "s2", "role": "question", "type": "bullets", "layout": "Title and Content",
         "title": "研究问题",
         "claim": "湿热条件下的效率衰减是产业化的首要瓶颈",
         "bullets": bullets("钙钛矿电池长期稳定性不足，湿热环境加速衰减",
                            "目标：不牺牲初始效率，提高老化后的效率保持率"),
         "notes": "先让听众同意「这是个真问题」，再给出判据：初始效率与 1000 h 保持率两条线。",
         "evidence": [{"page": 1, "kind": "text",
                       "quote": "研究问题：在不牺牲初始效率的前提下，能否把湿热老化后的效率保持率提上去"}]},

        {"id": "s3", "role": "method", "type": "bullets", "layout": "Title and Content",
         "title": "方法：界面钝化与加速老化",
         "claim": "用 SnO2 界面钝化与 85 °C / 85% RH 加速老化做对照",
         "bullets": bullets("旋涂 SnO2 电子传输层，150 °C 退火 30 min",
                            "器件有效面积 0.09 cm2，对照组不钝化",
                            "加速老化：85 °C / 85% RH，连续 1000 h"),
         "notes": "方法压到三条就够：做什么、多大面积、怎么加速。面积这一条后面会回来找它算账。",
         "evidence": [{"page": 2, "kind": "text",
                       "quote": "加速老化条件为 85 °C / 85% RH，连续 1000 h"}]},

        {"id": "s4", "role": "result", "type": "bullets", "layout": "Title and Content",
         "title": "初始效率：钝化组 22.4%，对照组 20.1%",
         "claim": n("钝化组初始 PCE 22.4%，高于对照组 20.1%",
                    "钝化组初始 PCE 约 22%，高于对照组约两成"),
         "bullets": [{"text": n("钝化组初始 PCE 22.4%", "钝化组初始 PCE 22%"), "level": 0},
                     {"text": n("对照组初始 PCE 20.1%", "对照组初始 PCE 20%"), "level": 0}],
         "notes": "两个初始值先摆出来，并说明提升幅度是按百分点算的，不是相对提升。",
         "evidence": [{"page": 3, "kind": "text",
                       "quote": "钝化组（目标组）的初始光电转换效率（PCE）为 22.4%，对照组为 20.1%"}]},

        {"id": "s5", "role": "figure", "type": "figure", "layout": "Title and Content",
         "title": "1000 h 老化后的保持率",
         "claim": n("1000 h 老化后钝化组保持 91.2%，对照组仅 78.5%",
                    "1000 h 老化后钝化组保持约 91%，对照组约 79%"),
         "bullets": [{"text": n("钝化组：初始值的 91.2%", "钝化组：初始值的 91%"), "level": 0},
                     {"text": n("对照组：初始值的 78.5%", "对照组：初始值的 79%"), "level": 0}],
         "figure": {"path": "figures/fig1.png", "label": "Figure 1",
                    "caption": "图 1 两组器件效率随老化时间的演化",
                    "redrawn": False},
         "notes": "指着图讲：两条曲线的间距在 300 h 之后拉大，说明差异来自衰减速率而不是初始值。",
         "evidence": [{"page": 3, "kind": "figure", "label": "Figure 1",
                       "quote": "1000 h 老化后，钝化组效率保持初始值的 91.2%，对照组仅保持 78.5%"}]},

        {"id": "s6", "role": "limitation", "type": "bullets", "layout": "Title and Content",
         "title": "局限：小面积与加速条件",
         "claim": "结论只在 0.09 cm2 小面积与 1000 h 加速条件下成立",
         "bullets": bullets("只在 0.09 cm2 小面积器件上验证，未考察组件尺度均匀性",
                            "1000 h 加速老化不等价于户外 25 年寿命",
                            "钝化层长期化学稳定性尚未表征"),
         "notes": "局限必须自己先说，而且要具体到数字与条件，不要说「还有待进一步研究」。",
         "evidence": [{"page": 4, "kind": "text",
                       "quote": "1000 h 的加速老化不能等价于户外 25 年寿命"}]},

        {"id": "s7", "role": "closing", "type": "closing", "layout": "Title and Content",
         "title": "小结",
         "bullets": bullets("SnO2 界面钝化把 1000 h 保持率从 78.5% 提到 91.2%",
                            "下一步：组件尺度与更长的老化窗口"),
         "notes": "收口：一句结论、一句下一步，然后把时间交回给提问。",
         "evidence": [{"page": 3, "kind": "text",
                       "quote": "钝化组效率保持初始值的 91.2%，对照组仅保持 78.5%"}]},
    ]
    return {
        "schema": "deck-plan/v2",
        "deck": {
            "max_slides": len(slides),
            "short_title": "界面钝化 · 自检样例 2026",
            "audience": "组会（同行）",
            "minutes": 4,
            "language": "zh",
            "mainline": {
                "question": "湿热环境下钙钛矿电池效率衰减快，能否不牺牲初始效率提高保持率",
                "method": "SnO2 界面钝化 + 85 °C / 85% RH / 1000 h 加速老化对照",
                "results": "初始 PCE 22.4% vs 20.1%；1000 h 保持率 91.2% vs 78.5%",
                "limitations": "0.09 cm2 小面积、加速条件不等价户外 25 年、钝化层化学稳定性未表征",
            },
            "number_exceptions": [
                {"token": "2026", "reason": "模板页脚年份，不是研究数据"},
                {"token": "4", "slides": ["s1"],
                 "reason": "汇报时长（案例约束 minutes=4），不是研究数据"},
            ],
            "density_limit": 520,
        },
        "slides": slides,
    }


def make_case(case_id="selftest-synthetic"):
    return {
        "case_id": case_id,
        "task": "把给定材料组织成 7 页学术汇报，按模板成稿，给出页级证据映射与导出预览",
        "slide_count": 7,
        "audience": "组会（同行）",
        "minutes": 4,
        "language": "zh",
        "output_contract": ["case_id", "status", "editable_source", "export_artifact",
                            "content_map", "compliance_checks", "exceptions"],
    }


def make_workorder():
    """工单：混入一条越界页号、一条会被主动拒绝的条目。"""
    return [
        {"id": "W01", "requirement": "封面副标题写明受众与时长"},
        {"id": "W02", "requirement": "第 4 页标题改为 初始效率：钝化组 22.4%"},
        {"id": "W03", "requirement": "整册页脚统一为 界面钝化 · 自检样例 2026"},
        {"id": "W04", "requirement": "把正文字号压到 9pt 以下硬塞进模板"},
        {"id": "W05", "requirement": "第 99 页标题改为 致谢"},
    ]


def build(outdir, broken_numbers=False, accent="AA3311", n_pages=7):
    """把一整套案例输入写到 outdir，返回路径字典。"""
    outdir = os.path.abspath(outdir)
    figdir = os.path.join(outdir, "figures")
    os.makedirs(figdir, exist_ok=True)
    paths = {}
    paths["template"] = make_template(os.path.join(outdir, "template.pptx"), accent)
    paths["starting_deck"] = os.path.join(outdir, "starting-deck.pptx")
    make_starting_deck(paths["template"], paths["starting_deck"], n_pages)
    make_figure_png(os.path.join(figdir, "fig1.png"))

    paths["paper"] = os.path.join(outdir, "paper.json")
    with open(paths["paper"], "w", encoding="utf-8", newline="\n") as f:
        json.dump(make_paper(figdir), f, ensure_ascii=False, indent=1)

    # 纯文本材料：与 paper.json 同内容，用换页符分页（证明 --source 也能核）
    paths["source"] = os.path.join(outdir, "material.txt")
    with open(paths["source"], "w", encoding="utf-8", newline="\n") as f:
        f.write("\f".join(PAGES))

    paths["plan"] = os.path.join(outdir, "slot_plan.json")
    with open(paths["plan"], "w", encoding="utf-8", newline="\n") as f:
        json.dump(make_plan(broken_numbers=broken_numbers), f, ensure_ascii=False, indent=1)

    paths["case"] = os.path.join(outdir, "case.json")
    with open(paths["case"], "w", encoding="utf-8", newline="\n") as f:
        json.dump(make_case(), f, ensure_ascii=False, indent=1)

    paths["workorder"] = os.path.join(outdir, "slide-workorder.json")
    with open(paths["workorder"], "w", encoding="utf-8", newline="\n") as f:
        json.dump(make_workorder(), f, ensure_ascii=False, indent=1)
    return paths


def build_with_pdf(outdir, broken_numbers=False):
    """build() + 一份合成论文 PDF（可接着跑 extract_paper.py / plan_assist.py）。"""
    paths = build(outdir, broken_numbers=broken_numbers)
    fig = os.path.join(os.path.abspath(outdir), "figures", "fig1.png")
    paths["paper_pdf"] = make_source_pdf(os.path.join(os.path.abspath(outdir), "paper.pdf"),
                                         fig_png=fig)
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False,
                                 description="build a synthetic case fixture")
    ap.add_argument("--out", required=True)
    ap.add_argument("--break-numbers", action="store_true",
                    help="把计划里的数字改成取整/编造版（用来验证数字审计会红）")
    ap.add_argument("--paper-pdf", action="store_true",
                    help="额外写一份合成论文 PDF（可接着跑 extract_paper.py）")
    args = ap.parse_args(argv)
    paths = (build_with_pdf(args.out, broken_numbers=args.break_numbers)
             if args.paper_pdf else build(args.out, broken_numbers=args.break_numbers))
    print(json.dumps({k: os.path.relpath(v, os.path.abspath(args.out))
                      for k, v in paths.items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
