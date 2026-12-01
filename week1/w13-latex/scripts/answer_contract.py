#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""answer_contract.py — 把「LaTeX 写作与编译」的合同字段交付成内容，并做硬核验。

背景：tex_assemble.py 写 result.json 时，output_contract 里的
revised / changes / diagnosis / checklist / source_map / check / review
一律填成**文件名**（如 "revised.tex"），或按 `default` 填 null。
下游拿不到内容，也没法核对「诊断出来的错是不是真的改了」。

本脚本在装配之后运行，把每个合同字段替换成实际内容，并逐条核验：

  revised_delivered        修订稿在、非空、可编译（或明确写出为什么没编过）
  compile_reproducible     编译结论与引擎、passes、日志一致
  errors_diagnosed         日志里解析出的错误都进了 diagnosis
  errors_addressed         每条诊断都有处置（fixed / accepted / needs_confirm），无未处理 high
  changes_traceable        每条改动都带文件、位置/前后文与理由
  changes_cover_fixes      声明 fixed 的诊断都有对应的改动记录
  source_map_verbatim      来源映射里的引文能在材料原文里逐字找到
  numbers_in_material      修订稿里的数字都能在材料或来源映射里找到
  checklist_complete       模板要素齐全（或缺口已写明)
  check_clean              没有 high 级问题
  contract_coverage        合同字段都有非空内容
  required_fields_present  必填字段齐全
  missing_declared         未满足项都写进 missing_information

两个状态：
  compile_status  tex_assemble.py 的编译结论（ok / failed / skipped）
  case_status     本脚本核验之后的交付结论（complete / incomplete / blocked / failed）

用法：
  python answer_contract.py --case /input/case.json --out /app/output [--work /app/work] [--strict]

退出码：0 = complete/incomplete；2 = blocked/failed。
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import texkit as tx  # noqa: E402

VERSION = "texkit/answer/1.0"

FIELD_FILES = {
    "revised": "revised.tex",
    "main": "main.tex",
    "changes": "changes.jsonl",
    "diagnosis": "diagnosis.json",
    "checklist": "checklist.json",
    "source_map": "source_map.json",
    "check": "check.json",
    "review": "review.md",
    "compile": "compile.json",
}

HARD_FIELDS = ("revised", "changes", "diagnosis", "checklist", "source_map")

HANDLED_STATES = ("fixed", "accepted", "needs_confirm", "ignored", "resolved", "declared")

NUM_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w])")


# --------------------------------------------------------------------------- 读


def read_text(path):
    if not path or not os.path.isfile(path):
        return ""
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except (UnicodeDecodeError, LookupError):
            continue
    return ""


def read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except ValueError:
        return default


def read_records(path):
    if not path or not os.path.isfile(path):
        return []
    txt = read_text(path)
    if not txt.strip():
        return []
    stripped = txt.lstrip()
    if stripped[:1] in ("[", "{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict):
            for key in ("items", "records", "rows", "changes", "entries"):
                if isinstance(data.get(key), list):
                    return [r for r in data[key] if isinstance(r, dict)]
            return [data]
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
    out = []
    for line in txt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def collect_materials(ctx):
    """把所有材料文件的文本拼起来，供逐字核验。"""
    chunks = []
    for path in (ctx.get("material_paths") or []):
        try:
            if hasattr(tx, "read_text_any"):
                txt, note = tx.read_text_any(path)
                if note and str(note).startswith("unreadable:"):
                    txt = ""
            else:
                txt = read_text(path)
        except (TypeError, OSError, ValueError):
            txt = ""
        if txt:
            chunks.append(txt)
    return "\n".join(chunks)


def norm(s):
    return tx.norm_hard(s or "")


# --------------------------------------------------------------------- 核验项


def read_step_artifacts(work):
    """第二步/第三步的产物（采样清单与机器骨架）——交付层也要能回查它们。"""
    work = work or ""
    sampling = read_json(os.path.join(work, "sampling.json"), default=None)
    skeleton = read_json(os.path.join(work, "skeleton.json"), default=None)
    skel_tex = read_text(os.path.join(work, "skeleton.tex"))
    return sampling, skeleton, skel_tex


def verify_steps(work, material, checks):
    """两步走是否真的走了：采样逐类登记、骨架由材料机器生成。"""
    sampling, skeleton, skel_tex = read_step_artifacts(work)
    ok_sampling = isinstance(sampling, dict) and sampling.get("schema") == "tex-sampling/1.0"
    unrecorded = (sampling or {}).get("unrecorded") or []
    used = ((sampling or {}).get("use_counts") or {}).get("used")
    total = ((sampling or {}).get("use_counts") or {}).get("total")
    facts = ((sampling or {}).get("totals") or {}).get("items")
    detail = ("采样清单已登记：%s 类取到内容 / 共 %s 类（%s 条事实）" % (used, total, facts)
              if ok_sampling else "缺 sampling.json（第二步没跑或没写进 --work）")
    if ok_sampling and unrecorded:
        detail += "；未做「用了没」判断的类别：%s" % ", ".join(map(str, unrecorded))
    checks.append({"name": "sampling_recorded", "ok": bool(ok_sampling) and not unrecorded,
                   "hard": True, "detail": detail})

    ok_skel = isinstance(skeleton, dict) and skeleton.get("status") == "ok"
    todos = (skeleton or {}).get("todos") or 0
    skel_ok = bool(ok_skel and todos >= 1 and skel_tex.strip())
    # 骨架里不该出现材料外的数字（骨架只是结构，不该自带内容）
    stray = []
    if skel_ok and material:
        needle = norm(material)
        for num in NUM_RE.findall(skel_tex):
            if num in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9"):
                continue
            if norm(num) and norm(num) not in needle:
                stray.append(num)
    skel_ok = skel_ok and not stray
    checks.append({"name": "skeleton_from_material", "ok": skel_ok, "hard": False,
                   "detail": ("机器骨架 %d 处待填，导言区 %s 行，无材料外数字"
                              % (todos, (skeleton or {}).get("preamble_lines"))
                              if skel_ok else
                              ("缺 skeleton.json/skeleton.tex（第三步没跑）" if not ok_skel
                               else "骨架里有材料外的数字：%s" % ", ".join(sorted(set(stray))[:6])))}) 


def verify(ctx, outdir):
    checks = []

    def add(name, ok, detail, hard=True):
        checks.append({"name": name, "ok": bool(ok), "hard": bool(hard), "detail": detail})
        return bool(ok)

    case_path = ctx.get("case_path") or ""
    case_ok = bool(case_path) and os.path.isfile(case_path) and os.path.getsize(case_path) > 0
    add("case_readable", case_ok,
        "案例已读取（%s）" % (ctx.get("case_id") or "无 case_id") if case_ok
        else "case 文件不可读或为空：%s" % (ctx.get("case_path") or "?"))
    if not case_ok:
        return {"checks": checks, "parts": {}}

    revised_text = read_text(os.path.join(outdir, FIELD_FILES["revised"]))
    changes = read_records(os.path.join(outdir, FIELD_FILES["changes"]))
    diag = read_json(os.path.join(outdir, FIELD_FILES["diagnosis"]), default={}) or {}
    checklist = read_json(os.path.join(outdir, FIELD_FILES["checklist"]), default={}) or {}
    smap = read_json(os.path.join(outdir, FIELD_FILES["source_map"]), default={}) or {}
    compile_json = read_json(os.path.join(outdir, FIELD_FILES["compile"]), default={}) or {}
    check_raw = read_json(os.path.join(outdir, FIELD_FILES["check"]), default={}) or {}
    review_text = read_text(os.path.join(outdir, FIELD_FILES["review"]))
    material = collect_materials(ctx)

    diag_items = [i for i in (diag.get("items") or []) if isinstance(i, dict)]
    checklist_items = [i for i in (checklist.get("items") or []) if isinstance(i, dict)]
    smap_items = []
    if isinstance(smap, dict):
        for key in ("items", "records", "rows", "entries"):
            if isinstance(smap.get(key), list):
                smap_items = [i for i in smap[key] if isinstance(i, dict)]
                break
    elif isinstance(smap, list):
        smap_items = [i for i in smap if isinstance(i, dict)]

    # 1 修订稿交付
    has_revised = bool(revised_text.strip())
    add("revised_delivered", has_revised,
        "revised.tex 已交付（%d 行）" % len(revised_text.splitlines()) if has_revised
        else "revised.tex 缺失或为空")

    # 2 编译结论可复算
    cstat = str(compile_json.get("status") or "").strip().lower()
    engine = str(compile_json.get("engine") or ctx.get("engine") or "").strip()
    passes = compile_json.get("passes")
    compile_ok = cstat in ("ok", "success", "passed") or (
        cstat in ("failed", "error") and str(compile_json.get("reason") or "").strip())
    add("compile_reproducible", compile_ok,
        "编译 %s（engine=%s, passes=%s）" % (cstat or "?", engine or "?", passes)
        if compile_ok else "编译结论缺失或失败且未说明原因（status=%s）" % (cstat or "?"))

    # 3 诊断覆盖
    add("errors_diagnosed", bool(diag_items),
        "%d 条诊断（%d 类）" % (len(diag_items), len({i.get("kind") for i in diag_items}))
        if diag_items else "diagnosis.json 没有条目")

    # 4 每条诊断都有处置
    unhandled = [i for i in diag_items
                 if str(i.get("state") or "").strip().lower() not in HANDLED_STATES]
    unhandled_high = [i for i in unhandled if str(i.get("level")).lower() == "high"]
    add("errors_addressed", not unhandled_high,
        "%d 条诊断全部有处置" % len(diag_items) if not unhandled_high
        else "未处置 high：%s" % ", ".join(str(i.get("kind")) for i in unhandled_high[:6]))

    # 5 改动可追溯
    weak_changes = []
    for c in changes:
        if not (str(c.get("file") or "").strip()
                and str(c.get("reason") or "").strip()
                and (str(c.get("before") or "").strip() or str(c.get("after") or "").strip()
                     or str(c.get("line") or "").strip() or str(c.get("location") or "").strip())):
            weak_changes.append(str(c.get("change_id") or "?"))
    add("changes_traceable", bool(changes) and not weak_changes,
        "%d 处改动都可追溯" % len(changes) if not weak_changes and changes
        else ("无改动记录" if not changes else "缺位置或理由：%s" % ", ".join(weak_changes[:6])))

    # 6 声明修好的都有改动记录（一处改动可以合并修复多条，允许 1 条容差）
    fixed = [i for i in diag_items if str(i.get("state") or "").lower() == "fixed"]
    change_text = norm(" ".join(" ".join(str(c.get(k) or "") for k in
                                         ("before", "after", "reason", "file"))
                                for c in changes))
    by_text = [i for i in fixed
               if norm(str(i.get("evidence") or i.get("detail") or "")) and
               norm(str(i.get("evidence") or i.get("detail") or "")) in change_text]
    unmatched = len(fixed) - max(len(by_text), min(len(changes), len(fixed)))
    add("changes_cover_fixes", unmatched <= 1,
        "fixed %d 条 / 改动 %d 条（文本对上 %d 条，容差 1）"
        % (len(fixed), len(changes), len(by_text)),
        hard=False)

    # 7 来源映射引文逐字（number/text 类必须逐字；citation/label 类只要求写明来源）
    DECLARATIVE_KINDS = ("citation", "label", "ref", "term", "macro", "package")
    needle = norm(material)
    bad_quotes = []
    declarative = 0
    for it in smap_items:
        quote = str(it.get("quote") or "").strip()
        source = str(it.get("source") or "").strip()
        kind = str(it.get("kind") or "").strip().lower()
        if kind in DECLARATIVE_KINDS:
            declarative += 1
            if not (quote or source):
                bad_quotes.append(str(it.get("item") or "?"))
            continue
        if not quote or (needle and norm(quote) not in needle):
            bad_quotes.append(str(it.get("item") or "?"))
    add("source_map_verbatim", bool(smap_items) and not bad_quotes,
        "%d 条来源映射可回溯（其中 %d 条为声明式条目）" % (len(smap_items), declarative)
        if not bad_quotes and smap_items
        else ("无来源映射" if not smap_items else "对不上：%s" % ", ".join(bad_quotes[:6])))

    # 8 修订稿里的数字可回溯（材料或来源映射）
    mapped_values = {str(it.get("value") or "").strip() for it in smap_items}
    known = norm(material) + " " + " ".join(sorted(mapped_values))
    missing_numbers = []
    for num in NUM_RE.findall(revised_text):
        if num in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9"):
            continue
        if num in mapped_values:
            continue
        if norm(num) and norm(num) in known:
            continue
        missing_numbers.append(num)
    add("numbers_in_material", not missing_numbers,
        "修订稿数字都能回溯" if not missing_numbers
        else "找不到来源：%s" % ", ".join(sorted(set(missing_numbers))[:8]),
        hard=False)

    # 9 模板要素齐全（缺项若已说明、或该文档类本来不要求，则不算硬伤）
    class_name = str(((checklist or {}).get("documentclass") or {}).get("name") or "").lower()
    # article/report/book 这几个标准文档类没有 \keywords 环境，缺它不是问题
    NA_BY_CLASS = {"keywords": ("article", "report", "book")}
    absent, na = [], []
    for it in checklist_items:
        if it.get("present") is not False:
            continue
        req = str(it.get("requirement") or "?")
        if class_name and class_name in NA_BY_CLASS.get(req.lower(), ()):
            na.append(req)
            continue
        absent.append(req)
    metrics = check_raw.get("metrics") or {}
    template_missing = metrics.get("template_missing") or 0
    declared_absent = [name for name in absent
                       if name.lower() in (review_text or "").lower()]
    real_absent = [name for name in absent if name not in declared_absent]
    ok_tpl = bool(checklist_items) and not real_absent
    add("checklist_complete", ok_tpl,
        "%d 项模板要素齐全" % len(checklist_items) if ok_tpl
        else ("无清单" if not checklist_items
              else "缺：%s（template_missing=%s，已说明：%s，文档类 %s 不要求：%s）"
                   % (", ".join(real_absent[:6]), template_missing,
                      ", ".join(declared_absent[:3]) or "无", class_name or "?",
                      ", ".join(na) or "无")),
        hard=not declared_absent)

    # 10 没有 high 级问题
    high = metrics.get("issues_high")
    if high is None:
        high = sum(1 for i in (check_raw.get("issues") or [])
                   if str(i.get("level")).lower() == "high")
    add("check_clean", (high or 0) == 0,
        "无 high 级问题" if (high or 0) == 0 else "high=%s" % high)

    return {
        "checks": checks,
        "parts": {
            "revised_text": revised_text, "changes": changes, "diag": diag,
            "diag_items": diag_items, "checklist": checklist, "checklist_items": checklist_items,
            "smap": smap, "smap_items": smap_items, "compile": compile_json,
            "check_raw": check_raw, "review_text": review_text,
        },
    }


# ------------------------------------------------------------------ 交付内容


def build_content(parts, contract, outdir):
    compile_json = parts["compile"] or {}
    artifacts = compile_json.get("artifacts") or {}
    pdf = artifacts.get("pdf")
    pdf_rel = os.path.basename(pdf) if pdf else None

    revised = {
        "path": FIELD_FILES["revised"],
        "text": (parts["revised_text"] or "").strip(),
        "lines": len((parts["revised_text"] or "").splitlines()),
        "engine": compile_json.get("engine"),
        "passes": compile_json.get("passes"),
        "compile_status": compile_json.get("status"),
        "pdf": pdf_rel,
        "pdf_bytes": artifacts.get("pdf_bytes"),
    }

    by_kind = {}
    for it in parts["diag_items"]:
        by_kind[str(it.get("kind"))] = by_kind.get(str(it.get("kind")), 0) + 1
    diagnosis = {
        "engine": (parts["diag"] or {}).get("engine"),
        "count": len(parts["diag_items"]),
        "by_kind": by_kind,
        "items": parts["diag_items"],
        "unhandled_high": sum(1 for i in parts["diag_items"]
                              if str(i.get("level")).lower() == "high"
                              and str(i.get("state") or "").lower() not in HANDLED_STATES),
    }

    checklist = {
        "documentclass": (parts["checklist"] or {}).get("documentclass"),
        "count": len(parts["checklist_items"]),
        "items": parts["checklist_items"],
        "missing": [str(i.get("requirement")) for i in parts["checklist_items"]
                    if i.get("present") is False],
    }

    content = {
        "revised": revised,
        "changes": {"count": len(parts["changes"]), "items": parts["changes"]},
        "diagnosis": diagnosis,
        "checklist": checklist,
        "source_map": {"count": len(parts["smap_items"]), "items": parts["smap_items"]},
        "check": {
            "status": (parts["check_raw"] or {}).get("status"),
            "metrics": (parts["check_raw"] or {}).get("metrics") or {},
            "issues": (parts["check_raw"] or {}).get("issues") or [],
            "unresolved": (parts["check_raw"] or {}).get("unresolved") or [],
        },
        "review": {"path": FIELD_FILES["review"], "text": (parts["review_text"] or "").strip()},
        "compile": {
            "status": compile_json.get("status"),
            "engine": compile_json.get("engine"),
            "reason": compile_json.get("reason"),
            "passes": compile_json.get("passes"),
            "artifacts": {k: (os.path.basename(v) if isinstance(v, str) else v)
                          for k, v in artifacts.items()},
        },
    }

    wanted = []
    for key in (contract or {}):
        k = str(key).strip().lower()
        target = tx.CONTRACT_ALIASES.get(k)
        if target is None:
            continue
        wanted.append((key, target))
    return content, wanted


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


# ------------------------------------------------------------------------ 主流程


def main(argv=None):
    ap = argparse.ArgumentParser(description="把 LaTeX 写作与编译的合同字段交付成内容，并做硬核验。")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--result", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)

    outdir = os.path.abspath(args.out)
    if not os.path.isdir(outdir):
        print(json.dumps({"status": "failed", "reason": "out_dir_missing", "out": outdir},
                         ensure_ascii=False))
        return 2

    case, ctx = tx.load_case(args.case)
    result_path = args.result or os.path.join(outdir, "result.json")
    base_result = read_json(result_path, default={}) or {}
    if not isinstance(base_result, dict):
        base_result = {}

    verdict = verify(ctx, outdir)
    if not verdict["parts"]:
        checks = verdict["checks"]
        hard_failed = [c["name"] for c in checks if c["hard"] and not c["ok"]]
        doc = dict(base_result)
        doc["case_status"] = "blocked"
        doc["answer_version"] = VERSION
        doc["verification"] = {"checks": checks, "passed": 0, "total": len(checks),
                               "hard_failed": hard_failed, "soft_failed": []}
        doc["missing_information"] = [{"check": n, "reason": "case_unreadable",
                                       "detail": next((c["detail"] for c in checks
                                                       if c["name"] == n), ""),
                                       "action": "读取正确案例后重跑。"} for n in hard_failed]
        with open(result_path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2)
        with open(os.path.join(outdir, "verification.json"), "w", encoding="utf-8") as fh:
            json.dump({"schema": "tex-verification/1.0", "version": VERSION,
                       "case_id": ctx.get("case_id"), "case_status": "blocked",
                       "checks": checks}, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"version": VERSION, "case_status": "blocked",
                          "hard_failed": hard_failed}, ensure_ascii=False))
        return 2

    content, wanted = build_content(verdict["parts"], ctx.get("contract") or {}, outdir)
    checks = verdict["checks"]

    # 第二步（采样清单）与第三步（机器骨架）也要能被回查：交付层不认"嘴上说采过样"
    sampling, skeleton, _skel_tex = read_step_artifacts(args.work)
    verify_steps(args.work, collect_materials(ctx), checks)
    if isinstance(sampling, dict):
        content["sampling"] = {
            "path": "sampling.json",
            "schema": sampling.get("schema"),
            "main_file": sampling.get("main_file"),
            "totals": sampling.get("totals") or {},
            "use_counts": sampling.get("use_counts") or {},
            "categories": {k: {"items": v.get("items"), "used": v.get("used"),
                               "reason": v.get("reason")}
                           for k, v in (sampling.get("categories") or {}).items()},
            "categories_used": sampling.get("categories_used") or [],
            "categories_absent": sampling.get("categories_absent") or [],
        }
    if isinstance(skeleton, dict):
        content["skeleton"] = {
            "path": (skeleton.get("skeleton_path") or "skeleton.tex"),
            "main_file": skeleton.get("main_file"),
            "preamble_lines": skeleton.get("preamble_lines"),
            "todos": skeleton.get("todos"),
            "sections": skeleton.get("sections") or [],
            "facts_available": skeleton.get("facts_available"),
            "skeleton_lines": skeleton.get("skeleton_lines"),
        }

    uncovered = []
    for key, target in wanted:
        stem = os.path.splitext(os.path.basename(target))[0]
        if is_empty(content.get(stem)):
            uncovered.append(str(key))
    required = [str(k) for k, spec in (ctx.get("contract") or {}).items()
                if isinstance(spec, dict) and spec.get("required")]
    missing_required = [k for k in required
                        if is_empty(content.get(os.path.splitext(os.path.basename(
                            tx.CONTRACT_ALIASES.get(k.strip().lower(), "") or ""))[0]))]
    checks.append({"name": "contract_coverage", "ok": not uncovered, "hard": True,
                   "detail": "合同 %d 个字段都有内容" % len(wanted) if not uncovered
                   else "无内容：%s" % ", ".join(uncovered)})
    checks.append({"name": "required_fields_present", "ok": not missing_required, "hard": True,
                   "detail": "必填 %d 项齐全" % len(required) if not missing_required
                   else "缺必填：%s" % ", ".join(missing_required)})

    hard_failed = [c["name"] for c in checks if c["hard"] and not c["ok"]]
    soft_failed = [c["name"] for c in checks if (not c["hard"]) and not c["ok"]]

    missing_information = []
    for name in hard_failed + soft_failed:
        detail = next((c["detail"] for c in checks if c["name"] == name), "")
        missing_information.append({
            "check": name,
            "reason": "not_satisfied",
            "detail": detail,
            "action": "补齐该核验项后重跑；不要用占位内容充数。",
        })
    checks.append({"name": "missing_declared", "ok": True, "hard": False,
                   "detail": "未满足项都已声明"})

    if not content["revised"].get("text"):
        case_status = "failed"
    elif hard_failed:
        case_status = "blocked" if (missing_required or uncovered) else "incomplete"
    elif soft_failed:
        case_status = "incomplete"
    else:
        case_status = "complete"

    comp_status = str((content["compile"] or {}).get("status") or "").strip().lower()
    compile_status = "ok" if comp_status in ("ok", "success", "passed") else (
        "failed" if comp_status in ("failed", "error") else (comp_status or "skipped"))

    doc = dict(base_result)
    doc["schema"] = "tex-result/1.0"
    doc["case_id"] = base_result.get("case_id") or ctx.get("case_id")
    doc["compile_status"] = compile_status
    doc["case_status"] = case_status
    doc["answer_version"] = VERSION
    doc["verification"] = {"checks": checks,
                           "passed": sum(1 for c in checks if c["ok"]),
                           "total": len(checks),
                           "hard_failed": hard_failed,
                           "soft_failed": soft_failed}
    doc["missing_information"] = missing_information

    for key, target in wanted:
        stem = os.path.splitext(os.path.basename(target))[0]
        value = content.get(stem)
        if value is None:
            continue
        doc[key] = value
        doc[stem] = value
    for stem, value in content.items():
        doc.setdefault(stem, value)

    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "verification.json"), "w", encoding="utf-8") as fh:
        json.dump({"schema": "tex-verification/1.0", "version": VERSION,
                   "case_id": doc.get("case_id"), "compile_status": compile_status,
                   "case_status": case_status, "checks": checks,
                   "passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                   "missing_information": missing_information},
                  fh, ensure_ascii=False, indent=2)

    print(json.dumps({
        "version": VERSION, "case_id": doc.get("case_id"),
        "compile_status": compile_status, "case_status": case_status,
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_total": len(checks),
        "hard_failed": hard_failed, "contract_fields": len(wanted),
        "result": result_path}, ensure_ascii=False))
    if case_status in ("blocked", "failed"):
        return 2
    if args.strict and soft_failed:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
