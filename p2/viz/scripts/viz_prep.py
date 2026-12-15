#!/usr/bin/env python3
"""viz_prep.py —— 第 1 步：读材料、给数据做剖面、按规则提议图型与初稿 spec。

用法：
    python scripts/viz_prep.py --input /input --out /app/work
    python scripts/viz_prep.py --case /input/case.json --out /app/work

产出（全部确定性脚本，不需要模型参与）：
    work/plan.json   材料清单 / 数据剖面 / 单位证据 / 质量体检 / 图型提议 / 提议 spec
    work/data.json   逐行数据（供后续元素级复算，与输入源无关）
    work/issues.md   人读清单

设计立场：**提议不是结论**。proposed_spec 里每个字段都标了来源（auto / task / case），
Agent 可以整份覆盖成 work/spec.json；哪来的一律留在 spec_provenance 里。
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import viz_kit as K  # noqa: E402

RULES_PATH = os.path.join(HERE, "chart_rules.json")
UNIT_PATH = os.path.join(HERE, "unit-scope.json")

TASK_CANDIDATES = ["task.md", "task.txt", "requirement.md", "requirements.md",
                   "instructions.md", "TASK.md"]
DATA_EXT = (".csv", ".tsv", ".txt", ".data", ".json", ".db", ".sqlite", ".sqlite3")


# ------------------------------------------------------------------ 找材料
def locate_case(in_dir, case_path):
    if case_path and os.path.exists(case_path):
        return case_path, "arg"
    for name in ("case.json", "input.json", "task.json"):
        p = os.path.join(in_dir or "", name)
        if os.path.exists(p):
            return p, "convention"
    return None, "missing"


def locate_task(in_dir):
    seen = []
    for d in [in_dir, os.path.join(in_dir or "", "materials")]:
        for name in TASK_CANDIDATES:
            p = os.path.join(d or "", name)
            seen.append(p)
            if os.path.exists(p):
                return p, seen
    return None, seen


def _walk_data_files(in_dir):
    out = []
    seen = []
    for d in [in_dir, os.path.join(in_dir or "", "materials"),
              os.path.join(in_dir or "", "data")]:
        if not d or not os.path.isdir(d):
            continue
        seen.append(d)
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if os.path.isfile(p) and name.lower().endswith(DATA_EXT):
                if name.lower() in TASK_CANDIDATES or name.lower() in (
                        "case.json", "input.json", "task.json"):
                    continue
                out.append(p)
    return out, seen


# ------------------------------------------------------------------ 表格解析
def _to_number(cell):
    if cell is None:
        return None
    if isinstance(cell, (int, float)) and not isinstance(cell, bool):
        return float(cell)
    s = str(cell).strip()
    if s == "" or s.lower() in ("na", "n/a", "nan", "null", "none", "-", "?"):
        return None
    s2 = s.replace("%", "").replace(",", "") if re.match(r"^-?[\d,]+(\.\d+)?%?$", s) else s
    try:
        return float(s2)
    except Exception:
        return None


def _looks_numeric(cell):
    return _to_number(cell) is not None


def parse_delimited(text):
    """分隔符嗅探 + 表头判定（按整列类型一致性，不靠猜）。"""
    head = [ln for ln in text.splitlines() if ln.strip()][:5]
    if not head:
        return None
    best = None
    for d, name in ((None, "whitespace"), (",", "comma"), (";", "semicolon"),
                    ("\t", "tab"), ("|", "pipe")):
        rows = list(csv.reader(io.StringIO(text), delimiter=(d or " ")))
        rows = [r for r in rows if any(c.strip() for c in r)]
        if not rows:
            continue
        width = max(set(len(r) for r in rows), key=[len(r) for r in rows].count)
        ragged = sum(1 for r in rows if len(r) != width)
        # 平手时取**更宽**的解析：整行被当成一列是最典型的错解析（本包真踩过：
        # 含逗号的 CSV 被判成 whitespace 单列，5 个数值列被压成一列文本）
        score = (ragged, -width, -len(rows))
        if best is None or score < best[0]:
            best = (score, name, rows)
    if best is None:
        return None
    delimiter, rows = best[1], best[2]
    width = max(set(len(r) for r in rows), key=[len(r) for r in rows].count)
    rows = [r for r in rows if len(r) == width]
    if not rows:
        return None
    first_numeric = sum(1 for c in rows[0] if _looks_numeric(c))
    header = not (width and first_numeric == width)
    if header:
        cols = [c.strip() or f"column_{i + 1}" for i, c in enumerate(rows[0])]
        body = rows[1:]
    else:
        cols = [f"column_{i + 1}" for i in range(width)]
        body = rows
    return {"columns": cols, "rows": body, "notation": {
        "delimiter": delimiter, "header_present": header,
        "header_source": ("首行即表头" if header else "首行是数值格 → 判定无表头，按位置命名"),
        "width": width, "ragged_rows_dropped": None}}

def parse_json_rows(obj):
    """case.json 内嵌数据：对象数组 / 数组的数组 / {列:[...]}。"""
    if isinstance(obj, dict):
        for key in ("rows", "data", "records", "items", "table", "values"):
            if isinstance(obj.get(key), list):
                return parse_json_rows(obj[key])
        lists = {k: v for k, v in obj.items() if isinstance(v, list)}
        if lists and len({len(v) for v in lists.values()}) == 1:
            cols = list(lists)
            return {"columns": cols,
                    "rows": [[lists[c][i] for c in cols] for i in range(len(lists[cols[0]]))],
                    "notation": {"delimiter": "json-columns", "header_present": True,
                                 "header_source": "JSON 的键即列名"}}
        return None
    if isinstance(obj, list):
        if not obj:
            return None
        if all(isinstance(r, dict) for r in obj):
            cols = []
            for r in obj:
                for k in r:
                    if k not in cols:
                        cols.append(k)
            return {"columns": cols, "rows": [[r.get(c) for c in cols] for r in obj],
                    "notation": {"delimiter": "json-objects", "header_present": True,
                                 "header_source": "JSON 对象的键即列名"}}
        if all(isinstance(r, (list, tuple)) for r in obj):
            width = max(len(r) for r in obj)
            rows = [list(r) + [None] * (width - len(r)) for r in obj]
            first_numeric = sum(1 for c in rows[0] if _looks_numeric(c))
            header = not (first_numeric == width)
            cols = ([str(c) for c in rows[0]] if header else
                    [f"column_{i + 1}" for i in range(width)])
            return {"columns": cols, "rows": (rows[1:] if header else rows),
                    "notation": {"delimiter": "json-arrays", "header_present": header,
                                 "header_source": "首行是否为数值格"}}
    return None


def parse_sqlite(path):
    import sqlite3
    con = sqlite3.connect(path)
    try:
        cur = con.cursor()
        tabs = [r[0] for r in cur.execute(
            "select name from sqlite_master where type='table'").fetchall()]
        if not tabs:
            return None, {"ok": False, "reason": "no_table"}
        info = []
        for t in tabs:
            try:
                n = cur.execute(f'select count(*) from "{t}"').fetchone()[0]
                cols = cur.execute(f'pragma table_info("{t}")').fetchall()
                info.append({"table": t, "rows": n,
                             "columns": [c[1] for c in cols],
                             "numeric_cols": sum(1 for c in cols
                                                 if str(c[2]).upper() in
                                                 ("INTEGER", "REAL", "FLOAT", "NUMERIC", "DOUBLE"))})
            except Exception as e:  # noqa: BLE001
                info.append({"table": t, "rows": -1, "error": str(e)[:120]})
        cand = [i for i in info if i.get("rows", -1) >= 0 and i.get("numeric_cols", 0) > 0]
        pick = max(cand, key=lambda i: (i["rows"], len(i["columns"]))) if cand else None
        if pick is None:
            cand = [i for i in info if i.get("rows", -1) >= 0]
            pick = max(cand, key=lambda i: i["rows"]) if cand else None
            reason = "退化选择：没有含数值列的表，取行数最多的表"
        else:
            reason = "含数值列的表里取行数最多者（并列取列数最多）"
        if pick is None:
            return None, {"ok": False, "reason": "no_readable_table", "tables": info}
        cur2 = con.execute(f'select * from "{pick["table"]}"')
        cols = [d[0] for d in cur2.description]
        rows = [list(r) for r in cur2.fetchall()]
        return {"columns": cols, "rows": rows,
                "notation": {"delimiter": "sqlite", "header_present": True,
                             "header_source": "SQLite 表列名"}}, {
            "ok": True, "file": os.path.basename(path), "tables": info,
            "table": pick["table"], "selection_reason": reason}
    finally:
        con.close()


def load_data(in_dir, case, case_path):
    """返回 (parsed, source_record)。parsed = {columns, rows, notation}。"""
    src = {"where_we_looked": [], "kind": None}
    # 1) case.json 内嵌
    for key in ("rows", "data", "records", "items", "table", "values", "dataset_rows"):
        if isinstance(case.get(key), (list, dict)):
            parsed = parse_json_rows(case[key])
            if parsed:
                src.update({"kind": "inline:" + key, "path": case_path})
                return parsed, src
    # 2) case.json 指路径
    for key in ("data_file", "csv", "path", "file", "dataset", "data_path",
                "db", "sqlite", "database"):
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            cand = v if os.path.isabs(v) else os.path.join(in_dir or "", v)
            if not os.path.exists(cand):
                cand2 = os.path.join(os.path.dirname(case_path or ""), v)
                cand = cand2 if os.path.exists(cand2) else cand
            src["where_we_looked"].append(cand)
            if os.path.exists(cand):
                parsed, meta = _parse_path(cand)
                if parsed:
                    src.update({"kind": "file", "path": cand, **meta})
                    return parsed, src
    # 3) 目录下扫
    files, dirs = _walk_data_files(in_dir)
    src["where_we_looked"] += files
    src["directories_scanned"] = dirs
    for p in files:
        parsed, meta = _parse_path(p)
        if parsed and len(parsed["rows"]) > 0:
            src.update({"kind": "file", "path": p, **meta})
            return parsed, src
    return None, src


def _parse_path(path):
    ext = os.path.splitext(path)[1].lower()
    meta = {}
    if ext in (".db", ".sqlite", ".sqlite3") or _is_sqlite(path):
        parsed, meta2 = parse_sqlite(path)
        return parsed, {"parser": "sqlite", **meta2}
    raw = K.file_bytes(path) or b""
    text = _decode(raw)
    if ext == ".json":
        obj = K.load_json(path)
        parsed = parse_json_rows(obj)
        return parsed, {"parser": "json", "encoding": text[1]}
    parsed = parse_delimited(text[0])
    if parsed:
        meta = {"parser": "delimiter", "encoding": text[1],
                "raw_sha256": K.sha256_bytes(raw), "declared_but_missing": []}
        if "\ufffd" in text[0]:
            meta["decode_replacement_present"] = True
        return parsed, meta
    return None, {"parser": "none"}


def _is_sqlite(path):
    b = K.file_bytes(path) or b""
    return b[:15] == b"SQLite format 3"


def _decode(raw):
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8", "replace"), "utf-8-sig"
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except Exception:
            continue
    return raw.decode("utf-8", "replace"), "utf-8(replace)"


# ------------------------------------------------------------------ 列剖面
def profile(columns, rows):
    cols = []
    n = len(rows)
    for j, name in enumerate(columns):
        vals = [r[j] if j < len(r) else None for r in rows]
        nums = [v for v in (_to_number(v) for v in vals) if v is not None]
        nonnull = [v for v in vals if str(v).strip() not in ("", "None", "none")]
        uni = []
        seen = set()
        for v in vals:
            k = str(v).strip()
            if k in seen:
                continue
            seen.add(k)
            uni.append(k)
        is_num = len(nums) >= max(1, int(0.8 * len(nonnull))) and len(nonnull) > 0
        d = {
            "name": name,
            "name_norm": re.sub(r"\s+", " ", str(name)).strip(),
            "dtype": "numeric" if is_num else "text",
            "missing": sum(1 for v in vals if str(v).strip() in ("", "None", "none", "nan")),
            "missing_rate": round(sum(1 for v in vals if str(v).strip() in
                                      ("", "None", "none", "nan")) / max(1, n), 4),
            "n_unique": len(uni),
            "unique_sample": uni[:12],
        }
        if is_num:
            nums_sorted = sorted(nums)
            d.update({
                "min": round(nums_sorted[0], 6) if nums else None,
                "max": round(nums_sorted[-1], 6) if nums else None,
                "mean": round(sum(nums) / len(nums), 6) if nums else None,
            })
            if len(nums) > 1:
                m = sum(nums) / len(nums)
                d["sd"] = round((sum((x - m) ** 2 for x in nums) / (len(nums) - 1)) ** 0.5, 6)
        role = "numeric"
        if is_num and d["n_unique"] <= max(2, min(12, n // 4)):
            role = "ordinal"
        if not is_num:
            role = "categorical"
        low = str(name).lower()
        # 只有当**名字像 ID** 或**取值是不重复的紧凑整数序列**时才判 identifier。
        # 文本列即使全不重复也只是"高基数列"（照样能当分类轴），不能因为
        # "每行都不同"就把它当 ID 扔掉 —— 本包踩过：8 组各 1 行的演示表被整表判成 ID。
        # 名字像编号（含 batch/批次：整数批次号是分组编号，不是测量量）→ identifier。
        # 反过来，名字不像编号的小整数列（如 Wine 的 `Class`={1,2,3}）走下面的
        # "逐行唯一"判据，取不到就留在 ordinal —— 否则类别变量会整列消失。
        if re.search(r"\b(id|index|idx|编号|序号|批次|batch|样本号)\b|^id$|_id$", low):
            role = "identifier"
        # 整数并且取值是**从 0/1 开始的稠密连续序列** → 行号/批次号。
        # 注意不能只看"整数且范围不宽"：40–63 这种窄区间整数测量量会被误杀（本包踩过）。
        # ★ 还必须**几乎逐行唯一**：真实数据上踩过 —— Wine 的 `Class` 只有 {1,2,3} 三个值、
        #   刚好满足"1 起、稠密、3 个取值"，于是整列被判成 identifier 从此不出现在任何图里，
        #   而它恰恰是那道题要解释的类别变量。判 ID 的条件是"每行一个不同编号"，
        #   不是"取值是几个小整数"。
        if is_num and nums:
            ints = all(abs(x - round(x)) < 1e-9 for x in nums)
            lo, hi = min(nums), max(nums)
            row_unique = d["n_unique"] >= max(3, int(0.9 * max(1, n)))
            if ints and lo <= 1 and (hi - lo + 1) == d["n_unique"] and row_unique:
                role = "identifier"
        if re.search(r"date|time|year|month|day|日期|时间|年份|月份|天", low) and is_num:
            role = "time"
        d["role"] = role
        # 测量量的"像不像目标列"：有小数的最像测量；名字命中任务文本再加分
        frac = any(abs(x - round(x)) > 1e-9 for x in nums) if nums else False
        d["_y_score"] = (2 if frac else 0) + (0.5 if re.search(r"strength|强度|value|值|"
                                                              r"score|分数", low) else 0)
        cols.append(d)
    return cols


# 中英对照词表：任务文本常是中文，列名常是英文（Iris 的 `petal_length` 对上"花瓣长度"）。
# 只用这份**有限**词表做匹配加分，不做翻译、不猜同义词 —— 匹配不到就不加分。
NAME_ALIASES = {
    "花瓣": ("petal",), "萼片": ("sepal",), "花萼": ("sepal",),
    "长度": ("length", "len"), "宽度": ("width", "wid"),
    "抗压": ("compress", "strength"), "强度": ("strength", "stress"),
    "龄期": ("age",), "年龄": ("age",), "天数": ("day",),
    "温度": ("temp", "temperature"), "湿度": ("humid",),
    "酒精": ("alcohol",), "苹果酸": ("malic",), "灰分": ("ash",),
    "镁": ("magnesium",), "黄酮": ("flavonoid",), "脯氨酸": ("proline",),
    "酚": ("phenol",), "色": ("color", "colour"), "色调": ("hue",),
    "类别": ("class", "category", "label", "species"), "种类": ("class", "species"),
    "产量": ("yield", "output"), "浓度": ("conc", "concentration"),
    "剂量": ("dose",), "时间": ("time",), "压力": ("pressure",),
}


def task_alias_tokens(task_lower):
    """把任务文本里出现的中文指标词翻成列名里常见的英文片段（有限表，不猜）。"""
    out = []
    if not task_lower:
        return out
    for cn, ens in NAME_ALIASES.items():
        if cn in task_lower:
            out.extend(ens)
    return out


def rank_numeric(cols, task_lower, aliases=None):
    """给 y 候选排个序：连续测量量优先，名字出现在任务文本里的再优先。

    ★ 真实数据踩过：任务是中文"花瓣长度的分布"，列名是英文 `petal_length`，
      纯字面匹配一律打 0 分，于是默认选了第一个数值列 `sepal_length` ——
      **图本身没错，但回答的是另一个问题**，自动检查看不出来。这里加一层
      中英对照词表，让"任务里点名的那个量"能被优先选到。
    """
    aliases = aliases if aliases is not None else task_alias_tokens(task_lower)

    def score(c):
        s = c.get("_y_score", 0)
        nm = str(c["name"]).lower()
        if task_lower:
            if nm and nm in task_lower:
                s += 3
            else:
                words = [w for w in re.split(r"[^a-z0-9\u4e00-\u9fff]+", nm) if len(w) >= 3]
                s += 1.5 * sum(1 for w in words if w in task_lower)
                if aliases:
                    s += 2.0 * sum(1 for w in words if any(a in w for a in aliases))
        return -s
    return sorted(cols, key=score)


# ------------------------------------------------------------------ 单位证据
def load_units():
    return K.load_json(UNIT_PATH, {"families": [], "column_name_patterns": []})


def unit_for_column(name, units, family):
    """单位只认三种证据：列名里写着 / 来源登记表里有 / 没有。不猜。"""
    nm = str(name)
    for pat in units.get("column_name_patterns", []):
        m = re.search(pat["regex"], nm)
        if m:
            return {"unit": m.group("unit") if "unit" in (m.groupdict() or {}) else pat.get("unit"),
                    "source": "column_name", "evidence": m.group(0)}
    if family:
        for fam in units.get("families", []):
            if fam.get("name") != family:
                continue
            for key, u in (fam.get("columns") or {}).items():
                if key.lower() in nm.lower():
                    return {"unit": u, "source": "registry",
                            "evidence": f"{fam.get('title')} :: {key}"}
            if fam.get("units_declared") is False:
                return {"unit": None, "source": "registry_says_none",
                        "evidence": f"{fam.get('title')} 未逐列声明量纲"}
    return {"unit": None, "source": "none", "evidence": None}


def detect_family(columns, units):
    names = [str(c).lower() for c in columns]
    joined = " | ".join(names)
    best = None
    for fam in units.get("families", []):
        hits = sum(1 for sig in fam.get("signatures", []) if sig.lower() in joined)
        need = fam.get("min_signatures", 2)
        if hits >= need and (best is None or hits > best[1]):
            best = (fam, hits)
    return best[0] if best else None


# ------------------------------------------------------------------ 目标推断
# 每个目标命中的**专指权重**：同一条文本里"相关"比"关系"更专指，
# "趋势/随…变化"比"比较"更专指。权重只影响并列时的取舍，不做同义词扩展。
GOAL_WEIGHT = {
    "trend": 1.6,
    "correlation": 2.0,
    "composition": 1.4,
    "distribution": 1.4,
    "compare": 1.2,
    "relationship": 1.0,
}

GOAL_PATTERNS = [
    ("trend", r"趋势|随.{0,6}变化|时间序列|trend|over time|versus time"),
    ("correlation", r"相关|关联|热图|热力图|correlat|heatmap"),
    ("composition", r"构成|占比|比例|份额|composition|proportion|share"),
    ("distribution", r"分布|箱线|箱型|直方|密度|distribution|histogram|box ?plot|violin"),
    ("compare", r"对比|比较|差异|组间|compare|comparison|difference|across"),
    ("relationship", r"关系|散点|回归|relationship|scatter|regression"),
]


def _is_monotone(rows, col_idx):
    """该列的数值是否**严格单调**（单调增或单调减）—— 用于从数据形状辨认趋势线。

    ★ 按**列下标**取，不按列名取。本包的 `rows` 是 `list[list[str]]`
      （原始单元格），不是 `list[dict]` —— 按名字取会静默拿到 `None` 或抛错，
      盲验实测就是这个：救轴判据明明写了却从不生效。
    缺失值/非数值一律让判定失败（返回 False）—— 宁可不动，也不要在有洞的轴上画折线。
    """
    vals = []
    for r in rows:
        try:
            v = r[col_idx] if not isinstance(r, dict) else list(r.values())[col_idx]
        except Exception:
            return False
        try:
            vals.append(float(v))
        except Exception:
            return False
    if len(vals) < 6:
        return False
    inc = all(vals[i] < vals[i + 1] for i in range(len(vals) - 1))
    dec = all(vals[i] > vals[i + 1] for i in range(len(vals) - 1))
    return bool(inc or dec)


def infer_goal(task_text, case):
    for key in ("goal", "analysis_goal", "question_type"):
        if isinstance(case.get(key), str) and case[key].strip():
            return case[key].strip(), "case", []
    hits = []
    low = (task_text or "").lower()
    for goal, pat in GOAL_PATTERNS:
        for m in re.finditer(pat, low):
            hits.append({"goal": goal, "match": m.group(0)})
    # 按**专指程度加权**再比较命中数：真实数据踩过 —— 任务是「分析 13 个化学成分之间的
    # 相关关系，以及它们与类别的**关系**」，"关系"命中 2 次、"相关"命中 1 次，
    # 纯计数把目标判成 relationship，于是输出了两列散点、13 个列里 2 个上场；
    # 而"相关关系"本来就是一个词。"相关/关联"比"关系"更专指，加权后就对了。
    if hits:
        score = {}
        for h in hits:
            score[h["goal"]] = score.get(h["goal"], 0.0) + GOAL_WEIGHT.get(h["goal"], 1.0)
        order = [g for g, _ in GOAL_PATTERNS]
        goal = max(score, key=lambda g: (score[g], -order.index(g)))
        return goal, "task.md", hits[:12]
    return "unspecified", "none", []


# ------------------------------------------------------------------ 图型规则
def load_rules():
    return K.load_json(RULES_PATH, {"charts": {}, "avoid": [], "priority": {}})


def rule_matches(rule, roles):
    for k in ("x_role", "y_role", "group_role"):
        want = rule.get(k)
        if want is None:
            continue
        if isinstance(want, str):
            want = [want]
        got = roles.get(k.replace("_role", ""))
        if got not in want:
            return False
    return True


def propose_chart(goal, role_map, n_rows, n_cat, rules, n_numeric=None):
    """role_map 里放的是**角色**（x/y/group 各自是 categorical/numeric/time/…），不是列名。"""
    cands = []
    for name, spec in (rules.get("charts") or {}).items():
        goals = spec.get("goals") or []
        if goal not in goals and "any" not in goals:
            continue
        if not rule_matches(spec, role_map):
            continue
        if spec.get("requires_numeric_columns") is not None and \
                (n_numeric or 0) < spec["requires_numeric_columns"]:
            continue
        if spec.get("requires_numeric_columns_at_most") is not None and \
                (n_numeric or 0) > spec["requires_numeric_columns_at_most"]:
            continue
        score = int(spec.get("priority", 0))
        if spec.get("prefer_when_category_count_lte") is not None and \
                n_cat is not None and n_cat <= spec["prefer_when_category_count_lte"]:
            score += 5
        if spec.get("prefer_when_rows_lte") is not None and n_rows <= spec["prefer_when_rows_lte"]:
            score += 3
        cands.append({"chart": name, "score": score, "why": spec.get("why", ""),
                      "score_breakdown": {"priority": int(spec.get("priority", 0))}})
    cands.sort(key=lambda c: (-c["score"], c["chart"]))
    if not cands:
        return None, [], []
    chosen = cands[0]
    alts = []
    for other in cands[1:4]:
        alts.append({"chart": other["chart"], "why_not":
                     f"分数 {other['score']} < {chosen['score']}（{other.get('why', '')[:60]}）"})
    forbidden = []
    for av in rules.get("avoid", []):
        # 只有**明确写了角色条件**的 avoid 条目才用角色去匹配；
        # 否则只看目标——不然一条没有角色条件的禁令会变成"永远禁这个图型"。
        has_roles = any(r in av for r in ("x_role", "y_role", "group_role"))
        hit = (goal in (av.get("goals") or [])) or (has_roles and rule_matches(av, role_map))
        if not hit:
            continue
        if n_cat is not None and av.get("when_category_count_gt") is not None \
                and n_cat <= av["when_category_count_gt"]:
            continue
        if av["chart"] == chosen["chart"]:
            continue
        forbidden.append({"chart": av["chart"], "because": av.get("because", ""),
                          "trigger": ("goal" if goal in (av.get("goals") or [])
                                      else "roles")})
    return chosen, alts, forbidden


def build_spec(goal, roles, role_map, cols, units_info, proposal, task_text, family):
    chart = proposal["chart"]
    xcol = roles.get("x")
    ycol = roles.get("y")
    gcol = roles.get("group")
    def unit_of(c):
        return (units_info.get(c) or {}).get("unit")

    def with_unit(text, unit):
        """单位只加一次：列名里已经带括号单位就不再叠。"""
        if not text or not unit:
            return text
        if unit in str(text):
            return str(text)
        return f"{text} ({unit})"
    xlab = with_unit(xcol, unit_of(xcol)) if xcol else None
    ylab = None
    agg = "mean"
    if chart in ("box", "violin"):
        ylab = with_unit(ycol, unit_of(ycol))
    elif chart == "hist":
        ylab = "Count"
    elif chart == "heatmap":
        xlab = None
        ylab = None
    elif chart == "scatter":
        ylab = with_unit(ycol, unit_of(ycol))
    elif ycol:
        ylab = with_unit(f"Mean {ycol}", unit_of(ycol))
    spec = {
        "chart": {
            "type": chart,
            "reason": proposal.get("why", ""),
            "reason_source": "rule:" + chart,
            "rejected": proposal.get("rejected", []),
        },
        "encoding": {
            "x": {"column": xcol, "level_order": None, "bin": None},
            "y": {"column": ycol, "aggregate": agg if chart not in ("box", "violin", "hist", "heatmap", "scatter") else "raw"},
            "group": {"column": gcol} if gcol else None,
            "errorbar": {"kind": "sd"} if chart in ("bar",) else {"kind": "none"},
            "scale_x": "linear",
            "scale_y": "linear",
            "sort": "none",
            "dropped_rows": {"policy": "complete_case", "count": None},
        },
        "labels": {
            "xlabel": xlab,
            "ylabel": ylab,
            "title": None,
            "caption": None,
            "unit_x": unit_of(xcol) if xcol else None,
            "unit_y": unit_of(ycol) if ycol else None,
            "unit_declared_absent": (unit_of(ycol) is None),
        },
        "annotation": {"significance": [], "note": None},
        "export": {"formats": ["svg", "pdf", "png"], "png_dpi": 300,
                   "width_in": 3.4, "height_in": 2.6, "min_font_pt": 6.0,
                   "file_stem": "figure"},
        "style": {"palette": "cvd_gray_verified", "grid": "y", "spines": "left-bottom"},
    }
    if chart == "scatter":
        spec["encoding"]["y"]["aggregate"] = "raw"
    if chart == "bar":
        if role_map.get("x") == "numeric":
            spec["encoding"]["x"]["bin"] = {"method": "equal_width", "bins": 8}
            spec["chart"]["bin_note"] = "连续 x 先按等宽分箱（8 箱）再画柱，图注写明箱宽"
        spec["encoding"]["y"]["aggregate"] = "mean"
    if chart == "hist":
        spec["encoding"]["y"] = None
        spec["encoding"]["x"]["bin"] = {"method": "auto", "bins": 20}
        spec["encoding"]["errorbar"] = {"kind": "none"}
    if chart == "heatmap":
        spec["encoding"]["method"] = "pearson"
        # 列数上限提到 14：真实数据（Wine 13 个数值列）上，旧的 8 列上限会**静默丢掉 5 列**，
        # 而图注还写着"色块为两两相关系数"，读者会当成整表矩阵。上限本身可以有，
        # 但被丢掉的列现在会进 `heatmap_coverage` 与图注（render 侧负责说清楚）。
        _hm = [c["name"] for c in cols
               if c["dtype"] == "numeric" and c["role"] != "identifier"]
        spec["encoding"]["columns"] = _hm[:14]
        spec["encoding"]["columns_total"] = len(_hm)
        spec["encoding"]["x"] = None
        spec["encoding"]["y"] = None
        spec["encoding"]["errorbar"] = {"kind": "none"}
    return spec


# ------------------------------------------------------------------ 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", default="/app/work")
    args = ap.parse_args()

    case_path, case_how = locate_case(args.input, args.case)
    case = K.load_json(case_path, None) if case_path else None
    if not isinstance(case, dict):
        case = {}
    task_path, task_seen = locate_task(args.input)
    task_text = None
    if task_path:
        raw = K.file_bytes(task_path) or b""
        task_text = _decode(raw)[0]
    notes = []

    parsed, src = load_data(args.input, case, case_path)
    if not parsed or not parsed.get("rows"):
        K.fail_out("no_data", f"看过：{src.get('where_we_looked')}", case_id=case.get("case_id"),
                   directories_scanned=src.get("directories_scanned"))
    columns, rows = parsed["columns"], parsed["rows"]
    cols = profile(columns, rows)
    units = load_units()
    family = detect_family(columns, units)
    # 来源族只是**列名层面的线索**：行数对不上就不许借它的量纲登记表，
    # 否则会凭空给一个不相干的表贴上 UCI 的单位（本包真踩过这个坑）。
    family_name = family and family.get("name")
    family_confirmed = bool(family and family.get("declared_rows") == len(rows))
    units_info = {}
    for c in cols:
        units_info[c["name"]] = unit_for_column(
            c["name"], units, family_name if family_confirmed else None)
        if family and not family_confirmed:
            got = units_info[c["name"]]
            if got.get("source") == "none":
                got["family_not_used"] = (
                    f"列名与 {family_name} 相符但行数 {len(rows)} ≠ 发布行数 "
                    f"{family.get('declared_rows')}，因此不采用该族的量纲登记")
    declared_units = {k: v["unit"] for k, v in units_info.items() if v["unit"]}
    _axis_notes = []

    # 角色：排除 identifier / 常数列 / 缺失率 > 0.5 的列
    usable = [c for c in cols if c["role"] != "identifier"
              and c["missing_rate"] <= 0.5 and c["n_unique"] > 1]
    # ★ `identifier` 只该是**"这张表的主键"**这一种解释，不该顺手丢掉一根测量轴。
    #   判据（名字像 ID 除外）：数值且唯一 + 严格单调 —— 那它更像**自变量/时间轴/序号轴**。
    #   盲验实测：干净的趋势数据 `t`(0..29) 被判 identifier → 整列消失 →
    #   另一列 `v` 成了 x、`y=None` → `no_chart_rule` 拒答、**零产物**。
    #   注意：这**不改变**任何列的 `role` 字段（对外仍如实写 identifier），
    #   只在"能不能拿来画图"这一层放行 —— 报告里也照实说明。
    axis_ok = []
    for ci, c in enumerate(cols):
        if c["role"] != "identifier":
            continue
        if not (c["dtype"] == "numeric" and c["n_unique"] == len(rows)
                and c["missing_rate"] <= 0.5):
            continue
        named_like_axis = bool(re.search(
            r"date|time|year|month|day|日期|时间|年份|月份|天|"
            r"step|iter|序号|轮次|批次", str(c["name"]).lower()))
        if named_like_axis or _is_monotone(rows, ci):
            axis_ok.append(c)
            c["usable_as_axis"] = True
    for c in axis_ok:
        _axis_notes.append({"column": c["name"], "role_declared": "identifier",
                            "usable_as_axis": True,
                            "why": ("名字/取值都像 ID，但取值**唯一且严格单调** —— "
                                    "更可能是序号轴/时间轴，因此允许当 x 轴使用。"
                                    "列的 `role` 仍如实记为 identifier。")})
        usable.append(c)
    task_lower = (task_text or "").lower()
    num = rank_numeric([c for c in usable if c["dtype"] == "numeric"], task_lower)
    cats = [c for c in usable if c["role"] in ("categorical", "ordinal")]
    if not num:
        # 没有可用数值列 → 如实拒答，并说清每列为什么不可用（不硬凑一张图）
        why = [{"column": c["name"], "dtype": c["dtype"], "role": c["role"],
                "missing_rate": c["missing_rate"], "n_unique": c["n_unique"],
                "reason": ("判为标识列" if c["role"] == "identifier" else
                           "缺失率 > 50%" if c["missing_rate"] > 0.5 else
                           "只有单一取值" if c["n_unique"] <= 1 else
                           "非数值且不能当测量轴")} for c in cols]
        K.fail_out("no_numeric_column",
                   "没有任何可用作测量轴的数值列；各列状态见 columns_state",
                   case_id=case.get("case_id"), columns_state=why,
                   encoding_faults_reported=bool(src.get("decode_replacement_present")))
    roles = {"x": None, "y": None, "group": None}
    goal, goal_src, goal_hits = infer_goal(task_text, case)
    chart_hint = case.get("chart") or case.get("chart_type")
    if isinstance(chart_hint, str) and chart_hint:
        goal = goal if goal != "unspecified" else "unspecified"
    x_hint = case.get("x_key") or case.get("x_column")
    y_hint = case.get("y_key") or case.get("y_column")
    g_hint = case.get("group_key") or case.get("group_column")
    names = [c["name"] for c in cols]
    pick = lambda hint: hint if hint in names else None  # noqa: E731
    if pick(x_hint) or pick(y_hint):
        roles["x"], roles["y"] = pick(x_hint), pick(y_hint)
        roles["group"] = pick(g_hint)
    else:
        other_num = [c["name"] for c in num]
        if goal == "distribution":
            if cats and num:
                roles["x"], roles["y"] = cats[0]["name"], num[0]["name"]
            elif other_num:
                roles["x"] = other_num[0]          # 直方图只需要 x
        elif goal == "compare":
            if cats and num:
                roles["x"], roles["y"] = cats[0]["name"], num[0]["name"]
                if len(cats) > 1 and 2 <= cats[1]["n_unique"] <= 8:
                    roles["group"] = cats[1]["name"]
            elif len(other_num) >= 2:
                roles["x"], roles["y"] = other_num[0], other_num[1]   # 连续 x → 先分箱
        elif goal == "trend":
            times = [c["name"] for c in usable if c["role"] == "time"] or other_num[:1]
            roles["x"] = times[0] if times else None
            rest = [n for n in other_num if n != roles["x"]]
            roles["y"] = rest[0] if rest else None
            if cats and cats[0]["n_unique"] <= 6:
                roles["group"] = cats[0]["name"]
        elif goal in ("correlation", "relationship"):
            if len(other_num) >= 2:
                roles["x"], roles["y"] = other_num[0], other_num[1]
        else:  # unspecified：有分类就按"分类间比较"，没有就按"单变量分布"
            if cats and num:
                roles["x"], roles["y"] = cats[0]["name"], num[0]["name"]
            elif len(other_num) >= 2:
                roles["x"], roles["y"] = other_num[0], other_num[1]
            else:
                roles["x"] = other_num[0] if other_num else None

    # 被救回来的轴列（原判 identifier、实为序号/时间轴）**优先当 x**：
    #   它在数据里的角色就是"自变量/顺序"，而 `rank_numeric` 会按"像不像测量量"
    #   把它排到最后，于是 x/y 会对调成"用测量量当 x、用序号当 y"。
    #   盲验实测就是这个：救回 `t` 之后 roles 成了 {'x':'v','y':'t'}，仍然拒答。
    _axis_names = [c["name"] for c in axis_ok]
    if (not chart_hint and _axis_names
            and roles["x"] not in _axis_names and roles["y"] in _axis_names):
        roles["x"], roles["y"] = roles["y"], roles["x"]

    by_name = {c["name"]: c for c in cols}

    # ★ 两列都是**数值**、且 x 单调递增/唯一，那它实质上是一条**趋势线**。
    #   `goal` 来自 task 文本，纯英文任务（"analyze the data"）不含任何
    #   `trend/分布/对比` 词 → `unspecified` → x 落在数值列上。
    #   旧行为：落到"相关性/散点"（甚至因为另一列没被选上而 `no_chart_rule` 直接拒答）。
    #   盲验实测：一份干净的时间趋势数据（t, v，30 行）走完整链 → blocked、零产物。
    #   这不是"猜图型"，是**从数据形状读出它本来是什么**。
    proposed_trend_by_shape = False
    _names = [c["name"] for c in cols]
    if (roles["x"] and roles["y"] and not roles["group"]
            and goal in ("unspecified", "compare", "correlation", "relationship")
            and not chart_hint):
        xn = by_name.get(roles["x"]) or {}
        if (xn.get("dtype") == "numeric" and xn.get("n_unique") == len(rows)
                and len(rows) >= 6 and _is_monotone(rows, _names.index(roles["x"]))):
            goal = "trend"
            if goal_src == "none":
                goal_src = "data_shape"
            proposed_trend_by_shape = True
    # ★ `role_map` 交给 `propose_chart` 的是**能不能当这个角色用**，
    #   不是"声明上它是什么"。被救回来的轴列声明仍是 identifier，
    #   但它实际就是 x 轴（序号/时间）；照抄声明会让规则库认不出趋势/散点，
    #   于是继续 `no_chart_rule` 拒答。对外报告里两边都写：
    #   `role`（声明，如实）+ `usable_as_axis`（可用性）。
    role_map = {}
    for k, v in roles.items():
        if not v:
            role_map[k] = None
            continue
        cc = by_name.get(v) or {}
        role_map[k] = "time" if cc.get("usable_as_axis") else cc.get("role")
        # ★ 只有 2–3 个取值的小整数列是**编码**，不是连续量：Wine 的 `Class` = {1,2,3}
        #   被判成 ordinal 后，规则库据此提议了"折线"（line 的 x_role 含 ordinal），
        #   于是 3 个葡萄酒类别被连成一条"趋势线" —— 那是不存在的相邻关系。
        #   取值太少的有序列，在**选图型**时按 categorical 对待（声明不动）。
        if k == "x" and role_map[k] == "ordinal" and \
                (cc.get("n_unique") or 0) < 4:
            role_map[k] = "categorical"
    n_cat = None
    if roles["x"] and by_name[roles["x"]]["role"] in ("categorical", "ordinal"):
        n_cat = by_name[roles["x"]]["n_unique"]
    if chart_hint in (None, ""):
        chosen, alts, forbidden = propose_chart(goal, role_map, len(rows), n_cat,
                                                load_rules(), n_numeric=len(num))
        if chosen is None:
            K.fail_out("no_chart_rule", f"goal={goal} roles={roles}",
                       case_id=case.get("case_id"))
    else:
        chosen = {"chart": chart_hint, "why": "case.json 指定图型", "score": 0}
        alts, forbidden = [], []

    proposal = {"chart": chosen["chart"], "goal": goal, "why": chosen.get("why", ""),
                "rejected": alts, "forbidden": forbidden, "goal_source": goal_src}
    spec = build_spec(goal, roles, role_map, cols, units_info, proposal, task_text,
                      family and family.get("name"))

    # 质量体检
    issues = []
    for c in cols:
        if c["missing"]:
            issues.append({"kind": "missing", "column": c["name"],
                           "count": c["missing"], "note": "按 complete_case 处理，行数变化要写进图注"})
        if c["dtype"] == "text" and c["n_unique"] > 12:
            issues.append({"kind": "too_many_categories", "column": c["name"],
                           "count": c["n_unique"], "note": "类别 > 12，直接画会让轴上文字互相压"})
        if c["dtype"] == "numeric" and c["n_unique"] == 1:
            issues.append({"kind": "constant_column", "column": c["name"],
                           "note": "常数列，画出来是一条线，不要当 y"})
    if len(rows) < 5:
        issues.append({"kind": "tiny_sample", "rows": len(rows),
                       "note": "样本量 < 5，误差线与分布图不可靠，必须在图注写明 n"})
    dup = 0
    seen = set()
    for r in rows:
        k = tuple(str(v) for v in r)
        if k in seen:
            dup += 1
        else:
            seen.add(k)
    if dup:
        issues.append({"kind": "duplicate_rows", "count": dup,
                       "note": "重复记录不自动删；若要删必须声明并在图注写出去重后的 n"})
    if src.get("decode_replacement_present"):
        issues.append({"kind": "encoding_fault", "note": "文本里有 U+FFFD，字符信息已丢，不能声称修复"})

    # 落盘
    os.makedirs(args.out, exist_ok=True)
    n_rows = len(rows)
    plan = {
        "schema": "viz-plan/v1",
        "generated_at": K.now_iso(),
        "environment": K.probe_deps(),
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "case_path": case_path, "case_located_by": case_how,
        "task": {
            "found": bool(task_path), "path": task_path, "looked_for": task_seen,
            "sha256": K.sha256_file(task_path) if task_path else None,
            "chars": len(task_text or ""),
            "excerpt": (task_text or "")[:1200],
            "goal": goal, "goal_source": goal_src, "goal_signals": goal_hits,
        },
        "data": {"source": src, "notation": parsed.get("notation"),
                 "n_rows": n_rows, "n_cols": len(columns), "columns": cols,
                 "column_names": columns, "preview": rows[:5]},
        "units": {"declared": bool(declared_units), "per_column": declared_units,
                  "evidence": units_info, "family": family_name,
                  "family_units_used": bool(family_confirmed),
                  "family_note": (None if not family else
                                  ("列名与 %s 相符且行数一致，采用该族量纲登记"
                                   % family_name if family_confirmed else
                                   "列名与 %s 相符但**行数 %d ≠ 发布行数 %s**，"
                                   "不采用该族量纲登记（不借来源信息）"
                                   % (family_name, len(rows), family.get("declared_rows")))),
                  "scope_note": ("来源对部分列声明了量纲" if declared_units else
                                 "来源未声明任何量纲 —— 图上不许凭空标物理单位")},
        "provenance": {
            "dataset_family": family and family.get("name"),
            "dataset_title": family and family.get("title"),
            "attribution": family and family.get("attribution"),
            "declared_rows": family and family.get("declared_rows"),
            "observed_rows": n_rows,
            "row_count_match": (None if not family else
                                family.get("declared_rows") == n_rows),
            "value_level_verification": "not_performed",
        },
        "quality": {"issues": issues, "duplicate_rows": dup,
                    "missing_total": sum(c["missing"] for c in cols),
                    "usable_columns": [c["name"] for c in usable]},
        "roles": roles,
        "chart_proposal": proposal,
        "proposed_spec": spec,
        "output_contract": case.get("output_contract") or case.get("contract") or {},
        "forbidden_claims": [
            "未在真实文件里测量过的导出规格，不许写成已验证",
            "来源没有声明单位，不许在轴上写物理单位",
            "没有做过的统计检验，不许画显著性星号",
        ],
        "notes": notes,
    }
    K.dump_json(os.path.join(args.out, "plan.json"), plan)
    K.dump_json(os.path.join(args.out, "data.json"), {
        "schema": "viz-data/v1", "columns": columns,
        "rows": [[(v if isinstance(v, (int, float, str)) or v is None else str(v))
                  for v in r] for r in rows],
        "n_rows": n_rows, "source": {k: src.get(k) for k in ("kind", "path", "parser")},
    })
    md = ["# 材料与数据剖面", "",
          f"- case.json：`{case_path}`（{case_how}）" if case_path else "- case.json：**没有**",
          f"- task.md：`{task_path}`" if task_path else
          f"- task.md：**没有找到**，找过：{', '.join(task_seen[:6])}",
          f"- 数据：{src.get('kind')} ← {src.get('path') or '（内嵌）'}",
          f"- 规模：{n_rows} 行 × {len(columns)} 列；来源族：{family and family.get('name')}",
          f"- 目标：`{goal}`（来源：{goal_src}）→ 提议图型 `{chosen['chart']}`",
          "", "## 列", "",
          "| 列 | 类型 | 角色 | 缺失 | 唯一值 | 单位证据 |", "|---|---|---|---|---|---|"]
    for c in cols:
        u = units_info.get(c["name"], {})
        md.append(f"| {c['name']} | {c['dtype']} | {c['role']} | {c['missing']} | "
                  f"{c['n_unique']} | {u.get('unit') or '—'}（{u.get('source')}） |")
    md += ["", "## 问题清单", ""]
    if not issues:
        md.append("（无）")
    for i in issues:
        md.append(f"- `{i['kind']}` {i.get('column', '')} {i.get('count', '')}：{i['note']}")
    K.dump_text(os.path.join(args.out, "issues.md"), "\n".join(md))
    K.emit({"status": "ok", "rows": n_rows, "cols": len(columns),
            "goal": goal, "chart": chosen["chart"], "task_found": bool(task_path),
            "data_kind": src.get("kind")})
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
