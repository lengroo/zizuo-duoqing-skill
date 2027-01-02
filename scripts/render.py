#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染 Markdown 报告与一页诊断书 HTML（analysis.json → report.md / card.html）。"""
from __future__ import annotations

import copy
import html
import re


def _ts(ts) -> str:
    return (str(ts) if ts else "时间未知")[:16]


def _clip(text, n: int = 60) -> str:
    t = re.sub(r"\s+", " ", str(text)).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def _who(speaker: str, me: str) -> str:
    return "你" if speaker == me else "对方"


def _qref(ref: dict, me: str, limit: int = 60) -> str:
    return f"[{_ts(ref.get('ts'))}] {_who(ref['speaker'], me)}：「{_clip(ref['text'], limit)}」"


def _qref3(ref: dict, me: str, other: str, limit: int = 70) -> str:
    speaker = ref.get("speaker", "")
    who = "你" if speaker == me else ("TA" if speaker == other else speaker)
    return f"[{_ts(ref.get('ts'))}] {who}：「{_clip(ref['text'], limit)}」"


def _gap(sec) -> str:
    if sec is None:
        return "无数据"
    sec = float(sec)
    if sec < 60:
        return f"{sec:.0f} 秒"
    if sec < 3600:
        return f"{sec / 60:.1f} 分钟"
    return f"{sec / 3600:.1f} 小时"


def _pct(x) -> str:
    return "无数据" if x is None else f"{x * 100:.0f}%"


def _esc(x) -> str:
    return html.escape(str(x), quote=True)


def render_report(d: dict) -> str:
    meta, idx, rel, c, st = (
        d["meta"], d["index"], d["relationship"], d["counts"], d["stats"]
    )
    me, other = meta["me"], meta["other"]
    days = d.get("days")
    L: list[str] = []

    L.append("# 自作多情诊断报告")
    L.append("")
    sample_days = f"{days} 天" if days else "天数未知（无时间戳）"
    if meta.get("redacted"):
        who_src = ""
        who_desc = f"你（{me}） / 对方（{other}）（已脱敏）"
    else:
        src_notes = {
            "auto": "（你是消息较多的一方，自动识别）",
            "labels": "（按导出文件里的『我 / 方向』识别）",
            "arg": "",
        }
        who_src = src_notes.get(meta.get("me_source"), "")
        who_desc = ("你 / 对方" if me == "我" and other == "对方"
                    else f"你 = {me}，对方 = {other}")
    L.append(f"> 样本：**{meta['n']}** 条消息 · **{sample_days}** · {who_desc}{who_src}")
    if meta.get("skipped_speakers"):
        L.append(f"> 已忽略其他说话人：{'、'.join(meta['skipped_speakers'])}")
    engine = ("启发式 + LLM 复核" if meta.get("review_applied")
              else "启发式（未做 LLM 复核）")
    L.append(f"> 生成时间：{meta['generated_at']} · 引擎：自作多情 v2 · {engine}")
    L.append("")

    # ---- 核心结论
    L.append("## 一、核心结论")
    L.append("")
    L.append("| 指标 | 结果 |")
    L.append("| --- | --- |")
    L.append(f"| **自作多情指数** | **{idx['value']:.2f}%** |")
    conf = d.get("confidence") or {}
    L.append(f"| 置信度 | {conf.get('label', '—')} |")
    prof = d.get("profile") or {}
    if prof.get("name"):
        L.append(f"| 自作多情类型 | **{prof['name']}** |")
    day_you = rel.get("days_your", days)
    day_them = rel.get("days_them", days)
    you_day_txt = f"{day_you}" if day_you else "?（无时间戳）"
    them_day_txt = f"{day_them}" if day_them else "?（无时间戳）"
    L.append(f"| 你的视角 | {rel['you_view']} · 第 {you_day_txt} 天 |")
    L.append(f"| 对方的视角 | {rel['them_view']} · 第 {them_day_txt} 天 |")
    L.append(f"| 恋爱参与人数 | **{rel['participants']}/2** |")
    L.append(f"| 你 | {rel['me_status']} |")
    L.append(f"| 对方 | {rel['them_status']} |")
    waiting = rel.get("waiting_days")
    if rel.get("me_joined") and waiting is not None:
        L.append(f"| 已等待 | {waiting} 天（自你第一次心动/试探起） |")
    elif rel.get("me_joined"):
        L.append("| 已等待 | ? 天（记录缺少时间戳） |")
    else:
        L.append("| 已等待 | —（尚未入场） |")
    L.append("")
    L.append(f"> {d['one_liner']}")
    if prof.get("line"):
        L.append(f"> {prof['name']}：{prof['line']}")
    cmp_ = d.get("comparison")
    if cmp_:
        delta = cmp_.get("delta", 0.0)
        arrow = "↓" if delta < 0 else ("↑" if delta > 0 else "→")
        L.append(f"> 复诊对比：上次（{cmp_.get('prev_time', '上次')}）"
                 f"{cmp_['prev_index']:.2f}% → 本次 {idx['value']:.2f}%"
                 f"（{arrow}{abs(delta):.2f} 个百分点）")
    series = d.get("history_series") or []
    if len(series) >= 2:
        vals = " → ".join(f"{p['index']:.2f}%" for p in series[-6:])
        L.append(f"> 历史指数（最近 {min(len(series), 6)} 次）：{vals}")
    if conf.get("level") == "low":
        L.append(f"> 样本提示：{conf.get('note', '样本偏小，仅供参考。')}")
    L.append("")

    # ---- 幻觉检测
    L.append("## 二、幻觉检测")
    L.append("")
    src = "（默认核验你的核心主张）" if meta["claim_source"] == "default" else ""
    if d["claims"]:
        L.append(f"**你要求核实的证据**{src}：")
        L.append("")
        for k, cl in enumerate(d["claims"], 1):
            L.append(f"{k}. 主张：「{cl['claim']}」 → **{cl['verdict']}**")
            for r in cl["hits"][:3]:
                L.append(f"   - {_qref(r, me)}")
            if cl.get("note"):
                L.append(f"   - {cl['note']}")
        L.append("")
    halluc = sum(1 for cl in d["claims"] if str(cl["verdict"]).startswith("幻觉"))
    L.append(f"**幻觉条目：{halluc} / {len(d['claims'])} 条主张未成立；"
             f"另有 {c['overread']} 条你在替 TA 补内心戏。**")
    L.append("")

    quotes = d.get("quote_checks") or []
    if quotes:
        L.append("**引文核对（你记得 TA 说过的话）**")
        L.append("")
        for q in quotes:
            cnts = q.get("counts") or {}
            cnt_txt = (f"（你 {cnts.get('me', 0)} 次 · TA {cnts.get('other', 0)} 次）"
                       if cnts else "")
            L.append(f"- 「{q['quote']}」→ **{q['verdict']}**{cnt_txt}")
            if q.get("when"):
                exp = (f"（应为 {q['expected_text']}）" if q.get("expected_text")
                       else "（没解析出具体日期）")
                L.append(f"  - 你说的时段：{q['when']}{exp}")
            for r in q.get("hits", [])[:2]:
                L.append(f"  - {_qref3(r, me, other)}")
        not_found = sum(1 for q in quotes if q["verdict"].startswith("查无此句"))
        bad_time = sum(1 for q in quotes if str(q["verdict"]).startswith("时间对不上"))
        both = sum(1 for q in quotes
                   if (q.get("counts") or {}).get("me", 0) and (q.get("counts") or {}).get("other", 0))
        only_t = sum(1 for q in quotes
                     if (q.get("counts") or {}).get("other", 0) and not (q.get("counts") or {}).get("me", 0))
        only_m = sum(1 for q in quotes
                     if (q.get("counts") or {}).get("me", 0) and not (q.get("counts") or {}).get("other", 0))
        L.append("")
        L.append(f"> 引文幻觉：{not_found} / {len(quotes)} 条在记录里找不到原句；"
                 f"时间对不上 {bad_time} 条（找不到不等于没说过，但至少说明记不清了）。")
        L.append(f"> 双向对比：{both} 条两边都说过；{only_t} 条只有 TA 说过；{only_m} 条只有你说过。")
        L.append("")

    tsig = d["their_signals"]
    L.append("**自动检索「TA 喜欢你」的候选证据**")
    L.append("")
    L.append(f"- 明确信号：**{len(tsig['strong'])} 条**")
    for r in tsig["strong"][:3]:
        L.append(f"  - {_qref(r, me)}")
    if not tsig["strong"]:
        L.append("  - → 没有找到能独立证明「喜欢」的硬证据。")
    L.append(f"- 玩笑语气（不采信）：{len(tsig['joke'])} 条")
    for r in tsig["joke"][:3]:
        L.append(f"  - {_qref(r, me)}")
    L.append(f"- 朋友式关心 / 礼貌（不能证明喜欢）：{c['weak_candidates']} 条")
    for r in tsig["weak_sample"][:4]:
        L.append(f"  - {_qref(r, me)}")
    L.append("")

    # ---- 三大误读
    L.append("## 三、三大误读")
    L.append("")
    L.append(f"### ① 把礼貌当关心 —— {c['misread']} / {c['polite']} 次")
    L.append("")
    L.append("> 口径：对方说「谢谢 / 好的 / 辛苦了 / 哈哈 / 晚安」这类礼貌或客套话后，"
             "你在 30 分钟内用恋爱级情绪回复，或连发 ≥2 条续聊。")
    L.append("")
    for p in d["polite_misread"][:10]:
        L.append(f"- {_qref(p['from'], me, 24)} → {_qref(p['to'], me, 40)}（{p['kind']}）")
    if not d["polite_misread"]:
        L.append("- 暂未发现。对方的客气可能真的只是客气。")
    L.append("")

    L.append(f"### ② 把玩笑当暗示 —— {c['joke_taken']} 次")
    L.append("")
    L.append("> 口径：对方带「哈哈 / 开玩笑 / 逗你」的消息后，你紧接着回"
             "「真的吗 / 你是不是 / 我当真了」等确认句。")
    L.append("")
    for p in d["joke_taken"][:10]:
        L.append(f"- {_qref(p['from'], me, 30)} → {_qref(p['to'], me, 40)}")
    if not d["joke_taken"]:
        L.append("- 暂未发现。")
    L.append("")

    L.append(f"### ③ 把普通聊天脑补成双向奔赴 —— {c['mutual']} 条")
    L.append("")
    L.append("> 口径：你的消息里出现「双向奔赴 / 在一起 / 恋爱 / 心动 / 情侣」等"
             "把关系往恋爱方向定义的词。")
    L.append("")
    for r in d["mutual"][:8]:
        L.append(f"- {_qref(r, me, 50)}")
    if not d["mutual"]:
        L.append("- 暂未发现。")
    L.append("")

    # ---- 脑补名场面
    L.append("## 四、脑补名场面（你替 TA 补的内心戏）")
    L.append("")
    L.append("> 你说出了对方没说过的心理活动，或替 TA 确认心意。")
    L.append("")
    for r in d["overread"][:8]:
        L.append(f"- {_qref(r, me, 50)}")
    if not d["overread"]:
        L.append("- 无。")
    if c["overread"] > 8:
        L.append(f"- ……另有 {c['overread'] - 8} 条，见 analysis.json")
    L.append("")

    # ---- LLM 复核记录
    review_items = d.get("review_items") or []
    if review_items:
        L.append("## 五、LLM 复核记录")
        L.append("")
        L.append("> 规则负责把候选找出来，模型负责读上下文定性。")
        L.append("")
        for it in review_items[:24]:
            L.append(f"- **{it['label']}** — {it['reason']}")
        if len(review_items) > 24:
            L.append(f"- ……另有 {len(review_items) - 24} 条")
        L.append("")

    # ---- 反方证据
    L.append("## 六、TA 也可能在意你的迹象（反方证据）")
    L.append("")
    L.append("> 这些不能证明喜欢，只是把数据的另一面也摆出来。")
    L.append("")
    for it in d.get("counter_evidence", {}).get("items", []):
        L.append(f"- {it}")
    L.append("")

    # ---- 数据面板
    L.append("## 七、数据面板")
    L.append("")
    tot = d["messages"]["total"] or 1
    L.append(f"- 消息条数：你 {d['messages']['me']} 条（{d['messages']['me'] / tot * 100:.1f}%）｜"
             f"对方 {d['messages']['other']} 条（{d['messages']['other'] / tot * 100:.1f}%）")
    if meta["time_ok"]:
        L.append(f"- 会话发起（间隔 >2 小时算新会话）：你 {st['init']['me']} 次｜对方 {st['init']['other']} 次")
        my_lat = st["latency"]["me"]
        th_lat = st["latency"]["other"]
        L.append(f"- 回复间隔中位数：你 {_gap(my_lat['median_s'] if my_lat else None)}｜"
                 f"对方 {_gap(th_lat['median_s'] if th_lat else None)}")
        L.append(f"- 秒回率（≤60 秒）：你 {_pct(my_lat['under60'] if my_lat else None)}｜"
                 f"对方 {_pct(th_lat['under60'] if th_lat else None)}")
    else:
        L.append("- 记录缺少时间戳：会话发起、回复速度等时间指标无法统计。")
    L.append(f"- 平均每条字数：你 {st['avg_chars']['me']:.1f} 字｜对方 {st['avg_chars']['other']:.1f} 字")
    L.append(f"- 连发（同一人连续 ≥2 条）：你 {st['double']['me']} 次｜对方 {st['double']['other']} 次")
    L.append(f"- 聊天时间范围：{meta.get('range') or '未知'}")
    sil = d.get("silences") or {}
    if sil.get("count"):
        lg = sil.get("longest") or {}
        L.append(f"- 冷场（相邻消息间隔 ≥1 天）：{sil['count']} 次；最长 {lg.get('days', '?')} 天"
                 f"（{lg.get('from_ts', '?')} → {lg.get('to_ts', '?')}），破冰："
                 f"你 {sil.get('breaker_me', 0)} 次 / TA {sil.get('breaker_other', 0)} 次")
    elif meta["time_ok"]:
        L.append("- 冷场（相邻消息间隔 ≥1 天）：没有（聊得挺连续）")

    stk = d.get("streak") or {}
    if meta["time_ok"] and stk.get("chat_days"):
        L.append(f"- 聊天天数：{stk['chat_days']} 天；最长连续聊天 {stk['longest']} 天，"
                 f"最后连续 {stk['current']} 天")
        op = d.get("daily_openers") or {}
        L.append(f"- 每天第一条消息：你 {op.get('me', 0)} 次｜对方 {op.get('other', 0)} 次")
        rh = d.get("rhythm") or {}
        tm = d["messages"]["me"] or 1
        to = d["messages"]["other"] or 1
        wk = "一二三四五六日"
        wd_txt = (f"；最活跃星期：周{wk[rh['peak_weekday']]}"
                  if rh.get("peak_weekday") is not None and 0 <= rh["peak_weekday"] < 7 else "")
        L.append(f"- 深夜消息（23:00–05:00）：你 {rh.get('late_me', 0)} 条"
                 f"（{rh.get('late_me', 0) / tm * 100:.0f}%）｜对方 {rh.get('late_other', 0)} 条"
                 f"（{rh.get('late_other', 0) / to * 100:.0f}%）"
                 + (f"；最活跃时段 {rh['peak_hour']} 点" if rh.get("peak_hour") is not None else "")
                 + wd_txt)
    tn = d.get("tone") or {}
    if tn:
        tm = d["messages"]["me"] or 1
        to = d["messages"]["other"] or 1
        L.append(f"- 带「哈哈/嘿嘿」的消息：你 {tn.get('laugh_me', 0)} 条"
                 f"（{tn.get('laugh_me', 0) / tm * 100:.0f}%）｜对方 {tn.get('laugh_other', 0)} 条"
                 f"（{tn.get('laugh_other', 0) / to * 100:.0f}%）；"
                 f"带表情的消息：你 {tn.get('emoji_me', 0)} 条（{tn.get('emoji_me', 0) / tm * 100:.0f}%）｜"
                 f"对方 {tn.get('emoji_other', 0)} 条（{tn.get('emoji_other', 0) / to * 100:.0f}%）")
    bo = d.get("bookends") or {}
    if bo.get("first"):
        f_who = "你" if bo["first"] == "me" else "对方"
        l_who = "你" if bo["last"] == "me" else "对方"
        L.append(f"- 这段记录由{f_who}先开口，最后一条是{l_who}发的。")

    ef = d.get("effort") or {}
    eft = ef.get("turns") or {}
    if eft.get("me") or eft.get("other"):
        efs = ef.get("short") or {}
        efl = ef.get("long_short") or {}

        def _er(w):
            t_ = eft.get(w, 0)
            return f"{efs.get(w, 0) / t_ * 100:.0f}%" if t_ else "—"

        L.append(f"- 回复敷衍度（短回＝有文字、有效字数 ≤2 且不是提问）："
                 f"TA 回你 {eft.get('other', 0)} 轮，短回 {efs.get('other', 0)} 轮（{_er('other')}）｜"
                 f"你回 TA {eft.get('me', 0)} 轮，短回 {efs.get('me', 0)} 轮（{_er('me')}）；"
                 f"你发长段（≥15 字）后 TA 只回 ≤5 字：{efl.get('other', 0)} 次"
                 f"（TA 发长段后你短回 {efl.get('me', 0)} 次）")
        for sp_ in (ef.get("samples") or [])[:2]:
            tag = "短回" if sp_.get("kind") == "short" else "长段短回"
            L.append(f"  - {tag}：{_qref(sp_['from'], me, 36)} → {_qref(sp_['to'], me, 24)}")

    wm = d.get("warmth") or {}
    if wm.get("verdict"):
        wa, wb = wm["first"], wm["second"]
        L.append(f"- 温度走向（按消息条数对半分前后两段）：**{wm['verdict']}**"
                 f"（前段 {wa.get('from')}~{wa.get('to')} → 后段 {wb.get('from')}~{wb.get('to')}）")
        for label, seg in (("前段", wa), ("后段", wb)):
            parts = [f"消息 你 {seg.get('me', 0)} / TA {seg.get('other', 0)}"]
            tot_init = seg.get("init_me", 0) + seg.get("init_other", 0)
            if tot_init:
                parts.append(f"TA 主动开聊 {seg.get('init_other', 0)}/{tot_init}"
                             f"（{seg.get('init_other_share', 0) * 100:.0f}%）")
            if seg.get("other_median_s") is not None:
                parts.append(f"TA 回复中位数 {_gap(seg['other_median_s'])}")
            if seg.get("other_avg_chars") is not None:
                parts.append(f"TA 平均 {seg['other_avg_chars']} 字/条")
            L.append(f"  - {label}：{'，'.join(parts)}")
        if wm.get("reasons"):
            L.append("  - 信号：" + "；".join(wm["reasons"]))

    anc = d.get("anchors") or {}
    if anc.get("first_date") or anc.get("heart_date"):
        heart_txt = anc.get("heart_date") or "未找到"
        hd = anc.get("heart_days")
        L.append(f"- 时间线：第一次聊天 {anc.get('first_date') or '未知'}；"
                 f"你第一次心动/试探 {heart_txt}" +
                 (f"（距今 {hd} 天）" if hd is not None else ""))
    if anc.get("last_other_init"):
        L.append(f"- TA 最近一次主动开新会话：{anc['last_other_init']}"
                 + (f"（{anc['days_since_other_init']} 天前）" if anc.get("days_since_other_init") is not None else ""))
    if anc.get("last_me_init"):
        L.append(f"- 你最近一次主动开新会话：{anc['last_me_init']}"
                 + (f"（{anc['days_since_me_init']} 天前）" if anc.get("days_since_me_init") is not None else ""))
    trend = d.get("trend") or []
    if trend:
        L.append("")
        L.append("**按月趋势**")
        L.append("")
        L.append("| 月份 | 消息（你/对方） | 脑补 | 脑补/百条 | 发起（你/对方） | 误读 |")
        L.append("| --- | --- | --- | --- | --- | --- |")
        for t in trend:
            L.append(f"| {t['month']} | {t['me']} / {t['other']} | {t['brain']} | "
                     f"{t.get('brain_per100', 0)} | "
                     f"{t['init_me']} / {t['init_other']} | {t['misread']} |")
    elif meta["time_ok"]:
        L.append("- 没有足够的按月数据。")
    pk = d.get("peak_month")
    if pk:
        L.append("")
        L.append(f"- 最上头的月份：**{pk['month']}**（脑补 {pk['brain']} 条，平均每 100 条你的消息有 "
                 f"{pk['brain_per100']} 条在加戏）")
    L.append("")

    # ---- 算法与边界
    comp = idx["components"]
    w = idx["weights"]

    def cv(x):
        return "无数据" if x is None else f"{x:.2f}"

    L.append("## 八、算法与边界")
    L.append("")
    L.append("- 四个分量：")
    L.append("  - 单向投入：你的消息比对方多出的比例 + 你发起新会话的占比（0~1）。")
    L.append("  - 脑补密度：你每 100 条消息里有多少条在恋爱化自我表述/替对方加戏，5 条封顶。")
    L.append("  - 礼貌误读率：对方礼貌消息里，被你高情绪回复或连发续聊的比例。")
    L.append("  - 证据幻觉率：你的主张在记录里找不到支撑的比例。")
    L.append(f"- 本次分量：单向投入 {cv(comp['one_sided'])}、脑补密度 {cv(comp['brain_density'])}、"
             f"礼貌误读率 {cv(comp['polite_misread_rate'])}、证据幻觉率 {cv(comp['claim_hallucination_rate'])}")
    L.append(f"- 本次权重：单向投入 {w['s1']:.2f}、脑补密度 {w['s2']:.2f}、"
             + (f"礼貌误读 {w['s3']:.2f}、证据幻觉 {w['s4']:.2f}" if "s4" in w else
                f"礼貌误读 {w['s3']:.2f}（无主张核验时不含幻觉分量）")
             + "；某项无数据时按比例分给其余项。")
    if idx["reciprocal_factor"] != 1.0:
        L.append("- 修正：检测到对方明确信号（非玩笑）→ 指数 × 0.35。")
    if idx["capped_not_joined"]:
        L.append("- 修正：记录里没找到你的心动信号，指数封顶 15%。")
    L.append("- 置信度：样本 <50 条、任一方 <15 条或跨度 <3 天 → 低；<200 条或无时间戳 → 中；"
             "≥200 条且 ≥7 天 → 高。")
    if review_items:
        L.append(f"- LLM 复核：已并入 {len(review_items)} 条逐条判定（规则召回 + 语义定性）。")
    else:
        L.append("- LLM 复核：本次未做，数字全部来自关键词与频次规则。")
    L.append("- 引文核对：按去掉空格和标点后的原文做子串匹配；查无此句不等于对方没说过，"
             "只表示现有记录里没有这句话。")
    L.append("- 同一个人、同一个对方会记入历史；下次再分析会自动对比上一次指数。")
    L.append("- 全部判断是启发式算术 + 语义复核，不是读心术，也不是心理诊断。"
             "「找不到证据」只表示聊天记录里没有支撑，不等于对方一定不喜欢。")
    L.append("- 本报告由本机脚本离线生成；脚本不联网，也不上传记录。")
    L.append("")
    L.append("## 可分享文案（直接复制）")
    L.append("")
    L.append("```text")
    L.append(share_text(d))
    L.append("```")
    L.append("")
    return "\n".join(L)


def redact_data(d: dict) -> dict:
    """给共享用的副本：真实昵称 → 匿名代号（默认 A/B/C…，可自定义），正文里的名字也替换。"""
    v = copy.deepcopy(d)
    meta = v["meta"]
    me0, other0 = meta.get("me", ""), meta.get("other", "")
    skipped = list(meta.get("skipped_speakers") or [])
    labels = list(meta.get("redact_labels") or [])
    if len(labels) < 2:
        labels = ["A", "B"]
    me_lab, other_lab = str(labels[0]), str(labels[1])
    extras = [str(x) for x in labels[2:] if str(x)]
    if me_lab == "甲" and other_lab == "乙":
        pool = list("丙丁戊己庚辛壬癸")
    else:
        pool = [chr(ord("C") + i) for i in range(24)]
    used = {me_lab, other_lab, *extras}
    pool = [p for p in pool if p not in used]
    names = []
    if me0:
        names.append((me0, me_lab))
    if other0:
        names.append((other0, other_lab))
    skipped_labels = {}
    for i, s in enumerate(skipped):
        if s:
            if i < len(extras):
                label = extras[i]
            elif pool:
                label = pool.pop(0)
            else:
                label = f"P{i + 1}"
            skipped_labels[s] = label
            names.append((s, label))
    names.sort(key=lambda x: -len(x[0]))

    def pseudo(sp) -> str:
        if sp == me0:
            return me_lab
        if sp == other0:
            return other_lab
        return skipped_labels.get(sp, "别人")

    def scrub(s: str) -> str:
        for nm, rep in names:
            if nm:
                s = s.replace(nm, rep)
        return s

    def walk(x) -> None:
        if isinstance(x, dict):
            if "speaker" in x:
                sp = x.get("speaker")
                x["speaker"] = pseudo(sp)
            for k, val in list(x.items()):
                if k == "speaker":
                    continue
                if isinstance(val, str):
                    x[k] = scrub(val)
                else:
                    walk(val)
        elif isinstance(x, list):
            for i, val in enumerate(x):
                if isinstance(val, str):
                    x[i] = scrub(val)
                else:
                    walk(val)

    walk(v)
    meta["me"] = me_lab
    meta["other"] = other_lab
    meta["skipped_speakers"] = []
    meta["redacted"] = True
    return v


def share_text(d: dict) -> str:
    """一段可以直接复制分享的摘要文字。"""
    meta, idx, rel, c = d["meta"], d["index"], d["relationship"], d["counts"]
    conf = d.get("confidence") or {}
    day_y = rel.get("days_your", d.get("days"))
    day_t = rel.get("days_them", d.get("days"))
    wait = rel.get("waiting_days")
    lines = [
        f"自作多情指数 {idx['value']:.2f}%｜你的视角：{rel['you_view']}·第 {day_y if day_y else '?'} 天｜"
        f"对方的视角：{rel['them_view']}·第 {day_t if day_t else '?'} 天",
        f"恋爱参与人数 {rel['participants']}/2（{rel['me_status']}；{rel['them_status']}；"
        f"已等待 {wait if (rel.get('me_joined') and wait is not None) else '—'} 天）",
    ]
    if conf.get("level") == "low":
        lines.append("（样本偏小，仅供参考）")
    prof = d.get("profile") or {}
    if prof.get("name"):
        lines.append("自作多情类型：" + prof["name"])
    wm = d.get("warmth") or {}
    if wm.get("verdict"):
        lines.append("温度走向：" + wm["verdict"])
    lines.append(f"把礼貌当关心 {c['misread']} 次｜把玩笑当暗示 {c['joke_taken']} 次｜"
                 f"把普通聊天当双向奔赴 {c['mutual']} 条")
    claims = "；".join(f"「{cl['claim']}」→{cl['verdict']}" for cl in d.get("claims", []))
    if claims:
        lines.append("幻觉检测：" + claims)
    lines.append("一句话：" + d["one_liner"])
    cmp_ = d.get("comparison")
    if cmp_ and cmp_.get("prev_index") is not None:
        lines.append(f"复诊对比：上次 {cmp_['prev_index']:.2f}% → 本次 {idx['value']:.2f}%")
    return "\n".join(lines)


# ============================================================ 一页诊断书（HTML）
def build_card(d: dict) -> str:
    meta, idx, rel, c = d["meta"], d["index"], d["relationship"], d["counts"]
    me = meta["me"]
    conf = d.get("confidence") or {}
    days = d.get("days")
    day_you = rel.get("days_your", days)
    day_them = rel.get("days_them", days)
    claims = d.get("claims", [])
    if not claims:
        claims

    def tile(k, v, s=""):
        return (f'<div class="tile"><div class="k">{_esc(k)}</div>'
                f'<div class="v">{_esc(v)}</div><div class="s">{_esc(s)}</div></div>')

    claim_html = "".join(
        f'<li><span class="q">「{_esc(cl["claim"])}」</span> '
        f'<b class="{"bad" if str(cl["verdict"]).startswith("幻觉") else "good"}">{_esc(cl["verdict"])}</b></li>'
        for cl in claims
    )
    overread_html = "".join(
        f"<li>{_esc(_qref(r, me, 80))}</li>" for r in d.get("overread", [])[:3]
    ) or "<li>无</li>"
    counter_html = "".join(
        f"<li>{_esc(x)}</li>"
        for x in d.get("counter_evidence", {}).get("items", [])[:5]
    )
    quote_html = ""
    if d.get("quote_checks"):
        rows = "".join(
            f"<li>「{_esc(q['quote'])}」 → <b>{_esc(q['verdict'])}</b>"
            + (f"（你 {q['counts'].get('me', 0)} · TA {q['counts'].get('other', 0)}）"
               if q.get("counts") else "")
            + "</li>"
            for q in d["quote_checks"][:5]
        )
        quote_html = f'<section><h2>引文核对</h2><ul>{rows}</ul></section>'
    cmp_html = ""
    if d.get("comparison"):
        cmp_ = d["comparison"]
        series = d.get("history_series") or []
        ser = ""
        if len(series) >= 2:
            ser = "<br>历史指数：" + " → ".join(f"{p['index']:.1f}%" for p in series[-5:])
        cmp_html = (f'<p class="cmp">复诊对比：上次 {cmp_["prev_index"]:.2f}% → '
                    f'本次 {idx["value"]:.2f}%{ser}</p>')
    review_html = ""
    if d.get("review_items"):
        rows = "".join(
            f"<li><b>{_esc(it['label'])}</b> — {_esc(it['reason'])}</li>"
            for it in d["review_items"][:8]
        )
        review_html = f'<section><h2>LLM 复核</h2><ul class="small">{rows}</ul></section>'

    comp = idx.get("components", {})

    def comp_row(label: str, key: str) -> str:
        v = comp.get(key)
        if v is None:
            return ""
        pct = max(0.0, min(100.0, float(v) * 100))
        return (f'<div class="bar-row"><span class="bl">{_esc(label)}</span>'
                f'<span class="track"><i style="width:{pct:.1f}%"></i></span>'
                f'<span class="bv">{pct:.0f}%</span></div>')

    comp_html = "".join([
        comp_row("单向投入", "one_sided"),
        comp_row("脑补密度", "brain_density"),
        comp_row("礼貌误读", "polite_misread_rate"),
        comp_row("证据幻觉", "claim_hallucination_rate"),
    ])
    trend = d.get("trend") or []
    trend_html = ""
    if trend:
        maxb = max((t.get("brain", 0) for t in trend), default=1) or 1
        cols = "".join(
            f'<div class="tcol"><div class="tbar" style="height:{max(4, int(t.get("brain", 0) / maxb * 58))}px"></div>'
            f'<div class="tval">{t.get("brain", 0)}</div>'
            f'<div class="tlab">{_esc(str(t.get("month", ""))[5:])}月</div></div>'
            for t in trend
        )
        peak = d.get("peak_month") or {}
        peak_txt = (f'<p class="cmp">最上头：{_esc(peak["month"])}（{peak["brain_per100"]} 条/百条）</p>'
                    if peak else "")
        trend_html = (f'<section><h2>按月脑补条数</h2><div class="trend">{cols}</div>'
                      f'{peak_txt}</section>')

    def _evd(ref) -> str:
        ts = ref.get("ts") if isinstance(ref, dict) else None
        return str(ts)[:10] if ts else ""

    ev_items: list[tuple[str, str, str]] = []
    for cl in claims:
        ev_items.append(("hf", f"主张「{cl['claim']}」→ {cl['verdict']}", ""))
    for q in d.get("quote_checks", []):
        hits = q.get("hits") or []
        ev_items.append(("hf", f"引文「{q['quote']}」→ {q['verdict']}",
                         _evd(hits[0]) if hits else ""))
    for p in d.get("polite_misread", [])[:12]:
        ev_items.append(("polite", f"{_qref(p['from'], me, 30)} → {_qref(p['to'], me, 50)}",
                         _evd(p["from"])))
    for p in d.get("joke_taken", [])[:10]:
        ev_items.append(("joke", f"{_qref(p['from'], me, 30)} → {_qref(p['to'], me, 50)}",
                         _evd(p["from"])))
    for r in d.get("overread", [])[:12]:
        ev_items.append(("brain", f"脑补：{_qref(r, me, 70)}", _evd(r)))
    for r in d.get("mutual", [])[:10]:
        ev_items.append(("brain", f"双向奔赴：{_qref(r, me, 70)}", _evd(r)))
    for it in d.get("review_items", [])[:20]:
        ev_items.append(("review", f"{it['label']} — {it['reason']}", ""))
    for x in d.get("counter_evidence", {}).get("items", []):
        ev_items.append(("counter", x, ""))
    ev_html = "".join(
        f'<li class="evi" data-k="{k}" data-d="{dd}">{_esc(t)}</li>'
        for k, t, dd in ev_items
    )
    cats = [("all", "全部"), ("hf", "幻觉/引文"), ("polite", "礼貌"), ("joke", "玩笑"),
            ("brain", "脑补"), ("review", "复核"), ("counter", "反方")]

    def cat_count(key: str) -> int:
        if key == "all":
            return len(ev_items)
        return sum(1 for kk, _, _ in ev_items if kk == key)

    chips_html = "".join(
        f'<button class="chipf{" on" if k == "all" else ""}" data-f="{k}">'
        f'{_esc(label)} {cat_count(k)}</button>'
        for k, label in cats
    )
    who_meta = (f"你 = {meta['me']}，对方 = {meta['other']}（已脱敏）" if meta.get("redacted")
                else f"你 = {meta['me']}，对方 = {meta['other']}")
    share_html = (
        '<section><h2>可分享文案</h2>'
        f'<pre id="share-text" class="share">{_esc(share_text(d))}</pre>'
        '<button class="chipf" id="copy-share" type="button">复制文案</button>'
        '</section>'
    )
    prof = d.get("profile") or {}
    profile_html = (
        f'<div class="profile"><b>{_esc(prof["name"])}</b> — {_esc(prof.get("line", ""))}</div>'
        if prof.get("name") else ""
    )
    wm = d.get("warmth") or {}
    warmth_chip = (f'<span class="chip">温度走向 {_esc(wm["verdict"])}</span>'
                   if wm.get("verdict") else "")
    ef = d.get("effort") or {}
    so_rate = (ef.get("short_rate") or {}).get("other")
    effort_chip = (f'<span class="chip">TA 短回 {so_rate * 100:.0f}%</span>'
                   if so_rate is not None and (ef.get("turns") or {}).get("other") else "")
    pct = max(0, min(100, float(idx["value"])))
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>自作多情诊断报告</title>
<style>
  :root {{ --bg:#f4f1ea; --card:#fffdf8; --ink:#1f2937; --muted:#6b7280;
           --line:#e7e0d3; --accent:#b45309; --good:#047857; --bad:#b91c1c; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:24px 12px 40px; background:var(--bg); color:var(--ink);
         font-family: -apple-system, "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif; }}
  .card {{ max-width:520px; margin:0 auto; background:var(--card); border:1px solid var(--line);
          border-radius:20px; padding:22px 20px; box-shadow:0 8px 30px rgba(0,0,0,.06); }}
  .eyebrow {{ font-size:12px; letter-spacing:.18em; color:var(--accent); font-weight:700; }}
  h1 {{ font-size:22px; margin:6px 0 2px; }}
  .meta {{ color:var(--muted); font-size:12px; margin-bottom:16px; }}
  .big {{ display:flex; align-items:baseline; gap:8px; }}
  .big .num {{ font-size:52px; font-weight:800; color:var(--accent); line-height:1; }}
  .big .unit {{ font-size:20px; font-weight:700; color:var(--accent); }}
  .bar {{ height:10px; background:#efe9dc; border-radius:999px; overflow:hidden; margin:12px 0 6px; }}
  .bar > i {{ display:block; height:100%; width:{pct:.1f}%; background:linear-gradient(90deg,#d97706,#b91c1c); }}
  .oneliner {{ font-size:14px; margin:10px 0 16px; }}
  .profile {{ font-size:12px; color:#374151; border-left:3px solid var(--accent);
             padding:4px 8px; margin:0 0 12px; background:#faf7f0; border-radius:6px; line-height:1.6; }}
  .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:14px 0; }}
  .tile {{ border:1px solid var(--line); border-radius:14px; padding:10px 12px; background:#fff; }}
  .tile .k {{ font-size:11px; color:var(--muted); }}
  .tile .v {{ font-size:18px; font-weight:700; margin-top:2px; }}
  .tile .s {{ font-size:11px; color:var(--muted); margin-top:2px; }}
  h2 {{ font-size:15px; margin:20px 0 8px; padding-left:8px; border-left:3px solid var(--accent); }}
  ul {{ margin:0; padding-left:18px; }}
  li {{ font-size:13px; line-height:1.65; margin:4px 0; }}
  .small li {{ font-size:12px; color:#374151; }}
  .q {{ color:#111827; }}
  .good {{ color:var(--good); }}
  .bad {{ color:var(--bad); }}
  .counts {{ display:flex; gap:8px; flex-wrap:wrap; margin:6px 0 0; }}
  .chip {{ border:1px solid var(--line); border-radius:999px; padding:4px 10px; font-size:12px; background:#fff; }}
  .bars {{ display:flex; flex-direction:column; gap:6px; }}
  .bar-row {{ display:grid; grid-template-columns:72px 1fr 44px; gap:8px; align-items:center; font-size:12px; }}
  .bl {{ color:var(--muted); }}
  .track {{ height:8px; background:#efe9dc; border-radius:999px; overflow:hidden; display:block; }}
  .track > i {{ display:block; height:100%; background:#d97706; }}
  .bv {{ text-align:right; color:var(--muted); }}
  .trend {{ display:flex; align-items:flex-end; gap:10px; min-height:82px; padding:6px 2px 0; }}
  .tcol {{ display:flex; flex-direction:column; align-items:center; gap:2px; flex:1; }}
  .tbar {{ width:70%; max-width:26px; background:linear-gradient(180deg,#f59e0b,#b45309); border-radius:4px 4px 0 0; }}
  .tval {{ font-size:11px; font-weight:700; }}
  .tlab {{ font-size:10px; color:var(--muted); }}
  .chipf {{ border:1px solid var(--line); background:#fff; border-radius:999px; padding:5px 10px;
           font-size:12px; color:var(--ink); cursor:pointer; }}
  .chipf.on {{ background:#1f2937; color:#fff; border-color:#1f2937; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; margin:6px 0 10px; }}
  #ev-q {{ width:100%; padding:8px 10px; border:1px solid var(--line); border-radius:10px;
          font-size:13px; margin:4px 0 8px; background:#fff; color:var(--ink); }}
  .daterow {{ display:flex; gap:6px; align-items:center; margin:0 0 8px; }}
  .daterow input {{ flex:1; padding:6px 8px; border:1px solid var(--line); border-radius:8px;
                   font-size:12px; background:#fff; color:var(--ink); }}
  .daterow span {{ color:var(--muted); font-size:12px; }}
  .share {{ white-space:pre-wrap; font-family:inherit; font-size:12px; line-height:1.7;
           background:#faf7f0; border:1px solid var(--line); border-radius:10px;
           padding:10px; margin:6px 0 8px; }}
  #ev-empty {{ color:var(--muted); font-size:12px; }}
  .note {{ color:var(--muted); font-size:11px; line-height:1.6; margin-top:18px; border-top:1px dashed var(--line); padding-top:10px; }}
  .cmp {{ font-size:12px; color:var(--muted); }}
  @media print {{ body {{ background:#fff; padding:0; }} .card {{ box-shadow:none; border:none; }} }}
</style>
</head>
<body>
<div class="card">
  <div class="eyebrow">自作多情检测 · zizuo-duoqing</div>
  <h1>清醒诊断书</h1>
  <div class="meta">样本 {meta['n']} 条 · {days if days else '?'} 天 · {_esc(meta['generated_at'])}<br>
  {_esc(who_meta)}</div>
  <div class="big"><span class="num">{idx['value']:.2f}</span><span class="unit">%</span></div>
  <div class="bar"><i></i></div>
  <div class="oneliner">{_esc(d['one_liner'])}</div>
  {profile_html}
  {cmp_html}
  <div class="grid">
    {tile('你的视角', f"{rel['you_view']} · 第 {day_you if day_you else '?'} 天")}
    {tile('对方的视角', f"{rel['them_view']} · 第 {day_them if day_them else '?'} 天")}
    {tile('恋爱参与人数', f"{rel['participants']}/2", f"已等待 {rel.get('waiting_days') if rel.get('me_joined') else '—'} 天")}
    {tile('置信度', conf.get('label', '—'), '样本偏小，仅供参考' if conf.get('level') == 'low' else '')}
  </div>
  <div class="counts">
    <span class="chip">礼貌当关心 {c['misread']}/{c['polite']}</span>
    <span class="chip">玩笑当暗示 {c['joke_taken']}</span>
    <span class="chip">脑补双向奔赴 {c['mutual']}</span>
    <span class="chip">脑补内心戏 {c['overread']}</span>
    {effort_chip}{warmth_chip}
  </div>
  <section><h2>指数分量</h2><div class="bars">{comp_html}</div></section>
  {trend_html}
  <section><h2>幻觉检测</h2><ul>{claim_html or '<li>未核验主张</li>'}</ul>{quote_html}</section>
  <section><h2>最扎心的三条</h2><ul>{overread_html}</ul></section>
  {review_html}
  <section><h2>TA 也可能在意你的迹象</h2><ul class="small">{counter_html}</ul></section>
  <section><h2>证据筛选</h2>
    <input id="ev-q" type="search" placeholder="搜索证据：句子、关键词…">
    <div class="daterow">
      <input id="ev-from" type="date" aria-label="开始日期">
      <span>~</span>
      <input id="ev-to" type="date" aria-label="结束日期">
      <button id="ev-reset" class="chipf" type="button">重置</button>
    </div>
    <div class="chips">{chips_html}</div>
    <ul class="ev">{ev_html}</ul>
    <p id="ev-empty" style="display:none">没有匹配的条目。</p>
  </section>
  {share_html}
  <div class="note">
    本报告是启发式算术 + 语义复核，不是读心术，也不是心理诊断。找不到证据 ≠ 对方一定不喜欢。
    数据只在本机离线生成，未上传。
  </div>
</div>
<script>
(function(){{
  var btns = document.querySelectorAll('.chipf[data-f]');
  var items = document.querySelectorAll('.evi');
  var empty = document.getElementById('ev-empty');
  var box = document.getElementById('ev-q');
  var from = document.getElementById('ev-from');
  var to = document.getElementById('ev-to');
  var resetBtn = document.getElementById('ev-reset');
  var copyBtn = document.getElementById('copy-share');
  var cat = 'all';
  function apply(){{
    var term = ((box && box.value) || '').trim().toLowerCase();
    var fv = (from && from.value) || '';
    var tv = (to && to.value) || '';
    var shown = 0;
    items.forEach(function(it){{
      var okCat = (cat === 'all' || it.getAttribute('data-k') === cat);
      var okTerm = !term || (it.textContent || '').toLowerCase().indexOf(term) !== -1;
      var dd = it.getAttribute('data-d') || '';
      var okDate = true;
      if (dd && (fv || tv)) {{
        if (fv && dd < fv) okDate = false;
        if (tv && dd > tv) okDate = false;
      }}
      var hit = okCat && okTerm && okDate;
      it.style.display = hit ? '' : 'none';
      if (hit) shown++;
    }});
    if (empty) empty.style.display = shown ? 'none' : '';
  }}
  btns.forEach(function(b){{
    b.addEventListener('click', function(){{
      btns.forEach(function(x){{ x.classList.remove('on'); }});
      b.classList.add('on');
      cat = b.getAttribute('data-f');
      apply();
    }});
  }});
  if (box) box.addEventListener('input', apply);
  if (from) from.addEventListener('change', apply);
  if (to) to.addEventListener('change', apply);
  if (resetBtn) resetBtn.addEventListener('click', function(){{
    cat = 'all';
    btns.forEach(function(x){{ x.classList.toggle('on', x.getAttribute('data-f') === 'all'); }});
    if (box) box.value = '';
    if (from) from.value = '';
    if (to) to.value = '';
    apply();
  }});
  if (copyBtn) copyBtn.addEventListener('click', function(){{
    var pre = document.getElementById('share-text');
    var txt = pre ? pre.textContent : '';
    function done(){{ copyBtn.textContent = '已复制'; setTimeout(function(){{ copyBtn.textContent = '复制文案'; }}, 1200); }}
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(txt).then(done, function(){{}});
    }}
  }});
}})();
</script>
</body>
</html>
"""
