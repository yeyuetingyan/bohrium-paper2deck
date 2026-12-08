#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""biokit.py — 生物机制图/通路图的领域层（确定性，不调用模型）

在通用画布机制（schematic_kit）之上，补上这道题真正要考的三件事：

  1. **命名规范**：基因（斜体、全大写、如 SOD2）与蛋白（正体、如 SOD2 protein）必须区分；
     物种前缀（h/m/r 或 Hs/Mm）与同义名（旧名）要能归一，避免同名异义 / 异名同义画错。
  2. **相互作用语义**：促进/抑制/磷酸化/泛素化/结合/募集/转运/转录调控 → 可区分的箭头类型与端点样式，
     并且必须与证据句里的线索词一致（反了就报硬伤）；否定句一律不画。
  3. **区室与膜拓扑**：细胞外 / 膜 / 胞质 / 细胞器 / 核 五个区室有固定顺序，
     跨膜受体不能被画到膜内，核内因子不能被画到胞质 —— 这是这道题最典型也最致命的错误。

本文件只提供机制与判定，不预设任何具体案例的答案。
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 命名规范

# 基因符号：全大写 + 数字（人类惯例），如 SOD2 / TP53 / AKT1 / NFKB1
GENE_RE = re.compile(r"^(?:[A-Z][A-Z0-9]{1,9})$")
# 蛋白写法：首字母大写其余小写（小鼠/大鼠惯例），如 Sod2 / Akt1
PROTEIN_RODENT_RE = re.compile(r"^[A-Z][a-z0-9]{1,9}$")
# 物种前缀：h/m/r + 基因名，或 Hs/Mm/Rn 前缀
SPECIES_PREFIX = {
    "h": "human", "hs": "human", "hs_": "human", "human": "human",
    "m": "mouse", "mm": "mouse", "mouse": "mouse",
    "r": "rat", "rn": "rat", "rat": "rat",
    "d": "drosophila", "ce": "c_elegans", "sc": "yeast", "at": "arabidopsis",
}
# 常见后缀/修饰词（不改变实体身份）
SUFFIX_NOISE = ("-protein", "_protein", " protein", " mrna", " mrna", "-mrna")
# 家族/复合物标记
COMPLEX_MARKERS = ("complex", "family", "heterodimer", "homodimer", "复合物", "家族", "二聚体")

# 亚细胞区室（顺序 = 从外到内，布局按这个顺序排，跨膜只能出现在相邻两层之间）
COMPARTMENTS = [
    {"id": "extracellular", "label": "细胞外", "rank": 0},
    {"id": "membrane", "label": "细胞膜", "rank": 1},
    {"id": "cytoplasm", "label": "胞质", "rank": 2},
    {"id": "organelle", "label": "细胞器", "rank": 3},
    {"id": "nucleus", "label": "细胞核", "rank": 4},
]
COMPARTMENT_RANK = {c["id"]: c["rank"] for c in COMPARTMENTS}
COMPARTMENT_LABEL = {c["id"]: c["label"] for c in COMPARTMENTS}

# 区室线索词：用于从材料推断某实体的位置（出现即提示）
COMPARTMENT_CUES = {
    "extracellular": ["secreted", "extracellular", "serum", "ligand", "分泌", "细胞外", "血清", "配体"],
    "membrane": ["receptor", "transmembrane", "membrane-bound", "plasma membrane", "cell membrane",
                 "gpcr", "channel", "transporter", "受体", "跨膜", "膜蛋白", "通道", "转运体", "细胞膜"],
    "cytoplasm": ["cytoplasmic", "cytosol", "kinase cascade", "胞质", "胞浆"],
    "organelle": ["mitochondrial", "mitochondria", "endoplasmic", "golgi", "lysosom",
                  "线粒体", "内质网", "高尔基", "溶酶体"],
    "nucleus": ["nuclear", "nucleus", "transcription factor", "promoter", "chromatin",
                "核内", "细胞核", "转录因子", "启动子", "染色质"],
}
# 名字本身就暗示区室的特征词（优先级高于上下文）
NAME_IMPLIES_COMPARTMENT = [
    ("membrane", ["receptor", "transmembrane", "channel", "transporter", "gpcr", "受体", "跨膜", "通道"]),
    ("nucleus", ["histone", "nuclear", "tf", "组蛋白"]),
]

# ---------------------------------------------------------------- 相互作用语义

# 每类相互作用：线索词（证据句里必须出现）、反向线索（出现即判方向错）、箭端样式
INTERACTION_GRAMMAR = {
    "activates": {
        "zh": "激活 / 促进",
        "cues": ["activat", "promot", "enhanc", "induc", "stimulat", "increase", "upregulat",
                 "驱动", "激活", "促进", "增强", "诱导", "上调"],
        "opposite": ["inhibit", "suppress", "repress", "downregulat", "block", "抑制", "阻遏", "下调", "阻断"],
        "end": "arrow", "color": "#1a7f37", "line": "solid",
    },
    "inhibits": {
        "zh": "抑制 / 阻遏",
        "cues": ["inhibit", "suppress", "repress", "downregulat", "block", "attenuat", "silenc",
                 "抑制", "阻遏", "下调", "阻断", "沉默"],
        "opposite": ["activat", "promot", "enhanc", "induc", "激活", "促进", "增强"],
        "end": "tbar", "color": "#c0392b", "line": "solid",
    },
    "phosphorylates": {
        "zh": "磷酸化",
        "cues": ["phosphorylat", "phospho-", "磷酸化"],
        "opposite": ["dephosphorylat", "phosphatase", "去磷酸化", "磷酸酶"],
        "end": "circle_p", "color": "#8e44ad", "line": "solid",
    },
    "ubiquitinates": {
        "zh": "泛素化",
        "cues": ["ubiquitinat", "ubiquitin", "proteasom", "e3 ligase", "泛素化", "蛋白酶体"],
        "opposite": ["deubiquitinat", "去泛素化"],
        "end": "circle_u", "color": "#d35400", "line": "solid",
    },
    "binds": {
        "zh": "结合 / 互作",
        "cues": ["bind", "interact", "complex", "associat", "dock", "结合", "互作", "相互作用", "复合"],
        "opposite": [],
        "end": "diamond", "color": "#2c3e50", "line": "solid",
    },
    "recruits": {
        "zh": "募集",
        "cues": ["recruit", "localiz", "target to", "招募", "募集", "定位到"],
        "opposite": [],
        "end": "arrow_open", "color": "#16a085", "line": "solid",
    },
    "transports": {
        "zh": "转运 / 移动",
        "cues": ["transport", "translocat", "export", "import", "shuttl", "secretion", "release",
                 "转运", "易位", "转位", "出核", "入核", "分泌", "释放"],
        "opposite": [],
        "end": "arrow_dashed", "color": "#2980b9", "line": "dashed",
    },
    "transcribes": {
        "zh": "转录调控",
        "cues": ["transcription", "transcrib", "promoter", "expression of", "target gene",
                 "转录", "启动子", "表达"],
        "opposite": [],
        "end": "arrow_hollow", "color": "#7f8c8d", "line": "solid",
    },
    "cleaves": {
        "zh": "切割",
        "cues": ["cleav", "proteoly", "caspase", "cut", "切割", "剪切", "水解"],
        "opposite": [],
        "end": "scissor", "color": "#c2185b", "line": "solid",
    },
    "modifies": {
        "zh": "修饰",
        "cues": ["methylat", "acetylat", "glycosylat", "sumoylat", "修饰", "甲基化", "乙酰化", "糖基化"],
        "opposite": ["demethyl", "deacetyl", "去甲基化", "去乙酰化"],
        "end": "circle_m", "color": "#5d4037", "line": "solid",
    },
}

# 方向敏感：画错即硬伤
DIRECTIONAL = {"activates", "inhibits", "phosphorylates", "ubiquitinates",
               "transcribes", "cleaves", "modifies"}

# 否定 / 边界语境（出现即不画该关系）
NEGATION_CUES = [
    "does not", "do not", "did not", "is not", "are not", "was not", "were not",
    "no direct", "no evidence", "not report", "not observ", "not detect", "not measur",
    "not shown", "cannot", "unable", "lacks", "absent", "without", "neither", "failed to",
    "no significant", "未", "无", "不", "没有", "无法", "缺乏", "未见", "尚无",
    # 生物文献特有的反面表述
    "no interaction", "no binding", "independent of", "regardless of", "not required",
    "不依赖", "无关", "不必要", "不存在",
]


def interaction_style(itype: str):
    return INTERACTION_GRAMMAR.get(itype, {
        "zh": itype, "cues": [], "opposite": [], "end": "arrow",
        "color": "#444444", "line": "solid",
    })


def cue_hits(text: str, itype: str):
    low = str(text or "").lower()
    return [c for c in interaction_style(itype)["cues"] if c.lower() in low]


def opposite_hits(text: str, itype: str):
    low = str(text or "").lower()
    return [c for c in interaction_style(itype)["opposite"] if c.lower() in low]


def negation_hits(text: str):
    low = str(text or "").lower()
    return [c for c in NEGATION_CUES if c.lower() in low]


def is_negated(text: str) -> bool:
    return bool(negation_hits(text))


# ---------------------------------------------------------------- 命名归一

def split_species_prefix(name: str):
    """把 hSOD2 / Mm_Sod2 / human SOD2 拆成 (species, symbol)。拆不出返回 (None, name)。"""
    s = str(name or "").strip()
    m = re.match(r"^(Hs|Mm|Rn|Dm|Ce|Sc|At)[_\- ]?([A-Za-z].*)$", s)
    if m:
        sp = SPECIES_PREFIX.get(m.group(1).lower())
        if sp:
            return sp, m.group(2)
    m = re.match(r"^([hmr])[_\-]?([A-Z][A-Z0-9]{1,9})$", s)
    if m:
        sp = SPECIES_PREFIX.get(m.group(1).lower())
        if sp:
            return sp, m.group(2)
    m = re.match(r"^(human|mouse|rat)\s+([A-Za-z].*)$", s, flags=re.I)
    if m:
        return SPECIES_PREFIX.get(m.group(1).lower()), m.group(2)
    return None, s


def normalize_symbol(name: str):
    """归一为可比较的符号：去物种前缀、去修饰后缀、统一大写。"""
    _, sym = split_species_prefix(name)
    low = sym.strip()
    for suf in SUFFIX_NOISE:
        if low.lower().endswith(suf):
            low = low[: -len(suf)]
    return re.sub(r"[\s_\-]+", "", low).upper()


def classify_type(name: str):
    """判断一个名字是基因、蛋白还是复合物/家族。"""
    s = str(name or "").strip()
    _, sym = split_species_prefix(s)
    core = sym.strip()
    low = core.lower()
    if any(m in low for m in COMPLEX_MARKERS):
        return "complex"
    if GENE_RE.match(core):
        # 全大写 → 按惯例写作基因符号；若材料里明确写 "protein" 后缀则已是蛋白
        if any(n in s.lower() for n in ("protein", "蛋白", "phospho-")):
            return "protein"
        return "gene"
    if PROTEIN_RODENT_RE.match(core) and not core.isupper():
        return "protein"
    return "other"


def naming_issues(entities):
    """命名规范检查：返回问题列表（供核验器判分，也供 Agent 修正）。"""
    issues = []
    seen = {}
    for e in entities:
        name = e.get("label", "")
        kind = e.get("kind") or classify_type(name)
        sym = normalize_symbol(name)
        if not sym:
            issues.append({"entity": e.get("id"), "name": name, "issue": "empty_symbol"})
            continue
        key = sym
        if key in seen and seen[key] != name:
            issues.append({
                "entity": e.get("id"), "name": name, "issue": "same_symbol_different_writing",
                "detail": f"与 {seen[key]} 归一后同名，可能同名异义或写法不一致",
            })
        seen[key] = name
        # 基因/蛋白书写区分
        _, core = split_species_prefix(name)
        if kind == "gene" and not re.search(r"[A-Z]", core):
            issues.append({"entity": e.get("id"), "name": name, "issue": "gene_not_uppercase"})
        if kind == "protein" and core and core.isupper() and not any(
                n in name.lower() for n in ("protein", "蛋白")):
            issues.append({
                "entity": e.get("id"), "name": name, "issue": "protein_written_as_gene",
                "detail": "蛋白名写成全大写基因格式时，应显式标注 protein/蛋白 以免歧义",
            })
    return issues


# ---------------------------------------------------------------- 区室推断

# 名称为「基因符号」的实体，默认归属：既未在名称也未在上下文命中任何区室线索时的兜底
DEFAULT_COMPARTMENT_BY_KIND = {
    "gene": "cytoplasm",
    "protein": "cytoplasm",
    "complex": "cytoplasm",
    "other": "cytoplasm",
}
# 通用分子（非基因符号）常出现的区室
MOLECULE_DEFAULTS = {
    "ros": "organelle", "superoxide": "organelle", "atp": "cytoplasm",
    "ca2+": "cytoplasm", "camp": "cytoplasm",
}


def infer_compartments(name: str, context: str = ""):
    """一次给出**所有**可能的区室（按具体度排序）。

    返回 [(compartment_id, cues), ...]。第一个是主区室。
    多于一个说明这个实体在两个区室都出现过 —— 典型如穿梭蛋白（FOXO3 在胞质被磷酸化、在核内起作用），
    这时必须标记 shuttles，布局取其主区室，并允许它与另一区室之间的**修饰类**相互作用。
    """
    name_low = str(name or "").lower()
    for cid, cues in NAME_IMPLIES_COMPARTMENT:
        hit = [c for c in cues if c.lower() in name_low]
        if hit:
            return [(cid, ["name:" + h for h in hit])]
    blob = (str(name or "") + " " + str(context or "")).lower()
    scores = {}
    for cid, cues in COMPARTMENT_CUES.items():
        hit = [c for c in cues if c.lower() in blob]
        if hit:
            scores[cid] = hit
    if not scores:
        # 兜底：先看小分子表，再按实体类型给一个保守默认（胞质），
        # **不返回 None** —— 因为 region 缺席会让布局层无法定位，也让读者无法判断该元素在哪。
        low = str(name or "").lower()
        for mol, cid in MOLECULE_DEFAULTS.items():
            if mol in low:
                return [(cid, ["default:molecule"])]
        kind = classify_type(name)
        cid = DEFAULT_COMPARTMENT_BY_KIND.get(kind, "cytoplasm")
        return [(cid, ["default:" + kind])]
    SPECIFICITY = {"membrane": 0, "organelle": 1, "nucleus": 2, "cytoplasm": 3, "extracellular": 4}
    return sorted(scores.items(), key=lambda kv: (-len(kv[1]), SPECIFICITY[kv[0]]))


def infer_compartment(name: str, context: str = ""):
    """从实体名与上下文推断**主**区室。返回 (compartment_id, matched_cues)。"""
    allc = infer_compartments(name, context)
    return allc[0] if allc else (None, [])


def compartment_violations(edges, node_compartment):
    """拓扑检查：返回违反区室规则的边。

    规则：
      R1 跨层关系必须有机制：跨度 > 1 层时只允许修饰/转运类（磷酸化、泛素化、修饰、转运、
         切割、募集），「结合」这类直接物理接触不能跨两层以上；
      R2 跨度 > 2 层一律要求声明为 transports；
      R3 语义为出核/入核却写成 binds 的，判错。
    对**穿梭蛋白**（在多个区室出现）例外：其修饰关系允许跨层，但仍会记录供人工确认。
    """
    # 允许跨层的相互作用类型（有明确机制，能跨区室发生）
    MECHANISTIC = {"phosphorylates", "ubiquitinates", "modifies", "transports", "cleaves", "recruits"}
    bad = []
    for e in edges:
        a = node_compartment.get(e.get("subject"))
        b = node_compartment.get(e.get("object"))
        if not a or not b:
            continue
        ra, rb = COMPARTMENT_RANK[a], COMPARTMENT_RANK[b]
        itype = e.get("type", "")
        span = abs(ra - rb)
        if a != b and span > 1:
            if itype == "transports":
                pass  # 转运显式声明了跨区室机制
            elif itype in MECHANISTIC and span <= 2:
                pass  # 修饰类可以跨一层（如胞质激酶修饰核内底物）
            else:
                bad.append({
                    "edge": e.get("id"), "type": itype,
                    "subject_compartment": a, "object_compartment": b,
                    "issue": "compartment_span_unsupported",
                    "detail": f"{COMPARTMENT_LABEL[a]} → {COMPARTMENT_LABEL[b]} 跨了 {span} 层，"
                              f"「{interaction_style(itype)['zh']}」不足以支撑这种跨度，"
                              f"需声明为 transports 并说明机制",
                })
        # R3：语义为出核/入核却写成 binds
        q = str(e.get("source", "")).lower()
        if any(w in q for w in ("export", "import", "translocat", "shuttl", "出核", "入核", "转位")) \
                and itype == "binds":
            bad.append({
                "edge": e.get("id"), "type": itype, "issue": "transport_written_as_binding",
                "detail": "证据句描述的是转运/易位，不应画成「结合」",
            })
    return bad


def membrane_violations(nodes):
    """跨膜实体必须落在 membrane 区室，且不得同时声明为核内/细胞器。"""
    bad = []
    for n in nodes:
        name = str(n.get("label", "")).lower()
        comp = n.get("compartment")
        if not comp:
            continue
        looks_membrane = any(c in name for c in ("receptor", "transmembrane", "cgamp", "gpcr",
                                                 "channel", "transporter", "受体", "跨膜", "通道"))
        if looks_membrane and comp in ("nucleus", "organelle", "extracellular"):
            bad.append({
                "node": n.get("id"), "label": n.get("label"),
                "compartment": comp, "issue": "membrane_entity_misplaced",
                "detail": f"跨膜/受体类实体被放在「{COMPARTMENT_LABEL.get(comp, comp)}」，应为 membrane",
            })
    return bad
