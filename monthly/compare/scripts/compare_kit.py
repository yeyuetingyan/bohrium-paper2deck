"""compare_kit.py —— 多文档比较的原语（确定性）。

核心思想
--------
1. 每篇文档先切成**段**并给段号（`p001`…），所有取值必须落在"文档 + 段"上。
2. 比较前先做**可比性体检**：任务 / 指标 / 单位 / 材料 / 污染物 / 预算。
   不通过就不能做汇总，只能并列 + 标注原因。
3. **不可比与未报告的东西必须保留**，不许为了凑一张整齐的表而丢掉它们。
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

VERSION = "compare-kit/1.0"

COMPARE_DIMS = ["task", "metric", "units", "material", "pollutant", "budget"]
VERDICTS = ["comparable", "partially_comparable", "not_comparable"]
CAUSES = ["dataset", "condition", "unit", "material", "metric_definition",
          "budget", "population", "unreported"]

NUM_UNIT_RE = re.compile(
    r"(?P<value>[-+]?\d+(?:\.\d+)?)\s*(?P<unit>%|‰|mg/L|mg/mL|µg/L|ug/L|ng/L|g/L|mmol/L|mol/L|µM|uM|mM|nM|M|"
    r"mg/kg|µg/kg|ng/g|h|min|s|d|day|days|K|°C|℃|Pa|kPa|MPa|ppm|ppb|mL|L|g|mg|µg|ug|kg|"
    r"cm|mm|µm|um|nm|kJ|J|kWh|kWh/m3|m3)?",
    re.I,
)
SENT_SPLIT = re.compile(r"(?<=[。！？.!?])\s*")


def norm(s: str) -> str:
    """比对用：NFKC、小写、去空白与标点。"""
    t = unicodedata.normalize("NFKC", s or "").lower()
    t = re.sub(r"[\s\u3000]+", "", t)
    t = re.sub(r"[，。；：、！？,.;:!?'\"“”‘’（）()\[\]{}—\-…·/\\]+", "", t)
    return t


def paragraphs(text: str):
    """按空行/换行分段；段内保留原文，段号 p001 起。"""
    text = (text or "").replace("\r\n", "\n")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    if len(blocks) <= 1:
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        blocks = lines or []
    out = []
    for i, b in enumerate(blocks, 1):
        out.append({"paragraph_id": f"p{i:03d}", "text": b})
    return out


def numbers_with_unit(text: str):
    """抽取"数值 + 单位"，返回 [{value, unit, span}]。没有单位的数值也返回（unit 为空）。"""
    out = []
    for m in NUM_UNIT_RE.finditer(text or ""):
        unit = (m.group("unit") or "").strip()
        if not unit and re.fullmatch(r"(19|20)\d{2}", m.group("value")):
            continue  # 年份
        out.append({"value": m.group("value"), "unit": unit, "span": m.group(0)})
    return out


def quote_in_paragraph(quote: str, paragraph: str) -> bool:
    q = norm(quote)
    p = norm(paragraph)
    if not q:
        return False
    if q in p:
        return True
    # 允许引用跨句但必须是段内连续片段：逐词切分后要求顺序出现
    parts = [x for x in re.split(r"\s+", quote.strip()) if x]
    if len(parts) > 1:
        idx = 0
        for part in parts:
            j = paragraph.find(part, idx)
            if j < 0:
                return False
            idx = j + len(part)
        return True
    return False


def ofield(doc: dict, keys, default=None):
    for k in keys:
        if k in doc and doc[k] not in (None, ""):
            return doc[k]
    return default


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
