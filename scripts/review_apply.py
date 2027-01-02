#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 LLM 的逐条复核结果（review.json）并入分析结果并重算报告。

用法：
    python3 review_apply.py <out_dir> <review.json>

review.json 格式（由执行 skill 的模型读完 review_tasks.json 后写出）：
    [{"id": "signal-123", "label": "玩笑", "reason": "下一句 TA 自己说『逗你的』"}]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from analyze import (  # noqa: E402
    CLAIM_WEIGHTS,
    clamp,
    one_liner_for,
    profile_for,
    score_from_components,
    status_for,
    update_history_record,
)
from render import build_card, redact_data, render_report, share_text  # noqa: E402

BUCKETS = {"明确好感": "strong", "玩笑": "joke", "普通相处": "ambiguous", "不确定": "uncertain"}


def _signal_idx(task: dict) -> int | None:
    try:
        return int(task["id"].split("-", 1)[1])
    except (KeyError, IndexError, ValueError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="并入 LLM 复核结果并重算")
    ap.add_argument("out_dir", help="analyze.py 的输出目录")
    ap.add_argument("review", help="review.json 路径")
    args = ap.parse_args()

    out = Path(args.out_dir)
    a_path = out / "analysis.json"
    t_path = out / "review_tasks.json"
    if not a_path.exists() or not t_path.exists():
        print("输出目录里缺少 analysis.json 或 review_tasks.json。", file=sys.stderr)
        return 2
    data = json.loads(a_path.read_text(encoding="utf-8"))
    tasks_doc = json.loads(t_path.read_text(encoding="utf-8"))
    tasks = tasks_doc.get("tasks", [])
    by_id = {t["id"]: t for t in tasks}

    try:
        review = json.loads(Path(args.review).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"读不了 review.json：{e}", file=sys.stderr)
        return 2
    if isinstance(review, dict) and isinstance(review.get("reviews"), list):
        review = review["reviews"]
    if not isinstance(review, list):
        print("review.json 需要是 JSON 数组。", file=sys.stderr)
        return 2

    valid: dict[str, tuple[str, str]] = {}
    problems: list[str] = []
    for k, item in enumerate(review):
        if not isinstance(item, dict):
            problems.append(f"第 {k + 1} 条不是对象")
            continue
        tid = item.get("id")
        label = item.get("label")
        reason = str(item.get("reason") or "").strip()
        if tid not in by_id:
            problems.append(f"未知 id：{tid}")
            continue
        if label not in by_id[tid]["labels"]:
            problems.append(f"{tid} 的 label 不在允许列表：{label}")
            continue
        if not reason:
            problems.append(f"{tid} 缺 reason")
            continue
        if tid in valid:
            problems.append(f"{tid} 重复，取第一条")
            continue
        valid[tid] = (label, reason)

    if not valid:
        print("没有可用的复核结果。", file=sys.stderr)
        for p in problems[:10]:
            print(" -", p, file=sys.stderr)
        return 1

    baseline = out / "analysis.baseline.json"
    if not baseline.exists():
        baseline.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 逐条应用
    for tid, (label, reason) in valid.items():
        task = by_id[tid]
        kind = task["kind"]
        if kind == "claim":
            k = task.get("claim_index")
            if k is None:
                try:
                    k = int(tid.split("-", 1)[1])
                except (IndexError, ValueError):
                    continue
            cl = data["claims"][k]
            cl["verdict"] = label
            # 否定主张判错是低估好感，不是自作多情，复核后权重也不升高
            cl["weight"] = (None if label == "无法核实" else 0.0) \
                if cl.get("negated") else CLAIM_WEIGHTS.get(label)
            cl["note"] = "【LLM 复核】" + reason

        elif kind == "signal":
            idx = _signal_idx(task)
            sig = data["their_signals"]
            target = None
            for b in ("strong", "joke", "ambiguous", "uncertain"):
                for r in sig.get(b, []):
                    if r.get("idx") == idx:
                        target = r
                        break
                if target:
                    break
            if target is None:
                problems.append(f"{tid}：找不到对应信号")
                continue
            new_bucket = BUCKETS[label]
            for b in ("strong", "joke", "ambiguous", "uncertain"):
                sig[b] = [r for r in sig.get(b, []) if r.get("idx") != idx]
            sig.setdefault(new_bucket, []).append(target)

        elif kind == "polite":
            _, f, t = tid.split("-")
            if label == "正常互动":
                data["polite_misread"] = [
                    p for p in data.get("polite_misread", [])
                    if not (p["from"].get("idx") == int(f) and p["to"].get("idx") == int(t))
                ]

        elif kind == "joke":
            _, f, t = tid.split("-")
            if label == "正常打趣":
                data["joke_taken"] = [
                    p for p in data.get("joke_taken", [])
                    if not (p["from"].get("idx") == int(f) and p["to"].get("idx") == int(t))
                ]

        elif kind == "overread":
            idx = _signal_idx(task)
            if label == "有依据":
                data["overread"] = [r for r in data.get("overread", []) if r.get("idx") != idx]

        elif kind == "mutual":
            idx = _signal_idx(task)
            if label == "正常表达":
                data["mutual"] = [r for r in data.get("mutual", []) if r.get("idx") != idx]

    # ---- 重新汇总计数
    sig = data["their_signals"]
    strong = bool(sig.get("strong"))
    joke_strong = bool(sig.get("joke"))
    them_status, them_view = status_for(strong, joke_strong)
    rel = data["relationship"]
    rel["them_joined"] = strong
    rel["them_status"] = them_status
    rel["them_view"] = them_view
    rel["participants"] = int(rel["me_joined"]) + (1 if strong else 0)

    c = data["counts"]
    over_idx = {r["idx"] for r in data.get("overread", []) if "idx" in r}
    mut_idx = {r["idx"] for r in data.get("mutual", []) if "idx" in r}
    brain = over_idx | mut_idx
    m_count = data["messages"]["me"]
    density = len(brain) / max(1, m_count) * 100
    c["misread"] = len(data.get("polite_misread", []))
    c["joke_taken"] = len(data.get("joke_taken", []))
    c["mutual"] = len(data["mutual"])
    c["overread"] = len(data["overread"])
    c["brain"] = len(brain)
    c["brain_density_per100"] = round(density, 2)

    comp = data["index"]["components"]
    comp["brain_density"] = round(clamp(density / 5.0), 4)
    comp["polite_misread_rate"] = round(clamp(c["misread"] / c["polite"]), 4) if c["polite"] else None
    pool = [cl["weight"] for cl in data["claims"] if cl.get("weight") is not None]
    comp["claim_hallucination_rate"] = round(sum(pool) / len(pool), 4) if pool else None

    score, factor, weights = score_from_components(comp, strong, rel["me_joined"])
    data["index"]["value"] = score
    data["index"]["reciprocal_factor"] = factor
    data["index"]["weights"] = weights
    data["one_liner"] = one_liner_for(score, strong, rel["me_joined"])
    data["profile"] = profile_for(comp, weights, score, strong, rel["me_joined"])

    items = []
    for tid in (t["id"] for t in tasks):
        if tid in valid:
            label, reason = valid[tid]
            items.append({"id": tid, "kind": by_id[tid]["kind"], "label": label, "reason": reason})
    data["review"] = {
        "applied": True,
        "count": len(items),
        "unreviewed": len(tasks) - len(items),
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    data["review_items"] = items
    data["meta"]["review_applied"] = True
    data["meta"]["review_count"] = len(items)

    if data.get("comparison"):
        data["comparison"]["delta"] = round(score - data["comparison"]["prev_index"], 2)
    if data.get("history_series"):
        data["history_series"][-1]["index"] = score
    if data.get("history"):
        update_history_record(data["history"]["file"], data["history"]["id"], data)

    (out / "analysis.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    view = redact_data(data) if data["meta"].get("redact") else data
    if data["meta"].get("redact"):
        (out / "analysis.redacted.json").write_text(
            json.dumps(view, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    (out / "report.md").write_text(render_report(view), encoding="utf-8")
    (out / "card.html").write_text(build_card(view), encoding="utf-8")
    (out / "share.txt").write_text(share_text(view), encoding="utf-8")

    print(f"已并入 {len(items)} 条 LLM 复核（未复核 {len(tasks) - len(items)} 条）")
    print(f"复核后指数：{score:.2f}%")
    print(f"恋爱参与人数：{rel['participants']}/2（{them_status}）")
    cc = data["counts"]
    print(f"复核后：礼貌当关心 {cc['misread']} 次 ／ 玩笑当暗示 {cc['joke_taken']} 次 ／ "
          f"双向奔赴 {cc['mutual']} 条 ／ 内心戏 {cc['overread']} 条")
    if problems:
        print(f"忽略的问题 {len(problems)} 条：" + "；".join(problems[:5]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
