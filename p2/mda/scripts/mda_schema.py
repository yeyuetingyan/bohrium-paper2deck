"""mda_schema -- 导入与字段对齐层。

职责（题面「数据导入与字段对齐」方向）：
1. 字段名规范化：原始表头 -> 稳定 slug + 从表头里抠出单位。
2. 别名/同义词归一：同一含义在不同来源里叫 strength / compressive_strength /
   抗压强度 / target，映射到同一语义键，并记录匹配方法与置信度。
3. 目标列与分组列的推断：给出候选与依据，不静默挑一个。
4. 跨表对齐：候选主键、行数、可连接性检查。
5. 字段字典（field dictionary）生成，供 references/field_dictionary.md 与
   result.json 的 field_dictionary 字段共用。

所有函数不修改输入，只返回带证据的结构。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- #
# 单位
# --------------------------------------------------------------------------- #
# 表头里出现的单位写法 -> 规范单位
UNIT_PATTERNS = [
    (re.compile(r"mpa|megapascal", re.I), "MPa"),
    (re.compile(r"kg\s*(?:in|per|/)\s*(?:a\s*)?m\s*\^?\s*3|kg/m3|kg/m\^3", re.I), "kg/m^3"),
    (re.compile(r"\((?:day|days|d)\)|（天）", re.I), "day"),
    (re.compile(r"%"), "percent"),
    (re.compile(r"°c|℃|degc", re.I), "degC"),
    (re.compile(r"\bmm\b", re.I), "mm"),
    (re.compile(r"\bcm\b", re.I), "cm"),
    (re.compile(r"\bkg\b", re.I), "kg"),
    (re.compile(r"\bg\b"), "g"),
    (re.compile(r"\bml\b", re.I), "mL"),
    (re.compile(r"\bl\b"), "L"),
]

# 允许的单位换算（只在 case 明确要求目标单位时才应用，绝不静默换算）
UNIT_CONVERSIONS = {
    ("kg", "g"): 1000.0,
    ("g", "kg"): 0.001,
    ("MPa", "kPa"): 1000.0,
    ("kPa", "MPa"): 0.001,
    ("cm", "mm"): 10.0,
    ("mm", "cm"): 0.1,
    ("L", "mL"): 1000.0,
    ("percent", "fraction"): 0.01,
}


def extract_unit(raw_name: str) -> Optional[str]:
    for pat, unit in UNIT_PATTERNS:
        if pat.search(raw_name or ""):
            return unit
    return None


# --------------------------------------------------------------------------- #
# 名称规范化
# --------------------------------------------------------------------------- #
_NON_SLUG = re.compile(r"[^0-9a-zA-Z\u4e00-\u9fff]+")
_PAREN = re.compile(r"\([^)]*\)|（[^）]*）")


def normalize_key(name: str) -> str:
    """用于比较的键：小写、去括号内容、去标点、下划线归一。"""
    s = (name or "").strip().lower()
    s = _PAREN.sub(" ", s)
    s = _NON_SLUG.sub("_", s).strip("_")
    return s


def canonical_name(raw_name: str) -> Tuple[str, Optional[str]]:
    """原始表头 -> (字段 slug, 单位)。幂等：对已规范化名字再调用不改变结果。"""
    raw = (raw_name or "").strip().strip('"').strip("'")
    unit = extract_unit(raw)
    # 去掉括号里的单位与 "component N" 噪音，但保留有意义的括号内容
    s = _PAREN.sub(" ", raw)
    s = re.sub(r"\bcomponent\s*\d+\b", " ", s, flags=re.I)
    s = re.sub(r"\bkg\s*in\s*a\s*m\^?3\s*mixture\b", " ", s, flags=re.I)
    s = re.sub(r"\bper\b", " ", s, flags=re.I)
    s = _NON_SLUG.sub("_", s).strip("_").lower()
    if not s:
        s = "col"
    # 常见后缀噪音
    for junk in ("_in_a_m_3_mixture", "_mixture", "_megapascals", "_day"):
        if s.endswith(junk):
            s = s[: -len(junk)]
    if not s:
        s = "col"
    return s, unit


# --------------------------------------------------------------------------- #
# 语义同义词
# --------------------------------------------------------------------------- #
# 语义键 -> 归一化别名集合（比较前先 normalize_key）
SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "target": ("target", "label", "y", "response", "outcome", "结果", "目标", "标签"),
    "compressive_strength": (
        "compressive_strength", "concrete_compressive_strength", "strength",
        "concrete_strength", "抗压强度", "强度",
    ),
    "cement": ("cement", "水泥"),
    "slag": ("blast_furnace_slag", "slag", "矿渣", "高炉矿渣"),
    "fly_ash": ("fly_ash", "flyash", "粉煤灰"),
    "water": ("water", "水"),
    "superplasticizer": ("superplasticizer", "super_plasticizer", "减水剂"),
    "coarse_aggregate": ("coarse_aggregate", "粗骨料"),
    "fine_aggregate": ("fine_aggregate", "细骨料"),
    "age": ("age", "龄期", "养护龄期"),
    "species": ("species", "class", "variety", "品种", "类别", "种"),
    "cultivar_class": ("class", "class_label", "wine_class", "cultivar", "酒类"),
    "sepal_length": ("sepal_length", "sepal_length_cm", "花萼长度"),
    "sepal_width": ("sepal_width", "sepal_width_cm", "花萼宽度"),
    "petal_length": ("petal_length", "petal_length_cm", "花瓣长度"),
    "petal_width": ("petal_width", "petal_width_cm", "花瓣宽度"),
    "alcohol": ("alcohol", "乙醇", "酒精度"),
    "malic_acid": ("malic_acid", "苹果酸"),
    "ash": ("ash", "灰分"),
    "alcalinity_of_ash": ("alcalinity_of_ash", "alcalinity", "灰分碱度"),
    "magnesium": ("magnesium", "镁"),
    "total_phenols": ("total_phenols", "phenols", "总酚"),
    "flavanoids": ("flavanoids", "黄酮类"),
    "nonflavanoid_phenols": ("nonflavanoid_phenols", "非黄酮类酚"),
    "proanthocyanins": ("proanthocyanins", "原花青素"),
    "color_intensity": ("color_intensity", "色泽强度"),
    "hue": ("hue", "od280_od315", "色调"),
    "od280_od315": ("od280_od315_of_diluted_wines", "od280_od315", "稀释酒吸光度"),
    "proline": ("proline", "脯氨酸"),
    "sample_id": ("sample_id", "id", "no", "index", "序号", "样本编号"),
}

_ALIAS_TO_SEMANTIC: Dict[str, str] = {}
for _sem, _aliases in SYNONYMS.items():
    for _a in _aliases:
        _ALIAS_TO_SEMANTIC.setdefault(_a, _sem)
    _ALIAS_TO_SEMANTIC.setdefault(_sem, _sem)


def semantic_key(name: str) -> Optional[str]:
    """把字段名映射到语义键；映射不上返回 None（表示"未识别字段"，如实登记）。"""
    key = normalize_key(name)
    if key in _ALIAS_TO_SEMANTIC:
        return _ALIAS_TO_SEMANTIC[key]
    # 结尾匹配：xxx_compressive_strength
    for alias, sem in _ALIAS_TO_SEMANTIC.items():
        if len(alias) >= 4 and (key.endswith("_" + alias) or key.startswith(alias + "_")):
            return sem
    return None


def alias_candidates(name: str) -> List[str]:
    sem = semantic_key(name)
    if sem is None:
        return []
    return list(SYNONYMS.get(sem, ()))


# --------------------------------------------------------------------------- #
# 目标列 / 分组列推断
# --------------------------------------------------------------------------- #
TARGET_HINTS = ("target", "label", "y", "response", "outcome", "结果", "目标",
                "strength", "强度", "class")
NON_TARGET_HINTS = ("id", "index", "no", "序号", "key")


def _hint_hit(name_low: str, hint: str) -> bool:
    """关键词命中：短词（≤2 字符，如 y / no / id）要求整词或下划线后缀，
    避免 "intensity" 里的 y 或 "nonflavanoid" 里的 no 误命中。"""
    if len(hint) <= 2:
        return (name_low == hint or name_low.endswith("_" + hint)
                or name_low.startswith(hint + "_") or f"_{hint}_" in name_low)
    return hint in name_low


def focus_columns(task_text: str, table) -> List[str]:
    """从 task.md 正文里识别"题目点名要分析的列"，按出现顺序返回。

    这是本包的"任务边界对齐"能力：案例的任务说明里常直接点名变量
    （例如"比较 alcohol 与 flavanoids 的组间差异"），
    把这句话里的列名挖出来，比按"最后一列"猜目标列更贴近真实意图。
    """
    if not task_text:
        return []
    low = task_text.lower()
    hits = []
    for c in table.columns:
        for cand in (c.name, (c.raw_name or "").lower()):
            cand_l = (cand or "").lower().strip()
            if not cand_l:
                continue
            if re.search(r"[\u4e00-\u9fff]", cand_l):
                # 中文列名常用 2 字（长度/分组/质量）；直接子串命中即可
                if len(cand_l) < 2:
                    continue
                pos = low.find(cand_l)
                if pos >= 0:
                    hits.append((pos, c.name))
                    break
            else:
                if len(cand_l) < 3:
                    continue
                pat = r"(?<![a-z0-9_])" + re.escape(cand_l) + r"(?![a-z0-9_])"
                m = re.search(pat, low)
                if m:
                    hits.append((m.start(), c.name))
                    break
    hits.sort()
    return [n for _, n in hits]


def rank_target_candidates(columns: Sequence[Any],
                           declared: Optional[Sequence[str]] = None) -> List[dict]:
    """给每一列一个"可能作为分析目标"的分数与理由（不选，只排序）。"""
    declared_set = set(declared or [])
    out = []
    for idx, col in enumerate(columns):
        name = getattr(col, "name", str(col))
        kind = getattr(col, "kind", "text")
        score = 0.0
        why: List[str] = []
        low = name.lower()
        if name in declared_set:
            score += 60
            why.append("case 显式声明")
        if any(_hint_hit(low, h) for h in TARGET_HINTS) and \
                not any(_hint_hit(low, n) for n in NON_TARGET_HINTS):
            score += 25
            why.append("字段名含目标类关键词")
        if any(_hint_hit(low, n) for n in NON_TARGET_HINTS):
            score -= 40
            why.append("疑似标识列")
        if kind == "numeric":
            score += 8
            why.append("数值型")
        if getattr(col, "n_distinct", 0) and getattr(col, "n_total", 1):
            if getattr(col, "n_distinct", 0) <= 2:
                score -= 6
                why.append("取值过少，更像类别标签")
        score += idx * 0.05  # 数据表习惯：目标列常在右侧
        out.append({"column": name, "score": round(score, 3), "reasons": why,
                    "kind": kind})
    out.sort(key=lambda d: (-d["score"], d["column"]))
    return out


def rank_group_candidates(columns: Sequence[Any],
                          declared: Optional[Sequence[str]] = None) -> List[dict]:
    declared_set = set(declared or [])
    out = []
    for col in columns:
        name = getattr(col, "name", str(col))
        kind = getattr(col, "kind", "text")
        nd = getattr(col, "n_distinct", 0)
        score = 0.0
        why: List[str] = []
        if name in declared_set:
            score += 60
            why.append("case 显式声明")
        if kind == "text":
            score += 20
            why.append("类别型")
        if 2 <= nd <= 12:
            score += 12
            why.append(f"{nd} 个水平，适合分组")
        elif nd > 12:
            score -= 15
            why.append(f"{nd} 个水平，分组过碎")
        if nd <= 1:
            score -= 30
            why.append("只有一个水平，无法分组")
        if any(n in name.lower() for n in NON_TARGET_HINTS):
            score -= 25
            why.append("疑似标识列")
        out.append({"column": name, "score": round(score, 3), "reasons": why,
                    "kind": kind, "n_levels": nd})
    out.sort(key=lambda d: (-d["score"], d["column"]))
    return out


# --------------------------------------------------------------------------- #
# 跨表对齐
# --------------------------------------------------------------------------- #
def reconcile_tables(tables: Sequence[Any]) -> dict:
    """多表/多来源的字段对齐证据。

    - 同名规范化字段：直接对齐，方法 exact
    - 语义键相同的不同名：别名对齐，方法 synonym
    - 只在单表出现的字段：登记为局部字段
    - 候选主键：跨表都出现且近唯一
    """
    if not tables:
        return {"tables": [], "aligned_fields": [], "local_only": [],
                "candidate_joins": [], "notes": ["没有可对齐的表"]}

    per_table: Dict[str, List[Any]] = {t.name: list(t.columns) for t in tables}
    all_names: Dict[str, List[str]] = {}
    for tname, cols in per_table.items():
        for c in cols:
            all_names.setdefault(c.name, []).append(tname)

    aligned = []
    for name, owners in sorted(all_names.items()):
        if len(owners) > 1:
            aligned.append({
                "field": name,
                "tables": owners,
                "method": "exact_normalized_name",
                "confidence": 1.0,
                "semantic_key": semantic_key(name),
            })

    local_only = []
    for tname, cols in per_table.items():
        for c in cols:
            if len(all_names.get(c.name, [])) == 1:
                local_only.append({"field": c.name, "table": tname,
                                   "semantic_key": semantic_key(c.name)})

    # 别名对齐：不同表里语义键相同但名字不同
    by_sem: Dict[str, List[dict]] = {}
    for tname, cols in per_table.items():
        for c in cols:
            sem = semantic_key(c.name)
            if sem:
                by_sem.setdefault(sem, []).append({"table": tname, "field": c.name})
    for sem, hits in sorted(by_sem.items()):
        distinct_fields = {h["field"] for h in hits}
        if len(distinct_fields) > 1:
            aligned.append({
                "field": sorted(distinct_fields)[0],
                "tables": sorted({h["table"] for h in hits}),
                "method": "semantic_alias",
                "confidence": 0.85,
                "semantic_key": sem,
                "variants": sorted(hits, key=lambda h: (h["table"], h["field"])),
            })

    # 候选主键
    joins = []
    for tname, cols in per_table.items():
        for c in cols:
            if c.n_total and c.n_distinct / max(1, c.n_total) > 0.95:
                if any(k in c.name.lower() for k in ("id", "key", "no", "index", "序号")):
                    joins.append({"table": tname, "key": c.name,
                                  "uniqueness": round(c.n_distinct / max(1, c.n_total), 4),
                                  "rows": c.n_total})
    notes = []
    if len(tables) > 1 and not joins:
        notes.append("多表但未找到高唯一性主键；跨表比对只能按语义字段，不能按行连接")
    return {"tables": [t.name for t in tables], "aligned_fields": aligned,
            "local_only": local_only[:200], "candidate_joins": joins, "notes": notes}


# --------------------------------------------------------------------------- #
# 字段字典
# --------------------------------------------------------------------------- #
def build_field_dictionary(table, table_role: str = "primary") -> List[dict]:
    """字段字典：语义、类型、取值范围、来源、缺失、单位、示例。"""
    out = []
    for c in table.columns:
        vals = None
        if c.kind == "numeric":
            dec = [r.get(c.name) for r in table.rows]
            dec = [v for v in dec if isinstance(v, (int, float))]
            if dec:
                vals = {"min": round(min(dec), 6), "max": round(max(dec), 6)}
        out.append({
            "field": c.name,
            "raw_name": c.raw_name,
            "semantic_key": semantic_key(c.name),
            "kind": c.kind,
            "unit": c.unit,
            "derived_type": "float" if c.kind == "numeric" else "string",
            "declared_type": c.declared_type,
            "value_range": vals,
            "n_distinct": c.n_distinct,
            "missing": c.n_missing,
            "missing_rate": round(c.n_missing / c.n_total, 6) if c.n_total else 0.0,
            "coerce_fail": c.n_coerce_fail,
            "examples": c.examples[:3],
            "source": {"table": table.name, "path": table.path,
                       "column_position": table.names().index(c.name),
                       "role": table_role},
        })
    return out


def infer_analysis_plan(table, declared_target: Optional[str] = None,
                        declared_groups: Optional[Sequence[str]] = None) -> dict:
    """推断分析计划：目标列、分组列、候选数值列，并给出依据与置信度。

    绝不静默挑列：所有候选与其理由都进 evidence。
    """
    targets = rank_target_candidates(table.columns, [declared_target] if declared_target else [])
    groups = rank_group_candidates(table.columns, list(declared_groups or []))
    numeric = [c.name for c in table.columns if c.kind == "numeric"]

    chosen_target = None
    method = "none"
    if declared_target and table.column(declared_target):
        chosen_target, method = declared_target, "declared"
    elif targets and targets[0]["score"] >= 8:
        chosen_target, method = targets[0]["column"], "inferred"
    elif numeric:
        chosen_target, method = numeric[-1], "fallback_last_numeric"

    chosen_groups: List[str] = []
    if declared_groups:
        chosen_groups = [g for g in declared_groups if table.column(g)]
    if not chosen_groups:
        for cand in groups:
            if cand["kind"] == "text" and 2 <= cand["n_levels"] <= 12:
                chosen_groups.append(cand["column"])
                break

    confidence = {"declared": 1.0, "inferred": 0.7,
                  "fallback_last_numeric": 0.4, "none": 0.0}[method]
    return {
        "target": chosen_target,
        "target_method": method,
        "target_confidence": confidence,
        "target_candidates": targets[:8],
        "groups": chosen_groups,
        "group_candidates": groups[:8],
        "numeric_columns": numeric,
        "text_columns": [c.name for c in table.columns if c.kind == "text"],
        "notes": ([] if method != "fallback_last_numeric"
                  else ["未识别到明确目标列，退回「最后一个数值列」，该选择不确定性较高"]),
    }
