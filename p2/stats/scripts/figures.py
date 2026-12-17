#!/usr/bin/env python3
"""figures.py —— 纯标准库生成确定性 SVG 图（箱线图 / 直方图），并记录图表选择理由。

为什么不用 matplotlib：本包运行环境只保证 Python 标准库（numpy 可选、仅记录版本）；
SVG 是纯文本，既满足“提交包只收文本类文件”，也不需要额外依赖。
图形只用于展示分布与组间比较，不改变任何统计量或核验结论。
"""

from __future__ import annotations

import math
import os
import re
from xml.sax.saxutils import escape

import statkit as K

PALETTE = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#FF9DA6", "#9D755D"]
SVG_FONT = "font-family=\"Arial, 'Microsoft YaHei', sans-serif\""


def safe_name(s) -> str:
    t = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff_.-]+", "_", str(s or "x")).strip("_")
    return (t or "x")[:60]


def _quantile(sorted_xs, q):
    if not sorted_xs:
        return None
    i = min(len(sorted_xs) - 1, max(0, int(round(q * (len(sorted_xs) - 1)))))
    return sorted_xs[i]


def _nice_ticks(lo, hi, n=5):
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return [0.0, 1.0]
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / max(1, n)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1.0
    step = raw
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        if m * mag >= raw:
            step = m * mag
            break
    start = math.ceil(lo / step - 1e-12) * step
    out, x = [], start
    while x <= hi + step * 1e-9 and len(out) < 30:
        out.append(round(x, 10))
        x += step
    return out or [lo, hi]


def _fmt_tick(v) -> str:
    av = abs(v)
    if av >= 1000:
        return "%.0f" % v
    if av >= 10:
        return "%.1f" % v
    if av >= 0.01:
        return "%.3g" % v
    return "%.2e" % v


def svg_histogram(values, title, xlabel, width=640, height=400):
    """单变量直方图（SVG 文本）。"""
    vals = [v for v in (values or []) if v is not None and math.isfinite(v)]
    lo, hi = (min(vals), max(vals)) if vals else (0.0, 1.0)
    if hi <= lo:
        hi = lo + 1.0
    pad = (hi - lo) * 0.05
    lo, hi = lo - pad, hi + pad
    nbins = max(5, min(20, int(round(math.sqrt(max(1, len(vals)))) + 3)))
    bins = [0] * nbins
    for v in vals:
        j = int((v - lo) / (hi - lo) * nbins)
        j = min(nbins - 1, max(0, j))
        bins[j] += 1
    maxc = max(bins) if bins else 1
    left, right, top, bottom = 70, 20, 46, 58
    pw, ph = width - left - right, height - top - bottom
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
           % (width, height, width, height),
           '<rect width="100%" height="100%" fill="#ffffff"/>',
           '<text x="%d" y="26" font-size="16" font-weight="bold" %s>%s</text>'
           % (left, SVG_FONT, escape(str(title)))]
    # y grid + ticks
    for k in range(0, 6):
        y = top + ph - ph * k / 5.0
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e6e6e6"/>'
                   % (left, y, left + pw, y))
        out.append('<text x="%d" y="%.1f" font-size="11" text-anchor="end" %s>%d</text>'
                   % (left - 6, y + 4, SVG_FONT, int(round(maxc * k / 5.0))))
    # bars
    bw = pw / float(nbins)
    for j, c in enumerate(bins):
        if c <= 0:
            continue
        bh = ph * c / float(maxc)
        x = left + j * bw
        y = top + ph - bh
        out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="%s" opacity="0.85"/>'
                   % (x + 1, y, max(1.0, bw - 2), bh, PALETTE[0]))
    # x-axis ticks
    for t in _nice_ticks(lo, hi, 5):
        x = left + (t - lo) / (hi - lo) * pw
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#333"/>'
                   % (x, top + ph, x, top + ph + 5))
        out.append('<text x="%.1f" y="%d" font-size="11" text-anchor="middle" %s>%s</text>'
                   % (x, top + ph + 19, SVG_FONT, escape(_fmt_tick(t))))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333" stroke-width="1.2"/>'
               % (left, top + ph, left + pw, top + ph))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333" stroke-width="1.2"/>'
               % (left, top, left, top + ph))
    out.append('<text x="%d" y="%d" font-size="12" text-anchor="middle" %s>%s</text>'
               % (left + pw // 2, height - 14, SVG_FONT, escape(str(xlabel))))
    out.append('<text x="%d" y="%d" font-size="11" text-anchor="middle" %s>count</text>'
               % (18, top + ph // 2, SVG_FONT))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _group_stats(xs):
    s = sorted(xs)
    n = len(s)
    q1, med, q3 = _quantile(s, 0.25), _quantile(s, 0.5), _quantile(s, 0.75)
    iqr = (q3 - q1) if (q1 is not None and q3 is not None) else 0.0
    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = [x for x in s if lo_f <= x <= hi_f] or s
    out = [x for x in s if x < lo_f or x > hi_f]
    return {"n": n, "q1": q1, "median": med, "q3": q3, "low": min(inside), "high": max(inside),
            "outliers": out}


def svg_boxplot(groups, title, xlabel, ylabel="value", width=None, height=420):
    """按组箱线图（SVG 文本）。groups 是 [(组名, [数值...]), ...]。"""
    gs = [(str(g), [v for v in xs if v is not None and math.isfinite(v)]) for g, xs in groups]
    gs = [(g, xs) for g, xs in gs if xs]
    if not gs:
        return None
    stats = [(g, xs, _group_stats(xs)) for g, xs in gs]
    allv = [x for _, xs, _ in stats for x in xs]
    lo, hi = min(allv), max(allv)
    if hi <= lo:
        hi = lo + 1.0
    pad = (hi - lo) * 0.06
    lo, hi = lo - pad, hi + pad
    width = width or max(560, 150 + 90 * len(stats))
    left, right, top, bottom = 74, 24, 46, 72
    pw, ph = width - left - right, height - top - bottom
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
           % (width, height, width, height),
           '<rect width="100%" height="100%" fill="#ffffff"/>',
           '<text x="%d" y="26" font-size="16" font-weight="bold" %s>%s</text>'
           % (left, SVG_FONT, escape(str(title)))]
    for t in _nice_ticks(lo, hi, 5):
        y = top + ph - (t - lo) / (hi - lo) * ph
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e6e6e6"/>'
                   % (left, y, left + pw, y))
        out.append('<text x="%d" y="%.1f" font-size="11" text-anchor="end" %s>%s</text>'
                   % (left - 6, y + 4, SVG_FONT, escape(_fmt_tick(t))))
    step = pw / float(len(stats))
    bw = min(58.0, step * 0.5)
    for j, (g, xs, s) in enumerate(stats):
        cx = left + step * (j + 0.5)
        color = PALETTE[j % len(PALETTE)]
        y = lambda v: top + ph - (v - lo) / (hi - lo) * ph
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.5"/>'
                   % (cx, y(s["high"]), cx, y(s["q3"]), color))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.5"/>'
                   % (cx, y(s["low"]), cx, y(s["q1"]), color))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.5"/>'
                   % (cx - bw / 2, y(s["high"]), cx + bw / 2, y(s["high"]), color))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.5"/>'
                   % (cx - bw / 2, y(s["low"]), cx + bw / 2, y(s["low"]), color))
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.35" stroke="%s" stroke-width="1.5"/>'
                   % (cx - bw / 2, y(s["q3"]), bw, max(1.0, y(s["q1"]) - y(s["q3"])), color, color))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2.2"/>'
                   % (cx - bw / 2, y(s["median"]), cx + bw / 2, y(s["median"]), color))
        for ov in s["outliers"][:200]:
            out.append('<circle cx="%.1f" cy="%.1f" r="2.6" fill="none" stroke="%s" stroke-width="1.2"/>'
                       % (cx, y(ov), color))
        label = g if len(g) <= 16 else g[:15] + "…"
        out.append('<text x="%.1f" y="%d" font-size="11" text-anchor="middle" %s>%s</text>'
                   % (cx, top + ph + 18, SVG_FONT, escape(label)))
        out.append('<text x="%.1f" y="%d" font-size="10" text-anchor="middle" fill="#555" %s>n=%d</text>'
                   % (cx, top + ph + 33, SVG_FONT, s["n"]))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333" stroke-width="1.2"/>'
               % (left, top + ph, left + pw, top + ph))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333" stroke-width="1.2"/>'
               % (left, top, left, top + ph))
    out.append('<text x="%d" y="%d" font-size="12" text-anchor="middle" %s>%s</text>'
               % (left + pw // 2, height - 14, SVG_FONT, escape(str(xlabel))))
    out.append('<text x="16" y="%d" font-size="11" text-anchor="middle" transform="rotate(-90 16 %d)" %s>%s</text>'
               % (top + ph // 2, top + ph // 2, SVG_FONT, escape(str(ylabel))))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def build_figures(rows, gk, vk, out_dir, max_groups=12):
    """生成可得的简单 SVG 图，并给出图表选择记录（不改变任何统计量）。

    返回 dict: figures(合同字段用清单) / chart_choice / written(绝对/相对路径) / errors
    """
    figures, written, errors = [], [], []
    chart_choice = {
        "recommended": [],
        "rationale": [],
        "generated": [],
        "note": ("纯标准库确定性 SVG（箱线图 / 直方图），不含模型调用；"
                 "图表只用于展示，不改变统计量与核验结论"),
    }
    vals_all = []
    if vk:
        vals_all = [K.num(r.get(vk)) for r in rows]
        vals_all = [v for v in vals_all if v is not None]
    groups = []
    if gk and vk:
        order, seen = [], set()
        buckets = {}
        for r in rows:
            v = K.num(r.get(vk))
            if v is None:
                continue
            g = str(r.get(gk, "")).strip()
            if g not in seen:
                seen.add(g)
                order.append(g)
            buckets.setdefault(g, []).append(v)
        for g in order:
            if buckets.get(g):
                groups.append((g, buckets[g]))
    if len(groups) >= 2 and vk:
        chart_choice["recommended"].append("boxplot")
        chart_choice["rationale"].append(
            "分组比较（%s 按 %s，%d 组）：箱线图展示中位数/四分位/离群点，适合组间分布比较"
            % (vk, gk, len(groups)))
    if len(vals_all) >= 4 and vk:
        chart_choice["recommended"].append("histogram")
        chart_choice["rationale"].append(
            "单变量分布（%s，n=%d）：直方图查看偏态/多峰" % (vk, len(vals_all)))
    if not chart_choice["recommended"]:
        chart_choice["not_generated_reason"] = "没有足够的数值列/分组数据可绘图（或只做描述统计）"

    fig_dir = os.path.join(out_dir, "figures")
    try:
        if len(groups) >= 2 and vk:
            os.makedirs(fig_dir, exist_ok=True)
            # 组太多时只画前 max_groups 组，并诚实注明
            gs = groups[:max_groups]
            title = "%s by %s" % (vk, gk)
            svg = svg_boxplot(gs, title, xlabel=gk, ylabel=vk)
            if svg:
                name = "boxplot__%s__by__%s.svg" % (safe_name(vk), safe_name(gk))
                path = os.path.join(fig_dir, name)
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(svg)
                relp = "figures/" + name
                rec = {"file": relp, "type": "boxplot", "format": "svg", "title": title,
                       "caption": "%s 按 %s 分组的箱线图（中位数/四分位/1.5·IQR 须；空心圆为离群点，未删除）"
                                  % (vk, gk),
                       "groups": len(gs), "groups_truncated": len(groups) > max_groups}
                figures.append(rec)
                written.append(relp)
        if len(vals_all) >= 4 and vk:
            os.makedirs(fig_dir, exist_ok=True)
            title = "Distribution of %s" % vk
            svg = svg_histogram(vals_all, title, xlabel=vk)
            name = "histogram__%s.svg" % safe_name(vk)
            path = os.path.join(fig_dir, name)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(svg)
            relp = "figures/" + name
            rec = {"file": relp, "type": "histogram", "format": "svg", "title": title,
                   "caption": "%s 的分布直方图（n=%d）" % (vk, len(vals_all))}
            figures.append(rec)
            written.append(relp)
    except Exception as e:                                        # noqa: BLE001
        errors.append("%s: %s" % (type(e).__name__, str(e)[:160]))

    chart_choice["generated"] = figures
    if errors:
        chart_choice["errors"] = errors
    return {"figures": figures, "chart_choice": chart_choice,
            "written": written, "errors": errors}
