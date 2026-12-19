#!/usr/bin/env python3
"""clean_spec.py —— 读「数据字典」「清洗工单」「输出契约」（确定性解析，读不到就说读不到）。

为什么单独一个模块
------------------
题面的三件现场材料（dictionary / workorder / output_contract）都是**运行时才出现**的，
字段名、格式、放在哪个路径都不固定。把它们收在这里，做三件事：

1. **容错定位**：`/input/case.json` 里多个候选键 + `materials/` 目录下按文件名兜底；
   路径既可以是字符串也可以是内联对象。
2. **容错解析**：JSON（dict-of-dicts / list-of-dicts / 混合）与 markdown 表格都能读；
   列名按同义词表匹配，不写死。
3. **如实报告**：`present`（题面声明了没有）/ `found`（真的读到了没有）/ `uncertainty`
   （读到了但哪部分没读懂）三个状态分开，绝不把「读不到」写成「没有规则」。

`format_dictionary()` / `format_workorder()` 生成的摘要会被写进 `plan.json`。
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import unicodedata

# 题面里这些材料可能挂在 case.json 的任一键上（按优先级）
DICT_KEYS = (
    "dictionary", "data_dictionary", "datadictionary", "dictionary_path",
    "data_dictionary_path", "dictionary_file", "field_dictionary", "codebook",
    "data_dict", "schema", "data_schema", "dictionary_json", "dictionary_md",
    "指标字典", "数据字典",
)
WORKORDER_KEYS = (
    "workorder", "work_order", "cleaning_workorder", "workorder_path",
    "work_order_path", "cleaning_plan", "cleaning_tasks", "cleaning_steps",
    "instructions", "tasks", "steps", "清洗工单", "工单",
)
CONTRACT_KEYS = (
    "output_contract", "output_contracts", "outputcontract", "output_spec", "contract",
    "deliverables_contract", "result_contract", "resultcontract", "required_outputs",
    "required_fields", "output_requirements", "output_fields", "expected_outputs",
    "output_schema", "result_schema", "deliverables_schema",
    "deliverables", "deliverables_list", "contract_fields", "输出契约", "交付契约",
    "交付清单", "必需字段",
)

# 字典列名同义词（按顺序匹配，长词优先命中：allowed_units 先于 unit）
COL_SYNONYMS = {
    "metric": ("metric", "metrics", "indicator", "property", "field", "variable",
               "name", "指标", "测点", "字段", "变量", "量"),
    "allowed_units": ("allowed_units", "allowed unit", "allowedunit", "permitted_units",
                      "permitted units", "units", "unit", "unit_allowed",
                      "允许单位", "可用单位", "单位"),
    "canonical_unit": ("canonical_unit", "target_unit", "standard_unit", "std_unit",
                       "基准单位", "规范单位", "标准单位"),
    "qc_min": ("qc_min", "min", "minimum", "lower", "lower_bound", "valid_min",
               "plausible_min", "min_value", "min_allowed", "下限", "最小值", "最小"),
    "qc_max": ("qc_max", "max", "maximum", "upper", "upper_bound", "valid_max",
               "plausible_max", "max_value", "max_allowed", "上限", "最大值", "最大"),
    "sentinels": ("sentinels", "sentinel", "missing_sentinels", "missing_values",
                  "缺失哨兵", "哨兵值", "缺失标记", "缺失值"),
    "description": ("description", "meaning", "semantics", "definition", "note",
                    "notes", "语义", "含义", "说明", "描述", "注释"),
}

_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


# ---------------------------------------------------------------- 小工具

def _norm(s) -> str:
    s = unicodedata.normalize("NFKC", "" if s is None else str(s)).strip().lower()
    return re.sub(r"[\s_\-·/]+", "", s)


def _num(cell):
    """从单元格里取数字；`≤1e18` / `>0` / `0–100` 都能读。返回 (lo, hi) 或 (None, None)。"""
    s = unicodedata.normalize("NFKC", "" if cell is None else str(cell)).strip()
    if not s:
        return None, None
    s = s.replace("<=", "≤").replace(">=", "≥")
    if s[0] in "≤≥<>":
        m = _NUM_RE.search(s)
        if not m:
            return None, None
        val = float(m.group(0))
        return (None, val) if s[0] in "≤<" else (val, None)
    nums = [float(x) for x in _NUM_RE.findall(s)]
    if not nums:
        return None, None
    if len(nums) >= 2:
        lo, hi = min(nums[0], nums[1]), max(nums[0], nums[1])
        return lo, hi
    return nums[0], None


def _bound(cell, is_max):
    """单个边界的解析：`0` / `≤1e18` / `>0` / `0–100` 都要能读。

    `_num` 对单个数字返回 (value, None)，本身分不清「这是下界还是上界」，
    所以由列的位置决定：qc_min 列的单值当下界，qc_max 列的单值当上界。
    这是原实现的一个真 bug：`qc_max=100` 会被读成 (100, None) 然后丢掉上界。
    """
    lo, hi = _num(cell)
    if hi is not None:
        return lo, hi
    if lo is None:
        return None, None
    return (None, lo) if is_max else (lo, None)


def _bounds(min_cell, max_cell):
    lo = hi = None
    a_lo, a_hi = _bound(min_cell, False)
    b_lo, b_hi = _bound(max_cell, True)
    lo = a_lo if a_lo is not None else b_lo
    hi = b_hi if b_hi is not None else a_hi
    return lo, hi


def _split_units(cell):
    if cell is None:
        return []
    if isinstance(cell, (list, tuple)):
        out = []
        for c in cell:
            out.extend(_split_units(c))
        return out
    s = unicodedata.normalize("NFKC", str(cell)).strip()
    if not s:
        return []
    # 逗号/分号/竖线/顿号分隔；`V / mV` 这种带空格的斜杠也拆开，
    # 但保留 `mg/L`、`mA/cm2` 这类无空格复合单位不拆。
    parts = re.split(r"[,;|、]| or |\s+/\s+", s)
    return [p.strip().strip("`") for p in parts if p.strip()]


def _md_tables(text):
    """扫出 markdown 里的所有表格，返回 [(header_cells, rows)]。"""
    lines = text.splitlines()
    tables, i = [], 0
    while i < len(lines) - 1:
        nxt = lines[i + 1]
        if "|" in lines[i] and "|" in nxt and re.match(r"^\s*\|?[\s:\-\|]+\|?\s*$", nxt) and "-" in nxt:
            header = [c.strip().strip("`").strip()
                      for c in lines[i].strip().strip("|").split("|")]
            rows, j = [], i + 2
            while j < len(lines) and "|" in lines[j]:
                cells = [c.strip().strip("`").strip()
                         for c in lines[j].strip().strip("|").split("|")]
                if any(cells):
                    rows.append(cells)
                j += 1
            tables.append((header, rows))
            i = j
        else:
            i += 1
    return tables


def _csv_table(text):
    """读取 CSV/TSV/分号分隔的字典表（无 markdown 管道时使用）。"""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if len(lines) < 2:
        return None
    head = lines[0]
    delim = ","
    if head.count("\t") > head.count(",") and head.count("\t") > head.count(";"):
        delim = "\t"
    elif head.count(";") > head.count(","):
        delim = ";"
    try:
        rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim))
    except csv.Error:
        return None
    rows = [[str(c).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(c for c in r)]
    if len(rows) < 2:
        return None
    header, body = rows[0], rows[1:]
    if not any(_col_field(h) == "metric" for h in header):
        return None
    return header, body


def _col_field(header_cell: str):
    """表头单元格 → 规范列名。长同义词优先，避免 `unit` 抢走 `allowed_units`。"""
    nc = _norm(header_cell)
    best, best_len = None, -1
    for field, syns in COL_SYNONYMS.items():
        for syn in syns:
            ns = _norm(syn)
            if nc == ns and len(ns) > best_len:
                best, best_len = field, len(ns)
    if best:
        return best
    for field, syns in COL_SYNONYMS.items():
        for syn in syns:
            ns = _norm(syn)
            if ns and ns in nc and len(ns) > best_len:
                best, best_len = field, len(ns)
    return best


# ---------------------------------------------------------------- 路径定位

def _search_dirs(case_path):
    base = os.path.dirname(os.path.abspath(case_path)) if case_path else "."
    return [base, os.path.join(base, "materials"), "/input", "/input/materials",
            os.path.join(base, "..", "input"), os.getcwd()]


def _resolve(value, case_path, kind: str):
    """把键值解析成 (内容, 路径, 形态)。内容 = dict/list（内联）或 str（文件正文）。"""
    if value is None:
        return None, None, None
    if isinstance(value, (dict, list)):
        if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
            # 字符串列表可能是"文件名列表"，也可能就是工单条目
            cand = _find_file(value[0], case_path, kind)
            if cand:
                return _read_file(cand), cand, "file"
        return value, None, "inline"
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None, None, None
        p = _find_file(s, case_path, kind)
        if p:
            return _read_file(p), p, "file"
        if "\n" in s or "|" in s or len(s) > 120:
            return s, None, "inline_text"
    return None, None, None


def _find_file(name, case_path, kind):
    if not isinstance(name, str) or not name.strip():
        return None
    name = name.strip()
    if os.path.isabs(name):
        return name if os.path.exists(name) else None
    for d in _search_dirs(case_path):
        p = os.path.normpath(os.path.join(d, name))
        if os.path.isfile(p):
            return p
    # 文件名兜底：按 kind 在 materials 里找
    pats = {
        "dictionary": (r"dict|codebook|schema|data.?dict|指标|字典",),
        "workorder": (r"work.?order|cleaning|工单|任务单",),
    }.get(kind, ())
    for d in _search_dirs(case_path):
        if not os.path.isdir(d):
            continue
        try:
            for fn in sorted(os.listdir(d)):
                if not re.search(r"\.(json|md|txt|csv|ya?ml)$", fn, re.I):
                    continue
                for pat in pats:
                    if re.search(pat, fn, re.I):
                        return os.path.join(d, fn)
        except OSError:
            continue
    return None


def _read_file(path):
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "cp1252", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _pick_key(case: dict, keys):
    """在 case 及其 materials/inputs 子对象（含 list-of-dicts）里按候选键找值。

    显式写 `null` 的键视为「未声明」（继续找别的别名；都没有就返回 None），
    否则 `output_contract: null` 会被当成「声明了契约却解析不出字段」而误判 blocked。
    materials 列表里以文件名标注的材料（{"name": "dictionary.md", "content": ...}）也能按
    文件名匹配到候选键。
    """
    if not isinstance(case, dict):
        return None, None
    scopes = [case]
    extra_scopes = []
    for sub in ("materials", "inputs", "meta", "config", "resources"):
        v = case.get(sub)
        if isinstance(v, dict):
            scopes.append(v)
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, dict):
                    scopes.append(it)
                    extra_scopes.append(it)
    for scope in scopes:
        norm_keys = {_norm(k): k for k in scope.keys()}
        for want in keys:
            wk = _norm(want)
            if wk in norm_keys:
                v = scope[norm_keys[wk]]
                if v is None:
                    continue
                return wk, v
    # materials 列表条目：{"name"/"filename": "...dictionary.md", "content"/"path": ...}
    for it in extra_scopes:
        nm = ""
        for nk in ("name", "filename", "file_name", "file", "path"):
            v = it.get(nk)
            if isinstance(v, str) and v.strip():
                nm = _norm(v)
                break
        if not nm:
            continue
        for want in keys:
            wk = _norm(want)
            if wk and wk in nm:
                for ck in ("content", "text", "body", "markdown", "data", "value",
                           "path", "file", "filename", "name"):
                    v = it.get(ck)
                    if isinstance(v, str) and not v.strip():
                        continue
                    if isinstance(v, str) and ck in ("name", "filename", "file") \
                            and not re.search(r"[\\/]|\.(json|md|txt|ya?ml)$", v, re.I):
                        continue
                    if isinstance(v, (str, dict, list)):
                        return wk, v
                break
    return None, None


def _discover_file(case_path, pattern):
    """case.json 没声明键时，在 case 同目录 / materials / /input 下按文件名找材料。"""
    if not case_path:
        return None
    base = os.path.dirname(os.path.abspath(case_path))
    seen = set()
    for d in (base, os.path.join(base, "materials"), "/input", "/input/materials"):
        d_abs = os.path.abspath(d)
        if d_abs in seen or not os.path.isdir(d_abs):
            continue
        seen.add(d_abs)
        try:
            for fn in sorted(os.listdir(d_abs)):
                if fn.lower() == os.path.basename(case_path).lower():
                    continue
                if not re.search(r"\.(json|md|txt|ya?ml)$", fn, re.I):
                    continue
                if not re.search(pattern, fn, re.I):
                    continue
                p = os.path.join(d_abs, fn)
                if os.path.isfile(p):
                    return p
        except OSError:
            continue
    return None


def _parse_json_text(t):
    try:
        return json.loads(t)
    except Exception:
        return None


# ---------------------------------------------------------------- 字典

def _norm_entry(name, obj, inherited_sentinels=()):
    o = obj if isinstance(obj, dict) else {}
    units = []
    for k in ("allowed_units", "allowed unit", "allowedunit", "permitted_units",
              "units", "unit", "unit_allowed", "允许单位", "单位"):
        if k in o:
            units = _split_units(o[k])
            break
    lo = hi = None
    qc = o.get("qc") if isinstance(o.get("qc"), dict) else {}
    head = o if not qc else dict(qc, **{k: v for k, v in o.items() if k not in qc})
    for k in ("qc_min", "min", "minimum", "lower", "lower_bound", "valid_min",
              "plausible_min", "min_value", "下限", "最小值"):
        if k in head:
            lo, hi = _bound(head[k], False)
            break
    for k in ("qc_max", "max", "maximum", "upper", "upper_bound", "valid_max",
              "plausible_max", "max_value", "上限", "最大值"):
        if k in head:
            lo2, hi2 = _bound(head[k], True)
            if hi2 is not None:
                hi = hi2
            if lo is None and lo2 is not None:
                lo = lo2
            break
    desc = ""
    for k in ("description", "meaning", "semantics", "definition", "note", "notes",
              "语义", "含义", "说明", "描述"):
        if k in o and isinstance(o[k], str):
            desc = o[k]
            break
    sent = []
    for k in ("sentinels", "missing_sentinels", "sentinel", "missing_values",
              "缺失哨兵", "哨兵值"):
        if k in o:
            sent = [str(x) for x in (_split_units(o[k]) if not isinstance(o[k], (int, float)) else [o[k]])]
            break
    if not sent:
        sent = [str(x) for x in inherited_sentinels]
    canon = ""
    for k in ("canonical_unit", "target_unit", "standard_unit", "基准单位"):
        if k in o and isinstance(o[k], str):
            canon = o[k]
            break
    return {
        "metric": name,
        "allowed_units": units,
        "canonical_unit": canon or (units[0] if units else ""),
        "qc_min": lo,
        "qc_max": hi,
        "description": desc,
        "sentinels": sent,
        "declared": True,
    }


def _dict_from_json(obj):
    """从 JSON 结构的多个可能形态里抽出 [{metric, ...}] 与全局哨兵。"""
    metrics, sentinels, shape = [], [], "unknown"
    if isinstance(obj, list):
        shape = "list_of_entries"
        for it in obj:
            if isinstance(it, dict):
                name = (it.get("metric") or it.get("name") or it.get("field")
                        or it.get("指标") or "")
                if name:
                    metrics.append(_norm_entry(str(name), it,
                                               it.get("sentinels") or obj if False else ()))
    elif isinstance(obj, dict):
        for sk in ("sentinels", "missing_sentinels", "sentinel_values", "缺失哨兵"):
            if sk in obj and isinstance(obj[sk], (list, tuple, str)):
                sentinels = [str(x) for x in _split_units(obj[sk])]
        container = None
        for ck in ("metrics", "indicators", "fields", "properties", "columns",
                   "variables", "指标", "字段"):
            if isinstance(obj.get(ck), (dict, list)):
                container = obj[ck]
                shape = f"dict.{ck}"
                break
        if container is None:
            # 退化形态：根就是 {metric: {...}}
            if obj and all(isinstance(v, dict) for v in obj.values()):
                container = obj
                shape = "dict.root"
        if isinstance(container, dict):
            for name, ent in container.items():
                metrics.append(_norm_entry(str(name), ent, sentinels))
        elif isinstance(container, list):
            for it in container:
                if isinstance(it, dict):
                    name = (it.get("metric") or it.get("name") or it.get("field")
                            or it.get("指标") or "")
                    if name:
                        metrics.append(_norm_entry(str(name), it, sentinels))
    return metrics, sentinels, shape


def _dict_from_table(header, rows):
    """从 markdown/CSV 表格抽字典。列名按同义词匹配。"""
    fields = [_col_field(h) for h in header]
    if "metric" not in fields:
        return [], [], {}
    idx = {}
    for i, f in enumerate(fields):
        if f and f not in idx:
            idx[f] = i
    metrics, sentinels, warnings = [], [], []
    for row in rows:
        def cell(f):
            i = idx.get(f)
            return row[i] if i is not None and i < len(row) else ""
        name = cell("metric")
        if not name or not str(name).strip():
            continue
        lo, hi = _bounds(cell("qc_min"), cell("qc_max"))
        sent = [str(x) for x in _split_units(cell("sentinels"))] if "sentinels" in idx else []
        ent = {
            "metric": str(name).strip(),
            "allowed_units": _split_units(cell("allowed_units")),
            "canonical_unit": str(cell("canonical_unit")).strip(),
            "qc_min": lo,
            "qc_max": hi,
            "description": str(cell("description")).strip(),
            "sentinels": sent,
            "declared": True,
        }
        if not ent["canonical_unit"] and ent["allowed_units"]:
            ent["canonical_unit"] = ent["allowed_units"][0]
        metrics.append(ent)
        if not ent["allowed_units"]:
            warnings.append(f"指标 {ent['metric']} 没有声明允许单位")
    return metrics, sentinels, {"columns": {f: header[i] for i, f in enumerate(fields) if f},
                                "warnings": warnings}


def _sentinels_from_prose(text):
    """字典里常把哨兵写成一句话（`## 缺失哨兵` 段 + 反引号 token），不是表格列。

    只取反引号里的短 token：宁可取不到，也不把整句中文切成垃圾哨兵。
    """
    out, active = [], False
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s.startswith("#"):
            active = bool(re.search(r"哨兵|sentinel|缺失标记|missing.?value", s, re.I))
            continue
        if not active or not s:
            continue
        for t in re.findall(r"`([^`]{1,12})`", s):
            t = t.strip()
            if t and t not in out:
                out.append(t)
    return out


def load_dictionary(case, case_path) -> dict:
    """读数据字典。present=题面声明了（或按文件名在 materials 里发现）；found=真的读到了。"""
    key, value = _pick_key(case, DICT_KEYS)
    res = {"present": False, "found": False, "key": key, "path": None, "format": None,
           "metrics": {}, "metric_list": [], "sentinels": [], "fields": {},
           "warnings": [], "uncertainty": []}
    auto_path = None
    if key is None:
        auto_path = _discover_file(
            case_path, r"(data[_-]?dictionary|dictionary|codebook|指标字典|数据字典|字典)")
    if key is None and auto_path is None:
        res["uncertainty"].append("case.json 未声明数据字典：本次没有字段语义/单位/QC 上下限可用，"
                                  "相关核验按「无规则」处理（不假装读过）")
        return res

    auto = key is None and auto_path is not None
    if not auto:
        res["present"] = True
    if auto:
        res["key"] = "materials:auto"
        res["discovered"] = True
        content, path, how = _read_file(auto_path), auto_path, "file"
    else:
        content, path, how = _resolve(value, case_path, "dictionary")
    if content is None:
        if auto:
            res["present"] = False
            res["uncertainty"].append(
                "自动发现到字典文件（%s）但读不到/无法定位：按未声明字典处理（soft，不阻断）"
                % auto_path)
            res["warnings"].append("dictionary_auto_unavailable")
        else:
            res["uncertainty"].append(f"声明了数据字典（键 {key} = {value!r}）但既不是内联对象、"
                                      "也没在 case 同目录 / materials / /input 下找到该文件")
            res["warnings"].append("dictionary_not_found")
        return res

    res["path"] = path
    res["how"] = how
    obj = content if isinstance(content, (dict, list)) else _parse_json_text(content)
    metrics, sentinels, shape = [], [], None
    if isinstance(obj, (dict, list)):
        res["format"] = "json"
        metrics, sentinels, shape = _dict_from_json(obj)
        # 兼容 { "dictionary"/"data_dictionary"/"data": { "metrics": ... } } 包装对象
        if not metrics and isinstance(obj, dict):
            for wk in ("dictionary", "data_dictionary", "data", "codebook", "schema", "spec"):
                sub = obj.get(wk)
                if isinstance(sub, (dict, list)):
                    m2, s2, sh2 = _dict_from_json(sub)
                    if m2:
                        metrics, sentinels, shape = m2, (s2 or sentinels), sh2
                        break
    else:
        text = content if isinstance(content, str) else ""
        tables = _md_tables(text)
        if tables:
            res["format"] = "markdown_table"
            best = None
            for header, rows in tables:
                f = [_col_field(h) for h in header]
                if "metric" in f:
                    best = (header, rows)
                    break
            if best:
                metrics, sentinels, meta = _dict_from_table(*best)
                res["warnings"].extend(meta.get("warnings", []))
                res["fields"] = meta.get("columns", {})
            else:
                res["uncertainty"].append("读到了 markdown 表格，但没有可识别的「指标」列"
                                          "（尝试过 metric/indicator/property/指标/字段 等列名）")
        else:
            csv_table = _csv_table(text)
            if csv_table:
                res["format"] = "csv_table"
                metrics, sentinels, meta = _dict_from_table(*csv_table)
                res["warnings"].extend(meta.get("warnings", []))
                res["fields"] = meta.get("columns", {})
            else:
                res["format"] = "text"
                res["uncertainty"].append("字典文件既不是 JSON 也没有 markdown 表格："
                                          "已保存原文但未解析出任何指标规则")

    for m in metrics:
        k = _norm(m["metric"])
        if k in res["metrics"]:
            res["warnings"].append(f"指标 {m['metric']} 在字典里重复出现，取第一条")
            continue
        res["metrics"][k] = m
        res["metric_list"].append(m)
    res["shape"] = shape
    if not sentinels and isinstance(content, str):
        sentinels = _sentinels_from_prose(content)
        if sentinels:
            res["warnings"].append("哨兵表来自字典的散文段（`## 缺失哨兵` + 反引号 token），不是表格列")
    if not sentinels:
        for m in res["metric_list"]:
            for s in m.get("sentinels", []):
                if s not in sentinels:
                    sentinels.append(s)
    res["sentinels"] = sentinels
    res["found"] = True

    if not res["metric_list"]:
        res["uncertainty"].append("字典读到了，但没有解析出任何指标条目（格式未识别）")
        res["found"] = False
    if auto:
        if res["found"]:
            res["present"] = True
        else:
            res["present"] = False
            res["uncertainty"].append(
                "自动发现到字典文件但未解析出指标：按未声明字典处理（soft，不阻断）")
    return res


# ---------------------------------------------------------------- 工单

NEGATION = re.compile(r"不得|不要|禁止|勿|不许|无需|不需要|never|do not|don't|without|no\b", re.I)
IMPUTE_VERB = ("插补", "填补", "填充", "均值替代", "用均值", "用中位数", "插值",
               "impute", "fill missing", "fill in", "replace missing")

OP_RULES = [
    # BOM 必须排在 mojibake 之前：`去除 BOM（UTF-8 EF BB BF）` 里的 "UTF-8" 会把
    # 条目误判成编码条目，而 BOM 才是它真正要干的事。
    ("bom", ("bom",)),
    ("sentinels", ("哨兵", "sentinel", "-999", "n.d.", "缺失值", "missing value",
                   "missing-value", "识别缺失", "标为缺失")),
    ("mojibake", ("乱码", "mojibake", "编码", "encoding", "字符集", "charset",
                  "utf", "utf-8", "gbk")),
    ("eol", ("行尾", "换行符", "line ending", "crlf", "line ending")),
    ("csv_quote", ("引号", "quote", "分隔符", "delimiter", "csv 格式", "转义")),
    ("units", ("单位", "unit", "换算", "convert", "归一化单位")),
    ("qc", ("qc", "上下限", "越界", "合理范围", "quality control", "阈值", "范围检查",
            "out of range")),
    ("dedupe", ("重复", "去重", "dedup", "duplicate")),
    ("contract", ("output_contract", "交付契约", "输出契约", "交付清单")),
]


def classify_item(text: str):
    """把一条工单条目分类成可执行的 op。返回 (op, note)。

    op 取值：sentinels / mojibake / bom / eol / csv_quote / units / qc / dedupe /
    contract / refuse_impute（题面禁令，必须拒绝执行）/ unclassified（读不懂，交人）。
    """
    t = unicodedata.normalize("NFKC", text or "")
    low = t.lower()
    if any(v in low for v in IMPUTE_VERB):
        if NEGATION.search(t):
            return "sentinels", "条目本身是禁令（不得填补）：按缺失语义处理，不插补"
        return "refuse_impute", "条目要求插补缺失值 —— 与题面禁令冲突，拒绝执行并记录"
    for op, kws in OP_RULES:
        if any(k in low for k in kws):
            return op, ""
    return "unclassified", "没有可识别的动作动词：不猜，交人确认"


def _wo_items_from_text(text):
    """从 markdown / 纯文本里抽条目：编号行、bullet、`- [ ]` 复选框、表格行。

    优先级很重要：若文件里有显式的列表标记，就**只**取列表项——
    否则工单开头的说明段落会被当成条目（那会把「完成情况」污染成一堆 needs_human）。
    """
    items = []
    for header, rows in _md_tables(text):
        fields = [_norm(h) for h in header]
        act_i = next((i for i, f in enumerate(fields)
                      if f in ("action", "step", "task", "instruction", "动作", "步骤", "任务")), None)
        if act_i is None:
            continue
        items.extend(str(r[act_i]).strip() for r in rows if act_i < len(r) and str(r[act_i]).strip())
    if items:
        return items

    MARKER = re.compile(r"^\s*(?:[-*+]\s+|\[[ xX]\]\s*|\d+[.)、]\s*|\(\d+\)\s*|第\s*\d+\s*[步条]\s*[:：]?)")
    marked, plain = [], []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("---") or s.startswith("|"):
            continue
        m = MARKER.match(s)
        body = s[m.end():].strip() if m else s
        if not body:
            continue
        (marked if m else plain).append(body)
    return marked if marked else plain


def load_workorder(case, case_path) -> dict:
    key, value = _pick_key(case, WORKORDER_KEYS)
    res = {"present": False, "found": False, "key": key, "path": None, "format": None,
           "items": [], "warnings": [], "uncertainty": []}
    auto_path = None
    if key is None:
        auto_path = _discover_file(
            case_path, r"(work[_-]?order|cleaning[_-]?workorder|清洗工单|工单|任务单)")
    if key is None and auto_path is None:
        res["uncertainty"].append("case.json 未声明清洗工单：本次没有工单可执行，"
                                  "产物里不会声称「按工单完成」")
        return res
    auto = key is None and auto_path is not None
    if not auto:
        res["present"] = True

    raw_items = []
    if auto:
        res["key"] = "materials:auto"
        res["discovered"] = True
        content, path, how = _read_file(auto_path), auto_path, "file"
    else:
        content, path, how = _resolve(value, case_path, "workorder")
    if content is None:
        if auto:
            res["present"] = False
            res["uncertainty"].append(
                "自动发现到工单文件（%s）但读不到/无法定位：按未声明工单处理（soft，不阻断）"
                % auto_path)
            res["warnings"].append("workorder_auto_unavailable")
        else:
            res["uncertainty"].append(f"声明了清洗工单（键 {key}）但内容无法定位/解析")
            res["warnings"].append("workorder_not_found")
        return res
    res["path"] = path
    # 从文件读到的 JSON 工单在 _read_file 里是文本；先尝试解析成 list/dict，
    # 否则会把 `{` / `"items": [` 当成工单条目（JSON 文件工单形同虚设）。
    if isinstance(content, str):
        _j = _parse_json_text(content.strip())
        if _j is not None:
            content = _j
    if isinstance(content, list):
        res["format"] = "json_list"
        for it in content:
            if isinstance(it, dict):
                raw_items.append(str(it.get("action") or it.get("step") or it.get("task")
                                     or it.get("text") or it))
            else:
                raw_items.append(str(it))
    elif isinstance(content, dict):
        res["format"] = "json_object"
        for k in ("items", "steps", "tasks", "actions", "workorder", "instructions", "指令"):
            if isinstance(content.get(k), list):
                for it in content[k]:
                    if isinstance(it, dict):
                        raw_items.append(str(it.get("action") or it.get("step") or it.get("task")
                                             or it.get("instruction") or it.get("text")
                                             or it.get("description") or it))
                    else:
                        raw_items.append(str(it))
                break
        if not raw_items:
            for k in ("text", "content", "instructions", "description", "markdown", "raw"):
                if isinstance(content.get(k), str) and content[k].strip():
                    res["format"] = "text"
                    raw_items = _wo_items_from_text(content[k])
                    break
        if not raw_items:
            res["uncertainty"].append("工单是 JSON 对象但找不到条目列表（试过 items/steps/tasks/actions）")
    else:
        text = content if isinstance(content, str) else ""
        res["format"] = "text"
        raw_items = _wo_items_from_text(text)

    for i, txt in enumerate(raw_items, 1):
        txt = " ".join(str(txt).split())
        if not txt:
            continue
        op, note = classify_item(txt)
        res["items"].append({
            "item_id": f"W{i:02d}",
            "text": txt[:400],
            "op": op,
            "note": note,
            "status": "pending",
        })
    res["found"] = bool(res["items"])
    if not res["found"]:
        res["uncertainty"].append("工单读到了，但没有抽取出任何条目")
    if auto:
        if res["found"]:
            res["present"] = True
        else:
            res["present"] = False
            res["uncertainty"].append(
                "自动发现到工单文件但未抽取到任何条目：按未声明工单处理（soft，不阻断）")
    return res


# ---------------------------------------------------------------- 输出契约

# 契约条目里可能表示「字段名」/「说明」的键
_CONTRACT_NAME_KEYS = ("name", "field", "key", "id", "title", "output", "artifact",
                       "field_name", "字段", "字段名", "名称", "键")
_CONTRACT_DESC_KEYS = ("description", "desc", "note", "notes", "meaning", "explanation",
                       "说明", "描述", "含义")
_CONTRACT_WRAPPER_KEYS = ("properties", "fields", "output_fields", "outputs", "deliverables",
                          "deliverables_list", "required_fields", "required_outputs",
                          "required", "columns", "field_list", "keys", "items")
_SCHEMA_META_KEYS = {"$schema", "$id", "$defs", "definitions", "type",
                     "additionalproperties", "patternproperties", "examples", "default"}


def _contract_desc(d):
    if not isinstance(d, dict):
        return d if isinstance(d, str) else ""
    norm = {_norm(k): v for k, v in d.items()}
    for want in _CONTRACT_DESC_KEYS:
        v = norm.get(_norm(want))
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _contract_add(fields, name, desc=""):
    if name is None:
        return
    n = str(name).strip().strip("`\"'")
    if not n or n in ("-", "—"):
        return
    if n not in fields:
        fields[n] = desc if isinstance(desc, str) else ""


def _contract_name_of_item(d):
    """list-of-dicts 条目 → 字段名：先找 name/field/key/... 键，再退到单键映射。"""
    norm = {_norm(k): v for k, v in d.items()}
    for want in _CONTRACT_NAME_KEYS:
        v = norm.get(_norm(want))
        if isinstance(v, str) and v.strip():
            return v.strip(), _contract_desc(d)
    if len(d) == 1:
        k, v = next(iter(d.items()))
        desc = v if isinstance(v, str) else _contract_desc(v)
        return str(k).strip(), desc if isinstance(desc, str) else ""
    return "", ""


def _contract_from_obj(value, fields, depth=0):
    """把契约的各种形态归一成有序字段名（写入 fields dict，保持首次出现顺序）。

    支持：字段名列表、list-of-dicts（name/field/description）、{字段: 说明}、
    JSON Schema（properties + required，仅 properties 无 required 也行）、
    wrapper 对象（fields/outputs/deliverables/required_fields/...）、逗号/换行文本。
    """
    if depth > 4 or value is None:
        return
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return
        if s[0] in "[{":
            parsed = _parse_json_text(s)
            if isinstance(parsed, (dict, list)):
                _contract_from_obj(parsed, fields, depth + 1)
                return
        if "\n" in s:
            # 多行文本 / markdown：跳过标题、代码围栏、表格分隔线，逐行取字段
            for ln in s.splitlines():
                ln = ln.strip()
                if not ln or ln.startswith("#") or ln.startswith("```") or ln.startswith("<!--"):
                    continue
                if re.fullmatch(r"\|?[\s:\-|]+\|?", ln) and "-" in ln:
                    continue
                if ln.startswith("|") and ln.endswith("|"):
                    cells = [c.strip().strip("`\"'") for c in ln.strip("|").split("|")]
                    if len(cells) == 1:
                        _contract_add(fields, cells[0], "")
                    elif len(cells) >= 2 and _norm(cells[0]) not in ("field", "name", "字段", "字段名"):
                        _contract_add(fields, cells[0], cells[1])
                    continue
                p = re.sub(r"^\s*(?:[-*+•]|\d+[.)、])\s*", "", ln).strip().strip("`\"'")
                if re.match(r"^[A-Za-z_][\w\-]*\s*:", p):
                    k, desc = p.split(":", 1)
                    _contract_add(fields, k.strip(), desc.strip())
                else:
                    _contract_add(fields, p, "")
            return
        parts = re.split(r"[,;、\n]+", s) if re.search(r"[,;、\n]", s) else re.split(r"\s+", s)
        for part in parts:
            p = re.sub(r"^\s*(?:[-*+•]|\d+[.)、])\s*", "", part).strip().strip("`\"'")
            _contract_add(fields, p, "")
        return
    if isinstance(value, (list, tuple)):
        for it in value:
            if isinstance(it, str):
                parts = (re.split(r"[,;、\n]+", it)
                         if re.search(r"[,;、\n]", it) else [it])
                for part in parts:
                    _contract_add(fields, part.strip().strip("`\"'"), "")
            elif isinstance(it, dict):
                name, desc = _contract_name_of_item(it)
                if name:
                    _contract_add(fields, name, desc)
                    continue
                norm_keys = {_norm(k) for k in it}
                if any(_norm(w) in norm_keys for w in _CONTRACT_WRAPPER_KEYS):
                    _contract_from_obj(it, fields, depth + 1)
                else:
                    # 无 name 键的多键 dict：按 {字段: 说明} 处理（兼容旧行为）
                    for k, v in it.items():
                        _contract_add(fields, k,
                                      v if isinstance(v, str)
                                      else (_contract_desc(v) if isinstance(v, dict) else ""))
            elif isinstance(it, (list, tuple)):
                _contract_from_obj(it, fields, depth + 1)
        return
    if isinstance(value, dict):
        norm_map = {_norm(k): k for k in value.keys()}
        # JSON Schema：properties 决定字段与顺序，required 只补 properties 里没出现的
        prop_key = norm_map.get("properties")
        if prop_key is not None and isinstance(value.get(prop_key), dict):
            for pk, pv in value[prop_key].items():
                if isinstance(pv, dict):
                    _contract_add(fields, pk, _contract_desc(pv))
                elif isinstance(pv, str):
                    _contract_add(fields, pk, pv)
                else:
                    _contract_add(fields, pk, "")
            for req in ("required", "required_fields"):
                rk = norm_map.get(_norm(req))
                if isinstance(value.get(rk), list):
                    for r in value[rk]:
                        if isinstance(r, str):
                            _contract_add(fields, r, "")
            return
        # wrapper 对象：fields / outputs / deliverables / required_fields / required ...
        wrappers = []
        for w in _CONTRACT_WRAPPER_KEYS:
            k = norm_map.get(_norm(w))
            if k is None:
                continue
            v = value[k]
            if isinstance(v, (list, tuple, dict)) or (isinstance(v, str) and v.strip()):
                wrappers.append((w, v))
        wrapper_norms = {_norm(w) for w in _CONTRACT_WRAPPER_KEYS}
        meta_norms = {_norm(x) for x in _CONTRACT_DESC_KEYS} | _SCHEMA_META_KEYS
        other_keys = [k for k in value
                      if _norm(k) not in wrapper_norms and _norm(k) not in meta_norms]
        strong = any(isinstance(v, (list, tuple, dict)) for _w, v in wrappers)
        if wrappers and (strong or not other_keys):
            for w, v in wrappers:
                if isinstance(v, str) and other_keys:
                    _contract_add(fields, w, v)
                else:
                    _contract_from_obj(v, fields, depth + 1)
            return
        # 纯字段映射 {字段: 说明}；schema 元数据键（type/$schema…）不算字段
        if value and all(_norm(k) in _SCHEMA_META_KEYS for k in value):
            return
        for k, v in value.items():
            _contract_add(fields, k,
                          v if isinstance(v, str)
                          else (_contract_desc(v) if isinstance(v, dict) else ""))


def load_contract(case, case_path=None) -> dict:
    """读 output_contract 并归一成 {字段名: 说明}。字段名必须原样出现在 result.json 根上。"""
    key, value = _pick_key(case, CONTRACT_KEYS)
    res = {"present": False, "key": key, "fields": {}, "order": [], "uncertainty": []}
    if key is None or value is None:
        return res
    res["present"] = True
    if isinstance(value, str):
        s = value.strip()
        if re.fullmatch(r"[^\s,;]+\.(json|md|txt|ya?ml)", s, re.I):
            content, path, how = _resolve(s, case_path, "contract")
            if content is None and os.path.isfile(s):
                content, path, how = _read_file(s), s, "file"
            res["path"] = path
            if content is None:
                res["uncertainty"].append(
                    f"声明了 output_contract（键 {key} = {s!r}）但文件没找到")
                return res
            value = content
    fields = {}
    _contract_from_obj(value, fields)
    res["fields"] = fields
    res["order"] = list(fields.keys())
    if not fields:
        res["uncertainty"].append(f"声明了 output_contract（键 {key}）但解析不出字段名列表")
    return res


# ---------------------------------------------------------------- 汇总

def load_spec(case, case_path) -> dict:
    return {
        "dictionary": load_dictionary(case, case_path),
        "workorder": load_workorder(case, case_path),
        "contract": load_contract(case, case_path),
    }


def sentinel_pool(dictionary: dict, workorder: dict = None) -> list:
    """哨兵表 = 字典声明的 + 工单里出现的（题面点名 -999/-9999/n.d./N/A/#N/A 等默认在 kit 里）。"""
    pool = list(dictionary.get("sentinels") or [])
    for m in dictionary.get("metric_list") or []:
        for s in m.get("sentinels") or []:
            if str(s) not in pool:
                pool.append(str(s))
    return pool


def summary_lines(dictionary: dict, workorder: dict, contract: dict) -> list:
    """人读摘要（进 issues.md / report.md）。"""
    out = []
    d = dictionary
    if not d.get("present"):
        out.append("- 数据字典：**未声明**（case.json 里没有 dictionary 类键）→ 无字段/单位/QC 规则可用")
    elif not d.get("found"):
        out.append(f"- 数据字典：**声明了但没读到/没解析出**（键 `{d.get('key')}`）→ "
                   "不假装读过，全部规则按缺失处理")
    else:
        out.append(f"- 数据字典：`{d.get('path') or '(内联)'}` 格式 {d.get('format')}，"
                   f"解析出 **{len(d.get('metric_list') or [])}** 个指标"
                   f"（全局哨兵 {len(d.get('sentinels') or [])} 条）")
        for m in (d.get("metric_list") or [])[:12]:
            out.append(f"  - `{m['metric']}`：单位 {m['allowed_units'] or '未声明'}，"
                       f"QC [{m['qc_min']}, {m['qc_max']}]")
    w = workorder
    if not w.get("present"):
        out.append("- 清洗工单：**未声明** → 无逐项报告可做")
    elif not w.get("found"):
        out.append("- 清洗工单：**声明了但没读到/没抽取到条目**")
    else:
        ops = {}
        for it in w.get("items") or []:
            ops[it["op"]] = ops.get(it["op"], 0) + 1
        out.append(f"- 清洗工单：`{w.get('path') or '(内联)'}`，**{len(w['items'])}** 条，"
                   f"动作分类 {ops}")
    c = contract
    if c.get("present"):
        out.append(f"- 输出契约：{len(c.get('order') or [])} 个字段必须镜像到 result.json 根："
                   f"{c.get('order')}")
    else:
        out.append("- 输出契约：未声明")
    return out
