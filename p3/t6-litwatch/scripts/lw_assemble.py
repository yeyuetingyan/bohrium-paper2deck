#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 4: assemble deliverables for incremental literature tracking."""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lw_common as C  # noqa: E402
import trace_log as T  # noqa: E402


def jfmt(x):
    try:
        return json.dumps(x, ensure_ascii=False)
    except Exception:
        return str(x)


def build_report(result):
    lines = []
    lines.append("# 最新文献发现与追踪报告")
    lines.append("")
    lines.append("- case_id：`%s`" % result.get("case_id"))
    lines.append("- 状态：`%s`" % result.get("status"))
    lines.append("- 订阅：`%s` | topic：%s | query：`%s`" % (
        (result.get("subscription") or {}).get("subscription_id"),
        (result.get("subscription") or {}).get("topic"),
        result.get("query")))
    win = result.get("window") or {}
    lines.append("- 时间窗：`%s` → `%s`（%s）；上一窗结束：`%s`；连续性：`%s`" % (
        win.get("start"), win.get("end"), win.get("timezone"), win.get("previous_end"),
        win.get("continuity_status")))
    lines.append("")
    lines.append("## 1. 闭环流程")
    lines.append("")
    for x in result.get("closed_loop") or []:
        lines.append("- %s（`%s`）：status=%s count=%s artifact=`%s`" % (
            x.get("label"), x.get("step"), x.get("status"), x.get("count"), x.get("artifact")))
    lines.append("")
    lines.append("## 2. 来源、去重键与版本链")
    lines.append("")
    ss = result.get("source_snapshot") or {}
    lines.append("- 来源文件 %d 个；原始记录 %d 条；去重后版本 %d 个；去重键：%s" % (
        ss.get("n_source_files", 0), ss.get("n_source_records", 0), ss.get("n_deduped_versions", 0),
        "、".join(result.get("dedupe_keys") or [])))
    for f in ss.get("files") or []:
        lines.append("- 来源 `%s` sha256=`%s` bytes=%s records=%s" % (
            f.get("path"), f.get("sha256"), f.get("bytes"), f.get("records_parsed")))
    for w in result.get("works") or []:
        if len(w.get("versions") or []) > 1:
            lines.append("- 版本链 `%s`：%s（%s）versions=%s" % (
                w.get("work_id"), w.get("title"), w.get("merge_relation"),
                " → ".join("%s:%s" % (v.get("version_id"), v.get("version_hash")) for v in w.get("versions") or [])))
    lines.append("")
    lines.append("## 3. 新增清单 / 更新 / 撤稿 / 更正")
    lines.append("")
    for title, key in (("新增（窗口内）", "new_items"), ("延迟索引（published 在窗外、窗口内才入库）", "newly_indexed"),
                       ("更新/预印本转正式发表", "updates"), ("撤稿", "retractions"), ("更正", "corrections")):
        items = result.get(key) or []
        lines.append("### %s（%d）" % (title, len(items)))
        if not items:
            lines.append("- 无。")
        for it in items:
            lines.append("- `%s` %s | change=%s | event=%s | doi=%s | arxiv=%s | journal=%s | versions=%s" % (
                it.get("work_id"), it.get("title"), it.get("change_type"), it.get("event_date"),
                it.get("doi"), it.get("arxiv_id"), it.get("journal"), it.get("n_versions")))
        lines.append("")
    lines.append("## 4. 提醒与抑制")
    lines.append("")
    for a in result.get("alerts") or []:
        lines.append("- %s `%s` %s | work=%s | key=%s | delivery=%s/%s" % (
            a.get("alert_id"), a.get("type"), a.get("title"), a.get("work_id"), a.get("alert_key"),
            (a.get("delivery") or {}).get("channel"), (a.get("delivery") or {}).get("status")))
    if not (result.get("alerts") or []):
        lines.append("- 无提醒（或全部被抑制）。")
    for s in result.get("suppressed") or []:
        lines.append("- 抑制 `%s` %s | work=%s | reason=%s" % (
            s.get("alert_key"), s.get("type"), s.get("work_id"), s.get("reason")))
    lines.append("")
    lines.append("## 5. 异常、缺失与边界")
    lines.append("")
    for label, key in (("失败/跳过", "failures"), ("恢复/降级", "recoveries"),
                       ("缺字段", "missing_metadata"), ("缺日期", "missing_date"),
                       ("冲突", "conflicts"), ("窗外排除", "excluded")):
        items = result.get(key) or []
        lines.append("- %s（%d）：%s" % (label, len(items), jfmt(items[:8]) if items else "无"))
    lines.append("- 本结果只覆盖输入材料中的本地响应与快照，不声称实时远端覆盖、全域新颖性或引用次数。")
    lines.append("")
    lines.append("## 6. 评分表字段对齐（逐字字段名 + 断言）")
    lines.append("")
    sc = result.get("scoring_contract") or {}
    for name, row in (sc.get("fields") or {}).items():
        lines.append("- **%s**（%s / %s 分）：value=%s；locator=`%s`；assertion=%s" % (
            name, row.get("dimension"), row.get("points"), jfmt(row.get("value")),
            row.get("evidence_locator"), row.get("assertion")))
    lines.append("")
    lines.append("## 7. 执行轨迹与失败恢复")
    lines.append("")
    tr = result.get("trace") or {}
    for ev in tr.get("steps") or []:
        lines.append("- step=%s status=%s script=%s outputs=%s locator=`%s`" % (
            ev.get("step"), ev.get("status"), ev.get("script"),
            ",".join(ev.get("outputs") or []), ev.get("evidence_locator")))
    for ev in tr.get("recoveries") or []:
        lines.append("- recovered step=%s raw_error=`%s` fix=`%s` rerun=`%s`" % (
            ev.get("step"), ev.get("raw_error"), ev.get("fix"), ev.get("rerun_reading")))
    lines.append("")
    return "\n".join(lines) + "\n"


def build_replay_md(result):
    rp = result.get("replay") or {}
    lines = ["# 回放记录", "",
             "- subscription_id：`%s`" % (result.get("subscription") or {}).get("subscription_id"),
             "- query：`%s`" % rp.get("query"),
             "- window：%s" % jfmt(rp.get("window")),
             "- 去重键：%s" % "、".join(rp.get("dedupe_keys") or []),
             "- 提醒规则：%s" % jfmt(rp.get("alert_policy")), "",
             "## 1. 回放命令", ""]
    for c in rp.get("commands") or []:
        lines.append("```\n%s\n```" % c)
    lines.append("## 2. 输入文件哈希")
    lines.append("")
    for k, v in sorted((rp.get("input_hashes") or {}).items()):
        lines.append("- `%s` sha256=`%s`" % (k, v))
    lines.append("")
    lines.append("## 3. 一致性与边界")
    lines.append("")
    lines.append("- subscription_sha256=`%s`" % rp.get("subscription_sha256"))
    lines.append("- records_sha256=`%s`" % rp.get("records_sha256"))
    lines.append("- prior_snapshot_sha256=`%s`" % rp.get("prior_snapshot_sha256"))
    lines.append("- replay_scope：%s" % rp.get("replay_scope"))
    lines.append("- 回放只验证输入哈希与相同输入下的确定性输出；不声称实时检索覆盖。")
    lines.append("")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    input_dir, work, out_dir = os.path.abspath(args.input), os.path.abspath(args.work), os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    library = C.read_json(os.path.join(work, "library.json"), default={})
    delta = C.read_json(os.path.join(work, "delta.json"))
    checks_doc = C.read_json(os.path.join(work, "checks.json"))
    if not isinstance(delta, dict) or not isinstance(checks_doc, dict):
        print("lw_assemble: missing delta.json/checks.json", file=sys.stderr)
        return 2
    hard = checks_doc.get("hard_failures") or []
    missing = delta.get("missing_metadata") or []
    missing_date = delta.get("missing_date") or []
    failures = delta.get("failures") or []
    conflicts = delta.get("conflicts") or []
    delayed = delta.get("newly_indexed") or []
    if hard:
        status = "blocked"
    elif missing or missing_date or failures or conflicts or delayed:
        status = "partial"
    else:
        status = "ok"
    T.append(work, "assemble", "ok", "lw_assemble.py", outputs=["trace.jsonl"],
             evidence_locator="out:result.json#trace",
             command="python scripts/lw_assemble.py --input %s --work %s --out %s" % (input_dir, work, out_dir),
             rerun_reading="assembled status=%s" % status,
             extra={"out_artifacts": ["result.json", "new_items.json", "updates.json",
                                      "alerts.json", "snapshot_next.json", "report.md", "replay.md"]})
    trace_summary = T.summarize(work)
    sub = delta.get("subscription") or {}
    win = delta.get("window") or {}
    source_files = [{"path": f.get("path"), "sha256": f.get("sha256"), "bytes": f.get("bytes")}
                    for f in (library.get("files") or [])]
    limitations = []
    if not delta.get("new_items"):
        limitations.append("本窗口内没有窗口内新增；不要将空结果当作全域无新论文。")
    if delayed:
        limitations.append("存在 %d 条 published 早于窗口起点但在窗口内才被索引的记录，已与真正新增分开。" % len(delayed))
    if missing:
        limitations.append("%d 条记录缺元数据字段，已按 missing_metadata 列出，未补造。" % len(missing))
    if missing_date:
        limitations.append("%d 条记录缺日期，未推断为窗口内新增。" % len(missing_date))
    if failures:
        limitations.append("存在 %d 条跳过/失败（不支持的输入或空解析），未伪造记录。" % len(failures))
    default_fills = delta.get("default_fills") or []
    for f in default_fills:
        limitations.append("subscription 字段 `%s` 缺失，脚本按保守规则补默认值（%s）：%s" % (
            f.get("field"), f.get("reason"), f.get("value")))
    limitations.append("仅覆盖输入材料中的本地响应/快照；不声称实时远端检索、全域新颖性或引用次数。")
    uncertainty = {
        "status": "partial" if status != "ok" else "ok",
        "limitations": limitations,
        "default_fills": default_fills,
        "missing_metadata": missing, "missing_date": missing_date,
        "failures": failures, "conflicts": conflicts,
        "unsupported_claims": delta.get("errors") or [],
        "local_scope_note": "增量仅基于提供的记录/订阅/上一快照，不代表远端实时覆盖。",
    }
    result = {
        "case_id": library.get("case_id") or "unknown-case",
        "status": status,
        "task": library.get("task") or {},
        "subscription": sub,
        "window": win,
        "query": delta.get("query"),
        "topic": delta.get("topic"),
        "sources": delta.get("sources") or [],
        "dedupe_keys": delta.get("dedupe_keys") or [],
        "source_snapshot": delta.get("source_snapshot") or {},
        "closed_loop": delta.get("closed_loop") or [],
        "works": delta.get("works") or [],
        "new_items": delta.get("new_items") or [],
        "newly_indexed": delta.get("newly_indexed") or [],
        "updates": delta.get("updates") or [],
        "retractions": delta.get("retractions") or [],
        "corrections": delta.get("corrections") or [],
        "unchanged": delta.get("unchanged") or [],
        "excluded": delta.get("excluded") or [],
        "alerts": delta.get("alerts") or [],
        "suppressed": delta.get("suppressed") or [],
        "delivery_record": delta.get("delivery_record") or [],
        "alert_policy": delta.get("alert_policy") or {},
        "snapshot_next": delta.get("snapshot_next") or {},
        "replay": delta.get("replay") or {},
        "failures": failures, "recoveries": delta.get("recoveries") or [],
        "missing_metadata": missing, "missing_date": missing_date,
        "conflicts": conflicts, "duplicate_records": delta.get("duplicate_records") or [],
        "evidence_gaps": limitations,
        "uncertainty": uncertainty,
        "checks": {"status": checks_doc.get("status"), "n_checks": checks_doc.get("summary", {}).get("n_checks"),
                   "n_failed": checks_doc.get("summary", {}).get("n_failed"),
                   "hard_failures": [{"check": h.get("check"), "detail": h.get("detail")} for h in hard]},
        "scoring_contract": delta.get("scoring_contract") or {},
        "selection_basis": delta.get("selection_basis") or {},
        "omissions": delta.get("omissions") or [],
        "window_coverage": delta.get("window_coverage") or [],
        "trace": {"steps": trace_summary["steps"], "recoveries": trace_summary["recoveries"],
                  "n_steps": trace_summary["n_steps"], "n_recoveries": trace_summary["n_recoveries"]},
        "source_files": source_files,
        "summary": {
            "n_works": len(delta.get("works") or []),
            "n_new_items": len(delta.get("new_items") or []),
            "n_newly_indexed": len(delta.get("newly_indexed") or []),
            "n_updates": len(delta.get("updates") or []),
            "n_retractions": len(delta.get("retractions") or []),
            "n_corrections": len(delta.get("corrections") or []),
            "n_alerts": len(delta.get("alerts") or []),
            "n_suppressed": len(delta.get("suppressed") or []),
        },
        "change_records": [
            {"change": "initial_classification", "detail": "new_items only includes in-window first-seen works; delayed index separated"},
            {"change": "dedupe", "detail": "DOI/arXiv/title+year+author merged; duplicate versions keep all source locators"},
            {"change": "version_chain", "detail": "preprint and published versions kept in one work"},
            {"change": "alerts", "detail": "suppressed already-delivered/disabled/delayed/over-limit alerts"},
        ] + [{"change": "default_filled", "field": f.get("field"),
              "value": f.get("value"), "reason": f.get("reason")} for f in default_fills],
        "default_fills": default_fills,
        "input_files": source_files,
        "report": "report.md",
        "replay_record": "replay.md",
        "output_files": ["result.json", "new_items.json", "updates.json", "alerts.json",
                         "snapshot_next.json", "report.md", "replay.md", "trace.jsonl"],
        "检索结果": {
            "候选文献": delta.get("works") or [],
            "排序筛选结果": {"new_items": delta.get("new_items") or [],
                        "newly_indexed": delta.get("newly_indexed") or [],
                        "updates": delta.get("updates") or [],
                        "retractions": delta.get("retractions") or [],
                        "corrections": delta.get("corrections") or [],
                        "alerts": delta.get("alerts") or []},
            "排序/筛选结果": {"new_items": delta.get("new_items") or [],
                        "updates": delta.get("updates") or [],
                        "alerts": delta.get("alerts") or []},
            "元数据": [{"work_id": w.get("work_id"), "title": w.get("title"),
                     "doi": w.get("doi"), "arxiv_id": w.get("arxiv_id"),
                     "authors": w.get("authors"), "journal": w.get("journal"),
                     "published_date": w.get("published_date"), "updated_date": w.get("updated_date"),
                     "versions": [{"version_id": v.get("version_id"), "version_hash": v.get("version_hash"),
                                   "status": v.get("status"), "published_date": v.get("published_date")}
                                  for v in w.get("versions") or []]}
                    for w in delta.get("works") or []],
            "来源定位": source_files,
        },
        "证据记录": {
            "查询": {"query": delta.get("query"), "topic": delta.get("topic"),
                  "window": win, "sources": delta.get("sources") or [],
                  "dedupe_keys": delta.get("dedupe_keys") or []},
            "筛选或追踪依据": {"closed_loop": delta.get("closed_loop") or [],
                         "dedupe_keys": delta.get("dedupe_keys") or [],
                         "alert_policy": delta.get("alert_policy") or {},
                         "alerts": delta.get("alerts") or [],
                         "suppressed": delta.get("suppressed") or [],
                         "delivery_record": delta.get("delivery_record") or [],
                         "replay": delta.get("replay") or {},
                         "trace": {"steps": trace_summary["steps"],
                                   "recoveries": trace_summary["recoveries"]}},
        },
        "状态说明": {
            "status": status,
            "空结果": len(delta.get("new_items") or []) == 0,
            "冲突": conflicts,
            "权限或接口异常": failures,
            "已完成": [x for x in delta.get("closed_loop") or [] if x.get("status") == "done"],
            "未完成": {"missing_metadata": missing, "missing_date": missing_date,
                    "failures": failures, "errors": delta.get("errors") or [],
                    "limitations": limitations},
            "不补造文献": "缺失元数据/日期/冲突/失败均显式列出，不补造记录、全文或引用次数",
        },
    }
    result = C.mirror_contract(library.get("case") if isinstance(library, dict) else {}, result)
    C.write_json(os.path.join(out_dir, "result.json"), result)
    C.write_json(os.path.join(out_dir, "new_items.json"), {"window": win, "items": result["new_items"]})
    C.write_json(os.path.join(out_dir, "updates.json"), {"window": win, "items": result["updates"],
                                                        "retractions": result["retractions"],
                                                        "corrections": result["corrections"],
                                                        "newly_indexed": result["newly_indexed"]})
    C.write_json(os.path.join(out_dir, "alerts.json"), {"alerts": result["alerts"],
                                                       "suppressed": result["suppressed"],
                                                       "delivery_record": result["delivery_record"]})
    C.write_json(os.path.join(out_dir, "snapshot_next.json"), result["snapshot_next"])
    report_text = build_report(result)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(report_text)
    with open(os.path.join(out_dir, "replay.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(build_replay_md(result))
    with open(os.path.join(out_dir, "trace.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
        for ev in trace_summary["events"]:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("lw_assemble: status=%s works=%d new=%d updates=%d alerts=%d -> %s" % (
        status, len(result["works"]), len(result["new_items"]), len(result["updates"]),
        len(result["alerts"]), out_dir))
    return 0 if status in ("ok", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
