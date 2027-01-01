#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查看复诊历史：每次分析的指数曲线与最近记录。

用法：
    python3 history.py [--history-dir DIR] [--pair "我→对方"] [--limit 20]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from analyze import default_history_dir, load_history_records  # noqa: E402

BLOCKS = "▁▂▃▄▅▆▇█"


def _index_of(record: dict) -> float:
    """记录里的指数；手动改坏 records.jsonl 时按 0 处理，不崩。"""
    try:
        return float(record.get("index", 0))
    except (TypeError, ValueError):
        return 0.0


def sparkline(values: list[float]) -> str:
    if not values:
        return ""
    lo, hi = min(values), max(values)
    if hi == lo:
        return "▄" * len(values)
    out = []
    for v in values:
        i = int((v - lo) / (hi - lo) * (len(BLOCKS) - 1))
        out.append(BLOCKS[max(0, min(len(BLOCKS) - 1, i))])
    return "".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="查看自作多情复诊历史")
    ap.add_argument("--history-dir", help="历史目录（默认同 analyze.py）")
    ap.add_argument("--pair", help="只看某一对，如 '我→对方'")
    ap.add_argument("--limit", type=int, default=20, help="每对最多显示最近多少次（至少 1）")
    args = ap.parse_args()
    if args.limit < 1:
        ap.error("--limit 至少为 1")

    hdir = Path(args.history_dir) if args.history_dir else default_history_dir()
    recs = load_history_records(hdir / "records.jsonl")
    if args.pair:
        recs = [r for r in recs if r.get("key") == args.pair]
    if not recs:
        print(f"（{hdir} 里没有历史记录）")
        return 0

    groups: dict[str, list[dict]] = {}
    for r in recs:
        groups.setdefault(str(r.get("key", "?")), []).append(r)

    for key, rs in groups.items():
        rs = rs[-args.limit:]
        vals = [_index_of(r) for r in rs]
        print(f"■ {key}（{len(rs)} 次）")
        print("  " + sparkline(vals) + "  " + " → ".join(f"{v:.1f}%" for v in vals))
        for r, v in list(zip(rs, vals))[-5:]:
            mark = " ✔复核" if r.get("reviewed") else ""
            print(f"  {r.get('time', '?')}  {v:.2f}%  "
                  f"n={r.get('n', '?')}  days={r.get('days', '?')}  "
                  f"参与={r.get('participants', '?')}/2{mark}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
