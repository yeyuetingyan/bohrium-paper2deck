#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Assemble result.json for a slide-deck case.

本题契约（来自同族题 ppt-6ad93034 的公开材料 `resources/example-input.json`）：

    output_contract = [case_id, status, editable_source, export_artifact,
                       content_map, compliance_checks, exceptions]

因此本脚本把上面 7 个字段**放在 result.json 的根层**（不是塞进子对象），
同时保留 paper2deck 自己的诊断字段（claims / artifacts / summary / uncertainty），
后者只是给人看的，不替代合同字段。

诚实性约定
----------
* 任何一个合同字段取不到值 → 该字段写 null 并在 `compliance_checks` 里记 `missing`，
  同时在 `exceptions` 写明原因；**绝不用同一坨数据冒充另一个字段**。
* `status`：`ok` / `partial` / `failed`，按"渲染有没有、证据有没有过、有没有缺件"实算。

用法:
  python make_result.py --case-id CASE --deck out/presentation.pptx --plan plan.json
        [--evidence out/evidence.json] [--check out/check.json] [--render out/render.json]
        [--inherit out/inherit.json] [--evidence-check out/evidence_check.json]
        [--template tpl.pptx] [--status auto|ok|partial|failed] [--out out/result.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

CONTRACT_FIELDS = ("case_id", "status", "editable_source", "export_artifact",
                   "content_map", "compliance_checks", "exceptions")


def contract_field_names(case):
    """Read the case's output contract field list. Never invents one.

    Returns (fields, source_key). Empty list means "no contract in this case".
    """
    if not isinstance(case, dict):
        return [], None
    for key in ("output_contract", "result_contract", "expected_output",
                "output_fields", "contract"):
        v = case.get(key)
        if isinstance(v, dict):
            sub = v.get("fields") if isinstance(v.get("fields"), (dict, list)) else None
            if isinstance(sub, dict):
                return [str(k) for k in sub.keys()], key
            if isinstance(sub, list):
                return [str(x) for x in sub if isinstance(x, str)], key
            if isinstance(v.get("required"), list):
                return [str(x) for x in v["required"]], key
            return [str(k) for k in v.keys()], key
        if isinstance(v, list):
            out = []
            for item in v:
                if isinstance(item, str):
                    out.append(item)
                elif isinstance(item, dict):
                    for k in ("name", "field", "key", "id"):
                        if k in item:
                            out.append(str(item[k]))
                            break
            return out, key
    return [], None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path):
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None


def rel(path, base):
    if not path:
        return None
    try:
        return os.path.relpath(path, base)
    except Exception:
        return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-id", required=True)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--evidence", default=None)
    ap.add_argument("--check", default=None)
    ap.add_argument("--render", default=None)
    ap.add_argument("--inherit", default=None, help="check_inheritance.py 的 JSON")
    ap.add_argument("--evidence-check", dest="evidence_check", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--case", default=None,
                    help="case.json；提供时按其 output_contract 的字段清单对齐 result.json 根层字段")
    ap.add_argument("--content-map", dest="content_map_path", default=None,
                    help="build_deck.py --map-out 的 content_map.json；并入逐页 before/after change_log")
    ap.add_argument("--status", default="auto",
                    choices=["auto", "ok", "partial", "failed"])
    ap.add_argument("--note", default="")
    ap.add_argument("--out", default="result.json")
    args = ap.parse_args()

    outdir = os.path.dirname(os.path.abspath(args.out)) or "."
    plan = load(args.plan) or {}
    evidence = load(args.evidence) or {}
    check = load(args.check) or {}
    render = load(args.render) or {}
    evcheck = load(args.evidence_check) or {}
    inherit = load(args.inherit) or {}
    case_obj = load(args.case) or {}
    case_fields, case_src = contract_field_names(case_obj)
    contract_fields = list(case_fields) if case_fields else list(CONTRACT_FIELDS)
    content_map_doc = load(args.content_map_path) or {}

    slides = plan.get("slides", [])
    exceptions = []

    # ---------------------------------------------------------------- change_log
    # 逐页 before/after 由 build_deck.py --map-out 写进 content_map.json.change_log；
    # 这里并入 result.json.change_log（可回退、可核对），不再只有"组装"一条。
    change_entries = [{"time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "action": "assembled result.json (contract fields on root)"}]
    build_cl = content_map_doc.get("change_log") or {}
    if build_cl:
        change_entries.append({
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "action": "deck build (%s)" % build_cl.get("mode"),
            "starting_deck": build_cl.get("starting_deck"),
            "output_pages": build_cl.get("output_pages"),
            "planned_pages": build_cl.get("planned_pages"),
            "canvas": build_cl.get("canvas"),
        })
        for pg in (build_cl.get("edited") or []):
            for ch in (pg.get("changes") or []):
                change_entries.append({
                    "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "slide": pg.get("slide"),
                    "slide_id": pg.get("slide_id"),
                    "placeholder_idx": ch.get("placeholder_idx"),
                    "name": ch.get("name"),
                    "kind": ch.get("kind"),
                    "before": ch.get("before"),
                    "after": ch.get("after"),
                    "changed": ch.get("changed"),
                    "bullets_stripped": bool(ch.get("bullets_stripped")),
                })
    if args.content_map_path and not build_cl:
        exceptions.append({"item": "content_map has no change_log",
                           "reason": "content_map.json 未包含 build_deck.py 的 change_log",
                           "impact": "逐页 before/after 修改记录缺失"})

    # ---------------------------------------------------------------- artifacts
    pdf_path = None
    if render.get("pdf") and os.path.exists(render.get("pdf")):
        pdf_path = render.get("pdf")

    def artifact(path, role, media_type):
        if path and os.path.exists(path):
            return {"role": role, "media_type": media_type, "path": rel(path, outdir),
                    "bytes": os.path.getsize(path), "sha256": sha256(path)}
        return {"role": role, "media_type": media_type, "path": path, "status": "missing"}

    deck_art = artifact(args.deck, "editable_presentation",
                        "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    pdf_art = artifact(pdf_path, "rendered_pdf", "application/pdf")
    preview_arts = [artifact(os.path.join(render.get("out", ""), p), "rendered_preview", "image/png")
                    for p in (render.get("previews") or [])]

    if deck_art.get("status") == "missing":
        exceptions.append({"item": "editable presentation missing",
                           "reason": "deck path not found: %s" % args.deck,
                           "impact": "本案例不可交付"})
    if pdf_art.get("status") == "missing":
        exceptions.append({"item": "rendered PDF not produced",
                           "reason": render.get("reason") or "no renderer / render step skipped",
                           "impact": "导出件一致性需在目标 Office 版本里另行核对"})

    # ---------------------------------------------------------------- content_map
    content_map = []
    for i, sl in enumerate(slides):
        ev = sl.get("evidence") or []
        content_map.append({
            "slide": i + 1,
            "slide_id": sl.get("id"),
            "type": sl.get("type"),
            "claim": sl.get("claim") or sl.get("title", ""),
            "sources": [{"page": e.get("page"), "kind": e.get("kind"),
                         "label": e.get("label"), "quote": e.get("quote")} for e in ev],
            "has_notes": bool(sl.get("notes")),
            "figure": (sl.get("figure") or {}).get("path"),
        })
    if not content_map:
        exceptions.append({"item": "content_map empty",
                           "reason": "plan.json 里没有 slides",
                           "impact": "页级主张与来源映射缺失"})

    # ---------------------------------------------------------------- compliance
    checks = []

    def add(name, ok, detail, severity="hard"):
        checks.append({"check": name, "status": "pass" if ok else "fail",
                       "detail": detail, "severity": severity})

    ti = (inherit.get("template_inheritance") or {})
    if inherit:
        add("template_supplied", bool(args.template), 
            "template=%s" % (os.path.basename(args.template) if args.template else None),
            "info")
        if args.template:
            # ★ 直接用新的 lineage 结论（`template_lineage_verified`），
            #   并区分三种"不是 pass"：没核（unknown）/ 证据不足（warn）/ 不匹配（fail）。
            lstate = ti.get("lineage_state")
            if lstate == "verified":
                add("layout_inheritance_verified", True,
                    "lineage_state=verified；%s" % (ti.get("lineage_reason") or ""), "hard")
            elif lstate == "insufficient_evidence":
                add("layout_inheritance_verified", False,
                    "lineage_state=insufficient_evidence —— 目标模板与内置默认模板无法区分，"
                    "**不据此声称套用**：%s" % (ti.get("lineage_reason") or ""), "soft")
            elif lstate == "not_verified":
                add("layout_inheritance_verified", False,
                    "lineage_state=not_verified —— 无任何血缘匹配：%s"
                    % (ti.get("lineage_reason") or ""), "hard")
            else:
                add("layout_inheritance_verified", False,
                    "lineage_state=%s —— 继承关系**未核**" % lstate, "hard")
            add("placeholder_filled",
                not (ti.get("slides_with_unfilled_placeholder") or []),
                "slides_with_unfilled_placeholder=%s" % ti.get("slides_with_unfilled_placeholder"),
                "soft")
    else:
        add("template_inheritance_checked", False,
            "check_inheritance.py 未运行 —— 无法证明「母版/版式继承真实发生」", "hard")

    # ★ 一对一映射：`check.json` 已经把每条判据结构化地写进 compliance_checks，
    #   这里**直接取**，不再靠 grep 错误字符串去猜（旧实现 grep "exceeds max_slides"，
    #   于是 5 页产物 vs 3 页计划这种真违规会显示 pass）。
    ck_map = {}
    for c in (check.get("compliance_checks") or []):
        if c.get("check"):
            ck_map[c["check"]] = c

    def from_check(name, fallback, detail_fallback, severity="hard"):
        c = ck_map.get(name)
        if c is None:
            add(name, fallback, detail_fallback + "（check.json 未提供该检查，按保守判定）",
                severity)
            return
        add(name, c.get("status") == "pass", str(c.get("detail")), c.get("severity", severity))

    from_check("slide_count_within_max", False,
               "product pages=%d errors=%s" % (len(slides), check.get("errors")))
    from_check("slide_count_matches_plan", False,
               "product pages=%d planned=%d" % (len(slides), len(slides)))
    # `placeholder_filled` 只在**没有** check_inheritance 时补一条（那份报告里没有）
    if not (inherit and ti.get("slides_with_unfilled_placeholder") is not None):
        from_check("placeholder_filled", False, "占位符填充未核")
    # 版面溢出：只看**真正与溢出有关**的证据，页数问题不许污染这条的名字。
    # ★ detail 必须与判据一致：旧版判 fail 却写"溢出相关错误=0"（盲验点名）。
    overflow_hits = [s for s in (check.get("per_slide") or []) if s.get("overflow")]
    ck_over = ck_map.get("no_text_overflow")
    if ck_over is not None:
        add("layout_overflow", ck_over.get("status") == "pass",
            str(ck_over.get("detail")), "hard")
    else:
        overflow_errors = [e for e in (check.get("errors") or [])
                           if "overflow" in str(e).lower()]
        add("layout_overflow", not (overflow_hits or overflow_errors),
            "溢出页=%s 溢出相关错误=%d（页数问题不计入本条）"
            % ([s.get("slide") for s in overflow_hits], len(overflow_errors)),
            "hard")
    add("speaker_notes_present",
        all(s.get("notes") for s in slides) if slides else False,
        "带讲稿的页数=%d/%d" % (sum(1 for s in slides if s.get("notes")), len(slides)),
        "soft")
    add("evidence_verified",
        (evcheck.get("status") == "pass") if evcheck else False,
        "verify_evidence status=%s checked=%s verified=%s" % (
            evcheck.get("status"), evcheck.get("evidence_checked"),
            evcheck.get("evidence_verified")) if evcheck else "verify_evidence 未运行",
        "hard")
    add("render_consistency",
        render.get("status") == "ok",
        "renderer=%s status=%s" % (render.get("renderer"), render.get("status")),
        "soft" if render.get("status") == "no_renderer" else "hard")

    hard_failed = [c["check"] for c in checks if c["severity"] == "hard" and c["status"] == "fail"]

    # ---------------------------------------------------------------- status
    # ★ 合同字段凑数（键在但值为 null / 空容器 / 缺必需子键）按硬伤算：
    #   一个 `editable_source: null` 的 result.json 交出去，等于这个字段没交。
    #   注意：`hollow` 要在这里之后才算出来（合同自检在文件末尾），
    #   所以先把判据记下，末尾再据此复核一次 status。
    if args.status == "auto":
        if deck_art.get("status") == "missing":
            status = "failed"
        elif hard_failed:
            status = "partial"
        else:
            status = "ok"
    else:
        status = args.status

    if evcheck and evcheck.get("status") and evcheck.get("status") != "pass":
        for c in (evcheck.get("checks") or [])[:10]:
            exceptions.append({"item": "evidence check: %s" % c.get("kind"),
                               "reason": c.get("detail"),
                               "impact": "该页引文需修正或删除（第 %s 页）" % c.get("slide")})
    if render.get("status") == "no_renderer":
        exceptions.append({"item": "pdf preview not produced",
                           "reason": render.get("reason"),
                           "impact": "导出件一致性未在本机核对"})
    for w in (check.get("warnings") or []):
        exceptions.append({"item": w, "impact": "建议复核版面"})
    for c in checks:
        if c["status"] == "fail":
            exceptions.append({"item": "compliance check failed: %s" % c["check"],
                               "reason": c["detail"], "impact": "见 compliance_checks"})
    if args.note:
        exceptions.append({"item": "operator note", "reason": args.note})
    if not exceptions:
        exceptions.append({"item": "none",
                           "reason": "未发现缺件、越界或未核验项",
                           "impact": "none"})

    # ---------------------------------------------------------------- result
    result = {
        # ---- 合同字段（根层，缺一不可）----
        "case_id": args.case_id,
        "status": status,
        "editable_source": deck_art if deck_art.get("status") != "missing" else None,
        "export_artifact": {
            "pdf": pdf_art if pdf_art.get("status") != "missing" else None,
            "previews": preview_arts,
            "renderer": render.get("renderer"),
            "render_status": render.get("status"),
        },
        "content_map": content_map,
        "compliance_checks": checks,
        "exceptions": exceptions,
        # ---- paper2deck 自己的诊断字段（不替代上面）----
        "schema": "paper2deck/result/v2",
        "summary": {
            "slides": len(slides),
            "slides_with_evidence": sum(1 for s in slides if s.get("evidence")),
            "slides_with_notes": sum(1 for s in slides if s.get("notes")),
            "figures_used": sum(1 for s in slides
                                if (s.get("figure") or {}).get("path")
                                and not os.path.basename(s["figure"]["path"]).startswith("tab_")),
            "check_status": check.get("status"),
            "render_status": render.get("status"),
            "evidence_check_status": evcheck.get("status"),
            "hard_failed": hard_failed,
        },
        "claims": [{"slide": c["slide"], "slide_id": c["slide_id"], "claim": c["claim"],
                    "evidence": c["sources"], "has_notes": c["has_notes"]} for c in content_map],
        "evidence_map": evidence.get("slides", {}),
        "artifacts": [deck_art, pdf_art] + preview_arts,
        "uncertainty": exceptions,
        "change_log": change_entries,
        "skill": {"name": "paper2deck", "version": "0.2.0"},
    }

    # 按 case.json 的 output_contract 对齐根层字段：没产出的字段显式写 null，
    # 由末尾的合同自检记 missing/hollow 并把 status 降级（不冒充已交付）。
    for f in contract_fields:
        if f not in result:
            result[f] = None

    # 合同字段自检。
    # ★ 旧实现把 7 个字段写死在字面量里，再判 `f in result` → `missing` **结构上恒空**，
    #   这条防呆等于没有（实测 --deck 指向不存在的文件时 editable_source 已是 null，
    #   missing 仍为 []）。现在改成三条真检查：
    #     ① 键存在
    #     ② 值不是占位（None / 空列表 / 空字典 / 只有空字符串的容器）
    #     ③ 关键字段带必需的子键（contract 里点名的那些）
    CONTRACT_REQUIRED_SUBKEYS = {
        "editable_source": ("path",),
        "export_artifact": ("pdf",),
    }
    missing, hollow = [], []

    def _hollow(v):
        if v is None:
            return True
        if isinstance(v, (list, dict, str)) and len(v) == 0:
            return True
        if isinstance(v, dict):
            return all(_hollow(x) for x in v.values()) if v else True
        return False

    for f in contract_fields:
        if f not in result:
            missing.append(f)
            continue
        v = result[f]
        if _hollow(v):
            hollow.append({"field": f, "why": "键在但值为占位（None/空容器）"})
            continue
        for sub in CONTRACT_REQUIRED_SUBKEYS.get(f, ()):
            if not isinstance(v, dict) or sub not in v or _hollow(v.get(sub)):
                hollow.append({"field": f, "why": "缺少必需子键或子键为空：%s" % sub})

    present = [f for f in contract_fields if f not in missing]
    result["summary"]["contract_fields_source"] = (
        "case.json:%s" % case_src if case_fields else "builtin_default")
    result["summary"]["contract_fields_present"] = present
    result["summary"]["contract_fields_missing"] = missing
    result["summary"]["contract_fields_hollow"] = hollow
    blob = {}
    for f in contract_fields:
        blob.setdefault(json.dumps(result.get(f), ensure_ascii=False, sort_keys=True), []).append(f)
    collisions = [v for v in blob.values() if len(v) > 1]
    if collisions:
        result["summary"]["contract_field_collisions"] = collisions

    # ★ 事后复核 status：合同字段凑数（hollow）在末尾才算出来，若此时状态还是 ok
    #   而确实存在凑数字段，必须降级 —— 否则又是一次"检查跑过了但状态没反应"。
    if status == "ok" and (missing or hollow or collisions):
        status = "partial"
        result["status"] = status
        result["summary"]["status_downgraded_because"] = {
            "contract_fields_missing": missing,
            "contract_fields_hollow": hollow,
            "contract_field_collisions": collisions,
        }
        result["exceptions"].append({
            "item": "status downgraded: contract fields incomplete",
            "reason": "missing=%s hollow=%s collisions=%d"
                      % (missing, [h["field"] for h in hollow], len(collisions)),
            "impact": "result.json 的合同字段未完整交付，不得声称 ok"})

    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print(json.dumps({"status": status, "out": args.out, "slides": len(slides),
                      "contract_fields": present, "contract_missing": missing,
                      "contract_hollow": len(hollow),
                      "hard_failed": hard_failed,
                      "collisions": len(collisions)}, ensure_ascii=False))
    return 0 if status != "failed" else 2


if __name__ == "__main__":
    sys.exit(main())
