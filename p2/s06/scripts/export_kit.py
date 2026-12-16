#!/usr/bin/env python3
"""export_kit.py —— 规范导出的公用底座（纯标准库 + PIL 可用时）。

本模块只做三件事，全部确定性：

1. **要求归一化** `normalize_requirements()`：平台给的要求 JSON 字段名不固定
   （`file_name` / `filename` / `output_file`；`dpi` / `resolution` / `ppi`；
   `width_in` / `width` / `physical_size.width` …）。这里把**认识的**键映射到
   内部规范名，把**不认识的**键原样列进 `unmapped`（绝不静默丢弃），
   并把「哪个原始键给出了哪个规范值」记进 `source_keys` —— 报告里每个数字
   都能指回它来自要求文件的哪个键。
2. **长度/单位/布尔解析**：`3.4in` / `86 mm` / `612pt` / `[3.4, 2.6]` / `3.4x2.6 in`
   统一解析成英寸；`true` / `"yes"` / `"required"` / `1` 统一解析成布尔。
3. **文件小工具**：`sha256_file` / `dump_json` / `load_json` / 规范的格式与压缩名表。

不做的事：不读产物（那是 `measure_artifact.py`）、不下判定（那是 `preflight.py`）、
不写报告（那是 `result_assemble.py`）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys

VERSION = "artwork-export-kit/1.0"

# ---------------------------------------------------------------- 规范名表

#: 规范格式名 -> 常见写法
FORMAT_ALIASES = {
    "tiff": {"tiff", "tif", "image/tiff", "tagimagefileformat"},
    "pdf": {"pdf", "application/pdf", "portabledocumentformat"},
    "eps": {"eps", "epsf", "epsi", "application/postscript", "encapsulatedpostscript",
            "postscript", "ps"},
}

#: PIL 的 TIFF 压缩参数名 -> 规范压缩名
PIL_COMPRESSION = {
    "none": "raw",
    "raw": "raw",
    "lzw": "tiff_lzw",
    "deflate": "tiff_adobe_deflate",
    "zip": "tiff_adobe_deflate",
    "zlib": "tiff_adobe_deflate",
    "adobe_deflate": "tiff_adobe_deflate",
    "jpeg": "jpeg",
    "jpg": "jpeg",
    "packbits": "packbits",
    "group4": "group4",
    "g4": "group4",
    "ccittg4": "group4",
    "group3": "group3",
    "g3": "group3",
}

#: TIFF 压缩标签值 -> 规范压缩名（读文件时用，来自 TIFF 规范 259 号标签）
TIFF_COMPRESSION_TAG = {
    1: "none",
    2: "ccitt_rle",
    3: "group3",
    4: "group4",
    5: "lzw",
    6: "jpeg_old",
    7: "jpeg",
    8: "deflate",
    32773: "packbits",
    32946: "deflate",
}

#: 规范色彩模式名 -> 常见写法
COLOR_ALIASES = {
    "rgb": {"rgb", "srgb", "truecolor", "24bit", "24-bit", "8bitrgb", "device rgb",
            "devicergb", "color", "colour"},
    "cmyk": {"cmyk", "device cmyk", "devicecmyk", "4color", "process"},
    "gray": {"gray", "grey", "grayscale", "greyscale", "l", "8bitgray", "device gray",
             "devicegray", "mono", "monochrome", "gray8", "gray8bit"},
    "rgba": {"rgba", "rgb+alpha", "rgbalpha", "withalpha"},
    "binary": {"binary", "bilevel", "bitonal", "1bit", "1-bit", "blackandwhite",
               "blackwhite", "bw"},
}

#: 规范色彩模式 -> PIL 模式（导出时用）
PIL_MODE = {"rgb": "RGB", "cmyk": "CMYK", "gray": "L", "rgba": "RGBA", "binary": "1"}

#: 规范色彩模式 -> 在产物里可接受的 PIL 模式集合（读文件时用）
MODE_ACCEPT = {
    "rgb": {"RGB", "P", "RGBX", "RGBa"},
    "cmyk": {"CMYK"},
    "gray": {"L", "I;16", "LA"},
    "rgba": {"RGBA", "LA", "PA"},
    "binary": {"1"},
}

UNITS_TO_IN = {
    "in": 1.0, "inch": 1.0, "inches": 1.0, '"': 1.0, "“": 1.0,
    "cm": 1.0 / 2.54, "mm": 1.0 / 25.4, "pt": 1.0 / 72.0, "px": None,
}

TRUE_WORDS = {"1", "true", "yes", "y", "required", "require", "must", "on",
              "embed", "embedded", "enable", "enabled", "支持", "要求", "是", "必须"}
FALSE_WORDS = {"0", "false", "no", "n", "none", "off", "notrequired", "optional",
               "forbid", "forbidden", "disable", "disabled", "否", "不要求", "可选"}


def _norm_key(key: str) -> str:
    """键名归一：小写、去掉非字母数字（**中日韩汉字保留**）。
    `physical_size_in` -> `physicalsizein`；`尺 寸` -> `尺寸`。"""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(key).lower())


# ---------------------------------------------------------------- 别名表
# 说明：每个规范名给一组「键名归一后」的候选写法。匹配顺序 = 声明顺序。
# 找不到的键不会报错，而是进 unmapped，由报告如实列出。

_ALIASES: dict[str, tuple[str, ...]] = {
    "file_name": ("filename", "file", "name", "outputfile", "outputfilename", "targetfile",
                  "targetfilename", "outputname", "artworkname", "figurename", "destination",
                  "输出文件名", "文件名", "文件名称", "输出名称", "图名"),
    "format": ("format", "fileformat", "outputformat", "targetformat", "fmt", "extension",
               "filetype", "formatname", "格式"),
    "width_in": ("widthin", "widthinch", "widthinches", "figwidth", "figurewidth", "width",
                 "physicalwidth", "pagewidth", "canvaswidth", "artworkwidth", "w", "宽度"),
    "height_in": ("heightin", "heightinch", "heightinches", "figheight", "figureheight",
                  "height", "physicalheight", "pageheight", "canvasheight", "artworkheight",
                  "h", "高度"),
    "width_mm": ("widthmm", "widthmillimeter", "widthmillimetre"),
    "height_mm": ("heightmm", "heightmillimeter", "heightmillimetre"),
    "width_cm": ("widthcm", "widthcentimeter", "widthcentimetre"),
    "height_cm": ("heightcm", "heightcentimeter", "heightcentimetre"),
    "width_pt": ("widthpt", "widthpoint", "widthpoints"),
    "height_pt": ("heightpt", "heightpoint", "heightpoints"),
    "dpi": ("dpi", "resolution", "resolutiondpi", "resolvedpi", "res", "ppi", "dpix",
            "minidpi", "mindpi", "imagedpi", "rasterdpi", "outputdpi", "targetdpi",
            "minimumdpi", "dpivalue", "resolutionvalue", "分辩率", "分辨率"),
    "color_mode": ("colormode", "colorspace", "colourspace", "colormodel", "colourmodel",
                   "mode", "imagingmode", "pixelformat", "color", "colour", "色彩模式",
                   "颜色模式", "色彩空间"),
    "compression": ("compression", "compress", "tiffcompression", "compressiontype",
                    "compressmethod", "encoding", "编码", "压缩", "压缩方式"),
    "font_embedded": ("fontembedding", "embedfonts", "embeddedfonts", "fontsembedded",
                      "fontembedded", "requirefontembedding", "embedfont", "fontembed",
                      "fonts", "fontembedrequested", "字体嵌入", "嵌入字体"),
    "font_family": ("fontfamily", "fontname", "typeface", "fontfile", "字体", "字族"),
    "transparency": ("transparency", "transparent", "alpha", "transparentbackground",
                     "allowtransparency", "requiresalpha", "requirestransparency",
                     "hasalpha", "transparencyrequired", "透明度", "透明", "透明背景",
                     "背景透明", "alpha通道"),
    "min_linewidth_pt": ("minlinewidth", "linewidth", "linewidthpt", "minlinewidthpt",
                         "minimumlinewidth", "strokewidth", "minstrokewidth",
                         "minimumstrokewidth", "lineweight", "线宽", "最小线宽"),
    "max_file_size_bytes": ("maxfilesize", "maxsize", "filesizelimit", "maxbytes",
                            "maximumfilesize", "sizelimit", "maxfilesizebytes",
                            "文件大小限制", "文件大小"),
    "max_file_size_kb": ("maxfilesizekb", "maxsizekb", "maxkbytes", "sizeinkb"),
    "max_file_size_mb": ("maxfilesizemb", "maxsizemb", "maxmbytes"),
    "vector": ("vector", "preservevector", "vectoroutput", "requirevector", "keepvector",
               "矢量"),
    "unit": ("unit", "units", "lengthunit", "measureunit", "单位"),
    "size": ("size", "figsize", "physicalsize", "canvassize", "pagesize", "artworksize",
             "dimensions", "尺寸", "版面尺寸"),
    "title": ("title", "doctitle", "标题"),
    "author": ("author", "authors", "creator", "作者"),
    "subject": ("subject", "描述"),
    "keywords": ("keywords", "关键词"),
    "output_contract": ("outputcontract", "contract", "outputspec", "deliverables",
                        "交付契约"),
    "case_id": ("caseid", "id", "casename", "taskid"),
    "linewidth_tolerance_pt": ("linewidthtolerance", "tolerance", "线宽容差"),
    "min_font_pt": ("minfontpt", "minfontsize", "minfontsizept", "minimumfontsize",
                    "fontsize", "minfontsz", "最小字号"),
}

_ALIAS_LOOKUP: dict[str, str] = {}
for _canon, _names in _ALIASES.items():
    for _n in _names:
        _ALIAS_LOOKUP.setdefault(_norm_key(_n), _canon)

#: 这些键是「容器」，本身不承载值，递归进它们的子键时带上父名再匹配一次
_CONTAINERS = ("requirements", "requirement", "spec", "config", "configuration", "settings",
               "export", "exports", "output", "outputs", "artwork", "figure", "fig",
               "image", "raster", "bitmap", "tiff", "tif", "pdf", "eps", "target",
               "page", "canvas", "physical", "resolution", "quality", "打印", "导出", "输出",
               "要求", "图像", "文件")


def _match_key(key: str) -> str | None:
    return _ALIAS_LOOKUP.get(_norm_key(key))


def _match_path(parent: str, key: str) -> str | None:
    """先按「父键+子键」匹配（`physical_size.width` -> physicalsizewidth），再按子键。"""
    if parent:
        hit = _ALIAS_LOOKUP.get(_norm_key(parent) + _norm_key(key))
        if hit:
            return hit
    return _match_key(key)


# ---------------------------------------------------------------- 值解析

_LEN_RE = re.compile(r"^\s*([+-]?[0-9]*\.?[0-9]+)\s*([a-zA-Z\u00b5\"“”]{0,12})\s*$")


def parse_length(value, default_unit: str = "in"):
    """把 `3.4` / `"3.4 in"` / `"86 mm"` / `"612pt"` 解析成 (英寸, 单位说明)。

    认不出来就返回 (None, 理由) —— 不猜。
    """
    if isinstance(value, bool):
        return None, "布尔不是长度"
    if isinstance(value, (int, float)):
        v = float(value)
    elif isinstance(value, str):
        m = _LEN_RE.match(value)
        if not m:
            return None, f"无法解析为长度：{value!r}"
        v = float(m.group(1))
        unit = m.group(2).strip().lower() or (default_unit or "in")
        return _apply_unit(v, unit, default_unit)
    else:
        return None, f"长度类型不支持：{type(value).__name__}"
    unit = (default_unit or "in").lower()
    return _apply_unit(v, unit, default_unit)


def _apply_unit(v: float, unit: str, default_unit: str):
    unit = (unit or default_unit or "in").lower().strip()
    if unit in ("", "u"):
        unit = (default_unit or "in").lower()
    if unit in ("px", "pixel", "pixels", "像素"):
        return None, "给了像素单位：像素尺寸不能当物理尺寸（需要 dpi 才能换算，本工具不替它换算）"
    factor = UNITS_TO_IN.get(unit)
    if factor is None:
        return None, f"未知长度单位：{unit!r}"
    return v * factor, unit


def parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        s = _norm_key(value)
        if s in TRUE_WORDS:
            return True
        if s in FALSE_WORDS:
            return False
        if s in ("embed", "embedded", "required", "must"):
            return True
    return None


def canonical_format(value) -> str | None:
    if value is None:
        return None
    s = _norm_key(value)
    for canon, names in FORMAT_ALIASES.items():
        if s in {_norm_key(n) for n in names} or s == canon:
            return canon
    if s in ("tif", "tiff"):
        return "tiff"
    return None


def canonical_color(value) -> str | None:
    if value is None:
        return None
    s = _norm_key(value)
    for canon, names in COLOR_ALIASES.items():
        if s in {_norm_key(n) for n in names}:
            return canon
    return None


def canonical_compression(value) -> str | None:
    if value is None:
        return None
    s = _norm_key(value)
    if s in PIL_COMPRESSION:
        return s if s != "raw" else "none"
    if s in ("tiff_lzw",):
        return "lzw"
    if s in ("tiff_adobe_deflate",):
        return "deflate"
    return None


def parse_size_string(s: str):
    """`3.4x2.6 in` / `86.36 mm × 66.04 mm` / `3.4 in x 2.6 in` -> (w_in, h_in, unit)"""
    if not isinstance(s, str):
        return None
    txt = s.strip().replace("×", "x").replace("乘", "x")
    parts = re.split(r"\s*(?:x|X|,|;)\s*", txt)
    if len(parts) != 2:
        return None
    out = []
    unit = None
    for p in parts:
        v, u = parse_length(p, "in")
        if v is None:
            return None
        out.append(v)
        unit = unit or u
    return out[0], out[1], unit


def parse_dpi(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        v, _ = parse_length(value, "in")
        if v is not None:
            return v
        m = re.search(r"[0-9]*\.?[0-9]+", value)
        return float(m.group(0)) if m else None
    if isinstance(value, (list, tuple)) and value:
        return parse_dpi(value[0])
    if isinstance(value, dict):
        for k in ("value", "dpi", "x", "horizontal"):
            if k in value:
                return parse_dpi(value[k])
    return None


def parse_pt(value, default=1.0):
    """把 `0.6` / `"0.6pt"` / `"0.01in"` / `"0.5 mm"` 解析成**磅(pt)**。

    注意与 `parse_length` 的区别：那个一律换算成英寸，这个换算成磅。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        v, unit = parse_length(value, "pt")
        if v is None:
            return None
        return v * 72.0
    if isinstance(value, dict):
        for k in ("value", "pt", "points", "linewidth", "width"):
            if k in value:
                return parse_pt(value[k])
    return None

def parse_size_bytes(value):
    """`2 MB` / `500KB` / `2048` -> 字节数（纯数字按字节）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        m = re.search(r"([0-9]*\.?[0-9]+)\s*([a-zA-Z]*)", value)
        if not m:
            return None
        n = float(m.group(1))
        u = m.group(2).lower()
        mult = {"": 1, "b": 1, "byte": 1, "bytes": 1, "kb": 1000, "k": 1024,
                "kib": 1024, "mb": 1000 ** 2, "m": 1024 ** 2, "mib": 1024 ** 2,
                "gb": 1000 ** 3}.get(u)
        if mult is None:
            return None
        return int(n * mult)
    return None


# ---------------------------------------------------------------- 归一化主函数

def _is_size_container(d: dict) -> bool:
    keys = {_norm_key(k) for k in d}
    if not keys:
        return False
    numish = {"width", "height", "w", "h", "widthin", "heightin", "widthmm", "heightmm",
              "widthcm", "heightcm", "widthpt", "heightpt"}
    other = {"unit", "units", "value", "size", "figsize"}
    return bool(keys & numish) and keys <= (numish | other)


def normalize_requirements(raw):
    """把要求 JSON 归一成规范字典 + 溯源信息。

    返回：
      {"values": {规范名: 值}, "source_keys": {规范名: [原始键路径]},
       "unmapped": [原始键路径], "notes": [说明], "raw": 原始对象}
    """
    values: dict = {}
    source_keys: dict = {}
    unmapped: list = []
    notes: list = []

    def put(canon, val, path, note=None):
        """记一个归一值。

        `val` 允许是非标量（列表/字典）——`output_contract` 这类键的取值本身就是
        「一串字段名」，早先只按标量处理会把它整串丢进 `unmapped`，
        下游的 result.json 字段镜像就拿不到字段名了。
        """
        if canon not in values:
            values[canon] = val
            source_keys[canon] = [path]
        else:
            source_keys.setdefault(canon, []).append(path)
        if note:
            notes.append(note)

    def put_list(canon, val, path):
        """把一个列表里的**字段名**收下来（嵌套的 dict 也认）。"""
        names: list = []
        for item in val:
            if isinstance(item, str) and item.strip():
                names.append(item.strip())
            elif isinstance(item, dict):
                for k in ("field", "name", "key", "id"):
                    if isinstance(item.get(k), str) and item[k].strip():
                        names.append(item[k].strip())
                        break
                else:
                    unmapped.append(f"{path}[{len(names)}]")
            else:
                unmapped.append(f"{path}[{len(names)}]")
        put(canon, names, path)

    def put_contract(v, path):
        """`output_contract` 的取值形态都收：字段名数组 / 字段->规格字典 / 逗号串。"""
        if isinstance(v, list):
            put_list("output_contract", v, path)
        elif isinstance(v, dict):
            # {"fields": [...]} / {"required": [...]} / {"figure": {...}, ...}
            for key in ("fields", "required", "field_names", "keys"):
                if isinstance(v.get(key), list):
                    put_list("output_contract", v[key], path + "." + key)
                    return
            put_list("output_contract", [k for k in v if not str(k).startswith("_")], path)
        elif isinstance(v, str):
            put("output_contract",
                [s.strip() for s in v.replace("、", ",").split(",") if s.strip()], path)
        else:
            unmapped.append(path)

    def walk(node, parent="", path="$"):
        if isinstance(node, dict):
            if _is_size_container(node):
                # 整个字典就是一处尺寸说明：width/height/unit（unit 先读，宽度才用得上单位）
                w = h = None
                unit = None
                for k, v in node.items():
                    if _norm_key(k) in ("unit", "units"):
                        unit = str(v)
                for k, v in node.items():
                    nk = _norm_key(k)
                    if nk in ("unit", "units", "value", "size", "figsize"):
                        continue
                    if nk in ("width", "w", "widthin", "heightin", "height", "h",
                              "widthmm", "heightmm", "widthcm", "heightcm",
                              "widthpt", "heightpt"):
                        du = {"widthmm": "mm", "heightmm": "mm", "widthcm": "cm",
                              "heightcm": "cm", "widthpt": "pt", "heightpt": "pt"}.get(
                                  nk, unit or "in")
                        val, _u = parse_length(v, du)
                        if nk.startswith("width") or nk == "w":
                            w = val
                        else:
                            h = val
                if w is not None:
                    put("width_in", w, path + ".width")
                if h is not None:
                    put("height_in", h, path + ".height")
                return
            for k, v in node.items():
                child = f"{path}.{k}"
                canon = _match_path(parent, k) if not isinstance(v, (dict, list)) else None
                nk = _norm_key(k)
                # `output_contract` 的取值天生是一串字段名（list / dict / 逗号串），
                # 不能当"容器"递归下去 —— 那样字段名会逐项落进 unmapped，
                # 下游 result.json 的字段镜像就拿不到名字了。
                if canon is None and _match_key(k) == "output_contract":
                    put_contract(v, child)
                    continue
                if canon is None and not isinstance(v, (dict, list)):
                    canon = _match_key(k)
                if canon is None and nk in _CONTAINERS and isinstance(v, (dict, list)):
                    walk(v, _norm_key(k), child)
                    continue
                if canon is None and isinstance(v, dict):
                    # 例如 font: {"family": ..., "embed": true} 或 dpi: {"value": 300}
                    if nk in ("font", "fonts", "fontsettings", "typeface"):
                        for kk, vv in v.items():
                            kkn = _norm_key(kk)
                            if kkn in ("family", "name", "face"):
                                put("font_family", vv, child + "." + kk)
                            elif kkn in ("embed", "embedded", "embedding", "required"):
                                put("font_embedded", parse_bool(vv), child + "." + kk)
                            else:
                                unmapped.append(child + "." + kk)
                        continue
                    if nk in ("dpi", "resolution", "ppi"):
                        d = parse_dpi(v)
                        if d:
                            put("dpi", d, child)
                        continue
                    if nk in ("size", "figsize", "physicalsize", "pagesize", "artworksize",
                              "dimensions") or _is_size_container(v):
                        walk(v, nk, child)
                        continue
                    walk(v, nk, child)
                    continue
                if canon is None and isinstance(v, list):
                    if nk in ("size", "figsize", "physicalsize", "pagesize", "artworksize",
                              "dimensions") and len(v) == 2:
                        put("size_pair", v, child)
                    elif nk in ("dpi", "resolution") and v:
                        put("dpi", parse_dpi(v), child)
                    else:
                        walk_list(v, child)
                    continue
                if canon is None:
                    unmapped.append(child)
                    continue
                apply_canon(canon, v, child)

        elif isinstance(node, list):
            walk_list(node, path)

    def walk_list(node, path):
        for i, item in enumerate(node):
            if isinstance(item, (dict, list)):
                walk(item, "", f"{path}[{i}]")
            else:
                unmapped.append(f"{path}[{i}]")

    def apply_canon(canon, v, child):
        if canon in ("width_in", "height_in", "width_mm", "height_mm", "width_cm",
                     "height_cm", "width_pt", "height_pt"):
            unit = {"width_mm": "mm", "height_mm": "mm", "width_cm": "cm",
                    "height_cm": "cm", "width_pt": "pt", "height_pt": "pt"}.get(canon, "in")
            val, why = parse_length(v, unit)
            if val is None:
                notes.append(f"{child} 无法解析为长度：{why}")
                unmapped.append(child)
            elif canon in ("width_in", "width_mm", "width_cm", "width_pt"):
                put("width_in", val, child)
            else:
                put("height_in", val, child)
        elif canon == "dpi":
            d = parse_dpi(v)
            if d is None:
                notes.append(f"{child} 无法解析为分辨率：{v!r}")
                unmapped.append(child)
            else:
                put("dpi", d, child)
        elif canon == "format":
            f = canonical_format(v)
            if f is None:
                notes.append(f"{child} 不是已知格式：{v!r}（已知：TIFF/PDF/EPS）")
                unmapped.append(child)
            else:
                put("format", f, child)
        elif canon == "color_mode":
            c = canonical_color(v)
            if c is None:
                notes.append(f"{child} 不是已知色彩模式：{v!r}")
                unmapped.append(child)
            else:
                put("color_mode", c, child)
        elif canon == "compression":
            c = canonical_compression(v)
            if c is None:
                notes.append(f"{child} 不是已知压缩方式：{v!r}")
                unmapped.append(child)
            else:
                put("compression", c, child)
        elif canon == "font_embedded":
            b = parse_bool(v)
            if b is None:
                # 可能直接是字体名（"font": "DejaVu Sans"）
                put("font_family", str(v), child)
            else:
                put("font_embedded", b, child)
        elif canon == "font_family":
            put("font_family", str(v), child)
        elif canon == "transparency":
            b = parse_bool(v)
            if b is None:
                unmapped.append(child)
            else:
                put("transparency", b, child)
        elif canon == "min_linewidth_pt":
            val = parse_pt(v)
            if val is None:
                notes.append(f"{child} 无法解析为线宽：{v!r}")
                unmapped.append(child)
            else:
                put("min_linewidth_pt", val, child)
        elif canon == "linewidth_tolerance_pt":
            val = parse_pt(v)
            if val is not None:
                put("linewidth_tolerance_pt", val, child)
            else:
                unmapped.append(child)
        elif canon == "min_font_pt":
            val = parse_pt(v)
            if val is None:
                unmapped.append(child)
            else:
                put("min_font_pt", val, child)
        elif canon.startswith("max_file_size"):
            b = parse_size_bytes(v) if canon == "max_file_size_bytes" else None
            if canon == "max_file_size_kb" and b is None:
                n = parse_dpi(v)
                b = None if n is None else int(n * 1000)
            if canon == "max_file_size_mb" and b is None:
                n = parse_dpi(v)
                b = None if n is None else int(n * 1000 * 1000)
            if b is None:
                unmapped.append(child)
            else:
                put("max_file_size_bytes", b, child)
        elif canon in ("vector",):
            b = parse_bool(v)
            if b is None:
                unmapped.append(child)
            else:
                put("vector", b, child)
        elif canon == "unit":
            put("unit", str(v), child)
        elif canon == "size":
            if isinstance(v, str):
                parsed = parse_size_string(v)
                if parsed:
                    put("width_in", parsed[0], child)
                    put("height_in", parsed[1], child)
                    put("unit", parsed[2], child)
                else:
                    unmapped.append(child)
            elif isinstance(v, (list, tuple)) and len(v) == 2:
                put("size_pair", list(v), child)
            else:
                unmapped.append(child)
        elif canon == "output_contract":
            put_contract(v, child)
        elif canon in ("file_name", "title", "author", "subject", "keywords", "case_id"):
            put(canon, v, child)
        else:
            put(canon, v, child)

    walk(raw, "", "$")

    # size_pair + unit 展平
    if "size_pair" in values and ("width_in" not in values or "height_in" not in values):
        pair = values["size_pair"]
        unit = str(values.get("unit") or "in")
        w, _ = parse_length(pair[0], unit)
        h, _ = parse_length(pair[1], unit)
        if w is not None:
            put("width_in", w, source_keys["size_pair"][0])
        if h is not None:
            put("height_in", h, source_keys["size_pair"][0])

    # 有 size_pair 且 unit 是 mm/cm 时，pair 已经是该单位 → 上面按 unit 解析过，不用再动
    values.pop("size_pair", None)
    source_keys.pop("size_pair", None)

    # 从 file_name 推格式
    if "format" not in values and values.get("file_name"):
        ext = os.path.splitext(str(values["file_name"]))[1].lstrip(".").lower()
        f = canonical_format(ext)
        if f:
            values["format"] = f
            source_keys["format"] = [f"$.file_name(扩展名 .{ext})"]

    # 默认单位说明
    if "unit" in values and (source_keys.get("unit") or [None])[0] in (None, "$.unit"):
        pass

    # 去掉纯记账用的键
    values.pop("unit", None)
    source_keys.pop("unit", None)

    # unmapped 里去掉容器自身与已识别父路径
    clean_unmapped = sorted({u for u in unmapped if u})
    return {"values": values, "source_keys": source_keys,
            "unmapped": clean_unmapped, "notes": notes, "raw": raw}


# ---------------------------------------------------------------- 文件小工具

def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_bytes(data: bytes):
    return hashlib.sha256(data).hexdigest()


def dump_json(path, obj):
    """原子写：先整体序列化到字符串再落盘，绝不会留下半截 JSON。"""
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2, default=_json_default) + "\n"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)
    return path


def _json_default(o):
    """把 PIL 的 IFDRational、numpy 标量这类"看着像数字的值"降级成 Python 原生类型。"""
    for attr in ("as_integer_ratio",):
        if hasattr(o, attr):
            try:
                num, den = o.as_integer_ratio()
                return num / den
            except Exception:
                pass
    if hasattr(o, "item"):
        try:
            return o.item()
        except Exception:
            pass
    if hasattr(o, "tolist"):
        try:
            return o.tolist()
        except Exception:
            pass
    return f"<unserializable {type(o).__module__}.{type(o).__name__}>"


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def emit(obj, stdout=True):
    """给 Agent 看的一行 JSON；人读细节在产物文件里。"""
    if stdout:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        print(json.dumps(obj, ensure_ascii=False))


def sniff_magic(path):
    """按文件头判断真实格式 —— 不看扩展名。"""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError as e:
        return {"format": None, "head_hex": "", "error": str(e)}
    hx = head[:8].hex()
    fmt = None
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        fmt = "tiff"
    elif head[:5] == b"%PDF-":
        fmt = "pdf"
    elif head[:4] == b"%!PS" or head[:2] == b"%!":
        fmt = "eps"
    elif head[:8] == b"\x89PNG\r\n\x1a\n":
        fmt = "png"
    elif head[:3] == b"\xff\xd8\xff":
        fmt = "jpeg"
    elif head[:6] in (b"GIF87a", b"GIF89a"):
        fmt = "gif"
    elif head[:4] == b"PK\x03\x04":
        fmt = "zip"
    elif head[:5] == b"<?xml" or head[:4] == b"<svg":
        fmt = "svg"
    return {"format": fmt, "head_hex": hx, "head_text": head[:16].decode("latin-1")}
