"""statkit.py —— 统计分析与结果解读的原语（确定性，仅用标准库 + numpy）。

设计原则
--------
1. **数字都要有出处**：每个报告出来的统计量必须能从输入数据复算，或指向已给出的值。
2. **前提要检查**：样本量、缺失、组内方差、多重比较 —— 检查不过就降级结论，不许硬报 P 值。
3. **口径要一致**：数据缺失策略（成对删除/列表删除/不处理）必须声明并被遵守。
4. **结论不许超出设计**：非随机/观察性设计的组间差异只能说关联，不许说因果。
"""

from __future__ import annotations

import json
import math
import os
import re
import unicodedata

VERSION = "statkit/1.0"

TESTS = ["welch_t", "student_t", "mann_whitney_u", "anova_oneway", "chi_square",
         "pearson_r", "spearman_rho", "descriptive_only"]
CAUSAL_WORDS = ["导致", "引起", "使得", "因为", "由于", "造成", "疗效", "证明有效", "causes", "leads to"]
ASSOC_WORDS = ["相关", "关联", "伴随", "观察到的差异", "association", "correlat"]
DESIGN_CAUSAL_OK = ["randomized", "rct", "随机对照", "随机化", "intervention"]
NEG_BEFORE = ("未", "不", "非", "无", "没有", "不能", "无法", "尚未")


def norm(s: str) -> str:
    t = unicodedata.normalize("NFKC", s or "").lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


def num(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = unicodedata.normalize("NFKC", str(v)).strip().replace(",", "")
    m = re.match(r"^[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$", s)
    return float(s) if m else None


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
    """Welch t 检验 + 自由度 + 双侧 p（用正态近似算 p，样本量小时在结果里标注局限）。"""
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
    p = 2 * (1 - _norm_cdf(abs(t))) if df > 30 else None
    pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / max(1, na + nb - 2))
    d = (ma - mb) / pooled if pooled else None
    return {"test": "welch_t", "t": t, "df": df, "p_two_sided": p,
            "effect_size_cohens_d": d,
            "p_note": "df>30 时用正态近似；小样本请用精确 t 分布" if p is not None else "df<=30，未给 p，需精确方法"}


def _norm_cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def fisher_ci_for_p(p, n):
    """给出 P 值与样本量时，粗略估计 95% CI 的可用性提示（不做精确反解）。"""
    return {"p": p, "n": n, "note": "置信区间应由原始数据计算；仅有 P 值时不能反推"}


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


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8-sig", errors="replace")
    except Exception:
        return ""


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def parse_table(raw: str):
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
