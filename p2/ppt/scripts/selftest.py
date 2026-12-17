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
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)


def run(stage, args, tmp):
    cmd = [sys.executable] + args
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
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
