#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""聊天截图 OCR 草稿工具（可选）。

调用本机 tesseract 提起图片文字，方便对照原图转写。
没装 tesseract 也不影响本技能：直接用 read_image 看图转写更准。

安装：
    apt-get update && apt-get install -y tesseract-ocr tesseract-ocr-chi-sim

用法：
    python3 ocr.py 图片1.png 图片2.jpg -o ocr_draft
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="聊天截图 OCR（草稿）")
    ap.add_argument("images", nargs="+")
    ap.add_argument("-o", "--out", default="ocr_draft", help="输出目录")
    ap.add_argument("-l", "--lang", default="chi_sim+eng", help="tesseract 语言包")
    args = ap.parse_args()

    tess = shutil.which("tesseract")
    if not tess:
        print("本机没有 tesseract。可以安装：", file=sys.stderr)
        print("  apt-get update && apt-get install -y tesseract-ocr tesseract-ocr-chi-sim",
              file=sys.stderr)
        print("不装也行：直接用 read_image 看图转写（推荐，气泡归属和时间更准）。", file=sys.stderr)
        return 1

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    for idx, img in enumerate(args.images, 1):
        p = Path(img)
        if not p.exists():
            print(f"跳过（不存在）：{p}", file=sys.stderr)
            continue
        base = outdir / f"{idx:02d}-{p.stem}"
        r = subprocess.run(
            [tess, str(p), str(base), "-l", args.lang, "--psm", "6"],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            print(f"OCR 失败：{p.name}\n{r.stderr}", file=sys.stderr)
            continue
        txt = Path(str(base) + ".txt")
        print(f"--- {p.name} ---")
        print(txt.read_text(encoding="utf-8", errors="replace").strip())
        print()
    print("OCR 只是草稿：说话人（左右气泡）、时间、表情要对照原图校正，再整成『昵称: 内容』。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
