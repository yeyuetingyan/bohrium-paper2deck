#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可选依赖的软导入 + 降级登记。

★ 平台把案例跑在容器里，容器里到底有没有 `pymupdf` / `Pillow` / `python-pptx` /
  WPS COM，我们**不知道**。模块顶层裸写 `import pymupdf`，缺库时整个脚本会崩在
  import 行上 —— 连"我做不到"这句话都说不出来，`result.json` 里更是一个字都不会提。

  这里的规则：
    1. 能 import 就正常走；
    2. import 不到就登记一条 `degraded`（库名 + 异常原文 + 影响），**不抛**，
       由调用方决定是走备用路径还是打印 `status=not_available` 并以 3 退出；
    3. 每份脚本的 JSON 输出都要带 `degraded`，`make_result.py` 会把它汇进
       `result.json` 的 `uncertainty` —— 降级**必须留痕**，不许静默，也不许假装验过。

用法：
    import _deps
    pymupdf = _deps.require("pymupdf")                 # 拿不到返回 None
    PIL = _deps.require("PIL", attrs=("Image",))       # 连子模块一起校验
    print(json.dumps({"status": "not_available", "degraded": _deps.degraded()}))
"""
from __future__ import annotations

import importlib

MISSING = []


def add(library, reason, impact):
    """登记一条降级（按 library+reason 去重）。

    ★ 必须去重：`build_deck` 会 `from check_deck import para_need`，`check_deck` 又会
      `from build_deck import wrap_count` —— 两个模块各登记一次"缺 python-pptx"，
      报告里就出现三条一模一样的降级，读者会以为坏了三次。
    """
    for m in MISSING:
        if m.get("library") == library and m.get("reason") == reason:
            return
    MISSING.append({"library": library, "reason": reason, "impact": impact})


def require(name, attrs=()):
    """导入可选依赖；失败返回 None 并登记降级（不抛异常）。"""
    try:
        mod = __import__(name)
        for a in attrs:
            # ★ 用 import_module 而不是 getattr：`import PIL` 之后 `PIL.Image` **还没有**
            #   （子模块要单独 import 才挂上），getattr 会误判成"库缺了"，
            #   于是在本机把 Pillow 当成不存在，白白降级。
            sub = importlib.import_module(name + "." + a)
            setattr(mod, a, sub)
        return mod
    except Exception as e:                      # ImportError，或依赖自身初始化失败
        add(name, "%s: %s" % (type(e).__name__, e),
            "该能力降级；相关判据记为**未核**（不是通过），"
            "需在目标环境补齐依赖后重跑")
        return None


def note(library, reason, impact):
    """登记一条非 import 类降级（例如"有库但某个子功能用不了"）。"""
    add(library, reason, impact)


def degraded():
    """当前进程里登记过的降级项（拷贝，别让调用方改内部状态）。"""
    return [dict(m) for m in MISSING]
