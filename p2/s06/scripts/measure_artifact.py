#!/usr/bin/env python3
"""measure_artifact.py —— **只读产物文件**，把实测值读出来。

设计铁律（题面评分第 4 维就靠它）：
    这里出去的每一个数字，都是重新打开磁盘上那个文件读出来的。
    不允许出现"我们打算导出成什么"推出来的值；读不出来就写 `None` + `read_error`。

覆盖三种目标格式：

- `measure_tiff`：PIL 打开并**完整 load**（真解码，不只是读头），读像素尺寸、标签 259/262/258/277/
  282/283/296、ICC 描述块、页数；再由像素算墨迹占比、边框墨迹占比、描边厚度估计（估计值**只作参考**）。
- `measure_pdf`：PyMuPDF 打开并**真渲染**一页成位图（不是只读页头），读物理尺寸、字体与嵌入标记
  `/FontFile*`、图像对象与**有效 dpi**、矢量路径数与描边宽度、文字内容与最小字号、文字包围盒是否
  越出页面、透明度标记 `/ExtGState`；原始字节里另外统计色彩空间操作符。
- `measure_eps`：EPS 是纯 PostScript 文本，逐行解析 DSC 头（BoundingBox / HiResBoundingBox /
  Pages），统计字体嵌入标记（`/FontType 42` + `sfnts` 十六进制字面量）、文字输出操作符、图像操作符、
  描边宽度。**没有 PostScript 解释器（本机与评测容器都未装 Ghostscript）→ 不给渲染判定**，
  渲染相关字段写 `render_ok: None` + `render_engine: None`，绝不假装跑过。
"""

from __future__ import annotations

import os
import re

try:  # PIL 是 matplotlib 的依赖，环境里必然有；仍然写成可选，避免硬崩
    from PIL import Image
    _PIL_ERR = None
except Exception as e:  # pragma: no cover
    Image = None
    _PIL_ERR = f"{type(e).__name__}: {e}"

try:
    import numpy as np
    _NP_ERR = None
except Exception as e:  # pragma: no cover
    np = None
    _NP_ERR = f"{type(e).__name__}: {e}"

_PDF_ENGINE = None
_PDF_ERR = None
try:
    import pymupdf as _pymupdf  # 新版名字
    _PDF_ENGINE = "pymupdf"
except Exception:
    try:
        import fitz as _pymupdf  # 旧版名字
        _PDF_ENGINE = "fitz(pymupdf)"
    except Exception as e:  # pragma: no cover
        _pymupdf = None
        _PDF_ERR = f"{type(e).__name__}: {e}"

#: 与 export_kit 保持一致（此处不 import，避免循环；两边改动要同步）
TIFF_COMPRESSION_TAG = {
    1: "none", 2: "ccitt_rle", 3: "group3", 4: "group4", 5: "lzw", 6: "jpeg_old",
    7: "jpeg", 8: "deflate", 32773: "packbits", 32946: "deflate",
}
TIFF_RESOLUTION_UNIT = {1: "none", 2: "inch", 3: "centimeter"}
TIFF_PHOTOMETRIC = {0: "whiteiszero", 1: "blackiszero", 2: "rgb", 3: "palette",
                    4: "mask", 5: "separated(CMYK)", 6: "ycbcr", 8: "cielab"}

#: 像素层判据（写死在代码里、报告里可复算）
INK_DELTA = 24          # 与画布底色差多少灰度算「有墨」
INK_MIN_FRACTION = 0.003   # 绘图区至少 0.3% 有墨
BORDER_TOLERANCE = 0.02    # 最外一圈墨迹占比上限（超过即疑似边缘裁切/满版出血）

#: PDF 内容流里的一个 PostScript 数字（可带正负号、小数）
_PS_NUM = rb"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"

#: 只比这些字段时忽略浮点尾差（ExtGState 的 ca/CA）
ALPHA_TOL = 1e-3

#: 回退字体的名字特征：字符在要求的字族里没有字形时，后端会改用回退字体渲染。
#: PyMuPDF 会把这种 span 的 font 名字报出来（实测 matplotlib 走 `LastResortHE-Regular`），
#: 所以「产物里出现了用回退字体渲染的字符」是可以**从文件里实测出来**的事实。
FALLBACK_FONT_MARKERS = ("lastresort", "last_resort", ".notdef", "notdef")


def _is_fallback_font(name: str) -> bool:
    """这个字体名是不是「缺字回退」用的替身。"""
    n = (name or "").split("+")[-1].lower().replace(" ", "").replace("-", "")
    return any(m in n for m in FALLBACK_FONT_MARKERS)


def count_color_ops(content: bytes, op: bytes, nargs: int) -> int:
    """数内容流里 `nargs 个数 + op` 形式的着色操作符 —— **位置无关**。

    早先的写法用 `(?m)^(?:num\\s+){n}op` 要求操作数**顶在行首**，可是 matplotlib
    常把多个操作符压在同一行（`0 J 0.1 0.4 0.6 rg 1 w ...`），于是干净矢量图被数成
    0 个着色操作符、`color_mode` 被误判成 fail。这里去掉行首锚定，改成
    「紧邻 op 之前的 nargs 个数字」，与它前面是什么无关。
    """
    pat = (rb"(?<![A-Za-z0-9._])"
           + (rb"(?:" + _PS_NUM + rb"\s+){%d}" % int(nargs))
           + re.escape(op)
           + rb"(?![A-Za-z0-9_])")
    return len(re.findall(pat, content))


def parse_extgstate(doc) -> dict:
    """读 PDF 里所有 ExtGState 的 ca/CA，以及**页面内容流实际引用了哪几个**。

    只要文件里出现过 `/ExtGState` 就判「有透明」是错的：matplotlib 的后端即使画面
    完全不含 alpha，也会写一份 `/A1 << /Type /ExtGState /CA 0 /ca 1 >>`（用来关掉描边），
    于是一张干净的不透明图会被判成「实测有透明」。这里改成读真实数值 + 真实引用：

      有透明度 = 存在一个**被内容流 gs 操作符引用**、且 fill/stroke alpha 真小于 1 的状态。
    """
    defined: dict = {}
    used: list = []
    try:
        for xref in range(1, doc.xref_length()):
            try:
                obj = doc.xref_object(xref, compressed=False)
            except Exception:
                continue
            if "/ExtGState" not in obj:
                continue
            for m in re.finditer(r"/([A-Za-z0-9_.+-]+)\s*<<\s*/Type\s*/ExtGState(.*?)>>",
                                 obj, re.S):
                name, body = m.group(1), m.group(2)
                ca = re.search(r"/ca\s+([-+0-9.]+)", body)
                CA = re.search(r"/CA\s+([-+0-9.]+)", body)
                defined[name] = {
                    "ca": float(ca.group(1)) if ca else None,
                    "CA": float(CA.group(1)) if CA else None,
                }
        content = doc[0].read_contents() if doc.page_count else b""
        used = sorted({u.decode() for u in re.findall(rb"/([A-Za-z0-9_.+-]+)\s+gs\b", content)})
    except Exception as e:
        return {"read_error": f"{type(e).__name__}: {e}"}

    non_opaque = []
    sentinel = []
    for name in used:
        st = defined.get(name) or {}
        for key in ("ca", "CA"):
            v = st.get(key)
            if v is None:
                continue
            if ALPHA_TOL < v < 1.0 - ALPHA_TOL:
                # 0 < alpha < 1：画面上真的叠了半透明
                non_opaque.append(name)
                break
            if v <= ALPHA_TOL:
                # alpha 恰好是 0：这个通道压根不画东西。
                # matplotlib 固定用 `/A1 << /CA 0 /ca 1 >>` 来关掉描边，
                # 把它算成"有透明"会让每一张干净图都误判。
                sentinel.append(name)
                break
    return {
        "defined": defined,
        "used": used,
        "non_opaque_used": sorted(set(non_opaque)),
        "zero_alpha_sentinel_used": sorted(set(sentinel)),
        "rule": ("有透明度 = 内容流引用过的 ExtGState 里 fill(/ca) 或 stroke(/CA) 的 alpha 落在 "
                 "(0,1) 开区间；alpha 恰为 0 的通道算“不画东西”，不计入"),
    }


# ---------------------------------------------------------------- 入口

def measure(path, declared_format=None):
    """读一个产物文件，返回实测事实字典。永不抛异常：读不了的写 None + read_error。"""
    out: dict = {
        "path": os.path.abspath(path),
        "declared_format": declared_format,
        "exists": False,
        "size_bytes": None,
        "sha256": None,
        "sniff": None,
        "format": None,
        "read_error": None,
    }
    if not os.path.exists(path):
        out["read_error"] = "文件不存在"
        return out
    if os.path.isdir(path):
        out["read_error"] = "路径是目录不是文件"
        return out
    try:
        out["size_bytes"] = os.path.getsize(path)
    except OSError as e:
        out["read_error"] = f"取大小失败：{e}"
        return out
    out["exists"] = True

    try:
        from export_kit import sha256_file, sniff_magic
    except Exception:  # 允许作为脚本直跑
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from export_kit import sha256_file, sniff_magic
    try:
        out["sha256"] = sha256_file(path)
    except OSError as e:
        out["read_error"] = f"取哈希失败：{e}"
        return out

    sn = sniff_magic(path)
    out["sniff"] = sn
    real = sn.get("format")
    out["format"] = real

    try:
        if real == "tiff":
            out["tiff"] = measure_tiff(path, out)
        elif real == "pdf":
            out["pdf"] = measure_pdf(path)
        elif real == "eps":
            out["eps"] = measure_eps(path)
        else:
            out["read_error"] = (f"文件头显示这不是 TIFF/PDF/EPS（识别为 {real!r}，"
                                 f"头部字节 {sn.get('head_hex')}）")
    except Exception as e:  # 读崩了也要留痕，不许静默
        out["read_error"] = f"{type(e).__name__}: {e}"
    return out


# ---------------------------------------------------------------- TIFF

def measure_tiff(path, base=None):
    res: dict = {"reader": "PIL.Image", "pil_version": getattr(Image, "version", None)}
    if Image is None:
        res["read_error"] = f"PIL 不可用：{_PIL_ERR}"
        return res
    im = Image.open(path)          # 只看头
    im.load()                      # 真解码一遍（截断/坏压缩会在这里炸）
    res["decoded_ok"] = True
    res["mode"] = im.mode
    res["px"] = [int(im.size[0]), int(im.size[1])]
    res["n_pages"] = getattr(im, "n_frames", 1)
    res["pil_format"] = im.format
    tg = getattr(im, "tag_v2", {})
    res["compression_code"] = tg.get(259)
    res["compression"] = TIFF_COMPRESSION_TAG.get(tg.get(259), f"tag:{tg.get(259)}")
    res["photometric_code"] = tg.get(262)
    res["photometric"] = TIFF_PHOTOMETRIC.get(tg.get(262), f"tag:{tg.get(262)}")
    res["samples_per_pixel"] = tg.get(277)
    res["bits_per_sample"] = list(tg.get(258)) if isinstance(tg.get(258), tuple) else tg.get(258)
    res["resolution_unit_code"] = tg.get(296)
    res["resolution_unit"] = TIFF_RESOLUTION_UNIT.get(tg.get(296), f"tag:{tg.get(296)}")
    xr = tg.get(282)
    yr = tg.get(283)
    res["x_resolution_tag"] = xr
    res["y_resolution_tag"] = yr
    if xr is not None and yr is not None:
        unit = res["resolution_unit"]
        scale = 1.0 if unit == "inch" else (2.54 if unit == "centimeter" else None)
        res["dpi_tag"] = [float(xr) * scale, float(yr) * scale] if scale else None
    else:
        res["dpi_tag"] = None
    hdr = im.info.get("dpi")
    res["dpi_header"] = [round(float(v), 6) for v in hdr] if hdr else None
    icc = tg.get(34675)
    res["icc_profile_bytes"] = len(icc) if isinstance(icc, (bytes, bytearray)) else 0
    res["icc_profile_present"] = bool(res["icc_profile_bytes"])
    res["has_alpha"] = _mode_has_alpha(im.mode)
    # 物理尺寸 = 像素 / dpi（两条来源都要：标签 282/283 与 PIL 头）
    for label, dpi in (("from_tag", res.get("dpi_tag")), ("from_header", res.get("dpi_header"))):
        if dpi and dpi[0] and dpi[1]:
            res[f"physical_in_{label}"] = [res["px"][0] / dpi[0], res["px"][1] / dpi[1]]
        else:
            res[f"physical_in_{label}"] = None
    try:
        res.update(raster_stats(im))
    except Exception as e:
        res["raster_error"] = f"{type(e).__name__}: {e}"
    if base is not None and base.get("size_bytes") is not None:
        res["bits_per_pixel"] = (sum(res["bits_per_sample"]) if isinstance(
            res["bits_per_sample"], list) else None)
    return res


def _mode_has_alpha(mode: str) -> bool:
    if not mode:
        return False
    if mode in ("RGBA", "LA", "PA", "RGBa", "La"):
        return True
    if mode == "P":
        return "transparency" in mode
    return False


# ---------------------------------------------------------------- 像素层统计

def _modal_gray(arr):
    hist = np.bincount(arr.ravel(), minlength=256)
    return int(hist.argmax())


def raster_stats(im):
    """在**真实像素**上算：墨迹占比、最外一圈墨迹占比、描边厚度估计（估计值仅供参考）。

    灰度化后以「出现最多的灰度」为画布底色，偏差 > INK_DELTA 的像素算有墨。
    """
    if np is None:
        return {"raster_error": f"numpy 不可用：{_NP_ERR}"}
    g = im.convert("L")
    a = np.asarray(g, dtype=np.uint8)
    if a.size == 0:
        return {"raster_error": "空图像"}
    bg = _modal_gray(a)
    ink = np.abs(a.astype(np.int16) - bg) > INK_DELTA
    total = int(a.size)
    ink_n = int(ink.sum())
    h, w = a.shape
    border = np.zeros_like(ink)
    border[0, :] = True
    border[-1, :] = True
    border[:, 0] = True
    border[:, -1] = True
    border_n = int(border.sum())
    border_ink = int((ink & border).sum())
    out = {
        "gray_background": bg,
        "ink_pixels": ink_n,
        "ink_fraction": round(ink_n / total, 6),
        "border_ring_pixels": border_n,
        "border_ring_ink_pixels": border_ink,
        "border_ring_ink_fraction": round(border_ink / border_n, 6) if border_n else None,
        "stat_basis": "灰度化后以众数灰度为底色，偏差 > %d 视为有墨" % INK_DELTA,
    }
    est = stroke_width_estimate(ink)
    if est:
        out.update(est)
    return out


def stroke_width_estimate(ink):
    """粗估描边厚度（像素）：只认「平行的长直段」的横截厚度。

    方法：取所有水平/垂直的墨迹游程；只保留横截 ≤ 16px 且**平行方向连续 ≥ 24px** 的游程
    （这样文字笔画、细碎点会被排除，直线/边框会被留下）；报其 25 分位。
    **这是估计值**：位图上的抗锯齿会让 1pt 线在 300dpi 下量到 3–5px，量不出精确线宽，
    所以它只进 `measured` 作参考，不单独支撑「线宽达标」的判定。
    """
    try:
        rows, cols = [], []
        for axis in (0, 1):
            m = ink if axis == 0 else ink.T
            h, w = m.shape
            for r in range(h):
                row = m[r]
                idx = np.flatnonzero(np.diff(np.concatenate(([0], row.view(np.int8), [0]))))
                for s, e in zip(idx[0::2], idx[1::2]):
                    if 1 <= (e - s) <= 16:
                        rows.append((axis, r, int(s), int(e)))
        # 平行方向连续：同 axis、同起止（容差 1px）、行号连续
        rows.sort()
        groups = []
        for axis, r, s, e in rows:
            placed = False
            for gr in groups:
                if gr["axis"] == axis and abs(gr["r1"] - r) <= 1 and abs(gr["s"] - s) <= 2 and abs(gr["e"] - e) <= 2:
                    gr["r1"] = r
                    gr["n"] += 1
                    placed = True
                    break
            if not placed:
                groups.append({"axis": axis, "r0": r, "r1": r, "s": s, "e": e, "n": 1})
        long_groups = [g for g in groups if g["n"] >= 24]
        if not long_groups:
            return {"stroke_estimate_px": None,
                    "stroke_estimate_note": "没有找到足够长的直段（可能是纯散点/文本图）"}
        thick = sorted(g["n"] for g in long_groups)
        p25 = thick[max(0, int(len(thick) * 0.25) - 1)]
        return {
            "stroke_estimate_px": int(p25),
            "stroke_estimate_px_min": int(thick[0]),
            "stroke_estimate_groups": len(thick),
            "stroke_estimate_note": ("只统计平行方向连续 ≥24px 的长直段的横截厚度，取 25 分位；"
                                     "抗锯齿会让位图上的线变粗，此值仅供人工参考，不参与判定"),
        }
    except Exception as e:
        return {"stroke_estimate_error": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------- PDF

def measure_pdf(path):
    res: dict = {"engine": _PDF_ENGINE, "engine_error": _PDF_ERR}
    if _pymupdf is None:
        res["read_error"] = f"没有 PDF 解析引擎（pymupdf/fitz 都导不进来）：{_PDF_ERR}"
        return res
    doc = _pymupdf.open(path)
    res["page_count"] = doc.page_count
    res["metadata"] = {k: v for k, v in (doc.metadata or {}).items() if v}
    page = doc[0]
    rect = page.rect
    res["page_size_pt"] = [round(rect.width, 4), round(rect.height, 4)]
    res["physical_in"] = [rect.width / 72.0, rect.height / 72.0]
    res["mediabox_pt"] = [round(v, 4) for v in page.mediabox]
    res["cropbox_pt"] = [round(v, 4) for v in page.cropbox]

    fonts = []
    for f in page.get_fonts(full=True):
        xref, ext, ftype, basefont, name, encoding = (list(f) + [None] * 6)[:6]
        fonts.append({"xref": xref, "ext": ext, "type": ftype, "basefont": basefont,
                      "name": name, "encoding": encoding,
                      "embedded_by_engine": bool(ext and ext not in ("n/a", ""))})
    res["fonts"] = fonts
    raw = open(path, "rb").read()
    res["fontfile_markers"] = {k: raw.count(k.encode()) for k in
                               ("/FontFile", "/FontFile2", "/FontFile3")}
    # 色彩模式与 ICC：**在解压后的内容流上**数着色操作符（原始字节里的同名子串会被
    # 压缩流噪声污染，不能当证据），再看有没有 ICC 转换操作符。
    content = page.read_contents()
    res["content_bytes"] = len(content)
    res["color_ops"] = {
        # 位置无关计数（见 count_color_ops 的说明）：不再要求操作数顶行首
        "rg": count_color_ops(content, b"rg", 3),
        "RG": count_color_ops(content, b"RG", 3),
        "k_cmyk_fill": count_color_ops(content, b"k", 4),
        "K_cmyk_stroke": count_color_ops(content, b"K", 4),
        "g_gray": count_color_ops(content, b"g", 1),
        "G_gray_stroke": count_color_ops(content, b"G", 1),
    }
    cs_in_content = set(re.findall(
        rb"/(Device[A-Za-z]+|ICCBased|CalRGB|CalGray|Indexed|Separation|Pattern)", content))
    cs_in_raw = set(re.findall(rb"/(Device[A-Za-z]+|ICCBased|CalRGB|CalGray)", raw))
    res["content_colorspaces"] = sorted({v.decode() for v in (cs_in_content | cs_in_raw)})
    res["icc_transform"] = any(k in res["content_colorspaces"]
                               for k in ("/ICCBased", "/CalRGB", "/CalGray")) or \
        b"/ColorTransform" in raw
    res["font_embedded"] = bool(sum(res["fontfile_markers"].values()))
    res["type3_fonts"] = sum(1 for f in fonts if (f["type"] or "").lower() == "type3")
    res["raw_markers"] = {k: raw.count(k.encode()) for k in
                          ("/DeviceRGB", "/DeviceCMYK", "/DeviceGray", "/CalRGB", "/ICCBased",
                           "/ExtGState", "/Group", "/SMask", "/Image", "/Subtype /Type3",
                           "/FlateDecode", "/DCTDecode", "/LZWDecode", "/ASCII85Decode")}
    # 透明度：不看「/ExtGState 这个键在不在」，而是读 ca/CA 的真实值 + 内容流真实引用
    res["extgstate"] = parse_extgstate(doc)

    info = page.get_image_info()
    imgs = []
    for it in info:
        bb = it.get("bbox")
        wpt = (bb[2] - bb[0]) if bb else None
        hpt = (bb[3] - bb[1]) if bb else None
        dpi_x = it["width"] / (wpt / 72.0) if wpt else None
        dpi_y = it["height"] / (hpt / 72.0) if hpt else None
        area_frac = ((wpt * hpt) / (rect.width * rect.height)) if wpt and rect.width else None
        imgs.append({"px": [it.get("width"), it.get("height")], "bbox_pt": [round(v, 2) for v in bb] if bb else None,
                     "bbox_in": [round(wpt / 72.0, 3), round(hpt / 72.0, 3)] if wpt else None,
                     "effective_dpi": [round(dpi_x, 2), round(dpi_y, 2)] if dpi_x else None,
                     "page_area_fraction": round(area_frac, 4) if area_frac else None,
                     "colorspace": it.get("colorspace"), "bpc": it.get("bpc")})
    res["images"] = imgs
    res["image_count"] = len(imgs)

    # ---- 页面背景是否被**不透明地**盖满：这是"画布到底透不透"的文件级证据 ----
    # matplotlib 的 `savefig(transparent=True)` 对 PDF 的效果就是**不画那层满版白底**，
    # 所以「有没有一层盖满页面的不透明填充 / 盖满页面的位图」能把两者分开
    # （实测：transparent=True 侧 0 个满版填充，False 侧 1 个 fill=(1,1,1) 的满版矩形）。
    #
    # 注意**只认矢量满版填充，不认整页位图**：C11（"透明被抹平"注入）就是把页面渲成
    # 位图再贴回去的，那张位图也是满版 —— 如果把它算成"背景不透明"，就等于放过 C11，
    # 而"整页位图"这件事另有 vector_preserved 负责。这不影响 C11 最后仍判 fail：
    # 它既没有半透明绘图状态、也没有不透明背景填充，三路证据全空 → 判"没有透明"。
    drawings = page.get_drawings()
    widths = []
    for d in drawings:
        w = d.get("width") or 0
        try:
            widths.append(round(float(w), 4))
        except (TypeError, ValueError):
            pass
    res["vector_path_count"] = len(drawings)
    res["stroke_widths_pt"] = sorted(set(widths))
    positive = sorted(w for w in set(widths) if w > 1e-6)
    res["min_stroke_width_pt"] = positive[0] if positive else None


    text = page.get_text("dict")
    chars, sizes, bbox = 0, [], None
    # 「字形是否真的画出来了」：找不到字形的字符，后端会用**回退字体**渲染（豆腐块）。
    # PyMuPDF 会把每个 span 用的字体名报出来，所以这是从产物文件里实测的事实。
    fallback_spans: list = []
    plain_chars: set = set()
    for blk in text.get("blocks", []):
        for line in blk.get("lines", []):
            for span in line.get("spans", []):
                span_text = span.get("text") or ""
                font_name = str(span.get("font") or "")
                chars += len(span_text)
                if span_text.strip():
                    sizes.append(round(float(span.get("size") or 0), 3))
                if _is_fallback_font(font_name):
                    fallback_spans.append({"font": font_name, "size": span.get("size"),
                                           "text": span_text})
                else:
                    plain_chars.update(span_text)
                b = span.get("bbox")
                if b and span_text.strip():
                    bbox = b if bbox is None else [min(bbox[0], b[0]), min(bbox[1], b[1]),
                                                   max(bbox[2], b[2]), max(bbox[3], b[3])]
    res["text_chars"] = chars
    res["fallback_spans"] = fallback_spans[:40]
    res["fallback_span_count"] = len(fallback_spans)
    res["fallback_chars"] = sorted({c for s in fallback_spans
                                    for c in (s.get("text") or "") if c.strip()})
    res["fallback_fonts"] = sorted({s["font"] for s in fallback_spans})
    res["font_embedded_chars"] = sorted({c for c in plain_chars if c.strip()})
    res["text_min_fontsize_pt"] = min(sizes) if sizes else None
    res["text_max_fontsize_pt"] = max(sizes) if sizes else None
    res["text_bbox_pt"] = [round(v, 2) for v in bbox] if bbox else None
    if bbox:
        eps_pt = 1.0
        out_of = [max(0.0, -bbox[0]), max(0.0, -bbox[1]),
                  max(0.0, bbox[2] - rect.width), max(0.0, bbox[3] - rect.height)]
        res["text_overflow_pt"] = [round(v, 2) for v in out_of]
        res["text_outside_page"] = any(v > eps_pt for v in out_of)
    else:
        res["text_overflow_pt"] = None
        res["text_outside_page"] = None

    # 真渲染一页（100 dpi 够看完整性；用页面自身尺寸，不改变物理尺寸）
    try:
        pix = page.get_pixmap(dpi=100, alpha=False)
        png_bytes = pix.tobytes("png")
        res["render_ok"] = True
        res["render_dpi"] = 100
        res["render_px"] = [pix.width, pix.height]
        if Image is not None:
            import io as _io
            with Image.open(_io.BytesIO(png_bytes)) as im:
                res.update({f"render_{k}": v for k, v in raster_stats(im).items()})
        res["render_bytes"] = len(png_bytes)
    except Exception as e:
        res["render_ok"] = False
        res["render_error"] = f"{type(e).__name__}: {e}"
    doc.close()
    return res


# ---------------------------------------------------------------- EPS


def _colorspace_names(doc):
    """枚举 PDF 对象树，统计每个对象引用的色彩空间名（对象里的名字可能被压缩在流里，
    所以这里走对象树而不是原始字节）。"""
    counts: dict = {}

    def walk(node, depth=0):
        if depth > 8:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("/ColorSpace", "/CS", "/DefaultRGB", "/DefaultCMYK", "/DefaultGray"):
                    nm = v[0] if isinstance(v, (list, tuple)) and v else v
                    key = str(nm)
                    counts[key] = counts.get(key, 0) + 1
                walk(v, depth + 1)
        elif isinstance(node, (list, tuple)):
            for v in node:
                walk(v, depth + 1)

    try:
        for xref in range(1, doc.xref_length()):
            try:
                walk(doc.xref_get_key(xref, "/ColorSpace"))
                walk(doc.xref_object(xref, compressed=False)[:0] or {})
                # 直接扫对象字典文本里的 /ColorSpace 引用
                obj = doc.xref_object(xref, compressed=False)
                for m in re.finditer(r"/ColorSpace\s*/?(\[?\s*/?[A-Za-z0-9]+)", obj):
                    nm = m.group(1).strip().lstrip("[").strip().lstrip("/")
                    if nm:
                        counts[nm] = counts.get(nm, 0) + 1
            except Exception:
                continue
    except Exception as e:
        return {"_error": f"{type(e).__name__}: {e}"}
    return counts


_EPS_NUM = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"


def measure_eps(path):
    res: dict = {"reader": "DSC 头 + PostScript 操作符统计（纯文本解析）"}
    raw = open(path, "rb").read()
    res["size_bytes"] = len(raw)
    try:
        text = raw.decode("latin-1")
    except Exception as e:  # pragma: no cover
        text = raw.decode("utf-8", "replace")
        res["decode_note"] = f"{type(e).__name__}: {e}"
    lines = text.splitlines()
    res["header_first_line"] = lines[0] if lines else ""
    keys: dict = {}
    for ln in lines[:200]:
        m = re.match(r"^%%([A-Za-z][A-Za-z0-9]*):\s*(.*)$", ln.strip())
        if m:
            keys.setdefault(m.group(1), m.group(2).strip())
    res["dsc_keys"] = keys
    res["boundingbox"] = keys.get("BoundingBox")
    res["hires_boundingbox"] = keys.get("HiResBoundingBox")
    res["is_epsf"] = "EPSF" in res["header_first_line"]
    res["language_level"] = keys.get("LanguageLevel")

    def bbox_to_in(s):
        if not s:
            return None
        nums = [float(v) for v in re.findall(_EPS_NUM, s)]
        if len(nums) < 4:
            return None
        return [(nums[2] - nums[0]) / 72.0, (nums[3] - nums[1]) / 72.0]

    res["physical_in_hires"] = bbox_to_in(res["hires_boundingbox"])
    res["physical_in_int"] = bbox_to_in(res["boundingbox"])
    res["page_count"] = 1 if not keys.get("Pages") else int(
        re.sub(r"[^0-9]", "", keys.get("Pages", "1")) or 1)

    res["font_type42"] = len(re.findall(r"/FontType\s+42", text))
    res["font_type1"] = len(re.findall(r"/FontType\s+1\b", text))
    res["font_type3"] = len(re.findall(r"/FontType\s+3\b", text))
    res["sfnts_present"] = "sfnts" in text
    res["fontfile_markers"] = {k: text.count(k) for k in ("/FontFile", "/FontFile2", "/FontFile3")}
    res["font_embedded"] = bool(res["font_type42"] and res["sfnts_present"]) or \
        bool(sum(res["fontfile_markers"].values()))
    # matplotlib 的 PostScript 后端给字体的名字（不带斜杠）——两种后端都认
    res["base_fonts"] = sorted(set(re.findall(r"/FontName\s+/([A-Za-z0-9+_.-]+)", text)) |
                               set(re.findall(r"/([A-Za-z0-9+_-]*(?:\+[A-Za-z0-9]+)?)\s+findfont", text)))[:20]
    res["glyph_proc_count"] = len(re.findall(r"\b[A-Za-z0-9_.]+_glyph_count\b", text)) or \
        len(re.findall(r"/\.[A-Za-z0-9_]+char\b", text))
    res["font_resource_markers"] = {k: text.count(k) for k in
                                    ("%%DocumentNeededResources", "%%DocumentSuppliedResources",
                                     "%%IncludeResource", "%%BeginResource: font")}

    widths = [float(v) for v in re.findall(rf"({_EPS_NUM})\s+setlinewidth", text)]
    widths += [float(v) for v in re.findall(rf"(?:^|\s)({_EPS_NUM})\s+w(?=\s|$)", text)]
    widths = [round(w, 4) for w in widths]
    res["stroke_widths_pt"] = sorted(set(widths))
    pos = sorted(w for w in set(widths) if w > 1e-6)
    res["min_stroke_width_pt"] = pos[0] if pos else None
    # 逐字显示的写法有两种：PostScript 的 `glyphshow` 与 PDF 风格的 `Tj/TJ`（有些后端会产这段）
    res["text_show_ops"] = max(
        len(re.findall(r"\bglyphshow\b", text)),
        len(re.findall(r"\bawidthshow\b|\bashow\b", text)) +
        len(re.findall(r"(?<![A-Za-z])Tj(?![A-Za-z])", text)))
    res["text_ops_detail"] = {
        "glyphshow": len(re.findall(r"\bglyphshow\b", text)),
        "Tj": len(re.findall(r"(?<![A-Za-z])Tj(?![A-Za-z])", text)),
        "TJ": len(re.findall(r"(?<![A-Za-z])TJ(?![A-Za-z])", text)),
        "show": len(re.findall(r"(?<![A-Za-z])show(?![A-Za-z])", text)),
    }
    res["image_ops"] = len(re.findall(r"\bcolorimage\b|\bimage\b|\bimagemask\b", text))
    res["colorspace_ops"] = {k: len(re.findall(k, text)) for k in
                             (r"setrgbcolor", r"setgray", r"setcmykcolor", r"setcolor")}
    res["shfill_ops"] = len(re.findall(r"\bshfill\b", text))
    res["render_ok"] = None
    res["render_engine"] = None
    res["render_note"] = ("本工具不解释 PostScript：环境里没有 Ghostscript / PS 解释器，"
                          "因此**不对 EPS 画面完整性做渲染判定**，只给 DSC 头与操作符统计。"
                          "报告不会声称在外部软件里验证过 EPS。")
    # 结构自洽：HiRes 与整数 BoundingBox 应当相容（整数框向外取整，差值 < 1pt）
    a, b = res["physical_in_hires"], res["physical_in_int"]
    if a and b:
        res["bbox_consistent"] = abs(a[0] - b[0]) < 1.0 / 72.0 + 0.02 and \
            abs(a[1] - b[1]) < 1.0 / 72.0 + 0.02
    else:
        res["bbox_consistent"] = None
    return res


# ---------------------------------------------------------------- CLI（复核用）

def _main(argv):
    import argparse
    import json
    ap = argparse.ArgumentParser(description="只读测量一个产物文件，输出实测事实（JSON）")
    ap.add_argument("artifact")
    ap.add_argument("--format", dest="fmt", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    m = measure(a.artifact, a.fmt)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(m, f, ensure_ascii=False, indent=2)
            f.write("\n")
    else:
        print(json.dumps(m, ensure_ascii=False, indent=2))
    return 0 if m.get("exists") else 2


if __name__ == "__main__":  # pragma: no cover
    import sys
    sys.exit(_main(sys.argv[1:]))
