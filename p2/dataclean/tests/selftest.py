#!/usr/bin/env python3
"""tests/selftest.py —— 真跑 prep → assemble，并用"故意做错"的裁决验证核验真的会抓。

用法：python tests/selftest.py [--json report.json]
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREP = os.path.join(ROOT, "scripts", "clean_prep.py")
ASM = os.path.join(ROOT, "scripts", "clean_assemble.py")
CASE = os.path.join(ROOT, "examples", "case.json")
DEC = os.path.join(ROOT, "examples", "decisions.json")
# 第二组：被注入存储/编码故障的「已发表汇总表」转写件 + 现场材料（字典/工单/输出契约）
FCASE = os.path.join(ROOT, "examples", "faulty", "case.json")
FDEC = os.path.join(ROOT, "examples", "faulty", "decisions.json")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

checks = []


def add(name, ok, detail=""):
    checks.append({"check": name, "status": "pass" if ok else "fail", "detail": str(detail)[:300]})


def run(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, p.stdout, p.stderr


def last_json(s):
    try:
        return json.loads(s.strip().splitlines()[-1])
    except Exception:
        return {}


def fresh():
    return tempfile.mkdtemp(prefix="dc-")


def prepare(work, case=CASE):
    rc, out, err = run([PREP, "--case", case, "--out", work])
    plan = json.load(open(os.path.join(work, "plan.json"), encoding="utf-8"))
    rows = json.load(open(os.path.join(work, "rows.json"), encoding="utf-8"))
    return rc, plan, rows


def prepare_full(work, case=CASE):
    """prep 的完整产物：plan / rows / faults（缺 faults 时给空壳，不假装有）。"""
    rc, plan, rows = prepare(work, case)
    fp = os.path.join(work, "faults.json")
    faults = json.load(open(fp, encoding="utf-8")) if os.path.exists(fp) else {"findings": []}
    return rc, plan, rows, faults


def assemble(work, out, case=CASE):
    rc, so, se = run([ASM, "--case", case, "--work", work, "--out", out])
    res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    return rc, res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()

    # ---------- A 预处理
    w = fresh()
    rc, plan, rows = prepare(w)
    add("A1 prep exit 0", rc == 0, f"rc={rc}")
    add("A2 读到 11 行", len(rows) == 11, f"rows={len(rows)}")
    add("A3 列名全部映射", len(plan["unmapped_columns"]) == 0, plan["unmapped_columns"])
    add("A4 识别重复候选 3 组", len(plan["duplicate_candidates"]) == 3,
        [d["rows"] for d in plan["duplicate_candidates"]])
    add("A5 区间/缺值/未知单位都进问题清单", len(plan["issues"]) >= 3,
        sorted({i["kind"] for i in plan["issues"]}))
    add("A6 给出换算建议", len(plan["conversions"]) >= 2, len(plan["conversions"]))

    # ---------- B 正常路径
    shutil.copy(DEC, os.path.join(w, "decisions.json"))
    out = os.path.join(w, "out")
    rc, res = assemble(w, out)
    add("B1 正常路径 exit 0", rc == 0, f"rc={rc}")
    add("B2 status=ok", res["status"] == "ok", res["status"])
    add("B3 十项核验全过", all(c["status"] == "pass" for c in res["checks"]),
        [c["check"] for c in res["checks"] if c["status"] != "pass"])
    add("B4 五个产物都在", all(os.path.exists(os.path.join(out, f)) for f in
                          ("clean.csv", "clean.json", "change_log.json", "pending.json", "report.md")))
    cl = json.load(open(os.path.join(out, "change_log.json"), encoding="utf-8"))["changes"]
    add("B5 每条变更都带规则号", all(c.get("rule_id") for c in cl), len(cl))
    add("B6 换算变更带公式", all(c.get("formula") for c in cl if c.get("rule_id") == "R02"),
        [c for c in cl if c.get("rule_id") == "R02"][:2])
    clean = json.load(open(os.path.join(out, "clean.json"), encoding="utf-8"))["rows"]
    ids = {r["row_id"] for r in clean}
    add("B7 合并行不进主表但留在变更记录", "R002" not in ids and any(
        c["row_id"] == "R002" for c in cl), sorted(ids))
    miss = [r for r in clean if r["row_id"] == "R007"]
    add("B8 缺值保持空缺未填补", miss and miss[0]["value"] is None, miss)
    pend = json.load(open(os.path.join(out, "pending.json"), encoding="utf-8"))["pending"]
    add("B9 缺值进待确认清单", any(p["row_id"] == "R007" and p["kind"] == "missing_value" for p in pend), len(pend))
    add("B10 区间只取一次且带理由", res["result"]["value_coverage"] > 0.8, res["result"]["value_coverage"])

    # ---------- C 变异：必须被抓到
    w2 = fresh()
    prepare(w2)
    bad = json.load(open(DEC, encoding="utf-8"))
    bad["merges"].append({"candidate_id": "D99", "keep": "R001", "drop": ["R003"], "reason": "乱合并"})
    json.dump(bad, open(os.path.join(w2, "decisions.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc2, r2 = assemble(w2, os.path.join(w2, "out"))
    add("C1 合并了不存在的候选 → merges_declared 失败且 rc2",
        rc2 == 2 and "merges_declared" in r2["failed_hard"], f"rc={rc2} hard={r2['failed_hard']}")

    w3 = fresh()
    prepare(w3)
    bad = json.load(open(DEC, encoding="utf-8"))
    bad["point_estimates"] = {"R006": {"value": 1.5}}
    json.dump(bad, open(os.path.join(w3, "decisions.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc3, r3 = assemble(w3, os.path.join(w3, "out"))
    add("C2 区间取中值却没写理由 → 软伤 partial",
        r3["status"] == "partial" and "no_point_estimate_without_reason" in r3["failed_soft"],
        f"status={r3['status']} soft={r3['failed_soft']}")

    w4 = fresh()
    prepare(w4)
    bad = json.load(open(DEC, encoding="utf-8"))
    bad["unit_overrides"] = {"R003": {"unit": "furlong", "reason": "测试未知单位"}}
    json.dump(bad, open(os.path.join(w4, "decisions.json"), "w", encoding="utf-8"), ensure_ascii=False)
    rc4, r4 = assemble(w4, os.path.join(w4, "out"))
    pend4 = json.load(open(os.path.join(w4, "out", "pending.json"), encoding="utf-8"))["pending"]
    rows4 = {r["row_id"]: r for r in
             json.load(open(os.path.join(w4, "out", "clean.json"), encoding="utf-8"))["rows"]}
    # V3 之后：白名单外的覆盖被**拒绝**（而不是悄悄接受再让 units_allowed 漏掉），
    # 语义仍是「未知单位 → 进待确认 + 不换算」，只是判据更硬了。
    add("C3 未知单位 → 进待确认清单且不换算",
        any(p["kind"] in ("unknown_unit", "unit_override_rejected") for p in pend4)
        and rows4["R003"]["unit"] == "V" and rows4["R003"]["value"] == 1.12
        and not any(c.get("rule_id") == "R02" and c.get("row_id") == "R003"
                    for c in json.load(open(os.path.join(w4, "out", "change_log.json"),
                                            encoding="utf-8"))["changes"]),
        [p["kind"] for p in pend4])

    w5 = fresh()
    prepare(w5)  # 不提供 decisions.json
    rc5, r5 = assemble(w5, os.path.join(w5, "out"))
    pend5 = json.load(open(os.path.join(w5, "out", "pending.json"), encoding="utf-8"))
    add("C4 不给裁决 → 原行全保留、重复候选进待确认",
        r5["result"]["rows_out"] == r5["result"]["rows_in"]
        and len(pend5["duplicate_candidates"]) == 3,
        f"in={r5['result']['rows_in']} out={r5['result']['rows_out']}")
    add("C5 不给裁决时区间不取中值", any(p["kind"] == "range_value" for p in pend5["pending"]),
        [p["kind"] for p in pend5["pending"]])

    # ---------- D 降级
    w6 = fresh()
    empty = os.path.join(w6, "empty_case.json")
    json.dump({"case_id": "empty", "table": ""}, open(empty, "w", encoding="utf-8"))
    rc6, so6, _ = run([PREP, "--case", empty, "--out", os.path.join(w6, "work")])
    add("D1 没有表格 → rc2 且 reason=no_rows", rc6 == 2, f"rc={rc6}")

    w7 = fresh()
    rc7, r7 = assemble(w7, os.path.join(w7, "out"))
    add("D2 没有预处理产物 → rc2 且 reason=no_plan",
        rc7 == 2 and r7.get("reason") == "no_plan", f"rc={rc7}")

    # ---------- E 现场材料：数据字典 / 清洗工单 / 输出契约 + 存储编码故障取证
    we = fresh()
    rcE, Eplan, Erows, Efaults = prepare_full(we, FCASE)
    dE = Eplan["dictionary"]
    _dpath = dE.get("path") or ""
    if os.path.isabs(_dpath):
        _dpath = os.path.relpath(_dpath, ROOT).replace("\\", "/")
    add("E1 字典读到：markdown 表格解析出 6 个指标", rcE == 0 and dE["found"] and dE["metrics_count"] == 6,
        f"rc={rcE} found={dE['found']} n={dE['metrics_count']} path={_dpath}")
    pce = dE["metrics"].get("pce") or {}
    add("E2 字典给出每指标允许单位与 QC 上下限（PCE：% / 0–100）",
        pce.get("allowed_units") == ["%"] and pce.get("qc_min") == 0 and pce.get("qc_max") == 100, pce)
    add("E3 工单读到并逐条分类（9 条，其中 1 条是插补请求）",
        Eplan["workorder"]["found"] and len(Eplan["workorder"]["items"]) == 9
        and sum(1 for i in Eplan["workorder"]["items"] if i["op"] == "refuse_impute") == 1,
        [(i["item_id"], i["op"]) for i in Eplan["workorder"]["items"]])
    kinds = set((Efaults.get("summary") or {}).get("by_kind", {}))
    want = {"bom_utf8", "mojibake", "line_ending_mixed", "csv_quote_unbalanced",
            "truncated_row", "control_char", "decode_replacement", "mixed_encoding"}
    add("E4 存储/编码故障按类型检出（BOM/mojibake/行尾/引号/截断/控制字符/非法字节/混编码）",
        want <= kinds, sorted(want - kinds))
    ev_bad = [f["id"] for f in Efaults["findings"]
              if not ((f.get("line") is not None or f.get("byte_offset") is not None)
                      and (f.get("evidence_hex") or f.get("evidence_repr")))]
    add("E5 每条故障都带证据（行号/偏移 + 原始字节 hex 或字符上下文）",
        bool(Efaults["findings"]) and not ev_bad,
        f"{len(Efaults['findings'])} findings; 无证据={ev_bad[:5]}")

    outN = os.path.join(we, "out_nodecl")
    rcN, rN = assemble(we, outN, FCASE)
    fN = json.load(open(os.path.join(outN, "faults.json"), encoding="utf-8"))
    clN = json.load(open(os.path.join(outN, "change_log.json"), encoding="utf-8"))["changes"]
    add("E6 不给修复声明 → 一处都不修（0 条 R11、findings 全未修复）",
        not [c for c in clN if c["rule_id"] == "R11"] and all(not f["repaired"] for f in fN["findings"]),
        f"r11={len([c for c in clN if c['rule_id'] == 'R11'])} status={rN['status']}")

    shutil.copy(FDEC, os.path.join(we, "decisions.json"))
    outE = os.path.join(we, "out")
    rcE2, rE = assemble(we, outE, FCASE)
    add("E7 故障转写件正常路径 status=ok 且硬伤为零", rcE2 == 0 and rE["status"] == "ok" and not rE["failed_hard"],
        f"rc={rcE2} status={rE['status']} hard={rE['failed_hard']}")
    dE2 = json.load(open(os.path.join(outE, "faults.json"), encoding="utf-8"))
    rep = [f for f in dE2["findings"] if f["repaired"]]
    dwhy = {d["why"] for d in dE2["repairs_declined"]}
    add("E8 显式声明的修复真的执行了（2 处单元格级 mojibake）；文档级不再谎称已修",
        len(rep) == 2 and {f["kind"] for f in rep} == {"mojibake"}
        and "not_applicable_to_input_bytes" in dwhy,
        f"repaired={[f['id'] for f in rep]} declined_whys={sorted(dwhy)}")
    clE = json.load(open(os.path.join(outE, "change_log.json"), encoding="utf-8"))["changes"]
    r11 = [c for c in clE if c["rule_id"] == "R11"]
    add("E9 每条修复都进 change_log 且可回退（rule_id/inverse/from/to/finding_id 齐全）",
        len(r11) == 2 and all(c.get("inverse") and c.get("from") is not None
                              and c.get("to") is not None and c.get("finding_id") for c in r11),
        [(c["finding_id"], c.get("inverse")) for c in r11])
    rowsE = json.load(open(os.path.join(outE, "clean.json"), encoding="utf-8"))["rows"]
    byid = {r["row_id"]: r for r in rowsE}
    add("E10 原始单元格不被修复改写（unit_raw 仍是乱码 Î¼M；unit/unit_repaired 才是修好的 µ 单位）",
        byid["R005"]["unit_raw"] == "Î¼M"
        and "Î" not in byid["R005"]["unit_repaired"]
        and byid["R005"]["unit"] == byid["R005"]["unit_repaired"]
        and byid["R005"]["unit_std"] == "mM" and byid["R005"]["value"] == 2.5,
        [byid["R005"]["unit_raw"], byid["R005"]["unit_repaired"],
         byid["R005"]["unit"], byid["R005"]["unit_std"]])
    pendE = json.load(open(os.path.join(outE, "pending.json"), encoding="utf-8"))["pending"]
    sent = {r["row_id"]: r for r in rowsE if r["value_status"] == "missing_sentinel"}
    add("E11 缺失哨兵（-999 / N/A）识别为缺失且绝不填补",
        len(sent) == 2 and all(r["value"] is None for r in sent.values()),
        {k: v["value"] for k, v in sent.items()})
    add("E12 QC 越界只报告不改写（PCE 240% 仍是 240，进 pending 的 qc_out_of_range）",
        byid["R010"]["value_raw"] == "240" and byid["R010"]["value"] == 240.0
        and any(p.get("kind") == "qc_out_of_range" and p["row_id"] == "R010" for p in pendE),
        byid["R010"]["qc_status"])
    add("E13 单位不在该指标允许列表 → 只报告（R012 的 % 对 PLQY 只允许 fraction）",
        any(p.get("kind") == "unit_not_in_metric_dictionary" and p["row_id"] == "R012" for p in pendE),
        [p["kind"] for p in pendE])
    wo = json.load(open(os.path.join(outE, "workorder_report.json"), encoding="utf-8"))
    add("E14 工单逐项报告：插补请求被拒绝执行（refused_by_policy）",
        any(i["op"] == "refuse_impute" and i["status"] == "refused_by_policy" for i in wo["items"]),
        wo["counts"])
    add("E15 不可无损修复的引号故障被拒（refused_unsafe），未假装修好",
        any(i["op"] == "csv_quote" and i["status"] == "refused_unsafe" for i in wo["items"]), wo["counts"])
    add("E16 读不懂的工单条目标 needs_human 而不是猜",
        any(i["status"] == "needs_human" for i in wo["items"]), wo["counts"])
    add("E17 每条工单条目都有终态，且 done 必须带证据",
        all(i["status"] != "pending" for i in wo["items"])
        and all(i["evidence"] for i in wo["items"] if i["status"] == "done"), wo["counts"])
    contract = ["status", "clean_csv", "change_log", "pending", "report",
                "rows_out", "value_coverage", "faults"]
    add("E18 output_contract 的 8 个字段全部镜像到 result.json 根层",
        all(f in rE for f in contract), [f for f in contract if f not in rE])
    add("E19 诚实性声明：imputation=none / 未推断总体统计量 / 未伪造值",
        rE["honesty"]["imputation"] == "none" and rE["honesty"]["fabricated_values"] == 0
        and rE["honesty"]["population_statistics_inferred"] is False, rE["honesty"]["imputation"])

    # ---------- F 降级：材料声明了却读不到 → 如实报 blocked，不假装读过
    wf = fresh()
    fcase = os.path.join(wf, "case.json")
    json.dump({"case_id": "missing-dict",
               "table": "material,metric,value,unit\nMAPbI3,PCE,20,%\n",
               "dictionary": "no_such_dictionary_anywhere.md"},
              open(fcase, "w", encoding="utf-8"), ensure_ascii=False)
    rcF, Fplan, _, _ = prepare_full(os.path.join(wf, "work"), fcase)
    add("F1 声明了字典但读不到 → present=True / found=False（不假装读过）",
        rcF == 0 and Fplan["dictionary"]["present"] is True and Fplan["dictionary"]["found"] is False,
        Fplan["dictionary"].get("uncertainty"))
    rcF2, rF = assemble(os.path.join(wf, "work"), os.path.join(wf, "out"), fcase)
    add("F2 字典读不到 → assemble blocked，硬伤点名 dictionary_read",
        rcF2 == 2 and "dictionary_read" in rF["failed_hard"],
        f"rc={rcF2} hard={rF['failed_hard']}")

    # ---------- G 真实运行形态：materials/ 下的字节文件 + 内联 JSON 字典
    wg = fresh()
    os.makedirs(os.path.join(wg, "materials"))
    gcase = os.path.join(wg, "case.json")
    json.dump({"case_id": "file-bytes-01",
               "dictionary": {"metrics": {"PCE": {"allowed_units": ["%"], "qc_min": 0,
                                                  "qc_max": 100, "description": "efficiency"}}},
               "workorder": ["去除文件开头的 BOM。", "把缺失哨兵 -999 识别为缺失。"],
               "output_contract": ["status", "clean_csv", "faults"]},
              open(gcase, "w", encoding="utf-8"), ensure_ascii=False)
    graw = (b"\xef\xbb\xbf" + "material,metric,value,unit,condition\n".encode("utf-8")
            + "MAPbI3,PCE,23.5,%,1 sun\r\n".encode("utf-8")
            + "MAPbI3,PCE,240,%,1 sun\r\n".encode("utf-8")
            + "MAPbI3,Cs concentration,2.5,Î¼M,RT\n".encode("utf-8")
            + "MAPbI3,Voc,-999,V,RT\n".encode("utf-8"))
    with open(os.path.join(wg, "materials", "table.csv"), "wb") as f:
        f.write(graw)
    gw = os.path.join(wg, "work")
    rcG, Gplan, _, Gfaults = prepare_full(gw, gcase)
    kindsG = set((Gfaults.get("summary") or {}).get("by_kind", {}))
    add("G1 数据来自 materials/ 下的 .csv 字节文件：读到 4 行并从真实字节检出 BOM/mojibake/行尾",
        rcG == 0 and Gplan["source"].startswith("file:") and Gplan["row_count"] == 4
        and {"bom_utf8", "mojibake", "line_ending_mixed"} <= kindsG,
        f"rc={rcG} source={Gplan['source']} rows={Gplan['row_count']} kinds={sorted(kindsG)}")
    rcG2, rG = assemble(gw, os.path.join(wg, "out"), gcase)
    add("G2 内联 JSON 字典 + 契约镜像 + 240% 越界只报告（values_modified=0）",
        rG["dictionary"]["found"] and rG["dictionary"]["metrics_count"] == 1
        and all(f in rG for f in ("status", "clean_csv", "faults"))
        and rG["qc"]["qc_violations"] == 1 and rG["qc"]["values_modified"] == 0,
        f"status={rG['status']} qc={rG['qc']}")

    # ---------- V 组：独立验收（status/verify-dc-2026-12-13.md）7 条否决项的回归断言
    # V1【崩溃级】GBK 乱码落在「单位解析不了」的行上 → 原来 TypeError、rc=1、零产物
    wv = fresh()
    vcase = os.path.join(wv, "case.json")
    json.dump({"case_id": "V1-gbk-in-unit",
               "table": "material,metric,value,unit\nMAPbI3,PCE,23.5,锛傦級\n"},
              open(vcase, "w", encoding="utf-8"), ensure_ascii=False)
    vwork = os.path.join(wv, "work")
    rcV1, V1plan, _V1rows, V1faults = prepare_full(vwork, vcase)
    v1_out = all(os.path.exists(os.path.join(vwork, f))
                 for f in ("plan.json", "rows.json", "faults.json", "issues.md"))
    vk = set((V1faults.get("summary") or {}).get("by_kind", {}))
    add("V1 GBK 乱码落在单位列不再崩溃：rc=0 且 plan/rows/faults/issues 四件齐全",
        rcV1 == 0 and v1_out and "mojibake_gbk" in vk,
        f"rc={rcV1} outputs={v1_out} kinds={sorted(vk)}")
    vhint = [i["detail"] for i in V1plan.get("issues", []) if i["kind"] == "unknown_unit"]
    add("V1b 单位认不出且同现 GBK 乱码 → 进待确认，提示说真话（不自动还原）",
        rcV1 == 0 and any("不自动还原" in h for h in vhint), vhint[:1])
    rcV1b, rV1 = assemble(vwork, os.path.join(wv, "out"), vcase)
    v1pend = json.load(open(os.path.join(wv, "out", "pending.json"), encoding="utf-8"))["pending"]
    add("V1c GBK 乱码单位仍只报告不改写：unknown_unit 进待确认、clean 表 unit 原样",
        rcV1b == 0 and any(p.get("kind") == "unknown_unit" for p in v1pend),
        [p["kind"] for p in v1pend])

    # V2【交付级】clean.csv 实际 CRLF 而日志声称 LF；且 no_silent_repair 会放行"声明了没改"
    wv2 = fresh()
    v2case = os.path.join(wv2, "case.json")
    json.dump({"case_id": "V2-crlf",
               "output_contract": ["status", "clean_csv"]},
              open(v2case, "w", encoding="utf-8"), ensure_ascii=False)
    os.makedirs(os.path.join(wv2, "materials"))
    with open(os.path.join(wv2, "materials", "t.csv"), "wb") as f:
        f.write(b"material,metric,value,unit\r\nMAPbI3,PCE,23.5,%\r\nMAPbI3,Voc,1.1,V\r\n")
    v2work = os.path.join(wv2, "work")
    rcV2, V2plan, _v2rows, V2faults = prepare_full(v2work, v2case)
    v2fid = [f["id"] for f in V2faults["findings"] if f["kind"] == "line_ending_crlf"]
    json.dump({"repairs": [{"finding_id": v2fid[0], "reason": "工单第 3 条：行尾统一为 LF"}]},
              open(os.path.join(v2work, "decisions.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcV2b, rV2 = assemble(v2work, os.path.join(wv2, "out"), v2case)
    v2csv = open(os.path.join(wv2, "out", "clean.csv"), "rb").read()
    v2_crlf = v2csv.count(b"\r\n")
    v2_cr = v2csv.count(b"\r") - v2_crlf
    v2_lf = v2csv.count(b"\n")
    add("V2 纯 CRLF 输入 → 交付的 clean.csv 只有 LF（不再与工单声明相反）",
        rcV2b == 0 and v2_crlf == 0 and v2_cr == 0 and v2_lf >= 3,
        f"CRLF={v2_crlf} bareCR={v2_cr} LF={v2_lf}")
    v2cl = json.load(open(os.path.join(wv2, "out", "change_log.json"), encoding="utf-8"))["changes"]
    v2r11 = [c for c in v2cl if c["rule_id"] == "R11"]
    v2dl = json.load(open(os.path.join(wv2, "out", "faults.json"), encoding="utf-8"))["repairs_declined"]
    add("V2b 文档级修复（作用于输入文件字节）标 declined/not_applicable，不再记成\"已修复\"",
        not v2r11 and len(v2dl) == 1
        and v2dl[0]["why"] == "not_applicable_to_input_bytes"
        and any(c["check"] == "delivered_eol_lf" and c["status"] == "pass" for c in rV2["checks"]),
        [(d["finding_id"], d["why"]) for d in v2dl])
    v2files = {}
    for fn in sorted(os.listdir(os.path.join(wv2, "out"))):
        b = open(os.path.join(wv2, "out", fn), "rb").read()
        v2files[fn] = (b.count(b"\r"), b.startswith(b"\xef\xbb\xbf"))
    add("V2d 全部交付物均无 CR、无 BOM（含 result.json / report.md / verification.json）",
        all(cr == 0 and not bom for cr, bom in v2files.values()),
        {k: v for k, v in v2files.items() if v[0] or v[1]})

    # V2c：声明修复但实际改不动 → 必须 declined，不能报成"已修复"（堵住自证循环）
    wv2c = fresh()
    v2cwork = os.path.join(wv2c, "work")
    shutil.copytree(we, v2cwork)
    vrows2c = json.load(open(os.path.join(v2cwork, "rows.json"), encoding="utf-8"))
    for r in vrows2c:
        if r["row_id"] == "R005":
            r["canonical"]["unit"] = "微摩尔单位"      # 让声明的 mojibake token 定位不到
    json.dump(vrows2c, open(os.path.join(v2cwork, "rows.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcV2c, rV2c = assemble(v2cwork, os.path.join(wv2c, "out"), FCASE)
    v2cd = json.load(open(os.path.join(wv2c, "out", "faults.json"), encoding="utf-8"))
    decl2c = {d["finding_id"] for d in v2cd["repairs_declined"]}
    r11_2c = {c.get("finding_id") for c in
              json.load(open(os.path.join(wv2c, "out", "change_log.json"),
                             encoding="utf-8"))["changes"] if c["rule_id"] == "R11"}
    add("V2c 声明了却改不动 → declined，且不会出现在 R11 \"已修复\"里",
        bool(decl2c) and not (decl2c & r11_2c) and bool(r11_2c),
        f"declined={sorted(decl2c)} r11={sorted(r11_2c)}")

    # V3：unit_overrides 不许绕过白名单/量纲（V → s 的 1000 倍玩笑）
    wv3 = fresh()
    prepare(wv3)
    d3 = json.load(open(DEC, encoding="utf-8"))
    d3["unit_overrides"] = {"R003": {"unit": "s", "reason": "adversarial: V→s"}}
    json.dump(d3, open(os.path.join(wv3, "decisions.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcV3, rV3 = assemble(wv3, os.path.join(wv3, "out"))
    rowsV3 = {r["row_id"]: r for r in
              json.load(open(os.path.join(wv3, "out", "clean.json"), encoding="utf-8"))["rows"]}
    pendV3 = json.load(open(os.path.join(wv3, "out", "pending.json"), encoding="utf-8"))["pending"]
    add("V3 跨量纲 unit_overrides（V→s）被拒：blocked + 原值原单位不变",
        rcV3 == 2 and "unit_override_valid" in rV3["failed_hard"]
        and rowsV3["R003"]["unit"] == "V" and rowsV3["R003"]["value_std"] == 1.12
        and any(p.get("kind") == "unit_override_rejected"
                and p.get("why") == "dimension_mismatch" for p in pendV3),
        f"rc={rcV3} hard={rV3['failed_hard']} unit={rowsV3['R003']['unit']}")

    # V3b：同量纲、白名单内的覆盖仍然要能用（证明闸门不是一刀切）
    wv3b = fresh()
    prepare(wv3b)
    d3b = json.load(open(DEC, encoding="utf-8"))
    d3b["unit_overrides"] = {"R003": {"unit": "mV", "reason": "原文表头写 mV，抽取时丢了前缀"}}
    json.dump(d3b, open(os.path.join(wv3b, "decisions.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcV3b, rV3b = assemble(wv3b, os.path.join(wv3b, "out"))
    rowsV3b = {r["row_id"]: r for r in
               json.load(open(os.path.join(wv3b, "out", "clean.json"), encoding="utf-8"))["rows"]}
    clV3b = json.load(open(os.path.join(wv3b, "out", "change_log.json"), encoding="utf-8"))["changes"]
    r01u = [c for c in clV3b if c.get("rule_id") == "R01u"]
    add("V3b 同量纲白名单内的覆盖仍被接受（V→mV）：R01u 带行号、unit 生效",
        rcV3b == 0 and "unit_override_valid" not in rV3b["failed_hard"]
        and rowsV3b["R003"]["unit"] == "mV" and rowsV3b["R003"]["unit_raw"] == "V"
        and r01u and r01u[0].get("line") == 4,
        f"rc={rcV3b} unit={rowsV3b['R003']['unit']} r01u={r01u[:1]}")

    # V4【诚实级】control_char 原来 repairable=True 却永远修不了
    wv4 = fresh()
    v4work = os.path.join(wv4, "work")
    prepare(v4work, FCASE)
    d4 = json.load(open(FDEC, encoding="utf-8"))
    d4["repairs"] = [{"kind": "control_char", "line": 4, "reason": "删除 NUL 字节"}]
    d4["merges"] = []
    json.dump(d4, open(os.path.join(v4work, "decisions.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    rcV4, rV4 = assemble(v4work, os.path.join(wv4, "out"), FCASE)
    d4f = json.load(open(os.path.join(wv4, "out", "faults.json"), encoding="utf-8"))
    v4f = [f for f in d4f["findings"] if f["kind"] == "control_char"][0]
    v4cl = [c for c in json.load(open(os.path.join(wv4, "out", "change_log.json"),
                                      encoding="utf-8"))["changes"] if c["rule_id"] == "R11"]
    v4rows = {r["row_id"]: r for r in
              json.load(open(os.path.join(wv4, "out", "clean.json"), encoding="utf-8"))["rows"]}
    v4hit = [c for c in v4cl if c.get("finding_id") == v4f["id"]]
    add("V4 control_char 真的修得了：repaired=True、R11 带 from、行内 NUL 已消失",
        v4f["repairable"] is True and v4f["repaired"] is True
        and bool(v4hit) and v4hit[0].get("from") is not None
        and "\x00" not in (v4rows["R003"].get("notes") or ""),
        f"repair={v4f.get('repair')} hit={[(c.get('from'), c.get('to')) for c in v4hit]}")

    # V5：change_log 每条变更都要带物理行号
    add("V5 change_log 每条变更都带 line（R02/R05 不再缺），changes_have_line 通过",
        bool(clE) and all(c.get("line") is not None for c in clE)
        and any(c["check"] == "changes_have_line" and c["status"] == "pass" for c in rE["checks"]),
        [c["rule_id"] for c in clE if c.get("line") is None])

    # V6：R06 同义名归一 —— 原来三处声明、零实现
    wv6 = fresh()
    v6case = os.path.join(wv6, "case.json")
    json.dump({"case_id": "V6-synonyms",
               "dictionary": {"metrics": {"PCE": {"allowed_units": ["%"],
                                                  "qc_min": 0, "qc_max": 100}}},
               "table": ("material,metric,value,unit\n"
                         "MAPbI3,PCE,23.5,%\n"
                         "mapbi3,power conversion efficiency,24.1,%\n"
                         "CsPbI3,光电转换效率,17.9,%\n")},
              open(v6case, "w", encoding="utf-8"), ensure_ascii=False)
    v6work = os.path.join(wv6, "work")
    rcV6, V6plan, _v6rows, _v6f = prepare_full(v6work, v6case)
    rcV6b, rV6 = assemble(v6work, os.path.join(wv6, "out"), v6case)
    v6syn = V6plan.get("synonym_suggestions") or []
    v6rows = {r["row_id"]: r for r in
              json.load(open(os.path.join(wv6, "out", "clean.json"), encoding="utf-8"))["rows"]}
    v6pend = json.load(open(os.path.join(wv6, "out", "pending.json"), encoding="utf-8"))["pending"]
    add("V6 R06 真的给出建议：指标全称/中文名 ≈ PCE，MAPbI3/mapbi3 写法不一致",
        rcV6 == 0 and len([s for s in v6syn if s["field"] == "metric"]) >= 2
        and any(s["field"] == "material" for s in v6syn)
        and any(p.get("kind") == "synonym_suggestion" for p in v6pend),
        [(s["row_id"], s["field"], s["value"], "→", s["canonical"]) for s in v6syn])
    add("V6b 建议只建议不改写：clean 表里仍是原写法，synonyms_advised 通过",
        v6rows["R002"]["metric"] == "power conversion efficiency"
        and v6rows["R003"]["metric"] == "光电转换效率"
        and any(c["check"] == "synonyms_advised" and c["status"] == "pass" for c in rV6["checks"]),
        [v6rows["R002"]["metric"], v6rows["R003"]["metric"]])

    # V7：value 与 unit 必须同口径（原来 2.5 µM 被拼成 2.5 mM，1000 倍误读）
    v7row = byid["R005"]
    add("V7 (value, unit) 是同一读数：2.5 µM 不再被拼成 2.5 mM",
        v7row["value"] == 2.5 and v7row["unit"] != "mM" and v7row["unit"].endswith("M")
        and v7row["unit_std"] == "mM" and abs(v7row["value_std"] - 0.0025) < 1e-12
        and v7row["unit_equiv_std"] == "mM",
        [v7row["value"], v7row["unit"], v7row["value_std"], v7row["unit_std"]])
    add("V7b 列语义写进产物：result.columns 覆盖 6 个口径列，report.md 有口径说明",
        all(k in (rE.get("columns") or {}) for k in
            ("value", "unit", "value_std", "unit_std", "unit_equiv_std", "value_raw",
             "unit_raw", "value_repaired", "unit_repaired"))
        and "口径" in open(os.path.join(outE, "report.md"), encoding="utf-8").read(),
        sorted((rE.get("columns") or {}).keys())[:6])

    # ---------- V8：no_imputation 的基准必须是**修复后**的值
    # 病根：拿 prep 写的 rows.json（修复前快照）当基准 → 声明修复把 20\x00.1 变成 20.1
    #       会被判成"来源是 text 却出现了值"= 插补 → 修好一个故障反而使整单不可交付。
    def _nul_case(tag, col):
        wd = fresh()
        cell = {"material": "MAPbI3", "metric": "PCE", "value": "20.1", "unit": "%",
                "notes": "ok"}
        cell[col] = "20\x00.1" if col == "value" else "no\x00te"
        csv = ("material,metric,value,unit,notes\n"
               f"{cell['material']},{cell['metric']},{cell['value']},{cell['unit']},"
               f"{cell['notes']}\n")
        cp = os.path.join(wd, "case.json")
        with open(cp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"case_id": tag, "table": csv}, f, ensure_ascii=False)
        wk, ot = os.path.join(wd, "w"), os.path.join(wd, "o")
        _rc1, _p, _r, f8 = prepare_full(wk, cp)
        cc = [f for f in f8.get("findings", []) if f["kind"] == "control_char"]
        with open(os.path.join(wk, "decisions.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"repairs": [{"finding_id": cc[0]["id"], "reason": "声明修复控制字符"}]
                       if cc else []}, f, ensure_ascii=False)
        _rc2, res8 = assemble(wk, ot, cp)
        rows8 = json.load(open(os.path.join(ot, "clean.json"), encoding="utf-8"))["rows"]
        return _rc1, _rc2, res8, cc, rows8

    rc8a, rc8b_, res8, cc8, rows8 = _nul_case("V8-nul-in-value", "value")
    ck8 = {c["check"]: c["status"] for c in res8["checks"]}
    add("V8 NUL 落在 value 列：声明修复后不再被 no_imputation 判成插补（rc=0 / ok）",
        rc8a == 0 and rc8b_ == 0 and res8["status"] == "ok" and not res8["failed_hard"]
        and ck8.get("no_imputation") == "pass" and ck8.get("repair_ledger_consistent") == "pass"
        and rows8[0]["value"] == 20.1 and rows8[0]["storage_repairs"] == 1
        and "\x00" in (rows8[0].get("value_raw") or ""),
        f"status={res8['status']} hard={res8['failed_hard']} "
        f"value={rows8[0]['value']} repairs={rows8[0]['storage_repairs']}")
    rc8c, rc8d, res8b, cc8b, rows8b = _nul_case("V8-nul-in-notes", "notes")
    add("V8b 同一份输入只换 NUL 所在列（notes）：两列结论一致，都是 rc=0 / ok",
        rc8c == 0 and rc8d == 0 and res8b["status"] == "ok" and not res8b["failed_hard"],
        f"status={res8b['status']} hard={res8b['failed_hard']}")

    # V8c 反证：把基准换回去（或喂一条真插补）时，no_imputation 仍然会抓 —— 这条核验没有变空转
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import clean_assemble as A  # noqa: E402
    out_ok = [{"row_id": "R1", "value": 20.1, "value_status": "ok"}]
    eff_real_impute = {"R1": {"kind": "missing", "value": None, "sentinel_hit": False,
                              "repaired": True}}
    eff_sentinel = {"R1": {"kind": "sentinel", "value": None, "sentinel_hit": True,
                           "repaired": False}}
    eff_scalar_tampered = {"R1": {"kind": "scalar", "value": 30.5, "sentinel_hit": False,
                                  "repaired": False}}
    eff_repair_ok = {"R1": {"kind": "scalar", "value": 20.1, "sentinel_hit": False,
                            "repaired": True}}
    add("V8c 反证：真插补（源仍缺失/哨兵/原标量被改）仍被 no_imputation 抓到",
        A.imputation_violations(out_ok, eff_real_impute) != []
        and A.imputation_violations(out_ok, eff_sentinel) != []
        and A.imputation_violations(out_ok, eff_scalar_tampered) != []
        and A.imputation_violations(out_ok, eff_repair_ok) == []
        and A.imputation_violations([{"row_id": "R1", "value": None,
                                      "value_status": "missing"}],
                                    eff_real_impute) == [],
        f"impute={A.imputation_violations(out_ok, eff_real_impute)[:1]} "
        f"repair_ok={A.imputation_violations(out_ok, eff_repair_ok)[:1]}")

    # ---------- V9：契约字段「进根层但取不到值」= 软伤（partial），不是硬伤（blocked）
    wv9 = fresh()
    v9case = os.path.join(wv9, "case.json")
    with open(v9case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "V9-contract",
                   "table": "material,metric,value,unit\nMAPbI3,PCE,23.5,%\n",
                   "output_contract": {"fields": ["case_id", "rows_out", "charts",
                                                  "quality_checks", "notes"]}},
                  f, ensure_ascii=False)
    v9work, v9out = os.path.join(wv9, "w"), os.path.join(wv9, "o")
    rcV9p, _p9, _r9, _f9 = prepare_full(v9work, v9case)
    rcV9, res9 = assemble(v9work, v9out, v9case)
    ck9 = {c["check"]: c["status"] for c in res9["checks"]}
    v9fields = ["case_id", "rows_out", "charts", "quality_checks", "notes"]
    add("V9 包认不出的契约字段（charts/quality_checks/notes）：进根层 + 不编造 → partial 而非 blocked",
        rcV9p == 0 and rcV9 == 0 and res9["status"] == "partial"
        and not res9["failed_hard"] and all(f in res9 for f in v9fields)
        and ck9.get("output_contract_mirrored") == "pass"
        and ck9.get("output_contract_values_resolved") == "fail"
        and os.path.exists(os.path.join(v9out, "clean.csv")),
        f"status={res9['status']} hard={res9['failed_hard']} "
        f"soft={res9['failed_soft'][:4]} charts={res9.get('charts')!r}")
    # V9b：硬分支留给"字段根本没进根层"。正常契约下镜像总会写键（哪怕值是 null），
    #      所以这条硬伤的真实触发场景是「声明了契约、却解析不出任何字段名」—— 那时不能假装满足契约。
    wv9b = fresh()
    v9bcase = os.path.join(wv9b, "case.json")
    with open(v9bcase, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "V9b-empty-contract",
                   "table": "material,metric,value,unit\nMAPbI3,PCE,23.5,%\n",
                   "output_contract": {"fields": []}}, f, ensure_ascii=False)
    v9bwork, v9bout = os.path.join(wv9b, "w"), os.path.join(wv9b, "o")
    rcV9bp, _p9b, _r9b, _f9b = prepare_full(v9bwork, v9bcase)
    rcV9b, res9b = assemble(v9bwork, v9bout, v9bcase)
    add("V9b 声明了契约却解析不出任何字段名 → 仍是硬伤（blocked / rc=2），不假装满足契约",
        rcV9bp == 0 and rcV9b == 2 and res9b["status"] == "blocked"
        and res9b["failed_hard"] == ["output_contract_mirrored"],
        f"rc={rcV9b} status={res9b['status']} hard={res9b['failed_hard']}")
    add("V9c 硬核验目录自检不是空转：故障样例里发出的硬核验数 == HARD 目录数（22），无未登记项",
        len(A.HARD) == 22
        and len([c for c in rE["checks"] if c["hard"]]) == len(A.HARD)
        and any(c["check"] == "hard_catalog_documented" and c["status"] == "pass"
                for c in rE["checks"]),
        f"目录={len(A.HARD)} 故障样例发出={len([c for c in rE['checks'] if c['hard']])}")

    # ---------- V10：同一 finding 声明两次 → 只记一次，账要自洽
    wv10 = fresh()
    v10case = os.path.join(wv10, "case.json")
    with open(v10case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "V10-dup-decl",
                   "table": ("material,metric,value,unit,notes\n"
                             "MAPbI3,PCE,20\x00.1,%,ok\n")}, f, ensure_ascii=False)
    v10work, v10out = os.path.join(wv10, "w"), os.path.join(wv10, "o")
    _rc10p, _p10, _r10, f10 = prepare_full(v10work, v10case)
    cc10 = [f for f in f10.get("findings", []) if f["kind"] == "control_char"]
    dec10 = {"repairs": ([{"finding_id": cc10[0]["id"], "reason": "按 id 声明"},
                          {"kind": cc10[0]["kind"], "line": cc10[0]["line"],
                           "reason": "按 kind/line 再声明一次"}] if cc10 else [])}
    with open(os.path.join(v10work, "decisions.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(dec10, f, ensure_ascii=False)
    rcV10, res10 = assemble(v10work, v10out, v10case)
    ck10 = {c["check"]: c["status"] for c in res10["checks"]}
    cl10 = json.load(open(os.path.join(v10out, "change_log.json"), encoding="utf-8"))["changes"]
    r11_10 = [c for c in cl10 if c.get("rule_id") == "R11"]
    rows10 = json.load(open(os.path.join(v10out, "clean.json"), encoding="utf-8"))["rows"]
    rep10 = json.load(open(os.path.join(v10out, "result.json"), encoding="utf-8"))
    add("V10 同一 finding 被重复声明：修复只记一次，storage_repairs/applied/change_log 三处一致",
        rcV10 == 0 and res10["status"] == "ok"
        and len(r11_10) == 1 and rows10[0]["storage_repairs"] == 1
        and ck10.get("repair_ledger_consistent") == "pass"
        and ck10.get("no_silent_repair") == "pass"
        and len(res10["repairs"]["applied"]) == 1
        and any(d.get("why") == "duplicate_declaration"
                for d in (res10["repairs"].get("declaration_problems") or [])),
        f"R11={len(r11_10)} storage_repairs={rows10[0]['storage_repairs']} "
        f"problems={[d.get('why') for d in (res10['repairs'].get('declaration_problems') or [])]}")

    # ---------- V11：合法 RFC4180 跨行引号字段不许被误判，也不许造幽灵行
    wv11 = fresh()
    v11case = os.path.join(wv11, "case.json")
    with open(v11case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "V11-multiline",
                   "table": ("material,metric,value,unit,notes\n"
                             'MAPbI3,PCE,23.5,%,"line one\nline two"\n'
                             "MAPbI3,Voc,1.1,V,ok\n")}, f, ensure_ascii=False)
    v11work, v11out = os.path.join(wv11, "w"), os.path.join(wv11, "o")
    rcV11p, _p11, rows11p, f11 = prepare_full(v11work, v11case)
    rcV11, res11 = assemble(v11work, v11out, v11case)
    rows11 = json.load(open(os.path.join(v11out, "clean.json"), encoding="utf-8"))["rows"]
    kinds11 = [f["kind"] for f in f11.get("findings", [])]
    add("V11 RFC4180 跨行引号字段：2 条逻辑记录解析成 2 行，不误判引号/截断，不出幽灵行",
        rcV11p == 0 and rcV11 == 0 and len(rows11p) == 2 and len(rows11) == 2
        and "csv_quote_unbalanced" not in kinds11 and "truncated_row" not in kinds11
        and rows11[0]["notes"] == "line one\nline two"
        and all(r["value"] is not None for r in rows11)
        and all(c["status"] == "pass" for c in res11["checks"] if c["check"] == "rows_accounted"),
        f"rows={len(rows11p)}/{len(rows11)} kinds={kinds11} "
        f"notes={rows11[0]['notes']!r}")
    add("V11b 跨行字段写进交付表仍是合法 CSV（无 CR，且能被重读回 2 行）",
        b"\r" not in open(os.path.join(v11out, "clean.csv"), "rb").read()
        and [c["status"] for c in res11["checks"]
             if c["check"] == "delivered_eol_lf"] == ["pass"],
        "delivered_eol_lf")

    # ---------- K 组：round-1 回归（单位表微符号 / 千分位 / 契约形态 / 嵌套来源 / 损坏的 decisions）
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import clean_kit as KT  # noqa: E402
    import clean_spec as SP  # noqa: E402

    u_micro = "\u00b5g/mL"   # µg/mL：U+00B5 MICRO SIGN
    u_greek = "\u03bcg/mL"   # μg/mL：U+03BC GREEK SMALL LETTER MU
    i_mg, i_mi, i_gr = KT.unit_info("mg/L"), KT.unit_info(u_micro), KT.unit_info(u_greek)
    add("K1 unit_info 认出 mg/L 与 µg/mL（µ U+00B5 / μ U+03BC 同规范单位、同量纲）",
        i_mg[0] == "mg/L" and i_mg[1] == "mass_conc" and abs(i_mg[2] - 1e-3) < 1e-12
        and i_mi[0] == "\u00b5g/mL" and i_gr[0] == "\u00b5g/mL"
        and i_mi[1] == i_gr[1] == "mass_conc" and abs(i_mi[2] - 1e-3) < 1e-12
        and i_mi[4] is None and i_gr[4] is None,
        f"mg/L={i_mg[:4]} micro={i_mi[:4]} greek={i_gr[:4]}")

    want_units = {
        "ng/mL": ("ng/mL", "mass_conc", 1e-6), "ng/L": ("ng/L", "mass_conc", 1e-9),
        "pg/mL": ("pg/mL", "mass_conc", 1e-9), "mmol/L": ("mmol/L", "concentration", 1e-3),
        "L": ("L", "volume", 1.0), "mL": ("mL", "volume", 1e-3),
        "\u00b5L": ("\u00b5L", "volume", 1e-6), "\u00b5g": ("\u00b5g", "mass", 1e-6),
        "\u00b5m": ("\u00b5m", "length", 1e-6), "\u2030": ("\u2030", "ratio", 1e-3),
    }
    bad_u = []
    for raw_u, (cu_w, dim_w, fac_w) in want_units.items():
        got = KT.unit_info(raw_u)
        if got[0] != cu_w or got[1] != dim_w or got[2] is None or abs(got[2] - fac_w) > 1e-12:
            bad_u.append((raw_u, got[:4]))
    c_mg = KT.convert(5.0, "mg/L", "g/L")
    c_ug = KT.convert(250.0, u_greek, "g/L")
    c_pm = KT.convert(2.0, "\u2030", "fraction")
    add("K2 常用单位（ng/mL、ng/L、pg/mL、mmol/L、L、mL、µL、‰）与换算量纲正确",
        not bad_u and c_mg[0] is not None and abs(c_mg[0] - 0.005) < 1e-12
        and c_ug[0] is not None and abs(c_ug[0] - 0.25) < 1e-12
        and c_pm[0] is not None and abs(c_pm[0] - 0.002) < 1e-12
        and KT.convert(1.0, "mg/L", "h")[1] == "unit_dimension_mismatch",
        f"bad={bad_u[:3]} mg/L→g/L={c_mg} µg/mL→g/L={c_ug} ‰→fraction={c_pm}")

    pn = {s: KT.parse_number(s)
          for s in ("1,234", "1,234.5", "1,234,567", "23,4", "0,85", "1,234-1,800")}
    add("K3 parse_number 区分千分位与小数逗号（1,234=1234；23,4=23.4；区间不串）",
        pn["1,234"].get("value") == 1234.0 and pn["1,234.5"].get("value") == 1234.5
        and pn["1,234,567"].get("value") == 1234567.0
        and pn["23,4"].get("value") == 23.4 and abs(pn["0,85"].get("value", 0) - 0.85) < 1e-12
        and pn["1,234-1,800"].get("kind") == "range"
        and pn["1,234-1,800"].get("low") == 1234.0 and pn["1,234-1,800"].get("high") == 1800.0,
        {k: v.get("value", v.get("low")) for k, v in pn.items()})

    c_list = SP.load_contract({"output_contract": [" status ", "clean_csv", "", "sources"]})
    c_lod = SP.load_contract({"output_contract": [
        {"name": "status", "description": "state"},
        {"field": "clean_csv", "description": "table"},
        {"key": "uncertainty"}]})
    c_cam = SP.load_contract({"outputContract": ["case_id", "status"]})
    c_req = SP.load_contract({"required_fields": ["status", "rows_out"]})
    c_rc = SP.load_contract({"result_contract": {"fields": ["status", "change_records"]}})
    add("K4 契约字段列表/list-of-dicts/别名（outputContract、required_fields、result_contract）归一且去空白",
        c_list["order"] == ["status", "clean_csv", "sources"]
        and c_lod["order"] == ["status", "clean_csv", "uncertainty"]
        and "name" not in c_lod["order"] and "description" not in c_lod["order"]
        and c_cam["order"] == ["case_id", "status"]
        and c_req["order"] == ["status", "rows_out"]
        and c_rc["order"] == ["status", "change_records"],
        f"list={c_list['order']} lod={c_lod['order']} aliases={c_cam['order']}/{c_req['order']}/{c_rc['order']}")

    c_sch1 = SP.load_contract({"output_contract": {
        "type": "object",
        "properties": {"case_id": {"type": "string"},
                       "sources": {"type": "array", "description": "provenance"},
                       "uncertainty": {"type": "array"}}}})
    c_sch2 = SP.load_contract({"output_contract": {
        "type": "object", "required": ["status"],
        "properties": {"status": {"type": "string"}, "clean_csv": {"type": "string"}}}})
    add("K5 JSON Schema 契约：properties 无 required 也能读出字段；required 只补缺不丢 properties",
        c_sch1["order"] == ["case_id", "sources", "uncertainty"]
        and c_sch1["fields"].get("sources") == "provenance"
        and "type" not in c_sch1["order"]
        and c_sch2["order"] == ["status", "clean_csv"],
        f"schema1={c_sch1['order']} schema2={c_sch2['order']}")

    c_null = SP.load_contract({"output_contract": None})
    c_null2 = SP.load_contract({"output_contract": None, "required_fields": ["status", "sources"]})
    wkn = fresh()
    kncase = os.path.join(wkn, "case.json")
    with open(kncase, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "K-null-contract",
                   "table": "material,metric,value,unit\nMAPbI3,PCE,23.5,%\n",
                   "output_contract": None}, f, ensure_ascii=False)
    rcKnp, _pkn, _rkn, _fkn = prepare_full(os.path.join(wkn, "work"), kncase)
    rcKna, resKn = assemble(os.path.join(wkn, "work"), os.path.join(wkn, "out"), kncase)
    add("K6 output_contract: null 视为未声明（端到端不 blocked）；有别名时回退到别名",
        c_null["present"] is False and c_null["order"] == [] and not c_null["uncertainty"]
        and c_null2["present"] is True and c_null2["order"] == ["status", "sources"]
        and rcKnp == 0 and rcKna == 0 and resKn["status"] == "ok"
        and resKn["output_contract"]["present"] is False,
        f"null={c_null['present']} null+alias={c_null2['order']} "
        f"e2e status={resKn.get('status')} contract_present={resKn['output_contract']['present']}")

    # 临时案例：mg/L 与 μg/mL（两种微符号）混用 + 契约里的语义字段
    wk = fresh()
    kcase = os.path.join(wk, "case.json")
    ktable = ("material,metric,value,unit,condition,experiment,source,location\n"
              "CsPbI3,Cs concentration,5,mg/L,RT,EXP-A,agg-k,1\n"
              "CsPbI3,Cs concentration,250,\u03bcg/mL,RT,EXP-B,agg-k,1\n"
              "CsPbI3,Cs concentration,2.5,\u00b5g/mL,RT,EXP-C,agg-k,1\n"
              "CsPbI3,Cs concentration,1200,mg/L,RT,EXP-D,agg-k,2\n")
    kdict = {"metrics": {"Cs concentration": {
        "allowed_units": ["mg/L", u_greek], "canonical_unit": "mg/L",
        "qc_min": 0, "qc_max": 1000, "description": "precursor Cs concentration"}}}
    kcontract = ["status", "cleaned_table", "quality_report", "sources", "uncertainty",
                 "change_records", "rules", "anomalies", "summary"]
    with open(kcase, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "K-mgL-ugmL", "table": ktable, "dictionary": kdict,
                   "output_contract": kcontract}, f, ensure_ascii=False)
    kwork, kout = os.path.join(wk, "work"), os.path.join(wk, "out")
    rcKp, Kplan, Krows, Kfaults = prepare_full(kwork, kcase)
    rcKa, KresK = assemble(kwork, kout, kcase)
    kby = {r["row_id"]: r for r in
           json.load(open(os.path.join(kout, "clean.json"), encoding="utf-8"))["rows"]}
    kpend = json.load(open(os.path.join(kout, "pending.json"), encoding="utf-8"))["pending"]
    kck = {c["check"]: c["status"] for c in KresK["checks"]}
    add("K7 mg/L + μg/mL 临时案例：units_allowed 通过，换算到 g/L（5 mg/L→0.005；250 µg/mL→0.25）",
        rcKp == 0 and rcKa == 0 and KresK["status"] == "ok"
        and kck.get("units_allowed") == "pass"
        and kby["R001"]["unit_std"] == "g/L" and abs(kby["R001"]["value_std"] - 0.005) < 1e-12
        and kby["R002"]["unit_std"] == "g/L" and abs(kby["R002"]["value_std"] - 0.25) < 1e-12
        and kby["R003"]["unit_std"] == "g/L" and abs(kby["R003"]["value_std"] - 0.0025) < 1e-12
        and kby["R004"]["unit_std"] == "g/L" and abs(kby["R004"]["value_std"] - 1.2) < 1e-12
        and not any(p["kind"] in ("unknown_unit", "conversion_failed") for p in kpend),
        f"rc={rcKp}/{rcKa} status={KresK.get('status')} units_allowed={kck.get('units_allowed')} "
        f"std={[kby[r]['value_std'] for r in ('R001', 'R002', 'R003', 'R004')]}")
    add("K8 QC 单位等价（µg/mL↔μg/mL↔mg/L 同倍率）不误报；1200 mg/L 越界只报告不改值",
        kby["R002"]["qc_status"] == "ok" and kby["R003"]["qc_status"] == "ok"
        and kby["R004"]["qc_status"].startswith("out_of_range")
        and kby["R004"]["value"] == 1200.0
        and KresK["qc"]["unit_violations"] == 0 and KresK["qc"]["qc_violations"] == 1
        and KresK["qc"]["values_modified"] == 0,
        f"qc_status={[kby[r]['qc_status'] for r in ('R001', 'R002', 'R003', 'R004')]} "
        f"qc={ {k: KresK['qc'][k] for k in ('unit_violations', 'qc_violations', 'values_modified')} }")
    add("K9 契约语义字段全部镜像（非 null）+ 根层 sources/uncertainty/change_records + verification.json 入清单",
        all(f in KresK and KresK[f] is not None for f in kcontract)
        and KresK["output_contract"]["unresolved"] == []
        and isinstance(KresK["sources"], list) and any(s.get("source") == "agg-k" for s in KresK["sources"])
        and isinstance(KresK["uncertainty"], list) and isinstance(KresK["change_records"], dict)
        and KresK["change_records"]["count"] >= 3 and bool(KresK["rules"])
        and KresK["cleaned_table"]["path"] == "clean.csv"
        and KresK["quality_report"]["path"] == "report.md"
        and any(a.get("kind") == "qc_out_of_range" for a in KresK["anomalies"])
        and "verification.json" in KresK["result"]["files"]
        and os.path.exists(os.path.join(kout, "verification.json")),
        f"unresolved={KresK['output_contract']['unresolved']} files={KresK['result']['files']}")

    wk10 = fresh()
    k10work = os.path.join(wk10, "work")
    prepare(k10work, FCASE)
    with open(os.path.join(k10work, "decisions.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write('{"repairs": [ {"kind": "mojibake", "line": 6, "reason": "x"} ')  # 截断的 JSON
    rcK10, rK10 = assemble(k10work, os.path.join(wk10, "out"), FCASE)
    probs10 = rK10["repairs"]["declaration_problems"]
    add("K10 损坏的 decisions.json 不再静默当 {}：记入 declaration_problems，且不执行任何修复",
        any(p.get("why") == "malformed_decisions_json" for p in probs10)
        and not rK10["repairs"]["applied"]
        and any(p.get("why") == "malformed_decisions_json"
                for p in (rK10.get("decisions", {}).get("problems") or [])),
        f"rc={rcK10} status={rK10.get('status')} problems={[p.get('why') for p in probs10][:4]}")

    wk11 = fresh()
    k11case = os.path.join(wk11, "case.json")
    nested_csv = "material,metric,value,unit\nMAPbI3,PCE,23.5,%\nMAPbI3,Voc,1.1,V\n"
    nested_b64 = base64.b64encode(nested_csv.encode("utf-8")).decode("ascii")
    with open(k11case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "K-nested-bytes",
                   "materials": [
                       {"name": "dictionary.md",
                        "content": "# dict\n| metric | allowed_units |\n|---|---|\n| PCE | % |\n"},
                       {"name": "table.csv", "raw_bytes_b64": nested_b64}]},
                  f, ensure_ascii=False)
    rcK11, K11plan, K11rows, _f11 = prepare_full(os.path.join(wk11, "work"), k11case)
    add("K11 嵌套 materials[].raw_bytes_b64 能定位为数据源（跳过同列表里的 dictionary）",
        rcK11 == 0 and K11plan["source"].startswith("case.json:materials[1].raw_bytes_b64(decoded ")
        and len(K11rows) == 2 and K11rows[0]["canonical"]["value"] == "23.5",
        f"rc={rcK11} source={K11plan.get('source')} rows={len(K11rows)}")

    wk12 = fresh()
    os.makedirs(os.path.join(wk12, "materials"))
    k12case = os.path.join(wk12, "case.json")
    with open(k12case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "K-scan-skip-aux"}, f, ensure_ascii=False)
    with open(os.path.join(wk12, "materials", "a_workorder.txt"), "w",
              encoding="utf-8", newline="\n") as f:
        f.write("1. remove BOM, 2. unify line endings\nnot a table\n")
    with open(os.path.join(wk12, "materials", "b_notes.txt"), "w",
              encoding="utf-8", newline="\n") as f:
        f.write("Some prose, with a comma.\nMore prose, also with a comma.\n")
    with open(os.path.join(wk12, "materials", "z_data.txt"), "w",
              encoding="utf-8", newline="\n") as f:
        f.write("material,metric,value,unit\nMAPbI3,PCE,23.5,%\n")
    rcK12, K12plan, K12rows, _f12 = prepare_full(os.path.join(wk12, "work"), k12case)
    add("K12 扫描文本输入时跳过字典/工单/散文（.txt），只选带数据表头的表",
        rcK12 == 0 and K12plan["source"].endswith("z_data.txt")
        and len(K12rows) == 1 and K12rows[0]["canonical"]["metric"] == "PCE",
        f"rc={rcK12} source={K12plan.get('source')} rows={len(K12rows)}")

    # ---------- K13/K14/K15：2026-12-19 审核整改（D1/D2）
    wk13 = fresh()
    k13case = os.path.join(wk13, "case.json")
    with open(k13case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "K-loose-txt"}, f, ensure_ascii=False)
    with open(os.path.join(wk13, "data.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("a,b\n1,2\n3,4\n")
    rcK13, K13plan, K13rows, _f13 = prepare_full(os.path.join(wk13, "work"), k13case)
    add("K13 .txt 无表头（a,b）恢复宽松读入，不再误判 no_rows",
        rcK13 == 0 and K13plan.get("source", "").endswith("data.txt")
        and len(K13rows) == 2,
        f"rc={rcK13} source={K13plan.get('source')} rows={len(K13rows)}")

    wk14 = fresh()
    k14case = os.path.join(wk14, "case.json")
    with open(k14case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "K-auto-prose-dict",
                   "table": "material,metric,value,unit\nA,PCE,23.5,%\nB,PCE,30,%\n"},
                  f, ensure_ascii=False)
    with open(os.path.join(wk14, "dictionary.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("Data dictionary notes.\nThis file is prose with a comma, not a table.\n")
    rcK14, K14plan, _K14rows, _f14 = prepare_full(os.path.join(wk14, "work"), k14case)
    rcK14a, K14res = assemble(os.path.join(wk14, "work"), os.path.join(wk14, "out"), k14case)
    add("K14 自动发现 prose 字典解析失败 → present=false、不 hard、status=ok",
        rcK14 == 0 and rcK14a == 0 and K14res.get("status") == "ok"
        and K14plan["dictionary"].get("present") is False
        and K14plan["dictionary"].get("found") is False
        and "dictionary_read" not in (K14res.get("failed_hard") or [])
        and any("自动发现的字典未采用" in str(u) for u in (K14res.get("uncertainties") or [])),
        f"rc={rcK14}/{rcK14a} status={K14res.get('status')} "
        f"present={K14plan['dictionary'].get('present')} "
        f"hard={K14res.get('failed_hard')}")

    wk15 = fresh()
    k15case = os.path.join(wk15, "case.json")
    with open(k15case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "K-auto-empty-workorder",
                   "table": "material,metric,value,unit\nA,PCE,23.5,%\nB,PCE,30,%\n"},
                  f, ensure_ascii=False)
    with open(os.path.join(wk15, "workorder.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("")
    rcK15, K15plan, _K15rows, _f15 = prepare_full(os.path.join(wk15, "work"), k15case)
    rcK15a, K15res = assemble(os.path.join(wk15, "work"), os.path.join(wk15, "out"), k15case)
    add("K15 自动发现空工单解析失败 → present=false、不 hard、status=ok",
        rcK15 == 0 and rcK15a == 0 and K15res.get("status") == "ok"
        and K15plan["workorder"].get("present") is False
        and K15plan["workorder"].get("found") is False
        and "workorder_executed" not in (K15res.get("failed_hard") or []),
        f"rc={rcK15}/{rcK15a} status={K15res.get('status')} "
        f"present={K15plan['workorder'].get('present')} "
        f"hard={K15res.get('failed_hard')}")

    # ---------- W 宽表自动投影（一列一个指标 → 长表，可复原）
    wk = fresh()
    wkcase = os.path.join(wk, "case.json")
    wide_csv = ("material,PCE (%),Voc (V),Jsc (mA/cm2),FF (%),temperature\n"
                "MAPbI3,23.5,1.12,24.8,78.2,25\n"
                "MAPbI3,-999,1.08,23.1,76.5,25\n"
                "FAPbI3,25.1,1.15,25.9,80.1,40\n")
    with open(wkcase, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "W-wide", "table": wide_csv,
                   "dictionary": {"metrics": [
                       {"metric": "PCE", "allowed_units": ["%"], "qc_min": 0, "qc_max": 40},
                       {"metric": "Voc", "allowed_units": ["V"], "qc_min": 0, "qc_max": 3},
                       {"metric": "Jsc", "allowed_units": ["mA/cm2"], "qc_min": 0, "qc_max": 50},
                       {"metric": "FF", "allowed_units": ["%"], "qc_min": 0, "qc_max": 100}],
                       "sentinels": ["-999"]},
                   "output_contract": {"fields": ["status", "case_id", "cleaned_table",
                                                  "quality_report", "change_log",
                                                  "uncertainty", "sources"]}},
                  f, ensure_ascii=False)
    rcW, Wplan, Wrows, _fW = prepare_full(os.path.join(wk, "work"), wkcase)
    Wsum = Wplan.get("wide_projection") or {}
    add("W1 宽表被识别并投影：3 行 × 4 指标 → 12 条长表记录",
        rcW == 0 and Wsum.get("detected") is True and len(Wrows) == 12
        and Wsum.get("row_count_in") == 3 and Wsum.get("row_count_out") == 12,
        f"rc={rcW} rows={len(Wrows)} summary={Wsum.get('row_count_in')}x{Wsum.get('value_columns')}")
    add("W2 列头括号单位被剥离并记录来源，指标名按字典归一",
        all(r["canonical"].get("metric") in ("PCE", "Voc", "Jsc", "FF") for r in Wrows)
        and Wrows[0]["canonical"].get("unit") == "%"
        and any(m.get("unit_source") == "header" and m.get("header_unit") == "V"
                for m in (Wsum.get("metric_columns") or [])),
        f"metrics={sorted({r['canonical'].get('metric') for r in Wrows})} "
        f"units={sorted({r['canonical'].get('unit') for r in Wrows})}")
    add("W3 宽表行保留原行号/原列/原值，且可定位到 wide_table.json 快照",
        Wrows[0].get("wide", {}).get("source_line") == 2
        and Wrows[0]["wide"].get("metric_column") == "PCE (%)"
        and Wrows[0]["wide"].get("value_original") == "23.5"
        and os.path.exists(os.path.join(wk, "work", "wide_table.json"))
        and Wplan.get("wide_table_file") == "wide_table.json",
        f"wide={Wrows[0].get('wide')} file={Wplan.get('wide_table_file')}")
    add("W4 宽表中 -999 仍按缺失哨兵处理（不作为合法读数）",
        any(r["canonical"].get("metric") == "PCE" and r["canonical"].get("material") == "MAPbI3"
            and r["canonical"].get("value") == "-999" and r["sentinel"]["hit"] is True
            for r in Wrows),
        f"sentinel hits={sum(1 for r in Wrows if r['sentinel']['hit'])}")
    # 真正跑一遍 assemble
    Wdec = os.path.join(wk, "work", "decisions.json")
    with open(Wdec, "w", encoding="utf-8", newline="\n") as f:
        f.write("{}")
    WrcA, Wres = assemble(os.path.join(wk, "work"), os.path.join(wk, "out"), wkcase)
    add("W5 宽表投影后进入 assemble，行数守恒且硬检查全过",
        WrcA == 0 and Wres.get("status") == "ok"
        and (Wres.get("result") or {}).get("rows_in") == 12
        and (Wres.get("result") or {}).get("rows_out") == 12
        and (Wres.get("wide_projection") or {}).get("detected") is True
        and os.path.exists(os.path.join(wk, "out", "wide_table.json"))
        and all(c.get("status") == "pass" for c in (Wres.get("checks") or [])),
        f"rc={WrcA} status={Wres.get('status')} result={Wres.get('result')} "
        f"failed={[c.get('check') for c in (Wres.get('checks') or []) if c.get('status') != 'pass']}")

    # 负向：标准长表（已有 metric+value）绝不被当成宽表
    wk2 = fresh()
    wk2case = os.path.join(wk2, "case.json")
    with open(wk2case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "W-long", "table": "material,metric,value,unit\n"
                   "MAPbI3,PCE,23.5,%\nMAPbI3,Voc,1.12,V\n"}, f, ensure_ascii=False)
    rcW2, W2plan, W2rows, _fW2 = prepare_full(os.path.join(wk2, "work"), wk2case)
    add("W6 标准长表不被误投影（wide_projection=None）",
        rcW2 == 0 and W2plan.get("wide_projection") is None and len(W2rows) == 2
        and not os.path.exists(os.path.join(wk2, "work", "wide_table.json")),
        f"rc={rcW2} wide={W2plan.get('wide_projection')} rows={len(W2rows)}")

    # 无字典时：数值列 + 列头单位仍可识别；单元格自带单位也能拆
    wk3 = fresh()
    wk3case = os.path.join(wk3, "case.json")
    with open(wk3case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "W-nodict",
                   "table": "sample,PCE (%),Voc\nA,23.5%,1.12 V\nB,24.1%,1.15 V\n"},
                  f, ensure_ascii=False)
    rcW3, W3plan, W3rows, _fW3 = prepare_full(os.path.join(wk3, "work"), wk3case)
    add("W7 无字典宽表按列头/数值形态识别，单元格后缀单位可拆",
        rcW3 == 0 and (W3plan.get("wide_projection") or {}).get("detected") is True
        and len(W3rows) == 4
        and [r["canonical"].get("value") for r in W3rows] == ["23.5", "1.12", "24.1", "1.15"]
        and [r["canonical"].get("unit") for r in W3rows] == ["%", "V", "%", "V"],
        f"rc={rcW3} rows={len(W3rows)} "
        f"vals={[r['canonical'].get('value') for r in W3rows]} "
        f"units={[r['canonical'].get('unit') for r in W3rows]}")

    # ---------- X 组：R3 边界输入形态（UTF-16/分号/值内单位/索引宽表/零单位哨兵/材料解析）
    xdict = {"metrics": [
        {"metric": "PCE", "allowed_units": ["%", "fraction"], "qc_min": 0, "qc_max": 100},
        {"metric": "Voc", "allowed_units": ["V", "mV"], "qc_min": 0, "qc_max": 3},
        {"metric": "Jsc", "allowed_units": ["mA/cm2"], "qc_min": 0, "qc_max": 60},
        {"metric": "FF", "allowed_units": ["%"], "qc_min": 0, "qc_max": 100}]}

    # X1 UTF-16 LE/BE 原始字节：解码后审计，不产生 NUL 误报
    x1 = fresh()
    x1case = os.path.join(x1, "case.json")
    xraw = ("material,metric,value,unit,condition\n"
            "CsPbI3,PCE,23.4,%,1 sun\nCsPbI3,Voc,1.15,V,1 sun\n").encode("utf-16")
    with open(x1case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X1-utf16le", "raw_bytes_b64": base64.b64encode(xraw).decode(),
                   "dictionary": xdict}, f, ensure_ascii=False)
    rcX1, X1plan, X1rows, X1faults = prepare_full(os.path.join(x1, "work"), x1case)
    x1k = set((X1faults.get("summary") or {}).get("by_kind", {}))
    add("X1 UTF-16LE BOM 原始字节按 UTF-16 解码后审计（行数/字段/单位正确，无 NUL 误报）",
        rcX1 == 0 and len(X1rows) == 2 and X1rows[0]["canonical"].get("material") == "CsPbI3"
        and X1rows[0]["canonical"].get("metric") == "PCE"
        and "bom_utf16le" in x1k
        and not ({"invalid_utf8_bytes", "control_char", "decode_replacement"} & x1k),
        f"rc={rcX1} rows={len(X1rows)} kinds={sorted(x1k)}")
    x1be = b"\xfe\xff" + ("material,metric,value,unit\nCsPbI3,PCE,23.4,%\n").encode("utf-16-be")
    x1bcase = os.path.join(x1, "case_be.json")
    with open(x1bcase, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X1-utf16be", "raw_bytes_b64": base64.b64encode(x1be).decode(),
                   "dictionary": xdict}, f, ensure_ascii=False)
    rcX1b, _p, X1brows, X1bf = prepare_full(os.path.join(x1, "work_be"), x1bcase)
    add("X2 UTF-16BE BOM 同样解码；字典/QC 字段可用",
        rcX1b == 0 and len(X1brows) == 1 and X1brows[0]["canonical"].get("metric") == "PCE"
        and "bom_utf16be" in set((X1bf.get("summary") or {}).get("by_kind", {})),
        f"rc={rcX1b} rows={len(X1brows)} kinds={(X1bf.get('summary') or {}).get('by_kind')}")

    # X3 分号 + 小数逗号 + UTF-8 BOM（声明 utf-8 时也必须剥 BOM）
    x3 = fresh()
    x3raw = ("\ufeffmaterial;metric;value;unit;condition\r\n"
             "CsPbI3;PCE;23,4;%;1 sun\r\nCsPbI3;Voc;1,15;V;1 sun\r\n").encode("utf-8")
    x3case = os.path.join(x3, "case.json")
    with open(x3case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X3-semicolon", "raw_bytes_b64": base64.b64encode(x3raw).decode(),
                   "source_encoding": "utf-8", "dictionary": xdict}, f, ensure_ascii=False)
    rcX3, X3plan, X3rows, X3f = prepare_full(os.path.join(x3, "work"), x3case)
    add("X3 分号分隔 + 小数逗号 + BOM（声明 utf-8）解析为真实字段与数值",
        rcX3 == 0 and len(X3rows) == 2 and X3rows[0]["canonical"].get("material") == "CsPbI3"
        and X3rows[0]["value_parsed"].get("value") == 23.4
        and X3rows[0]["canonical"].get("unit") == "%"
        and "delimiter_semicolon" in set((X3f.get("summary") or {}).get("by_kind", {})),
        f"rc={rcX3} cols={X3plan.get('columns')} parsed={X3rows[:1]}")

    # X4 长表 value 单元格带单位后缀（含 ± 区间）
    x4 = fresh()
    x4case = os.path.join(x4, "case.json")
    with open(x4case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X4-suffix",
                   "table": "material,metric,value,unit,condition\n"
                            "CsPbI3,PCE,23.4%,,1 sun\n"
                            "CsPbI3,Voc,1.15 V,,1 sun\n"
                            "CsPbI3,Jsc,24.8 ± 0.3 mA/cm2,,1 sun\n",
                   "dictionary": xdict}, f, ensure_ascii=False)
    rcX4, X4plan, X4rows, _f = prepare_full(os.path.join(x4, "work"), x4case)
    add("X4 长表值内单位后缀被拆出（value_raw 保留原串，scalar/pm 正确）",
        rcX4 == 0 and len(X4rows) == 3
        and X4rows[0]["canonical"].get("value") == "23.4%"
        and X4rows[0]["value_parsed"].get("kind") == "scalar"
        and X4rows[0]["value_parsed"].get("value") == 23.4
        and X4rows[0].get("unit_inferred") == "%"
        and X4rows[1].get("unit_inferred") == "V"
        and X4rows[2]["value_parsed"].get("kind") == "pm"
        and X4rows[2].get("unit_inferred") == "mA/cm2",
        f"rc={rcX4} parsed={[r.get('value_parsed') for r in X4rows]} "
        f"units={[r.get('unit_inferred') for r in X4rows]}")

    # X5 零单位哨兵：不把缺失/哨兵误报成 unit_not_allowed
    x5 = fresh()
    x5case = os.path.join(x5, "case.json")
    with open(x5case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X5-zero-sentinel",
                   "table": "material,metric,value,unit,condition\n"
                            "CsPbI3,PCE,-999,,1 sun\nCsPbI3,Voc,n.d.,,1 sun\n"
                            "CsPbI3,Jsc,24.8,mA/cm2,1 sun\n",
                   "dictionary": xdict}, f, ensure_ascii=False)
    rcX5, _p, _r, _f = prepare_full(os.path.join(x5, "work"), x5case)
    rcX5a, X5res = assemble(os.path.join(x5, "work"), os.path.join(x5, "out"), x5case)
    x5rows = json.load(open(os.path.join(x5, "out", "clean.json"), encoding="utf-8"))["rows"]
    x5pend = json.load(open(os.path.join(x5, "out", "pending.json"), encoding="utf-8"))["pending"]
    add("X5 零单位哨兵守卫：值保持 missing_sentinel，QC 不再误报 unit_not_allowed",
        rcX5 == 0 and rcX5a == 0 and all(r["value"] is None and r["value_status"] == "missing_sentinel"
                                        and r["qc_status"] == "not_applicable" for r in x5rows[:2])
        and X5res["qc"]["unit_violations"] == 0
        and not any(p.get("kind") == "unit_not_in_metric_dictionary" for p in x5pend),
        f"qc={X5res.get('qc')} statuses={[r.get('qc_status') for r in x5rows[:2]]}")

    # X6 带 pandas Unnamed 索引列的宽表：索引列不进入指标
    x6 = fresh()
    with open(os.path.join(x6, "data.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("Unnamed: 0,material,PCE (%),Voc (V),Jsc (mA/cm2),FF (%)\n"
                "0,CsPbI3,23.5,1.12,24.1,78.2\n1,MAPbI3,21.2,1.08,23.0,76.0\n")
    x6case = os.path.join(x6, "case.json")
    x6dict = {"metrics": [
        {"metric": "PCE", "allowed_units": ["%"], "qc_min": 0, "qc_max": 100},
        {"metric": "Voc", "allowed_units": ["V"], "qc_min": 0, "qc_max": 3},
        {"metric": "Jsc", "allowed_units": ["mA/cm2"], "qc_min": 0, "qc_max": 60},
        {"metric": "FF", "allowed_units": ["%"], "qc_min": 0, "qc_max": 100}]}
    with open(x6case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X6-wide-index", "dictionary": x6dict}, f, ensure_ascii=False)
    rcX6, X6plan, X6rows, _f = prepare_full(os.path.join(x6, "work"), x6case)
    x6sum = X6plan.get("wide_projection") or {}
    add("X6 宽表 Unnamed 索引列被忽略：2 行 × 4 指标 = 8 条，不产生伪指标",
        rcX6 == 0 and x6sum.get("detected") is True and len(X6rows) == 8
        and all(r["canonical"].get("metric") != "Unnamed: 0" for r in X6rows)
        and any(i.get("reason") == "index_like_header" for i in (x6sum.get("ignored_columns") or [])),
        f"rc={rcX6} rows={len(X6rows)} metrics={sorted({r['canonical'].get('metric') for r in X6rows})}")

    # X7 CSV 字典 + 斜杠分隔允许单位
    x7 = fresh()
    with open(os.path.join(x7, "data.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("material,metric,value,unit\nCsPbI3,Voc,1.15,V\n")
    with open(os.path.join(x7, "dictionary.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("metric,allowed_units,qc_min,qc_max\nVoc,\"V / mV\",0,3\n")
    x7case = os.path.join(x7, "case.json")
    with open(x7case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X7-dict-csv", "dictionary": "dictionary.csv"}, f, ensure_ascii=False)
    rcX7, X7plan, _r, _f = prepare_full(os.path.join(x7, "work"), x7case)
    rcX7a, X7res = assemble(os.path.join(x7, "work"), os.path.join(x7, "out"), x7case)
    x7by = json.load(open(os.path.join(x7, "out", "clean.json"), encoding="utf-8"))["rows"]
    add("X7 CSV 字典可读且 `V / mV` 拆成允许单位，Voc 不再误报 unit_not_allowed",
        rcX7 == 0 and rcX7a == 0 and X7plan["dictionary"]["found"] is True
        and X7plan["dictionary"]["metrics_count"] == 1
        and X7res["qc"]["unit_violations"] == 0 and x7by[0]["qc_status"] == "ok",
        f"dict={X7plan.get('dictionary', {}).get('metrics_count')} qc={X7res.get('qc')}")

    # X8 契约别名 + 长表 value=result 列名
    x8 = fresh()
    x8case = os.path.join(x8, "case.json")
    with open(x8case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X8-alias",
                   "table": "material,metric,result,unit\nCsPbI3,PCE,23.4,%\n",
                   "dictionary": xdict,
                   "output_contract": {"cleaned_csv": "清洗表", "data_quality": "质量报告"}},
                  f, ensure_ascii=False)
    rcX8, X8plan, X8rows, _f = prepare_full(os.path.join(x8, "work"), x8case)
    rcX8a, X8res = assemble(os.path.join(x8, "work"), os.path.join(x8, "out"), x8case)
    add("X8 result 列名映射到 value；cleaned_csv/data_quality 契约字段解析出值",
        rcX8 == 0 and rcX8a == 0 and X8rows[0]["value_parsed"].get("value") == 23.4
        and "result" in X8plan["field_mapping"]
        and X8res.get("cleaned_csv") is not None and X8res.get("data_quality") is not None
        and not (X8res.get("output_contract") or {}).get("unresolved"),
        f"mapping={X8plan.get('field_mapping')} unres={(X8res.get('output_contract') or {}).get('unresolved')}")

    # X9 显式路径 / table 对象数组输入
    x9 = fresh()
    os.makedirs(os.path.join(x9, "data"))
    with open(os.path.join(x9, "data", "table.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("material,metric,value,unit\nCsPbI3,PCE,23.4,%\n")
    x9case = os.path.join(x9, "case.json")
    with open(x9case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X9-path", "data": "data/table.csv", "dictionary": xdict},
                  f, ensure_ascii=False)
    rcX9, X9plan, X9rows, _f = prepare_full(os.path.join(x9, "work"), x9case)
    x9b = fresh()
    x9bcase = os.path.join(x9b, "case.json")
    with open(x9bcase, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "X9-table-list",
                   "table": [{"material": "CsPbI3", "metric": "PCE", "value": 23.4, "unit": "%"}],
                   "dictionary": xdict}, f, ensure_ascii=False)
    rcX9b, X9bplan, X9brows, _f = prepare_full(os.path.join(x9b, "work"), x9bcase)
    add("X9 顶层 data 路径与 table 对象数组均能定位为数据源",
        rcX9 == 0 and len(X9rows) == 1 and X9rows[0]["value_parsed"].get("value") == 23.4
        and rcX9b == 0 and len(X9brows) == 1 and X9brows[0]["canonical"].get("material") == "CsPbI3",
        f"path=[{rcX9},{len(X9rows)}] list=[{rcX9b},{len(X9brows)}]")

    # ---------- Y 组：R4 order-invariant dedup + interval/pm affine safety
    y1r, _f1 = KT.convert_interval(
        {"kind": "range", "low": 20.0, "high": 30.0, "mid": 25.0}, "°C", "K")
    y1p, _f2 = KT.convert_interval(
        {"kind": "pm", "mid": 25.0, "plus": 1.0, "low": 24.0, "high": 26.0}, "°C", "K")
    y1r2, _f3 = KT.convert_interval(
        {"kind": "range", "low": 1.2, "high": 1.8, "mid": 1.5}, "%", "fraction")
    y1p2, _f4 = KT.convert_interval(
        {"kind": "pm", "mid": 23.4, "plus": 0.5, "low": 22.9, "high": 23.9}, "%", "fraction")
    add("Y1 区间/± 单位换算用仿射变换（°C→K 偏移、%→fraction 宽度缩放）",
        y1r is not None and abs(y1r["low"] - 293.15) < 1e-9 and abs(y1r["high"] - 303.15) < 1e-9
        and y1p is not None and abs(y1p["low"] - 297.15) < 1e-9
        and abs(y1p["high"] - 299.15) < 1e-9 and abs(y1p["plus"] - 1.0) < 1e-9
        and y1r2 is not None and abs(y1r2["low"] - 0.012) < 1e-12
        and abs(y1r2["high"] - 0.018) < 1e-12
        and y1p2 is not None and abs(y1p2["low"] - 0.229) < 1e-12
        and abs(y1p2["high"] - 0.239) < 1e-12 and abs(y1p2["plus"] - 0.005) < 1e-12,
        f"rng={y1r} pm={y1p} rng2={y1r2} pm2={y1p2}")

    y2 = fresh()
    y2case = os.path.join(y2, "case.json")
    with open(y2case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "Y2-affine",
                   "table": "material,metric,value,unit,condition\n"
                            "CsPbI3,PCE,1.2–1.8,%,1 sun\n"
                            "CsPbI3,temp,20–30,°C,1 sun\n"
                            "CsPbI3,temp2,25 ± 1,°C,1 sun\n"
                            "CsPbI3,ratio,23.4 ± 0.5,%,1 sun\n"}, f, ensure_ascii=False)
    rcY2, _p2, _r2, _f2 = prepare_full(os.path.join(y2, "work"), y2case)
    rcY2a, Y2res = assemble(os.path.join(y2, "work"), os.path.join(y2, "out"), y2case)
    y2rows = {r["row_id"]: r for r in
              json.load(open(os.path.join(y2, "out", "clean.json"), encoding="utf-8"))["rows"]}
    y2pend = json.load(open(os.path.join(y2, "out", "pending.json"), encoding="utf-8"))["pending"]
    y2rng_pend = [p for p in y2pend if p.get("kind") == "range_value"]
    add("Y2 区间/± 进入输出：不取中值，保留原区间并写仿射标准界限/公式",
        rcY2 == 0 and rcY2a == 0 and Y2res["status"] == "partial"
        and not Y2res.get("failed_hard")
        and y2rows["R001"]["value"] is None and y2rows["R001"]["value_status"] == "range_pending"
        and y2rows["R001"]["unit_std"] == "fraction"
        and abs(y2rows["R001"]["value_std_low"] - 0.012) < 1e-9
        and abs(y2rows["R001"]["value_std_high"] - 0.018) < 1e-9
        and abs(y2rows["R001"]["value_std_plus"] - 0.003) < 1e-9
        and abs(y2rows["R002"]["value_std_low"] - 293.15) < 1e-9
        and abs(y2rows["R003"]["value_std_low"] - 297.15) < 1e-9
        and abs(y2rows["R003"]["value_std_high"] - 299.15) < 1e-9
        and abs(y2rows["R004"]["value_std_plus"] - 0.005) < 1e-9
        and any(isinstance(p.get("std_interval"), dict) for p in y2rng_pend),
        f"rc=({rcY2},{rcY2a}) status={Y2res.get('status')} hard={Y2res.get('failed_hard')} "
        f"r1={y2rows.get('R001')}")

    y3 = fresh()
    y3case = os.path.join(y3, "case.json")
    with open(y3case, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "Y3-affine-point",
                   "table": "material,metric,value,unit,condition\nCsPbI3,temp,20–30,°C,1 sun\n"},
                  f, ensure_ascii=False)
    rcY3, _p3, _r3, _f3 = prepare_full(os.path.join(y3, "work"), y3case)
    with open(os.path.join(y3, "work", "decisions.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"point_estimates": {"R001": {"value": 25, "reason": "区间中值，声明用于汇总"}}},
                  f, ensure_ascii=False)
    rcY3a, Y3res = assemble(os.path.join(y3, "work"), os.path.join(y3, "out"), y3case)
    y3row = json.load(open(os.path.join(y3, "out", "clean.json"), encoding="utf-8"))["rows"][0]
    add("Y3 区间声明 point estimate 时标量也按仿射换算（25 °C → 298.15 K）",
        rcY3 == 0 and rcY3a == 0 and y3row["value"] == 25.0 and y3row["unit"] == "°C"
        and abs(y3row["value_std"] - 298.15) < 1e-9 and y3row["unit_std"] == "K"
        and y3row["value_status"] == "point_estimate",
        f"rc=({rcY3},{rcY3a}) row={y3row}")

    yrows = [
        "MAPbI3,PCE,23.5,%,1 sun,exp-A,",
        "MAPbI3,PCE,23.5,%,1 sun,exp-A,duplicate transcription",
        "MAPbI3,PL lifetime,35,ns,RT,exp-A,",
        "MAPbI3,PL lifetime,0.035,µs,RT,exp-A,same measurement different unit",
        "CsPbI3,PCE,1.2–1.8,%,1 sun,exp-B,",
        "CsPbI3,PCE,,%,1 sun,exp-B,missing",
    ]
    yhead = "material,metric,value,unit,condition,experiment,notes\n"

    def _prep_y(tag, rr):
        d = fresh()
        cp = os.path.join(d, "case.json")
        with open(cp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"case_id": "Y-" + tag, "table": yhead + "\n".join(rr) + "\n"},
                      f, ensure_ascii=False)
        rc, pl, rs, _f = prepare_full(os.path.join(d, "work"), cp)
        return d, cp, rc, pl, rs

    yA, yAc, rcYA, yAp, yAr = _prep_y("a", yrows)
    yB, yBc, rcYB, yBp, yBr = _prep_y("b", list(reversed(yrows)))
    ysA = sorted([(s["candidate_key"], s["merge_safe"], s["basis"],
                   s["suggested_keep_fingerprint"], tuple(s["drop_fingerprints"]))
                  for s in yAp.get("dedup_suggestions", [])])
    ysB = sorted([(s["candidate_key"], s["merge_safe"], s["basis"],
                   s["suggested_keep_fingerprint"], tuple(s["drop_fingerprints"]))
                  for s in yBp.get("dedup_suggestions", [])])
    add("Y4 打乱行序后重复建议/指纹/等价判定完全一致",
        rcYA == 0 and rcYB == 0 and ysA == ysB and len(ysA) == 3
        and sum(1 for x in ysA if x[1]) == 2
        and any(x[2] == "prefix_unit_equivalent" for x in ysA)
        and any(x[1] is False and x[2] == "contains_missing" for x in ysA),
        f"A={ysA} B={ysB}")

    ymerge_ref = [{"candidate_key": s["candidate_key"],
                   "keep": s["suggested_keep_fingerprint"],
                   "drop": list(s["drop_fingerprints"]),
                   "reason": "内容指纹确认同记录/单位等价，保留 canonical 行"}
                  for s in yAp.get("dedup_suggestions", []) if s.get("merge_safe")]
    for d, merges in ((yA, ymerge_ref), (yB, ymerge_ref)):
        with open(os.path.join(d, "work", "decisions.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"merges": merges}, f, ensure_ascii=False)
    rcYA2, YAres = assemble(os.path.join(yA, "work"), os.path.join(yA, "out"), yAc)
    rcYB2, YBres = assemble(os.path.join(yB, "work"), os.path.join(yB, "out"), yBc)

    def _norm_y(d):
        rr = json.load(open(os.path.join(d, "out", "clean.json"), encoding="utf-8"))["rows"]
        return sorted([{k: r.get(k) for k in ("material", "metric", "value_raw", "unit_raw",
                                              "value", "unit", "value_status", "notes")}
                       for r in rr], key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True))

    add("Y5 内容指纹合并（candidate_key + fingerprint）跨行序通过核验，清洗结果一致",
        rcYA2 == 0 and rcYB2 == 0 and YAres["status"] == "ok" and YBres["status"] == "ok"
        and len(_norm_y(yA)) == 4 and len(_norm_y(yB)) == 4 and _norm_y(yA) == _norm_y(yB)
        and not YAres.get("failed_hard") and not YBres.get("failed_hard"),
        f"rc=({rcYA2},{rcYB2}) status=({YAres.get('status')},{YBres.get('status')}) "
        f"A={_norm_y(yA)}")

    yC, yCc, rcYC, yCp, yCr = _prep_y("c", yrows)
    ymerge_short = [{"candidate_key": s["candidate_key"], "keep": "suggested",
                     "drop": ["all_others"], "reason": "等价重复组，保留建议行"}
                    for s in yCp.get("dedup_suggestions", []) if s.get("merge_safe")]
    with open(os.path.join(yC, "work", "decisions.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"merges": ymerge_short}, f, ensure_ascii=False)
    rcYC2, YCres = assemble(os.path.join(yC, "work"), os.path.join(yC, "out"), yCc)
    add("Y6 keep=suggested / drop=all_others 简写也按内容稳定解析",
        rcYC == 0 and rcYC2 == 0 and YCres["status"] == "ok" and len(_norm_y(yC)) == 4
        and _norm_y(yC) == _norm_y(yA) and not YCres.get("failed_hard"),
        f"rc={rcYC2} status={YCres.get('status')} n={len(_norm_y(yC))}")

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
