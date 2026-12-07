#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""schematic_kit.py — 科研示意图的公共机制层（确定性，无模型调用）

设计原则（与题目「材料 → 图稿 → 导出」链路对齐）：
  1. 一切图面元素必须来自 claim（带来源锚点的断言），图里不许出现 claim 之外的东西。
  2. 布局、配色、图例、导出全部由数据驱动：改数据必须能重绘。
  3. 源文件（SVG）必须保留分层与可选文字，导出件（PNG/PDF）必须通过合规检查。
  4. 核验独立于生成：schematic_check.py 只读产物，不回读生成时的内存状态。

本文件只提供机制，不预设任何具体题的答案。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

# ---------------------------------------------------------------- 文本与度量

_CJK = re.compile(r"[\u2e80-\u9fff\u3000-\u303f\uff00-\uffef]")
_WS = re.compile(r"\s+")

# 近似字宽表（Helvetica/Arial 量级），只用于排版估宽，不参与科学判断
_NARROW = set("iljtfr().,:;'\"[]|! ")
_WIDE = set("mwMW@")
_CAP = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


def text_width(s: str, size: float) -> float:
    """估算文本宽度（pt）。中文字符按全宽计。"""
    w = 0.0
    for ch in s:
        if _CJK.match(ch):
            w += 1.0
        elif ch in _NARROW:
            w += 0.30
        elif ch in _WIDE:
            w += 0.90
        elif ch in _CAP:
            w += 0.66
        else:
            w += 0.54
    return w * size


def esc(s) -> str:
    """SVG 文本转义。"""
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def norm(s: str) -> str:
    return _WS.sub(" ", str(s or "")).strip()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(Path(p).read_bytes())


def load_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ---------------------------------------------------------------- 数字与单位

_NUM = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w])")
_UNIT = (
    r"(?:%|mg/kg|mg/mL|mg/L|µg/mL|ug/mL|µg/kg|ng/mL|mM|µM|uM|nM|pM|mol/L|M|"
    r"h|min|s|ms|d|day|days|week|weeks|°C|K|Pa|kPa|MPa|bar|atm|"
    r"mL|µL|uL|L|g|mg|µg|ug|ng|kg|nm|µm|um|mm|cm|m|kb|bp|"
    r"rpm|g/L|W|V|mA|A|Hz|kHz|MHz|Gy|Sv|ppm|ppb|fold|×)"
)


def find_values(text: str):
    """抽取「数值 + 单位」候选，带字符区间，供来源回溯。"""
    out = []
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(" + _UNIT + r")?", text):
        val = m.group(1)
        unit = m.group(2) or ""
        out.append({"value": val, "unit": unit, "span": (m.start(), m.end())})
    return out


def value_tokens(text: str):
    """用于「图里有没有编造数字」的最小集合：数值本身 + 数值+单位。"""
    toks = set()
    for v in find_values(text):
        toks.add(v["value"])
        if v["unit"]:
            toks.add(v["value"] + v["unit"])
    return toks


# ---------------------------------------------------------------- 关系语法

# 每类关系：cue（原文线索）与 forbidden（反向线索，出现即判方向存疑）
RELATION_GRAMMAR = {
    "activates": {
        "zh": "激活 / 促进 / 上调 / 增强 / 诱导",
        "cues": ["activat", "promot", "upregulat", "up-regulat", "enhanc", "induc",
                 "stimulat", "increase", "激活", "促进", "上调", "增强", "诱导"],
        "opposite": ["inhibit", "suppress", "downregulat", "repress", "抑制", "下调", "阻遏"],
        "marker": "arrow",
        "color": "#c8322b",
    },
    "inhibits": {
        "zh": "抑制 / 阻遏 / 下调 / 沉默 / 阻断",
        "cues": ["inhibit", "suppress", "downregulat", "down-regulat", "repress",
                 "silenc", "block", "attenuat", "reduc", "抑制", "阻遏", "下调", "沉默", "阻断"],
        "opposite": ["activat", "promot", "upregulat", "enhanc", "induc", "激活", "促进", "上调"],
        "marker": "tbar",
        "color": "#2b6fc8",
    },
    "binds": {
        "zh": "结合 / 互作 / 复合",
        "cues": ["bind", "interact", "complex", "associat", "结合", "互作", "相互作用", "复合"],
        "opposite": [],
        "marker": "diamond",
        "color": "#6a4bb5",
    },
    "contains": {
        "zh": "包含 / 组成 / 属于",
        "cues": ["contain", "compris", "consist", "includ", "subunit", "part of",
                 "包含", "组成", "属于", "由…构成"],
        "opposite": [],
        "marker": "box",
        "color": "#2f7d5d",
    },
    "upstream_of": {
        "zh": "上游 / 先于 / 依赖",
        "cues": ["upstream", "prior to", "preced", "depend", "requir", "上游", "先于", "依赖"],
        "opposite": ["downstream", "下游"],
        "marker": "arrow",
        "color": "#8a6d1f",
    },
    "transforms": {
        "zh": "转化为 / 生成 / 催化",
        "cues": ["convert", "transform", "cataly", "yield", "produce", "generat",
                 "转化为", "生成", "催化", "产生"],
        "opposite": [],
        "marker": "arrow",
        "color": "#1f7a8c",
    },
    "parallel_with": {
        "zh": "并列 / 同时",
        "cues": ["in parallel", "simultaneous", "meanwhile", "co-occur", "并列", "同时", "平行"],
        "opposite": ["contain", "subunit", "包含"],
        "marker": "line",
        "color": "#6b7280",
    },
}

# 机制类关系：方向错了就是硬伤，必须核验
DIRECTIONAL = {"activates", "inhibits", "upstream_of", "transforms"}


# 否定 / 边界语境：这些句子里出现的关系线索往往是「明确说明不存在」，绝不能画成正向关系
NEGATION_CUES = [
    "does not", "do not", "did not", "is not", "are not", "was not", "were not",
    "no direct", "no evidence", "not report", "not observed", "not detected",
    "not measured", "not available", "not shown", "cannot", "unable", "lacks",
    "absent", "without", "neither", "nor ", "failed to", "no significant",
    "未", "无", "不", "没有", "无法", "缺乏", "未见", "尚无",
]


def negation_hits(text: str):
    low = str(text or "").lower()
    return [c for c in NEGATION_CUES if c.lower() in low]


def is_negated(text: str) -> bool:
    return bool(negation_hits(text))


def relation_style(rtype: str):
    return RELATION_GRAMMAR.get(rtype, {
        "zh": rtype, "cues": [], "opposite": [], "marker": "arrow", "color": "#444444",
    })


def cue_hits(text: str, rtype: str):
    """返回命中的线索词（去重、保持原样，用于证据展示）。"""
    low = text.lower()
    return [c for c in relation_style(rtype)["cues"] if c.lower() in low]


def opposite_hits(text: str, rtype: str):
    low = text.lower()
    return [c for c in relation_style(rtype)["opposite"] if c.lower() in low]


# ---------------------------------------------------------------- 句级切片

_SENT_END = re.compile(r"(?<=[.!?。！？；;])\s+")


def sentences(text: str):
    """切句，保留原文（含标点），并给出原文偏移。

    段落内按终止标点切；段落之间也断开（空行即边界），避免跨段拼接。
    """
    out = []
    pos = 0
    for raw in text.splitlines():
        line = raw.rstrip("\n")
        if not line.strip():
            pos += len(raw) + 1
            continue
        start = 0
        for m in _SENT_END.finditer(line):
            seg = line[start:m.start()].strip()
            if seg:
                idx = line.find(seg, start)
                out.append({"text": seg, "offset": pos + idx})
            start = m.end()
        seg = line[start:].strip()
        if seg:
            idx = line.find(seg, start)
            out.append({"text": seg, "offset": pos + idx})
        pos += len(raw) + 1
    return out


def sentence_at(text: str, offset: int):
    """返回覆盖给定偏移的那一句（带长的兜底窗口）。"""
    hit = None
    for s in sentences(text):
        if s["offset"] <= offset < s["offset"] + len(s["text"]):
            if hit is None or len(s["text"]) < len(hit["text"]):
                hit = s
    if hit:
        return hit
    lo = max(0, offset - 120)
    hi = min(len(text), offset + 160)
    return {"text": text[lo:hi].strip(), "offset": lo}


# ---------------------------------------------------------------- 材料读取

TEXT_EXT = {".txt", ".md", ".json", ".yaml", ".yml", ".bib", ".tex", ".py", ".sh"}

# 这两个是任务描述文件，不是科研材料，永远不当作素材参与抽取
NOT_MATERIAL = {"case.json", "task.md", "environment/resources.yaml", "resources.yaml"}


def _pdf_text(p: Path) -> str:
    try:
        import pymupdf  # type: ignore
    except Exception:
        try:
            import fitz as pymupdf  # type: ignore
        except Exception:
            return ""
    doc = pymupdf.open(str(p))
    return "\n".join(page.get_text() for page in doc)


def read_material(path: Path):
    """读取一份材料。返回 {id, path, sha256, text, readable, note}。"""
    path = Path(path)
    rec = {
        "id": path.stem,
        "path": str(path).replace("\\", "/"),
        "sha256": sha256_file(path) if path.exists() else "",
        "text": "",
        "readable": False,
        "note": "",
    }
    if not path.exists():
        rec["note"] = "missing_material"
        return rec
    ext = path.suffix.lower()
    try:
        if ext in TEXT_EXT:
            rec["text"] = path.read_text(encoding="utf-8", errors="replace")
            rec["readable"] = True
        elif ext == ".pdf":
            rec["text"] = _pdf_text(path)
            rec["readable"] = bool(rec["text"].strip())
            if not rec["readable"]:
                rec["note"] = "pdf_no_text_layer"
        else:
            rec["note"] = "unsupported_material_kind"
    except Exception as e:  # 读取失败要如实记录，不许假装读到了
        rec["note"] = f"read_error:{type(e).__name__}"
    return rec


def collect_materials(root, extra_names=()):
    """扫描材料目录，返回按文件名排序的材料列表。任务描述文件不计入材料。"""
    root = Path(root)
    out = []
    if root.is_file():
        return [] if root.name in NOT_MATERIAL else [read_material(root)]
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(root)).replace("\\", "/")
        if p.name in NOT_MATERIAL or rel in NOT_MATERIAL:
            continue
        if p.name in extra_names or p.suffix.lower() in {".txt", ".md", ".json", ".yaml", ".yml", ".pdf", ".bib", ".tex"}:
            out.append(read_material(p))
    return out


# ---------------------------------------------------------------- SVG 画布

PALETTE = [
    "#2b6fc8", "#c8322b", "#2f7d5d", "#8a6d1f",
    "#6a4bb5", "#1f7a8c", "#b5532b", "#4a5568",
]


class Canvas:
    """分层 SVG 画布。每个图面元素都是一个带 data-claim 的 <g>，便于独立复核。"""

    def __init__(self, width=900, height=600, title="", subtitle="", meta=None):
        self.w = float(width)
        self.h = float(height)
        self.title = title
        self.subtitle = subtitle
        self.meta = dict(meta or {})
        self.nodes = []       # 绘制顺序即 z 序
        self.edges = []
        self.notes = []       # (text, x, y, size, anchor)
        self.legend = []      # {label, color, shape, count}
        self.panels = []      # 分区框 {x,y,w,h,label,color}
        self._used = []       # 已占用的矩形，用于避让检查

    # ---- 元素
    def panel(self, x, y, w, h, label="", color="#c9d4e4"):
        self.panels.append({"x": float(x), "y": float(y), "w": float(w), "h": float(h),
                            "label": label, "color": color})
        self._used.append((x, y, w, h, f"panel:{label}"))

    def node(self, nid, label, x, y, w=140, h=48, claim="", source="", kind="entity",
             color="#2b6fc8", sublabel=""):
        own_h = h + (14 if sublabel else 0)
        rec = {
            "id": nid, "label": label, "sublabel": sublabel,
            "x": float(x), "y": float(y), "w": float(w), "h": float(own_h),
            "claim": claim, "source": source, "kind": kind, "color": color,
        }
        self.nodes.append(rec)
        self._used.append((x, y, w, own_h, f"node:{nid}:{label}"))
        return rec

    def edge(self, rel_id, a, b, label="", rtype="activates", style=None, claim="", source=""):
        st = relation_style(rtype)
        rec = {
            "id": rel_id, "a": a, "b": b, "label": label, "type": rtype,
            "marker": st["marker"], "color": st["color"],
            "claim": claim, "source": source, "style": style or "",
        }
        self.edges.append(rec)
        return rec

    def note(self, text, x, y, size=10, anchor="start", color="#333333", scientific=True):
        """注记。scientific=False 的注记（如导出参数说明）不参与「编造数值」核验。"""
        self.notes.append({"text": text, "x": float(x), "y": float(y),
                           "size": float(size), "anchor": anchor, "color": color,
                           "scientific": bool(scientific)})

    def add_legend(self, label, color, shape="box", count=None):
        self.legend.append({"label": label, "color": color, "shape": shape, "count": count})

    # ---- 取点
    def node_by_id(self, nid):
        for n in self.nodes:
            if n["id"] == nid:
                return n
        return None

    # ---- 输出
    def _markers(self):
        out = []
        specs = {
            "arrow": '<path d="M0,0 L9,3 L0,6 Z" fill="{c}"/>',
            "tbar": '<path d="M0,0 L0,6" stroke="{c}" stroke-width="2.2"/>',
            "diamond": '<path d="M0,3 L4,0 L8,3 L4,6 Z" fill="{c}"/>',
            # ---- 生物机制图专用端点（每种相互作用类型独占一种，语义才可区分）----
            # 磷酸化：P 圈
            "circle_p": ('<circle cx="4" cy="3" r="4.2" fill="#ffffff" stroke="{c}" stroke-width="1.1"/>'
                         '<text x="4" y="5.1" font-size="5.4" text-anchor="middle" fill="{c}" '
                         'font-family="Helvetica, Arial, sans-serif">P</text>'),
            # 泛素化：U 圈
            "circle_u": ('<circle cx="4" cy="3" r="4.2" fill="#ffffff" stroke="{c}" stroke-width="1.1"/>'
                         '<text x="4" y="5.1" font-size="5.4" text-anchor="middle" fill="{c}" '
                         'font-family="Helvetica, Arial, sans-serif">U</text>'),
            # 修饰（甲基化/乙酰化等）：M 圈
            "circle_m": ('<circle cx="4" cy="3" r="4.2" fill="#ffffff" stroke="{c}" stroke-width="1.1"/>'
                         '<text x="4" y="5.1" font-size="5.4" text-anchor="middle" fill="{c}" '
                         'font-family="Helvetica, Arial, sans-serif">M</text>'),
            # 募集：细空心箭头
            "arrow_open": '<path d="M0,0 L9,3 L0,6 Z" fill="#ffffff" stroke="{c}" stroke-width="1.1"/>',
            # 转录调控：粗空心箭头（与募集区分：线更粗）
            "arrow_hollow": '<path d="M0,0 L9,3 L0,6 Z" fill="#ffffff" stroke="{c}" stroke-width="1.9"/>',
            # 转运：箭头 + 尾部双斜杠（与普通激活箭头区分）
            "arrow_dashed": ('<path d="M0,0 L9,3 L0,6 Z" fill="{c}"/>'
                             '<path d="M-8,1 L-5,5 M-4,1 L-1,5" stroke="{c}" stroke-width="1.3" fill="none"/>'),
            # 切割：剪刀
            "scissor": '<path d="M0,0 L7,6 M0,6 L7,0" stroke="{c}" stroke-width="1.5" fill="none"/>',
        }
        colors = {e["marker"] for e in self.edges}
        for mk in sorted(colors):
            if mk == "line":
                continue
            c = next((e["color"] for e in self.edges if e["marker"] == mk), "#444444")
            body = specs.get(mk, specs["arrow"]).replace("{c}", c)
            out.append(
                f'<marker id="mk-{mk}" markerWidth="10" markerHeight="8" refX="8" refY="3" '
                f'orient="auto" markerUnits="strokeWidth">{body}</marker>'
            )
        return "\n".join(out)

    def _edge_geometry(self, e):
        a = self.node_by_id(e["a"])
        b = self.node_by_id(e["b"])
        if not a or not b:
            return None
        acx, acy = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
        bcx, bcy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        if bcx < acx - 1:
            # 回边：目标在来源左侧。走线绕到下方，避免穿过中间的实体框。
            y = max(a["y"] + a["h"], b["y"] + b["h"]) + 18
            p1 = (acx, a["y"] + a["h"])
            p2 = (bcx, b["y"] + b["h"])
            path = (f"M{p1[0]:.1f},{p1[1]:.1f} L{p1[0]:.1f},{y:.1f} "
                    f"L{p2[0]:.1f},{y:.1f} L{p2[0]:.1f},{p2[1]:.1f}")
            return {"path": path, "label_at": ((p1[0] + p2[0]) / 2, y - 5),
                    "end": p2, "start": p1, "route": "under"}
        if abs(bcx - acx) >= abs(bcy - acy):
            # 横向：从 a 的右/左边缘到 b 的左/右边缘
            if bcx > acx:
                p1, p2 = (a["x"] + a["w"], acy), (b["x"], bcy)
            else:
                p1, p2 = (a["x"], acy), (b["x"] + b["w"], bcy)
            mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
            path = f"M{p1[0]:.1f},{p1[1]:.1f} L{mid[0]:.1f},{mid[1]:.1f} L{mid[0]:.1f},{p2[1]:.1f} L{p2[0]:.1f},{p2[1]:.1f}"
        else:
            if bcy > acy:
                p1, p2 = (acx, a["y"] + a["h"]), (bcx, b["y"])
            else:
                p1, p2 = (acx, a["y"]), (bcx, b["y"] + b["h"])
            mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
            path = f"M{p1[0]:.1f},{p1[1]:.1f} L{mid[0]:.1f},{mid[1]:.1f} L{p2[0]:.1f},{mid[1]:.1f} L{p2[0]:.1f},{p2[1]:.1f}"
        return {"path": path, "label_at": mid, "end": p2, "start": p1, "route": "direct"}

    def to_svg(self) -> str:
        parts = []
        parts.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{self.w:.0f}" height="{self.h:.0f}" viewBox="0 0 {self.w:.0f} {self.h:.0f}" '
            f'font-family="Helvetica, Arial, DejaVu Sans, Noto Sans CJK SC, sans-serif">'
        )
        parts.append("<defs>" + self._markers() + "</defs>")
        for k, v in self.meta.items():
            parts.append(f'<metadata data-key="{esc(k)}">{esc(v)}</metadata>')
        parts.append(f'<rect id="canvas-bg" x="0" y="0" width="{self.w:.0f}" height="{self.h:.0f}" fill="#ffffff"/>')

        # 1) 分区
        parts.append('<g id="layer-panels">')
        for p in self.panels:
            parts.append(
                f'<rect x="{p["x"]:.1f}" y="{p["y"]:.1f}" width="{p["w"]:.1f}" height="{p["h"]:.1f}" '
                f'fill="none" stroke="{p["color"]}" stroke-width="1" stroke-dasharray="6 4" rx="8"/>'
            )
            if p["label"]:
                parts.append(
                    f'<text x="{p["x"] + 10:.1f}" y="{p["y"] + 18:.1f}" font-size="12" fill="#40506b">'
                    f'{esc(p["label"])}</text>'
                )
        parts.append("</g>")

        # 2) 连线（在节点之下）
        parts.append('<g id="layer-edges">')
        self._edge_geom = {}
        for e in self.edges:
            g = self._edge_geometry(e)
            if not g:
                continue
            self._edge_geom[e["id"]] = g
            dash = ' stroke-dasharray="5 4"' if e["marker"] == "line" or e.get("line") == "dashed" else ""
            mk = f' marker-end="url(#mk-{e["marker"]})"' if e["marker"] not in {"line", "box"} else ""
            parts.append(
                f'<g class="edge" data-claim="{esc(e["claim"])}" data-source="{esc(e["source"])}" '
                f'data-relation="{esc(e["id"])}" data-type="{esc(e["type"])}">'
                f'<path d="{g["path"]}" fill="none" stroke="{e["color"]}" stroke-width="1.6"{dash}{mk}/>'
                f'</g>'
            )
            if e["label"]:
                lx, ly = g["label_at"]
                tw = text_width(e["label"], 10)
                parts.append(
                    f'<g class="edge-label" data-relation="{esc(e["id"])}">'
                    f'<rect x="{lx - tw / 2 - 3:.1f}" y="{ly - 9:.1f}" width="{tw + 6:.1f}" height="13" '
                    f'fill="#ffffff" opacity="0.88" rx="2"/>'
                    f'<text x="{lx:.1f}" y="{ly + 1:.1f}" font-size="10" text-anchor="middle" '
                    f'fill="{e["color"]}">{esc(e["label"])}</text></g>'
                )
        parts.append("</g>")

        # 3) 实体（可编辑文字，不用路径描边文字）
        parts.append('<g id="layer-entities">')
        for n in self.nodes:
            parts.append(
                f'<g class="node" id="node-{esc(n["id"])}" data-claim="{esc(n["claim"])}" '
                f'data-source="{esc(n["source"])}" data-kind="{esc(n["kind"])}">'
            )
            parts.append(
                f'<rect x="{n["x"]:.1f}" y="{n["y"]:.1f}" width="{n["w"]:.1f}" height="{n["h"]:.1f}" '
                f'rx="6" fill="{n["color"]}1a" stroke="{n["color"]}" stroke-width="1.4"/>'
            )
            ty = n["y"] + (n["h"] / 2 + 4 if not n["sublabel"] else n["h"] / 2 - 4)
            parts.append(
                f'<text x="{n["x"] + n["w"] / 2:.1f}" y="{ty:.1f}" font-size="12" text-anchor="middle" '
                f'fill="#1b2430">{esc(n["label"])}</text>'
            )
            if n["sublabel"]:
                parts.append(
                    f'<text x="{n["x"] + n["w"] / 2:.1f}" y="{n["y"] + n["h"] / 2 + 12:.1f}" font-size="9.5" '
                    f'text-anchor="middle" fill="#4b5563">{esc(n["sublabel"])}</text>'
                )
            parts.append("</g>")
        parts.append("</g>")

        # 4) 图例
        parts.append('<g id="layer-legend">')
        lx, ly = 24.0, self.h - 22.0 - 16 * len(self.legend)
        for i, item in enumerate(self.legend):
            y = ly + i * 16
            parts.append(
                f'<g class="legend-item" data-category="{esc(item["label"])}">'
                f'<rect x="{lx:.1f}" y="{y:.1f}" width="12" height="12" fill="{item["color"]}" '
                f'stroke="#333" stroke-width="0.6" rx="2"/>'
                f'<text x="{lx + 18:.1f}" y="{y + 10:.1f}" font-size="10.5" fill="#1b2430">'
                f'{esc(item["label"])}</text></g>'
            )
            if item.get("count") is not None:
                parts.append(
                    f'<text x="{lx + 18 + text_width(item["label"], 10.5) + 6:.1f}" y="{y + 10:.1f}" '
                    f'font-size="10.5" fill="#6b7280">(n={item["count"]})</text>'
                )
        parts.append("</g>")

        # 5) 标题与注记
        parts.append('<g id="layer-annotations">')
        if self.title:
            parts.append(
                f'<text id="figure-title" x="{self.w / 2:.1f}" y="26" font-size="15" text-anchor="middle" '
                f'font-weight="600" fill="#111827">{esc(self.title)}</text>'
            )
        if self.subtitle:
            parts.append(
                f'<text id="figure-subtitle" x="{self.w / 2:.1f}" y="43" font-size="10.5" text-anchor="middle" '
                f'fill="#6b7280">{esc(self.subtitle)}</text>'
            )
        for i, nt in enumerate(self.notes):
            parts.append(
                f'<text class="note" data-note="{i}" x="{nt["x"]:.1f}" y="{nt["y"]:.1f}" '
                f'font-size="{nt["size"]:.1f}" text-anchor="{nt["anchor"]}" fill="{nt["color"]}">'
                f'{esc(nt["text"])}</text>'
            )
        parts.append("</g>")
        parts.append("</svg>")
        return "\n".join(parts)

    # ---- 自检辅助
    def overlaps(self, tol=1.5):
        """返回相互重叠的图面元素对（只比较最终落位的实体框，不含分区背景）。"""
        rects = [(n["x"], n["y"], n["w"], n["h"], f"node:{n['id']}:{n['label']}")
                 for n in self.nodes]
        bad = []
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                x1, y1, w1, h1, n1 = rects[i]
                x2, y2, w2, h2, n2 = rects[j]
                ox = min(x1 + w1, x2 + w2) - max(x1, x2)
                oy = min(y1 + h1, y2 + h2) - max(y1, y2)
                if ox > tol and oy > tol:
                    bad.append({"a": n1, "b": n2, "ox": round(ox, 1), "oy": round(oy, 1)})
        return bad

    def out_of_canvas(self, margin=2.0):
        """实体框或连线是否越出画布。"""
        bad = []
        for n in self.nodes:
            if n["x"] < margin or n["y"] < margin or \
               n["x"] + n["w"] > self.w - margin or n["y"] + n["h"] > self.h - margin:
                bad.append({"node": n["id"], "x": n["x"], "y": n["y"],
                            "w": n["w"], "h": n["h"], "canvas": [self.w, self.h],
                            "why": "实体框越出画布"})
        for e in self.edges:
            g = getattr(self, "_edge_geom", {}).get(e["id"])
            if not g:
                continue
            for (px, py) in (g["start"], g["label_at"], g["end"]):
                if px < margin or py < margin or px > self.w - margin or py > self.h - margin:
                    bad.append({"edge": e["id"], "at": [round(px, 1), round(py, 1)],
                                "canvas": [self.w, self.h],
                                "why": "连线走线越出画布（可能是回边绕行超出下边界）"})
                    break
        return bad

    def text_fits(self):
        """节点内文字是否超出框宽。"""
        bad = []
        for n in self.nodes:
            need = text_width(n["label"], 12) + 16
            if need > n["w"]:
                bad.append({"node": n["id"], "need": round(need, 1), "have": n["w"]})
        return bad


# ---------------------------------------------------------------- 布局

def layered_layout(canvas, lanes, node_w=150, node_h=44, gap_x=34, gap_y=64,
                   left=40, top=88, per_row=None):
    """按「分区（lane）横向排列实体」的确定性布局，超出宽度自动换行。

    返回 node_id → 是否落位。布局必须确定性：同样输入永远得到同样坐标。
    """
    placed = {}
    top = float(top)
    y = top
    for lane in lanes:
        ids = lane.get("entities", [])
        if not ids:
            y += gap_y
            continue
        avail = canvas.w - left * 2 - 24
        rows, cur, cur_w = [], [], 0.0
        for nid in ids:
            n = canvas.node_by_id(nid)
            if not n:
                continue
            need = n["w"] + (gap_x if cur else 0)
            if cur and cur_w + need > avail:
                rows.append(cur)
                cur, cur_w = [], 0.0
                need = n["w"]
            cur.append(nid)
            cur_w += need
        if cur:
            rows.append(cur)

        lane_top = y
        lane_bottom = y
        lane_right = left + 12
        # 分区标题要占一行：节点从 lane_top + 24 开始，避免标题被节点框盖住
        y += 24
        for row in rows:
            x = left + 12
            row_h = node_h
            for nid in row:
                n = canvas.node_by_id(nid)
                n["x"], n["y"] = float(x), float(y + 8)
                placed[nid] = True
                x += n["w"] + gap_x
                row_h = max(row_h, n["h"])
            lane_bottom = y + row_h + 14
            lane_right = max(lane_right, x - gap_x + 12)
            y += row_h + 26
        canvas.panel(left, lane_top, max(220.0, lane_right - left),
                     max(72.0, lane_bottom - lane_top), label=lane.get("label", ""))
        y = lane_bottom + (gap_y - 14)
    return placed


def canvas_for(n_entities, n_edges, lanes):
    """按规模估算画布尺寸，避免元素溢出。"""
    per_lane = max(1, max(len(l.get("entities", [])) for l in lanes) if lanes else n_entities)
    w = max(620.0, 100 + min(per_lane, 4) * 186.0)
    h = max(360.0, 150 + len(lanes) * 118.0 + 40)
    return w, h
