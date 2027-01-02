#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""不给感情做担保，只给脚本做自测。

运行：python3 selftest.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_DIR / "scripts"
DEMO = SKILL_DIR / "examples" / "demo.txt"
PY = sys.executable


def run(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    full_env = {**os.environ, **env} if env else None
    r = subprocess.run([PY, *args], cwd=str(cwd), capture_output=True, text=True, env=full_env)
    if r.returncode != 0:
        raise AssertionError(f"命令失败: {' '.join(args)}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
    return r


def analyze(out_jsonl: Path, out_dir: Path, *extra: str, cwd: Path) -> subprocess.CompletedProcess:
    return run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "林晚",
                "--out", str(out_dir), "--no-history", *extra], cwd)


def test_normalize_formats(tmp: Path) -> None:
    cases = {
        "wechat_header.txt": (
            "2024-05-01 10:00:00 小明\n你好\n\n2024-05-01 10:01:00 小红\n你好呀\n",
            [("小明", "你好"), ("小红", "你好呀")],
        ),
        "name_first.txt": (
            "小明 2024/05/01 10:00:00\n在吗\n小红 2024/05/01 10:01:00\n在\n",
            [("小明", "在吗"), ("小红", "在")],
        ),
        "inline.txt": (
            "[2024-05-01 10:00] 小明: 第一句\n[2024-05-01 10:01] 小红：第二句\n",
            [("小明", "第一句"), ("小红", "第二句")],
        ),
        "qq.txt": (
            "2024-05-01 10:00:00 小明(123456)\n在吃什么\n\n"
            "2024-05-01 10:01:00 小红（654321）\n吃了\n",
            [("小明", "在吃什么"), ("小红", "吃了")],
        ),
        "dialog.txt": (
            "我: 早安\n对方: 早\n[2024-05-01 08:00] 我: 想你了\n",
            [("我", "早安"), ("对方", "早"), ("我", "想你了")],
        ),
    }
    for name, (raw, expected) in cases.items():
        p = tmp / name
        p.write_text(raw, encoding="utf-8")
        out = tmp / (name + ".jsonl")
        run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
        msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
        got = [(m["speaker"], m["text"]) for m in msgs]
        assert got == expected, f"{name}: {got} != {expected}"
        assert any(m["ts"] and m["ts"].startswith("2024-05-01") for m in msgs), (name, msgs)


def test_json(tmp: Path) -> None:
    data = {"messages": [
        {"timestamp": 1714536000000, "sender": "小明", "content": "早"},
        {"timestamp": "2024-05-01 12:01:00", "sender": "小红", "content": "早呀"},
    ]}
    p = tmp / "chat.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    out = tmp / "chat.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert len(msgs) == 2 and msgs[0]["speaker"] == "小明" and msgs[1]["text"] == "早呀"


def test_demo(tmp: Path) -> None:
    out_jsonl = tmp / "demo.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "out"
    analyze(out_jsonl, out_dir, cwd=tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    report = (out_dir / "report.md").read_text(encoding="utf-8")

    assert 0 <= d["index"]["value"] <= 100
    assert d["relationship"]["participants"] == 1
    assert d["relationship"]["me_joined"] is True
    assert d["relationship"]["them_joined"] is False
    assert d["counts"]["misread"] >= 1
    assert d["counts"]["joke_taken"] >= 1
    assert d["counts"]["mutual"] >= 1
    assert d["counts"]["overread"] >= 1
    assert d["their_signals"]["strong"] == []
    assert len(d["their_signals"]["joke"]) >= 1
    assert d["claims"][0]["verdict"].startswith("幻觉")
    assert 30 <= d["index"]["value"] <= 80, d["index"]["value"]
    for needle in ("自作多情指数", "暧昧期", "普通朋友", "恋爱参与人数", "已等待",
                   "把礼貌当关心", "把玩笑当暗示", "双向奔赴", "幻觉", "置信度",
                   "反方证据", "按月趋势", "LLM 复核"):
        assert needle in report, needle
    # 新数据段
    assert d["confidence"]["level"] == "low"  # 44 条 / 6 天
    assert d["anchors"]["heart_date"] is not None
    assert d["trend"] and d["trend"][0]["month"] == "2024-05"
    assert d["counter_evidence"]["items"]
    # 复核任务与诊断书
    tasks = json.loads((out_dir / "review_tasks.json").read_text(encoding="utf-8"))
    assert tasks["tasks"]
    card = (out_dir / "card.html").read_text(encoding="utf-8")
    assert "清醒诊断书" in card and "自作多情" in card
    assert "指数分量" in card and "按月脑补条数" in card
    assert "可分享文案" in report and "可分享文案" in card
    assert "复制文案" in card and 'id="ev-from"' in card and "data-d=" in card
    assert d["profile"]["name"] == "内心戏导演型"
    assert d["silences"]["count"] == 1 and d["silences"]["longest"]["breaker"] == "other"
    assert "自作多情类型" in report and "冷场" in report and "内心戏导演型" in card
    assert d["streak"] == {"chat_days": 6, "longest": 6, "current": 6}
    assert d["daily_openers"] == {"me": 3, "other": 3}
    assert d["rhythm"]["peak_hour"] == 9
    assert d["tone"]["laugh_other"] >= 1
    assert d["bookends"] == {"first": "me", "last": "me"}
    assert "最长连续聊天" in report and "每天第一条消息" in report and "这段记录由" in report


def test_explicit_signal(tmp: Path) -> None:
    text = (
        "[2024-05-01 10:00] 我: 在吗\n"
        "[2024-05-01 10:01] 对方: 我喜欢你，做我女朋友吧\n"
        "[2024-05-01 10:02] 我: 你别开玩笑\n"
        "[2024-05-01 10:03] 对方: 没开玩笑，认真的\n"
        "[2024-05-02 10:00] 我: 我想你了\n"
        "[2024-05-02 10:05] 对方: 我也想你\n"
    )
    p = tmp / "signal.txt"
    p.write_text(text, encoding="utf-8")
    out_jsonl = tmp / "signal.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "signal-out"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--out", str(out_dir), "--no-history"], tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    assert d["relationship"]["them_joined"] is True
    assert d["relationship"]["participants"] == 2
    assert d["claims"][0]["verdict"] == "成立"
    assert d["index"]["reciprocal_factor"] == 0.35


def test_seconds_claim(tmp: Path) -> None:
    text = (
        "[2024-05-01 10:00] 我: 在吗\n"
        "[2024-05-01 10:00] 对方: 在的\n"
        "[2024-05-01 10:10] 我: 干嘛呢\n"
        "[2024-05-01 10:10] 对方: 你干嘛\n"
        "[2024-05-01 10:20] 我: 吃了吗\n"
        "[2024-05-01 10:20] 对方: 吃了\n"
    )
    p = tmp / "quick.txt"
    p.write_text(text, encoding="utf-8")
    out_jsonl = tmp / "quick.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "quick-out"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--claim", "TA 总是秒回我", "--out", str(out_dir), "--no-history"], tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    assert d["claims"][0]["verdict"] in ("成立", "部分成立"), d["claims"][0]


def test_dialog_no_ts(tmp: Path) -> None:
    text = "我: 在吗\n对方: 在\n我: 你是不是喜欢我\n对方: 哈哈\n我: 我当真了哦\n"
    p = tmp / "nots.txt"
    p.write_text(text, encoding="utf-8")
    out_jsonl = tmp / "nots.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "nots-out"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--out", str(out_dir), "--no-history"], tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    assert d["days"] is None
    assert d["meta"]["time_ok"] is False
    assert 0 <= d["index"]["value"] <= 100
    assert d["trend"] == []
    assert d["anchors"]["heart_days"] is None


def test_wechatexport_format(tmp: Path) -> None:
    """x0wlx/WeChatExport 的 TXT（[时间] 昵称: 内容）和 JSON（time/who/send/text）。"""
    txt = (
        "[2024-05-01 10:00:00] 小明: 在吗\n"
        "[2024-05-01 10:01:00] 小红: 在的\n"
    )
    p = tmp / "wxexport.txt"
    p.write_text(txt, encoding="utf-8")
    out = tmp / "wxexport.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert [(m["speaker"], m["text"]) for m in msgs] == [("小明", "在吗"), ("小红", "在的")]
    assert msgs[0]["ts"] == "2024-05-01 10:00:00"

    data = [
        {"time": "2024-05-01 10:00:00", "who": "小明", "send": 1, "type": 1, "text": "在吗"},
        {"time": "2024-05-01 10:01:00", "who": "小红", "send": 0, "type": 1, "text": "在的"},
    ]
    jp = tmp / "wxexport.json"
    jp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    jo = tmp / "wxexport-json.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(jp), "-o", str(jo)], tmp)
    msgs = [json.loads(l) for l in jo.read_text(encoding="utf-8").splitlines()]
    # send=1/0 优先于 who：说话人被归一成 我 / 对方
    assert [(m["speaker"], m["text"]) for m in msgs] == [("我", "在吗"), ("对方", "在的")]


def test_pagecopy_format(tmp: Path) -> None:
    raw = (
        "=== 微信聊天记录：小明和小红的聊天记录 ===\n"
        "导出时间：2024-03-02 10:35\n\n"
        "小红（2024年3月1日 09:15:22）：明天的会议改到下午三点了\n"
        "小明（2024年3月1日 09:16:04）：收到，我把会议室也顺延一小时\n"
        "　　小明：那份预算表也一起发吧\n"
    )
    p = tmp / "pagecopy.txt"
    p.write_text(raw, encoding="utf-8")
    out = tmp / "pagecopy.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert [(m["speaker"], m["text"]) for m in msgs] == [
        ("小红", "明天的会议改到下午三点了"),
        ("小明", "收到，我把会议室也顺延一小时"),
        ("小明", "那份预算表也一起发吧"),
    ]
    assert msgs[0]["ts"] == "2024-03-01 09:15:22"
    assert msgs[2]["ts"] is None


CSV_HEADER = "会话,发送时间,发送者,方向,消息类型,内容\n"


def test_wetrace_csv(tmp: Path) -> None:
    raw = (
        "\ufeff" + CSV_HEADER +
        '林晚,2024-05-01 20:30:00,林晚,对方,文本,刚下班\n'
        '林晚,2024-05-01 20:31:00,我,我,文本,"辛苦了，早点休息"\n'
        '林晚,2024-05-01 20:32:00,系统,系统,系统,对方撤回了一条消息\n'
        '林晚,2024-05-01 20:33:00,林晚,对方,文本,"好，谢谢，你也早点休息"\n'
    )
    p = tmp / "wetrace.csv"
    p.write_text(raw, encoding="utf-8")
    out = tmp / "wetrace.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    # 方向=我 → 「我」；方向=对方 → 保留发送者昵称
    assert [(m["speaker"], m["text"]) for m in msgs] == [
        ("林晚", "刚下班"),
        ("我", "辛苦了，早点休息"),
        ("林晚", "好，谢谢，你也早点休息"),
    ]
    assert msgs[0]["ts"] == "2024-05-01 20:30:00"


def test_csv_multi_conversation(tmp: Path) -> None:
    raw = (
        CSV_HEADER +
        "林晚,2024-05-01 20:30:00,林晚,对方,文本,在吗\n"
        "林晚,2024-05-01 20:31:00,我,我,文本,在\n"
        "同事,2024-05-01 20:32:00,同事,对方,文本,明天开会\n"
    )
    p = tmp / "multi.csv"
    p.write_text(raw, encoding="utf-8")
    out = tmp / "multi.jsonl"
    r = subprocess.run([PY, str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)],
                       cwd=str(tmp), capture_output=True, text=True)
    assert r.returncode != 0 and "多个会话" in r.stderr
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out), "--conversation", "林晚"], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert len(msgs) == 2


def test_encoding_alias_placeholder(tmp: Path) -> None:
    raw = (
        "2024-05-01 10:00:00 小明\n你好\n"
        "2024-05-01 10:01:00 小红\n[图片]\n"
        "2024-05-01 10:02:00 小红\n在的\n"
    )
    p = tmp / "gbk.txt"
    p.write_bytes(raw.encode("gb18030"))
    out = tmp / "gbk.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert [(m["speaker"], m["text"]) for m in msgs] == [("小明", "你好"), ("小红", "在的")]

    # 别名合并
    out2 = tmp / "alias.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out2), "--alias", "小红=小美"], tmp)
    msgs = [json.loads(l) for l in out2.read_text(encoding="utf-8").splitlines()]
    assert msgs[1]["speaker"] == "小美"

    # 保留占位消息
    out3 = tmp / "keep.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out3), "--keep-placeholders"], tmp)
    msgs = [json.loads(l) for l in out3.read_text(encoding="utf-8").splitlines()]
    assert any(m["text"] == "[图片]" for m in msgs)


def test_slice_images(tmp: Path) -> None:
    try:
        from PIL import Image
    except ImportError:
        print("  (跳过 slice：没有 Pillow)")
        return
    img = Image.new("RGB", (600, 6000), (250, 250, 250))
    src = tmp / "long.png"
    img.save(src)
    out = tmp / "slices"
    r = run([str(SCRIPTS / "slice_images.py"), str(src), "-o", str(out),
             "--max-height", "2000", "--overlap", "100"], tmp)
    parts = sorted(out.glob("*long*.png"))
    assert len(parts) == 4, [p.name for p in parts]
    for p in parts:
        with Image.open(p) as im:
            assert im.width == 600 and im.height <= 2000
    assert "4 张" in r.stdout


def test_quote_and_review(tmp: Path) -> None:
    out_jsonl = tmp / "demo2.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "q-review"
    analyze(out_jsonl, out_dir,
            "--quote", "哈哈哈哈那你当我男朋友算了",
            "--quote", "我从来没说过这句话",
            "--quote", "早点休息，别熬夜，我会心疼的",
            cwd=tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    verdicts = {q["quote"]: q["verdict"] for q in d["quote_checks"]}
    assert verdicts["哈哈哈哈那你当我男朋友算了"] == "在对方消息中找到"
    assert verdicts["我从来没说过这句话"] == "查无此句（幻觉）"
    assert verdicts["早点休息，别熬夜，我会心疼的"] == "只有你说过"
    base_index = d["index"]["value"]

    tasks = json.loads((out_dir / "review_tasks.json").read_text(encoding="utf-8"))["tasks"]
    assert tasks
    review = []
    for t in tasks:
        label = t["rule_guess"]
        if t["kind"] == "polite":
            label = "正常互动"
        elif t["kind"] == "joke":
            label = "正常打趣"
        review.append({"id": t["id"], "label": label, "reason": "依据上下文，这句不构成暧昧。"})
    rv = out_dir / "review.json"
    rv.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    run([str(SCRIPTS / "review_apply.py"), str(out_dir), str(rv)], tmp)

    d2 = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    assert d2["review"]["applied"] is True
    assert d2["review"]["count"] == len(review)
    assert d2["counts"]["misread"] == 0
    assert d2["counts"]["joke_taken"] == 0
    assert d2["index"]["value"] < base_index
    assert (out_dir / "analysis.baseline.json").exists()
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "LLM 复核记录" in report and "启发式 + LLM 复核" in report


def test_history(tmp: Path) -> None:
    out_jsonl = tmp / "demo3.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    hist = tmp / "hist"
    h1 = tmp / "h1"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "林晚",
         "--out", str(h1), "--history-dir", str(hist)], tmp)
    idx1 = json.loads((h1 / "analysis.json").read_text(encoding="utf-8"))["index"]["value"]
    h2 = tmp / "h2"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "林晚",
         "--out", str(h2), "--history-dir", str(hist)], tmp)
    d2 = json.loads((h2 / "analysis.json").read_text(encoding="utf-8"))
    assert d2["comparison"] and abs(d2["comparison"]["prev_index"] - idx1) < 1e-6
    assert len(d2.get("history_series", [])) == 2
    report2 = (h2 / "report.md").read_text(encoding="utf-8")
    assert "复诊对比" in report2 and "历史指数" in report2
    recs = [json.loads(l) for l in (hist / "records.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(recs) == 2
    r = run([str(SCRIPTS / "history.py"), "--history-dir", str(hist)], tmp)
    assert "■ 我→林晚" in r.stdout and "%" in r.stdout
    # 坏记录（指数非数字）不能让查看器崩；--limit 0 应报错而不是显示全部
    bad = tmp / "hist-bad"
    bad.mkdir()
    (bad / "records.jsonl").write_text(
        '{"key": "我→林晚", "time": "2027-01-02 02:00", "index": "oops"}\n',
        encoding="utf-8")
    r = run([str(SCRIPTS / "history.py"), "--history-dir", str(bad)], tmp)
    assert "0.00%" in r.stdout
    r0 = subprocess.run([PY, str(SCRIPTS / "history.py"), "--history-dir", str(bad),
                         "--limit", "0"], cwd=str(tmp), capture_output=True, text=True)
    assert r0.returncode != 0 and "--limit" in r0.stderr


def test_history_dir_env(tmp: Path) -> None:
    """ZIZUO_DUOQING_HISTORY_DIR 应覆盖默认历史目录（不传 --history-dir 时）。"""
    out_jsonl = tmp / "demo-env.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    hist = tmp / "hist-env"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "林晚",
         "--out", str(tmp / "h-env")], tmp,
        env={"ZIZUO_DUOQING_HISTORY_DIR": str(hist)})
    recs = [json.loads(l) for l in (hist / "records.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(recs) == 1


def test_multi_file_merge(tmp: Path) -> None:
    out = tmp / "merged.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), str(DEMO), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert len(msgs) == 44  # 重复导出自动去重
    assert sum(1 for m in msgs if m["speaker"] == "我") == 27


def test_calibration(tmp: Path) -> None:
    """三类样例：两情相悦 < 普通朋友 < 自作多情。"""
    d = {}
    for name, other in (("demo", "林晚"), ("neutral", "陈默"), ("mutual", "林晚")):
        src = SKILL_DIR / "examples" / f"{name}.txt"
        out_jsonl = tmp / f"cal-{name}.jsonl"
        out_dir = tmp / f"cal-{name}"
        run([str(SCRIPTS / "normalize.py"), str(src), "-o", str(out_jsonl)], tmp)
        run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", other,
             "--out", str(out_dir), "--no-history"], tmp)
        d[name] = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))

    assert d["mutual"]["relationship"]["them_joined"] is True
    assert d["mutual"]["claims"][0]["verdict"] == "成立"
    assert d["neutral"]["relationship"]["participants"] == 0
    assert d["demo"]["relationship"]["participants"] == 1
    assert d["mutual"]["index"]["value"] < d["neutral"]["index"]["value"] <= 20
    assert d["demo"]["index"]["value"] >= 40
    assert d["mutual"]["profile"]["name"] == "双向候选人"
    assert d["neutral"]["profile"]["name"] == "旁观者型"


def test_quote_time(tmp: Path) -> None:
    out_jsonl = tmp / "demo4.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "quote-time"
    analyze(out_jsonl, out_dir,
            "--claim", "他5月5日说过「哈哈哈哈那你当我男朋友算了」",
            "--claim", "他5月4日说过「哈哈哈哈那你当我男朋友算了」",
            cwd=tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    by_when = {q["when"]: q for q in d["quote_checks"]}
    assert by_when["5月5日"]["verdict"] == "在对方消息中找到（时间对得上）"
    assert by_when["5月4日"]["verdict"].startswith("时间对不上")
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "你说的时段" in report and "时间对不上" in report

    # 显式 quote + quote-when（含年份的精确日期）
    out_dir2 = tmp / "quote-time2"
    analyze(out_jsonl, out_dir2,
            "--quote", "哈哈哈哈那你当我男朋友算了", "--quote-when", "2024年5月5日",
            cwd=tmp)
    d2 = json.loads((out_dir2 / "analysis.json").read_text(encoding="utf-8"))
    assert d2["quote_checks"][0]["verdict"] == "在对方消息中找到（时间对得上）"


def test_quote_me_and_bidirectional(tmp: Path) -> None:
    out_jsonl = tmp / "demo6.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "quote-me"
    analyze(out_jsonl, out_dir,
            "--quote", "普通朋友",
            "--quote-me", "早点休息，别熬夜，我会心疼的",
            "--claim", "我说过「我当真了哦」",
            cwd=tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    by_q = {q["quote"]: q for q in d["quote_checks"]}
    both = by_q["普通朋友"]
    assert both["verdict"] == "在对方消息中找到"
    assert both["counts"]["me"] >= 1 and both["counts"]["other"] >= 1
    mine = by_q["早点休息，别熬夜，我会心疼的"]
    assert mine["speaker"] == "me"
    assert mine["verdict"] == "在你说过的消息中找到"
    claim_q = by_q["我当真了哦"]
    assert claim_q["speaker"] == "me" and claim_q["verdict"] == "在你说过的消息中找到"
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "双向对比" in report and "1 条两边都说过" in report
    assert "你 1 次 · TA 1 次" in report


def test_redact_and_filter_card(tmp: Path) -> None:
    out_jsonl = tmp / "demo5.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "redact"
    analyze(out_jsonl, out_dir, "--redact", cwd=tmp)
    raw = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    view = json.loads((out_dir / "analysis.redacted.json").read_text(encoding="utf-8"))
    assert raw["meta"]["me"] == "我" and view["meta"]["me"] == "A"
    assert view["meta"]["other"] == "B"
    assert "林晚" in (out_dir / "analysis.json").read_text(encoding="utf-8")
    assert "林晚" not in (out_dir / "analysis.redacted.json").read_text(encoding="utf-8")
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    card = (out_dir / "card.html").read_text(encoding="utf-8")
    assert "林晚" not in report and "林晚" not in card
    assert "已脱敏" in report and "已脱敏" in card
    assert "你（A）" in report
    assert "证据筛选" in card and "data-f=" in card and "addEventListener" in card
    assert 'id="ev-q"' in card
    # JS 语法（有 node 时）
    node = shutil.which("node")
    if node:
        m = re.search(r"<script>(.*?)</script>", card, re.S)
        assert m
        js = tmp / "card.js"
        js.write_text(m.group(1), encoding="utf-8")
        r = subprocess.run([node, "--check", str(js)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_custom_redact_labels(tmp: Path) -> None:
    text = (
        "[2024-05-01 10:00] 我: 在吗\n"
        "[2024-05-01 10:01] 对方: 在的\n"
        "[2024-05-01 10:02] 路人: 路过看看\n"
        "[2024-05-01 10:03] 我: 你好\n"
    )
    p = tmp / "three.txt"
    p.write_text(text, encoding="utf-8")
    out_jsonl = tmp / "three.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "three"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--quote", "路过看看", "--redact-labels", "甲,乙",
         "--out", str(out_dir), "--no-history"], tmp)
    view = json.loads((out_dir / "analysis.redacted.json").read_text(encoding="utf-8"))
    assert view["meta"]["me"] == "甲" and view["meta"]["other"] == "乙"
    assert view["quote_checks"][0]["verdict"] == "出自别人（丙）"
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "你（甲）" in report and "路人" not in report
    card = (out_dir / "card.html").read_text(encoding="utf-8")
    assert "路人" not in card


def test_claim_time(tmp: Path) -> None:
    """主张带时间词时，要核对明确信号是否落在那个时段。"""
    src = SKILL_DIR / "examples" / "mutual.txt"
    out_jsonl = tmp / "mutual-time.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(src), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "claim-time"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "林晚",
         "--claim", "他2024年6月1日说过喜欢我",
         "--claim", "他2024年6月2日说过喜欢我",
         "--out", str(out_dir), "--no-history"], tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    by_claim = {c["claim"]: c for c in d["claims"]}
    assert by_claim["他2024年6月1日说过喜欢我"]["verdict"] == "成立"
    assert by_claim["他2024年6月2日说过喜欢我"]["verdict"] == "幻觉（时间对不上）"
    tasks = json.loads((out_dir / "review_tasks.json").read_text(encoding="utf-8"))["tasks"]
    claim_task = [t for t in tasks if t["kind"] == "claim"][0]
    assert "幻觉（时间对不上）" in claim_task["labels"]


def test_negated_claim(tmp: Path) -> None:
    """否定主张（他不喜欢我）要反着判；疑问形式（是不是喜欢我）不能误判成否定。"""
    cases = [
        ("mutual.txt", "林晚", "他不喜欢我", "幻觉（与记录不符）"),
        ("mutual.txt", "林晚", "他没说过喜欢我", "幻觉（与记录不符）"),
        ("mutual.txt", "林晚", "他是不是喜欢我", "成立"),
        ("mutual.txt", "林晚", "他喜不喜欢我", "成立"),
        ("neutral.txt", "陈默", "他不喜欢我", "成立"),
        ("neutral.txt", "陈默", "他对我没意思", "成立"),
    ]
    for n, (fname, other, claim, expected) in enumerate(cases):
        out_jsonl = tmp / f"neg-{n}.jsonl"
        run([str(SCRIPTS / "normalize.py"), str(SKILL_DIR / "examples" / fname),
             "-o", str(out_jsonl)], tmp)
        out_dir = tmp / f"neg-{n}"
        run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", other,
             "--claim", claim, "--out", str(out_dir), "--no-history"], tmp)
        d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
        c = d["claims"][0]
        assert c["verdict"] == expected, (claim, c)
        assert c["weight"] == 0.0, (claim, c)  # 否定主张不抬高自作多情指数


def test_claim_types(tmp: Path) -> None:
    """主动/每天类主张用统计数据核；排他/自我主张诚实说核验不了。"""
    cases = [
        ("mutual.txt", "林晚", "他主动找我", "成立"),
        ("mutual.txt", "林晚", "他从不主动找我", "幻觉（与记录不符）"),
        ("demo.txt", "林晚", "他每天都找我聊天", "成立"),
        ("mutual.txt", "林晚", "他只对我好", "无法核实"),
        ("mutual.txt", "林晚", "我喜欢他", "无法核实"),
    ]
    for n, (fname, other, claim, expected) in enumerate(cases):
        out_jsonl = tmp / f"ct-{n}.jsonl"
        run([str(SCRIPTS / "normalize.py"), str(SKILL_DIR / "examples" / fname),
             "-o", str(out_jsonl)], tmp)
        out_dir = tmp / f"ct-{n}"
        run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", other,
             "--claim", claim, "--out", str(out_dir), "--no-history"], tmp)
        d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
        c = d["claims"][0]
        assert c["verdict"] == expected, (claim, c)
        if expected == "无法核实":
            assert c["weight"] is None and c["note"], (claim, c)
    # 跨 10 天只聊 2 天 →「每天都找我」与记录不符
    sparse = tmp / "sparse.txt"
    sparse.write_text("[2024-05-01 20:00] 我: 在吗\n[2024-05-01 20:01] 对方: 在\n"
                      "[2024-05-10 20:00] 我: 在吗\n[2024-05-10 20:01] 对方: 在\n",
                      encoding="utf-8")
    out_jsonl = tmp / "sparse.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(sparse), "-o", str(out_jsonl)], tmp)
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--claim", "他每天都找我聊天", "--out", str(tmp / "sparse-out"),
         "--no-history"], tmp)
    d = json.loads((tmp / "sparse-out" / "analysis.json").read_text(encoding="utf-8"))
    assert d["claims"][0]["verdict"] == "幻觉（与记录不符）", d["claims"][0]


def test_whatsapp_telegram(tmp: Path) -> None:
    """WhatsApp 安卓/美式导出与 Telegram Desktop JSON。"""
    wa = tmp / "wa.txt"
    wa.write_text(
        "2024/5/1 20:10 - 消息和通话已端到端加密\n"
        "2024/5/1 20:12 - 林晚: 你好呀\n"
        "2024/5/1 20:13 - 我: 想你了\n"
        "2024/5/1 20:14 - 林晚: <Media omitted>\n"
        "5/1/24, 8:15 PM - 林晚: 我也想你\n",
        encoding="utf-8")
    out = tmp / "wa.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(wa), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert [(m["speaker"], m["text"]) for m in msgs] == [
        ("林晚", "你好呀"), ("我", "想你了"), ("林晚", "我也想你")], msgs
    assert msgs[-1]["ts"] == "2024-05-01 20:15:00", msgs[-1]

    tg = tmp / "tg.json"
    tg.write_text(json.dumps({"name": "林晚", "messages": [
        {"type": "message", "date": "2024-05-01T20:12:00", "from": "林晚", "text": "你好呀"},
        {"type": "message", "date": "2024-05-01T20:13:00", "from": "我",
         "text": [{"type": "bold", "text": "想你了"}, "，真的"]},
        {"type": "service", "date": "2024-05-01T20:14:00", "actor": "林晚",
         "action": "pin_message", "text": "置顶了一条消息"},
    ]}, ensure_ascii=False), encoding="utf-8")
    out = tmp / "tg.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(tg), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert [(m["speaker"], m["text"]) for m in msgs] == [
        ("林晚", "你好呀"), ("我", "想你了，真的")], msgs


def test_claim_types2(tmp: Path) -> None:
    """回复慢/暧昧用数据判；忽冷忽热/备胎诚实标注并给数据。"""
    cases = [
        ("demo.txt", "林晚", "他回我消息很慢", "成立"),
        ("mutual.txt", "林晚", "他回我消息很慢", "幻觉（与记录不符）"),
        ("mutual.txt", "林晚", "我们聊得很暧昧", "成立"),
        ("demo.txt", "林晚", "我们聊得很暧昧", "部分成立"),
        ("neutral.txt", "陈默", "我们聊得很暧昧", "幻觉（与记录不符）"),
        ("demo.txt", "林晚", "他对我忽冷忽热", "无法核实"),
        ("demo.txt", "林晚", "他把我当备胎", "无法核实"),
    ]
    for n, (fname, other, claim, expected) in enumerate(cases):
        out_jsonl = tmp / f"ct2-{n}.jsonl"
        run([str(SCRIPTS / "normalize.py"), str(SKILL_DIR / "examples" / fname),
             "-o", str(out_jsonl)], tmp)
        out_dir = tmp / f"ct2-{n}"
        run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", other,
             "--claim", claim, "--out", str(out_dir), "--no-history"], tmp)
        d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
        c = d["claims"][0]
        assert c["verdict"] == expected, (claim, c)
        assert c["note"], (claim, c)


def test_detail_stats(tmp: Path) -> None:
    text = (
        "[2024-05-01 23:30] 我: 晚安[月亮]\n"
        "[2024-05-02 00:10] 对方: 哈哈晚安\n"
        "[2024-05-02 09:00] 我: 早\n"
        "[2024-05-03 09:00] 对方: 早呀\n"
        "[2024-05-03 23:50] 我: 睡了吗\n"
        "[2024-05-04 08:00] 对方: 刚醒\n"
    )
    p = tmp / "detail.txt"
    p.write_text(text, encoding="utf-8")
    out_jsonl = tmp / "detail.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "detail-out"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--out", str(out_dir), "--no-history"], tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    assert d["streak"] == {"chat_days": 4, "longest": 4, "current": 4}
    assert d["daily_openers"] == {"me": 1, "other": 3}
    assert d["rhythm"]["late_me"] == 2 and d["rhythm"]["late_other"] == 1
    assert d["rhythm"]["peak_hour"] == 23
    assert d["tone"]["laugh_other"] == 1 and d["tone"]["emoji_me"] == 1
    assert d["bookends"] == {"first": "me", "last": "other"}
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "深夜消息" in report and "带表情的消息" in report and "最后一条是对方发的" in report


def test_peak_month_and_share(tmp: Path) -> None:
    text = (
        "[2024-04-01 10:00] 对方: 嗯\n"
        "[2024-04-01 10:01] 我: 在干嘛\n"
        "[2024-04-02 10:00] 对方: 嗯\n"
        "[2024-04-02 10:01] 我: 你是不是喜欢我\n"
        "[2024-05-01 10:00] 我: 想你了\n"
        "[2024-05-01 10:01] 我: 你是不是在意我\n"
        "[2024-05-01 10:02] 我: 我们算双向奔赴吗\n"
        "[2024-05-01 10:03] 我: 在吗\n"
    )
    p = tmp / "peak.txt"
    p.write_text(text, encoding="utf-8")
    out_jsonl = tmp / "peak.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "peak-out"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--out", str(out_dir), "--no-history"], tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))
    by_month = {t["month"]: t for t in d["trend"]}
    assert by_month["2024-04"]["brain_per100"] == 50.0
    assert by_month["2024-05"]["brain_per100"] == 75.0
    assert d["peak_month"]["month"] == "2024-05"
    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "最上头的月份" in report and "脑补/百条" in report
    card = (out_dir / "card.html").read_text(encoding="utf-8")
    assert "最上头：" in card
    share_txt = (out_dir / "share.txt").read_text(encoding="utf-8")
    assert "自作多情指数" in share_txt and "一句话" in share_txt


def test_effort_and_warmth(tmp: Path) -> None:
    text = (
        "[2024-05-01 09:00] 对方: 早上好呀，今天天气真好，你昨晚睡得好吗\n"
        "[2024-05-01 09:01] 我: 挺好的\n"
        "[2024-05-01 09:02] 对方: 那就好，我今天下班早，要不要一起吃个饭再回家\n"
        "[2024-05-01 09:03] 我: 可以呀\n"
        "[2024-05-02 09:00] 对方: 昨天和你聊天很开心，下次我们去那家新开的店试试\n"
        "[2024-05-02 09:01] 我: 好\n"
        "[2024-05-02 09:05] 对方: 你周末一般喜欢做什么，运动还是看电影呀\n"
        "[2024-05-02 09:06] 我: 看电影\n"
        "[2024-05-10 09:00] 我: 早安！今天工作好多，昨晚我又想起我们上次聊天说的话了，你觉得我们算什么呢\n"
        "[2024-05-10 10:30] 对方: 嗯\n"
        "[2024-05-10 10:31] 我: 你是不是最近很忙呀？我感觉你回消息没有以前那么快了，是不是我哪里做得不好\n"
        "[2024-05-10 12:20] 对方: 哦\n"
        "[2024-05-11 09:00] 我: 早呀，周末有空吗，我想约你出来吃个饭，顺便聊聊最近的事情\n"
        "[2024-05-11 10:30] 对方: 再说吧\n"
        "[2024-05-12 09:00] 我: 在吗？我这两天一直在想我们的事情，你是不是对我有什么意见\n"
        "[2024-05-12 10:20] 对方: 还好\n"
    )
    p = tmp / "effort.txt"
    p.write_text(text, encoding="utf-8")
    out_jsonl = tmp / "effort.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out_jsonl)], tmp)
    out_dir = tmp / "effort-out"
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--out", str(out_dir), "--no-history"], tmp)
    d = json.loads((out_dir / "analysis.json").read_text(encoding="utf-8"))

    ef = d["effort"]
    assert ef["turns"]["other"] == 6, ef
    assert ef["short"]["other"] == 3, ef
    assert ef["short_rate"]["other"] == 0.5, ef
    assert ef["long_short"]["other"] >= 1, ef
    assert ef["samples"] and ef["samples"][0]["kind"] in ("short", "long_short")
    assert len({(s["from"]["idx"], s["to"]["idx"]) for s in ef["samples"]}) == len(ef["samples"])

    wm = d["warmth"]
    assert wm["verdict"] == "降温", wm
    assert wm["cold"] >= 3 and wm["warm"] == 0, wm
    assert wm["first"]["init_other"] == 2 and wm["second"]["init_me"] == 3, wm
    assert wm["first"]["other_avg_chars"] > wm["second"]["other_avg_chars"], wm

    report = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "回复敷衍度" in report
    assert "温度走向" in report and "降温" in report and "信号：" in report
    assert "TA 回你 6 轮，短回 3 轮（50%）" in report
    card = (out_dir / "card.html").read_text(encoding="utf-8")
    assert "温度走向 降温" in card and "TA 短回 50%" in card
    share_txt = (out_dir / "share.txt").read_text(encoding="utf-8")
    assert "温度走向：降温" in share_txt


def _make_xlsx(path: Path, rows: list[list[str]], shared: bool = False) -> None:
    import zipfile
    from xml.sax.saxutils import escape

    flat = [str(v) for row in rows for v in row]
    uniq = list(dict.fromkeys(flat))
    idx_map = {v: i for i, v in enumerate(uniq)}

    def cell_xml(ref: str, v: str) -> str:
        if shared:
            return f'<c r="{ref}" t="s"><v>{idx_map[str(v)]}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'

    sheet_rows = []
    for ri, row in enumerate(rows, 1):
        cells = "".join(cell_xml(f"{chr(65 + ci)}{ri}", v) for ci, v in enumerate(row))
        sheet_rows.append(f'<row r="{ri}">{cells}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             f'<worksheet {ns}><sheetData>' + "".join(sheet_rows) + "</sheetData></worksheet>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        if shared:
            sst = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   f'<sst {ns}>' + "".join(f"<si><t>{escape(v)}</t></si>" for v in uniq) + "</sst>")
            z.writestr("xl/sharedStrings.xml", sst)


def test_xlsx(tmp: Path) -> None:
    rows = [
        ["会话", "发送时间", "发送者", "方向", "消息类型", "内容"],
        ["林晚", "2024-05-01 20:30:00", "林晚", "对方", "文本", "刚下班"],
        ["林晚", "2024-05-01 20:31:00", "我", "我", "文本", "辛苦了，早点休息"],
        ["林晚", "2024-05-01 20:32:00", "系统", "系统", "系统", "撤回了一条消息"],
        ["林晚", "2024-05-01 20:33:00", "林晚", "对方", "文本", "好，谢谢"],
    ]
    for shared in (False, True):
        p = tmp / ("chat-shared.xlsx" if shared else "chat-inline.xlsx")
        _make_xlsx(p, rows, shared=shared)
        out = tmp / (p.stem + ".jsonl")
        run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
        msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
        assert [(m["speaker"], m["text"]) for m in msgs] == [
            ("林晚", "刚下班"), ("我", "辛苦了，早点休息"), ("林晚", "好，谢谢"),
        ], msgs
        assert msgs[0]["ts"] == "2024-05-01 20:30:00"
    # Excel 真日期单元格读出来是序列号（45413.854166… = 2024-05-01 20:30），不能丢时间戳
    serial_rows = [rows[0],
                   ["林晚", "45413.854166666664", "林晚", "对方", "文本", "刚下班"],
                   ["林晚", "45413.85486111111", "我", "我", "文本", "辛苦了"]]
    p = tmp / "chat-serial.xlsx"
    _make_xlsx(p, serial_rows, shared=False)
    out = tmp / "chat-serial.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(p), "-o", str(out)], tmp)
    msgs = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert msgs[0]["ts"] == "2024-05-01 20:30:00", msgs
    assert msgs[1]["ts"] == "2024-05-01 20:31:00", msgs


def test_trend_claim(tmp: Path) -> None:
    """「他越来越冷淡了」按温度走向判。"""
    out_jsonl = tmp / "trend-demo.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "林晚",
         "--claim", "他越来越冷淡了", "--out", str(tmp / "trend-demo"),
         "--no-history"], tmp)
    d = json.loads((tmp / "trend-demo" / "analysis.json").read_text(encoding="utf-8"))
    assert d["warmth"]["verdict"] == "升温", d["warmth"]
    assert d["claims"][0]["verdict"] == "幻觉（与记录不符）", d["claims"][0]

    lines = []
    for day in range(1, 5):  # 前半：TA 主动、长句、秒回
        lines.append(f"[2024-05-0{day} 20:00] 对方: 今天过得怎么样呀，跟我讲讲你今天都做了什么")
        lines.append(f"[2024-05-0{day} 20:01] 我: 还不错")
        lines.append(f"[2024-05-0{day} 20:02] 对方: 那就好，我今天也想了你好几次呢，真的")
        lines.append(f"[2024-05-0{day} 20:03] 我: 哈哈")
    for day in range(5, 9):  # 后半：我主动，TA 隔很久短回
        lines.append(f"[2024-05-0{day} 20:00] 我: 在吗，今天怎么样")
        lines.append(f"[2024-05-0{day} 23:30] 对方: 嗯")
        lines.append(f"[2024-05-0{day} 23:31] 我: 吃饭了吗")
        lines.append(f"[2024-05-0{day} 23:59] 对方: 哦")
    src = tmp / "cooling.txt"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out_jsonl = tmp / "cooling.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(src), "-o", str(out_jsonl)], tmp)
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--claim", "他越来越冷淡了", "--claim", "他没有变冷淡",
         "--out", str(tmp / "cooling-out"), "--no-history"], tmp)
    d = json.loads((tmp / "cooling-out" / "analysis.json").read_text(encoding="utf-8"))
    assert d["warmth"]["verdict"] == "降温", d["warmth"]
    by_claim = {c["claim"]: c for c in d["claims"]}
    assert by_claim["他越来越冷淡了"]["verdict"] == "成立", by_claim
    assert by_claim["他没有变冷淡"]["verdict"] == "幻觉（与记录不符）", by_claim


def test_effort_claim(tmp: Path) -> None:
    """「他回我很敷衍」按短回比例/长段短回判。"""
    out_jsonl = tmp / "effort-demo.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(DEMO), "-o", str(out_jsonl)], tmp)
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "林晚",
         "--claim", "他回我很敷衍", "--out", str(tmp / "effort-demo"),
         "--no-history"], tmp)
    d = json.loads((tmp / "effort-demo" / "analysis.json").read_text(encoding="utf-8"))
    assert d["claims"][0]["verdict"] == "部分成立", d["claims"][0]

    lines = []
    for day in range(1, 9):
        lines.append(f"[2024-05-0{day} 20:00] 我: 今天跟你说一件特别有意思的事情你听我说")
        lines.append(f"[2024-05-0{day} 20:05] 对方: 嗯")
    src = tmp / "perfunctory.txt"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out_jsonl = tmp / "perfunctory.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(src), "-o", str(out_jsonl)], tmp)
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--claim", "他回我很敷衍", "--claim", "他回我不敷衍",
         "--out", str(tmp / "perfunctory-out"), "--no-history"], tmp)
    d = json.loads((tmp / "perfunctory-out" / "analysis.json").read_text(encoding="utf-8"))
    by_claim = {c["claim"]: c for c in d["claims"]}
    assert by_claim["他回我很敷衍"]["verdict"] == "成立", by_claim
    assert by_claim["他回我不敷衍"]["verdict"] == "幻觉（与记录不符）", by_claim


def test_strong_signal_negation(tmp: Path) -> None:
    """「喜欢你做的菜」「我不想你了」不是表态，不能把主张判成立。"""
    lines = [
        "[2024-05-01 12:00] 我: 在吗",
        "[2024-05-01 13:00] 对方: 在的，刚下班",
        "[2024-05-01 14:00] 我: 你做的菜真好吃",
        "[2024-05-01 15:00] 对方: 哈哈，我喜欢你做的菜才对",
        "[2024-05-01 16:00] 我: 那我呢",
        "[2024-05-01 17:00] 对方: 我不想你了，别闹",
        "[2024-05-01 18:00] 我: 好吧",
        "[2024-05-01 19:00] 对方: 谁喜欢你啊，我朋友喜欢你还差不多",
        "[2024-05-01 20:00] 对方: 我想你帮我个忙，明天想见你一面谈谈工作",
    ]
    src = tmp / "negation.txt"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out_jsonl = tmp / "negation.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(src), "-o", str(out_jsonl)], tmp)
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--claim", "他喜欢我", "--claim", "他不是不喜欢我",
         "--out", str(tmp / "negation-out"), "--no-history"], tmp)
    d = json.loads((tmp / "negation-out" / "analysis.json").read_text(encoding="utf-8"))
    assert not d["their_signals"]["strong"], d["their_signals"]
    by_claim = {c["claim"]: c for c in d["claims"]}
    assert by_claim["他喜欢我"]["verdict"] != "成立", by_claim
    # 双重否定主张按肯定方向核验，结论应与「他喜欢我」一致。
    assert by_claim["他不是不喜欢我"]["verdict"] == by_claim["他喜欢我"]["verdict"], by_claim


def test_weak_claim(tmp: Path) -> None:
    """「他约我出去/请我吃饭」要能检索到「一起吃饭吧，我请你」。"""
    lines = [
        "[2024-05-01 20:00] 我: 今天加班到现在",
        "[2024-05-01 20:05] 对方: 辛苦了，早点休息，别熬夜",
        "[2024-05-04 20:00] 我: 周末有空吗",
        "[2024-05-04 20:05] 对方: 周末一起吃饭吧，我请你",
    ]
    src = tmp / "care.txt"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out_jsonl = tmp / "care.jsonl"
    run([str(SCRIPTS / "normalize.py"), str(src), "-o", str(out_jsonl)], tmp)
    run([str(SCRIPTS / "analyze.py"), str(out_jsonl), "--me", "我", "--other", "对方",
         "--claim", "他约我出去", "--claim", "他请我吃饭",
         "--out", str(tmp / "care-out"), "--no-history"], tmp)
    d = json.loads((tmp / "care-out" / "analysis.json").read_text(encoding="utf-8"))
    for c in d["claims"]:
        assert c["verdict"] != "幻觉（查无此条）", c
        assert c["hits"], c


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="zizuo-selftest-") as td:
        tmp = Path(td)
        for fn in (test_normalize_formats, test_json, test_demo, test_explicit_signal,
                   test_seconds_claim, test_dialog_no_ts, test_wechatexport_format,
                   test_pagecopy_format, test_wetrace_csv, test_csv_multi_conversation,
                   test_encoding_alias_placeholder, test_slice_images,
                   test_quote_and_review, test_history, test_history_dir_env,
                   test_multi_file_merge, test_calibration,
                   test_quote_time, test_quote_me_and_bidirectional,
                   test_redact_and_filter_card, test_custom_redact_labels,
                   test_claim_time, test_negated_claim, test_claim_types,
                   test_whatsapp_telegram, test_claim_types2, test_xlsx,
                   test_detail_stats, test_peak_month_and_share,
                   test_effort_and_warmth, test_trend_claim, test_effort_claim,
                   test_strong_signal_negation, test_weak_claim):
            fn(tmp)
            print(f"PASS {fn.__name__}")
    print("全部自测通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
