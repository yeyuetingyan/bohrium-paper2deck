#!/usr/bin/env python3
"""viz_render.py —— 第 2 步：按 spec 真画图，并把**画出来的东西**回读成 drawn.json。

用法：
    python scripts/viz_render.py --work /app/work --out /app/output

输入：work/data.json（逐行数据）、work/plan.json（剖面/单位证据/角色）、
      可选 work/spec.json（Agent 的裁决；没有就用 plan.proposed_spec）
输出：out/figure.svg|pdf|png、out/figure_caption.md、work/drawn.json、work/render.json

两条硬立场：
1. **画的每个元素都要能回读**：柱高、误差线半长、散点坐标、直方箱计数、相关矩阵、
   每条文本的屏幕包围盒，全部从 matplotlib 的 artist 上读回来写进 drawn.json。
   核验脚本拿它和 data.json 独立复算的值对账 —— 不靠"我画的时候是这么想的"。
2. **画不出就说画不出**：字体缺字形、数据不足以聚合、类别太多，一律记 warning/blocked，
   不做"看起来还行"的兜底。
"""

from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import viz_kit as K  # noqa: E402

PALETTES = {
    # 默认分类配色：**由 scripts/palette_select.py 按判据算出来的**，不是挑好看的。
    # 判据 = 三型色觉障碍（Machado 2009）模拟后两两 ΔE76 ≥ 8 且灰度 |ΔL*| ≥ 6；
    # 实测：最小 ΔE(CVD) = 12.43、最小灰度 ΔL* = 7.07（见 work/palette.json）。
    # 顺序即优先级：单系列用第 1 色，多系列依次取。
    "cvd_gray_verified": ["#000000", "#F0E442", "#0072B2", "#661100",
                          "#F17CB0", "#882255", "#B276B2", "#cccccc"],
    "grayscale": ["#000000", "#4d4d4d", "#808080", "#b3b3b3", "#e6e6e6"],
}
DEFAULT_PALETTE = "cvd_gray_verified"
DIVERGING = "RdBu_r"

BASE_FONT = 7.2
TICK_FONT = 6.4
LEGEND_FONT = 6.4


# ------------------------------------------------------------------ 统计
def _betacf(a, b, x, itmax=200, eps=3e-14):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, itmax + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def t_cdf(t, df):
    x = df / (df + t * t)
    p = 0.5 * _betainc(df / 2.0, 0.5, x)
    return 1.0 - p if t > 0 else p


def t_crit95(df):
    """t 分布双侧 95% 的临界值（二分求解，容差 1e-7）。df→∞ 时趋近 1.95996。"""
    if df <= 0:
        return None
    lo, hi = 0.0, 400.0
    for _ in range(200):
        mid = (lo + hi) / 2
        p = t_cdf(mid, df)      # 单侧上尾 = 0.975
        if p < 0.975:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 7)


def describe(stat):
    return {
        "n": len(stat["values"]),
        "mean": stat["mean"], "median": stat["median"],
        "sd": stat["sd"], "sem": stat["sem"], "q1": stat["q1"],
        "q3": stat["q3"], "min": stat["min"], "max": stat["max"],
    }


def stat_block(vals):
    v = sorted(float(x) for x in vals)
    n = len(v)
    if n == 0:
        return None
    mean = sum(v) / n
    med = (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0)
    sd = (sum((x - mean) ** 2 for x in v) / (n - 1)) ** 0.5 if n > 1 else None
    sem = (sd / math.sqrt(n)) if sd is not None else None
    out = {"values": v, "n": n, "mean": mean, "median": med, "sd": sd,
           "sem": sem, "min": v[0], "max": v[-1]}
    for key, q in (("q1", 0.25), ("q3", 0.75)):
        if n == 1:
            out[key] = v[0]
        else:
            h = (n - 1) * q
            lo = int(math.floor(h))
            hi = min(lo + 1, n - 1)
            out[key] = v[lo] + (h - lo) * (v[hi] - v[lo])
    out["whislo"], out["whishi"] = _whiskers(v, out["q1"], out["q3"])
    return out


def _whiskers(v, q1, q3):
    """Tukey 1.5×IQR 须：取实际数据里落在栅栏内的最远点（不插值）。"""
    iqr = q3 - q1
    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = [x for x in v if lo_f <= x <= hi_f]
    if not inside:
        return v[0], v[-1]
    return inside[0], inside[-1]


def err_half(stat, kind):
    if kind == "sd":
        return stat["sd"]
    if kind == "sem":
        return stat["sem"]
    if kind == "ci95":
        tc = t_crit95(stat["n"] - 1) if stat["n"] > 1 else None
        if tc is None or stat["sem"] is None:
            return None
        return tc * stat["sem"]
    return None


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


# ------------------------------------------------------------------ 数据取用
class Frame:
    def __init__(self, data, plan):
        self.columns = data["columns"]
        self.rows = data["rows"]
        self.plan = plan
        self.idx = {c: i for i, c in enumerate(self.columns)}
        # ★ 判"能不能当这个角色"看的是**可用性**，不是声明。
        #   被救回来的序号/时间轴声明仍是 identifier（如实），
        #   但它实际有序 —— 照抄声明会让折线被误拒
        #   （`line_requires_ordered_x`），而那份数据本来就是趋势线。
        self.roles = {c["name"]: ("time" if c.get("usable_as_axis") else c["role"])
                      for c in plan["data"]["columns"]}
        self.dtypes = {c["name"]: c["dtype"] for c in plan["data"]["columns"]}

    def col(self, name):
        if name not in self.idx:
            raise KeyError(f"column_not_found:{name}")
        j = self.idx[name]
        out = []
        for r in self.rows:
            v = r[j] if j < len(r) else None
            out.append(v)
        return out

    def num(self, name):
        return [float(v) if isinstance(v, (int, float)) else _num(v) for v in self.col(name)]

    def categorical(self, name):
        return [("" if v is None else str(v).strip()) for v in self.col(name)]

    def role(self, name):
        return self.roles.get(name)


def _num(v):
    try:
        if v is None or str(v).strip() == "":
            return None
        return float(v)
    except Exception:
        return None


def complete_case(frame, cols):
    """返回 (kept_rows_index, dropped, missing_by_column)。不插补，只丢并记账。

    数值列按"能解析成数"判定，非数值列按"非空"判定 —— 分类列为空也算缺失。
    """
    kept, dropped, miss = [], 0, {c: 0 for c in cols}
    for i, r in enumerate(frame.rows):
        bad = False
        for c in cols:
            j = frame.idx[c]
            v = r[j] if j < len(r) else None
            if frame.dtypes.get(c) == "numeric":
                ok = _num(v) is not None
            else:
                ok = v is not None and str(v).strip() != ""
            if not ok:
                miss[c] = miss.get(c, 0) + 1
                bad = True
        if bad:
            dropped += 1
        else:
            kept.append(i)
    return kept, dropped, miss


def level_order(frame, col, sort_key):
    vals = frame.categorical(col)
    seen, order = set(), []
    for v in vals:
        if v not in seen:
            seen.add(v)
            order.append(v)
    return order


# ------------------------------------------------------------------ 渲染
def build_figure(frame, spec):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    exp = spec.get("export") or {}
    w = float(exp.get("width_in") or 3.4)
    h = float(exp.get("height_in") or 2.6)
    labels = spec.get("labels") or {}
    enc = spec.get("encoding") or {}
    style = spec.get("style") or {}
    chart = (spec.get("chart") or {}).get("type") or "bar"
    palette_name = style.get("palette") or DEFAULT_PALETTE
    palette = PALETTES.get(palette_name)
    palette_fallback = None
    if palette is None:
        palette = PALETTES[DEFAULT_PALETTE]
        palette_fallback = f"palette_unknown:{palette_name}→{DEFAULT_PALETTE}"
    if isinstance(style.get("palette_colors"), list) and style["palette_colors"]:
        palette = list(style["palette_colors"])
        palette_name = "explicit:palette_colors"

    fig, ax = plt.subplots(figsize=(w, h), dpi=100)
    fig.set_facecolor("white")
    # 记下**原始**画布尺寸：长标签会把画布改大，导出声明必须随之更新，
    # 而"是否调整过"要跟原始值比。
    canvas_original_in = [float(w), float(h)]
    # 布局引擎必须在**回读几何之前**就定下来：否则记录的包围盒是旧布局的，
    # 核验看到的是一个不存在的版式（本包真踩过：图注 y=-3 px 被判出界）。
    fig.set_layout_engine("constrained")
    if palette_fallback:
        drawn_palette_fallback = palette_fallback
    else:
        drawn_palette_fallback = None
    drawn = {"chart_type": chart, "groups": {}, "warnings": [],
             "canvas_original_in": canvas_original_in,
             "palette_name": palette_name, "palette": list(palette),
             "palette_fallback": drawn_palette_fallback}
    if drawn_palette_fallback:
        drawn["warnings"].append(drawn_palette_fallback)

    # ---- 取列与完整案例
    xcol = (enc.get("x") or {}).get("column")
    ycol = (enc.get("y") or {}).get("column")
    gcol = (enc.get("group") or {}).get("column") if enc.get("group") else None
    need = [c for c in (xcol, ycol) if c]
    if chart == "heatmap":
        cols = enc.get("columns") or []
        kept, dropped, miss = complete_case(frame, cols)
        drawn["dropped_rows"] = {"count": dropped, "policy": "pairwise_complete",
                                 "missing_by_column": {k: v for k, v in miss.items()}}
    else:
        kept, dropped, miss = complete_case(frame, need)
        drawn["dropped_rows"] = {"count": dropped,
                                 "policy": (enc.get("dropped_rows") or {}).get(
                                     "policy", "complete_case"),
                                 "missing_by_column": {k: v for k, v in miss.items()}}
    if not kept:
        raise RuntimeError("no_complete_rows")

    err = (enc.get("errorbar") or {}).get("kind", "none")
    agg = (enc.get("y") or {}).get("aggregate") or "mean"
    sort = enc.get("sort") or "none"
    sig = (spec.get("annotation") or {}).get("significance") or []

    # 画之前先拒掉"画不出正确东西"的配置（不静默改图型）
    if chart == "line":
        xrole = frame.role(xcol)
        if xrole not in ("time", "ordinal", "numeric") and \
                not (enc.get("x") or {}).get("level_order"):
            raise RuntimeError(
                f"line_requires_ordered_x:{xcol}:role={xrole}"
                "（无序分类列画折线会凭空造出相邻关系；改用 bar/box，"
                "或在 spec.encoding.x.level_order 里给出真实顺序）")
    if chart == "bar" and frame.role(xcol) == "numeric" and \
            not (enc.get("x") or {}).get("bin"):
        raise RuntimeError(
            f"bar_on_continuous_x_needs_bin:{xcol}"
            "（连续 x 画柱必须先声明分箱，否则 45 根柱子的宽度是构造出来的）")

    # ---- 各图型
    if chart in ("bar", "box", "violin"):
        bincfg = (enc.get("x") or {}).get("bin")
        if bincfg:
            levels, xvals, bin_info = bin_labels(frame, xcol, bincfg)
            drawn["bins"] = bin_info
        else:
            levels = level_order(frame, xcol, sort)
            xvals = frame.categorical(xcol)
        groups = ([g for g in level_order(frame, gcol, "none")] if gcol else [None])
        yvals = frame.num(ycol)
        gvals = frame.categorical(gcol) if gcol else [None] * len(frame.rows)
        stats = {}
        for lv in levels:
            for g in groups:
                vals = [yvals[i] for i in kept if xvals[i] == lv and gvals[i] == g]
                st = stat_block(vals)
                if st is None:
                    drawn["warnings"].append(f"empty_group:{lv}/{g}")
                    continue
                stats[(lv, g)] = st
        if not stats:
            raise RuntimeError("no_aggregatable_groups")
        # ★ box / violin 不支持分组。
        #   旧实现是**静默把每组并成一个池**（下面 `stats.get((lv, None)) or next(
        #   ...)` 那两处）——于是画出来的箱线图与"按组分开"的读法不符，
        #   统计量系统性偏低，而且**一条 warning 都不写**。
        #   盲验把这条列为"重要"：产物说了代码支持不了的结论。
        #   现在：分组时按组分别画（箱线图并排），真做不了就明说。
        if chart in ("box", "violin") and gcol and len(groups) > 1:
            drawn["warnings"].append(
                "grouped_box_violin:box/violin 不适合作分组比较；"
                "已按组**分别**绘制并排箱体，不合并为单一池（合并会系统性改变统计量）")
        color = {g: palette[i % len(palette)] for i, g in enumerate(groups)}
        drawn["groups"] = {("" if g is None else g): color[g] for g in groups}
        drawn["levels"] = levels
        drawn["series_style"] = {"marker": "none", "linestyle": "none",
                                 "hatch": ["", "///", "...", "xx"]}

        if chart == "bar":
            n_g = len(groups)
            width = 0.8 / max(1, n_g)
            bars, errs, xs_all = [], [], []
            for gi, g in enumerate(groups):
                xs, means, halves, ns = [], [], [], []
                for li, lv in enumerate(levels):
                    st = stats.get((lv, g))
                    base = li - (n_g - 1) * width / 2 + gi * width
                    if st is None:
                        continue
                    hh = err_half(st, err) if err != "none" else None
                    xs.append(base)
                    means.append(st["mean"])
                    halves.append(hh)
                    ns.append(st["n"])
                    bars.append({"level": lv, "group": "" if g is None else g,
                                 "x": round(base, 6), "height": st["mean"],
                                 "base": 0.0, "width": round(width, 6),
                                 "n": st["n"], "color": color[g]})
                ax.bar(xs, means, width=width * 0.92, color=color[g],
                       edgecolor="black", linewidth=0.4, zorder=3,
                       label=("" if g is None else str(g)))
                if err != "none" and any(h is not None for h in halves):
                    eb = ax.errorbar(xs, means, yerr=[h or 0 for h in halves],
                                     fmt="none", ecolor="black", elinewidth=0.7,
                                     capsize=2.0, capthick=0.7, zorder=4)
                    seg = _error_segments(eb)
                    for s, lv, mean in zip(seg, [b["level"] for b in bars[-len(xs):]],
                                           means):
                        errs.append({"level": lv, "group": "" if g is None else g,
                                     "center": s["center"],
                                     "half": s["half"], "low": s["low"], "high": s["high"]})
                xs_all += xs
            centered = len(groups) == 1
            ax.set_xticks(range(len(levels)))
            _lv = [str(lv) for lv in levels]
            ax.set_xticklabels(_lv, rotation=_rotate_deg(_lv, len(_lv)),
                               ha=("right" if _rotate_deg(_lv, len(_lv)) else "center"))
            # ★ 倾斜只在**腾得出下边距**时才有意义，所以图必须一起加高。
            #   中文长标签在 60° 下虽然不再互相压，却会整排从画布下边伸出去被裁掉。
            #   固定 4.6 in 的高度不够长标签用 —— 按标签最长字数加高。
            #   同时**加宽**：14 个 17 字的类别名在 ~6 in 宽下，即使 60° 每格也放不下
            #   （一格只有 ~0.45 in，60° 的标签高度需要 ~1.7 in），加宽到能容下。
            _longest = max(len(s) for s in _lv) if _lv else 0
            if _longest > 8:
                cur_w, cur_h = fig.get_size_inches()
                _ang = math.radians(max(1.0, _rotate_deg(_lv, len(_lv))))
                # 一格需要的水平空间（in）：标签投影宽度 + 间距
                per_cat = 0.105 * _longest * abs(math.cos(_ang)) + 0.055
                want_w = max(cur_w, 1.35 + per_cat * max(1, len(_lv)))
                want_w = min(want_w, 24.0)
                need_h = min(3.6, 0.115 * _longest * abs(math.sin(_ang)) + 0.55)
                fig.set_size_inches(want_w, max(cur_h, 4.6 + need_h))
            drawn["bars"] = bars
            drawn["errorbars"] = errs
            tb = (enc.get("y") or {}).get("truncate_baseline")
            if isinstance(tb, dict) and tb.get("from") is not None:
                ax.set_ylim(bottom=float(tb["from"]))
                drawn["baseline"] = {"y0": float(tb["from"]), "truncated": True,
                                     "declared_reason": tb.get("reason") or None}
            else:
                drawn["baseline"] = {"y0": 0.0, "truncated": False}
            if not err == "none":
                drawn["errorbar_spec"] = {"kind": err,
                                          "t_crit_used": (t_crit95(min(
                                              s["n"] for s in stats.values()) - 1)
                                              if err == "ci95" else None)}
        elif chart in ("box", "violin"):
            grouped = bool(gcol) and len(groups) > 1
            # ★ 分组时按 (level, group) **分别**取统计量并排画，绝不合并成池。
            #   合并会系统性改变统计量（盲验实测画出来的图偏低），
            #   而旧实现连一条 warning 都不写。
            if grouped:
                combos = [(lv, g) for lv in levels for g in groups if (lv, g) in stats]
                slot = {c: i for i, c in enumerate(combos)}
                positions = [slot[c] for c in combos]
                tick_pos = [sum(slot[(lv, g)] for g in groups if (lv, g) in stats)
                            / max(1, len([g for g in groups if (lv, g) in stats]))
                            for lv in levels if any((lv, g) in stats for g in groups)]
                tick_lab = [str(lv) for lv in levels
                            if any((lv, g) in stats for g in groups)]
            else:
                combos = [(lv, None) for lv in levels if (lv, None) in stats]
                positions = list(range(len(combos)))
                tick_pos = positions
                tick_lab = [str(lv) for lv, _ in combos]

            if chart == "box":
                stats_in = []
                for (lv, g) in combos:
                    st = stats[(lv, g)]
                    stats_in.append({"label": (str(lv) if g is None else f"{lv} · {g}"),
                                     "n": st["n"], "med": st["median"],
                                     "q1": st["q1"], "q3": st["q3"],
                                     "whislo": st["whislo"], "whishi": st["whishi"],
                                     "fliers": [x for x in st["values"]
                                                if x < st["whislo"] or x > st["whishi"]]})
                width = (0.7 / max(1, len(groups))) if grouped else 0.6
                ax.bxp(stats_in, positions=positions, widths=width, showfliers=True,
                       boxprops={"linewidth": 0.7, "color": "black"},
                       medianprops={"linewidth": 1.1, "color": "black"},
                       whiskerprops={"linewidth": 0.7},
                       capprops={"linewidth": 0.7},
                       flierprops={"markersize": 2.2, "marker": "o",
                                   "markerfacecolor": "none",
                                   "markeredgecolor": "black",
                                   "markeredgewidth": 0.5})
                ax.set_xticks(tick_pos)
                ax.set_xticklabels(tick_lab,
                                   rotation=_rotate_deg(tick_lab, len(tick_lab)),
                                   ha=("right" if _rotate_deg(tick_lab, len(tick_lab)) else "center"))
                drawn["boxes"] = stats_in
                drawn["box_positions"] = [[float(p), str(s["label"])]
                                          for p, s in zip(positions, stats_in)]
                drawn["stat_method"] = "quartiles=linear(percentile);whisker=tukey1.5IQR->data"
            else:
                data = [stats[(lv, g)]["values"] for (lv, g) in combos]
                vp = ax.violinplot(data, positions=positions,
                                   showmedians=True, widths=(0.7 if not grouped else 0.6))
                for body, (lv, g) in zip(vp["bodies"], combos):
                    body.set_facecolor(color.get(g, palette[0]))
                    body.set_alpha(0.45)
                    body.set_edgecolor("black")
                    body.set_linewidth(0.4)
                vp["cmedians"].set_color("black")
                vp["cmedians"].set_linewidth(1.1)
                ax.set_xticks(tick_pos)
                ax.set_xticklabels(tick_lab,
                                   rotation=(35 if _needs_rotation(levels) else 0),
                                   ha=("right" if _needs_rotation(levels) else "center"))
                ext = []
                for (lv, g), body in zip(combos, vp["bodies"]):
                    verts = body.get_paths()[0].vertices
                    st = stats[(lv, g)]
                    ext.append({"level": lv, "group": ("" if g is None else str(g)),
                                "n": st["n"],
                                "y_min_path": float(min(vv[1] for vv in verts)),
                                "y_max_path": float(max(vv[1] for vv in verts)),
                                "median": st["median"]})
                drawn["violins"] = ext
                drawn["stat_method"] = "violin=matplotlib.violinplot(gaussian_kde,默认带宽)"
        if gcol:
            ax.legend(frameon=False, fontsize=LEGEND_FONT, ncol=min(len(groups), 3),
                      loc="upper center", bbox_to_anchor=(0.5, 1.13),
                      handlelength=1.2, columnspacing=1.0, handletextpad=0.5)
        if chart == "box":
            # 分组箱线图用**系列颜色**（每组一色），不分组才是纯黑线条。
            # 旧实现无条件覆盖成 `{"(box-lines)": "#000000"}` —— 分组时
            # 探针表里只剩黑色，`series_colors_present` 与配色核对也就对空了。
            drawn["groups"] = (dict(color) if (gcol and len(groups) > 1)
                               else {"(box-lines)": "#000000"})
        elif chart == "violin":
            drawn["groups"] = (dict(color) if (gcol and len(groups) > 1)
                               else {"(violin-bodies)": palette[0]})

    elif chart == "hist":
        vals = [frame.num(xcol)[i] for i in kept]
        bins = int(((enc.get("x") or {}).get("bin") or {}).get("bins") or 20)
        counts, edges, _patches = ax.hist(vals, bins=bins, color=palette[0],
                                          edgecolor="black", linewidth=0.4, zorder=3)
        drawn["hist"] = {"counts": [float(c) for c in counts],
                         "edges": [float(e) for e in edges],
                         "bins": bins, "bin_rule": "numpy.histogram 等宽箱，箱数由 spec 指定"}
        drawn["groups"] = {"(hist-bars)": palette[0]}
        ax.set_xlabel(labels.get("xlabel") or xcol, fontsize=BASE_FONT)
        ax.set_ylabel(labels.get("ylabel") or "Count", fontsize=BASE_FONT)
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))

    elif chart == "line":
        xv = frame.num(xcol)
        yv = frame.num(ycol)
        order = sorted(kept, key=lambda i: xv[i])
        series = ([g for g in level_order(frame, gcol, "none")] if gcol else [None])
        gvals = frame.categorical(gcol) if gcol else [None] * len(frame.rows)
        drawn["lines"] = []
        for gi, g in enumerate(series):
            idx = [i for i in order if gvals[i] == g]
            if not idx:
                continue
            c = palette[gi % len(palette)]
            ax.plot([xv[i] for i in idx], [yv[i] for i in idx], color=c,
                    linewidth=1.1, marker="o", markersize=2.4,
                    markeredgecolor="black", markeredgewidth=0.3,
                    label=("" if g is None else str(g)), zorder=3)
            drawn["lines"].append({"group": "" if g is None else str(g),
                                   "x": [round(xv[i], 9) for i in idx],
                                   "y": [round(yv[i], 9) for i in idx],
                                   "color": c})
            drawn["groups"][("" if g is None else g)] = c
        drawn["x_sorted"] = True
        ax.set_xlabel(labels.get("xlabel") or xcol, fontsize=BASE_FONT)
        ax.set_ylabel(labels.get("ylabel") or ycol, fontsize=BASE_FONT)
        if gcol:
            ax.legend(frameon=False, fontsize=LEGEND_FONT, ncol=min(len(series), 3),
                      handlelength=1.6, columnspacing=1.0)

    elif chart == "scatter":
        xv = frame.num(xcol)
        yv = frame.num(ycol)
        series = ([g for g in level_order(frame, gcol, "none")] if gcol else [None])
        gvals = frame.categorical(gcol) if gcol else [None] * len(frame.rows)
        drawn["points"] = []
        for gi, g in enumerate(series):
            idx = [i for i in kept if gvals[i] == g]
            if not idx:
                continue
            c = palette[gi % len(palette)]
            # ★ `alpha=1.0`，不是 0.9。半透明散点会被抗锯齿/合成改色：
            #   未重叠的点在 0.9 下合成出的**不是**系列色 —— 盲验实测
            #   `#000000` 的点被合成成 `(26,26,26)`，于是硬检查
            #   `series_colors_present` 按 RGB 容差 30 去数 `#000000` 得到 0 个，
            #   判 blocked。更要命的是它**环境耦合**：同机同数据，只因点数不同
            #   就翻转（n=6/12/24/60 全 blocked，n=200 pass）。
            #   一个依赖抗锯齿行为的像素计数不该能单独判死。
            ax.scatter([xv[i] for i in idx], [yv[i] for i in idx], s=9, c=c,
                       edgecolors="black", linewidths=0.25, alpha=1.0,
                       label=("" if g is None else str(g)), zorder=3)
            drawn["points"].append({"group": "" if g is None else str(g),
                                    "n": len(idx),
                                    "x": [round(xv[i], 9) for i in idx],
                                    "y": [round(yv[i], 9) for i in idx],
                                    "color": c})
            drawn["groups"][("" if g is None else g)] = c
        ax.set_xlabel(labels.get("xlabel") or xcol, fontsize=BASE_FONT)
        ax.set_ylabel(labels.get("ylabel") or ycol, fontsize=BASE_FONT)
        if gcol:
            ax.legend(frameon=False, fontsize=LEGEND_FONT, ncol=min(len(series), 3),
                      handlelength=0.9, handletextpad=0.4, columnspacing=0.8)

    elif chart == "heatmap":
        cols = enc.get("columns") or []
        if len(cols) < 2:
            raise RuntimeError("heatmap_needs_2plus_columns")
        mat = [[None] * len(cols) for _ in cols]
        per_col = {c: frame.num(c) for c in cols}
        for i, a in enumerate(cols):
            for j, b in enumerate(cols):
                if i == j:
                    mat[i][j] = 1.0
                    continue
                xs, ys = [], []
                for k in range(len(frame.rows)):
                    va, vb = per_col[a][k], per_col[b][k]
                    if va is None or vb is None:
                        continue
                    xs.append(va)
                    ys.append(vb)
                r = pearson(xs, ys)
                mat[i][j] = r
        defined = [v for row in mat for v in row if v is not None]
        if not defined:
            raise RuntimeError("heatmap_all_pairs_undefined")
        vmax = max(1e-9, max(abs(v) for v in defined))
        mat_draw = [[(float("nan") if v is None else v) for v in row] for row in mat]
        im = ax.imshow(mat_draw, cmap=DIVERGING, vmin=-vmax, vmax=vmax, aspect="auto")
        ax.set_xticks(range(len(cols)))
        ax.set_yticks(range(len(cols)))
        short = [_shorten(c) for c in cols]
        rot = 40 if _needs_rotation(short) else 0
        ax.set_xticklabels(short, rotation=rot, ha=("right" if rot else "center"),
                           fontsize=TICK_FONT)
        ax.set_yticklabels(short, fontsize=TICK_FONT)
        cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
        cb.ax.tick_params(labelsize=TICK_FONT - 0.4, length=2, width=0.4)
        cb.set_label("Pearson r", fontsize=BASE_FONT - 0.6)
        _cm = plt.get_cmap(DIVERGING)

        def _norm(v):
            return (v + vmax) / (2 * vmax)
        dv = [v for v in defined if v is not None]
        drawn["heatmap"] = {"columns": cols, "matrix": mat,
                           "vmin": -vmax, "vmax": vmax, "cmap": DIVERGING,
                           "method": "pairwise_complete_pearson",
                           "data_min": min(dv), "data_max": max(dv),
                           "endpoint_colors": [_to_hex(_cm(_norm(min(dv)))),
                                               _to_hex(_cm(_norm(max(dv))))],
                           "endpoint_note": "探针色取的是**数据极值**在色标上对应的颜色，"
                                            "不是色标两端（数据可能没用到整个色标范围）",
                           "undefined_pairs": sum(1 for row in mat for v in row
                                                  if v is None)}
    else:
        raise RuntimeError(f"unsupported_chart:{chart}")

    # ---- 轴与标注
    if chart in ("bar", "box", "violin", "line", "scatter"):
        ax.set_xlabel(labels.get("xlabel") or "", fontsize=BASE_FONT, labelpad=2)
        ax.set_ylabel(labels.get("ylabel") or "", fontsize=BASE_FONT, labelpad=2)
        sx, sy = enc.get("scale_x") or "linear", enc.get("scale_y") or "linear"
        if sy == "log":
            ax.set_yscale("log")
        if sx == "log":
            ax.set_xscale("log")
        drawn["scales"] = {"x": sx, "y": sy}
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_linewidth(0.6)
        if (style.get("grid") or "") in ("y", "both"):
            ax.grid(True, axis="y", color="black", alpha=0.12, linewidth=0.4, zorder=0)
            ax.set_axisbelow(True)
        ax.tick_params(labelsize=TICK_FONT, width=0.5, length=2.2)
        if (labels.get("title") or "").strip():
            ax.set_title(labels["title"], fontsize=BASE_FONT + 0.6, pad=4)

    # ---- 显著性标记（只在 spec 明确给了检验名与 p 时才画）
    drawn["significance"] = []
    if sig:
        drawn["significance"] = sig
        drawn["warnings"].append(
            "significance_p_provided_by_agent: p 值取自 spec，本包未复算该检验")

    # ---- 文本包围盒回读
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ids = {}
    if len(fig.axes) > 1:
        cax = fig.axes[1]
        ids["cb_tick"] = {id(t) for t in cax.get_yticklabels()}
    drawn["figure_px"] = [float(fig.get_figwidth() * fig.dpi),
                          float(fig.get_figheight() * fig.dpi)]
    drawn["axes_px"] = [float(v) for v in ax.get_window_extent(renderer).bounds]
    texts = []
    import matplotlib.text as mtext
    # 只收集**当前真的画出来**的文本：轴标 / 当前刻度的标签 / 图例 / 显式注释 / 色标。
    # 不能用 fig.findobj(Text) 一把抓 —— matplotlib 会留下旧的刻度 Text（可见但已在轴外），
    # 那样核验会对着一个不存在的版式判出界（本包真踩过）。
    cand = []
    if isinstance(ax.xaxis.label, mtext.Text):
        cand.append((ax.xaxis.label, "xlabel"))
    if isinstance(ax.yaxis.label, mtext.Text):
        cand.append((ax.yaxis.label, "ylabel"))
    if ax.title is not None:
        cand.append((ax.title, "title"))
    lo_x, hi_x = ax.get_xlim()
    lo_y, hi_y = ax.get_ylim()
    for tick in ax.xaxis.get_major_ticks():
        loc = tick.get_loc()
        if lo_x - 1e-9 <= loc <= hi_x + 1e-9:
            cand.append((tick.label1, "tick_x"))
    for tick in ax.yaxis.get_major_ticks():
        loc = tick.get_loc()
        if lo_y - 1e-9 <= loc <= hi_y + 1e-9:
            cand.append((tick.label1, "tick_y"))
    leg0 = ax.get_legend()
    if leg0 is not None:
        for t in leg0.get_texts():
            cand.append((t, "legend"))
    for t in getattr(ax, "texts", []):
        cand.append((t, "annotation"))
    for extra in fig.axes[1:]:
        for t in extra.get_yticklabels():
            cand.append((t, "cb_tick"))
        for t in extra.get_xticklabels():
            cand.append((t, "cb_tick"))
        if extra.yaxis.label is not None:
            cand.append((extra.yaxis.label, "cb_label"))
        if extra.xaxis.label is not None:
            cand.append((extra.xaxis.label, "cb_label"))
    for t, role in cand:
        if not t.get_visible():
            continue
        s = t.get_text()
        if not str(s).strip():
            continue
        try:
            bb = t.get_window_extent(renderer)
            # ★ 归一化到"逻辑 100 dpi 坐标"再存。
            #   `get_window_extent` 给的是**当前画布 dpi** 下的显示坐标，
            #   而画布是以 `dpi=100` 建的（见上面 `plt.subplots(..., dpi=100)`），
            #   导出 PNG 时又用 `dpi=300` 另存 —— 那份 PNG 的像素数也是 300 dpi 的。
            #   于是核验侧拿 100 dpi 的 bbox 去比 300 dpi 的像素画布：
            #   340×260 的框 vs 1020×780 的画布，**永远判不出界**。
            #   盲验实测：14 个长中文类别名的 x 轴标签整排偏出画布被裁掉，
            #   这条检查却判 pass。统一到 100 dpi 逻辑坐标后，
            #   两侧的 `figure_px` 也就自然同尺度了。
            sc = 100.0 / float(fig.dpi or 100)
            box = [float(bb.x0) * sc, float(bb.y0) * sc,
                   float(bb.x1) * sc, float(bb.y1) * sc]
        except Exception:
            box = None
        if box and (box[2] - box[0] <= 1.0 and box[3] - box[1] <= 1.0):
            continue
        texts.append({"text": str(s)[:160], "fontsize": float(t.get_fontsize()),
                      "fontname": str(t.get_fontname()), "bbox_px": box,
                      "role": role, "rotation": float(t.get_rotation())})
    drawn["texts"] = texts
    drawn["xlim"] = [float(ax.get_xlim()[0]), float(ax.get_xlim()[1])]
    drawn["ylim"] = [float(ax.get_ylim()[0]), float(ax.get_ylim()[1])]
    drawn["font"] = {"family": None}
    return fig, ax, drawn


def _error_segments(eb):
    """从 ErrorbarContainer 里读出每根误差线的 (center, low, high, half)。"""
    out = []
    try:
        lc = eb[2][0]
        for seg in lc.get_segments():
            (x0, y0), (x1, y1) = seg[0], seg[1]
            low, high = min(y0, y1), max(y0, y1)
            out.append({"x": float(x0), "low": float(low), "high": float(high),
                        "center": float((low + high) / 2.0),
                        "half": float((high - low) / 2.0)})
    except Exception:
        pass
    return out


def _role_of(t, ax, ids=None):
    """给每条文本贴角色标签（用 id 集合比对，避免 Text.__eq__ 的坑）。"""
    ids = ids or {}
    if t is ax.xaxis.label:
        return "xlabel"
    if t is ax.yaxis.label:
        return "ylabel"
    if ax.title is not None and t is ax.title:
        return "title"
    i = id(t)
    if i in ids.get("tick_x", set()):
        return "tick_x"
    if i in ids.get("tick_y", set()):
        return "tick_y"
    if i in ids.get("legend", set()):
        return "legend"
    if i in ids.get("cb_tick", set()):
        return "cb_tick"
    if i in ids.get("cb_label", set()):
        return "cb_label"
    return "other"


def _needs_rotation(labels):
    if not labels:
        return False
    longest = max(len(str(l)) for l in labels)
    return longest > 8 or len(labels) > 6


def _rotate_deg(labels, n_labels, tick_span_in=None):
    """按"标签到底有多长"算倾斜角，而不是一律 35°。

    ★ 35° 是为"8~14 字"那档挑的经验值。标签更长时它不够：
      盲验实测 14 个长中文类别名（15 字）在 35° 下相邻标签**互相压住**，
      53 对文本重叠（最重 88%），`no_label_overlap` 判硬负。
      而"把标签截断"不是好答案 —— 科研图里类别名往往就是结论的一部分。

    长度分档（配合 `ha="right"`，标签朝左下伸出）：
      ≤8 字   → 0°（横排）
      ≤12 字  → 30°
      ≤16 字  → 45°
      更长    → 60°
    再按**标签数量**往上顶：刻度越密，需要越陡。
    """
    if not labels:
        return 0
    longest = max(len(str(l)) for l in labels)
    if longest <= 8 and n_labels <= 6:
        return 0
    if longest <= 8:
        base = 20
    elif longest <= 12:
        base = 30
    elif longest <= 16:
        base = 45
    else:
        base = 60
    if n_labels > 10:
        base = max(base, 55)
    if n_labels > 16:
        base = max(base, 65)
    return base


def _shorten(s, n=14):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def bin_labels(frame, xcol, bincfg):
    """连续 x 等宽分箱。返回 (箱标签顺序, 每行的箱标签, 箱边界信息)。

    纯函数：不改 frame 的任何状态，避免"两处都能产出同一个结果"。
    """
    xs = frame.num(xcol)
    vals = [v for v in xs if v is not None]
    bins = int(bincfg.get("bins") or 8)
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        raise RuntimeError("cannot_bin_constant_x")
    step = (hi - lo) / bins
    edges = [lo + step * k for k in range(bins)]
    labels, info = [], []
    for k in range(bins):
        a = edges[k]
        b = hi if k == bins - 1 else edges[k + 1]
        lab = f"{_fmt(a)}–{_fmt(b)}"
        labels.append(lab)
        info.append({"low": round(a, 6), "high": round(b, 6), "label": lab,
                     "closed": "left"})
    per_row = []
    for v in xs:
        if v is None:
            per_row.append("")
            continue
        k = min(int((v - lo) / step), bins - 1)
        per_row.append(labels[k])
    return labels, per_row, info


def _fmt(x):
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _to_hex(rgba):
    return "#" + "".join(f"{int(round(max(0.0, min(1.0, c)) * 255)):02x}"
                         for c in rgba[:3])


# ------------------------------------------------------------------ 导出
def export(fig, spec, out_dir):
    exp = spec.get("export") or {}
    formats = exp.get("formats") or ["svg", "pdf", "png"]
    dpi = int(exp.get("png_dpi") or 300)
    stem = exp.get("file_stem") or "figure"
    os.makedirs(out_dir, exist_ok=True)
    paths, meta = {}, {}
    for fmt in formats:
        p = os.path.join(out_dir, f"{stem}.{fmt}")
        kw = {"dpi": dpi} if fmt in ("png", "jpg", "jpeg", "tif", "tiff") else {}
        fig.savefig(p, format=fmt, facecolor="white", **kw)
        paths[fmt] = p
        meta[fmt] = {"path": p, "bytes": os.path.getsize(p),
                     "sha256": K.sha256_file(p)}
    return paths, meta


# ------------------------------------------------------------------ 说明文字
def build_caption(frame, spec, drawn):
    labels = spec.get("labels") or {}
    enc = spec.get("encoding") or {}
    chart = (spec.get("chart") or {}).get("type")
    parts = []
    ylab = labels.get("ylabel") or (enc.get("y") or {}).get("column") or ""
    xlab = labels.get("xlabel") or (enc.get("x") or {}).get("column") or ""
    if chart == "bar":
        err = (enc.get("errorbar") or {}).get("kind", "none")
        err_txt = {"sd": "标准差（SD）", "sem": "标准误（SEM）",
                   "ci95": "95% 置信区间（t 分布，误差线为半宽）",
                   "none": "无误差线"}.get(err, err)
        ns = [b["n"] for b in drawn.get("bars", [])]
        n_txt = (f"n = {min(ns)}/组" if min(ns) == max(ns) else f"n = {min(ns)}–{max(ns)}")
        part = (f"柱高为 {ylab} 在各 {xlab} 组内的均值，误差线为{err_txt}"
                f"（{n_txt}，合计 {sum(ns)} 个观测）")
        if (enc.get("x") or {}).get("bin"):
            bins = drawn.get("bins") or []
            if bins:
                part += f"；x 先按等宽分箱（{len(bins)} 箱，箱宽 {_fmt(bins[0]['high'] - bins[0]['low'])}）"
        parts.append(part)
    elif chart in ("box", "violin"):
        if chart == "box":
            parts.append("箱体为四分位距（Q1–Q3，线性插值分位），中线为中位数，"
                         "须为 1.5×IQR 内的最远实测值，空心点为须外离群值")
        else:
            parts.append("曲线为核密度估计（matplotlib 默认高斯核与带宽），中线为中位数；"
                         "宽度不是概率，不能跨组比较密度高度的绝对值")
        ns = [b.get("n") for b in (drawn.get("boxes") or drawn.get("violins") or [])]
        ns = [n for n in ns if isinstance(n, int)]
        if ns:
            n_txt = (f"n = {min(ns)}/组" if min(ns) == max(ns)
                     else f"n = {min(ns)}–{max(ns)}")
            parts.append(n_txt)
    elif chart == "hist":
        h = drawn.get("hist") or {}
        parts.append(f"{xlab} 的分布直方图（等宽箱，{h.get('bins')} 箱；纵轴为计数）")
    elif chart == "line":
        n = sum(len(l["y"]) for l in drawn.get("lines", []))
        # ★ 图注里必须**显式**写出 `n = …` 与统计口径词。
        #   旧文案是「折线按 x 升序连接相邻观测点，每个点是一次实测（共 n 个点）」——
        #   里面只有数字、没有 `n` 这个符号，也没有"观测/计数/均值"等口径词，
        #   于是硬检查 `n_and_method_in_caption` 对折线图**永远不可能满足**：
        #   生成图注与核验图注是两套判据，盲验实测折线图必然 blocked、零产物。
        parts.append(f"折线按 {xlab} 升序连接相邻观测点（n = {n} 个观测，"
                     f"每个点是一次实测，未做插值或平滑）")
    elif chart == "scatter":
        n = sum(p["n"] for p in drawn.get("points", []))
        parts.append(f"每个点是一条原始记录（{xlab} vs {ylab}，n = {n} 个观测，"
                     f"未做抖动或平滑）")
    elif chart == "heatmap":
        hm = drawn.get("heatmap") or {}
        parts.append(f"色块为两两 Pearson 相关系数（逐对完整案例计算），"
                     f"色标范围固定为 [{_fmt(hm.get('vmin', 0))}, {_fmt(hm.get('vmax', 1))}]，0 居中")
    dr = drawn.get("dropped_rows") or {}
    if dr.get("count"):
        miss = dr.get("missing_by_column") or {}
        cols = ", ".join(f"{k}({v})" for k, v in miss.items() if v)
        parts.append(f"{dr['count']} 行因 {cols} 缺失未纳入（complete-case，未插补）")
    cap = (labels.get("caption") or "").strip()
    if not cap:
        cap = "；".join(p for p in parts if p) + "。"
        cap = cap[0].upper() + cap[1:] if cap else cap
        # 自动图注里出现的数字，全部由本函数自己写进去（可追溯来源）
        cap_nums = K.numbers_in("；".join(p for p in parts if p))
    else:
        cap_nums = []
    return cap, parts, cap_nums


# ------------------------------------------------------------------ 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--spec", default=None)
    args = ap.parse_args()

    for name, path in (("data", os.path.join(args.work, "data.json")),
                       ("plan", os.path.join(args.work, "plan.json"))):
        if not os.path.exists(path):
            K.fail_out(f"missing_{name}", f"先跑 viz_prep.py；缺 {path}")

    data = K.load_json(os.path.join(args.work, "data.json"))
    plan = K.load_json(os.path.join(args.work, "plan.json"))
    spec_path = args.spec or os.path.join(args.work, "spec.json")
    if os.path.exists(spec_path):
        spec = K.load_json(spec_path)
        spec_source = "agent"
    else:
        spec = plan.get("proposed_spec") or {}
        spec_source = "proposed"
    if not isinstance(spec, dict) or not (spec.get("chart") or {}).get("type"):
        K.fail_out("bad_spec", f"{spec_path} 里没有 chart.type")

    frame = Frame(data, plan)
    # ---- 先定字体（要画哪些字先算出来）
    probe_texts = _probe_texts(frame, spec)
    font = K.choose_font(probe_texts)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib as mpl
    fam = font["family"] or "DejaVu Sans"
    mpl.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": [fam, "DejaVu Sans"],
        "axes.unicode_minus": False,
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
        "figure.autolayout": False,
    })

    try:
        fig, ax, drawn = build_figure(frame, spec)
        import matplotlib.pyplot as plt
        fig.canvas.draw()
    except RuntimeError as e:
        K.fail_out("render_failed", str(e), case_id=plan.get("case_id"))

    caption, caption_parts, cap_nums = build_caption(frame, spec, drawn)
    drawn["caption"] = caption
    drawn["caption_parts"] = caption_parts
    drawn["caption_numbers"] = cap_nums
    drawn["font"] = {"family": fam, "file": font.get("file"),
                     "missing_in_texts": K.glyph_audit(probe_texts, fam, font.get("file")),
                     "has_nonascii": font.get("has_nonascii"),
                     "ladder_tried": font.get("tried")}
    drawn["spec_source"] = spec_source
    # ★ 声明必须描述**实际产出**。长标签会把画布加宽加高（见上面的
    #   `fig.set_size_inches`），若还把 spec 里原始的 3.4×2.6 in 当声明，
    #   核验侧就会拿 1020×780 去比真实的 4605×2082 像素，判 `png_resolution` 硬负。
    #   实测就是这样：图本身是好的，是**声明过期**。
    if "export" not in spec or not isinstance(spec.get("export"), dict):
        spec["export"] = {}
    spec["export"]["width_in"] = round(float(fig.get_figwidth()), 4)
    spec["export"]["height_in"] = round(float(fig.get_figheight()), 4)
    drawn["export_spec"] = dict(spec["export"])
    _orig = drawn.get("canvas_original_in") or [w, h]
    drawn["canvas_adjusted"] = bool(
        abs(float(fig.get_figwidth()) - float(_orig[0])) > 1e-6
        or abs(float(fig.get_figheight()) - float(_orig[1])) > 1e-6)
    if drawn["canvas_adjusted"]:
        drawn["warnings"].append(
            "为容纳长刻度标签，画布由 %.2f×%.2f in 调整为 %.2f×%.2f in"
            "（导出声明已随之更新）"
            % (_orig[0], _orig[1], float(fig.get_figwidth()), float(fig.get_figheight())))

    paths, meta = export(fig, spec, args.out)
    K.dump_text(os.path.join(args.out, "figure_caption.md"),
                "# 图注\n\n" + caption + "\n\n## 拆开的图注要素\n\n"
                + "\n".join(f"- {p}" for p in caption_parts))
    K.dump_json(os.path.join(args.work, "drawn.json"), drawn)
    K.dump_json(os.path.join(args.work, "figure_spec.json"), spec)
    render = {"schema": "viz-render/v1", "chart_type": drawn["chart_type"],
              "spec_source": spec_source, "files": meta,
              "caption": caption, "font_family": fam,
              "font_missing": drawn["font"]["missing_in_texts"],
              "warnings": drawn["warnings"],
              "dropped_rows": drawn.get("dropped_rows"),
              "n_texts": len(drawn.get("texts") or [])}
    K.dump_json(os.path.join(args.work, "render.json"), render)
    import matplotlib.pyplot as plt
    plt.close("all")
    K.emit({"status": "ok", "chart": drawn["chart_type"], "files": sorted(paths),
            "font": fam, "font_missing": len(drawn["font"]["missing_in_texts"]),
            "texts": len(drawn.get("texts") or [])})
    return 0


def _probe_texts(frame, spec):
    """把可能画出来的文字先凑齐：轴标、组名、刻度值、标题、注释。"""
    labels = spec.get("labels") or {}
    enc = spec.get("encoding") or {}
    texts = [str(v) for v in labels.values() if isinstance(v, str)]
    gcol = (enc.get("group") or {}).get("column") if enc.get("group") else None
    if gcol:
        texts += level_order(frame, gcol, "none")
    xcol = (enc.get("x") or {}).get("column")
    if xcol:
        texts += level_order(frame, xcol, "none")
    for c in (enc.get("columns") or []):
        texts.append(str(c))
    return texts


if __name__ == "__main__":
    sys.exit(main() or 0)
