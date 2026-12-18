#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover.py — 输入自动发现：模板 / 起始稿件 / paper（源材料）/ 工单 / case。

为什么需要它
------------
平台的固定案例不会在命令行里逐个点明 `target-template.pptx` 和
`editing/starting-deck.pptx` 在哪；它们散在 `/input`、`case.json` 的某个键、
或工单的附件路径里。**没显式给路径时**，调用方要么漏掉模板（退到内置版式却
声称"按模板排版"），要么把随便一个 pptx 当起始稿件（改了错的文件）。
本脚本把"去哪找、按什么优先级找、找不到/有歧义时怎么办"变成一份可核验的清单。

发现规则（按优先级，高优先级命中后**不再**往低优先级找）
--------------------------------------------------------
1. **显式参数**：`--template` / `--starting-deck` / `--paper` / `--workorder`。
   显式路径不存在 → `not_found`（source=explicit），**不拿目录里的别的文件顶替**。
2. **case / workorder 内的路径引用**：递归找形如 `template` / `starting_deck` /
   `paper` / `material` / `workorder` 等键（或文件名本身带 template / starting /
   paper / material / workorder）的字符串；相对路径按该 JSON 所在目录解析。
3. **目录扫描**：`--root`（默认 `/input`，不存在则 `.`）下至多两层，跳过
   `output/`、`work/`、`tmp/`、`preview/`、`figures/`、隐藏目录与临时锁文件
   （`~$*`）—— 产物目录里的 pptx 不是输入。按文件名判角色：
   * `*.potx` / `*template*.pptx` / `master*.pptx` → template
   * `*starting*.pptx` / `start-deck*.pptx` / `editing/` 下的 pptx → starting_deck
   * `*.pdf` → paper；`paper*.json` / `material*.json`（须含 page_text/sections/figures）
     或 `material*.txt` / `paper*.txt` / `source*.txt` → paper
   * `*workorder*.json` / `*work-order*.json` → workorder
   **其他 pptx 不猜**（可能是产物、模板或草稿）。

歧义与缺失（不猜）
------------------
* 同一优先级命中 **>1** 个候选 → `status="ambiguous"`、`path=null`，列出候选并给
  `next_action`（请显式传参）。不去挑"看起来最新"的那个。
* 一个都没有 → `status="not_found"`、`path=null`，`next_action` 写明**如实降级**：
  - 模板缺失 → 走内置版式 + `result.json.exceptions` 写明，不得声称套了模板；
  - 起始稿件缺失 → 从模板/内置版式新建，change_log 写明未就地编辑；
  - 源材料缺失 → `audit_numbers` 记 `not_checked`、`verify_evidence` 不给 pass，
    不得按领域标签补造内容；
  - 工单缺失 → 跳过工单步骤，`workorder_run` 记 `absent`，不得假装执行过。

退出码
------
0 = 探针本身完成（**是否找全看 `results[*].status` 与 `unresolved`**）；
2 = 参数错误 / `--root` 不存在且没有显式输入可查。

用法
----
  python discover.py --root /input --out discovery.json
  python discover.py --root /input --case /input/case.json --template /input/tpl.pptx
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROLES = ("template", "starting_deck", "paper", "workorder")
EXCLUDE_DIRS = {"output", "work", "tmp", "preview", "figures", "fig_auto",
                "__pycache__", ".git", "node_modules", ".dsh"}
MAX_DEPTH = 2

NEXT_ACTION = {
    "template": ("未找到模板：走内置版式，并在 result.json.exceptions 里写明"
                 "「未按模板排版」；**不得声称已套模板**。有模板时用 --template 显式指定。"),
    "starting_deck": ("未找到起始稿件：从模板/内置版式新建，并在 change_log 写明"
                      "「未就地编辑」；不得把别的 pptx 当起始稿改。"),
    "paper": ("未找到源材料：audit_numbers 记 not_checked、verify_evidence 不给 pass；"
              "**不得按领域标签补造内容或数字**。有材料时用 --paper 显式指定。"),
    "workorder": ("未找到工单：跳过工单步骤，workorder_run 记 absent；"
                  "**不得假装执行过工单**。有工单时用 --workorder 显式指定。"),
}
AMBIGUOUS_NEXT = ("存在 %d 个同级候选：**不自动选择（不猜）**。"
                  "请用对应显式参数指定其一：%s")
OPT = {"template": "--template", "starting_deck": "--starting-deck",
       "paper": "--paper", "workorder": "--workorder"}


def _load_json_lenient(path):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig", errors="replace"))
    except Exception:
        return None


def _norm(path):
    return os.path.abspath(os.path.normpath(path))


def _role_of_hint(key, value):
    """由一个键名 + 字符串值判断它像哪类输入；不像就返回 None。"""
    k = str(key or "").lower()
    base = os.path.basename(value.replace("\\", "/")).lower()
    ext = os.path.splitext(base)[1]
    if ext == ".potx":
        return "template"
    if ext == ".pptx":
        if ("start" in k or "starting" in k or "editing" in k or "draft" in k
                or "起始" in k or "starting" in base or "start-deck" in base
                or "start_deck" in base):
            return "starting_deck"
        if ("template" in k or "模板" in k or "master" in k
                or "template" in base or base.startswith("master")):
            return "template"
        return None
    if ext == ".pdf":
        return "paper"
    if ext == ".json":
        if ("workorder" in k or "work-order" in k or "work_order" in k or "工单" in k
                or "workorder" in base or "work-order" in base):
            if "report" in base or "report" in k:
                return None
            return "workorder"
        if (any(w in k for w in ("paper", "material", "source")) or "论文" in k
                or "材料" in k or base.startswith(("paper", "material"))):
            return "paper"
        return None
    if ext == ".txt":
        if (any(w in k for w in ("paper", "material", "source")) or "论文" in k
                or "材料" in k or base.startswith(("paper", "material", "source"))):
            return "paper"
    return None


def _looks_like_path(s):
    if not s or len(s) > 400 or "\n" in s or "\r" in s or "\t" in s:
        return False
    if s.startswith(("http://", "https://", "data:")):
        return False
    if any(ch in s for ch in "。，；：！？、（）【】"):
        return False
    return bool(os.path.splitext(s)[1])


def _hints_from_doc(doc, base_dir, root, doc_name):
    """递归读 case/workorder 文档里的路径引用。返回 ({role:[{path,source}]}, [missing])。"""
    found = {r: [] for r in ROLES}
    missing = []

    def walk(node, keypath):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, keypath + [str(k)])
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, keypath + [str(i)])
        elif isinstance(node, str):
            s = node.strip()
            if not _looks_like_path(s):
                return
            role = _role_of_hint(keypath[-1] if keypath else "", s)
            if not role:
                return
            tried = []
            cands = []
            if os.path.isabs(s):
                tried.append(s)
                cands.append(s)
            else:
                tried.append(_norm(os.path.join(base_dir, s)))
                if root:
                    tried.append(_norm(os.path.join(root, s)))
                cands = [p for p in tried if p]
            hit = next((p for p in cands if os.path.exists(p)), None)
            src = "%s:%s" % (doc_name, ".".join(keypath))
            if hit:
                found[role].append({"path": _norm(hit), "source": src})
            else:
                missing.append({"source": src, "value": s, "searched": tried})

    walk(doc, [])
    return found, missing


def _role_of_file(path, is_paper_json):
    name = os.path.basename(path).lower()
    stem, ext = os.path.splitext(name)
    parent = os.path.basename(os.path.dirname(path)).lower()
    if ext == ".potx":
        return "template"
    if ext == ".pptx":
        if any(t in name for t in ("starting", "start-deck", "start_deck", "起始")):
            return "starting_deck"
        if "template" in name or stem in ("master", "master-deck", "target-template"):
            return "template"
        if parent == "editing":
            return "starting_deck"
        return None
    if ext == ".pdf":
        return "paper"
    if ext == ".txt":
        if any(t in stem for t in ("paper", "material", "source", "manuscript")):
            return "paper"
        return None
    if ext == ".json":
        if "workorder" in stem or "work-order" in stem or "work_order" in stem:
            # 产物/报告不是输入：workorder_report.json、*_report.json 一律不算工单
            if "report" in stem or stem.endswith("_out"):
                return None
            return "workorder"
        if stem.startswith(("paper", "material")) and is_paper_json(path):
            return "paper"
        return None
    return None


def _scan_dir(root):
    """目录扫描（≤2 层，跳过产物/临时目录）。返回 ({role:[paths]}, searched_dirs)。"""
    found = {r: [] for r in ROLES}
    searched_dirs = []
    if not root or not os.path.isdir(root):
        return found, searched_dirs
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirnames[:] = sorted(d for d in dirnames
                             if d.lower() not in EXCLUDE_DIRS and not d.startswith("."))
        if depth >= MAX_DEPTH:
            dirnames[:] = []
        searched_dirs.append(_norm(dirpath))
        for fn in sorted(filenames):
            if fn.startswith("~$"):
                continue
            p = os.path.join(dirpath, fn)
            role = _role_of_file(p, _is_paper_json)
            if role and _norm(p) not in found[role]:
                found[role].append(_norm(p))
    return found, searched_dirs


def _is_paper_json(path):
    d = _load_json_lenient(path)
    return isinstance(d, dict) and any(k in d for k in ("page_text", "sections", "figures"))


def _resolve_role(role, explicit, hint_cands, scan_paths):
    """单角色裁决：explicit > hints > dir-scan；同级多候选 → ambiguous，不猜。"""
    if explicit:
        p = _norm(explicit)
        if os.path.exists(p):
            return {"role": role, "status": "found", "path": p, "source": "explicit",
                    "candidates": [p], "next_action": None}
        return {"role": role, "status": "not_found", "path": None, "source": "explicit",
                "candidates": [], "reason": "显式路径不存在：%s" % explicit,
                "next_action": ("显式路径不存在：**不另找替代文件顶替**。修正 %s 路径后重跑；"
                                "若确实没有，按缺失降级并在 result.json 里写明。"
                                % OPT[role])}
    if hint_cands:
        paths = []
        for c in hint_cands:
            if c["path"] not in paths:
                paths.append(c["path"])
        sources = sorted({c["source"] for c in hint_cands})
        level = "case/workorder 引用"
        src = sources[0] if len(sources) == 1 else "hints"
    else:
        paths = list(scan_paths or [])
        level = "目录扫描"
        src = "dir-scan"
    if len(paths) == 1:
        return {"role": role, "status": "found", "path": paths[0], "source": src,
                "candidates": paths, "next_action": None}
    if len(paths) > 1:
        return {"role": role, "status": "ambiguous", "path": None, "source": level,
                "candidates": paths,
                "next_action": AMBIGUOUS_NEXT % (len(paths), OPT[role])}
    return {"role": role, "status": "not_found", "path": None, "source": "none",
            "candidates": [], "next_action": NEXT_ACTION[role]}


def _find_case(root, explicit_case, searched):
    if explicit_case:
        p = _norm(explicit_case)
        searched.append(p)
        if os.path.exists(p):
            return {"path": p, "source": "explicit", "status": "found"}
        return {"path": None, "source": "explicit", "status": "not_found",
                "searched": [p], "reason": "显式路径不存在"}
    cands = []
    for rel in ("case.json", os.path.join("input", "case.json")):
        p = _norm(os.path.join(root, rel)) if root else None
        if p:
            searched.append(p)
            if os.path.exists(p) and p not in cands:
                cands.append(p)
    if len(cands) == 1:
        return {"path": cands[0], "source": "root-scan", "status": "found"}
    if len(cands) > 1:
        return {"path": None, "source": "root-scan", "status": "ambiguous",
                "candidates": cands,
                "next_action": "多个 case.json 候选：不自动选择（不猜）；请用 --case 显式指定。"}
    return {"path": None, "source": "none", "status": "not_found", "searched": searched,
            "next_action": ("未找到 case.json：页数/受众/时长以任务说明为准，"
                            "缺的进 exceptions，不编；可用 --case 显式指定。")}


def discover(root=None, case=None, workorder=None, template=None,
             starting_deck=None, paper=None):
    root_abs = _norm(root) if root else None
    root_exists = bool(root_abs and os.path.isdir(root_abs))
    searched_dirs = []
    scan = {r: [] for r in ROLES}

    case_res = _find_case(root_abs, case, searched_dirs) if (root_abs or case) else {
        "path": None, "source": "none", "status": "not_found", "searched": [],
        "next_action": "未给 --root / --case：无法发现输入。"}

    hint_cands = {r: [] for r in ROLES}
    hints_missing = []

    docs = []
    if case_res.get("status") == "found" and case_res.get("path"):
        doc = _load_json_lenient(case_res["path"])
        if isinstance(doc, (dict, list)):
            docs.append((doc, os.path.dirname(case_res["path"]), os.path.basename(case_res["path"])))
        else:
            case_res["status"] = "unreadable"
            case_res["reason"] = "case.json 读不出 JSON"
    if workorder:
        wpath = _norm(workorder)
        if os.path.exists(wpath):
            doc = _load_json_lenient(wpath)
            if isinstance(doc, (dict, list)):
                docs.append((doc, os.path.dirname(wpath), os.path.basename(wpath)))
    if root_exists:
        scan, searched_dirs = _scan_dir(root_abs)
        for w in scan["workorder"]:
            doc = _load_json_lenient(w)
            if isinstance(doc, (dict, list)):
                docs.append((doc, os.path.dirname(w), os.path.basename(w)))

    for doc, base_dir, name in docs:
        got, miss = _hints_from_doc(doc, base_dir, root_abs, name)
        for r in ROLES:
            for c in got[r]:
                if c["path"] not in [x["path"] for x in hint_cands[r]]:
                    hint_cands[r].append(c)
        hints_missing.extend(miss)

    # 目录扫描也要把显式 workorder 的目录纳入（若 root 之外）
    if workorder and os.path.isdir(os.path.dirname(_norm(workorder))):
        d = os.path.dirname(_norm(workorder))
        if _norm(d) not in searched_dirs and (not root_exists or not _norm(d).startswith(root_abs + os.sep)):
            extra, dirs = _scan_dir(d)
            for r in ROLES:
                for p in extra[r]:
                    if p not in scan[r]:
                        scan[r].append(p)
            searched_dirs.extend(dirs)

    # 若 case 给了，把 case 所在目录也扫一遍（case 常常不在 root 下）
    if case_res.get("path"):
        cdir = os.path.dirname(case_res["path"])
        if _norm(cdir) not in searched_dirs:
            extra, dirs = _scan_dir(cdir)
            for r in ROLES:
                for p in extra[r]:
                    if p not in scan[r]:
                        scan[r].append(p)
            searched_dirs.extend(dirs)

    explicit = {"template": template, "starting_deck": starting_deck,
                "paper": paper, "workorder": workorder}
    results = {}
    for r in ROLES:
        res = _resolve_role(r, explicit.get(r), hint_cands[r], scan[r])
        res["searched_dirs"] = searched_dirs
        results[r] = res

    found = {r: results[r]["path"] for r in ROLES if results[r]["status"] == "found"}
    unresolved = [r for r in ROLES if results[r]["status"] == "not_found"]
    ambiguous = [r for r in ROLES if results[r]["status"] == "ambiguous"]
    report = {
        "schema": "input-discovery/v1",
        "root": root_abs,
        "root_exists": root_exists,
        "case": case_res,
        "results": results,
        "found": found,
        "unresolved": unresolved,
        "ambiguous": ambiguous,
        "hints_missing": hints_missing,
        "searched_dirs": searched_dirs,
        "status": "complete" if not unresolved and not ambiguous else "partial",
        "note": ("发现结果只是候选与建议：explicit > case/workorder 引用 > 目录扫描；"
                 "同级多候选判 ambiguous 不猜；缺失时按 results[*].next_action 如实降级，"
                 "并在 result.json 的 exceptions/uncertainty 里写明。"),
    }
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False,
                                 description="discover template / starting deck / paper / workorder inputs")
    ap.add_argument("--root", default=None,
                    help="输入目录（默认 /input；不存在则当前目录）")
    ap.add_argument("--case", default=None)
    ap.add_argument("--workorder", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--starting-deck", dest="starting_deck", default=None)
    ap.add_argument("--paper", default=None)
    ap.add_argument("--out", default=None, help="报告写入路径（JSON）")
    args = ap.parse_args(argv)

    root = args.root
    if not root:
        root = "/input" if os.path.isdir("/input") else os.getcwd()
    if not os.path.isdir(root) and not any(
            (args.case, args.workorder, args.template, args.starting_deck, args.paper)):
        rep = {"schema": "input-discovery/v1", "status": "error",
               "root": root, "root_exists": False,
               "reason": "输入目录不存在且没有显式输入：%s" % root,
               "results": {}, "found": {}, "unresolved": list(ROLES),
               "ambiguous": [], "next_action": "指定 --root 或显式路径；无输入时如实降级。"}
        print(json.dumps(rep, ensure_ascii=False))
        return 2

    rep = discover(root=root, case=args.case, workorder=args.workorder,
                   template=args.template, starting_deck=args.starting_deck,
                   paper=args.paper)
    out = json.dumps(rep, ensure_ascii=False, indent=1)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(out + "\n")
    summary = {
        "status": rep["status"],
        "found": rep["found"],
        "unresolved": rep["unresolved"],
        "ambiguous": rep["ambiguous"],
        "next_actions": {r: rep["results"][r].get("next_action")
                         for r in ROLES if rep["results"][r].get("next_action")},
        "out": args.out,
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
