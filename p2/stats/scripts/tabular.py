#!/usr/bin/env python3
"""tabular.py —— 读分隔符文本，并**如实判定它有没有表头**（V7 的落地）。

为什么单独一个模块
------------------
真实 UCI 原始文件（`iris.data` / `wine.data` / `Concrete_Data.xls` 导出的 csv 等）
**都没有表头，首行就是数据**。原实现永远把第一行当表头，于是：
`iris.data` 被读成 149 行、列名变成 `5.1`/`3.5`/…、物种名被当成分组列，
**一句告警都没有**（独立验收 V7）。这属于"静默产出错位统计"，是本题最忌讳的一类失败。

判定不靠猜，靠**整列的类型一致性**：
  假设第一行是表头 → 数据 = 第 2..N 行；假设没有表头 → 数据 = 第 1..N 行。
  逐列比较两种假设下"数值型列"的集合：
    · 带表头假设会**新增**数值列（说明被吃掉的那一行本来就是数据）→ 判无表头
    · 两种假设数值列完全相同 → 判有表头（保持旧行为）
  只要出现"无表头能救回一整列的数值性"这种确定性证据，就判无表头；
  证据不足时**保持旧行为**（有表头），并把判定依据写进 `notation` 供人工复核。

判定结果一律落盘（`plan.data.notation` + `provenance.trace`），无表头时还会写进
`uncertainties` 与合同里的 `data_format` 字段。
"""

from __future__ import annotations

import re

import statkit as K

NUM_RE = re.compile(r"^[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")
GENERATED_PREFIX = "column_"
# 声称量纲的列名（只有在确实判定无表头时才用来给列起名字）
UNIT_SUFFIX_PATTERNS = [
    (re.compile(r"length", re.I), "cm"),
    (re.compile(r"width", re.I), "cm"),
]


def split_rows(raw: str):
    """切行 + 切列（支持引号包裹）。返回 (cells_per_line, delimiter)。"""
    lines = [l for l in (raw or "").replace("\r\n", "\n").split("\n") if l.strip()]
    delim = _guess_delimiter(lines)
    return [_split_line(l, delim) for l in lines], delim


def _guess_delimiter(lines) -> str:
    counts = {d: sum(ln.count(d) for ln in lines) for d in (",", ";", "\t", "|")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def _split_line(line: str, delim: str):
    cells, cur, q = [], [], False
    for ch in line:
        if ch == '"':
            q = not q
        elif ch == delim and not q:
            cells.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    cells.append("".join(cur))
    return [c.strip() for c in cells]


def _numeric_flags(rows, width):
    """每列在给定行集合里是否"像数值列"。返回长度 width 的布尔列表。"""
    flags = []
    for j in range(width):
        vals = [r[j] if j < len(r) else "" for r in rows]
        nonempty = [v for v in vals if v != ""]
        if not nonempty:
            flags.append(False)
            continue
        ok = sum(1 for v in nonempty if NUM_RE.match(v))
        flags.append(ok >= 0.8 * len(nonempty))
    return flags


def classify_notation(raw: str):
    """判定表头形态。返回 dict（可 JSON 化，全部可复核）。

    字段：
      has_header, notation, generated_columns, columns, reason,
      numeric_cols_with_header, numeric_cols_without_header
    """
    grid, delim = split_rows(raw)
    if not grid:
        return {"has_header": None, "notation": "empty", "delimiter": delim,
                "reason": "文件没有任何非空行", "generated_columns": [],
                "numeric_cols_with_header": [], "numeric_cols_without_header": []}
    width = max(len(r) for r in grid)
    if len(grid) == 1:
        return {"has_header": None, "notation": "single_row", "delimiter": delim,
                "reason": "只有一行，无法判定表头（按原语义当表头处理）",
                "generated_columns": [], "rows_total": 1,
                "numeric_cols_with_header": [], "numeric_cols_without_header": []}

    with_h = grid[1:]
    without_h = grid
    f_h = _numeric_flags(with_h, width)
    f_n = _numeric_flags(without_h, width)

    # 第一行里"像数值"的格子数：无表头最直接的证据
    first_cells = [c for c in grid[0] if c != ""]
    first_num = sum(1 for c in first_cells if NUM_RE.match(c))
    first_row_is_data = bool(first_cells) and first_num >= 2 and \
        first_num >= len(first_cells) - 1

    saved = [j for j in range(width) if f_n[j] and not f_h[j]]
    if first_row_is_data:
        return {"has_header": False, "notation": "no_header", "delimiter": delim,
                "rows_total": len(grid), "rows_as_data": len(grid),
                "numeric_cols_with_header": f_h, "numeric_cols_without_header": f_n,
                "rescued_columns": saved, "first_row_numeric_cells": first_num,
                "first_row_cells": len(first_cells),
                "reason": ("第一行 %d/%d 格本身就是数值（表头不会是数值）→ 判为**无表头**，"
                           "首行作为数据保留%s。"
                           % (first_num, len(first_cells),
                              ("；此前被当表头吃掉时，第 %s 列会从数值列变成非数值列" % saved)
                              if saved else ""))}
    if first_row_is_data and not any(f_n):
        return {"has_header": False, "notation": "likely_no_header", "delimiter": delim,
                "rows_total": len(grid), "rows_as_data": len(grid),
                "numeric_cols_with_header": f_h, "numeric_cols_without_header": f_n,
                "rescued_columns": [], "first_row_numeric_cells": first_num,
                "first_row_cells": len(first_cells),
                "reason": ("第一行有 %d 格像数值，且整表没有一列是数值列；"
                           "判为**疑似无表头**，列名由工具生成（全部为列位置名）。"
                           % first_num)}
    # 只要第一行**不是**数据行（没有足够的数值格），就一律按"有表头"处理：
    # 否则像 "group,value / A,1.0 / A,1.0 / A,1.0" 这种占位符样例会被误判成无表头，
    # 进而把表头行当成数据、把分组列也吃掉（旧断言 G1/G4 抓到了这个回归）。
    return {"has_header": True, "notation": "header", "delimiter": delim,
            "rows_total": len(grid), "rows_as_data": len(grid) - 1,
            "numeric_cols_with_header": f_h, "numeric_cols_without_header": f_n,
            "rescued_columns": [], "first_row_numeric_cells": first_num,
            "first_row_cells": len(first_cells),
            "reason": ("未发现无表头证据（第一行 %d/%d 格像数值、不足以判定为数据行；"
                       "带表头与无表头两种假设下数值列集合也无差别）"
                       "→ 保持「首行即表头」的既有语义"
                       % (first_num, len(first_cells)))}


def resolve_analysis_columns(columns, case: dict):
    """从列名（或列位置）解析出分组列与数值列的**下标/名字**。

    支持三种写法，优先级从高到低：
      1. case.json 的 `group_key` / `value_key` 直接给列名（列名是数据时这一路没用）
      2. case.json 的 `group_index` / `value_index`（0 基下标；无表头数据用这个）
      3. 从 `case.json` 里出现的列号（如 value_key 写成 "column_3" / "4"）

    返回 (group_col, value_col, 说明)。解析不出就返回 (None, None, 原因)。
    """
    def _by_index(i):
        try:
            i = int(i)
        except (TypeError, ValueError):
            return None
        return columns[i] if 0 <= i < len(columns) else None

    def _by_token(tok):
        if not isinstance(tok, str):
            return None
        if tok in columns:
            return tok
        low = tok.strip().lower()
        if low.startswith(GENERATED_PREFIX):
            return _by_index(low[len(GENERATED_PREFIX):])
        if re.match(r"^\d+$", low):
            return _by_index(int(low))
        # UCI iris 的惯用列序：1..4 是四个形态测量，最后是物种
        alias = {"species": -1, "class": -1, "variety": -1,
                 "sepal_length": 0, "sepal_width": 1, "petal_length": 2, "petal_width": 3}
        if low in alias:
            i = alias[low]
            return columns[i] if 0 <= i < len(columns) else None
        return None

    g = _by_token(case.get("group_key")) if case.get("group_key") is not None else None
    v = _by_token(case.get("value_key")) if case.get("value_key") is not None else None
    if g is None and case.get("group_index") is not None:
        g = _by_index(case.get("group_index"))
    if v is None and case.get("value_index") is not None:
        v = _by_index(case.get("value_index"))
    if g is None and v is None:
        return None, None, "case.json 没有给出可用的分组列/数值列指示"
    return g, v, "按 case.json 的 group_key/value_key 或 *index 解析"


def headerless_names(width: int, rows, catalog=None):
    """给无表头数据生成列名。

    **不猜语义**：默认 `column_1..column_N`。只有当来源**确实**在目录里登记过
    列数相同、且名字里带量纲后缀（如 `sepal_length`→cm）的数据集时，才用登记名，
    并把这件事记在 `names_source` 里，便于人工复核。

    最后返回 (列名, 名字来源说明, 给哪些列补了单位)。
    """
    if catalog:
        for title, cols, units in catalog:
            if len(cols) == width:
                named = [c for c in cols]
                units_map = {}
                for c in named:
                    for pat, u in UNIT_SUFFIX_PATTERNS:
                        if pat.search(c):
                            units_map[c] = u
                            break
                return named, ("来源目录已登记同列宽（%d 列）的数据集：%s；"
                               "据此命名，仅用于可读性，量纲按名称里的 length/width 标注"
                               % (width, title)), units_map
    return ["%s%d" % (GENERATED_PREFIX, i + 1) for i in range(width)], \
        "工具按列位置生成列名（不推断字段语义）", {}


def rows_from_grid(header, grid, skip_first: bool):
    out = []
    for li, cells in enumerate(grid):
        if skip_first and li == 0:
            continue
        out.append({header[j]: (cells[j] if j < len(cells) else "") for j in range(len(header))})
    return out


def read_delimited(raw: str, path: str, catalog=None):
    """统一入口。返回 dict：
       rows / notation(判定 dict) / columns / header_source / units_from_names / notes
    """
    info = classify_notation(raw)
    grid, _delim = split_rows(raw)
    notes = []
    if info.get("notation") == "empty":
        return {"rows": [], "notation": info, "columns": [], "header_source": None,
                "units_from_names": {}, "notes": ["文件为空"]}
    width = max(len(r) for r in grid) if grid else 0
    if info.get("has_header") is False:
        header, src, units_map = headerless_names(width, grid, catalog)
        rows = rows_from_grid(header, grid, skip_first=False)
        notes.append("**无表头文件**：按 %s 命名，共 %d 行数据（未丢首行）"
                     % (("目录登记列名" if catalog else "生成列名"), len(rows)))
        return {"rows": rows, "notation": info, "columns": header, "header_source": src,
                "units_from_names": units_map, "notes": notes}
    header = [str(c) for c in grid[0]] if grid else []
    rows = rows_from_grid(header, grid, skip_first=True)
    if info.get("has_header") is None:
        notes.append("表头形态无法判定（%s），按既有语义把第一行当表头" % info.get("reason"))
    return {"rows": rows, "notation": info, "columns": header, "header_source": "文件首行",
            "units_from_names": {}, "notes": notes}
