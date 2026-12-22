#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate minimal_chart.png for examples/minimal (stdlib only).

Example input generator, not a formal case asset. Usage:
  python make_minimal_png.py --out /tmp/minimal-chart/minimal_chart.png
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
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="minimal_chart.png")
    args = ap.parse_args()
    BLACK, RED, WHITE = (20, 20, 20), (220, 50, 48), (255, 255, 255)

    def px(x, y):
        if y in (40, 280) and 60 <= x <= 440:
            return BLACK
        if x in (60, 440) and 40 <= y <= 280:
            return BLACK
        for cx, cy in ((140, 200), (300, 120)):
            if (x - cx) ** 2 + (y - cy) ** 2 <= 25:
                return RED
        return WHITE

    save_png(args.out, 480, 320, px)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
