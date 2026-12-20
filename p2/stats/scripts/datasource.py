#!/usr/bin/env python3
"""datasource.py —— 输入源适配层（纯标准库；numpy 可选、仅用于记录版本，不参与计算）。

职责：把 `/input` 下各种形态的原始数据统一成 `rows` + 一份**可追溯的来源记录**。

支持的输入源
------------
1. `case.json` 内嵌 `rows` / `table`
2. SQLite 数据库（`.db` / `.sqlite` / `.sqlite3`，或文件头是 `SQLite format 3\\x00`）
   —— 列出表、判定/选择数据表、读列，并记录用了哪个库文件 / 哪张表 / 哪些列
3. 分隔符文本（`.csv` / `.tsv` / `.txt` / `.data`）
4. UCI 快照识别（Concrete 1030 / Iris 150 / Wine 178）——识别到就**如实记录来源与版本**，
   Iris 会区分 bezdek 变体（见 `probe_iris_variant`）

三条不越界的规矩
----------------
- **不推断**：识别不出数据集就说识别不出（`dataset_family: null`），不猜。
- **不静默**：行数与声明值不符、疑似占位符、读取被截断，一律记进 trace 并上抛。
- **不伪造**：来源记录里只写真的读到的（路径 / sha256 / 行数 / 列名 / 变体标记行）。
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sqlite3

import statkit as K
import tabular as T

MAX_ROWS = 200000          # 单表读取上限；触顶时 trace.truncated=True（如实上报，不假装读全）
PROFILE_SAMPLE = 200       # 选表时每张表的抽样行数
SQLITE_EXTS = (".db", ".sqlite", ".sqlite3", ".db3")
TABLE_EXTS = (".csv", ".tsv", ".txt", ".data")
SQLITE_MAGIC = b"SQLite format 3\x00"


# --------------------------------------------------------------------------- 工具

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def is_sqlite_file(path: str) -> bool:
    if os.path.splitext(path)[1].lower() in SQLITE_EXTS:
        return True
    try:
        with open(path, "rb") as f:
            return f.read(16) == SQLITE_MAGIC
    except Exception:
        return False


def _uri(path: str) -> str:
    return pathlib.Path(os.path.abspath(path)).as_uri() + "?mode=ro"


def _connect(path: str):
    """尽量以**只读**方式打开；只读开不了（例如有热日志需要恢复）才退回普通连接。

    两种连接都只执行 SELECT / PRAGMA，不会写入来源库。返回 (连接, 打开模式)。
    """
    try:
        return sqlite3.connect(_uri(path), uri=True), "readonly_uri"
    except sqlite3.Error:
        return sqlite3.connect(path), "readwrite_fallback_select_only"


def _ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def _cell(v):
    if isinstance(v, (bytes, bytearray)):
        return K.decode_text(bytes(v)).get("text", "")
    return v


def rel(path: str, base: str) -> str:
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except Exception:
        return path.replace("\\", "/")


# --------------------------------------------------------------------------- SQLite

def sqlite_tables(path: str):
    """列出用户表/视图（跳过 sqlite_ 内部表）。"""
    con, _mode = _connect(path)
    try:
        cur = con.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name")
        return [{"name": r[0], "type": r[1]} for r in cur.fetchall()
                if not str(r[0]).startswith("sqlite_")]
    except Exception as e:                                        # noqa: BLE001
        raise ValueError("无法读取 SQLite 元数据（文件可能损坏或被截断）：%s" % str(e)[:160])
    finally:
        con.close()


def profile_sqlite_table(con, name: str):
    """一张表：行数 + 列名 + 数值列数（抽样判定）。失败也返回记录而不是抛。"""
    info = {"name": name, "rows": None, "columns": [], "columns_read": False,
            "numeric_columns": 0, "error": None, "note": ""}
    try:
        info["rows"] = int(con.execute("SELECT COUNT(*) FROM %s" % _ident(name)).fetchone()[0])
    except Exception as e:                                        # noqa: BLE001
        info["error"] = str(e)[:160]
        return info
    try:
        cur = con.execute("SELECT * FROM %s LIMIT %d" % (_ident(name), PROFILE_SAMPLE))
        cols = [d[0] for d in cur.description or []]
        sample = cur.fetchall()
        info["columns"] = cols
        info["columns_read"] = True
        info["sampled_rows"] = len(sample)
        num = 0
        for j in range(len(cols)):
            vals = [_cell(r[j]) for r in sample]
            if not vals:
                continue
            ok = sum(1 for v in vals if v is not None and K.num(v) is not None)
            if ok >= 0.8 * len(vals):
                num += 1
        info["numeric_columns"] = num
    except Exception as e:                                        # noqa: BLE001
        info["error"] = str(e)[:160]
        info["note"] = "行数读到了，但列没读出来 —— 它是文本兜底候选，不是可靠的数据表候选"
    return info


# 名字明显是说明/元数据而不是数据表的表（自动选表时避开；显式 table_name 仍照用）
_NON_DATA_TABLE_RE = re.compile(
    r"^(readme|read_me|notes?|metadata|meta|dictionary|data_dictionary|schema|"
    r"provenance|provenance_notes|citation|cite|license|licence|manifest|logs?|"
    r"info|description|glossary|comments?|about)(_|$)", re.I)


def is_non_data_table(name: str) -> bool:
    stem = re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")
    return bool(_NON_DATA_TABLE_RE.match(stem))


def choose_sqlite_table(profiles, want: str | None = None):
    """选数据表。返回 (table_name, reason)；选不出返回 (None, reason)。

    规则（写死在 reason 里，可复核）：
      1. `case.json` 明确指定了表 → 用它（不存在 / 读不出来 → 如实失败，绝不静默改选）
      2. 自动选表跳过 readme/notes/metadata/schema 等说明表（除非库里只有这类表）
      3. 否则在「行数读到了、列也读到了、且含数值列」的表里取行数最多的；并列取列数最多
      4. 再否则在「行数读到了、列也读到了」的表里取行数最多的（无含数值列的表 → 写明退化）
      5. 一张都没读到 → 失败
    """
    if want:
        for p in profiles:
            if p["name"] == want:
                if p["error"]:
                    return None, "case.json 指定的表 %r 读取失败：%s" % (want, p["error"])
                return p["name"], "case.json:table_name 显式指定"
        return None, "case.json 指定的表 %r 不存在；库内表=%s" % (want, [p["name"] for p in profiles])
    usable = [p for p in profiles if not p["error"] and p.get("columns_read")]
    if not usable:
        skipped = [p["name"] for p in profiles if p["error"] or not p.get("columns_read")]
        return None, ("库内没有可读的表/视图" if not profiles
                      else "库内的表都读不出列：%s" % skipped)
    data_like = [p for p in usable if not is_non_data_table(p["name"])]
    if data_like:
        usable = data_like
    numeric = [p for p in usable if p["numeric_columns"] > 0]
    pool = numeric or usable
    pool = sorted(pool, key=lambda p: (-(p["rows"] or 0), -len(p["columns"]), p["name"]))
    best = pool[0]
    if numeric:
        return best["name"], ("含数值列的候选里行数最多：table=%s rows=%s numeric_columns=%s "
                              "（已跳过 readme/notes/metadata 等说明表；并列时取列数最多，再取名字序）"
                              % (best["name"], best["rows"], best["numeric_columns"]))
    return best["name"], ("**退化选择**：库内没有含数值列的表，退化为行数最多的表 "
                          "table=%s rows=%s" % (best["name"], best["rows"]))



def read_sqlite(path: str, table: str, max_rows: int = MAX_ROWS):
    con, _mode = _connect(path)
    try:
        cur = con.execute("SELECT * FROM %s" % _ident(table))
        cols = [d[0] for d in cur.description or []]
        rows, truncated = [], False
        for i, r in enumerate(cur):
            if i >= max_rows:
                truncated = True
                break
            rows.append({cols[j]: _cell(r[j]) for j in range(len(cols))})
        return rows, cols, truncated
    finally:
        con.close()


def resolve_sqlite(path: str, base: str, want_table: str | None = None):
    """读一个 SQLite 文件 → (rows, provenance_trace) 或抛出 ValueError(原因)。"""
    tables = sqlite_tables(path)          # 损坏文件在此抛 ValueError
    profiles = []
    con, _mode = _connect(path)
    try:
        for t in tables:
            profiles.append(profile_sqlite_table(con, t["name"]))
    finally:
        con.close()
    chosen, reason = choose_sqlite_table(profiles, want_table)
    if not chosen:
        raise ValueError(reason)
    try:
        rows, cols, truncated = read_sqlite(path, chosen)
    except Exception as e:                                        # noqa: BLE001
        raise ValueError("读取表 %r 失败：%s" % (chosen, str(e)[:160]))
    trace = {
        "db_file": rel(path, base),
        "db_sha256": sha256_file(path),
        "db_bytes": os.path.getsize(path) if os.path.exists(path) else None,
        "table": chosen,
        "columns": cols,
        "tables_available": [p["name"] for p in profiles],
        "tables_profile": profiles,
        "selection_reason": reason,
        "rows_read": len(rows),
        "truncated": truncated,
        "sqlite_version": sqlite3.sqlite_version,
        "open_mode": _mode,
    }
    return rows, trace


# --------------------------------------------------------------------------- UCI 快照识别
#
# 只登记**可核对的结构事实**：发布行数来自本题冻结任务原文（1030 / 150 / 178），
# 列名来自各数据集公开的字段表。识别失败就写 null —— 不猜、不贴标签。

UCI_FAMILIES = [
    {
        "family": "concrete",
        "title": "UCI Concrete Compressive Strength",
        "declared_rows": 1030,
        "attribution": "UCI Machine Learning Repository, Concrete Compressive Strength "
                       "(donor: I-Cheng Yeh, 1998)",
        "license_note": "UCI ML Repository 公开数据集",
        "signature": {
            "cement": [("cement",)],
            "blast_furnace_slag": [("blast",)],
            "fly_ash": [("fly",)],
            "water": [("water",)],
            "superplasticizer": [("superplastic",)],
            "coarse_aggregate": [("coarse",)],
            "fine_aggregate": [("fine",)],
            "age": [("age",)],
            "compressive_strength": [("compress",), ("strength",)],
        },
        "units": {
            "cement": "kg in a m^3 mixture", "blast_furnace_slag": "kg in a m^3 mixture",
            "fly_ash": "kg in a m^3 mixture", "water": "kg in a m^3 mixture",
            "superplasticizer": "kg in a m^3 mixture", "coarse_aggregate": "kg in a m^3 mixture",
            "fine_aggregate": "kg in a m^3 mixture", "age": "day",
            "compressive_strength": "MPa",
        },
        "units_note": "单位取自该数据集公开的字段说明（attribute information）",
    },
    {
        "family": "iris",
        "title": "UCI Iris Plants Database",
        "declared_rows": 150,
        "attribution": "R.A. Fisher (1936), The use of multiple measurements in taxonomic "
                       "problems; UCI ML Repository (donor: Michael Marshall, 1988)",
        "license_note": "UCI ML Repository 公开数据集",
        "signature": {
            "sepal_length": [("sepal", "length")],
            "sepal_width": [("sepal", "width")],
            "petal_length": [("petal", "length")],
            "petal_width": [("petal", "width")],
            "class": [("species",), ("class",), ("variety",)],
        },
        "units": {
            "sepal_length": "cm", "sepal_width": "cm",
            "petal_length": "cm", "petal_width": "cm",
        },
        "units_note": "单位取自该数据集公开的字段说明（单位 cm）",
    },
    {
        "family": "wine",
        "title": "UCI Wine Recognition",
        "declared_rows": 178,
        "attribution": "UCI Machine Learning Repository, Wine (donor: Stefan Aeberhard, 1991)",
        "license_note": "UCI ML Repository 公开数据集",
        "signature": {
            "class": [("class",), ("cultivar",), ("type",)],
            "alcohol": [("alcohol",)],
            "malic_acid": [("malic",)],
            "ash": [("ash",)],
            "alcalinity_of_ash": [("alcalin",)],
            "magnesium": [("magnesium",)],
            "total_phenols": [("phenol",)],
            "flavanoids": [("flavanoid",)],
            "nonflavanoid_phenols": [("nonflavanoid",)],
            "proanthocyanins": [("proanthocyan",)],
            "color_intensity": [("color",)],
            "hue": [("hue",)],
            "od280_od315": [("od280",), ("dilut",)],
            "proline": [("proline",)],
        },
        "units": None,
        "units_note": "该数据集公开的字段说明未逐列声明量纲，因此不填单位",
    },
]

FAMILY_THRESHOLD = 0.8


def match_columns(columns, signature):
    """把实际列名映射到签名字段。返回 {field: 实际列名}（未命中的字段不出现）。"""
    norm = [(_norm_name(c), c) for c in columns]
    hit = {}
    for field, alts in signature.items():
        done = False
        for alt in alts:
            for n, raw in norm:
                if all(tok in n for tok in alt):
                    hit[field] = raw
                    done = True
                    break
            if done:
                break
    return hit


def identify_family(columns):
    """识别 UCI 数据集族。返回 list[{family, score, matched, ...}]，按分数降序。"""
    out = []
    for fam in UCI_FAMILIES:
        hit = match_columns(columns, fam["signature"])
        score = len(hit) / max(1, len(fam["signature"]))
        out.append({"family": fam["family"], "score": round(score, 4), "matched": hit,
                    "spec": fam})
    out.sort(key=lambda d: -d["score"])
    return out


# Iris 变体标记行（1-based，取自该数据集公开的勘误说明）：
#   第 35 行：sepals 4.9,3.1,1.5,0.2 ；第 38 行：4.9,3.6,1.4,0.1  —— 上列为更正后的值。
# 原始 iris.data 这两行的第四/第二、三特征有误（皆为 4.9,3.1,1.5,0.1）。
IRIS_MARKER_CORRECTED = ([4.9, 3.1, 1.5, 0.2], [4.9, 3.6, 1.4, 0.1])
IRIS_MARKER_ERRONEOUS = ([4.9, 3.1, 1.5, 0.1], [4.9, 3.1, 1.5, 0.1])
IRIS_MARKER_ROWS = (35, 38)


def _close(a, b, tol: float = 0.005) -> bool:
    return len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))


def probe_iris_variant(rows, matched):
    """用两行勘误标记区分 Iris 变体；判不出就写 unknown 并留下实际观测值。"""
    need = ["sepal_length", "sepal_width", "petal_length", "petal_width"]
    missing = [k for k in need if k not in matched]
    if missing:
        return {"variant": "unknown", "source_variant": None,
                "reason": "缺少用于变体判定的列：%s" % missing,
                "marker_rows": list(IRIS_MARKER_ROWS), "observed": None}
    if len(rows) < max(IRIS_MARKER_ROWS):
        return {"variant": "unknown", "source_variant": None,
                "reason": "行数 %d < 标记行 %d，无法判定变体" % (len(rows), max(IRIS_MARKER_ROWS)),
                "marker_rows": list(IRIS_MARKER_ROWS), "observed": None}
    obs = []
    for i in IRIS_MARKER_ROWS:
        r = rows[i - 1]
        vals = [K.num(r.get(matched[k])) for k in need]
        obs.append(vals)
    if any(v is None for row in obs for v in row):
        return {"variant": "unknown", "source_variant": None,
                "reason": "标记行存在非数值或缺失值，无法判定变体",
                "marker_rows": list(IRIS_MARKER_ROWS), "observed": obs}
    obs = [[round(v, 3) for v in row] for row in obs]
    if _close(obs[0], IRIS_MARKER_CORRECTED[0]) and _close(obs[1], IRIS_MARKER_CORRECTED[1]):
        return {"variant": "bezdek", "source_variant": "bezdek variant (corrected iris data)",
                "reason": "第 35/38 行与公开勘误后的取值一致 → 判定为 bezdek 变体",
                "marker_rows": list(IRIS_MARKER_ROWS), "observed": obs,
                "evidence": {"expected_35": IRIS_MARKER_CORRECTED[0],
                             "expected_38": IRIS_MARKER_CORRECTED[1]}}
    if _close(obs[0], IRIS_MARKER_ERRONEOUS[0]) and _close(obs[1], IRIS_MARKER_ERRONEOUS[1]):
        return {"variant": "fisher_uncorrected", "source_variant": "iris.data (known errata)",
                "reason": "第 35/38 行仍是公开勘误所指出的旧值 → 判定为未更正的 iris.data",
                "marker_rows": list(IRIS_MARKER_ROWS), "observed": obs,
                "evidence": {"expected_35": IRIS_MARKER_ERRONEOUS[0],
                             "expected_38": IRIS_MARKER_ERRONEOUS[1]}}
    return {"variant": "unknown", "source_variant": None,
            "reason": "第 35/38 行既不匹配更正值也不匹配已知勘误值 → 不判定变体（不猜）",
            "marker_rows": list(IRIS_MARKER_ROWS), "observed": obs}


def describe_family(rows, columns, match):
    """把识别结果整理成 provenance 片段（只写真的核对到的）。"""
    spec = match["spec"]
    matched = match["matched"]
    declared = spec["declared_rows"]
    observed = len(rows)
    prov = {
        "dataset_family": spec["family"],
        "dataset_title": spec["title"],
        "dataset_version": None,
        "declared_rows": declared,
        "observed_rows": observed,
        "row_count_match": bool(declared == observed),
        "row_count_note": ("行数与发布值一致（%d）" % declared) if declared == observed
                          else ("行数 %d 与发布值 %d 不一致，已如实上报，未按发布值改写数据"
                                % (observed, declared)),
        "attribution": spec["attribution"],
        "license_note": spec["license_note"],
        "matched_columns": matched,
        "signature_score": match["score"],
        "units": ({k: spec["units"].get(f) for f, k in matched.items() if spec["units"].get(f)}
                  if spec.get("units") else None),
        "units_note": spec.get("units_note"),
        "variant": None,
        "variant_note": None,
        "value_level_verification": "not_performed",
        "value_level_note": ("**没有**做逐值比对：本包不含公开数据集的真值副本，"
                             "不声称数值与 UCI 原件逐值一致；已核对的只是结构层（列名/行数）"),
    }
    if spec["family"] == "iris":
        probe = probe_iris_variant(rows, matched)
        prov["variant"] = probe
        prov["dataset_version"] = probe.get("source_variant")
        prov["variant_note"] = probe.get("reason")
    return prov


# --------------------------------------------------------------------------- 数据质量体检

PLACEHOLDER_MAX_ROWS = 3           # 行数 ≤ 3 → 疑似「重复三行占位符」
PLACEHOLDER_IDENTICAL_ROWS = 12    # 行数 ≤ 12 且每一行完全相同 → 同样疑似


# --------------------------------------------------------------------------- task.md

TASK_MD_NAMES = ("task.md", "TASK.md", "task.txt", "TASK.txt", "requirement.md",
                 "requirements.md", "instructions.md")

# 任务说明里常见的"硬性约束"句式（中英对照），用来做一次**诚实的**自查：
# 命中就记下来，供 Agent 与人工逐条核对，而不是假装读过就算数。
CONSTRAINT_PATTERNS = [
    ("输出到 /app/output", re.compile(r"/app/output|output\s*directory", re.I)),
    ("工作目录 /app/work", re.compile(r"/app/work", re.I)),
    ("结果文件 result.json", re.compile(r"result\.json", re.I)),
    ("输出合同字段 output_contract", re.compile(r"output_contract", re.I)),
    ("必须带 case_id", re.compile(r"case_id", re.I)),
    ("不得插补缺失值", re.compile(r"impute|插补", re.I)),
    ("不得推断总体统计量", re.compile(r"population statistic|推断总体|总体统计量", re.I)),
    ("只用标准库/受限依赖", re.compile(r"stdlib|标准库|no scipy|numpy", re.I)),
    ("样本量/前提要求", re.compile(r"sample size|样本量|assumption|前提", re.I)),
    ("单位/口径要求", re.compile(r"unit|单位|口径", re.I)),
    ("数据库/字段要求", re.compile(r"sqlite|数据库|database field", re.I)),
]


def read_task_md(input_dir: str, max_chars: int = 40000):
    """读 `/input/task.md`（以及常见同义名）。返回可追溯的记录 dict。

    找不到就**如实写"没找到"并列出找过的位置**，绝不假装读过。
    找到就记 sha256、字节数、全文（截断时标 truncated）与命中的约束句式。
    """
    searched = []
    for name in TASK_MD_NAMES:
        for base in (input_dir, os.path.join(input_dir, "materials")):
            p = os.path.join(base, name)
            searched.append(rel(p, input_dir) if os.path.isabs(p) else name)
            if os.path.isfile(p):
                ti = K.read_text_info(p)
                raw = ti.get("text", "")
                hits = [label for label, pat in CONSTRAINT_PATTERNS if pat.search(raw)]
                return {"found": True, "file": rel(p, input_dir), "sha256": sha256_file(p),
                        "bytes": os.path.getsize(p), "chars": len(raw),
                        "encoding": ti.get("encoding"), "encoding_reason": ti.get("reason"),
                        "truncated": len(raw) > max_chars,
                        "content": raw[:max_chars],
                        "content": raw[:max_chars],
                        "constraints_mentioned": hits,
                        "constraints_note": ("以下约束句式在 task.md 里出现过，需逐条对齐："
                                             + ("、".join(hits) if hits else "（未命中登记句式）")),
                        "searched": searched}
    return {"found": False, "file": None, "content": "",
            "reason": "input 下没有 task.md（或同义名）", "searched": searched,
            "constraints_mentioned": [],
            "note": ("任务说明缺失：本包只能依靠 case.json 的 task/design 等键；"
                     "这一条会写进 uncertainties，不假装读过")}


def scan_placeholder(rows, columns):
    """检测旧案例特征的「重复三行占位符」：行数极少 + 值高度重复。

    只报告，不修改数据；判据与证据都落盘，便于人工复核。
    """
    n = len(rows)
    cols = columns or (list(rows[0].keys()) if rows else [])
    tuples = [tuple(str(r.get(c)) for c in cols) for r in rows]
    distinct = len(set(tuples))
    identical = bool(tuples) and distinct == 1
    all_same_value = None
    if rows:
        vals = [str(r.get(c)) for r in rows for c in cols]
        all_same_value = len(set(vals)) == 1
    # 重复记录报告（只报告不删除）：记录第 2 次及以后出现的完全重复行的 1 基行号
    seen_t, dup_indices = set(), []
    for i, t in enumerate(tuples):
        if t in seen_t:
            dup_indices.append(i + 1)
        else:
            seen_t.add(t)
    reasons = []
    if n <= PLACEHOLDER_MAX_ROWS:
        reasons.append("行数 %d ≤ %d（旧案例的重复三行占位符即 3 行）"
                       % (n, PLACEHOLDER_MAX_ROWS))
    if identical and n <= PLACEHOLDER_IDENTICAL_ROWS:
        reasons.append("全部 %d 行取值完全相同（distinct_row_tuples=1）" % n)
    suspect = bool(reasons)
    return {
        "placeholder_suspect": suspect,
        "rows": n,
        "distinct_row_tuples": distinct,
        "all_rows_identical": identical,
        "all_cells_identical": all_same_value,
        "exact_duplicate_rows": max(0, n - distinct),
        "duplicate_row_indices": dup_indices[:100],
        "duplicate_indices_truncated": len(dup_indices) > 100,
        "duplicate_action": "reported_not_removed",
        "reasons": reasons,
        "rule": ("行数 ≤ %d，或行数 ≤ %d 且每一行完全相同 → 判为疑似占位符；"
                 "疑似时不得据此计算推断统计量" % (PLACEHOLDER_MAX_ROWS, PLACEHOLDER_IDENTICAL_ROWS)),
        "action": ("如实报告并拒绝把占位符当真实数据算统计量（降级 descriptive_only）"
                   if suspect else "未发现占位符特征"),
    }


# --------------------------------------------------------------------------- 候选文件

# 说明/任务类文件名：扫描候选时跳过（优先用 case.json 声明的数据路径）
_NON_DATA_FILE_STEMS = {
    "readme", "read_me", "task", "notes", "note", "requirements", "requirement",
    "instructions", "instruction", "license", "licence", "citation", "cite",
    "manifest", "dictionary", "data_dictionary", "description", "glossary",
    "provenance", "meta", "metadata", "about", "changelog", "revisions",
}


def is_data_candidate_name(filename: str) -> bool:
    stem = os.path.splitext(os.path.basename(str(filename or "")))[0].strip().lower()
    if stem in _NON_DATA_FILE_STEMS:
        return False
    for prefix in ("readme", "task_", "task-", "license", "licence", "citation",
                   "requirements", "data_dictionary", "notes_", "notes-"):
        if stem.startswith(prefix):
            return False
    return True


def _iter_entry_paths(entry: dict, default_path=None):
    """从一个 datasets/data 条目里取候选路径。"""
    if isinstance(entry, str):
        return [entry]
    if not isinstance(entry, dict):
        return []
    paths = []
    for k in ("path", "file", "filename", "source_file", "data_file", "uri"):
        v = entry.get(k)
        if isinstance(v, str) and v.strip():
            paths.append(v.strip())
    if not paths and isinstance(entry.get("name"), str) and \
            re.search(r"\.(csv|tsv|txt|data|db|sqlite|sqlite3)$", entry["name"], re.I):
        paths.append(entry["name"].strip())
    if not paths and default_path:
        paths.append(default_path)
    return paths


def declared_sources(case: dict):
    """从 case.json 抽取**显式声明的数据源**（datasets 列表 / data 字典 / 旧版单路径键）。

    返回列表（保持声明顺序；含 `path`, `table`, `group_by`, `target`, `role`, `source`）。
    读取时优先用这里声明的路径，扫候选只是兜底。
    """
    case = case if isinstance(case, dict) else {}
    out = []

    def _add(entry, source, default_path=None):
        if isinstance(entry, str):
            rec = {"path": entry.strip(), "source": source}
        elif isinstance(entry, dict):
            rec = dict(entry)
            rec["source"] = source
            paths = _iter_entry_paths(entry, default_path=default_path)
            if paths:
                rec["path"] = paths[0]
            else:
                rec.pop("path", None)
        else:
            return
        rec["_paths"] = _iter_entry_paths(entry if not isinstance(entry, str) else {"path": entry},
                                          default_path=default_path)
        if rec["_paths"]:
            out.append(rec)

    for key in ("datasets", "data_sets", "dataset"):
        v = case.get(key)
        if isinstance(v, list):
            for e in v:
                _add(e, key)
        elif isinstance(v, dict):
            # 可能是单个数据集条目，也可能是 {文件名: {元数据}}
            if any(k in v for k in ("path", "file", "filename", "source_file", "data_file")):
                _add(v, key)
            else:
                for k, e in v.items():
                    _add(e, key, default_path=k)
        elif isinstance(v, str):
            _add(v, key)

    d = case.get("data")
    if isinstance(d, dict):
        if any(k in d for k in ("path", "file", "filename", "source_file", "data_file")):
            _add(d, "data")
        else:
            for k, v in d.items():
                if isinstance(v, list):
                    for sub in v:
                        _add(sub, "data", default_path=k)
                else:
                    _add(v, "data", default_path=k)
    elif isinstance(d, list):
        for e in d:
            _add(e, "data")
    elif isinstance(d, str):
        _add(d, "data")

    for key in ("data_file", "source_file", "input_file", "db", "sqlite", "database"):
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            _add(v.strip(), key)

    # 去重（同一路径只留第一条），把 role=primary 的排前面（稳定排序）
    seen, uniq = set(), []
    for rec in out:
        paths = rec.get("_paths") or []
        sig = tuple(paths) or (rec.get("path"),)
        if sig in seen:
            continue
        seen.add(sig)
        uniq.append(rec)
    uniq.sort(key=lambda r: 0 if str(r.get("role") or "").lower() == "primary" else 1)
    return uniq


def candidate_files(input_dir: str):
    """列出 input 下可作为数据源的候选文件（materials/ 优先，其次根目录）。

    跳过 readme / task / notes / metadata 等说明类文件名，避免把说明文本当数据。
    """
    out = []
    bases = [os.path.join(input_dir, "materials"), input_dir]
    seen = set()
    for base in bases:
        if not os.path.isdir(base):
            continue
        names = sorted(os.listdir(base))
        for f in names:
            p = os.path.join(base, f)
            if os.path.isfile(p) and os.path.splitext(f)[1].lower() in SQLITE_EXTS + TABLE_EXTS:
                if not is_data_candidate_name(f):
                    continue
                if p not in seen:
                    seen.add(p)
                    out.append(p)
    return out


def _read_table_file(path: str):
    """读分隔符文本。返回 dict：rows / notation(表头判定) / columns / header_source / notes。"""
    ti = K.read_text_info(path)
    raw = ti.get("text", "")
    catalog = [(fam["title"], list(fam["signature"].keys()), fam.get("units"))
               for fam in UCI_FAMILIES]
    return T.read_delimited(raw, path, catalog=catalog, encoding_info=ti)


def resolve_source(input_dir: str, case: dict):
    """统一入口。返回 dict：status / rows / source / kind / provenance / data_quality。"""
    case = case if isinstance(case, dict) else {}
    candidates = candidate_files(input_dir)
    trace = {"candidates": [rel(p, input_dir) for p in candidates],
             "selection_reason": None, "db_file": None, "table": None,
             "columns": None, "tables_available": None, "selection_source": None}

    # 1) case.json 内嵌
    if isinstance(case.get("rows"), list) and case["rows"]:
        rows = [r for r in case["rows"] if isinstance(r, dict)]
        if rows:
            trace["selection_reason"] = "case.json 内嵌 rows"
            return _ok(rows, "case.json:rows", "case_rows", input_dir,
                       {"data_file": "case.json", "trace": trace}, case)
    if isinstance(case.get("table"), str) and case["table"].strip():
        rows = K.parse_table(case["table"])
        if rows:
            trace["selection_reason"] = "case.json 内嵌 table"
            return _ok(rows, "case.json:table", "case_table", input_dir,
                       {"data_file": "case.json", "trace": trace}, case)

    # 2) case.json 显式声明的数据源（datasets 列表 / data 字典 / 旧版单路径键）
    declared = declared_sources(case)
    trace["declared_sources"] = [
        {"path": r.get("path"), "table": r.get("table") or r.get("table_name"),
         "role": r.get("role"), "source": r.get("source")} for r in declared]
    declared_errors = []
    for rec in declared:
        table_want = rec.get("table") or rec.get("table_name")
        if not isinstance(table_want, str) or not table_want.strip():
            table_want = case.get("table_name") if isinstance(case.get("table_name"), str) else None
        for v in (rec.get("_paths") or ([rec["path"]] if rec.get("path") else [])):
            if os.path.isabs(v):
                alts = [v]
            else:
                alts = [os.path.join(input_dir, v), os.path.join(input_dir, "materials", v)]
            found = next((a for a in alts if os.path.isfile(a)), None)
            if not found:
                declared_errors.append("%s：声明的数据源不存在（找过 %s）"
                                       % (v, [rel(a, input_dir) for a in alts]))
                continue
            how = "case.json:%s" % (rec.get("source") or "declared")
            got, err = _read_any(found, input_dir, case, how, want_table=table_want)
            if got:
                if any(rec.get(k) is not None for k in ("role", "target", "group_by", "name")):
                    (got.setdefault("provenance", {}).setdefault("trace", {}))["declared_entry"] = {
                        k: rec.get(k) for k in ("role", "target", "group_by", "table", "name")
                        if rec.get(k) is not None}
                return got
            if err:
                declared_errors.append("%s：%s" % (rel(found, input_dir), err))
    if declared_errors:
        trace["declared_errors"] = declared_errors

    # 3) 扫描候选：SQLite 优先，其次分隔符文本
    sqlites = [p for p in candidates if is_sqlite_file(p)]
    tables = [p for p in candidates if not is_sqlite_file(p)]
    want_table = case.get("table_name") if isinstance(case.get("table_name"), str) else None
    errors = []
    for p in sqlites:
        got, err = _read_any(p, input_dir, case, "scan:sqlite", want_table=want_table)
        if got:
            return got
        if err:
            errors.append("%s：%s" % (rel(p, input_dir), err))
    for p in tables:
        got, err = _read_any(p, input_dir, case, "scan:table", force_table=True)
        if got:
            return got
        if err:
            errors.append("%s：%s" % (rel(p, input_dir), err))

    trace["selection_reason"] = ("input 下没有可用的数据源（候选=%s）" % trace["candidates"])
    if errors:
        trace["errors"] = errors
    out = {"status": "failed", "reason": "no_data", "rows": [], "source": "",
           "kind": "none", "provenance": {"trace": trace}, "data_quality": None}
    if errors:
        # 有候选却读不出来 —— 必须如实说明是哪一步坏了，不能只报「没有数据」
        out["failed"] = (("sqlite_read_failed：" if any("SQLite" in e for e in errors)
                          else "read_failed：") + "；".join(errors))
    return out


def _read_any(path, input_dir, case, how, want_table=None, force_table=False):
    """读一个候选文件。返回 (结果 dict 或 None, 错误原因或 None)。"""
    if not force_table and is_sqlite_file(path):
        try:
            rows, st = resolve_sqlite(path, input_dir, want_table)
        except ValueError as e:
            st = {"db_file": rel(path, input_dir), "table": None, "columns": None,
                  "tables_available": None, "selection_reason": str(e), "error": str(e)}
            if how.startswith("case.json"):
                return _ok([], rel(path, input_dir), "sqlite", input_dir,
                           {"data_file": rel(path, input_dir),
                            "trace": dict(st, sqlite_error=str(e))},
                           case, failed="sqlite_read_failed：" + str(e)), None
            return None, str(e)
        if not rows:
            if how.startswith("case.json"):
                return _ok([], rel(path, input_dir), "sqlite", input_dir,
                           {"data_file": rel(path, input_dir), "trace": st}, case,
                           failed="sqlite_table_empty"), None
            return None, "表 %s 为空" % st.get("table")
        st["selection_source"] = how
        return _ok(rows, rel(path, input_dir), "sqlite", input_dir,
                   {"data_file": rel(path, input_dir), "trace": st}, case), None
    tab = _read_table_file(path)
    rows = tab.get("rows") or []
    if not rows:
        return None, ("读到 0 行（分隔符文本；表头判定=%s，原因：%s）"
                      % (tab.get("notation", {}).get("notation"),
                         tab.get("notation", {}).get("reason")))
    st = {"selection_reason": "分隔符文本文件：%s（表头判定=%s）"
                              % (how, tab["notation"].get("notation")),
          "selection_source": how,
          "db_file": None, "table": None, "columns": list(rows[0].keys()),
          "tables_available": None,
          "notation": tab.get("notation"), "header_source": tab.get("header_source"),
          "delimiter": tab.get("notation", {}).get("delimiter"),
          "encoding": (tab.get("encoding") or {}).get("encoding"),
          "encoding_reason": (tab.get("encoding") or {}).get("reason")}
    return _ok(rows, rel(path, input_dir), "table_file", input_dir,
               {"data_file": rel(path, input_dir), "trace": st}, case,
               notation=tab), None


def _value_units(rows, columns):
    """从值内单位后缀（如 '12 mg' / '12,5 mg'）统计每列出现过的单位。"""
    out = {}
    for c in columns or []:
        counts = {}
        for r in rows or []:
            _v, u = K.num_info(r.get(c))
            if u:
                counts[u] = counts.get(u, 0) + 1
        if counts:
            out[c] = counts
    return out


def _ok(rows, source, kind, input_dir, extra, case, failed=None, notation=None):
    columns = list(rows[0].keys()) if rows else []
    full = os.path.join(input_dir, source) if source and not source.startswith("case.json") else None
    prov = {
        "kind": kind,
        "source": source,
        "data_file": extra.get("data_file"),
        "sha256": sha256_file(full) if full and os.path.isfile(full) else "",
        "bytes": (os.path.getsize(full) if full and os.path.isfile(full) else None),
        "observed_rows": len(rows),
        "columns": columns,
        "dataset_family": None,
        "dataset_title": None,
        "dataset_version": None,
        "declared_rows": None,
        "row_count_match": None,
        "attribution": None,
        "units": None,
        "variant": None,
        "encoding": ((notation or {}).get("encoding") or {}).get("encoding"),
        "encoding_reason": ((notation or {}).get("encoding") or {}).get("reason"),
        "notation": (notation or {}).get("notation") if notation else
                    (extra.get("trace") or {}).get("notation"),
        "header_source": (notation or {}).get("header_source") if notation else None,
        "notation_note": ((notation or {}).get("notation") or {}).get("reason") if notation else None,
        "units_from_column_names": (notation or {}).get("units_from_names") or None,
        "units_from_values": _value_units(rows, columns) if rows else None,
        "value_level_verification": "not_performed",
        "value_level_note": ("**没有**做逐值比对：本包不含任何公开数据集的真值副本，"
                             "不声称数值与原件逐值一致；已核对的只是结构层（列名/行数）"),
        "trace": extra.get("trace"),
        "identification": None,
    }
    if rows:
        matches = identify_family(columns)
        top = matches[0] if matches else None
        prov["identification"] = [{"family": m["family"], "score": m["score"],
                                   "threshold": FAMILY_THRESHOLD} for m in matches[:3]]
        if top and top["score"] >= FAMILY_THRESHOLD:
            fam_units = (top["spec"].get("units") or {})
            prov.update(describe_family(rows, columns, top))
            if not prov.get("units") and prov.get("units_from_column_names"):
                # 列名带量纲后缀（length/width → cm）而目录的通用 units 表没覆盖时，
                # 用列名后缀兜底，并如实标明这个单位的**来源是列名**不是目录字段说明。
                units = dict(prov["units_from_column_names"])
                prov["units"] = units
                prov["units_note"] = ("单位由**列名后缀**（length/width）推断得到，"
                                      "不是数据集字段说明逐列声明的；已如实标注来源")
                prov["units_source"] = "column_name_suffix"
            elif prov.get("units"):
                prov["units_source"] = "dataset_field_documentation"
        else:
            prov["attribution"] = "input 提供的材料（未识别为已登记的公开数据集）"
    dq = scan_placeholder(rows, columns) if rows else None
    out = {"status": "ok" if rows else "failed", "rows": rows, "source": source,
           "kind": kind, "provenance": prov, "data_quality": dq}
    if notation:
        flat = dict(notation)
        flat.update(notation.get("notation") or {})       # 把判定结论摊到顶层，便于下游读
        flat.pop("rows", None)
        out["notation_detail"] = flat
    if failed:
        out["failed"] = failed
    return out
    if rows:
        matches = identify_family(columns)
        top = matches[0] if matches else None
        prov["identification"] = [{"family": m["family"], "score": m["score"],
                                   "threshold": FAMILY_THRESHOLD} for m in matches[:3]]
        if top and top["score"] >= FAMILY_THRESHOLD:
            prov.update(describe_family(rows, columns, top))
        else:
            prov["attribution"] = "input 提供的材料（未识别为已登记的公开数据集）"
    dq = scan_placeholder(rows, columns) if rows else None
    out = {"status": "ok" if rows else "failed", "rows": rows, "source": source,
           "kind": kind, "provenance": prov, "data_quality": dq}
    if failed:
        out["failed"] = failed
    return out


def unit_evidence(provenance):
    """给合同里的「单位」类字段用：有登记就报登记值，没有就明确写未声明。

    注意：没有量纲时仍返回结构化记录（units=None + unit_status=not_declared + reason），
    这样合同字段能给出**真实内容**而不是空 missing；本包不会猜测或编造单位。
    若值本身带单位后缀（如 '12 mg'），如实报 declared_in_values，并保留每列计数。
    """
    prov = provenance or {}
    if prov.get("units"):
        return {"units": prov["units"], "unit_status": "declared",
                "note": prov.get("units_note"),
                "source": prov.get("dataset_title")}
    vunits = prov.get("units_from_values") or {}
    if vunits:
        simple = {}
        for col, counts in vunits.items():
            if len(counts) == 1:
                simple[col] = next(iter(counts))
        if simple:
            return {"units": simple, "unit_status": "declared_in_values",
                    "values_units": vunits,
                    "note": "单位取自值内后缀（如 '12 mg'），不是数据集字段说明；清洗表保留原始字符串",
                    "source": "value_suffix"}
        return {"units": None, "unit_status": "mixed_in_values",
                "values_units": vunits,
                "reason": "同一列值内出现多个不同单位，未擅自归一；详见 values_units",
                "source": "value_suffix"}
    return {"units": None, "unit_status": "not_declared",
            "reason": prov.get("units_note") or "来源未声明量纲，且输入数据内没有单位信息",
            "source": prov.get("dataset_title")}


def environment_record(scripts_dir: str) -> dict:
    import platform
    import sys
    rec = {"python": sys.version.split()[0], "python_implementation": platform.python_implementation(),
           "platform": platform.platform(), "sqlite3": sqlite3.sqlite_version}
    try:
        import numpy
        rec["numpy"] = numpy.__version__
    except Exception:                                             # noqa: BLE001
        rec["numpy"] = None
    rec["scripts"] = []
    for name in ("statkit.py", "datasource.py", "contract.py", "figures.py",
                 "stats_prep.py", "stats_assemble.py"):
        p = os.path.join(scripts_dir, name)
        if os.path.isfile(p):
            rec["scripts"].append({"file": name, "sha256": sha256_file(p),
                                   "bytes": os.path.getsize(p)})
    return rec


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)
