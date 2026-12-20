#!/usr/bin/env python3
"""stats_prep.py —— 读数据与分析要求，做描述统计与前提体检，给出可复算的数字。

不调用模型。输出：
  work/plan.json    数据结构（列/行/缺失）、来源溯源（数据集族/版本/SQLite 库表列）、
                    分组描述统计、前提体检结果、候选检验、待确认项
  work/data.json    逐行原始数据（供复算与溯源；不改写、不插补）

输入源由 `datasource.py` 统一适配：
  case.json 内嵌 rows/table → SQLite(.db/.sqlite) → 分隔符文本 → UCI CSV 快照

用法：
    python scripts/stats_prep.py --input /input --out /app/work
    python scripts/stats_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contract as C  # noqa: E402
import datasource as DS  # noqa: E402
import statkit as K  # noqa: E402
import statsmath as M  # noqa: E402
import tabular as T  # noqa: E402

# 窄编码控制台（Windows 默认 GBK）会把中文/特殊符号打成 UnicodeEncodeError，
# 让一个本来正确的运行变成 rc=1。把自身输出改成 utf-8 + replace，只影响显示。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                            # noqa: BLE001
        pass


# --------------------------------------------------------------------------- 列选择（分组 / 目标）

GROUP_CUE_PATTERNS = [re.compile(p, re.I) for p in (
    r"按[^，。；,\n]{0,24}(?:分组|分类|区分)",
    r"分组", r"组间", r"各组", r"组别",
    r"(?:三|两|多|不同|各)\s*个?\s*(?:物种|品种|类别|组别|组|处理|栽培品种|类群|分类)",
    r"group(?:ed|ing)?\s+by",
    r"\bby\s+(?:class|group|species|cultivar|type|category|site|cohort)\b",
    r"between\s+[a-z ]*groups?",
    r"across\s+[a-z_][a-z0-9_]*",
    r"three\s+[a-z]+\s+(?:groups?|classes|species|cultivars?)",
    r"比较[^。；\n]{0,30}(?:种|个|类|组|品种|物种|类别)",
)]

GROUP_CAPTURE_PATTERNS = [re.compile(p, re.I) for p in (
    r"按\s*([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)\s*(?:分组|分类|区分)",
    r"group(?:ed)?\s+by\s+([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)",
    r"\b(?:by|across)\s+([A-Za-z_][A-Za-z0-9_]*)",
    r"between\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:groups?|classes|species|cultivars?|categories)",
)]

TARGET_CAPTURE_PATTERNS = [re.compile(p, re.I) for p in (
    r"(?:在|对)\s*([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)\s*(?:上|方面|中)?的?(?:差异|比较|分布)",
    r"([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)\s*上的(?:差异|比较)",
    r"(?:目标|因变量|输出|结果变量|预测)\s*(?:为|是|:|：)?\s*([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)",
    r"(?:target|outcome|response|dependent|predict(?:ed)?)\s*(?:is|are|:|=)?\s*([A-Za-z_][A-Za-z0-9_]*)",
    r"(?:difference|differences|compare|comparison|effect)\s+(?:in|on|of)\s+([A-Za-z_][A-Za-z0-9_]*)",
    r"correlat\w*\s+(?:between\s+)?([A-Za-z_][A-Za-z0-9_]*)\s+(?:and|with)\s+([A-Za-z_][A-Za-z0-9_]*)",
)]


def first_str(*vals):
    """从标量/列表里取第一个非空字符串（如 group_by: ["class"] / target: "..."）。"""
    for v in vals:
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, (list, tuple)):
            for x in v:
                if isinstance(x, str) and x.strip():
                    return x.strip()
    return None


def task_text(case: dict, task_md: dict) -> str:
    parts = []
    for k in ("task", "title", "description", "question", "prompt", "summary", "goal"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    if task_md.get("found") and task_md.get("content"):
        parts.append(task_md["content"])
    return "\n".join(parts)


def columns_in_phrase(phrase: str, columns):
    """找出短语里提到的列（按最长别名优先，不靠猜）。"""
    k = T.norm_key(phrase)
    if not k:
        return []
    hits = []
    for order, c in enumerate(columns):
        for a in T.aliases_for_column(c):
            if a and len(a) >= 2 and a in k:
                hits.append((len(a), -order, c))
    if not hits:
        return []
    hits.sort(reverse=True)
    out = []
    for _, _, c in hits:
        if c not in out:
            out.append(c)
    return out


def find_mentions(columns, text: str):
    """返回 {列名: 首次提及位置}（在去掉空格/下划线的归一化文本里）。"""
    if not text:
        return {}
    low = unicodedata.normalize("NFKC", text).lower()
    flat = T.norm_key(low)
    out = {}
    for c in columns:
        best = None
        for a in T.aliases_for_column(c):
            if not a or len(a) < 2:
                continue
            idx = flat.find(a)
            if idx < 0:
                continue
            if re.fullmatch(r"[a-z0-9]+", a) and len(a) <= 3:
                if not re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])", low):
                    continue
            if best is None or idx < best:
                best = idx
        if best is not None:
            out[c] = best
    return out


def collect_hints(case: dict, columns):
    """收集 case.json 里显式/别名的列指示。返回 list[{kind, raw, column, source, priority}]。

    priority：0 = group_key/value_key/*_index（显式键最高）；1 = 顶层别名；
    2 = datasets/data 条目里的 target / group_by / x_key / y_key。
    """
    hints = []

    def add(kind, raw, source, priority):
        vals = raw if isinstance(raw, (list, tuple)) else [raw]
        for v in vals:
            if not isinstance(v, str) or not v.strip():
                continue
            col = T.match_column(v, columns)
            hints.append({"kind": kind, "raw": v.strip(), "column": col,
                          "source": source, "priority": priority})

    # 0：显式键 + 下标（无表头 API 风格）
    add("group", case.get("group_key"), "case.json:group_key", 0)
    add("value", case.get("value_key"), "case.json:value_key", 0)
    for kind, key in (("group", "group_index"), ("value", "value_index")):
        if case.get(key) is not None:
            try:
                i = int(case.get(key))
            except (TypeError, ValueError):
                continue
            if 0 <= i < len(columns):
                hints.append({"kind": kind, "raw": str(i), "column": columns[i],
                              "source": "case.json:%s" % key, "priority": 0})
    # 1：顶层常见别名
    add("group", first_str(case.get("group_by"), case.get("group"), case.get("group_column"),
                           case.get("group_col"), case.get("group_var"), case.get("grouping"),
                           case.get("split_by"), case.get("by")),
        "case.json:group_alias", 1)
    add("value", first_str(case.get("target"), case.get("target_column"),
                           case.get("target_col"), case.get("target_var"), case.get("value"),
                           case.get("value_column"), case.get("outcome"), case.get("response"),
                           case.get("dependent")),
        "case.json:target_alias", 1)
    add("x", first_str(case.get("x_key"), case.get("x")), "case.json:x_key", 1)
    add("y", first_str(case.get("y_key"), case.get("y")), "case.json:y_key", 1)
    # 2：datasets / data 条目里的指示（Iris: datasets[0].group_by/target；Wine: data[wine.sqlite].group_by）
    for rec in DS.declared_sources(case):
        src = "case.json:%s[%s]" % (rec.get("source") or "declared", rec.get("path") or "")
        add("group", first_str(rec.get("group_by"), rec.get("group_key"), rec.get("group"),
                               rec.get("group_column")), src + "#group_by", 2)
        add("value", first_str(rec.get("target"), rec.get("target_column"),
                               rec.get("target_col"), rec.get("value_key"), rec.get("value")),
            src + "#target", 2)
        add("x", first_str(rec.get("x_key")), src + "#x_key", 2)
        add("y", first_str(rec.get("y_key")), src + "#y_key", 2)
    return hints


_INDEX_NAME_RE = re.compile(r"^(?:id|index|idx|rowid|row_number|rownum|seq|no|编号|序号|索引)$", re.I)


def looks_like_index_column(col) -> bool:
    """常见索引列名（自动选目标时避开；显式 value_key 仍照用）。"""
    k = T.norm_key(col)
    return bool(k and _INDEX_NAME_RE.match(k))


def resolve_column_choice(columns, rows, case: dict, task_md: dict):
    """选分组列与数值列。

    优先级：显式 case 键（group_key/value_key/*_index）> 顶层/条目别名 > task.md 线索
    > 自动推断。自动推断时：分类列按基数与列名语义；任务明确要求分组时，低基数数值编码列
    （如 Wine 的 class=1/2/3）可作分组列；**任何情况下默认目标列都不会是分组列**。
    """
    n = len(rows)
    numeric_cols, group_cols, vals_cache = [], [], {}
    for c in columns:
        vals = [K.num(r.get(c)) for r in rows]
        vals_cache[c] = vals
        ok = sum(1 for v in vals if v is not None)
        if ok >= max(2, int(0.5 * n)):
            numeric_cols.append(c)
        else:
            group_cols.append(c)

    text = task_text(case, task_md)
    mentions = find_mentions(columns, text)
    low_text = unicodedata.normalize("NFKC", text or "").lower()
    group_indicated = any(p.search(low_text) for p in GROUP_CUE_PATTERNS)
    hints = collect_hints(case, columns)

    def first_hint(kind):
        cands = [h for h in hints if h["kind"] == kind and h.get("column")]
        if not cands:
            return None, None
        cands.sort(key=lambda h: (h["priority"], hints.index(h)))
        return cands[0]["column"], cands[0]["source"]

    group_key, group_source = first_hint("group")
    value_key, value_source = first_hint("value")
    x_col, x_src = first_hint("x")
    y_col, y_src = first_hint("y")
    pair_hint = None
    if x_col and y_col and x_col != y_col:
        pair_hint = {"x_key": x_col, "y_key": y_col,
                     "source": "%s+%s" % (x_src, y_src)}
    if value_key is None:
        if y_col:
            value_key, value_source = y_col, y_src
        elif x_col:
            value_key, value_source = x_col, x_src

    # task 里明确写出的分组短语（如 “按 class 分组”）
    if group_key is None:
        for pat in GROUP_CAPTURE_PATTERNS:
            for m in pat.finditer(text or ""):
                hits = columns_in_phrase(m.group(1), columns)
                if hits:
                    group_key = hits[0]
                    group_source = "task/task.md 分组线索 %r" % m.group(0)[:40]
                    break
            if group_key:
                break

    # task 里明确写出的目标短语
    task_targets = []
    for pat in TARGET_CAPTURE_PATTERNS:
        for m in pat.finditer(text or ""):
            for gi in range(1, (m.lastindex or 1) + 1):
                grp = m.group(gi)
                if not grp:
                    continue
                for h in columns_in_phrase(grp, columns):
                    if h in numeric_cols and h not in task_targets:
                        task_targets.append(h)

    # task 提到分组列名（按上下文线索），但没写 “按 X 分组” 时
    if group_key is None and group_indicated:
        for c, _pos in sorted(mentions.items(), key=lambda kv: kv[1]):
            if not T.looks_like_group_name(c):
                continue
            if c in group_cols:
                group_key, group_source = c, "task/task.md 分组线索 + 列名语义"
                break
            if c in numeric_cols:
                card = len({str(r.get(c)) for r in rows})
                vals = [v for v in vals_cache[c] if v is not None]
                int_like = bool(vals) and all(abs(v - round(v)) < 1e-9 for v in vals)
                if int_like and 2 <= card <= max(3, min(12, n // 3)):
                    group_key = c
                    group_source = "task/task.md 分组线索 + 低基数数值编码列（card=%d）" % card
                    break

    # 通用候选打分
    group_candidates = []
    for c in group_cols:
        card = len({str(r.get(c)) for r in rows})
        if 2 <= card <= max(2, n // 2):
            score = 10.0 + (5 if T.looks_like_group_name(c) else 0) \
                + (5 if c in mentions else 0) - min(card, 20) * 0.01
            group_candidates.append({"column": c, "score": round(score, 3), "cardinality": card,
                                     "kind": "categorical",
                                     "why": "分类列（非数值）基数 %d" % card})
    if group_indicated:
        for c in numeric_cols:
            if c == value_key:
                continue
            card = len({str(r.get(c)) for r in rows})
            if not (2 <= card <= max(3, min(12, n // 3))):
                continue
            vals = [v for v in vals_cache[c] if v is not None]
            if not vals or any(abs(v - round(v)) > 1e-9 for v in vals):
                continue
            if not (T.looks_like_group_name(c) or c in mentions):
                continue
            score = 20.0 + (10 if T.looks_like_group_name(c) else 0) \
                + (10 if c in mentions else 0) - card * 0.01
            group_candidates.append({"column": c, "score": round(score, 3), "cardinality": card,
                                     "kind": "numeric_low_card",
                                     "why": "低基数整数编码列（card=%d）" % card})

    if group_key is None and group_candidates:
        group_candidates.sort(key=lambda d: (-d["score"], d["cardinality"],
                                             columns.index(d["column"])))
        group_key = group_candidates[0]["column"]
        group_source = "自动推断:" + group_candidates[0]["why"]

    # 显式给出的目标与分组撞车：分组保留，目标回退（默认目标绝不取分组列）
    value_conflict = None
    if value_key is not None and group_key is not None and value_key == group_key:
        value_conflict = value_key
        value_key, value_source = None, None

    # 目标候选：显式目标优先，其后按 task 提及顺序（数值列，排除分组列）
    ordered = []
    if value_key is not None:
        ordered.append(value_key)
    mention_sorted = [c for c, _p in sorted(mentions.items(), key=lambda kv: kv[1])
                      if c in numeric_cols and c != group_key
                      and not (looks_like_index_column(c) and c != value_key)]
    cand_list = []
    for c in task_targets + mention_sorted:
        if c == group_key or c in ordered or c in cand_list:
            continue
        if looks_like_index_column(c) and c != value_key:
            continue
        if group_indicated and T.looks_like_group_name(c) and value_key is None:
            continue
        cand_list.append(c)
    # 统一按原文提及顺序（而不是正则遍历顺序）
    cand_list.sort(key=lambda c: mentions.get(c, 10 ** 9))
    ordered.extend(cand_list)
    if value_key is None:
        if ordered:
            value_key, value_source = ordered[0], "task/task.md 提及的数值列（首个）"
        else:
            pool = [c for c in numeric_cols if c != group_key
                    and not looks_like_index_column(c)]
            if pool:
                value_key, value_source = pool[-1], "自动推断:最后一个数值列（已排除分组列/索引列）"
    target_candidates = []
    if value_key:
        target_candidates.append(value_key)
    for c in ordered:
        if c != group_key and c not in target_candidates:
            if looks_like_index_column(c) and c != value_key:
                continue
            target_candidates.append(c)

    # 解析说明（V7d 依赖 "按 case.json" 前缀）
    parts = []
    if group_key is not None:
        parts.append("group=%s（%s）" % (group_key, group_source or "?"))
    if value_key is not None:
        parts.append("value=%s（%s）" % (value_key, value_source or "?"))
    if not parts:
        parts = ["未能解析出分组列/数值列"]
    explicit_used = any(h.get("column") and str(h.get("source", "")).startswith("case.json")
                        for h in hints)
    prefix = "按 case.json 的列指示解析：" if explicit_used else "自动/任务文本推断："
    resolution = {
        "group_key": group_key, "value_key": value_key,
        "group_source": group_source, "value_source": value_source,
        "target_candidates": target_candidates,
        "group_candidates": group_candidates,
        "pair_hint": pair_hint,
        "value_conflict_with_group": value_conflict,
        "group_indicated_by_task": group_indicated,
        "task_mentions": sorted(mentions.items(), key=lambda kv: kv[1]),
        "unresolved_hints": [h for h in hints if not h.get("column")],
        "how": prefix + "；".join(parts),
    }
    return numeric_cols, group_cols, resolution


# --------------------------------------------------------------------------- 异常值扫描（只标记不删除）

def scan_outliers(rows, columns):
    """对每个数值列做 IQR + MAD 异常值**标记**（不删除、不替换）。行号为 1 基数据行号。"""
    per_col, total, cols_with = {}, 0, 0
    for c in columns:
        pos, xs = [], []
        for i, r in enumerate(rows):
            v = K.num(r.get(c))
            if v is not None:
                pos.append(i + 1)
                xs.append(v)
        res = M.iqr_mad_flags(xs)

        def _remap(idx_list):
            return [pos[j - 1] for j in idx_list if 0 < j <= len(pos)]

        for sub in ("iqr", "mad"):
            if isinstance(res.get(sub), dict):
                res[sub]["flagged_indices"] = _remap(res[sub].get("flagged_indices") or [])
        res["flagged_indices"] = _remap(res.get("flagged_indices") or [])
        res["column"] = c
        per_col[c] = res
        total += int(res.get("flagged_count") or 0)
        if res.get("flagged_count"):
            cols_with += 1
    return {
        "checked": True,
        "method": "IQR(1.5) + MAD(modified z>3.5)",
        "action": "flag_only_no_deletion",
        "rule": ("落在 [Q1-1.5·IQR, Q3+1.5·IQR] 之外，或 |0.6745·(x-median)/MAD| > 3.5 → 标记；"
                 "不删除、不替换、不参与主统计量的改动"),
        "columns_scanned": columns,
        "columns": per_col,
        "flagged_total": total,
        "columns_with_flags": cols_with,
        "note": "异常值只做标记；结果表与主统计量仍基于全部有效观测（未剔除）",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input")
    ap.add_argument("--case")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    input_dir = os.path.abspath(args.input or os.path.dirname(os.path.abspath(args.case)))
    case = K.read_json(args.case or os.path.join(input_dir, "case.json"), default={}) or {}
    if not isinstance(case, dict):
        case = {}
    case_id = (first_str(case.get("case_id"), case.get("caseId"), case.get("caseID"),
                         case.get("case_identifier"), case.get("id"))
               or os.path.basename(input_dir))
    raw_contract = None
    for _ck in ("output_contract", "contract", "output_fields", "contract_fields",
                "required_outputs", "deliverables"):
        if case.get(_ck):
            raw_contract = case.get(_ck)
            break
    contract = C.normalize_contract(raw_contract) if raw_contract is not None else {}

    picked = DS.resolve_source(input_dir, case)
    prov = picked.get("provenance") or {}
    rows = picked.get("rows") or []
    task_md = picked.get("task_md") or DS.read_task_md(input_dir)
    notes7 = []

    if picked.get("status") != "ok" or not rows:
        reason = picked.get("failed") or picked.get("reason") or "no_data"
        # 提示性细节：把真实原因（哪个文件/哪张表读不出来）提到 reason 里，
        # 而不是只留在 reason_detail，避免读者按 SKILL 的 Failure modes 表找不到对应行。
        low = str(reason)
        if low.startswith("sqlite_read_failed"):
            short = "sqlite_read_failed"
        elif low.startswith("sqlite_table_empty"):
            short = "sqlite_table_empty"
        elif low.startswith("read_failed"):
            short = "read_failed"
        else:
            short = "no_data"
        detail = {
            "status": "failed",
            "reason": short,
            "reason_detail": reason,
            "case_id": case_id,
            "output_contract": contract,
            "provenance": prov,
            "trace": prov.get("trace"),
            "where_we_looked": list((prov.get("trace") or {}).get("candidates") or []),
            "next_step": ("在 /input 或 /input/materials 下提供数据源：分隔符文本、"
                          ".db/.sqlite 数据库，或 case.json 的 rows/table"),
        }
        K.write_json(os.path.join(args.out, "plan.json"), detail)
        print(json.dumps({"status": "failed", "reason": detail["reason"], "case_id": case_id,
                          "reason_detail": reason}, ensure_ascii=False))
        return 2

    columns = list(rows[0].keys())
    data_quality = picked.get("data_quality") or DS.scan_placeholder(rows, columns)
    refusal = None
    if data_quality.get("placeholder_suspect"):
        refusal = {
            "code": "repeated_placeholder_rows",
            "message": ("输入疑似旧案例的「重复三行占位符」：%s。"
                        "本包如实报告并拒绝把它当作真实数据计算推断统计量；"
                        "只允许降级为 descriptive_only，且必须在结论里写明该限制。"
                        % "；".join(data_quality.get("reasons") or [])),
            "evidence": data_quality,
        }

    numeric_cols, group_cols, column_resolution = resolve_column_choice(columns, rows, case, task_md)
    group_key = column_resolution["group_key"]
    value_key = column_resolution["value_key"]
    if (picked.get("notation_detail") or {}).get("has_header") is False:
        notes7.append("无表头：列名来自 %s；分组列/数值列=%s/%s（%s）"
                      % (prov.get("header_source"), group_key, value_key,
                         column_resolution.get("how")))
    _enc = prov.get("encoding")
    if _enc and _enc not in ("utf-8", "empty"):
        notes7.append("文本编码按 %s 解码（%s）；已保留编码记录供复核"
                      % (_enc, prov.get("encoding_reason") or "无说明"))
    _notation = picked.get("notation_detail") or {}
    if _notation.get("duplicate_columns"):
        notes7.append("重复列名已去重：%s" % (_notation.get("duplicate_columns")))
    if _notation.get("notation") == "multi_header":
        notes7.append("多表头：以第 %s 行作列名，前 %s 行为标题/说明"
                      % (_notation.get("header_index", 0) + 1,
                         _notation.get("preamble_rows", 0)))
    if prov.get("units_from_values"):
        notes7.append("值内单位后缀已记录：%s" % (prov.get("units_from_values")))
    for uh in column_resolution.get("unresolved_hints") or []:
        notes7.append("列指示 %r（%s）未能匹配到实际列，已忽略"
                      % (uh.get("raw"), uh.get("source")))

    desc, missing_values = ({}, 0)
    if group_key and value_key:
        desc, missing_values = K.dataframe_stats(rows, group_key, value_key)
    elif value_key:
        # 无分组线索时仍需给出目标列的单变量描述统计（不能只留空表）。
        # 标签用 "all"，并在 plan 里明确这是单变量总体描述，不是硬造出来的分组。
        vals = [K.num(r.get(value_key)) for r in rows if K.num(r.get(value_key)) is not None]
        missing_values = sum(1 for r in rows if K.num(r.get(value_key)) is None)
        if vals:
            desc = {"all": {"n": len(vals), "mean": K.mean(vals), "sd": K.sd(vals),
                            "median": K.median(vals), "min": min(vals), "max": max(vals),
                            "q1": K.quantile(vals, 0.25), "q3": K.quantile(vals, 0.75)}}

    missing_by_col = {c: sum(1 for r in rows if K.num(r.get(c)) is None) for c in numeric_cols}

    assumptions = []
    if desc:
        if group_key:
            for g, s in desc.items():
                assumptions.append({"check": f"normality_hint[{g}]", "n": s["n"],
                                    "shapiro_like_ok": K.shapiro_ok([K.num(r.get(value_key)) for r in rows
                                                                     if str(r.get(group_key)) == g
                                                                     and K.num(r.get(value_key)) is not None])})
        else:
            # 单变量总体描述：对整列做偏度提示，不假装这是分组检验。
            allvals = [K.num(r.get(value_key)) for r in rows if K.num(r.get(value_key)) is not None]
            assumptions.append({"check": "normality_hint[all]", "n": len(allvals),
                                "shapiro_like_ok": K.shapiro_ok(allvals),
                                "scope": "single_variable_overall"})
        ns = [s["n"] for s in desc.values()]
        assumptions.append({"check": "min_group_n", "value": min(ns),
                            "ok": min(ns) >= 5, "note": "组内 n<5 时不宜做参数检验"})
        assumptions.append({"check": "missing_rate",
                            "value": round(missing_values / max(1, len(rows)), 4),
                            "ok": missing_values == 0,
                            "note": "有缺失时必须声明缺失策略（成对删除/列表删除/不处理）"})
        # 方差齐性：Brown-Forsythe（中位数中心化 Levene，F 分布精确 p）
        if len(desc) >= 2:
            gvals = []
            for g in desc:
                gvals.append([K.num(r.get(value_key)) for r in rows
                              if str(r.get(group_key)) == g
                              and K.num(r.get(value_key)) is not None])
            bf = M.brown_forsythe(gvals)
            if bf:
                assumptions.append({
                    "check": "variance_homogeneity", "method": "brown_forsythe",
                    "statistic": (round(bf["statistic"], 6) if bf.get("statistic") is not None else None),
                    "df1": bf.get("df1"), "df2": bf.get("df2"),
                    "p_value": (round(bf["p_value"], 6) if bf.get("p_value") is not None else None),
                    "ok": (bf["p_value"] >= 0.05) if bf.get("p_value") is not None else None,
                    "note": bf.get("note")})

    outlier_scan = scan_outliers(rows, numeric_cols)

    forbidden = []
    if not group_key or not value_key:
        forbidden.append("缺少可用的分组列或数值列，无法做组间比较")
    if data_quality.get("placeholder_suspect"):
        forbidden.append("输入疑似重复占位符，禁止据此计算推断统计量（只能 descriptive_only）")
    if desc and min(s["n"] for s in desc.values()) < 5:
        forbidden.append("组内 n < 5，不宜使用参数检验（改 mann_whitney_u 或 descriptive_only）")

    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": case_id,
        "output_contract": contract,
        "contract_raw_type": (type(raw_contract).__name__ if raw_contract is not None else None),
        "contract_field_count": len(contract),
        "task": str(case.get("task") or "")[:1200],
        "task_md_found": bool(task_md.get("found")),
        "task_md_file": task_md.get("file"),
        "design": str(case.get("design") or case.get("study_design") or ""),
        "data": {
            "source": picked["source"],
            "source_kind": picked["kind"],
            "rows": len(rows),
            "columns": columns,
            "encoding": prov.get("encoding"),
            "encoding_reason": prov.get("encoding_reason"),
            "units_from_values": prov.get("units_from_values"),
            "numeric_columns": numeric_cols,
            "categorical_columns": group_cols,
            "guessed_group_key": group_key,
            "guessed_value_key": value_key,
            "group_source": column_resolution.get("group_source"),
            "value_source": column_resolution.get("value_source"),
            "target_candidates": column_resolution.get("target_candidates"),
            "pair_hint": column_resolution.get("pair_hint"),
            "missing_by_column": missing_by_col,
        },
        "provenance": prov,
        "data_quality": data_quality,
        "input_refusal": refusal,
        "notation": picked.get("notation_detail") or (prov.get("trace") or {}).get("notation"),
        "column_resolution": column_resolution,
        "notation_notes": notes7,
        "task_md": task_md,
        "descriptives": desc,
        "descriptive_scope": ("single_variable_overall" if (value_key and not group_key)
                              else ("grouped" if group_key and value_key else "none")),
        "assumptions": assumptions,
        "outlier_scan": outlier_scan,
        "duplicate_report": {
            "exact_duplicate_rows": data_quality.get("exact_duplicate_rows"),
            "distinct_row_tuples": data_quality.get("distinct_row_tuples"),
            "duplicate_row_indices": data_quality.get("duplicate_row_indices"),
            "action": "reported_not_removed"},
        "candidate_tests": K.TESTS,
        "forbidden": forbidden,
        "units_evidence": DS.unit_evidence(prov),
        "environment": DS.environment_record(os.path.dirname(os.path.abspath(__file__))),
        "rules": [
            "S01 每个统计量都要能从 work/data.json 复算，或指向已给出的值",
            "S02 检验前先体检：组内 n、缺失、正态性提示、方差齐性；不过就换非参数或只做描述",
            "S03 缺失策略必须声明并被遵守（成对删除 / 列表删除 / 不处理）；本包不做插补",
            "S04 非随机设计不得用因果语言；观察性差异只能说关联",
            "S05 多重比较要说明是否校正；只给 P 值不给效应量会被判不完整",
            "S06 置信区间只能由原始数据计算，不能从 P 值反推",
            "S07 输入可能是 SQLite 库文件：必须写明用的库（含 sha256）、表、列",
            "S08 识别到公开数据集要如实记录来源与版本；Iris 要标明 bezdek 变体或已知勘误版本",
            "S09 疑似「重复三行占位符」必须如实报告并拒绝据此计算推断统计量",
        ],
    }
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "data.json"), {"case_id": case_id, "rows": rows})

    out = {
        "status": "refused_placeholder" if refusal else "ok",
        "case_id": case_id, "rows": len(rows),
        "source": picked["source"], "source_kind": picked["kind"],
        "dataset_family": prov.get("dataset_family"),
        "dataset_version": prov.get("dataset_version"),
        "row_count_match": prov.get("row_count_match"),
        "table": (prov.get("trace") or {}).get("table"),
        "encoding": prov.get("encoding"),
        "group_key": group_key, "value_key": value_key,
        "group_source": column_resolution.get("group_source"),
        "value_source": column_resolution.get("value_source"),
        "target_candidates": column_resolution.get("target_candidates"),
        "groups": {g: s["n"] for g, s in (desc or {}).items()},
        "missing_values": missing_values,
        "outlier_flagged": outlier_scan.get("flagged_total"),
        "duplicate_rows": data_quality.get("exact_duplicate_rows"),
        "placeholder_suspect": bool(data_quality.get("placeholder_suspect")),
        "refusal": (refusal or {}).get("code"),
        "forbidden": forbidden,
        "assumptions": [a["check"] for a in assumptions],
        "work": os.path.abspath(args.out),
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
