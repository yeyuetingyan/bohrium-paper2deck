#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 PPTX 的「模板继承」是否真实发生，并生成可核验的 inheritance 记录。

用途：切片题（PPT 模板与格式适配 / 生成与编辑）要求「母版与版式的继承关系可查」，
而普通文件检查只能证明"文件能打开"，证明不了"内容真的写进了模板的版式"。
本脚本读真实 pptx，逐页给出：

  - 用了哪个 layout、是否真在 prs.slide_masters 之下（继承链是否成立）
  - 该页的占位符：idx / type / 是否被填、填了什么、字体是否来自模板
  - 页面的主题字体与主题色（从 theme 里读，不是猜）
  - 该页是否有 master 上带下来的形状（母版元素是否真的随页出现）

输出 JSON 供 result.json 的 compliance_checks 引用。

用法:
  python check_inheritance.py deck.pptx --template tpl.pptx --json inherit.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile

import _deps

# ★ 软导入：缺 python-pptx 时明说"未核"（rc=3），不能崩在 import 行。
try:
    from pptx import Presentation
    from pptx.util import Emu
    _PPTX_ERROR = None
except Exception as _e:                                   # noqa: BLE001
    Presentation = None
    Emu = None
    _PPTX_ERROR = "%s: %s" % (type(_e).__name__, _e)
    _deps.add("python-pptx", _PPTX_ERROR, "母版血缘核验不可用（未运行），不是「已验证」")


def _theme_of(prs, master):
    """从 master 的 theme part 里读主题字体与主题色（读不到就返回 None，不猜）。"""
    out = {"major_font": None, "minor_font": None, "accent1": None, "dk1": None}
    try:
        part = master.part
        theme_part = None
        for rel in part.rels.values():
            if "theme" in rel.reltype:
                theme_part = rel.target_part
                break
        if theme_part is None:
            return out
        import xml.etree.ElementTree as ET
        root = ET.fromstring(theme_part.blob)
        ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
        for tag, key in (("majorFont", "major_font"), ("minorFont", "minor_font")):
            el = root.find(f".//a:{tag}/a:latin", ns)
            if el is not None:
                out[key] = el.get("typeface")
        for name, key in (("accent1", "accent1"), ("dk1", "dk1")):
            el = root.find(f".//a:clrScheme/a:{name}", ns)
            if el is not None:
                srgb = el.find("a:srgbClr", ns)
                sysel = el.find("a:sysClr", ns)
                out[key] = (srgb.get("val") if srgb is not None
                            else (sysel.get("lastClr") if sysel is not None else None))
        return out
    except Exception:
        return out


def master_shape_names(master):
    names = []
    try:
        for shp in master.shapes:
            names.append(shp.name)
    except Exception:
        pass
    return names


def layout_fingerprint(layout):
    """版式的**内容指纹**：占位符的 (idx, type, 位置, 尺寸) 集合。

    ★ 为什么不能只比版式名：
      内置默认模板里也有一个叫 "Title Slide" 的版式，任何随便一个模板里也可能有
      同名的 "Title Slide" —— 名字撞上，但它们是**两个完全不同的版式**。
      只比名字，会在"其实根本没套模板"的情况下判出"版式存在于模板中 → 继承成立"，
      也就是给出一个**代码支持不了的结论**。这是最危险的一类假阳性。
      指纹按占位符的 idx/type/几何算，同名不同版式就会被分开。
    """
    items = []
    try:
        for ph in layout.placeholders:
            items.append((
                ph.placeholder_format.idx,
                str(ph.placeholder_format.type),
                round((ph.left or 0) / 914400.0, 3),
                round((ph.top or 0) / 914400.0, 3),
                round((ph.width or 0) / 914400.0, 3),
                round((ph.height or 0) / 914400.0, 3),
            ))
    except Exception:
        pass
    return tuple(sorted(items))


def master_fingerprint(master):
    """母版指纹：(形状名, 形状类型) 的排序元组。

    ⚠️ 这是**弱指纹**，只用于向后兼容与事实记录。**不要**用它下结论 ——
    盲验实测它两个方向都会错：
      · 误判（假阳性）：模板若没有独特装饰形状，指纹退化成那 5 个标准占位符，
        与 python-pptx 内置默认母版逐项相同 → 纯内置版式产物被判"继承成立"。
      · 误伤（假阴性）：母版装饰被合法改名（WPS 另存、整母版时常有）
        → 真套了模板的产物被判"没套"。
    结论请看 `lineage_of()`。
    """
    try:
        return tuple(sorted((s.name, str(s.shape_type)) for s in master.shapes))
    except Exception:
        return tuple()


A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _local(tag):
    return tag.split("}")[-1] if "}" in tag else tag


def _theme_blob(master):
    try:
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                return rel.target_part.blob
    except Exception:
        pass
    return None


def theme_bytes_fingerprint(master):
    """主题部件的**字节**哈希。只作事实记录，**不进判定**。

    ⚠️ 实测误伤：真套了模板的产物**过一遍 WPS 另存**，主题被重新序列化，
      字节就变了 —— 于是被判 `not_verified`。而题面这条是 `edit/adapt`，
      起始稿件本来就"被某个 Office 保存过"，这是最常见的路径。
    """
    import hashlib
    blob = _theme_blob(master)
    return hashlib.sha256(blob).hexdigest()[:32] if blob else None


def theme_semantic_fingerprint(master):
    """主题的**语义**哈希：重新序列化（另存）不变，改配色/字体才变。

    取 `clrScheme`（每个色名 → 色值）+ `fontScheme`（major/minor 的
    latin/ea/cs 字体名），按元素名与属性名**排序**后做指纹：
      · 属性顺序、命名空间前缀、空白 —— 无关
      · 换一个色号、换一套字体 —— 必变

    为什么**不**把 `fmtScheme` 放进判定键：它最容易被 Office 重排/规范化，
    而它对"是不是这份模板"的区分力最小。改了格式方案的模板会被漏掉 ——
    这是**刻意的取舍**，宁可少认一点，也不要把"另存过的真套用"判死。
    """
    import hashlib
    import xml.etree.ElementTree as ET
    blob = _theme_blob(master)
    if not blob:
        return None
    try:
        root = ET.fromstring(blob)
    except Exception:
        return None
    te = root.find(".//" + A_NS + "themeElements")
    if te is None:
        te = root

    sig = []
    for tag in ("clrScheme", "fontScheme"):
        el = te.find(A_NS + tag)
        if el is None:
            continue
        sig.append((tag, tuple(sorted((_local(k), v) for k, v in el.attrib.items()))))
        for child in list(el):
            sig.append((_local(child.tag),
                        tuple(sorted((_local(k), v) for k, v in child.attrib.items()))))
            for gc in list(child):
                sig.append((_local(gc.tag),
                            tuple(sorted((_local(k), v) for k, v in gc.attrib.items()))))
    return hashlib.sha256(repr(sig).encode("utf-8")).hexdigest()[:32]


def _shape_geom(shp):
    """形状的几何 + 填充 + 线色（**不含名字**）。

    ★ 为什么故意不含名字：名字是会被合法改动的（WPS/Office 另存、人工整母版）。
      盲验实测过：只因为装饰从 `Master Band` 改名成 `Master Band 2`，
      真套了模板的产物就被判成"没套" —— 那是把该通过的判死了。
    """
    def _inches(v):
        try:
            return round(v / 914400.0, 4) if v is not None else None
        except Exception:
            return None

    def _color(obj):
        try:
            c = getattr(obj, "fore_color")
        except Exception:
            return None
        try:
            if c is None:
                return None
            try:
                rgb = c.rgb
                if rgb is not None:
                    return str(rgb)
            except Exception:
                pass
            try:
                return "theme:%s:%s" % (c.theme_color, c.brightness)
            except Exception:
                pass
        except Exception:
            pass
        return None

    out = {
        "type": str(getattr(shp, "shape_type", None)),
        "x": _inches(getattr(shp, "left", None)),
        "y": _inches(getattr(shp, "top", None)),
        "w": _inches(getattr(shp, "width", None)),
        "h": _inches(getattr(shp, "height", None)),
        "fill": None,
        "line": None,
    }
    try:
        out["fill"] = _color(shp.fill)
    except Exception:
        pass
    try:
        out["line"] = _color(shp.line)
    except Exception:
        pass
    return out


def lineage_of(prs):
    """一份可与目标模板比对的、不可撞名的结构指纹。

    组成：
      1. `theme_semantic` —— 主题的语义哈希（配色 + 字体）。**重新序列化不变**，
         所以"另存过的真套用"不会被误判；换配色/字体必变，所以"同族/改色的副本"
         不会被认领。
      2. `shapes` —— 母版形状的几何 + 填充 + 线色（**不含名字**）。

    **匹配规则是"模板 ⊆ 产物"而不是全等**：产物母版上多一个 logo（常见）不该算没套用；
    反过来，少了模板的元素说明血缘不完整。

    画布尺寸（`sldSz`）只记录、**不进判定键** —— 改画布有独立的 warning 覆盖，
    而且案例可能合法要求换比例。文档里也照此说明。
    """
    masters = []
    for m in prs.slide_masters:
        shapes = [_shape_geom(shp) for shp in m.shapes]
        masters.append({
            "theme_semantic": theme_semantic_fingerprint(m),
            "theme_bytes": theme_bytes_fingerprint(m),
            "shapes": sorted(shapes, key=lambda d: json.dumps(d, sort_keys=True)),
        })
    return {
        "sldSz": [prs.slide_width, prs.slide_height],
        "masters": masters,
    }


def _shapes_covered(sub: dict, sup: dict):
    """模板母版的形状是否被产物母版**覆盖**（模板 ⊆ 产物）。

    比较前把两边都去重成集合 —— 例如同一个 logo 被复制两份不该改变结论。
    """
    sub_s = set(json.dumps(s, sort_keys=True) for s in (sub.get("shapes") or []))
    sup_s = set(json.dumps(s, sort_keys=True) for s in (sup.get("shapes") or []))
    return sub_s.issubset(sup_s)


def lineage_matches(deck_master: dict, tpl_master: dict) -> bool:
    """一个母版是否与模板母版同一血缘（**模板 ⊆ 产物**）。

    两道同时成立才算：
      ① 主题语义哈希相等（None 一律不算相等 —— 读不到就不认领）
      ② 模板的形状集合 ⊆ 产物的形状集合（允许产物多 logo 等额外元素）
    """
    ds, ts = deck_master.get("theme_semantic"), tpl_master.get("theme_semantic")
    if not ds or not ts or ds != ts:
        return False
    return _shapes_covered(tpl_master, deck_master)


def lineage_equivalent(a_master: dict, b_master: dict) -> bool:
    """两个母版是否**互相覆盖**（即无法区分）。"""
    return lineage_matches(a_master, b_master) and lineage_matches(b_master, a_master)


def templates_indistinguishable(tpl_lin, default_lin) -> bool:
    """目标模板是否**被内置默认模板覆盖**到无法区分（`tpl ⊆ default`）。

    ★ 判据必须是**单向包含**（模板 ⊆ 默认），不是"互相覆盖"。理由：
      产物用内置版式时，它的母版**就是默认母版**，天然覆盖任何"默认的子集"。
      于是对下面这种模板，两种解释都成立、无法区分：
        · 模板 = 默认模板**删掉**一个占位符（例如去掉用不到的页脚/日期位）
          —— 这是极常见的模板整理动作
        · 模板 = 原样默认
      两者都满足 `模板 ⊆ 默认` → 判 `insufficient_evidence`（不声称套用）。

      反过来，模板比默认**多**元素（加装饰/logo）时**不**满足包含 →
      可区分 → 走正常匹配：内置产物覆盖不了它，判 `not_verified`；真套用则 `verified`。

    ⚠️ 这条判据曾经写成"互相覆盖才叫无法区分"，导致"模板比默认少一个元素"
      这一支漏判成 `verified`（独立盲验第三轮攻破）。**不要退回那个写法。**
    """
    tpl_m = (tpl_lin or {}).get("masters", [])
    def_m = (default_lin or {}).get("masters", [])
    if not tpl_m or not def_m:
        return False
    # 每个模板母版都能被某个默认母版覆盖 ⇒ 模板 ⊆ 默认
    return all(any(lineage_matches(dm, tm) for dm in def_m) for tm in tpl_m)


def _lineage_key(entry):
    return json.dumps(entry, sort_keys=True, ensure_ascii=False)



def layout_index(prs, slide):
    """返回 (layout_name, index_in_layouts, master_index)；配不上就 None。"""
    lay = slide.slide_layout
    if lay is None:
        return None, None, None
    lay_names = [l.name for l in prs.slide_layouts]
    try:
        li = lay_names.index(lay.name)
    except ValueError:
        li = None
    mi = None
    for i, m in enumerate(prs.slide_masters):
        if any(l.name == lay.name for l in m.slide_layouts):
            mi = i
            break
    return lay.name, li, mi


def main() -> int:
    ap = argparse.ArgumentParser(allow_abbrev=False, )
    ap.add_argument("pptx")
    ap.add_argument("--template", default=None,
                    help="目标模板 pptx；给出时会核对「内容是否落在模板自带的版式里」")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    if Presentation is None:
        res = {"status": "not_available",
               "reason": "python-pptx 不可用：%s —— 母版血缘**未核**，不得据此声称套用"
                         % _PPTX_ERROR,
               "degraded": _deps.degraded()}
        print(json.dumps(res, ensure_ascii=False))
        if args.json:
            os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
            with open(args.json, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
        return 3

    if not os.path.exists(args.pptx):
        res = {"status": "failed", "reason": "pptx not found", "path": args.pptx}
        print(json.dumps(res, ensure_ascii=False))
        if args.json:
            json.dump(res, open(args.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return 2

    prs = Presentation(args.pptx)
    # ★ 模板"路径存在"不等于"能打开"。开不了必须**如实记成"模板不可用"**，
    #   绝不能悄悄把 template_supplied 作成 false 却仍然输出一份看起来正常的报告 ——
    #   那份报告会被下游读成"核过了、没问题"。宁可明确失败。
    tpl = None
    tpl_error = None
    if args.template:
        if not os.path.exists(args.template):
            tpl_error = "template_not_found"
        else:
            try:
                tpl = Presentation(args.template)
            except Exception as e:
                tpl_error = "%s: %s" % (type(e).__name__, e)
    if tpl_error:
        res = {"status": "failed",
               "reason": "template_unreadable",
               "error": tpl_error,
               "deck": os.path.basename(args.pptx),
               "template": os.path.basename(args.template) if args.template else None,
               "warnings": ["模板不可用，继承关系**未核验**；"
                            "不得据此声称继承真实发生或模板已套用"]}
        print(json.dumps(res, ensure_ascii=False))
        if args.json:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        return 2

    tpl_layouts = {}
    tpl_layout_fps = {}      # 版式名 -> set(内容指纹)
    tpl_master_fps = set()   # 模板母版指纹集合（非占位符形状名）
    if tpl is not None:
        for m in tpl.slide_masters:
            tpl_master_fps.add(master_fingerprint(m))
            for l in m.slide_layouts:
                tpl_layouts.setdefault(l.name, []).append(master_shape_names(m))
                tpl_layout_fps.setdefault(l.name, set()).add(layout_fingerprint(l))

    masters = []
    for i, m in enumerate(prs.slide_masters):
        masters.append({
            "index": i,
            "name": getattr(m, "name", None),
            "layout_names": [l.name for l in m.slide_layouts],
            "master_shapes": master_shape_names(m),
            "theme": _theme_of(prs, m),
        })

    slides = []
    layouts_used = []
    inherited_ok = True

    # ★ 血缘判据（唯一进结论的强判据）。设计理由，逐条对应实测过的错法：
    #   · 只用版式名 → 内置模板也有 "Title Slide"，撞名 → 假阳性
    #   · 只用版式几何 → 题面允许的"可解释的间距阶梯"会让几何变，→ 误伤
    #   · 只用(形状名,类型) → 无装饰模板退化成标准占位符 → 假阳性；
    #                        装饰被合法改名 → 误伤。两个方向都错。
    #   现在用 lineage：主题字节哈希 + 母版形状几何/填充/线色（不含名字）+ 画布。
    deck_lineage = lineage_of(prs)
    tpl_lineage = lineage_of(tpl) if tpl is not None else None

    # 内置默认模板的血缘：用来判断"目标模板本身是否与默认模板无法区分"。
    # 若无法区分，就**不能**声称核验通过 —— 那正是题面说的
    # "Do not fabricate missing software state"。
    default_lineage = None
    try:
        default_lineage = lineage_of(Presentation())
    except Exception:
        pass

    def _keys(lin):
        return set(_lineage_key(m) for m in (lin or {}).get("masters", []))

    def _semantic_keys(lin):
        return set(m.get("theme_semantic") for m in (lin or {}).get("masters", [])
                   if m.get("theme_semantic"))

    def _any_match(deck_lin, tpl_lin):
        """模板的任一个母版血缘被产物的任一个母版覆盖 —— 用包含规则，不用全等。"""
        for tm in (tpl_lin or {}).get("masters", []):
            for dm in (deck_lin or {}).get("masters", []):
                if lineage_matches(dm, tm):
                    return True
        return False

    deck_keys = _keys(deck_lineage)
    tpl_keys = _keys(tpl_lineage)
    default_keys = _keys(default_lineage)

    lineage_match = None
    lineage_state = None            # verified | not_verified | insufficient_evidence | not_checked
    lineage_reason = None
    if tpl is not None:
        # 「无法区分」必须看**整体**：模板与内置默认既不互相覆盖又主题相同，
        # 才算证据不足。只看主题会把"默认模板 + 母版加装饰"误判。
        tpl_indistinguishable = templates_indistinguishable(tpl_lineage, default_lineage)
        if tpl_indistinguishable:
            lineage_state = "insufficient_evidence"
            lineage_reason = ("目标模板的母版形状集合被 python-pptx 内置默认模板**覆盖**"
                              "（模板 ⊆ 默认，例如模板作者删掉了用不到的页脚/日期占位符），"
                              "所以「产物真的套了这份模板」与「产物只是用了内置版式」"
                              "**两种解释与现有证据同样相容** —— 本脚本不据此声称继承成立。"
                              "这**不代表产物没套模板**，只代表证据不足以区分。")
            lineage_match = None
        else:
            lineage_match = _any_match(deck_lineage, tpl_lineage)
            if lineage_match:
                lineage_state = "verified"
                lineage_reason = ("产物的至少一个母版与目标模板同一血缘："
                                  "主题语义哈希相等（配色+字体，**另存不变**）"
                                  "且模板母版形状被产物覆盖（**允许产物多 logo 等额外元素**）")
            else:
                lineage_state = "not_verified"
                lineage_reason = ("产物的母版血缘与目标模板**没有任何一个**匹配 "
                                  "—— 没有任何证据表明内容落在这份模板的母版体系上")
        inherited_ok = (lineage_state == "verified")
    else:
        lineage_state = "not_checked"
        lineage_reason = "未提供目标模板"

    deck_master_fps = []
    masters_from_template = []
    for i, m in enumerate(prs.slide_masters):
        fp = master_fingerprint(m)
        deck_master_fps.append(fp)
        masters_from_template.append(fp in tpl_master_fps if tpl is not None else None)
    master_from_template = (any(masters_from_template) if tpl is not None else None)

    for idx, slide in enumerate(prs.slides):
        no = idx + 1
        lay_name, li, mi = layout_index(prs, slide)
        layouts_used.append(lay_name)
        phs = []
        for ph in slide.placeholders:
            t = ""
            try:
                t = (ph.text_frame.text or "").strip()
            except Exception:
                t = ""
            phs.append({
                "idx": ph.placeholder_format.idx,
                "type": str(ph.placeholder_format.type),
                "name": ph.name,
                "has_text": bool(t),
                "text_head": t[:60],
            })
        # 母版元素是否随页出现：母版形状名与页面形状名的交集（非占位符）
        page_names = {s.name for s in slide.shapes}
        master_names = set(masters[mi]["master_shapes"]) if (mi is not None and mi < len(masters)) else set()
        # 模板核对：这一页用的版式在目标模板里存在吗
        # 三层分开报，**各自表态、不合并成一个结论**，由调用方按严重度排序使用：
        #   ① 名字在模板里         （弱证据：会撞名）
        #   ② 版式几何与模板一致   （中等：适合"几何被改动"这类判据）
        #   ③ 母版来自目标模板     （强证据：文件级的血缘）
        # 成分真实、判据透明，比一个自我矛盾的布尔值有用得多。
        in_template = None
        fingerprint_match = None
        if tpl is not None:
            in_template = lay_name in tpl_layouts
            cur_lay = slide.slide_layout
            if in_template and cur_lay is not None:
                fingerprint_match = layout_fingerprint(cur_lay) in tpl_layout_fps.get(lay_name, set())
        slides.append({
            "slide": no,
            "layout": lay_name,
            "layout_index": li,
            "master_index": mi,
            "in_layouts_of_master": mi is not None,
            "layout_exists_in_template": in_template,
            "layout_fingerprint_matches_template": fingerprint_match,
            "placeholders": phs,
            "placeholder_count": len(phs),
            "filled_placeholders": sum(1 for p in phs if p["has_text"]),
            "master_shape_names_seen_on_slide": sorted(master_names & page_names),
        })

    # 导出件一致性（有 PDF 时逐页页数比对）
    res = {
        "status": "ok",
        "deck": os.path.basename(args.pptx),
        "template": os.path.basename(args.template) if args.template else None,
        "slide_count": len(prs.slides),
        "master_count": len(masters),
        "masters": masters,
        "slides": slides,
        "template_inheritance": {
            "template_supplied": bool(tpl),
            "template_checked": bool(tpl),
            "layouts_available_in_template": sorted(tpl_layouts) if tpl else [],
            # ★ 结论字段。旧的 `every_slide_layout_exists_in_template` 名不符实
            #   （它说的是母版血缘，不是"版式存在"），改名并保留旧名做兼容，
            #   旧名一律镜像新结论，不再有自己的独立语义。
            "template_lineage_verified": (lineage_match if tpl else None),
            "lineage_state": lineage_state,
            "lineage_reason": lineage_reason,
            "conclusion_basis": ("结论取自 `lineage_state`："
                                 "verified=产物母版血缘与目标模板一致；"
                                 "not_verified=无任何血缘匹配；"
                                 "insufficient_evidence=目标模板本身与内置默认模板无法区分，"
                                 "**不据此声称套用**；not_checked=未提供模板。"),
            "every_slide_layout_exists_in_template": inherited_ok if tpl else None,
            "inheritance_basis": ("结论判据是 **lineage**，且**匹配规则是「模板 ⊆ 产物」"
                                  "而非全等**：主题**语义**哈希相等（配色 + 字体；"
                                  "**重新序列化不变**，所以另存过的真套用不会被误判）"
                                  "+ 模板母版形状被产物覆盖（**允许产物多 logo 等额外元素**）。"
                                  "不含形状名是刻意的（名字会被合法改动）；"
                                  "不用版式名是刻意的（内置模板也有同名版式）；"
                                  "画布尺寸**不进判定键**，只记录并由 check_deck 的 "
                                  "canvas warning 覆盖。"),
            "layout_check_method": ("三层分开报，各自表态，不合并成一个布尔值："
                                    "① 版式名在模板里（弱证据，会撞名）；"
                                    "② 版式几何与模板一致（用于'几何被擅自改动'这类判据）；"
                                    "③ 母版血缘（强证据）。**只有 ③ 进结论。**"),
            "lineage": {
                "deck_master_keys": sorted(deck_keys),
                "template_master_keys": sorted(tpl_keys),
                "default_template_master_keys": sorted(default_keys),
                "deck_theme_semantic": sorted(_semantic_keys(deck_lineage)),
                "template_theme_semantic": sorted(_semantic_keys(tpl_lineage)),
                "deck_theme_bytes": sorted(
                    m.get("theme_bytes") for m in deck_lineage["masters"] if m.get("theme_bytes")),
                "template_theme_bytes": sorted(
                    m.get("theme_bytes") for m in (tpl_lineage or {}).get("masters", [])
                    if m.get("theme_bytes")),
                "bytes_note": ("`theme_bytes` 只作事实记录**不进判定**："
                               "另存会重新序列化主题，字节随之改变（实测误伤过）。"),
                "tpl_subset_of_default": (
                    all(any(lineage_matches(dm, tm)
                            for dm in (default_lineage or {}).get("masters", []))
                        for tm in (tpl_lineage or {}).get("masters", []))
                    if (tpl and tpl_lineage) else None),
                "tpl_default_indistinguishable_rule": (
                    "判据是 `tpl ⊆ default`（单向包含）。模板比默认**少**元素时"
                    "两者无法区分 → `insufficient_evidence`。"
                    "（本判据曾写成「互相覆盖」，导致「少一个元素」的模板"
                    "漏判成 verified，已修正。）"),
                "template_indistinguishable_from_default": (
                    templates_indistinguishable(tpl_lineage, default_lineage)
                    if tpl else None),
                "sldSz_deck": deck_lineage["sldSz"],
                "sldSz_template": (tpl_lineage or {}).get("sldSz"),
                "sldSz_matches": ((deck_lineage["sldSz"] == (tpl_lineage or {}).get("sldSz"))
                                  if tpl else None),
                "sldSz_in_decision_key": False,
            },
            # 弱指纹只作事实记录，不参与结论（盲验实测它两个方向都会错）
            "master_from_template_weak": master_from_template,
            "masters_found_in_template_weak": (sum(1 for x in masters_from_template if x)
                                               if tpl is not None else None),
            "weak_fingerprint_warning": ("下面的 weak 字段是（形状名,类型）集合比对，"
                                         "**不作为结论依据**：无装饰模板上它会恒真，"
                                         "装饰改名后它会恒假。"),
            "slides_without_placeholder": [
                s["slide"] for s in slides if s["placeholder_count"] == 0],
            "slides_with_unfilled_placeholder": [
                s["slide"] for s in slides
                if s["placeholder_count"] > 0 and s["filled_placeholders"] == 0],
            "slides_with_layout_name_but_different_fingerprint": [
                s["slide"] for s in slides
                if s.get("layout_exists_in_template") and
                s.get("layout_fingerprint_matches_template") is False],
            "note": (lineage_reason if tpl else
                     "**未提供模板，继承关系未核验** —— 不得据此声称模板已套用"),
        },
        "notes": ("本报告只陈述从文件里真实读到的结构（版式名、母版索引、占位符 idx/type/填充状态、"
                  "主题哈希与主题字体色）。它不评价排版好不好看，也不代替渲染件目视核对。"),
        "degraded": _deps.degraded(),
    }

    # ★ status 必须反映结论，否则"一键自检"的继承阶段永远是绿的（盲验实测的轻微项）。
    ti = res["template_inheritance"]
    if ti.get("lineage_state") == "not_verified":
        res["status"] = "fail"
    elif ti.get("lineage_state") == "insufficient_evidence":
        res["status"] = "warn"
    elif ti.get("lineage_state") == "not_checked":
        res["status"] = "partial"

    # ★ 先落 JSON，再打印。
    #   旧顺序是 print 在前 —— 于是在 GBK 控制台（chcp 936、未设 PYTHONIOENCODING）
    #   上，print 里的 `⊆` 触发 UnicodeEncodeError、rc=1，而 **--json 文件根本没写盘**，
    #   下游 make_result --inherit 拿不到证据。崩掉的还偏偏是
    #   `not_verified` / `insufficient_evidence` 这些"本该如实报告"的路径 ——
    #   等于让诚实结论消失。顺序反了，代价就是整个证据链断掉。
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)

    line = json.dumps({k: res[k] for k in
                       ("status", "slide_count", "master_count",
                        "template_inheritance")}, ensure_ascii=False)
    try:
        print(line)
    except UnicodeEncodeError:
        # 控制台编码装不下这些字符（实测 GBK 装不下 ⊆ / ⚠️）：退化成可打印形式，
        # **不许因此中断**。JSON 文件已经落盘，内容是完整的。
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(line.encode(enc, "backslashreplace").decode(enc, "replace"))
    # fail → 非零退出，让自检把它当门；warn（证据不足）不算失败但也不安静
    return 2 if res["status"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
