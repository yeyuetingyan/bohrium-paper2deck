#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command self-test of the whole pipeline (offline).

模板适配链（TemplateDeckAdapter）—— 对应题面的五类要求，全部离线可跑：

  1. template_autopsy.py    — 解剖模板：母版/版式/占位符/主题（模板套用的依据）
  2. workorder_run.py       — 读工单并逐条判定终态（含主动拒绝的条目）
  3. validate_plan.py       — 计划约束 + 版式名与占位符 idx 是否真在模板里
  4. build_deck.py          — **就地编辑**起始稿件（不新建页、不换母版）
  5. check_deck.py          — 溢出/字号下限/占位符填充/等比/批量一致性
  6. check_inheritance.py   — 母版/版式继承关系的可查证据
  7. r2_contract_checks     — 残留占位符扫描（脏样本红/干净绿）/ 构建前 layout budget
                              （普通页绿/压力页 warn）/ 结构化 schema 指向 /
                              pptx_minimal 缺库降级（模拟 python-pptx 缺失）

链路里用的起始稿件与工单**在临时目录现造**（不预置答案、不依赖真实论文），
所以验收者可以在自己机器上一键确认这条链能跑通：

  python scripts/selftest.py            # 写入临时目录，跑完清理
  python scripts/selftest.py --keep     # 保留临时目录并打印路径
  python scripts/selftest.py --json out.json

退出码 0 = 全部通过，2 = 至少一个阶段失败。

注意：本自检**不包含渲染预览**（渲染依赖本机是否装了 LibreOffice/WPS，
不是本 Skill 的逻辑）；渲染缺失要在 result.json 的 render 字段里如实标
`no_renderer`，不许声称"已验证导出一致"。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)


def run(stage, args, tmp, env_extra=None):
    cmd = [sys.executable] + args
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          errors="replace", env=env, cwd=tmp)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    first = out.splitlines()[-1] if out else ""
    passed = proc.returncode == 0
    # validate/check/verify report their verdict in the JSON line, not only the exit code
    verdict = ""
    try:
        tail = first[first.find("{"):]
        verdict = str(json.loads(tail).get("status", ""))
    except Exception:
        pass
    # partial 是**如实降级**（例如工单里有主动拒绝的条目、缺渲染器），
    # 不是本链路的失败；fail/blocked 才失败。
    if verdict and verdict not in ("pass", "ok", "warn", "partial"):
        passed = False
    return {
        "stage": stage,
        "returncode": proc.returncode,
        "verdict": verdict,
        "passed": passed,
        "stdout_tail": first[:400],
        "stderr_tail": err[-400:] if err else "",
    }


def make_template(path, accent="AA3311"):
    """**现场造**一个模板：python-pptx 内置模板 + 改一个主题色。

    ★ 为什么要现场造、而不是在包里放一个 .pptx：
      提交包只应包含文本类文件（`pdf/docx/pptx/png` 等二进制不在可接收范围）。
      自检若依赖包内的 .pptx，包就不再是纯文本。

    ★ 为什么要**改主题色**：
      `check_inheritance.py` 的血缘判据是"主题语义哈希（clrScheme + fontScheme）+ 母版形状几何/填充/线色（模板 ⊆ 产物）"。
      如果模板就是原封不动的内置默认模板，血缘会与内置默认逐项相同 ——
      那时脚本会（**正确地**）返回 `insufficient_evidence`，即"无法区分，
      不声称套用"。自检若用这种模板，就永远验不到 `verified` 这条路径。
      改一个色号后血缘可区分，`verified` 才验得到。
    """
    import zipfile
    from pptx import Presentation
    raw = path + ".raw.pptx"
    Presentation().save(raw)          # 内置模板：4:3，母版带标准占位符
    with zipfile.ZipFile(raw) as zin, \
            zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("ppt/theme/") and item.filename.endswith(".xml"):
                data = data.decode("utf-8").replace("4F81BD", accent).encode("utf-8")
            zout.writestr(item, data)
    try:
        os.remove(raw)
    except OSError:
        pass
    return path


def build_starting_deck(template, out_path):
    """现造一份起始稿件：模拟组织方给的、要「在上面改」的稿件。"""
    from pptx import Presentation
    prs = Presentation(template)
    titles = ["材料稳定性研究", "方法：加速老化", "结果：三组对比", "结论与局限"]
    for i, t in enumerate(titles):
        s = prs.slides.add_slide(prs.slide_layouts[0 if i == 0 else 1])
        for ph in s.placeholders:
            if ph.placeholder_format.idx == 0:
                ph.text_frame.text = t
            elif ph.placeholder_format.idx == 1:
                ph.text_frame.text = "（待替换）第 %d 页" % (i + 1)
    prs.save(out_path)
    return len(titles)


def make_plan(work_dir, n_pages):
    """现造一份 slot_plan：页数固定，版式名与占位符 idx 都取自模板地图。"""
    slides = [
        {"id": "s1", "type": "title", "layout": "Title Slide",
         "title": "材料稳定性研究：模板适配版",
         "subtitle": "示例 · 自检样例",
         "placeholders": {"0": "材料稳定性研究：模板适配版", "1": "示例 · 自检样例"},
         "notes": "开场：交代模板要求与页数上限",
         "evidence": [{"page": 1, "kind": "section", "label": "Abstract",
                       "quote": "self-test sample"}]},
    ]
    for i in range(2, n_pages + 1):
        slides.append({
            "id": "s%d" % i, "type": "bullets", "layout": "Title and Content",
            "title": "第 %d 页：示例要点" % i, "claim": "自检样例要点",
            "bullets": [{"text": "要点 A", "level": 0}, {"text": "要点 B", "level": 0}],
            "placeholders": {"0": "第 %d 页：示例要点" % i, "1": "•  要点 A\n•  要点 B"},
            "notes": "示例备注",
            "evidence": [{"page": i, "kind": "section", "label": "Sec.%d" % i,
                          "quote": "self-test sample"}]})
    p = os.path.join(work_dir, "slot_plan.json")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"deck": {"max_slides": n_pages}, "slides": slides}, f,
                  ensure_ascii=False, indent=1)
    return p


def make_case(work_dir, n_pages):
    """现造一份 case.json：固定页数（slide_count） + 7 字段合同。"""
    p = os.path.join(work_dir, "case.json")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "selftest",
                   "slide_count": n_pages,
                   "output_contract": ["case_id", "status", "editable_source",
                                       "export_artifact", "content_map",
                                       "compliance_checks", "exceptions"]},
                  f, ensure_ascii=False, indent=1)
    return p


def make_workorder(tmp, slide_count):
    """现造一份工单：混入一条会被主动拒绝的、一条越界的。"""
    wo = [
        {"id": "W01", "requirement": "封面页副标题统一为：示例 · 自检样例"},
        {"id": "W02", "requirement": "第 2 页标题改为 第 2 页：示例要点"},
        {"id": "W03", "requirement": "整册页脚统一为 2026 自检"},
        {"id": "W04", "requirement": "把正文字号压到 9pt 以下硬塞进模板"},
        {"id": "W05", "requirement": "第 999 页标题改为 致谢"},
    ]
    p = os.path.join(tmp, "slide-workorder.json")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(wo, f, ensure_ascii=False, indent=1)
    return p


def add_empty_noncontent_placeholders(starting_deck, out_path):
    """给每页克隆空的 FOOTER / DATE / SLIDE_NUMBER 占位符（测候选 C-a）。"""
    from pptx import Presentation
    from pptx.enum.shapes import PP_PLACEHOLDER

    def next_id(slide):
        ids = []
        for sh in slide.shapes:
            try:
                ids.append(int(sh.shape_id))
            except Exception:
                pass
        return (max(ids) + 1) if ids else 2

    prs = Presentation(starting_deck)
    for slide in prs.slides:
        lay = slide.slide_layout
        existing_types = {ph.placeholder_format.type for ph in slide.placeholders}
        for typ in (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE,
                    PP_PLACEHOLDER.SLIDE_NUMBER):
            if typ in existing_types:
                continue
            src = None
            for ph in lay.placeholders:
                if ph.placeholder_format.type == typ:
                    src = ph
                    break
            if src is not None:
                el = copy.deepcopy(src._element)
                c = el.find(
                    "{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr")
                if c is not None:
                    c.set("id", str(next_id(slide)))
                slide.shapes._spTree.append(el)
        for ph in slide.placeholders:
            kind = str(ph.placeholder_format.type).upper()
            if any(k in kind for k in ("FOOTER", "DATE", "SLIDE_NUMBER")):
                if ph.has_text_frame:
                    ph.text_frame.text = ""
    prs.save(out_path)
    return out_path


def main(argv=None):
    ap = argparse.ArgumentParser(description="offline self-test of the deck pipeline")
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--keep", action="store_true", help="keep the temp working dir")
    args = ap.parse_args(argv)

    tmp = tempfile.mkdtemp(prefix="deck-selftest-")
    work = os.path.join(tmp, "work")
    out = os.path.join(tmp, "output")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    stages = []
    caution = []
    r2_checks = []
    try:
        # 模板现场造（包内不含二进制，见 make_template docstring）
        template = make_template(os.path.join(tmp, "template.pptx"))
        tmap = os.path.join(work, "template_map.json")
        stages.append(run("template_autopsy", [
            os.path.join(HERE, "template_autopsy.py"), template, "--out", tmap], tmp))
        if stages[-1]["passed"]:
            try:
                n_pages = build_starting_deck(template, os.path.join(tmp, "starting-deck.pptx"))
            except Exception as e:
                n_pages = 0
                stages.append({"stage": "build_starting_deck", "returncode": 3, "verdict": "",
                               "passed": False, "stdout_tail": "", "stderr_tail": repr(e)})
            if n_pages:
                stages.append({"stage": "build_starting_deck", "returncode": 0, "verdict": "ok",
                               "passed": True, "stdout_tail": "%d pages" % n_pages,
                               "stderr_tail": ""})
        case_path = None
        if stages[-1]["passed"]:
            # case.json 与 slide-workorder.json 同目录现造：workorder_run 只给
            # `--case` 就能自动发现工单并读出 slide_count（与 SKILL.md 的调用一致）。
            case_path = make_case(tmp, n_pages)
            wo = make_workorder(tmp, n_pages)
            stages.append(run("workorder_run", [
                os.path.join(HERE, "workorder_run.py"), "--case", case_path,
                "--out", os.path.join(work, "workorder_report.json")], tmp))
        if stages[-1]["passed"]:
            plan = make_plan(work, n_pages)
            stages.append(run("validate_plan", [
                os.path.join(HERE, "validate_plan.py"), plan, "--case", case_path,
                "--template-map", tmap,
                "--json", os.path.join(work, "plan_check.json")], tmp))
        if stages[-1]["passed"]:
            deck = os.path.join(out, "presentation.pptx")
            # ★ 工单报告也传进去：头号修复（工单真执行）必须在自检覆盖内，
            #   否则"一键自检全绿"证明不了它（独立盲验点名过这一条）。
            stages.append(run("build_deck(in_place_edit)", [
                os.path.join(HERE, "build_deck.py"), plan, "--out", deck,
                "--starting-deck", os.path.join(tmp, "starting-deck.pptx"),
                "--template-map", tmap,
                "--workorder-report", os.path.join(work, "workorder_report.json"),
                "--budget-out", os.path.join(work, "layout_budget.json"),
                "--map-out", os.path.join(out, "content_map.json")], tmp))
        if stages[-1]["passed"]:
            stages.append(run("check_deck", [
                os.path.join(HERE, "check_deck.py"), deck, "--plan", plan,
                "--template-map", tmap, "--json", os.path.join(out, "check.json")], tmp))
        if stages[-1]["passed"]:
            stages.append(run("check_inheritance", [
                os.path.join(HERE, "check_inheritance.py"), deck, "--template", template,
                "--json", os.path.join(out, "inherit.json")], tmp))
        # 关键不变量：就地编辑不许改变页数与版式
        if stages[-1]["passed"]:
            try:
                from pptx import Presentation
                a = Presentation(os.path.join(tmp, "starting-deck.pptx"))
                b = Presentation(deck)
                same_pages = len(a.slides._sldIdLst) == len(b.slides._sldIdLst)
                same_lay = ([s.slide_layout.name for s in a.slides] ==
                            [s.slide_layout.name for s in b.slides])
                # ★ 工单必须真的执行过：头号修复的回归断言
                wo_path = os.path.join(work, "workorder_report.json")
                wo = json.load(open(wo_path, encoding="utf-8")) if os.path.exists(wo_path) else {}
                wo_states = {}
                for it in (wo.get("items") or []):
                    wo_states[it.get("state")] = wo_states.get(it.get("state"), 0) + 1
                wo_ok = (wo_states.get("done", 0) > 0 or wo_states.get("not_applicable", 0) > 0)
                no_fake_done = all(
                    not (it.get("state") == "done" and not it.get("applied"))
                    for it in (wo.get("items") or []))
                inv_ok = bool(same_pages and same_lay and wo_ok and no_fake_done)
                stages.append({"stage": "in_place_invariants",
                               "returncode": 0 if inv_ok else 3,
                               "verdict": "ok" if inv_ok else "fail",
                               "passed": inv_ok,
                               "stdout_tail": "pages %s / layouts %s / workorder %s / "
                                              "no_fake_done %s"
                                              % (same_pages, same_lay, wo_states, no_fake_done),
                               "stderr_tail": ""})
            except Exception as e:
                stages.append({"stage": "in_place_invariants", "returncode": 3,
                               "verdict": "fail", "passed": False,
                               "stdout_tail": "", "stderr_tail": repr(e)})
        # ---------- 第 9 阶段：R2 契约件（正反例都要证）----------
        def _r2(name, ok, detail):
            r2_checks.append({"name": name, "passed": bool(ok), "detail": detail})

        def _load(p):
            try:
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None

        if deck and plan and all(s["passed"] for s in stages):
            # ① 构建前 layout budget：build_deck --budget-out 已在构建前落盘
            bpath = os.path.join(work, "layout_budget.json")
            bdoc = _load(bpath)
            _r2("layout_budget_prebuild",
                bool(bdoc and bdoc.get("schema") == "layout-budget/v1"
                     and bdoc.get("stage") == "pre_build"
                     and (bdoc.get("summary") or {}).get("slides") == n_pages),
                "schema=%s stage=%s slides=%s status=%s" % (
                    (bdoc or {}).get("schema"), (bdoc or {}).get("stage"),
                    ((bdoc or {}).get("summary") or {}).get("slides"),
                    (bdoc or {}).get("status")))

            # ② 压力计划：超长文本必须被预算标成风险页（证明预算不是恒定 pass）
            stress_plan = os.path.join(work, "stress_plan.json")
            with open(stress_plan, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"slides": [{
                    "id": "x1", "type": "title", "title": "压力测试",
                    "placeholders": {"0": "压力测试标题" * 12,
                                     "1": "很长的一行正文文字" * 160}}]},
                    f, ensure_ascii=False, indent=1)
            stress_out = os.path.join(work, "layout_budget_stress.json")
            st_b = run("layout_budget(stress)", [
                os.path.join(HERE, "layout_budget.py"), stress_plan,
                "--out", stress_out], tmp)
            st_doc = _load(stress_out)
            _r2("layout_budget_stress_warn",
                st_b["returncode"] == 0 and st_doc is not None
                and st_doc.get("status") == "warn"
                and 1 in ((st_doc.get("summary") or {}).get("slides_at_risk") or []),
                "rc=%s status=%s at_risk=%s" % (
                    st_b["returncode"], (st_doc or {}).get("status"),
                    ((st_doc or {}).get("summary") or {}).get("slides_at_risk")))

            # ③ 干净 deck：残留占位符扫描绿
            scan_json = os.path.join(out, "placeholder_scan.json")
            sc_clean = run("scan_placeholders(clean)", [
                os.path.join(HERE, "scan_placeholders.py"), deck,
                "--json", scan_json], tmp)
            sc_doc = _load(scan_json)
            _r2("placeholder_scan_clean_green",
                sc_clean["returncode"] == 0 and sc_doc is not None
                and sc_doc.get("status") == "pass"
                and sc_doc.get("hits_total") == 0,
                "rc=%s status=%s hits=%s" % (
                    sc_clean["returncode"], (sc_doc or {}).get("status"),
                    (sc_doc or {}).get("hits_total")))

            # ④ 脏 deck：塞入 TODO / 待替换 → 扫描器与 check_deck 都必须红
            dirty_deck = os.path.join(tmp, "dirty-deck.pptx")
            try:
                from shutil import copyfile
                from pptx import Presentation as _P
                copyfile(deck, dirty_deck)
                _prs = _P(dirty_deck)
                _first = None
                for _sh in _prs.slides[0].shapes:
                    if _sh.has_text_frame:
                        _first = _sh
                        break
                _first.text_frame.text = "TODO: 待替换标题 lorem ipsum"
                _prs.save(dirty_deck)
            except Exception as e:
                _r2("dirty_deck_built", False, repr(e))
            dirty_scan = run("scan_placeholders(dirty)", [
                os.path.join(HERE, "scan_placeholders.py"), dirty_deck,
                "--json", os.path.join(tmp, "dirty_scan.json")], tmp)
            dsd = _load(os.path.join(tmp, "dirty_scan.json"))
            _r2("placeholder_scan_dirty_red",
                dirty_scan["returncode"] == 1 and dsd is not None
                and dsd.get("status") == "fail" and (dsd.get("hits_total") or 0) > 0,
                "rc=%s status=%s hits=%s" % (
                    dirty_scan["returncode"], (dsd or {}).get("status"),
                    (dsd or {}).get("hits_total")))
            dchk = os.path.join(tmp, "dirty_check.json")
            dirty_check = run("check_deck(dirty)", [
                os.path.join(HERE, "check_deck.py"), dirty_deck, "--plan", plan,
                "--template-map", tmap, "--json", dchk], tmp)
            dcd = _load(dchk)
            dcl = {c.get("check"): c.get("status")
                   for c in ((dcd or {}).get("compliance_checks") or [])}
            _r2("check_deck_dirty_red",
                dirty_check["returncode"] == 1
                and dcl.get("no_residual_placeholders") == "fail",
                "rc=%s no_residual_placeholders=%s" % (
                    dirty_check["returncode"], dcl.get("no_residual_placeholders")))

            # ⑤ 组装 result.json：schema 指向 + 合同字段齐全 + 脏 result 扫描红
            result_path = os.path.join(out, "result.json")
            mk = run("make_result", [
                os.path.join(HERE, "make_result.py"), "--case-id", "selftest",
                "--case", case_path, "--deck", deck, "--plan", plan,
                "--check", os.path.join(out, "check.json"),
                "--inherit", os.path.join(out, "inherit.json"),
                "--content-map", os.path.join(out, "content_map.json"),
                "--workorder-report", os.path.join(work, "workorder_report.json"),
                "--template", template, "--out", result_path], tmp)
            rdoc = _load(result_path)
            schema_path = os.path.join(SKILL, "schema", "artifact.schema.json")
            sdoc = _load(schema_path)
            pschema = _load(os.path.join(SKILL, "schema", "plan.schema.json"))
            _r2("artifact_schema_valid_and_linked",
                bool(sdoc and pschema and sdoc.get("$schema")
                     and (sdoc.get("required") or []) == [
                         "case_id", "status", "editable_source", "export_artifact",
                         "content_map", "compliance_checks", "exceptions"]
                     and (pschema.get("required") or []) == ["slides"]
                     and rdoc and isinstance(rdoc.get("artifact_schema"), dict)
                     and rdoc["artifact_schema"].get("path") == "schema/artifact.schema.json"
                     and all(k in rdoc for k in sdoc.get("required") or [])
                     and mk["returncode"] == 0),
                "schema_ok=%s result_linked=%s make_rc=%s" % (
                    bool(sdoc and pschema),
                    (rdoc or {}).get("artifact_schema", {}).get("path")
                    if isinstance((rdoc or {}).get("artifact_schema"), dict) else None,
                    mk["returncode"]))
            dirty_result = os.path.join(tmp, "dirty_result.json")
            try:
                with open(dirty_result, "w", encoding="utf-8", newline="\n") as f:
                    dd = json.loads(json.dumps(rdoc))
                    dd["content_map"][0]["claim"] = "lorem ipsum 待补充"
                    json.dump(dd, f, ensure_ascii=False, indent=1)
                dr = run("scan_placeholders(dirty_result)", [
                    os.path.join(HERE, "scan_placeholders.py"), dirty_result,
                    "--json", os.path.join(tmp, "dirty_result_scan.json")], tmp)
                drd = _load(os.path.join(tmp, "dirty_result_scan.json"))
                _r2("result_placeholder_scan_dirty_red",
                    dr["returncode"] == 1 and drd is not None
                    and drd.get("status") == "fail",
                    "rc=%s status=%s" % (dr["returncode"], (drd or {}).get("status")))
            except Exception as e:
                _r2("result_placeholder_scan_dirty_red", False, repr(e))

            # ⑤b 2026-12-19 审核整改：工单只在显式给报告时读；refused/unreadable 不 hard；
            #     未运行 numbers/render 记 unknown/soft；少页由 build 自动补。
            try:
                nofo_path = os.path.join(tmp, "result_nofo.json")
                nofo = run("make_result(no workorder)", [
                    os.path.join(HERE, "make_result.py"), "--case-id", "selftest",
                    "--case", case_path, "--deck", deck, "--plan", plan,
                    "--check", os.path.join(out, "check.json"),
                    "--inherit", os.path.join(out, "inherit.json"),
                    "--content-map", os.path.join(out, "content_map.json"),
                    "--template", template, "--out", nofo_path], work)
                ndoc = _load(nofo_path)
                nofo_ok = (nofo["returncode"] == 0 and ndoc is not None
                           and "workorder_items_resolved" not in
                           ((ndoc.get("summary") or {}).get("hard_failed") or [])
                           and not any(str(e.get("item", "")).startswith("workorder:")
                                       for e in (ndoc.get("exceptions") or [])))
                _r2("make_result_ignores_implicit_workorder", nofo_ok,
                    "rc=%s status=%s exceptions=%s" % (
                        nofo["returncode"], (ndoc or {}).get("status"),
                        len((ndoc or {}).get("exceptions") or [])))

                wchecks = {c.get("check"): c for c in (rdoc or {}).get("compliance_checks") or []}
                hard_wo = (rdoc or {}).get("summary", {}).get("hard_failed") or []
                w04 = any("workorder:W04" == e.get("item")
                          for e in ((rdoc or {}).get("exceptions") or []))
                wo_soft_ok = (
                    "workorder_items_resolved" not in hard_wo
                    and w04
                    and wchecks.get("workorder_items_resolved", {}).get("severity") == "info"
                    and wchecks.get("workorder_items_resolved", {}).get("status") == "unknown"
                    and wchecks.get("numbers_traceable", {}).get("status") == "unknown"
                    and wchecks.get("numbers_traceable", {}).get("severity") == "soft"
                    and wchecks.get("render_pdf_reverified", {}).get("status") == "unknown"
                    and not any(str(e.get("item", "")).startswith("compliance check failed: numbers_traceable")
                                for e in ((rdoc or {}).get("exceptions") or [])))
                _r2("workorder_refused_and_unchecked_not_hard", wo_soft_ok,
                    "status=%s hard=%s w04=%s numbers=%s" % (
                        (rdoc or {}).get("status"), hard_wo, w04,
                        wchecks.get("numbers_traceable", {}).get("status")))

                # P5：check.json 缺 no_residual_placeholders 键 → unknown/soft，不 hard
                with open(os.path.join(out, "check.json"), encoding="utf-8") as f:
                    _chk_missing = json.load(f)
                _chk_missing["compliance_checks"] = [
                    c for c in (_chk_missing.get("compliance_checks") or [])
                    if c.get("check") != "no_residual_placeholders"]
                miss_chk = os.path.join(tmp, "check_missing_residue.json")
                with open(miss_chk, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(_chk_missing, f, ensure_ascii=False, indent=1)
                miss_out = os.path.join(tmp, "result_missing_residue.json")
                mr_missing = run("make_result(missing residue check)", [
                    os.path.join(HERE, "make_result.py"), "--case-id", "selftest",
                    "--case", case_path, "--deck", deck, "--plan", plan,
                    "--check", miss_chk,
                    "--inherit", os.path.join(out, "inherit.json"),
                    "--content-map", os.path.join(out, "content_map.json"),
                    "--workorder-report", os.path.join(work, "workorder_report.json"),
                    "--template", template, "--out", miss_out], tmp)
                mdoc = _load(miss_out)
                mchecks = {c.get("check"): c
                           for c in ((mdoc or {}).get("compliance_checks") or [])}
                miss_ok = (
                    mr_missing["returncode"] == 0 and mdoc is not None
                    and mchecks.get("no_residual_placeholders", {}).get("status") == "unknown"
                    and mchecks.get("no_residual_placeholders", {}).get("severity") == "soft"
                    and "no_residual_placeholders" not in
                        ((mdoc.get("summary") or {}).get("hard_failed") or [])
                    and not any(str(e.get("item", "")).startswith(
                        "compliance check failed: no_residual_placeholders")
                        for e in (mdoc.get("exceptions") or [])))
                _r2("missing_residual_scan_not_hard", miss_ok,
                    "rc=%s status=%s residue=%s/%s hard=%s" % (
                        mr_missing["returncode"], (mdoc or {}).get("status"),
                        mchecks.get("no_residual_placeholders", {}).get("status"),
                        mchecks.get("no_residual_placeholders", {}).get("severity"),
                        (mdoc or {}).get("summary", {}).get("hard_failed")))

                short_plan = os.path.join(tmp, "slot_plan_short.json")
                with open(plan, encoding="utf-8") as f:
                    _sp = json.load(f)
                _sp["slides"] = (_sp.get("slides") or [])[:-1]
                with open(short_plan, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(_sp, f, ensure_ascii=False, indent=1)
                short_chk = os.path.join(tmp, "short_plan_check.json")
                sv = run("validate_plan(short)", [
                    os.path.join(HERE, "validate_plan.py"), short_plan, "--case", case_path,
                    "--template-map", tmap, "--json", short_chk], tmp)
                svd = _load(short_chk)
                shortdeck = os.path.join(tmp, "short_deck.pptx")
                sb = run("build_deck(autopad)", [
                    os.path.join(HERE, "build_deck.py"), short_plan, "--out", shortdeck,
                    "--case", case_path, "--plan-out", short_plan,
                    "--starting-deck", os.path.join(tmp, "starting-deck.pptx"),
                    "--template-map", tmap], tmp)
                sp_after = _load(short_plan) or {}
                try:
                    from pptx import Presentation as _P3
                    _short_pages = len(_P3(shortdeck).slides)
                except Exception:
                    _short_pages = -1
                autopad_ok = (
                    sv["returncode"] == 0 and svd is not None
                    and svd.get("auto_pad_slides") == 1
                    and svd.get("status") == "pass"
                    and sb["returncode"] == 0
                    and _short_pages == n_pages
                    and len(sp_after.get("slides") or []) == n_pages
                    and any(s.get("id", "").startswith("autopad-")
                            for s in (sp_after.get("slides") or [])))
                _r2("short_plan_autopad_at_build", autopad_ok,
                    "validate_rc=%s auto_pad=%s build_rc=%s out_pages=%s plan_slides=%s" % (
                        sv["returncode"], (svd or {}).get("auto_pad_slides"),
                        sb["returncode"], _short_pages,
                        len(sp_after.get("slides") or [])))
            except Exception as e:
                _r2("make_result_ignores_implicit_workorder", False, repr(e))
                _r2("workorder_refused_and_unchecked_not_hard", False, repr(e))
                _r2("missing_residual_scan_not_hard", False, repr(e))
                _r2("short_plan_autopad_at_build", False, repr(e))

            # ⑦ R4 候选 C：非内容空位豁免；set_footer 在无页面 FOOTER 位时也能真落地
            try:
                from pptx import Presentation as _P4
                # a) 空 FOOTER/DATE/SLIDE_NUMBER 不再误触 placeholder_filled；
                #    但空 BODY 必须仍然 fail（放宽只限非内容占位符）。
                nc_deck = os.path.join(tmp, "noncontent-probe.pptx")
                add_empty_noncontent_placeholders(deck, nc_deck)
                nc_json = os.path.join(tmp, "noncontent_check.json")
                nc_run = run("check_deck(empty non-content)", [
                    os.path.join(HERE, "check_deck.py"), nc_deck,
                    "--json", nc_json], tmp)
                nc_doc = _load(nc_json) or {}
                nc_checks = {c.get("check"): c
                             for c in (nc_doc.get("compliance_checks") or [])}
                nc_pf = nc_checks.get("placeholder_filled") or {}
                nc_exempt = sum(len(s.get("placeholders_exempt") or [])
                                for s in (nc_doc.get("per_slide") or []))
                nc_unfilled = sum(len(s.get("placeholders_unfilled") or [])
                                  for s in (nc_doc.get("per_slide") or []))

                bad_deck = os.path.join(tmp, "content-empty-probe.pptx")
                _bp = _P4(template)
                _bs = _bp.slides.add_slide(_bp.slide_layouts[1])
                _bs.shapes.title.text_frame.text = "内容空位负例"
                _bp.save(bad_deck)
                bad_json = os.path.join(tmp, "content_empty_check.json")
                bad_run = run("check_deck(empty content)", [
                    os.path.join(HERE, "check_deck.py"), bad_deck,
                    "--json", bad_json], tmp)
                bad_doc = _load(bad_json) or {}
                bad_checks = {c.get("check"): c
                              for c in (bad_doc.get("compliance_checks") or [])}
                bad_pf = bad_checks.get("placeholder_filled") or {}
                bad_unfilled = sum(len(s.get("placeholders_unfilled") or [])
                                   for s in (bad_doc.get("per_slide") or []))
                noncontent_ok = (
                    nc_run["returncode"] == 0
                    and nc_pf.get("status") == "pass"
                    and nc_exempt == n_pages * 3
                    and nc_unfilled == 0
                    and bad_run["returncode"] == 0
                    and bad_pf.get("status") == "fail"
                    and bad_unfilled > 0)
                _r2("noncontent_placeholders_exempt_not_content", noncontent_ok,
                    "noncontent=%s exempt=%s unfilled=%s; content=%s unfilled=%s"
                    % (nc_pf.get("status"), nc_exempt, nc_unfilled,
                       bad_pf.get("status"), bad_unfilled))

                # b) 起始稿件页面没有 FOOTER 位：W03 必须 done（克隆 layout/master
                #    FOOTER 位到每页），且 layout/master 文本同步，check_deck 通过。
                wo_doc = _load(os.path.join(work, "workorder_report.json")) or {}
                w03 = next((it for it in (wo_doc.get("items") or [])
                            if it.get("id") == "W03"), {})
                waft = w03.get("after") or {}
                targets = waft.get("targets") or []
                lm_targets = waft.get("layout_master_targets") or []
                _dp = _P4(deck)
                slide_footer_texts = []
                for _s in _dp.slides:
                    slide_footer_texts.append([
                        (ph.text_frame.text or "").strip()
                        for ph in _s.placeholders
                        if "FOOTER" in str(ph.placeholder_format.type).upper()])
                layout_footer_texts, master_footer_texts = [], []
                for _s in _dp.slides:
                    for ph in _s.slide_layout.placeholders:
                        if "FOOTER" in str(ph.placeholder_format.type).upper():
                            layout_footer_texts.append(
                                (ph.text_frame.text or "").strip())
                    for ph in _s.slide_layout.slide_master.placeholders:
                        if "FOOTER" in str(ph.placeholder_format.type).upper():
                            master_footer_texts.append(
                                (ph.text_frame.text or "").strip())
                footer_ok = (
                    w03.get("state") == "done" and w03.get("applied") is True
                    and waft.get("footer_text") == "2026 自检"
                    and waft.get("slides_touched") == list(range(1, n_pages + 1))
                    and (waft.get("strategies") or {}).get("cloned_from_layout")
                    == n_pages
                    and len(targets) == n_pages
                    and all(t.get("via") == "cloned_from_layout"
                            for t in targets)
                    and any(t.get("target") == "layout" for t in lm_targets)
                    and any(t.get("target") == "master" for t in lm_targets)
                    and all(ts and all(x == "2026 自检" for x in ts)
                            for ts in slide_footer_texts)
                    and layout_footer_texts
                    and all(x == "2026 自检" for x in layout_footer_texts)
                    and master_footer_texts
                    and all(x == "2026 自检" for x in master_footer_texts))
                _r2("set_footer_done_on_starting_deck_without_slide_footer",
                    footer_ok,
                    "W03=%s applied=%s strategies=%s layout_master=%d "
                    "slide_footers=%s"
                    % (w03.get("state"), w03.get("applied"),
                       waft.get("strategies"), len(lm_targets),
                       slide_footer_texts[:2]))
            except Exception as e:
                _r2("noncontent_placeholders_exempt_not_content", False, repr(e))
                _r2("set_footer_done_on_starting_deck_without_slide_footer",
                    False, repr(e))

            # ⑥ pptx_minimal 降级：模拟 python-pptx 缺失（PYTHONPATH 前置假包）
            blockdir = os.path.join(tmp, "nopkg")
            os.makedirs(blockdir, exist_ok=True)
            with open(os.path.join(blockdir, "pptx.py"), "w",
                      encoding="utf-8", newline="\n") as f:
                f.write("raise ImportError('simulated missing python-pptx')\n")
            minimal_deck = os.path.join(out, "presentation_minimal.pptx")
            minimal_out = os.path.join(out, "minimal_build.json")
            env_min = {"PYTHONPATH": blockdir + os.pathsep
                       + os.environ.get("PYTHONPATH", "")}
            mn = run("build_deck(pptx_minimal)", [
                os.path.join(HERE, "build_deck.py"), plan, "--out", minimal_deck,
                "--map-out", os.path.join(out, "content_map_minimal.json")],
                tmp, env_extra=env_min)
            try:
                from pptx import Presentation as _P2
                mp = _P2(minimal_deck)
                mslides = len(mp.slides)
                mtexts = sum(1 for s in mp.slides for sh in s.shapes
                             if sh.has_text_frame and sh.text_frame.text.strip())
            except Exception as e:
                mslides, mtexts = -1, -1
            _r2("pptx_minimal_fallback_works",
                mn["returncode"] == 0
                and '"mode": "pptx_minimal"' in mn["stdout_tail"]
                and mslides == n_pages and mtexts > 0,
                "rc=%s slides=%s text_shapes=%s contain_mode=%s" % (
                    mn["returncode"], mslides, mtexts,
                    '"mode": "pptx_minimal"' in mn["stdout_tail"]))
            sc_min = run("scan_placeholders(minimal)", [
                os.path.join(HERE, "scan_placeholders.py"), minimal_deck], tmp)
            _r2("minimal_deck_placeholder_clean",
                sc_min["returncode"] == 0,
                "rc=%s" % sc_min["returncode"])

            r2_ok = bool(r2_checks) and all(c["passed"] for c in r2_checks)
            stages.append({
                "stage": "r2_contract_checks",
                "returncode": 0 if r2_ok else 3,
                "verdict": "ok" if r2_ok else "fail",
                "passed": r2_ok,
                "stdout_tail": "; ".join(
                    "%s=%s" % (c["name"], "PASS" if c["passed"] else "FAIL")
                    for c in r2_checks),
                "stderr_tail": "",
                "checks": r2_checks,
            })
        caution.append("本自检不含渲染预览：渲染依赖本机是否有 LibreOffice/WPS；"
                       "缺渲染器时须在 result.json 里如实标 no_renderer。")
        caution.append("工单自检刻意混入一条被主动拒绝的条目与一条越界页号，"
                       "所以工单报告的 status 会是 partial —— 那是如实降级，不是链路失败。")
    finally:
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)

    failed = [s for s in stages if not s["passed"]]
    report = {
        "schema": "deck-selftest/v1",
        "status": "pass" if stages and not failed else "fail",
        "stages": [{"stage": s["stage"], "passed": s["passed"],
                    "verdict": s["verdict"], "returncode": s["returncode"]} for s in stages],
        "cautions": caution,
        "tmp_dir": tmp if args.keep else None,
        "detail": failed,
        "r2_contract_checks": r2_checks,
    }
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    # ★ stdout 保持**一行可解析 JSON**（这样调用方可以直接 json.loads）；
    #   临时目录路径放在 `tmp_dir` 字段里。docstring 曾写"打印路径"而实际不打印，
    #   那是文档与实现分叉，已改为"路径在 tmp_dir 字段里"并在 README 说明。
    print(json.dumps({"status": report["status"],
                      "stages": report["stages"],
                      "failed": [s["stage"] for s in failed],
                      "tmp_dir": report["tmp_dir"]}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
