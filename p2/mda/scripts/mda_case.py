"""mda_case -- 案例装载与输出契约解析。

平台运行时只有 /input/case.json + /input/task.md（外加案例自带的材料文件），
其 JSON 形状**不可预知**。本模块的职责是"不假设形状"地把可用信息抽出来：

  case_id      从 case.json 的 case_id / id / task_id 之一取，取不到就用目录名；
  task_text    优先读 /input/task.md，其次 case.json 里的 task/instruction/prompt；
  contract     输出契约：output_contract / outputContract / required_fields 等；
  datasets     case.json 里显式登记的数据文件，或 /input 下扫出来的数据文件；
  dictionary   字段字典/数据字典（若案例提供），与自动生成的字典合并；
  constraints  清洗/统计相关的约束（若提供）。

输出契约解析（resolve_contract）刻意做成"尽力而为 + 未解析如实登记"：
任何必需字段如果没有对应产物，就在 result.json 里给 null 并写入 contract.unresolved，
绝不用编造的值凑字段名。
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import mda_io

CASE_ID_KEYS = ("case_id", "caseId", "id", "task_id", "taskId", "case")
TASK_KEYS = ("task", "instruction", "prompt", "question", "requirement", "task_text")
CONTRACT_KEYS = ("output_contract", "outputContract", "contract", "required_fields",
                 "requiredFields", "outputs", "output_schema", "result_contract")
DATASET_KEYS = ("datasets", "data", "inputs", "files", "materials", "tables")
DICT_KEYS = ("data_dictionary", "dataDictionary", "field_dictionary", "fieldDictionary",
             "schema", "columns")
CONSTRAINT_KEYS = ("constraints", "rules", "cleaning", "config", "settings")

_PATH_RE = re.compile(r"[^\s\"',;]+\.(?:csv|tsv|txt|dat|data|json|sqlite|sqlite3|db|xls|xlsx)\b",
                      re.IGNORECASE)


def _read_json(path: str) -> Optional[dict]:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        return json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _read_text(path: str) -> Optional[str]:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def _walk_strings(obj: Any, out: List[str], depth: int = 0) -> None:
    if depth > 6:
        return
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _walk_strings(v, out, depth + 1)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _walk_strings(v, out, depth + 1)


def _find_first(obj: Any, keys: Sequence[str]) -> Any:
    if not isinstance(obj, dict):
        return None
    for k in keys:
        if k in obj and obj[k] not in (None, "", [], {}):
            return obj[k]
    # 大小写不敏感
    low = {str(k).lower(): v for k, v in obj.items()}
    for k in keys:
        if k.lower() in low and low[k.lower()] not in (None, "", [], {}):
            return low[k.lower()]
    return None


def load_case(input_dir: str, fallback_id: str = "case") -> dict:
    """装载案例。任何缺失都不抛异常，而是记进 warnings。"""
    warnings: List[str] = []
    case_json_path = os.path.join(input_dir, "case.json")
    case = _read_json(case_json_path) if os.path.exists(case_json_path) else None
    if case is None:
        warnings.append(f"{case_json_path} 不存在或不是合法 JSON")
        case = {}

    # 其它辅助 JSON（capability_scope / font_rules / constraints …）
    aux: Dict[str, dict] = {}
    for name in sorted(os.listdir(input_dir)) if os.path.isdir(input_dir) else []:
        if not name.lower().endswith(".json") or name == "case.json":
            continue
        obj = _read_json(os.path.join(input_dir, name))
        if isinstance(obj, dict):
            aux[name] = obj

    case_id = _find_first(case, CASE_ID_KEYS)
    if not case_id:
        for name, obj in aux.items():
            v = _find_first(obj, CASE_ID_KEYS)
            if v:
                case_id = v
                warnings.append(f"case_id 取自辅助文件 {name}")
                break
    if not case_id:
        case_id = os.path.basename(os.path.normpath(input_dir)) or fallback_id
        warnings.append(f"case.json 未提供 case_id，退回目录名 {case_id}")

    task_text = _read_text(os.path.join(input_dir, "task.md")) or ""
    if not task_text:
        t = _find_first(case, TASK_KEYS)
        task_text = t if isinstance(t, str) else ""
        if task_text:
            warnings.append("task.md 缺失，任务说明取自 case.json")

    contract_raw = _find_first(case, CONTRACT_KEYS)
    if contract_raw is None:
        for name, obj in aux.items():
            c = _find_first(obj, CONTRACT_KEYS)
            if c is not None:
                contract_raw = c
                warnings.append(f"输出契约取自辅助文件 {name}")
                break

    required = extract_required_fields(contract_raw)
    contract = {
        "raw": contract_raw,
        "required_fields": required,
        "present": contract_raw is not None,
        "source": "case.json" if _find_first(case, CONTRACT_KEYS) is not None else
                  ("aux" if contract_raw is not None else "none"),
    }
    if not required:
        warnings.append("未发现 output_contract 字段清单；将输出完整超集，并把 contract 标记为 absent")

    dictionary = _find_first(case, DICT_KEYS)
    if not isinstance(dictionary, dict):
        dictionary = None

    constraints = _find_first(case, CONSTRAINT_KEYS)
    if not isinstance(constraints, dict):
        constraints = {}

    datasets = _extract_datasets(case, input_dir, warnings, list(aux.keys()))

    return {
        "case_id": str(case_id),
        "task_text": task_text,
        "task_md_present": bool(task_text),
        "contract": contract,
        "dictionary": dictionary,
        "constraints": constraints,
        "datasets": datasets,
        "aux": aux,
        "case_json": case,
        "warnings": warnings,
        "input_dir": input_dir,
    }


def _extract_datasets(case: dict, input_dir: str, warnings: List[str],
                      aux_names: Sequence[str] = ()) -> List[dict]:
    """把 case.json 里的数据集登记与目录扫描结果合并成一个 uniform 列表。"""
    out: List[dict] = []
    raw = _find_first(case, DATASET_KEYS)
    entries: List[Any] = []
    if isinstance(raw, list):
        entries = raw
    elif isinstance(raw, dict):
        entries = [{"path": k, **(v if isinstance(v, dict) else {})} for k, v in raw.items()]

    for e in entries:
        if isinstance(e, str):
            e = {"path": e}
        if not isinstance(e, dict):
            continue
        path = e.get("path") or e.get("file") or e.get("name") or e.get("uri")
        if not isinstance(path, str):
            continue
        cand = path if os.path.isabs(path) else os.path.join(input_dir, path)
        if not os.path.exists(cand):
            alt = os.path.join(input_dir, os.path.basename(path))
            if os.path.exists(alt):
                cand = alt
            else:
                warnings.append(f"case.json 登记的数据文件不存在: {path}")
                continue
        out.append({
            "path": cand,
            "declared_name": e.get("name"),
            "role": e.get("role") or e.get("kind"),
            "table": e.get("table"),
            "query": e.get("query") or e.get("sql"),
            "target": e.get("target") or e.get("response") or e.get("y"),
            "group_by": e.get("group_by") or e.get("groups") or e.get("by"),
            "delimiter": e.get("delimiter"),
            "header": e.get("header"),
            "declared": True,
        })

    seen = {os.path.normcase(d["path"]) for d in out}
    # case.json 与辅助 JSON 是元数据，不是数据表
    meta_names = {"case.json"} | {n.lower() for n in aux_names}

    def _is_meta(path: str) -> bool:
        return os.path.basename(path).lower() in meta_names

    if not out:
        for p in mda_io.discover_inputs(input_dir):
            if os.path.normcase(p) in seen or _is_meta(p):
                continue
            out.append({"path": p, "declared": False})
    else:
        # 补充：目录里还有别的数据文件时也登记（多表场景），但标记 declared=False
        for p in mda_io.discover_inputs(input_dir):
            if os.path.normcase(p) not in seen and not _is_meta(p):
                out.append({"path": p, "declared": False})

    # 排序：声明的优先，SQLite 次之，其余按体积降序（大数据更像主表）
    def key(d):
        try:
            size = os.path.getsize(d["path"])
        except OSError:
            size = 0
        return (0 if d.get("declared") else 1,
                0 if d["path"].lower().endswith((".sqlite", ".db", ".sqlite3")) else 1,
                -size)
    out.sort(key=key)
    return out


# --------------------------------------------------------------------------- #
# 契约字段抽取
# --------------------------------------------------------------------------- #
def extract_required_fields(contract_raw: Any) -> List[str]:
    """从各种可能的契约形状里抽出"必需字段名"列表。"""
    if contract_raw is None:
        return []
    if isinstance(contract_raw, str):
        return [contract_raw]
    if isinstance(contract_raw, (list, tuple)):
        out = []
        for it in contract_raw:
            if isinstance(it, str):
                out.append(it)
            elif isinstance(it, dict):
                for k in ("name", "field", "key", "id"):
                    if isinstance(it.get(k), str):
                        out.append(it[k])
                        break
        return out
    if isinstance(contract_raw, dict):
        for key in ("fields", "required", "properties", "items", "schema"):
            sub = contract_raw.get(key)
            if isinstance(sub, dict):
                return list(sub.keys())
            if isinstance(sub, list):
                return extract_required_fields(sub)
        keys = [k for k in contract_raw.keys() if k not in ("version", "notes", "description")]
        return keys
    return []


# 产物 bundle 中每个条目的匹配关键词（小写、去下划线后做子串匹配）
_CONTRACT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "case_id": ("caseid", "case", "taskid", "id", "案例", "编号"),
    "status": ("status", "state", "runstatus", "状态"),
    "summary": ("summary", "abstract", "conclusion", "mainresult", "结论", "摘要"),
    "cleaned_table": ("cleaned", "clean", "cleanedtable", "cleaneddata", "清洗表",
                      "cleaned_dataset", "processed", "table"),
    "statistics": ("statistic", "stats", "analysis", "results", "descriptive", "inference",
                   "统计", "结果", "分析"),
    "figures": ("figure", "chart", "plot", "visual", "image", "图"),
    "report": ("report", "markdown", "writeup", "narration", "报告"),
    "code": ("code", "script", "program", "source", "代码"),
    "rules": ("rule", "policy", "decision", "规则"),
    "log": ("log", "trace", "日志"),
    "evidence": ("evidence", "provenance", "manifest", "snapshot", "hash", "证据", "来源"),
    "anomalies": ("anomal", "issue", "warning", "error", "exception", "quality",
                  "异常", "缺失", "质量"),
    "uncertainty": ("uncertain", "limitation", "caveat", "confidence", "不确定", "限制"),
    "row_counts": ("row", "count", "nrow", "rowcount", "行"),
    "versions": ("version", "env", "dependenc", "版本"),
    "field_dictionary": ("fielddictionary", "dictionary", "schemadict", "字段字典", "字段"),
    "datasets": ("dataset", "input", "source", "数据源", "输入"),
    "contract": ("contract", "schema", "output", "契约"),
    "checks": ("check", "validation", "audit", "quality", "检查", "校验"),
    "change_records": ("changerecord", "changelog", "changes", "revision", "变更记录",
                       "变更", "修改记录"),
}


def _is_empty_value(v: Any) -> bool:
    """空 dict / 空串 / None 不算"已解析"（避免空表早退时契约字段谎报 resolved）。

    空 list 视为合法值（例如"无异常"时 anomalies=[]、空表时 figures=[] 都是
    如实回答，而不是没解析出来）。
    """
    if v is None:
        return True
    if isinstance(v, (dict, str)) and len(v) == 0:
        return True
    return False


def _norm_field(name: str) -> str:
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", name.lower())
    return s


def resolve_contract(bundle: Dict[str, Any], required: Sequence[str]) -> dict:
    """把契约字段名映射到 bundle 值。

    返回 {"fields": {name: value}, "resolved": [...], "unresolved": [...],
          "resolution": [{field, target, method}]}
    """
    fields: Dict[str, Any] = {}
    resolved, unresolved, resolution = [], [], []
    for req in required:
        norm = _norm_field(req)
        best, best_score = None, 0.0
        for target, aliases in _CONTRACT_ALIASES.items():
            if target not in bundle:
                continue
            score = 0.0
            for al in aliases:
                if norm == al:
                    score = max(score, 1.0)
                elif al in norm or norm in al:
                    score = max(score, 0.75)
                elif len(al) >= 4 and al in norm:
                    score = max(score, 0.6)
            if score > best_score:
                best, best_score = target, score
        if best is not None and best_score >= 0.6 and not _is_empty_value(bundle[best]):
            fields[req] = bundle[best]
            resolved.append(req)
            resolution.append({"field": req, "target": best,
                               "method": "alias", "score": round(best_score, 2)})
        else:
            fields[req] = None
            unresolved.append(req)
            resolution.append({"field": req, "target": best if best else None,
                               "method": ("unresolved_empty" if best else "unresolved"),
                               "score": round(best_score, 2) if best else 0})
    return {"fields": fields, "resolved": resolved, "unresolved": unresolved,
            "resolution": resolution,
            "note": ("契约字段全部解析" if not unresolved else
                     "存在未解析的契约字段，已置 null 并在此登记，未编造填充")}
