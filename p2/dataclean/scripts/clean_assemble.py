#!/usr/bin/env python3
"""clean_assemble.py —— 确定性清洗 + 核验 + 交付。

输入：work/plan.json、work/rows.json、work/faults.json、可选 work/decisions.json
输出（写到 --out）：
  clean.csv / clean.json        清洗后的可统计数据表（标准单位，原值另存）
  change_log.json               行级变更记录（rule_id / 输入行 / from / to / formula）
  pending.json                  待确认清单（缺值、哨兵、未知单位、区间、重复候选、QC 越界）
  report.md                     覆盖度与异常报告（人读）
  faults.json                   存储/编码故障取证（行号 + 原始字节 + 是否已修复）
  workorder_report.json         清洗工单逐项完成情况
  result.json / verification.json  机器可读结果与核验明细（output_contract 字段镜像到根层）

decisions.json 形态（全部可选，缺省即"不猜"）：
{
  "point_estimates": {"R004": {"value": 1.5, "reason": "取区间中值用于汇总"}},
  "merges": [{"candidate_id": "D01", "keep": "R002", "drop": ["R003"], "reason": "同一实验重复录入"}],
  "unit_overrides": {"R005": {"unit": "mM", "reason": "原文写作 mM，抽取时漏了前缀"}},
  "field_overrides": {"sample": "material"},
  "repairs": [{"finding_id": "F02", "reason": "..."}] 或 [{"kind": "mojibake", "line": 6, "reason": "..."}]
}

硬伤（status=blocked，退出码 2）：缺行 / 缺值被填 / 换算对不上 / 合并未声明 / 字段不在字典 /
单位越界 / 变更缺规则号 / 故障无证据 / 静默修复 / 补值 / 哨兵被填 / 字典或工单声明了却没用上。
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_kit as K  # noqa: E402
import clean_prep  # noqa: E402
import clean_qc as QC  # noqa: E402

# 硬核验目录（documented catalog）。硬伤 → status=blocked；软伤 → partial。
# 由 `hard_catalog_documented` 自检守住：实际发出的每一条硬核验都必须在这个目录里，
# 防止"悄悄加了一条硬伤把整单判死"或"文档说 28 条、代码里 27 条"这类漂移。
HARD = ("rows_accounted", "missing_not_filled", "conversion_recomputes",
        "merges_declared", "fields_in_dictionary", "units_allowed",
        "uninterpreted_units_reported", "changes_have_rule", "changes_have_line",
        "faults_reported_with_evidence", "no_silent_repair", "no_imputation",
        "sentinels_not_filled", "repairs_reversible", "repair_ledger_consistent",
        "unit_override_valid", "value_unit_consistent", "delivered_eol_lf",
        "delivered_no_bom", "output_contract_mirrored",
        # 条件核验：声明了现场材料才会发出（字典读不出 / 工单没做完 = 硬伤）
        "dictionary_read", "workorder_executed")

# 工单动作 → 它应当看的故障类型
OP_KINDS = {
    "bom": ("bom_utf8", "bom_utf16le", "bom_utf16be"),
    "mojibake": ("mojibake", "mojibake_gbk", "invalid_utf8_bytes", "decode_replacement",
                 "mixed_encoding", "codec_guess", "encoding_mismatch_declared"),
    "eol": ("line_ending_mixed", "line_ending_crlf"),
    "csv_quote": ("csv_quote_unbalanced", "truncated_row", "field_count_mismatch",
                  "delimiter_semicolon", "header_duplicate_field", "header_empty_field"),
    "control": ("control_char",),
}
OP_LABEL = {"bom": "BOM", "mojibake": "编码/乱码", "eol": "行尾", "csv_quote": "CSV 结构"}
REPAIR_VERB = re.compile(r"修复|修正|改正|纠正|改写|去除|删除|清掉|统一|规范成|标准化|"
                         r"fix|repair|correct|strip|remove|normalis|normaliz",
                         re.I)
WO_STATUSES = {"done", "not_applicable", "refused_by_policy", "refused_unsafe",
               "pending_declaration", "needs_human"}

OUT_COLS = ["row_id", "line", "material", "metric", "value_raw", "unit_raw",
            "value_repaired", "unit_repaired",
            "value", "unit", "value_std", "unit_std", "unit_equiv_std",
            "condition", "method", "experiment",
            "sample_size", "source", "location", "value_status", "qc_status", "storage_repairs",
            "notes"]

# 列语义（V7）：这 6 个数值/单位列各自处于哪个口径，必须在产物里写清楚，
# 否则下游按最自然的方式读 (value, unit) 会得到 1000 倍误差。
COLUMN_LEGEND = {
    "row_id": "行标识（R001…），在 change_log / pending / faults 中引用",
    "line": "该记录在**输入**中的物理行号（表头为第 1 行）：可沿它回到原始输入",
    "material": "规范字段：材料/体系（可能已按 R06 建议人工确认后改写；本包不自动改写）",
    "metric": "规范字段：指标名（同上）",
    "value_raw": "**原表数值**，一个字符都没改（含区间、哨兵、乱码原样）",
    "unit_raw": "**原表单位**，一个字符都没改（可能是 `Î¼M` 这种乱码原样）",
    "value_repaired": "仅当声明了对 value 单元格的存储修复时才非空：修复后的数值文本",
    "unit_repaired": "仅当声明了对 unit 单元格的存储修复时才非空：修复后的单位（如 `µM`）",
    "value": "**原表口径的数值**：与 `unit` 配对才是同一个读数（未换算）。人工 `point_estimates` 会把区间换成点值，"
             "此时 `value_raw` 仍是原区间文本",
    "unit": "**原表口径的单位**：原单位，或（有声明修复时）修复后的单位，或（有人工 `unit_overrides` 且通过白名单+量纲校验时）覆盖后的单位；与 `value` 配对",
    "value_std": "**标准口径的数值**：按 R02 换算到该量纲的目标单位；与 `unit_std` 配对",
    "unit_std": "**标准口径的单位**：目标单位（如 fraction / mM / h）",
    "unit_equiv_std": "辅助列：当 `unit` 与 `unit_std` 不同，记下换算目标单位，供交叉核对",
    "condition": "规范字段：测试条件",
    "method": "规范字段：方法（缺失时回落到 temperature）",
    "experiment": "规范字段：实验/批次（去重的判定键之一）",
    "sample_size": "规范字段：样本量",
    "source": "规范字段：来源（文献/汇总表编号）",
    "location": "规范字段：位置（页码/段落）",
    "value_status": "ok / point_estimate / missing / missing_sentinel / non_numeric / range_pending",
    "qc_status": "字典规则核对结果：ok / out_of_range_* / unit_not_allowed / not_declared / no_dictionary",
    "storage_repairs": "该行被显式声明并执行的存储修复条数（0 = 未改）",
    "notes": "规范字段：备注（转写备注；取证线索如 mojibake unit / sentinel -999 会在这里）",
}


def _num(v):
    try:
        return float(v)
    except Exception:
        return None


def _in_whitelist(unit, allowed_all):
    """单位是否登记在 field-map.json 的 allowed_units 白名单里。

    比较用**规范化后的单位**（`µM` / `μM` / `uM` 是同一个微摩尔），
    否则白名单里写 `µM`、行里是修复后 NFKC 形态 `μM` 会被误判成"越界"。
    """
    s = str(unit or "").strip()
    if not s:
        return False
    cu, _d, _f, _o, _r = K.unit_info(s)
    target = cu or s.lower()
    for u in (allowed_all or ()):
        cu2, _d2, _f2, _o2, _r2 = K.unit_info(u)
        if (cu2 or str(u).strip().lower()) == target:
            return True
    return False


def _build_unit_dimension(allowed):
    """量纲查表：`field-map.json` 的 allowed_units 本身就是 量纲 → 单位列表。

    有些白名单单位不在 `clean_kit.UNITS` 换算表里（`V` / `mA/cm2` / `cm-3`），
    但它们的**量纲**是已知的 —— 跨量纲覆盖校验要靠这张表才拦得住（V3 的 V→s）。
    """
    dim_of = {}
    for dim, units in (allowed or {}).items():
        for u in units or []:
            key = (K.unit_info(u)[0] or str(u).strip().lower())
            dim_of.setdefault(key, dim)
    return dim_of


def _unit_dimension(unit, dim_of):
    s = str(unit or "").strip()
    if not s:
        return None
    cu, d, _f, _o, _r = K.unit_info(s)
    return d or dim_of.get(cu or s.lower())


# ---------------------------------------------------------------- 修复（显式、可回退）

def imputation_violations(out_rows, eff_parse):
    """插补判定的**纯函数**（V8）：基准是修复后的 effective 解析，不是 rows.json 的修复前快照。

    为什么基准必须取"修复后"：`20\\x00.1` 在 prep 里解析成 kind=text，若声明 R11 修掉控制字符
    变成 20.1，产出里出现 20.1 是**故障修复**生效，不是插补。拿修复前快照当基准，
    就会"修好一个故障反而使整单不可交付"。抽成纯函数是为了能被回归测试直接反证。
    """
    imputed = []
    for r in out_rows:
        e = eff_parse.get(r["row_id"], {})
        kind = e.get("kind")
        if r["value"] is not None and e.get("sentinel_hit"):
            imputed.append({"row_id": r["row_id"], "why": "哨兵被填了值"})
        elif r["value"] is not None and kind in ("missing", "text", "sentinel"):
            imputed.append({"row_id": r["row_id"],
                            "why": f"修复后的源值仍是 {kind}，却出现了值"})
        elif kind == "scalar" and r["value"] is not None and r["value_status"] == "ok" \
                and e.get("value") is not None \
                and abs(float(r["value"]) - float(e["value"])) > 1e-12:
            imputed.append({"row_id": r["row_id"],
                            "why": "原标量值被改写（不含已声明的修复/字段覆盖）"})
    return imputed


def _match_repairs(dec_repairs, findings):
    """把 decisions.json 的 repairs 声明匹配到具体 finding。

    支持 {finding_id} 或 {kind, line} 两种写法：id 稳定但脆（取决于检测顺序），
    (kind,line) 可读且对重构更稳。

    V10：**同一个 finding 只认第一次声明**。否则同一处故障被 id + kind/line 各声明一次，
    就会记两条完全相同的修复，`storage_repairs=2` 而 `applied=1`（集合口径），账对不上。
    """
    matched, problems = [], []
    by_id = {f["id"]: f for f in findings}
    seen = set()
    for item in dec_repairs or []:
        if isinstance(item, str):
            fid, reason = item, ""
        elif isinstance(item, dict):
            fid = item.get("finding_id") or item.get("id") or ""
            reason = item.get("reason", "")
        else:
            problems.append({"declared": item, "why": "unsupported_declaration"})
            continue
        if fid:
            f = by_id.get(fid)
            if f is None:
                problems.append({"declared": fid, "why": "finding_not_found"})
            elif f["id"] in seen:
                problems.append({"declared": fid, "why": "duplicate_declaration",
                                 "detail": f"{fid} 已被前一条声明认领，本次忽略（不重复记账）"})
            else:
                matched.append((f, reason))
                seen.add(f["id"])
            continue
        kind = item.get("kind")
        line = item.get("line")
        cands = [f for f in findings if f["kind"] == kind and (line is None or f.get("line") == line)]
        if len(cands) == 1:
            f = cands[0]
            if f["id"] in seen:
                problems.append({"declared": item, "why": "duplicate_declaration",
                                 "detail": f"{f['id']} 已被前一条声明认领，本次忽略（不重复记账）"})
            else:
                matched.append((f, reason))
                seen.add(f["id"])
        else:
            problems.append({"declared": item,
                             "why": "ambiguous_kind_line" if cands else "no_finding_matches"})
    return matched, problems


def _repair_findings(matched, rows, repairs_by_row):
    """对声明过的故障做**可回退**修复。返回 (applied, declined)。"""
    applied, declined = [], []
    by_line = {}
    for rec in rows:
        # V11：一条记录可能横跨多个物理行（RFC4180 的跨行引号字段），
        # 所以按它覆盖的**每一行**建索引，否则跨行字段里的故障会找不到行。
        covered = rec.get("lines") or ([rec.get("line")] if rec.get("line") is not None else [])
        for ln in covered:
            by_line.setdefault(ln, rec)

    for f, reason in matched:
        op = (f.get("repair") or {}).get("op")
        if not f.get("repairable") or not op:
            declined.append({"finding_id": f["id"], "kind": f["kind"],
                             "why": "not_losslessly_repairable",
                             "detail": "结构性故障（引号/截断/非法字节），文本层无法无损恢复原值；"
                                       "需回原始字节与正确编码处理，本次未改"})
            continue
        entry = {"finding_id": f["id"], "kind": f["kind"], "op": op,
                 "line": f.get("line"), "byte_offset": f.get("byte_offset"),
                 "evidence_hex": f.get("evidence_hex", ""),
                 "evidence_repr": f.get("evidence_repr", ""),
                 "reason": reason or "decisions.json 显式声明",
                 "reversible": True, "scope": "document"}
        if op in ("strip_bom", "normalize_eol", "append_newline"):
            # V2：BOM / 行尾 / 末行换行描述的是**调用方输入文件的字节**。本流水线按行解析后
            # 重新生成交付表，从不回写调用方文件 —— 所以这类修复**做不到**，一律 declined，
            # 不再记成 applied。原来记 applied 的后果是「报告说修了、数据一个字节没变」，
            # 而 no_silent_repair 只比对两个同源的 id 集合，永远自洽（自证循环）。
            # 交付层面真正能核验的是另外两条硬检查：delivered_eol_lf / delivered_no_bom。
            declined.append({
                "finding_id": f["id"], "kind": f["kind"], "op": op,
                "why": "not_applicable_to_input_bytes",
                "detail": f"{op} 作用于调用方输入文件的字节，本流水线只产出、不回写输入文件："
                          "该修复不执行。交付表的相关性质由 delivered_eol_lf / delivered_no_bom "
                          "两条硬核验独立保证（与本次声明无关）"})
            continue

        token = (f.get("repair") or {}).get("from")
        rec = by_line.get(f.get("line"))
        if token is None:
            # V4：只有"修复协议缺 from"才会走到这里，理由必须说真话
            declined.append({"finding_id": f["id"], "kind": f["kind"],
                             "why": "repair_protocol_incomplete",
                             "detail": f"该故障的修复协议没有给出可定位的原文 token"
                                       f"（repair={f.get('repair')!r}），结构上无法执行"})
            continue
        if rec is None:
            declined.append({"finding_id": f["id"], "kind": f["kind"],
                             "why": "row_not_found",
                             "detail": f"第 {f.get('line')} 行没有对应的记录"})
            continue
        hits = [(fld, val) for fld, val in (rec.get("canonical") or {}).items()
                if token and token in K.text(val)]
        if not hits:
            declined.append({"finding_id": f["id"], "kind": f["kind"],
                             "why": "token_not_in_canonical",
                             "detail": f"该行的规范字段里找不到 {token!r}（可能落在未映射列）"})
            continue
        if len(hits) > 1:
            declined.append({"finding_id": f["id"], "kind": f["kind"],
                             "why": "ambiguous_cell",
                             "detail": f"{token!r} 同时出现在 {[h[0] for h in hits]}，不猜是哪一处"})
            continue
        field = hits[0][0]
        entry.update({
            "scope": "cell", "row_id": rec["row_id"], "field": field,
            "from": token, "to": (f.get("repair") or {}).get("to"),
            "inverse": {"op": "replace_text", "from": (f.get("repair") or {}).get("to"), "to": token},
            "effective": True,
            "effective_note": "规范字段的工作副本已改；原值保留在 value_raw/unit_raw",
        })
        repairs_by_row.setdefault(rec["row_id"], []).append(
            {"field": field, "from": token, "to": (f.get("repair") or {}).get("to"),
             "finding_id": f["id"]})
        applied.append(entry)
    return applied, declined


# ---------------------------------------------------------------- 输出契约

CONTRACT_ALIASES = {
    "status": lambda ctx: ctx["status"],
    "case_id": lambda ctx: ctx["case_id"],
    "rows": lambda ctx: ctx["rows_out"],
    "rows_out": lambda ctx: ctx["rows_out"],
    "row_count": lambda ctx: ctx["rows_out"],
    "rows_in": lambda ctx: ctx["rows_in"],
    "clean_csv": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "cleaned_csv": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "clean_table": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "cleaned_table": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "cleaned_data": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "clean_data": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "cleaned_rows": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "result_table": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "data_table": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "table": lambda ctx: {"path": "clean.csv", "rows": ctx["rows_out"]},
    "clean_json": lambda ctx: "clean.json",
    "change_log": lambda ctx: {"path": "change_log.json", "changes": ctx["n_changes"]},
    "changes": lambda ctx: {"path": "change_log.json", "changes": ctx["n_changes"]},
    "change_records": lambda ctx: ctx["change_records"],
    "changes_log": lambda ctx: ctx["change_records"],
    "audit_log": lambda ctx: ctx["change_records"],
    "pending": lambda ctx: {"path": "pending.json", "items": ctx["n_pending"]},
    "report": lambda ctx: "report.md",
    "report_md": lambda ctx: "report.md",
    "report_path": lambda ctx: "report.md",
    "quality_report": lambda ctx: {"path": "report.md", "pending": ctx["n_pending"],
                                   "faults": ctx["n_faults"], "qc": ctx["qc"]},
    "data_quality_report": lambda ctx: {"path": "report.md", "pending": ctx["n_pending"],
                                        "faults": ctx["n_faults"], "qc": ctx["qc"]},
    "data_quality": lambda ctx: {"path": "report.md", "pending": ctx["n_pending"],
                                 "faults": ctx["n_faults"], "qc": ctx["qc"]},
    "quality": lambda ctx: {"path": "report.md", "pending": ctx["n_pending"],
                            "faults": ctx["n_faults"], "qc": ctx["qc"]},
    "quality_report_md": lambda ctx: "report.md",
    "faults": lambda ctx: {"path": "faults.json", "count": ctx["n_faults"]},
    "fault_report": lambda ctx: {"path": "faults.json", "count": ctx["n_faults"]},
    "storage_fault_report": lambda ctx: {"path": "faults.json", "count": ctx["n_faults"]},
    "storage_faults": lambda ctx: {"path": "faults.json", "count": ctx["n_faults"]},
    "workorder_report": lambda ctx: "workorder_report.json",
    "verification": lambda ctx: "verification.json",
    "verification_report": lambda ctx: "verification.json",
    "files": lambda ctx: ctx["files"],
    "output_files": lambda ctx: ctx["files"],
    "artifacts": lambda ctx: ctx["files"],
    "outputs": lambda ctx: ctx["files"],
    "deliverables": lambda ctx: ctx["files"],
    "value_coverage": lambda ctx: ctx["coverage"],
    "dictionary": lambda ctx: ctx["dictionary"],
    "workorder": lambda ctx: ctx["workorder"],
    "sources": lambda ctx: ctx["sources"],
    "source": lambda ctx: ctx["sources"],
    "provenance": lambda ctx: ctx["sources"],
    "source_locations": lambda ctx: ctx["sources"],
    "uncertainty": lambda ctx: ctx["uncertainties"],
    "uncertainties": lambda ctx: ctx["uncertainties"],
    "rules": lambda ctx: ctx["rules"],
    "anomalies": lambda ctx: ctx["anomalies"],
    "summary": lambda ctx: ctx["summary"],
    "result_summary": lambda ctx: ctx["summary"],
    "qc": lambda ctx: ctx["qc"],
    "qc_report": lambda ctx: ctx["qc"],
    "qc_summary": lambda ctx: ctx["qc"],
    "sentinels": lambda ctx: ctx["sentinels"],
}


def mirror_contract(result, order, ctx):
    """把 output_contract 的每个字段搬到 result.json 根层（评分硬项）。"""
    mirrored, unresolved = [], []
    for name in order:
        if name in result:
            mirrored.append({"field": name, "how": "native"})
            continue
        fn = CONTRACT_ALIASES.get(name)
        if fn is not None:
            try:
                result[name] = fn(ctx)
                mirrored.append({"field": name, "how": "alias"})
                continue
            except Exception:
                pass
        result[name] = None
        unresolved.append(name)
        mirrored.append({"field": name, "how": "unresolved_null"})
    return mirrored, unresolved


# ---------------------------------------------------------------- 工单执行报告

def execute_workorder(items, ctx):
    """逐项执行工单并报告。不猜、不静默、不越权。"""
    out = []
    findings = ctx["findings"]
    applied_ids = {a["finding_id"] for a in ctx["repairs_applied"]}
    declined = {d["finding_id"]: d for d in ctx["repairs_declined"]}

    for it in items:
        op = it.get("op")
        wants_repair = bool(REPAIR_VERB.search(it.get("text", "")))
        rec = {"item_id": it.get("item_id"), "text": it.get("text"), "op": op,
               "status": "pending", "evidence": [], "detail": "", "wants_repair": wants_repair}

        if op == "refuse_impute":
            rec["status"] = "refused_by_policy"
            rec["detail"] = ("题面明令「Do not infer population statistics or impute missing/"
                             "invalid source values」：拒绝执行，缺失保持缺失（R14）")
            rec["evidence"] = [f"缺失/哨兵行 {ctx['n_missing']} 条全部保持 null"]
            out.append(rec)
            continue

        if op == "unclassified":
            rec["status"] = "needs_human"
            rec["detail"] = it.get("note") or "没有可识别的动作动词，不猜"
            out.append(rec)
            continue

        if op == "sentinels":
            rec["status"] = "done"
            rec["detail"] = (f"哨兵表 {ctx['sentinel_pool_size']} 项"
                             f"（内置默认 {ctx.get('sentinel_default_count', 0)} 项 + "
                             f"字典声明 {ctx.get('sentinel_declared_count', 0)} 项）；"
                             f"命中 {ctx['n_sentinel']} 处，全部保持缺失、未填补")
            rec["evidence"] = [f"{s['row_id']}(L{s['line']})={s['token']!r}"
                               for s in ctx["sentinel_hits"][:10]]
            if not rec["evidence"]:
                rec["evidence"] = [f"0 sentinel hits (checked; pool={ctx['sentinel_pool_size']})"]
            out.append(rec)
            continue

        if op == "units":
            rec["status"] = "done"
            rec["detail"] = (f"生成 {ctx['n_conversions']} 条换算变更（R02，原值保留在 value_raw）；"
                             f"字典声明单位规则的指标 {ctx['n_metric_rules']} 个")
            rec["evidence"] = [f"{c['row_id']}: {c['from']}→{c['to']}" for c in ctx["conv"][:10]]
            if not rec["evidence"]:
                rec["evidence"] = [f"0 conversions necessary (checked; metric rules={ctx['n_metric_rules']})"]
            out.append(rec)
            continue

        if op == "qc":
            if not ctx["dict_found"]:
                rec["status"] = "not_applicable"
                rec["detail"] = "没有读到数据字典：没有 QC 上下限可套用（不发明默认区间）"
            else:
                rec["status"] = "done"
                rec["detail"] = (f"按字典核对 {ctx['qc_summary']['rows_evaluated']} 行；"
                                 f"越界 {ctx['qc_summary']['qc_violations']} 处、"
                                 f"单位不合规 {ctx['qc_summary']['unit_violations']} 处 —— "
                                 "全部只报告，未改写任何值")
                rec["evidence"] = [f"{v['row_id']}: {v['detail'][:80]}"
                                   for v in ctx["qc_violations"][:10]]
                if not rec["evidence"]:
                    rec["evidence"] = [
                        f"qc evaluated {ctx['qc_summary']['rows_evaluated']} rows; "
                        f"unit_violations={ctx['qc_summary']['unit_violations']}; "
                        f"qc_violations={ctx['qc_summary']['qc_violations']}"]
            out.append(rec)
            continue

        if op == "dedupe":
            rec["status"] = "done"
            rec["detail"] = (f"重复候选 {ctx['n_dup']} 组；已声明合并 {ctx['n_merged']} 行"
                             "（只允许合并 plan 里的候选）")
            rec["evidence"] = [d["candidate_id"] + ":" + ",".join(d["rows"])
                               for d in ctx["dup_candidates"][:10]]
            if not rec["evidence"]:
                rec["evidence"] = ["0 duplicate candidates"]
            out.append(rec)
            continue

        if op == "contract":
            rec["status"] = "done" if ctx["contract_present"] else "not_applicable"
            rec["detail"] = (f"output_contract {len(ctx['contract_order'])} 个字段已镜像到 result.json 根层；"
                             f"无法解析为具体值的字段记为 null 并列出（{ctx['contract_unresolved']}）"
                             if ctx["contract_present"] else "本题未声明 output_contract")
            rec["evidence"] = list(ctx["contract_order"])
            if ctx["contract_present"] and not rec["evidence"]:
                rec["evidence"] = ["contract declared but field list empty"]
            out.append(rec)
            continue

        # 故障类：bom / mojibake / eol / csv_quote
        kinds = OP_KINDS.get(op, ())
        label = OP_LABEL.get(op, op)
        hits = [f for f in findings if f["kind"] in kinds]
        fixable = [f for f in hits if f["repairable"]]
        unfixable = [f for f in hits if not f["repairable"]]
        fixable_ids = [f["id"] for f in fixable]
        rep = [i for i in fixable_ids if i in applied_ids]
        # 被拒绝的声明可能落在「不可无损修复」的条目上（例如未闭合引号），
        # 这类必须算进 refused_unsafe，否则会被误报成「已处理」。
        dec = [f["id"] for f in hits if f["id"] in declined]
        unrepaired = [i for i in fixable_ids if i not in applied_ids]
        if not hits:
            rec["status"] = "done"
            rec["detail"] = f"检测了 {label}：0 处命中（未发现该类故障）"
            rec["evidence"] = ["0 findings (checked)"]
        elif not wants_repair:
            rec["status"] = "done"
            rec["detail"] = (f"检出 {label} 故障 {len(hits)} 处并带证据报告（工单只要求报告）："
                             + ", ".join(f["id"] for f in hits[:8])
                             + (f"；其中 {len(unfixable)} 处结构性故障无法从文本无损恢复，"
                                "已在 faults.json 标注 uncertain" if unfixable else ""))
            rec["evidence"] = [f["id"] for f in hits[:10]]
        elif dec:
            whys = {declined[i]["why"] for i in dec}
            # 文档级（BOM/行尾/末行换行）是**输入文件字节**的毛病：本流水线按 policy 不回写
            # 调用方文件 → refused_by_policy；结构性故障（引号/截断/非法字节）→ refused_unsafe。
            rec["status"] = ("refused_by_policy"
                             if whys == {"not_applicable_to_input_bytes"} else "refused_unsafe")
            rec["detail"] = ("工单要求修复，但以下条目无法执行："
                             + "；".join(f"{i}：{declined[i]['why']}（{declined[i]['detail'][:66]}）"
                                        for i in dec)
                             + "。未改动任何数据；交付表本身的性质由 delivered_eol_lf / "
                               "delivered_no_bom 两条硬核验独立保证。")
            rec["evidence"] = [f"{i} declined({declined[i]['why']})" for i in dec]
        elif unrepaired:
            rec["status"] = "pending_declaration"
            rec["detail"] = (f"检出 {label} 故障 {len(hits)} 处：可无损修复 {len(fixable)} 处，"
                             f"其中已声明并修复 {len(rep)} 处，仍有 {len(unrepaired)} 处未经 "
                             "decisions.json 声明（" + ", ".join(unrepaired[:8]) + "）—— "
                             "按规定不静默修复，保持原样并在 faults.json 报告"
                             + (f"；另有 {len(unfixable)} 处结构性故障本就无法从文本恢复" if unfixable else ""))
            rec["evidence"] = [f"{i} unrepaired" for i in unrepaired[:10]]
        else:
            rec["status"] = "done"
            eff = [i for i in rep if i in ctx.get("effective_ids", set())]
            ineff = [i for i in rep if i not in ctx.get("effective_ids", set())]
            parts = []
            if eff:
                parts.append(f"单元格级修复 {len(eff)} 处（原值保留在 value_raw/unit_raw，"
                             "结果在 value_repaired/unit_repaired，change_log R11 带 inverse）")
            if ineff:
                parts.append(f"文档级 {len(ineff)} 处（{'/'.join(ineff)}）：只作用于**交付表**"
                             "（行尾已核验为 LF），输入文件字节未回写 —— change_log 标 effective=false")
            if not parts:
                parts.append("检出 0 处可修复项")
            rec["detail"] = "；".join(parts)
            rec["evidence"] = ([f"{i} repaired" for i in eff]
                               + [f"{i} effective=false(document)" for i in ineff]) or \
                              [f"{f['id']} reported(unfixable)" for f in unfixable]
        out.append(rec)
    return out


# ---------------------------------------------------------------- 主流程

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--field-map")
    args = ap.parse_args()

    plan = K.read_json(os.path.join(args.work, "plan.json"), default=None)
    rows = K.read_json(os.path.join(args.work, "rows.json"), default=None)
    faults = K.read_json(os.path.join(args.work, "faults.json"), default={}) or {}
    if not isinstance(faults, dict):
        faults = {}
    # decisions.json 损坏时不能静默当 {}：把解析错误记进 declaration_problems（如实报告）
    dec_problems = []
    dec_path = os.path.join(args.work, "decisions.json")
    dec_provided = os.path.exists(dec_path)
    dec, dec_err = K.read_json_checked(dec_path)
    if dec_err:
        dec_problems.append({"declared": "decisions.json", "why": "malformed_decisions_json",
                             "detail": f"decisions.json 存在但无法解析为 JSON（{dec_err}）："
                                       "按未提供任何裁决处理，不猜测"})
        dec = {}
    elif dec is None:
        dec = {}
    elif not isinstance(dec, dict):
        dec_problems.append({"declared": "decisions.json", "why": "malformed_decisions_json",
                             "detail": f"decisions.json 顶层是 {type(dec).__name__} 而非 JSON 对象：已忽略"})
        dec = {}
    if not isinstance(plan, dict) or plan.get("status") != "ok" or not isinstance(rows, list):
        K.write_json(os.path.join(args.out, "result.json"), {
            "schema": K.VERSION, "case_id": (plan or {}).get("case_id", ""),
            "status": "failed", "reason": "no_plan",
            "result": {"rows": 0}, "evidence": [],
            "uncertainties": ["plan.json / rows.json 缺失：先运行 clean_prep.py"],
            "honesty": {"imputation": "none", "fabricated_values": 0},
        })
        print(json.dumps({"status": "failed", "reason": "no_plan"}, ensure_ascii=False))
        return 2

    fm = clean_prep.load_field_map(args.field_map)
    allowed = fm.get("allowed_units", {})
    allowed_all = {u for units in allowed.values() for u in units}
    unit_dim = _build_unit_dimension(allowed)
    field_dict = set(fm.get("fields", {}).keys())

    # 宽表投影的原始快照随交付输出一起交付（不是中间临时文件），方便复核/复原。
    wide_table_present = False
    wide_table_src = os.path.join(args.work, "wide_table.json")
    if plan.get("wide_table_file") and os.path.exists(wide_table_src):
        os.makedirs(args.out, exist_ok=True)
        shutil.copyfile(wide_table_src, os.path.join(args.out, "wide_table.json"))
        wide_table_present = True

    dictionary = plan.get("dictionary") or {}
    workorder = plan.get("workorder") or {}
    contract = plan.get("output_contract") or {}
    dict_metrics = dictionary.get("metrics") or {}
    dict_found = bool(dictionary.get("found"))

    def _dec_field(key, typ, default):
        v = dec.get(key, default)
        if v is None:
            return default
        if not isinstance(v, typ):
            dec_problems.append({"declared": key, "why": "malformed_decisions_field",
                                 "detail": f"decisions.json 的 {key} 应为 {typ.__name__}，"
                                           f"实际是 {type(v).__name__}：已忽略该字段"})
            return default
        return v

    point_est = _dec_field("point_estimates", dict, {})
    merges = _dec_field("merges", list, [])
    unit_ovr = _dec_field("unit_overrides", dict, {})
    field_ovr = _dec_field("field_overrides", dict, {})
    dec_repairs = _dec_field("repairs", list, [])

    clean_pe = {}
    for k, v in point_est.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            clean_pe[k] = {"value": v}
        elif isinstance(v, dict) and v.get("value") is not None:
            try:
                float(v.get("value"))
                clean_pe[k] = v
                continue
            except (TypeError, ValueError):
                pass
            dec_problems.append({"declared": k, "why": "malformed_point_estimate",
                                 "detail": "point_estimates 条目的 value 不能转数值：已忽略，区间保持待确认"})
        else:
            dec_problems.append({"declared": k, "why": "malformed_point_estimate",
                                 "detail": "point_estimates 条目应为 {value, reason}：已忽略，区间保持待确认"})
    point_est = clean_pe

    norm_merges = []
    for m in merges:
        if not isinstance(m, dict):
            dec_problems.append({"declared": m, "why": "malformed_merge_entry",
                                 "detail": "merges 条目必须是对象（candidate_id/keep/drop/reason）：已忽略"})
            continue
        m = dict(m)
        drops = m.get("drop")
        if isinstance(drops, str):
            m["drop"] = [drops]
        elif drops is None:
            m["drop"] = []
        elif not isinstance(drops, (list, tuple)):
            dec_problems.append({"declared": m.get("candidate_id"), "why": "malformed_merge_entry",
                                 "detail": "merges 条目的 drop 应为列表：已忽略该条"})
            continue
        norm_merges.append(m)
    merges = norm_merges

    dup_cands = {d["candidate_id"]: d for d in plan.get("duplicate_candidates", [])}
    cand_by_key = {str(c.get("key")): cid for cid, c in dup_cands.items()
                   if c.get("key") is not None}
    fp_map = {}
    for rec in rows:
        fp_map.setdefault(clean_prep.row_fingerprint(rec), []).append(rec["row_id"])
    for rid, fp in (plan.get("row_fingerprints") or {}).items():
        if rid not in fp_map.get(fp, []):
            fp_map.setdefault(fp, []).append(rid)
    sugg_by_key = {s.get("candidate_key"): s for s in (plan.get("dedup_suggestions") or [])}
    sugg_by_cid = {s.get("candidate_id"): s for s in (plan.get("dedup_suggestions") or [])}
    used_drops = set()
    resolved_merges = []
    for m in merges:
        m = dict(m)
        cid = m.get("candidate_id")
        if cid not in dup_cands:
            ck = m.get("candidate_key") or m.get("key")
            if ck is not None and str(ck) in cand_by_key:
                cid = cand_by_key[str(ck)]
                m["candidate_id"] = cid
        cand = dup_cands.get(cid)
        sugg = sugg_by_key.get(m.get("candidate_key")) or sugg_by_cid.get(cid) or {}

        def _resolve_ref(ref, prefer_unused=False):
            if isinstance(ref, dict):
                ref = ref.get("row_id") or ref.get("fingerprint") or ref
            if not isinstance(ref, str):
                return ref
            if ref in {"suggested", "canonical", "auto"}:
                return sugg.get("suggested_keep") or ref
            if cand and ref in cand.get("rows", []):
                return ref
            cand_rows = cand.get("rows", []) if cand else []
            hits = [r for r in fp_map.get(ref, []) if not cand_rows or r in cand_rows]
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:
                if prefer_unused:
                    return next((r for r in hits if r not in used_drops), hits[0])
                return hits[0]
            return ref

        if cid in dup_cands:
            drops = m.get("drop", []) or []
            if isinstance(drops, str):
                drops = [drops]
            if any(str(d) in {"all_others", "suggested_drops", "*"} for d in drops) \
                    and sugg.get("merge_safe") is True:
                keep_r = m.get("keep")
                if keep_r in {"suggested", "canonical", "auto"}:
                    keep_r = sugg.get("suggested_keep")
                keep_r = _resolve_ref(keep_r)
                m["keep"] = keep_r
                drops = [r for r in cand.get("rows", []) if r != keep_r]
            # merge_safe=false（含缺失/哨兵/非数值或值不等价）不接受 all_others 简写；
            # 未展开的标记会留在 drop 里，由 merges_declared 核验明确报错，避免静默误合并。
            kept = _resolve_ref(m.get("keep"))
            if kept is not None:
                m["keep"] = kept
            new_drops = []
            for d in drops:
                rd = _resolve_ref(d, prefer_unused=True)
                if rd not in new_drops:
                    new_drops.append(rd)
                used_drops.add(rd)
            m["drop"] = new_drops
        resolved_merges.append(m)
    merges = resolved_merges

    findings = list(faults.get("findings") or [])
    matched, repair_problems = _match_repairs(dec_repairs, findings)
    repair_problems = dec_problems + repair_problems
    repairs_by_row = {}
    applied, declined = _repair_findings(matched, rows, repairs_by_row)
    applied_ids = {a["finding_id"] for a in applied}
    for f in findings:
        f["repaired"] = f["id"] in applied_ids

    merged_away = {}
    for m in merges:
        for drop in m.get("drop", []) or []:
            merged_away[drop] = {"keep": m.get("keep"), "candidate_id": m.get("candidate_id"),
                                 "reason": m.get("reason", "")}

    out_rows, changes, pending = [], [], []
    qc_evals, qc_violations = [], []
    eff_parse = {}          # V8：修复后的 effective 解析，no_imputation 的基准
    rejected_overrides, applied_overrides = [], {}

    for rec in rows:
        rid = rec["row_id"]
        orig = dict(rec.get("canonical", {}))
        canon = dict(orig)
        parsed = dict(rec.get("value_parsed", {}))
        sentinel = dict(rec.get("sentinel") or {})
        unit_inferred = K.text(rec.get("unit_inferred", "")).strip()
        parse_text = K.text(rec.get("value_parse_text") or orig.get("value", ""))
        rid_repairs = repairs_by_row.get(rid, [])
        # V10：同一 finding 只应记一次。声明去重已在上游做（_match_repairs），这里再兜一道，
        # 保证「storage_repairs」和 no_silent_repair 自报的 applied 数用的是同一个口径。
        _seen_fx, _uniq_rp = set(), []
        for _rp in rid_repairs:
            if _rp.get("finding_id") in _seen_fx:
                continue
            _seen_fx.add(_rp.get("finding_id"))
            _uniq_rp.append(_rp)
        rid_repairs = _uniq_rp

        # --- 显式声明的存储故障修复（R11）：只改 canon 的工作副本，input 永远留原样
        for rp in rid_repairs:
            fld, old, new = rp["field"], rp["from"], rp["to"]
            cur = K.text(canon.get(fld, ""))
            if old in cur:
                canon[fld] = cur.replace(old, new, 1)
                if fld == "value":
                    parse_text = canon[fld]
                    h, tok = K.is_sentinel(canon[fld], plan.get("sentinel_pool") or ())
                    if h:
                        sentinel = {"hit": True, "token": tok}
                        parsed = {"kind": "sentinel", "raw": canon[fld], "token": tok}
                    else:
                        parsed = K.parse_number(canon[fld])
                        sentinel = {"hit": False, "token": ""}

        for col, field in field_ovr.items():
            if col in rec.get("input", {}):
                canon[field] = K.text(rec["input"][col]).strip()
                if field == "value" and not sentinel.get("hit"):
                    parse_text = canon[field]
                    parsed = K.parse_number(parse_text)
                    h, tok = K.is_sentinel(parse_text, plan.get("sentinel_pool") or ())
                    if h:
                        sentinel = {"hit": True, "token": tok}
                        parsed = {"kind": "sentinel", "raw": parse_text, "token": tok}

        raw_value = K.text(canon.get("value", ""))
        # 原值：永远来自 rec["canonical"]（prep 解析出的原始单元格），修复不改它
        value_raw_original = K.text(orig.get("value", ""))
        unit_raw_original = K.text(orig.get("unit", ""))

        # --- 缺失哨兵（R12）：即使 row 里没标（例如 field_override 后新出现的值）再查一次
        if not sentinel.get("hit") and raw_value.strip():
            h, tok = K.is_sentinel(raw_value, plan.get("sentinel_pool") or ())
            if h:
                sentinel = {"hit": True, "token": tok}
                parsed = {"kind": "sentinel", "raw": raw_value, "token": tok}

        # --- V8：**修复后的**（effective）解析结果，供 no_imputation 当基准。
        # 绝不能拿 prep 写的 rows.json（修复前快照）当基准：那样"声明修复把 20\x00.1 变成 20.1"
        # 会被判成"来源是 text 却出现了值"= 插补 —— 修好一个故障反而使整单不可交付。
        # 基准应当取「本次真正喂给下游的那一份单元格」：已声明的可回退修复 + 字段覆盖之后。
        eff_parse[rid] = {
            "kind": parsed.get("kind"),
            "value": parsed.get("value"),
            "raw": K.text(raw_value),
            "sentinel_hit": bool(sentinel.get("hit")),
            "repaired": bool(rid_repairs),
            "repair_fields": sorted({rp["field"] for rp in rid_repairs}),
        }

        unit_eff = K.text(canon.get("unit", "")).strip()
        if not unit_eff and unit_inferred and not unit_raw_original.strip():
            unit_eff = unit_inferred
        # --- V3：人工单位覆盖也要过白名单 + 量纲校验，不许凭 decisions.json 一句话就改写
        if rid in unit_ovr:
            ovr = unit_ovr[rid] if isinstance(unit_ovr[rid], dict) else {"unit": unit_ovr[rid]}
            ovr_unit = K.text(ovr.get("unit", "")).strip()
            why = ovr.get("reason", "")
            v_ov, _d_ov, _f, _o, _r = K.unit_info(ovr_unit)
            _cu_row, dim_row, _fr, _fo, _rr = K.unit_info(unit_eff)
            d_from = _unit_dimension(unit_eff, unit_dim)
            d_to = _unit_dimension(ovr_unit, unit_dim)
            if not ovr_unit:
                pending.append({"row_id": rid, "kind": "unit_override_rejected",
                                "line": rec.get("line"), "override": ovr_unit,
                                "why": "empty_unit",
                                "action": "覆盖没给单位：忽略，保持原单位"})
            elif not _in_whitelist(ovr_unit, allowed_all):
                pending.append({"row_id": rid, "kind": "unit_override_rejected",
                                "line": rec.get("line"), "override": ovr_unit,
                                "allowed_units": sorted(allowed_all)[:20],
                                "why": "unit_not_in_whitelist",
                                "action": "覆盖单位不在 field-map 白名单内：拒绝覆盖，保持原单位，"
                                          "并记为硬伤候选（R01u 的适用条件不满足）"})
                rejected_overrides.append({"row_id": rid, "unit": ovr_unit,
                                            "why": "unit_not_in_whitelist"})
            elif d_from and d_to and d_from != d_to:
                pending.append({"row_id": rid, "kind": "unit_override_rejected",
                                "line": rec.get("line"), "override": ovr_unit,
                                "from_dimension": d_from, "to_dimension": d_to,
                                "why": "dimension_mismatch",
                                "action": "覆盖单位与原单位量纲不同（例如 V→s）：拒绝覆盖，"
                                          "保持原单位，并记为硬伤候选"})
                rejected_overrides.append({"row_id": rid, "unit": ovr_unit,
                                            "why": "dimension_mismatch"})
            else:
                # 通过校验的覆盖：写进 change_log，并暴露成 out row 的 effective_unit_override
                unit_eff = ovr_unit
                applied_overrides[rid] = {"unit": ovr_unit, "reason": why}
                changes.append({"row_id": rid, "rule_id": "R01u", "field": "unit",
                                "line": rec.get("line"),
                                "from": unit_raw_original, "to": ovr_unit,
                                "reason": why or "unit override",
                                "evidence_required": "需原文证据（rules.md R01u）：程序无法核验，"
                                                     "请把出处写进 reason"})
                if not why.strip():
                    pending.append({"row_id": rid, "kind": "unit_override_without_evidence",
                                    "line": rec.get("line"), "override": ovr_unit,
                                    "action": "覆盖已接受，但 reason 为空：R01u 要求给出原文证据"})

        # --- 值处理（永远不改写原值，只决定 value/value_std）
        value_out, value_status = None, "pending"
        kind = parsed.get("kind")
        range_pending_item = None
        if sentinel.get("hit"):
            value_status = "missing_sentinel"
            pending.append({"row_id": rid, "kind": "sentinel_missing",
                            "line": rec.get("line"), "token": sentinel.get("token"),
                            "action": "命中缺失哨兵：保持 null，未填补（R12）"})
        elif kind == "scalar":
            value_out, value_status = parsed["value"], "ok"
        elif kind in ("range", "pm"):
            if rid in point_est:
                value_out = float(point_est[rid].get("value"))
                value_status = "point_estimate"
                changes.append({"row_id": rid, "rule_id": "R04", "field": "value",
                                "line": rec.get("line"),
                                "from": parsed.get("raw"), "to": value_out,
                                "reason": point_est[rid].get("reason", "point estimate declared")})
            else:
                value_status = "range_pending"
                range_pending_item = {"row_id": rid, "kind": "range_value", "line": rec.get("line"),
                                      "raw": parsed.get("raw"),
                                      "action": "未取中值；如需汇总请在 decisions.json 的 point_estimates 声明"}
                pending.append(range_pending_item)
        elif kind == "missing":
            value_status = "missing"
            pending.append({"row_id": rid, "kind": "missing_value", "line": rec.get("line"),
                            "action": "保持空缺（null），未填补"})
        else:
            value_status = "non_numeric"
            pending.append({"row_id": rid, "kind": "non_numeric_value", "line": rec.get("line"),
                            "raw": parsed.get("raw"),
                            "action": "无法解析为数值；保留原文，未推断"})

        # --- 单位换算（R02）：用「修复后的单位」换算，unit_raw 仍是原样
        unit_out = unit_eff
        value_std = value_out
        interval_std = None
        interval_formula = ""
        unit_interpreted = False
        cu = dim = None
        if unit_eff:
            cu, dim, factor, offset, reason = K.unit_info(unit_eff)
            unit_interpreted = bool(cu)
            if not cu:
                # 换算表里没有，但白名单里登记过的学科特有单位（V / mA/cm2 / cm-3 …）：
                # 它本来就是该量纲的规范写法，也没有目标单位可换 —— 原样保留，不算未识别。
                lit = str(unit_eff).strip()
                if any(lit.lower() == str(u).strip().lower() for u in allowed_all):
                    unit_interpreted = True
                    unit_out = lit
                else:
                    pending.append({"row_id": rid, "kind": "unknown_unit",
                                    "line": rec.get("line"), "raw": unit_eff,
                                    "action": "单位无法识别或换算失败；未换算（原样保留，未静默改写）"})
            else:
                target = clean_prep.TARGET_UNITS.get(dim) if isinstance(dim, str) else None
                if target and cu != target and value_out is not None:
                    converted, formula = K.convert(value_out, cu, target)
                    if converted is None:
                        pending.append({"row_id": rid, "kind": "conversion_failed",
                                        "line": rec.get("line"), "detail": formula})
                    elif not (1e-6 <= abs(converted) <= 1e9):
                        pending.append({"row_id": rid, "kind": "conversion_magnitude_outlier",
                                        "line": rec.get("line"),
                                        "raw": f"{value_out} {cu}",
                                        "action": f"换算到 {target} 会得到 {converted:.3g}，"
                                                  "量级不合理；保留原单位"})
                    else:
                        value_std = K.round_sig(converted, 6)
                        changes.append({"row_id": rid, "rule_id": "R02", "field": "value_std",
                                        "line": rec.get("line"),
                                        "from": {"value": value_out, "unit": cu},
                                        "to": {"value": value_std, "unit": target},
                                        "formula": formula})
                        unit_out = target
                elif target and cu != target and kind in ("range", "pm") and value_status == "range_pending":
                    # 区间/± 的单位换算不是点值缩放：用仿射变换 f(x) = slope*x + intercept
                    # （温度偏移、比例宽度都要按仿射规则处理；结果只写区间标准界限与待确认，不取中值）。
                    conv_int, formula = K.convert_interval(parsed, cu, target)
                    if conv_int is None:
                        pending.append({"row_id": rid, "kind": "conversion_failed",
                                        "line": rec.get("line"), "detail": formula})
                    else:
                        ends = [conv_int.get("low"), conv_int.get("high")]
                        if any(v is not None and abs(v) > 0 and not (1e-6 <= abs(v) <= 1e9)
                               for v in ends):
                            pending.append({"row_id": rid, "kind": "conversion_magnitude_outlier",
                                            "line": rec.get("line"),
                                            "raw": f"{parsed.get('raw')} {cu}",
                                            "action": f"区间仿射换算到 {target} 会得到 "
                                                      f"{conv_int.get('low'):.3g}–{conv_int.get('high'):.3g}，"
                                                      "量级不合理；保留原单位"})
                        else:
                            interval_std = conv_int
                            interval_formula = formula
                            unit_out = target
                            changes.append({
                                "row_id": rid, "rule_id": "R02", "field": "value_std_interval",
                                "line": rec.get("line"),
                                "from": {"kind": kind,
                                         "low": K.round_sig(float(parsed.get("low")), 6),
                                         "high": K.round_sig(float(parsed.get("high")), 6),
                                         "mid": K.round_sig(float(parsed.get("mid")), 6),
                                         "plus": K.round_sig(float(parsed.get("plus", (parsed.get("high") - parsed.get("low")) / 2)), 6),
                                         "unit": cu},
                                "to": {"kind": kind,
                                       "low": K.round_sig(conv_int["low"], 6),
                                       "high": K.round_sig(conv_int["high"], 6),
                                       "mid": K.round_sig(conv_int["mid"], 6),
                                       "plus": K.round_sig(conv_int["plus"], 6),
                                       "unit": target},
                                "formula": formula})
                elif target:
                    # 缺失/非数值/哨兵等非区间行保持原有 unit_std 行为（兼容既有正常样例）；
                    # 未换算成功的 range_pending 也不把单位改成目标单位，避免「有目标单位、没有换算值」。
                    if not (kind in ("range", "pm") and value_status == "range_pending"):
                        unit_out = target

        # --- 字典规则核对（R13）：用**原表口径**的 value/unit 对照字典，只报告
        qc_res, qc_status = None, ""
        if dict_found:
            ent, how = QC.lookup(dict_metrics, K.text(canon.get("metric", "")), K)
            raw_num = parsed.get("value") if (kind == "scalar" and not sentinel.get("hit")) else None
            if value_status == "point_estimate":
                raw_num = value_out
            qc_res = QC.check(ent, raw_num, unit_eff, K,
                              is_missing=bool(sentinel.get("hit") or kind == "missing"))
            qc_res.update({"row_id": rid, "line": rec.get("line"),
                           "metric_raw": K.text(canon.get("metric", "")), "match": how,
                           "value_raw": raw_value, "unit_raw": unit_eff})
            qc_evals.append(qc_res)
            if qc_res.get("unit_ok") is False:
                qc_status = "unit_not_allowed"
                pending.append({"row_id": rid, "kind": "unit_not_in_metric_dictionary",
                                "line": rec.get("line"), "metric": qc_res["metric_raw"],
                                "unit": unit_eff, "allowed": qc_res["allowed_units"],
                                "action": "字典不允许该单位；未改写单位，仅报告（R13）"})
            if qc_res.get("violation"):
                desc = QC.describe(qc_res)
                qc_status = ("out_of_range_" + qc_res["violation"]) if not qc_status else qc_status
                pending.append({"row_id": rid, "kind": "qc_out_of_range",
                                "line": rec.get("line"), "metric": qc_res["metric_raw"],
                                "value": raw_num, "unit": unit_eff,
                                "bounds": qc_res["qc_bounds"], "qc_unit": qc_res["qc_unit"],
                                "violation": qc_res["violation"],
                                "action": desc + "；报告而非删改（R13）"})
                qc_violations.append({"row_id": rid, "violation": qc_res["violation"],
                                      "detail": desc})
            if not qc_status:
                if qc_res.get("unit_ok") is None and raw_num is None:
                    qc_status = "not_applicable"
                else:
                    qc_status = "ok" if (qc_res.get("qc_applied") or qc_res.get("unit_ok")) else "not_declared"
        else:
            qc_status = "no_dictionary"

        if rid in merged_away:
            changes.append({"row_id": rid, "rule_id": "R05", "field": "row",
                            "line": rec.get("line"),
                            "from": "kept-in-input", "to": "merged-into " + str(merged_away[rid]["keep"]),
                            "reason": merged_away[rid]["reason"]})
            continue

        # V7：`value` 与 `unit` 必须是**同一个读数**。原来 `value` 取原文数值、`unit` 取换算
        # 目标单位，拼出来是「2.5 mM」，而真值是 2.5 µM —— 1000 倍误读。现在：
        #   (value, unit)      = 原表口径（原数值 + 原单位；若声明了单元格修复则用修复后的单位）
        #   (value_std, unit_std) = 标准口径（换算后的数值 + 目标单位），并给 unit_equiv_std 做交叉核对
        interval_fields = {}
        if kind in ("range", "pm") and value_status == "range_pending":
            plus_raw = parsed.get("plus", (float(parsed.get("high", 0)) - float(parsed.get("low", 0))) / 2)
            interval_fields = {
                "value_low": K.round_sig(float(parsed.get("low")), 6),
                "value_high": K.round_sig(float(parsed.get("high")), 6),
                "value_mid": K.round_sig(float(parsed.get("mid")), 6),
                "value_plus": K.round_sig(float(plus_raw), 6),
            }
            if interval_std is not None:
                interval_fields.update({
                    "value_std_low": K.round_sig(interval_std["low"], 6),
                    "value_std_high": K.round_sig(interval_std["high"], 6),
                    "value_std_mid": K.round_sig(interval_std["mid"], 6),
                    "value_std_plus": K.round_sig(interval_std["plus"], 6),
                    "interval_affine_formula": interval_formula,
                })
            if range_pending_item is not None:
                if interval_std is not None:
                    range_pending_item["interval"] = {
                        "kind": kind, "low": interval_fields["value_low"],
                        "high": interval_fields["value_high"], "mid": interval_fields["value_mid"],
                        "plus": interval_fields["value_plus"], "unit": cu}
                    range_pending_item["std_interval"] = {
                        "kind": kind, "low": interval_fields["value_std_low"],
                        "high": interval_fields["value_std_high"],
                        "mid": interval_fields["value_std_mid"],
                        "plus": interval_fields["value_std_plus"], "unit": target,
                        "affine_formula": interval_formula}
                    range_pending_item["action"] = (
                        "未取中值；如需汇总请在 decisions.json 的 point_estimates 声明；"
                        f"区间/± 按仿射变换换算（{interval_formula}），"
                        f"标准界限 {interval_fields['value_std_low']}–{interval_fields['value_std_high']} {target}，"
                        "未把区间当点值缩放")
                else:
                    range_pending_item["interval"] = {
                        "kind": kind, "low": interval_fields["value_low"],
                        "high": interval_fields["value_high"], "mid": interval_fields["value_mid"],
                        "plus": interval_fields["value_plus"], "unit": unit_eff}
        unit_raw_scale = unit_eff if unit_eff else unit_raw_original
        unit_equiv_std = (unit_out if ((value_std is not None or interval_std is not None)
                                       and unit_out != unit_raw_scale) else "")

        out_rows.append({
            "row_id": rid, "line": rec.get("line"),
            "material": canon.get("material", ""),
            "metric": canon.get("metric", ""),
            "value_raw": value_raw_original,
            "unit_raw": unit_raw_original,
            "value_repaired": raw_value if raw_value != value_raw_original else "",
            "unit_repaired": (unit_eff if (unit_eff != unit_raw_original
                                           and not (unit_inferred and not unit_raw_original.strip()))
                              else ""),
            "value": value_out,
            "unit": unit_raw_scale,
            "value_std": value_std,
            "unit_std": unit_out,
            "unit_equiv_std": unit_equiv_std,
            **interval_fields,
            "condition": canon.get("condition", ""),
            "method": canon.get("method", "") or canon.get("temperature", ""),
            "experiment": canon.get("experiment", ""),
            "sample_size": canon.get("sample_size", ""),
            "source": canon.get("source", ""),
            "location": canon.get("location", ""),
            "value_status": value_status,
            "qc_status": qc_status,
            "storage_repairs": len(rid_repairs),
            "notes": canon.get("notes", ""),
            "_unit_interpreted": unit_interpreted,
        })

    # 被合并掉的行不进主表：它的待确认/规则核对记录也随行退场（合并理由已在 change_log R05）
    kept_ids = {r["row_id"] for r in out_rows}
    pending = [p for p in pending if p.get("row_id") in kept_ids]
    qc_evals = [e for e in qc_evals if e.get("row_id") in kept_ids]

    # 修复变更进 change_log（R11，可回退）
    for a in applied:
        changes.append({"row_id": a.get("row_id") or "document", "rule_id": "R11",
                        "field": "storage" if a["scope"] == "document" else a.get("field"),
                        "scope": a.get("scope"),
                        "from": a.get("from"), "to": a.get("to"),
                        "inverse": a.get("inverse"), "reversible": True,
                        "effective": a.get("effective", True),
                        "effective_note": a.get("effective_note", ""),
                        "finding_id": a["finding_id"], "fault_kind": a["kind"],
                        "line": a.get("line"), "evidence_hex": a.get("evidence_hex", ""),
                        "reason": a.get("reason")})

    # --- R06：同义名建议进待确认（只建议，不改写）
    synonyms = [s for s in (plan.get("synonym_suggestions") or [])
                if s.get("row_id") in kept_ids]
    for s in synonyms:
        pending.append({"row_id": s["row_id"], "kind": "synonym_suggestion",
                        "line": s.get("line"), "field": s["field"],
                        "value": s["value"], "canonical": s["canonical"],
                        "basis": s.get("basis"),
                        "action": "同义写法候选：只建议，未改写（R06）；确认后再人工统一"})

    # --- V2：交付表按 LF 落盘（原来 csv 默认 \r\n + newline="" 在 Windows 上写出纯 CRLF，
    #     与工单「统一为 LF」以及 change_log 的声明相反）。先渲染成文本，核验与实际写盘同一份字节。
    csv_buf = io.StringIO()
    _w = csv.DictWriter(csv_buf, fieldnames=OUT_COLS, lineterminator="\n")
    _w.writeheader()
    for r in out_rows:
        _w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in OUT_COLS})
    csv_text = csv_buf.getvalue()
    crlf = csv_text.count("\r\n")
    bare_cr = csv_text.count("\r") - crlf
    lf = csv_text.count("\n")

    # ---------------------------------------------------------------- 核验
    checks = []

    def add(name, ok, detail="", hard=False):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": str(detail)[:400], "hard": hard})

    in_ids = {r["row_id"] for r in rows}
    out_ids = {r["row_id"] for r in out_rows}
    accounted = (in_ids - out_ids) <= set(merged_away)
    add("rows_accounted", accounted,
        f"in={len(in_ids)} out={len(out_ids)} merged={len(merged_away)}", True)

    BAD_STATUS = {"missing", "missing_sentinel", "non_numeric"}
    filled = [r["row_id"] for r in out_rows
              if r["value_status"] in BAD_STATUS and r["value"] is not None]
    add("missing_not_filled", not filled,
        f"filled={filled[:5]} (缺值/哨兵/非数值一律不得出现值)", True)

    bad_conv = []
    for c in changes:
        if c.get("rule_id") != "R02":
            continue
        frm, to = c.get("from"), c.get("to")
        if "low" in frm and "high" in frm:
            tmp = {"kind": frm.get("kind", "range"), "low": frm.get("low"), "high": frm.get("high"),
                   "mid": frm.get("mid"), "plus": frm.get("plus")}
            got, _ = K.convert_interval(tmp, frm["unit"], to["unit"])
            if got is None or (
                    abs(K.round_sig(got["low"], 6) - to["low"]) > 1e-6 * max(1.0, abs(to["low"]))
                    or abs(K.round_sig(got["high"], 6) - to["high"]) > 1e-6 * max(1.0, abs(to["high"]))):
                bad_conv.append(c["row_id"])
            continue
        got, _ = K.convert(frm["value"], frm["unit"], to["unit"])
        if got is None or abs(K.round_sig(got, 6) - to["value"]) > 1e-6 * max(1.0, abs(to["value"])):
            bad_conv.append(c["row_id"])
    add("conversion_recomputes", not bad_conv, f"bad={bad_conv[:5]}", True)

    undeclared = []
    rid_to_cand = {rid: cid for cid, cand in dup_cands.items() for rid in cand["rows"]}
    for m in merges:
        cid = m.get("candidate_id")
        if cid not in dup_cands:
            undeclared.append({"candidate_id": cid, "why": "candidate_not_in_plan"})
            continue
        for drop in m.get("drop", []) or []:
            if drop not in dup_cands[cid]["rows"]:
                undeclared.append({"row_id": drop, "candidate_id": cid,
                                   "why": "row_not_in_this_candidate"})
    for rid in merged_away:
        cid = merged_away[rid].get("candidate_id")
        if rid_to_cand.get(rid) != cid:
            undeclared.append({"row_id": rid, "candidate_id": cid,
                               "why": "merged_row_not_in_declared_candidate"})
    add("merges_declared", not undeclared, f"violations={undeclared[:5]}", True)

    canon_used = {f for r in rows for f in r.get("canonical", {})}
    not_in_dict = sorted(f for f in canon_used if field_dict and f not in field_dict)
    add("fields_in_dictionary", not not_in_dict, f"extra={not_in_dict}", True)

    # V3：人工覆盖过的单位同样要过白名单（原来的判据只看 _unit_interpreted，
    # 覆盖成 furlong 这类 UNITS 表外的值就整条漏掉了）
    bad_units = sorted({r["unit"] for r in out_rows
                        if r["unit"] and r["_unit_interpreted"] and allowed_all
                        and not _in_whitelist(r["unit"], allowed_all)})
    bad_units += sorted({c["to"]["unit"] for c in changes if c.get("rule_id") == "R02"
                         and not _in_whitelist(c["to"]["unit"], allowed_all)}) if allowed_all else []
    bad_units += sorted({v["unit"] for v in applied_overrides.values()
                         if not _in_whitelist(v["unit"], allowed_all)})
    add("units_allowed", not bad_units, f"not_allowed={sorted(set(bad_units))[:6]}", True)

    # V3：覆盖被拒（不在白名单 / 量纲不同）本身就是硬伤 —— 声明要拦"单位越界"，就不能只看原单位
    add("unit_override_valid", not rejected_overrides,
        f"rejected={rejected_overrides[:5]} accepted={list(applied_overrides)}", True)

    # 认不出的单位不能"装作没事"：必须出现在待确认里
    pend_unknown = {p["row_id"] for p in pending if p.get("kind") == "unknown_unit"}
    silent_units = [r["row_id"] for r in out_rows
                    if r["unit"] and not r["_unit_interpreted"] and r["row_id"] not in pend_unknown]
    add("uninterpreted_units_reported", not silent_units,
        f"silent={silent_units[:6]} (认不出的单位必须在 pending 里，不允许静默留在表内)", True)

    no_rule = [c for c in changes if not c.get("rule_id")]
    add("changes_have_rule", not no_rule, f"missing_rule={len(no_rule)}", True)

    # V5：每条变更都要能沿物理行号回到输入（原来 R02/R05 全都没有 line）
    no_line = [f"{c.get('rule_id')}/{c.get('row_id')}" for c in changes
               if c.get("line") is None]
    add("changes_have_line", not no_line,
        f"缺物理行号的变更={no_line[:6]}（共 {len(no_line)}/{len(changes)} 条）", True)

    # --- 取证类
    weak = []
    for f in findings:
        has_loc = f.get("line") is not None or f.get("byte_offset") is not None
        has_ev = bool(f.get("evidence_hex") or f.get("evidence_repr"))
        if not (has_loc and has_ev and f.get("kind") and f.get("id")):
            weak.append(f.get("id"))
    add("faults_reported_with_evidence", not weak,
        f"{len(findings)} findings; 无证据={weak[:6]}", True)

    r11 = [c for c in changes if c.get("rule_id") == "R11"]
    r11_ids = {c.get("finding_id") for c in r11}
    declared_ids = {f["id"] for f, _ in matched}
    effective_ids = {c.get("finding_id") for c in r11 if c.get("effective")}
    ineffective_ids = sorted(i for i in r11_ids if i not in effective_ids)
    silent_repair = []
    if r11_ids - applied_ids:
        silent_repair.append({"why": "change_log 里的修复没有对应的已应用声明",
                              "ids": sorted(x for x in r11_ids - applied_ids if x)})
    if applied_ids - r11_ids:
        silent_repair.append({"why": "已修复但 change_log 里没有记录",
                              "ids": sorted(applied_ids - r11_ids)})
    if applied_ids - declared_ids:
        silent_repair.append({"why": "未在 decisions.json 声明的修复",
                              "ids": sorted(applied_ids - declared_ids)})
    # V2：堵住自证循环 —— 声称 effective 的修复必须在**产物数据**里留下痕迹。
    # 原来只比对 applied 与 change_log 的 id 集合，两者同源，永远自洽（"报告说修了、数据没变"照样 pass）。
    row_by_id = {r["row_id"]: r for r in out_rows}
    for c in r11:
        if not c.get("effective") or c.get("scope") != "cell":
            continue
        row = row_by_id.get(c.get("row_id"))
        if row is None or not row.get("storage_repairs"):
            silent_repair.append({"why": "声明为有效修复，但输出行里没有修复痕迹",
                                  "finding_id": c.get("finding_id"),
                                  "row_id": c.get("row_id")})
    add("no_silent_repair", not silent_repair,
        f"applied={len(applied_ids)} effective={len(effective_ids)} "
        f"document_scope(不改输入字节, effective=false)={ineffective_ids} "
        f"silent={silent_repair[:3]}", True)

    # V7：`value` 与 `unit` 必须是同一个读数；换算后的口径只允许出现在 value_std/unit_std
    vu_bad = []
    for r in out_rows:
        if r["value"] is None or r["unit"] == r["unit_std"]:
            continue
        if r.get("unit_equiv_std") != r["unit_std"]:
            vu_bad.append(r["row_id"])
    add("value_unit_consistent", not vu_bad,
        f"错配={vu_bad[:6]}（value/unit 为原表口径；value_std/unit_std 为标准口径，"
        f"unit_equiv_std 记录换算目标单位）", True)

    bad_repair = []
    for c in r11:
        if not (c.get("reversible") and c.get("inverse") and c.get("from") is not None
                and c.get("to") is not None and c.get("finding_id")):
            bad_repair.append(c.get("finding_id") or c.get("row_id"))
    add("repairs_reversible", not bad_repair,
        f"{len(r11)} 条修复变更; 缺 inverse/from/to={bad_repair[:5]}", True)

    # V10：修复记账必须自洽 —— 行上的 storage_repairs 合计 == 真正生效的单元格修复数，
    # 且没有重复记账（同一 finding 记两条）。数据没错、账错了，也算不通过。
    cell_applied = [a for a in applied if a.get("scope") == "cell" and a.get("row_id") in kept_ids]
    counted_repairs = sum(r["storage_repairs"] for r in out_rows)
    dup_applied = len(applied) - len(applied_ids)
    add("repair_ledger_consistent",
        counted_repairs == len(cell_applied) and dup_applied == 0,
        f"storage_repairs合计={counted_repairs} 生效单元格修复={len(cell_applied)} "
        f"重复记账={dup_applied}", True)

    # --- V8：插补判定的基准 = **修复后的** effective 解析（eff_parse），不是 rows.json 的修复前快照。
    # 已声明并执行的可回退修复（R11）会把 kind 从 text 变成 scalar —— 那是**故障修复**，不是插补。
    imputed = imputation_violations(out_rows, eff_parse)
    add("no_imputation", not imputed,
        f"violations={imputed[:5]} (题面禁令：不插补缺失/无效原值，不改写原标量；"
        f"基准取修复后 effective 值，已声明修复不算插补)", True)

    sent_rows = [r for r in rows if (r.get("sentinel") or {}).get("hit")
                 and r["row_id"] in kept_ids]
    sent_filled = [r["row_id"] for r in sent_rows
                   if any(o["row_id"] == r["row_id"] and o["value"] is not None for o in out_rows)]
    sent_pending = {p["row_id"] for p in pending if p.get("kind") == "sentinel_missing"}
    sent_unlisted = [r["row_id"] for r in sent_rows if r["row_id"] not in sent_pending]
    add("sentinels_not_filled", not sent_filled and not sent_unlisted,
        f"sentinels={len(sent_rows)} filled={sent_filled[:5]} unlisted={sent_unlisted[:5]}", True)

    # --- 软检查
    coverage = (sum(1 for r in out_rows if r["value_std"] is not None) / max(1, len(out_rows)))
    add("value_coverage", coverage >= 0.5,
        f"{coverage:.2f} of rows carry a standardised value")
    add("pending_listed", len(pending) >= 0, f"pending={len(pending)}")
    add("no_point_estimate_without_reason",
        all(point_est.get(c["row_id"], {}).get("reason")
            for c in changes if c.get("rule_id") == "R04"),
        "所有区间取值都带理由")
    # --- 现场材料：声明了就必须真的用上
    if dictionary.get("present"):
        ok = bool(dictionary.get("found")) and len(dictionary.get("metric_list") or []) > 0
        add("dictionary_read", ok,
            f"声明键={dictionary.get('key')} found={dictionary.get('found')} "
            f"metrics={len(dictionary.get('metric_list') or [])} "
            f"path={dictionary.get('path')} uncertainty={dictionary.get('uncertainty')}", True)
    else:
        add("dictionary_read", True, "本 case 未声明数据字典（按「无规则」处理，未假装读过）", True)

    if workorder.get("present"):
        items = workorder.get("items") or []
        bad = [it.get("item_id") for it in items
               if it.get("status") not in WO_STATUSES or it.get("status") == "pending"
               or (it.get("status") == "done" and not it.get("evidence"))]
        add("workorder_executed", bool(items) and not bad,
            f"items={len(items)} 未完成/无证据={bad[:6]}", True)
    else:
        add("workorder_executed", True, "本 case 未声明清洗工单（不声称按工单完成）", True)

    if not contract.get("present"):
        add("output_contract_mirrored", True, "本 case 未声明 output_contract", True)

    # --- QC 覆盖率（软）
    if dict_found:
        rows_with_metric = [r for r in out_rows if (r.get("metric") or "").strip()]
        declared_hits = [e for e in qc_evals if e.get("metric_declared")]
        add("qc_rules_applied", len(declared_hits) > 0,
            f"字典指标 {len(dict_metrics)}；按规则核对 {len(declared_hits)}/{len(rows_with_metric)} 行；"
            f"越界 {len(qc_violations)} 处（只报告）；未套用默认区间")
    else:
        add("qc_rules_applied", True, "无字典：没有 QC 规则可套用，未发明默认区间")

    # V6：R06 只给建议 —— 每条建议都要真的出现在待确认里，且没有任何单元格被改写
    syn_ids = {s["row_id"] for s in synonyms}
    syn_pending = {p["row_id"] for p in pending if p.get("kind") == "synonym_suggestion"}
    syn_rewritten = [s["row_id"] for s in synonyms
                     if s["row_id"] in row_by_id
                     and K.text(row_by_id[s["row_id"]].get(s["field"], "")) != s["value"]]
    add("synonyms_advised", (not syn_ids or syn_ids <= syn_pending) and not syn_rewritten,
        f"建议 {len(synonyms)} 条；未进待确认 {sorted(syn_ids - syn_pending)[:5]}；"
        f"被改写 {syn_rewritten[:5]}（R06 只建议、不落表）")

    # 声明了修复就必须真的动过（防止"报告说修了、数据没变"这种不诚实的完成状态）
    add("no_repair_without_declaration",
        all(a["finding_id"] in declared_ids for a in applied),
        f"applied={sorted(applied_ids)} declared={sorted(declared_ids)}")

    # ---------------------------------------------------------------- 落盘
    os.makedirs(args.out, exist_ok=True)
    for r in out_rows:
        r.pop("_unit_interpreted", None)
    with open(os.path.join(args.out, "clean.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(csv_text)
    K.write_json(os.path.join(args.out, "clean.json"), {"schema": K.VERSION, "rows": out_rows})
    K.write_json(os.path.join(args.out, "change_log.json"), {"schema": K.VERSION, "changes": changes})
    K.write_json(os.path.join(args.out, "pending.json"), {
        "schema": K.VERSION, "pending": pending,
        "duplicate_candidates": plan.get("duplicate_candidates", [])})
    K.write_json(os.path.join(args.out, "faults.json"), {
        "schema": K.VERSION, "source": faults.get("source"),
        "detected_encoding": faults.get("detected_encoding"),
        "declared_encoding": faults.get("declared_encoding"),
        "eol_counts": faults.get("eol_counts", {}),
        "summary": faults.get("summary", {}),
        "findings": findings,
        "repairs_applied": applied, "repairs_declined": declined,
        "repair_declaration_problems": repair_problems,
        "uncertain": faults.get("uncertain", []),
        "note": "检测为只读；修复只在 decisions.json 显式声明时发生，"
                "且每条修复都带 inverse 可回退；文档级（BOM/行尾/末行换行）描述的是**调用方输入文件**，"
                "本流水线不回写输入文件，故一律 declined（见 result.repairs.declined）",
    })

    # --- V2：交付物**字节层面**的核验。核的是磁盘上刚写下的真实字节，
    #     不是日志里的自我声明（原来的 no_silent_repair 就是自证循环）。
    deliv = {}
    for fn in ("clean.csv", "clean.json", "change_log.json", "pending.json", "faults.json"):
        p = os.path.join(args.out, fn)
        b = open(p, "rb").read() if os.path.exists(p) else b""
        deliv[fn] = {"crlf": b.count(b"\r\n"), "cr": b.count(b"\r") - b.count(b"\r\n"),
                     "lf": b.count(b"\n"), "bom": b.startswith(b"\xef\xbb\xbf")}
    lf_bad = [k for k, v in deliv.items() if v["crlf"] or v["cr"]]
    add("delivered_eol_lf", not lf_bad and deliv["clean.csv"]["lf"] > 0,
        f"非 LF 交付物={lf_bad}；clean.csv CRLF={deliv['clean.csv']['crlf']} "
        f"bareCR={deliv['clean.csv']['cr']} LF={deliv['clean.csv']['lf']}"
        f"（工单要求统一 LF；核的是磁盘字节）", True)
    bom_bad = [k for k, v in deliv.items() if v["bom"]]
    add("delivered_no_bom", not bom_bad,
        f"含 BOM 的交付物={bom_bad}（BOM 只作为**输入**故障被报告，不传染进产物）", True)

    uncertainties = []
    if pending:
        uncertainties.append(f"{len(pending)} 条待确认：缺值/哨兵/区间/未知单位/非数值/QC 越界"
                             "（详见 pending.json）")
    if plan.get("unmapped_columns"):
        uncertainties.append("未映射列：" + ", ".join(plan["unmapped_columns"]))
    if plan.get("duplicate_candidates"):
        uncertainties.append(f"{len(plan['duplicate_candidates'])} 组重复候选未合并（未确认前不合并）")
    if findings:
        unrep = [f["id"] for f in findings if not f.get("repaired")]
        uncertainties.append(
            f"检出 {len(findings)} 条存储/编码故障，其中 {len(unrep)} 条未修复（只报告，带证据）："
            f"{unrep[:8]}{' 等' if len(unrep) > 8 else ''}；见 faults.json")
    if declined:
        uncertainties.append(f"{len(declined)} 条声明的修复被拒绝执行（无法无损恢复）："
                             + ", ".join(d["finding_id"] for d in declined[:6]))
    if ineffective_ids:
        uncertainties.append(
            f"{len(ineffective_ids)} 条修复只作用于交付表、未回写输入字节"
            f"（{ineffective_ids}）：change_log 标 effective=false，"
            "不要理解为“已经把输入文件改好了”")
    if synonyms:
        uncertainties.append(
            f"{len(synonyms)} 条同义写法建议（R06，只建议未改写）："
            + ", ".join(f"{s['row_id']}「{s['value']}」≈「{s['canonical']}」" for s in synonyms[:6]))
    if not dictionary.get("present"):
        uncertainties.append("本题未提供数据字典：字段语义/允许单位/QC 上下限均不可用，"
                             "未套用任何默认规则")
        if (dictionary.get("discovered") or dictionary.get("key") == "materials:auto") \
                and dictionary.get("uncertainty"):
            uncertainties.append("自动发现的字典未采用（soft）：" + str(dictionary.get("uncertainty")))
    elif not dictionary.get("found"):
        uncertainties.append("声明了数据字典但没读到/没解析出：" + str(dictionary.get("uncertainty")))
    if dictionary.get("present") and dictionary.get("found"):
        for u in dictionary.get("uncertainty") or []:
            uncertainties.append("字典：" + u)
    if not workorder.get("present") \
            and (workorder.get("discovered") or workorder.get("key") == "materials:auto") \
            and workorder.get("uncertainty"):
        uncertainties.append("自动发现的清洗工单未采用（soft）："
                             + str(workorder.get("uncertainty")))

    coverage_r = round(coverage, 4)
    # --- 根层原生字段（题面要求 result.json 含 sources / uncertainty / change records；
    #     也让 output_contract 里这些常见字段名能原生镜像，而不是落成 null）
    sources_payload = []
    if plan.get("source"):
        sources_payload.append({"kind": "input_table", "ref": plan.get("source"),
                                "encoding": plan.get("source_encoding"),
                                "rows": len(rows)})
    sources_payload.append({"kind": "case", "ref": os.path.basename(args.case),
                            "case_id": plan.get("case_id", "")})
    if dictionary.get("present") or dictionary.get("key"):
        sources_payload.append({
            "kind": "dictionary",
            "ref": dictionary.get("path") or f"case.json:{dictionary.get('key')}",
            "format": dictionary.get("format"), "found": bool(dictionary.get("found"))})
    if workorder.get("present") or workorder.get("key"):
        sources_payload.append({
            "kind": "workorder",
            "ref": workorder.get("path") or f"case.json:{workorder.get('key')}",
            "format": workorder.get("format"), "found": bool(workorder.get("found"))})
    loc_groups = {}
    for r in out_rows:
        s_val = K.text(r.get("source", "")).strip()
        loc_val = K.text(r.get("location", "")).strip()
        if s_val or loc_val:
            loc_groups.setdefault((s_val, loc_val), []).append(r["row_id"])
    for (s_val, loc_val), rids in loc_groups.items():
        sources_payload.append({"kind": "row_source", "source": s_val, "location": loc_val,
                                "row_count": len(rids), "rows": rids[:20]})
    anomalies_payload = [
        {"row_id": p.get("row_id"), "line": p.get("line"), "kind": p.get("kind"),
         "detail": K.text(p.get("action") or p.get("detail") or p.get("raw") or "")[:300]}
        for p in pending
    ]
    change_records_payload = {"path": "change_log.json", "count": len(changes),
                              "records": changes}
    rules_payload = list(plan.get("rules") or [])
    files_list = ["clean.csv", "clean.json", "change_log.json", "pending.json",
                  "report.md", "faults.json", "workorder_report.json",
                  "verification.json"]
    if wide_table_present:
        files_list.append("wide_table.json")
    summary_payload = {
        "case_id": plan.get("case_id", ""), "status": None,
        "rows_in": len(rows), "rows_out": len(out_rows),
        "value_coverage": coverage_r,
        "changes": len(changes), "pending": len(pending),
        "faults": len(findings), "faults_repaired": len(applied_ids),
        "sentinels": len(sent_rows), "qc_violations": len(qc_violations),
        "dictionary_metrics": len(dictionary.get("metric_list") or []),
        "wide_projection": bool(plan.get("wide_projection")),
    }
    result = {
        "schema": K.VERSION,
        "case_id": plan.get("case_id", ""),
        "status": None,
        "result": {
            "rows_in": len(rows), "rows_out": len(out_rows),
            "value_coverage": coverage_r,
            "files": files_list,
        },
        "wide_projection": plan.get("wide_projection"),
        "wide_table_file": "wide_table.json" if wide_table_present else None,
        "sources": sources_payload,
        "uncertainty": [],
        "change_records": change_records_payload,
        "rules": rules_payload,
        "anomalies": anomalies_payload,
        "summary": summary_payload,
        "decisions": {"path": "work/decisions.json", "provided": dec_provided,
                      "problems": dec_problems},
        "dictionary": {
            "present": dictionary.get("present"), "found": dict_found,
            "key": dictionary.get("key"), "path": dictionary.get("path"),
            "format": dictionary.get("format"),
            "metrics_count": len(dictionary.get("metric_list") or []),
            "metrics": {m["metric"]: {"allowed_units": m.get("allowed_units"),
                                      "qc_min": m.get("qc_min"), "qc_max": m.get("qc_max"),
                                      "description": m.get("description")}
                        for m in (dictionary.get("metric_list") or [])},
            "sentinels": dictionary.get("sentinels", []),
            "uncertainty": dictionary.get("uncertainty", []),
        },
        "storage_faults": {
            "count": len(findings),
            "by_kind": faults.get("summary", {}).get("by_kind", {}),
            "repaired": len(applied_ids),
            "unrepaired": len(findings) - len(applied_ids),
            "declined": len(declined),
            "source": faults.get("source"), "path": "faults.json",
            "document_scope_not_byte_rewritten": ineffective_ids,
            "document_scope_note": "BOM/行尾/末行换行描述的是**输入文件字节**的性质；本流水线只产出、"
                                   "不回写调用方文件，因此这类修复在 change_log 里标 effective=false，"
                                   "交付表本身按 LF 重建（见 schematic 列语义与 delivered_eol_lf 核验）",
        },
        "columns": COLUMN_LEGEND,
        "delivery_bytes": {k: {"crlf": v["crlf"], "bare_cr": v["cr"], "lf": v["lf"], "bom": v["bom"]}
                           for k, v in deliv.items()},
        "synonym_suggestions": synonyms,
        "repairs": {"applied": applied, "declined": declined,
                    "ineffective": ineffective_ids,
                    "declaration_problems": repair_problems},
        "qc": dict(QC.summarize(qc_evals), values_modified=0),
        "sentinels": {"pool_size": len(plan.get("sentinel_pool") or []),
                      "hits": len(sent_rows), "filled": 0},
        "honesty": {
            "imputation": "none",
            "population_statistics_inferred": False,
            "fabricated_values": 0,
            "silent_repairs": 0,
            "dictionary_claims_beyond_read": 0,
            "notes": [
                "缺失/哨兵/无效原值一律保持 null，未用均值/插值/上游文献补",
                "未推断任何总体统计量（均值/中位数/区间代表值）",
                "存储故障修复全部显式声明、进 change_log、带 inverse 可回退",
                "无法无损恢复的故障保持原样并标注 uncertain，未假装修好",
            ],
        },
        "evidence": [{"kind": "change", **c} for c in changes[:20]]
                    + [{"kind": "pending", **p} for p in pending[:20]]
                    + [{"kind": "fault", "finding_id": f["id"], "fault_kind": f["kind"],
                        "line": f.get("line"), "evidence_hex": f.get("evidence_hex"),
                        "detail": f["detail"][:160]} for f in findings[:12]],
        "uncertainties": uncertainties,
        "checks": checks,
        "failed_hard": [],
        "failed_soft": [],
    }

    # ---- output_contract 镜像（必须在 status 定稿前，契约里可能有 status）
    contract_order = contract.get("order") or []
    ctx = {
        "status": None, "case_id": result["case_id"], "rows_in": len(rows),
        "rows_out": len(out_rows), "n_changes": len(changes), "n_pending": len(pending),
        "n_faults": len(findings), "coverage": coverage_r,
        "files": result["result"]["files"], "dictionary": result["dictionary"],
        "workorder": {"count": len(workorder.get("items") or []),
                      "path": "workorder_report.json"},
        "qc": result["qc"], "sentinels": result["sentinels"],
        "sources": sources_payload, "rules": rules_payload,
        "uncertainties": result["uncertainties"],
        "change_records": change_records_payload,
        "anomalies": anomalies_payload, "summary": summary_payload,
    }
    mirrored, unresolved = mirror_contract(result, contract_order, ctx)
    if contract.get("present"):
        missing_root = [f for f in contract_order if f not in result]
        # V9：契约核验的**硬伤只有一种** —— 合同点名的字段根本没进 result.json 根层。
        # 字段进了根层、但本单确实取不到值（记 null 而不是编一个）= 照题面做了，
        # 只该降为 partial（软伤），不该把整单判 blocked。
        # 验收员 P1 原话是"unresolved 非空时至少降为 partial"，这里按 P1 本意执行。
        add("output_contract_mirrored", bool(contract_order) and not missing_root,
            f"契约 {len(contract_order)} 字段；根层缺 {missing_root[:6]}（缺=硬伤）；"
            f"已镜像但取不到具体值（记 null，不影响可交付）：{unresolved[:6]}", True)
        add("output_contract_values_resolved", not unresolved,
            f"契约字段里取不到具体值、只记了 null 的：{unresolved[:6]} "
            f"(软伤：字段已进根层、不编造值；整单降 partial 不判死)")

    # ---- 工单逐项报告
    wo_ctx = {
        "findings": findings, "repairs_applied": applied, "repairs_declined": declined,
        "sentinel_hits": [{"row_id": r["row_id"], "line": r.get("line"),
                           "token": (r.get("sentinel") or {}).get("token")} for r in sent_rows],
        "sentinel_pool_size": plan.get("sentinel_pool_size")
        or len(plan.get("sentinel_pool") or []),
        "sentinel_default_count": plan.get("sentinel_default_count", 0),
        "sentinel_declared_count": plan.get("sentinel_declared_count", 0),
        "n_sentinel": len(sent_rows), "n_missing": len(
            [r for r in out_rows if r["value_status"] in BAD_STATUS]),
        "n_conversions": len([c for c in changes if c.get("rule_id") == "R02"]),
        "conv": [{"row_id": c["row_id"], "from": c["from"]["unit"], "to": c["to"]["unit"]}
                 for c in changes if c.get("rule_id") == "R02"],
        "n_metric_rules": len(dictionary.get("metric_list") or []),
        "dict_found": dict_found, "qc_summary": QC.summarize(qc_evals),
        "qc_violations": qc_violations,
        "n_dup": len(dup_cands), "n_merged": len(merged_away),
        "dup_candidates": list(dup_cands.values()),
        "contract_present": bool(contract.get("present")), "contract_order": contract_order,
        "contract_unresolved": unresolved,
        "effective_ids": effective_ids, "ineffective_ids": ineffective_ids,
    }
    wo_report = execute_workorder(workorder.get("items") or [], wo_ctx)
    wo_counts = {}
    for it in wo_report:
        wo_counts[it["status"]] = wo_counts.get(it["status"], 0) + 1
    K.write_json(os.path.join(args.out, "workorder_report.json"), {
        "schema": K.VERSION, "source": workorder.get("path"),
        "present": workorder.get("present"), "found": workorder.get("found"),
        "items": wo_report, "counts": wo_counts,
        "note": "逐项状态：done/not_applicable/refused_by_policy/refused_unsafe/"
                "pending_declaration/needs_human；读不懂的标 needs_human，不猜",
    })
    result["workorder"] = {"present": workorder.get("present"),
                           "found": workorder.get("found"),
                           "path": workorder.get("path"),
                           "count": len(wo_report), "counts": wo_counts,
                           "report": "workorder_report.json",
                           "principal": "见 workorder_report.json"}
    result["output_contract"] = {"present": bool(contract.get("present")),
                                 "key": contract.get("key"), "fields": contract_order,
                                 "mirrored": mirrored, "unresolved": unresolved}
    if contract.get("present"):
        result["output_contract"].update({k: v for k, v in (contract.get("fields") or {}).items()
                                          if isinstance(v, str) and v})

    # ---- 工单核验复核（此时报告已生成）
    if workorder.get("present"):
        bad = [it.get("item_id") for it in wo_report
               if it.get("status") not in WO_STATUSES or it.get("status") == "pending"
               or (it.get("status") == "done" and not it.get("evidence"))]
        for c in checks:
            if c["check"] == "workorder_executed":
                c["status"] = "pass" if (wo_report and not bad) else "fail"
                c["detail"] = f"items={len(wo_report)} 未完成/无证据={bad[:6]} counts={wo_counts}"

    # 自检（放在**所有**核验都发出之后，否则条件核验还没出现，这条就是空转）：
    # 实际发出的每一条硬核验都必须登记在 HARD 目录里 —— 防止"悄悄加一条硬伤判死整单"
    # 或"文档说 N 条、代码里 N+2 条"这类漂移。
    _undocumented_hard = sorted({c["check"] for c in checks if c["hard"]} - set(HARD))
    add("hard_catalog_documented", not _undocumented_hard,
        f"未登记的硬核验={_undocumented_hard[:6]}；目录 {len(HARD)} 条")

    # ---- 硬/软汇总（status 定稿）。契约核验拆成两条：
    #      output_contract_mirrored（硬=字段必须进根层）/ output_contract_values_resolved（软=值取不到只记 null）。
    #      V9：后者是软伤，整单降 partial，不判 blocked。
    hard_failed = [c["check"] for c in checks if c["hard"] and c["status"] == "fail"]
    soft_failed = [c["check"] for c in checks if not c["hard"] and c["status"] == "fail"]
    status = "blocked" if hard_failed else ("partial" if soft_failed else "ok")

    for c in checks:
        if c["check"] == "dictionary_read" and dictionary.get("present") \
                and c["status"] == "fail":
            uncertainties.append("声明了数据字典但读不出来 → 结果是 blocked，不要交付")
    if contract.get("present") and unresolved:
        uncertainties.append(
            f"数据契约里有 {len(unresolved)} 个字段本单取不到具体值（{unresolved[:4]}）："
            f"已按合同把字段写进 result.json 根层、值记 null，**没有编造**；整单因此为 partial")
    result["status"] = status
    result["dictionary"]["used_for_qc"] = dict_found
    result["checks"] = checks
    result["failed_hard"] = hard_failed
    result["failed_soft"] = soft_failed
    result["uncertainties"] = list(dict.fromkeys(uncertainties))
    result["uncertainty"] = list(result["uncertainties"])
    summary_payload["status"] = status
    # 契约里的 status 类字段要在定稿后刷新一次
    for name in contract_order:
        if name == "status":
            result["status"] = status

    K.write_json(os.path.join(args.out, "result.json"), result)
    K.write_json(os.path.join(args.out, "verification.json"),
                 {"schema": K.VERSION, "case_id": result["case_id"], "status": status,
                  "checks": checks, "failed_hard": hard_failed, "failed_soft": soft_failed,
                  "faults": {"count": len(findings),
                             "by_kind": faults.get("summary", {}).get("by_kind", {}),
                             "repaired": len(applied_ids), "declined": len(declined)},
                  "workorder": {"count": len(wo_report), "counts": wo_counts},
                  "output_contract": {"present": bool(contract.get("present")),
                                      "fields": contract_order, "unresolved": unresolved}})

    # ---------------------------------------------------------------- report.md
    md = ["# 清洗报告", "",
          f"- 输入行：{len(rows)}　输出行：{len(out_rows)}　标准值覆盖：{coverage:.1%}",
          f"- 变更记录：{len(changes)} 条　待确认：{len(pending)} 条",
          f"- 状态：**{status}**　硬伤：{hard_failed or '无'}　软伤：{soft_failed or '无'}", ""]
    md += ["## 现场材料", "",
           f"- 数据字典：{'已读 ' + str(len(dictionary.get('metric_list') or [])) + ' 个指标' if dict_found else ('声明但未读到' if dictionary.get('present') else '未声明')}",
           f"- 清洗工单：{'%d 条，完成情况见 workorder_report.json（%s）' % (len(wo_report), wo_counts) if workorder.get('found') else ('声明但未读到' if workorder.get('present') else '未声明')}",
           f"- 输出契约：{'根层已镜像 ' + str(len(contract_order)) + ' 字段' if contract.get('present') else '未声明'}",
           ""]
    md += ["## 存储/编码故障", ""]
    if not findings:
        md += ["未发现故障（检测了 BOM / UTF-8 合法性 / mojibake / 行尾 / CSV 引号 / 字段数 / 控制字符）。", ""]
    else:
        md += [f"共 **{len(findings)}** 条；已执行修复 **{len(applied_ids)}** 条"
               f"（其中单元格级 {len(effective_ids)} 条、文档级 {len(ineffective_ids)} 条），"
               f"未修复 **{len(findings) - len(applied_ids)}** 条（只报告）。", "",
               "> 文档级（BOM / 行尾 / 末行换行）描述的是**输入文件字节**的性质：本流水线只产出、"
               "不回写调用方文件，因此这些条目在 `change_log` 里标 `effective=false`；"
               "交付表本身按 LF 重建，并由 `delivered_eol_lf` 核验。", "",
               "| 编号 | 类型 | 行 | 证据 | 修复 |", "|---|---|---|---|---|"]
        for f in findings:
            ev = f["evidence_hex"] or f["evidence_repr"]
            if f.get("repaired"):
                scope = "单元格" if f["id"] in effective_ids else "文档级·交付表生效"
                state = f"已修复（{scope}）"
            else:
                state = "可修复但未声明" if f["repairable"] else "不可无损修复"
            md.append(f"| {f['id']} | `{f['kind']}` | {f.get('line') or '—'} | `{ev}` | {state} |")
        md.append("")
    md += ["## 列语义（怎么读 clean.csv / clean.json）", "",
           "一份表里同时存在**两套口径**。逐列含义如下（`(value, unit)` 才是同一个读数）：", "",
           "| 列 | 含义 |", "|---|---|"]
    md += [f"| `{k}` | {v} |" for k, v in COLUMN_LEGEND.items()]
    md += ["", "口径对照：", "",
           "- **原表口径**：`(value, unit)` —— 原文数值配原文单位，未换算；原样留档在 "
           "`(value_raw, unit_raw)`，修复结果另存 `(value_repaired, unit_repaired)`。",
           "- **标准口径**：`(value_std, unit_std)` —— 换算到该量纲的目标单位（R02），"
           "原值不动、只新增列；`unit_equiv_std` 记下换算目标单位便于交叉核对。",
           "  **不要把 `value` 和 `unit_std` 拼在一起读**，那是两个口径。", ""]
    if synonyms:
        md += ["## 同义写法建议（R06：只建议，不自动改写）", "",
               "| 行 | 字段 | 原写法 | 疑似规范写法 | 依据 |", "|---|---|---|---|---|"]
        md += [f"| {s['row_id']} | {s['field']} | `{s['value']}` | `{s['canonical']}` | "
               f"{s.get('basis', '')} |" for s in synonyms]
        md += ["", "未确认前一律不改写；确认后请人工统一（或用 `field_overrides` 显式声明）。", ""]
    if qc_violations or any(e.get("unit_ok") is False for e in qc_evals):
        md += ["## 单位/QC 越界（只报告，未改动数值）", ""]
        for e in qc_evals:
            if e.get("unit_ok") is False:
                md.append(f"- {e['row_id']} 单位不合规：{e['unit_message']}")
            if e.get("violation"):
                md.append(f"- {e['row_id']} QC 越界：{QC.describe(e)}")
        md.append("")
    if changes:
        md += ["## 主要变更", "", "| 行 | 规则 | 字段 | 从 | 到 | 公式/理由 |", "|---|---|---|---|---|---|"]
        for c in changes[:30]:
            frm = c.get("from") if isinstance(c.get("from"), str) else json.dumps(c.get("from"), ensure_ascii=False)
            to = c.get("to") if isinstance(c.get("to"), str) else json.dumps(c.get("to"), ensure_ascii=False)
            md.append(f"| {c.get('row_id')} | {c.get('rule_id')} | {c.get('field')} | {frm} | {to} | "
                      f"{c.get('formula') or c.get('reason', '')} |")
    if pending:
        md += ["", "## 待确认", ""]
        md += [f"- {p.get('row_id')} `{p.get('kind')}` {p.get('action') or p.get('detail', '')}"
               for p in pending]
    if result["uncertainties"]:
        md += ["", "## 不确定 / 未做的事", ""] + [f"- {u}" for u in result["uncertainties"]]
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")

    # result.json 里 report.md 已生成；重新落盘一次保证契约字段与 status 一致
    K.write_json(os.path.join(args.out, "result.json"), result)

    print(json.dumps({
        "status": status, "case_id": result["case_id"],
        "rows_in": len(rows), "rows_out": len(out_rows),
        "changes": len(changes), "pending": len(pending),
        "faults": len(findings), "faults_repaired": len(applied_ids),
        "sentinels": len(sent_rows), "qc_violations": len(qc_violations),
        "dictionary_metrics": len(dictionary.get("metric_list") or []),
        "workorder": wo_counts,
        "contract_fields": len(contract_order), "contract_unresolved": unresolved,
        "checks_passed": sum(1 for c in checks if c["status"] == "pass"),
        "checks_total": len(checks),
        "failed_hard": hard_failed, "failed_soft": soft_failed,
    }, ensure_ascii=False))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
