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

VERSION = "clean-kit/1.0"

# ---------------------------------------------------------------- 单位表
# value_in_base = value * factor  (+ offset 用于温度)
UNITS = {
    # 浓度（mol/L 为基准）
    "M": ("concentration", 1.0, 0.0),
    "mM": ("concentration", 1e-3, 0.0),
    "µM": ("concentration", 1e-6, 0.0),
    "uM": ("concentration", 1e-6, 0.0),
    "μM": ("concentration", 1e-6, 0.0),
    "nM": ("concentration", 1e-9, 0.0),
    "pM": ("concentration", 1e-12, 0.0),
    # 质量浓度：mg/mL = g/L
    "mg/mL": ("mass_conc", 1.0, 0.0),
    "g/L": ("mass_conc", 1.0, 0.0),
    "µg/mL": ("mass_conc", 1e-3, 0.0),
    "ug/mL": ("mass_conc", 1e-3, 0.0),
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
    "fraction": ("ratio", 1.0, 0.0),
    # 无量纲
    "dimensionless": ("dimensionless", 1.0, 0.0),
    "au": ("dimensionless", 1.0, 0.0),
    "a.u.": ("dimensionless", 1.0, 0.0),
}

UNIT_ALIASES = {
    "mol/l": "M", "mol·l-1": "M", "mol l-1": "M", "mm": "mM",
    "μm": "µM", "um": "µM", "micromolar": "µM", "nm": "nM",
    "mg/ml": "mg/mL", "g/l": "g/L", "ug/ml": "ug/mL",
    "hours": "h", "hr": "h", "hrs": "h", "minutes": "min", "seconds": "s",
    "c": "°C", "degc": "°C", "kelvin": "K",
    "mpa": "MPa", "kpa": "kPa",
    "percent": "%", "pct": "%", "‰": "‰",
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


def norm_unit(u: str):
    """返回 (canonical_unit, dimension, factor, offset) 或 (None, reason)。"""
    if u is None:
        return None, "missing_unit"
    raw = unicodedata.normalize("NFKC", text(u)).strip()
    if raw == "":
        return None, "missing_unit"
    key = raw.replace(" ", "")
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


def parse_number(v):
    """解析数值/区间/±。返回 dict：
    {kind: 'scalar'|'range'|'pm'|'missing'|'text', low, high, mid, raw, note}
    区间与 ± **不自动取中值**，交给调用方决定（默认进待确认）。"""
    raw = text(v).strip()
    if raw == "":
        return {"kind": "missing", "raw": raw}
    s = unicodedata.normalize("NFKC", raw)
    s = s.replace(",", ".")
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


def convert(value: float, from_unit: str, to_unit: str):
    """换算并返回 (value, formula) 或 (None, reason)。"""
    fu, fd, ff, fo = norm_unit(from_unit)
    tu, td, tf, to = norm_unit(to_unit)
    if not fu:
        return None, fd
    if not tu:
        return None, td
    if fd != td:
        return None, "unit_dimension_mismatch"
    base = value * ff + fo
    out = (base - to) / tf
    formula = f"({value} * {ff}{' + ' + str(fo) if fo else ''} {'- ' + str(to) if to else ''}) / {tf}"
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


def parse_csv(raw: str):
    """极简 CSV（逗号或制表符；引号内的分隔符不切）。返回 list[dict]。"""
    raw = raw.replace("\r\n", "\n").strip()
    if not raw:
        return []
    lines = [ln for ln in raw.split("\n") if ln.strip()]
    delim = "\t" if lines[0].count("\t") > lines[0].count(",") else ","
    rows = []
    header = None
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
