#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate demo_chart.png for the chartparse interface example (stdlib only).

Usage:
  python make_demo_png.py --out /tmp/demo_chartparse/demo_chart.png
"""
import argparse
import os
import struct
import zlib


def save_png(path, w, h, pixel_fn):
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            row += bytes(pixel_fn(x, y))
        rows.append(bytes(row))
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    open(path, "wb").write(png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="demo_chart.png")
    args = ap.parse_args()
    BLACK, RED, BLUE, WHITE = (20, 20, 20), (220, 50, 47), (40, 90, 200), (255, 255, 255)

    def px(x, y):
        if y in (20, 200) and 40 <= x <= 280:
            return BLACK
        if x in (40, 280) and 20 <= y <= 200:
            return BLACK
        for (cx, cy), col in [((160, 110), RED), ((240, 70), BLUE)]:
            if (x - cx) ** 2 + (y - cy) ** 2 <= 25:
                return col
        return WHITE
    save_png(args.out, 320, 240, px)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
