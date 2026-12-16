#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mutation_check.py —— **变异测试**：把代码改回旧行为，新断言必须变红。

为什么要有这个文件：一条"永远为真"的检查等于没有检查。`selftest.py` 只能证明
"现在的代码在现在的输入上全绿"，它证明不了"检查真的会红"。这里对每一处改动各准备
一个**回退补丁**：把新写法换回旧写法，然后跑同一条判定 —— 判定必须从 PASS 变 FAIL，
而且失败细节要对得上当初那个症状。

    python tests/mutation_check.py                    # 跑全部变异
    python tests/mutation_check.py --only M1,M3       # 只跑指定变异
    python tests/mutation_check.py --json out.json    # 落一份报告

退出码：0 = 每个变异都被抓住（断言变红）；1 = 有变异没被抓住（说明断言是摆设）。
本文件只读自己的包体：变异跑在**临时目录里的副本**上，原包一个字节都不动。

覆盖的四处改动（都是 G04 FIX-ROUND3 修的）：

  M1  `resolved` 元组形状             —— 缺框/退化框那条 bail-out 又变成 3 元组
  M2  negative_box 归一               —— 角点顺序反了不再归一
  M3  empty_box 跳过                  —— 零面积/整体越界的框又直冲 numpy 切片
  M4  退化框的硬度                    —— `no_degenerate_boxes` 又被算成硬失败
  M5  跳过标签的文字比对              —— 没渲染的标签又被拿去比文字
  M6  terms.json 的可选性             —— 未声明的可选输入又被报成 missing
  M7  uncertainty 的措辞              —— 可选缺失又被写成 "input file not provided"
  M8  真实的负宽高触发（回归）        —— `_ring_pixels` 拼框又假设 b 在 o 右边
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.dont_write_bytecode = True
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

sys.path.insert(0, os.path.join(PKG, "examples"))


# ------------------------------------------------------------------ 探针

def _run(args, cwd=None):
    return subprocess.run([sys.executable, "-B"] + args, env=ENV, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", cwd=cwd)


def _load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


#: EX1 是「一条中文错字 + 一条网格线正好从文字后面穿过」的自备案例；
#: 画布 960x640。下面每个框都是冲着某一条退化路径去的。
DEGENERATE_BOXES = {
    "negative": [57, 150, 52, 168],      # x1 < x0：角点顺序反了
    "zero": [300, 150, 300, 150],        # 零面积
    "outside": [1000, 700, 1100, 780],   # 整体在画布外（960x640）
}


def _ensure_cases(root):
    """把六个自备案例造到 root/cases 下（每个变异体各造一份，互不干扰）。"""
    import make_examples

    cases = os.path.join(root, "cases")
    if not os.path.exists(os.path.join(cases, "manifest.json")):
        make_examples.build(cases)
    return {m["case_id"]: m["dir"]
            for m in _load(os.path.join(cases, "manifest.json"))["cases"]}


def probe_unlocatable(pkg, root):
    """抽掉标签的所有定位线索 —— 走 `no_locatable_box` 那条 bail-out。

    `redraw.py` 有两条 bail-out 都会 append 一次 resolved：一条是「没有任何框
    线索」，一条是「框退化」。M1 的变异点就是前一条，必须真的走到它才算数。
    """
    by = _ensure_cases(root)
    base = by["EX1"]
    bw = os.path.join(root, "EX1u", "work")
    bo = os.path.join(root, "EX1u", "out")
    os.makedirs(bo, exist_ok=True)
    for s in ("inspect_inputs.py", "locate_text.py", "plan_auto.py"):
        _run([os.path.join(pkg, "scripts", s), "--input", base, "--work", bw])
    _run([os.path.join(pkg, "scripts", "redraw.py"), "--input", base, "--work", bw, "--out", bo])

    w = os.path.join(root, "unloc", "work")
    o = os.path.join(root, "unloc", "out")
    shutil.rmtree(os.path.join(root, "unloc"), ignore_errors=True)
    shutil.copytree(bw, w)
    os.makedirs(o, exist_ok=True)
    pl = _load(os.path.join(w, "plan.json"))
    lb = pl["labels"][0]
    # every way of aiming at pixels, gone; only the old text is left, and EX1's
    # candidate set is bypassed by removing candidate_id
    for k in ("candidate_id", "bbox", "region", "region_px_guess", "draw_box"):
        lb.pop(k, None)
    pl["labels"] = [lb]
    pl["reviewed"] = True
    with open(os.path.join(w, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(pl, fh, ensure_ascii=False, indent=1)

    rd = _run([os.path.join(pkg, "scripts", "redraw.py"), "--input", base, "--work", w, "--out", o])
    rj = _load(os.path.join(w, "redraw.json"))
    rv = _run([os.path.join(pkg, "scripts", "verify.py"), "--input", base, "--work", w, "--out", o])
    ver = _load(os.path.join(w, "verification.json"))
    err = (rd.stderr or "").strip().splitlines()
    return {
        "redraw_rc": rd.returncode,
        "figure": os.path.exists(os.path.join(o, "figure.png")),
        "label0_status": (rj.get("labels") or [{}])[0].get("status"),
        "kinds": [d.get("kind") for d in (rj.get("degradations") or [])],
        "verify_status": ver.get("status"),
        "stderr": err[-1] if err else "",
    }


def probe_degenerate(pkg, kind, root):
    """在 EX1 上把 plan 的 bbox 换成退化框，跑完一条链路，回报全部证据。"""
    by = _ensure_cases(root)
    base = by["EX1"]
    bw = os.path.join(root, "EX1", "work")
    bo = os.path.join(root, "EX1", "out")
    if not os.path.exists(os.path.join(bw, "plan.json")):
        os.makedirs(bo, exist_ok=True)
        for s in ("inspect_inputs.py", "locate_text.py", "plan_auto.py"):
            _run([os.path.join(pkg, "scripts", s), "--input", base, "--work", bw])
        _run([os.path.join(pkg, "scripts", "redraw.py"), "--input", base, "--work", bw, "--out", bo])

    w = os.path.join(root, "deg-" + kind, "work")
    o = os.path.join(root, "deg-" + kind, "out")
    shutil.rmtree(os.path.join(root, "deg-" + kind), ignore_errors=True)
    shutil.copytree(bw, w)
    os.makedirs(o, exist_ok=True)
    pl = _load(os.path.join(w, "plan.json"))
    pl["labels"][0]["candidate_id"] = None
    pl["labels"][0]["bbox"] = DEGENERATE_BOXES[kind]
    pl["reviewed"] = True
    with open(os.path.join(w, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(pl, fh, ensure_ascii=False, indent=1)

    rd = _run([os.path.join(pkg, "scripts", "redraw.py"), "--input", base, "--work", w, "--out", o])
    rj = _load(os.path.join(w, "redraw.json"))
    rv = _run([os.path.join(pkg, "scripts", "verify.py"), "--input", base, "--work", w, "--out", o])
    ra = _run([os.path.join(pkg, "scripts", "assemble.py"), "--input", base, "--work", w, "--out", o])
    ver = _load(os.path.join(w, "verification.json"))
    res = _load(os.path.join(o, "result.json"))
    err = (rd.stderr or "").strip().splitlines()
    return {
        "redraw_rc": rd.returncode,
        "figure": os.path.exists(os.path.join(o, "figure.png")),
        "kinds": [d.get("kind") for d in (rj.get("degradations") or [])],
        "label0_status": (rj.get("labels") or [{}])[0].get("status"),
        "verify_rc": rv.returncode,
        "verify_status": ver.get("status"),
        "failed_hard": ver.get("failed_hard") or [],
        "failed_soft": ver.get("failed_soft") or [],
        "no_degenerate_boxes": next((c for c in (ver.get("checks") or [])
                                     if c["id"] == "no_degenerate_boxes"), None),
        "assemble_rc": ra.returncode,
        "result_status": res.get("status"),
        "result_figure": res.get("figure"),
        "uncertainty": res.get("uncertainty") or [],
        "stderr": err[-1] if err else "",
    }


def probe_trigger(pkg, root):
    """真回归探针：1280x880 的「结构同类的真实插图」上跑 group_text。

    这正是当初触发 `ValueError: negative dimensions are not allowed` 的那张图
    （`_eval/tools/find_g04_trigger.py` 的最小化版本）。同一个框会在
    `_merge_horizontal` 里被拼成 [o.x0, o.y0, b.x1, b.y1]，b 在 o 左边时宽为负。

    探针把 `_ring_pixels` 包一层，**只看进来的框有没有角点顺序反的**，数出来。
    这一点很关键：修 bug 的两道防线（调用点改用 union_box、被调用方自己
    norm_box）是**互为冗余**的，只回退其中一道并不会真的崩 —— 但拼出来的负框
    是可观测的，所以断言盯的是"有没有负框"，而不是"有没有崩"。
    """
    script = os.path.join(root, "trigger.py")
    with open(script, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_TRIGGER_SRC)
    r = _run([script, pkg])
    return {"rc": r.returncode, "stdout": r.stdout or "", "stderr": (r.stderr or "")[-600:]}


def probe_unit_ring(pkg, root):
    """直接单元探针：把一个角点顺序反了的框递给 `imagekit._ring_pixels`。

    旧实现 `x0, y0, x1, y1 = box` 不做归一，`np.ones((y1-y0, x1-x0))` 直接抛
    `ValueError: negative dimensions are not allowed` —— 这就是报告里那条
    `imagekit.py:727` 的症状本体，与调用者是谁无关。
    """
    script = os.path.join(root, "ring.py")
    with open(script, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_RING_SRC)
    r = _run([script, pkg])
    return {"rc": r.returncode, "stdout": r.stdout or "", "stderr": (r.stderr or "")[-600:]}


_RING_SRC = '''\
# -*- coding: utf-8 -*-
import os, sys
import numpy as np

PKG = os.path.abspath(sys.argv[1])
sys.path.insert(0, os.path.join(PKG, "scripts"))
import imagekit as J

img = np.full((240, 240, 3), 255, np.uint8)
cases = [
    ("reversed_x",  [150, 230, 100, 200]),   # x1 < x0
    ("reversed_y",  [100, 230, 150, 200]),   # y1 < y0
    ("reversed_xy", [150, 200, 100, 230]),   # 两个都反
    ("offcanvas",   [900, 900, 1000, 1000]),  # 整块在画布外
    ("zero",        [120, 120, 120, 120]),   # 零面积
]
bad = []
for name, box in cases:
    try:
        out = J._ring_pixels(img, box, 3)
        shape = getattr(out, "shape", None)
    except Exception as exc:
        bad.append("%s raised %s" % (name, type(exc).__name__))
        continue
    if shape is None or len(shape) != 2 or shape[1] != 3:
        bad.append("%s bad shape %s" % (name, shape))
if bad:
    print("BAD " + "; ".join(bad))
    sys.exit(3)
print("OK %d hostile boxes tolerated" % len(cases))
sys.exit(0)
'''


#: 探针脚本源码：自带画图（不依赖包里的任何示例），只 import 包内的 imagekit。
_TRIGGER_SRC = '''\
# -*- coding: utf-8 -*-
import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PKG = os.path.abspath(sys.argv[1])
sys.path.insert(0, os.path.join(PKG, "scripts"))
import imagekit as J

BAND = (236, 242, 250); GRID = (208, 208, 208)
AXIS = (60, 60, 60);    INK = (30, 30, 30)


def F(s):
    for name in ("msyh.ttc", "simhei.ttf", "simsun.ttc"):
        p = os.path.join(r"C:\\Windows\\Fonts", name)
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, s, index=0)
            except Exception:
                continue
    return ImageFont.load_default()


def make(w=1280, h=880):
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    L, T, R, B = 170, 90, 1180, 760
    d.rectangle([L, T, R, B], outline=AXIS, width=2)
    for i in range(1, 5):
        y = T + i * (B - T) / 5.0
        d.line([L, y, R, y], fill=GRID, width=1)
        x = L + i * (R - L) / 5.0
        d.line([x, T, x, B], fill=GRID, width=1)
    for i in range(6):
        y = T + i * (B - T) / 5.0
        d.text((L - 12, y - 8), "%d" % (100 - i * 20), font=F(20), fill=AXIS, anchor="ra")
    for i in range(6):
        x = L + i * (R - L) / 5.0
        d.text((x, B + 14), "%d" % (i * 20), font=F(20), fill=AXIS, anchor="ma")
    d.text(((L + R) / 2, B + 58), "Temperature T (K)", font=F(22), fill=AXIS, anchor="ma")
    tile = Image.new("RGBA", (300, 34), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((2, 4), "Magnetisation M (a.u.)", font=F(22), fill=AXIS)
    im.paste(tile.rotate(90, expand=True), (86, 380))
    pts = [(L + i * 24, 700 - int(90 * np.sin(i / 4.0)) - i * 16) for i in range(43)]
    d.line(pts, fill=(200, 60, 60), width=3)
    for p in pts[::4]:
        d.ellipse([p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4], fill=(200, 60, 60))
    d.rectangle([640, 150, 1160, 230], fill=BAND, outline=(150, 170, 200), width=2)
    d.line([640, 190, 1160, 190], fill=GRID, width=1)
    d.text((660, 172), "\\u78c1\\u901a\\u5bc6\\u96c6 (mT)", font=F(30), fill=INK)
    d.text((180, 110), "Fig. 1  Thermomagnetic response", font=F(26), fill=AXIS)
    d.text((760, 660), "T > 300 K (excluded)", font=F(24), fill=(150, 60, 60))
    return im


arr = np.asarray(make().convert("RGB"))
neg = []
orig = J._ring_pixels


def spy(img, box, pad=3):
    b = list(box)
    if len(b) == 4 and (b[2] < b[0] or b[3] < b[1]):
        neg.append(b)
    return orig(img, box, pad)


J._ring_pixels = spy
try:
    J.group_text(arr, min_h=8, max_h_frac=0.12)
except Exception as exc:
    print("CRASH %s: %s" % (type(exc).__name__, exc))
    sys.exit(3)
print("OK negative_boxes_seen=%d" % len(neg))
sys.exit(0)
'''


def probe_inputs(pkg, root):
    """EX1 的 case.json 不声明 terms.json —— 它必须被记成可选缺失，不是 missing。"""
    by = _ensure_cases(root)
    case = os.path.join(root, "d5", "case")
    os.makedirs(case, exist_ok=True)
    for f in ("task.md", "capability_scope.json", "font_rules.json", "original.png", "case.json"):
        src = os.path.join(by["EX1"], f)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(case, f))
    work = os.path.join(root, "d5", "work")
    out = os.path.join(root, "d5", "out")
    os.makedirs(out, exist_ok=True)
    _run([os.path.join(pkg, "scripts", "inspect_inputs.py"), "--input", case, "--work", work])
    ins = _load(os.path.join(work, "inputs.json"))
    _run([os.path.join(pkg, "scripts", "locate_text.py"), "--input", case, "--work", work])
    _run([os.path.join(pkg, "scripts", "plan_auto.py"), "--input", case, "--work", work])
    _run([os.path.join(pkg, "scripts", "redraw.py"), "--input", case, "--work", work, "--out", out])
    _run([os.path.join(pkg, "scripts", "verify.py"), "--input", case, "--work", work, "--out", out])
    _run([os.path.join(pkg, "scripts", "assemble.py"), "--input", case, "--work", work, "--out", out])
    res = _load(os.path.join(out, "result.json"))
    return {"missing": ins.get("missing") or [],
            "absent_optional": ins.get("absent_optional") or [],
            "uncertainty": res.get("uncertainty") or []}


# ------------------------------------------------------------------ 判定

def a_negative_normalised(run):
    """角点顺序反了 → 必须归一成真矩形、记 negative_box、图照出、不崩。"""
    ok = (run["redraw_rc"] == 0 and run["figure"] is True
          and "negative_box" in run["kinds"]
          and run["label0_status"] == "ok"
          and run["verify_status"] in ("ok", "partial")
          and run["no_degenerate_boxes"] is not None)
    detail = ("redraw_rc=%s figure=%s kinds=%s label0=%s verify=%s"
              % (run["redraw_rc"], run["figure"], run["kinds"], run["label0_status"],
                 run["verify_status"]))
    return ok, detail


def a_empty_skipped(run):
    """零面积/整体越界 → 只跳过该标签、记 empty_box、图照出、status=partial。"""
    ok = (run["redraw_rc"] == 0 and run["figure"] is True
          and "empty_box" in run["kinds"]
          and run["label0_status"] == "degenerate"
          and run["verify_status"] == "partial"
          and run["result_status"] == "partial"
          and run["result_figure"] == "figure.png"
          and any("empty_box" in u for u in run["uncertainty"]))
    detail = ("redraw_rc=%s figure=%s kinds=%s label0=%s verify=%s result=%s"
              % (run["redraw_rc"], run["figure"], run["kinds"], run["label0_status"],
                 run["verify_status"], run["result_status"]))
    return ok, detail


def a_empty_is_soft(run):
    """跳过标签是真缺陷但**不是硬停**：soft 检查在、hard 里没有、结果 partial。"""
    c = run["no_degenerate_boxes"]
    ok = (c is not None and c["severity"] == "soft" and c["ok"] is False
          and "no_degenerate_boxes" not in run["failed_hard"]
          and run["verify_status"] == "partial"
          and run["verify_rc"] == 0 and run["figure"] is True)
    detail = ("severity=%s check_ok=%s hard=%s soft=%s verify=%s rc=%s"
              % (c["severity"] if c else None, c["ok"] if c else None,
                 run["failed_hard"], run["failed_soft"], run["verify_status"], run["verify_rc"]))
    return ok, detail


def a_trigger_no_crash(run):
    """真实触发图：绝不能抛 negative dimensions，且不允许出现负宽高框。

    盯"负框数=0"而不是只盯"没崩"，因为两道防线互为冗余：只回退一道时不会崩，
    但负框会重新出现在 `_merge_horizontal` 的调用里，那就是缺陷复发。
    """
    ok = (run["rc"] == 0 and "CRASH" not in run["stdout"]
          and "OK negative_boxes_seen=0" in run["stdout"])
    detail = run["stdout"].strip().replace("\n", " | ") or run["stderr"].strip()[-200:]
    return ok, detail


def a_ring_tolerates_hostile_boxes(run):
    """`_ring_pixels` 面对角点反了/越界/零面积的框必须返回空数组，不许抛。"""
    ok = run["rc"] == 0 and run["stdout"].startswith("OK ")
    detail = run["stdout"].strip().replace("\n", " | ") or run["stderr"].strip()[-200:]
    return ok, detail


def a_unlocated_keeps_figure(run):
    """没有任何框线索 → 记 unlocated、图照出、链路不崩（这是 M1 的变异点）。"""
    ok = (run["redraw_rc"] == 0 and run["figure"] is True
          and run["label0_status"] == "unlocated"
          and run["verify_status"] in ("ok", "partial", "blocked"))
    detail = ("redraw_rc=%s figure=%s label0=%s verify=%s"
              % (run["redraw_rc"], run["figure"], run["label0_status"], run["verify_status"]))
    return ok, detail


def a_optional_not_missing(run):
    """未声明的 terms.json → 记 absent_optional、不进 missing、措辞是"可选"。"""
    ok = ("terms.json" not in run["missing"]
          and "terms.json" in run["absent_optional"]
          and not any(u.startswith("input file not provided: terms.json")
                      for u in run["uncertainty"])
          and any("optional input not part of this case: terms.json" in u
                  for u in run["uncertainty"]))
    detail = ("missing=%s absent_optional=%s unc=%s"
              % (run["missing"], run["absent_optional"], run["uncertainty"][:3]))
    return ok, detail


# ------------------------------------------------------------------ 变异表
#
# 每一条 = (被改的文件, 现在的新写法, 换回去的旧写法, 探针, 判定, 当初的症状)

MUTATIONS = {
    "M1": {
        "what": "resolved 元组形状：缺框/退化框的 bail-out 又变成 3 元组",
        "file": "scripts/redraw.py",
        "new": '            resolved.append((lb, None, "no_locatable_box", None, False, {}))',
        "old": '            resolved.append((lb, None, "no_locatable_box"))',
        "probe": ("unlocatable", None),
        "assert": a_unlocated_keeps_figure,
        "symptom": "零面积的框跳过时只 append 3 元组，后面按 6 元组解包 → "
                   "ValueError: not enough values to unpack (expected 6, got 3)，"
                   "figure.png 根本没生成，整条链路 blocked",
    },
    "M1b": {
        "what": "resolved 元组形状：退化框那一支的 3 元组",
        "file": "scripts/redraw.py",
        "new": '            resolved.append((lb, None, "degenerate_box", None, False, {}))',
        "old": '            resolved.append((lb, None, "degenerate_box"))',
        "probe": ("degenerate", "outside"),
        "assert": a_empty_skipped,
        "symptom": "整体越界的框跳过时同样解包失败 → 同上，产物为零",
    },
    "M2": {
        "what": "negative_box 归一：角点顺序反了不再归一",
        "file": "scripts/redraw.py",
        "new": """        raw = [int(v) for v in box]
        if raw[2] < raw[0] or raw[3] < raw[1]:
            degradations.append({"where": "redraw", "kind": "negative_box",
                                 "label_id": lb.get("id"), "box": raw,
                                 "action": "normalised to a real rectangle"})
            box = imagekit.norm_box(raw)
""",
        "old": "",
        "probe": ("degenerate", "negative"),
        "assert": a_negative_normalised,
        "symptom": "还原框角点顺序反了（x1 < x0）时既不归一也不记账："
                   "要么把负宽高直接递给 numpy 抛 negative dimensions，"
                   "要么悄悄按错误区域擦字",
    },
    "M3": {
        "what": "empty_box 跳过：零面积/越界框又直冲 numpy 切片",
        "file": "scripts/redraw.py",
        "new": """        if imagekit.safe_box(box, W, H) is None:
            degradations.append({"where": "redraw", "kind": "empty_box",
                                 "label_id": lb.get("id"), "box": [int(v) for v in box],
                                 "action": "label skipped; canvas size kept"})
            resolved.append((lb, None, "degenerate_box", None, False, {}))
            continue
""",
        "old": "",
        "probe": ("degenerate", "zero"),
        "assert": a_empty_skipped,
        "symptom": "零面积的框没被拦下 → numpy 切片抛 "
                   "ValueError: negative dimensions are not allowed（或空区域），"
                   "整条链路没有产物",
    },
    "M4": {
        "what": "退化框的硬度：no_degenerate_boxes 又被算成硬失败",
        "file": "scripts/verify.py",
        "new": """    degenerate = [l["id"] for l in labels if l.get("status") == "degenerate"]
    C.soft("no_degenerate_boxes", not degenerate,""",
        "old": """    degenerate = [l["id"] for l in labels if l.get("status") == "degenerate"]
    C.hard("no_degenerate_boxes", not degenerate,""",
        "probe": ("degenerate", "zero"),
        "assert": a_empty_is_soft,
        "symptom": "跳过一个退化标签被升级成硬失败 → status=blocked、verify rc=2、"
                   "assemble 拒绝声称成功：一个有瑕疵但可交的产物被换成白卷",
    },
    "M4b": {
        "what": "退化框的硬度：degenerate 被并进 labels_located 硬检查",
        "file": "scripts/verify.py",
        "new": '    unlocated = [l["id"] for l in labels if l.get("status") == "unlocated"]',
        "old": '    unlocated = [l["id"] for l in labels if l.get("status") in ("unlocated", "degenerate")]',
        "probe": ("degenerate", "outside"),
        "assert": a_empty_is_soft,
        "symptom": "退化框被当「没落到像素框」拦下 → labels_located 硬失败，"
                   "同样把可交产物换成 blocked",
    },
    "M5": {
        "what": "跳过标签的文字比对：没渲染的标签又被拿去比文字",
        "file": "scripts/verify.py",
        "new": """        if l.get("status") in ("unlocated", "degenerate"):
            continue
        old = l.get("old_text") or \"\"
""",
        "old": """        old = l.get("old_text") or \"\"
""",
        "probe": ("degenerate", "zero"),
        "assert": a_empty_skipped,
        "symptom": "被跳过的标签没有渲染文本，却被拉去和 task.md 比对 → "
                   "text_matches_input 硬失败，verify rc=2、result blocked",
    },
    "M6": {
        "what": "terms.json 的可选性：未声明的可选输入又被报成 missing",
        "file": "scripts/inspect_inputs.py",
        "new": """        elif declared and name not in declared:
            report["absent_optional"].append(name)
""",
        "old": "",
        "probe": ("inputs", None),
        "assert": a_optional_not_missing,
        "symptom": "四个真实 case 里三个不带 terms.json（契约写明可选），"
                   "它却被无条件报成 missing → 每个 result.json 都挂一条假告警",
    },
    "M7": {
        "what": "uncertainty 的措辞：可选缺失又被写成 input file not provided",
        "file": "scripts/assemble.py",
        "new": """    for opt in (inputs.get("absent_optional") or []):
        uncertainty.append("optional input not part of this case: %s" % opt)
""",
        "old": "",
        "probe": ("inputs", None),
        "assert": a_optional_not_missing,
        "symptom": "可选输入虽然不再算 missing，但两侧都不记 → 读者既看不到它缺席，"
                   "也分不清「本例不需要」和「该给却没给」",
    },
    "M8": {
        "what": "真实负宽高触发（回归）：两道防线都回退 = 原始代码，必须精确复现崩溃",
        "file": "scripts/imagekit.py",
        # 修 bug 用了两道**互为冗余**的防线：调用点改用 union_box、被调用方自己
        # norm_box。只回退其中一道并不会崩（另一道兜住了）—— 实测确认过：
        #   只回退调用点 → 负框出现但被 norm_box 收掉，不崩
        #   只回退被调用方 → union_box 已排好序，负框根本到不了
        # 两条都回退才是原始代码，才复现得出那个 ValueError。所以这一条用多编辑。
        "transform": lambda t: _revert_ring_norm(_revert_join_to_old(t)[0]),
        "probe": ("trigger", None),
        "assert": a_trigger_no_crash,
        "symptom": "报告里那条最重的 bug：[o.x0, o.y0, b.x1, b.y1] 拼框时 b 在 o 左边，"
                   "宽为负 → np.ones 抛 ValueError: negative dimensions are not allowed，"
                   "locate_text.py 第 2 步就崩，后面 5 步全废",
    },
    "M8b": {
        "what": "第一道防线：拼框重新走 [o.x0, o.y0, b.x1, b.y1]（负框会重新被拼出来）",
        "file": "scripts/imagekit.py",
        "transform": lambda t: _revert_join_to_old(t),
        "probe": ("trigger", None),
        "assert": a_trigger_no_crash,
        "symptom": "同一个拼框假设（b 必须在 o 右边）没走 union_box → 负宽高框"
                   "重新出现在 _merge_horizontal 里（下游 norm_box 兜住，所以不会崩；"
                   "断言因此盯『负框数必须为 0』，而不是只盯『没崩』）",
    },
    "M8c": {
        "what": "第二道防线：_ring_pixels 自己不做归一与空框拒绝",
        "file": "scripts/imagekit.py",
        "transform": lambda t: _revert_ring_norm(t),
        "probe": ("unit_ring", None),
        "assert": a_ring_tolerates_hostile_boxes,
        "symptom": "imagekit.py:723-727 原样：`x0, y0, x1, y1 = box` 不归一，"
                   "`np.ones((y1-y0, x1-x0))` 对反框抛 "
                   "ValueError: negative dimensions are not allowed",
    },
}


# ------------------------------------------------------------------ 主流程

def _revert_join_to_old(text):
    """把所有 `union_box([o...],[b...])` 拼框回退成旧的 `[o.x0, o.y0, b.x1, b.y1]`。

    两处调用点的缩进不同，逐字面量写死很脆；这里按结构匹配：只要一行是
    `img, union_box([o...],` 且下一行是 `[b...]), 4))`，就把两行合并成旧写法
    （缩进沿用该行自身）。返回 (新文本, 改动处数)。
    """
    lines = text.splitlines(keepends=True)
    out, i, n = [], 0, 0
    while i < len(lines):
        ln = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if ("img, union_box([o[" in ln
                and '[b["x0"], b["y0"], b["x1"], b["y1"]]), 4))' in nxt):
            indent = ln[:len(ln) - len(ln.lstrip())]
            out.append(indent + 'img, [o["x0"], o["y0"], b["x1"], b["y1"]], 4))\n')
            n += 1
            i += 2
            continue
        out.append(ln)
        i += 1
    if n == 0:
        raise RuntimeError("没找到任何 union_box 拼框调用点：代码变了，变异表要跟着改")
    return "".join(out), n


def _revert_ring_norm(text):
    """把 `_ring_pixels` 的归一与空框拒绝回退成原始的 `x0, y0, x1, y1 = box`。"""
    new = """    x0, y0, x1, y1 = norm_box(box)
    ox0, oy0 = max(0, x0 - pad), max(0, y0 - pad)
    ox1, oy1 = min(W, x1 + pad), min(H, y1 + pad)
    if ox1 <= ox0 or oy1 <= oy0:
        return np.zeros((0, 3), np.uint8)
"""
    old = """    x0, y0, x1, y1 = box
    ox0, oy0 = max(0, x0 - pad), max(0, y0 - pad)
    ox1, oy1 = min(W, x1 + pad), min(H, y1 + pad)
"""
    if text.count(new) != 1:
        raise RuntimeError("_ring_pixels 的归一写法变了（找到 %d 处）：变异表要跟着改"
                           % text.count(new))
    return text.replace(new, old, 1), 1


def build_mutant(src_pkg, spec, dest):
    """把包拷一份，按变异表把新写法换回旧写法。

    spec 三选一：
      ("new", "old")           单条字面替换
      ("edits", [(new, old)…]) 多条字面替换 —— 用于两道防线互为冗余、必须一起回退
      ("transform", fn)        结构化回退（缩进不一致时用）
    """
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(src_pkg, dest)
    path = os.path.join(dest, spec["file"])
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if "transform" in spec:
        text, _n = spec["transform"](text)
    else:
        for new, old in (spec.get("edits") or [(spec["new"], spec["old"])]):
            if new not in text:
                raise RuntimeError("变异点没找到（%s）：代码变了，变异表要跟着改\n---\n%s"
                                   % (spec["file"], new[:200]))
            if text.count(new) != 1:
                raise RuntimeError("变异点在 %s 里出现 %d 次，无法唯一定位"
                                   % (spec["file"], text.count(new)))
            text = text.replace(new, old, 1)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return dest


PROBES = {"degenerate": probe_degenerate, "trigger": probe_trigger,
          "inputs": probe_inputs, "unlocatable": probe_unlocatable,
          "unit_ring": probe_unit_ring}

#: probes that only need the package and a scratch dir (no box/shape key)
_TWO_ARG_PROBES = {"trigger", "inputs", "unlocatable", "unit_ring"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="变异测试：把代码改回旧行为，断言必须变红")
    ap.add_argument("--only", default=None, help="只跑指定变异，逗号分隔")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    want = [m.strip() for m in (a.only or "").split(",") if m.strip()] or list(MUTATIONS)
    root = tempfile.mkdtemp(prefix="g04-mut-")
    results = []
    baseline = {}

    def run_probe(pkg, kind, key, tag):
        fn = PROBES[kind]
        d = os.path.join(root, tag)
        os.makedirs(d, exist_ok=True)
        # probe_trigger / probe_inputs take (pkg, root); the rest take (pkg, key, root)
        return fn(pkg, d) if kind in _TWO_ARG_PROBES else fn(pkg, key, d)

    for mid in want:
        spec = MUTATIONS[mid]
        kind, key = spec["probe"]
        bkey = (kind, key)
        if bkey not in baseline:
            baseline[bkey] = run_probe(PKG, kind, key, "pristine")
        base_ok, base_detail = spec["assert"](baseline[bkey])

        mutant_pkg = build_mutant(PKG, spec, os.path.join(root, "mutant-" + mid))
        mrun = run_probe(mutant_pkg, kind, key, "mutant-" + mid)
        mut_ok, mut_detail = spec["assert"](mrun)

        caught = base_ok and not mut_ok
        results.append({
            "id": mid, "what": spec["what"], "symptom": spec["symptom"],
            "pristine_assert_passed": base_ok, "pristine_detail": base_detail,
            "mutant_assert_passed": mut_ok, "mutant_detail": mut_detail,
            "caught": caught,
        })
        print("=" * 78)
        print("[%s] %s" % ("CAUGHT" if caught else "MISSED", mid) + "  " + spec["what"])
        print("   症状    ：%s" % spec["symptom"])
        print("   原包    ：断言 %s —— %s" % ("PASS" if base_ok else "FAIL", base_detail))
        print("   旧行为  ：断言 %s —— %s" % ("PASS" if mut_ok else "FAIL", mut_detail))
        if not caught:
            print("   ⚠ 这个变异没被抓住：新断言是摆设，得修断言或修代码")

    bad = [r["id"] for r in results if not r["caught"]]
    report = {"schema": "g04-label-surgery-mutation/v1", "mutations": len(results),
              "caught": len(results) - len(bad), "missed": bad, "items": results}
    if a.json:
        target = os.path.abspath(a.json)
        if target.startswith(os.path.abspath(PKG) + os.sep):
            target = os.path.join(tempfile.gettempdir(), os.path.basename(a.json))
            print("[note] 变异报告不写进包内，改写到 %s" % target)
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"mutations": report["mutations"], "caught": report["caught"],
                      "missed": bad}, ensure_ascii=False))
    shutil.rmtree(root, ignore_errors=True)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
