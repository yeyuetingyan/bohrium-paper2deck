#!/usr/bin/env python3
"""clean_qc.py —— 按「数据字典」的每指标单位/QC 规则做**只读核对**。

硬边界（题面原文：Do not infer population statistics or impute missing/invalid source values）
------------------------------------------------------------------------------
- 核对**只产出报告**：越界值原样留在 `clean.csv` 里，值、单位都不动。
  它的去处是 `pending.json`（`kind=qc_out_of_range`）与人读报告。
- 单位不在该指标的允许列表里 → 同样只报告（`kind=unit_not_in_metric_dictionary`），
  不"顺手改成看起来合理的单位"。
- 没有字典 / 字典里没有这个指标 → `metric_declared=false`，明确写「无规则」，
  不套用任何默认区间（默认区间就是凭空发明的总体统计量）。
"""

from __future__ import annotations


def lookup(metrics: dict, metric: str, kit):
    """按指标名查字典条目。先精确（NFKC+去分隔符），再退到包含匹配。"""
    if not metrics or not metric:
        return None, "no_metric"
    k = kit.norm_key(metric)
    if k in metrics:
        return metrics[k], "exact"
    for mk, ent in metrics.items():
        if k and (k in mk or mk in k):
            return ent, "fuzzy"
    return None, "not_in_dictionary"


def _canon_unit(u, kit):
    cu, dim, _f, _o, reason = kit.unit_info(u) if u else (None, None, None, None, "missing_unit")
    return (cu or None), reason


def _unit_sig(u, kit):
    """(dimension, factor, offset) 签名：同量纲同倍率的单位数值等价。

    例：`mg/L` 与 `µg/mL` 都是 1e-3 g/L（factor 相同）；`µM` 与 `uM` 同为 1e-6 mol/L。
    微符号经 `kit.unit_info()` 同一个归一器处理（µ/μ 等价），不在这里另造一套规则。
    """
    cu, dim, fac, off, _r = kit.unit_info(u) if u else (None, None, None, None, "missing_unit")
    if cu is None or dim is None or fac is None:
        return None
    return (dim, round(float(fac), 12), round(float(off or 0.0), 12))


def check(entry, value, unit, kit, is_missing=False):
    """核对一行。

    value/unit 用清洗后的（标准单位）值；unit 为空时按原单位算作不可比。
    `is_missing=True` 只用于缺失/哨兵行：这些行没有可检查的读数，空单位不应再报
    unit_not_allowed（零单位哨兵守卫）；非数值/截断行仍按原逻辑报告。
    返回 dict，永远不修改 value。
    """
    res = {
        "metric_declared": entry is not None,
        "allowed_units": list((entry or {}).get("allowed_units") or []),
        "canonical_unit": (entry or {}).get("canonical_unit") or "",
        "unit_ok": None,
        "unit_message": "",
        "qc_applied": False,
        "qc_bounds": [None, None],
        "qc_unit": "",
        "compared_value": None,
        "violation": None,
        "notes": [],
    }
    if entry is None:
        res["notes"].append("字典里没有该指标：未套用任何单位/QC 规则（不发明默认区间）")
        return res

    allowed = res["allowed_units"]
    if allowed:
        if not unit:
            if value is None and is_missing:
                # 零单位哨兵守卫：缺失/哨兵行本身没有可检查的读数，
                # 单位为空不应再被记成 unit_not_allowed（否则同一条缺失会重复告警）。
                res["unit_ok"] = None
                res["unit_message"] = "该行没有有效数值且单位为空：单位检查不适用"
                res["notes"].append("零单位哨兵/缺失行：不做单位违规判定，保持缺失语义")
            else:
                res["unit_ok"] = False
                res["unit_message"] = f"该指标要求单位 {allowed}，但这一行没有单位"
        else:
            cu, _ = _canon_unit(unit, kit)
            allowed_canon, allowed_sigs = [], set()
            for a in allowed:
                ca, _r = _canon_unit(a, kit)
                allowed_canon.append(ca or str(a).strip().lower())
                sg = _unit_sig(a, kit)
                if sg is not None:
                    allowed_sigs.add(sg)
            ok = (cu or str(unit).strip().lower()) in allowed_canon
            if not ok and cu is not None:
                sg_u = _unit_sig(unit, kit)
                ok = sg_u is not None and sg_u in allowed_sigs
            if not ok:
                # 单位表里认不出但字面完全一致（NFKC + 微符号归一后），也算合规
                nrm = getattr(kit, "norm_unit_text", lambda x: str(x).strip())
                ok = nrm(unit).lower() in {nrm(a).lower() for a in allowed}
            res["unit_ok"] = ok
            if not ok:
                res["unit_message"] = f"单位 {unit} 不在该指标允许的 {allowed} 内"
    else:
        res["notes"].append("字典未声明该指标的允许单位：单位合规性无法核对")

    lo = (entry or {}).get("qc_min")
    hi = (entry or {}).get("qc_max")
    res["qc_bounds"] = [lo, hi]
    if lo is None and hi is None:
        res["notes"].append("字典未声明该指标的 QC 上下限：不做越界判断")
        return res
    if value is None:
        res["notes"].append("该行没有数值（缺失/哨兵/非数值）：QC 不适用，未填补")
        return res

    target_unit = res["canonical_unit"] or (allowed[0] if allowed else unit)
    compared = float(value)
    compared_unit = unit
    if unit and target_unit and _canon_unit(unit, kit)[0] != _canon_unit(target_unit, kit)[0]:
        if not (_canon_unit(unit, kit)[0] and _canon_unit(target_unit, kit)[0]):
            res["notes"].append(f"单位 {unit} 或字典单位 {target_unit} 无法识别："
                                "QC 比对放弃，不强行判断（只报告单位问题）")
            return res
        conv, info = kit.convert(compared, unit, target_unit)
        if conv is None:
            res["notes"].append(f"无法把 {value} {unit} 换算到字典单位 {target_unit}（{info}）："
                                "QC 比对放弃，不强行判断")
            return res
        compared, compared_unit = conv, target_unit
    res["qc_applied"] = True
    res["qc_unit"] = compared_unit or ""
    res["compared_value"] = compared

    tol = 1e-9 * max(1.0, abs(compared))
    if lo is not None and compared < lo - tol:
        res["violation"] = "below_min"
    elif hi is not None and compared > hi + tol:
        res["violation"] = "above_max"
    return res


def describe(res: dict) -> str:
    lo, hi = res["qc_bounds"]
    if res["violation"] == "below_min":
        return (f"{res['compared_value']:.6g} {res['qc_unit']} 低于字典下限 {lo}"
                f"（原值保留，未改写）")
    if res["violation"] == "above_max":
        return (f"{res['compared_value']:.6g} {res['qc_unit']} 高于字典上限 {hi}"
                f"（原值保留，未改写）")
    return ""


def summarize(evaluations) -> dict:
    declared = [e for e in evaluations if e.get("metric_declared")]
    return {
        "rows_evaluated": len(evaluations),
        "metrics_declared": len(declared),
        "metrics_missing": len(evaluations) - len(declared),
        "unit_violations": sum(1 for e in evaluations if e.get("unit_ok") is False),
        "qc_applied": sum(1 for e in evaluations if e.get("qc_applied")),
        "qc_violations": sum(1 for e in evaluations if e.get("violation")),
        "by_violation": {
            "below_min": sum(1 for e in evaluations if e.get("violation") == "below_min"),
            "above_max": sum(1 for e in evaluations if e.get("violation") == "above_max"),
        },
        "values_modified": 0,
    }
