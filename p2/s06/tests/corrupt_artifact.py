#!/usr/bin/env python3
"""corrupt_artifact.py —— **故意把产物改坏**的注入工具（自检/复核用）。

每题一个子命令，每个都产出一种"检查项应当失败"的坏产物：

    pillow    用 PIL 重存：改 dpi 标签 / 换压缩 / 换色彩模式 / 改像素尺寸
    font3     PDF 用 Type3 字体（不生成 /FontFile*）—— 嵌入要求应当失败
    rasterpdf 把页面渲成位图再塞回 PDF（整页栅格）—— 矢量保留应当失败
    oversize  在原文件后追加填充字节，把大小顶到限制之上
    collide   把样例目录里的 figure_a.ext 复制成 figure_b.ext（指向同一个文件）
    truncate  截掉文件尾部若干字节（我知道你叫什么名字 —— 保留名字但内容坏掉）

用法：
    python tests/corrupt_artifact.py pillow --in a.tiff --out b.tiff --dpi 72
    python tests/corrupt_artifact.py font3 --in a.pdf --out b.pdf
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys


def cmd_pillow(a):
    from PIL import Image
    im = Image.open(a.src)
    im.load()
    dpi = float(a.dpi) if a.dpi else None
    if a.scale and a.scale != 1.0:
        im = im.resize((max(1, int(im.width * a.scale)), max(1, int(im.height * a.scale))),
                       Image.NEAREST)
    if a.mode:
        im = im.convert(a.mode)
    kw = {}
    if a.compression:
        kw["compression"] = a.compression
    if dpi:
        kw["dpi"] = (dpi, dpi)
        im.save(a.out, **kw)
    elif kw:
        im.save(a.out, **kw)
    else:
        im.save(a.out)
    print(f"wrote {a.out} mode={im.mode} size={im.size} dpi={dpi} comp={a.compression}")
    return 0


def cmd_font3(a):
    """用 pdf.fonttype=3（内置 Type3 字体，不写 /FontFile*）重存一份同内容 PDF。"""
    import json
    import runpy
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["pdf.fonttype"] = 3
    matplotlib.rcParams["ps.fonttype"] = 3
    ns = runpy.run_path(a.figure_script)
    fig = ns["make_figure"]()
    import matplotlib.pyplot as plt
    dense = None
    if a.dense:
        fig.savefig(a.out, dpi=72)
    else:
        fig.savefig(a.out)
    plt.close(fig)
    print(f"wrote {a.out} (pdf.fonttype=3, no /FontFile*)")
    return 0


def cmd_rasterpdf(a):
    """把原 PDF 每页渲成位图，再作为整页图像写进新 PDF —— 保留矢量应当失败。"""
    import pymupdf
    src = pymupdf.open(a.src)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=150)
        rect = page.rect
        new = out.new_page(width=rect.width, height=rect.height)
        new.insert_image(rect, stream=pix.tobytes("png"))
    src.close()
    tmp = a.out + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    out.save(tmp)
    out.close()
    os.replace(tmp, a.out)      # 原子替换：避免"目标还被占用/权限不足"
    print(f"wrote {a.out} (整页位图，无矢量路径)")
    return 0


def cmd_oversize(a):
    with open(a.src, "rb") as f:
        data = f.read()
    pad = b"\x00" * int(a.pad)
    if (a.kind or "tiff") == "tiff":
        with open(a.out, "wb") as f:
            f.write(data + pad)
    else:
        with open(a.out, "wb") as f:
            f.write(data + pad)
    print(f"wrote {a.out} (+{len(pad)} 字节填充)")
    return 0


def cmd_collide(a):
    """两个要求文件名指向同一份文件的拷贝 —— 交付完整性检查应当失败。"""
    os.makedirs(a.dir, exist_ok=True)
    shutil.copyfile(a.src, os.path.join(a.dir, a.name_a))
    shutil.copyfile(a.src, os.path.join(a.dir, a.name_b))
    print(f"wrote {a.dir}/{a.name_a} 与 {a.name_b}（同一份内容）")
    return 0


def cmd_truncate(a):
    with open(a.src, "rb") as f:
        data = f.read()
    keep = int(len(data) * (1 - a.fraction))
    with open(a.out, "wb") as f:
        f.write(data[:keep])
    print(f"wrote {a.out} (保留 {keep}/{len(data)} 字节)")
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="把产物故意改坏（自检注入用）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pillow")
    p.add_argument("--in", dest="src", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--dpi", default=None)
    p.add_argument("--scale", type=float, default=None)
    p.add_argument("--mode", default=None)
    p.add_argument("--compression", default=None)
    p.set_defaults(fn=cmd_pillow)

    p = sub.add_parser("font3")
    p.add_argument("--figure-script", dest="figure_script", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--dense", action="store_true")
    p.set_defaults(fn=cmd_font3)

    p = sub.add_parser("rasterpdf")
    p.add_argument("--in", dest="src", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_rasterpdf)

    p = sub.add_parser("oversize")
    p.add_argument("--in", dest="src", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--pad", default="400000")
    p.add_argument("--kind", default="tiff")
    p.set_defaults(fn=cmd_oversize)

    p = sub.add_parser("collide")
    p.add_argument("--in", dest="src", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--name-a", dest="name_a", required=True)
    p.add_argument("--name-b", dest="name_b", required=True)
    p.set_defaults(fn=cmd_collide)

    p = sub.add_parser("truncate")
    p.add_argument("--in", dest="src", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--fraction", type=float, default=0.5)
    p.set_defaults(fn=cmd_truncate)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
