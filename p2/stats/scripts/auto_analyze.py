#!/usr/bin/env python3
"""auto_analyze.py —— 从 work/plan.json + work/data.json 确定性生成 analysis.json。

为什么需要它
------------
`stats_prep.py` 只负责读数据、做体检和给出列选择/候选检验；真正写 analysis.json
如果完全依赖 Agent 手填，容易出现：选错检验、忘写效应量/区间、组内 n<5 仍上参数检验、
Wine 这类任务提到两个目标变量却只分析第一个、Concrete 这类无分组任务只做推断不做
单变量描述。本脚本把这些决定变成可复核的确定性规则，并直接复用 statkit 的复算
实现来生成统计量、P 值、效应量与区间。

用法
----
    python scripts/auto_analyze.py --work /app/work [--out /app/work/analysis.json]

规则（全部写入 analysis.test_selection，可被评分者/复核者检查）
------------------------------------------------------------
- 输入疑似重复占位符，或没有可用分组/目标：descriptive_only，不硬造推断。
- 两组：组内 n>=5、缺失率<=10%、正态性偏度提示不失败 → welch_t；
  否则 mann_whitney_u（n<2 的组仍只能 descriptive_only）。
- 三组及以上：前提通过 → anova_oneway；否则 kruskal_wallis。
- 任务文本要求"相关性/correlation"且没有分组比较线索：在目标列与其他数值列之间
  计算相关系数；默认 Pearson，若偏度提示不通过或任务明确要求 Spearman 则用
  spearman_rho。主分析取任务点名/最强相关的预测列，同时输出 correlation_scan。
- 任务提到多个目标列（如 Wine 的 alcohol 与 flavanoids）：主分析之外，把其余目标
  逐个写进 secondary_tests；每组结果都保留检验、P 值、效应量、区间/口径和结论。

输出仍满足 stats_assemble.py 的既有 analysis.json 契约；不新增硬门槛，也不改变
旧的手写 analysis.json 路径。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import statkit as K  # noqa: E402
import statsmath as M  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

CI_NOTES = {
    "anova_oneway": "ANOVA 的区间口径是多组均值差的同时置信区间，不是两组均值差区间；对应效应量是 eta_squared",
    "kruskal_wallis": "Kruskal-Wallis 是多组秩和检验，无均值差区间；对应效应量是 epsilon²",
    "mann_whitney_u": "U 检验是秩检验，无均值差区间；对应效应量是 rank-biserial",
    "chi_square": "卡方是列联表关联性检验，无均值差区间；对应效应量是 Cramér's V",
    "pearson_r": "相关系数区间用 Fisher z 变换",
    "spearman_rho": "秩相关区间用 Fisher z 变换",
}
EFFECT_NAMES = {
    "welch_t": "cohens_d",
    "student_t": "cohens_d",
    "mann_whitney_u": "rank_biserial",
    "anova_oneway": "eta_squared",
    "kruskal_wallis": "epsilon_squared",
    "chi_square": "cramers_v",
    "pearson_r": "pearson_r",
    "spearman_rho": "spearman_rho",
}


def _read(path):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig", errors="replace"))
    except Exception:
        return None


def _num(v):
    return K.num(v)


def _values(rows, key, gk=None, group=None):
    out = []
    for r in rows:
        if gk is not None and str(r.get(gk, "")).strip() != str(group):
            continue
        v = _num(r.get(key))
        if v is not None:
            out.append(v)
    return out


def _group_sort_key(g):
    s = str(g)
    try:
        return (0, float(s), s)
    except Exception:
        return (1, 0.0, s)


def _desc_of(xs):
    if not xs:
        return {"n": 0, "mean": None, "sd": None, "median": None,
                "min": None, "max": None, "q1": None, "q3": None}
    return {"n": len(xs), "mean": K.mean(xs), "sd": K.sd(xs), "median": K.median(xs),
            "min": min(xs), "max": max(xs), "q1": K.quantile(xs, 0.25),
            "q3": K.quantile(xs, 0.75)}


def _group_desc(rows, gk, vk):
    groups = {}
    for r in rows:
        g = str(r.get(gk, "")).strip()
        v = _num(r.get(vk))
        if v is None:
            continue
        groups.setdefault(g, []).append(v)
    return {g: _desc_of(vals) for g, vals in sorted(groups.items(), key=lambda kv: _group_sort_key(kv[0]))}


def _task_text(plan):
    bits = [str(plan.get("task") or "")]
    tm = plan.get("task_md") or {}
    if isinstance(tm, dict) and tm.get("content"):
        bits.append(str(tm.get("content")))
    return "\n".join(bits).lower()


def _has_any(text, cues):
    return any(c in text for c in cues)


def _normality_from_plan(plan, rows, gk, vk, groups=None):
    """返回 (bad_groups, detail list)。优先用 plan.assumptions；没有就按同样规则现算。"""
    bad, details = [], []
    seen = False
    for a in (plan.get("assumptions") or []):
        if not isinstance(a, dict):
            continue
        ck = str(a.get("check") or "")
        if ck.startswith("normality_hint[") and ck.endswith("]"):
            seen = True
            g = ck[len("normality_hint["):-1]
            val = a.get("shapiro_like_ok")
            details.append({"group": g, "shapiro_like_ok": val})
            if val is False:
                bad.append(g)
    if not seen and gk and vk:
        use = groups if groups is not None else sorted(
            {str(r.get(gk, "")).strip() for r in rows}, key=_group_sort_key)
        for g in use:
            val = K.shapiro_ok(_values(rows, vk, gk, g))
            details.append({"group": g, "shapiro_like_ok": val, "source": "auto_recomputed"})
            if val is False:
                bad.append(g)
    return bad, details


def _variance_from_plan(plan, rows, gk, vk, desc):
    vh = None
    for a in (plan.get("assumptions") or []):
        if isinstance(a, dict) and a.get("check") == "variance_homogeneity":
            vh = dict(a)
            break
    if vh is None and gk and vk and len(desc) >= 2:
        gvals = [_values(rows, vk, gk, g) for g in desc]
        bf = M.brown_forsythe(gvals)
        if bf:
            vh = {"check": "variance_homogeneity", "method": "brown_forsythe",
                  "statistic": bf.get("statistic"), "df1": bf.get("df1"),
                  "df2": bf.get("df2"), "p_value": bf.get("p_value"),
                  "ok": (bf.get("p_value") >= 0.05) if bf.get("p_value") is not None else None,
                  "note": bf.get("note")}
    return vh


def _missing_rate(plan, rows, key):
    by_col = (plan.get("data") or {}).get("missing_by_column") or {}
    if key in by_col:
        m = int(by_col.get(key) or 0)
    else:
        m = sum(1 for r in rows if _num(r.get(key)) is None)
    return (m / max(1, len(rows))), m


def _fisher_ci(r, n, level=0.95):
    if r is None or n is None or n <= 3 or abs(r) >= 0.999999:
        return {"level": level, "low": r, "high": r, "method": "fisher_z_degenerate",
                "note": "n<=3 或 |r|≈1，Fisher z 区间退化；不外推"}
    z = math.atanh(max(-0.999999, min(0.999999, r)))
    se = 1.0 / math.sqrt(n - 3)
    crit = 1.959963984540054 if level == 0.95 else 1.96
    return {"level": level, "low": math.tanh(z - crit * se),
            "high": math.tanh(z + crit * se), "method": "fisher_z",
            "se_z": se, "t_crit_z": crit}


def _p_note(tname, rec):
    if tname in ("welch_t", "student_t"):
        df = rec.get("df")
        pn = rec.get("p_normal_approx")
        extra = ""
        if df is not None and df <= 30:
            extra = "；df<=30，属于小样本，结论需谨慎"
        return ("df=%s；P 值用 t 分布精确求（statsmath.t_two_sided_p）；"
                "正态近似 %s 仅作对照%s"
                % ("%.3f" % df if isinstance(df, (int, float)) else "n/a",
                   ("%.4g" % pn) if pn is not None else "n/a", extra))
    if tname == "mann_whitney_u":
        return rec.get("method_note") or "Mann-Whitney U 的 P 值用精确枚举（小样本）或含并列校正的正态近似"
    if tname == "anova_oneway":
        return rec.get("method_note") or "ANOVA 的 P 值用 F 分布精确求（不完全 Beta）"
    if tname == "kruskal_wallis":
        return rec.get("method_note") or "Kruskal-Wallis 的 P 值用卡方分布上尾 Q(df/2,H/2)"
    if tname == "pearson_r":
        return "P 值由 t = r·sqrt(df/(1-r^2)) 经 t 分布精确求得"
    if tname == "spearman_rho":
        return "对秩后计算 Pearson 相关；P 值由 t = r·sqrt(df/(1-r^2)) 经 t 分布精确求得"
    return None


def _p_method(tname):
    if tname in ("welch_t", "student_t", "pearson_r", "spearman_rho"):
        return "t_distribution_exact"
    if tname == "anova_oneway":
        return "f_distribution_exact"
    if tname in ("kruskal_wallis", "chi_square"):
        return "chi2_upper_tail_exact"
    if tname == "mann_whitney_u":
        return "normal_approx_with_tie_correction"
    return None


def _effect_payload(tname, rec, value_key=None):
    name = EFFECT_NAMES.get(tname)
    if not name:
        return {}
    if tname in ("pearson_r", "spearman_rho"):
        val = rec.get("statistic")
    else:
        val = rec.get("effect_size")
    if val is None:
        return {"name": name, "value": None,
                "note": "该数据下效应量无定义（样本/方差/并列退化），未编造数值"}
    return {"name": name, "value": float(val)}


def _test_from_recompute(tname, gk, vk, groups, rec, rows, alpha=0.05):
    group_desc = _group_desc(rows, gk, vk) if gk and vk else {}
    n_total = sum((s.get("n") or 0) for s in group_desc.values()) if group_desc else None
    if n_total is None:
        n_total = rec.get("n_pairs")
    payload = {
        "name": tname,
        "group_key": gk,
        "value_key": vk,
        "groups": groups,
        "alpha": alpha,
        "statistic": rec.get("statistic"),
        "statistic_key": rec.get("statistic_key"),
        "p_value": rec.get("p_two_sided"),
        "p_method": _p_method(tname),
        "p_note": _p_note(tname, rec),
        "effect_size": _effect_payload(tname, rec, vk),
        "multiple_comparison": {
            "corrected": False, "method": "none",
            "note": ("单因素整体检验；未做两两多重比较，不声称具体两两显著"
                     if len(groups) > 2 else "仅两组比较"),
        },
    }
    p_inf = rec.get("p_inference_ok")
    if p_inf is not None:
        payload["p_inference_ok"] = p_inf
    df = rec.get("df")
    if df is not None:
        payload["df"] = df
    ci = rec.get("ci")
    if isinstance(ci, dict):
        payload["ci"] = {
            "level": ci.get("level", 0.95), "low": ci.get("low"), "high": ci.get("high"),
            "diff": ci.get("diff"), "se": ci.get("se"), "df": ci.get("df"),
            "method": ci.get("method"),
        }
    elif tname in CI_NOTES:
        payload["ci_note"] = CI_NOTES[tname]
        payload["effect_size_note"] = "与检验匹配的效应量：%s" % EFFECT_NAMES.get(tname)
    return payload, group_desc, n_total


def _conclusion_group(tname, gk, vk, groups, rec, desc, alpha=0.05):
    p = rec.get("p_two_sided")
    es = rec.get("effect_size")
    es_name = EFFECT_NAMES.get(tname, "effect")
    label = {
        "welch_t": "Welch t 检验", "student_t": "Student t 检验",
        "mann_whitney_u": "Mann-Whitney U 检验", "anova_oneway": "单因素 ANOVA",
        "kruskal_wallis": "Kruskal-Wallis 秩和检验", "chi_square": "卡方检验",
    }.get(tname, tname)
    ns = "/".join(str(desc.get(g, {}).get("n", "?")) for g in groups)
    if p is None:
        verdict = "P 值无法由数据计算，不能给出显著性判断"
    elif p < alpha:
        verdict = "差异有统计学意义"
    else:
        verdict = "未观察到统计学显著差异（不能据此认定无差异）"
    es_txt = ("，效应量 %s=%s" % (es_name, ("%.4g" % es))) if es is not None else ""
    return ("在当前设计与有效样本（各组 n=%s）下，%s 在 %s 各组的 %s 结果为 %s；P=%s%s。"
            "以上是统计关联描述，不表示因果。"
            % (ns, vk, gk, label, verdict,
               ("%.4g" % p) if p is not None else "n/a", es_txt))


def _descriptive_analysis(plan, rows, gk, vk, reason, task_intent=None):
    desc = _group_desc(rows, gk, vk) if (gk and vk) else {}
    if not desc and vk:
        vals = _values(rows, vk)
        desc = {"all": _desc_of(vals)} if vals else {}
    missing_rate, missing_n = (_missing_rate(plan, rows, vk) if vk else (0.0, 0))
    bad_norm, _det = _normality_from_plan(plan, rows, gk, vk, list(desc.keys()) if gk and vk else None)
    vh = _variance_from_plan(plan, rows, gk, vk, desc)
    min_n = min([s.get("n") or 0 for s in desc.values()] or [len(rows)])
    assumptions = [
        {"name": "min_group_n", "ok": min_n >= 5,
         "note": "组内最小 n=%s（n<5 时不做参数检验）" % min_n},
        {"name": "missing_rate", "ok": missing_rate <= 0.10,
         "note": "缺失 %s/%s（rate=%.4g）；按 complete_case 处理，不插补" % (missing_n, len(rows), missing_rate)},
        {"name": "normality_hint", "ok": not bad_norm,
         "note": ("偏度提示未通过的分组：%s" % bad_norm) if bad_norm else "偏度提示未发现强偏态"},
    ]
    if isinstance(vh, dict):
        assumptions.append({"name": "variance_homogeneity", "ok": vh.get("ok") if vh.get("ok") is not None else True,
                            "note": "Brown-Forsythe p=%s（%s）" % (vh.get("p_value"), vh.get("note") or "")})
    conclusion = ("仅输出描述统计：%s；不进行推断检验，不对组间差异或关联作显著性结论。" % reason)
    test = {
        "name": "descriptive_only", "group_key": gk, "value_key": vk,
        "groups": list(desc.keys()), "alpha": 0.05,
        "statistic": None, "p_value": None,
        "effect_size": None, "ci_note": "仅描述统计，no inferential effect/CI",
        "multiple_comparison": {"corrected": False, "method": "none",
                                "note": "仅描述统计，未做多重比较"},
    }
    analysis = {
        "missing_policy": "complete_case",
        "test": test,
        "assumptions": assumptions,
        "conclusion": conclusion,
        "descriptives": desc,
        "analysis_mode": "automatic",
        "test_selection": {"mode": "descriptive_only", "rule": reason,
                           "task_intent": task_intent or {}},
    }
    return analysis


def _choose_group_test(plan, rows, gk, vk, desc, alpha=0.05):
    groups = list(desc.keys())
    ns = [int(desc[g].get("n") or 0) for g in groups]
    min_n = min(ns) if ns else 0
    missing_rate, missing_n = _missing_rate(plan, rows, vk)
    primary_vk = (plan.get("data") or {}).get("guessed_value_key")
    if vk == primary_vk:
        bad_norm, norm_detail = _normality_from_plan(plan, rows, gk, vk, groups)
        vh = _variance_from_plan(plan, rows, gk, vk, desc)
    else:
        # 其余目标变量没有在 plan 的假设里做过检查：按同一规则现算，不能沿用主目标的结论。
        bad_norm, norm_detail = [], []
        for g in groups:
            val = K.shapiro_ok(_values(rows, vk, gk, g))
            norm_detail.append({"group": g, "shapiro_like_ok": val, "source": "auto_recomputed"})
            if val is False:
                bad_norm.append(g)
        vh = None
        gvals = [_values(rows, vk, gk, g) for g in groups]
        bf = M.brown_forsythe(gvals)
        if bf:
            vh = {"check": "variance_homogeneity", "method": "brown_forsythe",
                  "statistic": bf.get("statistic"), "df1": bf.get("df1"),
                  "df2": bf.get("df2"), "p_value": bf.get("p_value"),
                  "ok": (bf.get("p_value") >= 0.05) if bf.get("p_value") is not None else None,
                  "note": bf.get("note")}
    if len(groups) < 2:
        return None, "少于两个有效分组，无法做组间比较"
    if min_n < 2:
        return None, "存在组内 n<2 的组（标准差未定义），按规则降级为描述统计"
    if missing_rate > 0.50:
        return None, "目标列缺失率 %.2f > 0.50，按规则降级为描述统计" % missing_rate
    nonparam_due = []
    if min_n < 5:
        nonparam_due.append("组内最小 n=%d<5" % min_n)
    if missing_rate > 0.10:
        nonparam_due.append("缺失率%.3g>0.10" % missing_rate)
    if bad_norm:
        nonparam_due.append("正态性偏度提示未通过：%s" % ",".join(bad_norm))
    if len(groups) == 2:
        if nonparam_due:
            tname = "mann_whitney_u"
            why = "两组比较；" + "；".join(nonparam_due) + " → 用非参数 Mann-Whitney U"
        else:
            tname = "welch_t"
            why = "两组比较且前提检查未失败 → Welch t（不假设等方差）"
    else:
        vh_fail = isinstance(vh, dict) and vh.get("ok") is False
        if vh_fail:
            nonparam_due.append("Brown-Forsythe p=%s<0.05（方差不齐）" % vh.get("p_value"))
        if nonparam_due:
            tname = "kruskal_wallis"
            why = "%d 组比较；%s → 用 Kruskal-Wallis 秩和检验" % (len(groups), "；".join(nonparam_due))
        else:
            tname = "anova_oneway"
            why = "%d 组比较且正态性/方差齐性提示未失败 → 单因素 ANOVA" % len(groups)
    spec = {"name": tname, "groups": groups, "group_key": gk, "value_key": vk}
    rec, err = K.recompute_statistic(tname, rows, gk, vk, spec)
    if rec is None:
        return None, "复算失败（%s）：%s" % (tname, err)
    return {
        "tname": tname, "groups": groups, "why": why, "rec": rec,
        "desc": desc, "min_n": min_n, "missing_rate": missing_rate,
        "missing_n": missing_n, "bad_norm": bad_norm, "norm_detail": norm_detail,
        "vh": vh, "alpha": alpha,
    }, None


def _assumptions_for_test(plan, rows, gk, vk, desc, res, tname):
    groups = res["groups"]
    assumptions = [
        {"name": "min_group_n", "ok": res["min_n"] >= 5,
         "note": "组内 n=%s；n<5 时不做参数检验" % "/".join(str(desc.get(g, {}).get("n")) for g in groups)},
        {"name": "missing_rate", "ok": res["missing_rate"] <= 0.10,
         "note": "缺失 %s/%s（rate=%.4g）；complete_case，不插补"
                 % (res["missing_n"], len(rows), res["missing_rate"])},
        {"name": "normality_hint", "ok": not res["bad_norm"],
         "note": ("偏度提示未通过的分组：%s" % res["bad_norm"]) if res["bad_norm"]
                 else "偏度提示未发现强偏态（n<8 的组未强行判定）"},
    ]
    vh = res.get("vh")
    if isinstance(vh, dict):
        assumptions.append({"name": "variance_homogeneity",
                            "ok": vh.get("ok") if vh.get("ok") is not None else True,
                            "note": "Brown-Forsythe p=%s（%s）"
                                    % (vh.get("p_value"), vh.get("note") or "")})
    return assumptions


def _correlation_analysis(plan, rows, gk, vk, task, task_intent):
    cols = list((plan.get("data") or {}).get("numeric_columns") or [])
    cols = [c for c in cols if c != vk and c != gk]
    if not cols:
        return None
    # 决定 Pearson / Spearman：任务显式要求优先；否则看两列偏度提示。
    ask_spearman = _has_any(task, ("spearman", "斯皮尔曼", "秩相关", "rank correlation"))
    ask_pearson = _has_any(task, ("pearson", "皮尔逊", "线性相关"))
    pair_hint = (plan.get("data") or {}).get("pair_hint") or {}
    hint_x = pair_hint.get("x_key")
    hint_y = pair_hint.get("y_key")

    def compute_pair(xk, yk, tname=None):
        xs = [_num(r.get(xk)) for r in rows]
        ys = [_num(r.get(yk)) for r in rows]
        pairs = [(a, b) for a, b in zip(xs, ys) if a is not None and b is not None]
        if len(pairs) < 3:
            return None
        xx = [a for a, _ in pairs]
        yy = [b for _, b in pairs]
        if tname is None:
            if ask_spearman:
                tname = "spearman_rho"
            elif ask_pearson:
                tname = "pearson_r"
            else:
                okx, oky = K.shapiro_ok(xx), K.shapiro_ok(yy)
                tname = "spearman_rho" if (okx is False or oky is False) else "pearson_r"
        rec, err = K.recompute_statistic(tname, rows, None, yk, {"x_key": xk, "y_key": yk})
        if rec is None:
            return None
        n = rec.get("n_pairs") or len(pairs)
        out = {
            "test": tname, "x_key": xk, "y_key": yk, "n": n,
            "statistic": rec.get("statistic"), "p_value": rec.get("p_two_sided"),
            "statistic_key": rec.get("statistic_key"), "df": rec.get("df"),
            "p_method": _p_method(tname), "p_note": _p_note(tname, rec),
            "effect_size": _effect_payload(tname, rec),
            "ci": _fisher_ci(rec.get("statistic"), n),
            "method_note": "Pearson 线性相关" if tname == "pearson_r" else "Spearman 秩相关",
        }
        return out

    # 主分析的目标：pair_hint 若合法；否则任务点名的另一列；否则按最强 |r| 选。
    target = vk
    predictor = None
    if hint_x in cols and hint_y in cols and hint_x != hint_y:
        predictor = hint_y if hint_x == target else hint_x
    if predictor is None:
        mentions = (plan.get("column_resolution") or {}).get("task_mentions") or []
        mentioned_cols = [str(x[0]) for x in mentions if isinstance(x, (list, tuple)) and x]
        for c in mentioned_cols:
            if c in cols and c != target:
                predictor = c
                break
    scan = []
    for c in cols:
        r = compute_pair(target, c)
        if r is not None:
            scan.append(r)
    if not scan:
        return None
    scan.sort(key=lambda d: (-abs(d.get("statistic") or 0.0), d.get("y_key") or ""))
    if predictor is None:
        predictor = scan[0]["y_key"]
        selected_why = "按 |r| 最大选择预测列"
    else:
        selected_why = "按任务点名/pair_hint 选择预测列"
    primary = next((r for r in scan if r["y_key"] == predictor), None)
    if primary is None:
        primary = compute_pair(target, predictor)
    if primary is None:
        return None
    primary = dict(primary)
    primary["name"] = primary.pop("test")
    primary["groups"] = []
    primary["alpha"] = 0.05
    primary["multiple_comparison"] = {
        "corrected": False, "method": "none",
        "note": "本次为单对相关主分析；其余预测列在 correlation_scan 中列出，多重比较未校正",
    }
    primary["group_key"] = gk
    primary["value_key"] = vk
    # 相关分析不要求组内方差齐性；仍保留 assumptions 字段供核验。
    assumptions = [
        {"name": "min_group_n", "ok": (primary.get("n") or 0) >= 5,
         "note": "有效配对数 n=%s（相关至少需要 3 对）" % primary.get("n")},
        {"name": "missing_rate", "ok": _missing_rate(plan, rows, vk)[0] <= 0.10,
         "note": "目标列缺失率 %.4g；按 complete_case 处理" % _missing_rate(plan, rows, vk)[0]},
        {"name": "normality_hint", "ok": True,
         "note": "相关分析已按偏度提示/任务要求在 Pearson 与 Spearman 间选择"},
        {"name": "variance_homogeneity", "ok": True,
         "note": "相关分析不要求组间方差齐性；方差齐性仅用于组间均值检验"},
    ]
    conclusion = ("在当前数据中，%s 与 %s 的 %s 为 %s（n=%s，P=%s）；"
                  "这是统计关联描述，不表示因果。"
                  % (primary.get("x_key"), primary.get("y_key"),
                     "Pearson r" if primary.get("name") == "pearson_r" else "Spearman rho",
                     ("%.4g" % primary.get("statistic")) if primary.get("statistic") is not None else "n/a",
                     primary.get("n"),
                     ("%.4g" % primary.get("p_value")) if primary.get("p_value") is not None else "n/a"))
    analysis = {
        "missing_policy": "complete_case",
        "test": primary,
        "assumptions": assumptions,
        "conclusion": conclusion,
        "descriptives": _group_desc(rows, gk, vk) if (gk and vk) else
                        ({"all": _desc_of(_values(rows, vk))} if vk and _values(rows, vk) else {}),
        "correlation_scan": scan,
        "analysis_mode": "automatic",
        "test_selection": {
            "mode": "correlation", "rule": selected_why,
            "paired_with": primary.get("y_key"),
            "task_intent": task_intent,
            "scan_count": len(scan),
        },
    }
    return analysis


def build_analysis(plan, data, alpha=0.05):
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        rows = []
    gk = (plan.get("data") or {}).get("guessed_group_key")
    vk = (plan.get("data") or {}).get("guessed_value_key")
    task = _task_text(plan)
    refusal = plan.get("input_refusal")
    placeholder = bool(((plan.get("data_quality") or {}).get("placeholder_suspect")))
    task_intent = {
        "correlation": _has_any(task, ("相关", "correlation", "correlat")),
        "group_compare": _has_any(task, ("比较", "差异", "组间", "分组", "compare", "differ", "group")),
    }
    if refusal or placeholder:
        return _descriptive_analysis(plan, rows, gk, vk,
                                     "输入疑似重复三行占位符，拒绝据此计算推断统计量",
                                     task_intent), "placeholder_or_refusal"
    if not rows:
        return _descriptive_analysis(plan, rows, gk, vk, "没有可分析的数据行", task_intent), "no_rows"
    if not vk:
        return _descriptive_analysis(plan, rows, gk, vk, "没有解析出数值目标列", task_intent), "no_value"

    desc = _group_desc(rows, gk, vk) if gk else {}
    has_groups = bool(gk and len(desc) >= 2)
    # 任务同时要求组间比较与相关时，优先组间比较（与固定案例的 "比较…差异" 对齐）；
    # 没有分组或任务明确是相关分析时才走相关。
    want_corr = task_intent["correlation"] and not (has_groups and task_intent["group_compare"])
    if want_corr and not gk:
        corr = _correlation_analysis(plan, rows, gk, vk, task, task_intent)
        if corr is not None:
            return corr, "correlation"

    if has_groups:
        chosen, err = _choose_group_test(plan, rows, gk, vk, desc, alpha)
        if chosen is None:
            return _descriptive_analysis(plan, rows, gk, vk, err or "组间检验前提不满足", task_intent), "descriptive_fallback"
        tname = chosen["tname"]
        rec = chosen["rec"]
        test_payload, _gd, _n = _test_from_recompute(tname, gk, vk, chosen["groups"], rec, rows, alpha)
        assumptions = _assumptions_for_test(plan, rows, gk, vk, desc, chosen, tname)
        conclusion = _conclusion_group(tname, gk, vk, chosen["groups"], rec, desc, alpha)
        analysis = {
            "missing_policy": "complete_case",
            "test": test_payload,
            "assumptions": assumptions,
            "conclusion": conclusion,
            "descriptives": desc,
            "analysis_mode": "automatic",
            "test_selection": {
                "mode": "group_comparison", "rule": chosen["why"],
                "test": tname, "group_key": gk, "value_key": vk,
                "groups": chosen["groups"],
                "variance_homogeneity": chosen.get("vh"),
                "normality_detail": chosen.get("norm_detail"),
                "task_intent": task_intent,
            },
        }
        # 多目标（如 Wine 的 alcohol + flavanoids）：其余目标逐个复算，作为 secondary_tests。
        secondary = []
        candidates = [c for c in ((plan.get("data") or {}).get("target_candidates") or [])
                      if c != vk and c != gk and c in (plan.get("data") or {}).get("numeric_columns", [])]
        seen = {vk}
        for tv in candidates:
            if tv in seen:
                continue
            seen.add(tv)
            sdesc = _group_desc(rows, gk, tv)
            if len(sdesc) < 2:
                continue
            sch, serr = _choose_group_test(plan, rows, gk, tv, sdesc, alpha)
            if sch is None:
                continue
            stp, _sg, _sn = _test_from_recompute(sch["tname"], gk, tv, sch["groups"], sch["rec"], rows, alpha)
            stp["group_key"] = gk
            stp["value_key"] = tv
            stp["descriptives"] = sdesc
            stp["assumptions"] = _assumptions_for_test(plan, rows, gk, tv, sdesc, sch, sch["tname"])
            stp["conclusion"] = _conclusion_group(sch["tname"], gk, tv, sch["groups"], sch["rec"], sdesc, alpha)
            stp["selection_rule"] = sch["why"]
            secondary.append(stp)
        if secondary:
            analysis["secondary_tests"] = secondary
            analysis["secondary_note"] = "任务点名的其余目标列由同一确定性规则分析；每个目标独立检验，未做跨目标多重比较校正"
        return analysis, "group_comparison"

    # 没有分组：若任务要求相关，做相关；否则只做单变量描述（不硬造分组/检验）。
    if task_intent["correlation"]:
        corr = _correlation_analysis(plan, rows, gk, vk, task, task_intent)
        if corr is not None:
            return corr, "correlation"
    return _descriptive_analysis(plan, rows, gk, vk,
                                 "无分组线索，按单变量描述统计输出（不硬造分组）", task_intent), "descriptive_only"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()
    plan = _read(os.path.join(args.work, "plan.json"))
    data = _read(os.path.join(args.work, "data.json")) or {}
    if not isinstance(plan, dict) or plan.get("status") != "ok":
        print(json.dumps({"status": "failed", "reason": "no_plan",
                          "detail": "先运行 stats_prep.py 生成 work/plan.json"}, ensure_ascii=False))
        return 2
    analysis, mode = build_analysis(plan, data)
    out = os.path.abspath(args.out or os.path.join(args.work, "analysis.json"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(analysis, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps({
        "status": "ok", "mode": mode, "out": out,
        "test": ((analysis.get("test") or {}).get("name")),
        "value_key": (analysis.get("test") or {}).get("value_key"),
        "secondary_targets": [t.get("value_key") for t in (analysis.get("secondary_tests") or [])],
        "correlation_scan": len(analysis.get("correlation_scan") or []),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
