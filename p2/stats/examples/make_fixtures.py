#!/usr/bin/env python3
"""make_fixtures.py —— 在**运行时**生成自检用的输入夹具（不随包提交数据文件）。

为什么不在包里放数据文件
------------------------
1. 提交包只收文本文件，`.db` 是二进制，放进去就不合法；
2. 判据要能被独立复核：夹具是**当场算出来的**，跑自检的人可以逐行读代码验证。

三个 UCI 快照夹具的定位（重要，别误读）
--------------------------------------
本文件按各数据集**公开的列名与发布行数**生成**同形状的合成数据**，
目的是验证「识别 → 记录来源版本 → 核对行数」这条链路，**不是**真实数据的复现。
真实值层面的比对不在本包能力范围内（包内也没有真值），因此
`datasource.describe_family` 会明确写下 `value_level_verification: not_performed`。
Iris 夹具只在第 35/38 行写入公开勘误说明里的取值 —— 那两行是**变体标记**，用来证明
「bezdek 变体」是可区分的判定，而不是一句含糊的标签。

确定性：全部用 `random.Random(seed)`，同一次运行两次生成逐字节一致。
"""

from __future__ import annotations

import csv
import json
import os
import random
import shutil
import sqlite3

SEED = 20261213

# 与 examples/materials/data.txt 完全相同的 41 行（SQLite 夹具要用它做交叉复算，
# 这样「同一个数据、不同输入源」能给出同一个统计量）。
EXAMPLE_ROWS = [
    ("S01", "intervention", 1.88, 1.72), ("S02", "intervention", 1.40, 1.91),
    ("S03", "intervention", 0.99, 1.55), ("S04", "intervention", 1.34, 2.27),
    ("S05", "intervention", 0.91, 1.72), ("S06", "intervention", 1.06, 1.75),
    ("S07", "intervention", 0.65, 1.84), ("S08", "intervention", 1.47, 2.14),
    ("S09", "intervention", 0.95, 2.31), ("S10", "intervention", 1.26, 3.69),
    ("S11", "intervention", 0.75, 0.98), ("S12", "intervention", 0.92, 1.36),
    ("S13", "intervention", 0.24, 3.47), ("S14", "intervention", 0.79, 1.12),
    ("S15", "intervention", 1.14, 2.75), ("S16", "intervention", 1.20, 2.37),
    ("S17", "intervention", 1.29, 1.79), ("S18", "intervention", 1.47, 0.21),
    ("S19", "intervention", 1.03, 1.93), ("S20", "intervention", 1.24, 2.50),
    ("S21", "control", 0.45, 0.89), ("S22", "control", 0.47, -0.14),
    ("S23", "control", 0.67, -0.02), ("S24", "control", 0.40, 0.55),
    ("S25", "control", 0.94, 1.49), ("S26", "control", 0.70, -0.09),
    ("S27", "control", 0.60, -0.11), ("S28", "control", 0.49, 0.86),
    ("S29", "control", 0.21, 0.94), ("S30", "control", 0.58, 0.55),
    ("S31", "control", 0.59, 0.79), ("S32", "control", 0.49, 1.79),
    ("S33", "control", 0.52, 1.88), ("S34", "control", 0.29, -0.28),
    ("S35", "control", 0.53, 0.50), ("S36", "control", 0.75, 0.72),
    ("S37", "control", 1.21, 1.75), ("S38", "control", 0.47, 1.25),
    ("S39", "control", 0.28, 0.44), ("S40", "control", 0.17, 1.00),
    ("S41", "control", None, 0.8),
]

# ---------------- UCI 形状定义（列名 = 公开字段名；行数 = 本题冻结任务原文的发布行数）

CONCRETE_COLUMNS = ["cement", "blast_furnace_slag", "fly_ash", "water", "superplasticizer",
                    "coarse_aggregate", "fine_aggregate", "age", "compressive_strength"]
CONCRETE_RANGES = [(120, 540), (0, 360), (0, 200), (120, 250), (0, 32),
                   (800, 1145), (590, 992), (1, 365), (2, 83)]

IRIS_COLUMNS = ["sepal_length", "sepal_width", "petal_length", "petal_width", "species"]
IRIS_SPECIES = [("Iris-setosa", (5.01, 3.43, 1.46, 0.25)),
                ("Iris-versicolor", (5.94, 2.77, 4.26, 1.33)),
                ("Iris-virginica", (6.59, 2.97, 5.55, 2.03))]
IRIS_MARKER_ROWS = {35: [4.9, 3.1, 1.5, 0.2], 38: [4.9, 3.6, 1.4, 0.1]}
IRIS_MARKER_ROWS_UNCORRECTED = {35: [4.9, 3.1, 1.5, 0.1], 38: [4.9, 3.1, 1.5, 0.1]}

WINE_COLUMNS = ["class", "alcohol", "malic_acid", "ash", "alcalinity_of_ash", "magnesium",
                "total_phenols", "flavanoids", "nonflavanoid_phenols", "proanthocyanins",
                "color_intensity", "hue", "od280_od315", "proline"]
WINE_CLASS_N = [(1, 59), (2, 71), (3, 48)]
WINE_RANGES = [(11.0, 15.0), (0.7, 5.8), (1.3, 3.3), (10.6, 30.0), (70, 162),
               (0.98, 3.88), (0.34, 5.08), (0.13, 0.66), (0.41, 3.58),
               (1.28, 13.0), (0.48, 1.71), (1.27, 4.0), (278, 1680)]


def write_csv(path: str, columns, rows) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for r in rows:
            w.writerow(["" if v is None else v for v in r])


def write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def concrete_rows(n: int):
    rng = random.Random(SEED + 1)
    out = []
    for _ in range(n):
        row = []
        for lo, hi in CONCRETE_RANGES[:-1]:
            row.append(round(rng.uniform(lo, hi), 1))
        base = (0.06 * row[0] + 0.09 * row[1] + 0.05 * row[2] + 0.03 * row[7])
        out.append(row + [round(max(2.0, min(83.0, base + rng.uniform(-8, 8))), 2)])
    return out


def iris_rows(corrected: bool = True):
    rng = random.Random(SEED + 2)
    out = []
    for name, (m0, m1, m2, m3) in IRIS_SPECIES:
        for _ in range(50):
            out.append([round(rng.gauss(m0, 0.35), 1), round(rng.gauss(m1, 0.30), 1),
                        round(rng.gauss(m2, 0.45), 1), round(rng.gauss(m3, 0.20), 2), name])
    marks = IRIS_MARKER_ROWS if corrected else IRIS_MARKER_ROWS_UNCORRECTED
    for idx, vals in marks.items():
        out[idx - 1][:4] = list(vals)
    return out


def wine_rows():
    rng = random.Random(SEED + 3)
    out = []
    for cls, n in WINE_CLASS_N:
        shift = (cls - 2) * 0.35
        for _ in range(n):
            row = [cls]
            for i, (lo, hi) in enumerate(WINE_RANGES):
                v = rng.uniform(lo, hi) * (1.0 + shift * 0.08)
                row.append(round(v, 3) if i in (2, 7, 9, 11, 12) else round(v, 2))
            out.append(row)
    return out


# --------------------------------------------------------------------------- 各夹具

def fixture_concrete(root: str, n: int | None = None) -> str:
    d = os.path.join(root, ("concrete" if n is None else "concrete_short_%d" % n))
    rows = concrete_rows(n or 1030)
    write_csv(os.path.join(d, "materials", "concrete.csv"), CONCRETE_COLUMNS, rows)
    write_json(os.path.join(d, "case.json"), {
        "case_id": "uci-concrete%s" % ("" if n is None else "-short"),
        "design": "观察性：实验室配合比记录（非随机）",
        "value_key": "compressive_strength",
        "output_contract": {"data_source": None, "results_table": None, "figures": None,
                            "research_type": None, "sampling_unit": None, "units": None,
                            "complete_judgment": None, "conclusion": None},
    })
    return d


def fixture_iris(root: str, corrected: bool = True) -> str:
    d = os.path.join(root, "iris" if corrected else "iris_uncorrected")
    write_csv(os.path.join(d, "materials", "iris.csv"), IRIS_COLUMNS, iris_rows(corrected))
    write_json(os.path.join(d, "case.json"), {
        "case_id": "uci-iris" + ("" if corrected else "-uncorrected"),
        "group_key": "species", "value_key": "petal_length",
        "design": "观察性：三个物种的形态测量（非随机）",
        "output_contract": {"data_source": None, "results_table": None, "research_type": None,
                            "units": None, "complete_judgment": None, "conclusion": None},
    })
    return d


def fixture_wine(root: str) -> str:
    d = os.path.join(root, "wine")
    write_csv(os.path.join(d, "materials", "wine.csv"), WINE_COLUMNS, wine_rows())
    write_json(os.path.join(d, "case.json"), {
        "case_id": "uci-wine", "group_key": "class", "value_key": "flavanoids",
        "design": "观察性：三种栽培品种的化学成分（非随机）",
        "output_contract": {"data_source": None, "results_table": None, "research_type": None,
                            "units": None, "complete_judgment": None, "conclusion": None},
    })
    return d


def fixture_sqlite(root: str, explicit_table: str | None = None) -> str:
    """同一个 41 行数据的 SQLite 版本（含一张干扰表），用于跨输入源交叉复算。"""
    d = os.path.join(root, "sqlite_explicit" if explicit_table else "sqlite")
    os.makedirs(os.path.join(d, "materials"), exist_ok=True)
    db = os.path.join(d, "materials", "measure.db")
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE subject_codes (code TEXT PRIMARY KEY, label TEXT)")
        for i in range(1, 13):
            con.execute("INSERT INTO subject_codes VALUES (?,?)", ("S%02d" % i, "subject %d" % i))
        con.execute("CREATE TABLE measurements ("
                    "subject TEXT, grp TEXT, glucose_drop REAL, weight_drop REAL)")
        for s, g, gd, wd in EXAMPLE_ROWS:
            con.execute("INSERT INTO measurements VALUES (?,?,?,?)", (s, g, gd, wd))
        con.commit()
    finally:
        con.close()
    case = {"case_id": "db-measure", "design": "非随机分组的前后对照随访（观察性）",
                "group_key": "grp", "value_key": "glucose_drop",
                "output_contract": {"data_source": None, "results_table": None,
                                    "recompute": None, "analysis": None}}
    if explicit_table:
        case["table_name"] = explicit_table
    write_json(os.path.join(d, "case.json"), case)
    return d


def fixture_sqlite_textonly(root: str) -> str:
    """库里只有一张不含数值列的表 → 选表应退化为行数最多的表，且如实说明退化。"""
    d = os.path.join(root, "sqlite_textonly")
    os.makedirs(os.path.join(d, "materials"), exist_ok=True)
    db = os.path.join(d, "materials", "labels.db")
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE labels (code TEXT, name TEXT)")
        for i in range(7):
            con.execute("INSERT INTO labels VALUES (?,?)", ("c%d" % i, "name-%d" % i))
        con.commit()
    finally:
        con.close()
    write_json(os.path.join(d, "case.json"),
               {"case_id": "db-labels-only", "output_contract": {}})
    return d


def fixture_sqlite_uci(root: str, which: str) -> str:
    """UCI 快照的 SQLite 版本：UCI 数据**在库里**（题目原文：actual SQLite databases）。"""
    d = os.path.join(root, "sqlite_%s" % which)
    os.makedirs(os.path.join(d, "materials"), exist_ok=True)
    db = os.path.join(d, "materials", "%s.db" % which)
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE provenance_notes (k TEXT, v TEXT)")
        con.execute("INSERT INTO provenance_notes VALUES (?,?)",
                    ("note", "structural + iris marker rows only; no external truth table"))
    finally:
        con.close()
    if which == "iris":
        table, cols, rows = "iris_measurements", IRIS_COLUMNS, iris_rows(True)
    elif which == "wine":
        table, cols, rows = "wine_samples", WINE_COLUMNS, wine_rows()
    else:
        table, cols, rows = "concrete_mixes", CONCRETE_COLUMNS, concrete_rows(1030)
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE %s (%s)" % (table, ", ".join('"%s"' % c for c in cols)))
        con.executemany("INSERT INTO %s VALUES (%s)" % (table, ",".join("?" * len(cols))), rows)
        con.commit()
    finally:
        con.close()
    case = {"case_id": "db-uci-%s" % which, "design": "观察性（非随机）",
            "output_contract": {"data_source": None, "results_table": None, "conclusion": None}}
    write_json(os.path.join(d, "case.json"), case)
    return d


def fixture_sqlite_broken(root: str) -> str:
    """带 SQLite 文件头的截断文件：看着像库，其实打不开 → 必须如实失败，不许假装读到了。"""
    d = os.path.join(root, "sqlite_broken")
    os.makedirs(os.path.join(d, "materials"), exist_ok=True)
    with open(os.path.join(d, "materials", "broken.db"), "wb") as f:
        f.write(b"SQLite format 3\x00" + b"\x00" * 80)
    write_json(os.path.join(d, "case.json"), {"case_id": "db-broken", "output_contract": {}})
    return d


def fixture_placeholder(root: str, identical: bool = True) -> str:
    """旧案例特征的「重复三行占位符」。"""
    d = os.path.join(root, "placeholder" if identical else "tiny_varied")
    rows = [("A", "1.0"), ("A", "1.0"), ("A", "1.0")] if identical else \
           [("A", "1.0"), ("B", "2.0"), ("A", "3.0")]
    write_csv(os.path.join(d, "materials", "data.csv"), ["group", "value"],
              [list(r) for r in rows])
    write_json(os.path.join(d, "case.json"), {
        "case_id": "old-placeholder-3row", "design": "非随机（观察性）",
        "output_contract": {"complete_judgment": None, "conclusion": None}})
    return d


def fixture_unknown(root: str) -> str:
    """列名不匹配任何已登记数据集 → 必须如实写 null，不许贴标签。"""
    d = os.path.join(root, "unknown_columns")
    rng = random.Random(SEED + 9)
    cols = ["alpha_metric", "beta_metric", "gamma_metric", "cohort"]
    rows = [[round(rng.uniform(0, 10), 3), round(rng.uniform(0, 10), 3),
             round(rng.uniform(0, 10), 3), rng.choice(["x", "y"])] for _ in range(24)]
    write_csv(os.path.join(d, "materials", "table.csv"), cols, rows)
    write_json(os.path.join(d, "case.json"), {"case_id": "unknown-family-01",
                                              "group_key": "cohort",
                                              "value_key": "beta_metric",
                                              "output_contract": {}})
    return d


def fixture_n2(root: str) -> str:
    """两组各 2 例（V1 的最硬证据：这么小的 n 不许上参数检验）。"""
    d = os.path.join(root, "n2_welch")
    write_csv(os.path.join(d, "materials", "f.csv"), ["group", "value"],
              [["A", 1.0], ["A", 2.0], ["B", 3.0], ["B", 4.0]])
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-n2", "design": "观察性（非随机）",
        "group_key": "group", "value_key": "value",
        "output_contract": {"statistics": None, "assumption_gate": None}})
    return d


def fixture_two_cat(root: str) -> str:
    """两个分类列 + 两个数值列：给卡方 / 相关系数的复算用。"""
    d = os.path.join(root, "two_cat")
    rng = random.Random(SEED + 11)
    cols = ["cohort", "site", "score", "age"]
    rows = []
    for _ in range(60):
        cohort = rng.choice(["c1", "c2", "c3"])
        site = rng.choice(["s1", "s2"])
        rows.append([cohort, site, round(rng.gauss(50, 10), 2),
                     round(rng.gauss(40, 8), 2)])
    write_csv(os.path.join(d, "materials", "table.csv"), cols, rows)
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-two-cat", "design": "观察性（非随机）",
        "group_key": "cohort", "value_key": "score",
        "output_contract": {"statistics": None}})
    return d


def fixture_headerless(root: str) -> str:
    """无表头的 iris 形状文件（**合成**，只为验证"不丢首行 / 不静默"）。

    真实 `iris.data` 的 sha256 与原文在本包自检里不携带（提交包不收数据文件），
    这里按同样的形态生成：5 列、无表头、最后一列是物种名。
    """
    d = os.path.join(root, "iris_headerless")
    os.makedirs(os.path.join(d, "materials"), exist_ok=True)
    p = os.path.join(d, "materials", "iris.data")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for row in iris_rows(corrected=False):
            f.write(",".join(str(v) for v in row) + "\n")
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-iris-headerless", "output_contract": {"data_format": None}})
    return d


def fixture_headerless_indexed(root: str) -> str:
    """同一份无表头数据 + 按列位置给指示（API 风格 case.json）。"""
    d = fixture_headerless(root)
    d2 = os.path.join(root, "iris_headerless_indexed")
    shutil.copytree(d, d2, dirs_exist_ok=True)
    write_json(os.path.join(d2, "case.json"), {
        "case_id": "t-iris-headerless-indexed",
        "group_index": 4, "value_index": 2,
        "output_contract": {"data_format": None, "data_source": None}})
    return d2


def fixture_contract_collide(root: str) -> str:
    """合同字段与规范根键同名（V4 的场景）。"""
    d = os.path.join(root, "contract_collide")
    shutil.copytree(os.path.join(root, "sqlite"), d, dirs_exist_ok=True)
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-collide", "design": "非随机分组的前后对照随访（观察性）",
        "group_key": "grp", "value_key": "glucose_drop",
        "output_contract": {"result": None, "status": None, "checks": None,
                            "conclusion": None, "case_id": None, "recompute": None,
                            "results_table": None}})
    return d


def fixture_synonyms(root: str) -> str:
    """合同里出现同义字段名（V8 的场景）。"""
    d = os.path.join(root, "synonym_contract")
    shutil.copytree(os.path.join(root, "sqlite"), d, dirs_exist_ok=True)
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-syn", "design": "非随机分组的前后对照随访（观察性）",
        "group_key": "grp", "value_key": "glucose_drop",
        "output_contract": {"results_table": None, "summary_table": None,
                            "missing_policy": None, "missing_data_policy": None,
                            "p_recompute": None, "p_value_recompute": None}})
    return d


def fixture_sameblob(root: str) -> str:
    """真造假：不同语义类的字段被填成同一坨数据（防伪机制必须仍然生效）。"""
    d = os.path.join(root, "sameblob_contract")
    shutil.copytree(os.path.join(root, "sqlite"), d, dirs_exist_ok=True)
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-sameblob", "design": "非随机分组的前后对照随访（观察性）",
        "group_key": "grp", "value_key": "glucose_drop",
        "output_contract": {"data_source": None, "verification": None,
                            "environment": None, "uncertainty": None}})
    return d


def fixture_single_member(root: str) -> str:
    """一组只有 1 例（V9）：sd / 大样本近似均未定义，不许崩、必须如实降级。"""
    d = os.path.join(root, "single_member")
    write_csv(os.path.join(d, "materials", "data.csv"), ["group", "value"],
              [["A", 1.0], ["B", 2.0], ["B", 3.0], ["B", 4.0]])
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-single-member", "design": "观察性（非随机）",
        "group_key": "group", "value_key": "value",
        "output_contract": {"complete_judgment": None}})
    return d


def fixture_chi2(root: str) -> str:
    """2×2 列联表，单元格正好是 [[10,20],[25,5]]（V10 的目标用例）。"""
    d = os.path.join(root, "chi2_table")
    cells = [("c1", "s1", 10), ("c1", "s2", 20), ("c2", "s1", 25), ("c2", "s2", 5)]
    rows = []
    i = 0
    for a, b, n in cells:
        for _ in range(n):
            i += 1
            rows.append([a, b, float(i % 7) + 1.0])
    write_csv(os.path.join(d, "materials", "data.csv"), ["cohort", "site", "score"], rows)
    write_json(os.path.join(d, "case.json"), {
        "case_id": "t-chi2-table", "design": "观察性（非随机）",
        "group_key": "cohort", "value_key": "score",
        "output_contract": {"statistics": None}})
    return d


def build_all(root: str) -> dict:
    """生成全部夹具，返回 {名字: 目录}。"""
    os.makedirs(root, exist_ok=True)
    return {
        "concrete": fixture_concrete(root),
        "concrete_short": fixture_concrete(root, 1029),
        "iris": fixture_iris(root),
        "iris_uncorrected": fixture_iris(root, corrected=False),
        "wine": fixture_wine(root),
        "sqlite": fixture_sqlite(root),
        "sqlite_explicit": fixture_sqlite(root, explicit_table="subject_codes"),
        "sqlite_textonly": fixture_sqlite_textonly(root),
        "sqlite_iris": fixture_sqlite_uci(root, "iris"),
        "sqlite_wine": fixture_sqlite_uci(root, "wine"),
        "sqlite_broken": fixture_sqlite_broken(root),
        "placeholder": fixture_placeholder(root),
        "tiny_varied": fixture_placeholder(root, identical=False),
        "unknown": fixture_unknown(root),
        "n2": fixture_n2(root),
        "two_cat": fixture_two_cat(root),
        "iris_headerless": fixture_headerless(root),
        "iris_headerless_indexed": fixture_headerless_indexed(root),
        "contract_collide": fixture_contract_collide(root),
        "synonyms": fixture_synonyms(root),
        "sameblob": fixture_sameblob(root),
        "single_member": fixture_single_member(root),
        "chi2_table": fixture_chi2(root),
    }


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else "fixtures"
    got = build_all(target)
    print(json.dumps(got, ensure_ascii=False, indent=2))
