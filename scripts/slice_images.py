#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把很长的聊天截图切成适合看图的多张，带重叠，方便逐张 read_image + 转写。

用法：
    python3 slice_images.py 长截图.png -o /tmp/zizuo-duoqing/slices
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="长截图切片")
    ap.add_argument("images", nargs="+")
    ap.add_argument("-o", "--out", default="image_slices", help="输出目录")
    ap.add_argument("--max-height", type=int, default=2200, help="每片最大高度（像素）")
    ap.add_argument("--overlap", type=int, default=140, help="相邻切片重叠（像素）")
    args = ap.parse_args()

    try:
        from PIL import Image
    except ImportError:
        print("需要 Pillow：python3 -m pip install Pillow", file=sys.stderr)
        return 1

    if args.max_height <= args.overlap:
        print("--max-height 必须大于 --overlap。", file=sys.stderr)
        return 2
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    step = args.max_height - args.overlap

    for k, img in enumerate(args.images, 1):
        p = Path(img)
        if not p.exists():
            print(f"跳过（不存在）：{p}", file=sys.stderr)
            continue
        with Image.open(p) as im:
            w, h = im.size
            if h <= args.max_height:
                dst = outdir / f"{k:02d}-{p.stem}{p.suffix.lower()}"
                im.save(dst)
                print(f"{dst}\t{w}x{h}\t原图")
                continue
            y = 0
            part = 0
            while y < h:
                part += 1
                bottom = min(h, y + args.max_height)
                dst = outdir / f"{k:02d}-{p.stem}-{part:02d}{p.suffix.lower()}"
                im.crop((0, y, w, bottom)).save(dst)
                print(f"{dst}\t{w}x{bottom - y}\ty={y}")
                if bottom >= h:
                    break
                y += step
            print(f"（{p.name} → {part} 张，重叠 {args.overlap}px；逐张 read_image 转写并拼接）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
