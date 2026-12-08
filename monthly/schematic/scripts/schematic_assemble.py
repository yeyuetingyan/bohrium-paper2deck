#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""schematic_assemble.py — 确定性装配与核验：figure.json → SVG/PNG/PDF + verification.json

本脚本是整条链路里唯一「决定能不能交货」的地方：
  * 生成：布局、配色、图例、导出全部数据驱动，改数据必然重绘
  * 核验：只读产物，逐条回材料比对（不回读生成时的内存状态）
  * 失败要响：硬伤一律 status=blocked + 退出码 2，不许"看起来成功了"

用法：
  python schematic_assemble.py --work /app/work --output /app/output \
      [--figure figure.json] [--patch patch.json] [--dpi 300] [--width-mm 180]

输入：
  <work>/workplan.json   （schematic_prep.py 产出：材料锚点与候选）
  <work>/figure.json     （Agent 裁决后的图稿模型；缺省时从候选自动装配一张"尽量正确"的图）

输出（<output> 下）：
  figure.svg / figure.png / figure.pdf   可编辑源文件与导出件
  figure_manifest.json                   每个图面元素的来源与修改记录
  verification.json                      逐条核验结果
  export_check.json                      导出合规检查
  sync_report.json                       数据改动后的重绘同步报告（用了 --patch 才有）
  result.json                            结构化结果（含 output_contract 字段与案例标识）
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schematic_kit import (  # noqa: E402
    DIRECTIONAL, RELATION_GRAMMAR, Canvas, PALETTE, canvas_for, esc, find_values,
    is_negated, layered_layout, load_json, norm, relation_style, sha256_bytes,
    sha256_file, text_width, value_tokens, write_json,
)

HARD, SOFT = "hard", "soft"


# ------------------------------------------------------------------ 工具

def all_drawn_text(canvas: Canvas):
    """画面上所有可见文本（用于「有没有编造数字」核验）。"""
    out = []
    for n in canvas.nodes:
        out.append(("entity", n["id"], n["label"]))
        if n.get("sublabel"):
            out.append(("entity", n["id"], n["sublabel"]))
    for e in canvas.edges:
        if e["label"]:
            out.append(("relation", e["id"], e["label"]))
    for l in canvas.legend:
        out.append(("legend", l["label"], l["label"]))
    for nt in canvas.notes:
        if nt.get("scientific", True):
            out.append(("note", "", nt["text"]))
    if canvas.title:
        out.append(("title", "", canvas.title))
    if canvas.subtitle:
        out.append(("subtitle", "", canvas.subtitle))
    return out


def quote_in_text(quote: str, text: str, min_len=24) -> bool:
    """引文是否能在材料原文里逐字找到（空白归一化后按最长片段匹配）。"""
    q = norm(quote)
    t = norm(text)
    if not q:
        return False
    if q in t:
        return True
    # 允许引文被截断（以 … 或省略号结尾）：取前 80% 复核
    if len(q) >= min_len:
        head = q[: max(min_len, int(len(q) * 0.8))]
        return head in t
    return False


def find_text_blocks(svg: str):
    return re.findall(r"<text\b[^>]*>(.*?)</text>", svg, flags=re.S)


def strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)


# ------------------------------------------------------------------ 自动装配（缺省图稿）

def autofigure(plan: dict):
    """没有 Agent 裁决时，用候选里最保守的部分自动装配一张图（不新增任何东西）。

    保守规则：只画**未被否定语境覆盖**、且方向线索自洽的关系；否定句里的关系一律不画。
    """
    ents = [e for e in plan.get("entity_candidates", []) if e.get("mentions")]
    ents = ents[:8]
    allowed = {e["label"] for e in ents}
    cand = [r for r in plan.get("relation_candidates", [])
            if r.get("drawable", True) and r["subject"] in allowed and r["object"] in allowed]
    # 同一对实体的正反两条关系（如 AKT1→FOXO3 同时被判 activates/inhibits）只保留歧义提示，不猜
    pair_types = {}
    for r in cand:
        pair_types.setdefault((r["subject"], r["object"]), set()).add(r["type"])
    ambiguous = {k for k, v in pair_types.items() if len(v) > 1}
    rels = [r for r in cand if not r.get("direction_risk")
            and (r["subject"], r["object"]) not in ambiguous]
    rels = rels[:8]
    risky = [r for r in cand if r.get("direction_risk")
             and (r["subject"], r["object"]) not in ambiguous]
    idmap = {e["label"]: f"E{i + 1:02d}" for i, e in enumerate(ents)}
    figure = {
        "_auto": True,
        "figure": {
            "title": "材料实体—关系示意图（自动装配，未经科学裁决）",
            "subtitle": "每个元素均可回溯到来源材料引文；本图为候选摘要，请人工确认后再投稿",
        },
        "lanes": [{"id": "L1", "label": "材料中出现的候选实体", "entities": list(idmap.values())}],
        "entities": [
            {"id": idmap[e["label"]], "label": e["label"], "kind": e.get("kind", "entity"),
             "claim": "材料中出现的实体名", "source": (e["mentions"][0]["material"] + " | " + e["mentions"][0]["quote"])}
            for e in ents
        ],
        "relations": [
            {"id": f"R{i + 1:02d}", "subject": idmap[r["subject"]], "object": idmap[r["object"]],
             "type": r["type"], "label": relation_style(r["type"])["zh"].split(" / ")[0],
             "claim": "材料句子中的关系线索", "source": r["evidence"][0]["material"] + " | " + r["evidence"][0]["quote"]}
            for i, r in enumerate(rels)
        ],
        "export": {"formats": ["svg", "png", "pdf"], "dpi": 300, "width_mm": 180},
        "withheld": [
            {"relation": r["subject"] + "→" + r["object"], "type": r["type"],
             "reason": "否定/边界语境（材料明确说明该关系不存在或未报告），按规则不画"}
            for r in plan.get("withheld_relations", [])
        ] + [
            {"relation": k[0] + "→" + k[1], "type": "/".join(sorted(pair_types[k])),
             "reason": "同一对实体出现互相冲突的关系类型，需人工裁决，不自动画"}
            for k in sorted(ambiguous)
        ] + [
            {"relation": r["subject"] + "→" + r["object"], "type": r["type"],
             "reason": "同一句里同时出现正向与反向线索，方向存在歧义，交人工裁决"}
            for r in risky
        ],
    }
    return figure


# ------------------------------------------------------------------ 渲染

def render(figure: dict, plan: dict, dpi: int, width_mm: float):
    fig_meta = figure.get("figure", {})
    ents = figure.get("entities", [])
    rels = figure.get("relations", [])
    lanes = figure.get("lanes", []) or [{"id": "L1", "label": "", "entities": [e["id"] for e in ents]}]
    cats = figure.get("categories", [])

    w, h = canvas_for(len(ents), len(rels), lanes)
    # 回边（目标在来源左侧）要绕到下方走线，预留一条回边通道的高度
    order = {e["id"]: i for i, e in enumerate(ents)}
    if any(order.get(r["subject"], 0) > order.get(r["object"], 0) for r in rels):
        h += 46
    if figure.get("canvas", {}).get("width"):
        w = float(figure["canvas"]["width"])
    if figure.get("canvas", {}).get("height"):
        h = float(figure["canvas"]["height"])

    cat_color = {c["name"]: c.get("color", PALETTE[i % len(PALETTE)])
                 for i, c in enumerate(cats)}
    c = Canvas(width=w, height=h, title=fig_meta.get("title", ""),
               subtitle=fig_meta.get("subtitle", ""),
               meta={"case_id": plan.get("case_id", ""), "schema": "editable_schematic/1.0"})

    for e in ents:
        color = cat_color.get(e.get("category", ""), e.get("color") or PALETTE[0])
        c.node(e["id"], e["label"], 0, 0,
               w=max(120.0, text_width(e["label"], 12) + 34),
               h=44, claim=e.get("claim", ""), source=e.get("source", ""),
               kind=e.get("kind", "entity"), color=color,
               sublabel=e.get("sublabel", ""))
    for r in rels:
        c.edge(r["id"], r["subject"], r["object"], label=r.get("label", ""),
               rtype=r.get("type", "activates"), claim=r.get("claim", ""),
               source=r.get("source", ""))
    layered_layout(c, lanes)

    # 图例：类别驱动（有 categories 用类别；否则用关系类型）
    # 图例：优先用图稿自带的图例（期刊常有固定配色/类别要求），否则按类别自动生成。
    # 自带图例不会被无条件信任 —— verify() 的 V08 会把它和实际类别、实际配色逐项对照。
    custom = figure.get("legend") or []
    if custom:
        for item in custom:
            c.add_legend(item["label"], item.get("color", "#9aa4b2"),
                         shape=item.get("shape", "box"), count=item.get("count"))
    elif cats:
        counts = {}
        for e in ents:
            counts[e.get("category", "")] = counts.get(e.get("category", ""), 0) + 1
        for cat in cats:
            c.add_legend(cat["name"], cat_color[cat["name"]],
                         count=counts.get(cat["name"], 0))
        # 未分类实体也必须出现在图例里，否则「图例—实体」对不上
        if counts.get("", 0):
            c.add_legend("未分类", "#9aa4b2", count=counts[""])
    else:
        seen = []
        for r in rels:
            st = relation_style(r.get("type", ""))
            if st["zh"] not in [x["label"] for x in seen]:
                seen.append({"label": st["zh"], "color": st["color"], "marker": st["marker"]})
        for item in seen:
            c.add_legend(item["label"], item["color"], shape=item["marker"])

    # 数值注记（若图稿声明了 values_shown，画在右下角并保留来源）
    shown = figure.get("values_shown", [])
    if shown:
        y = h - 26
        for i, v in enumerate(shown[:6]):
            c.note(f"{v.get('text', v.get('value', ''))}", w - 24, y - i * 13, size=10, anchor="end")

    c.note(f"导出：{dpi} dpi · {width_mm:g} mm 宽 · 源文件 figure.svg（分层可编辑）",
           24, h - 10, size=9.5, color="#6b7280", scientific=False)
    svg = c.to_svg()
    return c, svg


# ------------------------------------------------------------------ 导出

def export_png(svg_path: Path, png_path: Path, dpi: int):
    import pymupdf  # type: ignore
    doc = pymupdf.open(str(svg_path))
    page = doc[0]
    pix = page.get_pixmap(dpi=dpi)
    pix.save(str(png_path))
    cs = pix.colorspace
    return {
        "path": str(png_path).replace("\\", "/"),
        "bytes": png_path.stat().st_size,
        "width_px": pix.width,
        "height_px": pix.height,
        "dpi_requested": dpi,
        "dpi_effective": round(pix.width / (page.rect.width / 72.0), 2),
        "colorspace": cs.name if cs else None,
        "alpha": bool(pix.alpha),
    }


def export_pdf(svg_path: Path, pdf_path: Path):
    import pymupdf  # type: ignore
    doc = pymupdf.open(str(svg_path))
    page = doc[0]
    doc.save(str(pdf_path), garbage=0)
    check = pymupdf.open(str(pdf_path))
    txt = check[0].get_text()
    fonts = []
    for f in check[0].get_fonts(full=True):
        fonts.append({"name": f[3] if len(f) > 3 else "", "type": f[2] if len(f) > 2 else ""})
    return {
        "path": str(pdf_path).replace("\\", "/"),
        "bytes": pdf_path.stat().st_size,
        "page_pt": [round(page.rect.width, 2), round(page.rect.height, 2)],
        "text_chars": len(txt.strip()),
        "text_excerpt": norm(txt)[:200],
        "fonts": fonts[:8],
    }


# ------------------------------------------------------------------ 核验

def verify(canvas: Canvas, figure: dict, plan: dict, svg: str, exports: dict,
           manifest: dict):
    mats = plan.get("materials", [])
    readable = [m for m in mats if m.get("readable")]
    texts = {m["id"]: m.get("text", "") for m in mats}
    # prep 里 materials 未带原文，需回读文件
    for m in mats:
        p = Path(m.get("path", ""))
        if p.exists() and p.suffix.lower() in {".txt", ".md", ".json", ".yaml", ".yml", ".bib"}:
            try:
                texts[m["id"]] = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass
    blob = "\n".join(texts.values())
    blob_low = blob.lower()

    checks = []

    def add(cid, ok, severity, detail, evidence=None):
        checks.append({"id": cid, "ok": bool(ok), "severity": severity,
                       "detail": detail, "evidence": evidence or []})

    # V01 材料可读
    add("V01_material_readable", bool(readable), HARD,
        f"读到 {len(readable)}/{len(mats)} 份材料",
        [m["id"] + ("(ok)" if m.get("readable") else "(" + (m.get("note") or "unreadable") + ")") for m in mats])

    # V02 图上实体必须来自材料（不许编造）
    invented = []
    for n in canvas.nodes:
        label = n["label"]
        if len(label) < 2:
            continue
        if label.lower() not in blob_low:
            invented.append({"node": n["id"], "label": label})
    add("V02_no_invented_entities", not invented, HARD,
        "每个图面实体都能在材料原文中找到" if not invented else f"{len(invented)} 个实体在材料中找不到",
        invented)

    # V03 每个实体/关系都有来源引文且引文可逐字复核
    missing_src, bad_quote = [], []
    for n in canvas.nodes:
        if not n.get("source") or not n.get("claim"):
            missing_src.append({"element": n["id"], "label": n["label"]})
            continue
        q = n["source"].split("|", 1)[-1].strip()
        if q and not quote_in_text(q, blob):
            bad_quote.append({"element": n["id"], "quote": q[:120]})
    for e in canvas.edges:
        if not e.get("source") or not e.get("claim"):
            missing_src.append({"element": e["id"], "label": e["label"]})
            continue
        q = e["source"].split("|", 1)[-1].strip()
        if q and not quote_in_text(q, blob):
            bad_quote.append({"element": e["id"], "quote": q[:120]})
    add("V03_elements_have_traceable_source", not missing_src and not bad_quote, HARD,
        "所有图面元素都带 claim + 可逐字复核的来源引文" if not (missing_src or bad_quote)
        else f"缺来源 {len(missing_src)} 个 / 引文对不上 {len(bad_quote)} 个",
        (missing_src + bad_quote)[:8])

    # V04 关系类型必须在受控词表内
    bad_type = [{"relation": e["id"], "type": e["type"]}
                for e in canvas.edges if e["type"] not in RELATION_GRAMMAR]
    add("V04_relation_type_in_vocabulary", not bad_type, HARD,
        "关系类型全部来自受控词表" if not bad_type else f"{len(bad_type)} 条关系类型不在词表内",
        bad_type)

    # V05 方向核验（激活/抑制最易画反）
    reversed_rels, no_cue, neg_used = [], [], []
    for e in canvas.edges:
        q = e.get("source", "")
        if not q:
            continue
        if is_negated(q):
            neg_used.append({"relation": e["id"], "type": e["type"], "quote": q[:140]})
        if e["type"] not in DIRECTIONAL:
            continue
        hits = [c for c in relation_style(e["type"])["cues"] if c.lower() in q.lower()]
        opp = [c for c in relation_style(e["type"])["opposite"] if c.lower() in q.lower()]
        if not hits:
            no_cue.append({"relation": e["id"], "type": e["type"], "quote": q[:120]})
        if opp:
            reversed_rels.append({"relation": e["id"], "type": e["type"],
                                  "opposite_cues": opp, "quote": q[:120]})
    add("V05_relation_direction_matches_evidence", not reversed_rels, HARD,
        "定向关系的方向词与来源一致" if not reversed_rels
        else f"{len(reversed_rels)} 条定向关系的证据里出现反向线索（疑似画反）",
        reversed_rels)
    add("V05b_directional_relation_has_cue", not no_cue, SOFT,
        "定向关系都能在证据里找到方向线索" if not no_cue else f"{len(no_cue)} 条缺少方向线索", no_cue)
    add("V05c_no_relation_from_negated_sentence", not neg_used, HARD,
        "没有把「材料明确说没有」的关系画成正向关系" if not neg_used
        else f"{len(neg_used)} 条关系的来源句是否定/边界语境", neg_used)

    # V06 每条关系的两端都真的画出来了
    drawn = {n["id"] for n in canvas.nodes}
    dangling = [{"relation": e["id"], "a": e["a"], "b": e["b"]}
                for e in canvas.edges if e["a"] not in drawn or e["b"] not in drawn]
    add("V06_relation_endpoints_drawn", not dangling, HARD,
        "所有关系两端都有实体" if not dangling else f"{len(dangling)} 条关系悬空", dangling)

    # V07 图上不许出现材料里没有的数字/单位
    src_tokens = set(plan.get("number_tokens_in_source", []))
    src_tokens |= value_tokens(blob)
    invented_nums = []
    for kind, eid, t in all_drawn_text(canvas):
        for v in find_values(t):
            tok = v["value"] + (v["unit"] or "")
            if tok not in src_tokens and v["value"] not in src_tokens:
                invented_nums.append({"where": f"{kind}:{eid}", "text": t[:80], "token": tok})

    add("V07_no_invented_numbers", not invented_nums, HARD,
        "图面上的数值/单位都能在材料中找到" if not invented_nums
        else f"{len(invented_nums)} 处数值在材料中找不到", invented_nums[:8])

    # V08 图例与类别/颜色映射一致
    cats = figure.get("categories", [])
    legend_labels = [l["label"] for l in canvas.legend]
    legend_ok, legend_detail = True, []
    if cats:
        want = [c["name"] for c in cats]
        unclassified = sum(1 for e in figure["entities"] if not e.get("category"))
        if unclassified:
            want = want + ["未分类"]
        if set(want) != set(legend_labels):
            legend_ok = False
            legend_detail.append({"missing_in_legend": sorted(set(want) - set(legend_labels)),
                                  "extra_in_legend": sorted(set(legend_labels) - set(want))})
        cat_color = {c["name"]: c.get("color") for c in cats}
        by_id = {e["id"]: e for e in figure["entities"]}
        for n in canvas.nodes:
            cat = by_id.get(n["id"], {}).get("category")
            if cat and cat_color.get(cat) and n["color"].lower() != str(cat_color[cat]).lower():
                legend_ok = False
                legend_detail.append({"node": n["id"], "category": cat,
                                      "node_color": n["color"], "legend_color": cat_color[cat]})
        counts = {}
        for e in figure["entities"]:
            counts[e.get("category", "")] = counts.get(e.get("category", ""), 0) + 1
        for l in canvas.legend:
            if l.get("count") is not None and counts.get(l["label"], 0) != l["count"]:
                legend_ok = False
                legend_detail.append({"legend": l["label"], "shown": l["count"],
                                      "actual": counts.get(l["label"], 0)})
        # 图例块自身用的颜色，必须与类别定义的颜色一致（否则「图例—配色映射」就对不上了）
        for l in canvas.legend:
            want = cat_color.get(l["label"])
            if want and str(l["color"]).lower() != str(want).lower():
                legend_ok = False
                legend_detail.append({"legend": l["label"], "legend_color": l["color"],
                                      "category_color": want,
                                      "why": "图例颜色与该类别下实体的实际配色不一致"})
    add("V08_legend_matches_categories", legend_ok, SOFT,
        "图例项、颜色与实体类别逐项一致" if legend_ok else "图例与类别/颜色存在不一致", legend_detail)

    # V09 图稿声明的数据值必须能在材料中回溯
    bad_vals = []
    for v in figure.get("values_shown", []):
        t = str(v.get("value", ""))
        if t and t not in src_tokens and not any(t in x or x in t for x in src_tokens):
            bad_vals.append(v)
    add("V09_declared_values_traceable", not bad_vals, SOFT,
        "图稿声明的数值都能回溯到材料" if not bad_vals else f"{len(bad_vals)} 个声明值找不到来源", bad_vals)

    # V10 可编辑文字保留（没有被转成路径）
    texts = find_text_blocks(svg)
    need = len(canvas.nodes) + len(canvas.legend) + len(canvas.edges)
    add("V10_editable_text_preserved", len(texts) >= need, SOFT,
        f"SVG 含 {len(texts)} 个可选文字节点（需要 ≥{need}）", [])

    # V11 PNG 导出
    png = exports.get("png", {})
    png_ok = bool(png.get("bytes")) and png.get("colorspace") in {"DeviceRGB", "DeviceGray", None}
    dpi_ok = png.get("dpi_effective") is not None and abs(png["dpi_effective"] - png.get("dpi_requested", 300)) <= max(3.0, 0.03 * png.get("dpi_requested", 300))
    add("V11_png_export_conforms", png_ok and dpi_ok, SOFT,
        f"PNG {png.get('width_px')}×{png.get('height_px')} px，实测 {png.get('dpi_effective')} dpi，{png.get('colorspace')}",
        [png])

    # V12 PDF 导出且文字可选
    pdf = exports.get("pdf", {})
    labels = [n["label"] for n in canvas.nodes]
    hit = any(l and l in pdf.get("text_excerpt", "") for l in labels)
    add("V12_pdf_text_extractable", bool(pdf.get("bytes")) and pdf.get("text_chars", 0) > 0, HARD,
        f"PDF 文本层 {pdf.get('text_chars', 0)} 字符"
        + ("（含实体标签）" if hit else "（未见到实体标签）"),
        [{"pdf_chars": pdf.get("text_chars"), "entity_label_found": hit}])

    # V13/V14 版面
    ov = canvas.overlaps()
    add("V13_no_element_overlap", not ov, SOFT,
        "图面元素无重叠" if not ov else f"{len(ov)} 对元素重叠", ov[:6])
    oob = canvas.out_of_canvas()
    add("V13b_elements_within_canvas", not oob, HARD,
        "所有实体都在画布内" if not oob else f"{len(oob)} 个实体越界", oob[:6])
    tf = canvas.text_fits()
    add("V14_text_within_box", not tf, SOFT,
        "文字都在框内" if not tf else f"{len(tf)} 个节点文字溢出", tf)

    # V15 分层
    layers = ["layer-panels", "layer-edges", "layer-entities", "layer-legend", "layer-annotations"]
    missing = [l for l in layers if f'id="{l}"' not in svg]
    add("V15_layered_source", not missing, HARD,
        "源文件包含完整图层结构" if not missing else f"缺少图层 {missing}", missing)

    # V16 来源与修改记录完整
    el = manifest.get("elements", [])
    no_rec = [x for x in el if not x.get("source") or not x.get("claim")]
    add("V16_source_and_change_record", not no_rec, SOFT,
        f"记录 {len(el)} 个图面元素的来源" if not no_rec else f"{len(no_rec)} 个元素缺来源记录", no_rec[:6])

    hard_fail = [c for c in checks if not c["ok"] and c["severity"] == HARD]
    soft_fail = [c for c in checks if not c["ok"] and c["severity"] == SOFT]
    status = "blocked" if hard_fail else ("partial" if soft_fail else "ok")
    return {
        "schema": "editable_schematic/verification/1.0",
        "status": status,
        "counts": {"total": len(checks), "passed": sum(1 for c in checks if c["ok"]),
                   "hard_failed": len(hard_fail), "soft_failed": len(soft_fail)},
        "hard_failures": [c["id"] for c in hard_fail],
        "soft_failures": [c["id"] for c in soft_fail],
        "checks": checks,
        "rule": "硬失败即 blocked（退出码 2）；软失败为 partial（退出码 1）；全过为 ok（退出码 0）",
    }


# ------------------------------------------------------------------ 修改同步

def apply_patch(figure: dict, patch: dict):
    """把「数据修改」应用到图稿模型上（源保持可编辑：只改数据，不重画）。"""
    fig = copy.deepcopy(figure)
    log = []
    for upd in patch.get("set_entity_label", []):
        for e in fig["entities"]:
            if e["id"] == upd["id"]:
                log.append({"target": e["id"], "field": "label", "before": e["label"], "after": upd["value"]})
                e["label"] = upd["value"]
    for upd in patch.get("set_category_color", []):
        for c in fig.get("categories", []):
            if c["name"] == upd["name"]:
                log.append({"target": c["name"], "field": "color", "before": c.get("color"), "after": upd["value"]})
                c["color"] = upd["value"]
    for upd in patch.get("set_value", []):
        for v in fig.get("values_shown", []):
            if str(v.get("value")) == str(upd.get("old")) or v.get("text") == upd.get("match"):
                log.append({"target": "values_shown", "field": "value", "before": v.get("value"), "after": upd.get("value")})
                v["value"] = upd.get("value")
                v["text"] = upd.get("value")
    for upd in patch.get("add_entity", []):
        fig["entities"].append(upd)
        log.append({"target": upd.get("id"), "field": "entity", "before": None, "after": upd.get("label")})
        for lane in fig.get("lanes", []):
            lane.setdefault("entities", []).append(upd["id"])
    return fig, log


def element_signature(canvas: Canvas, svg: str):
    sig = {}
    for n in canvas.nodes:
        sig[f"node:{n['id']}"] = {"label": n["label"], "color": n["color"]}
    for e in canvas.edges:
        sig[f"edge:{e['id']}"] = {"label": e["label"], "type": e["type"], "color": e["color"]}
    for l in canvas.legend:
        sig[f"legend:{l['label']}"] = {"color": l["color"], "count": l.get("count")}
    return sig


def diff_signature(a: dict, b: dict):
    changed, added, removed = [], [], []
    for k in b:
        if k not in a:
            added.append(k)
        elif a[k] != b[k]:
            changed.append({"element": k, "before": a[k], "after": b[k]})
    for k in a:
        if k not in b:
            removed.append(k)
    return {"changed": changed, "added": added, "removed": removed,
            "changed_count": len(changed) + len(added) + len(removed)}


# ------------------------------------------------------------------ 主流程

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--input", default="/input", help="仅用于回读材料原文")
    ap.add_argument("--figure", default=None)
    ap.add_argument("--patch", default=None, help="数据修改补丁（验证「改数据图会同步更新」）")
    ap.add_argument("--dpi", type=int, default=None)
    ap.add_argument("--width-mm", type=float, default=None)
    args = ap.parse_args(argv)

    work = Path(args.work)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    plan = load_json(work / "workplan.json", None)
    if not plan:
        write_json(out / "result.json", {
            "case_id": None, "status": "blocked",
            "reason": "missing_workplan",
            "hint": "先运行 schematic_prep.py 生成本地工作台账", "artifacts": {},
        })
        print(json.dumps({"status": "blocked", "reason": "missing_workplan"}, ensure_ascii=False))
        return 2

    if plan.get("status") == "degraded":
        write_json(out / "result.json", {
            "case_id": plan.get("case_id"), "status": "blocked",
            "reason": "degraded_input",
            "degraded_reasons": plan.get("degraded_reasons", []),
            "materials": plan.get("materials", []),
            "artifacts": {},
        })
        print(json.dumps({"status": "blocked", "reason": "degraded_input",
                          "reasons": plan.get("degraded_reasons", [])}, ensure_ascii=False))
        return 2

    fig_path = Path(args.figure) if args.figure else work / "figure.json"
    if fig_path.exists():
        figure = load_json(fig_path, {})
    else:
        figure = autofigure(plan)
        write_json(work / "figure.auto.json", figure)

    export_cfg = figure.get("export", {})
    dpi = int(args.dpi or export_cfg.get("dpi", 300))
    width_mm = float(args.width_mm or export_cfg.get("width_mm", 180))

    canvas, svg = render(figure, plan, dpi, width_mm)
    svg_path = out / "figure.svg"
    svg_path.write_text(svg, encoding="utf-8")

    exports = {}
    try:
        exports["png"] = export_png(svg_path, out / "figure.png", dpi)
    except Exception as e:
        exports["png"] = {"error": f"{type(e).__name__}: {e}"}
    try:
        exports["pdf"] = export_pdf(svg_path, out / "figure.pdf")
    except Exception as e:
        exports["pdf"] = {"error": f"{type(e).__name__}: {e}"}

    manifest = {
        "schema": "editable_schematic/manifest/1.0",
        "case_id": plan.get("case_id"),
        "source_file": {"path": "figure.svg", "sha256": sha256_bytes(svg.encode("utf-8")),
                        "bytes": len(svg.encode("utf-8"))},
        "layers": ["layer-panels", "layer-edges", "layer-entities", "layer-legend", "layer-annotations"],
        "elements": [
            {"element": f"node:{n['id']}", "kind": n["kind"], "label": n["label"],
             "claim": n["claim"], "source": n["source"],
             "geometry": {"x": n["x"], "y": n["y"], "w": n["w"], "h": n["h"]},
             "color": n["color"], "editable": True}
            for n in canvas.nodes
        ] + [
            {"element": f"edge:{e['id']}", "kind": "relation", "label": e["label"],
             "relation_type": e["type"], "marker": e["marker"], "color": e["color"],
             "claim": e["claim"], "source": e["source"], "editable": True}
            for e in canvas.edges
        ] + [
            {"element": f"legend:{l['label']}", "kind": "legend", "label": l["label"],
             "color": l["color"], "count": l.get("count"),
             "claim": "类别与其配色由数据表映射而得", "source": "figure.json#categories", "editable": True}
            for l in canvas.legend
        ],
        "change_record": [
            {"what": "由材料锚点生成图稿", "when": "run", "how": "schematic_prep.py → figure.json → schematic_assemble.py"},
            {"what": "导出件由源文件重绘导出（非截图）", "when": "run", "how": f"{dpi} dpi / {width_mm:g} mm"},
        ],
        "manual_confirmation_required": [
            "实体命名是否符合领域惯例",
            "定向关系（激活/抑制/上下游）的方向是否与文献一致",
            "是否需要在投稿前替换为期刊指定字体",
        ],
    }
    write_json(out / "figure_manifest.json", manifest)
    write_json(out / "export_check.json", {
        "schema": "editable_schematic/export_check/1.0",
        "dpi": dpi, "width_mm": width_mm,
        "png": exports.get("png", {}), "pdf": exports.get("pdf", {}),
        "svg": {"path": "figure.svg", "bytes": manifest["source_file"]["bytes"],
                "sha256": manifest["source_file"]["sha256"]},
    })

    verif = verify(canvas, figure, plan, svg, exports, manifest)
    write_json(out / "verification.json", verif)

    sync_report = None
    if args.patch:
        patch = load_json(args.patch, {})
        fig2, plog = apply_patch(figure, patch)
        c2, svg2 = render(fig2, plan, dpi, width_mm)
        (out / "figure_patched.svg").write_text(svg2, encoding="utf-8")
        try:
            export_png(out / "figure_patched.svg", out / "figure_patched.png", dpi)
        except Exception:
            pass
        d = diff_signature(element_signature(canvas, svg), element_signature(c2, svg2))
        sync_report = {
            "schema": "editable_schematic/sync_report/1.0",
            "patch_applied": plog,
            "render": {"before": "figure.svg", "after": "figure_patched.svg",
                       "bytes_before": len(svg.encode('utf-8')), "bytes_after": len(svg2.encode('utf-8')),
                       "redrawn": len(svg.encode('utf-8')) != len(svg2.encode('utf-8')) or d["changed_count"] > 0},
            **d,
            "conclusion": ("改动数据后图稿已按同一管线重绘，受影响元素可逐条列出"
                           if d["changed_count"] else "改动数据后图稿未发生变化（数据未真正驱动渲染）"),
        }
        write_json(out / "sync_report.json", sync_report)

    contract = plan.get("contract") or {}
    artifacts = {
        "editable_source": "figure.svg",
        "exports": {"png": "figure.png", "pdf": "figure.pdf"},
        "manifest": "figure_manifest.json",
        "verification": "verification.json",
        "export_check": "export_check.json",
    }
    if sync_report:
        artifacts["sync_report"] = "sync_report.json"

    result = {
        "case_id": plan.get("case_id"),
        "status": verif["status"],
        "artifacts": artifacts,
        "summary": {
            "entities": len(canvas.nodes),
            "relations": len(canvas.edges),
            "legend_items": len(canvas.legend),
            "export_formats": [k for k in ("png", "pdf") if exports.get(k, {}).get("bytes")],
            "verification": verif["counts"],
        },
        "sources": {
            "case_json_sha256": plan.get("source", {}).get("case_json_sha256"),
            "task_md_sha256": plan.get("source", {}).get("task_md_sha256"),
            "figure_svg_sha256": manifest["source_file"]["sha256"],
        },
        "uncertainty": [
            "实体命名与关系方向由材料线索推断，投稿前需人工确认",
            "本例未做期刊特定模板适配（字体/线宽按通用规范）",
        ],
        "change_record": manifest["change_record"],
        "verification_report": "verification.json",
        "evidence": {
            "traceable": "figure_manifest.json 中每个元素都带 source 引文",
            "data_driven": "sync_report.json（若提供 --patch）",
        },
    }
    # 合同字段：把 content 放到根上（只覆盖未被本脚本占用的键）
    for k, v in contract.items():
        if k not in result:
            result[k] = v
    # 只写文件名的合同字段替换成内容
    for k, v in list(result.items()):
        if isinstance(v, str) and v.endswith((".json", ".md", ".svg", ".png", ".pdf")):
            p = out / v
            if p.exists() and p.suffix in {".json", ".md"}:
                try:
                    result[k] = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    result[k] = p.read_text(encoding="utf-8", errors="replace")
    # 双状态（#108 的教训）：解析状态与案例完成状态必须分开，
    # 否则"材料没读到"和"图没画对"在结果里长得一模一样。
    result["parse_status"] = "ok" if plan.get("status") == "ok" else "degraded"
    result["case_status"] = verif["status"]
    # 核验摘要规范化（供下游/ rehearse 直接读，不必再解 verification.json）
    result["verification"] = {
        "report": "verification.json",
        "checks_total": verif["counts"]["total"],
        "checks_passed": verif["counts"]["passed"],
        "failed_hard": verif["hard_failures"],
        "failed_soft": verif["soft_failures"],
    }
    write_json(out / "result.json", result)

    print(json.dumps({"status": verif["status"], "case_id": result["case_id"],
                      "verification": verif["counts"],
                      "hard_failures": verif["hard_failures"],
                      "soft_failures": verif["soft_failures"],
                      "outputs": sorted(p.name for p in out.iterdir())},
                     ensure_ascii=False, indent=2))
    return {"ok": 0, "partial": 1, "blocked": 2}[verif["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
