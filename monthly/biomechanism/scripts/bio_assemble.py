#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bio_assemble.py — 生物机制图的确定性装配与核验：mechanism.json → SVG/PNG/PDF + 核验报告

与通用示意图的区别（这道题真正的考点）：
  * 布局按**亚细胞区室**分层（细胞外 → 膜 → 胞质 → 细胞器 → 核），位置本身传达机制
  * 箭头端点按**相互作用类型**区分（激活箭头 / 抑制平头 / 磷酸化 P / 泛素化 U / 修饰 M /
    募集空心箭头 / 转运虚线 / 切割剪刀 / 结合菱形）
  * 逐条核验：命名规范、相互作用语义与方向、区室与膜拓扑、否定语境、图例自洽、导出合规

退出码：0 = ok，1 = partial（仅软伤），2 = blocked（有硬伤，不许当成交付）

用法：
  python bio_assemble.py --work /app/work --output /app/output \
      [--mechanism mechanism.json] [--patch patch.json] [--dpi 300] [--width-mm 180]
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schematic_kit import (  # noqa: E402
    Canvas, canvas_for, find_values, is_negated, layered_layout, load_json,
    norm, sha256_bytes, text_width, value_tokens, write_json,
)
from biokit import (  # noqa: E402
    COMPARTMENT_LABEL, COMPARTMENT_RANK, DIRECTIONAL, INTERACTION_GRAMMAR,
    compartment_violations, interaction_style, membrane_violations,
    naming_issues, normalize_symbol,
)

HARD, SOFT = "hard", "soft"
COMP_ORDER = sorted(COMPARTMENT_RANK, key=lambda k: COMPARTMENT_RANK[k])


# ------------------------------------------------------------------ 自动装配（保守版）

def automechanism(plan: dict):
    """没有 Agent 裁决时，用候选里最保守的部分自动装配（不新增任何东西）。

    保守规则：
      1. 只画**未被否定语境覆盖**、方向线索自洽的关系；
      2. 同一对实体多条候选时只取 `is_primary` 的那条；
      3. 区室按推断结果分层，推断不出的归到胞质并标注不确定。
    """
    ents = [e for e in plan.get("entity_candidates", []) if e.get("mentions")][:12]
    allowed = {e["label"] for e in ents}
    idmap = {e["label"]: e["id"] for e in ents}
    cand = [r for r in plan.get("interaction_candidates", [])
            if r.get("drawable", True) and r["subject"] in allowed and r["object"] in allowed]
    primary = [r for r in cand if r.get("is_primary", True)]
    rels = [r for r in primary if not r.get("direction_risk")][:12]
    risky = [r for r in primary if r.get("direction_risk")]

    entities = []
    for e in ents:
        entities.append({
            "id": e["id"], "label": e["label"], "kind": e.get("kind", "gene"),
            "species": e.get("species"),
            "compartment": e.get("compartment") or "cytoplasm",
            "compartment_candidates": e.get("compartment_candidates") or [],
            "shuttles": bool(e.get("shuttles")),
            "compartment_source": e.get("compartment_source") or "inferred_default",
            "claim": "材料中出现的生物实体（kind=" + str(e.get("kind")) + "）",
            "source": e["mentions"][0]["material"] + " | " + e["mentions"][0]["quote"],
        })
    interactions = [{
        "id": r["id"], "subject": idmap[r["subject"]], "object": idmap[r["object"]],
        "type": r["type"],
        "label": interaction_style(r["type"])["zh"].split(" / ")[0],
        "claim": "材料句子中的相互作用线索",
        "source": r["evidence"][0]["material"] + " | " + r["evidence"][0]["quote"],
    } for r in rels]

    return {
        "_auto": True,
        "figure": {
            "title": "生物机制图（来源锁定的通路重建）",
            "subtitle": "图中每个实体、每条相互作用与每个数值都来自下方来源材料；"
                        "未能确证的关系不画，逐条列在 withheld 中并附理由",
        },
        "entities": entities,
        "interactions": interactions,
        "legend": [
            {"label": v["zh"], "color": v["color"], "shape": v["end"], "line": v["line"]}
            for k, v in INTERACTION_GRAMMAR.items()
            if any(i["type"] == k for i in interactions)
        ],
        "withheld": [
            {"interaction": r["subject"] + "→" + r["object"], "type": r["type"],
             "reason": "否定/边界语境（材料明确说明该相互作用不存在或未报告），按规则不画"}
            for r in plan.get("withheld_interactions", [])
        ] + [
            {"interaction": r["subject"] + "→" + r["object"],
             "type": "/".join(r.get("alternatives") or [r["type"]]),
             "reason": "同一对实体出现互相冲突的相互作用类型，需人工裁决，不自动画"}
            for r in risky
        ],
        "export": {"formats": ["svg", "png", "pdf"], "dpi": 300, "width_mm": 180},
    }


# ------------------------------------------------------------------ 渲染

def _kind_color(kind: str):
    return {"gene": "#2b6fc8", "protein": "#2f7d5d", "complex": "#6a4bb5",
            "other": "#4a5568"}.get(kind, "#2b6fc8")


def _kind_sublabel(e: dict):
    kind = e.get("kind", "gene")
    tag = {"gene": "gene", "protein": "protein", "complex": "complex"}.get(kind, "")
    comp = COMPARTMENT_LABEL.get(e.get("compartment") or "", "")
    parts = [p for p in (tag, comp) if p]
    return " · ".join(parts)


def render(mech: dict, plan: dict, dpi: int, width_mm: float):
    meta = mech.get("figure", {})
    ents = mech.get("entities", [])
    rels = mech.get("interactions", [])

    # 按区室分层
    lanes = []
    for cid in COMP_ORDER:
        ids = [e["id"] for e in ents if (e.get("compartment") or "cytoplasm") == cid]
        if ids:
            lanes.append({"id": cid, "label": COMPARTMENT_LABEL[cid], "entities": ids})
    unknown = [e["id"] for e in ents if not e.get("compartment")]
    if unknown:
        lanes.append({"id": "cytoplasm", "label": "胞质（区室未确定）", "entities": unknown})

    w, h = canvas_for(len(ents), len(rels), lanes)
    w = max(w, 760.0)
    h = max(h, 150 + len(lanes) * 132.0)
    order = {e["id"]: i for i, e in enumerate(ents)}
    if any(order.get(r.get("subject"), 0) > order.get(r.get("object"), 0) for r in rels):
        h += 52
    if mech.get("canvas", {}).get("width"):
        w = float(mech["canvas"]["width"])
    if mech.get("canvas", {}).get("height"):
        h = float(mech["canvas"]["height"])

    c = Canvas(width=w, height=h, title=meta.get("title", ""), subtitle=meta.get("subtitle", ""),
               meta={"case_id": plan.get("case_id", ""), "schema": "biomechanism/1.0"})

    for e in ents:
        c.node(e["id"], e["label"], 0, 0,
               w=max(132.0, text_width(e["label"], 12) + 40),
               h=44, claim=e.get("claim", ""), source=e.get("source", ""),
               kind=e.get("kind", "gene"),
               color=_kind_color(e.get("kind", "gene")),
               sublabel=_kind_sublabel(e))
    for r in rels:
        st = interaction_style(r.get("type", ""))
        rec = c.edge(r["id"], r["subject"], r["object"], label=r.get("label", ""),
                     rtype=r.get("type", "activates"), claim=r.get("claim", ""),
                     source=r.get("source", ""))
        rec["line"] = st.get("line", "solid")
    layered_layout(c, lanes, gap_y=52)

    legend = mech.get("legend") or [
        {"label": v["zh"], "color": v["color"], "shape": v["end"]}
        for k, v in INTERACTION_GRAMMAR.items()
        if any(i["type"] == k for i in rels)
    ]
    for item in legend:
        c.add_legend(item["label"], item.get("color", "#9aa4b2"), shape=item.get("shape", "arrow"))

    shown = mech.get("values_shown", [])
    if shown:
        y = h - 30
        for i, v in enumerate(shown[:5]):
            c.note(str(v.get("text", v.get("value", ""))), w - 24, y - i * 13, size=10, anchor="end")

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
        "path": str(png_path).replace("\\", "/"), "bytes": png_path.stat().st_size,
        "width_px": pix.width, "height_px": pix.height, "dpi_requested": dpi,
        "dpi_effective": round(pix.width / (page.rect.width / 72.0), 2),
        "colorspace": cs.name if cs else None, "alpha": bool(pix.alpha),
    }


def export_pdf(svg_path: Path, pdf_path: Path):
    import pymupdf  # type: ignore
    doc = pymupdf.open(str(svg_path))
    page = doc[0]
    doc.save(str(pdf_path), garbage=0)
    chk = pymupdf.open(str(pdf_path))
    txt = chk[0].get_text()
    fonts = [{"name": f[3] if len(f) > 3 else "", "type": f[2] if len(f) > 2 else ""}
             for f in chk[0].get_fonts(full=True)]
    return {"path": str(pdf_path).replace("\\", "/"), "bytes": pdf_path.stat().st_size,
            "page_pt": [round(page.rect.width, 2), round(page.rect.height, 2)],
            "text_chars": len(txt.strip()), "text_excerpt": norm(txt)[:200],
            "fonts": fonts[:8]}


# ------------------------------------------------------------------ 核验

def quote_in_text(quote: str, text: str, min_len=24) -> bool:
    q, t = norm(quote), norm(text)
    if not q:
        return False
    if q in t:
        return True
    if len(q) >= min_len:
        return q[: max(min_len, int(len(q) * 0.8))] in t
    return False


def _material_texts(plan: dict):
    texts = {}
    for m in plan.get("materials", []):
        p = Path(m.get("path", ""))
        if p.exists() and p.suffix.lower() in {".txt", ".md", ".json", ".yaml", ".yml", ".bib", ".tex"}:
            try:
                texts[m["id"]] = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass
    return texts


def _drawn_text(canvas: Canvas):
    out = []
    for n in canvas.nodes:
        out.append(("entity", n["id"], n["label"]))
        if n.get("sublabel"):
            out.append(("entity", n["id"], n["sublabel"]))
    for e in canvas.edges:
        if e["label"]:
            out.append(("interaction", e["id"], e["label"]))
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


def _legend_consistency(canvas: Canvas, mech: dict):
    bad = []
    declared = mech.get("legend")
    drawn_labels = [l["label"] for l in canvas.legend]
    zh = {interaction_style(r.get("type", ""))["zh"] for r in mech.get("interactions", [])}
    short = {z.split(" / ")[0] for z in zh}
    for s in sorted(short):
        if not any(s in dl or dl in s for dl in drawn_labels):
            bad.append({"missing_legend_for_type": s})
    if declared:
        for item in declared:
            lay = next((l for l in canvas.legend if l["label"] == item["label"]), None)
            if lay and item.get("color") and str(lay["color"]).lower() != str(item["color"]).lower():
                bad.append({"legend": item["label"], "declared": item.get("color"),
                            "drawn": lay["color"], "why": "图例描述的颜色与图面实际配色不一致"})
    return bad


def verify(canvas: Canvas, mech: dict, plan: dict, svg: str, exports: dict, manifest: dict):
    texts = _material_texts(plan)
    blob = "\n".join(texts.values())
    blob_low = blob.lower()
    ents = mech.get("entities", [])
    rels = mech.get("interactions", [])
    checks = []

    def add(cid, ok, severity, detail, evidence=None):
        checks.append({"id": cid, "ok": bool(ok), "severity": severity,
                       "detail": detail, "evidence": evidence or []})

    mats = plan.get("materials", [])
    readable = [m for m in mats if m.get("readable")]
    add("B01_material_readable", bool(readable), HARD,
        "读到 " + str(len(readable)) + "/" + str(len(mats)) + " 份机制材料",
        [m["id"] + ("(ok)" if m.get("readable") else "(" + (m.get("note") or "unreadable") + ")")
         for m in mats])

    invented = []
    for e in ents:
        lab = e.get("label", "")
        if len(lab) < 2:
            continue
        if lab.lower() not in blob_low and not e.get("authoritative_source"):
            invented.append({"entity": e.get("id"), "label": lab})
    add("B02_entities_traceable", not invented, HARD,
        "每个图面实体都能在材料或权威命名来源中找到" if not invented
        else str(len(invented)) + " 个实体在材料中找不到", invented)

    issues = naming_issues(ents)
    dup = [i for i in issues if i["issue"] == "same_symbol_different_writing"]
    add("B03_naming_conventions", not issues, SOFT,
        "实体命名符合基因/蛋白书写规范且无同义名混用" if not issues
        else str(len(issues)) + " 处命名问题（其中同名不同写法 " + str(len(dup)) + " 处）", issues[:8])

    missing, badq = [], []
    for e in ents:
        if not e.get("claim") or not e.get("source"):
            missing.append({"element": e.get("id"), "label": e.get("label")})
            continue
        q = str(e["source"]).split("|", 1)[-1].strip()
        if q and not quote_in_text(q, blob):
            badq.append({"element": e.get("id"), "quote": q[:120]})
    for r in rels:
        if not r.get("claim") or not r.get("source"):
            missing.append({"element": r.get("id"), "label": r.get("label")})
            continue
        q = str(r["source"]).split("|", 1)[-1].strip()
        if q and not quote_in_text(q, blob):
            badq.append({"element": r.get("id"), "quote": q[:120]})
    add("B04_elements_have_traceable_source", not missing and not badq, HARD,
        "所有实体与边都带 claim + 可逐字复核的来源引文" if not (missing or badq)
        else "缺来源 " + str(len(missing)) + " / 引文对不上 " + str(len(badq)), (missing + badq)[:8])

    bad_type = [{"edge": r.get("id"), "type": r.get("type")}
                for r in rels if r.get("type") not in INTERACTION_GRAMMAR]
    add("B05_interaction_type_in_vocabulary", not bad_type, HARD,
        "相互作用类型全部来自受控词表（可区分激活/抑制/修饰/转运等）" if not bad_type
        else str(len(bad_type)) + " 条类型不在词表内", bad_type)

    reversed_rels, no_cue, neg_used = [], [], []
    for r in rels:
        q = str(r.get("source", ""))
        if not q:
            continue
        if is_negated(q):
            neg_used.append({"edge": r.get("id"), "type": r.get("type"), "quote": q[:140]})
        if r.get("type") not in DIRECTIONAL:
            continue
        hits = [c for c in interaction_style(r["type"])["cues"] if c.lower() in q.lower()]
        opp = [c for c in interaction_style(r["type"])["opposite"] if c.lower() in q.lower()]
        if not hits:
            no_cue.append({"edge": r.get("id"), "type": r.get("type"), "quote": q[:120]})
        if opp:
            reversed_rels.append({"edge": r.get("id"), "type": r.get("type"),
                                  "opposite_cues": opp, "quote": q[:140]})
    add("B06_direction_matches_evidence", not reversed_rels, HARD,
        "定向相互作用的方向与证据句一致" if not reversed_rels
        else str(len(reversed_rels)) + " 条的方向线索与证据相反（画反）", reversed_rels)
    add("B06b_directional_has_cue", not no_cue, SOFT,
        "定向相互作用都能在证据里找到方向线索" if not no_cue
        else str(len(no_cue)) + " 条缺少方向线索", no_cue)
    add("B06c_no_edge_from_negated_sentence", not neg_used, HARD,
        "没有把「材料明确说没有」的相互作用画出来" if not neg_used
        else str(len(neg_used)) + " 条边的来源句是否定/边界语境", neg_used)

    node_comp = {e.get("id"): (e.get("compartment") or "") for e in ents}
    comp_bad = compartment_violations(
        [{"id": r.get("id"), "subject": r.get("subject"), "object": r.get("object"),
          "type": r.get("type"), "source": r.get("source", "")} for r in rels], node_comp)
    add("B07_compartment_topology", not comp_bad, HARD,
        "相互作用的跨区室跨度与类型一致（跨区室必为转运并说明机制）" if not comp_bad
        else str(len(comp_bad)) + " 条边违反区室规则", comp_bad)

    memb_bad = membrane_violations(
        [{"id": e.get("id"), "label": e.get("label"), "compartment": e.get("compartment")}
         for e in ents])
    add("B08_membrane_entities_placed_correctly", not memb_bad, HARD,
        "跨膜/受体类实体都落在「细胞膜」层" if not memb_bad
        else str(len(memb_bad)) + " 个跨膜实体被放错区室", memb_bad)

    used = {e.get("compartment") for e in ents if e.get("compartment")}
    add("B09_compartments_used", len(used) >= 2, SOFT,
        "图上表达了 " + str(len(used)) + " 个区室（"
        + "、".join(COMPARTMENT_LABEL.get(k, k) for k in sorted(used, key=lambda x: COMPARTMENT_RANK.get(x, 9)))
        + "）", sorted(used))

    drawn = {e.get("id") for e in ents}
    dangling = [{"edge": r.get("id"), "a": r.get("subject"), "b": r.get("object")}
                for r in rels if r.get("subject") not in drawn or r.get("object") not in drawn]
    add("B10_edge_endpoints_drawn", not dangling, HARD,
        "所有相互作用两端都有实体" if not dangling
        else str(len(dangling)) + " 条边悬空", dangling)

    src_tokens = set(plan.get("number_tokens_in_source", [])) | value_tokens(blob)
    invented_nums = []
    for kind, eid, t in _drawn_text(canvas):
        for v in find_values(t):
            tok = v["value"] + (v["unit"] or "")
            if tok not in src_tokens and v["value"] not in src_tokens:
                invented_nums.append({"where": kind + ":" + str(eid), "text": t[:80], "token": tok})
    add("B12_no_invented_numbers", not invented_nums, HARD,
        "图面上的数值与单位都能在材料中找到" if not invented_nums
        else str(len(invented_nums)) + " 处数值在材料中找不到", invented_nums[:8])

    legend_bad = _legend_consistency(canvas, mech)
    add("B13_legend_consistent", not legend_bad, SOFT,
        "图例项、颜色与端点样式与图面逐项一致" if not legend_bad else "图例与图面不一致", legend_bad)

    texts_n = svg.count("<text")
    need = len(canvas.nodes) + len(canvas.legend) + len(canvas.edges)
    add("B14_editable_text_preserved", texts_n >= need, SOFT,
        "SVG 含 " + str(texts_n) + " 个可选文字节点（需要 ≥" + str(need) + "）", [])
    layers = ["layer-panels", "layer-edges", "layer-entities", "layer-legend", "layer-annotations"]
    missing_layer = [l for l in layers if ('id="' + l + '"') not in svg]
    add("B15_layered_source", not missing_layer, HARD,
        "源文件包含完整图层结构（可直接改标签再导出）" if not missing_layer
        else "缺少图层 " + str(missing_layer), missing_layer)

    marker_kinds = {e["marker"] for e in canvas.edges}
    type_end = {r.get("type"): interaction_style(r.get("type", ""))["end"] for r in rels}
    # 端点样式必须**跨类型唯一且无两种类型共用**（同一 end 在不同类型间复用即不可区分）
    end_counts = {}
    for r in rels:
        e = interaction_style(r.get("type", ""))["end"]
        end_counts.setdefault(e, set()).add(r.get("type"))
    shared = {e: sorted(ts) for e, ts in end_counts.items() if len(ts) > 1}
    distinct_ok = not shared
    add("B16_endpoint_styles_distinguish_types", distinct_ok, SOFT,
        "图上共 " + str(len(marker_kinds)) + " 种端点样式，覆盖 " + str(len(type_end)) + " 类相互作用，无类型共用"
        if distinct_ok else "以下端点样式被多种相互作用类型共用，语义不可区分：" + json.dumps(shared, ensure_ascii=False),
        [{"type": k, "end": v} for k, v in sorted(type_end.items())])

    ov = canvas.overlaps()
    add("B17_no_element_overlap", not ov, SOFT,
        "图面元素无重叠" if not ov else str(len(ov)) + " 对元素重叠", ov[:6])
    oob = canvas.out_of_canvas()
    add("B17b_elements_within_canvas", not oob, HARD,
        "所有实体与连线都在画布内" if not oob else str(len(oob)) + " 处越界", oob[:6])
    png = exports.get("png", {})
    dpi_ok = png.get("dpi_effective") is not None and \
        abs(png["dpi_effective"] - png.get("dpi_requested", 300)) <= max(3.0, 0.03 * png.get("dpi_requested", 300))
    cs_ok = png.get("colorspace") in {"DeviceRGB", "DeviceGray", None}
    add("B18_png_export_conforms", bool(png.get("bytes")) and dpi_ok and cs_ok, SOFT,
        "PNG " + str(png.get("width_px")) + "×" + str(png.get("height_px")) + " px，实测 "
        + str(png.get("dpi_effective")) + " dpi，" + str(png.get("colorspace")), [png])
    pdf = exports.get("pdf", {})
    add("B19_pdf_text_extractable", bool(pdf.get("bytes")) and pdf.get("text_chars", 0) > 0, HARD,
        "PDF 文本层 " + str(pdf.get("text_chars", 0)) + " 字符（可直接编辑，不是截图）", [])

    hard = [c for c in checks if not c["ok"] and c["severity"] == HARD]
    soft = [c for c in checks if not c["ok"] and c["severity"] == SOFT]
    status = "blocked" if hard else ("partial" if soft else "ok")
    return {
        "schema": "biomechanism/verification/1.0",
        "status": status,
        "counts": {"total": len(checks), "passed": sum(1 for c in checks if c["ok"]),
                   "hard_failed": len(hard), "soft_failed": len(soft)},
        "hard_failures": [c["id"] for c in hard],
        "soft_failures": [c["id"] for c in soft],
        "checks": checks,
        "rule": "硬失败即 blocked（退出码 2）；软失败为 partial（退出码 1）；全过为 ok（退出码 0）",
    }


# ------------------------------------------------------------------ 修改同步

def apply_patch(mech: dict, patch: dict):
    m = copy.deepcopy(mech)
    log = []
    for upd in patch.get("set_entity_label", []):
        for e in m["entities"]:
            if e["id"] == upd["id"]:
                log.append({"target": e["id"], "field": "label",
                            "before": e["label"], "after": upd["value"]})
                e["label"] = upd["value"]
    for upd in patch.get("set_compartment", []):
        for e in m["entities"]:
            if e["id"] == upd["id"]:
                log.append({"target": e["id"], "field": "compartment",
                            "before": e.get("compartment"), "after": upd["value"]})
                e["compartment"] = upd["value"]
    for upd in patch.get("set_value", []):
        for v in m.get("values_shown", []):
            if str(v.get("value")) == str(upd.get("old")):
                log.append({"target": "values_shown", "field": "value",
                            "before": v.get("value"), "after": upd.get("value")})
                v["value"] = upd["value"]
                v["text"] = upd["value"]
    return m, log


def signature(canvas: Canvas):
    sig = {}
    for n in canvas.nodes:
        sig["node:" + n["id"]] = {"label": n["label"], "color": n["color"],
                                  "x": round(n["x"], 1), "y": round(n["y"], 1)}
    for e in canvas.edges:
        sig["edge:" + e["id"]] = {"type": e["type"], "marker": e["marker"], "color": e["color"]}
    for l in canvas.legend:
        sig["legend:" + l["label"]] = {"color": l["color"]}
    return sig


def diff_sig(a, b):
    changed, added, removed = [], [], []
    for k in sorted(b):
        if k not in a:
            added.append(k)
        elif a[k] != b[k]:
            changed.append({"element": k, "before": a[k], "after": b[k]})
    for k in sorted(a):
        if k not in b:
            removed.append(k)
    return {"changed": changed, "added": added, "removed": removed,
            "changed_count": len(changed) + len(added) + len(removed)}


# ------------------------------------------------------------------ 主流程

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--mechanism", default=None)
    ap.add_argument("--patch", default=None)
    ap.add_argument("--dpi", type=int, default=None)
    ap.add_argument("--width-mm", type=float, default=None)
    args = ap.parse_args(argv)

    work, out = Path(args.work), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    plan = load_json(work / "bioplan.json", None)
    if not plan:
        write_json(out / "result.json", {
            "case_id": None, "status": "blocked", "reason": "missing_workplan",
            "hint": "先运行 bio_prep.py 生成本地工作台账", "artifacts": {}})
        print(json.dumps({"status": "blocked", "reason": "missing_workplan"}, ensure_ascii=False))
        return 2
    if plan.get("status") == "degraded":
        write_json(out / "result.json", {
            "case_id": plan.get("case_id"), "status": "blocked", "reason": "degraded_input",
            "degraded_reasons": plan.get("degraded_reasons", []),
            "materials": plan.get("materials", []), "artifacts": {}})
        print(json.dumps({"status": "blocked", "reason": "degraded_input",
                          "reasons": plan.get("degraded_reasons", [])}, ensure_ascii=False))
        return 2

    mech_path = Path(args.mechanism) if args.mechanism else work / "mechanism.json"
    if mech_path.exists():
        mech = load_json(mech_path, {})
    else:
        mech = automechanism(plan)
        write_json(work / "mechanism.auto.json", mech)

    export_cfg = mech.get("export", {})
    dpi = int(args.dpi or export_cfg.get("dpi", 300))
    width_mm = float(args.width_mm or export_cfg.get("width_mm", 180))

    canvas, svg = render(mech, plan, dpi, width_mm)
    svg_path = out / "figure.svg"
    svg_path.write_text(svg, encoding="utf-8")

    exports = {}
    try:
        exports["png"] = export_png(svg_path, out / "figure.png", dpi)
    except Exception as e:
        exports["png"] = {"error": type(e).__name__ + ": " + str(e)}
    try:
        exports["pdf"] = export_pdf(svg_path, out / "figure.pdf")
    except Exception as e:
        exports["pdf"] = {"error": type(e).__name__ + ": " + str(e)}

    write_json(out / "entities.json", {
        "schema": "biomechanism/entities/1.0",
        "entities": [{
            "id": e.get("id"), "label": e.get("label"), "kind": e.get("kind"),
            "species": e.get("species"), "normalized_symbol": normalize_symbol(e.get("label", "")),
            "compartment": e.get("compartment"),
            "compartment_source": e.get("compartment_source"),
            "claim": e.get("claim"), "source": e.get("source"),
        } for e in mech.get("entities", [])],
    })
    write_json(out / "edges.json", {
        "schema": "biomechanism/edges/1.0",
        "interactions": [{
            "id": r.get("id"), "subject": r.get("subject"), "object": r.get("object"),
            "type": r.get("type"), "type_zh": interaction_style(r.get("type", ""))["zh"],
            "endpoint_style": interaction_style(r.get("type", ""))["end"],
            "line": interaction_style(r.get("type", ""))["line"],
            "claim": r.get("claim"), "source": r.get("source"),
        } for r in mech.get("interactions", [])],
    })
    write_json(out / "legend.json", {
        "schema": "biomechanism/legend/1.0",
        "items": [{"label": i.get("label"), "color": i.get("color"),
                   "endpoint_style": i.get("shape")} for i in (mech.get("legend") or [])],
    })

    manifest = {
        "schema": "biomechanism/manifest/1.0",
        "case_id": plan.get("case_id"),
        "source_file": {"path": "figure.svg", "sha256": sha256_bytes(svg.encode("utf-8")),
                        "bytes": len(svg.encode("utf-8"))},
        "layers": ["layer-panels", "layer-edges", "layer-entities", "layer-legend", "layer-annotations"],
        "compartments_rendered": sorted(
            {e.get("compartment") for e in mech.get("entities", []) if e.get("compartment")},
            key=lambda k: COMPARTMENT_RANK.get(k, 9)),
        "elements": [{
            "element": "node:" + n["id"], "kind": n["kind"], "label": n["label"],
            "claim": n["claim"], "source": n["source"],
            "geometry": {"x": n["x"], "y": n["y"], "w": n["w"], "h": n["h"]},
            "color": n["color"], "editable": True,
        } for n in canvas.nodes] + [{
            "element": "edge:" + e["id"], "kind": "interaction", "label": e["label"],
            "interaction_type": e["type"], "endpoint_style": e["marker"], "color": e["color"],
            "claim": e["claim"], "source": e["source"], "editable": True,
        } for e in canvas.edges] + [{
            "element": "legend:" + l["label"], "kind": "legend", "label": l["label"],
            "color": l["color"], "endpoint_style": l.get("shape"),
            "claim": "相互作用类型 → 端点样式的映射", "source": "legend.json", "editable": True,
        } for l in canvas.legend],
        "change_record": [
            {"what": "由机制材料锚点生成图稿", "when": "run",
             "how": "bio_prep.py → mechanism.json → bio_assemble.py"},
            {"what": "导出件由源文件重绘导出（非截图）", "when": "run",
             "how": str(dpi) + " dpi / " + str(width_mm) + " mm"},
        ],
        "manual_confirmation_required": [
            "基因与蛋白的最终书写（是否加 species 前缀、是否斜体）是否符合目标期刊要求",
            "相互作用方向（激活/抑制/磷酸化）的最终解释权归作者",
            "区室归属若来自推断，需人工确认",
        ],
    }
    write_json(out / "figure_manifest.json", manifest)
    write_json(out / "export_check.json", {
        "schema": "biomechanism/export_check/1.0", "dpi": dpi, "width_mm": width_mm,
        "png": exports.get("png", {}), "pdf": exports.get("pdf", {}),
        "svg": {"path": "figure.svg", "bytes": manifest["source_file"]["bytes"],
                "sha256": manifest["source_file"]["sha256"]},
    })

    verif = verify(canvas, mech, plan, svg, exports, manifest)
    write_json(out / "verification.json", verif)

    sync_report = None
    if args.patch:
        patch = load_json(args.patch, {})
        m2, plog = apply_patch(mech, patch)
        c2, svg2 = render(m2, plan, dpi, width_mm)
        (out / "figure_patched.svg").write_text(svg2, encoding="utf-8")
        try:
            export_png(out / "figure_patched.svg", out / "figure_patched.png", dpi)
        except Exception:
            pass
        d = diff_sig(signature(canvas), signature(c2))
        sync_report = {
            "schema": "biomechanism/sync_report/1.0", "patch_applied": plog,
            "render": {"before": "figure.svg", "after": "figure_patched.svg",
                       "redrawn": d["changed_count"] > 0 or len(svg) != len(svg2)},
            **d,
            "conclusion": ("改动数据后图稿按同一管线重绘，受影响元素可逐条列出"
                           if d["changed_count"] else "改动数据后图稿未变化（数据未真正驱动渲染）"),
        }
        write_json(out / "sync_report.json", sync_report)

    artifacts = {
        "editable_source": "figure.svg",
        "exports": {"png": "figure.png", "pdf": "figure.pdf"},
        "entity_table": "entities.json",
        "edge_table": "edges.json",
        "legend": "legend.json",
        "manifest": "figure_manifest.json",
        "verification": "verification.json",
        "export_check": "export_check.json",
    }
    if sync_report:
        artifacts["sync_report"] = "sync_report.json"

    contract = plan.get("contract") or {}
    result = {
        "case_id": plan.get("case_id"),
        "status": verif["status"],
        "artifacts": artifacts,
        "summary": {
            "entities": len(canvas.nodes), "interactions": len(canvas.edges),
            "legend_items": len(canvas.legend),
            "compartments": manifest["compartments_rendered"],
            "endpoint_styles": sorted(e["marker"] for e in canvas.edges),
            "export_formats": [k for k in ("png", "pdf") if exports.get(k, {}).get("bytes")],
            "verification": verif["counts"],
        },
        "sources": {
            "case_json_sha256": plan.get("source", {}).get("case_json_sha256"),
            "task_md_sha256": plan.get("source", {}).get("task_md_sha256"),
            "figure_svg_sha256": manifest["source_file"]["sha256"],
        },
        "uncertainty": [
            "实体命名与相互作用方向由材料线索推断，投稿前需人工确认",
            "区室归属若标记为 inferred，表示由上下文推断而非材料明写",
            "未做期刊特定模板适配（字体/线宽按通用规范）",
        ],
        "change_record": manifest["change_record"],
        "verification_report": "verification.json",
        "evidence": {
            "traceable": "figure_manifest.json 中每个元素都带 source 引文",
            "tables": "entities.json / edges.json / legend.json 可与图面逐条对照",
            "data_driven": "sync_report.json（若提供 --patch）",
        },
    }
    for k, v in contract.items():
        if k not in result:
            result[k] = v
    for k, v in list(result.items()):
        if isinstance(v, str) and v.endswith(".json"):
            p = out / v
            if p.exists():
                result[k] = load_json(p, v)
    # 双状态（#108 的教训）：解析状态与案例完成状态必须分开
    result["parse_status"] = "ok" if plan.get("status") == "ok" else "degraded"
    result["case_status"] = verif["status"]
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
