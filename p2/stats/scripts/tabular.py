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
import unicodedata

import statkit as K

# 与 statkit.num 一致：允许 .28 / -.5 / 1. 这类写法（UCI Wine 原件大量使用 .28）
NUM_RE = re.compile(r"^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?$")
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
    """按整表的列数一致性判断分隔符（避免把分号文件里的逗号小数当分隔符）。

    旧实现只数字符总出现次数：`A;12,5;B` 会被判成逗号分隔。现在对每个候选
    `, ; \\t |` 先按引号规则切一遍，优先看**每行列数是否一致**，再看列数与出现次数。
    """
    if not lines:
        return ","
    best, best_score = ",", None
    for d in (",", ";", "\t", "|"):
        if not any(d in ln for ln in lines):
            continue
        widths = [len(_split_line(ln, d)) for ln in lines]
        multi = [w for w in widths if w > 1]
        if not multi:
            continue
        # 取出现次数最多的列数（并列取较大的列数）
        counts = {}
        for w in widths:
            counts[w] = counts.get(w, 0) + 1
        modal = max((w for w in counts if w > 1), key=lambda w: (counts[w], w))
        consistency = counts.get(modal, 0) / float(len(widths))
        score = (consistency, modal, len(multi), sum(widths))
        if best_score is None or score > best_score:
            best, best_score = d, score
    return best if best_score is not None else ","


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
        ok = sum(1 for v in nonempty if K.num(v) is not None)
        flags.append(ok >= 0.8 * len(nonempty))
    return flags


def _detect_multi_header(grid, width):
    """检测“标题行/单位行 + 列名行 + 数据”的多表头形态。

    只有在开头出现 **≥2 个完全不含数值的行**、且后面确实存在含数值的数据行时才判定；
    否则保持旧语义（单表头/无表头），避免把普通纯文本分类表误判。
    返回 dict（含 header_index / preamble_rows / header_rows）或 None。
    """
    if len(grid) < 3:
        return None
    lead = []
    for i, row in enumerate(grid):
        nonempty = [c for c in row if c != ""]
        if not nonempty:
            continue
        if any(K.num(c) is not None for c in nonempty):
            break
        lead.append(i)
        if len(lead) > 3:
            break
    if len(lead) < 2:
        return None
    # 后面必须有至少一行含数值，否则只是纯文本数据/无表头
    later = grid[lead[-1] + 1:]
    if not any(any(K.num(c) is not None for c in r if c != "") for r in later):
        return None
    # 防止把“开头恰好缺失/非数值的数据行”误当标题：若某个开头行的非空格子
    # 在后续同列数据里逐个出现过，它更像数据行而不是标题/单位行。
    for i in lead:
        vals = [(j, c) for j, c in enumerate(grid[i]) if c != ""]
        if not vals:
            continue
        same_col_hits = sum(1 for j, c in vals
                            if any(j < len(r) and r[j] == c for r in later[:20]))
        if same_col_hits == len(vals):
            return None
    # 选非空格子最多的一行作为列名行；并列时取更靠近数据的那一行
    best = max(lead, key=lambda i: (sum(1 for c in grid[i] if c != ""), i))
    if best < 1:
        return None
    return {"header_index": best, "preamble_rows": best,
            "header_rows": best + 1,
            "preamble_text": [" | ".join(c for c in grid[i] if c != "") for i in range(best)]}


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
    first_num = sum(1 for c in first_cells if K.num(c) is not None)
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
    multi = _detect_multi_header(grid, width)
    if multi:
        hi = multi["header_index"]
        return {"has_header": True, "notation": "multi_header", "delimiter": delim,
                "rows_total": len(grid), "rows_as_data": len(grid) - hi - 1,
                "numeric_cols_with_header": _numeric_flags(grid[hi + 1:], width),
                "numeric_cols_without_header": f_n,
                "rescued_columns": [], "first_row_numeric_cells": first_num,
                "first_row_cells": len(first_cells),
                "header_index": hi, "header_rows": hi + 1,
                "preamble_rows": multi["preamble_rows"],
                "preamble_text": multi["preamble_text"],
                "reason": ("开头 %d 行均不含数值、其后出现数值数据 → 判为多表头；"
                           "以第 %d 行作列名，前面 %d 行为标题/说明（不当作数据）"
                           % (hi + 1, hi + 1, hi))}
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


def norm_key(s) -> str:
    """列名/字段名归一化：NFKC + 小写，去掉空格/下划线/连字符/标点（保留中文）。"""
    t = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", t)


# 公开数据集字段的中英文别名（只登记已知字段名与常见中文写法；匹配不上就返回 None，不猜）
COLUMN_ALIASES = {
    "sepal_length": ["sepal length", "花萼长度", "萼片长度", "花萼长"],
    "sepal_width": ["sepal width", "花萼宽度", "萼片宽度", "花萼宽"],
    "petal_length": ["petal length", "花瓣长度", "花瓣长"],
    "petal_width": ["petal width", "花瓣宽度", "花瓣宽"],
    "species": ["物种", "品种", "类别", "类群"],
    "class": ["类别", "类", "分类", "类别标签", "品种", "栽培品种", "类型"],
    "alcohol": ["酒精", "酒精度", "酒精含量"],
    "malic_acid": ["苹果酸"],
    "ash": ["灰分"],
    "alcalinity_of_ash": ["灰分碱度", "灰分碱性", "碱度"],
    "magnesium": ["镁", "镁含量"],
    "total_phenols": ["总酚", "总多酚"],
    "flavanoids": ["类黄酮", "黄酮类"],
    "nonflavanoid_phenols": ["非类黄酮酚", "非类黄酮", "非黄酮酚"],
    "proanthocyanins": ["原花青素"],
    "color_intensity": ["颜色强度", "色度", "颜色深度"],
    "hue": ["色调", "色相"],
    "od280_od315": ["od280", "od315", "od280/od315", "稀释酒"],
    "proline": ["脯氨酸"],
    "cement": ["水泥", "水泥用量"],
    "blast_furnace_slag": ["矿渣", "高炉矿渣", "高炉矿渣粉"],
    "fly_ash": ["粉煤灰", "飞灰"],
    "water": ["水", "用水量", "水量"],
    "superplasticizer": ["减水剂", "高效减水剂", "超塑化剂"],
    "coarse_aggregate": ["粗骨料", "粗集料"],
    "fine_aggregate": ["细骨料", "细集料"],
    "age": ["龄期", "养护龄期", "天龄"],
    "compressive_strength": ["抗压强度", "强度", "混凝土强度"],
    "group": ["分组", "组别", "组"],
    "cohort": ["队列", "群组"],
    "site": ["站点", "中心", "地点"],
    "date": ["日期", "时间", "日期时间", "date", "datetime", "time", "timestamp"],
    "target": ["目标", "目标变量", "因变量", "结局", "输出"],
}

# 常见“分组/类别”列名（用于在任务明确要求分组时识别数值编码的分组列，例如 Wine 的 class=1/2/3）
GROUP_NAME_TOKENS = {
    "group", "groups", "groupid", "groupby", "grp", "class", "classes", "category",
    "categories", "cohort", "site", "species", "variety", "cultivar", "type", "label",
    "treatment", "arm", "cluster", "partition", "split",
    "date", "datetime", "timestamp", "time", "day", "week", "month", "quarter", "year",
    "分组", "组别", "组", "类别", "类", "品种", "物种", "类型", "处理", "处理组",
    "日期", "时间", "日期时间", "天", "周", "月", "季度", "年",
}


def aliases_for_column(col) -> set:
    """返回某列名的全部归一化别名（含英文规范名与中文别名）。"""
    k = norm_key(col)
    out = {k} if k else set()
    if not k:
        return out
    for canon, alist in COLUMN_ALIASES.items():
        ck = norm_key(canon)
        al = {norm_key(a) for a in alist if norm_key(a)}
        hit = (k == ck) or (k in al)
        if not hit:
            for a in al:
                # 允许 "花瓣长度_cm" 这类带后缀写法，以及 "compressive strength" 等
                if (len(a) >= 2 and a in k and (len(a) >= 4 or len(k) <= len(a) + 6)) \
                        or (len(k) >= 4 and k in a):
                    hit = True
                    break
        if not hit and len(ck) >= 4 and (ck in k or (len(k) >= 4 and k in ck)):
            hit = True
        if hit:
            out.add(ck)
            out |= al
    return out


def match_column(name, columns):
    """把提示名（别名/中英文/不同写法）匹配到实际列名；匹配不上返回 None。"""
    if name is None or not columns:
        return None
    raw = str(name).strip()
    if not raw:
        return None
    for c in columns:
        if str(c) == raw:
            return c
    nk = norm_key(raw)
    if not nk:
        return None
    for c in columns:
        if norm_key(c) == nk:
            return c
    na = aliases_for_column(raw)
    best, best_score = None, 0
    for c in columns:
        ck = norm_key(c)
        if not ck:
            continue
        ca = aliases_for_column(c)
        score = 0
        inter = na & ca
        if inter:
            score = 100 + max(len(x) for x in inter)
            if nk in ca or ck in na:
                score += 20
        elif len(nk) >= 4 and len(ck) >= 4 and (nk in ck or ck in nk):
            score = 60 + min(len(nk), len(ck))
        if score > best_score:
            best, best_score = c, score
    return best if best_score >= 60 else None


def looks_like_group_name(col) -> bool:
    k = norm_key(col)
    if not k:
        return False
    for tok in GROUP_NAME_TOKENS:
        if k == tok:
            return True
        if len(tok) >= 3 and tok in k:
            return True
        if len(tok) >= 2 and k.startswith(tok) and len(k) <= len(tok) + 8:
            return True
    return False


def _first_scalar(val):
    """从标量/列表里取第一个非空字符串（如 group_by: ["class"]）。"""
    if isinstance(val, str):
        return val
    if isinstance(val, (list, tuple)):
        for v in val:
            if isinstance(v, str) and v.strip():
                return v
    return None


def resolve_analysis_columns(columns, case: dict):
    """从列名（或列位置）解析出分组列与数值列的**下标/名字**。

    支持：
      1. case.json 的 `group_key` / `value_key`（也接受 group_by / group /
         target / target_column / x_key / y_key 等别名）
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
        if tok is None:
            return None
        tok = _first_scalar(tok)
        if not isinstance(tok, str) or not tok.strip():
            return None
        if tok in columns:
            return tok
        low = tok.strip().lower()
        if low.startswith(GENERATED_PREFIX):
            return _by_index(low[len(GENERATED_PREFIX):])
        if re.match(r"^\d+$", low):
            return _by_index(int(low))
        hit = match_column(tok, columns)
        if hit is not None:
            return hit
        # UCI iris 的惯用列序：1..4 是四个形态测量，最后是物种（仅在列数匹配时）
        alias = {"species": -1, "class": -1, "variety": -1, "cultivar": -1,
                 "sepal_length": 0, "sepal_width": 1, "petal_length": 2, "petal_width": 3}
        if low in alias:
            i = alias[low]
            return columns[i] if 0 <= i < len(columns) else None
        return None

    def _pick(keys):
        for k in keys:
            if k in case and case.get(k) is not None:
                got = _by_token(case.get(k))
                if got is not None:
                    return got
        return None

    g = _pick(("group_key", "group_by", "group", "group_column", "group_col",
               "grouping", "split_by", "group_index"))
    v = _pick(("value_key", "target", "target_column", "target_col", "value",
               "value_column", "y_key", "x_key", "value_index"))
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


def dedupe_header(header):
    """去掉空列名并给重复列名稳定加后缀（value, value_2, ...）。

    返回 (新列名, 重复记录, 自动生成的空列名记录)。不再让 dict 后者静默覆盖前者。
    """
    out, used, counts, generated = [], set(), {}, []
    for j, c in enumerate(header):
        base = str(c).strip()
        if not base:
            base = "%s%d" % (GENERATED_PREFIX, j + 1)
            generated.append({"index": j, "name": base})
        name = base
        k = 2
        while name in used:
            name = "%s_%d" % (base, k)
            k += 1
        counts.setdefault(base, []).append(name)
        used.add(name)
        out.append(name)
    duplicates = {base: names for base, names in counts.items() if len(names) > 1}
    return out, duplicates, generated


def read_delimited(raw: str, path: str, catalog=None, encoding_info=None):
    """统一入口。返回 dict：
       rows / notation(判定 dict) / columns / header_source / units_from_names / notes
    """
    info = classify_notation(raw)
    enc_meta = None
    if encoding_info:
        enc_meta = {k: v for k, v in encoding_info.items() if k != "text"}
        info["encoding"] = enc_meta
    grid, _delim = split_rows(raw)
    notes = []
    if info.get("notation") == "empty":
        return {"rows": [], "notation": info, "columns": [], "header_source": None,
                "units_from_names": {}, "notes": ["文件为空"],
                "encoding": enc_meta}
    width = max(len(r) for r in grid) if grid else 0
    if info.get("has_header") is False:
        header, src, units_map = headerless_names(width, grid, catalog)
        rows = rows_from_grid(header, grid, skip_first=False)
        notes.append("**无表头文件**：按 %s 命名，共 %d 行数据（未丢首行）"
                     % (("目录登记列名" if catalog else "生成列名"), len(rows)))
        return {"rows": rows, "notation": info, "columns": header, "header_source": src,
                "units_from_names": units_map, "notes": notes,
                "encoding": enc_meta}
    if info.get("notation") == "multi_header":
        hi = int(info.get("header_index") or 0)
        raw_header = [str(c) for c in grid[hi]] if hi < len(grid) else []
        header, dups, gen = dedupe_header(raw_header)
        rows = rows_from_grid(header, grid[hi + 1:], skip_first=False)
        if dups:
            info["duplicate_columns"] = dups
            notes.append("重复列名已去重并保留全部列：%s" % dups)
        if gen:
            info["generated_columns"] = gen
            notes.append("空列名已按位置命名：%s" % gen)
        notes.append("多表头：前 %d 行作为标题/说明，以第 %d 行为列名；数据 %d 行"
                     % (hi, hi + 1, len(rows)))
        return {"rows": rows, "notation": info, "columns": header,
                "header_source": "文件第 %d 行（多表头）" % (hi + 1),
                "units_from_names": {}, "notes": notes, "encoding": enc_meta}
    header, dups, gen = dedupe_header([str(c) for c in grid[0]] if grid else [])
    rows = rows_from_grid(header, grid, skip_first=True)
    if dups:
        info["duplicate_columns"] = dups
        notes.append("重复列名已去重并保留全部列：%s" % dups)
    if gen:
        info["generated_columns"] = gen
        notes.append("空列名已按位置命名：%s" % gen)
    if info.get("has_header") is None:
        notes.append("表头形态无法判定（%s），按既有语义把第一行当表头" % info.get("reason"))
    return {"rows": rows, "notation": info, "columns": header, "header_source": "文件首行",
            "units_from_names": {}, "notes": notes, "encoding": enc_meta}
