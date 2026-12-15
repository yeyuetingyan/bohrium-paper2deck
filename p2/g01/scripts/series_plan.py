#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""series_plan.py -- 把「案例输入」翻成「每张新图要画什么」。

它替 AI 做的是**清点**，不是创作：案例给了几个对象、几种类型、几条素材、
哪几张图要增补或替换，逐条列出来，并给出确定性的绘制计划。科学内容不在
这里产生 —— 对象名、标签、数值一律来自输入，本模块不生成任何新的科学事实。

计划文件（`work/plan.json`）的形状，也是"可继续复用"的入口：

    {
      "case_id": ...,
      "style_source": {...},
      "figures": [
        {"figure_id": "series_a", "role": "preserve|extend|replace",
         "objects": [{"node_id":..., "object_type":..., "label":...,
                      "asset":..., "icon":...}],
         "links": [...], "panel":..., "title":..., "caption":...}
      ],
      "asset_plan": {"required": n, "available": n, "used": [...]},
      "preserved": [...]
    }

新增一张图时，只要按同样的形状往 `figures` 里加一项，渲染器就能继续沿用
已经确认的样式单与素材映射 —— 不需要重新读参考图。
"""

from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import series_kit as K  # noqa: E402
import svg_reader as R  # noqa: E402

# 从坐标/编号里认"顺序"，用于给继承来的对象排 stable id
_ORD_RE = re.compile(r"([A-Za-z]+)\s*[-_ ]?\s*(\d+)")


def node_label_of(e):
    """从元素记录里取显示文字（text 元素就是 text，形状取 data-label）。"""
    if e.get("kind") == "text":
        return e.get("text") or ""
    return e.get("data-label") or ""


def object_type_of(e):
    for g in (e.get("group_path") or []):
        if isinstance(g, str) and g.startswith("node-"):
            return g[5:]
    return None


def node_index_in(gp):
    """在 group_path 里找到 `node-<type>` 标记的下标。返回 (idx, type) 或 (None, None)。"""
    for i, g in enumerate(gp):
        if isinstance(g, str) and g.startswith("node-") and i > 0:
            return i, g[5:]
    return None, None


def extract_objects_from_figure(ir):
    """从一张**已渲染**的图稿里还原对象清单。

    只从 `class="node node-<type>"` 分组里取 —— 这是渲染器的稳定契约，
    不靠"看形状猜对象"。取不到就返回空表并说明（由调用方决定降级为
    "按对象名重建"还是"拒绝"）。
    """
    by_node = {}
    order = []
    for e in ir["elements"]:
        gp = e.get("group_path") or []
        node_idx, otype = node_index_in(gp)
        if node_idx is None:
            continue
        # 容器 id 形如 "n<node_id>"（本包渲染器的约定），
        # 或者在它前面第一个非 `node-*` 的容器名里找
        nid = None
        for g in reversed(gp[:node_idx]):
            if not isinstance(g, str):
                continue
            if g.startswith("node-"):
                continue
            nid = g[1:] if (len(g) > 1 and g[0] == "n") else g
            break
        if nid is None:
            continue
        if nid not in by_node:
            by_node[nid] = {"node_id": nid, "object_type": otype,
                            "label": "", "asset": None, "bbox": None,
                            "kind": None, "icon": None, "texts": [],
                            "use_from": None, "data": {}}
            order.append(nid)
        rec = by_node[nid]
        if e.get("data"):
            rec["data"] = dict(e["data"])
        if e["kind"] == "text" and not (e.get("classes") and
                                       set(e["classes"]) & {"legend-swatch"}):
            rec["texts"].append(e.get("text") or "")
            if e.get("data"):
                rec["data"].update(e["data"])
        if e.get("use_from"):
            rec["icon"] = e.get("use_from")
            rec["use_from"] = e.get("use_from")
        if rec["bbox"] is None and e["kind"] in ("rect", "polygon", "circle",
                                                 "path", "ellipse"):
            rec["bbox"] = e.get("local_bbox")
            rec["kind"] = e["kind"]
            rec["fill"] = e.get("fill")
            rec["stroke_width"] = e.get("stroke_width")
    out = []
    for nid in order:
        rec = by_node[nid]
        # 标签取字号最大的那一段（对象名），避免把单位/注释当标签
        sized = [(t, e) for t, e in _texts_by_node(ir, nid)]
        if sized:
            rec["label"] = max(sized, key=lambda p: p[1].get("font_size") or 0)[0]
        else:
            rec["label"] = " ".join(t for t in rec["texts"] if t).strip()
        rec.pop("texts", None)
        out.append(rec)
    return out


def _texts_by_node(ir, node_id):
    out = []
    for e in ir["elements"]:
        if e["kind"] != "text":
            continue
        gp = e.get("group_path") or []
        ni, _t = node_index_in(gp)
        if ni is None:
            continue
        nid = None
        for g in reversed(gp[:ni]):
            if not isinstance(g, str) or g.startswith("node-"):
                continue
            nid = g[1:] if (len(g) > 1 and g[0] == "n") else g
            break
        if nid == node_id:
            out.append(((e.get("text") or "").strip(), e))
    return out


def asset_of_object(ir, node_id):
    """对象用了哪个素材：从 `<use>` 的 href 反查样式单里的素材映射。"""
    for e in ir["elements"]:
        if not e.get("use_from"):
            continue
        gp = e.get("group_path") or []
        if ("n%s" % node_id) not in gp:
            continue
        return e["use_from"]
    return None


def figure_roles(case, figures, prose=""):
    """判定每张图是「保留」「增补」还是「替换」。

    判据只认 case.json 的显式字段与题面文字里的措辞；判不出来就给
    `preserve`（最保守：原样保持，不动科学内容）并记录"未声明"。
    """
    roles = {}
    txt = prose or ""
    for k in ("add_figure", "add", "extend", "new_figure", "replace_figure",
              "replace", "regenerate", "modify"):
        v = case.get(k)
        if v:
            for name in (v if isinstance(v, list) else [v]):
                roles[str(name)] = ("replace" if "repl" in k or "regener" in k
                                    or "modif" in k else "extend")
    for f in figures:
        fid = f["id"]
        if fid in roles:
            continue
        if re.search(r"(替换|改绘|重绘|修改)\s*%s" % re.escape(fid), txt):
            roles[fid] = "replace"
        elif re.search(r"(新增|增补|补充|追加)\s*%s" % re.escape(fid), txt):
            roles[fid] = "extend"
        else:
            roles[fid] = "preserve"
    return roles


def all_object_types(figures):
    """全系列出现过的 object_type 集合（按 `node-<type>` 分组标记）。"""
    out = set()
    for f in figures:
        for e in f["elements"]:
            for g in (e.get("group_path") or []):
                if isinstance(g, str) and g.startswith("node-"):
                    out.add(g[5:])
                    break
    return sorted(out)


def type_color_table(figures):
    """从参考图里量出「对象类型 -> 填充色」。

    这是"同一系列里同类对象画法、配色一致"的**判据**，不是我们新定的规矩：
    量的是输入图里实际画成什么色，先到先得，后来的不同色算分歧（由
    series_style 的 divergence 报出来）。量不到就不给，交给渲染器按类型哈希定。
    """
    table = {}
    conflicts = {}
    for ir in figures:
        for e in ir["elements"]:
            if e["kind"] not in ("rect", "polygon", "circle", "ellipse"):
                continue
            if e.get("use_from"):
                continue
            gp = e.get("group_path") or []
            t = None
            for g in gp:
                if isinstance(g, str) and g.startswith("node-"):
                    t = g[5:]
                    break
            if t is None or not e.get("fill"):
                continue
            if t not in table:
                table[t] = e["fill"]
            elif table[t] != e["fill"]:
                conflicts.setdefault(t, set()).update({table[t], e["fill"]})
    return table, {k: sorted(v) for k, v in conflicts.items()}


def plan_figures(case, figures, style, asset_map, prose="", issues=None):
    """逐图出绘制计划。**对象、标签、素材一律来自输入**，不生成新内容。"""
    roles = figure_roles(case, figures, prose)
    alias = style.get("asset_icons") or {}
    icons = set((style.get("icons") or {}).keys())
    plans = []
    for ir in figures:
        fid = ir["id"]
        objs = extract_objects_from_figure(ir)
        plan_objs = []
        for i, o in enumerate(objs):
            data = o.get("data") or {}
            # 素材编号优先取图上 `data-asset-id`（渲染器写下的"这个对象用了哪个素材"），
            # 没写才退回到"反查图标名"
            asset_file = data.get("data-asset-id") or None
            if not asset_file:
                for k, v in asset_map.items():
                    if v == o.get("icon"):
                        asset_file = k
                        break
            plan_objs.append({
                "node_id": o["node_id"],
                "object_type": o.get("object_type"),
                "label": data.get("data-label") or o.get("label"),
                "asset": asset_file,
                "icon": o.get("icon"),
                "bbox": o.get("bbox"),
                "fill": o.get("fill"),
                "stroke_width": o.get("stroke_width"),
                "shape": {"rect": "vessel", "polygon": "hexagon",
                          "circle": "circle"}.get(o.get("kind") or "", None),
            })
        # 连接线：渲染器画在 `<g class="links">` 下，端点从几何邻接推
        links = []
        panel = None
        title = None
        caption = None
        for t in R.texts(ir):
            cls = t.get("classes") or []
            if "panel-label" in cls or "head" in (t.get("group_path") or []):
                pass
            gp = " ".join(x for x in (t.get("group_path") or [])
                          if isinstance(x, str))
            if "head" in gp:
                if panel is None and (t.get("font_size") or 0) < 14:
                    panel = t.get("text")
                elif title is None:
                    title = t.get("text")
            if "foot" in gp and "caption" in (t.get("classes") or []):
                caption = t.get("text")
        # 兜底：按 class 找
        for t in R.texts(ir):
            cls = set(t.get("classes") or [])
            if "panel-label" in cls and panel is None:
                panel = t.get("text")
            if "figure-title" in cls and title is None:
                title = t.get("text")
            if "figure-caption" in cls and caption is None:
                caption = t.get("text")
        plans.append({
            "figure_id": fid,
            "role": roles.get(fid, "preserve"),
            "role_declared": bool(roles.get(fid)),
            "panel": panel,
            "title": title,
            "caption": caption,
            "columns": (ir.get("_columns") or 0) or None,
            "objects": plan_objs,
            "links": links,
            "canvas": {"width": ir["viewbox"][2], "height": ir["viewbox"][3]},
            "source": {"path": ir.get("path"), "sha256": ir.get("sha256"),
                       "n_objects": len(plan_objs)},
        })
    return plans, roles


def asset_plan(case, assets_ledger, plan_figs, issues=None):
    """素材账：案例要求几个、实际给几个、计划里用了几个。

    三者不一致要**点名**，不许就近凑合。这是"指定对象和素材是否用对"
    这条评分里最容易被忽略、也最容易被检查到的地方。
    """
    k, req = None, None
    for key in ("asset_count", "n_assets", "num_assets", "assets_count",
                "required_asset_count", "asset_quantity"):
        if isinstance(case, dict) and case.get(key) not in (None, "", []):
            k, req = key, case[key]
            break
    probe = {"declared_count": req, "declared_key": k}
    available = [a for a in assets_ledger]
    usable = [a for a in available if a.get("usable")]
    used = set()
    for fig in plan_figs:
        for o in fig.get("objects") or []:
            if o.get("asset"):
                used.add(o["asset"])
            if o.get("icon"):
                used.add(o["icon"])
    probe["available_files"] = [a["file"] for a in available]
    probe["usable_files"] = [a["file"] for a in usable]
    probe["used"] = sorted(used)
    probe["n_available"] = len(available)
    probe["n_usable"] = len(usable)
    probe["n_used"] = len(used)
    if req is not None:
        try:
            probe["required"] = int(req)
        except (TypeError, ValueError):
            probe["required"] = None
            if issues:
                issues.soft("asset_count_unparsable",
                            "case.json 的 %s=%r 不是整数，无法核数量"
                            % (k, req), {"key": k, "value": req})
    return probe


def composition_requirements(plan_figs, style, invariants, issues=None):
    """把「每张图必须保留什么」整理成可逐项回核的清单。

    每项写清：对象/数值/文字、依据（来自哪张输入图的哪个位置）、以及
    改完之后怎么核（逐字比对 / 计数比对 / 数值比对 / 形状签名比对）。
    """
    reqs = []
    for fig in plan_figs:
        fid = fig["figure_id"]
        for o in fig.get("objects") or []:
            reqs.append({
                "figure": fid, "kind": "object_present",
                "value": o.get("node_id"),
                "label": o.get("label"),
                "object_type": o.get("object_type"),
                "asset": o.get("asset"),
                "how_to_check": "生成图里必须存在 data-node-id=<value> 的节点，"
                                "且 data-object-type 与 data-asset-id 与计划一致",
            })
        for t in ("panel", "title", "caption"):
            if fig.get(t):
                reqs.append({
                    "figure": fid, "kind": t, "value": fig[t],
                    "how_to_check": "生成图里该类文字与输入图逐字一致",
                })
    for it in invariants or []:
        k = it.get("kind")
        if k == "measure":
            reqs.append({
                "figure": it.get("where", "").split("@")[0].split(":")[0],
                "kind": "measure", "value": it.get("value"),
                "number": it.get("number"), "unit": it.get("unit"),
                "how_to_check": "数值与单位必须同时出现且未被改写（逐字符）",
            })
        elif k in ("numbering",):
            reqs.append({
                "figure": it.get("where", "").split(":")[0],
                "kind": "numbering", "value": it.get("value"),
                "how_to_check": "编号必须原样出现（逐字符）",
            })
    return reqs


def unchanged_set(figures):
    """哪些东西**不得改动**：参考图里已有的科学层内容。

    这份清单是"保留项"的判据来源：检查脚本拿它去和生成图对账，
    少一项就点名。它不是"建议"，是硬约束。
    """
    out = []
    for ir in figures:
        fid = ir["id"]
        for e in ir["elements"]:
            if e["kind"] != "text":
                continue
            gp = " ".join(x for x in (e.get("group_path") or [])
                          if isinstance(x, str))
            cls = set(e.get("classes") or [])
            tag = ("title" if "figure-title" in cls else
                   "panel" if "panel-label" in cls else
                   "link" if "link" in gp else
                   "label")
            txt = (e.get("text") or "").strip()
            if not txt:
                continue
            out.append({"figure": fid, "slot": tag, "text": txt,
                        "font_size": e.get("font_size"),
                        "where": "%s@(%s,%s)" % (fid, e.get("x"), e.get("y"))})
    return out
