"""statkit.py —— 统计分析与结果解读的原语（确定性；纯标准库，numpy 可选仅记录版本）。

设计原则
--------
1. **数字都要有出处**：每个报告出来的统计量必须能从输入数据复算，或指向已给出的值。
2. **前提要检查**：样本量、缺失、组内方差、多重比较 —— 检查不过就降级结论，不许硬报 P 值。
3. **口径要一致**：数据缺失策略（成对删除/列表删除/不处理）必须声明并被遵守。
4. **结论不许超出设计**：非随机/观察性设计的组间差异只能说关联，不许说因果。
"""

from __future__ import annotations

import codecs
import json
import math
import os
import re
import unicodedata

sys_path_dir = os.path.dirname(os.path.abspath(__file__))
import sys as _sys
if sys_path_dir not in _sys.path:
    _sys.path.insert(0, sys_path_dir)
import statsmath as _M

VERSION = "statkit/1.1"

TESTS = ["welch_t", "student_t", "mann_whitney_u", "anova_oneway", "kruskal_wallis",
         "chi_square", "pearson_r", "spearman_rho", "descriptive_only"]
CAUSAL_WORDS = ["导致", "引起", "使得", "因为", "由于", "造成", "疗效", "证明有效", "causes", "leads to"]
ASSOC_WORDS = ["相关", "关联", "伴随", "观察到的差异", "association", "correlat"]
DESIGN_CAUSAL_OK = ["randomized", "rct", "随机对照", "随机化", "intervention"]
NEG_BEFORE = ("未", "不", "非", "无", "没有", "不能", "无法", "尚未")


def norm(s: str) -> str:
    t = unicodedata.normalize("NFKC", s or "").lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


_NUM_TOKEN_RE = re.compile(
    r"^[-+]?(?:(?:\d[\d\s,.\u00a0\u202f]*(?:\d|\.)?)|(?:\.\d+))(?:[eE][-+]?\d+)?")
_UNIT_RE = re.compile(r"^[%‰°℃℉µμa-zA-Z\u4e00-\u9fff/·^*²³]+$")
_MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "—", "缺失", "无"}


def num_info(v):
    """解析数值，并返回 (数值, 单位后缀)。

    支持的脏值形态（只做确定性语法解析，不猜实验语义）：
      · 千分位逗号：`1,234.5`、`1,234,567`
      · 欧洲写法：`1.234,5`、`12,5`（逗号小数）
      · 值内单位/百分号：`12 mg`、`12,5 mg`、`12.5mg/dL`、`12%`
      · 前置货币符号：`$12.5`
      · 括号负数：`(12.5)`

    规则明确：点与逗号同时出现时，**最后出现的那个是小数点**；只有逗号时，
    多组 3 位数字按千分位，单逗号且小数位不是 3 位（或整数部分为 0）按逗号小数，
    单逗号且恰好 3 位小数按千分位（保留旧版 `1,234 -> 1234` 语义）。
    不接受含数字的残余文本（如日期 `2024-01-01`），避免把日期误当数值。
    """
    if v is None or isinstance(v, bool):
        return None, None
    if isinstance(v, (int, float)):
        try:
            if math.isnan(v) or math.isinf(v):
                return None, None
            return float(v), None
        except Exception:
            return None, None
    s = unicodedata.normalize("NFKC", str(v)).strip()
    if s.lower() in _MISSING_TOKENS:
        return None, None
    neg_paren = s.startswith("(") and s.endswith(")")
    if neg_paren:
        s = s[1:-1].strip()
    prefix = ""
    mcur = re.match(r"^([$€£¥￥])\s*", s)
    if mcur:
        prefix = mcur.group(1)
        s = s[mcur.end():]
    m = _NUM_TOKEN_RE.match(s)
    if not m:
        return None, None
    token = m.group(0)
    rest = s[m.end():].strip()
    unit = None
    if rest:
        if not _UNIT_RE.match(rest):
            return None, None
        unit = (prefix + rest) if prefix else rest
    elif prefix:
        unit = prefix
    # 纯 token 里不允许同时出现多个同类型且无法解释的写法
    raw = token.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    exp = ""
    me = re.search(r"[eE][-+]?\d+$", raw)
    if me:
        exp = raw[me.start():]
        raw = raw[:me.start()]
    sign = ""
    if raw[:1] in "+-":
        sign, raw = raw[0], raw[1:]
    if raw in ("", ".", "+", "-"):
        return None, None
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            # 1.234,5 -> 1234.5
            raw = raw.replace(".", "").replace(",", ".")
        else:
            # 1,234.5 -> 1234.5
            raw = raw.replace(",", "")
    elif "," in raw:
        parts = raw.split(",")
        if len(parts) > 2:
            if all(len(p) == 3 for p in parts[1:]) and parts[0].isdigit() and 1 <= len(parts[0]) <= 3:
                raw = "".join(parts)
            else:
                return None, None
        else:
            left, right = parts
            if not right:
                return None, None
            if len(right) == 3 and left not in ("", "0") and left.isdigit() and len(left) <= 3:
                raw = left + right          # 1,234 旧语义 = 1234
            elif len(right) == 3 and left == "0":
                raw = left + "." + right    # 0,125 = 0.125
            else:
                raw = left + "." + right    # 12,5 = 12.5
    elif raw.count(".") > 1:
        parts = raw.split(".")
        if all(len(p) == 3 for p in parts[1:]) and parts[0].isdigit() and 1 <= len(parts[0]) <= 3:
            raw = "".join(parts)            # 1.234.567 = 1234567
        else:
            return None, None
    try:
        val = float((sign or "") + raw + exp)
    except ValueError:
        return None, None
    if math.isnan(val) or math.isinf(val):
        return None, None
    if neg_paren:
        val = -val
    return val, unit


def num(v):
    """返回数值（解析失败为 None）；单位可另用 num_info(v)[1] 获取。"""
    return num_info(v)[0]


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def sd(xs):
    if len(xs) < 2:
        return None
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def median(xs):
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def quantile(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return s[i]


def shapiro_ok(xs):
    """Shapiro-Wilk 的粗糙替代：偏度与样本量判断（不引入 scipy 依赖）。"""
    if len(xs) < 8:
        return None
    m, s = mean(xs), sd(xs)
    if not s:
        return False
    skew = sum(((x - m) / s) ** 3 for x in xs) / len(xs)
    return abs(skew) < 1.0


def welch_t(a, b):
    """Welch t 检验 + 自由度 + 双侧 p。

    p 值现在有两条路，两个都报出来（V3：小样本策略必须可见）：
      · `p_two_sided`        用 **t 分布精确求**（`statsmath.t_two_sided_p`，标准库实现）
      · `p_normal_approx`    正态近似值，作为对照
      · `p_inference_ok`     df > 30 时为 True；小样本时 False，表示"近似不可靠，
                             报出的是精确值，但样本量本身仍偏小，结论要谨慎"
      · `p_note`             人读的说明，会一路透传到 result.json / analysis.md
    """
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    ma, mb = mean(a), mean(b)
    va, vb = sd(a) ** 2, sd(b) ** 2
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return None
    t = (ma - mb) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p_exact = _M.t_two_sided_p(t, df)
    p_norm = _M.norm_two_sided_p(t)
    infer_ok = bool(df > 30)
    pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / max(1, na + nb - 2))
    d = (ma - mb) / pooled if pooled else None
    ci = _M.mean_diff_ci(a, b)
    if infer_ok:
        note = ("df=%.2f > 30：p 用 t 分布精确求（同时给出正态近似值作对照）" % df)
    else:
        note = ("df=%.2f ≤ 30：小样本。报出的是 t 分布**精确** p 值，"
                "但正态近似在此不可用（近似值 %.3g），样本量偏小，结论需谨慎。" % (df, p_norm))
    return {"test": "welch_t", "t": t, "df": df,
            "p_two_sided": p_exact, "p_normal_approx": p_norm,
            "p_method": "t_distribution_exact", "p_inference_ok": infer_ok,
            "p_note": note,
            "effect_size_cohens_d": d,
            "ci_two_sided": ci}


def _norm_cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def fisher_ci_for_p(p, n):
    """给出 P 值与样本量时，粗略估计 95% CI 的可用性提示（不做精确反解）。"""
    return {"p": p, "n": n, "note": "置信区间应由原始数据计算；仅有 P 值时不能反推"}


# --------------------------------------------------------------------------- 统一复算入口
#
# V6：复算门禁不能只对 welch_t 生效。这里给**每一种**受控检验一个确定性复算实现，
# 复算所需的分组列 / 数值列 / 第二个变量列都从数据与 analysis 的声明里取，
# 取不到就返回 (None, 缺失原因) —— 由调用方判为硬伤，而不是放行。

SUPPORTED_INFERENCE = ("welch_t", "student_t", "mann_whitney_u", "anova_oneway",
                       "kruskal_wallis", "chi_square", "pearson_r", "spearman_rho")


def _buckets(rows, gk, vk):
    out = {}
    for r in rows:
        v = num(r.get(vk))
        if v is None:
            continue
        out.setdefault(str(r.get(gk)), []).append(v)
    return out


def _pair(rows, gk, vk, groups):
    b = _buckets(rows, gk, vk)
    if len(groups) != 2:
        return None, "需要两个分组，analysis 给的是 %r" % (groups,)
    miss = [g for g in groups if g not in b]
    if miss:
        return None, ("分组 %r 在数据里找不到（数据里实际分组=%s，分组列=%s）"
                      % (miss, sorted(b), gk))
    return (b[groups[0]], b[groups[1]]), None


def _numeric_cols(rows, exclude):
    cols = []
    if not rows:
        return cols
    for c in rows[0].keys():
        if c == exclude:
            continue
        vals = [num(r.get(c)) for r in rows]
        ok = sum(1 for v in vals if v is not None)
        if ok >= max(2, int(0.5 * len(rows))):
            cols.append(c)
    return cols


def _categorical_cols(rows, exclude):
    cols = []
    if not rows:
        return cols
    for c in rows[0].keys():
        if c == exclude:
            continue
        vals = [num(r.get(c)) for r in rows]
        ok = sum(1 for v in vals if v is not None)
        if ok < max(2, int(0.5 * len(rows))):
            cols.append(c)
    return cols


def recompute_statistic(tname: str, rows, gk, vk, test=None):
    """按检验名复算统计量。返回 (结果 dict 或 None, 未复算的原因或 None)。

    结果里一定带 `statistic_key` / `statistic` / `p_two_sided`，
    以及 `columns_used`（用了哪些列）—— 便于人工复核。
    """
    test = test or {}
    groups = [str(g) for g in (test.get("groups") or [])]
    if tname in ("welch_t", "student_t", "mann_whitney_u"):
        if not (gk and vk):
            return None, "缺少分组列或数值列（group_key=%r value_key=%r）" % (gk, vk)
        pair, err = _pair(rows, gk, vk, groups)
        if err:
            return None, err
        a, b = pair
        if tname == "welch_t":
            r = _M.welch_t(a, b)
            if not r:
                return None, "Welch t 无定义（组内方差为 0 或样本不足）"
            out = {"statistic_key": "t", "statistic": r["t"], "df": r["df"],
                   "p_two_sided": r["p_two_sided"], "p_normal_approx": r["p_normal_approx"],
                   "effect_size": r["cohens_d_pooled"],
                   "ci": _M.mean_diff_ci(a, b)}
        elif tname == "student_t":
            r = _M.student_t(a, b)
            if not r:
                return None, "Student t 无定义（合并方差为 0 或样本不足）"
            out = {"statistic_key": "t", "statistic": r["t"], "df": r["df"],
                   "p_two_sided": r["p_two_sided"], "p_normal_approx": r["p_normal_approx"],
                   "effect_size": r["cohens_d_pooled"],
                   "ci": _M.mean_diff_ci(a, b, student=True)}
        else:
            r = _M.mann_whitney_u(a, b)
            if not r:
                return None, "Mann-Whitney U 无定义"
            out = {"statistic_key": "u", "statistic": r["u"], "df": None,
                   "p_two_sided": r["p_two_sided"], "p_normal_approx": r["p_normal_approx"],
                   "effect_size": r["r_effect"], "ci": None, "aux": {"z": r["z"]},
                   "method_note": r["note"]}
        out["columns_used"] = {"group_key": gk, "value_key": vk}
        out["n_groups"] = [len(a), len(b)]
        out["groups"] = groups
        return out, None

    if tname == "anova_oneway":
        if not (gk and vk):
            return None, "缺少分组列或数值列（group_key=%r value_key=%r）" % (gk, vk)
        b = _buckets(rows, gk, vk)
        use = [g for g in (groups or sorted(b)) if g in b]
        if len(use) < 2:
            return None, ("ANOVA 至少需要两组（数据里分组=%s）" % sorted(b))
        r = _M.anova_oneway([b[g] for g in use])
        if not r:
            return None, "ANOVA 无定义（组内平方和为 0 或自由度不足）"
        return {"statistic_key": "f", "statistic": r["f"], "df": (r["df1"], r["df2"]),
                "p_two_sided": r["p_two_sided"], "p_normal_approx": None,
                "effect_size": r["eta_squared"], "ci": None, "groups": use,
                "n_groups": [len(b[g]) for g in use],
                "aux": {"df1": r["df1"], "df2": r["df2"], "eta_squared": r["eta_squared"]},
                "columns_used": {"group_key": gk, "value_key": vk},
                "method_note": r["note"]}, None

    if tname == "kruskal_wallis":
        if not (gk and vk):
            return None, "缺少分组列或数值列（group_key=%r value_key=%r）" % (gk, vk)
        b = _buckets(rows, gk, vk)
        use = [g for g in (groups or sorted(b)) if g in b]
        if len(use) < 2:
            return None, ("Kruskal-Wallis 至少需要两组（数据里分组=%s）" % sorted(b))
        r = _M.kruskal_wallis([b[g] for g in use])
        if not r:
            return None, "Kruskal-Wallis 无定义（样本不足）"
        return {"statistic_key": "H", "statistic": r["H"], "df": r["df"],
                "p_two_sided": r["p_two_sided"], "p_normal_approx": None,
                "effect_size": r["epsilon_squared"], "ci": None, "groups": use,
                "n_groups": r["n_groups"],
                "aux": {"df": r["df"], "epsilon_squared": r["epsilon_squared"],
                        "tie_correction": r["tie_correction"]},
                "columns_used": {"group_key": gk, "value_key": vk},
                "method_note": r["note"]}, None

    if tname in ("pearson_r", "spearman_rho"):
        x_key = test.get("x_key") or test.get("value_key")
        y_key = test.get("y_key") or test.get("value_key_2")
        if not x_key or x_key == vk:
            x_key = vk
        if not y_key:
            others = [c for c in _numeric_cols(rows, x_key)]
            if not others:
                return None, ("相关系数需要两个数值列：analysis 没给 y_key/value_key_2，"
                              "数据里除 %r 外也没有第二个数值列" % x_key)
            y_key = others[0]
        if x_key == y_key:
            return None, "相关系数的两列不能是同一列（%r）" % x_key
        xs, ys = [], []
        for r in rows:
            a, b = num(r.get(x_key)), num(r.get(y_key))
            if a is None or b is None:
                continue
            xs.append(a)
            ys.append(b)
        fn = _M.pearson_r if tname == "pearson_r" else _M.spearman_rho
        r = fn(xs, ys)
        if not r:
            return None, "相关系数无定义（样本不足或有列方差为 0）"
        return {"statistic_key": "r", "statistic": r["r"], "df": r["df"],
                "p_two_sided": r["p_two_sided"], "p_normal_approx": r["p_normal_approx"],
                "effect_size": None, "ci": None, "n_pairs": len(xs),
                "columns_used": {"x_key": x_key, "y_key": y_key}}, None

    if tname == "chi_square":
        ck = test.get("category_key") or test.get("category_key_2") or test.get("col_key")
        if not ck:
            others = [c for c in _categorical_cols(rows, gk)]
            if gk and others:
                ck = others[0]
            else:
                return None, ("卡方需要两个分类列：analysis 没给 category_key，"
                              "数据里也没有第二个分类列（分组列=%r）" % gk)
        if not gk:
            return None, "卡方需要行分类列（group_key）"
        if ck == gk:
            return None, "卡方的两个分类列不能是同一列"
        rowcat, colcat = [], []
        for r in rows:
            a, b = r.get(gk), r.get(ck)
            if a is None or b is None or str(a).strip() == "" or str(b).strip() == "":
                continue
            rowcat.append(str(a))
            colcat.append(str(b))
        rows_lab = sorted(set(rowcat))
        cols_lab = sorted(set(colcat))
        if len(rows_lab) < 2 or len(cols_lab) < 2:
            return None, "卡方至少需要 2×2（实际 %d×%d）" % (len(rows_lab), len(cols_lab))
        ri = {v: i for i, v in enumerate(rows_lab)}
        ci = {v: i for i, v in enumerate(cols_lab)}
        table = [[0] * len(cols_lab) for _ in rows_lab]
        for a, b in zip(rowcat, colcat):
            table[ri[a]][ci[b]] += 1
        r = _M.chi_square(table)
        if not r:
            return None, "卡方无定义（期望频数为 0 或维度不足）"
        return {"statistic_key": "chi2", "statistic": r["chi2"], "df": r["df"],
                "p_two_sided": r["p_two_sided"], "p_normal_approx": None,
                "effect_size": r["cramers_v"], "ci": None,
                "table": table, "row_labels": rows_lab, "col_labels": cols_lab,
                "columns_used": {"group_key": gk, "category_key": ck},
                "aux": {"cramers_v": r["cramers_v"], "min_expected": r["min_expected"]},
                "method_note": r["note"]}, None

    if tname in ("", "descriptive_only"):
        return None, "只做描述统计，没有推断统计量需要复算"
    return None, "未登记的检验名 %r，没有对应的复算实现" % tname



def dataframe_stats(rows, group_key, value_key):
    """按 group_key 分组，对 value_key 做描述统计；返回 {group: stats} 与缺失计数。"""
    groups, missing = {}, 0
    for r in rows:
        v = num(r.get(value_key))
        g = str(r.get(group_key, "")).strip()
        if v is None:
            missing += 1
            continue
        groups.setdefault(g, []).append(v)
    out = {}
    for g, xs in groups.items():
        out[g] = {"n": len(xs), "mean": mean(xs), "sd": sd(xs), "median": median(xs),
                  "min": min(xs), "max": max(xs), "q1": quantile(xs, 0.25), "q3": quantile(xs, 0.75)}
    return out, missing


def causal_language(text: str, design: str):
    """检查结论语言是否超出设计强度。返回 (ok, hits)"""
    t = text or ""
    d = norm(design)
    randomized = any(k in norm(design) for k in [norm(k) for k in DESIGN_CAUSAL_OK])
    hits = []
    for w in CAUSAL_WORDS:
        start = 0
        while True:
            i = t.find(w, start)
            if i < 0:
                break
            ctx = t[max(0, i - 12):i]
            if not any(neg in ctx for neg in NEG_BEFORE):
                hits.append(w)
            start = i + len(w)
    return (randomized or not hits), {"causal_terms": hits, "design_randomized": randomized,
                                      "design_raw": design}


def forbidden_hits(text: str, window: int = 16):
    """冒称统计完成/数据完整等。"""
    pats = ["已完成全部统计", "数据完整无缺失", "已重跑全部分析", "所有假设均已满足",
            "已验证统计显著即可推广", "结论已证因果关系"]
    hits = []
    for p in pats:
        start = 0
        while True:
            i = (text or "").find(p, start)
            if i < 0:
                break
            ctx = text[max(0, i - window):i]
            if not any(neg in ctx for neg in NEG_BEFORE):
                hits.append(p)
            start = i + len(p)
    return hits


def read_json(path, default=None):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig", errors="replace"))
    except Exception:
        return default


def decode_text(raw: bytes, path: str = ""):
    """把文件字节解码为文本，并返回可追溯的编码信息。

    顺序：BOM（UTF-8/UTF-32/UTF-16）→ 无 BOM 的 UTF-16 NUL 分布 → 严格 UTF-8
    → 严格 GB18030（覆盖 GBK/GB2312）→ Big5 → cp1252 → UTF-8 replace 兜底。
    不做静默乱码：返回记录里写明 encoding / encoding_reason，供产物与人工复核。
    """
    raw = raw or b""
    if not raw:
        return {"text": "", "encoding": "empty", "bom": False, "reason": "空文件"}
    if raw.startswith(codecs.BOM_UTF32_LE):
        return {"text": raw[len(codecs.BOM_UTF32_LE):].decode("utf-32-le", "replace"),
                "encoding": "utf-32-le", "bom": True, "reason": "UTF-32LE BOM"}
    if raw.startswith(codecs.BOM_UTF32_BE):
        return {"text": raw[len(codecs.BOM_UTF32_BE):].decode("utf-32-be", "replace"),
                "encoding": "utf-32-be", "bom": True, "reason": "UTF-32BE BOM"}
    if raw.startswith(codecs.BOM_UTF8):
        return {"text": raw[len(codecs.BOM_UTF8):].decode("utf-8", "replace"),
                "encoding": "utf-8", "bom": True, "reason": "UTF-8 BOM"}
    if raw.startswith(codecs.BOM_UTF16_LE):
        return {"text": raw[len(codecs.BOM_UTF16_LE):].decode("utf-16-le", "replace"),
                "encoding": "utf-16-le", "bom": True, "reason": "UTF-16LE BOM"}
    if raw.startswith(codecs.BOM_UTF16_BE):
        return {"text": raw[len(codecs.BOM_UTF16_BE):].decode("utf-16-be", "replace"),
                "encoding": "utf-16-be", "bom": True, "reason": "UTF-16BE BOM"}
    # 无 BOM 的 UTF-16：ASCII 文本每隔一个字节是 NUL
    if len(raw) >= 4 and len(raw) % 2 == 0:
        sample = raw[:min(len(raw), 4096)]
        even_nul = sum(1 for i in range(0, len(sample), 2) if sample[i] == 0)
        odd_nul = sum(1 for i in range(1, len(sample), 2) if sample[i] == 0)
        half = max(1, len(sample) // 2)
        if odd_nul > 0.3 * half and even_nul < 0.05 * half:
            return {"text": raw.decode("utf-16-le", "replace"),
                    "encoding": "utf-16-le", "bom": False, "reason": "无 BOM，按 NUL 字节分布判为 UTF-16LE"}
        if even_nul > 0.3 * half and odd_nul < 0.05 * half:
            return {"text": raw.decode("utf-16-be", "replace"),
                    "encoding": "utf-16-be", "bom": False, "reason": "无 BOM，按 NUL 字节分布判为 UTF-16BE"}
    if b"\x00" in raw[:4096]:
        return {"text": raw.decode("utf-8", "replace"), "encoding": "unknown-binary",
                "bom": False, "reason": "含 NUL 且不是可识别的 UTF-16/32 文本，按 UTF-8 容错读取"}
    for enc, label in (("utf-8", "UTF-8"), ("gb18030", "GB18030/GBK/GB2312"),
                       ("big5", "Big5"), ("cp1252", "cp1252")):
        try:
            return {"text": raw.decode(enc), "encoding": enc, "bom": False,
                    "reason": "严格 %s 解码成功" % label}
        except UnicodeDecodeError:
            continue
    return {"text": raw.decode("utf-8", "replace"), "encoding": "utf-8-replace",
            "bom": False, "reason": "所有严格编码尝试失败，UTF-8 replace 兜底（可能有损坏字符）"}


def read_text_info(path):
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except Exception as e:                                        # noqa: BLE001
        return {"text": "", "encoding": "read_error", "bom": False,
                "reason": "读取失败：%s" % str(e)[:120]}
    return decode_text(raw, path)


def read_text(path):
    return read_text_info(path).get("text", "")


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def parse_table(raw: str):
    """解析分隔符文本为行字典：**首行即表头**（保持既有语义不变）。

    V7 说明：真实 UCI `iris.data` / `wine.data` 等文件没有表头，首行是数据。
    "首行到底是不是表头"必须结合整列的类型一致性判断，因此这一步不在这里做：
    `stats_prep.py` 的 `read_delimited()` 会先做类型一致性检查，
    确认无表头后**自行生成列名**再交给本函数解析成"带表头"的形态。
    这样本函数的行为与旧版逐字相同（旧断言不受影响），新增能力集中在预处理层。
    """
    raw = (raw or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    lines = [l for l in raw.split("\n") if l.strip()]
    delim = "\t" if lines[0].count("\t") > lines[0].count(",") else ","
    header, rows = None, []
    for ln in lines:
        cells, cur, q = [], [], False
        for ch in ln:
            if ch == '"':
                q = not q
            elif ch == delim and not q:
                cells.append("".join(cur))
                cur = []
            else:
                cur.append(ch)
        cells.append("".join(cur))
        cells = [c.strip() for c in cells]
        if header is None:
            header = cells
            continue
        rows.append({header[i]: (cells[i] if i < len(cells) else "") for i in range(len(header))})
    return rows


def split_lines(raw: str):
    """按行切分（去掉空行），供预处理层做表头判定。"""
    return [l for l in (raw or "").replace("\r\n", "\n").split("\n") if l.strip()]


def guess_delimiter(lines):
    """按整份文件里各分隔符的出现次数挑（比只看第一行稳）。支持 , ; \\t |。"""
    if not lines:
        return ","
    counts = {d: sum(ln.count(d) for ln in lines) for d in (",", ";", "\t", "|")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def find_file(input_dir: str, names):
    for n in names:
        for base in ("materials", ""):
            p = os.path.join(input_dir, base, n) if base else os.path.join(input_dir, n)
            if os.path.exists(p):
                return p
    for base in ("materials", ""):
        d = os.path.join(input_dir, base) if base else input_dir
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                low = f.lower()
                for n in names:
                    if n.split(".")[0] in low:
                        return os.path.join(d, f)
    return None
