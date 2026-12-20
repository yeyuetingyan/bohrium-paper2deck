#!/usr/bin/env python3
"""clean_prep.py —— 确定性预处理：读入现场材料，规范列名，标出所有「需要裁决」的地方。

不调用模型。除了原来的表格归一，这一版还要读题面新增的三件现场材料：
  - 数据字典（字段语义 / 每指标允许单位 / QC 上下限）
  - 清洗工单（逐项要做什么）
  - output_contract（result.json 根上必须出现哪些字段）
并对输入字节做存储/编码取证（BOM、mojibake、混编码、行尾、CSV 引号、截断行）。

输出（写到 --out）：
  work/rows.json      逐行归一后的原始记录（raw 与物理行号永远保留）
  work/plan.json      列映射、单位现状、换算建议、缺值/越界/区间、重复候选、规格摘要
  work/issues.md      人读的问题清单
  work/faults.json    存储/编码故障的完整取证（行号 + 原始字节 hex + 字符上下文）

用法：
    python scripts/clean_prep.py --case /input/case.json --out /app/work
"""

from __future__ import annotations

import argparse
import base64
import glob
import hashlib
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_kit as K  # noqa: E402
import clean_forensics as F  # noqa: E402
import clean_qc as QC  # noqa: E402
import clean_spec as SPEC  # noqa: E402
import clean_wide as W  # noqa: E402

TARGET_UNITS = {
    "concentration": "mM",
    "mass_conc": "g/L",
    "volume": "mL",
    "time": "h",
    "temperature": "K",
    "pressure": "kPa",
    "ratio": "fraction",
    "mass": "g",
    "length": "mm",
    "dimensionless": "dimensionless",
}

BYTE_KEYS = ("raw_bytes_b64", "table_bytes_b64", "bytes_b64", "raw_table_bytes_b64")
ENC_KEYS = ("source_encoding", "encoding", "charset", "source_charset")


def load_field_map(explicit=None):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in [explicit, os.path.join(here, "references", "field-map.json")]:
        if p and os.path.exists(p):
            data = K.read_json(p, default={})
            if data:
                return data
    return {"fields": {}, "allowed_units": {}}


def _allowed_flat(allowed):
    out = []
    for units in (allowed or {}).values():
        for u in units or []:
            s = str(u).strip()
            if s and s not in out:
                out.append(s)
    return out


def _decode(raw: bytes, declared: str = None):
    """解码原始字节：严格编码优先；都不行时**不**用单字节编码把整份文件重解释。

    顺序：声明编码 → UTF-8(sig) →（非法字节占比 <5% 时）UTF-8/replace → cp1252 → gb18030。
    为什么不让 cp1252 无脑兜底：一份 99% 合法 UTF-8 的表里混入一个非法字节时，
    按 cp1252 解码会把**所有**非 ASCII 字符二次损坏（`µ` → `Âµ`），
    反而制造出更多 mojibake。这里宁可保留替换字符，把故障原样交给取证。
    返回 (text, encoding, fell_back)。
    """
    # UTF-16 BOM 是容器层编码标记：必须先按 UTF-16 解码，不能拿单字节编码硬解，
    # 否则每两个字节里的 NUL 会被当成 control_char，整张表映射为空。
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        try:
            return raw.decode("utf-16"), "utf-16-le" if raw.startswith(b"\xff\xfe") else "utf-16-be", True
        except UnicodeDecodeError:
            pass
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            # 声明为 utf-8 时也必须剥 BOM；否则首列名会变成 \ufeffmaterial。
            return raw.decode("utf-8-sig"), "utf-8-sig", True
        except UnicodeDecodeError:
            pass
    order = ([declared] if declared else []) + ["utf-8-sig"]
    for enc in order:
        try:
            return raw.decode(enc), enc, enc != (declared or "utf-8-sig")
        except (UnicodeDecodeError, LookupError):
            continue
    replaced = raw.decode("utf-8", errors="replace")
    bad = replaced.count("\ufffd")
    if len(raw) and (bad / len(raw)) < 0.05:
        # 夹在合法 UTF-8 里的少量坏字节：保留替换字符（不拿 cp1252 二次损坏整份文件），
        # 但 BOM 属于容器层标记，按 utf-8-sig 的语义剥掉，避免污染首列表头名。
        body = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
        return body.decode("utf-8", errors="replace"), "utf-8(replace)", True
    for enc in ("cp1252", "gb18030"):
        try:
            return raw.decode(enc), enc, True
        except UnicodeDecodeError:
            continue
    return replaced, "utf-8(replace)", True


AUX_NAME_RE = re.compile(
    r"(dictionary|data[_-]?dict|codebook|glossary|work[_-]?order|workorder|"
    r"clean(?:ing)?[_-]?plan|instruction|readme|task\.(?:md|txt|json|ya?ml)|"
    r"skill|contract|output[_-]?spec|manifest|schema|字典|工单|说明|任务|清单)", re.I)
SOURCE_SCOPE_KEYS = ("materials", "inputs", "input", "files", "resources",
                     "attachments", "artifacts", "dataset", "data_source",
                     "source_data", "raw_data")
NESTED_TEXT_KEYS = ("table", "csv", "tsv", "raw_table", "raw_csv",
                    "content", "text", "raw", "inline")
NESTED_LIST_KEYS = ("rows", "records", "data", "items", "table_rows", "observations")


def _candidate_name(obj, path):
    parts = [str(path or "")]
    if isinstance(obj, dict):
        for k in ("name", "filename", "file_name", "file", "path", "label",
                  "role", "kind", "type", "id"):
            v = obj.get(k)
            if isinstance(v, str):
                parts.append(v)
    return " ".join(parts)


def _is_aux_candidate(obj, path):
    """字典 / 工单 / README / task / 契约 类材料不能当选数据表。"""
    return bool(AUX_NAME_RE.search(_candidate_name(obj, path)))


def _decode_candidate_bytes(obj, case):
    """从一个候选 dict 的 *bytes_b64 字段解码，返回 (raw, text, enc, declared, bk)。"""
    for bk in BYTE_KEYS:
        b64 = obj.get(bk)
        if not (isinstance(b64, str) and b64.strip()):
            continue
        try:
            raw = base64.b64decode("".join(b64.split()))
        except Exception:
            continue
        declared = None
        for ek in ENC_KEYS:
            if obj.get(ek):
                declared = str(obj[ek])
                break
        if declared is None and isinstance(case, dict):
            for ek in ENC_KEYS:
                if case.get(ek):
                    declared = str(case[ek])
                    break
        text, enc, _fb = _decode(raw, declared)
        return raw, text, enc, declared, bk
    return None


def _nested_candidates(case):
    """在 materials / inputs 等嵌套容器（含 list-of-dicts）里找内联来源候选。

    返回 [(kind, obj, path)]，kind ∈ {"bytes", "text", "list"}；aux 材料（字典/工单/README）
    与显式的 dictionary/workorder 键被跳过。
    """
    out = []

    def walk(obj, path, depth=0):
        if depth > 4 or obj is None:
            return
        if isinstance(obj, dict):
            if _is_aux_candidate(obj, path):
                return
            for bk in BYTE_KEYS:
                if isinstance(obj.get(bk), str) and obj.get(bk).strip():
                    out.append(("bytes", obj, f"{path}.{bk}" if path else bk))
                    return
            for key in NESTED_TEXT_KEYS:
                v = obj.get(key)
                if not isinstance(v, str) or "\n" not in v:
                    continue
                # csv/tsv/table 字段本身就是表；content/text 之类可能是散文，要求表头像数据列
                strict = key not in ("table", "csv", "tsv", "raw_table", "raw_csv")
                if _looks_tabular(v, strict=strict):
                    out.append(("text", {"key": key, "value": v},
                                f"{path}.{key}" if path else key))
                    return
            for key in NESTED_LIST_KEYS:
                v = obj.get(key)
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    out.append(("list", {"rows": v}, f"{path}.{key}" if path else key))
                    return
            for k, v in obj.items():
                if k in ("dictionary", "data_dictionary", "workorder", "work_order",
                         "output_contract", "output_spec"):
                    continue
                if isinstance(v, (dict, list)):
                    walk(v, f"{path}.{k}" if path else str(k), depth + 1)
        elif isinstance(obj, list):
            for i, it in enumerate(obj):
                walk(it, f"{path}[{i}]", depth + 1)

    if isinstance(case, dict):
        for k in SOURCE_SCOPE_KEYS:
            if k in case:
                walk(case[k], k, 1)
    return out


def _looks_tabular(text, strict=False):
    """文本是否是表格：前两行都有同一分隔符；strict 还要求表头像数据列。"""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    first = lines[0]
    delim = K.csv_delimiter(first)
    if first.count(delim) < 1:
        return False
    cols = [c.strip().strip('"').strip("'").lower() for c in first.split(delim)]
    if len(cols) < 2 or len(lines[1].split(delim)) < 2:
        return False
    # 散文保护：有些笔记每行都带逗号，但单元格是句子而不是数据列。
    # 只有"没有数字值、且至少一半单元格含空格"时才拒绝；`a,b\n1,2` 必须仍可读。
    sample_cells = []
    for ln in lines[:3]:
        for c in ln.split(delim):
            c = c.strip().strip('"').strip("'")
            if c:
                sample_cells.append(c)
    if sample_cells:
        spaced = sum(1 for c in sample_cells if " " in c)
        numeric = sum(1 for c in sample_cells if re.fullmatch(
            r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?%?", c))
        if spaced >= max(2, len(sample_cells) * 0.5) and numeric == 0:
            return False
    if not strict:
        return True
    hints = ("material", "metric", "value", "unit", "sample", "compound", "indicator",
             "property", "condition", "measurement", "analyte", "parameter", "variable",
             "result", "材料", "指标", "数值", "单位", "样品")
    return sum(1 for c in cols if any(h in c for h in hints)) >= 1


def _input_dirs(case_path):
    base = os.path.dirname(os.path.abspath(case_path)) if case_path else "."
    out = []
    for d in (base, os.path.join(base, "materials"), os.path.join(base, "data"),
              os.path.join(base, "inputs"), "/input", "/input/materials"):
        if d not in out:
            out.append(d)
    return out


def _resolve_input_path(name, case_path):
    if not isinstance(name, str):
        return None
    s = name.strip()
    if not s or "\n" in s or len(s) > 400:
        return None
    if re.match(r"^(?:https?|file)://", s, re.I):
        return None
    cands = [s] if os.path.isabs(s) else [
        os.path.normpath(os.path.join(d, s)) for d in _input_dirs(case_path)]
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def _load_file_source(path, label):
    """读一个明确的输入文件（路径/材料清单指向），返回 resolve_source 的 7 元组或 None。"""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        j = K.read_json(path, default=None)
        if isinstance(j, list) and j and isinstance(j[0], dict):
            return "list", "", b"", None, None, label, j
        if isinstance(j, dict):
            for rk in ("rows", "records", "data", "items"):
                rv = j.get(rk)
                if isinstance(rv, list) and rv and isinstance(rv[0], dict):
                    return "list", "", b"", None, None, label, rv
            for bk in BYTE_KEYS:
                b64 = j.get(bk)
                if isinstance(b64, str) and b64.strip():
                    try:
                        raw2 = base64.b64decode("".join(b64.split()))
                    except Exception:
                        return None
                    text2, enc2, _fb = _decode(raw2)
                    return "bytes", text2, raw2, enc2, None, label, None
        return None
    text, enc, _fb = _decode(raw)
    if not _looks_tabular(text, strict=False):
        return None
    return "bytes", text, raw, enc, None, label, None


def _nested_path_refs(obj, path="", depth=0):
    """在 materials/inputs 等容器里找显式文件路径引用（相对 case.json 解析）。"""
    out = []
    if depth > 4 or obj is None:
        return out
    if isinstance(obj, dict):
        if _is_aux_candidate(obj, path):
            return out
        for key in ("path", "file", "filename", "file_path", "relative_path", "href"):
            v = obj.get(key)
            if isinstance(v, str) and v.strip() and not re.search(r"[*?]", v):
                out.append((v, f"{path}.{key}" if path else key))
        for k, v in obj.items():
            if k in ("dictionary", "data_dictionary", "workorder", "work_order",
                     "output_contract", "output_spec"):
                continue
            if isinstance(v, (dict, list)):
                out.extend(_nested_path_refs(v, f"{path}.{k}" if path else str(k), depth + 1))
    elif isinstance(obj, list):
        for i, it in enumerate(obj):
            out.extend(_nested_path_refs(it, f"{path}[{i}]", depth + 1))
    return out


def row_fingerprint(rec):
    """行内容指纹：只由字段/原值决定，不含 row_id/行号/输入顺序。

    用于 order-invariant dedup：行序打乱后同一内容仍得同一 fingerprint，
    decisions 可以用 fingerprint 而不是 Rxxx 引用 keep/drop。
    """
    payload = {
        "canonical": rec.get("canonical") or {},
        "input": rec.get("input") or {},
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


# 仅用于「重复等价判定」的少量前缀单位（不进入输出单位换算表，避免改变既有样例）。
_DEDUP_PREFIX_FACTORS = {
    "ns": 1e-9, "us": 1e-6, "µs": 1e-6, "μs": 1e-6, "ms": 1e-3,
    "s": 1.0, "min": 60.0, "h": 3600.0,
    "mv": 1e-3, "v": 1.0, "kv": 1e3,
    "ma": 1e-3, "a": 1.0, "µa": 1e-6, "ua": 1e-6,
}


def _dedup_base_unit(dim):
    for name, (d, f, o) in K.UNITS.items():
        if d == dim and f == 1.0 and o == 0.0:
            return name
    return None


def _interval_close(a, b):
    def _eq(x, y):
        return math.isclose(float(x), float(y), rel_tol=1e-9, abs_tol=1e-12)
    if not a or not b:
        return False
    return _eq(a.get("low", 0), b.get("low", 0)) and _eq(a.get("high", 0), b.get("high", 0))


def _measure_equal(recs, K):
    """判断一组候选行是否在测量上等价（值+单位按仿射/单位换算比较）。

    返回 (equivalent, basis, normalized_values)：
      - 缺失/哨兵/非数值/混合类型一律不等价（绝不把缺值当重复记录删掉）
      - 标量/ppm/range 按单位换算后比较；无换算表时同单位同值也可判等价
      - 区间/± 的换算调用 K.convert_interval（仿射），不做点值缩放
    """
    parsed = [r.get("value_parsed") or {} for r in recs]
    if any((r.get("sentinel") or {}).get("hit") for r in recs):
        return False, "contains_sentinel", None
    kinds = {p.get("kind") for p in parsed}
    if kinds & {"missing"}:
        return False, "contains_missing", None
    if kinds & {"text", "sentinel", None}:
        return False, "contains_non_numeric", None
    if len(kinds) != 1:
        return False, "mixed_value_kinds", None
    kind = next(iter(kinds))
    if kind not in ("scalar", "range", "pm"):
        return False, "unsupported_value_kind", None

    units = []
    for r in recs:
        u = K.text((r.get("canonical") or {}).get("unit", "")).strip() or K.text(r.get("unit_inferred", "")).strip()
        units.append(K.norm_unit_text(u))
    vals = []
    for r, p in zip(recs, parsed):
        if kind == "scalar":
            vals.append({"kind": "scalar", "value": float(p.get("value"))})
        else:
            vals.append({"kind": kind, "low": float(p.get("low")), "high": float(p.get("high")),
                         "mid": float(p.get("mid")), "plus": float(p.get("plus", (p.get("high", 0) - p.get("low", 0)) / 2))})

    # 1) 同单位直接比较（同单位文本，或同一 unit_info canonical）
    def _same_unit_text(a, b):
        return K.norm_unit_text(a).lower() == K.norm_unit_text(b).lower()

    infos = [K.unit_info(u) for u in units]
    all_known_same_dim = all(x[0] for x in infos) and len({x[1] for x in infos}) == 1
    if all(_same_unit_text(u, units[0]) for u in units):
        if all(_interval_close(v, vals[0]) if kind != "scalar"
               else math.isclose(v["value"], vals[0]["value"], rel_tol=1e-12, abs_tol=1e-12)
               for v in vals):
            return True, "exact_same_unit", vals
        return False, "same_unit_different_value", None
    if all_known_same_dim:
        dim = infos[0][1]
        target = _dedup_base_unit(dim)
        if target:
            conv = []
            ok = True
            for r, p, u in zip(recs, parsed, units):
                if kind == "scalar":
                    c, _ = K.convert(float(p.get("value")), u, target)
                    if c is None:
                        ok = False; break
                    conv.append({"kind": "scalar", "value": c})
                else:
                    c, _ = K.convert_interval(p, u, target)
                    if c is None:
                        ok = False; break
                    conv.append(c)
            if ok:
                if kind == "scalar":
                    same = all(math.isclose(v["value"], conv[0]["value"], rel_tol=1e-9, abs_tol=1e-12)
                               for v in conv)
                else:
                    same = all(_interval_close(v, conv[0]) for v in conv)
                return (True, "unit_equivalent_affine" if same else "unit_different_value", vals) if same \
                    else (False, "unit_different_value", None)
    # 2) 未入输出单位表但常见的同量纲前缀（ns/µs、mV/V）：只用于 dedup，不写输出
    fu = [_DEDUP_PREFIX_FACTORS.get(K.norm_unit_text(u).replace("μ", "µ").lower()) for u in units]
    if kind == "scalar" and all(x is not None for x in fu) and len(set(units)) > 1:
        conv = [float(p.get("value")) * f for p, f in zip(parsed, fu)]
        if all(math.isclose(x, conv[0], rel_tol=1e-9, abs_tol=1e-12) for x in conv):
            return True, "prefix_unit_equivalent", vals
    return False, "unit_not_equivalent", None


def _dedup_rank(rec):
    """可解释的 canonical keep 排序：更干净/更少注释/更少小数位优先；只依赖内容。"""
    canon = rec.get("canonical") or {}
    raw = K.text((rec.get("value_parsed") or {}).get("raw") or canon.get("value", ""))
    notes = K.text(canon.get("notes", ""))
    dec = len(raw.split(".", 1)[1]) if "." in raw else 0
    digits = sum(ch.isdigit() for ch in raw)
    unit = K.text(canon.get("unit", ""))
    return (len(notes), dec, digits, len(raw), len(unit), raw, unit)


def _dedup_suggestions(rows, dup_candidates):
    """生成 order-invariant 去重建议（只写入 work/plan.json，不进输出契约）。"""
    by_id = {r["row_id"]: r for r in rows}
    suggestions = []
    for cand in sorted(dup_candidates, key=lambda c: c.get("key", "")):
        recs = [by_id[rid] for rid in cand.get("rows", []) if rid in by_id]
        if len(recs) < 2:
            continue
        equivalent, basis, _vals = _measure_equal(recs, K)
        ranked = sorted(recs, key=lambda r: (_dedup_rank(r), row_fingerprint(r)))
        keep = ranked[0] if equivalent else None
        entry = {
            "candidate_id": cand.get("candidate_id"),
            "candidate_key": cand.get("key"),
            "equivalent": bool(equivalent),
            "basis": basis,
            "merge_safe": bool(equivalent),
            "suggested_keep": keep["row_id"] if keep else None,
            "suggested_keep_fingerprint": row_fingerprint(keep) if keep else None,
            "drop_fingerprints": [row_fingerprint(r) for r in ranked[1:]] if keep else [],
            "rows": [{"row_id": r["row_id"], "fingerprint": row_fingerprint(r),
                      "suggested_rank": i + 1} for i, r in enumerate(ranked)],
            "note": ("同材料+指标+条件+实验且值/单位等价：可合并；建议保留排序第一行"
                     if equivalent else
                     "同一判定键但值/单位不等价（或含缺失/哨兵/非数值）：不建议合并，保留多行")
        }
        suggestions.append(entry)
    return sorted(suggestions, key=lambda s: s.get("candidate_key", ""))


def resolve_source(case, case_path):
    """定输入来源，返回 (kind, text, raw_bytes, encoding, declared, label, payload)。

    kind: "bytes" 原始字节（含 case 里的 b64）/ "text" 内联表格 / "list" 结构化数组
    （payload 仅 kind=="list" 时是行列表）。
    查找顺序：顶层字节 → 嵌套 materials/inputs 里的字节 → 顶层内联表 → 嵌套内联表 →
    顶层结构化数组 → 嵌套结构化数组 → 文件扫描（跳过字典/工单/README/task 等辅助文件）。
    """
    if isinstance(case, dict):
        for bk in BYTE_KEYS:
            b64 = case.get(bk)
            if isinstance(b64, str) and b64.strip():
                try:
                    raw = base64.b64decode("".join(b64.split()))
                except Exception:
                    return "text", "", b"", None, None, f"case.json:{bk} (base64 解码失败)", None
                declared = None
                for ek in ENC_KEYS:
                    if case.get(ek):
                        declared = str(case[ek])
                        break
                text, enc, _fb = _decode(raw, declared)
                return "bytes", text, raw, enc, declared, f"case.json:{bk}(decoded {enc})", None

    if isinstance(case, dict):
        for key in ("table", "csv", "tsv", "raw_table"):
            v = case.get(key)
            if isinstance(v, str) and ("\n" in v) and ("," in v or "\t" in v):
                return "text", v, v.encode("utf-8"), "utf-8", None, f"case.json:{key}", None

        # 顶层数据路径字符串（如 "data": "data/table.csv"）
        for key in ("data", "table", "source_data", "raw_data", "data_file", "file"):
            v = case.get(key)
            if isinstance(v, str) and v.strip() and "\n" not in v:
                p = _resolve_input_path(v, case_path)
                if p and not AUX_NAME_RE.search(os.path.basename(p)):
                    base = os.path.dirname(os.path.abspath(case_path))
                    rel = f"file:{os.path.relpath(p, base)}"
                    got = _load_file_source(p, f"case.json:{key} -> {rel}")
                    if got is not None:
                        return got

        for key in ("rows", "records", "data", "items", "table"):
            v = case.get(key)
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return "list", "", b"", None, None, f"case.json:{key}", v

    # 嵌套 materials[].raw_bytes_b64 / inputs 等
    nested = _nested_candidates(case)
    chosen = None
    for kind_c, obj, path in nested:
        if kind_c != "bytes":
            continue
        dec = _decode_candidate_bytes(obj, case)
        if dec is None:
            continue
        raw, text, enc, declared, _bk = dec
        score = 0
        if _looks_tabular(text, strict=False):
            score += 2
        if _looks_tabular(text, strict=True):
            score += 1
        if re.search(r"(table|csv|data|raw|aggregate|sheet|transcript|数值|表)",
                     _candidate_name(obj, path), re.I):
            score += 1
        item = (score, "bytes", text, raw, enc, declared,
                f"case.json:{path}(decoded {enc})", None)
        if chosen is None or score > chosen[0]:
            chosen = item
    if chosen is not None:
        return chosen[1:]
    for kind_c, obj, path in nested:
        if kind_c == "text":
            v = obj["value"]
            return "text", v, v.encode("utf-8"), "utf-8", None, f"case.json:{path}", None
        if kind_c == "list":
            return "list", "", b"", None, None, f"case.json:{path}", obj["rows"]

    # materials[]/inputs[] 中的显式路径（如 {"path": "data/table.csv"}）
    for ref, ref_path in _nested_path_refs(case):
        if AUX_NAME_RE.search(os.path.basename(ref)):
            continue
        p = _resolve_input_path(ref, case_path)
        if not p:
            continue
        base = os.path.dirname(os.path.abspath(case_path))
        rel = f"file:{os.path.relpath(p, base)}"
        got = _load_file_source(p, f"case.json:{ref_path} -> {rel}")
        if got is not None:
            return got

    # 嵌套 inputs / materials 直接就是「行对象数组」的情形
    if isinstance(case, dict):
        data_cols = {"material", "metric", "value", "unit", "sample", "condition",
                     "实验", "材料", "指标", "单位", "数值", "样品"}
        for key in ("inputs", "input", "materials", "data"):
            v = case.get(key)
            if isinstance(v, list) and v and all(isinstance(it, dict) for it in v):
                keys0 = set(v[0].keys())
                if len(keys0) >= 2 and not (keys0 & set(BYTE_KEYS)) \
                        and any(str(k).strip().lower() in data_cols for k in keys0):
                    return "list", "", b"", None, None, f"case.json:{key}", v

    base = os.path.dirname(os.path.abspath(case_path))
    # 注意：`materials/` 必须相对 **case 所在目录** 解析。原来的写法用的是裸相对路径
    # "materials"，等于相对当前工作目录找 —— 从别处调用脚本时永远找不到，会误报 no_rows。
    dirs = []
    for d in (os.path.join(base, "materials"), os.path.join(base, "data"),
              os.path.join(base, "inputs"), "/input/materials", "/input",
              base):
        if d not in dirs:
            dirs.append(d)
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for pat in ("*.csv", "*.tsv", "*.txt", "*.json"):
            for p in sorted(glob.glob(os.path.join(d, pat))):
                if os.path.abspath(p) == os.path.abspath(case_path):
                    continue
                fn = os.path.basename(p)
                # 字典 / 工单 / README / task 之类的文本不是数据表：别把散文里的逗号当 CSV
                if AUX_NAME_RE.search(fn):
                    continue
                try:
                    with open(p, "rb") as f:
                        raw = f.read()
                except OSError:
                    continue
                ext = os.path.splitext(fn)[1].lower()
                rel = f"file:{os.path.relpath(p, base)}"
                if ext == ".json":
                    j = K.read_json(p, default=None)
                    if isinstance(j, list) and j and isinstance(j[0], dict):
                        return "list", "", b"", None, None, rel, j
                    if isinstance(j, dict):
                        for rk in ("rows", "records", "data", "items"):
                            rv = j.get(rk)
                            if isinstance(rv, list) and rv and isinstance(rv[0], dict):
                                return "list", "", b"", None, None, rel, rv
                        for bk in BYTE_KEYS:
                            b64 = j.get(bk)
                            if isinstance(b64, str) and b64.strip():
                                try:
                                    raw2 = base64.b64decode("".join(b64.split()))
                                except Exception:
                                    break
                                text2, enc2, _fb = _decode(raw2)
                                return "bytes", text2, raw2, enc2, None, rel, None
                    continue
                text, enc, _fb = _decode(raw)
                # 恢复宽松读入：同旧版一样接受 .txt 里的简单表头（如 a,b）；
                # `_looks_tabular` 里的散文保护只拒绝明显无列/句子的文本。
                if not _looks_tabular(text, strict=False):
                    continue
                return "bytes", text, raw, enc, None, rel, None
    return "none", "", b"", None, None, "", None


# ---------------------------------------------------------------- R06 同义名建议
# 指标全称/中文名 → 常见缩写。**只用来生成建议**，从不改写任何单元格（R06）。
METRIC_ABBREV = {
    "pce": ("power conversion efficiency", "photovoltaic conversion efficiency",
            "光电转换效率", "能量转换效率", "转换效率"),
    "voc": ("open circuit voltage", "open-circuit voltage", "开路电压"),
    "jsc": ("short circuit current density", "short-circuit current density", "短路电流密度"),
    "plqy": ("photoluminescence quantum yield", "光致发光量子产率", "发光量子产率", "量子产率"),
    "ff": ("fill factor", "填充因子"),
    "eqe": ("external quantum efficiency", "外量子效率"),
    "iqe": ("internal quantum efficiency", "内量子效率"),
}


def _suggest_synonyms(rows, dictionary):
    """给出「这两个写法可能是同一个东西」的建议清单。

    两类依据，都是可复核的字符串关系，不含语义猜测：
      1. **字典别名**：某行的指标名等于字典里某个指标的已知全称/中文名/缩写写法
         （`METRIC_ABBREV` + 字典指标名本身），但字面不等于字典指标名。
      2. **同表写法不一致**：两个材料名 NFKC+小写后相同、字面不同（`MAPbI3` / `mapbi3`）。

    结果只进 `plan.json` / `pending.json` / `report.md` 的**建议清单**，不改任何值。
    """
    out = []
    metrics = [m["metric"] for m in (dictionary.get("metric_list") or [])]
    if not metrics:
        return out
    canon_keys = {K.norm_key(n): n for n in metrics}
    alias = {}
    for name in metrics:
        ck = K.norm_key(name)
        alias.setdefault(ck, (name, "字典指标名"))
        for a in METRIC_ABBREV.get(ck, ()):
            alias.setdefault(K.norm_key(a), (name, f"字典指标「{name}」的已知写法"))

    for rec in rows:
        val = K.text((rec.get("canonical") or {}).get("metric", "")).strip()
        k = K.norm_key(val)
        if not k or k in canon_keys:
            continue
        hit = alias.get(k)
        if hit:
            out.append({"row_id": rec["row_id"], "line": rec.get("line"), "field": "metric",
                        "value": val, "canonical": hit[0], "basis": hit[1]})

    # 同表内材料写法不一致
    groups = {}
    for rec in rows:
        val = K.text((rec.get("canonical") or {}).get("material", "")).strip()
        if not val:
            continue
        groups.setdefault(K.norm_key(val), []).append((val, rec))
    for k, items in groups.items():
        literals = []
        for v, _r in items:
            if v not in literals:
                literals.append(v)
        if len(literals) < 2:
            continue
        counts = {v: sum(1 for x, _ in items if x == v) for v in literals}
        best = max(literals, key=lambda v: (counts[v], -literals.index(v)))
        for v, rec in items:
            if v != best:
                out.append({"row_id": rec["row_id"], "line": rec.get("line"),
                            "field": "material", "value": v, "canonical": best,
                            "basis": "同表内同一材料的写法不一致（大小写/分隔符/全半角）"})
    return out


def _in_whitelist(unit, allowed_map):
    """单位是否登记在 field-map.json 的 allowed_units 里（白名单 = 我们知道它是什么）。"""
    s = str(unit or "").strip().lower()
    if not s:
        return False
    for units in (allowed_map or {}).values():
        for u in units or []:
            if str(u).strip().lower() == s or K.norm_key(u) == K.norm_key(unit):
                return True
    return False


def _cid(case, path):
    if isinstance(case, dict):
        for k in ("case_id", "id", "name"):
            if case.get(k):
                return str(case[k])
    return os.path.basename(os.path.dirname(os.path.abspath(path)))


def _map_columns(columns, fields):
    """列名 → 规范字段。返回 (mapping, unmapped)。"""
    mapping, unmapped = {}, []
    for col in columns:
        nc = K.norm_key(col)
        hit = None
        for canon, syns in fields.items():
            if nc in {K.norm_key(s) for s in syns} or nc == K.norm_key(canon):
                hit = canon
                break
        if hit:
            mapping[col] = hit
        else:
            unmapped.append(col)
    return mapping, unmapped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--field-map")
    args = ap.parse_args()

    case = K.read_json(args.case, default={}) or {}
    fm = load_field_map(args.field_map)
    fields = fm.get("fields", {})
    allowed = fm.get("allowed_units", {})

    # ---------- 现场材料：字典 / 工单 / 输出契约
    spec = SPEC.load_spec(case, args.case)
    dictionary, workorder, contract = spec["dictionary"], spec["workorder"], spec["contract"]
    s_pool = SPEC.sentinel_pool(dictionary)

    # ---------- 输入与取证
    kind, text, raw, enc, declared, src, payload = resolve_source(case, args.case)
    if kind == "none":
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": "no_rows", "case_id": _cid(case, args.case)})
        print(json.dumps({"status": "failed", "reason": "no_rows"}, ensure_ascii=False))
        return 2

    if kind == "list":
        forensics = {"source": src, "byte_length": 0, "detected_encoding": None,
                     "line_count": 0, "eol_counts": {}, "findings": [], "uncertain": [],
                     "clean": True,
                     "summary": {"total": 0, "by_kind": {}, "by_severity": {},
                                 "repairable": 0, "uncertain": 0},
                     "note": "输入是结构化数组（case.json 的 rows/records），没有原始字节可取证"}
    else:
        forensics = F.detect(raw, src, declared)

    # ---------- 解析表格（带物理行号）
    header, raw_rows = ([], [])
    if kind == "list":
        recs = payload if isinstance(payload, list) and payload else (
            case.get("rows") or case.get("records") or case.get("data") or case.get("items"))
        header = list(recs[0].keys())
        raw_rows = [{"line": i + 1, "cells": {k: K.text(v) for k, v in r.items()},
                     "cells_list": [K.text(v) for v in r.values()]} for i, r in enumerate(recs)]
    else:
        header, raw_rows = K.parse_csv_lines(text)
    if not raw_rows:
        K.write_json(os.path.join(args.out, "plan.json"),
                     {"status": "failed", "reason": "no_rows", "case_id": _cid(case, args.case)})
        print(json.dumps({"status": "failed", "reason": "no_rows"}, ensure_ascii=False))
        return 2

    # ---------- 列名 → 规范字段
    orig_header = list(header)
    orig_raw_rows = raw_rows
    columns = [c for c in header if c not in ("", None)]
    mapping, unmapped = _map_columns(columns, fields)

    # ---------- 宽表自动投影（只在没有 metric+value 的普通长表形态时触发）
    wide_info = None
    if not ("metric" in mapping.values() and "value" in mapping.values()):
        wide_info = W.detect_project(header, raw_rows, mapping, dictionary, allowed,
                                     METRIC_ABBREV, fields)
        if wide_info:
            header = wide_info["header"]
            raw_rows = wide_info["rows"]
            columns = [c for c in header if c not in ("", None)]
            mapping, unmapped = _map_columns(columns, fields)

    # 行号 → 该行的 mojibake 故障（用于解释「为什么这个单位认不出」）
    moji_by_line = {}
    for f in forensics.get("findings", []):
        if f["kind"] in ("mojibake", "mojibake_gbk") and f.get("line"):
            moji_by_line.setdefault(f["line"], []).append(f)

    out_rows, issues, conv, dup_keys = [], [], [], {}
    sentinel_hits, qc_preview = [], []
    allowed_flat = _allowed_flat(allowed)

    for i, rr in enumerate(raw_rows, 1):
        rid = f"R{i:03d}"
        line_no = rr.get("line")
        line_span = rr.get("lines") or ([line_no] if line_no is not None else [])
        canon = {}
        for col, field in mapping.items():
            canon.setdefault(field, K.text(rr["cells"].get(col)).strip())
        raw_value = canon.get("value", "")
        raw_unit = canon.get("unit", "")

        # --- 缺失哨兵优先于数值解析（R12）：-999 不能被当成合法读数
        sent_hit, sent_token = (False, "")
        if K.text(raw_value).strip() != "":
            sent_hit, sent_token = K.is_sentinel(raw_value, s_pool)

        parse_text = raw_value
        unit_inferred = ""
        if sent_hit:
            parsed = {"kind": "sentinel", "raw": raw_value, "token": sent_token}
            sentinel_hits.append({"row_id": rid, "line": line_no, "field": "value",
                                  "token": sent_token, "action": "识别为缺失，保持 null，不填补"})
            issues.append({"row_id": rid, "line": line_no, "kind": "sentinel_missing",
                           "field": "value",
                           "detail": f"命中缺失哨兵 {sent_token!r}：按缺失处理，绝不填补"})
        else:
            parsed = K.parse_number(raw_value)
            # 长表 value 单元格常与单位混排（`23.4%` / `1.15 V` / `24.8 ± 0.3 mA/cm2`）。
            # 只在数值前缀可解析、后缀命中已知单位时拆分；value_raw 仍保留原串。
            if parsed.get("kind") == "text":
                v2, u2 = K.split_value_unit(raw_value, allowed_flat)
                if v2 and u2:
                    p2 = K.parse_number(v2)
                    if p2.get("kind") in ("scalar", "range", "pm"):
                        compatible = False
                        if not raw_unit.strip():
                            compatible = True
                        else:
                            ru = K.norm_unit_text(raw_unit).lower()
                            uu = K.norm_unit_text(u2).lower()
                            cu1 = K.unit_info(raw_unit)[0]
                            cu2 = K.unit_info(u2)[0]
                            compatible = (ru == uu or bool(cu1 and cu2 and cu1 == cu2))
                        if compatible:
                            parse_text = v2
                            parsed = p2
                            if not raw_unit.strip():
                                unit_inferred = u2

        rec = {
            "row_id": rid,
            "line": line_no,
            "lines": line_span,
            "multiline": bool(rr.get("multiline")),
            "input": {k: v for k, v in rr["cells"].items()},
            "canonical": canon,
            "value_parsed": parsed,
            "value_parse_text": parse_text,
            "unit_inferred": unit_inferred,
            "sentinel": {"hit": sent_hit, "token": sent_token},
        }
        if rr.get("wide"):
            rec["wide"] = rr["wide"]
        out_rows.append(rec)

        if not sent_hit:
            if parsed["kind"] == "missing":
                issues.append({"row_id": rid, "line": line_no, "kind": "missing_value",
                               "field": "value", "detail": "数值为空：保持空缺，不推断"})
            elif parsed["kind"] in ("range", "pm"):
                issues.append({"row_id": rid, "line": line_no, "kind": "range_value",
                               "field": "value",
                               "detail": f"区间/± 值（{parsed['raw']}）：不自动取中值，"
                                         "需确认是否允许 point estimate"})
            elif parsed["kind"] == "text":
                issues.append({"row_id": rid, "line": line_no, "kind": "non_numeric_value",
                               "field": "value",
                               "detail": f"无法解析为数值：{parsed['raw'][:40]}"})
        if unit_inferred:
            issues.append({"row_id": rid, "line": line_no, "kind": "unit_inferred_from_value",
                           "field": "unit",
                           "detail": f"值单元格自带单位 {unit_inferred}：已拆出用于解析/换算；"
                                     "value_raw 仍保留原始串"})

        # --- 单位
        eff_unit = raw_unit if raw_unit.strip() else unit_inferred
        if eff_unit:
            cu, dim, factor, offset, reason = K.unit_info(eff_unit)
            if not cu:
                # V1：hint 只能读「已经给出修复协议」的 finding。mojibake_gbk 按设计不自动还原
                # （repair=None），原实现无条件下标取 mf['repair']['to'] → TypeError、rc=1、零产物。
                hint = ""
                for mf in moji_by_line.get(line_no, []):
                    sug = (mf.get("repair") or {}).get("to")
                    if sug:
                        hint += (f"；该行另有 mojibake 故障 {mf['id']}"
                                 f"（{mf['evidence_repr']}，疑似应为 {sug!r}）")
                    else:
                        hint += (f"；该行另有 {mf['kind']} 故障 {mf['id']}"
                                 f"（{mf['evidence_repr']}）：不自动还原，需对照原文确认")
                if _in_whitelist(eff_unit, allowed):
                    # 白名单里登记过、但本换算表没有目标单位的学科特有单位（V / mA/cm2 / cm-3…）：
                    # 它就是该量纲的规范写法，原样保留即可 —— 记为信息项，不算未知单位。
                    issues.append({"row_id": rid, "line": line_no, "kind": "unit_kept_as_is",
                                   "field": "unit",
                                   "detail": f"单位 {eff_unit} 在白名单内但无可换算目标：原样保留，不换算"})
                else:
                    issues.append({"row_id": rid, "line": line_no, "kind": "unknown_unit",
                                   "field": "unit",
                                   "detail": f"单位无法识别：{eff_unit}（{reason}）{hint}"})
            else:
                target = TARGET_UNITS.get(dim) if isinstance(dim, str) else None
                if target and cu != target and parsed["kind"] in ("scalar", "range", "pm"):
                    conv.append({"row_id": rid, "from": cu, "to": target, "dimension": dim})

        # --- 字典规则预检（权威核对在 assemble 用标准单位再做一次）
        if dictionary.get("found"):
            ent, how = QC.lookup(dictionary.get("metrics", {}), canon.get("metric", ""), K)
            val = parsed.get("value") if parsed["kind"] == "scalar" else None
            chk = QC.check(ent, val, eff_unit, K,
                           is_missing=bool(sent_hit or parsed.get("kind") == "missing"))
            chk["row_id"] = rid
            chk["line"] = line_no
            chk["metric_raw"] = canon.get("metric", "")
            chk["match"] = how
            qc_preview.append(chk)
            if chk.get("unit_ok") is False:
                issues.append({"row_id": rid, "line": line_no, "kind": "unit_not_in_metric_dictionary",
                               "field": "unit", "detail": chk["unit_message"]})
            if chk.get("violation"):
                issues.append({"row_id": rid, "line": line_no, "kind": "qc_preview_out_of_range",
                               "field": "value",
                               "detail": QC.describe(chk) + "（预检：标准值核对在 assemble 进行）"})

        # 重复候选：材料 + 指标 + 条件 + 实验 全同 → 可能是重复记录
        key_parts = [K.norm_key(canon.get(f, "")) for f in
                     ("material", "metric", "condition", "experiment")]
        key = "|".join(key_parts)
        if any(key_parts[:2]):
            dup_keys.setdefault(key, []).append(rid)

    dup_candidates = [
        {"candidate_id": f"D{n:02d}", "key": key, "rows": ids,
         "note": "同材料+指标+条件+实验出现多行：可能是重复录入，也可能是一次记录的多次读数；"
                 "只有确认是**重复记录**才合并，不同实验必须保留"}
        for n, (key, ids) in enumerate((kv for kv in dup_keys.items() if len(kv[1]) > 1), 1)
    ]

    # --- R06 同义名归一：**只给建议，绝不改写**（V6：原来规则声明了但零实现）
    synonym_suggestions = _suggest_synonyms(out_rows, dictionary)
    for s in synonym_suggestions:
        issues.append({"row_id": s["row_id"], "line": s["line"],
                       "kind": "synonym_suggestion", "field": s["field"],
                       "detail": f"「{s['value']}」疑似与「{s['canonical']}」同义"
                                 f"（依据：{s['basis']}）；只建议，不自动改写（R06）"})

    fs = forensics.get("summary", {})
    plan = {
        "status": "ok",
        "schema": K.VERSION,
        "case_id": _cid(case, args.case),
        "source": src,
        "source_kind": kind,
        "source_encoding": enc,
        "declared_encoding": declared,
        "row_count": len(out_rows),
        "row_count_input": len(orig_raw_rows),
        "wide_projection": wide_info["summary"] if wide_info else None,
        "wide_table_file": "wide_table.json" if wide_info else None,
        "columns": columns,
        "field_mapping": mapping,
        "unmapped_columns": unmapped,
        "target_units": {k: v for k, v in TARGET_UNITS.items()},
        "allowed_units": allowed,
        "conversions": conv,
        "issues": issues,
        "duplicate_candidates": dup_candidates,
        "row_fingerprints": {r["row_id"]: row_fingerprint(r) for r in out_rows},
        "dedup_suggestions": _dedup_suggestions(out_rows, dup_candidates),
        "synonym_suggestions": synonym_suggestions,
        "storage_faults": {
            "clean": forensics.get("clean", True),
            "count": fs.get("total", 0),
            "by_kind": fs.get("by_kind", {}),
            "repairable": fs.get("repairable", 0),
            "uncertain": fs.get("uncertain", 0),
            "eol_counts": forensics.get("eol_counts", {}),
            "detected_encoding": forensics.get("detected_encoding"),
            "note": forensics.get("note", ""),
        },
        "dictionary": {
            "present": dictionary.get("present"),
            "found": dictionary.get("found"),
            "discovered": dictionary.get("discovered"),
            "key": dictionary.get("key"),
            "path": dictionary.get("path"),
            "format": dictionary.get("format"),
            "metrics_count": len(dictionary.get("metric_list") or []),
            "metrics": dictionary.get("metrics", {}),
            "metric_list": dictionary.get("metric_list", []),
            "sentinels": dictionary.get("sentinels", []),
            "warnings": dictionary.get("warnings", []),
            "uncertainty": dictionary.get("uncertainty", []),
        },
        "workorder": {
            "present": workorder.get("present"),
            "found": workorder.get("found"),
            "discovered": workorder.get("discovered"),
            "key": workorder.get("key"),
            "path": workorder.get("path"),
            "format": workorder.get("format"),
            "items": workorder.get("items", []),
            "uncertainty": workorder.get("uncertainty", []),
        },
        "output_contract": {
            "present": contract.get("present"),
            "key": contract.get("key"),
            "order": contract.get("order", []),
            "fields": contract.get("fields", {}),
            "uncertainty": contract.get("uncertainty", []),
        },
        "sentinel_pool": s_pool,
        "sentinel_pool_size": len(set(s_pool) | set(K.SENTINELS_DEFAULT)),
        "sentinel_declared_count": len(s_pool),
        "sentinel_default_count": len(K.SENTINELS_DEFAULT),
        "sentinel_hits": sentinel_hits,
        "qc_preview": qc_preview,
        "rules": [
            "R01 列名按 references/field-map.json 归一；无法映射的列进待确认清单，不猜",
            "R02 单位换算只新增列，原始值保留在 input 中",
            "R03 缺值保持空缺（null），不填补、不推断",
            "R04 区间与 ± 值不自动取中值；确认后才允许 point estimate 并记录理由",
            "R05 重复记录合并必须有判定键与理由；不同实验的相同读数保留为两行",
            "R06 同义名归一：只给建议，不自动改写；同义不同物保留原文",
            "R07 非数值/量级异常只登记，不删行、不改原值",
            "R08 变更记录贯穿全流程，无规则号的改动视为硬伤",
            "R09 导出必须保留 row_id 与来源/位置列，可回溯到输入物理行",
            "R10 冲突优先级：不可改成份 > 单位换算 > 去重合并 > 同义归一",
            "R11 存储/编码故障取证并报告；修复必须显式声明且可回退（不静默修复）",
            "R11r 修复必须可逆：只允许可无损恢复的故障，且每条修复带 inverse",
            "R12 缺失哨兵识别为一律不填补，保持缺失语义",
            "R13 按字典套用每指标单位/QC 规则；越界只报告，不改写成「看起来合理」的值",
            "R14 不推断总体统计量、不插补缺失/无效原值（题面禁令）",
            "R15 output_contract 字段必须镜像到 result.json 根层",
            "R16 现场材料（字典/工单/契约）必须按 present/found/uncertainty 三分如实报告",
            "R20 宽表（一列一个指标）在缺 metric+value 时按行标识×指标列投影成长表；原表快照保存在 wide_table.json，单位来源逐列记录，不猜单位",
        ],
    }
    if wide_info:
        # 完整保留原宽表快照，便于人工/脚本复原；不把投影结果当成原始唯一证据。
        K.write_json(os.path.join(args.out, "wide_table.json"), {
            "schema_version": K.VERSION,
            "kind": "wide_table_snapshot",
            "source": src,
            "source_kind": kind,
            "header": orig_header,
            "rows": [{"source_row": i + 1,
                      "line": rr.get("line"),
                      "cells": rr.get("cells", {})}
                     for i, rr in enumerate(orig_raw_rows)],
            "wide_projection": wide_info["summary"],
        })
    K.write_json(os.path.join(args.out, "plan.json"), plan)
    K.write_json(os.path.join(args.out, "rows.json"), out_rows)
    K.write_json(os.path.join(args.out, "faults.json"), forensics)

    # ---------------------------------------------------------------- issues.md
    lines = ["# 清洗预处理清单", "", f"- 来源：`{src}`（{kind}）",
             f"- 行数：{len(out_rows)}", ""]
    if wide_info:
        ws = wide_info["summary"]
        lines += ["## 宽表投影（wide → long）", "",
                  f"- 输入 {ws['row_count_in']} 行 × {ws['value_columns']} 个指标列 → 输出 {ws['row_count_out']} 条长表记录",
                  f"- 原表快照：`wide_table.json`（可复原）", "",
                  "| 原列 | 指标 | 指标来源 | 列头单位 | 单位来源 | 字典单位 |",
                  "|---|---|---|---|---|---|"]
        for m in ws["metric_columns"]:
            lines.append(f"| `{m['column']}` | `{m['metric']}` | {m['metric_source']} "
                         f"| `{m['header_unit'] or '—'}` | {m['unit_source'] or '—'} "
                         f"| `{m['dictionary_unit'] or '—'}` |")
        lines.append("")
        if ws.get("ignored_columns"):
            lines.append("- 未参与投影的列：" + "、".join(
                f"`{x['column']}`({x['reason']})" for x in ws["ignored_columns"]))
            lines.append("")
    lines += ["## 现场材料（字典 / 工单 / 输出契约）", ""]
    lines += SPEC.summary_lines(dictionary, workorder, contract)
    lines += ["", "## 存储/编码取证", ""]
    if forensics.get("note"):
        lines.append(f"- {forensics['note']}")
    if not forensics.get("findings"):
        lines.append("- 未发现存储/编码故障（检测了 BOM / UTF-8 合法性 / mojibake / 行尾 / "
                     "CSV 引号 / 字段数 / 控制字符）")
    else:
        lines += [f"- 共 **{fs.get('total', 0)}** 条，按类型 {fs.get('by_kind', {})}；"
                  f"其中可无损修复 {fs.get('repairable', 0)} 条、无法无损恢复 "
                  f"{fs.get('uncertain', 0)} 条（**均未自动修复**）", ""]
        lines += ["| 编号 | 类型 | 严重度 | 行 | 证据（原始字节 / 字符） | 说明 |", "|---|---|---|---|---|---|"]
        for f in forensics.get("findings", []):
            ev = f["evidence_hex"] or f["evidence_repr"]
            lines.append(f"| {f['id']} | `{f['kind']}` | {f['severity']} | {f.get('line') or '—'} "
                         f"| `{ev}` | {f['detail'][:120]} |")
    if forensics.get("uncertain"):
        lines += ["", "### 不确定（没有当作干净处理）", ""]
        lines += [f"- {u}" for u in forensics["uncertain"]]

    if sentinel_hits:
        lines += ["", "## 缺失哨兵命中（不填补）", ""]
        lines += [f"- {s['row_id']}（第 {s['line']} 行）`{s['token']}` → 保持缺失" for s in sentinel_hits]
    if synonym_suggestions:
        lines += ["", "## 同义名建议（R06：只建议，不自动改写）", "",
                  "| 行 | 字段 | 原写法 | 疑似规范写法 | 依据 |", "|---|---|---|---|---|"]
        lines += [f"| {s['row_id']} | {s['field']} | `{s['value']}` | `{s['canonical']}` | {s['basis']} |"
                  for s in synonym_suggestions]
    if mapping:
        lines += ["", "## 列映射", "", "| 原列 | 规范字段 |", "|---|---|"]
        lines += [f"| `{c}` | `{f}` |" for c, f in mapping.items()]
    if unmapped:
        lines += ["", "## 未映射列（需确认）", ""] + [f"- `{c}`" for c in unmapped]
    if conv:
        lines += ["", "## 需要换算的行", "", "| 行 | 原单位 | 目标单位 | 维度 |", "|---|---|---|---|"]
        lines += [f"| {c['row_id']} | {c['from']} | {c['to']} | {c['dimension']} |" for c in conv]
    if issues:
        lines += ["", "## 问题清单", ""]
        lines += [f"- {i['row_id']} `{i['kind']}` {i['detail']}" for i in issues]
    if dup_candidates:
        lines += ["", "## 重复候选", ""]
        lines += [f"- {d['candidate_id']} 行 {d['rows']}（{d['key']}）" for d in dup_candidates]
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "issues.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print(json.dumps({
        "status": "ok",
        "case_id": plan["case_id"],
        "source": src,
        "rows": len(out_rows),
        "mapped_fields": len(mapping),
        "unmapped": len(unmapped),
        "conversions": len(conv),
        "issues": len(issues),
        "duplicates": len(dup_candidates),
        "storage_faults": fs.get("total", 0),
        "fault_kinds": sorted(fs.get("by_kind", {}).keys()),
        "sentinels": len(sentinel_hits),
        "dictionary_metrics": len(dictionary.get("metric_list") or []),
        "workorder_items": len(workorder.get("items") or []),
        "contract_fields": len(contract.get("order") or []),
        "wide_projection": bool(wide_info),
        "wide_metrics": len(wide_info["metric_columns"]) if wide_info else 0,
        "wide_rows_in": len(orig_raw_rows) if wide_info else 0,
        "work": os.path.abspath(args.out),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
