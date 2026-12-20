#!/usr/bin/env python3
"""contract.py —— 把 `/input/case.json` 的 `output_contract` **真的填上**。

背景（为什么需要这个模块）
--------------------------
原实现里只写了这样一句：

    for k in contract.keys():
        result.setdefault(k, result["result"])

这不是「填合同字段」，只是**把同一个 result 子对象复制到每个字段名下**。
于是 `results_table`、`figures`、`research_type` 拿到的是同一坨数据 —— 语义完全不符，
而且任何字段都「看起来存在」，合同检查必然通过，等于没检查。

本模块按字段语义逐个解析：
  - 能给出对应内容的 → 给真实内容（并说明取自哪里）
  - 给不出的 → `{"missing": true, "reason": ...}`，**绝不用同一坨数据冒充所有字段**
  - 合同里没列的字段不额外造

字段归类的依据是本题固定的 `document · output-contract` 资源与 16 项评分要点；
同一语义的多种拼写（单复数、同义词）都登记在 `RESOLVERS` 里。
"""

from __future__ import annotations

import json
import os
import re

MISSING_TOKEN = "__MISSING__"

CONTRACT_META_KEYS = {
    "type", "title", "description", "required", "properties", "items",
    "additionalproperties", "additional_properties", "schema", "$schema",
    "definitions", "$defs", "examples", "default", "enum", "format",
}


def _contract_name(item: dict):
    for k in ("name", "field", "key", "column", "id"):
        v = item.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _is_schema_like(d: dict) -> bool:
    if not isinstance(d, dict):
        return False
    keys = {str(k).lower() for k in d}
    if "properties" in keys:
        return True
    if "type" in keys and "object" in str(d.get("type", "")).lower():
        return True
    if "required" in keys and ({"$schema", "schema", "additionalproperties",
                               "additional_properties"} & keys):
        return True
    return False


def normalize_contract(raw):
    """把合同的各种形态统一成 `{字段名: 说明/原始规格}`（唯一归一化入口）。

    支持：
      · dict（普通映射；JSON Schema 的 properties/required；{"fields": ...}）
      · list（字符串字段名，或 {"name"/"field"/"key": ...} 对象）
      · JSON 字符串（解析后再归一化）
    字段名保持原样（不重命名），只统一容器形态；解析不了就如实返回空 dict。
    """
    if raw is None:
        return {}
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return {}
        try:
            raw = json.loads(s)
        except Exception:                                        # noqa: BLE001
            return {}
    if isinstance(raw, (list, tuple)):
        out = {}
        for item in raw:
            if isinstance(item, str) and item.strip():
                out.setdefault(item.strip(), None)
            elif isinstance(item, dict):
                name = _contract_name(item)
                if name:
                    rest = {k: v for k, v in item.items()
                            if k not in ("name", "field", "key", "column", "id")}
                    out.setdefault(name, rest or None)
                    continue
                for k, v in normalize_contract(item).items():
                    out.setdefault(k, v)
        return out
    if not isinstance(raw, dict):
        return {}

    props = raw.get("properties")
    if isinstance(props, dict):
        out = {}
        for name, spec in props.items():
            if not isinstance(name, str) or not name.strip():
                continue
            if isinstance(spec, dict):
                val = spec.get("description") if isinstance(spec.get("description"), str) else spec
            else:
                val = spec
            out[name.strip()] = val
        req = raw.get("required")
        if isinstance(req, list):
            for n in req:
                if isinstance(n, str) and n.strip():
                    out.setdefault(n.strip(), None)
        return out

    for key in ("fields", "required_fields", "contract_fields", "output_fields"):
        v = raw.get(key)
        if isinstance(v, (list, dict)):
            out = normalize_contract(v)
            req = raw.get("required")
            if isinstance(req, list):
                for n in req:
                    if isinstance(n, str) and n.strip():
                        out.setdefault(n.strip(), None)
            return out

    req = raw.get("required")
    if isinstance(req, list) and not any(str(k).lower() not in CONTRACT_META_KEYS for k in raw):
        out = {}
        for n in req:
            if isinstance(n, str) and n.strip():
                out.setdefault(n.strip(), None)
        return out

    schema_like = _is_schema_like(raw)
    out = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not k.strip():
            continue
        if schema_like and str(k).lower() in CONTRACT_META_KEYS:
            continue
        out[k.strip()] = v
    if not out and isinstance(req, list):
        for n in req:
            if isinstance(n, str) and n.strip():
                out.setdefault(n.strip(), None)
    return out


# --------------------------------------------------------------------------- 字段归类

CONTRACT_SYNONYMS = {
    "data_source": ["data_source", "data_source_identification", "source_identification",
                    "source", "data_origin", "source_attribution", "provenance"],
    "results_table": ["results_table", "results_tables", "table", "tables", "output_table",
                      "result_table", "summary_table"],
    "figures": ["figures", "figure", "charts", "chart", "plots", "plot", "visualizations",
                "visualisation", "visualization", "graphics", "preview"],
    "research_type": ["research_type", "study_type", "design_type", "design",
                      "study_design", "research_design"],
    "sampling_unit": ["sampling_unit", "unit_of_analysis", "observation_unit", "analysis_unit",
                      "sample_unit"],
    "units": ["units", "unit", "measurement_unit", "measurement_units", "unit_of_measure",
              "unit_of_measurement"],
    "data_scale": ["data_scale", "scale", "measurement_scale", "variable_scale"],
    "complete_judgment": ["complete_judgment", "completeness_judgment", "completion_judgment",
                          "judgment_of_completeness", "completeness", "is_complete",
                          "complete"],
    "terminology": ["terminology", "glossary", "terms", "term_definitions",
                    "operational_definitions"],
    "missing_policy": ["missing_policy", "missing_data_policy", "missing_value_policy",
                       "missing_handling"],
    "assumptions": ["assumptions", "assumption_checks", "assumption_check",
                    "statistical_assumptions"],
    "descriptives": ["descriptives", "descriptive_statistics", "descriptive_stats",
                     "summary_statistics", "group_descriptives"],
    "statistics": ["statistics", "statistical_results", "test_result", "test_results",
                   "inference", "inferential_statistics", "hypothesis_test", "test"],
    "effect_size": ["effect_size", "effect_sizes", "effectsize"],
    "confidence_interval": ["confidence_interval", "confidence_intervals", "ci", "interval"],
    "conclusion": ["conclusion", "conclusions", "interpretation", "result_interpretation",
                   "findings", "result"],
    "recompute": ["recompute", "recomputation", "recompute_detail", "recompute_details",
                  "recalculation"],
    "verification": ["verification", "verification_detail", "validation", "checks",
                     "quality_checks"],
    "code": ["code", "scripts", "source_code", "code_listing"],
    "environment": ["environment", "runtime", "runtime_environment", "environment_info",
                    "versions", "software_versions"],
    "anomalies": ["anomalies", "anomaly_notes", "exceptions", "warnings", "unexplained"],
    "uncertainty": ["uncertainty", "uncertainties", "limitations", "residual_uncertainty"],
    "case_id": ["case_id", "caseid", "case", "input_identification", "input_id"],
    "status": ["status", "run_status", "execution_status"],
    "analysis": ["analysis", "analysis_result", "analysis_results", "analysis_report",
                 "report"],
    "raw_snapshot": ["raw_snapshot", "raw_data_snapshot", "snapshot", "original_snapshot",
                     "raw_values"],
    "data_format": ["data_format", "format", "notation", "header_notation", "table_format",
                    "input_format", "data_notation"],
    "task": ["task", "task_md", "task_description", "requirements", "instruction",
             "prompt", "analysis_request"],
    "p_recompute": ["p_recompute", "p_value_recompute", "p_value_check", "p_recalculation",
                    "p_value_verification"],
    "assumption_gate": ["assumption_gate", "gate", "assumption_verdict", "gate_verdict",
                        "prerequisite_gate"],
    "sources": ["sources", "data_sources", "source_records", "source_list"],
    "change_records": ["change_records", "change_log", "changes", "modifications",
                       "processing_log", "audit_trail", "cleaning_log"],
    "rules": ["rules", "rule_set", "analysis_rules", "decision_rules", "criteria"],
    "evidence": ["evidence", "evidence_chain", "audit_evidence", "reproducibility",
                 "reproducibility_evidence"],
    "row_counts": ["row_counts", "row_count", "rowcount", "n_rows", "sample_counts",
                   "row_count_check"],
    "cleaned_table": ["cleaned_table", "clean_table", "cleaned_data", "analysis_table",
                      "analysis_dataset"],
    "database_fields": ["database_fields", "db_fields", "database_schema", "table_schema",
                        "database_columns"],
    "chart_choice": ["chart_choice", "chart_selection", "figure_choice",
                     "visualization_choice", "chart_plan"],
    "outliers": ["outliers", "outlier_report", "outlier_scan", "outlier_analysis",
                 "outlier_flags"],
    "variance_homogeneity": ["variance_homogeneity", "homogeneity", "homoscedasticity",
                             "levene", "brown_forsythe"],
    "duplicates": ["duplicates", "duplicate_records", "duplicate_report"],
}


def classify(field: str) -> str | None:
    """把合同字段名归到语义类。归不上返回 None（→ 如实标 missing）。"""
    n = re.sub(r"[^a-z0-9]+", "_", str(field or "").strip().lower()).strip("_")
    if not n:
        return None
    flat = n.replace("_", "")
    for kind, names in CONTRACT_SYNONYMS.items():
        for cand in names:
            if n == cand or flat == cand.replace("_", ""):
                return kind
    # 退化匹配：字段名里包含某语义类的主名（更长的匹配优先）
    best, best_len = None, 0
    for kind, names in CONTRACT_SYNONYMS.items():
        for cand in names:
            c = cand.replace("_", "")
            if len(c) >= 4 and c in flat and len(c) > best_len:
                best, best_len = kind, len(c)
    return best


# --------------------------------------------------------------------------- 各语义类的取值

def _missing(reason: str) -> dict:
    return {"missing": True, "reason": reason}


def _ok_missing(name) -> bool:
    return isinstance(name, dict) and name.get("missing") is True


def hint_delim(note) -> str:
    d = (note or {}).get("delimiter")
    return {"\t": "tab", ",": "comma", ";": "semicolon", "|": "pipe"}.get(d, d)


def _has_id(contract: dict, kind: str) -> bool:
    return any(classify(k) == kind for k in contract)


def _table_columns(outputs: dict) -> list:
    """结果表的列名：真的表头（而不是重命名成列表头）。"""
    d = outputs.get("descriptives") or {}
    if not d:
        return []
    first = next(iter(d.values()))
    if not isinstance(first, dict):
        return []
    keep = ["n", "mean", "sd", "median", "q1", "q3", "min", "max"]
    return ["group"] + [c for c in keep if c in first]


def field_content(kind: str, outputs: dict) -> object:
    """按语义类给出字段内容。给不出 → _missing(...)。"""
    mid = outputs.get("plan") or {}
    data = mid.get("data") or {}
    analysis = outputs.get("analysis") or {}
    res = outputs.get("result") or {}
    prov = outputs.get("provenance") or {}
    env = outputs.get("environment") or {}
    test = analysis.get("test") or {}
    files = outputs.get("files") or {}
    plan = mid
    tasks = outputs.get("task_md") or {}
    ntc = outputs.get("notation") or {}

    if kind == "data_source":
        return {"kind": prov.get("kind"), "source": prov.get("source"),
                "data_file": prov.get("data_file"), "sha256": prov.get("sha256") or None,
                "bytes": prov.get("bytes"), "db_file": (prov.get("trace") or {}).get("db_file"),
                "db_sha256": (prov.get("trace") or {}).get("db_sha256"),
                "table": (prov.get("trace") or {}).get("table"),
                "columns": (prov.get("trace") or {}).get("columns") or prov.get("columns"),
                "tables_available": (prov.get("trace") or {}).get("tables_available"),
                "observed_rows": prov.get("observed_rows"),
                "dataset_family": prov.get("dataset_family"),
                "dataset_title": prov.get("dataset_title"),
                "dataset_version": prov.get("dataset_version"),
                "declared_rows": prov.get("declared_rows"),
                "row_count_match": prov.get("row_count_match"),
                "attribution": prov.get("attribution"),
                "encoding": prov.get("encoding"),
                "encoding_reason": prov.get("encoding_reason"),
                "note": ("数据来源与所用库/表/列已逐项记录；缺失的项为 null，未做补写"
                         if prov.get("kind") in ("sqlite", "table_file") else None)}

    if kind == "results_table":
        if not (outputs.get("descriptives")):
            return _missing("本次运行没有产出分组描述统计表（无分组列或无数值列）")
        return {"file": files.get("results_table"), "format": "csv",
                "columns": _table_columns(outputs),
                "rows": len(outputs["descriptives"]),
                "content": outputs["descriptives"]}

    if kind == "figures":
        figs = outputs.get("figures")
        if figs:
            return figs
        return _missing("本次运行没有可生成的图（无足够数值列/分组数据），故不给图表字段；"
                        "可用 analysis.output_contract_values 提供 Agent 另产的图表清单")

    if kind == "research_type":
        design = str(plan.get("design") or "")
        return {"design": design or None,
                "design_declared": bool(design),
                "randomized": bool(design) and any(
                    k in design.lower() for k in ("random", "rct", "随机")),
                "note": ("设计类型取自 case.json 的 design/study_design 字段；"
                         "未声明时不下判断" if design else
                         "case.json 未声明研究设计类型，本包不推断研究类型")}

    if kind == "sampling_unit":
        rows = int(data.get("rows") or 0)
        per_group = outputs.get("descriptives") or {}
        areas = ["data catalogue: sampling unit & row count"]
        if per_group:
            areas.append("dataset: group n breakdown")
        return {
            "declared": None,
            "declared_note": "输入材料未显式声明抽样单位，本包不推断实验单位",
            "observed": {"unit": "一行 = 一条观测记录（1 row = 1 observation）",
                         "rows": rows,
                         "group_n": {g: s.get("n") for g, s in per_group.items()}
                         if per_group else None,
                         "columns": data.get("columns")},
            "assuming": ("按有一行算一个观测单位来报告；"
                         "若真实抽样单位是重复测量/嵌套结构，需人工确认"),
            "areas": areas,
        }

    if kind == "units":
        return outputs.get("units_evidence") or _missing("无单位信息")

    if kind == "data_scale":
        units = outputs.get("units_evidence") or {}
        cols = data.get("numeric_columns") or []
        return {"measurement_units": units.get("units") if isinstance(units, dict) else None,
                "measurement_units_note": units.get("reason") if isinstance(units, dict) else None,
                "measurement_units_source": units.get("source") if isinstance(units, dict) else None,
                "numeric_columns": cols,
                "scale_note": ("数据本身是数值型；除来源声明的量纲外，本包不推断测量量纲"
                               if not units.get("units") else
                               "量纲取自来源声明（见 measurement_units）"),
                "columns_in_documentation": data.get("columns")}

    if kind == "complete_judgment":
        dq = outputs.get("data_quality") or {}
        miss = data.get("missing_by_column") or {}
        miss_total = sum(v for v in miss.values() if isinstance(v, int))
        limits = list(outputs.get("uncertainties") or [])
        if dq.get("placeholder_suspect"):
            verdict = "not_complete_placeholder_suspect"
        elif not data.get("rows"):
            verdict = "no_data"
        elif miss_total:
            verdict = "complete_case_used_with_declared_missing"
        else:
            verdict = "complete_for_analyzed_columns"
        return {
            "verdict": verdict,
            "judgment": {
                "complete_for_analyzed_columns": "已分析列上没有缺失值；按声明策略可直接使用",
                "complete_case_used_with_declared_missing":
                    "存在缺失值，按声明的缺失策略以完整案例参与分析；未做插补",
                "not_complete_placeholder_suspect":
                    "数据疑似旧案例的重复占位符：可用性判定为未通过，拒绝据此计算推断统计量",
                "no_data": "没有可用的数据源，无法给出完整性判定",
            }.get(verdict, verdict),
            "rows": data.get("rows"),
            "missing_by_column": miss or None,
            "placeholder_scan": dq or None,
            "uncertainty": limits or None,
            "note": "这是对**已分析列**的数据完整性判定，不是对总体数据或无缺失的保证",
        }

    if kind == "terminology":
        terms = [
            {"term": "complete_case", "definition": "只使用分析所需列上全部有值的记录，不插补缺失值"},
            {"term": "descriptive_only", "definition": "只报描述统计，不做推断检验（样本量或前提不满足时降级）"},
            {"term": "effect size (Cohen's d)", "definition": "两组均值差除以合并标准差，用于判断差异的实际大小"},
            {"term": "confidence interval", "definition": "由原始数据计算的区间估计；不能由 P 值反推"},
            {"term": "multiple comparison", "definition": "同一次分析中做多个检验时的假阳性控制（本包只要求声明是否校正）"},
            {"term": "placeholder_suspect", "definition": "旧案例特征的疑似重复三行占位符：行数极少且值高度重复"},
            {"term": "provenance", "definition": "数据来源记录：文件、sha256、库/表/列、识别到的数据集版本"},
        ]
        mus = _primary_measure(plan, outputs)
        if mus:
            terms.append({"term": mus["column"],
                          "definition": "本案例被选作分析变量的数值列（按 case.json 的 value_key 或自动推断）",
                          "role": "analysis variable"})
        if plan.get("design"):
            terms.append({"term": "design", "definition": "case.json 声明的研究设计：%s" % plan["design"]})
        return {"terms": terms,
                "note": "本表是本包自己的操作定义，用于统一口径；不代表来源数据集的字段说明书"}

    if kind == "missing_policy":
        policy = str(analysis.get("missing_policy") or "")
        miss = data.get("missing_by_column") or {}
        return {"missing_policy": policy or None,
                "declared": bool(policy),
                "imputation": False,
                "imputation_note": "本包不做缺失插补（不推断总体统计量）",
                "missing_by_column": miss or None,
                "note": "缺失策略由 Agent 在 analysis.json 声明并由核验项 missing_policy_declared 检查"}

    if kind == "assumptions":
        return {"checks": analysis.get("assumptions") or [],
                "planned_checks": [a.get("check") for a in (plan.get("assumptions") or [])],
                "prep_assumptions": plan.get("assumptions")}

    if kind == "descriptives":
        return outputs.get("descriptives") or _missing("未产出描述统计（无可用数据）")

    if kind == "statistics":
        if not test:
            return _missing("本次运行只做描述统计，没有可报的推断统计量")
        return {"test": test.get("name"), "statistic": test.get("statistic"),
                "p_value": test.get("p_value"), "alpha": test.get("alpha"),
                "groups": test.get("groups"),
                "effect_size": test.get("effect_size"),
                "ci": test.get("ci"),
                "multiple_comparison": test.get("multiple_comparison")}

    if kind == "effect_size":
        es = test.get("effect_size") or {}
        if not es:
            return _missing("本次运行没有效应量"
                            + ("（只做描述统计）" if not test else "（analysis.json 未提供）"))
        return es

    if kind == "confidence_interval":
        ci = test.get("ci") or {}
        if not ci:
            return _missing("本次运行没有置信区间"
                            + ("（只做描述统计）" if not test else "（analysis.json 未提供）"))
        return dict(ci, note="置信区间由原始数据计算；不能由 P 值反推")

    if kind == "conclusion":
        return {"conclusion": analysis.get("conclusion") or None,
                "design": plan.get("design") or None,
                "causal_language_check": outputs.get("causal_check")}

    if kind == "recompute":
        return dict(res.get("recompute") or {},
                    file=files.get("recompute"),
                    note="用 work/data.json 原始数据重算并与报告值对比")

    if kind == "verification":
        return {"status": res.get("status"), "file": files.get("verification"),
                "checks": res.get("checks"), "failed_hard": res.get("failed_hard"),
                "failed_soft": res.get("failed_soft")}

    if kind == "code":
        return {"scripts": env.get("scripts"), "entrypoints": files.get("entrypoints") or [
            "scripts/stats_prep.py --input /input --out /app/work",
            "scripts/stats_assemble.py --work /app/work --out /app/output"],
            "note": "全部为确定性脚本，不含模型调用"}

    if kind == "environment":
        return env or _missing("未采集运行环境信息")

    if kind == "anomalies":
        items = list(outputs.get("anomalies") or [])
        if not items:
            items = ["未发现需要报告的异常（缺失值另见 missing_by_column）"]
        return {"items": items, "uncertainties": outputs.get("uncertainties")}

    if kind == "uncertainty":
        us = outputs.get("uncertainties") or []
        if us:
            return list(us)
        return _missing("本次运行没有记录不确定性或局限说明")

    if kind == "sources":
        src = outputs.get("sources")
        if src:
            return src
        return [{"type": "data", "source": prov.get("source"), "kind": prov.get("kind"),
                 "sha256": prov.get("sha256") or None, "rows": prov.get("observed_rows")}] \
            if prov else _missing("未采集到数据来源记录")

    if kind == "change_records":
        recs = outputs.get("change_records")
        if recs:
            return recs
        return [{"stage": "run", "action": "no_change_recorded",
                 "note": "本次运行没有生成变更记录（脚本不改写原始值、不插补、不删除记录）"}]

    if kind == "rules":
        return {"rules": plan.get("rules") or [],
                "missing_policy": analysis.get("missing_policy"),
                "imputation": False,
                "outlier_action": (outputs.get("outlier_scan") or {}).get("action"),
                "note": "规则清单来自 plan.rules；本包不改写原始数据、不插补、不删除记录"}

    if kind == "evidence":
        rec = res.get("recompute") or {}
        return {"files": files,
                "status": res.get("status"),
                "verification": {"checks_total": len(res.get("checks") or []),
                                 "failed_hard": res.get("failed_hard"),
                                 "failed_soft": res.get("failed_soft")},
                "recompute": {"checked": rec.get("checked"), "test": rec.get("test"),
                              "delta": rec.get("delta"),
                              "p_delta_rel": (rec.get("p_value") or {}).get("delta_rel")},
                "provenance": {"source": prov.get("source"), "data_file": prov.get("data_file"),
                               "sha256": prov.get("sha256") or None,
                               "db_file": (prov.get("trace") or {}).get("db_file"),
                               "db_sha256": (prov.get("trace") or {}).get("db_sha256"),
                               "table": (prov.get("trace") or {}).get("table"),
                               "columns": (prov.get("trace") or {}).get("columns")
                               or prov.get("columns")},
                "task": {"found": bool(tasks.get("found")), "file": tasks.get("file"),
                         "sha256": tasks.get("sha256")},
                "note": "证据链：来源 sha256 + 原始数据快照 work/data.json + 复算明细 + 逐条核验"}

    if kind == "row_counts":
        dqp = outputs.get("data_quality") or {}
        return {"rows_in": data.get("rows"),
                "rows_analyzed": sum(s.get("n") or 0 for s in (outputs.get("descriptives") or {}).values())
                if outputs.get("descriptives") else data.get("rows"),
                "rows_total_after_cleaning": data.get("rows"),
                "missing_by_column": data.get("missing_by_column"),
                "exact_duplicate_rows": dqp.get("exact_duplicate_rows")
                if isinstance(dqp, dict) else None,
                "distinct_row_tuples": dqp.get("distinct_row_tuples")
                if isinstance(dqp, dict) else None,
                "rows_deleted": 0, "rows_imputed": 0,
                "note": "本包不删除行、不插补；完整案例口径按声明的 missing_policy 处理"}

    if kind == "cleaned_table":
        ct = outputs.get("cleaned_table")
        if isinstance(ct, dict) and ct:
            return ct
        return {"file": files.get("cleaned_table") or files.get("data"),
                "rows_in": data.get("rows"), "rows_out": data.get("rows"),
                "rows_deleted": 0, "rows_imputed": 0,
                "columns": data.get("columns"),
                "note": ("本包不改写原始值（不插补、不删除、不去重、不剔除异常值）；"
                         "分析用逐行原始值见 work/data.json")}

    if kind == "database_fields":
        tr = prov.get("trace") or {}
        if prov.get("kind") != "sqlite":
            return _missing("本次输入不是 SQLite 数据库，无库表列可报")
        return {"db_file": tr.get("db_file"), "db_sha256": tr.get("db_sha256"),
                "table": tr.get("table"), "columns": tr.get("columns"),
                "tables_available": tr.get("tables_available"),
                "selection_reason": tr.get("selection_reason"),
                "sqlite_version": tr.get("sqlite_version")}

    if kind == "chart_choice":
        cc = outputs.get("chart_choice")
        if isinstance(cc, dict) and cc:
            return cc
        return _missing("本次运行没有生成图表选择记录")

    if kind == "outliers":
        oc = outputs.get("outlier_scan")
        if isinstance(oc, dict) and oc:
            return oc
        return _missing("本次运行没有执行异常值扫描")

    if kind == "variance_homogeneity":
        for a in (plan.get("assumptions") or []):
            if isinstance(a, dict) and a.get("check") == "variance_homogeneity":
                return a
        return _missing("本次运行没有可做方差齐性检查的分组数据")

    if kind == "duplicates":
        dqp = outputs.get("data_quality") or {}
        return {"exact_duplicate_rows": dqp.get("exact_duplicate_rows"),
                "distinct_row_tuples": dqp.get("distinct_row_tuples"),
                "all_rows_identical": dqp.get("all_rows_identical"),
                "duplicate_row_indices": dqp.get("duplicate_row_indices"),
                "action": "reported_not_removed",
                "note": "登记完全重复行数；本包不静默去重，也不据此计算推断统计量"}

    if kind == "case_id":
        return {"case_id": plan.get("case_id") or res.get("case_id")}

    if kind == "status":
        return {"status": res.get("status"), "hard_failed": res.get("failed_hard"),
                "soft_failed": res.get("failed_soft")}

    if kind == "analysis":
        return {"file": files.get("analysis"),
                "conclusion": analysis.get("conclusion"),
                "test": test.get("name"),
                "statistic": test.get("statistic"),
                "p_value": test.get("p_value")}

    if kind == "raw_snapshot":
        return {"file": files.get("data"), "rows": data.get("rows"),
                "columns": data.get("columns"),
                "note": "work/data.json 保存逐行原始值（未改写、未插补），供复算与溯源"}

    if kind == "data_format":
        note = ntc
        return {"notation": note.get("notation"),
                "has_header": note.get("has_header"),
                "delimiter": hint_delim(note),
                "header_source": prov.get("header_source"),
                "rows_total": note.get("rows_total"),
                "rows_used_as_data": note.get("rows_as_data"),
                "header_index": note.get("header_index"),
                "header_rows": note.get("header_rows"),
                "preamble_text": note.get("preamble_text"),
                "duplicate_columns": note.get("duplicate_columns"),
                "encoding": prov.get("encoding"),
                "encoding_reason": prov.get("encoding_reason"),
                "reason": note.get("reason"),
                "units_from_column_names": prov.get("units_from_column_names"),
                "units_from_values": prov.get("units_from_values"),
                "columns": (prov.get("trace") or {}).get("columns") or prov.get("columns"),
                "note": ("表头判定依据整列类型一致性；无表头时列名由工具生成（或按来源目录"
                         "同列宽数据集命名）并如实标注，未被静默吞掉首行；重复列名稳定加后缀，"
                         "多表头选非空格子最多的行作列名，编码按 BOM/严格解码探测并记录")}

    if kind == "task":
        task = tasks
        if task.get("found"):
            return {"file": task.get("file"), "sha256": task.get("sha256"),
                    "chars": task.get("chars"), "truncated": task.get("truncated"),
                    "content": task.get("content"),
                    "constraints_mentioned": task.get("constraints_mentioned"),
                    "case_json_task": (plan.get("task") or None)}
        return {"found": False,
                "reason": task.get("reason"),
                "searched": task.get("searched"),
                "case_json_task": (plan.get("task") or None),
                "note": "task.md 不存在，已如实记录并列出找过的位置；不假装读过任务说明"}

    if kind == "p_recompute":
        r = res.get("recompute") or {}
        p = r.get("p_value") or {}
        if not r.get("checked"):
            return _missing("本次运行没有可复算的推断检验，故无 P 值复算记录"
                            + (f"（{r.get('not_recomputed_reason')}）"
                               if r.get("not_recomputed_reason") else ""))
        return {"reported": p.get("reported"), "recomputed": p.get("recomputed"),
                "recomputed_normal_approx": p.get("recomputed_normal_approx"),
                "method": p.get("method"), "delta_abs": p.get("delta_abs"),
                "delta_rel": p.get("delta_rel"), "tolerance_rel": p.get("tolerance_rel"),
                "checked": p.get("checked")}

    if kind == "assumption_gate":
        gate = res.get("assumption_gate") or outputs.get("assumption_gate") or {}
        if not gate:
            return _missing("本次运行没有生成假设门禁记录")
        return gate

    return _missing("该合同字段无法映射到本次运行的任何产物，如实标为缺失（不用其他字段的数据冒充）")


def _primary_measure(plan, outputs):
    gk = (plan.get("data") or {}).get("guessed_group_key")
    vk = (plan.get("data") or {}).get("guessed_value_key")
    return {"column": vk, "group_column": gk} if vk else None


# --------------------------------------------------------------------------- 入口

def build_result(result: dict, outputs: dict, protected=None):
    """把合同字段真正填进 result 根上。返回 (report, unresolved_names)。

    规则（V4）
    ---------
    * 合同字段名与**规范根键**同名（如 `case_id` / `status` / `result` / `conclusion`）
      → **绝不覆盖**根字段。值改放到 `result["contract_field_values"][name]`，
      并在报告里记为 `conflict`，同时写进 `contract_field_conflicts`。
      题目原文要求 result.json 必须带 `case_id` 与**如实的 status**，
      根字段被对象覆盖会直接破坏这个契约，且下游按字符串取会取错。
    * 其余字段按语义填真实内容；给不出的如实标 `missing`。
    * `analysis.json` 的 `output_contract_values` 是**唯一**的覆盖入口，
      供"只有 Agent 本人能提供"的字段使用（例如它另外产出的图表清单）。
    """
    contract = normalize_contract(outputs.get("contract"))
    overrides = (outputs.get("analysis") or {}).get("output_contract_values") or {}
    if not isinstance(overrides, dict):
        overrides = {}
    # 保护集：调用方显式给就用它**原样**（调用方负责在第一次填充前取快照）；
    # 没给就取当前根键（单次调用的安全默认）。
    # 注意不要在这里再与 `set(result.keys())` 并集：那样第二次填充时，
    # 第一次刚填进去的合同字段会被误当成规范根键挪进子对象。
    protected = set(protected) if protected is not None else set(result.keys())
    nested = result.setdefault("contract_field_values", {})
    report = []
    unresolved = []
    conflicts = []
    for name in contract.keys():
        if name in overrides:
            value = overrides[name]
            kind = "agent_supplied:analysis.output_contract_values"
        else:
            kind = classify(name)
            if kind is None:
                value = _missing("合同字段 %r 未登记语义，无法确定应对应哪份产物；"
                                 "如实标为缺失（旧的 setdefault 做法会用同一坨数据冒充所有字段）"
                                 % name)
            else:
                value = field_content(kind, outputs)
        if name in protected:
            # 规范根键：不覆盖，改到子对象，并如实记录冲突
            nested[name] = value
            conflicts.append({
                "field": name,
                "kept": "result.json 根上的规范字段（保持不变）",
                "moved_to": "contract_field_values.%s" % name,
                "reason": ("合同字段名与规范根键同名。若直接覆盖，根上的 %r 会从"
                           "%s 变成 %s，破坏题目要求的 result.json 契约；"
                           "因此保留根字段、把合同值放到子对象。"
                           % (name, type(result.get(name)).__name__,
                              type(value).__name__)),
            })
            is_missing = _ok_missing(value)
            report.append({"field": name, "resolved_as": kind or "unmapped",
                           "status": "conflict_missing" if is_missing else "conflict_kept",
                           "reason": (value.get("reason") if isinstance(value, dict) and is_missing
                                      else None),
                           "moved_to": "contract_field_values.%s" % name,
                           "bytes": 0 if is_missing else len(json.dumps(value, ensure_ascii=False))})
            if is_missing:
                unresolved.append(name)
            continue
        is_missing = _ok_missing(value)
        if is_missing:
            unresolved.append(name)
        result[name] = value
        report.append({
            "field": name,
            "resolved_as": kind or "unmapped",
            "status": "missing" if is_missing else "filled",
            "reason": (value.get("reason") if isinstance(value, dict) and is_missing else None),
            "bytes": 0 if is_missing else len(json.dumps(value, ensure_ascii=False)),
        })
    if not conflicts:
        result.pop("contract_field_values", None)
        nested = {}
    result["contract_field_conflicts"] = conflicts
    result["contract_root_keys_protected"] = sorted(
        k for k in contract.keys() if k in protected)
    return report, unresolved


def check_fields(result: dict, contract: dict, report: list):
    """合同字段核验。返回 (hard_ok, all_resolved, detail)。

    hard_ok —— 每个合同字段都在 result 根层、**内容语义相符**、且没有被同一坨数据糊住：
      · 字段缺失（不在根上）→ 不通过
      · 两个及以上字段内容逐字相同（旧 `setdefault` 做法的特征）→ 不通过
      · 标成 missing 的字段必须写明原因（空原因 = 蒙混）→ 不通过
    all_resolved —— 是否每个字段都填上了真实内容（只作软伤：给不出内容时如实标 missing
      本身就是要求内的正确行为，不该把一个可用的分析判死）
    """
    contract = normalize_contract(contract)
    if not contract:
        return True, True, "case.json 未声明 output_contract（无字段可核）"
    absent = [k for k in contract if k not in result]
    unresolved = [r["field"] for r in report if r["status"] == "missing"]
    empty_reason = [r["field"] for r in report
                    if r["status"] in ("missing", "conflict_missing")
                    and not (r.get("reason") or "").strip()]
    # 「用同一坨数据冒充所有字段」的检测（V8）
    #   旧实现：任两个字段内容逐字相同即判失败。问题在于**同义字段名**
    #   （results_table / summary_table 都映射到同一语义类）填出来的内容本来就该相同，
    #   于是合法合同被误杀（验收 V8 的 synonym_dupe）。
    #   现在只在"内容相同" **且** "不是由同一语义的重复字段名导致" 时才判造假：
    #     · 两个字段属于同一语义类 → 视为同义别名，允许多份拷贝，记进 synonym_groups
    #     · 否则 → 判为冒充，硬失败
    #   另外，Agent 用 output_contract_values 显式提供的键即使重复也**不算造假**
    #   （它是显式声明，能被人工复核），但仍记进报告。
    # 只在"内容相同" **且** "不是由同一语义的重复字段名导致" 时才判造假（V8）：
    #     · 两个字段属于同一语义类 → 视为同义别名，允许多份拷贝，记进 synonym_groups
    #     · 否则 → 判为冒充，硬失败。**显式注入不豁免**：否则 Agent 往每个字段
    #       注入同一坨 {"blob":1} 就能把防伪整体关掉（细见 REVISIONS.md 的 V8 节）。
    sigs, dupes, synonym_groups = {}, [], {}
    for name in contract:
        if name not in result or _ok_missing(result[name]):
            continue
        s = json.dumps(result[name], ensure_ascii=False, sort_keys=True)
        kind = classify(name) or "unmapped"
        if s in sigs:
            other = sigs[s]
            if kind != "unmapped" and kind == (classify(other) or "unmapped"):
                # 同一语义类的重复字段名（results_table / summary_table …）本来就该填出
                # 相同内容 —— 这是同义别名，不是造假（V8）。
                synonym_groups.setdefault(kind, sorted({name, other}))
            else:
                # 语义类不同却逐字相同 → 判为"用同一坨数据糊住所有字段"（真造假）。
                # 注意：显式注入（output_contract_values）**不豁免**本检查，
                # 否则 Agent 注入同一坨假数据就能把防伪机制关掉。
                dupes.append("%s==%s（语义类 %s 不同，内容却逐字相同）" % (other, name, kind))
        else:
            sigs[s] = name
    hard_ok = not absent and not dupes and not empty_reason
    detail = ("合同字段 %d 个：已填 %d，如实标缺失 %d%s%s%s"
              % (len(contract), len(contract) - len(unresolved), len(unresolved),
                 ("，根上缺失=%s" % absent) if absent else "",
                 ("，字段内容重复（疑似用同一坨数据冒充）=%s" % dupes) if dupes else "",
                 ("，missing 未写原因=%s" % empty_reason) if empty_reason else ""))
    if synonym_groups:
        detail += "；识别为同义/显式重复字段（不算造假）：%s" % synonym_groups
    if unresolved:
        detail += "；如实标缺失的字段=%s" % unresolved
    return hard_ok, not unresolved, detail

# --------------------------------------------------------------------------- 评分要点覆盖

RUBRIC_CLASSES = ["缺失值", "异常值", "重复记录", "统计假设", "图表选择", "代码运行", "数据库字段"]


def rubric_classes():
    """七类情形的规范顺序（供核验与自检引用，避免两处各写一份）。"""
    return list(RUBRIC_CLASSES)


def rubric_coverage(plan: dict, analysis: dict, checks: list, provenance: dict,
                    data_quality: dict, uncertainties: list, kind: str,
                    chart_choice: dict | None = None, figures: list | None = None) -> dict:
    """把本题要求的七类情形逐条对上「本包用什么核验项处理 / 证据在哪 / 有没有真的覆盖」。

    这是**自证的覆盖说明**，只写真的做了的：
      covered        有核验项 + 证据
      partial        只做到一半，写清差在哪
      not_covered    本包不做或本次无法做（如没有可画的数值列时）
      not_applicable 本次输入没有这类情况
    """
    ck = {c.get("check"): c.get("status") for c in checks}
    data = plan.get("data") or {}
    miss = {k: v for k, v in (data.get("missing_by_column") or {}).items() if v}
    dq = data_quality or {}
    out = {}

    if miss or str(analysis.get("missing_policy") or ""):
        out["缺失值"] = {
            "status": "covered",
            "handled_by": ["missing_policy_declared", "imputation_not_performed",
                           "assumptions_checked"],
            "evidence": {"missing_by_column": data.get("missing_by_column"),
                         "missing_policy": analysis.get("missing_policy"),
                         "imputation": False},
            "note": "统计缺失并声明策略；明确不做插补、不推断总体统计量",
        }
    else:
        out["缺失值"] = {"status": "not_applicable",
                         "handled_by": ["missing_policy_declared"],
                         "note": "本次输入在已分析列上没有缺失值（仍保留缺失统计与声明检查）"}

    oscan = plan.get("outlier_scan") or {}
    out["异常值"] = {
        "status": "covered" if oscan.get("checked") else "partial",
        "handled_by": ["outlier_scan_iqr_mad", "descriptives(min/max/q1/q3)",
                       "statistic_recomputes"],
        "evidence": {"method": oscan.get("method"),
                     "flagged_total": oscan.get("flagged_total"),
                     "columns_with_flags": oscan.get("columns_with_flags"),
                     "action": oscan.get("action"),
                     "flagged_indices_sample": {
                         c: (d.get("flagged_indices") or [])[:10]
                         for c, d in (oscan.get("columns") or {}).items()
                         if isinstance(d, dict) and d.get("flagged_count")},
                     "note": "结果表给出 min/max/四分位；复算核验能暴露被改动的统计量"},
        "note": ("IQR(1.5) 与 MAD(修正 z>3.5) 双规则**标记**异常值并列出行号，"
                 "**不删除、不替换、不做稳健估计**；主统计量仍基于全部有效观测"),
    }

    out["重复记录"] = {
        "status": "covered",
        "handled_by": ["input_not_placeholder", "duplicate_report"],
        "evidence": {"placeholder_scan": dq,
                     "exact_duplicate_rows": dq.get("exact_duplicate_rows"),
                     "distinct_row_tuples": dq.get("distinct_row_tuples"),
                     "duplicate_row_indices": dq.get("duplicate_row_indices"),
                     "action": "reported_not_removed"},
        "note": ("登记完全重复行数、重复行号与旧案例的「重复三行占位符」；"
                 "不静默去重，也不据此计算推断统计量"),
    }

    a_names = [a.get("name") for a in (analysis.get("assumptions") or []) if isinstance(a, dict)]
    planned = [a.get("check") for a in (plan.get("assumptions") or []) if isinstance(a, dict)]
    vh = next((a for a in (plan.get("assumptions") or [])
               if isinstance(a, dict) and a.get("check") == "variance_homogeneity"), None)
    tname_stat = str((analysis.get("test") or {}).get("name") or "")
    if vh is None and tname_stat in ("", "descriptive_only", "pearson_r", "spearman_rho"):
        stat_status = "not_applicable"
        stat_note = ("当前分析没有分组均值比较（单变量描述/相关分析），方差齐性不适用；"
                     "仍检查 n、缺失率与偏度提示")
    else:
        stat_status = "covered" if (a_names and vh) else "partial"
        stat_note = ("组内 n、缺失率、偏度式正态性提示、Brown-Forsythe 方差齐性检验逐项检查；"
                     "本包不做正式 Shapiro-Wilk 正态性检验（避免引入 scipy），"
                     "方差齐性不过时只拦等方差检验（Student t / ANOVA），Welch t 不受此限")
    out["统计假设"] = {
        "status": stat_status,
        "handled_by": ["assumptions_checked", "test_valid", "variance_homogeneity"],
        "evidence": {"declared_assumptions": a_names, "prep_checks": planned,
                     "min_group_n": next((a.get("value") for a in (plan.get("assumptions") or [])
                                          if a.get("check") == "min_group_n"), None),
                     "variance_homogeneity": vh},
        "note": stat_note,
    }

    cc = chart_choice or {}
    figs = figures or []
    if figs:
        out["图表选择"] = {
            "status": "covered",
            "handled_by": ["figures_generated", "chart_choice_recorded"],
            "evidence": {"files": [f.get("file") for f in figs],
                         "types": [f.get("type") for f in figs],
                         "recommended": cc.get("recommended"),
                         "rationale": cc.get("rationale")},
            "note": ("按问题类型选图：分组比较用箱线图、单变量分布用直方图；"
                     "由纯标准库生成确定性 SVG，不依赖绘图包；图表只用于展示，不改统计量"),
        }
    else:
        out["图表选择"] = {
            "status": "not_covered",
            "handled_by": [],
            "evidence": {"reason": cc.get("not_generated_reason") or "本次运行没有生成图表"},
            "note": ("**本次未产图**：没有足够的数值列/分组数据；若 output_contract 要求图表字段，"
                     "本包会在该字段如实标 missing 或采用 analysis.output_contract_values"),
        }

    out["代码运行"] = {
        "status": "covered",
        "handled_by": ["statistic_recomputes", "recompute_source_independent"],
        "evidence": {"environment": (plan.get("environment") or {}).get("python"),
                     "numpy": (plan.get("environment") or {}).get("numpy"),
                     "sqlite3": (plan.get("environment") or {}).get("sqlite3"),
                     "scripts": [s.get("file") for s in
                                 ((plan.get("environment") or {}).get("scripts") or [])]},
        "note": "记录 Python/numpy/sqlite3 版本与脚本 sha256；统计量用 data.json 复算核对",
    }

    if kind == "sqlite":
        out["数据库字段"] = {
            "status": "covered",
            "handled_by": ["source_provenance_recorded", "statistic_recomputes"],
            "evidence": {"db_file": (provenance.get("trace") or {}).get("db_file"),
                         "db_sha256": (provenance.get("trace") or {}).get("db_sha256"),
                         "table": (provenance.get("trace") or {}).get("table"),
                         "columns": (provenance.get("trace") or {}).get("columns"),
                         "tables_available": (provenance.get("trace") or {}).get("tables_available")},
            "note": "写明库文件（含 sha256）、选中的表、列清单与选表理由；类型经 sqlite3 读出",
        }
    else:
        out["数据库字段"] = {
            "status": "not_applicable",
            "handled_by": ["source_provenance_recorded"],
            "evidence": {"kind": kind, "source": data.get("source")},
            "note": ("本次输入不是 SQLite；SQLite 适配能力仍在包内（datasource.resolve_sqlite），"
                     "本次未执行到，故不声称已覆盖"),
        }

    if uncertainties:
        for k in out:
            out[k]["open_uncertainty"] = True
    return out
