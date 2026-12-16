#!/usr/bin/env python3
"""export_artwork.py —— 规范导出的**入口脚本**。

调用约定（题面写死）：

    export_artwork.py <要求.json> <作图脚本.py> <输出目录>

做的事（顺序固定，每一步都留痕）：

1. 读要求 JSON → `export_kit.normalize_requirements()` 归一（不认识的要求键原样列出，不静默丢）。
2. 导入平台给的作图脚本，调用 `make_figure()` 拿 matplotlib `Figure`（也兼容
   `build_figure()` / `create_figure()` / 模块级 `fig`）。
3. 按需施加：物理尺寸、字体族、最小线宽（**只往上抬，不往下压**）、字体嵌入 rcParams、PDF 元数据；
   每次施加都写进 `export_actions`。
4. 导出目标格式（TIFF / PDF / EPS），文件名严格按 `file_name`。
   TIFF 的颜色空间转换（RGB/GRAY/CMYK/二值）与压缩用 PIL 在**原生像素**上做 ——
   先按要求的 dpi 渲染出原生像素，再转换，绝不"先低分辨率再插值放大"。
5. **重新打开产物文件实测**（`measure_artifact.measure`）→ 逐条判定（`preflight.build_preflight`）
   → 写 `preflight.json`；再组装 `result.json` 与 `report.md`。

退出码：
    0 = 导出成功，且 preflight.all_pass 为真（每条要求都有实测证据并达标）
    1 = 导出成功，没有失败项，但有「判不了」的项（见 preflight.exceptions / uncertainties）
    2 = 连产物都没出来（输入/脚本/导出硬失败），仍然写了 preflight.json 说明原因
    3 = 产物出来了，但有检查项实测不达标（failed_checks 里点名）
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import measure_artifact as MA            # noqa: E402
import preflight as PF                   # noqa: E402
import result_assemble as RA             # noqa: E402
from export_kit import (                 # noqa: E402
    PIL_COMPRESSION, PIL_MODE, VERSION, dump_json, emit, load_json,
    normalize_requirements, sha256_file,
)

#: 全流程遥测：给平台侧判「Skill 是否真跑起来」用的客观信号（不含任何凭证）
TELEMETRY = {
    "files_measured": 0,
    "bytes_read": 0,
    "measurement_calls": 0,
    "export_calls": 0,
    "figures_built": 0,
}


# ---------------------------------------------------------------- 环境

def _setup_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    _capture_matplotlib_warnings()
    rc = matplotlib.rcParams
    # 字体**嵌入**：Type42（TrueType 子集，带 /FontFile2 或 sfnts 数据），而不是 Type3
    rc["pdf.fonttype"] = 42
    rc["ps.fonttype"] = 42
    rc["svg.fonttype"] = "none"
    # 保证导出的文字不被裁：留足内边距
    rc["savefig.facecolor"] = "white"
    import matplotlib as mpl
    return mpl


#: 后端自己发的警告（例如 ps 后端不支持透明）——抓下来写进报告，不靠 Agent 看 stderr
_BACKEND_WARNINGS: list = []
#: 绘图后端报的「Glyph ... missing from font(s)」缺字告警（导出侧证据，见 uncertainty）
_MISSING_GLYPH_WARNINGS: list = []


def _capture_matplotlib_warnings():
    import logging
    if getattr(_capture_matplotlib_warnings, "_done", False):
        return

    class _Collect(logging.Handler):
        def emit(self, record):
            try:
                _BACKEND_WARNINGS.append(record.getMessage())
            except Exception:
                pass

    for name in ("matplotlib.backends.backend_ps", "matplotlib.backends.backend_pdf",
                 "matplotlib.backends.backend_agg", "matplotlib"):
        lg = logging.getLogger(name)
        lg.addHandler(_Collect())
        lg.setLevel(logging.WARNING)
    _capture_matplotlib_warnings._done = True


def _collect_figure_text(fig):
    """把图对象上**真正会被画出来**的文字收集起来（绘图侧值，只用于和产物文字层做覆盖比对）。

    它绝不充当 `measured`：报告里所有实测值都来自重新打开产物文件。

    两道过滤，都是为了不把"根本不显示的字"算成"产物里丢了的字"：
      1. `get_visible()` 为假的文字（matplotlib 把超出范围的刻度标签设成不可见，
         但它们仍留在 `fig.findobj()` 里）；
      2. 紧致包围盒完全落在画布之外的文字（例如右端被裁掉的刻度标签）——
         它本来就不该出现在产物里。

    刻度标签（tick labels）另按 id 排除：它们由 axis 的 locator 自动生成，
    坐标轴范围一放大就会多出 `-0.5` / `4.5` 这种**轴外**的标签，而它们是否显示
    取决于 matplotlib 自己的排版，不该拿来做"产物丢了字"的证据。
    真正要防的是**成段文字**（轴标目、标题、图例、注释）被裁掉或丢失。
    """
    try:
        from matplotlib.text import Text
        from matplotlib.axis import Tick
        tick_label_ids = set()
        for tick in fig.findobj(match=lambda o: isinstance(o, Tick)):
            for attr in ("label1", "label2"):
                lb = getattr(tick, attr, None)
                if lb is not None:
                    tick_label_ids.add(id(lb))
        try:
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            fig_bbox = fig.bbox
        except Exception:
            renderer, fig_bbox = None, None
        texts = []
        for obj in fig.findobj(match=lambda o: isinstance(o, Text)):
            try:
                if id(obj) in tick_label_ids:
                    continue
                if not obj.get_visible():
                    continue
                t = obj.get_text()
            except Exception:
                continue
            if not isinstance(t, str) or not t.strip():
                continue
            if renderer is not None and fig_bbox is not None:
                try:
                    bb = obj.get_window_extent(renderer)
                    if (bb.x1 <= fig_bbox.x0 or bb.x0 >= fig_bbox.x1
                            or bb.y1 <= fig_bbox.y0 or bb.y0 >= fig_bbox.y1):
                        continue
                except Exception:
                    pass
            texts.append(t)
        chars = sorted({c for t in texts for c in t if c.strip()})
        return {"texts": texts[:200], "text_count": len(texts), "chars": chars,
                "excluded_tick_labels": len(tick_label_ids)}
    except Exception as e:  # pragma: no cover
        return {"error": f"{type(e).__name__}: {e}"}


def _capture_missing_glyph_warnings(fn):
    r"""在保存产物时**抓住绘图后端自己报的缺字告警**。

    后端（Agg/pdf/ps）在字符于目标字族里找不到字形时会发
    `Glyph <code> (\N{...}) missing from font(s) <family>` 警告，并把该字符画成
    豆腐块。这是一个"我看见了"的事实，但**不是对文件的实测** —— 所以它只进
    `export_warnings` 与预检的 `uncertainty`，不构成任何 pass/fail 判定。
    """
    import warnings as _warnings
    with _warnings.catch_warnings(record=True) as caught:
        _warnings.simplefilter("always")
        result = fn()
    hits = []
    for w in caught:
        msg = str(getattr(w, "message", "") or "")
        if "missing from font" in msg:
            hits.append(msg)
        elif "findfont" in msg or "Font family" in msg:
            _BACKEND_WARNINGS.append(msg)
    if hits:
        _MISSING_GLYPH_WARNINGS.extend(hits)
    return result


# ---------------------------------------------------------------- 作图脚本

def _load_figure_module(script_path):
    path = os.path.abspath(script_path)
    if not os.path.exists(path):
        raise FileNotFoundError(f"作图脚本不存在：{script_path}")
    mod_dir = os.path.dirname(path)
    if mod_dir not in sys.path:
        sys.path.insert(0, mod_dir)
    name = "artwork_figure_" + os.path.splitext(os.path.basename(path))[0].replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法构造模块规格：{path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _call_make_figure(mod):
    for fn_name in ("make_figure", "build_figure", "create_figure", "get_figure"):
        fn = getattr(mod, fn_name, None)
        if callable(fn):
            fig = fn()
            if fig is None:
                raise RuntimeError(f"{fn_name}() 返回了 None")
            return fig, fn_name
    for attr in ("fig", "figure", "FIG"):
        fig = getattr(mod, attr, None)
        if fig is not None and hasattr(fig, "savefig"):
            return fig, f"module.{attr}"
    raise RuntimeError("作图脚本里既没有 make_figure()，也没有模块级 fig 对象")


# ---------------------------------------------------------------- 施加要求

def _apply_requirements(fig, values, actions, warnings):
    import matplotlib

    # 字体族（必须在作图之后、保存之前作用到所有文本上）
    fam = values.get("font_family")
    if fam:
        from matplotlib import font_manager as fm
        known = {f.name for f in fm.fontManager.ttflist}
        if fam in known:
            matplotlib.rcParams["font.family"] = [fam]
            for t in fig.findobj(match=lambda o: hasattr(o, "set_fontfamily")):
                try:
                    t.set_fontfamily(fam)
                except Exception:
                    pass
            actions.append({"action": "set_font_family", "value": fam,
                            "note": "字族已安装并作用到全部文本对象"})
        else:
            warnings.append(f"要求字体 {fam!r} 在本机字体库里找不到，保持作图脚本原字体（未擅自替换）")
            actions.append({"action": "font_family_unavailable", "value": fam,
                            "note": "字体缺少；未替换成别的字体，报告里如实记为未施加"})

    # 物理尺寸
    if values.get("width_in") or values.get("height_in"):
        old = list(fig.get_size_inches())
        w = float(values.get("width_in") or old[0])
        h = float(values.get("height_in") or old[1])
        fig.set_size_inches(w, h, forward=True)
        actions.append({"action": "set_size_inches", "before": [round(v, 4) for v in old],
                        "after": [round(w, 4), round(h, 4)],
                        "note": "按要求的物理尺寸重设画布（会改变排版密度，属正常代价）"})
        # 尺寸变了可能要重排版，否则文字会被挤出去
        actions.extend(_relayout_if_needed(fig, w, h))

    # 透明度：要求**不透明**时，把图上 0<alpha<1 的艺术家抬到 1（与"最小线宽"同性质）
    #
    # 为什么要在导出侧施加，而不是只判不判：预检的 `transparency` 判的是**产物文件里
    # 到底有没有非不透明的绘图状态**（读 ExtGState 的 ca/CA）。一张图例框用默认
    # `framealpha=0.8` 的图稿，产物里就真的带着 /ca 0.8 —— 要求写"不要透明"却没施加，
    # 产物就不合格。所以这里据要求**施加**，再让预检去实测是否真做到了。
    # 只抬 (0,1)：alpha 恰为 0 的艺术家是"故意不画"，抬成 1 会把不该出现的东西画出来。
    t_op = values.get("transparency")
    if t_op is False:
        raised, seen = _enforce_opacity(fig)
        actions.append({"action": "enforce_opacity", "artists_seen": seen,
                        "artists_raised": raised,
                        "note": "要求不透明：把 0<alpha<1 的艺术家抬到 alpha=1；"
                                "alpha=0（故意不画）的不动"})

    # 最小线宽：只往上抬
    lw = values.get("min_linewidth_pt")
    if lw:
        lw = float(lw)
        changed, seen, before_min, markers = _enforce_linewidth(fig, lw)
        actions.append({"action": "enforce_min_linewidth", "min_linewidth_pt": lw,
                        "artists_seen": seen, "artists_raised": changed,
                        "marker_edges_raised": markers,
                        "min_before_pt": before_min,
                        "note": "只把低于要求的描边（含标记符号描边）抬到要求值，"
                                "不压低任何本来就够宽的线"})
        return {"min_linewidth_pt": lw, "artists_raised": changed,
                "marker_edges_raised": markers, "min_before_pt": before_min}
    return {"min_linewidth_pt": None}


def _enforce_opacity(fig):
    """把图上 0<alpha<1 的艺术家抬到 alpha=1；alpha 恰为 0 的不动。

    两条通道都要看，缺一条就会漏：
      1) 显式 alpha（`Artist.get_alpha()`，例如 `plot(alpha=0.3)`）；
      2) **颜色自带的 alpha 通道**（`facecolor=(1,1,1,0.8)`）——
         matplotlib 的图例框默认就是这种：`get_alpha()` 返回 None，
         透明度藏在 facecolor 的 RGBA 里。只看 get_alpha() 会把图例框漏掉，
         产物里就仍带着 /ca 0.8，`transparency` 判据照样红。

    只抬不压：本来就 alpha=1 的不动，alpha=0（故意不画）的不动。
    """
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage
    from matplotlib.patches import Patch
    from matplotlib.text import Text
    from matplotlib.lines import Line2D
    from matplotlib.legend import Legend
    from matplotlib.colors import to_rgba_array

    seen = raised = 0
    LO, HI = 1e-6, 1.0 - 1e-6

    def bump_colors(obj):
        """看 facecolor / edgecolor 的 alpha 通道，>0 且 <1 的抬到 1。"""
        nonlocal raised
        hit = False
        for getter, setter in (("get_facecolor", "set_facecolor"),
                               ("get_edgecolor", "set_edgecolor")):
            try:
                col = getattr(obj, getter)()
            except Exception:
                continue
            if col is None:
                continue
            try:
                arr = to_rgba_array(col)
            except Exception:
                continue
            if arr.size == 0 or arr.shape[1] < 4:
                continue
            if arr.shape[0] == 1:
                a = float(arr[0][3])
            else:
                nones = arr[:, 3]
                # 全是 0 或全是不透明 → 不动；有 0<alpha<1 才整组抬
                if not any(LO < float(v) < HI for v in nones):
                    continue
                a = None
            try:
                if a is None:
                    fixed = arr.copy()
                    for i in range(fixed.shape[0]):
                        if LO < float(fixed[i][3]) < HI:
                            fixed[i][3] = 1.0
                    getattr(obj, setter)(fixed)
                else:
                    if not (LO < a < HI):
                        continue
                    getattr(obj, setter)(tuple(arr[0][:3]) + (1.0,))
                hit = True
            except Exception:
                continue
        if hit:
            raised += 1

    def bump(obj):
        nonlocal seen, raised
        try:
            cur = obj.get_alpha()
        except Exception:
            cur = None
        if cur is None:
            seen += 1                      # 继承上一层；再去看颜色里的 alpha 通道
            bump_colors(obj)
            return
        try:
            f = float(cur)
        except (TypeError, ValueError):
            return
        seen += 1
        if LO < f < HI:
            try:
                obj.set_alpha(1.0)
                raised += 1
            except Exception:
                pass

    for obj in fig.findobj():
        if isinstance(obj, (Line2D, Patch, Collection, Text, AxesImage)):
            bump(obj)
    for leg in fig.findobj(match=lambda o: isinstance(o, Legend)):
        bump(leg)
        try:
            fr = leg.get_frame()
            bump(fr)
            fr.set_alpha(1.0)
        except Exception:
            pass
    return raised, seen


def _enforce_linewidth(fig, lw):
    from matplotlib.collections import Collection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    seen = raised = markers = 0
    mins = []

    def bump(obj):
        nonlocal seen, raised
        try:
            cur = obj.get_linewidth()
        except Exception:
            return
        if isinstance(cur, (list, tuple)) or hasattr(cur, "__len__"):
            try:
                arr = list(cur)
            except TypeError:
                return
            if not arr:
                return
            seen += 1
            mins.extend(float(v) for v in arr if v is not None)
            if any(float(v) < lw for v in arr if v is not None):
                try:
                    obj.set_linewidth([max(float(v), lw) for v in arr])
                    raised += 1
                except Exception:
                    pass
            return
        try:
            f = float(cur)
        except (TypeError, ValueError):
            return
        seen += 1
        mins.append(f)
        if f < lw:
            try:
                obj.set_linewidth(lw)
                raised += 1
            except Exception:
                pass

    for obj in fig.findobj():
        if isinstance(obj, (Line2D, Patch, Collection)):
            bump(obj)
        # 标记符号的描边是独立属性（markeredgewidth）：只抬到要求值，不压低
        if isinstance(obj, Line2D):
            try:
                mew = obj.get_markeredgewidth()
            except Exception:
                mew = None
            if mew is not None:
                try:
                    if float(mew) < lw:
                        obj.set_markeredgewidth(lw)
                        markers += 1
                        mins.append(float(mew))
                except (TypeError, ValueError):
                    pass
    return raised, seen, (round(min(mins), 4) if mins else None), markers


def _relayout_if_needed(fig, w, h):
    """尺寸改小后文字可能越界：先预测紧致包围盒，越界就试一次自动排版，并留痕。"""
    acts = []
    try:
        fig.canvas.draw()
        bb = fig.get_tightbbox(fig.canvas.get_renderer())
        bb_in = [bb.x0, bb.y0, bb.x1, bb.y1]
        over = {"left": round(max(0.0, -bb_in[0]), 3), "bottom": round(max(0.0, -bb_in[1]), 3),
                "right": round(max(0.0, bb_in[2] - w), 3), "top": round(max(0.0, bb_in[3] - h), 3)}
        worst = max(over.values())
        if worst > 0.02:
            acts.append({"action": "detect_overflow_before_save", "overflow_in": over,
                         "note": "保存前用紧致包围盒预测到内容越界，尝试自动排版"})
            try:
                fig.tight_layout(pad=0.4)
                acts.append({"action": "tight_layout", "note": "自动排版一次，缩小边距以容纳内容"})
            except Exception as e:
                acts.append({"action": "tight_layout_failed", "error": f"{type(e).__name__}: {e}"})
    except Exception as e:
        acts.append({"action": "overflow_prediction_skipped",
                     "note": f"{type(e).__name__}: {e}"})
    return acts


# ---------------------------------------------------------------- 导出

def _savefig(fig, fmt, out_path, values, actions, warnings):
    import matplotlib

    dpi = float(values.get("dpi") or 300)
    transparent = bool(values.get("transparency"))
    want_mode = values.get("color_mode")
    compression = values.get("compression")
    meta = {k.capitalize(): str(values[k]) for k in ("title", "author", "subject", "keywords")
            if values.get(k)}
    dpi_for_raster = dpi if fmt == "tiff" else dpi

    if fmt == "tiff":
        tmp = os.path.join(os.path.dirname(out_path) or ".",
                           "." + os.path.basename(out_path) + ".tmp.png")
        kwargs = {"dpi": dpi_for_raster}
        if transparent:
            kwargs["transparent"] = True
        _capture_missing_glyph_warnings(lambda: fig.savefig(tmp, **kwargs))
        raw_px = _png_size(tmp)
        actions.append({"action": "render_native", "format": "png(channel)",
                        "dpi": dpi, "px": raw_px,
                        "note": "按要求的 dpi 一次性渲染出原生像素；后续只做色彩空间转换与压缩，"
                                "不做重采样/插值放大"})
        pil_kwargs = {}
        if compression:
            name = PIL_COMPRESSION.get(compression)
            if name is None:
                warnings.append(f"压缩方式 {compression!r} 没有对应的 PIL 参数，改用 LZW")
                name = "tiff_lzw"
            pil_kwargs["compression"] = name
        from PIL import Image
        im = Image.open(tmp)
        mode = PIL_MODE.get(want_mode or "rgb", "RGB")
        if want_mode in (None, "rgb", "rgba") and transparent:
            target = "RGBA"
        else:
            target = mode
        if target in ("RGB", "CMYK", "L") and im.mode in ("RGBA", "LA", "PA"):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[-1])
            im = bg
            actions.append({"action": "flatten_alpha_on_white", "note":
                            "目标色彩模式不带 alpha：在**原生像素**上把半透明合成到白底（不是后处理放大）"})
        if im.mode != target:
            if target == "1":
                im = im.convert("L").point(lambda v: 255 if v > 127 else 0, "1")
            else:
                im = im.convert(target)
            actions.append({"action": "convert_color_mode", "from": im.mode, "to": target,
                            "note": "PIL 模式转换（无 ICC 变换，见 exceptions/uncertainty）"})
        try:
            im.save(out_path, dpi=(dpi, dpi), **pil_kwargs)
        except Exception as e:
            if pil_kwargs:
                warnings.append(f"以要求的压缩方式保存失败（{type(e).__name__}: {e}），"
                                f"退回未压缩 TIFF；压缩要求会因此被判失败")
                actions.append({"action": "compression_fallback",
                                "requested": compression, "error": f"{type(e).__name__}: {e}"})
                im.save(out_path, dpi=(dpi, dpi))
            else:
                raise
        try:
            os.remove(tmp)
        except OSError:
            pass
        return

    if fmt == "pdf":
        kw = {"dpi": dpi_for_raster}
        if transparent:
            kw["transparent"] = True
        if meta:
            kw["metadata"] = meta
            actions.append({"action": "set_pdf_metadata", "keys": sorted(meta)})
        _capture_missing_glyph_warnings(lambda: fig.savefig(out_path, **kw))
        actions.append({"action": "save_pdf", "fonttype": matplotlib.rcParams["pdf.fonttype"],
                        "note": "pdf.fonttype=42（嵌入 TrueType 子集，产物里有 /FontFile2）"})
        return

    if fmt == "eps":
        if transparent:
            warnings.append("EPS/PostScript 没有 alpha 通道：要求的透明背景在本格式做不到，"
                            "导出会把半透明艺术家画成不透明（matplotlib ps 后端行为）")
            warnings.append("导出器自己报的警告：" + "；".join(_BACKEND_WARNINGS)
                            if _BACKEND_WARNINGS else
                            "导出器未额外报警告（但 EPS 仍然没有 alpha 通道）")
            actions.append({"action": "transparency_unsupported",
                            "format": "eps", "requested": True,
                            "note": "如实记录：EPS 无法满足透明要求，预检里该条判失败"})
        kw = {"dpi": dpi_for_raster}
        if meta:
            kw["metadata"] = meta
        _capture_missing_glyph_warnings(lambda: fig.savefig(out_path, **kw))
        actions.append({"action": "save_eps", "fonttype": matplotlib.rcParams["ps.fonttype"],
                        "note": "ps.fonttype=42（PostScript 里带 /FontType 42 + sfnts 字体数据）"})
        return

    raise ValueError(f"不支持的格式：{fmt}")


def _png_size(path):
    from PIL import Image
    with Image.open(path) as im:
        return [int(im.size[0]), int(im.size[1])]


# ---------------------------------------------------------------- 硬失败

def _write_failure(out_dir, file_name, fmt, req, actions, inputs, environment,
                   reason, detail):
    """连产物都没有：仍然把 preflight.json / result.json / report.md 写全，原因不吞。"""
    pf = {
        "schema": "artwork-preflight/v1",
        "artifact": {"path": os.path.join(out_dir, file_name), "file_name": file_name,
                     "format": fmt, "declared_format": fmt,
                     "size_bytes": None, "sha256": None},
        "checks": [{
            "id": "artifact_exists", "group": "材料", "required": {"exists": True},
            "measured": {"exists": False, "reason": reason, "detail": detail},
            "pass": False, "status": "fail",
            "method": "导出流程失败后检查产物是否存在",
        }],
        "all_pass": False,
        "all_pass_strict": False,
        "all_pass_on_measurable": False,
        "counts": {"checks": 1, "judged": 1, "passed": 0, "failed": 1, "not_judged": 0,
                   "not_applicable": 0, "applied_unverified": 0, "not_verified": 0},
        "failed_checks": ["artifact_exists"],
        "not_judged_checks": [],
        "exceptions": [{"check": "artifact_exists", "why": detail, "reason": reason}],
        "uncertainties": [],
        "measurement_basis": {"artifact_sha256": None, "artifact_size_bytes": None,
                              "note": "没有产物可测"},
        "generated_by": VERSION,
    }
    dump_json(os.path.join(out_dir, "preflight.json"), pf)
    export_info = {"actions": actions, "inputs": inputs, "environment": environment,
                   "artifact_sha256": None,
                   "telemetry": dict(TELEMETRY)}
    res = RA.build_result(req, pf, export_info, os.path.join(out_dir, file_name))
    res["status"] = "blocked"
    res["failure"] = {"reason": reason, "detail": detail}
    dump_json(os.path.join(out_dir, "result.json"), res)
    RA.write_report_md(os.path.join(out_dir, "report.md"), req, pf, res)
    emit({"status": "blocked", "reason": reason, "detail": detail,
          "artifact": file_name, "all_pass": False, "rc": 2})
    return 2


# ---------------------------------------------------------------- 主流程

def run(req_path, fig_path, out_dir, judge_only=False):
    actions: list = []
    warnings: list = []
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    environment = {}

    # ---- 读要求 ----
    req_raw = {}
    req_error = None
    try:
        req_raw = load_json(req_path)
        if not isinstance(req_raw, dict):
            req_error = f"要求文件顶层不是对象（是 {type(req_raw).__name__}）"
            req_raw = {}
    except FileNotFoundError:
        req_error = f"要求文件不存在：{req_path}"
    except json.JSONDecodeError as e:
        req_error = f"要求文件不是合法 JSON：{e}"

    req = normalize_requirements(req_raw) if req_raw else {
        "values": {}, "source_keys": {}, "unmapped": [], "notes": [], "raw": {}}
    values = req["values"]

    fmt = values.get("format")
    file_name = values.get("file_name")
    if file_name:
        file_name = os.path.basename(str(file_name))   # 只取文件名，防目录穿越
    if not file_name:
        file_name = f"figure.{fmt or 'tiff'}"
        warnings.append(f"要求里没有 file_name，按约定用 {file_name}")
    if not fmt:
        fmt = (os.path.splitext(file_name)[1].lstrip(".") or "tiff").lower()
        warnings.append(f"要求里没有 format，按 file_name 扩展名判定为 {fmt}")
    out_path = os.path.join(out_dir, file_name)

    inputs = {
        "requirements_path": os.path.abspath(req_path),
        "figure_script_path": os.path.abspath(fig_path),
    }
    for k, p in list(inputs.items()):
        try:
            inputs[k + "_sha256"] = sha256_file(p)
        except OSError:
            inputs[k + "_sha256"] = None

    applied_lw = {"min_linewidth_pt": None}
    duplicates = _sibling_artifacts(out_dir, file_name)

    def fail_hard(reason, detail):
        return _write_failure(out_dir, file_name, fmt, req, actions, inputs,
                              environment, reason, detail)

    # 要求读不了 / 目标格式不支持 —— 这两种情况在测任何东西之前就停下来
    if req_error:
        return fail_hard("requirements_unreadable", req_error)
    if fmt not in ("tiff", "pdf", "eps"):
        return fail_hard("unsupported_format",
                         f"要求的目标格式是 {fmt!r}，本包只支持 TIFF / PDF / EPS。"
                         f"不支持的格式不会被悄悄换成别的。")

    # ---- 环境 ----
    try:
        mpl = _setup_matplotlib()
        import matplotlib as _m
        environment = {"python": sys.version.split()[0],
                       "matplotlib": _m.__version__,
                       "pillow": getattr(__import__("PIL"), "__version__", None),
                       "pdf_engine": MA._PDF_ENGINE,
                       "numpy": getattr(__import__("numpy"), "__version__", None)
                       if MA.np is not None else None,
                       "eps_interpreter": None,
                       "note": "EPS 没有可用的 PostScript 解释器（未装 Ghostscript），不做渲染判定"}
    except Exception as e:
        environment = {"matplotlib_error": f"{type(e).__name__}: {e}"}

    # ---- 复核模式：不动产物，只重新实测 ----
    if judge_only:
        actions.append({"action": "judge_only",
                        "note": "跳过作图与导出，直接对目录里已有的产物重新实测并重写预检"})
        if not os.path.exists(out_path):
            return fail_hard("artifact_missing_for_judge",
                             f"复核模式下目录里没有 {file_name}")
        m = MA.measure(out_path, fmt)
        TELEMETRY["measurement_calls"] += 1
        TELEMETRY["files_measured"] += 1
        TELEMETRY["bytes_read"] += m.get("size_bytes") or 0
        return _finish(req, m, fmt, file_name, out_path, out_dir, actions, warnings,
                       inputs, environment, applied_lw, duplicates)

    # ---- 作图 ----
    figure_text = None
    try:
        mod = _load_figure_module(fig_path)
    except Exception as e:
        return fail_hard("figure_script_import_failed",
                         f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1200:]}")
    try:
        fig, entry = _call_make_figure(mod)
        TELEMETRY["figures_built"] += 1
        actions.append({"action": "make_figure", "entry": entry,
                        "size_in": [round(float(v), 4) for v in fig.get_size_inches()]})
    except Exception as e:
        return fail_hard("make_figure_failed",
                         f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1200:]}")

    # ---- 施加要求 ----
    try:
        applied_lw = _apply_requirements(fig, values, actions, warnings) or applied_lw
    except Exception as e:
        warnings.append(f"施加要求时出错（继续导出并如实记录）：{type(e).__name__}: {e}")
        actions.append({"action": "apply_requirements_failed",
                        "error": f"{type(e).__name__}: {e}"})

    # 图稿文字要在**施加完要求之后**收集：尺寸/自动排版都改完了，这时"会不会被画出来"
    # 的判断才和真正导出的那一版一致。（绘图侧值，只用于覆盖比对，不充当实测。）
    try:
        figure_text = _collect_figure_text(fig)
    except Exception as e:  # pragma: no cover
        figure_text = {"error": f"{type(e).__name__}: {e}"}

    # ---- 导出 ----
    try:
        _savefig(fig, fmt, out_path, values, actions, warnings)
    except Exception as e:
        return fail_hard("export_failed",
                         f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1200:]}")
    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        return fail_hard("artifact_missing_after_save",
                         f"保存后文件不存在或为空：{out_path}")

    # ---- 实测 + 判定（唯一证据来源）----
    TELEMETRY["export_calls"] += 1
    m = MA.measure(out_path, fmt)
    TELEMETRY["measurement_calls"] += 1
    TELEMETRY["files_measured"] += 1
    TELEMETRY["bytes_read"] += m.get("size_bytes") or 0
    return _finish(req, m, fmt, file_name, out_path, out_dir, actions, warnings,
                   inputs, environment, applied_lw, duplicates,
                   figure_text=figure_text)


def _sibling_artifacts(out_dir, file_name):
    """目录里和期望文件同名但扩展名不同的文件（题面禁止换容器格式交付）：实测列出来。"""
    stem = os.path.splitext(os.path.basename(file_name))[0].lower()
    found = []
    try:
        for entry in sorted(os.listdir(out_dir)):
            p = os.path.join(out_dir, entry)
            if not os.path.isfile(p):
                continue
            if os.path.splitext(entry)[0].lower() == stem and not _same_name(entry, file_name):
                found.append({"file": entry, "size_bytes": os.path.getsize(p)})
    except OSError:
        pass
    return found


def _same_name(a, b):
    return a.lower() == os.path.basename(b).lower()


def _finish(req, m, fmt, file_name, out_path, out_dir, actions, warnings,
            inputs, environment, applied_lw, duplicates, figure_text=None):
    """统一收尾：实测事实 → 预检 → result.json → report.md → 退出码。"""
    export_info = {"actions": actions, "inputs": inputs, "environment": environment,
                   "artifact_sha256": m.get("sha256"),
                   "applied_linewidth": applied_lw,
                   "duplicate_artifacts": duplicates,
                   "backend_warnings": list(_BACKEND_WARNINGS),
                   "missing_glyph_warnings": list(_MISSING_GLYPH_WARNINGS),
                   # 图稿文字（绘图侧值）：只用于和产物文字层比覆盖，绝不充当 measured
                   "figure_text_chars": (figure_text or {}).get("chars"),
                   "telemetry": dict(TELEMETRY)}
    pf = PF.build_preflight(req, m, export_info)
    pf["export_warnings"] = warnings
    pf["generated_by"] = VERSION
    if req.get("notes"):
        pf["requirement_notes"] = req["notes"]
    if duplicates:
        pf["checks"].append({
            "id": "delivery_completeness", "group": "材料",
            "required": {"交付目录里只有按要求命名的目标文件（同名的其他扩展名=换容器格式）": True},
            "measured": {"expected_file": file_name,
                         "sibling_files_with_same_stem": duplicates},
            "pass": False, "status": "fail",
            "method": "列目录：找同名但扩展名不同的文件（题面禁止用别的格式冒充目标格式）",
            "note": "目录里存在同一主题名下的其他格式文件，交付不干净",
        })
        pf["failed_checks"] = sorted(set(pf.get("failed_checks") or []) | {"delivery_completeness"})
        counts = pf["counts"]
        counts["checks"] = len(pf["checks"])
        counts["judged"] = counts.get("judged", 0) + 1
        counts["failed"] = counts.get("failed", 0) + 1
        pf["all_pass"] = False
        pf["all_pass_on_measurable"] = False
        pf["all_pass_strict"] = False
        pf["exceptions"].append({"check": "delivery_completeness",
                                 "why": "目录里出现同名其他格式文件",
                                 "measured": {"siblings": duplicates}})
    dump_json(os.path.join(out_dir, "preflight.json"), pf)

    res = RA.build_result(req, pf, export_info, out_path)
    res["export_warnings"] = warnings
    dump_json(os.path.join(out_dir, "result.json"), res)
    RA.write_report_md(os.path.join(out_dir, "report.md"), req, pf, res)

    counts = pf["counts"]
    rc = 0 if pf["all_pass"] else (3 if counts["failed"] else 1)
    emit({"status": res["status"], "artifact": file_name, "format": fmt,
          "size_bytes": m.get("size_bytes"), "all_pass": pf["all_pass"],
          "checks": counts, "failed": pf["failed_checks"],
          "not_judged": [c["id"] for c in pf["not_judged_checks"]],
          "rc": rc})
    return rc


def main(argv):
    argv = list(argv)
    quiet = "--quiet" in argv
    judge_only = "--judge-only" in argv
    argv = [a for a in argv if a not in ("--quiet", "--judge-only")]
    if len(argv) != 3:
        sys.stderr.write("用法: export_artwork.py <要求.json> <作图脚本.py> <输出目录>"
                         " [--judge-only] [--quiet]\n"
                         "  --judge-only 不重新出图，只对目录里已有的产物重新实测并重写预检"
                         "（用于复核/自检注入）\n")
        return 2
    req_path, fig_path, out_dir = argv
    if not os.path.exists(req_path):
        # 不直接退出：让 run() 走同一条"硬失败"通道，把 preflight/result 写全
        sys.stderr.write(f"要求文件不存在：{req_path}（仍会写出说明性预检报告）\n")
    rc = run(req_path, fig_path, out_dir, judge_only=judge_only)
    if quiet:
        pass
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
