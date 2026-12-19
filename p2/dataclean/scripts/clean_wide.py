#!/usr/bin/env python3
"""clean_wide.py —— 宽表自动投影（宽表 → 长表）与可逆性账本。

问题：现场表有时不是「每行一个读数」的长表，而是一列一个指标（如
`material, PCE (%), Voc (V), Jsc (mA/cm2), FF (%)`）。旧版 clean_prep 会把
这些指标列全部扔进 `unmapped`，导致没有 `value` 字段、QC 无法按指标执行。

本模块只做确定性投影：
  - 只有「没有 metric/value 列 + 至少两个可识别指标列 + 至少一个行标识/元数据列」
    时才判定为宽表；
  - 指标列可由字典指标名/别名（含常见缩写）命中，也可由列头 + 数值列形态识别；
  - 单位只从列头括号、单元格后缀、行内 unit 列或字典明确声明的唯一单位取值，
    并记录来源；不猜单位、不改原值；
  - 投影为长表行，保留 `source_row` / `source_line` / 原指标列 / 原值；
    原宽表完整快照由 clean_prep 写到 `work/wide_table.json`，可据此复原；
  - 无法可靠判定时返回 None，不强行投影。
"""

from __future__ import annotations

import math
import re
import unicodedata

import clean_kit as K

# 行标识/元数据列识别的附加别名（仍按 field-map 的规范字段归一）
_ID_LIKE_HEADER_RE = re.compile(
    r"^(?:id|idx|index|row|row[_-]?id|no|number|sample[_-]?id|run|run[_-]?id|"
    r"batch|group|label|name|material|sample|compound|substance|"
    r"编号|序号|样品|材料|物质|批次|组别|名称)$", re.I)

# pandas/matrix 导出的匿名索引列：既不是指标，也不应当作数值列投影
_INDEX_LIKE_HEADER_RE = re.compile(
    r"^(?:unnamed(?::?\s*\d+)?|index|idx|row\.?names?|#|__index.*)$", re.I)

# 这些列即使全为数值，也更像维度/元数据；若未命中字典别名，不当作指标列
_DIMENSION_HEADER_RE = re.compile(
    r"(?:^|[_\s-])(?:year|date|time|timestamp|id|idx|index|no|number|row|"
    r"sample|batch|group|rep|replicate|order|position)(?:$|[_\s-])|"
    r"年份|年度|日期|时间|编号|序号|组别|批次|重复", re.I)

_HEADER_UNIT_RE = re.compile(
    r"^(.*?)\s*[\(\[（]\s*([^()\[\]（）]+?)\s*[\)\]）]\s*$")
_CELL_UNIT_RE = re.compile(
    r"^(.*?)(?:\s*)(%|‰|°C|℃|°F|[A-Za-zµμΩ][A-Za-z0-9µμΩ/·.^ -]{0,24})$")


def _norm(s):
    return K.norm_key(unicodedata.normalize("NFKC", str(s or "")).strip())


def _allowed_flat(allowed_units):
    out = set()
    if isinstance(allowed_units, dict):
        for us in allowed_units.values():
            for u in us or []:
                out.add(_norm(u))
    elif isinstance(allowed_units, (list, tuple)):
        for u in allowed_units:
            out.add(_norm(u))
    return out


def unit_valid(unit, allowed_flat=None):
    """单位是否被已知单位表/白名单识别；不把任意文字当单位。"""
    u = str(unit or "").strip()
    if not u:
        return False
    if _norm(u) in (allowed_flat or set()):
        return True
    cu, _dim, _factor, _offset, _reason = K.unit_info(u)
    return bool(cu)


def _split_header_unit(header, allowed_flat):
    h = K.text(header).strip()
    m = _HEADER_UNIT_RE.match(h)
    if m:
        label, unit = m.group(1).strip(), m.group(2).strip()
        if label and unit_valid(unit, allowed_flat):
            return label, unit, "header"
    return h, "", None


def _is_numericish(value, allowed_flat):
    raw = K.text(value).strip()
    if raw == "":
        return True  # 缺失仍属于数值列中的缺失
    if K.is_sentinel(raw)[0]:
        return True
    parsed = K.parse_number(raw)
    if parsed.get("kind") in ("scalar", "range", "pm", "missing"):
        return True
    # 单元格自带单位：尝试把尾部合法单位拆掉再解析
    m = _CELL_UNIT_RE.match(raw)
    if m:
        prefix, unit = m.group(1).strip(), m.group(2).strip()
        if prefix and unit_valid(unit, allowed_flat):
            p2 = K.parse_number(prefix)
            if p2.get("kind") in ("scalar", "range", "pm", "missing"):
                return True
    return False


def _split_cell_unit(raw, header_unit, allowed_flat):
    """返回 (value_text, unit, unit_source)。只拆「数值表达式 + 已知单位」。"""
    s = K.text(raw).strip()
    if not s:
        return "", header_unit or "", ("header" if header_unit else None)
    if header_unit:
        m = _CELL_UNIT_RE.match(s)
        if m:
            prefix, unit = m.group(1).strip(), m.group(2).strip()
            if prefix and unit_valid(unit, allowed_flat):
                if _norm(unit) == _norm(header_unit) or _norm(unit) in (
                        _norm(K.unit_info(header_unit)[0] or ""),):
                    return prefix, header_unit, "header"
        return s, header_unit, "header"
    m = _CELL_UNIT_RE.match(s)
    if m:
        prefix, unit = m.group(1).strip(), m.group(2).strip()
        if prefix and unit_valid(unit, allowed_flat):
            p = K.parse_number(prefix)
            if p.get("kind") in ("scalar", "range", "pm", "missing"):
                return prefix, unit, "cell"
    return s, "", None


def _build_alias(dictionary, metric_abbrev=None):
    """字典指标名 + 已知缩写 → 规范指标名。"""
    alias = {}
    metrics = (dictionary or {}).get("metric_list") or []
    by_name = {}
    for ent in metrics:
        name = str(ent.get("metric") or "").strip()
        if not name:
            continue
        by_name[_norm(name)] = ent
        alias[_norm(name)] = name
        for key in ("aliases", "alias", "synonyms", "synonym", "abbreviation",
                    "abbrev", "short_name", "别名", "缩写"):
            v = ent.get(key)
            if isinstance(v, str):
                alias.setdefault(_norm(v), name)
            elif isinstance(v, (list, tuple)):
                for x in v:
                    alias.setdefault(_norm(x), name)
    # clean_prep 的 METRIC_ABBREV: {abbrev: (full name, ...)}
    for ab, fulls in (metric_abbrev or {}).items():
        fulls = fulls if isinstance(fulls, (list, tuple)) else (fulls,)
        full_keys = {_norm(x) for x in fulls}
        for k, name in list(alias.items()):
            if k in full_keys or _norm(ab) == k:
                alias.setdefault(_norm(ab), name)
                for fk in full_keys:
                    alias.setdefault(fk, name)
        # 字典里没有全称时也把缩写映射到第一个全称，便于无字典宽表
        if _norm(ab) not in alias:
            for x in fulls:
                if K.text(x).strip():
                    alias.setdefault(_norm(ab), K.text(x).strip())
                    break
    return alias, by_name


def _dict_unit(entry):
    if not isinstance(entry, dict):
        return ""
    allowed = entry.get("allowed_units") or []
    canon = K.text(entry.get("canonical_unit")).strip()
    if len(allowed) == 1 and K.text(allowed[0]).strip():
        return K.text(allowed[0]).strip()
    return canon


def detect_project(header, raw_rows, mapping, dictionary, allowed_units=None,
                   metric_abbrev=None, fields=None):
    """若判定为宽表，返回投影结果；否则返回 None。

    header/raw_rows 保持 clean_prep 的原始结构：
      raw_rows[i] = {"line":..., "cells": {原列名: 文本}, "lines":..., ...}
    mapping = 原始列名 → 规范字段（clean_prep 先用 field-map 试算）。
    """
    if not header or not raw_rows or not isinstance(mapping, dict):
        return None
    columns = [c for c in header if c not in ("", None)]
    if len(columns) < 3:
        return None
    mapped_fields = set(mapping.values())
    # 标准长表：已有 metric + value 列，绝不投影
    if "metric" in mapped_fields and "value" in mapped_fields:
        return None

    allowed_flat = _allowed_flat(allowed_units)
    alias, dict_by_name = _build_alias(dictionary, metric_abbrev)

    meta_cols = []       # [(col, field)]
    unit_col = None
    for c in columns:
        f = mapping.get(c)
        if f in ("metric", "value"):
            continue
        if f == "unit":
            unit_col = unit_col or c
            continue
        if f:
            meta_cols.append((c, f))

    # 没有任何映射到规范字段的行标识/元数据列时，允许首列是明显的 ID 列。
    if not meta_cols:
        for c in columns:
            vals = [K.text(rr.get("cells", {}).get(c)).strip() for rr in raw_rows]
            nonempty = [v for v in vals if v]
            if not nonempty:
                continue
            if _ID_LIKE_HEADER_RE.match(K.text(c).strip()):
                meta_cols.append((c, "material"))
                break
    if not meta_cols:
        return None

    # 识别指标列
    metric_cols, ignored = [], []
    meta_col_names = {c for c, _ in meta_cols}
    for c in columns:
        if c in meta_col_names or c == unit_col:
            continue
        if _INDEX_LIKE_HEADER_RE.match(K.text(c).strip()) and not alias.get(_norm(c)):
            ignored.append({"column": c, "reason": "index_like_header"})
            continue
        label, h_unit, h_src = _split_header_unit(c, allowed_flat)
        norm_label = _norm(label)
        norm_col = _norm(c)
        matched = alias.get(norm_label) or alias.get(norm_col)
        vals = [K.text(rr.get("cells", {}).get(c)).strip() for rr in raw_rows]
        nonempty = [v for v in vals if v]
        n_num = sum(1 for v in nonempty if _is_numericish(v, allowed_flat))
        looks_numeric = bool(nonempty) and n_num >= max(1, math.ceil(len(nonempty) * 0.6))
        if not matched:
            if _DIMENSION_HEADER_RE.search(K.text(c).strip()):
                ignored.append({"column": c, "reason": "dimension_header"})
                continue
            if _ID_LIKE_HEADER_RE.match(K.text(c).strip()):
                # 首列 ID 已在上面转成 material；其余 ID 列是元数据，不进入指标
                # 除非它像指标名。保留原列到 wide_table 快照即可。
                ignored.append({"column": c, "reason": "id_like_header"})
                continue
            if not looks_numeric:
                ignored.append({"column": c, "reason": "non_numeric_column"})
                continue
            metric_name = label
            metric_source = "numeric_header"
        else:
            metric_name = str(matched).strip()
            metric_source = "dictionary_alias"

        entry = dict(dict_by_name.get(_norm(metric_name)) or {})
        dict_unit = _dict_unit(entry)
        metric_cols.append({
            "column": c,
            "header": c,
            "metric": metric_name,
            "source_label": label,
            "metric_source": metric_source,
            "header_unit": h_unit,
            "unit_source": h_src,
            "dictionary_unit": dict_unit,
            "dictionary_match": bool(entry),
            "nonempty": len(nonempty),
            "numericish": n_num,
        })

    # 宽表至少要两个指标列；只有一个指标列通常不是宽表，硬转会把别的列吃掉。
    if len(metric_cols) < 2:
        return None

    # 同名指标列去重：若两个列投影出同一规范指标名，保留原名并用列头后缀区分，
    # 防止下游按 metric 查询时把两个不同列合并。
    counts = {}
    for m in metric_cols:
        counts[m["metric"]] = counts.get(m["metric"], 0) + 1
    if any(v > 1 for v in counts.values()):
        for m in metric_cols:
            if counts.get(m["metric"], 0) > 1:
                suffix = m["header"].strip()
                m["metric"] = f"{m['metric']} [{suffix}]"

    # 投影表头顺序：元数据字段按原列顺序，再 metric/value/unit
    proj_header = []
    for _c, f in meta_cols:
        if f not in proj_header:
            proj_header.append(f)
    proj_header += ["metric", "value", "unit"]
    # 去掉重复项（极端情况下映射冲突）
    seen = set()
    proj_header = [h for h in proj_header if not (h in seen or seen.add(h))]

    proj_rows = []
    for ri, rr in enumerate(raw_rows):
        src_cells = rr.get("cells", {}) or {}
        base = {}
        for c, f in meta_cols:
            if f not in base or (not base.get(f) and src_cells.get(c) not in ("", None)):
                base[f] = K.text(src_cells.get(c)).strip()
        row_unit = K.text(src_cells.get(unit_col)).strip() if unit_col else ""
        for m in metric_cols:
            raw = src_cells.get(m["column"], "")
            value, unit, usrc = _split_cell_unit(raw, m["header_unit"], allowed_flat)
            if not unit and row_unit:
                unit, usrc = row_unit, "row_unit"
            if not unit and m.get("dictionary_unit"):
                unit, usrc = m["dictionary_unit"], "dictionary"
            cells = {f: base.get(f, "") for f in proj_header}
            cells["metric"] = m["metric"]
            cells["value"] = value
            cells["unit"] = unit
            wide = {
                "source_row": ri + 1,
                "source_line": rr.get("line"),
                "metric_column": m["column"],
                "metric_header": m["header"],
                "value_original": K.text(raw),
                "unit_source": usrc,
            }
            proj_rows.append({
                "line": rr.get("line"),
                "lines": rr.get("lines") or ([rr.get("line")] if rr.get("line") is not None else []),
                "multiline": bool(rr.get("multiline")),
                "cells": cells,
                "cells_list": [cells.get(h, "") for h in proj_header],
                "wide": wide,
            })

    summary = {
        "detected": True,
        "mode": "wide_to_long",
        "columns_in": columns,
        "meta_columns": [{"column": c, "field": f} for c, f in meta_cols],
        "unit_column": unit_col,
        "metric_columns": [{k: v for k, v in m.items() if k not in ("numericish",)}
                           for m in metric_cols],
        "ignored_columns": ignored,
        "row_count_in": len(raw_rows),
        "row_count_out": len(proj_rows),
        "value_columns": len(metric_cols),
        "notes": [
            "宽表投影：原表每行 × 每个指标列 → 一条长表记录；原值、原列名、原行号保留在 wide 字段与 wide_table.json",
            "单位仅取列头括号/单元格后缀/行内 unit 列/字典唯一声明，并记录来源；不猜未知单位",
            "投影失败（缺行标识/指标列不足）时不做转换，仍按原表报告 unmapped 列",
        ],
        "reversible": True,
        "restore_from": "wide_table.json",
    }
    return {
        "header": proj_header,
        "rows": proj_rows,
        "summary": summary,
        "metric_columns": metric_cols,
    }
