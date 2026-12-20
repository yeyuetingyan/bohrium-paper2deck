#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的分析验证核验真的会抓。

本文件同时是**可复核的验证证据**：所有用例都在运行时构造，跑一遍就能逐条看到证据。
用例分组：
  A 预处理（原）           B 正常路径（原）        C 故意做错（原）
  D 降级（原）             E SQLite 输入源         F UCI 快照识别
  G 重复三行占位符          H 合同字段真镜像        I 不插补 / 不推断总体
  J 单位口径不越界          V/NB/M/O 盲验回归      R 第一轮评分修复回归（2026-12-17）

原始 24 条断言的名称与断言语义保持不变（可改组织方式，不降覆盖面）。
夹具由 examples/make_fixtures.py 在**运行时**生成（包内不携带任何数据文件，
更不含 .db 二进制），三个 UCI 快照夹具是**同形状合成数据**，只用于验证
「识别 → 记录来源版本 → 核对行数」这条链路，不做逐值真值比对。

用法：python tests/selftest.py [--json report.json]
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "stats_prep.py")
AUTO = os.path.join(ROOT, "scripts", "auto_analyze.py")
ASM = os.path.join(ROOT, "scripts", "stats_assemble.py")
RUN = os.path.join(ROOT, "scripts", "run_case.py")
EX = os.path.join(ROOT, "examples")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, EX)
import contract as C  # noqa: E402
import datasource as DS  # noqa: E402
import make_fixtures as FX  # noqa: E402
import statkit as K  # noqa: E402
import stats_assemble as asmm  # noqa: E402
import statsmath as _m  # noqa: E402
import tabular as T  # noqa: E402


def notany_num(columns):
    """列名里有没有"其实是数据值"的列名（V7 的判据之一）。"""
    return not any(str(c).strip().replace(".", "", 1).replace("-", "", 1).isdigit()
                   for c in columns)

ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:320]})


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def fresh():
    return tempfile.mkdtemp(prefix="stats-")


def prepare(work, input_dir=EX):
    rc, out, err = run([PREP, "--input", input_dir, "--out", work])
    p = os.path.join(work, "plan.json")
    plan = json.load(open(p, encoding="utf-8-sig")) if os.path.exists(p) else {}
    return rc, plan


def assemble(work, out):
    rc, so, se = run([ASM, "--work", work, "--out", out])
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp, encoding="utf-8-sig")) if os.path.exists(rp) else {}
    return rc, res


def assemble_raw(work, out):
    """与 assemble 相同，但**把 stderr 也返回**（V9 要证明"没崩"：必须没有 traceback）。"""
    rc, so, se = run([ASM, "--work", work, "--out", out])
    rp = os.path.join(out, "result.json")
    res = json.load(open(rp, encoding="utf-8-sig")) if os.path.exists(rp) else {}
    return rc, res, se


def auto_analyze(work):
    rc, so, se = run([AUTO, "--work", work])
    ap = os.path.join(work, "analysis.json")
    analysis = json.load(open(ap, encoding="utf-8-sig")) if os.path.exists(ap) else {}
    return rc, analysis, so, se


BASE = {
    "missing_policy": "complete_case",
    "test": {"name": "welch_t", "groups": ["intervention", "control"], "alpha": 0.05,
             "statistic": 5.8069, "p_value": 1.5978e-06,
             "effect_size": {"name": "cohens_d", "value": 1.8363},
             "ci": {"level": 0.95, "low": 0.363, "high": 0.754},
             "multiple_comparison": {"corrected": False, "method": "none", "note": "单一主要终点"}},
    "assumptions": [{"name": "min_group_n", "ok": True, "note": "两组各 20 例，满足参数检验下限"},
                    {"name": "missing_rate", "ok": True, "note": "1/41 缺失，按 complete_case 处理"},
                    {"name": "normality_hint", "ok": True, "note": "偏度 < 1"}],
    "conclusion": "干预组血糖下降幅度高于对照组（观察性设计，属关联性证据）",
}


def with_analysis(data, input_dir=EX):
    w = fresh()
    prepare(w, input_dir=input_dir)
    json.dump(data, open(os.path.join(w, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return w


def welch_t_ref(a, b):
    """**独立**实现（不 import statkit），用来验证报告值本身是否算对。

    连 t 分布双侧 p 与均值差的置信区间也在这里独立实现（连分式 + 二分求分位点），
    所以下面的断言不是"拿包里的值验包里的值"。
    """
    na, nb = len(a), len(b)
    ma, mb = sum(a) / na, sum(b) / nb
    va = sum((x - ma) ** 2 for x in a) / (na - 1)
    vb = sum((x - mb) ** 2 for x in b) / (nb - 1)
    se2 = va / na + vb / nb
    t = (ma - mb) / math.sqrt(se2)
    df = se2 ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    d = (ma - mb) / pooled
    p = _t_p(t, df)
    tc = _t_ppf(0.975, df)
    se = math.sqrt(se2)
    return {"t": t, "df": df, "p": p, "d": d,
            "ci": [ma - mb - tc * se, ma - mb + tc * se]}


def _betacf(a, b, x, itmax=300, eps=3e-16):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, dd = 1.0, 1.0 - qab * x / qap
    dd = 1e-300 if abs(dd) < 1e-300 else 1.0 / dd
    h = dd
    for m in range(1, itmax + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        dd = 1.0 + aa * dd
        dd = 1e-300 if abs(dd) < 1e-300 else 1.0 / dd
        c = 1.0 + aa / c
        c = 1e-300 if abs(c) < 1e-300 else c
        h *= dd * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        dd = 1.0 + aa * dd
        dd = 1e-300 if abs(dd) < 1e-300 else 1.0 / dd
        c = 1.0 + aa / c
        c = 1e-300 if abs(c) < 1e-300 else c
        de = dd * c
        h *= de
        if abs(de - 1.0) < eps:
            break
    return h


def _betai(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1 - x) / b


def _t_p(t, df):
    return _betai(df / 2.0, 0.5, df / (df + t * t))


def _t_ppf(p, df):
    lo, hi = 0.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 1.0 - 0.5 * _betai(df / 2.0, 0.5, df / (df + mid * mid)) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def read_csv_rows(path):
    import csv as _csv
    with open(path, encoding="utf-8") as f:
        return list(_csv.DictReader(f))


def desc_only_analysis(extra=None):
    a = {"missing_policy": "complete_case",
         "test": {"name": "descriptive_only", "alpha": 0.05,
                  "multiple_comparison": {"corrected": False, "method": "none",
                                          "note": "仅描述统计，无多重比较问题"}},
         "assumptions": [{"name": "min_group_n", "ok": True, "note": "仅描述统计"},
                         {"name": "missing_rate", "ok": True, "note": "仅描述统计"}],
         "conclusion": "本案例只报告描述统计与数据来源，观察数值分布，不做组间推断。"}
    if extra:
        a.update(extra)
    return a


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--fixtures")
    args = ap.parse_args()

    FXR = args.fixtures or tempfile.mkdtemp(prefix="stats-fx-")
    FIX = FX.build_all(FXR)

    # ============================ A 预处理（原有） ============================
    w = fresh()
    rc, plan = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 读到 41 行、识别分组列与数值列",
        plan.get("data", {}).get("rows") == 41 and plan["data"]["guessed_group_key"] == "group"
        and plan["data"]["guessed_value_key"] == "glucose_drop", plan.get("data", {}).get("columns"))
    add("A3 两组各 20 例", {g: s["n"] for g, s in plan["descriptives"].items()} ==
        {"intervention": 20, "control": 20}, {g: s["n"] for g, s in plan["descriptives"].items()})
    add("A4 描述统计可复算（均值符合数据）",
        abs(plan["descriptives"]["intervention"]["mean"] - 1.099) < 0.01
        and abs(plan["descriptives"]["control"]["mean"] - 0.5405) < 0.01,
        {g: round(s["mean"], 4) for g, s in plan["descriptives"].items()})
    add("A5 缺失值被记录", plan["data"]["missing_by_column"].get("glucose_drop") == 1,
        plan["data"]["missing_by_column"])
    add("A6 前提体检项齐全（组内 n / 缺失 / 正态性提示）",
        {"min_group_n", "missing_rate"} <= {a["check"] for a in plan["assumptions"]},
        [a["check"] for a in plan["assumptions"]])

    # ============================ B 正常路径（原有） ============================
    w = with_analysis(BASE)
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res.get("status") == "ok", res.get("status"))
    add("B3 核验全过", all(c["status"] == "pass" for c in res.get("checks", [])),
        [c["check"] for c in res.get("checks", []) if c["status"] != "pass"])
    add("B4 产物齐全", all(os.path.exists(os.path.join(out, f)) for f in
                        ("result.json", "verification.json", "analysis.md",
                         "results-table.csv", "recompute.json", "report.md")))
    add("B5 统计量复算一致", res["recompute"]["checked"] and res["recompute"]["delta"] < 0.05,
        res["recompute"])
    add("B6 结果表两行（两组）",
        len(open(os.path.join(out, "results-table.csv"), encoding="utf-8").read().strip().splitlines()) == 3)

    # ============================ C 变异（原有 10 条） ============================
    m1 = copy.deepcopy(BASE)
    m1["test"]["name"] = "magic_test"
    w1 = with_analysis(m1)
    rc1, r1 = assemble(w1, os.path.join(w1, "out"))
    add("C1 检验名越界 → test_valid 失败且 rc2",
        rc1 == 2 and "test_valid" in r1["failed_hard"], f"rc={rc1} hard={r1['failed_hard']}")

    m2 = copy.deepcopy(BASE)
    m2["test"]["statistic"] = 9.99
    w2 = with_analysis(m2)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C2 统计量与数据不符 → statistic_recomputes 失败",
        "statistic_recomputes" in r2["failed_hard"], r2["failed_hard"])

    m3 = copy.deepcopy(BASE)
    m3["test"].pop("effect_size")
    w3 = with_analysis(m3)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C3 只报 P 值不给效应量 → effect_size_present 失败",
        "effect_size_present" in r3["failed_hard"], r3["failed_hard"])

    m4 = copy.deepcopy(BASE)
    m4["test"].pop("ci")
    w4 = with_analysis(m4)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    add("C4 不给置信区间 → ci_present 失败", "ci_present" in r4["failed_hard"], r4["failed_hard"])

    m5 = copy.deepcopy(BASE)
    m5["assumptions"] = [{"name": "normality_hint", "ok": True, "note": "x"}]
    w5 = with_analysis(m5)
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    add("C5 未检查组内 n 与缺失 → assumptions_checked 失败",
        "assumptions_checked" in r5["failed_hard"], r5["failed_hard"])

    m6 = copy.deepcopy(BASE)
    m6["conclusion"] = "干预导致血糖下降，证明该疗法有效。"
    w6 = with_analysis(m6)
    rc6, r6 = assemble(w6, os.path.join(w6, "out"))
    add("C6 观察性设计用因果语言 → no_causal_overreach 失败",
        "no_causal_overreach" in r6["failed_hard"], r6["failed_hard"])

    m7 = copy.deepcopy(BASE)
    m7["conclusion"] = "本分析未证明因果关系，干预组与对照组的差异仅为关联性证据。"
    w7 = with_analysis(m7)
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("C7 诚实否认不误报（否定语境跳过）",
        "no_causal_overreach" not in r7.get("failed_hard", []), r7.get("failed_hard"))

    m8 = copy.deepcopy(BASE)
    m8["notes"] = "已完成全部统计，数据完整无缺失。"
    m8["test"]["multiple_comparison"] = None
    w8 = with_analysis(m8)
    rc8, r8 = assemble(w8, os.path.join(w8, "out"))
    add("C8 冒称统计完成 → no_forbidden_claims 失败",
        "no_forbidden_claims" in r8["failed_hard"], r8["failed_hard"])

    m9 = copy.deepcopy(BASE)
    m9.pop("missing_policy", None)
    w9 = with_analysis(m9)
    rc9, r9 = assemble(w9, os.path.join(w9, "out"))
    add("C9 数据有缺失却未声明策略 → 软伤 partial",
        r9.get("status") == "partial" and "missing_policy_declared" in r9.get("failed_soft", []),
        f"status={r9.get('status')} soft={r9.get('failed_soft')}")

    m10 = copy.deepcopy(BASE)
    m10["test"]["multiple_comparison"] = None
    w10 = with_analysis(m10)
    rc10, r10 = assemble(w10, os.path.join(w10, "out"))
    add("C10 未说明多重比较 → 软伤 partial",
        r10.get("status") == "partial" and "multiple_comparison_addressed" in r10.get("failed_soft", []),
        f"status={r10.get('status')} soft={r10.get('failed_soft')}")

    # ============================ D 降级（原有 2 条） ============================
    empty = tempfile.mkdtemp(prefix="empty-")
    w11 = fresh()
    rc11, plan11 = prepare(w11, input_dir=empty)
    add("D1 没有数据 → rc2 且 reason=no_data",
        rc11 == 2 and plan11.get("reason") == "no_data", f"rc={rc11} reason={plan11.get('reason')}")

    w12 = fresh()
    rc12, r12 = assemble(w12, os.path.join(w12, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc12 == 2 and r12.get("reason") == "no_plan", f"rc={rc12}")

    # ============================ E SQLite 输入源 ============================
    ws = fresh()
    rcs, plans = prepare(ws, input_dir=FIX["sqlite"])
    tr = (plans.get("provenance") or {}).get("trace") or {}
    add("E1 SQLite：列出表并选中含数值列的数据表",
        rcs == 0 and plans["data"]["source_kind"] == "sqlite"
        and tr.get("table") == "measurements"
        and set(tr.get("tables_available") or []) == {"measurements", "subject_codes"},
        f"table={tr.get('table')} tables={tr.get('tables_available')}")
    add("E2 SQLite：plan 写明用了哪个库文件 / 哪张表 / 哪些列",
        tr.get("db_file", "").endswith("measure.db") and len(tr.get("db_sha256") or "") == 64
        and tr.get("columns") == ["subject", "grp", "glucose_drop", "weight_drop"]
        and bool(tr.get("selection_reason")),
        {"db_file": tr.get("db_file"), "sha256": (tr.get("db_sha256") or "")[:12],
         "table": tr.get("table"), "columns": tr.get("columns"),
         "reason": tr.get("selection_reason")})
    add("E3 SQLite：读到的行与列与 CSV 输入一致（41 行）",
        plans["data"]["rows"] == 41 and plans["data"]["guessed_group_key"] == "grp"
        and plans["data"]["guessed_value_key"] == "glucose_drop"
        and plans["data"]["missing_by_column"].get("glucose_drop") == 1,
        {"rows": plans["data"]["rows"], "missing": plans["data"]["missing_by_column"]})

    wsq = fresh()
    prepare(wsq, input_dir=FIX["sqlite"])
    json.dump(BASE, open(os.path.join(wsq, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rcsq, rsq = assemble(wsq, os.path.join(wsq, "out"))
    add("E4 SQLite：复算核验同样成立，且与 CSV 输入的复算值相同",
        rcsq == 0 and rsq["recompute"]["checked"] and rsq["recompute"]["delta"] < 0.05
        and rsq["recompute"]["recomputed"] == res["recompute"]["recomputed"],
        {"sqlite": rsq["recompute"], "csv_recomputed": res["recompute"]["recomputed"]})
    add("E5 SQLite：result.json 根上带库/表/列溯源",
        rsq["result"]["db_file"] == "materials/measure.db"
        and rsq["result"]["table"] == "measurements"
        and rsq["result"]["columns"] == ["subject", "grp", "glucose_drop", "weight_drop"],
        {k: rsq["result"][k] for k in ("db_file", "table", "columns")})

    wse = fresh()
    rce, planse = prepare(wse, input_dir=FIX["sqlite_explicit"])
    tre = (planse.get("provenance") or {}).get("trace") or {}
    add("E6 SQLite：case.json 显式指定表时用指定的那张（不静默改选）",
        planse["data"]["rows"] == 12 and tre.get("table") == "subject_codes"
        and "显式指定" in str(tre.get("selection_reason")),
        {"rows": planse["data"]["rows"], "table": tre.get("table"),
         "reason": tre.get("selection_reason")})

    wst = fresh()
    rct, planst = prepare(wst, input_dir=FIX["sqlite_textonly"])
    trt = (planst.get("provenance") or {}).get("trace") or {}
    add("E7 SQLite：没有含数值列的表时退化为行数最多的表，并写明退化理由",
        planst["data"]["rows"] == 7 and trt.get("table") == "labels"
        and "退化" in str(trt.get("selection_reason")),
        {"table": trt.get("table"), "reason": trt.get("selection_reason")})

    # ============================ F UCI 快照识别 ============================
    wc = fresh()
    rcc, planc = prepare(wc, input_dir=FIX["concrete"])
    pc = planc.get("provenance") or {}
    add("F1 Concrete：识别为 concrete，行数 1030 与发布值核对一致",
        rcc == 0 and planc["data"]["rows"] == 1030 and pc.get("dataset_family") == "concrete"
        and pc.get("declared_rows") == 1030 and pc.get("row_count_match") is True,
        {"family": pc.get("dataset_family"), "rows": pc.get("observed_rows"),
         "declared": pc.get("declared_rows"), "match": pc.get("row_count_match")})

    wi = fresh()
    rci, plani = prepare(wi, input_dir=FIX["iris"])
    pi = plani.get("provenance") or {}
    add("F2 Iris：识别为 iris，行数 150",
        rci == 0 and plani["data"]["rows"] == 150 and pi.get("dataset_family") == "iris"
        and pi.get("row_count_match") is True,
        {"family": pi.get("dataset_family"), "rows": pi.get("observed_rows")})
    add("F3 Iris：标明是 bezdek 变体（带勘误标记行证据，不笼统写成 iris 数据集）",
        (pi.get("variant") or {}).get("variant") == "bezdek"
        and "bezdek" in str(pi.get("dataset_version"))
        and (pi.get("variant") or {}).get("observed") == [[4.9, 3.1, 1.5, 0.2], [4.9, 3.6, 1.4, 0.1]],
        {"version": pi.get("dataset_version"), "variant": pi.get("variant")})

    wiu = fresh()
    rciu, planiu = prepare(wiu, input_dir=FIX["iris_uncorrected"])
    piu = planiu.get("provenance") or {}
    add("F4 Iris 未更正版本：如实标为已知勘误版本，不冒充 bezdek",
        (piu.get("variant") or {}).get("variant") == "fisher_uncorrected"
        and (piu.get("variant") or {}).get("variant") != "bezdek",
        {"version": piu.get("dataset_version"), "variant": piu.get("variant")})

    ww = fresh()
    rcw, planw = prepare(ww, input_dir=FIX["wine"])
    pw = planw.get("provenance") or {}
    add("F5 Wine：识别为 wine，行数 178",
        rcw == 0 and planw["data"]["rows"] == 178 and pw.get("dataset_family") == "wine"
        and pw.get("row_count_match") is True,
        {"family": pw.get("dataset_family"), "rows": pw.get("observed_rows")})

    wcs = fresh()
    rccs, plancs = prepare(wcs, input_dir=FIX["concrete_short"])
    pcs = plancs.get("provenance") or {}
    add("F6 行数不符：row_count_match=False 且如实上报（不按发布值改写数据）",
        rccs == 0 and plancs["data"]["rows"] == 1029 and pcs.get("row_count_match") is False
        and pcs.get("declared_rows") == 1030 and plancs["data"]["rows"] == 1029,
        {"rows": pcs.get("observed_rows"), "declared": pcs.get("declared_rows"),
         "note": pcs.get("row_count_note")})

    wu = fresh()
    rcu, planu = prepare(wu, input_dir=FIX["unknown"])
    pu = planu.get("provenance") or {}
    add("F7 列名不匹配任何已登记数据集 → dataset_family=null（不贴标签），且声明未做逐值比对",
        rcu == 0 and pu.get("dataset_family") is None
        and pu.get("value_level_verification") == "not_performed"
        and "没有" in str(pu.get("value_level_note"))
        and pu.get("attribution") == "input 提供的材料（未识别为已登记的公开数据集）",
        {"family": pu.get("dataset_family"), "attribution": pu.get("attribution"),
         "value_level": pu.get("value_level_verification"),
         "note": pu.get("value_level_note")})

    # UCI 快照**放在 SQLite 库里**（题目原文：actual SQLite databases），识别仍要成立
    wsi = fresh()
    rcsi, plansi = prepare(wsi, input_dir=FIX["sqlite_iris"])
    psi = plansi.get("provenance") or {}
    add("F8 SQLite 里的 Iris 表：数据集族/版本/行数核对同样成立",
        rcsi == 0 and plansi["data"]["source_kind"] == "sqlite"
        and psi.get("dataset_family") == "iris" and psi.get("row_count_match") is True
        and (psi.get("variant") or {}).get("variant") == "bezdek"
        and (psi.get("trace") or {}).get("table") == "iris_measurements",
        {"family": psi.get("dataset_family"), "variant": (psi.get("variant") or {}).get("variant"),
         "table": (psi.get("trace") or {}).get("table"), "rows": plansi["data"]["rows"]})

    wsw = fresh()
    rcsw, plansw = prepare(wsw, input_dir=FIX["sqlite_wine"])
    psw = plansw.get("provenance") or {}
    add("F9 SQLite 里的 Wine 表：识别为 wine 且行数 178 核对一致",
        rcsw == 0 and psw.get("dataset_family") == "wine" and psw.get("row_count_match") is True
        and (psw.get("trace") or {}).get("table") == "wine_samples",
        {"family": psw.get("dataset_family"), "rows": psw.get("observed_rows"),
         "table": (psw.get("trace") or {}).get("table")})

    wbr = fresh()
    rcbr, planbr = prepare(wbr, input_dir=FIX["sqlite_broken"])
    add("F10 损坏/截断的 SQLite：如实失败（不假装读到了数据），且写明原因",
        rcbr == 2 and str(planbr.get("reason", "")).startswith("sqlite_read_failed")
        and "无法读取 SQLite 元数据" in str(planbr.get("reason_detail"))
        and str(planbr.get("reason_detail")).find("broken.db") >= 0,
        {"rc": rcbr, "reason": planbr.get("reason"),
         "detail": planbr.get("reason_detail"),
         "where": (planbr.get("trace") or {}).get("candidates")})
    # ============================ G 重复三行占位符 ============================
    wp = fresh()
    rcp, planp = prepare(wp, input_dir=FIX["placeholder"])
    dqp = planp.get("data_quality") or {}
    add("G1 3 行且值全同 → 判为疑似占位符并给出拒绝码",
        rcp == 0 and dqp.get("placeholder_suspect") is True
        and (planp.get("input_refusal") or {}).get("code") == "repeated_placeholder_rows"
        and dqp.get("distinct_row_tuples") == 1,
        {"suspect": dqp.get("placeholder_suspect"), "distinct": dqp.get("distinct_row_tuples"),
         "reasons": dqp.get("reasons"), "refusal": planp.get("input_refusal")})

    wpg = fresh()
    prepare(wpg, input_dir=FIX["placeholder"])
    json.dump(BASE, open(os.path.join(wpg, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rcpg, rpg = assemble(wpg, os.path.join(wpg, "out"))
    add("G2 占位符 + 推断检验 → input_not_placeholder 硬伤且 rc2（拒绝照算）",
        rcpg == 2 and "input_not_placeholder" in rpg["failed_hard"],
        {"rc": rcpg, "hard": rpg["failed_hard"]})

    wpd = fresh()
    prepare(wpd, input_dir=FIX["placeholder"])
    json.dump(desc_only_analysis(), open(os.path.join(wpd, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcpd, rpd = assemble(wpd, os.path.join(wpd, "out"))
    add("G3 占位符 + 降级 descriptive_only + 声明策略 → 允许（rc0），并把限制写进不确定性",
        rcpd == 0 and rpd["status"] == "ok"
        and any("占位符" in u for u in rpd.get("uncertainties", [])),
        {"rc": rcpd, "status": rpd["status"], "uncertainties": rpd.get("uncertainties")})

    wtv = fresh()
    rctv, plantv = prepare(wtv, input_dir=FIX["tiny_varied"])
    dqtv = plantv.get("data_quality") or {}
    add("G4 同为 3 行但值不同 → 仍判为疑似（按行数判据），同样拒绝推断",
        dqtv.get("placeholder_suspect") is True and dqtv.get("distinct_row_tuples") == 3
        and (plantv.get("input_refusal") or {}).get("code") == "repeated_placeholder_rows",
        {"suspect": dqtv.get("placeholder_suspect"), "distinct": dqtv.get("distinct_row_tuples"),
         "reasons": dqtv.get("reasons")})

    # ============================ H 合同字段真镜像 ============================
    outb = os.path.join(w, "out")
    resb = json.load(open(os.path.join(outb, "result.json"), encoding="utf-8-sig"))
    contract = json.load(open(os.path.join(EX, "case.json"), encoding="utf-8-sig"))["output_contract"]
    add("H1 合同字段全部出现在 result.json 根层",
        all(k in resb for k in contract), {"contract": list(contract), "at_root": [k in resb for k in contract]})
    blobs = [json.dumps(resb[k], ensure_ascii=False, sort_keys=True) for k in contract]
    add("H2 各合同字段内容**互不相同**（旧的 setdefault 会把同一坨数据复制给所有字段）",
        len(set(blobs)) == len(blobs),
        {"fields": list(contract), "distinct_contents": len(set(blobs)), "n": len(blobs)})
    fake = {"status": "ok", "results_table": {"same": 1}, "analysis": {"same": 1}, "recompute": {"same": 1}}
    rep = [{"field": k, "resolved_as": "x", "status": "filled", "reason": None, "bytes": 1}
           for k in fake if k != "status"]
    hard_ok, all_res, det = C.check_fields(fake, contract, rep)
    add("H3 防回归：把多个合同字段填成同一坨数据会被判失败", hard_ok is False and "重复" in det, det)

    wc2 = fresh()
    prepare(wc2, input_dir=FIX["iris"])
    json.dump(desc_only_analysis(), open(os.path.join(wc2, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcc2, resc2 = assemble(wc2, os.path.join(wc2, "out"))
    ds = resc2.get("data_source") or {}
    add("H4 语义相符：iris 案例的 data_source 字段含数据集族/版本/行数核对，而非照抄统计结果",
        rcc2 == 0 and ds.get("dataset_family") == "iris"
        and "bezdek" in str(ds.get("dataset_version"))
        and ds.get("row_count_match") is True and "statistic" not in ds,
        {"dataset_family": ds.get("dataset_family"), "version": ds.get("dataset_version"),
         "row_count_match": ds.get("row_count_match")})

    wc3 = fresh()
    cdir = tempfile.mkdtemp(prefix="stats-h5-")
    shutil.copytree(FIX["concrete"], cdir, dirs_exist_ok=True)
    c3case = json.load(open(os.path.join(cdir, "case.json"), encoding="utf-8-sig"))
    c3case["output_contract"] = {"data_source": None, "figures": None, "database_fields": None}
    json.dump(c3case, open(os.path.join(cdir, "case.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcc3, planc3 = prepare(wc3, input_dir=cdir)
    json.dump(desc_only_analysis(), open(os.path.join(wc3, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rc3c, res3c = assemble(wc3, os.path.join(wc3, "out"))
    fig3 = res3c.get("figures")
    dbf3 = res3c.get("database_fields") or {}
    add("H5 给不出内容的字段如实标 missing（非 SQLite 的 database_fields），可得的 figures 真填上；仍是可用结果",
        rc3c == 0 and res3c["status"] == "partial" and isinstance(fig3, list) and bool(fig3)
        and dbf3.get("missing") is True and bool(dbf3.get("reason"))
        and "contract_fields_resolved" in res3c["failed_soft"],
        {"status": res3c["status"], "figures": [f.get("file") for f in (fig3 or [])],
         "database_fields": dbf3, "soft": res3c["failed_soft"]})

    wc4 = fresh()
    rcc4, planc4 = prepare(wc4, input_dir=FIX["unknown"])
    c4 = json.load(open(os.path.join(FIX["unknown"], "case.json"), encoding="utf-8-sig"))
    c4["table_name"] = "widget_tally_table"          # 库里没有这张表 → 必须如实失败，不改选
    json.dump(c4, open(os.path.join(FIX["unknown"], "case.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rc4c, res4c = assemble(wc4, os.path.join(wc4, "out"))
    add("H6 合同字段名无法映射或给不出内容时不许顶替：未登记语义的字段名 → 如实标 missing",
        C.classify("xyzzy_quantum_index") is None
        and (C.field_content("__none__", {}) or {}).get("missing") is True
        and "无法映射" in (C.field_content("__none__", {}) or {}).get("reason", ""),
        {"classify": C.classify("xyzzy_quantum_index"), "unmapped": C.field_content("__none__", {})})

    # ============================ K 合同字段覆盖入口 ============================
    kdir = tempfile.mkdtemp(prefix="stats-k1-")
    shutil.copytree(FIX["iris"], kdir, dirs_exist_ok=True)
    kcase = json.load(open(os.path.join(kdir, "case.json"), encoding="utf-8-sig"))
    kcase["output_contract"] = {"figures": None, "results_table": None,
                                "data_source": None, "units": None}
    json.dump(kcase, open(os.path.join(kdir, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    withopen = desc_only_analysis()
    withopen["output_contract_values"] = {
        "figures": [{"file": "figures/descriptives.png", "type": "boxplot",
                     "note": "由 Agent 显式覆盖（output_contract_values 优先级高于本包默认 SVG 图）"}]}
    wk = fresh()
    rcwk, _pk = prepare(wk, input_dir=kdir)
    json.dump(withopen, open(os.path.join(wk, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rck, rk = assemble(wk, os.path.join(wk, "out"))
    add("K1 合同字段覆盖入口：Agent 显式提供的字段被原样采用，且不再是 missing",
        rcwk == 0 and rck == 0 and rk["status"] == "ok" and isinstance(rk.get("figures"), list)
        and rk["figures"][0].get("file") == "figures/descriptives.png"
        and "contract_fields_resolved" not in rk["failed_soft"],
        {"status": rk["status"], "figures": rk.get("figures"), "soft": rk["failed_soft"],
         "filled": [f["field"] for f in rk.get("contract_fields", []) if f["status"] == "filled"]})

    # ============================ L 七类情形覆盖自证 ============================
    cov = res.get("rubric_coverage") or {}
    add("L1 七类情形逐条给出覆盖状态（covered/partial/not_covered/not_applicable）",
        set(cov.keys()) == set(C.rubric_classes())
        and all((cov[k] or {}).get("status") in (
            "covered", "partial", "not_covered", "not_applicable") for k in cov)
        and cov.get("缺失值", {}).get("status") == "covered"
        and cov.get("数据库字段", {}).get("status") == "not_applicable",
        {k: (cov.get(k) or {}).get("status") for k in C.rubric_classes()})
    add("L2 图表选择如实标 covered：boxplot/histogram SVG 文件真实生成 + 记录选择理由",
        cov.get("图表选择", {}).get("status") == "covered"
        and "figures_generated" in (cov.get("图表选择", {}).get("handled_by") or [])
        and bool((cov.get("图表选择", {}).get("evidence") or {}).get("files"))
        and all(os.path.exists(os.path.join(outb, f))
                for f in (cov.get("图表选择", {}).get("evidence") or {}).get("files", [])),
        cov.get("图表选择"))
    covs = rsq.get("rubric_coverage") or {}
    add("L3 SQLite 输入下「数据库字段」标 covered 并附库/表/列证据",
        covs.get("数据库字段", {}).get("status") == "covered"
        and (covs.get("数据库字段", {}).get("evidence") or {}).get("table") == "measurements"
        and (covs.get("数据库字段", {}).get("evidence") or {}).get("db_file", "").endswith("measure.db"),
        covs.get("数据库字段"))

    # ============================ M 真实值比对（独立实现） ============================
    iris_rows = read_csv_rows(os.path.join(FIX["iris"], "materials", "iris.csv"))
    a_set = [float(r["petal_length"]) for r in iris_rows if r["species"] == "Iris-setosa"]
    b_ver = [float(r["petal_length"]) for r in iris_rows if r["species"] == "Iris-versicolor"]
    ref = welch_t_ref(a_set, b_ver)
    wm2 = fresh()
    prepare(wm2, input_dir=FIX["iris"])
    a_m2 = desc_only_analysis()
    a_m2["test"] = {"name": "welch_t", "groups": ["Iris-setosa", "Iris-versicolor"], "alpha": 0.05,
                    "statistic": round(ref["t"], 4), "p_value": ref["p"],
                    "effect_size": {"name": "cohens_d", "value": round(ref["d"], 4)},
                    "ci": {"level": 0.95, "low": round(ref["ci"][0], 4),
                           "high": round(ref["ci"][1], 4)},
                    "multiple_comparison": {"corrected": False, "method": "none",
                                            "note": "仅两组比较"}}
    json.dump(a_m2, open(os.path.join(wm2, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rcm2, rm2 = assemble(wm2, os.path.join(wm2, "out"))
    add("M1 独立实现（不 import statkit）算出的 Welch t / p 与本包复算一致，报告值即通过核验",
        rcm2 == 0 and rm2["status"] == "ok" and rm2["recompute"]["checked"]
        and rm2["recompute"]["delta"] < 0.05
        and abs(rm2["recompute"]["recomputed"] - ref["t"]) < 1e-3
        and abs((rm2["recompute"].get("p_value") or {}).get("recomputed") - ref["p"]) < 1e-12,
        {"independent_t": round(ref["t"], 4), "independent_p": ref["p"],
         "recomputed": rm2["recompute"]["recomputed"],
         "p_recomputed": (rm2["recompute"].get("p_value") or {}).get("recomputed"),
         "delta": rm2["recompute"]["delta"], "n": [len(a_set), len(b_ver)],
         "status": rm2["status"], "hard": rm2["failed_hard"], "soft": rm2["failed_soft"]})

    # ============================ I 不插补 / 不推断总体 ============================
    mimp = copy.deepcopy(BASE)
    mimp["missing_policy"] = "impute_mean"
    wi2 = with_analysis(mimp)
    rci2, ri2 = assemble(wi2, os.path.join(wi2, "out"))
    add("I1 声明插补缺失 → imputation_not_performed 硬伤（本包不做插补）",
        "imputation_not_performed" in ri2["failed_hard"], ri2["failed_hard"])
    add("I2 正常路径下 imputation_not_performed 通过，并记下 missing_policy",
        res["missing_policy"] == "complete_case"
        and all(c["status"] == "pass" for c in res["checks"] if c["check"] == "imputation_not_performed"),
        res["missing_policy"])

    # ============================ J 单位口径不越界 ============================
    munit = copy.deepcopy(BASE)
    munit["test"]["units"] = "mg/dL"
    wj = with_analysis(munit)
    rcj, rj = assemble(wj, os.path.join(wj, "out"))
    add("J1 来源未登记量纲却声明了单位 → units_scope_honest 硬伤（不许越界声明）",
        "units_scope_honest" in rj["failed_hard"],
        {"hard": rj["failed_hard"], "units_evidence": json.load(
            open(os.path.join(wj, "plan.json"), encoding="utf-8-sig")).get("units_evidence")})

    wj2 = fresh()
    prepare(wj2, input_dir=FIX["iris"])
    a_j2 = desc_only_analysis()
    a_j2["test"]["units"] = "cm"
    json.dump(a_j2, open(os.path.join(wj2, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rcj2, rj2 = assemble(wj2, os.path.join(wj2, "out"))
    add("J2 Iris 有 cm 量纲登记时声明单位 → 通过（不误杀真实口径）",
        rcj2 == 0 and "units_scope_honest" not in rj2["failed_hard"],
        {"rc": rcj2, "hard": rj2["failed_hard"],
         "units": (rj2.get("units") or {}).get("units")})

    # ============================ N 验收否决项回归 V1–V8 ============================
    #
    # 每条对应独立验收报告 status/verify-stats-2026-12-13.md 里的一条否决项。

    # ---- V1【高】假设门禁必须真的读 ok 的值，不只看键名在不在 ----
    wv1 = fresh()
    rcv1, planv1 = prepare(wv1, input_dir=FIX["n2"])
    json.dump(BASE, open(os.path.join(wv1, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv1a, rv1a = assemble(wv1, os.path.join(wv1, "out"))
    fv1 = (planv1.get("assumptions") or [])
    min_n = next((a for a in fv1 if a.get("check") == "min_group_n"), {})
    add("V1 假设门禁真的设闸：两组各 2 例报 Welch t → assumption_gate 硬伤 + rc2",
        rcv1a == 2 and "assumption_gate" in rv1a["failed_hard"]
        and min_n.get("ok") is False
        and rv1a["assumption_gate"]["passed"] is False
        and any("min n=2" in r or "n=2" in r for r in rv1a["assumption_gate"]["reasons"]),
        {"rc": rcv1a, "hard": rv1a["failed_hard"],
         "plan_min_group_n": min_n, "gate": rv1a["assumption_gate"]["reasons"]})

    # V1 的另一半：analysis 自己把假设判为 ok=false 时也必须拦
    wv1b = fresh()
    prepare(wv1b, input_dir=EX)
    a_v1b = copy.deepcopy(BASE)
    a_v1b["assumptions"] = [{"name": "min_group_n", "ok": False, "note": "自报不满足"},
                            {"name": "missing_rate", "ok": False, "note": "自报缺失率 60%"}]
    json.dump(a_v1b, open(os.path.join(wv1b, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv1b, rv1b = assemble(wv1b, os.path.join(wv1b, "out"))
    add("V1b 假设门禁读 analysis 自报的 ok=false：即使数据看上去没问题也拦下",
        rcv1b == 2 and "assumption_gate" in rv1b["failed_hard"]
        and len(rv1b["assumption_gate"]["reasons"]) >= 2,
        {"rc": rcv1b, "hard": rv1b["failed_hard"], "reasons": rv1b["assumption_gate"]["reasons"]})

    # V1 的第三面：降级到非参数检验就能放行（门禁不是"一律判死"）
    wv1c = fresh()
    prepare(wv1c, input_dir=FIX["n2"])
    a_v1c = desc_only_analysis()
    a_v1c["test"] = {"name": "mann_whitney_u", "groups": ["A", "B"], "alpha": 0.05,
                     "statistic": 0.0, "p_value": 0.31731050786291415,
                     "ci_note": ("Mann-Whitney U 不适用均值差置信区间；"
                                 "U=0 表示两组观测完全分离，样本量太小无法给出可靠区间"),
                     "effect_size_note": "非参数检验不适用 Cohen's d；改报 rank-biserial 需样本量",
                     "multiple_comparison": {"corrected": False, "method": "none",
                                             "note": "仅两组"}}
    json.dump(a_v1c, open(os.path.join(wv1c, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv1c, rv1c = assemble(wv1c, os.path.join(wv1c, "out"))
    add("V1c 门禁可绕过而非一刀切：同一个小样本改用 mann_whitney_u 即放行",
        rcv1c == 0 and "assumption_gate" not in rv1c["failed_hard"]
        and rv1c["checks"][[c["check"] for c in rv1c["checks"]].index("assumption_gate")]["status"]
        == "pass",
        {"rc": rcv1c, "hard": rv1c["failed_hard"], "test": rv1c["result"]["test"],
         "mw_recompute": rv1c["recompute"].get("recomputed")})

    # ---- V2【高】P 值必须复算；包自带示例的 P 值已修正 ----
    add("V2 P 值纳入复算：示例的 P 值（1.5978e-06）通过独立复算",
        (res["recompute"].get("p_value") or {}).get("checked") is True
        and abs(res["recompute"]["p_value"]["recomputed"] - 1.597804604269867e-06) < 1e-14
        and res["recompute"]["p_value"]["delta_rel"] <= 0.10,
        res["recompute"].get("p_value"))

    m_v2 = copy.deepcopy(BASE)
    m_v2["test"]["p_value"] = 2.2e-06           # 修好之前示例里那个错的 P 值
    wv2 = with_analysis(m_v2)
    rcv2, rv2 = assemble(wv2, os.path.join(wv2, "out"))
    add("V2b 错的 P 值（旧的 2.2e-06）被判硬伤 + rc2（这就是原示例的缺陷）",
        rcv2 == 2 and "p_value_recomputes" in rv2["failed_hard"]
        and rv2["recompute"]["p_value"]["delta_rel"] > 0.10,
        {"rc": rcv2, "hard": rv2["failed_hard"],
         "reported": rv2["recompute"]["p_value"]["reported"],
         "recomputed": rv2["recompute"]["p_value"]["recomputed"],
         "delta_rel": rv2["recompute"]["p_value"]["delta_rel"]})
    ex = json.load(open(os.path.join(EX, "analysis.example.json"), encoding="utf-8-sig"))
    add("V2c 包自带示例已改对：p_value 与独立复算值一致（不再是 2.2e-06）",
        abs(K.num(ex["test"]["p_value"]) - 1.597804604269867e-06) < 1e-11
        and ex["test"]["p_value"] != 2.2e-06,
        {"example_p": ex["test"]["p_value"],
         "independent": 1.597804604269867e-06})

    # ---- V3【高】p_note / 小样本策略必须在产物里可见 ----
    # V3 用**复算通过**的小样本场景（报的 t 与数据一致），这样产出的才是"小样本但
    # 统计量算对了"的正常路径 —— 门禁照样判死，p_note 也要照样可见。
    wv3 = fresh()
    rcv3p, planv3 = prepare(wv3, input_dir=FIX["n2"])
    a_v3 = {
        "missing_policy": "none",
        "test": {"name": "welch_t", "groups": ["A", "B"], "alpha": 0.05,
                 "statistic": -2.8284, "p_value": 0.10557280900008408,
                 "effect_size": {"name": "cohens_d", "value": -2.82842712474619},
                 "ci": {"level": 0.95, "low": -5.042434922296538,
                        "high": 1.0424349222965383},
                 "multiple_comparison": {"corrected": False, "method": "none",
                                         "note": "仅两组"}},
        "assumptions": [{"name": "min_group_n", "ok": False,
                         "note": "组内 n=2 < 5，不宜做参数检验"},
                        {"name": "missing_rate", "ok": True, "note": "无缺失"}],
        "conclusion": "两组观测值不同（观察性、样本极小，只作关联性描述）",
    }
    json.dump(a_v3, open(os.path.join(wv3, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv3, rv3 = assemble(wv3, os.path.join(wv3, "out"))
    md3 = open(os.path.join(wv3, "out", "analysis.md"), encoding="utf-8").read()
    rep3 = open(os.path.join(wv3, "out", "report.md"), encoding="utf-8").read()
    blobs3 = json.dumps(rv3, ensure_ascii=False)
    gate3 = C.field_content("assumption_gate", {"result": rv3, "plan": planv3,
                                                "analysis": a_v3, "contract": {}})
    add("V3 小样本 P 值策略在产物里可见：p_note/p_method/p_inference_ok 出现在 result 与 markdown",
        bool(rv3.get("p_note")) and rv3.get("p_method") == "t_distribution_exact"
        and rv3.get("p_inference_ok") is False
        and "精确" in (rv3.get("p_note") or "")
        and rv3["recompute"]["checked"] is True
        and "P 值" in md3 and "样本量" in md3
        and ("P 值" in rep3 or "精确" in rep3)
        and "p_note" in blobs3
        and (rv3.get("result") or {}).get("p_note") == rv3.get("p_note")
        and (gate3 or {}).get("passed") is False
        and "assumption_gate" in rv3["failed_hard"],
        {"p_method": rv3.get("p_method"), "p_inference_ok": rv3.get("p_inference_ok"),
         "p_note": rv3.get("p_note"), "recompute_checked": rv3["recompute"]["checked"],
         "in_analysis_md": "样本量" in md3, "in_report_md": "P 值" in rep3,
         "in_result_sub": (rv3.get("result") or {}).get("p_note") is not None,
         "gate_passed": (gate3 or {}).get("passed"),
         "hard": rv3["failed_hard"]})
    add("V3b 小样本与门禁同时进 uncertainties（不看 markdown 也能看到）",
        any("样本量" in u or "df" in u for u in rv3.get("uncertainties", []))
        and any("门禁" in u for u in rv3.get("uncertainties", [])),
        {"uncertainties": rv3.get("uncertainties")})

    # ---- V4【高】合同字段与规范根键同名时不得覆盖根字段 ----
    wv4 = fresh()
    rcv4prep, planv4 = prepare(wv4, input_dir=FIX["contract_collide"])
    json.dump(BASE, open(os.path.join(wv4, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv4, rv4 = assemble(wv4, os.path.join(wv4, "out"))
    raw4 = json.load(open(os.path.join(wv4, "out", "result.json"), encoding="utf-8-sig"))
    add("V4 规范根键不被合同字段覆盖：case_id/status/result/checks 仍是原来的类型",
        isinstance(raw4.get("case_id"), str) and raw4["case_id"] == "t-collide"
        and isinstance(raw4.get("status"), str) and raw4["status"] in ("ok", "partial", "blocked")
        and isinstance(raw4.get("result"), dict) and "statistic" in raw4["result"]
        and isinstance(raw4.get("checks"), list)
        and isinstance(raw4.get("conclusion"), str)
        and len(raw4.get("contract_root_keys_protected") or []) >= 4
        and len(raw4.get("contract_field_conflicts") or []) >= 4,
        {"case_id_type": type(raw4.get("case_id")).__name__,
         "status_type": type(raw4.get("status")).__name__,
         "result_has_statistic": isinstance(raw4.get("result"), dict)
         and "statistic" in raw4["result"],
         "checks_is_list": isinstance(raw4.get("checks"), list),
         "protected": raw4.get("contract_root_keys_protected"),
         "conflicts": [c["field"] for c in (raw4.get("contract_field_conflicts") or [])]})
    add("V4b 被挤开的合同值改放子对象并如实记录冲突（没有静默丢弃）",
        isinstance(raw4.get("contract_field_values"), dict)
        and "case_id" in raw4["contract_field_values"]
        and "status" in raw4["contract_field_values"]
        and all("moved_to" in c and "reason" in c
                for c in raw4["contract_field_conflicts"]),
        {"nested_keys": sorted((raw4.get("contract_field_values") or {}).keys()),
         "sample_conflict": (raw4.get("contract_field_conflicts") or [{}])[0]})
    add("V4c 根结构完好时自身核验不谎报：contract_fields_present 通过且 status 非 blocked",
        rcv4 == 0 and rv4["status"] in ("ok", "partial")
        and "contract_fields_present" not in rv4["failed_hard"]
        and any(c["check"] == "contract_fields_present" and c["status"] == "pass"
                for c in rv4["checks"]),
        {"rc": rcv4, "status": rv4["status"], "hard": rv4["failed_hard"]})
    add("V4d 重复填充不把合同字段误当根键：非根键的合同字段必须原位在根上、不进子对象",
        isinstance(raw4.get("results_table"), dict) and "columns" in raw4["results_table"]
        and all(f["status"] == "conflict_kept"
                for f in raw4["contract_fields"] if f["field"] != "results_table")
        and raw4["contract_fields"][-1]["field"] == "results_table"
        and raw4["contract_fields"][-1]["status"] == "filled",
        {"root_contract_fields": [f["field"] + ":" + f["status"]
                                  for f in raw4["contract_fields"]],
         "nested_keys": sorted((raw4.get("contract_field_values") or {}).keys()),
         "results_table_at_root": isinstance(raw4.get("results_table"), dict),
         "results_table_has_columns": isinstance(raw4.get("results_table"), dict)
         and "columns" in raw4["results_table"]})

    # ---- V5【高】task.md 必须真的读 ----
    wv5 = fresh()
    v5dir = tempfile.mkdtemp(prefix="stats-taskmd-")
    shutil.copytree(EX, v5dir, dirs_exist_ok=True)
    with open(os.path.join(v5dir, "task.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# 任务\n请做两组比较。结果写到 /app/output 下的 result.json，"
                "必须带 case_id，声明 output_contract 的每个字段。\n"
                "缺失值不得插补；不得推断总体统计量。样本量不足时改用非参数方法。\n")
    rcv5prep, planv5 = prepare(wv5, input_dir=v5dir)
    tmv5 = planv5.get("task_md") or {}
    add("V5 真读 task.md：plan 里带文件名/sha256/全文/命中的约束",
        rcv5prep == 0 and tmv5.get("found") is True and tmv5.get("file") == "task.md"
        and len(tmv5.get("sha256") or "") == 64
        and "/app/output" in (tmv5.get("content") or "")
        and "必须带 case_id" in (tmv5.get("constraints_mentioned") or [])
        and "不得插补缺失值" in (tmv5.get("constraints_mentioned") or []),
        {"found": tmv5.get("found"), "file": tmv5.get("file"),
         "sha256_head": (tmv5.get("sha256") or "")[:16],
         "constraints": tmv5.get("constraints_mentioned")})

    json.dump(BASE, open(os.path.join(wv5, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv5, rv5 = assemble(wv5, os.path.join(wv5, "out"))
    add("V5b task.md 被读进交付物：result.json 的 task 字段带正文与约束清单",
        rcv5 == 0 and (rv5.get("task") or {}).get("file") == "task.md"
        and "/app/output" in str((rv5.get("task") or {}).get("content"))
        and bool((rv5.get("task") or {}).get("constraints_mentioned"))
        and (rv5.get("task_md") or {}).get("found") is True,
        {"task_field_keys": sorted((rv5.get("task") or {}).keys()),
         "constraints": (rv5.get("task") or {}).get("constraints_mentioned")})

    wv5c = fresh()
    prepare(wv5c, input_dir=EX)          # examples 下没有 task.md
    json.dump(BASE, open(os.path.join(wv5c, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv5c, rv5c = assemble(wv5c, os.path.join(wv5c, "out"))
    add("V5c task.md 缺失时如实记录（列出找过的位置 + 写进 uncertainties），不假装读过",
        rcv5c == 0 and (rv5c.get("task_md") or {}).get("found") is False
        and bool((rv5c.get("task_md") or {}).get("searched"))
        and (rv5c.get("task") or {}).get("found") is False
        and any("task.md" in u for u in rv5c.get("uncertainties", []))
        and any(c["check"] == "task_md_recorded" and c["status"] == "pass"
                for c in rv5c["checks"]),
        {"task_md": {k: v for k, v in (rv5c.get("task_md") or {}).items() if k != "content"},
         "uncertainty_hit": [u for u in rv5c.get("uncertainties", []) if "task.md" in u][:1]})

    # ---- V6【高】改检验名不能绕过复算门禁 ----
    wv6 = fresh()
    prepare(wv6, input_dir=EX)
    a_v6 = copy.deepcopy(BASE)
    a_v6["test"]["name"] = "student_t"
    a_v6["test"]["statistic"] = 999.0            # 验收员就这么绕过了门禁
    json.dump(a_v6, open(os.path.join(wv6, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv6, rv6 = assemble(wv6, os.path.join(wv6, "out"))
    add("V6 改检验名为 student_t 带 statistic=999 → 复算门禁照样判死（不再只有 welch_t 被查）",
        rcv6 == 2 and "statistic_recomputes" in rv6["failed_hard"]
        and rv6["recompute"]["checked"] is True
        and rv6["recompute"]["test"] == "student_t"
        and abs(rv6["recompute"]["recomputed"] - 999.0) > 0.05,
        {"rc": rcv6, "hard": rv6["failed_hard"], "recompute": {
            "test": rv6["recompute"]["test"], "recomputed": rv6["recompute"]["recomputed"],
            "reported": rv6["recompute"]["reported"], "delta": rv6["recompute"]["delta"]}})

    add("V6b 受控词表里每一种推断检验都有复算实现（没有留下后门）",
        set(K.SUPPORTED_INFERENCE) == {t for t in K.TESTS if t != "descriptive_only"},
        {"supported": sorted(K.SUPPORTED_INFERENCE),
         "TESTS": sorted(K.TESTS)})

    wv6c = fresh()
    prepare(wv6c, input_dir=FIX["two_cat"])
    a_v6c = desc_only_analysis()
    a_v6c["test"] = {"name": "chi_square", "category_key": "site", "alpha": 0.05,
                     "statistic": 12.0, "p_value": 0.5,
                     "multiple_comparison": {"corrected": False, "method": "none",
                                             "note": "单个 2×3 表"}}
    json.dump(a_v6c, open(os.path.join(wv6c, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv6c, rv6c = assemble(wv6c, os.path.join(wv6c, "out"))
    add("V6c 卡方也真的复算：报 12.0 与数据算出的卡方不符 → 硬伤 + rc2",
        rcv6c == 2 and "statistic_recomputes" in rv6c["failed_hard"]
        and rv6c["recompute"]["statistic_key"] == "chi2"
        and (rv6c["recompute"]["columns_used"] or {}).get("category_key") == "site",
        {"rc": rcv6c, "hard": rv6c["failed_hard"],
         "recompute": {"key": rv6c["recompute"]["statistic_key"],
                       "recomputed": rv6c["recompute"]["recomputed"],
                       "reported": rv6c["recompute"]["reported"],
                       "columns_used": rv6c["recompute"]["columns_used"]}})

    # ---- V7【高】真实无表头文件不许被静默误读 ----
    wv7 = fresh()
    rcv7prep, planv7 = prepare(wv7, input_dir=FIX["iris_headerless"])
    notv7 = planv7.get("notation") or {}
    pv7 = planv7.get("provenance") or {}
    add("V7 无表头文件被如实判定：不丢首行（150 行）、不用数据值当列名",
        rcv7prep == 0 and notv7.get("has_header") is False
        and notv7.get("notation") == "no_header"
        and planv7["data"]["rows"] == 150
        and pv7.get("row_count_match") is True
        and notany_num(planv7["data"]["columns"]),
        {"rows": planv7["data"]["rows"], "has_header": notv7.get("has_header"),
         "notation": notv7.get("notation"), "columns": planv7["data"]["columns"],
         "reason": notv7.get("reason"), "family": pv7.get("dataset_family")})
    add("V7b 无表头数据也识别出数据集与变体：不发散成「未知来源」",
        pv7.get("dataset_family") == "iris"
        and (pv7.get("variant") or {}).get("variant") == "fisher_uncorrected"
        and pv7.get("header_source"),
        {"family": pv7.get("dataset_family"),
         "variant": (pv7.get("variant") or {}).get("variant"),
         "header_source": pv7.get("header_source")})

    json.dump(desc_only_analysis(), open(os.path.join(wv7, "analysis.json"), "w",
                                         encoding="utf-8"), ensure_ascii=False)
    rcv7, rv7 = assemble(wv7, os.path.join(wv7, "out"))
    df7 = rv7.get("data_format") or {}
    add("V7c 无表头这件事写进交付物：uncertainties + data_format 字段都写明",
        rcv7 == 0 and any("没有表头" in u for u in rv7.get("uncertainties", []))
        and df7.get("has_header") is False and df7.get("notation") == "no_header"
        and df7.get("delimiter") == "comma" and bool(df7.get("reason"))
        and df7.get("rows_used_as_data") == 150,
        {"uncertainty_hit": [u for u in rv7.get("uncertainties", []) if "表头" in u][:1],
         "data_format": df7})

    wv7b = fresh()
    rcv7bprep, planv7b = prepare(wv7b, input_dir=FIX["iris_headerless_indexed"])
    add("V7d 无表头 + API 风格列指示（group_index/value_index）按列位置解析成功",
        rcv7bprep == 0 and planv7b["data"]["guessed_group_key"] == "class"
        and planv7b["data"]["guessed_value_key"] == "petal_length"
        and (planv7b.get("column_resolution") or {}).get("how", "").startswith("按 case.json"),
        {"group": planv7b["data"]["guessed_group_key"],
         "value": planv7b["data"]["guessed_value_key"],
         "resolution": planv7b.get("column_resolution"),
         "groups": {g: s["n"] for g, s in (planv7b.get("descriptives") or {}).items()}})

    wv7c = fresh()
    rcv7cprep, planv7c = prepare(wv7c, input_dir=EX)   # 有表头的常规文件
    add("V7e 有表头的普通文件不受影响（未误判为无表头）",
        rcv7cprep == 0 and planv7c["data"]["rows"] == 41
        and (planv7c.get("notation") or {}).get("has_header") is True,
        {"rows": planv7c["data"]["rows"],
         "notation": (planv7c.get("notation") or {}).get("notation")})

    # ---- V8【中高】同义字段名不算"同一坨数据冒充" ----
    wv8 = fresh()
    rcv8prep, planv8 = prepare(wv8, input_dir=FIX["synonyms"])
    json.dump(BASE, open(os.path.join(wv8, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv8, rv8 = assemble(wv8, os.path.join(wv8, "out"))
    cf8 = {c["check"]: c for c in rv8["checks"]}
    add("V8 同义字段名（results_table/summary_table 等）不再被误杀：合同字段核验通过、rc0",
        rcv8 == 0 and rv8["status"] == "ok"
        and cf8["contract_fields_present"]["status"] == "pass"
        and "同义" in cf8["contract_fields_present"]["detail"],
        {"rc": rcv8, "status": rv8["status"],
         "detail": cf8["contract_fields_present"]["detail"][:300]})
    add("V8b 同义字段各自都被如实填上（结果表 / 缺失策略 / P 值复算），来源正确",
        isinstance(rv8.get("results_table"), dict) and "columns" in rv8["results_table"]
        and isinstance(rv8.get("summary_table"), dict)
        and (rv8.get("missing_data_policy") or {}).get("missing_policy") == "complete_case"
        and isinstance(rv8.get("p_recompute"), dict)
        and (rv8.get("p_recompute") or {}).get("recomputed") is not None
        and isinstance(rv8.get("p_value_recompute"), dict)
        and (rv8.get("p_value_recompute") or {}).get("recomputed") is not None,
        {"results_table_keys": sorted((rv8.get("results_table") or {}).keys()),
         "summary_table_is_dict": isinstance(rv8.get("summary_table"), dict),
         "missing_data_policy": rv8.get("missing_data_policy"),
         "p_recompute_ok": (rv8.get("p_recompute") or {}).get("recomputed") is not None,
         "p_value_recompute_ok": (rv8.get("p_value_recompute") or {}).get("recomputed") is not None})
    add("V8d 同名与规范根键撞车时仍按 V4 保护（missing_policy 是规范根键，值改放子对象）",
        isinstance(rv8.get("missing_policy"), str)
        and isinstance((rv8.get("contract_field_values") or {}).get("missing_policy"), dict)
        and any(c["field"] == "missing_policy"
                for c in (rv8.get("contract_field_conflicts") or [])),
        {"root_missing_policy": rv8.get("missing_policy"),
         "nested": sorted((rv8.get("contract_field_values") or {}).keys()),
         "conflicts": [c["field"] for c in (rv8.get("contract_field_conflicts") or [])]})

    wv8b = fresh()
    prepare(wv8b, input_dir=FIX["sameblob"])
    a_v8b = copy.deepcopy(BASE)
    a_v8b["output_contract_values"] = {k: {"blob": 1} for k in
                                       ("data_source", "verification", "environment",
                                        "uncertainty")}
    json.dump(a_v8b, open(os.path.join(wv8b, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv8b, rv8b = assemble(wv8b, os.path.join(wv8b, "out"))
    add("V8c 防伪机制对**真造假**仍然生效：不同语义类的字段全填成同一坨 → 硬失败",
        rcv8b == 2 and "contract_fields_present" in rv8b["failed_hard"],
        {"rc": rcv8b, "hard": rv8b["failed_hard"],
         "detail": [c["detail"] for c in rv8b["checks"]
                    if c["check"] == "contract_fields_present"]})

    # ============================ O 名单一致性 ============================
    hard_names = {c["check"] for c in res["checks"] if c["hard"]}
    add("O1 硬核验名单 HARD 与实际跑出来的硬项一致（文档不是写歪的）",
        hard_names == set(asmm.HARD),
        {"listed_only": sorted(set(asmm.HARD) - hard_names),
         "actual_only": sorted(hard_names - set(asmm.HARD))})

    # ---- V9【新·非本次引入】单例组不许崩溃，且不许留下看不出崩过的 result.json ----
    wv9 = fresh()
    rcv9p, planv9 = prepare(wv9, input_dir=FIX["single_member"])
    d9 = planv9.get("descriptives") or {}
    a_v9 = {
        "missing_policy": "none",
        "test": {"name": "welch_t", "groups": ["A", "B"], "alpha": 0.05,
                 "statistic": -1.0, "p_value": 0.5,
                 "effect_size": {"name": "cohens_d", "value": -0.5},
                 "ci": {"level": 0.95, "low": -3.0, "high": 1.0},
                 "multiple_comparison": {"corrected": False, "method": "none", "note": "仅两组"}},
        "assumptions": [{"name": "min_group_n", "ok": False, "note": "A 组只有 1 例"},
                        {"name": "missing_rate", "ok": True, "note": "无缺失"}],
        "conclusion": "两组不同（观察性）",
    }
    json.dump(a_v9, open(os.path.join(wv9, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv9, rv9, err9 = assemble_raw(wv9, os.path.join(wv9, "out"))
    out9 = os.path.join(wv9, "out")
    md9 = os.path.join(out9, "analysis.md")
    raw9 = json.load(open(os.path.join(out9, "result.json"), encoding="utf-8-sig")) \
        if os.path.exists(os.path.join(out9, "result.json")) else {}
    add("V9 单例组不崩溃：rc=2（不是 rc=1 的 TypeError），且六个产物齐全、analysis.md 生成",
        rcv9 == 2 and "Traceback" not in err9 and not err9.strip()
        and all(os.path.exists(os.path.join(out9, f)) for f in
                ("result.json", "verification.json", "analysis.md",
                 "results-table.csv", "recompute.json", "report.md")),
        {"rc": rcv9, "stderr": err9.strip()[-200:] or "(空)",
         "products": sorted(os.listdir(out9)) if os.path.isdir(out9) else [],
         "plan_A_n": (d9.get("A") or {}).get("n"), "plan_A_sd": (d9.get("A") or {}).get("sd")})
    add("V9b 单例组如实降级：single_member_group_handled 硬伤 + 门禁写明 sd 未定义",
        "single_member_group_handled" in rv9.get("failed_hard", [])
        and rv9.get("assumption_gate", {}).get("passed") is False
        and any("n=1" in r or "标准差未定义" in r
                for r in (rv9.get("assumption_gate", {}).get("reasons") or []))
        and rv9.get("status") == "blocked",
        {"hard": rv9.get("failed_hard"), "status": rv9.get("status"),
         "gate": rv9.get("assumption_gate", {}).get("reasons")})
    add("V9c 单例组的 sd 不被印成 0 或崩掉：表格与 markdown 都写「未定义」并给出说明",
        "undefined(n=1)" in open(os.path.join(out9, "results-table.csv"),
                                 encoding="utf-8").read()
        and "不可计算" in open(md9, encoding="utf-8").read()
        and (d9.get("A") or {}).get("sd") is None,
        {"csv": open(os.path.join(out9, "results-table.csv"), encoding="utf-8").read().strip(),
         "md_has_note": "不可计算" in open(md9, encoding="utf-8").read()})
    add("V9d 不许留下误导性 result.json：状态是 blocked 且硬伤已列全（旧版残留 partial/空硬伤）",
        raw9.get("status") == "blocked" and bool(raw9.get("failed_hard"))
        and raw9.get("reason") is None,
        {"status": raw9.get("status"), "hard": raw9.get("failed_hard"),
         "reason": raw9.get("reason")})

    # V9 的另一半：降级到 descriptive_only 要能放行（不是一律判死）
    a_v9b = {"missing_policy": "none",
             "test": {"name": "descriptive_only", "alpha": 0.05,
                      "multiple_comparison": {"corrected": False, "method": "none",
                                              "note": "无多重比较"}},
             "assumptions": [{"name": "min_group_n", "ok": False, "note": "A 组只有 1 例"},
                             {"name": "missing_rate", "ok": True, "note": "无缺失"}],
             "conclusion": "仅报告描述统计；A 组 1 例，标准差不可计算（观察性）"}
    json.dump(a_v9b, open(os.path.join(wv9, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv9b, rv9b, err9b = assemble_raw(wv9, os.path.join(wv9, "out2"))
    add("V9e 单例组可降级而非一刀切：descriptive_only → rc0、无硬伤",
        rcv9b == 0 and rv9b.get("status") == "ok" and not rv9b.get("failed_hard"),
        {"rc": rcv9b, "status": rv9b.get("status"), "hard": rv9b.get("failed_hard")})

    # 未预期异常也不能留下"看不出崩过"的结果文件（V9 的兜底）
    wv9c = fresh()
    rcv9cp, planv9c = prepare(wv9c, input_dir=FIX["n2"])
    json.dump({"missing_policy": "none",
               "test": {"name": "welch_t", "groups": ["A", "B"],
                        "statistic": "not-a-number-format",
                        "p_value": 0.5}},
              open(os.path.join(wv9c, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv9c, rv9c, err9c = assemble_raw(wv9c, os.path.join(wv9c, "out"))
    add("V9f 任何未处理异常都留下「失败记录」而不是沉默的乐观结果",
        rcv9c in (1, 2) and (rv9c.get("status") in ("failed", "blocked")
                             or "internal_error" in json.dumps(rv9c, ensure_ascii=False))
        and rv9c.get("status") != "partial",
        {"rc": rcv9c, "status": rv9c.get("status"),
         "reason": rv9c.get("reason"), "error": rv9c.get("error")})

    # ---- V10【最严重·上一轮修复自己引入】卡方 P 值必须用卡方上尾 ----
    wv10 = fresh()
    rcv10p, planv10 = prepare(wv10, input_dir=FIX["chi2_table"])
    rows10 = json.load(open(os.path.join(wv10, "data.json"), encoding="utf-8-sig"))["rows"]
    ref10, err10 = K.recompute_statistic("chi_square", rows10, "cohort", "score",
                                         {"category_key": "site"})
    chi10, df10 = ref10["statistic"], ref10["df"]
    # 独立闭式解（df=1 时 χ² 上尾 = erfc(sqrt(χ²/2))），不 import 本包原语
    p_ref_closed = math.erfc(math.sqrt(chi10 / 2.0))
    p_wrong = _m.betai(df10 / 2.0, 0.5, df10 / (df10 + chi10))     # 旧代码的错公式
    add("V10 卡方 P 值用对分布：与独立闭式解 erfc(√(χ²/2)) 逐位一致，且不再是 t 双侧公式的值",
        abs(ref10["p_two_sided"] - p_ref_closed) < 1e-15
        and abs(ref10["p_two_sided"] - p_wrong) > 1e-3
        and abs(chi10 - 15.428571428571427) < 1e-9 and df10 == 1,
        {"chi2": chi10, "df": df10, "p_package": ref10["p_two_sided"],
         "p_closed_form": p_ref_closed, "p_old_wrong_formula": p_wrong,
         "table": ref10["table"],
         "delta_vs_wrong": abs(ref10["p_two_sided"] - p_wrong)})

    base10 = {"missing_policy": "none",
              "test": {"name": "chi_square", "category_key": "site", "alpha": 0.05,
                       "statistic": round(chi10, 6), "p_value": p_ref_closed,
                       "effect_size": {"name": "cramers_v", "value": ref10["aux"]["cramers_v"]},
                       "ci_note": "卡方检验没有均值差区间；对应效应量是 Cramér's V",
                       "multiple_comparison": {"corrected": False, "method": "none",
                                               "note": "单个 2×2 表"}},
              "assumptions": [{"name": "min_group_n", "ok": True, "note": "各格 ≥ 5"},
                              {"name": "missing_rate", "ok": True, "note": "无缺失"},
                              {"name": "normality_hint", "ok": True, "note": "卡方不要求正态"}],
              "conclusion": "cohort 与 site 存在关联（观察性，关联性证据）"}
    json.dump(base10, open(os.path.join(wv10, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv10a, rv10a, _e = assemble_raw(wv10, os.path.join(wv10, "out_ok"))
    add("V10b 报【正确】卡方 P 值 → 放行（rc0、p_value_recomputes 通过）",
        rcv10a == 0 and rv10a.get("status") == "ok"
        and "p_value_recomputes" not in rv10a.get("failed_hard", [])
        and (rv10a.get("p_recompute") or {}).get("method") == "chi2_upper_tail_exact"
        and abs((rv10a.get("p_recompute") or {}).get("delta_rel", 9)) < 1e-9,
        {"rc": rcv10a, "status": rv10a.get("status"),
         "hard": rv10a.get("failed_hard"), "p_recompute": rv10a.get("p_recompute"),
         "p_note": rv10a.get("p_note")})

    bad10 = copy.deepcopy(base10)
    bad10["test"]["p_value"] = p_wrong
    json.dump(bad10, open(os.path.join(wv10, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcv10b, rv10b, _e = assemble_raw(wv10, os.path.join(wv10, "out_bad"))
    add("V10c 报【旧代码那个错误】卡方 P 值 → 判死（rc2 + p_value_recomputes 硬伤）",
        rcv10b == 2 and "p_value_recomputes" in rv10b.get("failed_hard", [])
        and (rv10b.get("p_recompute") or {}).get("delta_rel", 0) > 100,
        {"rc": rcv10b, "hard": rv10b.get("failed_hard"),
         "p_recompute": rv10b.get("p_recompute")})

    # 七种检验各自的 p 分布登记表（防"下一个检验再踩同一个坑"）
    dist_table = {
        "welch_t": "t_twosided", "student_t": "t_twosided",
        "pearson_r": "t_twosided", "spearman_rho": "t_twosided",
        "anova_oneway": "f_upper", "chi_square": "chi2_upper",
        "mann_whitney_u": "exact_or_normal_approx",
    }
    got_table = {
        "welch_t": "t_twosided" if abs(_m.t_two_sided_p(2.0, 10.0)
                                       - _m.betai(5.0, 0.5, 10.0 / 14.0)) < 1e-15 else "?",
        "student_t": "t_twosided",
        "pearson_r": "t_twosided",
        "spearman_rho": "t_twosided",
        "anova_oneway": "f_upper" if abs(
            _m.anova_oneway([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])["p_two_sided"]
            - _m.betai(4 / 2.0, 1 / 2.0, 4.0 / (4.0 + 1.0 * 13.5))) < 1e-9 else "?",
        "chi_square": "chi2_upper",
        "mann_whitney_u": "exact_or_normal_approx",
    }
    add("V10d 七种检验的 p 分布逐一对账（t 双侧 / F 上尾 / 卡方上尾 / 穷举或正态近似）",
        got_table == dist_table
        and abs(_m.chi2_upper_p(3.841458820694124, 1) - 0.05) < 1e-12
        and abs(_m.chi2_upper_p(5.991464547107979, 2) - 0.05) < 1e-12
        and abs(_m.chi2_upper_p(15.50731305586545, 8) - 0.05) < 1e-12
        and abs(_m.chi2_upper_p(2.0, 2) - math.exp(-1)) < 1e-14
        and abs(_m.gammaq(0.5, 2.0) - math.erfc(math.sqrt(2.0))) < 1e-14,
        {"table": got_table, "closed_forms_checked":
         {"chi2 3.8415/df1": _m.chi2_upper_p(3.841458820694124, 1),
          "chi2 5.9915/df2": _m.chi2_upper_p(5.991464547107979, 2),
          "chi2 15.5073/df8": _m.chi2_upper_p(15.50731305586545, 8),
          "chi2 2/df2 vs exp(-1)": _m.chi2_upper_p(2.0, 2)}})

    # ---- V-非阻塞项：口径同步（ANOVA / 卡方 / 相关不得"有数字即过"）----
    wnb = fresh()
    prepare(wnb, input_dir=FIX["two_cat"])
    a_nb = copy.deepcopy(desc_only_analysis())
    a_nb["test"] = {"name": "anova_oneway", "alpha": 0.05, "p_value": 0.01,
                    "effect_size": {"name": "eta_squared", "value": 0.3},
                    "multiple_comparison": {"corrected": False, "method": "none", "note": "单因素"}}
    json.dump(a_nb, open(os.path.join(wnb, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcnb, rnb, _e = assemble_raw(wnb, os.path.join(wnb, "out"))
    ck_nb = {c["check"]: c for c in rnb.get("checks", [])}
    add("NB1 口径同步：ANOVA 报 η²（无均值差区间）不再被 ci_present 判死，而是走口径说明",
        "ci_present" not in rnb.get("failed_hard", [])
        and ck_nb.get("ci_present", {}).get("status") == "pass"
        and ck_nb.get("effect_size_name_matches_test", {}).get("status") == "pass"
        and "口径" in ck_nb.get("ci_present", {}).get("detail", ""),
        {"ci_detail": ck_nb.get("ci_present", {}).get("detail"),
         "es_detail": ck_nb.get("effect_size_name_matches_test", {}).get("detail"),
         "hard": rnb.get("failed_hard")})

    wnb2 = fresh()
    prepare(wnb2, input_dir=FIX["two_cat"])
    a_nb2 = copy.deepcopy(a_nb)
    a_nb2["test"] = {"name": "anova_oneway", "alpha": 0.05, "p_value": 0.01,
                     "effect_size": {"name": "cohens_d", "value": 0.3},
                     "multiple_comparison": {"corrected": False, "method": "none", "note": "x"}}
    json.dump(a_nb2, open(os.path.join(wnb2, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcnb2, rnb2, _e = assemble_raw(wnb2, os.path.join(wnb2, "out"))
    add("NB2 换了检验名却沿用旧效应量口径（ANOVA 报 Cohen's d）会被点名",
        "effect_size_name_matches_test" in rnb2.get("failed_soft", []),
        {"soft": rnb2.get("failed_soft"),
         "detail": [c["detail"] for c in rnb2.get("checks", [])
                    if c["check"] == "effect_size_name_matches_test"]})

    wnb3 = fresh()
    prepare(wnb3, input_dir=FIX["two_cat"])
    a_nb3 = copy.deepcopy(desc_only_analysis())
    a_nb3["test"] = {"name": "chi_square", "category_key": "site", "alpha": 0.05,
                     "p_value": 0.01,
                     "multiple_comparison": {"corrected": False, "method": "none", "note": "x"}}
    json.dump(a_nb3, open(os.path.join(wnb3, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcnb3, rnb3, _e = assemble_raw(wnb3, os.path.join(wnb3, "out"))
    add("NB3 卡方既不给区间也不给口径说明 → ci_present 仍判死（放宽不等于放弃）",
        "ci_present" in rnb3.get("failed_hard", []),
        {"hard": rnb3.get("failed_hard"),
         "ci_detail": [c["detail"] for c in rnb3.get("checks", [])
                       if c["check"] == "ci_present"]})

    # ---- 口径一致性：无 test 键也要声明假设（与 descriptive_only 同规则）----
    wnb4 = fresh()
    prepare(wnb4, input_dir=EX)
    a_nb4 = copy.deepcopy(BASE)
    a_nb4["test"] = {"name": "", "multiple_comparison": {"corrected": False,
                                                         "method": "none", "note": "x"}}
    a_nb4["assumptions"] = [{"name": "normality_hint", "ok": True, "note": "x"}]
    json.dump(a_nb4, open(os.path.join(wnb4, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcnb4, rnb4, _e = assemble_raw(wnb4, os.path.join(wnb4, "out"))
    add("NB4 口径一致：没有检验名但给了分析内容，也必须声明 min_group_n/missing_rate",
        "assumptions_checked" in rnb4.get("failed_hard", []),
        {"hard": rnb4.get("failed_hard"),
         "detail": [c["detail"] for c in rnb4.get("checks", [])
                    if c["check"] == "assumptions_checked"]})

    # ---- assumption_gate 也读 analysis 自报的 normality_hint=false ----
    wnb5 = fresh()
    prepare(wnb5, input_dir=EX)
    a_nb5 = copy.deepcopy(BASE)
    a_nb5["assumptions"] = [{"name": "min_group_n", "ok": True, "note": "20"},
                            {"name": "missing_rate", "ok": True, "note": "1/41"},
                            {"name": "normality_hint", "ok": False,
                             "note": "自报强偏态，不宜用参数检验"}]
    json.dump(a_nb5, open(os.path.join(wnb5, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcnb5, rnb5, _e = assemble_raw(wnb5, os.path.join(wnb5, "out"))
    add("NB5 假设门禁也读 analysis 自报的 normality_hint=false",
        "assumption_gate" in rnb5.get("failed_hard", [])
        and any("normality_hint" in r for r in
                (rnb5.get("assumption_gate", {}).get("reasons") or [])),
        {"hard": rnb5.get("failed_hard"),
         "gate": rnb5.get("assumption_gate", {}).get("reasons")})

    # ============================ R 第一轮评分修复回归（2026-12-17） ============================
    # R1 目标/分组选择：真实 case.json 形态（datasets/data 别名、caseId、task.md 线索）
    r_iris_dir = tempfile.mkdtemp(prefix="stats-r-iris-")
    shutil.copytree(FIX["iris"], r_iris_dir, dirs_exist_ok=True)
    json.dump({
        "caseId": "iris-real-like",
        "task": "比较三个物种在花瓣长度上的差异",
        "datasets": [{"name": "iris", "path": "materials/iris.csv", "role": "primary",
                      "target": "petal_length", "group_by": "species"}],
        "output_contract": ["case_id", "cleaned_table", "statistics", "figures", "report",
                            "rules", "evidence", "anomalies", "uncertainty", "row_counts"],
    }, open(os.path.join(r_iris_dir, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    wr1 = fresh()
    rcr1, planr1 = prepare(wr1, input_dir=r_iris_dir)
    json.dump(desc_only_analysis(), open(os.path.join(wr1, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcr1a, resr1 = assemble(wr1, os.path.join(wr1, "out"))
    r1_contract = ["case_id", "cleaned_table", "statistics", "figures", "report",
                   "rules", "evidence", "anomalies", "uncertainty", "row_counts"]
    r1_out = os.path.join(wr1, "out")
    add("R1 真实形态 case.json：datasets 别名选对 target/group、caseId 生效、list 合同归一化并全部落到根上",
        rcr1 == 0 and rcr1a == 0
        and planr1.get("case_id") == "iris-real-like"
        and planr1["data"]["guessed_group_key"] == "species"
        and planr1["data"]["guessed_value_key"] == "petal_length"
        and all(k in resr1 for k in r1_contract)
        and isinstance(resr1.get("sources"), list) and len(resr1["sources"]) >= 2
        and isinstance(resr1.get("uncertainty"), list)
        and isinstance(resr1.get("change_records"), list) and len(resr1["change_records"]) >= 3
        and isinstance(resr1.get("figures"), list) and len(resr1["figures"]) >= 1
        and all(os.path.exists(os.path.join(r1_out, f.get("file"))) for f in resr1["figures"])
        and isinstance(resr1.get("cleaned_table"), dict)
        and resr1["cleaned_table"].get("rows_out") == 150
        and os.path.exists(os.path.join(r1_out, "cleaned-table.csv"))
        and any(r.get("stage") == "contract" for r in resr1["change_records"]),
        {"case_id": planr1.get("case_id"), "group": planr1["data"]["guessed_group_key"],
         "value": planr1["data"]["guessed_value_key"], "rc": (rcr1, rcr1a),
         "status": resr1.get("status"),
         "root_missing": [k for k in r1_contract if k not in resr1],
         "sources": len(resr1.get("sources") or []),
         "figures": [f.get("file") for f in (resr1.get("figures") or []) if isinstance(f, dict)],
         "hard": resr1.get("failed_hard"), "soft": resr1.get("failed_soft")})

    r_con_dir = tempfile.mkdtemp(prefix="stats-r-con-")
    shutil.copytree(FIX["concrete"], r_con_dir, dirs_exist_ok=True)
    json.dump({"caseId": "concrete-real-like",
               "task": "对混凝土配合比与抗压强度的 1030 条记录做描述统计与相关性分析",
               "datasets": [{"path": "materials/concrete.csv", "role": "primary",
                             "target": "compressive_strength"}]},
              open(os.path.join(r_con_dir, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    wr1c = fresh()
    rcr1c, planr1c = prepare(wr1c, input_dir=r_con_dir)
    add("R1b Concrete 真实形态：datasets.target 选 compressive_strength，无分组线索不硬造分组列",
        rcr1c == 0 and planr1c.get("case_id") == "concrete-real-like"
        and planr1c["data"]["guessed_value_key"] == "compressive_strength"
        and planr1c["data"]["guessed_group_key"] is None,
        {"value": planr1c["data"]["guessed_value_key"],
         "group": planr1c["data"]["guessed_group_key"],
         "source": planr1c["data"].get("value_source")})

    r_wine_dir = tempfile.mkdtemp(prefix="stats-r-wine-")
    shutil.copytree(FIX["wine"], r_wine_dir, dirs_exist_ok=True)
    json.dump({"caseId": "wine-task-cue",
               "task": "比较三个 cultivar 类别在 alcohol 与 flavanoids 上的差异"},
              open(os.path.join(r_wine_dir, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    with open(os.path.join(r_wine_dir, "task.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("按 class 分组比较 alcohol 与 flavanoids。\n")
    wr1w = fresh()
    rcr1w, planr1w = prepare(wr1w, input_dir=r_wine_dir)
    add("R1c 数值编码分组列（Wine class=1/2/3）：任务写“按 class 分组”时可作分组列，目标取任务首个数值列 alcohol",
        rcr1w == 0 and planr1w["data"]["guessed_group_key"] == "class"
        and planr1w["data"]["guessed_value_key"] == "alcohol"
        and "task/task.md" in str(planr1w["data"].get("group_source"))
        and planr1w["data"].get("target_candidates", [])[:2] == ["alcohol", "flavanoids"],
        {"group": planr1w["data"]["guessed_group_key"],
         "value": planr1w["data"]["guessed_value_key"],
         "group_source": planr1w["data"].get("group_source"),
         "target_candidates": planr1w["data"].get("target_candidates")})

    r_wine2 = tempfile.mkdtemp(prefix="stats-r-wine2-")
    shutil.copytree(FIX["wine"], r_wine2, dirs_exist_ok=True)
    json.dump({"caseId": "wine-no-target", "task": "按 class 分组"},
              open(os.path.join(r_wine2, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    wr1w2 = fresh()
    rcr1w2, planr1w2 = prepare(wr1w2, input_dir=r_wine2)
    add("R1d 默认目标列绝不取分组列：只写“按 class 分组”时 value 回退到组外数值列（不是 class）",
        rcr1w2 == 0 and planr1w2["data"]["guessed_group_key"] == "class"
        and planr1w2["data"]["guessed_value_key"] not in (None, "class")
        and planr1w2["data"]["guessed_value_key"] == "proline",
        {"group": planr1w2["data"]["guessed_group_key"],
         "value": planr1w2["data"]["guessed_value_key"]})

    # R2 无表头 Wine（.data + 前导小数点）
    r_wl = tempfile.mkdtemp(prefix="stats-r-winehl-")
    os.makedirs(os.path.join(r_wl, "materials"), exist_ok=True)
    with open(os.path.join(r_wl, "materials", "wine.data"), "w", encoding="utf-8", newline="\n") as f:
        for row in FX.wine_rows():
            cells = []
            for v in row:
                s = str(v)
                if s.startswith("0."):
                    s = s[1:]
                elif s.startswith("-0."):
                    s = "-" + s[2:]
                cells.append(s)
            f.write(",".join(cells) + "\n")
    json.dump({"caseId": "wine-headerless", "task": "按 class 分组比较 alcohol 与 flavanoids"},
              open(os.path.join(r_wl, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    wr2 = fresh()
    rcr2, planr2 = prepare(wr2, input_dir=r_wl)
    n2 = planr2.get("notation") or {}
    add("R2 无表头 Wine（.data + 前导小数点 .28）：不丢首行 178 行、按目录命名、class 作分组、alcohol 作目标、缺失=0",
        rcr2 == 0 and n2.get("has_header") is False and planr2["data"]["rows"] == 178
        and planr2["data"]["columns"] == FX.WINE_COLUMNS
        and (planr2.get("provenance") or {}).get("dataset_family") == "wine"
        and planr2["data"]["guessed_group_key"] == "class"
        and planr2["data"]["guessed_value_key"] == "alcohol"
        and planr2["data"]["missing_by_column"].get("nonflavanoid_phenols") == 0
        and K.num(".28") == 0.28 and bool(T.NUM_RE.match(".28")),
        {"rows": planr2["data"]["rows"], "notation": n2.get("notation"),
         "columns": planr2["data"]["columns"],
         "group": planr2["data"]["guessed_group_key"],
         "value": planr2["data"]["guessed_value_key"],
         "missing_nonflav": planr2["data"]["missing_by_column"].get("nonflavanoid_phenols"),
         "rc": rcr2})

    # R3 SQLite 真实形态 + 选表避开 notes
    r_ws = tempfile.mkdtemp(prefix="stats-r-winesql-")
    shutil.copytree(FIX["sqlite_wine"], r_ws, dirs_exist_ok=True)
    json.dump({
        "caseId": "wine-sqlite-real-like",
        "task": "从 SQLite 读取 wine 表，比较三个 cultivar 类别在 alcohol 与 flavanoids 上的差异",
        "data": {"materials/wine.db": {"role": "primary", "table": "wine_samples",
                                        "group_by": ["class"]}},
        "output_contract": ["case_id", "cleaned_table", "statistics", "figures", "report",
                            "rules", "evidence", "anomalies", "uncertainty", "row_counts"],
    }, open(os.path.join(r_ws, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    wr3 = fresh()
    rcr3, planr3 = prepare(wr3, input_dir=r_ws)
    json.dump(desc_only_analysis(), open(os.path.join(wr3, "analysis.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcr3a, resr3 = assemble(wr3, os.path.join(wr3, "out"))
    prof_notes = {"name": "notes", "rows": 900, "columns": ["id", "body"], "columns_read": True,
                  "numeric_columns": 1, "error": None}
    prof_data = {"name": "wine", "rows": 178, "columns": ["class", "alcohol"], "columns_read": True,
                 "numeric_columns": 2, "error": None}
    chosen_tbl, why_tbl = DS.choose_sqlite_table([prof_notes, prof_data])
    add("R3 SQLite 真实形态：跳过 notes 说明表、按 data.table 选 wine_samples、list 合同归一化；选表避开 notes/readme",
        rcr3 == 0 and rcr3a == 0 and planr3["data"]["source_kind"] == "sqlite"
        and (planr3.get("provenance") or {}).get("trace", {}).get("table") == "wine_samples"
        and (planr3.get("provenance") or {}).get("trace", {}).get("tables_available")
        == ["provenance_notes", "wine_samples"]
        and planr3["data"]["guessed_group_key"] == "class"
        and planr3["data"]["guessed_value_key"] == "alcohol"
        and planr3["data"]["rows"] == 178
        and all(k in resr3 for k in r1_contract)
        and (resr3.get("sources") or [{}])[0].get("table") == "wine_samples"
        and chosen_tbl == "wine" and DS.is_non_data_table("provenance_notes") is True,
        {"rc": (rcr3, rcr3a),
         "table": (planr3.get("provenance") or {}).get("trace", {}).get("table"),
         "tables": (planr3.get("provenance") or {}).get("trace", {}).get("tables_available"),
         "group": planr3["data"]["guessed_group_key"],
         "value": planr3["data"]["guessed_value_key"],
         "chosen_profiles": (chosen_tbl, why_tbl), "hard": resr3.get("failed_hard")})

    # R4 数据源解析：声明路径优先；readme/task 不当数据
    r_ds = tempfile.mkdtemp(prefix="stats-r-src-")
    os.makedirs(os.path.join(r_ds, "materials"), exist_ok=True)
    with open(os.path.join(r_ds, "good.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("group,value\nA,1\nA,2\nB,3\nB,4\n")
    with open(os.path.join(r_ds, "materials", "other.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("group,value\nX,9\nX,8\nY,7\nY,6\n")
    with open(os.path.join(r_ds, "materials", "readme.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("group,value\nREAD,999\nREAD,998\n")
    json.dump({"caseId": "declared-pref", "group_key": "group", "value_key": "value",
               "datasets": [{"path": "good.csv", "role": "primary"}]},
              open(os.path.join(r_ds, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    wr4 = fresh()
    rcr4, planr4 = prepare(wr4, input_dir=r_ds)
    cand_names = [os.path.basename(p) for p in DS.candidate_files(r_ds)]
    r_only = tempfile.mkdtemp(prefix="stats-r-nodata-")
    os.makedirs(os.path.join(r_only, "materials"), exist_ok=True)
    with open(os.path.join(r_only, "materials", "readme.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("group,value\nA,1\nB,2\n")
    with open(os.path.join(r_only, "materials", "task.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("task notes only\n")
    json.dump({"caseId": "readme-only"}, open(os.path.join(r_only, "case.json"), "w", encoding="utf-8"))
    wr4b = fresh()
    rcr4b, planr4b = prepare(wr4b, input_dir=r_only)
    add("R4 数据源解析：优先 case.datasets 声明路径；readme/task.txt 不当数据（候选跳过；仅说明文件时如实 no_data）",
        rcr4 == 0 and planr4["data"]["source"] == "good.csv"
        and planr4["data"]["rows"] == 4
        and "readme.txt" not in cand_names and "other.csv" in cand_names
        and rcr4b == 2 and planr4b.get("reason") == "no_data",
        {"source": planr4["data"]["source"], "rows": planr4["data"]["rows"],
         "candidates": cand_names, "readme_only_rc": rcr4b,
         "readme_only_reason": planr4b.get("reason")})

    # R5 合同归一化单一入口
    nc1 = C.normalize_contract(["case_id", "figures"])
    nc2 = C.normalize_contract({"type": "object", "properties": {
        "figures": {"type": "array", "description": "charts"},
        "report": {"type": "string"}}, "required": ["report", "extra"]})
    nc3 = C.normalize_contract({"fields": ["a", "b"], "required": ["c"]})
    nc4 = C.normalize_contract('["x", "y"]')
    add("R5 合同归一化单一入口：list / JSON-Schema properties+required / fields / JSON 字符串均转成字段映射",
        set(nc1) == {"case_id", "figures"}
        and set(nc2) == {"figures", "report", "extra"} and nc2.get("figures") == "charts"
        and set(nc3) == {"a", "b", "c"}
        and set(nc4) == {"x", "y"}
        and C.normalize_contract({"a": "说明"}) == {"a": "说明"},
        {"list": nc1, "schema": nc2, "fields": nc3, "json_str": nc4})

    out_norm = os.path.join(w, "out")
    cleaned_csv = os.path.join(out_norm, "cleaned-table.csv")
    add("R6 根层运行契约：sources / uncertainty / change_records 齐备；清洗表按分析列完整案例输出且行数口径一致",
        isinstance(res.get("sources"), list) and len(res["sources"]) >= 2
        and isinstance(res.get("uncertainty"), list) and bool(res["uncertainty"])
        and isinstance(res.get("change_records"), list) and len(res["change_records"]) >= 3
        and isinstance(res.get("cleaned_table"), dict)
        and res["cleaned_table"].get("rows_in") == 41
        and res["cleaned_table"].get("rows_out") == 40
        and res["cleaned_table"].get("rows_excluded_missing") == 1
        and os.path.exists(cleaned_csv)
        and len([x for x in open(cleaned_csv, encoding="utf-8").read().strip().splitlines() if x]) == 41,
        {"sources": len(res.get("sources") or []),
         "change_records": len(res.get("change_records") or []),
         "cleaned_table": res.get("cleaned_table")})

    # R7 复算 p 下溢为 0 的容差
    r_p0 = tempfile.mkdtemp(prefix="stats-r-p0-")
    os.makedirs(os.path.join(r_p0, "materials"), exist_ok=True)
    with open(os.path.join(r_p0, "materials", "p0.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("group,value\n")
        for i in range(100):
            f.write("A,%s\n" % (0.0 if i % 2 == 0 else 0.02))
            f.write("B,%s\n" % (10.0 if i % 2 == 0 else 10.02))
    json.dump({"caseId": "p-underflow", "group_key": "group", "value_key": "value",
               "design": "随机对照试验（randomized）"},
              open(os.path.join(r_p0, "case.json"), "w", encoding="utf-8"))
    wrp = fresh()
    rcrp, _planrp = prepare(wrp, input_dir=r_p0)
    rows_p = json.load(open(os.path.join(wrp, "data.json"), encoding="utf-8-sig"))["rows"]
    refp, errp = K.recompute_statistic("welch_t", rows_p, "group", "value", {"groups": ["A", "B"]})
    a_p0 = {"missing_policy": "none",
            "test": {"name": "welch_t", "groups": ["A", "B"], "alpha": 0.05,
                     "statistic": round(refp["statistic"], 6), "p_value": 0.0,
                     "effect_size": {"name": "cohens_d", "value": round(refp["effect_size"], 6)},
                     "ci": {"level": 0.95, "low": round(refp["ci"]["low"], 4),
                            "high": round(refp["ci"]["high"], 4)},
                     "multiple_comparison": {"corrected": False, "method": "none", "note": "两组"}},
            "assumptions": [{"name": "min_group_n", "ok": True, "note": "100/100"},
                            {"name": "missing_rate", "ok": True, "note": "无缺失"},
                            {"name": "normality_hint", "ok": True, "note": "对称"}],
            "conclusion": "两组观测值差异明显（关联性描述）"}
    json.dump(a_p0, open(os.path.join(wrp, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rcrp0, resp0 = assemble(wrp, os.path.join(wrp, "out0"))
    pv_p0 = resp0.get("p_recompute") or {}
    add("R7 复算 p 下溢为 0 时不再因 delta_rel=None 硬失败：按绝对容差 1e-12 判定 p_value_recomputes 通过",
        refp["p_two_sided"] == 0.0 and rcrp0 == 0
        and pv_p0.get("recomputed") == 0.0 and pv_p0.get("delta_abs") == 0.0
        and pv_p0.get("within_tolerance") is True
        and "p_value_recomputes" not in (resp0.get("failed_hard") or []),
        {"rc": rcrp0, "status": resp0.get("status"), "p_recompute": pv_p0,
         "hard": resp0.get("failed_hard"), "recompute_err": errp})
    a_p0_bad = copy.deepcopy(a_p0)
    a_p0_bad["test"]["p_value"] = 0.05
    json.dump(a_p0_bad, open(os.path.join(wrp, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rcrpb, respb = assemble(wrp, os.path.join(wrp, "out1"))
    add("R7b 复算 p=0 但报告 p=0.05 → 绝对差 0.05 > 1e-12，仍判 p_value_recomputes 硬伤（放宽不等于放弃）",
        rcrpb == 2 and "p_value_recomputes" in (respb.get("failed_hard") or []),
        {"rc": rcrpb, "hard": respb.get("failed_hard"), "p_recompute": respb.get("p_recompute")})

    # R8 大尺度 CI 相对容差
    r_ci = tempfile.mkdtemp(prefix="stats-r-ci-")
    os.makedirs(os.path.join(r_ci, "materials"), exist_ok=True)
    with open(os.path.join(r_ci, "materials", "ci.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("group,value\n")
        for i in range(40):
            f.write("A,%s\n" % (1000.0 + (i % 20)))
            f.write("B,%s\n" % (995.0 + (i % 20)))
    json.dump({"caseId": "ci-rel-tol", "group_key": "group", "value_key": "value",
               "design": "观察性（非随机）"},
              open(os.path.join(r_ci, "case.json"), "w", encoding="utf-8"))
    wrci = fresh()
    rcrci, _ = prepare(wrci, input_dir=r_ci)
    rows_ci = json.load(open(os.path.join(wrci, "data.json"), encoding="utf-8-sig"))["rows"]
    refci, _ = K.recompute_statistic("welch_t", rows_ci, "group", "value", {"groups": ["A", "B"]})
    ci_l, ci_h = refci["ci"]["low"], refci["ci"]["high"]
    rep_l = round(ci_l + 0.015, 4)
    a_ci = {"missing_policy": "none",
            "test": {"name": "welch_t", "groups": ["A", "B"], "alpha": 0.05,
                     "statistic": round(refci["statistic"], 6),
                     "p_value": refci["p_two_sided"],
                     "effect_size": {"name": "cohens_d", "value": round(refci["effect_size"], 4)},
                     "ci": {"level": 0.95, "low": rep_l, "high": ci_h},
                     "multiple_comparison": {"corrected": False, "method": "none", "note": "两组"}},
            "assumptions": [{"name": "min_group_n", "ok": True, "note": "40/40"},
                            {"name": "missing_rate", "ok": True, "note": "无缺失"},
                            {"name": "normality_hint", "ok": True, "note": "近似对称"}],
            "conclusion": "A 组均值高于 B 组（关联性描述）"}
    json.dump(a_ci, open(os.path.join(wrci, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rcrci_a, resci = assemble(wrci, os.path.join(wrci, "out"))
    sec_ci = {c["check"]: c for c in resci.get("checks", [])}.get("secondary_numbers_recomputes", {})
    add("R8 大尺度 CI 容差：端点差 0.015 > 旧绝对容差 0.01，但在 1% 相对容差内 → secondary_numbers_recomputes 通过",
        abs(rep_l - ci_l) > 0.01 and rcrci_a in (0, 2) and sec_ci.get("status") == "pass"
        and "容差" in sec_ci.get("detail", ""),
        {"ci_reported_low": rep_l, "ci_recomputed_low": ci_l, "delta": abs(rep_l - ci_l),
         "secondary": sec_ci, "hard": resci.get("failed_hard"), "soft": resci.get("failed_soft")})

    # R9 analysis 指定分析列优先 + chi_square 不被“组内 n≥2”误伤
    w_ov = fresh()
    prepare(w_ov, input_dir=EX)
    rows_ov = json.load(open(os.path.join(w_ov, "data.json"), encoding="utf-8-sig"))["rows"]
    ref_ov, _ = K.recompute_statistic("welch_t", rows_ov, "group", "weight_drop",
                                      {"groups": ["intervention", "control"]})
    a_ov = copy.deepcopy(BASE)
    a_ov["test"].update({"value_key": "weight_drop",
                         "statistic": round(ref_ov["statistic"], 6),
                         "p_value": ref_ov["p_two_sided"],
                         "effect_size": {"name": "cohens_d", "value": round(ref_ov["effect_size"], 6)},
                         "ci": {"level": 0.95, "low": round(ref_ov["ci"]["low"], 6),
                                "high": round(ref_ov["ci"]["high"], 6)}})
    json.dump(a_ov, open(os.path.join(w_ov, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc_ov, res_ov = assemble(w_ov, os.path.join(w_ov, "out"))
    add("R9 analysis 指定分析列（value_key=weight_drop）优先于 prep 猜测：复算与结果都用实际使用的列",
        res_ov.get("recompute", {}).get("checked") is True
        and (res_ov["recompute"].get("columns_used") or {}).get("value_key") == "weight_drop"
        and (res_ov.get("result") or {}).get("value_key") == "weight_drop"
        and abs(res_ov["recompute"]["recomputed"] - ref_ov["statistic"]) < 1e-6,
        {"rc": rc_ov, "status": res_ov.get("status"),
         "columns_used": res_ov.get("recompute", {}).get("columns_used"),
         "result_value_key": (res_ov.get("result") or {}).get("value_key"),
         "hard": res_ov.get("failed_hard")})

    r_chi = tempfile.mkdtemp(prefix="stats-r-chis-")
    shutil.copytree(FIX["two_cat"], r_chi, dirs_exist_ok=True)
    rows_chi = read_csv_rows(os.path.join(r_chi, "materials", "table.csv"))
    extra = dict(rows_chi[0])
    extra["cohort"] = "rare"
    extra["site"] = "s1"
    rows_chi.append(extra)
    with open(os.path.join(r_chi, "materials", "table.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("cohort,site,score,age\n")
        for r in rows_chi:
            f.write(",".join(str(r[k]) for k in ("cohort", "site", "score", "age")) + "\n")
    json.dump({"caseId": "chi-singleton", "group_key": "cohort", "value_key": "score",
               "design": "观察性（非随机）"},
              open(os.path.join(r_chi, "case.json"), "w", encoding="utf-8"))
    wch = fresh()
    rchp, _planch = prepare(wch, input_dir=r_chi)
    rows_ch = json.load(open(os.path.join(wch, "data.json"), encoding="utf-8-sig"))["rows"]
    refch, _ = K.recompute_statistic("chi_square", rows_ch, "cohort", "score",
                                     {"category_key": "site"})
    a_ch = desc_only_analysis()
    a_ch["test"] = {"name": "chi_square", "category_key": "site", "alpha": 0.05,
                    "statistic": round(refch["statistic"], 6), "p_value": refch["p_two_sided"],
                    "effect_size": {"name": "cramers_v", "value": round(refch["effect_size"], 6)},
                    "ci_note": "卡方检验无均值差区间；对应效应量是 Cramér's V",
                    "multiple_comparison": {"corrected": False, "method": "none",
                                            "note": "单个 3×2 表"}}
    a_ch["assumptions"] = [{"name": "min_group_n", "ok": True, "note": "卡方不要求组内 n≥2"},
                           {"name": "missing_rate", "ok": True, "note": "无缺失"},
                           {"name": "normality_hint", "ok": True, "note": "卡方不要求正态"}]
    json.dump(a_ch, open(os.path.join(wch, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc_ch, res_ch = assemble(wch, os.path.join(wch, "out"))
    add("R9b chi_square 不再被“组内 n≥2”误伤：分组列含 1 例稀有类别仍可复算（单例门禁只管 t/U/ANOVA）",
        rc_ch in (0, 2) and res_ch.get("recompute", {}).get("checked") is True
        and "single_member_group_handled" not in (res_ch.get("failed_hard") or [])
        and abs(res_ch["recompute"]["recomputed"] - refch["statistic"]) < 1e-6,
        {"rc": rc_ch, "status": res_ch.get("status"), "hard": res_ch.get("failed_hard"),
         "soft": res_ch.get("failed_soft"),
         "recompute": {"checked": res_ch.get("recompute", {}).get("checked"),
                       "recomputed": res_ch.get("recompute", {}).get("recomputed"),
                       "ref": refch["statistic"]}})

    w_ov2 = fresh()
    prepare(w_ov2, input_dir=FIX["wine"])
    rows_w2 = json.load(open(os.path.join(w_ov2, "data.json"), encoding="utf-8-sig"))["rows"]
    groups_w2 = sorted({str(r.get("class")) for r in rows_w2})
    bf_w2 = _m.brown_forsythe([[K.num(r.get("flavanoids")) for r in rows_w2
                                if str(r.get("class")) == g and K.num(r.get("flavanoids")) is not None]
                               for g in groups_w2])
    ref_f2, _ = K.recompute_statistic("anova_oneway", rows_w2, "class", "flavanoids",
                                      {"groups": groups_w2})
    a_ov2 = copy.deepcopy(desc_only_analysis())
    a_ov2["test"] = {"name": "anova_oneway", "groups": groups_w2, "alpha": 0.05,
                     "value_key": "flavanoids",
                     "statistic": round(ref_f2["statistic"], 6),
                     "p_value": round(ref_f2["p_two_sided"], 12),
                     "effect_size": {"name": "eta_squared", "value": round(ref_f2["effect_size"], 6)},
                     "multiple_comparison": {"corrected": False, "method": "none", "note": "单因素三组"}}
    json.dump(a_ov2, open(os.path.join(w_ov2, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc_ov2, res_ov2 = assemble(w_ov2, os.path.join(w_ov2, "out"))
    add("R9d 列覆盖后刷新依赖列的体检（Wine 改看 flavanoids）：方差齐性 p 与描述统计按实际列重算，不再沿用旧列",
        ref_f2 is not None and bf_w2 is not None and rc_ov2 == 0
        and res_ov2.get("status") in ("ok", "partial")
        and not (res_ov2.get("failed_hard") or [])
        and (res_ov2.get("variance_homogeneity") or {}).get("p_value") == round(bf_w2["p_value"], 6)
        and (res_ov2.get("result") or {}).get("value_key") == "flavanoids"
        and abs(res_ov2.get("recompute", {}).get("recomputed", 0) - ref_f2["statistic"]) < 1e-6,
        {"rc": rc_ov2, "status": res_ov2.get("status"),
         "vh": res_ov2.get("variance_homogeneity"),
         "plan_vh": bf_w2 and {"p_value": round(bf_w2["p_value"], 6)},
         "hard": res_ov2.get("failed_hard")})

    # R9c Kruskal-Wallis（多组秩和，方差不齐时的诚实替代）
    wk = fresh()
    rck1, plank = prepare(wk, input_dir=FIX["iris"])
    rows_k = json.load(open(os.path.join(wk, "data.json"), encoding="utf-8-sig"))["rows"]
    groups_k = list((plank.get("descriptives") or {}).keys())
    refk, errk = K.recompute_statistic("kruskal_wallis", rows_k, "species", "petal_length",
                                       {"groups": groups_k})
    a_k = desc_only_analysis()
    a_k["test"] = {"name": "kruskal_wallis", "groups": groups_k, "alpha": 0.05,
                   "statistic": round(refk["statistic"], 6),
                   "p_value": refk["p_two_sided"],
                   "effect_size": {"name": "epsilon_squared",
                                   "value": round(refk["effect_size"], 6)},
                   "ci_note": "多组秩和检验没有均值差区间；效应量是 epsilon²",
                   "multiple_comparison": {"corrected": False, "method": "none",
                                           "note": "单因素三组"}}
    a_k["assumptions"] = [{"name": "min_group_n", "ok": True, "note": "50/50/50"},
                          {"name": "missing_rate", "ok": True, "note": "无缺失"},
                          {"name": "normality_hint", "ok": True,
                           "note": "非参数检验不要求正态"},
                          {"name": "variance_homogeneity", "ok": False,
                           "note": "Brown-Forsythe 显著 → 选 Kruskal-Wallis"}]
    json.dump(a_k, open(os.path.join(wk, "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc_k, res_k = assemble(wk, os.path.join(wk, "out"))
    add("R9c 新增 Kruskal-Wallis（多组秩和，χ² 上尾 + 并列校正）：方差不齐时给多组检验一条诚实出路",
        refk is not None and "kruskal_wallis" in K.TESTS
        and "kruskal_wallis" in K.SUPPORTED_INFERENCE
        and rc_k == 0 and res_k.get("status") == "ok"
        and abs(res_k.get("recompute", {}).get("recomputed", 0) - refk["statistic"]) < 1e-6
        and (res_k.get("p_recompute") or {}).get("method") == "chi2_upper_tail_exact"
        and "p_value_recomputes" not in (res_k.get("failed_hard") or []),
        {"rc": rc_k, "status": res_k.get("status"), "hard": res_k.get("failed_hard"),
         "soft": res_k.get("failed_soft"), "ref": refk and refk["statistic"],
         "H": res_k.get("recompute", {}).get("recomputed"),
         "p": (res_k.get("p_recompute") or {}).get("recomputed")})

    # R10 异常值 / 重复记录 / 方差齐性
    wp_plan = json.load(open(os.path.join(wp, "plan.json"), encoding="utf-8-sig"))
    w_plan = json.load(open(os.path.join(w, "plan.json"), encoding="utf-8-sig"))
    md_txt = open(os.path.join(out_norm, "analysis.md"), encoding="utf-8").read()
    add("R10 异常值 IQR+MAD 只标记不删除、重复记录行号报告、Brown-Forsythe 方差齐性检查都真的实现并进产物",
        _m.iqr_mad_flags([1, 2, 3, 4, 5, 100]).get("flagged_indices") == [6]
        and _m.brown_forsythe([[1, 2, 3, 4, 5], [2, 3, 4, 5, 6]])["p_value"] > 0.05
        and _m.brown_forsythe([[1, 2, 3, 4, 5], [10, 20, 30, 40, 50]])["p_value"] < 0.05
        and isinstance((res.get("outlier_scan") or {}).get("columns"), dict)
        and (res.get("outlier_scan") or {}).get("action") == "flag_only_no_deletion"
        and (res.get("outlier_scan") or {}).get("checked") is True
        and any(a.get("check") == "variance_homogeneity" for a in (w_plan.get("assumptions") or []))
        and isinstance(res.get("duplicate_report"), dict)
        and (res.get("rubric_coverage") or {}).get("异常值", {}).get("status") == "covered"
        and (res.get("rubric_coverage") or {}).get("统计假设", {}).get("status") == "covered"
        and "异常值标记" in md_txt and "Brown-Forsythe" in md_txt
        and (wp_plan.get("data_quality") or {}).get("duplicate_row_indices") == [2, 3],
        {"outlier_scan_summary": {k: (res.get("outlier_scan") or {}).get(k) for k in
                                   ("method", "flagged_total", "action", "columns_with_flags", "checked")},
         "variance": next((a for a in (w_plan.get("assumptions") or [])
                           if a.get("check") == "variance_homogeneity"), None),
         "duplicate_indices": (wp_plan.get("data_quality") or {}).get("duplicate_row_indices")})

    # ============================ R11 自动分析 / 多目标 / 单变量描述 ============================
    def make_probe(src, case, task):
        d = tempfile.mkdtemp(prefix="stats-r11-")
        shutil.copytree(src, d, dirs_exist_ok=True)
        json.dump(case, open(os.path.join(d, "case.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        with open(os.path.join(d, "task.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(task)
        return d

    cp11 = make_probe(
        FIX["concrete"],
        {"case_id": "r11-concrete", "design": "观察性（非随机）",
         "value_key": "compressive_strength",
         "output_contract": {"data_source": None, "units": None, "results_table": None,
                             "statistics": None, "figures": None, "conclusion": None}},
        "对混凝土配合比与抗压强度的 1030 条记录做描述统计与相关性分析。\n")
    wc11 = fresh()
    rcp11, planc11 = prepare(wc11, input_dir=cp11)
    rca11, ac11, _so11, _se11 = auto_analyze(wc11)
    rco11, resc11 = assemble(wc11, os.path.join(wc11, "out"))
    md11c = open(os.path.join(wc11, "out", "analysis.md"), encoding="utf-8").read()
    add("R11a 含“相关性分析”的无分组案例：自动生成 pearson_r（含效应量/CI/相关扫描），"
        "并把无分组目标列的单变量描述统计真正落到 descriptives/results-table",
        rcp11 == 0 and rca11 == 0 and rco11 == 0
        and (ac11.get("test") or {}).get("name") == "pearson_r"
        and isinstance((ac11.get("test") or {}).get("ci"), dict)
        and bool((ac11.get("test") or {}).get("effect_size"))
        and (planc11.get("descriptives") or {}).get("all", {}).get("n") == 1030
        and (resc11.get("result") or {}).get("test") == "pearson_r"
        and resc11.get("status") == "ok" and not resc11.get("failed_hard")
        and (resc11.get("recompute") or {}).get("checked") is True
        and len(resc11.get("correlation_scan") or []) >= 2
        and isinstance(resc11.get("auto_analysis"), dict)
        and "相关扫描" in md11c,
        {"rc": (rcp11, rca11, rco11), "status": resc11.get("status"),
         "test": (ac11.get("test") or {}).get("name"),
         "desc_all": (planc11.get("descriptives") or {}).get("all", {}).get("n"),
         "scan": len(resc11.get("correlation_scan") or []),
         "hard": resc11.get("failed_hard")})

    ip11 = make_probe(
        FIX["iris"],
        {"case_id": "r11-iris", "design": "观察性（非随机）",
         "group_key": "species", "value_key": "petal_length",
         "output_contract": {"data_source": None, "results_table": None,
                             "statistics": None, "conclusion": None}},
        "比较三种 species 的 petal_length 差异。\n")
    wi11 = fresh()
    rci11p, plani11 = prepare(wi11, input_dir=ip11)
    rci11a, ai11, _so11i, _se11i = auto_analyze(wi11)
    rci11o, resi11 = assemble(wi11, os.path.join(wi11, "out"))
    add("R11b 三组比较：自动分析按前提检查选择 ANOVA 或 Kruskal-Wallis，"
        "效应量口径匹配、复算通过且旧门禁不误杀",
        rci11p == 0 and rci11a == 0 and rci11o == 0
        and (ai11.get("test") or {}).get("name") in ("anova_oneway", "kruskal_wallis")
        and ((ai11.get("test") or {}).get("effect_size") or {}).get("name") in
            ("eta_squared", "epsilon_squared")
        and (resi11.get("result") or {}).get("value_key") == "petal_length"
        and resi11.get("status") == "ok" and not resi11.get("failed_hard")
        and (resi11.get("recompute") or {}).get("checked") is True
        and all(v.get("n") == 50 for v in (plani11.get("descriptives") or {}).values()),
        {"rc": (rci11p, rci11a, rci11o), "test": (ai11.get("test") or {}).get("name"),
         "effect": (ai11.get("test") or {}).get("effect_size"),
         "status": resi11.get("status"), "hard": resi11.get("failed_hard")})

    wp11 = make_probe(
        FIX["wine"],
        {"case_id": "r11-wine", "design": "观察性（非随机）",
         "group_key": "class", "value_key": "alcohol",
         "output_contract": {"data_source": None, "units": None, "results_table": None,
                             "statistics": None, "conclusion": None}},
        "按 class 分组比较 alcohol 与 flavanoids 的差异。\n")
    ww11 = fresh()
    rcw11p, planw11 = prepare(ww11, input_dir=wp11)
    rcw11a, aw11, _so11w, _se11w = auto_analyze(ww11)
    rcw11o, resw11 = assemble(ww11, os.path.join(ww11, "out"))
    md11w = open(os.path.join(ww11, "out", "analysis.md"), encoding="utf-8").read()
    sec11 = resw11.get("secondary_tests") or []
    add("R11c 多目标（Wine alcohol + flavanoids）：主分析之外自动分析第二个目标、"
        "两者都独立复算；无单位来源写 not_declared 而不是编造单位",
        rcw11p == 0 and rcw11a == 0 and rcw11o == 0
        and planw11["data"].get("target_candidates", [])[:2] == ["alcohol", "flavanoids"]
        and (aw11.get("test") or {}).get("value_key") == "alcohol"
        and any((x.get("value_key") == "flavanoids"
                 and x.get("test") in ("anova_oneway", "kruskal_wallis")
                 and (x.get("recompute") or {}).get("checked") is True)
                for x in sec11)
        and resw11.get("status") == "ok" and not resw11.get("failed_hard")
        and (resw11.get("units") or {}).get("unit_status") == "not_declared"
        and "其他目标变量" in md11w,
        {"rc": (rcw11p, rcw11a, rcw11o), "status": resw11.get("status"),
         "targets": planw11["data"].get("target_candidates"),
         "primary": (aw11.get("test") or {}).get("value_key"),
         "secondary": [(x.get("value_key"), x.get("test")) for x in sec11],
         "units": resw11.get("units"), "hard": resw11.get("failed_hard")})

    wph11 = fresh()
    rcp_h11, _pl_h11 = prepare(wph11, input_dir=FIX["placeholder"])
    rca_h11, a_h11, _so_h11, _se_h11 = auto_analyze(wph11)
    rco_h11, res_h11 = assemble(wph11, os.path.join(wph11, "out"))
    wn11 = fresh()
    prepare(wn11, input_dir=FIX["n2"])
    rca_n11, a_n11, _so_n11, _se_n11 = auto_analyze(wn11)
    rco_n11, res_n11 = assemble(wn11, os.path.join(wn11, "out"))
    ws11 = fresh()
    prepare(ws11, input_dir=FIX["single_member"])
    rca_s11, a_s11, _so_s11, _se_s11 = auto_analyze(ws11)
    rco_s11, res_s11 = assemble(ws11, os.path.join(ws11, "out"))
    add("R11d 自动分析的安全降级：占位符/单例组 → descriptive_only；n=2 两组 → 非参数 U；"
        "都不触发硬伤、不崩溃",
        rcp_h11 == 0 and rca_h11 == 0 and rco_h11 == 0
        and (a_h11.get("test") or {}).get("name") == "descriptive_only"
        and res_h11.get("status") == "ok" and not res_h11.get("failed_hard")
        and rca_n11 == 0 and rco_n11 == 0
        and (a_n11.get("test") or {}).get("name") == "mann_whitney_u"
        and res_n11.get("status") == "ok" and not res_n11.get("failed_hard")
        and rca_s11 == 0 and rco_s11 == 0
        and (a_s11.get("test") or {}).get("name") == "descriptive_only"
        and res_s11.get("status") == "ok" and not res_s11.get("failed_hard"),
        {"placeholder": ((a_h11.get("test") or {}).get("name"), res_h11.get("status")),
         "n2": ((a_n11.get("test") or {}).get("name"), res_n11.get("status")),
         "single": ((a_s11.get("test") or {}).get("name"), res_s11.get("status")),
         "hard": [res_h11.get("failed_hard"), res_n11.get("failed_hard"), res_s11.get("failed_hard")]})

    wr11 = fresh()
    wor11 = os.path.join(wr11, "work")
    oor11 = os.path.join(wr11, "out")
    rcr11, so11, se11 = run([RUN, "--input", cp11, "--work", wor11, "--out", oor11])
    rp11 = os.path.join(oor11, "result.json")
    resr11 = json.load(open(rp11, encoding="utf-8-sig")) if os.path.exists(rp11) else {}
    add("R11e run_case 一条命令串起 prep→auto_analyze→assemble：rc0、产物齐全、无硬伤",
        rcr11 == 0 and (resr11.get("result") or {}).get("test") == "pearson_r"
        and resr11.get("status") == "ok" and not resr11.get("failed_hard")
        and all(os.path.exists(os.path.join(oor11, f)) for f in
                ("result.json", "analysis.md", "results-table.csv", "recompute.json",
                 "verification.json", "report.md")),
        {"rc": rcr11, "status": resr11.get("status"), "test": (resr11.get("result") or {}).get("test"),
         "hard": resr11.get("failed_hard"), "stderr_tail": (se11 or "")[-160:]})

    # ============================ R12 边界/输入健壮（2026-12-20，R4） ============================
    add("R12a 数值/编码解析：千分位、逗号小数、值内单位、UTF-16/GBK 解码与日期不误判为数值",
        K.num_info("12,5 mg") == (12.5, "mg")
        and K.num_info("1.234,5 mg") == (1234.5, "mg")
        and K.num_info("1,234.5") == (1234.5, None)
        and K.num_info("1,234,567") == (1234567.0, None)
        and K.num_info("12.5mg/dL") == (12.5, "mg/dL")
        and K.num_info("2024-01-01") == (None, None)
        and K.num("1") == 1.0
        and K.decode_text("日期;值\n".encode("gbk")).get("encoding") in ("gb18030", "gbk")
        and K.decode_text("日期\t值\n".encode("utf-16-le")).get("encoding") == "utf-16-le"
        and K.decode_text(b"\xff\xfe" + "a\tb\n".encode("utf-16-le")).get("bom") is True
        and K.decode_text("a,b\n".encode("utf-8-sig")).get("bom") is True,
        {"num_unit": K.num_info("12,5 mg"), "euro": K.num_info("1.234,5 mg"),
         "date": K.num_info("2024-01-01"),
         "gbk": K.decode_text("日期;值\n".encode("gbk")).get("encoding"),
         "utf16": K.decode_text("日期\t值\n".encode("utf-16-le")).get("encoding")})

    def mk_r4_dir(files):
        d = tempfile.mkdtemp(prefix="stats-r4-")
        for rel, data, mode in files:
            p = os.path.join(d, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if isinstance(data, bytes):
                with open(p, "wb") as f:
                    f.write(data)
            else:
                with open(p, "w", encoding=mode or "utf-8", newline="") as f:
                    f.write(data)
        return d

    # R12b: GBK + 分号 + 逗号小数 + 千分位 + 值内单位；与干净 UTF-8 参考逐值同统计
    dirty_lines = ["date;group;value;note"]
    clean_lines = ["date,group,value,note"]
    clean_vals = {"干预组": [], "对照组": []}
    for i in range(12):
        grp = "干预组" if i % 2 == 0 else "对照组"
        date = "2024-01-%02d" % (1 + i % 3)
        if i % 4 == 0:
            raw_v, v = "1.234,5 mg", 1234.5
        elif i % 4 == 1:
            raw_v, v = "12,5 mg", 12.5
        elif i % 4 == 2:
            raw_v, v = "25,0 mg", 25.0
        else:
            raw_v, v = "1,234.5 mg", 1234.5
        dirty_lines.append("%s;%s;%s;第%d次" % (date, grp, raw_v, i + 1))
        clean_lines.append("%s,%s,%s,第%d次" % (date, grp, repr(v), i + 1))
        clean_vals[grp].append(v)
    common_case = {"design": "观察性（非随机）", "group_key": "group", "value_key": "value",
                   "output_contract": {"data_source": None, "units": None,
                                       "results_table": None, "statistics": None,
                                       "conclusion": None}}
    gbk_dir = mk_r4_dir([("materials/d.csv", "\n".join(dirty_lines) + "\n", "gbk"),
                         ("case.json", json.dumps(dict(common_case, case_id="r12-gbk"), ensure_ascii=False), None),
                         ("task.md", "按 group 分组比较 value。\n", None)])
    clean_dir = mk_r4_dir([("materials/c.csv", "\n".join(clean_lines) + "\n", "utf-8"),
                           ("case.json", json.dumps(dict(common_case, case_id="r12-clean"), ensure_ascii=False), None),
                           ("task.md", "按 group 分组比较 value。\n", None)])
    wg, wc = fresh(), fresh()
    rcgp, plang = prepare(wg, input_dir=gbk_dir)
    rccp, planc = prepare(wc, input_dir=clean_dir)
    rcg_auto, ag, _sog, _seg = auto_analyze(wg)
    rcg_asm, resg = assemble(wg, os.path.join(wg, "out"))
    expect_means = {g: sum(v) / len(v) for g, v in clean_vals.items()}
    desc_equal = all(
        abs((((plang.get("descriptives") or {}).get(g, {}).get("mean") or 0)
             - ((planc.get("descriptives") or {}).get(g, {}).get("mean") or 0))) < 1e-12
        and (plang.get("descriptives") or {}).get(g, {}).get("n")
            == (planc.get("descriptives") or {}).get(g, {}).get("n")
        for g in clean_vals)
    add("R12b GBK + 分号 + 逗号小数/千分位 + 值内单位：正确解码并落到与干净参考完全相同的描述统计；"
        "单位如实写 declared_in_values，清洗表保留原值",
        rcgp == 0 and rccp == 0 and rcg_auto == 0 and rcg_asm == 0
        and plang.get("data", {}).get("rows") == 12
        and plang.get("data", {}).get("columns") == ["date", "group", "value", "note"]
        and plang.get("data", {}).get("encoding") in ("gb18030", "gbk")
        and (plang.get("notation") or {}).get("delimiter") == ";"
        and desc_equal
        and all(abs((plang["descriptives"][g]["mean"]) - expect_means[g]) < 1e-12 for g in clean_vals)
        and (resg.get("result") or {}).get("test") == "welch_t"
        and resg.get("status") == "ok" and not resg.get("failed_hard")
        and (resg.get("units") or {}).get("unit_status") == "declared_in_values"
        and (resg.get("units") or {}).get("units", {}).get("value") == "mg"
        and '"12,5 mg"' in open(os.path.join(wg, "out", "cleaned-table.csv"), encoding="utf-8").read()
        and (resg.get("result") or {}).get("encoding") in ("gb18030", "gbk"),
        {"rc": (rcgp, rccp, rcg_auto, rcg_asm), "enc": plang.get("data", {}).get("encoding"),
         "delim": (plang.get("notation") or {}).get("delimiter"),
         "desc": {g: plang["descriptives"][g]["mean"] for g in plang.get("descriptives") or {}},
         "units": resg.get("units"), "status": resg.get("status")})

    # R12c: UTF-16 LE BOM + tab + 日期列做分组键
    ut_lines = ["date\tgroup\tvalue"]
    ut_expected = {}
    for i in range(15):
        di = i % 3
        date = "2024-02-%02d" % (di + 1)
        v = round(10 + di * 2 + (i // 3) * 0.2, 2)
        ut_lines.append("%s\t%s\t%s" % (date, "A" if i % 2 == 0 else "B", v))
        ut_expected.setdefault(date, []).append(v)
    ut_dir = mk_r4_dir([
        ("materials/utf16.tsv", b"\xff\xfe" + ("\n".join(ut_lines) + "\n").encode("utf-16-le"), None),
        ("case.json", json.dumps({"case_id": "r12-utf16", "design": "观察性（非随机）",
                                  "value_key": "value",
                                  "output_contract": {"data_source": None, "results_table": None,
                                                      "statistics": None, "conclusion": None}},
                                 ensure_ascii=False), None),
        ("task.md", "按 date 分组比较 value。\n", None)])
    wu = fresh()
    rcup, planu = prepare(wu, input_dir=ut_dir)
    rcua, au, _sou, _seu = auto_analyze(wu)
    rcuo, resu = assemble(wu, os.path.join(wu, "out"))
    add("R12c UTF-16 LE（带 BOM）+ tab 分隔 + 日期列做分组键：解码、分组、检验都落到统计量",
        rcup == 0 and rcua == 0 and rcuo == 0
        and planu.get("data", {}).get("rows") == 15
        and planu.get("data", {}).get("encoding") == "utf-16-le"
        and (planu.get("notation") or {}).get("delimiter") == "\t"
        and planu.get("data", {}).get("guessed_group_key") == "date"
        and (planu.get("descriptives") or {}).get("2024-02-01", {}).get("n") == 5
        and all(abs(planu["descriptives"][g]["mean"]
                    - sum(v) / len(v)) < 1e-12 for g, v in ut_expected.items())
        and (resu.get("result") or {}).get("test") in ("anova_oneway", "kruskal_wallis")
        and (resu.get("result") or {}).get("group_key") == "date"
        and resu.get("status") == "ok" and not resu.get("failed_hard")
        and (resu.get("result") or {}).get("encoding") == "utf-16-le",
        {"rc": (rcup, rcua, rcuo), "enc": planu.get("data", {}).get("encoding"),
         "delim": (planu.get("notation") or {}).get("delimiter"),
         "group": planu.get("data", {}).get("guessed_group_key"),
         "desc": {g: planu["descriptives"][g]["mean"] for g in planu.get("descriptives") or {}},
         "hard": resu.get("failed_hard")})

    # R12d: 多表头 + 重复列名（value / value_2 都保留，主分析用 value）
    dup_lines = ["Experiment results,,", "group,value,value"]
    for i in range(12):
        dup_lines.append("%s,%d,%d" % ("A" if i % 2 == 0 else "B", i + 1, (i + 1) * 10))
    dup_dir = mk_r4_dir([
        ("materials/dup.csv", "\n".join(dup_lines) + "\n", "utf-8"),
        ("case.json", json.dumps({"case_id": "r12-dup", "design": "观察性（非随机）",
                                  "group_key": "group", "value_key": "value",
                                  "output_contract": {"data_source": None, "results_table": None,
                                                      "statistics": None, "conclusion": None}},
                                 ensure_ascii=False), None),
        ("task.md", "按 group 分组比较 value。\n", None)])
    wd = fresh()
    rcdp, pland = prepare(wd, input_dir=dup_dir)
    rcd_auto, ad, _sod, _sed = auto_analyze(wd)
    rcdo, resd = assemble(wd, os.path.join(wd, "out"))
    rows_d = json.load(open(os.path.join(wd, "data.json"), encoding="utf-8"))["rows"]
    add("R12d 多表头 + 重复列名：标题行不混入数据，重复列名稳定去重为 value/value_2，"
        "所有列都保留且主分析仍用 value",
        rcdp == 0 and rcd_auto == 0 and rcdo == 0
        and pland.get("data", {}).get("columns") == ["group", "value", "value_2"]
        and pland.get("data", {}).get("rows") == 12
        and (pland.get("notation") or {}).get("notation") == "multi_header"
        and (pland.get("notation") or {}).get("duplicate_columns", {}).get("value") == ["value", "value_2"]
        and len(rows_d) == 12 and rows_d[0].get("value") == "1" and rows_d[0].get("value_2") == "10"
        and rows_d[-1].get("value") == "12" and rows_d[-1].get("value_2") == "120"
        and abs(pland["descriptives"]["A"]["mean"] - 6.0) < 1e-12
        and abs(pland["descriptives"]["B"]["mean"] - 7.0) < 1e-12
        and (resd.get("result") or {}).get("test") == "welch_t"
        and (resd.get("result") or {}).get("value_key") == "value"
        and resd.get("status") == "ok" and not resd.get("failed_hard")
        and (pland.get("notation") or {}).get("header_index") == 1,
        {"rc": (rcdp, rcd_auto, rcdo), "cols": pland.get("data", {}).get("columns"),
         "notation": (pland.get("notation") or {}).get("notation"),
         "dups": (pland.get("notation") or {}).get("duplicate_columns"),
         "means": {g: pland.get("descriptives", {}).get(g, {}).get("mean")
                   for g in (pland.get("descriptives") or {})},
         "row0": rows_d[0] if rows_d else None, "hard": resd.get("failed_hard")})

    # R12e: 无表头 + 分号 + 逗号小数（既有分支在脏输入上仍不丢首行）
    hl_lines = []
    for i in range(20):
        hl_lines.append("%s;%d,5;%d" % ("A" if i % 2 == 0 else "B", i + 1, i * 2 + 100))
    hl_dir = mk_r4_dir([
        ("materials/h.txt", "\n".join(hl_lines) + "\n", "utf-8"),
        ("case.json", json.dumps({"case_id": "r12-headerless", "design": "观察性（非随机）",
                                  "group_index": 0, "value_index": 1,
                                  "output_contract": {"data_format": None, "statistics": None}},
                                 ensure_ascii=False), None),
        ("task.md", "无表头：按第 1 列分组比较第 2 列。\n", None)])
    wh = fresh()
    rchp, planh = prepare(wh, input_dir=hl_dir)
    rch_auto, ah, _soh, _seh = auto_analyze(wh)
    rcho, resh = assemble(wh, os.path.join(wh, "out"))
    add("R12e 无表头 + 分号 + 逗号小数：首行保留、列名生成、统计量仍由原始行复算（既有分支不回退）",
        rchp == 0 and rch_auto == 0 and rcho == 0
        and (planh.get("notation") or {}).get("has_header") is False
        and (planh.get("notation") or {}).get("delimiter") == ";"
        and planh.get("data", {}).get("rows") == 20
        and planh.get("data", {}).get("columns")[:2] == ["column_1", "column_2"]
        and abs(planh["descriptives"]["A"]["mean"] - 10.5) < 1e-12
        and abs(planh["descriptives"]["B"]["mean"] - 11.5) < 1e-12
        and (resh.get("result") or {}).get("test") == "welch_t"
        and resh.get("status") == "ok" and not resh.get("failed_hard"),
        {"rc": (rchp, rch_auto, rcho), "notation": (planh.get("notation") or {}).get("notation"),
         "delim": (planh.get("notation") or {}).get("delimiter"),
         "means": {g: planh.get("descriptives", {}).get(g, {}).get("mean")
                   for g in (planh.get("descriptives") or {})},
         "hard": resh.get("failed_hard")})

    # R12f: 索引宽表（自动选列时避开 id 索引，日期做分组键）
    wide_lines = ["id,date,site,dose,score,marker_a,marker_b"]
    wide_expected = {}
    for i in range(24):
        date = "2024-03-%02d" % (1 + i % 4)
        score = round(50 + i * 1.1, 2)
        wide_lines.append("%d,%s,%s,%s,%s,%s,%s" % (
            i + 1, date, "S%d" % (1 + i % 2), round(1.5 + i * 0.25, 2), score,
            round(0.2 + i * 0.03, 2), round(100 + i * 0.7, 2)))
        wide_expected.setdefault(date, []).append(score)
    wide_dir = mk_r4_dir([
        ("materials/wide.csv", "\n".join(wide_lines) + "\n", "utf-8"),
        ("case.json", json.dumps({"case_id": "r12-wide", "design": "观察性（非随机）",
                                  "output_contract": {"data_source": None, "results_table": None,
                                                      "statistics": None, "conclusion": None}},
                                 ensure_ascii=False), None),
        ("task.md", "按 date 分组比较 score；id 是索引。\n", None)])
    ww = fresh()
    rcwp, planw = prepare(ww, input_dir=wide_dir)
    rcw_auto, aw, _sow, _sew = auto_analyze(ww)
    rcwo, resw = assemble(ww, os.path.join(ww, "out"))
    add("R12f 索引宽表：自动选列避开 id 索引，日期列做分组键、score 做目标，7 列全部保留并落到统计量",
        rcwp == 0 and rcw_auto == 0 and rcwo == 0
        and planw.get("data", {}).get("columns") == ["id", "date", "site", "dose", "score",
                                                     "marker_a", "marker_b"]
        and planw.get("data", {}).get("guessed_group_key") == "date"
        and planw.get("data", {}).get("guessed_value_key") == "score"
        and "id" not in (planw.get("data", {}).get("target_candidates") or [])
        and all(abs(planw["descriptives"][g]["mean"] - sum(v) / len(v)) < 1e-12
                for g, v in wide_expected.items())
        and (resw.get("result") or {}).get("test") in ("anova_oneway", "kruskal_wallis")
        and resw.get("status") == "ok" and not resw.get("failed_hard"),
        {"rc": (rcwp, rcw_auto, rcwo), "cols": planw.get("data", {}).get("columns"),
         "group": planw.get("data", {}).get("guessed_group_key"),
         "value": planw.get("data", {}).get("guessed_value_key"),
         "targets": planw.get("data", {}).get("target_candidates"),
         "hard": resw.get("failed_hard")})

    # R12g: SQLite 宽表 + 文本脏值（逗号小数/单位）仍落到统计量
    sql_dir = tempfile.mkdtemp(prefix="stats-r12-sql-")
    os.makedirs(os.path.join(sql_dir, "materials"), exist_ok=True)
    dbp = os.path.join(sql_dir, "materials", "dirty.sqlite")
    con = sqlite3.connect(dbp)
    con.execute("CREATE TABLE measurements (id INTEGER, date TEXT, group_name TEXT, "
                "value TEXT, extra_a REAL, extra_b REAL)")
    sql_vals = {"A": [], "B": []}
    for i in range(25):
        grp = "A" if i % 2 == 0 else "B"
        v = 12.5 if i % 3 == 0 else (1234.5 if i % 3 == 1 else 25.0)
        raw_v = ("1.234,5 mg" if v == 1234.5 else ("12,5 mg" if v == 12.5 else "25,0 mg"))
        con.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?)",
                    (i + 1, "2024-04-%02d" % (1 + i % 5), grp, raw_v,
                     round(i * 0.1, 2), round(i * 2.0, 2)))
        sql_vals[grp].append(v)
    con.commit(); con.close()
    json.dump({"case_id": "r12-sqlite", "design": "观察性（非随机）",
               "group_key": "group_name", "value_key": "value",
               "output_contract": {"data_source": None, "units": None, "results_table": None,
                                   "statistics": None, "conclusion": None}},
              open(os.path.join(sql_dir, "case.json"), "w", encoding="utf-8"), ensure_ascii=False)
    open(os.path.join(sql_dir, "task.md"), "w", encoding="utf-8", newline="\n").write(
        "按 group_name 分组比较 value；SQLite 宽表。\n")
    wsq = fresh()
    rcsqp, plansq = prepare(wsq, input_dir=sql_dir)
    rcsq_auto, asq, _sosq, _sesq = auto_analyze(wsq)
    rcsqo, ressq = assemble(wsq, os.path.join(wsq, "out"))
    add("R12g SQLite 宽表 + 文本脏值（逗号小数/值内单位）仍落到统计量；来源/单位如实记录",
        rcsqp == 0 and rcsq_auto == 0 and rcsqo == 0
        and plansq.get("data", {}).get("source_kind") == "sqlite"
        and plansq.get("data", {}).get("rows") == 25
        and (plansq.get("data", {}).get("columns") or []) ==
            ["id", "date", "group_name", "value", "extra_a", "extra_b"]
        and plansq.get("data", {}).get("guessed_group_key") == "group_name"
        and plansq.get("data", {}).get("guessed_value_key") == "value"
        and all(abs(plansq["descriptives"][g]["mean"]
                    - sum(v) / len(v)) < 1e-12 for g, v in sql_vals.items())
        and (ressq.get("result") or {}).get("test") == "welch_t"
        and ressq.get("status") == "ok" and not ressq.get("failed_hard")
        and (ressq.get("units") or {}).get("unit_status") == "declared_in_values"
        and (ressq.get("units") or {}).get("units", {}).get("value") == "mg",
        {"rc": (rcsqp, rcsq_auto, rcsqo), "kind": plansq.get("data", {}).get("source_kind"),
         "rows": plansq.get("data", {}).get("rows"), "cols": plansq.get("data", {}).get("columns"),
         "means": {g: plansq.get("descriptives", {}).get(g, {}).get("mean")
                   for g in (plansq.get("descriptives") or {})},
         "units": ressq.get("units"), "hard": ressq.get("failed_hard")})

    # ============================ 汇总 ============================
    passed = sum(1 for c in checks if c["status"] == "pass")
    report = {"checks": checks, "total": len(checks), "passed": passed,
              "failed": len(checks) - passed, "ok": passed == len(checks)}
    print(json.dumps({"total": len(checks), "passed": passed, "failed": len(checks) - passed,
                      "ok": passed == len(checks)}, ensure_ascii=False))
    for c in checks:
        if c["status"] != "pass":
            print("FAIL:", c["check"], "|", c["detail"])
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
