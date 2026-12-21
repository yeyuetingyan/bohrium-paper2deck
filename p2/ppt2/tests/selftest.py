#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 一键自检：正向链路全绿 + **每条断言都配一个坏产物**。

一句话：这个脚本不只回答"能不能跑通"，还回答"这些检查有没有用"。

结构
----
1) 基线：现造一整套案例输入（模板/起始稿件/合成材料/计划/工单），跑完整条链，
   产物落 `output/`。基线必须全绿 —— 有硬伤就说明**包本身**坏了。
2) 负向注入：对每个判据，把**好产物**改坏一份（`tests/mutate.py`），重跑同一个检查，
   断言它红，而且红的原因就是注入的那个。
3) 报告：每条断言一行，同时给出「基线判定 / 注入后判定 / 观测到的证据」。
   退出码 0 = 全部成立；2 = 有断言不成立。

为什么必须成对
--------------
只跑正向时，"永远返回 pass 的检查"和"真的有用的检查"看起来一模一样。
只有"好产物 pass + 坏产物 fail"这一对能区分它们。
第 3 列写的是检查器**实际给出的**detail，不是我们希望它给的。

用法
----
  python tests/selftest.py              # 跑完清理临时目录
  python tests/selftest.py --keep       # 保留现场（会打印 tmp 目录）
  python tests/selftest.py --json r.json
  python tests/selftest.py --only render_   # 只跑 id 含该子串的断言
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
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)

import fixtures          # noqa: E402
import mutate            # noqa: E402

PY = sys.executable


# ---------------------------------------------------------------- 工具
def run(script, args, cwd, allow_rc=(0,), extra_env=None):
    """跑一个脚本，返回 (rc, report_dict)。report 来自它的 --json 输出（更可靠）。"""
    cmd = [PY, script] + [str(a) for a in args]
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra_env:
        env.update({k: str(v) for k, v in extra_env.items()})
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=cwd)
    rep = {}
    # 优先取 --json 文件，其次取 stdout 的最后一行 JSON
    for i, a in enumerate(args):
        if a in ("--json", "--out") and i + 1 < len(args):
            p = args[i + 1]
            if str(p).endswith(".json") and os.path.exists(os.path.join(cwd, str(p))):
                try:
                    with open(os.path.join(cwd, str(p)), encoding="utf-8") as f:
                        rep = json.load(f)
                    break
                except Exception:
                    pass
    if not rep:
        tail = (proc.stdout or "").strip().splitlines()
        for line in reversed(tail):
            if line.strip().startswith("{"):
                try:
                    rep = json.loads(line[line.find("{"):])
                    break
                except Exception:
                    continue
    return {"rc": proc.returncode, "report": rep,
            "stdout": (proc.stdout or "").strip()[-1500:],
            "stderr": (proc.stderr or "").strip()[-800:]}


def statuses(report, code):
    return [c.get("status") for c in (report.get("compliance_checks") or [])
            if c.get("check") == code]


def detail_of(report, code):
    for c in (report.get("compliance_checks") or []):
        if c.get("check") == code and c.get("status") == "fail":
            return str(c.get("detail"))[:180]
    return ""


def err_has(report, needle):
    return any(needle in str(e) for e in (report.get("errors") or []))


def err_text(report):
    for e in (report.get("errors") or []):
        return str(e)[:180]
    return ""


# ---------------------------------------------------------------- 判据库
def base_pass(code):
    """基线：该检查全部 pass。"""
    def f(rep):
        sts = statuses(rep, code)
        return (bool(sts) and all(s == "pass" for s in sts),
                "pass" if sts and all(s == "pass" for s in sts) else "statuses=%s" % sts)
    return f


def base_no_error(needle):
    def f(rep):
        ok = not err_has(rep, needle)
        return ok, "errors=%s" % (rep.get("errors") or [])[:1]
    return f


def bad_any_fail(code):
    def f(rep):
        sts = statuses(rep, code)
        ok = any(s == "fail" for s in sts)
        return ok, detail_of(rep, code) or ("statuses=%s" % sts)
    return f


def bad_error(needle):
    def f(rep):
        ok = err_has(rep, needle)
        return ok, (err_text(rep) if ok else "errors 里没有 %r：%s"
                    % (needle, (rep.get("errors") or [])[:2]))
    return f


# ---------------------------------------------------------------- 基线链路
def baseline(ctx):
    """跑完整条链，返回产物路径 + 各阶段报告。任何阶段失败都算包坏了。"""
    W, O = ctx["W"], ctx["O"]
    paths = fixtures.build(W)
    ctx["fixture"] = paths
    # 一份 dict 形态的 paper.json（fixtures 的 paper.json 的 page_text 是 list 形态，
    # plan_assist.py 吃的是 extract_paper.py 的 dict 形态）；以及两个不同 slide_count 的 case。
    assist_paper = {
        "meta": {"pages": len(fixtures.PAGES), "title": "自检合成样例"},
        "page_text": {str(i + 1): p for i, p in enumerate(fixtures.PAGES)},
        "sections": [
            {"title": t, "text": fixtures.PAGES[i], "page": i + 1, "level": 1}
            for i, t in enumerate(["Abstract", "1. Methods",
                                   "2. Results and Discussion", "3. Limitations"])],
        "figures": [], "tables": [],
    }
    with open(os.path.join(W, "paper_assist.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(assist_paper, f, ensure_ascii=False, indent=1)
    for n in (5, 6):
        with open(os.path.join(W, "case_assist%d.json" % n), "w", encoding="utf-8",
                  newline="\n") as f:
            json.dump({"case_id": "selftest-assist", "slide_count": n,
                       "output_contract": ["case_id", "status"]}, f,
                      ensure_ascii=False, indent=1)
    with open(os.path.join(W, "case_meta.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump({"case_id": "selftest-meta", "slide_count": 6,
                   "audience": "实验室组会", "minutes": 4, "language": "zh",
                   "output_contract": ["case_id", "status"]}, f,
                  ensure_ascii=False, indent=1)
    # 组织方 material.json 的另一种常见形态：page_text=list of page dicts、
    # sections=dict（heading/content）、figures=dict（file/caption），
    # 图路径相对 material.json 所在目录。
    material_shapes = {
        "meta": {"title": "自检合成材料（形态测试）"},
        "page_text": [{"page": i + 1, "text": p} for i, p in enumerate(fixtures.PAGES)],
        "sections": {
            "abstract": {"heading": "Abstract", "content": fixtures.PAGES[0], "page": 1},
            "methods": {"heading": "1. Methods", "content": fixtures.PAGES[1], "page": 2},
            "results": {"heading": "2. Results and Discussion",
                        "content": fixtures.PAGES[2], "page": 3},
            "limitations": {"heading": "3. Limitations",
                            "content": fixtures.PAGES[3], "page": 4},
        },
        "figures": {"fig1": {"file": "figures/fig1.png",
                             "caption": "图 1 给出两组效率随老化时间的演化",
                             "page": 3}},
    }
    with open(os.path.join(W, "material_shapes.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump(material_shapes, f, ensure_ascii=False, indent=1)
    with open(os.path.join(W, "case_material.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump({"case_id": "selftest-material", "audience": "组会", "minutes": 5},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(W, "material_bad.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump({"page_text": [{"page": 1, "text": "只有一页材料。"}]},
                  f, ensure_ascii=False, indent=1)
    stages = []

    def stage(name, script, args, allow_rc=(0,)):
        r = run(script, args, ctx["root"], allow_rc=allow_rc)
        stages.append({"stage": name, "rc": r["rc"], "report": r["report"]})
        return r

    # ---- discover 基线夹具：一个四类输入齐全、命名规范的目录（每类恰好 1 个候选）
    disc_full = os.path.join(W, "disc_full")
    os.makedirs(disc_full, exist_ok=True)
    for src, dst in ((paths["template"], "template.pptx"),
                     (paths["starting_deck"], "starting-deck.pptx"),
                     (paths["paper"], "paper.json"),
                     (paths["workorder"], "slide-workorder.json"),
                     (paths["case"], "case.json")):
        shutil.copyfile(src, os.path.join(disc_full, dst))

    stage("template_autopsy", os.path.join(SCRIPTS, "template_autopsy.py"),
          [paths["template"], "--out", "template_map.json"])
    stage("workorder_run", os.path.join(SCRIPTS, "workorder_run.py"),
          ["--case", "case.json", "--workorder", "slide-workorder.json",
           "--slide-count", 7, "--out", "workorder_report.json"], allow_rc=(0,))
    # 基线的 make_result 用一份"全执行完"的工单报告：证明**干净工单下 status 仍是 ok**。
    # 真实工单（含被拒/读不懂）留给注入用例 —— 否则基线自己就永远是 partial，
    # 其他断言的 "baseline=ok" 前提全被污染。
    mutate.workorder_all_done(os.path.join(W, "workorder_report.json"),
                              os.path.join(W, "workorder_report_clean.json"))
    stage("validate_plan", os.path.join(SCRIPTS, "validate_plan.py"),
          ["slot_plan.json", "--template-map", "template_map.json",
           "--case", "case.json", "--json", "plan_check.json"])
    stage("plan_assist", os.path.join(SCRIPTS, "plan_assist.py"),
          ["paper_assist.json", "--case", "case_assist6.json",
           "--out", "plan_assist_draft.json", "--json", "plan_assist.json"])
    stage("plan_assist_meta", os.path.join(SCRIPTS, "plan_assist.py"),
          ["paper_assist.json", "--case", "case_meta.json",
           "--json", "plan_assist_meta.json",
           "--out", "plan_meta.json"])
    stage("plan_assist_material", os.path.join(SCRIPTS, "plan_assist.py"),
          ["material_shapes.json", "--case", "case_material.json",
           "--json", "plan_assist_material.json",
           "--out", "plan_material.json"])
    stage("validate_narrative", os.path.join(SCRIPTS, "validate_narrative.py"),
          ["slot_plan.json", "--json", "narrative.json"])
    stage("audit_numbers", os.path.join(SCRIPTS, "audit_numbers.py"),
          ["slot_plan.json", "--paper", "paper.json", "--json", "numbers.json"])
    stage("build_deck", os.path.join(SCRIPTS, "build_deck.py"),
          ["slot_plan.json", "--out", os.path.join("..", "output", "presentation.pptx"),
           "--starting-deck", "starting-deck.pptx", "--template-map", "template_map.json",
           "--workorder-report", "workorder_report.json",
           "--map-out", os.path.join("..", "output", "content_map.json")])
    stage("check_deck", os.path.join(SCRIPTS, "check_deck.py"),
          [os.path.join("..", "output", "presentation.pptx"), "--plan", "slot_plan.json",
           "--template-map", "template_map.json",
           "--json", os.path.join("..", "output", "check.json")])
    stage("check_inheritance", os.path.join(SCRIPTS, "check_inheritance.py"),
          [os.path.join("..", "output", "presentation.pptx"), "--template", "template.pptx",
           "--json", os.path.join("..", "output", "inherit.json")])
    stage("verify_evidence", os.path.join(SCRIPTS, "verify_evidence.py"),
          ["slot_plan.json", "--paper", "paper.json",
           "--json", os.path.join("..", "output", "evidence.json")])
    stage("render_preview", os.path.join(SCRIPTS, "render_preview.py"),
          [os.path.join("..", "output", "presentation.pptx"),
           "--out", os.path.join("..", "output", "preview"),
           "--json", os.path.join("..", "output", "render.json")], allow_rc=(0, 3))
    stage("check_render", os.path.join(SCRIPTS, "check_render.py"),
          [os.path.join("..", "output", "presentation.pptx"),
           "--render", os.path.join("..", "output", "render.json"),
           "--json", os.path.join("..", "output", "render_check.json")], allow_rc=(0, 3))
    stage("audit_numbers_deck", os.path.join(SCRIPTS, "audit_numbers.py"),
          ["slot_plan.json", "--paper", "paper.json",
           "--deck", os.path.join("..", "output", "presentation.pptx"),
           "--json", os.path.join("..", "output", "numbers_deck.json")])
    stage("make_result", os.path.join(SCRIPTS, "make_result.py"),
          ["--case-id", "selftest-synthetic", "--case", "case.json",
           "--deck", os.path.join("..", "output", "presentation.pptx"),
           "--plan", "slot_plan.json",
           "--check", os.path.join("..", "output", "check.json"),
           "--render", os.path.join("..", "output", "render.json"),
           "--inherit", os.path.join("..", "output", "inherit.json"),
           "--evidence-check", os.path.join("..", "output", "evidence.json"),
           "--numbers", os.path.join("..", "output", "numbers_deck.json"),
           "--narrative", "narrative.json",
           "--render-check", os.path.join("..", "output", "render_check.json"),
           "--workorder-report", "workorder_report_clean.json",
           "--content-map", os.path.join("..", "output", "content_map.json"),
           "--template", "template.pptx",
           "--out", os.path.join("..", "output", "result.json")])
    # 残留占位符扫描：干净基线必须 pass（有残留会红的那半在 build_cases 里做注入）
    stage("scan_placeholders", os.path.join(SCRIPTS, "scan_placeholders.py"),
          ["--deck", os.path.join("..", "output", "presentation.pptx"),
           "--plan", "slot_plan.json",
           "--result", os.path.join("..", "output", "result.json"),
           "--json", os.path.join("..", "output", "placeholder_scan.json")])
    # 输入自动发现：命名规整的目录里四类输入各一 → 全部 found
    stage("discover", os.path.join(SCRIPTS, "discover.py"),
          ["--root", disc_full, "--out", "discovery.json"])
    # 最小可跑示例（examples/minimal）：干净计划应当全绿
    stage("minimal_example", os.path.join(SKILL, "examples", "minimal", "run_example.py"),
          ["--out", os.path.join("..", "output", "minimal_example")])
    return stages


# ---------------------------------------------------------------- 断言集
def build_cases(ctx, R):
    """R: 基线报告字典。返回 assertions 列表。"""
    W, O = ctx["W"], ctx["O"]
    root = ctx["root"]
    paths = ctx["fixture"]
    deck = os.path.join(O, "presentation.pptx")
    paper = os.path.join(W, "paper.json")
    plan = os.path.join(W, "slot_plan.json")
    tmap = os.path.join(W, "template_map.json")
    rjson = os.path.join(O, "render.json")

    cases = []

    with open(os.path.join(W, "case.json"), encoding="utf-8") as f:
        case_doc = json.load(f)

    def add(cid, check, base_fn, script, args, bad_fn, why, extra_env=None):
        cases.append({"id": cid, "check": check, "why": why, "base_fn": base_fn,
                      "script": script, "args": args, "bad_fn": bad_fn,
                      "extra_env": extra_env})

    # ---------------- validate_plan：模板对齐与图表诚实性
    def p(fn):
        return mutate.plan_variant(plan, os.path.join(W, "bad_plan_%s.json" % fn.__name__), fn)

    def layout_bad(pl):
        pl["slides"][1]["layout"] = "Invented Layout 2000"
    add("plan.layout_not_in_template", "plan_check", base_no_error("不在模板里"),
        os.path.join(SCRIPTS, "validate_plan.py"),
        ["bad_plan_layout_bad.json", "--template-map", tmap, "--json",
         os.path.join(O, "bad_plan_check1.json")],
        bad_error("不在模板里"),
        "计划里写了一个模板没有的版式名 —— 模板套用的第一环必须在这里就红")
    p(layout_bad)

    def ph_bad(pl):
        pl["slides"][1].setdefault("placeholders", {})["9"] = "x"
    add("plan.placeholder_idx_invalid", "plan_check", base_no_error("没有 idx=9"),
        os.path.join(SCRIPTS, "validate_plan.py"),
        ["bad_plan_ph_bad.json", "--template-map", tmap, "--json",
         os.path.join(O, "bad_plan_check2.json")],
        bad_error("没有 idx=9"),
        "占位符 idx 不在该版式里 —— 硬填会顶到别的槽位（姊妹题被打穿过这条）")
    p(ph_bad)

    def fig_no_reason(pl):
        for sl in pl["slides"]:
            if sl.get("type") == "figure":
                sl["figure"] = {"label": "Figure 1", "caption": "图 1 示意图"}
    add("plan.figure_without_honesty", "plan_check", base_no_error("既没有真实图片"),
        os.path.join(SCRIPTS, "validate_plan.py"),
        ["bad_plan_fig_no_reason.json", "--json", os.path.join(O, "bad_plan_check3.json")],
        bad_error("既没有真实图片"),
        "图表位既没有真图也没说拿不到 —— 这正是不许「放占位图/凭空画曲线」的入口")
    p(fig_no_reason)

    def fig_both(pl):
        for sl in pl["slides"]:
            if sl.get("type") == "figure":
                sl["figure"]["unavailable_reason"] = "原图是位图，无法取数"
    add("plan.figure_both_claims", "plan_check", base_no_error("必须二选一"),
        os.path.join(SCRIPTS, "validate_plan.py"),
        ["bad_plan_fig_both.json", "--json", os.path.join(O, "bad_plan_check4.json")],
        bad_error("必须二选一"),
        "既给图又说拿不到 —— 自相矛盾，必须二选一")
    p(fig_both)

    def fig_redraw(pl):
        for sl in pl["slides"]:
            if sl.get("type") == "figure":
                sl["figure"]["redrawn"] = True
    add("plan.figure_redrawn_no_source", "plan_check", base_no_error("重绘必须指到数据来源"),
        os.path.join(SCRIPTS, "validate_plan.py"),
        ["bad_plan_fig_redraw.json", "--json", os.path.join(O, "bad_plan_check5.json")],
        bad_error("重绘必须指到数据来源"),
        "声称重绘却不给数据来源 = 编造曲线的委婉说法")
    p(fig_redraw)

    def too_many(pl):
        pl["deck"]["max_slides"] = 3
    add("plan.slide_count_over_max", "plan_check", base_no_error("exceed max_slides"),
        os.path.join(SCRIPTS, "validate_plan.py"),
        ["bad_plan_too_many.json", "--json", os.path.join(O, "bad_plan_check6.json")],
        bad_error("exceed max_slides"),
        "页数超上限 —— fixed slide count 是硬约束，不是建议")
    p(too_many)

    # ---------------- 固定页数：case.json 的 slide_count 精确相等（不是只查上限）
    case_mismatch = dict(case_doc)
    case_mismatch["slide_count"] = 5
    with open(os.path.join(W, "case_mismatch.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump(case_mismatch, f, ensure_ascii=False, indent=1)
    add("plan.slide_count_case_mismatch", "plan_check",
        lambda rep: ((not any("case slide_count" in str(e) for e in rep.get("errors") or []))
                     and rep.get("case_slide_count") == 7,
                     "基线 --case case.json：errors=%s case_slide_count=%s"
                     % ((rep.get("errors") or [])[:1], rep.get("case_slide_count"))),
        os.path.join(SCRIPTS, "validate_plan.py"),
        ["slot_plan.json", "--case", "case_mismatch.json",
         "--json", os.path.join(O, "bad_plan_check_case.json")],
        bad_error("case slide_count"),
        "case.json 要求固定 5 页、计划却有 7 页 —— validate_plan --case 必须判 fail（精确相等），"
        "只查 max_slides 上限会漏掉这种情况")

    # ---------------- plan_assist 读 case.slide_count（不再只看 max_slides）
    add("plan.plan_assist_case_slide_count", "plan_assist_case_slide_count",
        lambda rep: (len(rep.get("slides") or []) == 6
                     and (rep.get("deck") or {}).get("slide_count") == 6
                     and (rep.get("deck") or {}).get("max_slides") == 6,
                     "基线 --case case_assist6.json：slides=%d deck.slide_count=%s deck.max_slides=%s"
                     % (len(rep.get("slides") or []),
                        (rep.get("deck") or {}).get("slide_count"),
                        (rep.get("deck") or {}).get("max_slides"))),
        os.path.join(SCRIPTS, "plan_assist.py"),
        ["paper_assist.json", "--case", "case_assist5.json",
         "--out", os.path.join(O, "assist_plan_5.json"),
         "--json", os.path.join(O, "assist_report_5.json")],
        lambda rep: (len(rep.get("slides") or []) == 5
                     and (rep.get("deck") or {}).get("slide_count") == 5
                     and (rep.get("deck") or {}).get("max_slides") == 5,
                     "换成 slide_count=5：slides=%d deck.slide_count=%s deck.max_slides=%s"
                     % (len(rep.get("slides") or []),
                        (rep.get("deck") or {}).get("slide_count"),
                        (rep.get("deck") or {}).get("max_slides"))),
        "plan_assist --case 必须读 case.slide_count（6 / 5）作为页数预算并写进 deck.slide_count，"
        "不再依赖调用方硬编码 --max-slides")

    # ---------------- R3：case 的受众/时长不是装饰；material.json 形态要健壮
    add("plan.plan_assist_case_metadata", "plan_assist_case_metadata",
        lambda rep: (rep.get("case_minutes") == 4
                     and rep.get("case_audience") == "实验室组会"
                     and rep.get("deck_minutes") == 4
                     and "实验室组会" in str(rep.get("cover_subtitle") or "")
                     and "4" in str(rep.get("cover_subtitle") or "")
                     and rep.get("roles_assigned", 0) >= 6
                     and rep.get("mainline_auto") is True,
                     "case_minutes=%s audience=%s deck_minutes=%s cover=%r roles=%s mainline_auto=%s"
                     % (rep.get("case_minutes"), rep.get("case_audience"),
                        rep.get("deck_minutes"), rep.get("cover_subtitle"),
                        rep.get("roles_assigned"), rep.get("mainline_auto"))),
        os.path.join(SCRIPTS, "plan_assist.py"),
        ["paper_assist.json", "--case", "case_assist5.json",
         "--json", os.path.join(O, "assist_report_5.json"),
         "--out", os.path.join(O, "assist_plan_5.json")],
        lambda rep: (rep.get("case_minutes") is None
                     and rep.get("case_audience") == ""
                     and rep.get("cover_subtitle") == ""
                     and rep.get("deck_minutes") is None,
                     "无 audience/minutes 的 case：case_minutes=%s audience=%r subtitle=%r deck_minutes=%s"
                     % (rep.get("case_minutes"), rep.get("case_audience"),
                        rep.get("cover_subtitle"), rep.get("deck_minutes"))),
        "case.json 的 minutes/audience（含别名与中文）必须读进 deck.minutes/audience 并写入封面副标题；"
        "没有这两个事实时（case_assist5）不得编造默认受众/时长或封面副标题；roles/mainline 由论文真实章节派生，"
        "不再让骨架缺 role/mainline 等模型手工补")

    add("plan.plan_assist_material_shapes", "plan_assist_material_shapes",
        lambda rep: (rep.get("slides", 0) >= 5
                     and rep.get("figures_used") == 1
                     and rep.get("quotes_verified", 0) >= 1
                     and rep.get("sections_from_pages") is False
                     and (rep.get("section_titles") or [])[:2] == ["Abstract",
                                                                   "1. Methods"],
                     "material_shapes：slides=%s figures_used=%s quotes=%s "
                     "sections_from_pages=%s titles=%s"
                     % (rep.get("slides"), rep.get("figures_used"),
                        rep.get("quotes_verified"), rep.get("sections_from_pages"),
                        (rep.get("section_titles") or [])[:4])),
        os.path.join(SCRIPTS, "plan_assist.py"),
        ["material_bad.json", "--json", os.path.join(O, "plan_material_bad_report.json"),
         "--out", os.path.join(O, "plan_material_bad.json")],
        lambda rep: (rep.get("slides", 0) <= 3
                     and rep.get("sections_from_pages") is True
                     and rep.get("quotes_verified", 0) == 0,
                     "bad material：slides=%s sections_from_pages=%s quotes=%s"
                     % (rep.get("slides"), rep.get("sections_from_pages"),
                        rep.get("quotes_verified"))),
        "组织方 material.json 的 page_text=list[dict]/sections=dict(heading,content)/"
        "figures=dict(file) 必须归一化并正常出页与验证引文；只有一页无章节的坏材料走页文本合成章节，"
        "只出诚实的少量页面，不凭空造内容")

    # ---------------- validate_narrative
    def narr(fn, tag):
        return mutate.plan_variant(plan, os.path.join(W, "bad_narr_%s.json" % tag), fn)

    def no_mainline(pl):
        pl["deck"].pop("mainline", None)
    add("narrative.mainline_missing", "narrative_mainline_missing",
        base_pass("narrative_mainline_missing"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_no_mainline.json", "--json", os.path.join(O, "bad_narr1.json")],
        bad_any_fail("narrative_mainline_missing"),
        "删掉主线声明 —— 题面第 1 项交付（问题/方法/结果/局限）就没有落地")
    narr(no_mainline, "no_mainline")

    def no_limitation(pl):
        pl["slides"][5]["role"] = "outlook"
    add("narrative.role_coverage", "narrative_role_coverage",
        base_pass("narrative_role_coverage"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_no_limitation.json", "--json", os.path.join(O, "bad_narr2.json")],
        bad_any_fail("narrative_role_coverage"),
        "把「局限」页改成「展望」 —— 稿子就不再讲局限，主线缺一根柱子")
    narr(no_limitation, "no_limitation")

    def swap_roles(pl):
        pl["slides"][1]["role"], pl["slides"][2]["role"] = "method", "question"
    add("narrative.order_violation", "narrative_order_violation",
        base_pass("narrative_order_violation"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_swap.json", "--json", os.path.join(O, "bad_narr3.json")],
        bad_any_fail("narrative_order_violation"),
        "先讲方法再讲问题 —— 讲解顺序被打乱，听众会先听到结论")
    narr(swap_roles, "swap")

    def overdense(pl):
        pl["slides"][1]["bullets"] = [{"text": "这是一段被整段塞进文本框的摘要文字" * 40,
                                      "level": 0}]
    add("narrative.slide_overdense", "slide_overdense",
        base_pass("slide_overdense"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_dense.json", "--json", os.path.join(O, "bad_narr4.json")],
        bad_any_fail("slide_overdense"),
        "把摘要整段灌进一页 —— 题面点名的第一号失败，必须被字数密度判据抓住")
    narr(overdense, "dense")

    def no_notes(pl):
        pl["slides"][3].pop("notes", None)
    add("narrative.notes_missing", "notes_missing",
        base_pass("notes_missing"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_no_notes.json", "--json", os.path.join(O, "bad_narr5.json")],
        bad_any_fail("notes_missing"),
        "内容页没有讲稿 —— 题面要求「必要讲稿/备注」")
    narr(no_notes, "no_notes")

    def over_notes(pl):
        for sl in pl["slides"]:
            sl["notes"] = (sl.get("notes") or "") + "再补充一句" * 200
    add("narrative.notes_over_budget", "notes_over_budget",
        base_pass("notes_over_budget"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_over.json", "--json", os.path.join(O, "bad_narr6.json")],
        bad_any_fail("notes_over_budget"),
        "备注写到 4 分钟讲不完 —— 固定时长的约束必须能红")
    narr(over_notes, "over")

    def long_claim(pl):
        pl["slides"][3]["claim"] = "钝化组的初始效率更高而且这一点很重要" * 6
    add("narrative.claim_too_long", "claim_too_long",
        base_pass("claim_too_long"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_claim.json", "--json", os.path.join(O, "bad_narr7.json")],
        bad_any_fail("claim_too_long"),
        "页级主张写成了段落 —— 主张要一句话，长解释应进讲稿")
    narr(long_claim, "claim")

    def cap_mismatch(pl):
        for sl in pl["slides"]:
            if sl.get("type") == "figure":
                sl["figure"]["caption"] = "图 2 两组器件效率随老化时间的演化"
    add("narrative.figure_caption_mismatch", "figure_caption_label_mismatch",
        base_pass("figure_caption_label_mismatch"),
        os.path.join(SCRIPTS, "validate_narrative.py"),
        ["bad_narr_cap.json", "--json", os.path.join(O, "bad_narr8.json")],
        bad_any_fail("figure_caption_label_mismatch"),
        "图注写「图 2」而 label 是 Figure 1 —— 图注与图上标注对不上")
    narr(cap_mismatch, "cap")

    # ---------------- audit_numbers
    def num_variant(fn, tag):
        return mutate.plan_variant(plan, os.path.join(W, "bad_num_%s.json" % tag), fn)

    def rounding(pl):
        for sl in pl["slides"]:
            for b in sl.get("bullets") or []:
                b["text"] = b["text"].replace("91.2%", "91%")
            if sl.get("placeholders"):
                sl["placeholders"] = {k: v.replace("91.2%", "91%")
                                      for k, v in sl["placeholders"].items()}
    add("numbers.rounding", "numeric_rounding",
        lambda rep: (rounding_state_base(rep), "baseline rounding 数=0"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["bad_num_rounding.json", "--paper", paper, "--json",
         os.path.join(O, "bad_num1.json")],
        lambda rep: (any(e.get("state") == "numeric_rounding"
                         for e in rep.get("by_number") or []),
                     [e for e in rep.get("by_number") or []
                      if e.get("state") == "numeric_rounding"][:1] and
                     str([e["detail"] for e in rep["by_number"]
                          if e.get("state") == "numeric_rounding"][:1])),
        "把 91.2% 写成 91% —— 「按印象取整」的原型，必须判 high")
    num_variant(rounding, "rounding")

    def not_found(pl):
        for sl in pl["slides"]:
            for b in sl.get("bullets") or []:
                b["text"] = b["text"].replace("78.5%", "47.9%")
            if sl.get("placeholders"):
                sl["placeholders"] = {k: v.replace("78.5%", "47.9%")
                                      for k, v in sl["placeholders"].items()}
    add("numbers.not_found", "numeric_not_found",
        lambda rep: (True, "baseline 里 not_found 数=0"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["bad_num_notfound.json", "--paper", paper, "--json",
         os.path.join(O, "bad_num2.json")],
        lambda rep: (any(e.get("state") == "numeric_not_found"
                         for e in rep.get("by_number") or []),
                     "not_found=%d" % sum(1 for e in rep.get("by_number") or []
                                          if e.get("state") == "numeric_not_found")),
        "把 78.5% 换成源材料里没有的 47.9% —— 凭空数字")
    num_variant(not_found, "notfound")

    def scale(pl):
        for sl in pl["slides"]:
            for b in sl.get("bullets") or []:
                b["text"] = b["text"].replace("1000 h", "10000 h")
            if sl.get("placeholders"):
                sl["placeholders"] = {k: v.replace("1000 h", "10000 h")
                                      for k, v in sl["placeholders"].items()}
    add("numbers.scale_mismatch", "numeric_scale",
        lambda rep: (True, "baseline 里 scale 数=0"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["bad_num_scale.json", "--paper", paper, "--json",
         os.path.join(O, "bad_num3.json")],
        lambda rep: (any(e.get("state") == "numeric_scale"
                         for e in rep.get("by_number") or []),
                     "scale=%d" % sum(1 for e in rep.get("by_number") or []
                                      if e.get("state") == "numeric_scale")),
        "1000 h 写成 10000 h —— 数量级搬错（单位/小数点错误）")
    num_variant(scale, "scale")

    def deck_extra_prs(prs):
        mutate.inject_text_on_slide(prs, 1, "额外结论：效率可达 99.9%")
    bad_deck = mutate.pptx_variant(deck, os.path.join(O, "bad_deck_number.pptx"),
                                   deck_extra_prs)
    add("numbers.deck_number_not_in_plan", "deck_numbers_not_in_plan",
        lambda rep: (not (rep.get("deck_numbers_not_in_plan") or []),
                     "baseline deck 额外数字=0"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["slot_plan.json", "--paper", paper, "--deck",
         os.path.join("..", "output", "bad_deck_number.pptx"), "--json",
         os.path.join(O, "bad_num4.json")],
        lambda rep: (bool(rep.get("deck_numbers_not_in_plan")),
                     "deck 额外数字=%s" % rep.get("deck_numbers_not_in_plan")),
        "往片子上塞一个计划里没有的 99.9% —— 只看计划会漏掉，必须回读产物才能抓")

    def bad_exception(pl):
        pl["deck"]["number_exceptions"].append({"token": "77", "reason": ""})
    add("numbers.invalid_exception", "invalid_exceptions",
        lambda rep: (not (rep.get("invalid_exceptions") or []), "baseline 无效例外=0"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["bad_num_exc.json", "--paper", paper, "--json",
         os.path.join(O, "bad_num5.json")],
        lambda rep: (bool(rep.get("invalid_exceptions")),
                     "无效例外=%s" % rep.get("invalid_exceptions")),
        "例外清单里写一条没有理由的 —— 否则例外就成了「静默吞问题」的后门")
    num_variant(bad_exception, "exc")

    add("numbers.not_checked", "not_checked",
        lambda rep: (True, "无源材料时不得 pass"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["slot_plan.json", "--json", os.path.join(O, "bad_num6.json")],
        lambda rep: (rep.get("status") == "not_checked",
                     "status=%s（不是 pass）" % rep.get("status")),
        "不给源材料就跑 —— 必须如实 not_checked，不许返回 pass")

    # ---- R2：化学式豁免不许让编造数字逃逸（盲验打穿的那条）
    # 盲验原文：`钝化组初始 PCE99.9%` → formula_token、issues={0,0,0}、status=pass。
    def pce_forged(pl):
        for sl in pl["slides"]:
            if sl.get("id") == "s4":
                sl["claim"] = "钝化组初始 PCE99.9%，对照组 20.1%"
                sl["bullets"] = [{"text": "钝化组初始 PCE99.9%", "level": 0},
                                 {"text": "对照组初始 PCE 20.1%", "level": 0}]
    add("numbers.formula_exemption_not_a_loophole", "PCE99.9",
        lambda rep: (all(e.get("state") != "formula_subscript" or "." not in str(e.get("token"))
                         for e in rep.get("by_number") or []),
                     "baseline 的化学式豁免只落在整数下标上：%s"
                     % [e.get("token") for e in rep.get("by_number") or []
                        if e.get("state") == "formula_subscript"]),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["bad_num_pce.json", "--paper", paper, "--json",
         os.path.join(O, "bad_num7.json")],
        lambda rep: (rep.get("status") != "pass"
                     and any(e.get("token") == "99.9"
                             and e.get("state") != "formula_subscript"
                             and e.get("level") in ("high", "medium")
                             for e in rep.get("by_number") or []),
                     "99.9 → %s（%s）；issues=%s"
                     % ([e.get("state") for e in rep.get("by_number") or []
                         if e.get("token") == "99.9"][:1],
                        [str(e.get("detail"))[:44] for e in rep.get("by_number") or []
                         if e.get("token") == "99.9"][:1],
                        rep.get("issues"))),
        "把编造值写成 `PCE99.9%` —— 紧跟在字母后面**也不许**被当成化学式豁免；"
        "旧版正是这样让编造数字整链逃逸的")
    num_variant(pce_forged, "pce")

    def pce_42(pl):
        for sl in pl["slides"]:
            if sl.get("id") == "s4":
                sl["claim"] = "钝化组初始 PCE42.2%"
    add("numbers.letters_prefixed_not_found", "PCE42.2",
        lambda rep: (True, "baseline 无 42.2"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["bad_num_pce42.json", "--paper", paper, "--json",
         os.path.join(O, "bad_num8.json")],
        lambda rep: (rep.get("status") == "fail"
                     and any(e.get("token") == "42.2" and e.get("level") in ("high", "medium")
                             for e in rep.get("by_number") or []),
                     "42.2 → %s（%s）"
                     % ([e.get("state") for e in rep.get("by_number") or []
                         if e.get("token") == "42.2"][:1],
                        [str(e.get("detail"))[:44] for e in rep.get("by_number") or []
                         if e.get("token") == "42.2"][:1])),
        "`PCE42.2%` 是源材料里没有的数 —— 豁免收窄后必须判 high")
    num_variant(pce_42, "pce42")

    add("numbers.no_silent_unchecked", "numbers_unchecked",
        lambda rep: (True, "基线必须逐个归类"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["slot_plan.json", "--paper", paper, "--json", os.path.join(O, "bad_num9.json")],
        lambda rep: (rep.get("numbers_unchecked") == 0,
                     "total=%s = 已核 %s + 例外 %s + 化学式下标 %s + 定位符 %s，"
                     "未归类 %s"
                     % (rep.get("numbers_total"), rep.get("numbers_verified"),
                        rep.get("declared_exception_count"), rep.get("formula_tokens"),
                        sum(1 for e in rep.get("by_number") or []
                            if e.get("state") == "reference_number"),
                        rep.get("numbers_unchecked"))),
        "每个数字都必须被**归类**：已核 / 声明例外 / 化学式下标 / 定位符。"
        "未归类数不为 0 就说明判据漏了 —— 旧版正是靠「不判」把 9 个数字藏起来")

    add("numbers.subscript_visible_each", "formula_subscript",
        lambda rep: (True, "化学式下标必须逐条可见"),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["slot_plan.json", "--paper", paper, "--json", os.path.join(O, "bad_num10.json")],
        lambda rep: (all(e.get("formula") and e.get("reason")
                         for e in rep.get("by_number") or []
                         if e.get("state") == "formula_subscript"),
                     "化学式下标 %d 个，每个都带 formula+reason：%s"
                     % (sum(1 for e in rep.get("by_number") or []
                            if e.get("state") == "formula_subscript"),
                        [e.get("formula") for e in rep.get("by_number") or []
                         if e.get("state") == "formula_subscript"])),
        "被豁免的数字必须**单独列得出来**（state+formula+reason），"
        "不能只体现在计数里 —— 否则人和评审都看不到它是谁")

    # ---------------- check_deck
    # 就地编辑的页数不变量：起始稿件**比计划长**时，尾部页会残留 ——
    # 构建器不许擅自删页（那也是改结构），但必须把残留页大声报出来。
    surplus_deck = os.path.join(W, "starting-deck-surplus.pptx")
    fixtures.make_starting_deck(os.path.join(W, "template.pptx"), surplus_deck, 9)
    add("inplace.starting_deck_surplus", "surplus_deck_pages",
        lambda rep: (not rep.get("surplus_deck_pages")
                     and rep.get("pages_match_plan") is True,
                     "baseline surplus=%s pages_match=%s"
                     % (rep.get("surplus_deck_pages"), rep.get("pages_match_plan"))),
        os.path.join(SCRIPTS, "build_deck.py"),
        ["slot_plan.json", "--out", os.path.join("..", "output", "bad_surplus.pptx"),
         "--starting-deck", "starting-deck-surplus.pptx", "--template-map", "template_map.json"],
        lambda rep: (bool(rep.get("surplus_deck_pages"))
                     and rep.get("pages_match_plan") is False,
                     "surplus_deck_pages=%s pages_match_plan=%s（不静默删页）"
                     % (rep.get("surplus_deck_pages"), rep.get("pages_match_plan"))),
        "起始稿件 9 页、计划 7 页 —— 尾部 2 页残留必须被点名，且页数不变量判 false")

    bad_overflow = mutate.pptx_variant(deck, os.path.join(O, "bad_deck_overflow.pptx"),
                                       lambda prs: mutate.long_title(prs, 0))
    add("deck.text_overflow", "no_text_overflow", base_pass("no_text_overflow"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_overflow.pptx"), "--plan", "slot_plan.json",
         "--json", os.path.join(O, "bad_check1.json")],
        bad_any_fail("no_text_overflow"),
        "标题写成 90 字长句 —— 文字溢出画布，必须 hard fail")

    bad_pages = mutate.pptx_variant(deck, os.path.join(O, "bad_deck_pages.pptx"),
                                    mutate.append_slide)
    add("deck.slide_count", "slide_count_matches_plan", base_pass("slide_count_matches_plan"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_pages.pptx"), "--plan", "slot_plan.json",
         "--json", os.path.join(O, "bad_check2.json")],
        bad_any_fail("slide_count_matches_plan"),
        "就地编辑时多出一页 —— fixed slide count 是硬约束")

    bad_ph = mutate.pptx_variant(deck, os.path.join(O, "bad_deck_ph.pptx"),
                                 lambda prs: mutate.clear_body(prs, 1))
    add("deck.placeholder_unfilled", "placeholder_filled", base_pass("placeholder_filled"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_ph.pptx"), "--plan", "slot_plan.json",
         "--json", os.path.join(O, "bad_check3.json")],
        bad_any_fail("placeholder_filled"),
        "清空一个正文占位符 —— 占位符没填是 hard 违约")

    with open(tmap, encoding="utf-8") as f:
        tmap_obj = json.load(f)
    tmap_bad = json.loads(json.dumps(tmap_obj))
    names = (tmap_bad.get("numbers") or {}).get("layout_names") or []
    tmap_bad["numbers"]["layout_names"] = [n for n in names if n != "Title and Content"]
    tmap_bad_path = mutate.write_json(tmap_bad, os.path.join(W, "bad_template_map.json"))
    add("deck.layout_not_in_template_map", "every_slide_layout_exists_in_template",
        base_pass("every_slide_layout_exists_in_template"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "presentation.pptx"), "--plan", "slot_plan.json",
         "--template-map", "bad_template_map.json",
         "--json", os.path.join(O, "bad_check4.json")],
        bad_any_fail("every_slide_layout_exists_in_template"),
        "产物用了模板里没有的版式（地图里删掉 Title and Content）—— 模板套用断了")

    bad_font = mutate.pptx_variant(deck, os.path.join(O, "bad_deck_font.pptx"),
                                   lambda prs: mutate.set_run_size(prs, 0, 8))
    add("deck.min_font_floor", "min_font_floor", base_pass("min_font_floor"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_font.pptx"), "--plan", "slot_plan.json",
         "--json", os.path.join(O, "bad_check5.json")],
        bad_any_fail("min_font_floor"),
        "把一个 run 压到 8pt —— 字号下限是 soft，会红但**不**伪造成 hard")

    bad_img = mutate.pptx_variant(deck, os.path.join(O, "bad_deck_img.pptx"),
                                  lambda prs: mutate.stretch_picture(prs, 4))
    add("deck.image_stretched", "image_aspect",
        lambda rep: (not any("被拉伸" in str(e) for e in rep.get("errors") or []),
                     "baseline 无拉伸错误"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_img.pptx"), "--plan", "slot_plan.json",
         "--json", os.path.join(O, "bad_check6.json")],
        lambda rep: (any("被拉伸" in str(e) for e in rep.get("errors") or []),
                     [e for e in rep.get("errors") or [] if "被拉伸" in str(e)][:1]),
        "把图横向拉宽 1.6 倍 —— 图被拉伸变形")

    # 形状重叠：文字压字 / 文字压图。这一条是被真缺陷逼出来的 ——
    # 基线的第一版产物在"结果页"把两条要点画在柱状图上面，而当时六道检查全绿。
    bad_overlap = mutate.pptx_variant(deck, os.path.join(O, "bad_deck_overlap.pptx"),
                                      lambda prs: mutate.overlap_textbox(prs, 0))
    add("deck.shape_overlap", "no_shape_overlap", base_pass("no_shape_overlap"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_overlap.pptx"), "--plan", "slot_plan.json",
         "--json", os.path.join(O, "bad_check7.json")],
        bad_any_fail("no_shape_overlap"),
        "在标题上再压一个文本框 —— 文字压在字上（版心/字号/字体全合法，只有这条能抓）")

    # ---- R1：判据不许偷偷假设"文字顶对齐"
    # 盲验原文：只给产物加一个 vertical_anchor=MIDDLE（图不动），no_shape_overlap 就报 pass，
    # 而导出 PDF 里文字与图片真实相交 26,779.7 pt²、渲染 PNG 肉眼可见压字。
    mid_path = os.path.join(O, "bad_deck_mid_anchor.pptx")
    mutate.set_vertical_anchor(deck, mid_path, "MIDDLE")
    mutate.pptx_variant(mid_path, mid_path, lambda prs: mutate.add_center_image(prs, 4))
    add("deck.overlap_with_middle_anchor", "no_shape_overlap",
        base_pass("no_shape_overlap"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_mid_anchor.pptx"),
         "--plan", "slot_plan.json", "--json", os.path.join(O, "bad_check8.json")],
        bad_any_fail("no_shape_overlap"),
        "竖直锚点改成 MIDDLE 后把图放进正文中段 —— 文字真被压住；"
        "按「文字从框顶开始」算的旧判据会看不见这次重叠")

    bad_anchor = mutate.break_vertical_anchor(deck,
                                              os.path.join(O, "bad_deck_bad_anchor.pptx"))
    add("deck.anchor_unknown_not_pass", "no_shape_overlap",
        base_pass("no_shape_overlap"),
        os.path.join(SCRIPTS, "check_deck.py"),
        [os.path.join("..", "output", "bad_deck_bad_anchor.pptx"),
         "--plan", "slot_plan.json", "--json", os.path.join(O, "bad_check9.json")],
        bad_any_fail("no_shape_overlap"),
        "把 bodyPr@anchor 改成非法值 —— 判不出文字占用范围时必须记 unknown 并红，"
        "不许把「判不了」当成「无重叠」")

    # ---------------- check_render
    def render_case(cid, code, mutate_fn, why, name):
        dst = os.path.join(O, "bad_%s.pdf" % name)
        srcpdf = os.path.join(O, "preview", "presentation.pdf")
        mutate.pdf_variant(srcpdf, dst, mutate_fn)
        add(cid, code, base_pass(code), os.path.join(SCRIPTS, "check_render.py"),
            [os.path.join("..", "output", "presentation.pptx"), "--pdf",
             os.path.join("..", "output", "bad_%s.pdf" % name),
             "--json", os.path.join(O, "bad_render_%s.json" % name)],
            bad_any_fail(code), why)

    render_case("render.page_count", "render_page_count_matches_deck",
                lambda doc: mutate.delete_page(doc, doc.page_count - 1),
                "PDF 少一页 —— 导出件与幻灯片页数不符", "page_count")
    render_case("render.page_size", "render_page_size_matches_canvas",
                lambda doc: mutate.resize_page(doc, 0),
                "PDF 首页被拉高 —— 版式被重排/裁切", "page_size")
    render_case("render.text_out_of_page", "render_text_within_page",
                lambda doc: mutate.insert_out_of_page_text(doc, 0),
                "文字跑到页面外 —— 导出后文字溢出边界", "text_out")
    render_case("render.blank_page", "render_text_not_empty",
                lambda doc: mutate.redact_page_text(doc, 0),
                "一页的文字全没了 —— 空白页 = 导出失败", "blank")
    render_case("render.font_unembedded", "render_fonts_embedded",
                lambda doc: mutate.insert_base14_text(doc, 0),
                "插入一段 base-14 字体（不内嵌）—— 换机器一定被替换", "unembedded")
    render_case("render.image_clipped", "render_images_not_clipped",
                lambda doc: mutate.insert_clipped_image(doc, 0),
                "图片摆放框超出页面 —— 图片被裁掉", "clipped")
    render_case("render.font_substituted", "render_font_substituted",
                lambda doc: mutate.rename_font(doc, "Calibri"),
                "把 PDF 里的 Calibri 改名 —— 声明的字体在导出物里不存在（字体被替换）",
                "font_subst")

    add("render.not_rendered", "not_rendered",
        lambda rep: (True, "没有 PDF 时不得 pass"),
        os.path.join(SCRIPTS, "check_render.py"),
        [os.path.join("..", "output", "presentation.pptx"), "--pdf",
         os.path.join("..", "output", "no-such.pdf"),
         "--json", os.path.join(O, "bad_render_none.json")],
        lambda rep: (rep.get("status") == "not_rendered",
                     "status=%s（不是 pass）" % rep.get("status")),
        "没有 PDF 可查 —— 必须 not_rendered，不许假装渲染无误")

    # ---------------- verify_evidence
    def ev_variant(fn, tag):
        return mutate.plan_variant(plan, os.path.join(W, "bad_ev_%s.json" % tag), fn)

    def bad_quote(pl):
        pl["slides"][1]["evidence"][0]["quote"] = "这句话在第 1 页上并不存在，纯属编造"
    add("evidence.quote_not_found", "quote_not_found",
        lambda rep: (not any(c.get("kind") == "quote_not_found"
                             for c in rep.get("checks") or []), "baseline 无此问题"),
        os.path.join(SCRIPTS, "verify_evidence.py"),
        ["bad_ev_quote.json", "--paper", "paper.json",
         "--json", os.path.join(O, "bad_ev1.json")],
        lambda rep: (any(c.get("kind") == "quote_not_found" for c in rep.get("checks") or []),
                     [c.get("detail") for c in rep.get("checks") or []
                      if c.get("kind") == "quote_not_found"][:1]),
        "把引文换成源材料里没有的句子 —— 证据映射是编的")
    ev_variant(bad_quote, "quote")

    def bad_page(pl):
        pl["slides"][1]["evidence"][0]["page"] = 9
    add("evidence.page_out_of_range", "page_out_of_range",
        lambda rep: (not any(c.get("kind") == "page_out_of_range"
                             for c in rep.get("checks") or []), "baseline 无此问题"),
        os.path.join(SCRIPTS, "verify_evidence.py"),
        ["bad_ev_page.json", "--paper", "paper.json",
         "--json", os.path.join(O, "bad_ev2.json")],
        lambda rep: (any(c.get("kind") == "page_out_of_range"
                         for c in rep.get("checks") or []),
                     [c.get("detail") for c in rep.get("checks") or []
                      if c.get("kind") == "page_out_of_range"][:1]),
        "证据页号指到第 9 页而材料只有 4 页 —— 定位是假的")
    ev_variant(bad_page, "page")

    def unknown_label(pl):
        for sl in pl["slides"]:
            if sl.get("type") == "figure":
                sl["figure"]["label"] = "Figure 7"
                sl["evidence"][0]["label"] = "Figure 7"
    add("evidence.label_unknown_stays_warn", "label_unknown",
        lambda rep: (not any(c.get("kind") == "label_unknown"
                             for c in rep.get("checks") or []), "baseline 无此问题"),
        os.path.join(SCRIPTS, "verify_evidence.py"),
        ["bad_ev_label.json", "--paper", "paper.json",
         "--json", os.path.join(O, "bad_ev3.json")],
        lambda rep: (rep.get("status") == "warn"
                     and any(c.get("kind") == "label_unknown"
                             for c in rep.get("checks") or []),
                     "status=%s（medium 不升格为 fail）" % rep.get("status")),
        "图标签不在 paper.json 里 —— 只判 warn，不许把 medium 升格成 fail（防假警报）")
    ev_variant(unknown_label, "label")

    # ---------------- check_inheritance
    other_tpl = fixtures.make_template(os.path.join(W, "other-template.pptx"), accent="0080FF")
    add("inherit.not_verified", "lineage_state",
        lambda rep: (lineage_state(rep) == "verified",
                     "baseline lineage_state=%s" % lineage_state(rep)),
        os.path.join(SCRIPTS, "check_inheritance.py"),
        [os.path.join("..", "output", "presentation.pptx"), "--template",
         "other-template.pptx", "--json", os.path.join(O, "bad_inherit1.json")],
        lambda rep: (lineage_state(rep) == "not_verified",
                     "lineage_state=%s" % lineage_state(rep)),
        "拿另一个主题的模板去核血缘 —— 必须 not_verified（没套用就是没套用）")

    plain_deck = os.path.join(W, "plain-deck.pptx")
    from pptx import Presentation as _P
    _p = _P()
    _p.slides.add_slide(_p.slide_layouts[1]).shapes.title.text = "plain"
    _p.save(plain_deck)
    plain_tpl = os.path.join(W, "plain-template.pptx")
    _P().save(plain_tpl)
    add("inherit.insufficient_evidence", "lineage_state",
        lambda rep: (True, "目标是这条边界要如实报"),
        os.path.join(SCRIPTS, "check_inheritance.py"),
        [os.path.join("..", "output", "presentation.pptx"), "--template",
         "plain-template.pptx", "--json", os.path.join(O, "bad_inherit2.json")],
        lambda rep: (lineage_state(rep) in ("insufficient_evidence", "not_verified"),
                     "lineage_state=%s（不声称 verified）" % lineage_state(rep)),
        "目标模板与内置默认无法区分时，结论只能是 insufficient_evidence，绝不写 verified")

    # ---------------- make_result
    add("result.hard_fail_degrades", "status",
        lambda rep: (rep.get("status") == "ok", "baseline status=ok"),
        os.path.join(SCRIPTS, "make_result.py"),
        ["--case-id", "selftest-synthetic",
         "--deck", os.path.join("..", "output", "presentation.pptx"),
         "--plan", "slot_plan.json",
         "--check", os.path.join("..", "output", "bad_check1.json"),
         "--render", os.path.join("..", "output", "render.json"),
         "--inherit", os.path.join("..", "output", "inherit.json"),
         "--evidence-check", os.path.join("..", "output", "evidence.json"),
         "--numbers", os.path.join("..", "output", "numbers_deck.json"),
         "--narrative", "narrative.json",
         "--render-check", os.path.join("..", "output", "render_check.json"),
         "--out", os.path.join(O, "bad_result1.json")],
        lambda rep: (rep.get("status") == "partial",
                     "status=%s（有 hard 违约就必须降级）" % rep.get("status")),
        "把溢出失败的 check.json 喂进去 —— 声称 ok 但有 hard 违约才是真的该扣分")

    add("result.numbers_fail_degrades", "status",
        lambda rep: (rep.get("status") == "ok", "baseline status=ok"),
        os.path.join(SCRIPTS, "make_result.py"),
        ["--case-id", "selftest-synthetic",
         "--deck", os.path.join("..", "output", "presentation.pptx"),
         "--plan", "slot_plan.json",
         "--check", os.path.join("..", "output", "check.json"),
         "--render", os.path.join("..", "output", "render.json"),
         "--inherit", os.path.join("..", "output", "inherit.json"),
         "--evidence-check", os.path.join("..", "output", "evidence.json"),
         "--numbers", os.path.join("..", "output", "bad_num1.json"),
         "--narrative", "narrative.json",
         "--render-check", os.path.join("..", "output", "render_check.json"),
         "--out", os.path.join(O, "bad_result2.json")],
        lambda rep: (rep.get("status") == "partial"
                     and any(c.get("check") == "numbers_traceable"
                             and c.get("status") == "fail"
                             for c in rep.get("compliance_checks") or []),
                     "status=%s numbers_traceable=%s" % (
                         rep.get("status"),
                         [c.get("status") for c in rep.get("compliance_checks") or []
                          if c.get("check") == "numbers_traceable"])),
        "数字审计判 high 的产物 —— result 必须降为 partial，并点名 numbers_traceable")

    add("result.missing_deck_failed", "status",
        lambda rep: (rep.get("status") == "ok", "baseline status=ok"),
        os.path.join(SCRIPTS, "make_result.py"),
        ["--case-id", "selftest-synthetic",
         "--deck", os.path.join("..", "output", "no-such-deck.pptx"),
         "--plan", "slot_plan.json",
         "--out", os.path.join(O, "bad_result3.json")],
        lambda rep: (rep.get("status") == "failed",
                     "status=%s（产物不存在就是 failed，不是 partial）" % rep.get("status")),
        "把产物路径指到不存在的文件 —— 不可交付就是 failed")

    # ---------------- R3：产物"存在"不等于"能交付"（盲验打穿的那条）
    # 盲验原文：0 字节 / 垃圾字节 / 2 页合法 pptx 三种坏产物都拿到过 status=ok，
    # exceptions 还写着"未发现缺件"。下面三条就是把这三种情况钉住。
    def result_args(deck_path, out_name):
        return ["--case-id", "selftest-synthetic", "--case", "case.json",
                "--deck", deck_path,
                "--plan", "slot_plan.json",
                "--check", os.path.join("..", "output", "check.json"),
                "--render", os.path.join("..", "output", "render.json"),
                "--inherit", os.path.join("..", "output", "inherit.json"),
                "--evidence-check", os.path.join("..", "output", "evidence.json"),
                "--numbers", os.path.join("..", "output", "numbers_deck.json"),
                "--narrative", "narrative.json",
                "--render-check", os.path.join("..", "output", "render_check.json"),
                "--out", os.path.join(O, out_name)]

    def clean_result_args(deck_path, out_name, content_map_path=None,
                          case_path="case.json"):
        """与基线同样干净的组装参数（干净工单 + 模板 + case + content_map）。"""
        if content_map_path is None:
            content_map_path = os.path.join("..", "output", "content_map.json")
        return result_args(deck_path, out_name) + [
            "--case", case_path,
            "--workorder-report", "workorder_report_clean.json",
            "--content-map", content_map_path,
            "--template", "template.pptx"]

    # ---------------- 合同字段按 case.json 的 output_contract 对齐
    case_extra = dict(case_doc)
    case_extra["output_contract"] = list(case_doc["output_contract"]) + ["extra_field"]
    with open(os.path.join(W, "case_extra.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(case_extra, f, ensure_ascii=False, indent=1)
    add("result.contract_fields_follow_case", "contract_fields_source",
        lambda rep: ((rep.get("summary") or {}).get("contract_fields_source")
                     == "case.json:output_contract"
                     and not ((rep.get("summary") or {}).get("contract_fields_missing") or [])
                     and rep.get("status") == "ok",
                     "基线 --case case.json：source=%s missing=%s status=%s"
                     % ((rep.get("summary") or {}).get("contract_fields_source"),
                        (rep.get("summary") or {}).get("contract_fields_missing"),
                        rep.get("status"))),
        os.path.join(SCRIPTS, "make_result.py"),
        clean_result_args(deck, "bad_result_case_extra.json", case_path="case_extra.json"),
        lambda rep: (
            "extra_field" in rep
            and rep.get("extra_field") is None
            and rep.get("status") == "partial"
            and any(h.get("field") == "extra_field"
                    for h in ((rep.get("summary") or {}).get("contract_fields_hollow") or []))
            and (rep.get("summary") or {}).get("contract_fields_source")
                == "case.json:output_contract",
            "extra_field_in_root=%s value=%r status=%s hollow=%s source=%s"
            % ("extra_field" in rep, rep.get("extra_field"), rep.get("status"),
               [h.get("field")
                for h in ((rep.get("summary") or {}).get("contract_fields_hollow") or [])],
               (rep.get("summary") or {}).get("contract_fields_source"))),
        "case.json 的 output_contract 多要一个 extra_field：result.json 根层必须有该键"
        "（值为 null），合同自检把它记入 hollow 并把 status 降为 partial —— 不冒充已交付")

    # ---------------- content_map.json 的 change_log 并入 result.change_log
    with open(os.path.join(O, "content_map.json"), encoding="utf-8") as f:
        cm_doc = json.load(f)
    with open(os.path.join(O, "content_map_no_log.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump({k: v for k, v in cm_doc.items() if k != "change_log"}, f,
                  ensure_ascii=False, indent=1)
    add("result.change_log_from_content_map", "change_log",
        lambda rep: (len(rep.get("change_log") or []) > 2
                     and any("deck build" in str(e.get("action"))
                             for e in rep.get("change_log") or [])
                     and any(e.get("slide") is not None and e.get("before") is not None
                             and e.get("after") is not None
                             for e in rep.get("change_log") or []),
                     "基线 change_log=%d 条（含 deck build 与逐页 before/after）"
                     % len(rep.get("change_log") or [])),
        os.path.join(SCRIPTS, "make_result.py"),
        clean_result_args(deck, "bad_result_no_cmap_log.json",
                          content_map_path=os.path.join(O, "content_map_no_log.json")),
        lambda rep: (any(str(e.get("item", "")) == "content_map has no change_log"
                         for e in rep.get("exceptions") or [])
                     and len(rep.get("change_log") or []) == 1,
                     "change_log=%d 条 exceptions=%s"
                     % (len(rep.get("change_log") or []),
                        [e.get("item") for e in rep.get("exceptions") or []
                         if "change_log" in str(e.get("item"))])),
        "content_map.json 的 change_log（逐页 before/after）必须并入 result.change_log；"
        "给了 --content-map 但其中没有 change_log 时必须记 exception，不静默")

    zero_deck = mutate.truncate_file(deck, os.path.join(O, "bad_deck_zero.pptx"), "zero")
    add("result.zero_byte_deck_failed", "artifact_not_empty",
        lambda rep: (rep.get("status") == "ok"
                     and all(c.get("status") == "pass"
                             for c in (rep.get("compliance_checks") or [])
                             if c.get("check") == "artifact_not_empty"),
                     "baseline status=ok 且 artifact_not_empty=pass"),
        os.path.join(SCRIPTS, "make_result.py"),
        result_args(zero_deck, "bad_result_zero.json"),
        lambda rep: (rep.get("status") == "failed"
                     and any(c.get("check") == "artifact_not_empty"
                             and c.get("status") == "fail"
                             for c in rep.get("compliance_checks") or [])
                     and rep.get("editable_source", {}).get("bytes") == 0,
                     "status=%s bytes=%s openable=%s"
                     % (rep.get("status"),
                        rep.get("editable_source", {}).get("bytes"),
                        rep.get("editable_source", {}).get("openable"))),
        "把产物换成 0 字节 —— 路径还在，但没有任何东西可交付")

    garbage_deck = mutate.truncate_file(deck, os.path.join(O, "bad_deck_garbage.pptx"),
                                        "garbage")
    add("result.garbage_deck_failed", "artifact_openable",
        lambda rep: (rep.get("status") == "ok"
                     and all(c.get("status") == "pass"
                             for c in (rep.get("compliance_checks") or [])
                             if c.get("check") == "artifact_openable"),
                     "baseline status=ok 且 artifact_openable=pass"),
        os.path.join(SCRIPTS, "make_result.py"),
        result_args(garbage_deck, "bad_result_garbage.json"),
        lambda rep: (rep.get("status") == "failed"
                     and any(c.get("check") == "artifact_openable"
                             and c.get("status") == "fail"
                             for c in rep.get("compliance_checks") or []),
                     "status=%s detail=%s"
                     % (rep.get("status"),
                        [c.get("detail") for c in rep.get("compliance_checks") or []
                         if c.get("check") == "artifact_openable"][:1])),
        "把产物换成非本格式的字节 —— 有文件、占空间，但打不开（改坏比删掉常见得多）")

    short_deck = mutate.shrink_deck(deck, os.path.join(O, "bad_deck_2pages.pptx"), pages=2)
    add("result.page_count_mismatch_degrades", "deck_pages_match_evidence",
        lambda rep: (rep.get("status") == "ok"
                     and all(c.get("status") == "pass"
                             for c in (rep.get("compliance_checks") or [])
                             if c.get("check") == "deck_pages_match_evidence"),
                     "baseline status=ok 且 deck_pages_match_evidence=pass"),
        os.path.join(SCRIPTS, "make_result.py"),
        result_args(short_deck, "bad_result_2pages.json"),
        lambda rep: (rep.get("status") in ("partial", "failed")
                     and any(c.get("check") == "deck_pages_match_evidence"
                             and c.get("status") == "fail"
                             for c in rep.get("compliance_checks") or [])
                     and rep.get("editable_source", {}).get("pages") == 2,
                     "status=%s 产物 pages=%s（check.json 记录页数=%s，计划 %s 页）"
                     % (rep.get("status"),
                        rep.get("editable_source", {}).get("pages"),
                        (rep.get("summary") or {}).get("check_slides"),
                        (rep.get("summary") or {}).get("planned_slides"))),
        "把产物换成 2 页的**合法** pptx 而 check.json 记的是 7 页 —— "
        "交付的不是被检查过的那个文件")

    add("result.no_self_exoneration", "exceptions",
        lambda rep: (True, "基线 exceptions 必须逐条有原因"),
        os.path.join(SCRIPTS, "make_result.py"),
        result_args(zero_deck, "bad_result_zero2.json"),
        lambda rep: (not any(str(e.get("item", "")) == "none"
                             or "未发现缺件" in str(e.get("reason", ""))
                             for e in rep.get("exceptions") or []),
                     "exceptions 条数=%d，无自证清白条目"
                     % len(rep.get("exceptions") or [])),
        "产物烂成 0 字节时，exceptions 里**不许**再出现"
        "「未发现缺件」这种与自己 bytes=0 打架的自证清白条目")

    # ---------------- F4：页数对但内容全空（盲验第二轮点名"仍开着的一维"）
    blank = mutate.blank_deck(deck, os.path.join(O, "bad_deck_blank.pptx"))
    add("result.blank_deck_failed", "deck_content_matches_plan",
        base_pass("deck_content_matches_plan"),
        os.path.join(SCRIPTS, "make_result.py"),
        result_args(blank, "bad_result_blank.json"),
        lambda rep: (
            rep.get("status") in ("partial", "failed")
            and any(c.get("check") == "deck_content_matches_plan"
                    and c.get("status") == "fail"
                    for c in rep.get("compliance_checks") or [])
            and any("blank" in str(e.get("item", "")).lower()
                    or "内容" in str(e.get("reason", ""))
                    for e in rep.get("exceptions") or []),
            "status=%s 空页=%s 硬失败=%s"
            % (rep.get("status"),
               (rep.get("summary") or {}).get("blank_slides"),
               [c.get("check") for c in rep.get("compliance_checks") or []
                if c.get("status") == "fail"][:4])),
        "把 7 页产物的文字全清空、图全删、页数一个不动 —— "
        "可打开、页数对、体积非零，旧版 make_result 会报 status=ok 而 content_map 还写着 7 条主张")

    # ---------------- 缺库降级：必须"说出做不到"，不许崩在 import 行、不许假装验过
    stubdir = mutate.stub_missing_module(os.path.join(O, "stub_nopymupdf"), "pymupdf")
    add("deps.check_render_degrades", "degraded",
        lambda rep: (rep.get("status") == "pass" and not (rep.get("degraded") or []),
                     "基线 check_render status=%s degraded=[]" % rep.get("status")),
        os.path.join(SCRIPTS, "check_render.py"),
        [deck, "--render", rjson, "--json", os.path.join(O, "rc_nopymupdf.json")],
        lambda rep: (rep.get("status") == "not_available"
                     and any(d.get("library") == "pymupdf"
                             for d in rep.get("degraded") or []),
                     "status=%s degraded=%s"
                     % (rep.get("status"),
                        [d.get("library") for d in rep.get("degraded") or []])),
        "容器里没有 PyMuPDF：重开 PDF 的核验必须明说**未核**（rc=3、status=not_available、"
        "degraded 点名 pymupdf），而不是崩在 import 行或者假装通过",
        extra_env={"PYTHONPATH": stubdir})

    stubpptx = mutate.stub_missing_module(os.path.join(O, "stub_nopptx"), "pptx")
    add("deps.build_deck_degrades", "build_deck_available",
        lambda rep: (rep.get("status") == "ok" and rep.get("pages_match_plan") is not False,
                     "基线 build_deck status=%s pages_match_plan=%s"
                     % (rep.get("status"), rep.get("pages_match_plan"))),
        os.path.join(SCRIPTS, "build_deck.py"),
        ["slot_plan.json", "--out", os.path.join(O, "no_pptx_deck.pptx")],
        lambda rep: (rep.get("status") == "not_available"
                     and any(d.get("library") == "python-pptx"
                             for d in rep.get("degraded") or []),
                     "status=%s degraded=%s"
                     % (rep.get("status"),
                        [d.get("library") for d in rep.get("degraded") or []])),
        "容器里没有 python-pptx：建稿必须明说做不到（rc=3、status=not_available），"
        "不能崩在顶层 import，也不能产出一个「看起来成功」的空结果",
        extra_env={"PYTHONPATH": stubpptx})

    add("deps.audit_numbers_degrades", "deck_reverse_check",
        lambda rep: (rep.get("deck_reverse_check") == "checked"
                     and not (rep.get("degraded") or []),
                     "基线 deck_reverse_check=%s" % rep.get("deck_reverse_check")),
        os.path.join(SCRIPTS, "audit_numbers.py"),
        ["slot_plan.json", "--paper", "paper.json",
         "--deck", deck, "--json", os.path.join(O, "num_no_pptx.json")],
        lambda rep: (rep.get("status") == "warn"
                     and rep.get("deck_reverse_check") == "not_checked"
                     and any(d.get("library") == "python-pptx"
                             for d in rep.get("degraded") or []),
                     "status=%s deck_reverse_check=%s degraded=%s"
                     % (rep.get("status"), rep.get("deck_reverse_check"),
                        [d.get("library") for d in rep.get("degraded") or []])),
        "缺 python-pptx 时数字审计不能崩、也不能报 pass：源材料侧照核，"
        "片上反向核记 not_checked 并把整条降成 warn",
        extra_env={"PYTHONPATH": stubpptx})

    add("deps.result_records_degradation", "degraded_result",
        lambda rep: (not (rep.get("degraded") or []),
                     "基线 result.degraded=[]"),
        os.path.join(SCRIPTS, "make_result.py"),
        ["--case-id", "selftest-synthetic", "--deck", deck,
         "--plan", "slot_plan.json",
         "--check", os.path.join("..", "output", "check.json"),
         "--render", os.path.join("..", "output", "render.json"),
         "--inherit", os.path.join("..", "output", "inherit.json"),
         "--evidence-check", os.path.join("..", "output", "evidence.json"),
         "--numbers", os.path.join("..", "output", "numbers_deck.json"),
         "--narrative", "narrative.json",
         "--render-check", os.path.join(O, "rc_nopymupdf.json"),
         "--out", os.path.join(O, "bad_result_degraded.json")],
        lambda rep: (rep.get("status") in ("partial", "failed")
                     and any(d.get("library") == "pymupdf"
                             for d in rep.get("degraded") or [])
                     and any("degraded" in str(e.get("item", ""))
                             for e in rep.get("exceptions") or []),
                     "status=%s degraded=%s"
                     % (rep.get("status"),
                        [d.get("library") for d in rep.get("degraded") or []])),
        "有 PDF 但 check_render 因缺 PyMuPDF 未核：result.json 必须把它写进 "
        "degraded/uncertainty，并把 render_pdf_reverified 判成 hard 失败（导出件没被验证过）")

    # ---------------- 工单：未执行/被拒的条目必须进 result.json（评测台点名的盲区）
    wo_real = os.path.join(W, "workorder_report.json")
    with open(wo_real, encoding="utf-8") as f:
        wo_rep = json.load(f)
    wo_pending = [i for i in wo_rep.get("items") or [] if i.get("state") != "done"]
    wo_na = [i for i in wo_pending if i.get("state") == "not_applicable"]

    def wo_args(wo_path, out_name):
        return result_args(deck, out_name) + ["--workorder-report", wo_path,
                                              "--template", "template.pptx"]

    add("result.workorder_unresolved_reported", "workorder_items_resolved",
        lambda rep: (rep.get("status") == "ok"
                     and not any(str(e.get("item", "")).startswith("workorder:")
                                 for e in rep.get("exceptions") or []),
                     "基线（未传工单报告）status=ok 且无 workorder 条目"),
        os.path.join(SCRIPTS, "make_result.py"),
        wo_args(wo_real, "bad_result_workorder.json"),
        lambda rep: (
            sum(1 for e in rep.get("exceptions") or []
                if str(e.get("item", "")).startswith("workorder:")) == len(wo_pending)
            and rep.get("status") == "partial"
            and any(c.get("check") == "workorder_items_resolved"
                    and c.get("status") == "fail"
                    for c in rep.get("compliance_checks") or [])
            and all(any(e.get("item") == "workorder:%s" % i.get("id")
                        for e in rep.get("exceptions") or [])
                    for i in wo_pending),
            "workorder 条目=%s / 报告未落地=%d / status=%s"
            % (len([e for e in rep.get("exceptions") or []
                    if str(e.get("item", "")).startswith("workorder:")]),
               len(wo_pending), rep.get("status"))),
        "工单里有 refused_by_policy / unreadable / not_applicable 时，"
        "**每一条**都必须出现在 result.json 的 exceptions 里（条目数 == 未落地数），"
        "否则 status=ok 读起来就像「工单全做了」")

    wo_na_only = mutate.workorder_only_not_applicable(
        wo_real, os.path.join(W, "workorder_na_only.json"))
    with open(wo_na_only, encoding="utf-8") as f:
        wo_na_pending = [i for i in (json.load(f).get("items") or [])
                         if i.get("state") != "done"]
    add("result.workorder_not_applicable_not_degrading", "workorder_items_not_applicable",
        lambda rep: (rep.get("status") == "ok", "基线 status=ok"),
        os.path.join(SCRIPTS, "make_result.py"),
        wo_args(wo_na_only, "bad_result_wo_na.json"),
        lambda rep: (
            rep.get("status") == "ok"
            and any(c.get("check") == "workorder_items_resolved"
                    and c.get("status") == "pass"
                    for c in rep.get("compliance_checks") or [])
            and sum(1 for e in rep.get("exceptions") or []
                    if str(e.get("item", "")).startswith("workorder:"))
                == len(wo_na_pending),
            "status=%s 工单条目=%d 未落地=%d"
            % (rep.get("status"),
               len([e for e in rep.get("exceptions") or []
                    if str(e.get("item", "")).startswith("workorder:")]),
               len(wo_na_pending))),
        "not_applicable 是正当不适用：要如实记进 exceptions，但**不许**因此把 status 降成 "
        "partial（过度降级和漏报一样是报告不实）")

    # ---------------- 被豁免的化学式下标必须逐条出现在 numbers_traceable 的说明里
    hidden_nums = mutate.strip_formula_summary(
        os.path.join(O, "numbers_deck.json"),
        os.path.join(O, "numbers_hidden_exempt.json"))
    add("numbers.exempted_visible_in_traceable", "numbers_traceable",
        lambda rep: (any(c.get("check") == "numbers_traceable"
                         and c.get("status") == "pass"
                         and "SnO2" in str(c.get("detail", ""))
                         for c in rep.get("compliance_checks") or []),
                     "基线 numbers_traceable detail=%s"
                     % [c.get("detail") for c in rep.get("compliance_checks") or []
                        if c.get("check") == "numbers_traceable"][:1]),
        os.path.join(SCRIPTS, "make_result.py"),
        ["--case-id", "selftest-synthetic", "--deck", deck,
         "--plan", "slot_plan.json",
         "--check", os.path.join("..", "output", "check.json"),
         "--render", os.path.join("..", "output", "render.json"),
         "--inherit", os.path.join("..", "output", "inherit.json"),
         "--evidence-check", os.path.join("..", "output", "evidence.json"),
         "--numbers", os.path.join(O, "numbers_hidden_exempt.json"),
         "--narrative", "narrative.json",
         "--render-check", os.path.join("..", "output", "render_check.json"),
         "--out", os.path.join(O, "bad_result_exempt.json")],
        lambda rep: (
            rep.get("status") in ("partial", "failed")
            and any(c.get("check") == "numbers_traceable"
                and c.get("status") == "fail"
                and "豁免" in str(c.get("detail", ""))
                for c in rep.get("compliance_checks") or []),
            "numbers_traceable detail=%s"
            % [c.get("detail") for c in rep.get("compliance_checks") or []
               if c.get("check") == "numbers_traceable"][:1]),
        "① 基线里 numbers_traceable 的说明必须点名被豁免的化学式下标（SnO2 等）；"
        "② 把 numbers 报告的 formula_subscripts 清单删掉（计数还在）后，"
        "make_result 必须判它不可信 —— 看不见的豁免等于免检牌")

    # ---------------- 工单报告"没传也要找到"（评测台的 recipe 就不传）
    add("result.workorder_auto_discovered", "workorder_report_source",
        lambda rep: (((rep.get("workorder") or {}).get("report_source") == "explicit")
                     and rep.get("status") == "ok",
                     "基线（显式传了全 done 的工单报告）source=%s status=%s"
                     % ((rep.get("workorder") or {}).get("report_source"),
                        rep.get("status"))),
        os.path.join(SCRIPTS, "make_result.py"),
        result_args(deck, "bad_result_wo_auto.json") + ["--template", "template.pptx"],
        lambda rep: (
            ((rep.get("workorder") or {}).get("report_source") == "auto-discovered")
            and sum(1 for e in rep.get("exceptions") or []
                    if str(e.get("item", "")).startswith("workorder:")) == len(wo_pending)
            and rep.get("status") == "partial",
            "source=%s workorder 条目=%d/%d status=%s"
            % ((rep.get("workorder") or {}).get("report_source"),
               len([e for e in rep.get("exceptions") or []
                    if str(e.get("item", "")).startswith("workorder:")]),
               len(wo_pending), rep.get("status"))),
        "调用方**没传** --workorder-report 时（评测台的 recipe 正是如此），"
        "make_result 必须自己就地找到 work/workorder_report.json 并把未落地条目写进 exceptions ——"
        "否则 result.json 的 exceptions=[] 会让 status=ok 读起来像「工单全做了」")

    # ---------------- R3：工单「封面副标题写明受众与时长」自动派生
    wo_done = os.path.join(W, "workorder_report.json")
    with open(os.path.join(W, "wo_literal.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump([{"id": "L01", "requirement": "封面副标题改为 自定副标题"},
                   {"id": "L02",
                    "requirement": "封面副标题改为 写明受众与时长"},
                   {"id": "L03",
                    "requirement": "封面副标题写明受众、时长与汇报人"}], f,
                  ensure_ascii=False, indent=1)
    def _w01():
        try:
            with open(wo_done, encoding="utf-8") as f:
                items = json.load(f).get("items") or []
        except Exception:
            return {}
        return next((x for x in items if x.get("id") == "W01"), {})
    def _wo_literal_bad(rep):
        items = (json.load(open(os.path.join(O, "wo_literal_report.json"),
                                encoding="utf-8")).get("items") or [])
        by = {x.get("id"): x for x in items}
        a, b = by.get("L01") or {}, by.get("L02") or {}
        c = by.get("L03") or {}
        ok = (a.get("state") == "executable" and a.get("action") == "set_subtitle"
              and (a.get("evidence") or {}).get("subtitle") == "自定副标题"
              and b.get("state") == "executable" and b.get("action") == "set_subtitle"
              and (b.get("evidence") or {}).get("subtitle") == "写明受众与时长"
              and c.get("state") == "needs_human")
        return ok, ("L01=%s/%s; L02=%s/%s; L03=%s; evidence=%s"
                    % (a.get("action"), (a.get("evidence") or {}).get("subtitle"),
                       b.get("action"), (b.get("evidence") or {}).get("subtitle"),
                       c.get("state"), b.get("evidence")))
    add("workorder.subtitle_from_case_derived", "workorder_subtitle_derived",
        lambda rep: (lambda w: (
            w.get("state") == "done"
            and w.get("action") == "set_subtitle_from_case"
            and ((w.get("evidence") or {}).get("derive") == "audience_minutes")
            and ((w.get("evidence") or {}).get("kept_existing") in (True, False)),
            "W01 state=%s action=%s evidence=%s"
            % (w.get("state"), w.get("action"), w.get("evidence"))))(_w01()),
        os.path.join(SCRIPTS, "workorder_run.py"),
        ["--case", "case.json", "--workorder", "wo_literal.json",
         "--slide-count", 7, "--out", os.path.join(O, "wo_literal_report.json")],
        _wo_literal_bad,
        "工单要求「封面副标题写明受众与时长」时，从 case/plan 的 audience/minutes 派生"
        "（build_deck 落成 done），不再落 unreadable；但显式的「封面副标题改为 自定副标题」"
        "与「封面副标题改为 写明受众与时长」都仍必须走普通 set_subtitle 原样取值，不能被派生规则抢走")

    # ---------------- R3：版本记录 + 页级来源写入备注
    try:
        with open(os.path.join(O, "content_map.json"), encoding="utf-8") as f:
            _cm = json.load(f)
        _cm.pop("change_log", None)
        with open(os.path.join(W, "cm_no_log.json"), "w", encoding="utf-8",
                  newline="\n") as f:
            json.dump(_cm, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

    def _baseline_result():
        try:
            with open(os.path.join(O, "result.json"), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _version_base(_rep):
        r = _baseline_result()
        vr = r.get("version_record") or {}
        d = vr.get("delivery") or {}
        ed = r.get("editable_source") or {}
        ok = (bool(r)
              and d.get("sha256") == ed.get("sha256")
              and d.get("bytes") == ed.get("bytes")
              and (vr.get("rollback") or {}).get("available") is True
              and any(i.get("role") == "template" and i.get("sha256")
                      for i in (vr.get("inputs") or []))
              and any(i.get("role") == "content_map" and i.get("sha256")
                      for i in (vr.get("inputs") or [])))
        return ok, ("delivery_sha=%s editable_sha=%s rollback=%s inputs=%s"
                    % (d.get("sha256"), ed.get("sha256"),
                       (vr.get("rollback") or {}).get("available"),
                       [i.get("role") for i in (vr.get("inputs") or [])
                        if i.get("sha256")]))

    def _version_bad(rep):
        vr = rep.get("version_record") or {}
        n = sum(1 for e in (rep.get("change_log") or [])
                if isinstance(e, dict) and e.get("kind") == "evidence_note")
        ok = ((vr.get("rollback") or {}).get("available") is False and n == 0)
        return ok, "no change_log: rollback=%s evidence_notes=%s" % (
            (vr.get("rollback") or {}).get("available"), n)

    add("result.version_record_fingerprint", "version_record_fingerprint",
        _version_base,
        os.path.join(SCRIPTS, "make_result.py"),
        clean_result_args(deck, "bad_result_version.json",
                          content_map_path="cm_no_log.json"),
        _version_bad,
        "交付版 result.json 必须带 version_record（交付件 sha256/bytes、输入模板与计划指纹、"
        "rollback 可用性）；删掉 content_map.change_log 后 rollback 必须如实变 false，"
        "且不得把不存在的 evidence_note 修改记录当已发生")

    def _notes_base(_rep):
        r = _baseline_result()
        n = sum(1 for e in (r.get("change_log") or [])
                if isinstance(e, dict) and e.get("kind") == "evidence_note")
        return n >= 5, "evidence_note entries=%s" % n

    def _notes_bad(rep):
        n = sum(1 for e in (rep.get("change_log") or [])
                if isinstance(e, dict) and e.get("kind") == "evidence_note")
        return n == 0, "no change_log evidence_notes=%s" % n

    add("result.evidence_notes_written", "evidence_notes_in_delivery",
        _notes_base,
        os.path.join(SCRIPTS, "make_result.py"),
        clean_result_args(deck, "bad_result_no_notes_meta.json",
                          content_map_path="cm_no_log.json"),
        _notes_bad,
        "就地编辑产物把页级来源写进讲稿备注，并在 content_map/result.change_log 留 "
        "evidence_note 记录；没有构建修改记录时不能声称写过备注来源")

    # ---------------- R3：最终产物/修改记录里的 evidence 不得假绿
    no_ev_deck = mutate.pptx_variant(
        deck, os.path.join(O, "deck_no_evidence.pptx"),
        mutate.strip_evidence_markers)
    try:
        with open(os.path.join(O, "content_map.json"), encoding="utf-8") as f:
            _cm_ev = json.load(f)
        for pg in ((_cm_ev.get("change_log") or {}).get("edited") or []):
            pg["changes"] = [ch for ch in (pg.get("changes") or [])
                             if ch.get("kind") not in ("evidence_note",
                                                       "evidence_footer")]
        with open(os.path.join(W, "cm_no_evidence_log.json"), "w",
                  encoding="utf-8", newline="\n") as f:
            json.dump(_cm_ev, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

    def _loc_base(_rep):
        r = _baseline_result()
        sts = statuses(r, "evidence_locator_present")
        ok = r.get("status") == "ok" and sts == ["pass"]
        return ok, "baseline status=%s evidence_locator_present=%s" % (
            r.get("status"), sts)

    def _loc_bad(rep):
        sts = statuses(rep, "evidence_locator_present")
        ok = (rep.get("status") == "partial"
              and "fail" in sts
              and any(e.get("item") == "evidence locator missing in delivery"
                      for e in (rep.get("exceptions") or [])))
        return ok, "status=%s evidence_locator_present=%s exceptions=%s" % (
            rep.get("status"), sts,
            [e.get("item") for e in (rep.get("exceptions") or [])
             if "evidence" in str(e.get("item"))])

    add("result.evidence_locator_not_false_green", "evidence_locator_present",
        _loc_base,
        os.path.join(SCRIPTS, "make_result.py"),
        clean_result_args(no_ev_deck, "bad_result_no_ev_deck.json"),
        _loc_bad,
        "把最终 deck 的 notes/页面『来源：…』全部删掉后重跑 make_result："
        "必须判 evidence_locator_present=fail、status=partial，并写 exception，"
        "不许因页数/字数还在就继续 ok")

    def _evlog_bad(rep):
        sts = statuses(rep, "evidence_locator_present")
        ok = (rep.get("status") == "partial"
              and "fail" in sts
              and any(e.get("item") == "change_log missing evidence_note"
                      for e in (rep.get("exceptions") or [])))
        return ok, "status=%s evidence_locator_present=%s exceptions=%s" % (
            rep.get("status"), sts,
            [e.get("item") for e in (rep.get("exceptions") or [])])

    add("result.evidence_log_not_false_green", "evidence_locator_present",
        _loc_base,
        os.path.join(SCRIPTS, "make_result.py"),
        clean_result_args(deck, "bad_result_no_ev_log.json",
                          content_map_path="cm_no_evidence_log.json"),
        _evlog_bad,
        "把 content_map.change_log 里的 evidence_note/evidence_footer 记录删掉后重跑："
        "必须判 change_log 与最终产物不一致（evidence_locator_present=fail、"
        "status=partial、exception），不能让假台账继续报告 ok")

    # ================ R2：残留占位符扫描（成对：干净 pass / 有残留 fail）
    def clean_scan_base(rep):
        sts = statuses(rep, "placeholder_residue")
        ok = rep.get("status") == "pass" and rep.get("hit_count") == 0 and sts == ["pass"]
        return ok, "干净基线 scan: status=%s hit_count=%s checks=%s" % (
            rep.get("status"), rep.get("hit_count"), sts)

    # 脏 deck：往第 3 页塞一段带 7 种占位符的文本（页面仍能打开、页数也没变，只有占位符扫描会红）
    dirty_deck = mutate.pptx_variant(
        deck, os.path.join(O, "dirty_placeholder_deck.pptx"),
        lambda prs: mutate.inject_text_on_slide(
            prs, 2, "lorem ipsum TODO TBD xxx [insert 图] <placeholder> 待补充"))
    add("placeholders.deck_residue_red", "placeholder_residue", clean_scan_base,
        os.path.join(SCRIPTS, "scan_placeholders.py"),
        ["--deck", dirty_deck, "--plan", plan,
         "--json", os.path.join(O, "dirty_placeholder_scan.json")],
        lambda rep: (
            rep.get("status") == "fail"
            and rep.get("hit_count", 0) >= 7
            and {"lorem_ipsum", "todo", "tbd", "xxx", "insert_bracket",
                 "placeholder_tag", "zh_placeholder"}
            <= {h.get("pattern") for h in rep.get("hits") or []}
            and all(h.get("source") == "deck" and h.get("slide") == 3
                    for h in rep.get("hits") or []),
            "status=%s hit_count=%s patterns=%s" % (
                rep.get("status"), rep.get("hit_count"),
                sorted({h.get("pattern") for h in rep.get("hits") or []}))),
        "最终 deck 的页文本里塞进 lorem/TODO/TBD/xxx/[insert]/<placeholder>/待补充 —— "
        "占位符扫描必须判 fail 并点名第 3 页与命中的模式；干净基线 pass")

    # 脏 plan：把 TBD 写进第 2 页要点
    def add_tbd(pl):
        pl["slides"][1]["bullets"][0]["text"] += " TBD"
    mutate.plan_variant(plan, os.path.join(W, "dirty_plan_tbd.json"), add_tbd)
    add("placeholders.plan_residue_red", "placeholder_residue", clean_scan_base,
        os.path.join(SCRIPTS, "scan_placeholders.py"),
        ["--plan", "dirty_plan_tbd.json",
         "--json", os.path.join(O, "dirty_plan_tbd_scan.json")],
        lambda rep: (
            rep.get("status") == "fail"
            and any(h.get("source") == "plan" and h.get("slide") == 2
                    and h.get("pattern") == "tbd"
                    for h in rep.get("hits") or []),
            "status=%s hits=%s" % (rep.get("status"),
                                   [(h.get("source"), h.get("slide"), h.get("pattern"))
                                    for h in rep.get("hits") or []][:3])),
        "计划第 2 页要点里残留 TBD —— 构建前就该红（plan 也是输入，不能把占位符带进成稿）")

    # 脏 result：content_map 的主张里残留 lorem ipsum
    with open(os.path.join(O, "result.json"), encoding="utf-8") as f:
        dirty_res_doc = json.load(f)
    dirty_res_doc["content_map"][1]["claim"] = "lorem ipsum 占位主张"
    mutate.write_json(dirty_res_doc, os.path.join(O, "dirty_placeholder_result.json"))
    add("placeholders.result_residue_red", "placeholder_residue", clean_scan_base,
        os.path.join(SCRIPTS, "scan_placeholders.py"),
        ["--result", os.path.join(O, "dirty_placeholder_result.json"),
         "--json", os.path.join(O, "dirty_result_scan.json")],
        lambda rep: (
            rep.get("status") == "fail"
            and any(h.get("source") == "result" and h.get("slide") == 2
                    and h.get("pattern") == "lorem_ipsum"
                    for h in rep.get("hits") or []),
            "status=%s hits=%s" % (rep.get("status"),
                                   [(h.get("source"), h.get("slide"), h.get("pattern"))
                                    for h in rep.get("hits") or []][:3])),
        "result.json 的 content_map[1].claim 残留 lorem ipsum —— 结果文件本身也要被扫")

    # 输入打不开：不是"没扫到 = 通过"
    add("placeholders.missing_input_not_pass", "placeholder_residue", clean_scan_base,
        os.path.join(SCRIPTS, "scan_placeholders.py"),
        ["--deck", os.path.join(W, "does-not-exist.pptx"),
         "--json", os.path.join(O, "missing_scan.json")],
        lambda rep: (
            rep.get("status") == "error" and rep.get("hit_count") == 0
            and any(c.get("check") == "placeholder_residue" and c.get("status") == "fail"
                    for c in rep.get("compliance_checks") or []),
            "status=%s reason=%s" % (rep.get("status"), rep.get("reason"))),
        "deck 路径不存在时 status=error（rc=2）、合规项判 fail —— 未核不能写成通过")

    # make_result 集成：把 TODO 写进计划，最终 result.json 必须 partial + placeholder_residue fail
    def add_todo(pl):
        pl["slides"][1]["bullets"][0]["text"] += " TODO: 补一句"
    dirty_plan_todo = mutate.plan_variant(plan, os.path.join(W, "dirty_plan_todo.json"), add_todo)

    def mr_clean_base(rep):
        sts = statuses(rep, "placeholder_residue")
        return (rep.get("status") == "ok" and sts == ["pass"],
                "基线 result: status=%s placeholder_residue=%s" % (rep.get("status"), sts))

    mr_args = clean_result_args(deck, "bad_result_placeholder.json")
    mr_args[mr_args.index("--plan") + 1] = "dirty_plan_todo.json"
    add("placeholders.make_result_hard_fails", "placeholder_residue_make_result",
        mr_clean_base,
        os.path.join(SCRIPTS, "make_result.py"), mr_args,
        lambda rep: (
            rep.get("status") == "partial"
            and statuses(rep, "placeholder_residue") == ["fail"]
            and (rep.get("placeholder_scan") or {}).get("hit_count", 0) >= 1
            and any(h.get("pattern") == "todo"
                    for h in ((rep.get("placeholder_scan") or {}).get("hits") or [])),
            "status=%s placeholder_residue=%s hits=%s" % (
                rep.get("status"), statuses(rep, "placeholder_residue"),
                (rep.get("placeholder_scan") or {}).get("hit_count"))),
        "make_result 自己扫最终 deck+plan：计划里残留 TODO 时，result.json 的 "
        "placeholder_residue 判 hard fail、status 降 partial —— 残留不许一路走到 ok")

    # P6 审核整改：扫描未运行/无法运行时 placeholder_residue 必须是 unknown/soft，不降 status。
    err_scan = os.path.join(W, "placeholder_scan_error.json")
    with open(err_scan, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"status": "error", "reason": "simulated scanner failure",
                   "hits": [], "hit_count": 0}, f, ensure_ascii=False, indent=1)
    add("placeholders.make_result_unavailable_not_hard", "placeholder_residue",
        clean_scan_base,
        os.path.join(SCRIPTS, "make_result.py"),
        clean_result_args(deck, "bad_result_placeholder_scan_error.json")
        + ["--placeholder-scan", "placeholder_scan_error.json"],
        lambda rep: (
            rep.get("status") == "ok"
            and statuses(rep, "placeholder_residue") == ["unknown"]
            and all(not (c.get("check") == "placeholder_residue"
                         and c.get("severity") == "hard")
                    for c in rep.get("compliance_checks") or [])
            and "placeholder_residue" not in
                ((rep.get("summary") or {}).get("hard_failed") or [])
            and not any(str(e.get("item", "")).startswith(
                "compliance check failed: placeholder_residue")
                for e in rep.get("exceptions") or []),
            "status=%s placeholder_residue=%s hard=%s" % (
                rep.get("status"), statuses(rep, "placeholder_residue"),
                (rep.get("summary") or {}).get("hard_failed"))),
        "扫描显式报告 status=error（无法运行）时，make_result 不得把它当 fail/hard："
        "placeholder_residue=unknown/soft，status 仍 ok、无 compliance check failed；"
        "真扫到残留时仍 fail/hard（见 placeholders.make_result_hard_fails）")

    # ================ R2：输入自动发现（discover.py）
    def mkdir_with(name, files):
        d = os.path.join(W, name)
        os.makedirs(d, exist_ok=True)
        for dst, src in files.items():
            p = os.path.join(d, dst)
            if src is None:
                with open(p, "w", encoding="utf-8", newline="\n") as f:
                    f.write("{}")
            else:
                shutil.copyfile(src, p)
        return d

    def disc_base(rep):
        res = rep.get("results") or {}
        roles = ("template", "starting_deck", "paper", "workorder")
        ok = (rep.get("status") == "complete"
              and all((res.get(r) or {}).get("status") == "found" for r in roles))
        return ok, "discover 基线(disc_full): status=%s found=%s" % (
            rep.get("status"), sorted((rep.get("found") or {}).keys()))

    add("discover.all_roles_found", "discover_complete", disc_base,
        os.path.join(SCRIPTS, "discover.py"),
        ["--root", "disc_full", "--case", "disc_full/case.json",
         "--out", os.path.join(W, "disc_full2.json")],
        lambda rep: (
            rep.get("status") == "complete"
            and os.path.basename((rep.get("found") or {}).get("template", "")) == "template.pptx"
            and os.path.basename((rep.get("found") or {}).get("starting_deck", "")) == "starting-deck.pptx"
            and os.path.basename((rep.get("found") or {}).get("paper", "")) == "paper.json"
            and os.path.basename((rep.get("found") or {}).get("workorder", "")) == "slide-workorder.json"
            and (rep.get("case") or {}).get("status") == "found",
            "status=%s found=%s" % (rep.get("status"),
                                    {k: os.path.basename(v) for k, v in (rep.get("found") or {}).items()})),
        "规范目录里四类输入各一 → discover 全部 found、status=complete（不靠猜）")

    mkdir_with("disc_ambig", {"template.pptx": paths["template"],
                              "target-template.pptx": paths["template"]})
    add("discover.ambiguous_not_guessed", "discover_complete", disc_base,
        os.path.join(SCRIPTS, "discover.py"),
        ["--root", "disc_ambig", "--out", os.path.join(W, "disc_ambig.json")],
        lambda rep: (
            ((rep.get("results") or {}).get("template") or {}).get("status") == "ambiguous"
            and ((rep.get("results") or {}).get("template") or {}).get("path") is None
            and len(((rep.get("results") or {}).get("template") or {}).get("candidates") or []) == 2
            and "--template" in (((rep.get("results") or {}).get("template") or {}).get("next_action") or "")
            and "template" not in (rep.get("found") or {}),
            "template=%s candidates=%s" % (
                (((rep.get("results") or {}).get("template") or {}).get("status")),
                len((((rep.get("results") or {}).get("template") or {}).get("candidates") or [])))),
        "两个模板同级候选（template.pptx / target-template.pptx）→ 判 ambiguous、path=null，"
        "**不挑一个猜**，next_action 提示显式传 --template")

    os.makedirs(os.path.join(W, "disc_empty"), exist_ok=True)
    add("discover.empty_reports_not_found", "discover_complete", disc_base,
        os.path.join(SCRIPTS, "discover.py"),
        ["--root", "disc_empty", "--out", os.path.join(W, "disc_empty.json")],
        lambda rep: (
            all(((rep.get("results") or {}).get(r) or {}).get("status") == "not_found"
                and ((rep.get("results") or {}).get(r) or {}).get("path") is None
                and ((rep.get("results") or {}).get(r) or {}).get("next_action")
                for r in ("template", "starting_deck", "paper", "workorder")),
            "statuses=%s" % {r: ((rep.get("results") or {}).get(r) or {}).get("status")
                             for r in ("template", "starting_deck", "paper", "workorder")}),
        "空目录 → 四类输入全部 not_found、path=null，并各自给出如实降级的 next_action")

    add("discover.explicit_missing_no_fallback", "discover_complete", disc_base,
        os.path.join(SCRIPTS, "discover.py"),
        ["--root", "disc_full", "--template", "nope-template.pptx",
         "--out", os.path.join(W, "disc_explicit_missing.json")],
        lambda rep: (
            ((rep.get("results") or {}).get("template") or {}).get("status") == "not_found"
            and ((rep.get("results") or {}).get("template") or {}).get("source") == "explicit"
            and ((rep.get("results") or {}).get("template") or {}).get("path") is None
            and not (((rep.get("results") or {}).get("template") or {}).get("candidates") or [])
            and "template" not in (rep.get("found") or {})
            and "starting_deck" in (rep.get("found") or {}),
            "template=%s found=%s" % (
                ((rep.get("results") or {}).get("template") or {}).get("status"),
                sorted((rep.get("found") or {}).keys()))),
        "显式 --template 指向不存在的文件 → not_found(source=explicit)，"
        "**不拿目录里现成的 template.pptx 顶替**（错文件比没文件更糟）")

    disc_hint = mkdir_with("disc_hint", {"template.pptx": paths["template"],
                                         "target-template.pptx": paths["template"]})
    with open(os.path.join(disc_hint, "case.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"case_id": "hint", "template": "target-template.pptx"}, f,
                  ensure_ascii=False, indent=1)
    add("discover.case_hint_priority", "discover_complete", disc_base,
        os.path.join(SCRIPTS, "discover.py"),
        ["--root", "disc_hint", "--out", os.path.join(W, "disc_hint.json")],
        lambda rep: (
            (((rep.get("results") or {}).get("template") or {}).get("status") == "found"
             and os.path.basename(((rep.get("results") or {}).get("template") or {}).get("path") or "")
             == "target-template.pptx"
             and str(((rep.get("results") or {}).get("template") or {}).get("source") or "").startswith("case.json")),
            "template=%s source=%s" % (
                os.path.basename((((rep.get("results") or {}).get("template") or {}).get("path") or "")),
                ((rep.get("results") or {}).get("template") or {}).get("source"))),
        "case.json 点名的模板优先于目录扫描：即使目录里还有 template.pptx，也选 case 引用的那份")

    mkdir_with("disc_report", {"workorder_report.json": None})
    add("discover.workorder_report_not_input", "discover_complete", disc_base,
        os.path.join(SCRIPTS, "discover.py"),
        ["--root", "disc_report", "--out", os.path.join(W, "disc_report.json")],
        lambda rep: (
            ((rep.get("results") or {}).get("workorder") or {}).get("status") == "not_found"
            and not (((rep.get("results") or {}).get("workorder") or {}).get("candidates") or []),
            "workorder=%s candidates=%s" % (
                ((rep.get("results") or {}).get("workorder") or {}).get("status"),
                (((rep.get("results") or {}).get("workorder") or {}).get("candidates") or []))),
        "只有 workorder_report.json（本包自己的报告，不是工单）→ workorder 判 not_found，"
        "不把报告当输入")

    mkdir_with("disc_other", {"random-deck.pptx": paths["template"]})
    add("discover.unknown_pptx_not_guessed", "discover_complete", disc_base,
        os.path.join(SCRIPTS, "discover.py"),
        ["--root", "disc_other", "--out", os.path.join(W, "disc_other.json")],
        lambda rep: (
            ((rep.get("results") or {}).get("template") or {}).get("status") == "not_found"
            and ((rep.get("results") or {}).get("starting_deck") or {}).get("status") == "not_found",
            "template=%s starting_deck=%s" % (
                ((rep.get("results") or {}).get("template") or {}).get("status"),
                ((rep.get("results") or {}).get("starting_deck") or {}).get("status"))),
        "一个叫 random-deck.pptx 的未知 pptx → 既不判模板也不判起始稿件（可能是产物/草稿），"
        "不猜角色")

    # ================ R2：最小可跑示例（examples/minimal/run_example.py）
    def example_base(rep):
        readings = rep.get("readings") or {}
        ok = (rep.get("status") == "ok"
              and len(rep.get("steps") or []) == 4
              and all(s.get("rc") == 0 for s in rep.get("steps") or [])
              and readings.get("slides") == 6
              and readings.get("placeholder_scan_status") == "pass")
        return ok, "最小示例基线: status=%s steps=%s readings=%s" % (
            rep.get("status"),
            [(s.get("step"), s.get("rc")) for s in rep.get("steps") or []],
            {k: readings.get(k) for k in ("slides", "placeholder_scan_status",
                                          "placeholder_hits")})

    add("example.minimal_clean_vs_todo", "minimal_example", example_base,
        os.path.join(SKILL, "examples", "minimal", "run_example.py"),
        ["--plan", dirty_plan_todo, "--out", os.path.join(O, "minimal_example_dirty")],
        lambda rep: (
            rep.get("status") == "failed"
            and any(s.get("step") == "scan_placeholders" and s.get("rc") == 1
                    and (s.get("hit_count") or 0) > 0 for s in rep.get("steps") or []),
            "status=%s steps=%s" % (
                rep.get("status"),
                [(s.get("step"), s.get("rc"), s.get("hit_count")) for s in rep.get("steps") or []])),
        "examples/minimal 可跑：干净计划 4 步全 rc=0（6 页、占位符扫描 pass）；"
        "往计划塞一个 TODO 后示例在 scan_placeholders 一步 rc=1 —— 示例能跑且检查真的会红")
    return cases


def rounding_state_base(rep):
    return not any(e.get("state") in ("numeric_rounding",)
                   for e in rep.get("by_number") or [])


def lineage_state(rep):
    """check_inheritance 把结论放在 template_inheritance 里，不在顶层。"""
    ti = rep.get("template_inheritance") or {}
    return ti.get("lineage_state") or rep.get("lineage_state")


def measure(R, O):
    """基线产物的实测数字 —— 文档里引用的数只能从这里抄。"""
    chk = R.get("check_deck") or {}
    rnd = R.get("check_render") or {}
    num = R.get("audit_numbers_deck") or R.get("audit_numbers") or {}
    nar = R.get("validate_narrative") or {}
    res = R.get("make_result") or {}
    src = R.get("template_autopsy") or {}
    inherit = R.get("check_inheritance") or {}
    ev = R.get("verify_evidence") or {}
    deck_path = os.path.join(O, "presentation.pptx")
    pdf_path = os.path.join(O, "preview", "presentation.pdf")

    def size(p):
        return os.path.getsize(p) if os.path.exists(p) else None

    return {
        "deck_pages": chk.get("slides"),
        "compliance_checks": len(chk.get("compliance_checks") or []),
        "deck_errors": len(chk.get("errors") or []),
        "deck_warnings": len(chk.get("warnings") or []),
        "template_layout_count": len(src.get("layouts") or []),
        "lineage_state": lineage_state(inherit),
        "evidence_verified": ev.get("evidence_verified"),
        "evidence_checked": ev.get("evidence_checked"),
        "render_pages": rnd.get("pages"),
        "render_canvas_ratio": rnd.get("canvas_ratio"),
        "render_fonts": sorted({f for p in (rnd.get("per_page") or [])
                                for f in p.get("fonts") or []}),
        "render_unembedded": len(rnd.get("unembedded_fonts") or []),
        "render_out_of_page_text": len(rnd.get("out_of_page_text") or []),
        "render_clipped_images": len(rnd.get("clipped_images") or []),
        "render_substitutions": len(rnd.get("font_substitutions") or []),
        "numbers_total": num.get("numbers_total"),
        "numbers_verified": num.get("numbers_verified"),
        "numbers_issues": num.get("issues"),
        "notes_chars": nar.get("notes_total_chars"),
        "result_status": res.get("status"),
        "result_contract_fields": len([k for k in ("case_id", "status", "editable_source",
                                                   "export_artifact", "content_map",
                                                   "compliance_checks", "exceptions")
                                       if k in (res or {})]),
        "result_compliance_checks": len(res.get("compliance_checks") or []),
        "deck_bytes": size(deck_path),
        "pdf_bytes": size(pdf_path),
    }


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False,
                                 description="offline self-test with negative injections")
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--only", default=None, help="只跑 id 含该子串的断言")
    args = ap.parse_args(argv)

    tmp = tempfile.mkdtemp(prefix="deck2-selftest-")
    W = os.path.join(tmp, "work")
    O = os.path.join(tmp, "output")
    os.makedirs(W, exist_ok=True)
    os.makedirs(O, exist_ok=True)
    ctx = {"root": W, "W": W, "O": O}

    stages = []
    try:
        stages = baseline(ctx)
        R = {s["stage"]: s["report"] for s in stages}

        cases = build_cases(ctx, R)
        if args.only:
            cases = [c for c in cases if args.only in c["id"]]

        results = []
        for c in cases:
            # 基线报告的来源：按检查属于哪个阶段取（不在本包里猜）
            base_rep = base_report_for(c["check"], R)
            b_ok, b_ev = c["base_fn"](base_rep)
            try:
                r = run(c["script"], c["args"], ctx["root"], allow_rc=(0, 1, 2, 3),
                        extra_env=c.get("extra_env"))
                bad_ok, b_ev2 = c["bad_fn"](r["report"])
                rc = r["rc"]
            except Exception as e:                     # pragma: no cover
                bad_ok, b_ev2, rc = False, "注入失败：%r" % e, -1
            results.append({
                "id": c["id"], "check": c["check"], "why": c["why"],
                "baseline": "pass" if b_ok else "fail",
                "baseline_evidence": str(b_ev)[:200],
                "injected": "fail" if bad_ok else "pass",
                "injected_evidence": str(b_ev2)[:240],
                "rc": rc,
                "passed": bool(b_ok and bad_ok),
            })
        # ★ 实测数字必须在删临时目录**之前**取（旧实现放在 finally 之后，
        #   于是 deck_bytes/pdf_bytes 恒为 null —— 文档里的数就成了空口）。
        measured = measure(R, O)
    finally:
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)

    stage_fail = [s["stage"] for s in stages if s["rc"] not in (0,)]
    failed = [r for r in results if not r["passed"]]
    status = "pass" if (results and not failed and not stage_fail) else "fail"

    report = {
        "schema": "deck2-selftest/v1",
        "status": status,
        "assertions_total": len(results),
        "assertions_passed": len(results) - len(failed),
        "baseline_stages": [{"stage": s["stage"], "rc": s["rc"]} for s in stages],
        "baseline_failed_stages": stage_fail,
        "measured": measured,
        "assertions": results,
        "tmp_dir": tmp if args.keep else None,
    }
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(report, ensure_ascii=False, indent=1) + "\n")

    # 人看的表
    print("基线阶段：" + "  ".join("%s rc=%s" % (s["stage"], s["rc"]) for s in stages))
    print("")
    print("%-4s %-34s %-14s %-9s %-9s %s" %
          ("", "assertion", "check", "baseline", "injected", "evidence"))
    for r in results:
        print("%-4s %-34s %-14s %-9s %-9s %s" %
              ("ok" if r["passed"] else "FAIL", r["id"][:34], r["check"][:14],
               r["baseline"], r["injected"], r["injected_evidence"][:70]))
    print("")
    print(json.dumps({"status": status, "assertions": len(results),
                      "failed": [r["id"] for r in failed],
                      "measured": {k: measured.get(k) for k in (
                          "deck_pages", "compliance_checks", "render_pages",
                          "render_canvas_ratio", "render_fonts", "render_unembedded",
                          "render_out_of_page_text", "render_clipped_images",
                          "numbers_total", "numbers_verified", "numbers_issues",
                          "notes_chars", "result_status", "result_contract_fields",
                          "deck_bytes", "pdf_bytes")},
                      "tmp_dir": report["tmp_dir"]}, ensure_ascii=False))
    return 0 if status == "pass" else 2


def base_report_for(check, R):
    """该判据的基线报告来自哪个阶段。"""
    mapping = {
        "narrative_mainline_missing": "validate_narrative",
        "narrative_role_coverage": "validate_narrative",
        "narrative_order_violation": "validate_narrative",
        "slide_overdense": "validate_narrative",
        "notes_missing": "validate_narrative",
        "notes_over_budget": "validate_narrative",
        "claim_too_long": "validate_narrative",
        "figure_caption_label_mismatch": "validate_narrative",
        "no_text_overflow": "check_deck",
        "slide_count_matches_plan": "check_deck",
        "placeholder_filled": "check_deck",
        "every_slide_layout_exists_in_template": "check_deck",
        "min_font_floor": "check_deck",
        "no_shape_overlap": "check_deck",
        "render_page_count_matches_deck": "check_render",
        "render_page_size_matches_canvas": "check_render",
        "render_text_within_page": "check_render",
        "render_text_not_empty": "check_render",
        "render_fonts_embedded": "check_render",
        "render_images_not_clipped": "check_render",
        "render_font_substituted": "check_render",
        "plan_check": "validate_plan",
        "numeric_rounding": "audit_numbers",
        "numeric_not_found": "audit_numbers",
        "numeric_scale": "audit_numbers",
        "deck_numbers_not_in_plan": "audit_numbers_deck",
        "invalid_exceptions": "audit_numbers",
        "not_checked": "audit_numbers",
        "PCE99.9": "audit_numbers",
        "PCE42.2": "audit_numbers",
        "numbers_unchecked": "audit_numbers",
        "formula_subscript": "audit_numbers",
        "lineage_state": "check_inheritance",
        "status": "make_result",
        "surplus_deck_pages": "build_deck",
        # R3：这三条判据都来自 make_result 的产物三查
        "artifact_openable": "make_result",
        "artifact_not_empty": "make_result",
        "deck_pages_match_evidence": "make_result",
        "exceptions": "make_result",
        # F4 内容核验 + 降级留痕 + 豁免可见性
        "deck_content_matches_plan": "make_result",
        "degraded": "check_render",
        "degraded_result": "make_result",
        "build_deck_available": "build_deck",
        "deck_reverse_check": "audit_numbers_deck",
        "numbers_traceable": "make_result",
        "workorder_items_resolved": "make_result",
        "workorder_items_not_applicable": "make_result",
        "workorder_report_source": "make_result",
        "plan_assist_case_slide_count": "plan_assist",
        "plan_assist_case_metadata": "plan_assist_meta",
        "plan_assist_material_shapes": "plan_assist_material",
        "workorder_subtitle_derived": "workorder_run",
        "version_record_fingerprint": "make_result",
        "evidence_notes_in_delivery": "make_result",
        "evidence_locator_present": "make_result",
        "contract_fields_source": "make_result",
        "change_log": "make_result",
        # R2：残留占位符扫描 / 输入自动发现 / 最小示例
        "placeholder_residue": "scan_placeholders",
        "placeholder_residue_make_result": "make_result",
        "discover_complete": "discover",
        "minimal_example": "minimal_example",
    }
    return R.get(mapping.get(check, ""), {})


if __name__ == "__main__":
    sys.exit(main())
