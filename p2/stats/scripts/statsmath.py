#!/usr/bin/env python3
"""statsmath.py —— 分布函数与检验统计量（纯标准库，不引入 scipy）。

为什么需要它
------------
原包的 P 值只有"正态近似"一条路，df ≤ 30 时干脆不给 p，只留一句 `p_note`。
于是出现两个后果（见独立验收 V2/V3）：报出来的 p 值没人能复核；
小样本策略写了却从来没在产物里出现过。

本模块用**标准库**给出：
  - 正则化不完全 Beta 函数 `betai`（连分式，Lentz 法）
  - Student t 分布的双侧 p 值与分位点 `t_two_sided_p` / `t_ppf`
  - 两组/多组检验统计量：Welch t、Student t、Mann-Whitney U、单因素 ANOVA
  - 分类与相关：卡方（r×c）、Pearson r、Spearman rho
  - 效应量与区间：合并标准差 Cohen's d、均值差的 Welch/Student 置信区间

所有函数只做确定性的浮点运算，无外部依赖，可被独立复算。
"""

from __future__ import annotations

import math

EPS = 3e-16
ITMAX = 300


# --------------------------------------------------------------------------- 不完全 Beta

def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < 1e-300:
        d = 1e-300
    d = 1.0 / d
    h = d
    for m in range(1, ITMAX + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betai(a: float, b: float, x: float) -> float:
    """正则化不完全 Beta 函数 I_x(a, b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t: float, df: float) -> float:
    """Student t 分布的双侧 p 值（精确，非正态近似）。"""
    if df <= 0:
        return None
    t = abs(float(t))
    if t == 0.0:
        return 1.0
    return betai(df / 2.0, 0.5, df / (df + t * t))


def t_cdf(t: float, df: float) -> float:
    p2 = t_two_sided_p(t, df)
    if p2 is None:
        return None
    return 1.0 - p2 / 2.0 if t >= 0 else p2 / 2.0


def t_ppf(p: float, df: float) -> float:
    """Student t 分布分位点（二分法）。"""
    if df <= 0 or not (0.0 < p < 1.0):
        return None
    lo, hi = 0.0, 1.0
    while t_cdf(hi, df) < p and hi < 1e8:
        hi *= 2.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return (lo + hi) / 2.0


def norm_two_sided_p(t: float) -> float:
    """正态近似的双侧 p 值（保留以作对照）。"""
    return math.erfc(abs(float(t)) / math.sqrt(2.0))


# --------------------------------------------------------------------------- 卡方上尾
#
# V10 教训：卡方检验的 p 是**卡方分布上尾** Q(df/2, x/2)，不是 t 双侧。
#   t 双侧   = I_{df/(df+t²)}(df/2, 1/2)          ← 旧代码错用了这条
#   卡方上尾 = Q(df/2, x/2) = Γ(df/2, x/2)/Γ(df/2)  ← 正确
# 两者在 df=1 时都能算出"像 p 的数字"，所以不留心根本看不出来（实测差 1852 倍）。
# 这里用**正则化不完全 Gamma**（级数 + 连分式，Numerical Recipes 6.2）实现，
# 纯标准库；已经与 erfc 闭式解、查表值逐一对照过（见 tests/selftest.py 的 V10/V10b）。

GAMMA_ITMAX = 500
GAMMA_EPS = 1e-15
GAMMA_FPMIN = 1e-300


def gammap_series(a: float, x: float) -> float:
    """P(a, x) = γ(a, x)/Γ(a)：级数展开（x < a+1 时收敛快）。"""
    if x <= 0.0:
        return 0.0
    ap = a
    total = 1.0 / a
    delta = total
    for _ in range(GAMMA_ITMAX):
        ap += 1.0
        delta *= x / ap
        total += delta
        if abs(delta) < abs(total) * GAMMA_EPS:
            break
    return total * math.exp(-x + a * math.log(x) - math.lgamma(a))


def gammaq_cf(a: float, x: float) -> float:
    """Q(a, x) = Γ(a, x)/Γ(a)：连分式（x ≥ a+1 时收敛快，Lentz 法）。"""
    b = x + 1.0 - a
    c = 1.0 / GAMMA_FPMIN
    d = 1.0 / b if abs(b) > GAMMA_FPMIN else 1.0 / GAMMA_FPMIN
    h = d
    for i in range(1, GAMMA_ITMAX + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < GAMMA_FPMIN:
            d = GAMMA_FPMIN
        c = b + an / c
        if abs(c) < GAMMA_FPMIN:
            c = GAMMA_FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < GAMMA_EPS:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gammaq(a: float, x: float) -> float:
    """正则化不完全 Gamma 的上尾 Q(a, x)。"""
    if a <= 0.0 or x < 0.0:
        return None
    if x == 0.0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - gammap_series(a, x)
    return gammaq_cf(a, x)


def chi2_upper_p(chi2: float, df: float) -> float:
    """卡方分布上尾 p 值：P(χ²_df ≥ chi2)。"""
    if df <= 0 or chi2 < 0:
        return None
    if chi2 == 0.0:
        return 1.0
    return gammaq(df / 2.0, chi2 / 2.0)



# --------------------------------------------------------------------------- 描述统计

def mean(xs):
    return sum(xs) / len(xs) if xs else None


def var(xs):
    if len(xs) < 2:
        return None
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def sd(xs):
    v = var(xs)
    return math.sqrt(v) if v is not None else None


def ranks(xs):
    """平均秩（并列取平均），返回与 xs 等长的秩列表。"""
    idx = sorted(range(len(xs)), key=lambda i: xs[i])
    out = [0.0] * len(xs)
    i = 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and xs[idx[j + 1]] == xs[idx[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[idx[k]] = avg
        i = j + 1
    return out


# --------------------------------------------------------------------------- 比较类检验

def welch_t(a, b):
    """Welch t：统计量、Welch 自由度、精确双侧 p（t 分布）、正态近似 p、合并 d。"""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    va, vb = var(a), var(b)
    if va is None or vb is None:
        return None
    se2 = va / na + vb / nb
    if se2 <= 0:
        return None
    t = (mean(a) - mean(b)) / math.sqrt(se2)
    df = se2 ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    return {"t": t, "df": df, "p_two_sided": t_two_sided_p(t, df),
            "p_normal_approx": norm_two_sided_p(t),
            "cohens_d_pooled": ((mean(a) - mean(b)) / pooled) if pooled else None,
            "n_a": na, "n_b": nb, "se": math.sqrt(se2)}


def student_t(a, b):
    """Student t（等方差合并）：统计量、df = n1+n2-2、精确双侧 p。"""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    va, vb = var(a), var(b)
    if va is None or vb is None:
        return None
    pooled_var = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
    if pooled_var <= 0:
        return None
    se = math.sqrt(pooled_var * (1.0 / na + 1.0 / nb))
    t = (mean(a) - mean(b)) / se
    df = float(na + nb - 2)
    return {"t": t, "df": df, "p_two_sided": t_two_sided_p(t, df),
            "p_normal_approx": norm_two_sided_p(t),
            "cohens_d_pooled": (mean(a) - mean(b)) / math.sqrt(pooled_var),
            "n_a": na, "n_b": nb, "se": se}


def _mwu_exact_p(n1: int, n2: int, u_obs: float, mu: float):
    """小样本用**穷举**求 Mann-Whitney 的双侧精确 p（无并列时有效）。

    枚举把 n1 个秩分给第一组的全部组合，统计 |U - mu| ≥ |U_obs - mu| 的比例。
    只在 n1+n2 ≤ 12 时使用（最多 C(12,6)=924 种），避免组合爆炸。
    """
    if n1 + n2 > 12 or n1 < 1 or n2 < 1:
        return None
    from itertools import combinations
    total_ranks = list(range(1, n1 + n2 + 1))
    target = abs(u_obs - mu)
    cnt = tot = 0
    for combo in combinations(total_ranks, n1):
        tot += 1
        u = sum(combo) - n1 * (n1 + 1) / 2.0
        if abs(u - mu) >= target - 1e-12:
            cnt += 1
    return cnt / float(tot) if tot else None


def mann_whitney_u(a, b, continuity: bool = True):
    """Mann-Whitney U：小样本给精确 p（穷举），否则给正态近似（含并列校正）。"""
    na, nb = len(a), len(b)
    if na < 1 or nb < 1:
        return None
    allv = list(a) + list(b)
    r = ranks(allv)
    ra = sum(r[:na])
    u_a = ra - na * (na + 1) / 2.0
    u_b = na * nb - u_a
    u = min(u_a, u_b)
    mu = na * nb / 2.0
    # 并列校正
    counts = {}
    for v in allv:
        counts[v] = counts.get(v, 0) + 1
    ties = sum(c for c in counts.values() if c > 1)
    tie = sum(c ** 3 - c for c in counts.values())
    n = na + nb
    var_u = (na * nb / 12.0) * ((n + 1) - tie / float(n * (n - 1))) if n > 1 else 0.0
    exact = _mwu_exact_p(na, nb, u_a, mu) if ties == 0 else None
    if var_u <= 0:
        return {"u": u, "u_a": u_a, "u_b": u_b, "z": None, "p_two_sided": exact,
                "p_normal_approx": None, "p_exact": exact, "r_effect": None,
                "n_a": na, "n_b": nb,
                "note": "所有取值都并列，方差为 0，无法给出正态近似" +
                        ("；已给穷举精确 p" if exact is not None else "")}
    z = (abs(u_a - mu) - (0.5 if continuity else 0.0)) / math.sqrt(var_u)
    p_norm = norm_two_sided_p(z)
    return {"u": u, "u_a": u_a, "u_b": u_b, "z": z,
            "p_two_sided": (exact if exact is not None else p_norm),
            "p_normal_approx": p_norm, "p_exact": exact,
            "r_effect": z / math.sqrt(n), "n_a": na, "n_b": nb,
            "note": ("小样本（n1+n2 ≤ 12 且无并列）→ 用**穷举**求精确双侧 p；"
                     "否则用含并列校正的正态近似（该检验的常用做法，不是 t 分布）")}


def anova_oneway(groups):
    """单因素 ANOVA：F、df1、df2、p（用不完全 Beta 精确求 p）。"""
    ks = [g for g in groups if len(g) >= 1]
    if len(ks) < 2:
        return None
    n = sum(len(g) for g in ks)
    k = len(ks)
    if n - k < 1:
        return None
    gm = mean([x for g in ks for x in g])
    ssb = sum(len(g) * (mean(g) - gm) ** 2 for g in ks)
    ssw = sum(sum((x - mean(g)) ** 2 for x in g) for g in ks)
    df1, df2 = k - 1, n - k
    if ssw <= 0 or df2 <= 0:
        return None
    msb, msw = ssb / df1, ssw / df2
    f = msb / msw
    p = betai(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))
    eta2 = ssb / (ssb + ssw) if (ssb + ssw) > 0 else None
    return {"f": f, "df1": df1, "df2": df2, "p_two_sided": p, "p_normal_approx": None,
            "eta_squared": eta2, "n": n, "k": k,
            "note": "ANOVA 的 p 用 F 分布（= 不完全 Beta）精确求；不给正态近似"}


# --------------------------------------------------------------------------- 分类与相关

def kruskal_wallis(groups):
    """Kruskal-Wallis 多组秩和检验（含并列校正）；p 用 χ² 上尾（df=k-1）。

    适用：多组比较且方差不齐 / 正态性存疑（不要求等方差）。效应量 epsilon²（rank）。
    """
    gs = [list(g) for g in (groups or []) if g]
    k = len(gs)
    n = sum(len(g) for g in gs)
    if k < 2 or n <= k:
        return None
    allv = [v for g in gs for v in g]
    r = ranks(allv)
    pos, rsum = 0, []
    for g in gs:
        rsum.append(sum(r[pos:pos + len(g)]))
        pos += len(g)
    h = 12.0 / (n * (n + 1.0)) * sum(rs * rs / len(g) for rs, g in zip(rsum, gs)) - 3.0 * (n + 1.0)
    # 并列校正：t 为各并列组的大小
    counts = {}
    for v in allv:
        counts[v] = counts.get(v, 0) + 1
    tie_sum = sum(t ** 3 - t for t in counts.values() if t > 1)
    tie_corr = 1.0 - tie_sum / (n ** 3 - n) if n > 1 else 1.0
    if tie_corr <= 0:
        tie_corr = 1.0
    h = max(0.0, h / tie_corr)
    df = k - 1
    p = chi2_upper_p(h, df)
    eps2 = (h - k + 1.0) / (n - k) if n > k else None
    return {"H": h, "df": df, "p_two_sided": p, "p_normal_approx": None,
            "epsilon_squared": eps2, "tie_correction": tie_corr, "n": n, "k": k,
            "n_groups": [len(g) for g in gs],
            "note": ("Kruskal-Wallis 秩和检验（并列取平均秩并做并列校正），"
                     "p 用 χ² 上尾（df=k-1）；不要求等方差/正态，效应量 epsilon²")}


def chi_square(table):
    """r×c 卡方独立性检验。table 是行列表（每行一个组，每列一个类别）。"""
    rows = [r for r in (table or []) if r]
    if len(rows) < 2:
        return None
    width = len(rows[0])
    if width < 2 or any(len(r) != width for r in rows):
        return None
    total = sum(sum(r) for r in rows)
    if total <= 0:
        return None
    rs = [sum(r) for r in rows]
    cs = [sum(rows[i][j] for i in range(len(rows))) for j in range(width)]
    stat = 0.0
    min_exp = None
    for i, r in enumerate(rows):
        for j, o in enumerate(r):
            e = rs[i] * cs[j] / float(total)
            if e <= 0:
                return None
            stat += (o - e) ** 2 / e
            min_exp = e if min_exp is None else min(min_exp, e)
    df = (len(rows) - 1) * (width - 1)
    if df <= 0:
        return None
    # V10：卡方用**上尾** Q(df/2, x/2)，不是 t 双侧。
    # 旧实现写成 betai(df/2, 0.5, df/(df+stat)) 与 `t_two_sided_p` 同形 ——
    # 在 df=1 时也会给出一个"像 p 的数字"，但完全错（实测差 1852 倍）。
    p = chi2_upper_p(stat, df)
    n = total
    cramers_v = math.sqrt(stat / (n * min(len(rows) - 1, width - 1)))
    return {"chi2": stat, "df": df, "p_two_sided": p, "p_normal_approx": None,
            "cramers_v": cramers_v, "n": n, "min_expected": min_exp,
            "p_distribution": "chi2_upper_tail",
            "note": ("卡方统计量用期望频数精确计算；p 取卡方分布**上尾** "
                     "Q(df/2, χ²/2)（正则化不完全 Gamma 实现）。"
                     + ("有期望频数 < 5 的格子，结论需谨慎" if min_exp is not None and min_exp < 5 else ""))}


def pearson_r(x, y):
    if len(x) != len(y) or len(x) < 3:
        return None
    mx, my = mean(x), mean(y)
    sxx = sum((v - mx) ** 2 for v in x)
    syy = sum((v - my) ** 2 for v in y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    if sxx <= 0 or syy <= 0:
        return None
    r = sxy / math.sqrt(sxx * syy)
    n = len(x)
    df = n - 2
    if abs(r) >= 1.0:
        return {"r": r, "df": df, "t": None, "p_two_sided": 0.0, "p_normal_approx": None,
                "n": n, "note": "完全相关，t 无定义，p 记 0"}
    t = r * math.sqrt(df / (1.0 - r * r))
    return {"r": r, "df": df, "t": t, "p_two_sided": t_two_sided_p(t, df),
            "p_normal_approx": norm_two_sided_p(t), "n": n}


def spearman_rho(x, y):
    if len(x) != len(y) or len(x) < 3:
        return None
    rx, ry = ranks(x), ranks(y)
    return pearson_r(rx, ry)


# --------------------------------------------------------------------------- 效应量与区间

# --------------------------------------------------------------------------- 异常值 / 方差齐性

def iqr_mad_flags(xs, iqr_k: float = 1.5, mad_z: float = 3.5):
    """异常值**标记**（只标记，不删除、不替换）。

    · IQR 规则：落在 [Q1 - k·IQR, Q3 + k·IQR] 之外的值
    · MAD 规则：修正 z = 0.6745·(x - median)/MAD，|z| > 3.5 的值
    返回 dict（含 flagged 下标 [0 基]、计数、阈值）；样本不足或退化时如实标 note。
    """
    n = len(xs)
    if n < 4:
        return {"n": n, "iqr": None, "mad": None, "flagged_indices": [],
                "flagged_count": 0, "note": "n<4，不做异常值标记"}
    s = sorted(xs)
    def _q(p):
        i = min(n - 1, max(0, int(round(p * (n - 1)))))
        return s[i]
    q1, q3 = _q(0.25), _q(0.75)
    iqr = q3 - q1
    lo, hi = q1 - iqr_k * iqr, q3 + iqr_k * iqr
    iqr_idx = [i for i, x in enumerate(xs) if x < lo or x > hi] if iqr > 0 else []
    med = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0
    dev = sorted(abs(x - med) for x in xs)
    mad = dev[n // 2] if n % 2 else (dev[n // 2 - 1] + dev[n // 2]) / 2.0
    if mad > 0:
        mad_idx = [i for i, x in enumerate(xs) if abs(0.6745 * (x - med) / mad) > mad_z]
    else:
        mad_idx = []
    union = sorted(set(iqr_idx) | set(mad_idx))[:200]
    return {"n": n, "iqr": {"q1": q1, "q3": q3, "iqr": iqr, "low": lo, "high": hi,
                            "flagged_count": len(iqr_idx),
                            "flagged_indices": [i + 1 for i in iqr_idx[:100]]},
            "mad": {"median": med, "mad": mad, "z_threshold": mad_z,
                    "flagged_count": len(mad_idx),
                    "flagged_indices": [i + 1 for i in mad_idx[:100]]},
            "flagged_indices": [i + 1 for i in union],
            "flagged_count": len(set(iqr_idx) | set(mad_idx)),
            "truncated": len(set(iqr_idx) | set(mad_idx)) > 200,
            "note": ("IQR(1.5) 与 MAD(修正 z>3.5) 取并集；只标记，不删除、不替换"
                     + ("；IQR=0，IQR 规则标不出（按退化处理）" if iqr <= 0 else ""))}


def brown_forsythe(groups):
    """Brown-Forsythe 方差齐性检验（中位数中心化的 Levene 检验，用 F 分布精确求 p）。"""
    ks = [list(g) for g in (groups or []) if g]
    k = len(ks)
    n = sum(len(g) for g in ks)
    if k < 2 or n - k < 1:
        return None
    zs = []
    for g in ks:
        med = mean(sorted(g)) if len(g) % 2 else (sorted(g)[len(g) // 2 - 1] + sorted(g)[len(g) // 2]) / 2.0
        zs.append([abs(x - med) for x in g])
    gm = mean([z for g in zs for z in g])
    ssb = sum(len(g) * (mean(g) - gm) ** 2 for g in zs)
    ssw = sum(sum((z - mean(g)) ** 2 for z in g) for g in zs)
    df1, df2 = k - 1, n - k
    if ssw <= 0:
        if ssb <= 0:
            return {"method": "brown_forsythe", "statistic": 0.0, "df1": df1, "df2": df2,
                    "p_value": 1.0, "note": "各组中位数中心化绝对偏差全相同 → F=0, p=1"}
        return {"method": "brown_forsythe", "statistic": None, "df1": df1, "df2": df2,
                "p_value": None, "note": "组内绝对偏差全为 0 但组间不同 → 统计量无定义（不猜）"}
    f = (ssb / df1) / (ssw / df2)
    p = betai(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))
    return {"method": "brown_forsythe", "statistic": f, "df1": df1, "df2": df2,
            "p_value": p,
            "note": ("Brown-Forsythe 方差齐性检验（|x-组中位数| 的方差分析，F 分布精确 p）；"
                     "p < 0.05 提示方差不齐，等方差检验（Student t / ANOVA）应改用 Welch t 或非参数")}


def mean_diff_ci(a, b, level=0.95, student=False):
    """均值差 (mean(a) - mean(b)) 的置信区间。"""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    ma, mb = mean(a), mean(b)
    va, vb = var(a), var(b)
    if student:
        pooled_var = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
        se = math.sqrt(pooled_var * (1.0 / na + 1.0 / nb))
        df = float(na + nb - 2)
        method = "student_pooled"
    else:
        se = math.sqrt(va / na + vb / nb)
        df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
        method = "welch"
    tc = t_ppf(1.0 - (1.0 - level) / 2.0, df)
    if tc is None:
        return None
    diff = ma - mb
    return {"level": level, "low": diff - tc * se, "high": diff + tc * se,
            "diff": diff, "se": se, "df": df, "t_crit": tc, "method": method}
