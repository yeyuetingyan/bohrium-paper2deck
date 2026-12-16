#!/usr/bin/env python3
"""preflight.py —— 由**实测值**生成 / 复核 `preflight.json`。

两条铁律：

1. 每条检查都长成 `{"id", "required", "measured", "pass", ...}`，其中 `measured`
   一律来自 `measure_artifact.measure()`（重新打开磁盘文件读出来的）。
   有任何一项的 `measured` 是「打算导出成什么」推的，就是造假 —— 所以这个文件里
   没有一个值来自绘图参数；绘图侧的值只出现在 `applied`（另开字段，标注为「导出时施加」）。
2. **判不了就写判不了**。`pass` 四态（status）：
   - `pass` / `fail`：`measured` 里**有实测证据**，能判 → `pass` 为 `true`/`false`；
   - `not_applicable`：该要求对目标格式**不成立**（如位图谈字体嵌入、矢量格式谈 dpi）
     → `pass: null`，进 `exceptions`，**不阻塞** `all_pass`；
   - `applied_unverified`：导出时**确实施加了**该要求（有 `applied` 侧记录），但本格式
     无法从产物文件实测复核（典型：位图上的线宽）→ `pass: null`，进 `exceptions`，**不阻塞**；
   - `not_verified`：既没施加、也读不出证据（工具链不具备该能力）→ `pass: null`，
     进 `exceptions`，**阻塞** `all_pass`。

汇总字段：
   - `all_pass`：没有任何 `fail`、也没有任何 `not_verified`（可判定项全过 + 未验证项为零）；
   - `all_pass_strict`：连不适用/无法复核的项也没有（最严口径，供人一眼看清保留意见）；
   - `counts`：逐类计数。

另有 `verify_against_file()`：拿一份已有 preflight.json + 产物文件**重测一遍**，
逐条比 `measured`。数值对不上 = 那份报告没有来自这个文件（或文件被换过）。自检用它当负向注入的靶子。
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from export_kit import PIL_MODE, MODE_ACCEPT, canonical_format  # noqa: E402
import measure_artifact as MA  # noqa: E402

#: 物理尺寸容差（英寸）—— 1pt 的排版舍入 + 取整误差
SIZE_TOL_IN = 0.02
#: dpi 容差
DPI_TOL = 1.0
#: 线宽容差默认值（pt）
LW_TOL_PT = 0.05
#: 允许的文字出界（pt）—— 小于这个算字体度量误差
TEXT_OVERFLOW_TOL_PT = 1.5
#: 文件大小的判定单位
SIZE_TOL_BYTES = 0

GROUP_ORDER = ("材料", "格式", "物理", "分辨率", "色彩", "压缩", "字体", "透明度",
               "线宽", "矢量", "完整性", "诚实性")


def _c(check_id, group, required, measured, method, evidence=None,
       status=None, note=None, applied=None):
    """构造一条检查。status 为 None 时按 pass 推导。"""
    if status is None:
        if isinstance(measured, bool):
            status = "pass" if measured else "fail"
        else:
            status = "pass"
    item = {
        "id": check_id,
        "group": group,
        "required": required,
        "measured": measured,
        "pass": None if status != "pass" and status != "fail" else (status == "pass"),
        "status": status,
        "method": method,
    }
    if evidence is not None:
        item["evidence"] = evidence
    if note:
        item["note"] = note
    if applied is not None:
        item["applied"] = applied
    return item


def _num_ok(measured, required, tol):
    if measured is None or required is None:
        return None
    return abs(float(measured) - float(required)) <= tol


def checks_missing_measurement(checks):
    """防"恒 pass 空断言"：判定为 true/false 的条目必须带非空 measured。
    返回缺实测的检查 id 列表。"""
    return [c.get("id") for c in checks
            if c.get("pass") in (True, False) and not c.get("measured")]


# ---------------------------------------------------------------- 主函数

def build_preflight(req, m, export_info=None):
    """req = 归一化后的要求；m = measure_artifact.measure() 的实测事实。"""
    values = req.get("values", {})
    checks: list = []
    exceptions: list = []
    uncertainties: list = []
    fmt = values.get("format") or m.get("declared_format")
    export_info = export_info or {}

    # ---------- 材料层：文件在不在、是不是那个格式、读不读得开 ----------
    checks.append(_c(
        "artifact_exists", "材料", {"exists": True},
        {"exists": m.get("exists"), "size_bytes": m.get("size_bytes"), "path": m.get("path")},
        "os.path 检查磁盘上的产物文件",
        status="pass" if m.get("exists") and (m.get("size_bytes") or 0) > 0 else "fail",
        note=None if m.get("exists") else (m.get("read_error") or "产物不存在")))
    if not m.get("exists"):
        return _finalize(checks, exceptions, uncertainties, req, m, export_info)

    declared_file_name = values.get("file_name")
    checks.append(_c(
        "artifact_format_magic", "格式",
        {"format": fmt, "file_name": declared_file_name},
        {"magic_format": m.get("format"), "head_hex": (m.get("sniff") or {}).get("head_hex"),
         "head_text": (m.get("sniff") or {}).get("head_text"),
         "read_error": m.get("read_error")},
        "读文件头字节判断真实格式（不看扩展名）",
        status="pass" if (m.get("format") == fmt and fmt) else "fail",
        note=None if m.get("format") == fmt else
        f"文件头显示 {m.get('format')!r}，要求 {fmt!r}（{m.get('read_error') or ''}）".strip()))

    readable, readable_measured = _readable(fmt, m)
    checks.append(_c(
        "artifact_readable", "格式", {"可打开并完整解码": True}, readable_measured,
        "按格式真读一遍：TIFF 全量解码、PDF 引擎打开并渲染一页、EPS 解析 DSC 头",
        status=readable))

    # ---------- 物理尺寸 ----------
    phys = _physical_in(fmt, m)
    if ("width_in" in values) or ("height_in" in values):
        req_w = values.get("width_in")
        req_h = values.get("height_in")
        ok = None
        if phys:
            dw = _num_ok(phys[0], req_w, SIZE_TOL_IN) if req_w is not None else True
            dh = _num_ok(phys[1], req_h, SIZE_TOL_IN) if req_h is not None else True
            ok = bool(dw and dh)
        checks.append(_c(
            "physical_size_in", "物理", {"width_in": req_w, "height_in": req_h,
                                         "tolerance_in": SIZE_TOL_IN},
            {"physical_in": [round(v, 4) for v in phys] if phys else None,
             "source": _phys_source(fmt)},
            _phys_method(fmt),
            status=("pass" if ok else "fail") if ok is not None else "not_verified",
            note=None if ok else (
                "产物里读不出物理尺寸" if ok is None else "实测物理尺寸与要求不符")))
        if ok is None:
            exceptions.append({"check": "physical_size_in", "why": "产物里读不出可换算的物理尺寸",
                               "measured": {"physical_in": None}})

    # ---------- 分辨率 ----------
    if values.get("dpi"):
        checks.extend(_dpi_checks(fmt, m, float(values["dpi"]), exceptions, uncertainties))

    # ---------- 色彩模式 ----------
    if values.get("color_mode"):
        checks.append(_color_check(fmt, m, values["color_mode"], exceptions, uncertainties))

    # ---------- 压缩 ----------
    if values.get("compression"):
        checks.append(_compression_check(fmt, m, values["compression"], exceptions, uncertainties))

    # ---------- 字体嵌入 ----------
    if values.get("font_embedded") is not None:
        req_embed = values["font_embedded"]
        status, measured, note = _font_check(fmt, m, req_embed)
        if req_embed and status == "fail":
            exceptions.append({"check": "font_embedded", "why": note,
                               "measured": measured})
        checks.append(_c(
            "font_embedded", "字体", {"embed_fonts": req_embed}, measured,
            "PDF 统计 /FontFile* 与字体表；EPS 统计 /FontType 42 + sfnts 十六进制字体数据；"
            "TIFF 无字体表，记为不适用",
            status=status, note=note))

    # ---------- 字体族是否真的落到产物里 ----------
    if values.get("font_family"):
        checks.append(_fontfamily_check(fmt, m, str(values["font_family"])))

    # ---------- 透明度 ----------
    if values.get("transparency") is not None:
        req_t = values["transparency"]
        status, measured, note = _transparency_check(fmt, m, req_t, uncertainties)
        if status in ("fail", "not_applicable", "not_verified") and req_t:
            exceptions.append({"check": "transparency", "why": note, "measured": measured})
        checks.append(_c(
            "transparency", "透明度", {"transparency": req_t}, measured,
            "TIFF 看像素模式是否带 alpha 通道；PDF 看 /ExtGState 的 ca/CA 与 /Group；"
            "EPS（PostScript）按规范没有 alpha 通道",
            status=status, note=note))

    # ---------- 线宽 ----------
    if values.get("min_linewidth_pt"):
        req_lw = float(values["min_linewidth_pt"])
        tol = float(values.get("linewidth_tolerance_pt") or LW_TOL_PT)
        status, measured, note = _linewidth_check(fmt, m, req_lw, tol, export_info)
        if status not in ("pass", "fail"):
            exceptions.append({"check": "min_linewidth_pt", "why": note, "measured": measured})
        checks.append(_c(
            "min_linewidth_pt", "线宽", {"min_linewidth_pt": req_lw, "tolerance_pt": tol},
            measured, _linewidth_method(fmt), status=status, note=note,
            applied=export_info.get("applied_linewidth")))

    # ---------- 矢量 / 文本 ----------
    if values.get("vector") is True or fmt in ("pdf", "eps"):
        checks.append(_vector_check(fmt, m, bool(values.get("vector")), exceptions, uncertainties))

    tc = _text_check(fmt, m, exceptions, uncertainties)
    if tc is not None:                      # 位图读不出文字层：不发射判不了的检查，只留不确定性
        checks.append(tc)

    # ---------- 完整性（渲染不出问题的证据） ----------
    checks.append(_integrity_check(fmt, m, exceptions, uncertainties))

    # 最小字号（PDF 才读得到；要求里没写就跳过）
    if values.get("min_font_pt") or values.get("min_fontsize_pt"):
        req_fs = float(values.get("min_font_pt") or values.get("min_fontsize_pt"))
        status, measured = _fontsize_check(fmt, m, req_fs)
        checks.append(_c("min_font_pt", "完整性", {"min_font_pt": req_fs}, measured,
                         "PDF 逐 span 读字号；位图与其他格式读不出字号",
                         status=status))

    # ---------- 字形完整性（缺字/豆腐块）----------
    gc = _coverage_checks(fmt, m, export_info, exceptions, uncertainties)
    checks.extend(gc)

    # ---------- 文件大小 ----------
    if values.get("max_file_size_bytes"):
        limit = int(values["max_file_size_bytes"])
        size = m.get("size_bytes")
        ok = (size is not None and size <= limit)
        checks.append(_c(
            "file_size_limit", "格式",
            {"max_bytes": limit, "max_kb": round(limit / 1000, 2)},
            {"size_bytes": size, "size_kb": round(size / 1000, 2) if size else None},
            "os.path.getsize 读实际字节数",
            status="pass" if ok else "fail",
            note=None if ok else f"超出上限 {size - limit} 字节"))

    # ---------- 要求可识别性（不静默丢弃配置项）----------
    unmapped = req.get("unmapped") or []
    checks.append(_c(
        "requirements_recognized", "诚实性",
        {"未识别的要求键": []},
        {"unmapped_keys": unmapped, "normalized_keys": sorted((req.get("values") or {}).keys()),
         "source_keys": req.get("source_keys")},
        "把要求 JSON 递归展开后逐键对照别名表；对不上的原样列出，不静默忽略",
        status="pass" if not unmapped else "not_verified",
        note=None if not unmapped else
        f"有 {len(unmapped)} 个键没被识别，未对它们做任何判定（如需支持请补别名表）"))

    # ---------- 报告自洽（每条判定都要有实测）----------
    missing = checks_missing_measurement(checks)
    checks.append(_c(
        "checks_have_measurements", "诚实性",
        {"每条 pass/fail 检查都带 measured": True},
        {"checked": len(checks), "without_measured": missing},
        "遍历本报告自身：判定为 true/false 的条目必须有非空 measured",
        status="pass" if not missing else "fail",
        note=None if not missing else f"这些条目没有实测值：{missing}"))

    # 产物读不完整时，后面的"通过"一律降级为未验证（不拿一个解不开的文件当证据）
    read_check = next((c for c in checks if c["id"] == "artifact_readable"), None)
    if read_check and read_check.get("status") != "pass":
        for c in checks:
            if c.get("status") == "pass":
                c["status"] = "not_verified"
                c["pass"] = None
                c["note"] = ("产物未能完整解码（见 artifact_readable），"
                             "因此这条无法采信为通过") + (f"；原说明：{c['note']}" if c.get("note") else "")
        exceptions.append({"check": "artifact_readable",
                           "why": "产物读不完整，全部依赖产物的判定已降级为未验证",
                           "measured": read_check.get("measured")})
    return _finalize(checks, exceptions, uncertainties, req, m, export_info)


def _finalize(checks, exceptions, uncertainties, req, m, export_info):
    judged = [c for c in checks if c.get("pass") in (True, False)]
    passed = [c for c in judged if c["pass"]]
    failed = [c for c in judged if not c["pass"]]
    unjudged = [c for c in checks if c.get("pass") is None]
    unverified = [c for c in unjudged if c.get("status") == "not_verified"]
    inapplicable = [c for c in unjudged if c.get("status") == "not_applicable"]
    applied = [c for c in unjudged if c.get("status") == "applied_unverified"]
    return {
        "schema": "artwork-preflight/v1",
        "artifact": {
            "path": m.get("path"),
            "file_name": (req.get("values") or {}).get("file_name") or os.path.basename(
                m.get("path") or ""),
            "format": m.get("format"),
            "declared_format": m.get("declared_format"),
            "size_bytes": m.get("size_bytes"),
            "sha256": m.get("sha256"),
        },
        "checks": checks,
        "all_pass": len(failed) == 0 and len(unverified) == 0 and len(judged) > 0,
        "all_pass_strict": len(failed) == 0 and len(unjudged) == 0 and len(judged) > 0,
        "all_pass_on_measurable": len(failed) == 0 and len(judged) > 0,
        "counts": {
            "checks": len(checks),
            "judged": len(judged),
            "passed": len(passed),
            "failed": len(failed),
            "not_judged": len(unjudged),
            "not_applicable": len(inapplicable),
            "applied_unverified": len(applied),
            "not_verified": len(unverified),
        },
        "failed_checks": [c["id"] for c in failed],
        "not_judged_checks": [{"id": c["id"], "status": c["status"], "note": c.get("note")}
                              for c in unjudged],
        "exceptions": exceptions,
        "uncertainties": uncertainties,
        "measurement_basis": {
            "artifact_sha256": m.get("sha256"),
            "artifact_size_bytes": m.get("size_bytes"),
            "reader": {"tiff": "PIL.Image(全量 load)+numpy", "pdf": MA._PDF_ENGINE,
                       "eps": "DSC/PostScript 文本解析（无解释器，不做渲染判定）"}.get(
                           m.get("format"), "未识别格式"),
        },
    }


# ---------------------------------------------------------------- 分格式辅助

def _readable(fmt, m):
    if fmt == "tiff":
        d = m.get("tiff") or {}
        ok = bool(d.get("decoded_ok"))
        return (("pass" if ok else "fail"),
                {"decoded_ok": d.get("decoded_ok"), "pil_format": d.get("pil_format"),
                 "read_error": d.get("read_error") or m.get("read_error")})
    if fmt == "pdf":
        d = m.get("pdf") or {}
        ok = isinstance(d.get("page_count"), int) and d.get("page_count", 0) >= 1
        if ok and d.get("render_ok") is False:
            ok = "render_fail"
        if ok == "render_fail":
            return ("fail", {"page_count": d.get("page_count"), "render_ok": False,
                             "render_error": d.get("render_error")})
        return (("pass" if ok else "fail"),
                {"page_count": d.get("page_count"), "engine": d.get("engine"),
                 "render_ok": d.get("render_ok"), "read_error": d.get("read_error")})
    if fmt == "eps":
        d = m.get("eps") or {}
        ok = bool(d.get("is_epsf") or d.get("header_first_line", "").startswith("%!PS"))
        return (("pass" if ok else "fail"),
                {"is_epsf": d.get("is_epsf"), "header_first_line": d.get("header_first_line"),
                 "render_ok": d.get("render_ok"), "render_note": d.get("render_note")})
    return ("fail", {"read_error": m.get("read_error")})


def _physical_in(fmt, m):
    if fmt == "tiff":
        d = m.get("tiff") or {}
        return d.get("physical_in_from_tag") or d.get("physical_in_from_header")
    if fmt == "pdf":
        d = m.get("pdf") or {}
        return d.get("physical_in")
    if fmt == "eps":
        d = m.get("eps") or {}
        return d.get("physical_in_hires") or d.get("physical_in_int")
    return None


def _phys_source(fmt):
    return {"tiff": "像素尺寸 ÷ 分辨率标签(282/283, 296 单位)",
            "pdf": "页面 MediaBox 点数 ÷ 72",
            "eps": "%%HiResBoundingBox（缺失时退到整数 %%BoundingBox）÷ 72"}.get(fmt)


def _phys_method(fmt):
    return {"tiff": "读标签 282/283/296 与像素尺寸后换算",
            "pdf": "读页面 MediaBox / CropBox（点）后 ÷72",
            "eps": "解析 DSC 头的边界框后 ÷72"}.get(fmt, "格式未知")


def _dpi_checks(fmt, m, req_dpi, exceptions, uncertainties):
    out = []
    if fmt == "tiff":
        d = m.get("tiff") or {}
        tag = d.get("dpi_tag")
        px = d.get("px")
        tag_ok = tag is not None and _num_ok(tag[0], req_dpi, DPI_TOL) and \
            _num_ok(tag[1], req_dpi, DPI_TOL)
        phys = d.get("physical_in_from_tag")
        implied = None
        if px and phys:
            implied = [px[0] / phys[0], px[1] / phys[1]]
        implied_ok = implied is not None and _num_ok(implied[0], req_dpi, DPI_TOL)
        out.append(_c(
            "resolution_dpi", "分辨率", {"dpi": req_dpi, "tolerance": DPI_TOL},
            {"dpi_tag": tag, "dpi_header": d.get("dpi_header"), "px": px,
             "implied_dpi": [round(v, 2) for v in implied] if implied else None,
             "resolution_unit": d.get("resolution_unit")},
            "读 TIFF 标签 282/283/296 与像素尺寸：标签 dpi 与「像素÷物理尺寸」两条都要过",
            status="pass" if (tag_ok and implied_ok) else "fail",
            note=None if (tag_ok and implied_ok) else
            ("标签 dpi 与要求不符" if not tag_ok else "像素尺寸与物理尺寸推出的 dpi 与要求不符")))
    elif fmt == "pdf":
        d = m.get("pdf") or {}
        imgs = d.get("images") or []
        if not imgs:
            out.append(_c(
                "resolution_dpi", "分辨率", {"dpi": req_dpi},
                {"image_count": 0, "page_size_pt": d.get("page_size_pt"),
                 "vector_path_count": d.get("vector_path_count")},
                "PDF 是矢量格式：页面没有像素分辨率这个概念；先确认页面里有没有位图对象",
                status="not_applicable",
                note="PDF 里没有位图对象，整页是矢量图元 —— dpi 对矢量不适用（不判 pass/fail）"))
            exceptions.append({"check": "resolution_dpi",
                               "why": "矢量 PDF 没有像素分辨率概念；要求里的 dpi 无法作用到矢量内容",
                               "measured": {"image_count": 0}})
        else:
            worst = min((min(i["effective_dpi"]) for i in imgs if i.get("effective_dpi")),
                        default=None)
            ok = worst is not None and _num_ok(worst, req_dpi, DPI_TOL)
            out.append(_c(
                "resolution_dpi", "分辨率", {"dpi": req_dpi, "tolerance": DPI_TOL,
                                             "applies_to": "内嵌位图的有效分辨率"},
                {"image_count": len(imgs),
                 "images": [{"px": i["px"], "bbox_in": i["bbox_in"],
                             "effective_dpi": i["effective_dpi"]} for i in imgs],
                 "worst_effective_dpi": round(worst, 2) if worst else None},
                "对每个内嵌位图算 有效 dpi = 像素宽 ÷ 显示宽度(英寸)，取最差值",
                status="pass" if ok else "fail",
                note=None if ok else "内嵌位图的有效分辨率低于要求"))
            uncertainties.append(
                "PDF 含内嵌位图：报告只给出像素数与有效 dpi。**不对该位图是否由低分辨率插值放大而来"
                "做判定**（题面明令不得把插值放大声称为恢复原生细节），也不声称它在外部软件里渲染验证过。")
    else:  # eps
        d = m.get("eps") or {}
        out.append(_c(
            "resolution_dpi", "分辨率", {"dpi": req_dpi},
            {"format": "eps", "physical_in": d.get("physical_in_hires"),
             "image_ops": d.get("image_ops")},
            "EPS 是 PostScript 矢量格式，页面本身没有 dpi 标签",
            status="not_applicable",
            note="EPS 无像素分辨率概念；若要求 dpi，应在位图导出格式（TIFF）上执行（不判 pass/fail）"))
        exceptions.append({"check": "resolution_dpi",
                           "why": "EPS/PostScript 没有 dpi 属性，无法在本格式上满足或核验",
                           "measured": {"image_ops": d.get("image_ops")}})
    return out


def _color_check(fmt, m, want, exceptions, uncertainties):
    if fmt == "tiff":
        d = m.get("tiff") or {}
        mode = d.get("mode")
        if want == "rgb":
            ok = (mode in MODE_ACCEPT["rgb"]) and not d.get("icc_profile_present")
            return _c("color_mode", "色彩", {"color_mode": "rgb", "pil_mode": "RGB"},
                      {"pil_mode": mode, "photometric": d.get("photometric"),
                       "samples_per_pixel": d.get("samples_per_pixel"),
                       "color_space_basis": ("显式 RGB 设备空间（ICC 描述块为空）"
                                             if not d.get("icc_profile_present")
                                             else "带 ICC 描述块，内容未解释"),
                       "icc_profile_bytes": d.get("icc_profile_bytes")},
                      "PIL 读像素模式 + TIFF 标签 262/277/258/34675",
                      status="pass" if ok else "fail",
                      note=None if ok else f"实测像素模式 {mode} 不满足 rgb（或带未解释的 ICC 描述块）")
        return _c("color_mode", "色彩", {"color_mode": want, "pil_mode": PIL_MODE.get(want)},
                  {"pil_mode": mode, "photometric": d.get("photometric"),
                   "samples_per_pixel": d.get("samples_per_pixel"),
                   "bits_per_sample": d.get("bits_per_sample"),
                   "accepts": sorted(MODE_ACCEPT.get(want, set()))},
                  "PIL 打开后读像素模式 + TIFF 标签 262/277/258",
                  status="pass" if (mode in MODE_ACCEPT.get(want, set())) else "fail",
                  note=None if (mode in MODE_ACCEPT.get(want, set())) else
                  f"实测像素模式 {mode} 不属于 {want} 的接受集合")
    if fmt == "pdf":
        d = m.get("pdf") or {}
        ops = d.get("color_ops") or {}
        icc = bool(d.get("icc_transform"))
        rgb_ops = (ops.get("rg", 0) or 0) + (ops.get("RG", 0) or 0)
        cmyk_ops = (ops.get("k_cmyk_fill", 0) or 0) + (ops.get("K_cmyk_stroke", 0) or 0)
        if want == "rgb":
            ok = rgb_ops >= 1 and not icc
            note = None
            if not ok:
                note = ("图元里没有 rgb/RG 着色操作符" if rgb_ops < 1 else
                        "发现 ICC 色彩转换操作符：这不是纯设备 RGB 输出")
            return _c("color_mode", "色彩", {"color_mode": "rgb", "icc_transform": False},
                      {"rgb_ops": {"rg": ops.get("rg"), "RG": ops.get("RG")},
                       "cmyk_ops": cmyk_ops, "icc_transform": icc,
                       "colorspaces_declared": d.get("content_colorspaces"),
                       "content_bytes": d.get("content_bytes")},
                      "在解压后的页面内容流上统计 rg/RG（RGB 着色）与 k/K（CMYK 着色）操作符，"
                      "并读声明的色彩空间名",
                      status="pass" if ok else "fail", note=note)
        exceptions.append({"check": "color_mode",
                           "why": f"PDF 目标要求 {want}：本工具的 PDF 路径直接输出设备 RGB，"
                                  f"转换成 {want} 需要外部 ICC 转换器（本机与评测环境都没有），"
                                  f"不做也不声称做过",
                           "measured": {"rgb_ops": ops, "icc_transform": icc,
                                        "colorspaces_declared": d.get("content_colorspaces")}})
        return _c("color_mode", "色彩", {"color_mode": want},
                  {"rgb_ops": ops, "icc_transform": icc, "cmyk_ops": cmyk_ops,
                   "supported_targets": ["rgb"]},
                  "在解压后的内容流上统计着色操作符",
                  status="not_verified",
                  note=f"无法把 PDF 内容转成 {want} 并核验：工具链不具备该能力（如实记为未验证）")
    d = m.get("eps") or {}
    return _c("color_mode", "色彩", {"color_mode": want},
              {"format": "eps", "colorspace_ops": d.get("colorspace_ops")},
              "EPS 无色彩模式元数据，只能统计 setrgbcolor/setcmykcolor/setgray 操作符",
              status="not_verified",
              note="EPS 里读不到可判定的色彩模式声明（不在报告里编一个）")


def _compression_check(fmt, m, want, exceptions, uncertainties):
    if fmt == "tiff":
        d = m.get("tiff") or {}
        got = d.get("compression")
        ok = got == want or (want == "none" and got == "none")
        return _c("compression", "压缩", {"compression": want},
                  {"tiff_compression_tag": d.get("compression_code"), "compression": got},
                  "读 TIFF 标签 259 并映射到规范名",
                  status="pass" if ok else "fail",
                  note=None if ok else f"实测压缩 {got}（标签 {d.get('compression_code')}）")
    if fmt == "pdf":
        d = m.get("pdf") or {}
        marks = d.get("raw_markers") or {}
        flate = marks.get("/FlateDecode", None)
        return _c("compression", "压缩", {"compression": want},
                  {"stream_filters": {"FlateDecode": flate}, "note": "PDF 流压缩由 matplotlib 默认决定"},
                  "统计 PDF 流过滤器关键字",
                  status="not_verified",
                  note="PDF 的压缩是流级（通常 FlateDecode），无法映射成 TIFF 的 LZW/None 口径")
    d = m.get("eps") or {}
    return _c("compression", "压缩", {"compression": want},
              {"format": "eps", "size_bytes": d.get("size_bytes")},
              "EPS 是 PostScript 文本，没有压缩方式字段",
              status="not_applicable",
              note="压缩只在 TIFF 上有明确口径")


def _font_check(fmt, m, req_embed):
    if fmt == "pdf":
        d = m.get("pdf") or {}
        markers = d.get("fontfile_markers") or {}
        total = sum(markers.values())
        fonts = d.get("fonts") or []
        not_embedded = [f["basefont"] for f in fonts if not f.get("embedded_by_engine")]
        ok = total >= 1 and not not_embedded
        return (("pass" if ok else "fail"),
                {"fontfile_markers": markers, "fonts": fonts, "type3_fonts": d.get("type3_fonts"),
                 "embedded_by_engine": [f["basefont"] for f in fonts if f.get("embedded_by_engine")],
                 "not_embedded": not_embedded},
                None if ok else ("没有 /FontFile* 标记" if total == 0 else
                                 f"这些字体未嵌入：{not_embedded}"))
    if fmt == "eps":
        d = m.get("eps") or {}
        ok = bool(d.get("font_embedded"))
        return (("pass" if ok else "fail"),
                {"font_type42": d.get("font_type42"), "font_type1": d.get("font_type1"),
                 "font_type3": d.get("font_type3"), "sfnts_present": d.get("sfnts_present"),
                 "fontfile_markers": d.get("fontfile_markers")},
                None if ok else "PostScript 里没有内嵌字体数据（/FontType 42 + sfnts 或 /FontFile*）")
    d = m.get("tiff") or {}
    return ("not_applicable",
            {"format": "tiff", "pil_mode": d.get("mode"),
             "note": "位图里字形已栅格化，没有字体表"},
            "TIFF 是位图，字体已栅格化为像素：本格式没有字体嵌入这个概念")


def _fontfamily_check(fmt, m, want):
    """从**产物文件**里找要求的字族名（子集字体常带 ABCDEF+ 前缀）。"""
    def contains(names):
        want_norm = "".join(ch for ch in want.lower() if ch.isalnum())
        hits = []
        for n in names:
            if not n:
                continue
            base = n.split("+")[-1]
            norm = "".join(ch for ch in base.lower() if ch.isalnum())
            if want_norm and (want_norm in norm or norm in want_norm):
                hits.append(n)
        return hits

    if fmt == "pdf":
        d = m.get("pdf") or {}
        names = [f.get("basefont") for f in (d.get("fonts") or [])]
        names += [f.get("name") for f in (d.get("fonts") or [])]
        hits = contains(names)
        return _c("font_family", "字体", {"font_family": want},
                  {"fonts_in_file": [f.get("basefont") for f in (d.get("fonts") or [])],
                   "matched": hits},
                  "从 PDF 字体表读字族名（子集前缀 ABCDEF+ 已剥掉）",
                  status="pass" if hits else "fail",
                  note=None if hits else f"产物字体表里找不到 {want}（未擅自替换，如实记为未满足）")
    if fmt == "eps":
        d = m.get("eps") or {}
        names = list(d.get("base_fonts") or [])
        hits = contains(names)
        status = "pass" if hits else ("not_verified" if not names else "fail")
        return _c("font_family", "字体", {"font_family": want},
                  {"base_fonts": names, "matched": hits},
                  "从 PostScript 的 findfont 资源名里找字族",
                  status=status,
                  note=None if hits else
                  ("EPS 里没解析出字体资源名，读不到字族（不编一个）" if not names
                   else f"产物里找不到 {want}"))
    d = m.get("tiff") or {}
    return _c("font_family", "字体", {"font_family": want},
              {"format": "tiff", "note": "位图无字体表"},
              "位图里字形已栅格化，读不到字族名",
              status="not_applicable",
              note="位图格式核验不了字族（如实记为不适用）")


def _transparency_check(fmt, m, req_t, uncertainties=None):
    if fmt == "tiff":
        d = m.get("tiff") or {}
        has = bool(d.get("has_alpha"))
        return (("pass" if has else "fail") if req_t else ("pass" if not has else "fail"),
                {"has_alpha": has, "pil_mode": d.get("mode"),
                 "samples_per_pixel": d.get("samples_per_pixel")},
                None if has == req_t else
                (f"要求{'有' if req_t else '无'} alpha 通道，实测{'有' if has else '无'}"))
    if fmt == "pdf":
        d = m.get("pdf") or {}
        marks = d.get("raw_markers") or {}
        eg = d.get("extgstate") or {}
        # 判据：内容流**引用过**的 ExtGState 里，fill(/ca) 或 stroke(/CA) 的 alpha 真小于 1。
        # 不再用「/ExtGState 这个键出现过几次」—— matplotlib 给每张图都写一份
        # `/A1 << /CA 0 /ca 1 >>`（关描边用），只看键在不在会把干净图判成有透明。
        non_opaque = eg.get("non_opaque_used") or []
        defined = eg.get("defined") or {}
        defined_non_opaque = sorted(
            n for n, st in defined.items()
            if any((st.get(k) is not None
                    and MA.ALPHA_TOL < st.get(k) < 1.0 - MA.ALPHA_TOL)
                   for k in ("ca", "CA")))
        smask_marker = marks.get("/SMask", 0)
        # 两路证据，任一路成立即"画面上存在非不透明的绘图状态"：
        #   1) 内容流引用过的 ExtGState 里有 0<alpha<1 的（半透明填充/描边）
        #   2) 有 /SMask（半透明的位图对象）
        # 就这样为止：再往下（例如拿"页面有没有满版白底"当背景透明性）会踩两个坑 ——
        # 整页位图也盖满页面，于是 C11「透明被抹平」注入反而会被判成"有透明"而漏掉；
        # 而 matplotlib 的 savefig(transparent=True) 在 PDF 上并不写 alpha<1 的绘图状态，
        # 所以"要求透明"到底算不算满足，本包读不出可比对的证据 —— 见 uncertainty。
        has = bool(non_opaque) or bool(smask_marker)
        measured = {
            "extgstate_used": eg.get("used"),
            "extgstate_non_opaque_used": non_opaque,
            "extgstate_defined_non_opaque": defined_non_opaque,
            "extgstate_zero_alpha_sentinel": eg.get("zero_alpha_sentinel_used"),
            "extgstate_definitions": defined,
            "alpha_values": {n: defined.get(n) for n in (eg.get("used") or [])},
            "extgstate_marker_count": marks.get("/ExtGState", 0),
            "smask_marker_count": smask_marker,
            "transparency_evidence": [k for k, ok in
                                      (("half_transparent_drawing", bool(non_opaque)),
                                       ("smask", bool(smask_marker)))
                                      if ok],
            "rule": eg.get("rule"),
        }
        if req_t and uncertainties is not None:
            uncertainties.append(
                "要求「有透明度」时，PDF 侧的判定只认「内容流引用过 0<alpha<1 的绘图状态」或"
                "「有 /SMask」。matplotlib 的 `savefig(transparent=True)` 在 PDF 上只是"
                "**不画那层满版白底**，不写 alpha<1 的绘图状态，所以「要求透明」是否真被满足，"
                "本包读不出可比对的证据 —— 只如实报实测到的绘图状态，不替它下结论。")
        if smask_marker:
            measured["smask_note"] = ("产物里有 /SMask（软遮罩）：半透明的位图对象走这条路径，"
                                      "它同样表示画面上存在非不透明的绘制")
        if "read_error" in eg:
            return ("not_verified", {**measured, "read_error": eg["read_error"]},
                    "ExtGState 对象树读不出来，无法判定透明度（不拿原始字节计数当证据）")
        return (("pass" if has else "fail") if req_t else ("pass" if not has else "fail"),
                measured,
                None if has == req_t else
                (f"要求{'有' if req_t else '无'}透明度，实测"
                 f"{'有' if has else '无'}真正非不透明的绘图状态"
                 f"（引用过的 ExtGState：{eg.get('used')}；"
                 f"其中 0<alpha<1 的：{non_opaque or '无'}；/SMask {smask_marker} 处）"))
    d = m.get("eps") or {}
    if req_t:
        return ("fail",
                {"format": "eps", "showpage_ops": d.get("text_show_ops"),
                 "note": "PostScript/EPS 没有 alpha 通道"},
                "要求透明背景，但 EPS（PostScript Level 2/3）没有 alpha 通道，"
                "matplotlib 的 ps 后端会把半透明艺术家渲染为不透明 —— 本格式**做不到**，"
                "如实记为失败，不改成 pass")
    return ("not_applicable",
            {"format": "eps", "note": "EPS 按规范无 alpha，要求也是不透明 → 该要求天然满足"},
            "EPS 无 alpha 通道；要求不透明时不额外判定")


def _linewidth_check(fmt, m, req_lw, tol, export_info):
    if fmt == "pdf":
        d = m.get("pdf") or {}
        got = d.get("min_stroke_width_pt")
        widths = d.get("stroke_widths_pt")
        if got is None:
            return ("not_verified", {"stroke_widths_pt": widths, "vector_path_count": d.get("vector_path_count")},
                    "PDF 里没有带描边的矢量路径（可能全是填充/文字），读不出线宽")
        ok = got + tol >= req_lw
        return (("pass" if ok else "fail"),
                {"min_stroke_width_pt": got, "stroke_widths_pt": widths,
                 "vector_path_count": d.get("vector_path_count"), "tolerance_pt": tol},
                None if ok else f"实测最细描边 {got}pt < 要求 {req_lw}pt（容差 {tol}pt）")
    if fmt == "eps":
        d = m.get("eps") or {}
        got = d.get("min_stroke_width_pt")
        if got is None:
            return ("not_verified", {"stroke_widths_pt": d.get("stroke_widths_pt")},
                    "EPS 里没有 setlinewidth / w 操作符，读不出线宽")
        ok = got + tol >= req_lw
        return (("pass" if ok else "fail"),
                {"min_stroke_width_pt": got, "stroke_widths_pt": d.get("stroke_widths_pt"),
                 "tolerance_pt": tol},
                None if ok else f"实测最细描边 {got}pt < 要求 {req_lw}pt（容差 {tol}pt）")
    d = m.get("tiff") or {}
    est = d.get("stroke_estimate_px")
    dpi = (d.get("dpi_tag") or [None])[0]
    est_pt = round(est * 72.0 / dpi, 3) if (est and dpi) else None
    return ("applied_unverified",
            {"stroke_estimate_px": est, "stroke_estimate_pt": est_pt,
             "dpi_for_conversion": dpi,
             "stroke_estimate_note": d.get("stroke_estimate_note"),
             "applied_min_linewidth_pt": (export_info or {}).get("applied_linewidth", {}).get(
                 "min_linewidth_pt"),
             "applied_artists_raised": (export_info or {}).get("applied_linewidth", {}).get(
                 "artists_raised")},
            "位图上的描边宽度受抗锯齿与填充区域影响，无法从文件可靠反推"
            "（300dpi 下 1pt 线实测落在 3–5px），因此**不判 pass/fail**；"
            "导出时已把低于要求的描边抬到要求值（见本条的 applied），上表只给一个参考估计值")


def _linewidth_method(fmt):
    return {"pdf": "PDF 矢量路径的描边宽度（get_drawings 的 width）",
            "eps": "统计 setlinewidth / w 操作符的参数",
            "tiff": "像素长直段横截厚度估计（仅参考，不参与判定）"}.get(fmt, "格式未知")


def _vector_check(fmt, m, required, exceptions, uncertainties):
    if fmt == "pdf":
        d = m.get("pdf") or {}
        n_img = d.get("image_count")
        n_path = d.get("vector_path_count")
        full_page = [i for i in (d.get("images") or [])
                     if (i.get("page_area_fraction") or 0) > 0.9]
        ok = (n_path or 0) > 0 and int(n_img or 0) == 0
        note = None
        if not ok and full_page:
            note = f"整页被 {len(full_page)} 张位图覆盖（占页面 >90%）：这是栅格化 PDF，不保留矢量"
        elif not ok:
            note = f"PDF 里含 {n_img} 个位图对象；矢量路径 {n_path} 条"
        if not ok:
            exceptions.append({"check": "vector_preserved", "why": note,
                               "measured": {"image_count": n_img, "vector_path_count": n_path}})
        return _c("vector_preserved", "矢量", {"preserve_vector": required or "pdf 期望矢量"},
                  {"image_count": n_img, "vector_path_count": n_path,
                   "full_page_raster": bool(full_page)},
                  "PDF 对象级统计：/Subtype /Image 与 get_drawings 的路径数",
                  status="pass" if ok else "fail", note=note)
    if fmt == "eps":
        d = m.get("eps") or {}
        ok = bool(d.get("text_show_ops") or d.get("stroke_widths_pt")) and \
            not (d.get("image_ops") or 0)
        return _c("vector_preserved", "矢量", {"preserve_vector": required or "eps 天然矢量"},
                  {"vector_ops": {"stroke_widths_pt": d.get("stroke_widths_pt"),
                                  "text_show_ops": d.get("text_show_ops")},
                   "image_ops": d.get("image_ops")},
                  "PostScript 操作符统计：有描边/文字操作符且没有 image/colorimage",
                  status="pass" if ok else "fail",
                  note=None if ok else f"EPS 里发现 {d.get('image_ops')} 处位图操作符")
    d = m.get("tiff") or {}
    return _c("vector_preserved", "矢量", {"preserve_vector": False},
              {"format": "tiff", "note": "位图格式不保留矢量图元"},
              "TIFF 是栅格格式",
              status="not_applicable",
              note="目标格式就是位图，矢量保留不适用")


def _text_check(fmt, m, exceptions, uncertainties):
    if fmt == "pdf":
        d = m.get("pdf") or {}
        n = d.get("text_chars") or 0
        ok = n > 0
        return _c("text_present", "完整性", {"文字存在": True},
                  {"text_chars": n, "text_min_fontsize_pt": d.get("text_min_fontsize_pt"),
                   "text_bbox_pt": d.get("text_bbox_pt")},
                  "PDF 引擎抽取文字层并统计字符数与字号",
                  status="pass" if ok else "fail",
                  note=None if ok else "PDF 里抽不到任何文字（可能是文字被转成路径，或图里本来没字）")
    if fmt == "eps":
        d = m.get("eps") or {}
        n = d.get("text_show_ops") or 0
        return _c("text_present", "完整性", {"文字存在": True},
                  {"text_show_ops": n, "glyph_proc_count": d.get("glyph_proc_count")},
                  "PostScript 里统计 show/awidthshow 操作符数量",
                  status="pass" if n > 0 else "fail",
                  note=None if n > 0 else "EPS 里没有 show 操作符（图里可能本来没字）")
    uncertainties.append("TIFF 是位图：文字已栅格化，**无法核验文字内容/缺字/字号**，"
                         "只用像素墨迹与边缘墨迹做完整性参考（不做文字层判定）")
    return None                # 判不了的要求不发射检查条目：如实写在 uncertainties 里


def _integrity_check(fmt, m, exceptions, uncertainties):
    if fmt == "tiff":
        d = m.get("tiff") or {}
        ink = d.get("ink_fraction")
        bf = d.get("border_ring_ink_fraction")
        ok_ink = ink is not None and ink >= MA.INK_MIN_FRACTION
        ok_border = bf is None or bf <= MA.BORDER_TOLERANCE
        ok = bool(ok_ink and ok_border)
        return _c("render_integrity", "完整性",
                  {"ink_fraction_min": MA.INK_MIN_FRACTION,
                   "border_ring_ink_fraction_max": MA.BORDER_TOLERANCE},
                  {"ink_fraction": ink, "border_ring_ink_fraction": bf,
                   "gray_background": d.get("gray_background"),
                   "stat_basis": d.get("stat_basis")},
                  "在解码后的真实像素上统计墨迹：全图有墨（≥0.3%）且最外一圈几乎无墨（≤2%）",
                  status="pass" if ok else "fail",
                  note=None if ok else ("画面上几乎没有墨" if not ok_ink else "最外一圈墨迹过多，疑似边缘裁切/满版"))
    if fmt == "pdf":
        d = m.get("pdf") or {}
        ink = d.get("render_ink_fraction")
        outside = d.get("text_outside_page")
        overflow = d.get("text_overflow_pt")
        ok_ink = ink is not None and ink >= MA.INK_MIN_FRACTION
        ok_text = (outside is False) or (outside is None) or (
            overflow is not None and max(overflow) <= TEXT_OVERFLOW_TOL_PT)
        ok = bool(ok_ink and ok_text)
        note = None
        if not ok_ink:
            note = "渲染出的位图几乎没有墨"
        elif not ok_text:
            note = f"文字包围盒越出页面 {overflow} pt（> 容差 {TEXT_OVERFLOW_TOL_PT}pt）→ 会被裁切"
        if not ok:
            exceptions.append({"check": "render_integrity", "why": note,
                               "measured": {"ink_fraction": ink, "text_overflow_pt": overflow}})
        return _c("render_integrity", "完整性",
                  {"render_ok": True, "ink_fraction_min": MA.INK_MIN_FRACTION,
                   "text_overflow_tolerance_pt": TEXT_OVERFLOW_TOL_PT},
                  {"render_ok": d.get("render_ok"), "render_dpi": d.get("render_dpi"),
                   "render_px": d.get("render_px"),
                   "render_ink_fraction": ink,
                   "text_outside_page": outside, "text_overflow_pt": overflow},
                  "用 PDF 引擎把第一页真渲染成位图，统计墨迹；并用文字包围盒对页面矩形做越界检查",
                  status="pass" if ok else "fail", note=note)
    d = m.get("eps") or {}
    return _c("render_integrity", "完整性",
              {"render_ok": None, "bbox_consistent": True},
              {"bbox_consistent": d.get("bbox_consistent"),
               "physical_in_hires": d.get("physical_in_hires"),
               "physical_in_int": d.get("physical_in_int"),
               "render_ok": d.get("render_ok"), "render_engine": d.get("render_engine")},
              "只做 DSC 头结构自洽检查；**没有 PostScript 解释器，不做渲染判定**",
              status=("pass" if d.get("bbox_consistent") else
                      ("fail" if d.get("bbox_consistent") is False else "not_verified")),
              note=None if d.get("bbox_consistent") else
              "没有 PostScript 解释器（本机与评测容器都未装 Ghostscript）：不声称渲染验证过 EPS")


def _fontsize_check(fmt, m, req_fs):
    if fmt == "pdf":
        d = m.get("pdf") or {}
        got = d.get("text_min_fontsize_pt")
        if got is None:
            return ("not_verified", {"text_min_fontsize_pt": None}, "PDF 里没有文字 span")
        return (("pass" if got + 0.01 >= req_fs else "fail"),
                {"text_min_fontsize_pt": got, "tolerance_pt": 0.01}, None)
    return ("not_verified", {"format": fmt}, f"{fmt.upper()} 里读不到字号")


def _coverage_checks(fmt, m, export_info, exceptions, uncertainties):
    """字形/文字完整性：产物里的字**真的画出来了吗**、要求的字**一个没少吗**。

    题面把「特殊符号缺失 / 文字缺失」列进一等评分维度，而"格式/尺寸/色彩/字体嵌没嵌"
    这些文件属性检查**全都看不见这件事**：一张满图豆腐块的 PDF，dpi 对、色彩对、
    字体也真的嵌进去了（嵌的是回退字体），照样全绿。这里补两条：

      `text_glyph_coverage`（PDF，纯实测）：产物里有没有**用回退字体渲染**的字符。
      `text_content_match`（仅正常导出路径）：图稿里的字符有没有在产物文字层里缺席
        —— 后者要拿"图稿原本有什么字"来比，那个值来自导出侧（图对象），
        所以只出现在 `required` / `applied`（标注来源），`measured` 仍然只来自产物文件。
    """
    out: list = []
    info = export_info or {}

    if fmt == "pdf":
        d = m.get("pdf") or {}
        fallback_chars = d.get("fallback_chars") or []
        fallback_fonts = d.get("fallback_fonts") or []
        ok = not fallback_chars
        note = None
        if not ok:
            note = ("产物里有 %d 个字符是用**回退字体 %s** 渲染的（%s）—— "
                    "这些字形在要求的字族里不存在，画面上显示为豆腐块/空心方框"
                    % (len(fallback_chars), ", ".join(fallback_fonts),
                       "".join(fallback_chars[:40])))
        measured = {
            "fallback_chars": fallback_chars,
            "fallback_char_count": len(fallback_chars),
            "fallback_fonts": fallback_fonts,
            "fallback_span_count": d.get("fallback_span_count"),
            "fallback_spans_sample": (d.get("fallback_spans") or [])[:6],
            "text_chars": d.get("text_chars"),
            "method_basis": ("PyMuPDF 逐 span 读它用的字体名；字体名命中回退字体"
                             "（LastResort/.notdef 之类）的 span，就是缺字形的证据"),
        }
        if not ok:
            exceptions.append({"check": "text_glyph_coverage", "why": note,
                               "measured": measured})
        out.append(_c(
            "text_glyph_coverage", "完整性",
            {"所有字形都在目标字族里（无回退字体渲染）": True},
            measured,
            "重新打开产物 PDF：逐 span 读它用的字体名，找「只有缺字形时后端才会用」的回退字体",
            status="pass" if ok else "fail", note=note))
    elif fmt == "tiff":
        out.append(_c(
            "text_glyph_coverage", "完整性",
            {"字形可见": None},
            {"format": "tiff", "note": "位图里字形已栅格化为像素，没有字体/字形信息可读"},
            "TIFF 是位图：缺字会变成豆腐块**像素**，文件里读不出它原本该是什么字",
            status="not_applicable",
            note="位图格式核不了字形完整性；导出时后端若报缺字，会写进本报告的 uncertainty"))
    else:  # eps
        out.append(_c(
            "text_glyph_coverage", "完整性",
            {"字形可见": None},
            {"format": "eps", "text_show_ops": (m.get("eps") or {}).get("text_show_ops"),
             "note": "PostScript 的字符是以自定义编码写进字体的，本工具不解释 PS，"
                     "读不出「哪个字符用了回退字形」"},
            "EPS 里字体是自带编码的 PostScript 资源，没有解释器就核不了单个字形",
            status="not_applicable",
            note="EPS 核不了字形完整性；导出时后端若报缺字，会写进本报告的 uncertainty"))

    # 导出侧如实记录：后端在保存时报了几条缺字告警（这是"我施加时看到的"，不是文件实测）
    backend_missing = info.get("missing_glyph_warnings") or []
    if backend_missing:
        uncertainties.append(
            "导出时绘图后端报了 %d 条「Glyph ... missing from font(s)」缺字告警（首条：%s）；"
            "这些字符在图上会显示为豆腐块。%s"
            % (len(backend_missing), str(backend_missing[0])[:120],
               "本格式读不出字形信息，故不据此判 pass/fail，只如实记在这里（导出侧证据）。"
               if fmt != "pdf" else
               "PDF 上另有 text_glyph_coverage 的实测判定，以它为准。"))

    # 图稿文字 vs 产物文字层（需要导出侧提供图稿文字；--judge-only 时没有 → 不发射该条）
    fig_chars = info.get("figure_text_chars")
    if fig_chars is not None and fmt == "pdf":
        d = m.get("pdf") or {}
        art_chars = set(d.get("font_embedded_chars") or []) | set(d.get("fallback_chars") or [])
        missing_now = sorted(set(fig_chars) - art_chars)
        ok2 = not missing_now
        out.append(_c(
            "text_content_match", "完整性",
            {"图稿里的字符都出现在产物文字层里": True},
            {"artifact_text_chars": len(art_chars), "missing_chars": missing_now,
             "missing_count": len(missing_now)},
            "把导出时从图对象上收集到的文字与产物 PDF 文字层逐字符比对"
            "（文字被裁掉/被转成路径/整段丢失时，这里会缺字符）",
            status="pass" if ok2 else "fail",
            note=None if ok2 else
            ("图稿里有 %d 个字符没出现在产物文字层：%s"
             % (len(missing_now), "".join(missing_now[:40]))),
            applied={"figure_text_chars_source": "导出时从 Figure 的文字对象上收集"
                                                 "（绘图侧值，仅用于比对，不作为实测）"}))
    elif fig_chars is not None:
        uncertainties.append(
            "%s 里没有可核对的文字层（位图的字形已栅格化、EPS 的文字是自带编码的"
            "PostScript 资源），因此**没有**把图稿文字与产物逐字比对；"
            "本格式的文字完整性只能靠人工看图。" % fmt.upper())
    return out


# ---------------------------------------------------------------- 复核（防造假）

def verify_against_file(preflight_path, artifact_path, declared_format=None,
                        fields=("measured",), skip_ids=None):
    """拿已有 preflight.json 重测产物，逐条比字段。

    返回 {ok, mismatches, only_in_report, skipped, recomputed}。
    用途：证明报告里的 measured 真的来自这个文件 —— 谁手改了数字/要求值，这里就会红。

    做法：先从报告里取出它当时用的**要求值**（`required` 是要求驱动的，重测时需要它才能重建同一批检查），
    再用这些要求值对产物重测一遍判定，然后逐条比 `required` 与 `measured`。
    报告里描述的"报告自身"的检查（`requirements_recognized` / `checks_have_measurements`）
    无法重测，会进 `only_in_report`（如实列出，不算不符）。人工要跳过某些条目可传 `skip_ids`。
    """
    from export_kit import load_json
    skip = set(skip_ids or ())
    rep = load_json(preflight_path)
    m = MA.measure(artifact_path, declared_format)
    # 用报告里记下的要求值重建一遍判定：这样"要求驱动"的检查才有可比对象。
    # 若报告没带要求值，这些检查会落到 only_in_report（如实列出，不算不符）。
    req_values, req_src = {}, {}
    art = rep.get("artifact") or {}
    fmt = declared_format or art.get("declared_format") or art.get("format")
    if fmt:
        req_values["format"] = fmt
    afn = art.get("file_name")
    if afn:
        req_values["file_name"] = afn
    # 直接按报告里出现过的检查 id 恢复要求值（比从自由文本里猜更稳）
    for c in rep.get("checks", []):
        cid = c.get("id")
        r = c.get("required")
        if cid == "physical_size_in" and isinstance(r, dict):
            req_values["width_in"] = r.get("width_in")
            req_values["height_in"] = r.get("height_in")
        elif cid == "resolution_dpi" and isinstance(r, dict):
            req_values["dpi"] = r.get("dpi")
        elif cid == "color_mode" and isinstance(r, dict):
            req_values["color_mode"] = r.get("color_mode")
        elif cid == "compression" and isinstance(r, dict):
            req_values["compression"] = r.get("compression")
        elif cid == "font_embedded" and isinstance(r, dict):
            req_values["font_embedded"] = r.get("embed_fonts")
        elif cid == "transparency" and isinstance(r, dict):
            req_values["transparency"] = r.get("transparency")
        elif cid == "min_linewidth_pt" and isinstance(r, dict):
            req_values["min_linewidth_pt"] = r.get("min_linewidth_pt")
            if r.get("tolerance_pt") is not None:
                req_values["linewidth_tolerance_pt"] = r.get("tolerance_pt")
        elif cid == "file_size_limit" and isinstance(r, dict):
            req_values["max_file_size_bytes"] = r.get("max_bytes")
        elif cid == "font_family" and isinstance(r, dict):
            req_values["font_family"] = r.get("font_family")
        elif cid == "min_font_pt" and isinstance(r, dict):
            req_values["min_font_pt"] = r.get("min_font_pt")
    req_values = {k: v for k, v in req_values.items() if v is not None}
    fresh = build_preflight({"values": req_values, "unmapped": [], "source_keys": req_src},
                            m, {"applied_linewidth": {}})
    fresh_by_id = {c["id"]: c for c in fresh["checks"]}
    # 这两条描述的是**报告自身**（要求键是否都认出来了、每条判定有没有实测），
    # 与磁盘上的产物无关，重测时无从复算 → 归入 only_in_report，不参与对账。
    for _rid in ("requirements_recognized", "checks_have_measurements"):
        fresh_by_id.pop(_rid, None)
    mismatches = []
    only_report = []
    skipped = []
    compared = 0
    # 要求值本身也来自报告：报告里的 required 被改过，也要一起对账
    for c in rep.get("checks", []):
        f = fresh_by_id.get(c.get("id"))
        if f is not None and not _same_value(c.get("required"), f.get("required")) and \
                c.get("id") not in ("requirements_recognized", "checks_have_measurements"):
            mismatches.append({"id": c.get("id"), "field": "required",
                               "in_report": c.get("required"),
                               "recomputed_from_file": f.get("required")})
    for c in rep.get("checks", []):
        cid = c.get("id")
        if cid in skip:
            skipped.append({"id": cid, "why": "按调用方要求跳过"})
            continue
        if cid not in fresh_by_id:
            only_report.append(cid)
            continue
        f = fresh_by_id[cid]
        for fld in fields:
            a, b = c.get(fld), f.get(fld)
            if fld == "measured":
                # `applied_*` 是导出侧记录（"我施加了什么"），不是对文件的测量，
                # 重测时无从得到，故不参与对账（报告里仍原样保留）
                a, b = _strip_applied(a), _strip_applied(b)
            compared += 1
            if not _same_value(a, b):
                mismatches.append({"id": cid, "field": fld, "in_report": a,
                                   "recomputed_from_file": b})
    art_report = (rep.get("artifact") or {}).get("sha256")
    art_file = m.get("sha256")
    if art_report and art_file and art_report != art_file:
        mismatches.append({"id": "artifact", "field": "sha256", "in_report": art_report,
                           "recomputed_from_file": art_file})
    return {
        "ok": not mismatches,
        "artifact_sha256_in_report": art_report,
        "artifact_sha256_on_disk": art_file,
        "compared_fields": compared,
        "mismatches": mismatches,
        "only_in_report": only_report,
        "skipped": skipped,
        "recomputed": {c["id"]: c.get("measured") for c in fresh["checks"]},
    }


def _strip_applied(v):
    """去掉导出侧记录（`applied_*`）：那些是"我施加了什么"，不是对文件的测量。"""
    if isinstance(v, dict):
        return {k: _strip_applied(x) for k, x in v.items()
                if not str(k).startswith("applied")}
    if isinstance(v, list):
        return [_strip_applied(x) for x in v]
    return v


def _same_value(a, b, rtol=1e-6, atol=1e-6):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= atol + rtol * max(abs(a), abs(b))
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return False
        return all(_same_value(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        keys = set(a) | set(b)
        return all(_same_value(a.get(k), b.get(k)) for k in keys)
    return a == b


# ---------------------------------------------------------------- CLI

def _main(argv):
    import argparse
    ap = argparse.ArgumentParser(
        description="复核：重测产物文件并和已有 preflight.json 对账（只读）")
    ap.add_argument("artifact")
    ap.add_argument("--preflight", required=True)
    ap.add_argument("--format", dest="fmt", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    r = verify_against_file(a.preflight, a.artifact, a.fmt)
    txt = json.dumps(r, ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt + "\n")
    else:
        try:                              # Windows 控制台可能是 GBK：转不了就不要因为打印失败而崩
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        sys.stdout.write(txt + "\n")
    return 0 if r["ok"] else 3


if __name__ == "__main__":  # pragma: no cover
    sys.exit(_main(sys.argv[1:]))
