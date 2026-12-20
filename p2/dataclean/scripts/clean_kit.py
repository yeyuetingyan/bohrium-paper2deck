"""clean_kit.py —— 文献抽取记录清洗的核心原语（确定性，无模型调用）。

设计约束（与题面口径对齐）
------------------------
1. **不改原始数值记录**：换算只产生新列 + 变更记录，原值永远留档。
2. **不敢确认的不许猜**：未知单位、维度不匹配、区间值、歧义同义词 → 进待确认清单。
3. **每个改动可追溯**：变更记录带 rule_id / input_row / from / to / formula。
4. **重复记录 ≠ 重复实验**：只有在判定键（材料+指标+条件+实验）完全一致时才可合并，
   不同实验的相同读数必须保留为两行。
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

VERSION = "clean-kit/1.1"

# ---------------------------------------------------------------- 单位表
# value_in_base = value * factor  (+ offset 用于温度)
# 微符号注意：NFKC 会把 U+00B5(µ) 变成 U+03BC(μ)。`norm_unit_text()` 统一归一到
# U+00B5(µ)，因此 `µg/mL` 与 `μg/mL` 两种写法命中同一条目（canonical 用 µ）。
UNITS = {
    # 浓度（mol/L 为基准）
    "M": ("concentration", 1.0, 0.0),
    "mM": ("concentration", 1e-3, 0.0),
    "µM": ("concentration", 1e-6, 0.0),
    "uM": ("concentration", 1e-6, 0.0),
    "nM": ("concentration", 1e-9, 0.0),
    "pM": ("concentration", 1e-12, 0.0),
    "mmol/L": ("concentration", 1e-3, 0.0),
    # 质量浓度：基准 g/L（mg/mL = 1 g/L；mg/L = µg/mL = 1e-3 g/L；ng/mL = µg/L = 1e-6 g/L）
    "mg/mL": ("mass_conc", 1.0, 0.0),
    "g/L": ("mass_conc", 1.0, 0.0),
    "g/dL": ("mass_conc", 10.0, 0.0),
    "mg/dL": ("mass_conc", 1e-2, 0.0),
    "µg/mL": ("mass_conc", 1e-3, 0.0),
    "ug/mL": ("mass_conc", 1e-3, 0.0),
    "mg/L": ("mass_conc", 1e-3, 0.0),
    "µg/L": ("mass_conc", 1e-6, 0.0),
    "ug/L": ("mass_conc", 1e-6, 0.0),
    "ng/mL": ("mass_conc", 1e-6, 0.0),
    "ng/L": ("mass_conc", 1e-9, 0.0),
    "pg/mL": ("mass_conc", 1e-9, 0.0),
    "pg/L": ("mass_conc", 1e-12, 0.0),
    # 体积（升）
    "L": ("volume", 1.0, 0.0),
    "dL": ("volume", 1e-1, 0.0),
    "mL": ("volume", 1e-3, 0.0),
    "µL": ("volume", 1e-6, 0.0),
    "uL": ("volume", 1e-6, 0.0),
    "nL": ("volume", 1e-9, 0.0),
    # 时间（秒）
    "s": ("time", 1.0, 0.0),
    "min": ("time", 60.0, 0.0),
    "h": ("time", 3600.0, 0.0),
    # 温度（开尔文）
    "K": ("temperature", 1.0, 0.0),
    "°C": ("temperature", 1.0, 273.15),
    "℃": ("temperature", 1.0, 273.15),
    # 压力（帕）
    "Pa": ("pressure", 1.0, 0.0),
    "kPa": ("pressure", 1e3, 0.0),
    "MPa": ("pressure", 1e6, 0.0),
    # 质量（克）
    "g": ("mass", 1.0, 0.0),
    "mg": ("mass", 1e-3, 0.0),
    "µg": ("mass", 1e-6, 0.0),
    "ug": ("mass", 1e-6, 0.0),
    "kg": ("mass", 1e3, 0.0),
    # 长度（米）
    "m": ("length", 1.0, 0.0),
    "mm": ("length", 1e-3, 0.0),
    "µm": ("length", 1e-6, 0.0),
    "um": ("length", 1e-6, 0.0),
    "nm": ("length", 1e-9, 0.0),
    # 比例
    "%": ("ratio", 0.01, 0.0),
    "‰": ("ratio", 0.001, 0.0),
    "fraction": ("ratio", 1.0, 0.0),
    # 无量纲
    "dimensionless": ("dimensionless", 1.0, 0.0),
    "au": ("dimensionless", 1.0, 0.0),
    "a.u.": ("dimensionless", 1.0, 0.0),
}

UNIT_ALIASES = {
    "mol/l": "M", "mol·l-1": "M", "mol l-1": "M", "mm": "mM",
    "um": "µM", "micromolar": "µM", "nm": "nM",
    "mg/ml": "mg/mL", "g/l": "g/L", "ug/ml": "ug/mL",
    "mg/l": "mg/L", "µg/ml": "µg/mL", "µg/l": "µg/L", "ug/l": "ug/L",
    "ng/ml": "ng/mL", "ng/l": "ng/L", "pg/ml": "pg/mL", "pg/l": "pg/L",
    "mmol/l": "mmol/L", "µmol/l": "µM", "umol/l": "µM",
    "nmol/l": "nM", "pmol/l": "pM",
    "ml": "mL", "l": "L", "dl": "dL", "µl": "µL", "ul": "uL", "nl": "nL",
    "hours": "h", "hr": "h", "hrs": "h", "minutes": "min", "seconds": "s",
    "c": "°C", "degc": "°C", "kelvin": "K",
    "mpa": "MPa", "kpa": "kPa",
    "percent": "%", "pct": "%", "permille": "‰",
}

RANGE_SEP = r"(?:–|—|-|~|to|至)"      # 区间分隔（en dash / em dash / 连字符 / ~ / to）
NUM = r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?"


def text(v) -> str:
    return "" if v is None else str(v)


def norm_key(s: str) -> str:
    """字段名/材料名归一：NFKC、小写、去空白与常见分隔符。"""
    s = unicodedata.normalize("NFKC", text(s)).strip().lower()
    s = re.sub(r"[\s_\-·/]+", "", s)
    return s


def norm_unit_text(u) -> str:
    """单位文本归一：NFKC + 两种微符号（µ U+00B5 / μ U+03BC）统一到 µ(U+00B5)。

    NFKC 会把 U+00B5(µ) 规范成 U+03BC(μ)，所以只做 NFKC 会让 UNITS 里的 `µg/mL`
    永远匹配不上；这里把两种写法都归一成 U+00B5 再查表。
    """
    raw = unicodedata.normalize("NFKC", text(u)).strip()
    return raw.replace("\u03bc", "\u00b5")


def norm_unit(u: str):
    """返回 (canonical_unit, dimension, factor, offset) 或 (None, reason)。"""
    if u is None:
        return None, "missing_unit"
    key = norm_unit_text(u).replace(" ", "")
    if key == "":
        return None, "missing_unit"
    if key in UNITS:
        d, f, o = UNITS[key]
        return key, d, f, o
    low = key.lower()
    if low in UNIT_ALIASES:
        k = UNIT_ALIASES[low]
        if k in UNITS:
            d, f, o = UNITS[k]
            return k, d, f, o
    # 复合单位 a/b：要求量与分母都在表内，维度为 a-b
    if "/" in key and key.count("/") == 1:
        a, b = key.split("/")
        ca, da, fa, _, ra = unit_info(a)
        cb, db, fb, _, rb = unit_info(b)
        if ca and cb:
            return f"{ca}/{cb}", f"{da}_per_{db}", (fa / fb), 0.0
    return None, "unknown_unit"


def unit_info(u):
    """安全包装：返回 (canonical, dimension, factor, offset, reason)。失败时 canonical 为 None。"""
    r = norm_unit(u)
    if not isinstance(r, tuple) or len(r) == 2:
        return None, None, None, None, (r[1] if isinstance(r, tuple) else "unknown_unit")
    return r[0], r[1], r[2], r[3], None


# 数值 token（把千分位与小数逗号按单个数字分别归一，避免把区间/± 的分隔符卷进来）
_NUM_TOK_RE = re.compile(r"(\d+(?:[.,]\d+)*)([eE][-+]?\d+)?")


def _fix_num_token(m):
    mant, exp = m.group(1), m.group(2) or ""
    if "," in mant and "." in mant:
        if mant.rfind(",") < mant.rfind("."):
            # 1,234.56（英文：逗号千分位、点小数）
            if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", mant):
                return mant.replace(",", "") + exp
            return mant + exp
        # 1.234,56（欧式：点千分位、逗号小数）
        if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+,\d+", mant):
            return mant.replace(".", "").replace(",", ".") + exp
        return mant + exp
    if "," in mant:
        # 1,234 / 12,345,678 = 千分位；0,85 / 23,4 = 小数逗号
        if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+", mant):
            return mant.replace(",", "") + exp
        if mant.count(",") == 1:
            return mant.replace(",", ".") + exp
        return mant + exp
    return mant + exp


def parse_number(v):
    """解析数值/区间/±。返回 dict：
    {kind: 'scalar'|'range'|'pm'|'missing'|'text', low, high, mid, raw, note}
    区间与 ± **不自动取中值**，交给调用方决定（默认进待确认）。"""
    raw = text(v).strip()
    if raw == "":
        return {"kind": "missing", "raw": raw}
    s = unicodedata.normalize("NFKC", raw)
    # 千分位 vs 小数逗号：逐个数字 token 归一（"1,234" -> 1234；"23,4" -> 23.4）
    s = _NUM_TOK_RE.sub(_fix_num_token, s)
    m = re.match(rf"^\s*({NUM})\s*±\s*({NUM})\s*$", s)
    if m:
        c = float(m.group(1))
        d = float(m.group(2))
        return {"kind": "pm", "mid": c, "plus": d, "low": c - d, "high": c + d, "raw": raw}
    m = re.match(rf"^\s*({NUM})\s*{RANGE_SEP}\s*({NUM})\s*$", s)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        if a > b:
            a, b = b, a
        return {"kind": "range", "low": a, "high": b, "mid": (a + b) / 2, "raw": raw}
    m = re.match(rf"^\s*(?:≈|~|about|approx\.?)?\s*({NUM})\s*$", s, re.I)
    if m:
        return {"kind": "scalar", "value": float(m.group(1)), "raw": raw}
    m = re.match(rf"^\s*({NUM})\s*$", s)
    if m:
        return {"kind": "scalar", "value": float(m.group(1)), "raw": raw}
    return {"kind": "text", "raw": raw}


def split_value_unit(raw, allowed_flat=None):
    """把「数值表达式 + 已知单位后缀」拆成 (数值文本, 单位原文)。

    只拆前后都能验证的单元格：前半段必须能被 parse_number 解析为
    scalar/range/pm，后半段必须是单位表/白名单里的已知单位。
    典型：`23.4%`、`1.15 V`、`24.8 ± 0.3 mA/cm2`、`1.10–1.20 V`、`3.2e16 cm-3`。
    不猜未知后缀，也不处理带单位列但后缀冲突的单元格（调用方决定是否报冲突）。
    """
    s = text(raw).strip()
    if not s:
        return "", ""
    if parse_number(s).get("kind") in ("scalar", "range", "pm", "missing"):
        return s, ""
    toks = set(UNITS)
    for k, v in UNIT_ALIASES.items():
        toks.add(k)
        toks.add(v)
    for u in allowed_flat or ():
        u = text(u).strip()
        if u:
            toks.add(u)
            toks.add(u.replace("µ", "μ"))
            toks.add(u.replace("μ", "µ"))
    for tok in sorted(toks, key=len, reverse=True):
        if not tok or len(s) <= len(tok) or not s.endswith(tok):
            continue
        prefix = s[:-len(tok)].strip()
        if not prefix:
            continue
        # 单位后缀不能紧贴在一个更长的单词中（例如材料名 MAPbI3 末尾的 I3）。
        # 允许数字或空白结尾，也允许 `)`/`]` 这类数值表达式的右括号。
        prev = s[-len(tok) - 1]
        if prev.isalnum() and tok[0].isalpha() and tok not in ("%", "‰"):
            # 只有当前缀本身能解析成数值表达式时，才允许 `23.4V` 这种紧贴写法；
            # 这同时排除 `MAPbI3` 这类非数值文本。
            if parse_number(prefix).get("kind") not in ("scalar", "range", "pm"):
                continue
        p = parse_number(prefix)
        if p.get("kind") in ("scalar", "range", "pm"):
            return prefix, s[-len(tok):]
    return "", ""


def convert(value: float, from_unit: str, to_unit: str):
    """换算并返回 (value, formula) 或 (None, reason)。

    修：原实现直接解包 `norm_unit()` 的返回值，遇到无法识别的单位（返回 2 元组）
    会 `ValueError` 崩掉而不是返回原因；这里统一走 `unit_info()` 的安全包装。
    """
    fu, fd, ff, fo, fr = unit_info(from_unit)
    tu, td, tf, to, tr = unit_info(to_unit)
    if not fu:
        return None, fr or "unknown_unit"
    if not tu:
        return None, tr or "unknown_unit"
    if fd != td:
        return None, "unit_dimension_mismatch"
    base = value * ff + fo
    out = (base - to) / tf
    formula = f"({value} * {ff}{' + ' + str(fo) if fo else ''} {'- ' + str(to) if to else ''}) / {tf}"
    return out, formula


def convert_interval(parsed, from_unit: str, to_unit: str):
    """把 range / pm 值按**仿射变换**换算到目标单位。

    换算函数是 f(x) = (ff*x + fo - to) / tf = slope*x + intercept。
    - range [lo, hi] -> [min(f(lo), f(hi)), max(f(lo), f(hi))]
    - pm c ± d -> f(c) ± |slope|*d（偏移 b 不进入宽度；不能用点值简单缩放代替）
    返回 (dict, formula) 或 (None, reason)。不修改原值，由调用方决定是否落表。
    """
    fu, fd, ff, fo, fr = unit_info(from_unit)
    tu, td, tf, to, tr = unit_info(to_unit)
    if not fu:
        return None, fr or "unknown_unit"
    if not tu:
        return None, tr or "unknown_unit"
    if fd != td:
        return None, "unit_dimension_mismatch"
    kind = (parsed or {}).get("kind")
    if kind not in ("range", "pm"):
        return None, "not_interval"
    slope = ff / tf
    intercept = (fo - to) / tf
    expr = f"{ff:g}*x"
    if fo:
        expr += f" + {fo:g}"
    if to:
        expr += f" - {to:g}"
    base_form = f"f(x)=({expr}) / {tf:g}"
    def _fmt(x):
        return f"{round_sig(float(x), 6):g}"
    if kind == "pm":
        mid = float(parsed.get("mid"))
        plus = abs(float(parsed.get("plus", 0.0)))
        c2 = slope * mid + intercept
        d2 = abs(slope) * plus
        out = {"kind": "pm", "mid": c2, "plus": d2, "low": c2 - d2, "high": c2 + d2}
        formula = (f"{base_form}; pm c±d -> f(c)±|{slope:g}|*d; "
                   f"[{_fmt(parsed.get('low'))},{_fmt(parsed.get('high'))}] -> "
                   f"[{_fmt(out['low'])}, {_fmt(out['high'])}]")
    else:
        lo = slope * float(parsed.get("low")) + intercept
        hi = slope * float(parsed.get("high")) + intercept
        if lo > hi:
            lo, hi = hi, lo
        out = {"kind": "range", "low": lo, "high": hi, "mid": (lo + hi) / 2,
               "plus": (hi - lo) / 2}
        formula = (f"{base_form}; "
                   f"[{_fmt(parsed.get('low'))},{_fmt(parsed.get('high'))}] -> "
                   f"[{_fmt(out['low'])}, {_fmt(out['high'])}]")
    return out, formula


def round_sig(value: float, digits: int = 6) -> float:
    """保留有效位，避免 0.30000000000000004 之类的噪声。"""
    if value == 0:
        return 0.0
    from math import floor, log10
    d = digits - 1 - int(floor(log10(abs(value))))
    return round(value, max(0, d))


# ---------------------------------------------------------------- IO


def read_json(path, default=None):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig", errors="replace"))
    except Exception:
        return default


def read_json_checked(path):
    """区分「文件不存在」与「文件存在但坏了」。返回 (obj, error)。

    文件不存在 → (None, None)；存在但读不了/不是合法 JSON → (None, reason)。
    调用方（如 decisions.json）据此把损坏的声明记进 declaration_problems，而不是静默当 {}。
    """
    if not os.path.exists(path):
        return None, None
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        return None, f"read_error:{type(e).__name__}"
    try:
        return json.loads(raw.decode("utf-8-sig", errors="replace")), None
    except Exception as e:
        return None, f"json_error:{e}"[:200]


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8-sig", errors="replace")
    except Exception:
        return ""


# ---------------------------------------------------------------- 缺失哨兵
# 缺失哨兵识别（R12）：识别为一律**不填补**，保持缺失语义。
# 前三条是题面点名的数值哨兵；文本哨兵覆盖各数据库导出的常见写法。
SENTINELS_DEFAULT = (
    "-999", "-9999", "-99999",
    "n.d.", "n.d", "nd", "n.d. (not detected)",
    "n/a", "#n/a", "#na", "na", "nan", "null", "none", "nil",
    "-", "--", "—", "?", "", ".",
    "missing", "not reported", "not reported.", "n.r.", "nr",
    "未报告", "未检出", "缺失", "无", "不详",
)
SENTINEL_NUMBERS_DEFAULT = (-999.0, -9999.0, -99999.0)


def is_sentinel(v, extra=()):
    """判断一个单元格是否命中缺失哨兵表。

    返回 (hit: bool, token: str)。token 是命中的原文（用于证据与待确认清单）。
    只做**表内精确匹配** + 数值哨兵精确等价，不做模糊猜测（R12 的适用条件）。
    """
    raw = text(v)
    s = unicodedata.normalize("NFKC", raw).strip()
    s = s.strip('"').strip("'").strip()
    low = s.lower()
    pool = {x.lower() for x in SENTINELS_DEFAULT}
    nums = set(SENTINEL_NUMBERS_DEFAULT)
    for x in extra or ():
        xs = unicodedata.normalize("NFKC", text(x)).strip()
        pool.add(xs.lower())
        try:
            nums.add(float(xs))
        except Exception:
            pass
    if low in pool:
        return True, s
    try:
        f = float(low)
    except Exception:
        return False, ""
    return (True, s) if f in nums else (False, "")


def split_lines(raw: bytes):
    """按 CRLF / CR / LF 切行，保留原始字节、行尾类型与绝对字节偏移。"""
    lines = []
    i, n, ln = 0, len(raw), 0
    while i < n:
        start = i
        while i < n and raw[i] not in (0x0A, 0x0D):
            i += 1
        body = raw[start:i]
        eol = "NONE"
        if i < n:
            if raw[i] == 0x0D and i + 1 < n and raw[i + 1] == 0x0A:
                eol, i = "CRLF", i + 2
            elif raw[i] == 0x0D:
                eol, i = "CR", i + 1
            else:
                eol, i = "LF", i + 1
        ln += 1
        lines.append({"line": ln, "body": body, "eol": eol, "byte_offset": start})
    return lines


def split_csv_cells(text: str, delim: str = ","):
    """按引号规则切分**一条逻辑记录**的单元格（引号内的分隔符与换行都不切）。"""
    cells, cur, q = [], [], False
    for ch in text:
        if ch == '"':
            q = not q
        elif ch == delim and not q:
            cells.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    cells.append("".join(cur))
    return [c.strip() for c in cells]


def scan_csv_records(lines):
    """把物理行拼成**逻辑记录**（RFC4180：引号字段可以跨行）。

    输入 [ (行号, 行文本), ... ]（行尾已归一为 \\n），返回
    [{"start_line", "end_line", "lines": [行号...], "text": 原始文本, "unterminated": bool}]。

    为什么必须按记录而不是按行解析：`"line one\\nline two"` 是**一条**合法记录，
    按行切会把续行当成新记录 —— 那正是「幽灵行」的来源（V11）。
    """
    recs, buf, in_q, start = [], [], False, None
    for no, text in lines:
        if start is None and not in_q and not text.strip():
            continue                      # 引号外的空行：跳过，不产生记录
        if start is None:
            start = no
        buf.append((no, text))
        for ch in text:
            if ch == '"':
                in_q = not in_q           # `""` 翻两次 = 不变，天然支持转义引号
        if not in_q:
            recs.append({"start_line": start, "end_line": buf[-1][0],
                         "lines": [b[0] for b in buf],
                         "text": "\n".join(b[1] for b in buf), "unterminated": False})
            buf, start = [], None
    if buf:
        recs.append({"start_line": start, "end_line": buf[-1][0],
                     "lines": [b[0] for b in buf],
                     "text": "\n".join(b[1] for b in buf), "unterminated": True})
    return recs


def csv_delimiter(first_line: str) -> str:
    """按表头中出现次数最多的候选分隔符判断（逗号/制表符/分号）。

    保留旧的逗号、制表符行为；新增分号 CSV（也用于带小数逗号的欧式表）。
    平票时优先逗号，其次制表符，避免普通说明文字里的分号误判。
    """
    counts = {
        ",": first_line.count(","),
        "\t": first_line.count("\t"),
        ";": first_line.count(";"),
    }
    best = max(counts, key=lambda d: (counts[d], d == ",", d == "\t"))
    return best if counts[best] > 0 else ","


def parse_csv_lines(raw: str):
    """带行号的 CSV 解析（RFC4180：引号字段可跨行）：返回 (header, rows)。

    rows 里每项是 {"line": 起始行号(1 起，表头为 1), "lines": [覆盖的物理行],
    "cells": {列名: 值}, "cells_list": [...], "multiline": bool}。
    行号用于把变更/故障证据回溯到输入的物理行（R09 可追溯导出）；
    `lines` 让"某物理行上的故障 → 属于哪条记录"在跨行字段里也能对上。
    """
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    phys = list(enumerate(raw.split("\n"), 1))
    first = next((t for _n, t in phys if t.strip()), "")
    delim = csv_delimiter(first)
    header, rows = None, []
    for rec in scan_csv_records(phys):
        cells = split_csv_cells(rec["text"], delim)
        if header is None:
            header = cells
            continue
        rows.append({
            "line": rec["start_line"],
            "lines": rec["lines"],
            "multiline": rec["end_line"] != rec["start_line"],
            "cells_list": cells,
            "cells": {header[j]: (cells[j] if j < len(cells) else "") for j in range(len(header))},
        })
    return header or [], rows


def parse_csv(raw: str):
    """极简 CSV（逗号或制表符；引号内的分隔符与换行都不切）。返回 list[dict]。

    现在委托给 `parse_csv_lines`（按 RFC4180 逻辑记录解析），
    这样"跨行引号字段"不会被切成两条记录。
    """
    _header, rows = parse_csv_lines(raw)
    return [r["cells"] for r in rows]
