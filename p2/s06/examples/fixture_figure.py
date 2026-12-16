#!/usr/bin/env python3
"""fixture_figure.py —— 自检/演示用的作图脚本（模拟「平台随案例提供的 make_figure()」）。

它只负责画图并返回 matplotlib `Figure` 对象；导出与检查全交给包内脚本。
刻意带了几个容易导出出事的元素：
  - 中文轴标目与图例（考验字体/字形）
  - µ 与 °C 这类希腊/符号字符（考验字形覆盖）
  - 三条不同线宽的线（考验线宽要求）
  - 半透明填充带（考验透明度要求）
  - 双行刻度标签（考验边缘裁切）
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

# 字体：**这里不写"回退链"**。
#
# 早先这里写死了一条 ["Noto Sans SC", "Microsoft YaHei", "SimHei", "DejaVu Sans"]
# 的回退链，结果自检永远挑得到能画中文的字体，**"缺字形"这个场景在自检里根本不会发生**
# —— 一条从不触发的检查等于没有检查。现在这里只钉一个确定的默认族：
#   想正常渲染中文，请在**要求 JSON 里**用 `font_family` 指定一个含 CJK 字形的字族
#   （导出侧会把这个字族作用到图上的全部文字）；不指定，中文就会按 DejaVu Sans
#   的实际情况渲染 —— 该缺字就缺字，报告必须如实写出来。
matplotlib.rcParams["font.family"] = ["DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False


def make_figure():
    rng = np.random.default_rng(20261214)
    x = np.linspace(0.0, 4.0, 9)
    fig, ax = plt.subplots(figsize=(3.4, 2.6))

    y1 = 1.0 + 0.35 * np.sin(x)
    y2 = 1.6 + 0.20 * np.cos(x * 1.4)
    ax.plot(x, y1, marker="o", markersize=3.2, linewidth=1.2, label="样品 A（µm）")
    ax.plot(x, y2, marker="s", markersize=3.0, linewidth=0.8, label="样品 B（µm）")
    ax.fill_between(x, y1 - 0.12, y1 + 0.12, alpha=0.25, linewidth=0.0,
                    label="A 的 ±SD")

    ax.set_xlabel("时间 t (min)")
    ax.set_ylabel("信号强度 (a.u.)")
    ax.set_title("退火温度 25 °C 下的响应")
    ax.legend(fontsize=6.0, frameon=False, loc="upper right")
    ax.tick_params(labelsize=6.5, width=0.6)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_linewidth(0.8)
    ax.grid(True, axis="y", linewidth=0.4, alpha=0.4)
    ax.text(0.02, 0.96, "n = 3 次独立实验", transform=ax.transAxes,
            fontsize=5.5, va="top")
    fig.tight_layout(pad=0.3)
    return fig


if __name__ == "__main__":  # 便于人工核对：直接跑会存一张预览图（不进提交包）
    make_figure().savefig("fixture_preview.png", dpi=150)
    print("wrote fixture_preview.png")
