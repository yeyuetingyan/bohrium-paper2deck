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
import svg_objects as O  # noqa: E402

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


def extract_objects_from_figure(ir, known_types=None, issues=None):
    """从一张图稿里还原对象清单。

    **两条路，按可靠度取**：

    1. 图里有 `class="node node-<type>"` 分组 —— 这是本包渲染器的稳定契约，
       直接读，最准；
    2. 没有标记（**真实导出的图稿都属于这一类**）—— 交给
       `svg_objects.infer_objects` 按几何聚类 + 就近文字推断。

    早先只有第 1 条路，于是案例给的真实图稿读出 **0 个对象**、生成的图是空白。
    第 2 条路不是"猜语义"，只是"把图里本来就画着的盒子与旁边那行字配起来"，
    并且推断依据会写进每个对象的 `inference` 字段。

    返回 `(objects, report)`：report 里带"没被对象领走的文字"（图题、面板标号、
    轴标题、外部注释）与推断依据 —— 那些文字必须原样保留。
    """
    by_node = {}
    order = []
    for e in ir["elements"]:
        gp = e.get("group_path") or []
        node_idx, otype = node_index_in(gp)
        d_all = e.get("data") or {}
        if node_idx is not None:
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
            if not nid:
                nid = d_all.get("data-node-id") or None
        else:
            # 没 class 标记、但图稿带 data-node-id（导出器/数据集写入的
            # 对象身份）：这仍是可靠的对象分组，不能因为少个 class 就
            # 把整张图读成 0 个对象。
            nid = (d_all.get("data-node-id") or "").strip() or None
            if not nid:
                continue
            if not otype:
                otype = d_all.get("data-object-type") or None
        if not nid:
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
        if e["kind"] in ("rect", "polygon", "circle", "path", "ellipse"):
            rec.setdefault("shapes", []).append(e)
    if not order:
        # 没有标记 -> 几何推断（真实导出的图稿都走这条）
        return O.infer_objects(ir, known_types=known_types, issue_sink=issues)
    # 每个对象的"主体"要在**全系列同一套判法**下挑：先排除背景/白，再取面积最大。
    # 早先直接取"第一个形状"，并且用的是 `local_bbox`（对象自己坐标系里的框）——
    # 两个都会出错：前者可能挑中图标里的白色图元（整图变白），后者让下游算出的
    # "对象顶边"恒为 0，于是图题被误判成普通注释、按原比例压回图上盖住内容。
    canvas_fill = O.canvas_fill_of(ir)
    for nid in order:
        rec = by_node[nid]
        body = O.pick_body_shape(rec.pop("shapes", []), canvas_fill)
        if body is not None:
            rec["bbox"] = body.get("bbox")          # 绝对坐标，不是 local
            rec["kind"] = body.get("kind")
            rec["fill"] = body.get("fill")
            rec["stroke_width"] = body.get("stroke_width")
    out = []
    for nid in order:
        rec = by_node[nid]
        # 标签取字号最大的那一段（对象名），避免把单位/注释当标签；
        # 同一字号的多行文字（换行标签被导出成多个 tspan/text）合并成主标签，
        # 其余字号较小的行原样收进 `extra_labels` —— **一条节点文字都不许丢**。
        sized = [(t, e) for t, e in _texts_by_node(ir, nid) if t]
        extra_labels = []
        if sized:
            max_sz = max((e.get("font_size") or 0) for _t, e in sized)
            main = [(e, t) for t, e in sized
                    if abs((e.get("font_size") or 0) - max_sz) < 0.26]
            rest = [(e, t) for t, e in sized
                    if abs((e.get("font_size") or 0) - max_sz) >= 0.26]
            main.sort(key=lambda p: ((p[0].get("bbox") or [0, 0, 0, 0])[1],
                                     (p[0].get("bbox") or [0, 0, 0, 0])[0]))
            rest.sort(key=lambda p: ((p[0].get("bbox") or [0, 0, 0, 0])[1],
                                     (p[0].get("bbox") or [0, 0, 0, 0])[0]))
            rec["label"] = " ".join(t for _e, t in main).strip()
            extra_labels = [t for _e, t in rest]
        else:
            rec["label"] = " ".join(t for t in rec["texts"] if t).strip()
        rec["extra_labels"] = extra_labels
        rec.pop("texts", None)
        out.append(rec)
    # 走标记这条路时，容器外的文字也要收进 "loose"，一样不许丢
    taken = {t for t, _e in ((x, None) for nid in order
                             for x in _node_texts_flat(ir, nid))}
    loose = [e for e in ir["elements"]
             if e["kind"] == "text" and (e.get("text") or "").strip()
             and (e.get("text") or "").strip() not in taken]
    canvas = O.canvas_of(ir)
    report = {"method": "node-markers", "n_objects": len(out),
              "loose_texts": O.classify_loose_texts(loose, out, canvas)}
    return out, report


def _node_texts_flat(ir, nid):
    return [t for t, _e in _texts_by_node(ir, nid)]


def _texts_by_node(ir, node_id):
    out = []
    for e in ir["elements"]:
        if e["kind"] != "text":
            continue
        gp = e.get("group_path") or []
        ni, _t = node_index_in(gp)
        matched = False
        if ni is not None:
            nid = None
            for g in reversed(gp[:ni]):
                if not isinstance(g, str) or g.startswith("node-"):
                    continue
                nid = g[1:] if (len(g) > 1 and g[0] == "n") else g
                break
            matched = (nid == node_id)
        if not matched:
            d = e.get("data") or {}
            matched = (d.get("data-node-id") == node_id)
        if matched:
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


def all_object_types(figures, known_types=None):
    """全系列出现过的 object_type 集合。

    两条来路都算：
    - 图稿带 `class="node node-<type>"` 标记 -> 直接从标记读；
    - 没有标记（真实导出的图稿）-> 用与 `plan_figures` 同一套几何+文字推断，
      把推断出的类型也收进来。早先只看标记，于是无标记输入的 `plan_types`
      是空集，类型色永远落不到权威映射里。
    """
    out = set()
    for f in figures:
        try:
            objs, _rep = extract_objects_from_figure(
                f, known_types=known_types, issues=None)
        except Exception:
            objs = []
        for o in objs:
            if o.get("object_type"):
                out.add(o["object_type"])
    return sorted(out)


def type_color_table(figures, known_types=None):
    """从参考图里量出「对象类型 -> 填充色」。

    这是"同一系列里同类对象画法、配色一致"的**判据**，不是我们新定的规矩：
    量的是输入图里实际画成什么色，同类多对象取**多数票**，后来的不同色算
    分歧（由 series_style 的 divergence 报出来）。量不到就不给，交给渲染器
    按类型哈希定（但同图内避撞）。

    量法必须和"人在图上看到的类别色"一致：**只认对象主体那块形状**。
    两条来路都量：
    - 有 `node-<type>` 标记 -> 按对象容器归组挑主体（`object_body_fill`）；
    - 没有标记 -> 用几何+文字推断出对象，再取对象主体的填充色。
      早先只走标记那条路，于是真实导出（无标记）的输入量不到任何类别色，
      `type_colors={}`，渲染时退回哈希槽 —— 既画错色，又可能两类撞成一色。

    早先的实现按"形状类型白名单（rect/polygon/circle/ellipse）+ 第一个有填充的"
    来抽，遇到真实图稿里**最普通**的画法（彩色圆角块 + 里面一个白色图形符号）时，
    抽中的是那个 `fill="#ffffff"` 的小图标 —— 于是整张图丢掉类别色、全系列变白。
    更糟的是"跨图同类对象同色"这条判据**照样通过**（错得一致），自动检查抓不到。

    现在改成把形状**按对象归组**后挑主体（先排除背景/白，再取面积最大）。
    主体挑得对，"量出来的色"就等于"图上看到的色"。
    """
    counts = {}      # type -> {colour: count}
    order = []
    for ir in figures:
        try:
            objs, _rep = extract_objects_from_figure(
                ir, known_types=known_types, issues=None)
        except Exception:
            objs = []
        fills = [(o.get("object_type"), o.get("fill")) for o in objs]
        for t, fill in fills:
            c = K.norm_hex(fill)
            if not t or not c:
                continue
            if t not in counts:
                counts[t] = {}
                order.append(t)
            counts[t][c] = counts[t].get(c, 0) + 1
    table = {}
    conflicts = {}
    for t in order:
        byc = counts[t]
        cols = list(byc.items())
        best_i = min(range(len(cols)), key=lambda i: (-cols[i][1], i))
        table[t] = cols[best_i][0]
        if len(byc) > 1:
            conflicts[t] = sorted(byc.keys())
    return table, conflicts


def _extract_decor(ir, limit=800, objects=None):
    """提取图里**非节点**的几何图形（坐标轴、箭头、连线、注释框等）。

    这些不是重新生成的对象，也不能在重绘时丢掉 —— 丢掉坐标轴或节点间的
    箭头，图就从"科研图"退化成"几块彩色卡片"。保留原始局部几何 + 变换矩阵，
    渲染时只替换颜色/线宽到样式单里已声明的档位，几何与位置不改。
    """
    canvas = O.canvas_of(ir)
    bg = O.canvas_fill_of(ir)
    obj_boxes = []
    for o in (objects or []):
        bb = o.get("bbox")
        if (isinstance(bb, (list, tuple)) and len(bb) >= 4
                and float(bb[2] or 0) > 0 and float(bb[3] or 0) > 0):
            obj_boxes.append([float(v) for v in bb[:4]])

    def _inside_an_object(b):
        bx, by, bw, bh = [float(v) for v in b]
        area = max(0.0, bw) * max(0.0, bh)
        for ob in obj_boxes:
            ox, oy, ow, oh = ob
            if area <= 0.0:
                # 零面积线/路径：两个端点（bbox 对角）都落进同一个对象盒子
                # 才算对象内部图元；节点之间的连线只一端在盒内，必须保留。
                if (ox <= bx <= ox + ow and oy <= by <= oy + oh
                        and ox <= bx + bw <= ox + ow
                        and oy <= by + bh <= oy + oh):
                    return True
                continue
            ix0 = max(bx, ox)
            iy0 = max(by, oy)
            ix1 = min(bx + bw, ox + ow)
            iy1 = min(by + bh, oy + oh)
            if ix1 > ix0 and iy1 > iy0:
                if (ix1 - ix0) * (iy1 - iy0) >= 0.65 * area:
                    return True
        return False

    out = []
    n_all = 0
    for e in ir.get("elements") or []:
        kind = e.get("kind")
        if kind not in ("rect", "circle", "ellipse", "line", "polyline",
                        "polygon", "path"):
            continue
        if e.get("use_from"):
            continue
        gp = e.get("group_path") or []
        # 节点容器内部的主体/图标会被重新绘制，不能再作为原图装饰叠一遍。
        if O.node_container(gp)[0] is not None:
            continue
        gp_s = " ".join(str(x) for x in gp).lower()
        cls = [str(c).lower() for c in (e.get("classes") or [])]
        if ("legend" in gp_s or "head" in gp_s or "foot" in gp_s
                or any(("legend" in c or c in ("head", "foot"))
                       for c in cls)
                or any(c in ("canvas-bg", "plot-bg") for c in cls)):
            continue
        b = e.get("bbox")
        if not b or O.is_background(e, canvas):
            continue
        if _inside_an_object(b):
            # 无 node 标记的真实图稿里，对象主体与图标本来就会被推断成
            # objects 再重绘一遍；这些形状不能再当装饰叠第二层。
            continue
        area = max(0.0, float(b[2] or 0.0)) * max(0.0, float(b[3] or 0.0))
        if area <= 0.0 and kind not in ("line", "path", "polyline"):
            continue
        fill_c = K.norm_hex(e.get("fill"))
        stroke_c = K.norm_hex(e.get("stroke"))
        if not fill_c and not stroke_c:
            continue
        # 无描边的浅色大底块是画布/绘图区底色，不是内容。
        if (fill_c and min(K.hex_to_rgb(fill_c)) > 240
                and not stroke_c and area > 0.05 * max(1.0, canvas[2] * canvas[3])):
            continue
        rec = {
            "kind": kind,
            "id": e.get("id"),
            "bbox": [round(float(v), 4) for v in b],
            "local_bbox": [round(float(v), 4)
                           for v in (e.get("local_bbox") or b)],
            "ctm": [float(v) for v in (e.get("ctm") or [1, 0, 0, 1, 0, 0])],
            "fill": fill_c,
            "stroke": stroke_c,
            "stroke_width": e.get("stroke_width"),
            "opacity": e.get("opacity"),
        }
        if kind == "line":
            rec.update({k: round(float(e.get(k) or 0.0), 4)
                        for k in ("x1", "y1", "x2", "y2")})
        elif kind in ("polyline", "polygon"):
            rec["points_list"] = e.get("points_list") or []
            if not rec["points_list"]:
                continue
        elif kind == "path":
            d = e.get("d_full") or e.get("d") or ""
            if not d:
                continue
            rec["d"] = d[:200000]
        elif kind == "rect":
            rec["rx"] = e.get("rx") or 0.0
            rec["ry"] = e.get("ry") or 0.0
        elif kind == "circle":
            rec["r"] = e.get("r") or (e.get("local_bbox") or [0, 0, 0, 0])[2] / 2.0
        elif kind == "ellipse":
            rec["rx"] = e.get("rx") or (e.get("local_bbox") or [0, 0, 0, 0])[2] / 2.0
            rec["ry"] = e.get("ry") or (e.get("local_bbox") or [0, 0, 0, 0])[3] / 2.0
        n_all += 1
        if len(out) < limit:
            out.append(rec)
    return out, {"n_decor": len(out), "n_decor_all": n_all,
                 "decor_truncated": max(0, n_all - len(out))}


def _bind_asset_for_plan(otype, label, node_id, alias):
    """按案例素材映射给对象绑定素材（只在输入没指明对象↔素材时用）。

    真实导出的 SVG 没有 `data-asset-id`；若不在 plan 里也落一次绑定，渲染器
    会按类型名绑上素材、但 plan 仍写 `asset=None`，于是检查器会误报
    "图上多出素材/素材没用到"。这里与渲染器用同一条确定性规则。
    """
    if not alias:
        return None, None
    for cand in (label, node_id, otype):
        for key in ([cand] if cand else []) + \
                ([str(cand).lower()] if cand else []) + \
                ([str(cand).replace(" ", "_")] if cand else []):
            if key and key in alias:
                return key, alias[key]
    keys = []
    for cand in (otype, label):
        if not cand:
            continue
        k = str(cand).strip().lower().replace(" ", "_")
        if k and k not in keys:
            keys.append(k)
    hits = []
    for key in alias:
        stem = os.path.splitext(os.path.basename(str(key)))[0].lower()
        for k in keys:
            if k and (k == stem or stem.startswith(k)
                      or ("_" + k + "_") in ("_" + stem + "_")):
                hits.append((len(stem), str(key)))
                break
    if not hits:
        return None, None
    hits.sort()
    best = hits[0][1]
    return best, alias[best]


def plan_figures(case, figures, style, asset_map, prose="", issues=None):
    """逐图出绘制计划。**对象、标签、素材一律来自输入**，不生成新内容。"""
    roles = figure_roles(case, figures, prose)
    alias = style.get("asset_icons") or {}
    icons = set((style.get("icons") or {}).keys())
    # 已知类型名：样式单声明 + 素材映射 + 术语表。推断对象类型时用它做匹配，
    # 于是 `Plate reader` 会被认成样式单里声明的 `plate_reader`，
    # 而不是"又一个新类型"。
    known = O.known_type_names(style, asset_map,
                              (case or {}).get("terms") or [])
    plans = []
    for ir in figures:
        fid = ir["id"]
        objs, obj_report = extract_objects_from_figure(
            ir, known_types=known, issues=issues)
        loose = obj_report.get("loose_texts") or []
        decor, decor_report = _extract_decor(ir, objects=objs)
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
            icon_name = o.get("icon")
            if not asset_file and not o.get("icon"):
                # 真实导出图没有 data-asset-id：在 plan 阶段用同一套确定性
                # 规则把案例素材绑到对象上，避免 render 绑了、plan 仍为空
                # 导致 objects_match_plan / 素材计数互相打架。
                asset_file, icon_name = _bind_asset_for_plan(
                    o.get("object_type"), data.get("data-label") or o.get("label"),
                    o.get("node_id"), alias)
            plan_objs.append({
                "node_id": o["node_id"],
                "object_type": o.get("object_type"),
                "label": data.get("data-label") or o.get("label"),
                "asset": asset_file,
                "icon": icon_name,
                "bbox": o.get("bbox"),
                "fill": o.get("fill"),
                "stroke_width": o.get("stroke_width"),
                "shape": {"rect": "vessel", "polygon": "hexagon",
                          "circle": "circle"}.get(o.get("kind") or "", None),
                # 对象盒子里的其余行（`25 °C` / `n = 3`）原样带下去，
                # 渲染器会把它们画在对象名下面 —— 这些是"要保留的科学内容"
                "extra_labels": o.get("extra_labels") or [],
                "inference": o.get("inference"),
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
        # 真实导出的图稿没有 `head`/`foot` 这些容器名，也没有 class ——
        # 上面两轮什么也找不到。这时用**几何推断出来的角色**兜底：
        # 图题、面板标号、图注、轴标题、外部注释各自归位，**一条都不丢**。
        #
        # 关键：这些角色是"槽位"（渲染器在页眉/页脚各画一次），不是普通注释。
        # 所以认出来的文字要么**落进槽位**、要么**原样保留为注释**，绝不能两边都放 ——
        # 早先 panel/title 已经被 `head` 容器认出来时，这里又把它当注释加进
        # `annotations`，于是同一段文字被画了两遍（黑色粗体 + 灰色细体错位叠着）。
        annotations = []
        type_words = {str(o.get("object_type") or "").strip().lower()
                      for o in plan_objs}
        type_words |= {str(o.get("label") or "").strip().lower()
                       for o in plan_objs}
        for lt in loose:
            role = lt.get("role")
            if (role == "legend"
                    and str(lt.get("text") or "").strip().lower() in type_words):
                # 输入图例文字已经由渲染器按 object_type 重新生成，
                # 再当注释叠一遍会变成悬浮在对象上的重复字。
                continue
            slot = {"figure_title": "title", "panel_label": "panel",
                    "figure_caption": "caption"}.get(role)
            if slot:
                cur = {"title": title, "panel": panel, "caption": caption}[slot]
                if not cur:
                    if slot == "title":
                        title = lt["text"]
                    elif slot == "panel":
                        panel = lt["text"]
                    else:
                        caption = lt["text"]
                    continue
                if cur == lt["text"]:
                    # 这个槽位已经装着同一段文字（来自 `head`/`foot` 容器）：
                    # 它由渲染器在页眉/页脚画一次就够了，不再作为注释重画。
                    continue
            annotations.append(lt)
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
            # 非节点图形（坐标轴/箭头/连线等）：原始几何 + 局部坐标变换，
            # 渲染器原样重画，只做样式单允许的描边/填充替换。
            "decor": decor,
            "layout": "source-top-left",
            # 图题/面板标之外的零散文字（轴标题、外部测量值注释）：
            # 位置按原图归一化比例带下来，文字原样
            "annotations": annotations,
            "canvas": {"width": ir["viewbox"][2], "height": ir["viewbox"][3]},
            "source": {"path": ir.get("path"), "sha256": ir.get("sha256"),
                       "n_objects": len(plan_objs),
                       "n_decor": decor_report.get("n_decor", 0),
                       "n_decor_all": decor_report.get("n_decor_all", 0),
                       "decor_truncated": decor_report.get("decor_truncated", 0),
                       "n_annotations": len(annotations),
                       "object_method": obj_report.get("method") or
                       ("node-markers" if obj_report.get("method") else
                        "geometry+text"),
                       "n_loose_texts": len(loose)},
        })
    return plans, roles


def asset_plan(case, assets_ledger, plan_figs, issues=None,
               style_asset_keys=None):
    """素材账：案例要求几个、实际给几个、计划里用了几个。

    三者不一致要**点名**，不许就近凑合。这是"指定对象和素材是否用对"
    这条评分里最容易被忽略、也最容易被检查到的地方。

    `style_asset_keys` 是样式单里登记过的素材键（`asset_icons`）。用它来判断
    "对象身上那个图标名到底是不是案例给的素材" —— 图稿内部的符号名（形如
    `series_b-icon-0`）不是素材，混进来会让"用了几个素材"虚高、恒红。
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
    # 素材映射的键值两种拼法都算"这份素材"：`sample_tube` 与 `sample_tube.svg`。
    known = set()
    for a in available:
        f = str(a.get("file") or "")
        if f:
            known.add(f)
            known.add(os.path.splitext(f)[0])
    for key in (style_asset_keys or ()):
        known.add(str(key))
        known.add(os.path.splitext(os.path.basename(str(key)))[0])
    used = set()
    unknown_icons = set()
    for fig in plan_figs:
        for o in fig.get("objects") or []:
            if o.get("asset"):
                used.add(o["asset"])
            icon = o.get("icon")
            # **图标引用不等于素材。** 真实图稿里 `<use href="#series_b-icon-0">`
            # 这种内部符号名不是案例给的素材编号；把它当素材计入，会凭空多出
            # 两份"素材"，于是"要求 3 个、实际用了 5 个"这种误报恒红。
            # 只有能对上案例素材表的图标名才算。
            if icon and str(icon) in known:
                used.add(icon)
            elif icon:
                unknown_icons.add(str(icon))
    probe["ignored_icon_refs"] = sorted(unknown_icons)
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
