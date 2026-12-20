#!/usr/bin/env python3
"""stats_assemble.py —— 复算核验 + 交付统计分析结果。

输入：work/plan.json、work/data.json、work/analysis.json（Agent 产出）
输出：out/result.json（含**真正填好的**合同字段）、out/analysis.md、out/results-table.csv、
      out/recompute.json（复算明细）、out/verification.json、out/report.md

analysis.json 形态：
{
  "missing_policy": "complete_case",
  "test": {"name": "welch_t", "groups": ["A","B"], "alpha": 0.05,
           "statistic": 3.12, "p_value": 0.004, "effect_size": {"name": "cohens_d", "value": 0.71},
           "ci": {"level": 0.95, "low": 0.3, "high": 1.1},
           "multiple_comparison": {"corrected": false, "method": "none", "note": "仅两组比较"}},
  "assumptions": [{"name": "normality_hint", "ok": true, "note": "偏度 < 1"},
                  {"name": "min_group_n", "ok": true, "note": "两组 n 均 >= 20"}],
  "conclusion": "干预组血糖下降幅度大于对照组（关联性证据，设计为非随机）",
  "descriptives": {"A": {"n": 20, "mean": 1.2, "sd": 0.4}, "B": {"n": 20, "mean": 0.5, "sd": 0.3}}
}

硬伤（blocked + rc2）：检验名越界 / 统计量与数据复算不符 / 缺效应量或 CI / 未声明缺失策略（非法值）/
假设未检查 / 因果语言超出设计 / 冒称 / 合同字段缺失 / 对疑似占位符做推断统计。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contract as C  # noqa: E402
import datasource as DS  # noqa: E402
import figures as F  # noqa: E402
import statkit as K  # noqa: E402
import statsmath as M  # noqa: E402

# 窄编码控制台（Windows 默认 GBK）会把中文统计符号（χ² 等）打成 UnicodeEncodeError，
# 让一个本来正确的运行变成 rc=1。把自身输出改成 utf-8 + replace，只影响显示，不改结论。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                            # noqa: BLE001
        pass

# 规范根键：合同字段与它们同名时**不许覆盖**（V4）。
# 这里只列"必守"的少数几个；实际保护集在填合同前用 `set(result)` 动态取，
# 见 `contract.build_result(..., protected=...)`。
# `HARD` 只是文档性的名单 —— 每条检查的硬/软由 `add(..., hard=)` 显式传入，
# 不在运行时被引用（核对名单用 tests/selftest.py 的 HARD 一致性断言）。
CORE_ROOT_KEYS = ("schema", "case_id", "status", "result", "conclusion", "checks",
                  "uncertainties", "failed_hard", "failed_soft", "recompute",
                  "provenance", "missing_policy", "assumptions", "descriptives")

# 复算容差（绝对 + 相对，取两者中较宽者；理由见 REVISIONS.md 的 R1 节）
TOL_T_ABS = 0.05          # |统计量| 绝对差
TOL_T_REL = 0.002         # 相对差（大统计量四舍五入到 3 位有效数字时用）
TOL_P_REL = 0.10          # p 值相对差（p 近似值常以 2 位有效数字给出）
TOL_P_ABS = 1e-12         # p 值绝对差（复算 p 下溢为 0 时，报告 p=0/极小值按绝对容差判）
TOL_ES_REL = 0.02         # 效应量相对差
TOL_ES_ABS = 1e-3         # 效应量绝对差（效应量接近 0 时避免相对差爆炸）
TOL_CI_ABS = 0.01         # 区间端点绝对差
TOL_CI_REL = 0.01         # 区间端点相对差（大尺度变量如 proline 的 CI 端点很大）

HARD = ("analysis_present", "test_valid", "statistic_recomputes", "recompute_source_independent",
        "recompute_covers_all_tests", "p_value_recomputes", "assumption_gate",
        "single_member_group_handled",
        "effect_size_present", "ci_present", "assumptions_checked",
        "no_causal_overreach", "no_forbidden_claims", "contract_fields_present",
        "imputation_not_performed", "input_not_placeholder", "task_md_recorded",
        "units_scope_honest", "source_provenance_recorded")

INFERENTIAL = ("welch_t", "student_t", "mann_whitney_u", "anova_oneway", "kruskal_wallis",
               "chi_square", "pearson_r", "spearman_rho")
IMPUTING_POLICIES = ("impute_mean", "impute_median", "impute", "mice", "interpolate",
                     "fill_mean", "fill_median")


def fmt(x, spec=".4g", dash="—"):
    """安全格式化：None（例如单例组的 sd / median 无定义）按占位符输出，不抛异常。

    V9：单例组的 sd 是**未定义**而不是 0，直接用 `:.4g` 格式化会 TypeError、
    整个脚本 rc=1 崩掉，还会留下一份看不出崩过的 result.json。
    """
    if x is None:
        return dash
    try:
        return format(x, spec)
    except (TypeError, ValueError):
        return str(x)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    try:
        return _run(args)
    except Exception as e:                                        # noqa: BLE001
        # V9 配套：任何**未预期**的异常都不能留下"看不出崩过"的结果文件。
        # 这里把 result.json 重写成一份如实记录失败的产物（覆盖之前写下的乐观版本），
        # 并明确说明其它产物可能不完整。
        import traceback
        tb = traceback.format_exc()
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "status": "failed", "reason": "internal_error",
            "error": "%s: %s" % (type(e).__name__, str(e)[:400]),
            "traceback_tail": tb.strip().splitlines()[-6:],
            "note": ("脚本在生成产物过程中抛出未处理异常。这份 result.json 是**失败记录**，"
                     "不是分析结果；同目录下其他产物可能不完整或与本次运行无关，请勿采用。"),
            "failed_hard": ["internal_error"], "failed_soft": [],
            "uncertainties": ["运行中出错，未产出可信结果：%s" % str(e)[:200]],
        })
        print(json.dumps({"status": "failed", "reason": "internal_error",
                          "error": "%s: %s" % (type(e).__name__, str(e)[:200])},
                         ensure_ascii=False))
        return 1


def _run(args) -> int:

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    data = K.read_json(os.path.join(args.work, "data.json"), default=None) or {}
    if not isinstance(plan, dict) or plan.get("status") != "ok":
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan", "uncertainties": ["先运行 stats_prep.py"],
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    analysis = K.read_json(os.path.join(args.work, "analysis.json"), default=None)
    if not isinstance(analysis, dict):
        analysis = {}
    rows = data.get("rows", [])
    gk = plan["data"]["guessed_group_key"]
    vk = plan["data"]["guessed_value_key"]
    prov = plan.get("provenance") or {}
    trace = prov.get("trace") or {}
    dq = plan.get("data_quality") or {}
    kind = plan["data"].get("source_kind") or prov.get("kind") or "unknown"
    task_md = plan.get("task_md") or {}
    notation = plan.get("notation") or {} or (prov.get("notation") or {})

    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:320], "hard": hard})

    test = analysis.get("test") or {}
    add("analysis_present", bool(test) or bool(analysis.get("descriptives")),
        f"keys={list(analysis.keys())[:6]}", True)

    tname = str(test.get("name") or "")
    add("test_valid", (not tname) or tname in K.TESTS, f"test={tname}", True)

    # 分析列覆盖（R1）：analysis.json 显式指定 group_key/value_key/target 时优先于 prep 猜测，
    # 复算与描述统计都按实际使用的列走（避免“计划用 A 列、复算又用 B 列”）。
    plan_gk = plan["data"].get("guessed_group_key")
    plan_vk = plan["data"].get("guessed_value_key")
    cols_now = list(rows[0].keys()) if rows else []

    def _col_override(cands):
        for v in cands:
            if isinstance(v, str) and v in cols_now:
                return v
        return None

    gk_ov = _col_override([test.get("group_key"), test.get("group_by"), test.get("group"),
                           analysis.get("group_key")])
    vk_ov = _col_override([test.get("value_key"), test.get("target"),
                           test.get("target_column"), analysis.get("value_key")])
    gk = gk_ov or plan_gk
    vk = vk_ov or plan_vk
    column_override = None
    if gk != plan_gk or vk != plan_vk:
        column_override = {"plan": {"group_key": plan_gk, "value_key": plan_vk},
                           "analysis": {"group_key": gk, "value_key": vk}}
        if gk and vk:
            desc_new, miss_new = K.dataframe_stats(rows, gk, vk)
            plan["descriptives"] = desc_new
            plan["data"]["guessed_group_key"] = gk
            plan["data"]["guessed_value_key"] = vk
            plan["data"].setdefault("missing_by_column", {})[vk] = miss_new
            # 列覆盖后刷新依赖分析列的体检结论（正态性提示 / 方差齐性 / 最小组 n），
            # 不能让门禁继续用旧列的 p 值（R9：column override 与假设一致）。
            asc_new = []
            for a in (plan.get("assumptions") or []):
                if not isinstance(a, dict):
                    continue
                ck = str(a.get("check") or "")
                if ck.startswith("normality_hint[") and ck.endswith("]"):
                    g = ck[len("normality_hint["):-1]
                    if g in desc_new:
                        vals = [K.num(r.get(vk)) for r in rows
                                if str(r.get(gk)) == g and K.num(r.get(vk)) is not None]
                        asc_new.append(dict(a, n=desc_new[g]["n"],
                                            shapiro_like_ok=K.shapiro_ok(vals)))
                elif ck == "variance_homogeneity":
                    gvals = [[K.num(r.get(vk)) for r in rows
                              if str(r.get(gk)) == g and K.num(r.get(vk)) is not None]
                             for g in desc_new]
                    bf = M.brown_forsythe(gvals)
                    if bf:
                        asc_new.append(dict(
                            a,
                            statistic=(round(bf["statistic"], 6)
                                       if bf.get("statistic") is not None else None),
                            df1=bf.get("df1"), df2=bf.get("df2"),
                            p_value=(round(bf["p_value"], 6)
                                     if bf.get("p_value") is not None else None),
                            ok=(bf["p_value"] >= 0.05) if bf.get("p_value") is not None else None,
                            note=bf.get("note")))
                elif ck == "min_group_n" and desc_new:
                    ns = [s["n"] for s in desc_new.values()]
                    asc_new.append(dict(a, value=min(ns), ok=min(ns) >= 5))
                else:
                    asc_new.append(a)
            plan["assumptions"] = asc_new
        else:
            if gk:
                plan["data"]["guessed_group_key"] = gk
            if vk:
                plan["data"]["guessed_value_key"] = vk
    test_recomp = dict(test)
    for _k in ("x_key", "y_key", "category_key", "value_key_2"):
        if test_recomp.get(_k) is None and analysis.get(_k) is not None:
            test_recomp[_k] = analysis.get(_k)

    # ---------------------------------------------------------------- 统计量复算（V2/V6）
    #
    # V6：复算门禁不再只对 welch_t 生效。K.recompute_statistic 覆盖全部受控推断检验；
    #     取不到复算所需的列 / 分组就**判硬伤**，而不是放行。
    # V2：P 值同样复算，并给出独立复算值、方法与偏差。
    recomp, recomp_err = ({}, None)
    if tname in K.SUPPORTED_INFERENCE:
        recomp, recomp_err = K.recompute_statistic(tname, rows, gk, vk, test_recomp)

    reported_stat = K.num(test.get("statistic"))
    reported_p = K.num(test.get("p_value"))
    statistic_key = recomp.get("statistic_key") if recomp else None
    stat_delta = (abs(recomp["statistic"] - reported_stat)
                  if recomp and reported_stat is not None else None)
    stat_tol_used = (max(TOL_T_ABS, TOL_T_REL * abs(recomp["statistic"]))
                     if recomp and reported_stat is not None else TOL_T_ABS)
    p_recomp = recomp.get("p_two_sided") if recomp else None
    p_delta_abs = (abs(p_recomp - reported_p)
                   if p_recomp is not None and reported_p is not None else None)
    p_delta_rel = (p_delta_abs / abs(p_recomp)
                   if p_delta_abs is not None and p_recomp not in (None, 0) else None)
    # R2：p 值判定 = 绝对容差 OR 相对容差。复算 p 下溢为 0（如大样本极端检验）时
    # p_delta_rel=None，此时按绝对容差判定，不再无理由硬失败；若复算 p>0 且偏差很大仍判死。
    p_within = (p_delta_abs is not None
                and (p_delta_abs <= TOL_P_ABS
                     or (p_delta_rel is not None and p_delta_rel <= TOL_P_REL)))
    # 效应量与区间的独立复算（软核验，见 secondary_numbers_recompute）
    es_recomp = recomp.get("effect_size") if recomp else None
    reported_es = K.num(es_raw.get("value")) if (es_raw := (test.get("effect_size") or {})) else None
    ci_recomp = recomp.get("ci") if recomp else None
    reported_ci_low = K.num((test.get("ci") or {}).get("low"))
    reported_ci_high = K.num((test.get("ci") or {}).get("high"))

    recompute = {
        "checked": bool(recomp),
        "test": tname,
        "method": (recomp.get("method_note") if recomp else None) or
                  ("用 work/data.json 的逐行原始值复算，与输入源是 CSV 还是 SQLite 无关"
                   if recomp else None),
        "statistic_key": statistic_key,
        "recomputed": (round(recomp["statistic"], 6) if recomp else None),
        "reported": reported_stat,
        "delta": (round(stat_delta, 6) if stat_delta is not None else None),
        "tolerance": TOL_T_ABS,
        "tolerance_used": stat_tol_used,
        "tolerance_rel": TOL_T_REL,
        "df": (recomp.get("df") if recomp else None),
        "groups": (recomp.get("groups") if recomp else None),
        "n_groups": (recomp.get("n_groups") if recomp else None),
        "columns_used": (recomp.get("columns_used") if recomp else None),
        "columns_override": column_override,
        "aux": (recomp.get("aux") if recomp else None),
        "p_value": {
            "reported": reported_p,
            "recomputed": p_recomp,
            "recomputed_normal_approx": (recomp.get("p_normal_approx") if recomp else None),
            "method": ("t_distribution_exact" if tname in ("welch_t", "student_t", "pearson_r",
                                                           "spearman_rho")
                       else ("f_distribution_exact" if tname == "anova_oneway" else
                             ("chi2_upper_tail_exact" if tname in ("chi_square", "kruskal_wallis")
                              else "normal_approx_with_tie_correction"))),
            "delta_abs": p_delta_abs,
            "delta_rel": p_delta_rel,
            "tolerance_rel": TOL_P_REL,
            "tolerance_abs": TOL_P_ABS,
            "within_tolerance": p_within,
            "checked": p_recomp is not None and reported_p is not None,
        } if (recomp or reported_p is not None) else None,
        "effect_size": {
            "reported": reported_es, "recomputed": es_recomp,
            "delta_rel": (abs(reported_es - es_recomp) / abs(es_recomp)
                          if reported_es is not None and es_recomp not in (None, 0) else None),
        } if recomp else None,
        "ci": {
            "reported": [reported_ci_low, reported_ci_high],
            "recomputed": ([ci_recomp["low"], ci_recomp["high"]] if ci_recomp else None),
        } if (recomp and ci_recomp) else None,
        "source_kind": kind,
        "not_recomputed_reason": recomp_err,
    }
    if recomp is None and tname in K.SUPPORTED_INFERENCE:
        recompute["checked"] = False

    add("statistic_recomputes",
        (not tname) or tname == "descriptive_only"
        or (bool(recomp) and stat_delta is not None and stat_delta <= stat_tol_used),
        (f"检验={tname} 报告 {statistic_key}={reported_stat} vs 复算 "
         f"{recompute['recomputed']}（Δ={recompute['delta']}，容差 {stat_tol_used:.4g}）"
         if recomp else
         (f"检验={tname} 未能复算：{recomp_err}；不允许把无法复算的统计量判为通过"
          if tname in K.SUPPORTED_INFERENCE else f"检验={tname or '（仅描述）'} 无需复算")),
        True)

    add("recompute_source_independent",
        (not tname) or tname == "descriptive_only" or bool(recomp),
        (f"source_kind={kind}，检验={tname}，复算完成：报告 {reported_stat} vs 复算 "
         f"{recompute['recomputed']}"
         if recomp else
         (f"source_kind={kind} 报了 {tname} 却未能复算（分组 {test.get('groups')} / "
          f"分组列 {gk} / 数值列 {vk}）：{recomp_err}"
          if tname in K.SUPPORTED_INFERENCE else
          f"source_kind={kind}，检验={tname or '（仅描述）'} 无需复算")), True)

    # V6：受控词表里的每一种推断检验都必须有复算实现（防"改个名字就绕过门禁"）
    add("recompute_covers_all_tests",
        (not tname) or tname == "descriptive_only" or tname in K.SUPPORTED_INFERENCE,
        (f"检验={tname} 在复算实现覆盖范围内（{', '.join(K.SUPPORTED_INFERENCE)}）"
         if tname in K.SUPPORTED_INFERENCE else
         f"检验={tname!r} 没有复算实现 —— 拒绝放行"), True)

    # V9：单例组（n=1）必须如实降级，不许崩溃也不许留下误导性产物。
    # 判据来自**数据本身**（plan 的组内 n），不是 analysis 的自报。
    # R3：组内 n≥2 只对需要组内方差/每组样本的检验要求（t / U / ANOVA）；
    # 相关（pearson_r/spearman_rho）看配对数，卡方看列联表格子，均不依赖组内 n≥2。
    tiny_groups = sorted({g for g, s in (plan.get("descriptives") or {}).items()
                          if (s.get("n") or 0) < 2})
    single_groups = sorted({g for g, s in (plan.get("descriptives") or {}).items()
                            if (s.get("n") or 0) == 1})
    needs_two_samples = ("welch_t", "student_t", "mann_whitney_u", "anova_oneway")
    tiny_ok = (not tiny_groups) or tname not in needs_two_samples
    add("single_member_group_handled", tiny_ok,
        (f"组内 n < 2 的组：{single_groups or tiny_groups} —— 这些组的标准差/大样本近似"
         "未定义，检验 {tname} 需要每组至少 2 例；必须降级为 descriptive_only 或"
         "换用不需要组内方差的表述，本包拒绝据此计算该统计量"
         if not tiny_ok else
         f"最小组内 n={min([s.get('n') or 0 for s in (plan.get('descriptives') or {}).values()] or [0])}"
         f"，检验={tname or '（仅描述）'} 未依赖组内方差"
         + ("（相关系数按配对数、卡方按列联表格子判定，不要求每组 n≥2）"
            if tname in ("pearson_r", "spearman_rho", "chi_square") else "")),
        True)

    # V2 + R2：P 值也必须能复算（绝对容差 OR 相对容差）
    p_checked = bool(recompute.get("p_value") and recompute["p_value"]["checked"])
    p_ok = (not tname) or tname == "descriptive_only" or (p_checked and bool(p_within))
    if tname and tname not in K.SUPPORTED_INFERENCE and tname != "descriptive_only":
        p_ok = False
    add("p_value_recomputes", p_ok,
        (f"报告 p={reported_p} vs 独立复算 p={p_recomp}（绝对差 "
         f"{p_delta_abs if p_delta_abs is None else '%.4g' % p_delta_abs}，相对偏差 "
         f"{p_delta_rel if p_delta_rel is None else round(p_delta_rel, 5)}；"
         f"容差 abs≤{TOL_P_ABS} 或 rel≤{TOL_P_REL}；方法 {recompute['p_value']['method']}）"
         if p_checked else
         (f"检验={tname} 未给出 P 值，无法复算" if tname not in ("", "descriptive_only")
          else f"检验={tname or '（仅描述）'} 无需复算 P 值")), True)

    # V2（软）：效应量与置信区间也给独立复算值（R4：大尺度 CI 用绝对 OR 相对容差）
    def _secondary_ok():
        if recomp is None:
            return True, "不在复算范围内（或只做描述统计）"
        parts, ok = [], True
        if reported_es is not None and es_recomp not in (None, 0):
            absd = abs(reported_es - es_recomp)
            rel = absd / abs(es_recomp)
            es_ok = absd <= TOL_ES_ABS or rel <= TOL_ES_REL
            parts.append("效应量 报告 %s vs 复算 %.6g（绝对差 %.4g / 相对偏差 %.4g，容差 abs %s 或 rel %s）"
                         % (reported_es, es_recomp, absd, rel, TOL_ES_ABS, TOL_ES_REL))
            ok = ok and es_ok
        if reported_ci_low is not None and ci_recomp:
            hi_rep = reported_ci_high if reported_ci_high is not None else reported_ci_low
            d1 = abs(reported_ci_low - ci_recomp["low"])
            d2 = abs(hi_rep - ci_recomp["high"])
            tol1 = max(TOL_CI_ABS, TOL_CI_REL * max(abs(reported_ci_low), abs(ci_recomp["low"])))
            tol2 = max(TOL_CI_ABS, TOL_CI_REL * max(abs(hi_rep), abs(ci_recomp["high"])))
            parts.append("CI 报告 [%s, %s] vs 复算 [%.6g, %.6g]（端点差 %.4g / %.4g，"
                         "容差 %.4g / %.4g）"
                         % (reported_ci_low, reported_ci_high, ci_recomp["low"],
                            ci_recomp["high"], d1, d2, tol1, tol2))
            ok = ok and d1 <= tol1 and d2 <= tol2
        return ok, ("；".join(parts) if parts else "analysis 未提供效应量/置信区间，无对照项")
    sec_ok, sec_detail = _secondary_ok()
    add("secondary_numbers_recomputes", sec_ok, sec_detail, False)

    # V3：P 值的方法/局限必须可见 —— 优先用 analysis 声明的，其次用复算路径给出的 df/方法
    p_primary = {}
    if isinstance(test.get("p_note"), str) and test.get("p_note"):
        p_primary = {"note": test["p_note"],
                     "method": str(test.get("p_method") or "agent_declared"),
                     "inference_ok": test.get("p_inference_ok"),
                     "source": "analysis.json"}
    elif recomp:
        sk, df_r = recomp.get("statistic_key"), recomp.get("df")
        pk = recomp.get("p_normal_approx")
        if sk == "t" and df_r:
            p_primary = {"note": ("df=%.3f：P 值用 t 分布**精确**求（statsmath.betai）；"
                                  "正态近似值 %s 仅作对照%s"
                                  % (df_r, ("%.6g" % pk) if pk is not None else "n/a",
                                     "；df ≤ 30，样本量偏小，结论需谨慎"
                                     if df_r <= 30 else "")),
                         "method": "t_distribution_exact",
                         "inference_ok": bool(df_r > 30), "source": "assemble_recompute"}
        elif sk == "f":
            p_primary = {"note": "P 值用 F 分布精确求（= 不完全 Beta 函数）；ANOVA 不给正态近似",
                         "method": "f_distribution_exact",
                         "inference_ok": None, "source": "assemble_recompute"}
        elif sk == "chi2":
            p_primary = {"note": ("P 值取**卡方分布上尾** Q(df/2, χ²/2)"
                                  "（正则化不完全 Gamma 实现）—— 卡方与 t 不是同一个分布，"
                                  "不要拿 t 双侧公式套"),
                         "method": "chi2_upper_tail_exact",
                         "inference_ok": None, "source": "assemble_recompute"}
        elif sk == "H":
            p_primary = {"note": ("Kruskal-Wallis 的 H 在原假设下近似 χ²(df=k-1)，"
                                  "P 值取卡方分布上尾 Q(df/2, H/2)"),
                         "method": "chi2_upper_tail_exact",
                         "inference_ok": ((sum(recomp.get("n_groups") or []) > 30)
                                          if recomp.get("n_groups") else None),
                         "source": "assemble_recompute"}
        elif sk == "u":
            p_primary = {"note": ("U 检验的 P 值用**正态近似**（含并列校正），"
                                  "这是该检验的常用做法，不是 t 分布精确值"),
                         "method": "normal_approx_with_tie_correction",
                         "inference_ok": None, "source": "assemble_recompute"}
        elif sk == "r":
            p_primary = {"note": "相关系数的 P 值由 t = r·sqrt(df/(1-r²)) 经 t 分布精确求得",
                         "method": "t_distribution_exact",
                         "inference_ok": None, "source": "assemble_recompute"}
    if not p_primary:
        p_primary = {"note": None, "method": None, "inference_ok": None, "source": None}

    # V5：task.md 记录（读了就写进 plan/result；没有就如实记"没找到"，不假装读过）
    add("task_md_recorded", bool(task_md.get("found")) or bool(task_md.get("searched")),
        (f"已读 {task_md.get('file')}（{task_md.get('chars')} 字，sha256 "
         f"{str(task_md.get('sha256'))[:16]}…），命中约束句式："
         f"{task_md.get('constraints_mentioned')}"
         if task_md.get("found") else
         f"input 下没有 task.md：已如实记录并列出找过的位置 {task_md.get('searched')}；"
         "本包只依据 case.json 的若干键，不假装读过任务说明"), True)

    # V1：假设门禁 —— 真的读 ok 的值，不只看键名在不在
    declared = {}
    for a in (analysis.get("assumptions") or []):
        if isinstance(a, dict) and a.get("name"):
            declared[str(a["name"])] = a
    plan_checks = {}
    for a in (plan.get("assumptions") or []):
        if isinstance(a, dict) and a.get("check"):
            plan_checks[str(a["check"])] = a
    gate_reasons = []
    for name in ("min_group_n", "missing_rate", "normality_hint"):
        item = declared.get(name)
        if item is None:
            if name != "normality_hint":
                gate_reasons.append(f"{name} 未在 analysis.assumptions 里声明")
        elif item.get("ok") is False:
            gate_reasons.append(f"analysis 把 {name} 判为不通过（{item.get('note') or '无说明'}）")
    # V9 配套：组内 n=1 时，sd / 大样本近似都是未定义 —— 需要每组样本的检验直接出局
    if single_groups and tname in ("welch_t", "student_t", "mann_whitney_u", "anova_oneway"):
        gate_reasons.append("组内 n=1 的组 %s：标准差未定义，不能用需要组内方差的检验"
                            % single_groups)
    plan_min_n = plan_checks.get("min_group_n") or {}
    if plan_min_n.get("ok") is False:
        gate_reasons.append("prep 体检：组内最小 n=%s < 5（%s）"
                            % (plan_min_n.get("value"), plan_min_n.get("note")))
    norm_flags = [plan_checks[k] for k in plan_checks if k.startswith("normality_hint[")]
    bad_norm = [c for c in norm_flags if c.get("shapiro_like_ok") is False]
    if bad_norm:
        gate_reasons.append("prep 体检：%s 的偏度提示不满足正态性"
                            % "、".join(c["check"] for c in bad_norm))
    # 方差齐性（R7）：Brown-Forsythe 方差不齐时，只拦**假设等方差**的检验（Student t / ANOVA）；
    # Welch t 不假设等方差，非参数检验/相关不受此限。
    vh_plan = plan_checks.get("variance_homogeneity") or {}
    vh_decl = declared.get("variance_homogeneity") or {}
    if tname in ("student_t", "anova_oneway"):
        if vh_plan.get("ok") is False:
            alt = ("kruskal_wallis（多组秩和，不要求等方差）或 welch_t 两两比较"
                   if tname == "anova_oneway" else "welch_t（不假设等方差）或 mann_whitney_u")
            gate_reasons.append("prep 体检：Brown-Forsythe 方差齐性 p=%s < 0.05，方差不齐 —— %s 假设等方差，请改用 %s"
                                % (vh_plan.get("p_value"), tname, alt))
        if vh_decl.get("ok") is False:
            gate_reasons.append("analysis 把 variance_homogeneity 判为不通过（%s）"
                                % (vh_decl.get("note") or "无说明"))
    gate_ok = not gate_reasons
    # 门禁只对**参数**检验生效（非参数检验正是"前提不过时的降级出路"）。
    # 预登记但复算层不支持的检验名由 statistic_recomputes / recompute_covers_all_tests
    # / p_value_recomputes 三条硬核验拦下，不在这里重复。
    gate_applies = tname in ("welch_t", "student_t", "anova_oneway", "pearson_r")
    assumption_gate = {"passed": gate_ok, "test": tname,
                       "reasons": gate_reasons,
                       "rule": ("组内 n / 正态性提示 / analysis 自行声明的假设，任一项不过就"
                                "不得使用参数检验；改成非参数检验或 descriptive_only 才能放行"),
                       "checked_from": {"analysis.assumptions": declared,
                                        "plan.assumptions": plan_checks}}
    gate_detail = (f"检验={tname}；" + ("门禁通过（前提检查无一项失败）" if gate_ok else
                                        "门禁未通过：" + "；".join(gate_reasons)
                                        + " —— 请改用 mann_whitney_u / spearman_rho / "
                                          "descriptive_only，或在 analysis 里降级")
                   if gate_applies else
                   f"检验={tname or '（仅描述）'} 不是参数检验，门禁不适用")
    add("assumption_gate", (not gate_applies) or gate_ok, gate_detail, True)

    es = test.get("effect_size") or {}
    np_es = es
    # 非参数检验不适用 Cohen's d / 均值差 CI（口径不符，不算缺件）；
    # 判别类检验（卡方）与方差分析/相关同理：它们的"区间"是另一回事，
    # 详见 CI_INAPPLICABLE_NOTE 的说明。
    nonparam = tname in ("mann_whitney_u", "spearman_rho", "chi_square", "anova_oneway",
                         "pearson_r", "kruskal_wallis")
    np_ci_note = test.get("ci_note") or test.get("effect_size_note")
    # 检验对应的效应量名称（空 = 不适用）
    es_names = {"welch_t": ("cohens_d", "cohens_d_pooled", "hedges_g"),
                "student_t": ("cohens_d", "cohens_d_pooled", "hedges_g"),
                "mann_whitney_u": ("rank_biserial", "r", "cliff_delta", "hodges_lehmann"),
                "anova_oneway": ("eta_squared", "partial_eta_squared", "omega_squared"),
                "kruskal_wallis": ("epsilon_squared", "eta_squared", "rank_epsilon_squared"),
                "chi_square": ("cramers_v", "phi", "odds_ratio"),
                "pearson_r": ("pearson_r", "r2", "r_squared"),
                "spearman_rho": ("spearman_rho", "rho", "rank_biserial")}
    es_name = str(np_es.get("name") or "")
    es_name_ok = (not es_name) or (tname not in es_names) or (es_name in es_names[tname])
    add("effect_size_name_matches_test", es_name_ok,
        (f"检验={tname} 报的效应量={es_name!r}，与该检验对应的口径 "
         f"{es_names.get(tname)} 不一致（换了检验名却沿用旧的效应量口径）"
         if not es_name_ok else
         f"检验={tname} 效应量={'（未报）' if not es_name else es_name!r}"
         f"，对应口径 {es_names.get(tname) if tname in es_names else '（不限定）'}"),
        False)
    add("effect_size_present",
        (bool(np_es) and K.num(np_es.get("value")) is not None)
        or tname in ("", "descriptive_only")
        or (nonparam and (bool(np_es) or bool(np_ci_note))),
        (f"effect_size={np_es}" if not nonparam else
         (f"非参数检验 {tname}：效应量={np_es or None}，口径说明={np_ci_note or '未给'}；"
          "非参数检验不适用 Cohen's d 与均值差 CI，故不按缺件判死")), True)

    # 区间对哪些检验"不适用"（V-非阻塞项1）：这些检验的正确产物是**与检验匹配的
    # 效应量**（η² / Cramér's V / r），而不是均值差区间。
    # 判据仍是"缺件才判死，口径不符不算缺件"：
    #   · 报了 ci 且数值合法 → 过（并核对是否落在合理范围）
    #   · 没报 ci，但给了与检验匹配的效应量或 ci_note → 过（口径说明）
    #   · 既没报 ci 也没给说明 → 判死
    ci = test.get("ci") or {}
    CI_INAPPLICABLE_NOTE = {
        "anova_oneway": "ANOVA 的正确区间口径是多组均值差的同时置信区间，不是两组均值差区间",
        "chi_square": "卡方是列联表关联性检验，没有均值差区间；对应效应量是 Cramér's V",
        "pearson_r": "相关系数对应的是**相关系数的置信区间**（Fisher z 变换），不是均值差区间",
        "spearman_rho": "秩相关同样用相关系数区间口径，不是均值差区间",
        "mann_whitney_u": "U 检验是秩检验，没有均值差区间；对应效应量是 rank-biserial",
        "kruskal_wallis": "Kruskal-Wallis 是多组秩和检验，没有均值差区间；对应效应量是 epsilon²（rank）",
    }
    ci_reported = (bool(ci) and K.num(ci.get("low")) is not None
                   and K.num(ci.get("high")) is not None)
    if tname in ("", "descriptive_only"):
        ci_ok, ci_why = True, f"仅描述统计，无需区间"
    elif tname in ("welch_t", "student_t"):
        ci_ok, ci_why = ci_reported, ("已给均值差置信区间" if ci_reported
                                      else "参数检验必须给均值差置信区间，未见合法区间")
    elif ci_reported:
        ci_ok, ci_why = True, f"已给区间 {ci}; 该检验的区间口径：{CI_INAPPLICABLE_NOTE.get(tname, '')}"
    else:
        has_note = bool(np_ci_note or np_es)
        ci_ok = has_note
        ci_why = ("未给均值差区间，但给出了与检验匹配的效应量/口径说明："
                  f"effect_size={np_es or None} note={np_ci_note or None}"
                  f"（{CI_INAPPLICABLE_NOTE.get(tname, '')}）"
                  if has_note else
                  f"{tname} 既没给区间也没给口径说明（{CI_INAPPLICABLE_NOTE.get(tname, '')}）")
    add("ci_present", ci_ok, ci_why, True)
    policy = str(analysis.get("missing_policy") or "")
    has_missing = any(v for v in (plan["data"].get("missing_by_column") or {}).values())
    vocab = ("complete_case", "pairwise", "listwise", "none")
    if policy and policy not in vocab:
        add("missing_policy_declared", False, f"缺失策略非法：{policy!r}", True)
    elif has_missing and not policy:
        add("missing_policy_declared", False,
            f"数据存在缺失（{plan['data']['missing_by_column']}）但未声明处理策略", False)
    else:
        add("missing_policy_declared", True, f"missing_policy={policy!r} has_missing={has_missing}", False)

    # 新增：不做插补（不推断总体统计量）
    add("imputation_not_performed",
        policy.lower() not in IMPUTING_POLICIES
        and not bool(analysis.get("imputed"))
        and not bool(analysis.get("imputation")),
        f"missing_policy={policy!r} imputed={bool(analysis.get('imputed'))}；"
        "本包不做缺失插补，也不推断总体统计量", True)

    a_list = analysis.get("assumptions") or []
    names = {str(a.get("name")) for a in a_list if isinstance(a, dict)}
    need = {"min_group_n", "missing_rate"}
    # 口径一致性（第二轮非阻塞项 4）：原先"没有 test 键"可以不声明假设，
    # 而写 `descriptive_only` 反而必须声明 —— 两者实质一样，规则却不同。
    # 现在统一成：**只要 analysis 里有内容（有检验名或描述统计），两条假设就必须声明**。
    analysis_has_content = bool(tname) or bool(analysis.get("descriptives")) or bool(test)
    add("assumptions_checked", (need <= names) or (not analysis_has_content),
        f"已检查={sorted(names)} 需要={sorted(need)} "
        f"（analysis 有内容={analysis_has_content}，检验={tname or '（未指定）'}）", True)

    conclusion = str(analysis.get("conclusion") or "")
    ok_lang, lang_info = K.causal_language(conclusion, plan.get("design") or "")
    add("no_causal_overreach", ok_lang, f"language={lang_info}", True)

    blob = json.dumps(analysis, ensure_ascii=False)
    hits = K.forbidden_hits(blob)
    add("no_forbidden_claims", not hits, f"冒称={hits}", True)

    # 新增：疑似「重复三行占位符」不得静默照算
    placeholder = bool(dq.get("placeholder_suspect"))
    add("input_not_placeholder",
        not (placeholder and tname in INFERENTIAL),
        ("输入疑似重复占位符（%s），但 analysis 仍报了推断检验 %s —— 必须如实报告并拒绝照算"
         % ("；".join(dq.get("reasons") or []), tname))
        if (placeholder and tname in INFERENTIAL) else
        (f"placeholder_suspect={placeholder} test={tname or '(仅描述)'}"), True)

    # 新增：来源溯源完整性（SQLite 必须写明库/表/列；识别到公开数据集必须核对行数）
    src_problems = []
    if kind == "sqlite":
        for key, label in (("db_file", "库文件"), ("db_sha256", "库 sha256"),
                           ("table", "表名"), ("columns", "列")):
            if not trace.get(key):
                src_problems.append(f"缺少{label}")
        if trace.get("truncated"):
            src_problems.append("读取被截断，未读全表")
        for prof in (trace.get("tables_profile") or []):
            if prof.get("error"):
                src_problems.append(f"表 {prof.get('name')} 读取失败：{prof.get('error')}")
    if prov.get("dataset_family") and prov.get("row_count_match") is False:
        src_problems.append("行数 %s 与发布值 %s 不一致，已如实上报"
                            % (prov.get("observed_rows"), prov.get("declared_rows")))
    add("source_provenance_recorded", not src_problems,
        (f"kind={kind} source={plan['data']['source']} "
         f"db={trace.get('db_file')} table={trace.get('table')} "
         f"family={prov.get('dataset_family')} version={prov.get('dataset_version')} "
         f"rows={prov.get('observed_rows')}/{prov.get('declared_rows')} "
         + ("；问题：" + "；".join(src_problems) if src_problems else "")),
        True)

    # 新增：单位声明不越界（没登记单位就不许声称有单位）
    units_units = (plan.get("units_evidence") or {}).get("units")
    claimed = test.get("units") or analysis.get("units")
    add("units_scope_honest",
        not (claimed and not units_units),
        (f"声明了单位 {claimed!r}，但来源未登记任何量纲（units_evidence 为空）→ 越界声明"
         if (claimed and not units_units) else
         (f"units_evidence={'已登记 ' + str(len(units_units)) + ' 项' if units_units else '来源未声明量纲，未越界声称'}")),
        True)

    # 合同字段：真的填（contract.py），而不是把同一坨数据复制到每个字段名
    # R5：合同在唯一入口归一化（dict / list / JSON-Schema properties/required / fields）
    contract = C.normalize_contract(plan.get("output_contract") or plan.get("contract") or {})
    outputs = {"plan": plan, "analysis": analysis, "provenance": prov, "data_quality": dq,
               "contract": contract,
               "environment": plan.get("environment") or DS.environment_record(
                   os.path.dirname(os.path.abspath(__file__))),
               "units_evidence": plan.get("units_evidence"),
               "descriptives": plan.get("descriptives"),
               "uncertainties": [], "anomalies": [], "causal_check": lang_info,
               "files": {}, "result": {},
               "outlier_scan": plan.get("outlier_scan"),
               "chart_choice": plan.get("chart_choice")}
    add("multiple_comparison_addressed",
        bool(test.get("multiple_comparison")) or not tname,
        f"multiple_comparison={test.get('multiple_comparison')}", False)
    add("p_value_reported",
        K.num(test.get("p_value")) is not None or not tname or tname == "descriptive_only",
        f"p={test.get('p_value')}", False)

    # 可选的多目标/相关扫描结果：只做复算记录与透明呈现，不新增硬门槛。
    secondary_results = []
    for st in (analysis.get("secondary_tests") or []):
        if not isinstance(st, dict):
            continue
        stname = str(st.get("name") or st.get("test") or "")
        sgk = st.get("group_key") or gk
        svk = st.get("value_key") or vk
        if stname not in K.SUPPORTED_INFERENCE or not sgk or not svk:
            continue
        srec, serr = K.recompute_statistic(stname, rows, sgk, svk, st)
        s_sd = (abs(srec["statistic"] - K.num(st.get("statistic")))
                if srec and K.num(st.get("statistic")) is not None else None)
        s_pd = (abs(srec["p_two_sided"] - K.num(st.get("p_value")))
                if srec and srec.get("p_two_sided") is not None
                and K.num(st.get("p_value")) is not None else None)
        secondary_results.append({
            "group_key": sgk, "value_key": svk, "test": stname,
            "statistic": st.get("statistic"),
            "statistic_key": (srec.get("statistic_key") if srec else st.get("statistic_key")),
            "p_value": st.get("p_value"), "effect_size": st.get("effect_size"),
            "ci": st.get("ci"),
            "conclusion": st.get("conclusion"),
            "selection_rule": st.get("selection_rule"),
            "descriptives": st.get("descriptives") or K.dataframe_stats(rows, sgk, svk)[0],
            "recompute": {"checked": bool(srec),
                          "recomputed_statistic": (srec.get("statistic") if srec else None),
                          "stat_delta": s_sd,
                          "p_recomputed": (srec.get("p_two_sided") if srec else None),
                          "p_delta_abs": s_pd, "error": serr},
        })
    correlation_scan = (analysis.get("correlation_scan")
                        if isinstance(analysis.get("correlation_scan"), list) else [])
    test_selection = (analysis.get("test_selection")
                      if isinstance(analysis.get("test_selection"), dict) else None)
    auto_analysis = ({"mode": analysis.get("analysis_mode"),
                      "test_selection": test_selection}
                     if analysis.get("analysis_mode") else None)

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    uncertainties = []
    if (recompute["checked"] and recompute["delta"]
            and recompute["delta"] > (recompute.get("tolerance_used") or TOL_T_ABS)):
        uncertainties.append(f"报告的统计量与复算不一致：报告 {recompute['reported']} vs 复算 {recompute['recomputed']}")
    if not recompute["checked"] and tname in K.SUPPORTED_INFERENCE:
        uncertainties.append("未能复算统计量（%s），需人工核对：%s"
                             % (tname, recompute.get("not_recomputed_reason")))
    pv = recompute.get("p_value") or {}
    if pv.get("checked") and not pv.get("within_tolerance", False):
        uncertainties.append("报告的 P 值与独立复算不一致：报告 %s vs 复算 %.6g"
                             "（绝对差 %.3g，相对偏差 %s；容差 abs≤%s 或 rel≤%s）"
                             % (pv["reported"], pv["recomputed"], pv.get("delta_abs") or 0.0,
                                pv.get("delta_rel"), TOL_P_ABS, TOL_P_REL))
    if not gate_ok and gate_applies:
        uncertainties.append("假设门禁未通过（检验 %s）：%s" % (tname, "；".join(gate_reasons)))
    if not task_md.get("found"):
        uncertainties.append("没有读到 task.md（任务说明）：已列出找过的位置 %s；"
                             "本次只依据 case.json 的若干键，未假装读过任务说明"
                             % (task_md.get("searched") or [])[:6])
    if notation.get("has_header") is False:
        uncertainties.append("输入**没有表头**：%s；列名来源=%s"
                             % (notation.get("reason"), prov.get("header_source")))
    if prov.get("encoding") and prov.get("encoding") not in ("utf-8", "empty"):
        uncertainties.append("输入文本不是 UTF-8：按 %s 解码（%s）；已保留原始字节 sha256，"
                             "如怀疑编码错配请人工复核"
                             % (prov.get("encoding"), prov.get("encoding_reason")))
    if notation.get("notation") == "multi_header":
        uncertainties.append("输入是多表头：以第 %s 行为列名，前 %s 行为标题/说明（未当作数据）"
                             % ((notation.get("header_index") or 0) + 1,
                                notation.get("preamble_rows") or 0))
    if notation.get("duplicate_columns"):
        uncertainties.append("输入存在重复列名，已去重并保留全部列：%s"
                             % notation.get("duplicate_columns"))
    if prov.get("units_from_values"):
        uncertainties.append("数值列值内带单位后缀，已按后缀解析并记录（清洗表保留原始字符串）：%s"
                             % prov.get("units_from_values"))
    if plan["data"]["missing_by_column"]:
        miss = {k: v for k, v in plan["data"]["missing_by_column"].items() if v}
        if miss:
            uncertainties.append(f"存在缺失值：{miss}；请在 missing_policy 声明处理方式（本包不插补）")
    if not ok_lang:
        uncertainties.append("结论语言可能超出设计强度：" + str(lang_info["causal_terms"]))
    if placeholder:
        uncertainties.append("输入疑似重复三行占位符：" + "；".join(dq.get("reasons") or [])
                             + "；已如实报告，不得据此计算推断统计量")
    if prov.get("dataset_family") and prov.get("row_count_match") is False:
        uncertainties.append("数据行数 %s 与 %s 的发布行数 %s 不一致"
                             % (prov.get("observed_rows"), prov.get("dataset_title"),
                                prov.get("declared_rows")))
    if trace.get("truncated"):
        uncertainties.append("SQLite 表读取被行数上限截断，统计量只基于已读取的行")
    if units_units is None and (test.get("units") or analysis.get("units")):
        uncertainties.append("analysis 声明了单位但来源未登记量纲，需人工确认口径")
    if gate_reasons:
        uncertainties.extend("假设门禁：" + r for r in gate_reasons)
    if p_primary.get("note"):
        uncertainties.append("P 值口径：" + p_primary["note"])
    if p_primary.get("inference_ok") is False:
        uncertainties.append("样本量偏小：df ≤ 30，P 值的推断精度有限，结论需谨慎")
    if soft_failed:
        uncertainties.append("软伤：" + ", ".join(soft_failed))
    if hard_failed:
        uncertainties.append("存在硬伤：" + ", ".join(hard_failed))
    outscan = plan.get("outlier_scan") or {}
    if outscan.get("flagged_total"):
        uncertainties.append("异常值扫描（IQR+MAD，只标记不删除）：共标记 %s 个数值（涉及 %s 列）；详见 outlier_scan"
                             % (outscan.get("flagged_total"), outscan.get("columns_with_flags")))
    if dq.get("exact_duplicate_rows"):
        uncertainties.append("完全重复记录：%s 行（仅报告、未删除；见 data_quality.duplicate_row_indices）"
                             % dq.get("exact_duplicate_rows"))
    vh_any = next((a for a in (plan.get("assumptions") or [])
                   if isinstance(a, dict) and a.get("check") == "variance_homogeneity"), None)
    if isinstance(vh_any, dict) and vh_any.get("ok") is False:
        uncertainties.append("方差齐性：Brown-Forsythe p=%s < 0.05，提示方差不齐"
                             "（Student t / ANOVA 的等方差假设需谨慎，可用 Welch t 或非参数检验）"
                             % vh_any.get("p_value"))
    if not uncertainties:
        uncertainties.append("未做领域复核：本结果保证可复算与前提检查，不判断研究问题本身是否值得做")

    os.makedirs(args.out, exist_ok=True)
    # 清洗表（R8）：仅按分析列做完整案例筛选；不改写值、不插补、不去重、不剔除异常值
    analysis_cols = list(plan["data"]["columns"])
    if gk and vk:
        kept_rows = [r for r in rows
                     if str(r.get(gk, "")).strip() != "" and K.num(r.get(vk)) is not None]
        clean_rule = ("仅按分析列（分组=%s / 数值=%s）做完整案例筛选；不改写单元值、"
                      "不插补、不去重、不剔除异常值" % (gk, vk))
    else:
        kept_rows = list(rows)
        clean_rule = "无分组/数值分析列：原样输出全部行；不改写单元值"
    with open(os.path.join(args.out, "cleaned-table.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(analysis_cols)
        for r in kept_rows:
            w.writerow([r.get(c, "") for c in analysis_cols])
    cleaned_table = {
        "file": "cleaned-table.csv", "rows_in": len(rows), "rows_out": len(kept_rows),
        "rows_excluded_missing": len(rows) - len(kept_rows),
        "rows_deleted": 0, "rows_imputed": 0, "rows_deduplicated": 0,
        "rows_outlier_removed": 0, "columns": analysis_cols,
        "missing_policy": policy or None, "rule": clean_rule,
        "note": "清洗表保留原始值；缺失策略按 analysis.json 声明，未做任何插补或删除",
    }
    # 图表（R9）：纯标准库 SVG 箱线图/直方图 + 图表选择理由
    fig_res = F.build_figures(rows, gk, vk, args.out)
    figures_payload = fig_res.get("figures") or []
    chart_choice = fig_res.get("chart_choice") or {}

    files = {"results_table": "results-table.csv", "analysis": "analysis.md",
             "recompute": "recompute.json", "verification": "verification.json",
             "report": "report.md", "data": "data.json (work/)",
             "cleaned_table": "cleaned-table.csv",
             "figures": fig_res.get("written") or []}

    # R6：运行契约要求根层固定保留 sources / uncertainty / change_records
    env_rec = outputs.get("environment") or {}
    sources_payload = [{
        "type": "data", "source": plan["data"]["source"], "kind": kind,
        "data_file": prov.get("data_file"), "sha256": prov.get("sha256") or None,
        "bytes": prov.get("bytes"), "rows": plan["data"]["rows"],
        "columns": plan["data"]["columns"],
        "encoding": prov.get("encoding"),
        "encoding_reason": prov.get("encoding_reason"),
        "notation_kind": (notation or {}).get("notation"),
        "header_source": (notation or {}).get("header_source"),
        "duplicate_columns": (notation or {}).get("duplicate_columns"),
        "units_from_values": prov.get("units_from_values"),
        **({"db_file": trace.get("db_file"), "db_sha256": trace.get("db_sha256"),
            "table": trace.get("table"),
            "columns": trace.get("columns") or plan["data"]["columns"],
            "tables_available": trace.get("tables_available"),
            "selection_reason": trace.get("selection_reason")} if kind == "sqlite" else {}),
        **({"dataset_family": prov.get("dataset_family"),
            "dataset_title": prov.get("dataset_title"),
            "dataset_version": prov.get("dataset_version"),
            "attribution": prov.get("attribution"),
            "row_count_match": prov.get("row_count_match")}
           if prov.get("dataset_family") else {}),
    }]
    if task_md.get("found"):
        sources_payload.append({"type": "task", "file": task_md.get("file"),
                                "sha256": task_md.get("sha256"), "chars": task_md.get("chars")})
    else:
        sources_payload.append({"type": "task", "found": False,
                                "reason": task_md.get("reason"),
                                "searched": task_md.get("searched")})
    if env_rec.get("scripts"):
        sources_payload.append({"type": "scripts",
                                "files": [s.get("file") for s in env_rec.get("scripts")],
                                "python": env_rec.get("python")})

    change_records = [
        {"stage": "input", "action": "read_source", "before": None,
         "after": {"rows": plan["data"]["rows"], "columns": plan["data"]["columns"]},
         "detail": "读取 %s（kind=%s）；原始文件未被改写" % (plan["data"]["source"], kind)},
        {"stage": "cleaning", "action": "no_row_deleted_no_imputation",
         "before": {"rows": plan["data"]["rows"]},
         "after": {"rows": plan["data"]["rows"], "rows_deleted": 0, "rows_imputed": 0},
         "detail": "本包不改写原始值：不插补、不删行、不去重、不剔除异常值；逐行原值保存在 work/data.json"},
        {"stage": "cleaned_table", "action": "complete_case_selection",
         "before": {"rows": cleaned_table.get("rows_in")},
         "after": {"rows": cleaned_table.get("rows_out"),
                   "rows_excluded_missing": cleaned_table.get("rows_excluded_missing")},
         "detail": cleaned_table.get("rule")},
    ]
    miss_rec = {k: v for k, v in (plan["data"].get("missing_by_column") or {}).items() if v}
    if miss_rec:
        change_records.append({"stage": "missing", "action": "reported_policy_declared",
                               "before": miss_rec,
                               "after": {"missing_policy": policy or None, "imputed": False},
                               "detail": "缺失值如实统计；按声明的缺失策略处理，不插补"})
    if dq.get("exact_duplicate_rows"):
        change_records.append({"stage": "duplicates", "action": "reported_not_removed",
                               "before": {"exact_duplicate_rows": dq.get("exact_duplicate_rows")},
                               "after": {"exact_duplicate_rows": dq.get("exact_duplicate_rows")},
                               "detail": "登记完全重复行数，未删除、未静默去重"})
    outscan = plan.get("outlier_scan")
    if isinstance(outscan, dict) and outscan.get("checked"):
        change_records.append({"stage": "outliers", "action": "flagged_not_removed",
                               "before": {"flagged_rows": outscan.get("flagged_total")},
                               "after": {"flagged_rows": outscan.get("flagged_total"),
                                         "deleted": 0},
                               "detail": "IQR/MAD 仅标记异常值，不删除、不替换"})
    if column_override:
        change_records.append({"stage": "columns", "action": "analysis_override",
                               "before": column_override["plan"],
                               "after": column_override["analysis"],
                               "detail": "analysis.json 指定的分析列优先于 prep 的自动猜测"})
    if notation.get("has_header") is False:
        change_records.append({"stage": "notation", "action": "headerless_detected",
                               "before": {"rows_total": notation.get("rows_total")},
                               "after": {"rows_as_data": notation.get("rows_as_data")},
                               "detail": notation.get("reason")})
    if plan.get("contract_raw_type") not in (None, "dict") and contract:
        change_records.append({"stage": "contract", "action": "normalized_contract",
                               "before": {"raw_type": plan.get("contract_raw_type")},
                               "after": {"field_count": len(contract),
                                         "fields": list(contract.keys())},
                               "detail": "output_contract 容器归一化为字段映射（list / JSON-Schema / fields）"})

    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": status,
        "result": {
            "rows": plan["data"]["rows"],
            "group_key": gk,
            "value_key": vk,
            "source": plan["data"]["source"],
            "source_kind": kind,
            "dataset_family": prov.get("dataset_family"),
            "dataset_version": prov.get("dataset_version"),
            "notation": notation.get("notation"),
            "encoding": prov.get("encoding"),
            "encoding_reason": prov.get("encoding_reason"),
            "duplicate_columns": notation.get("duplicate_columns"),
            "units_from_values": prov.get("units_from_values"),
            "db_file": trace.get("db_file"),
            "table": trace.get("table"),
            "columns": trace.get("columns") or plan["data"]["columns"],
            "groups": {g: s["n"] for g, s in (plan.get("descriptives") or {}).items()},
            "test": tname,
            "statistic": test.get("statistic"),
            "statistic_key": statistic_key,
            "p_value": test.get("p_value"),
            "p_value_recomputed": (recompute.get("p_value") or {}).get("recomputed"),
            "p_note": p_primary.get("note"),
            "p_method": p_primary.get("method"),
            "p_inference_ok": p_primary.get("inference_ok"),
            "effect_size": es.get("value"),
            "ci": ci,
            "assumption_gate": gate_ok if gate_applies else None,
            "outlier_flagged": outscan.get("flagged_total"),
            "duplicate_rows": dq.get("exact_duplicate_rows"),
            "cleaned_rows": cleaned_table.get("rows_out"),
            "figures": [x.get("file") for x in figures_payload],
            "files": ["analysis.md", "results-table.csv", "recompute.json",
                      "cleaned-table.csv"] + [x.get("file") for x in figures_payload],
        },
        "descriptives": plan.get("descriptives"),
        "assumptions": a_list,
        "missing_policy": policy,
        "conclusion": conclusion,
        "recompute": recompute,
        "p_recompute": recompute.get("p_value"),
        "p_note": p_primary.get("note"),
        "p_method": p_primary.get("method"),
        "p_inference_ok": p_primary.get("inference_ok"),
        "assumption_gate": assumption_gate,
        "task": ({"found": True, "file": task_md.get("file"), "sha256": task_md.get("sha256"),
                  "chars": task_md.get("chars"), "content": task_md.get("content"),
                  "constraints_mentioned": task_md.get("constraints_mentioned")}
                 if task_md.get("found") else
                 {"found": False, "reason": task_md.get("reason"),
                  "searched": task_md.get("searched"),
                  "note": "task.md 不存在，已如实记录；不假装读过任务说明"}),
        "task_md": task_md,
        "notation": notation,
        "provenance": prov,
        "data_quality": dq,
        "input_refusal": plan.get("input_refusal"),
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": hard_failed,
        "failed_soft": soft_failed,
    }
    outputs["result"] = result
    outputs["uncertainties"] = uncertainties
    outputs["anomalies"] = [u for u in uncertainties if "缺失" in u or "占位符" in u
                            or "不一致" in u or "截断" in u]
    outputs["files"] = files
    outputs["notation"] = notation
    outputs["task_md"] = task_md
    outputs["assumption_gate"] = assumption_gate
    outputs["sources"] = sources_payload
    outputs["change_records"] = change_records
    outputs["data_quality"] = dq
    outputs["figures"] = figures_payload
    outputs["chart_choice"] = chart_choice
    outputs["cleaned_table"] = cleaned_table
    outputs["result"] = result
    if secondary_results:
        result["secondary_tests"] = secondary_results
        result["result"]["secondary_tests"] = [
            {"value_key": x.get("value_key"), "test": x.get("test"),
             "statistic": x.get("statistic"), "p_value": x.get("p_value"),
             "effect_size": x.get("effect_size")}
            for x in secondary_results]
    if correlation_scan:
        result["correlation_scan"] = correlation_scan
    if test_selection:
        result["test_selection"] = test_selection
    if auto_analysis:
        result["auto_analysis"] = auto_analysis
    # 保护集**只取一次**：填合同前 result 上的规范根键。
    # 否则第二次填充（status 定稿后刷新 status 类字段）会把第一次刚填进去的
    # 合同字段也当成"规范根键"，把它们误挪进子对象（第一版就踩了这个坑）。
    protected_keys = CORE_ROOT_KEYS + tuple(k for k in result.keys()
                                            if k not in CORE_ROOT_KEYS)
    contract_report, contract_unresolved = C.build_result(result, outputs,
                                                          protected=protected_keys)
    ok_contract, all_resolved, contract_detail = C.check_fields(result, contract, contract_report)
    add("contract_fields_present", ok_contract, contract_detail, True)
    add("contract_fields_resolved", all_resolved,
        ("合同字段全部给出真实内容"
         if all_resolved else
         "以下合同字段给不出对应产物，已如实标 missing 并写明原因（未用其他字段数据冒充）：%s"
         % contract_unresolved), False)
    result["contract_fields"] = contract_report
    result["contract_fields_missing"] = contract_unresolved
    if not all_resolved:
        uncertainties.append("合同字段如实标缺失：" + ", ".join(contract_unresolved))
        result["uncertainties"] = uncertainties

    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")
    result["status"] = status
    result["failed_hard"] = hard_failed
    result["failed_soft"] = soft_failed
    # status / failed_* 变了，合同里的 status 类字段要跟着刷新。
    # 用同一份 protected_keys：合同字段本身**不是**规范根键，重复填充时必须原位覆盖，
    # 否则第二次会把第一次填好的合同字段挪进子对象（曾经的真实 bug）。
    contract_report, contract_unresolved = C.build_result(result, outputs,
                                                          protected=protected_keys)
    result["contract_fields"] = contract_report
    result["contract_fields_missing"] = contract_unresolved
    # R6：根层固定字段（若合同已含同名同义字段则保留合同值；否则补默认）
    result.setdefault("sources", sources_payload)
    result.setdefault("uncertainty", uncertainties)
    result.setdefault("change_records", change_records)
    result.setdefault("cleaned_table", cleaned_table)
    result.setdefault("figures", figures_payload)
    result.setdefault("chart_choice", chart_choice)
    if outscan:
        result.setdefault("outlier_scan", outscan)
    if plan.get("duplicate_report"):
        result.setdefault("duplicate_report", plan.get("duplicate_report"))
    if isinstance(vh_any, dict):
        result.setdefault("variance_homogeneity", vh_any)
    result["column_resolution"] = plan.get("column_resolution")
    result["rubric_coverage"] = C.rubric_coverage(plan, analysis, checks, prov, dq,
                                                  uncertainties, kind,
                                                  chart_choice=chart_choice,
                                                  figures=figures_payload)

    os.makedirs(args.out, exist_ok=True)
    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "recompute.json"), {
        "schema": K.VERSION, "case_id": result["case_id"], "recompute": recompute,
        "descriptives_source": plan["data"]["source"],
        "source_kind": kind,
        "db": {"file": trace.get("db_file"), "sha256": trace.get("db_sha256"),
               "table": trace.get("table"), "columns": trace.get("columns"),
               "tables_available": trace.get("tables_available"),
               "selection_reason": trace.get("selection_reason")} if kind == "sqlite" else None,
        "method": ("用 work/data.json 的逐行原始值重算 Welch t（记录与报告值同源），"
                   "与输入源是 CSV 还是 SQLite 无关"),
    })
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed,
                  "contract_fields": contract_report})

    with open(os.path.join(args.out, "results-table.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["group", "n", "mean", "sd", "median", "q1", "q3", "min", "max"])
        for g, s in (plan.get("descriptives") or {}).items():
            w.writerow([g, s["n"], s.get("mean"), ("undefined(n=1)" if s.get("sd") is None
                                                   else s.get("sd")),
                        s.get("median"), s.get("q1"), s.get("q3"), s.get("min"), s.get("max")])

    src_line = (f"- 数据：`{plan['data']['source']}`（来源类型 `{kind}`）　"
                f"{plan['data']['rows']} 行　分组列 `{gk}`　数值列 `{vk}`")
    if kind == "sqlite":
        src_line += (f"\n- 数据库：`{trace.get('db_file')}`（sha256 `{str(trace.get('db_sha256'))[:16]}…`）"
                     f"　表 `{trace.get('table')}`　列 `{trace.get('columns')}`")
    if prov.get("dataset_family"):
        src_line += (f"\n- 数据集识别：**{prov.get('dataset_title')}**　版本 `{prov.get('dataset_version')}`"
                     f"　行数 {prov.get('observed_rows')} / 发布 {prov.get('declared_rows')}"
                     f"（{'一致' if prov.get('row_count_match') else '不一致，已如实上报'}）")
        if prov.get("variant_note"):
            src_line += f"\n- 变体判定：{prov.get('variant_note')}"

    md = ["# 统计分析结果", "",
          src_line,
          f"- 缺失策略：`{policy or '未声明'}`（不插补）",
          f"- 检验：`{tname or '（仅描述统计）'}`" +
          (f"　统计量 {test.get('statistic')}　P = {test.get('p_value')}　效应量 {es.get('value')}" if tname else ""),
          (f"- P 值口径：{p_primary['note']}" if p_primary.get("note") else None),
          f"- 假设门禁：{'通过' if (gate_ok or not gate_applies) else '**未通过**'}"
          + ("（仅描述统计，不适用）" if not gate_applies else ""),
          f"- 复算：{'一致（Δ=%.4g）' % recompute['delta'] if recompute['checked'] and recompute['delta'] is not None else '未复算'}",
          f"- 状态：**{status}**", ""]
    md = [x for x in md if x is not None]
    if placeholder:
        md += ["> **输入可用性警示**：" + "；".join(dq.get("reasons") or [])
               + "　—— 疑似旧案例的重复占位符，不据此计算推断统计量。", ""]
    md += ["## 描述统计", "", "| 组 | n | 均值 | 标准差 | 中位数 |", "|---|---|---|---|---|"]
    for g, s in (plan.get("descriptives") or {}).items():
        md.append("| %s | %s | %s | %s | %s |"
                  % (g, s.get("n"), fmt(s.get("mean")), fmt(s.get("sd")),
                     fmt(s.get("median"))))
    sd_undefined = [g for g, s in (plan.get("descriptives") or {}).items()
                    if s.get("sd") is None]
    if sd_undefined:
        md += ["", "> **标准差不可计算**：组 %s 的样本量 < 2，标准差与大样本近似都未定义"
                   "（不是 0，也不是缺失）。这些组只能用描述统计或非参数方法。"
               % "、".join(sd_undefined)]
    md += ["", "## 前提检查", ""] + [f"- `{a.get('name')}`：{'通过' if a.get('ok') else '未通过/需注意'}"
                                    f"{('（' + str(a.get('note')) + '）') if a.get('note') else ''}"
                                    for a in a_list if isinstance(a, dict)]
    md += ["", "## 数据质量与图表", "",
           "- 重复记录：exact_duplicate_rows=%s，distinct_row_tuples=%s（仅报告、未删除）"
           % (dq.get("exact_duplicate_rows"), dq.get("distinct_row_tuples")),
           "- 异常值标记（IQR+MAD，只标记不删除）：共 %s 个（涉及 %s 列）；清洗表行数 %s→%s（排除缺失 %s 行）"
           % (outscan.get("flagged_total"), outscan.get("columns_with_flags"),
              cleaned_table.get("rows_in"), cleaned_table.get("rows_out"),
              cleaned_table.get("rows_excluded_missing")),
           ]
    vh_md = next((a for a in (plan.get("assumptions") or [])
                  if isinstance(a, dict) and a.get("check") == "variance_homogeneity"), None)
    if isinstance(vh_md, dict):
        md.append("- 方差齐性（Brown-Forsythe）：统计量 %s，p=%s，%s"
                  % (fmt(vh_md.get("statistic")), fmt(vh_md.get("p_value")),
                     "通过" if vh_md.get("ok") else "未通过/需注意"))
    if figures_payload:
        md.append("- 图表：" + "；".join("%s（%s）" % (f.get("file"), f.get("type"))
                                     for f in figures_payload))
    for _reason in (chart_choice.get("rationale") or []):
        md.append("- 图表选择理由：" + str(_reason))
    if test_selection:
        md += ["", "## 方法选择依据", "",
               "- 模式：`%s`" % test_selection.get("mode"),
               "- 规则：%s" % test_selection.get("rule")]
        if test_selection.get("task_intent"):
            md.append("- 任务意图识别：%s" % json.dumps(test_selection.get("task_intent"),
                                                        ensure_ascii=False))
    if secondary_results:
        md += ["", "## 其他目标变量", "",
               "| 目标 | 检验 | n / 统计量 | P | 效应量 | 结论 |",
               "|---|---|---|---|---|---|"]
        for x in secondary_results:
            es = x.get("effect_size") or {}
            d = x.get("descriptives") or {}
            n = d.get("n") if isinstance(d, dict) and "n" in d else sum(
                (v.get("n") or 0) for v in d.values() if isinstance(v, dict)) if isinstance(d, dict) else None
            md.append("| %s | %s | n=%s; %s=%s | %s | %s | %s |"
                      % (x.get("value_key"), x.get("test"), fmt(n),
                         x.get("test"), fmt(x.get("statistic")),
                         fmt(x.get("p_value")),
                         ("%s=%s" % (es.get("name"), fmt(es.get("value"))) if es else "—"),
                         str(x.get("conclusion") or "")))
    if correlation_scan:
        md += ["", "## 相关扫描（目标列 × 其他数值列）", "",
               "| 变量对 | 方法 | n | r / ρ | P | 95% CI |", "|---|---|---|---|---|---|"]
        for c in correlation_scan:
            if not isinstance(c, dict):
                continue
            ci = c.get("ci") or {}
            md.append("| %s × %s | %s | %s | %s | %s | [%s, %s] |"
                      % (c.get("x_key"), c.get("y_key"), c.get("test"), fmt(c.get("n")),
                         fmt(c.get("statistic")), fmt(c.get("p_value")),
                         fmt(ci.get("low")), fmt(ci.get("high"))))
    if conclusion:
        md += ["", "## 结论表述", "", conclusion]
    with open(os.path.join(args.out, "analysis.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    rep = ["# 核验报告", "", f"- 状态：**{status}**", "",
           f"- 合同字段：{contract_detail}"] + [f"- {u}" for u in uncertainties]

    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rep) + "\n")

    print(json.dumps({
        "status": status, "case_id": result["case_id"], "rows": plan["data"]["rows"],
        "source_kind": kind, "test": tname, "recompute": recompute,
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"), "checks_total": len(checks),
        "contract_fields": len(contract), "contract_missing": contract_unresolved,
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
