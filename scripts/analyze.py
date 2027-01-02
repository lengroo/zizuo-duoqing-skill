#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自作多情检测分析器。

输入：normalize.py 产出的 messages.jsonl
输出：analysis.json + report.md

用法：
    python3 analyze.py messages.jsonl --me 我 --other 对方 --out ./zizuo-report
    python3 analyze.py messages.jsonl --me 我 --other 对方 --claim "他喜欢过我"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median

from render import build_card, redact_data, render_report, share_text

# ============================================================ 词表
STRONG_FLIRT_ME = re.compile(
    r"想你了|好想你|很想你|我想你|喜欢你|好喜欢你|爱你|心动|想见你|吃醋|"
    r"宝贝|宝宝|亲爱的|么么|亲亲|抱抱|❤|😘|🥰|🌹|比心|想亲|想抱"
)

OVERREAD_RE = re.compile("|".join([
    r"你是不是(真的|有点|已经)?(喜欢|在意|想|吃醋|害羞|心动|在想我)",
    r"你(肯定|一定|其实|就是|该不会)(是)?(喜欢|在意|心动|吃醋|在想我)",
    r"(喜欢|在意|想)我(了)?(吧|吗|对不对|是吧)",
    r"吃醋(了|了吧|了吗)|想我(了|了吧|了吗)",
    r"是不是对我(有感觉|有意思|动心)",
    r"(暗示|暗示我|暗示什么|话里有话|暗戳戳)",
    r"(偷看|偷瞄|暗恋)我",
    r"你(是不是)?(不知道|没发现)我(喜欢|爱)你",
    r"我知道你(喜欢|在意|心动|害羞)",
    r"其实你也(喜欢|在意|心动)",
    r"我(懂|听出来)了.{0,6}(你|喜欢|在意)",
]))

MUTUAL_RE = re.compile(
    r"双向奔赴|双向的?|奔赴|在一起|谈恋爱|恋爱|男朋友|女朋友|对象|情侣|官宣|约会|牵手|"
    r"缘分|命中注定|天选|cp|CP|结婚|嫁给我|娶你|喜欢你|爱你|想你|想见你|心动|暗恋|表白|吃醋|"
    r"宝贝|宝宝|亲爱的|么么|亲亲|抱抱|暧昧|像情侣|情侣头像|我们以后|以后我们"
)

ME_ROMANCE_RE = re.compile(
    STRONG_FLIRT_ME.pattern + "|" + MUTUAL_RE.pattern + "|" + OVERREAD_RE.pattern
)

POLITE_EXACT = re.compile(
    r"^(好的?|好滴|好嘞|好呀|好哦|好嘛|好哒|行|行吧|行呀|可以|可以的|没问题|收到|了解|明白|"
    r"嗯|嗯嗯|嗯呐|哦|哦哦|噢|哈哈+|哈哈哈+|嘿嘿+|哈|OK|ok|okay|ok啦|"
    r"谢谢|谢谢你|谢谢啦|感谢|多谢|辛苦啦|辛苦了|早安|早上好|晚安|拜拜|再见|没事|没关系)"
    r"[!！。.~～…?？\s]*$"
)
POLITE_CONTAIN = re.compile(
    r"谢谢|感谢|麻烦你|麻烦你了|辛苦你了|辛苦啦|辛苦你|辛苦|不好意思|抱歉|对不起|"
    r"早点休息|早点睡|注意安全|路上小心|到家说一声|到家告诉我|多喝热水|别熬夜|"
    r"记得吃饭|按时吃饭|好好休息|保重|加油|你可以的|没关系|没事|别客气|应该的|不客气|"
    r"有空再聊|下次再聊|下次一起|改天|回头聊"
)
CARELIKE_RE = re.compile(r"早点|休息|安全|路上|到家|多喝|熬夜|吃饭|保重|辛苦|别太累|注意身体")

JOKE_RE = re.compile(r"哈哈|hhh|嘿嘿嘿|笑死|开个玩笑|开玩笑|逗你|狗头|doge|🐶|2333|乐死|绷不住")
TAKEN_RE = re.compile(
    r"真的吗|真的假的|当真|我当真|说真的|说真的吗|你是不是|是不是喜欢|别开玩笑|不开玩笑|"
    r"我信了|那你是|所以你是|暗示|话里有话|我听出来了|我懂了|说好了|一言为定|那我们|"
    r"那就这么定了|你认真的吗|你没有骗我吧|我差点就信了"
)

WEAK_CARE_RE = re.compile(
    r"谢谢|感谢|辛苦|麻烦你|你真好|你人真好|你人很好|你真(的)?(好|不错|有趣|有意思|可爱|聪明)|"
    r"早点休息|早点睡|注意安全|路上小心|到家.{0,3}(说|告诉|发)|多喝热水|别熬夜|记得吃饭|按时吃饭|"
    r"好好休息|保重|加油|你可以的|没关系|没事|不客气|应该的|有空再聊|下次一起|改天|回头聊|"
    r"在吗|在干嘛|干嘛呢|吃了吗|睡了吗|早安|晚安|哈哈|嘿嘿"
)

STRONG_THEIRS_RE = re.compile("|".join([
    # 「喜欢你做的菜/穿的衣服/说的那句/家的猫」喜欢的是东西不是人，后接动词/家时不算。
    r"(?:真的|很|好|挺|特别|超|超级|一直)?(?:喜欢|爱)(?:着|过)?你(?![们的人家做穿说写唱画弹跳])",
    r"做我(?:的)?(?:女|男)?朋友",
    r"当我(?:的)?(?:女|男)?朋友",
    r"(?:我们|咱俩|咱们?)(?:在一起|谈恋爱|交往)",
    # 「我想你帮我/应该知道/说件事」是功能句，不是想念。
    r"想你了|好想你|很想你|我也想你|我想你(?![帮应知说问请来去看听做])",
    r"想见你|想亲你|想抱你",
    r"我吃醋|吃醋了",
    r"非你不可|只喜欢你|最喜欢你",
    r"你是我的(?:唯一|光)|我的(?:男朋友|女朋友|对象)",
]))
RETRACT_RE = re.compile(r"开玩笑|开个玩笑|逗你|别当真|说着玩|骗你的|闹着玩")
NEG_RETRACT_RE = re.compile(r"没开玩笑|不是开玩笑|不开玩笑|没骗你|没逗你|认真的|说真的|我是真的")
BORING_TOGETHER_RE = re.compile(r"工作|上班|学习|上课|值班|合作|打球|吃饭|聊天|住|生活")

CLAIM_FEELING_RE = re.compile(
    r"喜欢|爱|心动|暗恋|好感|有意思|想我|想念|想你|想见|吃醋|在一起|恋爱|交往|表白|情侣|"
    r"男女朋友|男朋友|女朋友|对象"
)
CLAIM_WEAK_RE = re.compile(r"关心|在意|在乎|照顾|体贴|约|见面|请客|请我|出来")
CLAIM_QUICK_RE = re.compile(r"秒回|回得?快|回消息.{0,4}快|回复.{0,4}快|每次都回")
CLAIM_INIT_RE = re.compile(r"主动(?:找|联系|发消息|聊天|来找)|(?:都是|总是|经常|老是)(?:他|她|TA|ta)先(?:找|发|联系)")
CLAIM_DAILY_RE = re.compile(r"每天(?:都|也)?(?:找|联系|发|聊|跟我|和我)|天天(?:找|联系|聊)")
CLAIM_EXCLUSIVE_RE = re.compile(r"只对我|对别人不|别人没有|独一无二|只对你")
CLAIM_SLOW_RE = re.compile(r"回(?:我)?(?:消息|复)?(?:得|的)?(?:很|太|特别|真)?慢|已读不回|不回我|不回复|爱答不理|不理我")
CLAIM_AMBIG_RE = re.compile(r"暧昧")
CLAIM_HOTCOLD_RE = re.compile(r"忽冷忽热|时冷时热|一会儿热|一会儿冷|态度.{0,4}变")
CLAIM_BACKUP_RE = re.compile(r"备胎|鱼塘|养鱼|吊着我|吊我")
CLAIM_EFFORT_RE = re.compile(r"敷衍|嗯哦好|只回.{0,4}(?:嗯|哦|好)|回.{0,4}一个字|惜字如金")
CLAIM_TREND_RE = re.compile(
    r"越来越冷淡|越来越冷|变冷淡|冷淡了|最近.{0,6}(?:冷淡|不理|敷衍|冷了)"
    r"|以前.{0,8}现在.{0,6}冷|热情.{0,6}冷|态度.{0,4}冷")
CLAIM_SELF_RE = re.compile(
    r"^\s*我(?:很|真的|好|特别|越来越)?(?:喜欢|爱上|爱|想念|暗恋|心动)"
    r"(?:他|她|TA|ta|对方|上了|了)?\s*[。.!！~～…]*$")
# 否定主张（「他不喜欢我」「没说过喜欢我」）：核验方向要反过来。
# 先剔掉疑问形式（是不是/喜不喜欢…），免得把提问误判成否定。
_CLAIM_QUESTION_FORM_RE = re.compile(r"是不是|会不会|有没有|喜不喜欢|爱不爱|想不想|在不在意")
_CLAIM_NEGATED_RE = re.compile(
    r"(?:不|没|没有|从没|从来没|从未|从不|从来不|未曾|并非|不是)"
    r"(?:说过|表达过|对我|对你|那么|太|真的)?\s*"
    r"(?:喜欢|爱|心动|暗恋|表白|在意|在乎|关心|想我|想念|吃醋|秒回|回得快|回复快|有意思|主动|暧昧|变冷淡|冷淡|敷衍)"
)


def claim_negated(claim: str) -> bool:
    s = _CLAIM_QUESTION_FORM_RE.sub("", claim)
    # 双重否定（「他不是不喜欢我」「没说过不喜欢我」）方向是肯定的，别反着判。
    if re.search(r"(?:不是|没有|并非|没说过|从没说过|从来没说过)\s*不", s):
        return False
    return bool(_CLAIM_NEGATED_RE.search(s)
                or re.search(r"没意思|不感兴趣|没感觉|不是每天|不是天天|不慢|没有已读不回", s))
QUESTION_RE = re.compile(r"[?？]|(?:吗|呢|么|嘛)\s*[。.!！~～…]*$")


# 明确信号逐处过滤：否定（「我不想你了」）、反问（「谁喜欢你啊」）、
# 后缀翻案（「喜欢你才怪/个头」）、第三人称转述（「我朋友喜欢你」）都不算对方表态。
# 双重否定（「我不是不想你」）方向是肯定的，保留。
_STRONG_NEG_PREFIX_RE = re.compile(
    r"(?:才不|才没|并不|没有|从没|从未|不曾|没|不|谁|哪有|怎么会|凭什么)"
    r"(?:真的|很|好|挺|特别|超|超级|一直|太|那么)?$"
)
_STRONG_DOUBLE_NEG_RE = re.compile(r"(?:不是|没有|并非|没说过)\s*不")
_STRONG_THIRD_PARTY_RE = re.compile(
    r"(?:我朋友|朋友|他|她|同事|同学|室友|我哥|我姐|我弟|我妹|别人|人家)$"
)
_STRONG_RETRACT_SUFFIX_RE = re.compile(r"^(?:才怪|个头|个鬼|个屁)")


def _strong_match_ok(text: str, m: re.Match) -> bool:
    prefix = text[max(0, m.start() - 10):m.start()]
    suffix = text[m.end():m.end() + 4]
    if _STRONG_RETRACT_SUFFIX_RE.search(suffix):
        return False
    if _STRONG_THIRD_PARTY_RE.search(prefix):
        return False
    if _STRONG_NEG_PREFIX_RE.search(prefix) \
            and not _STRONG_DOUBLE_NEG_RE.search(prefix):
        return False
    return True


def their_strong_kind(text: str) -> str | None:
    """对方消息里的情感信号：strong / joke / ambiguous / None。"""
    if not any(_strong_match_ok(text, m) for m in STRONG_THEIRS_RE.finditer(text)):
        return None
    if RETRACT_RE.search(text) and not NEG_RETRACT_RE.search(text):
        return "joke"
    if "在一起" in text and BORING_TOGETHER_RE.search(text):
        return "ambiguous"
    if "想见你" in text and re.search(r"谈|工作|开会|面试|聊聊正事|当面说", text):
        return "ambiguous"
    return "strong"


# ============================================================ 小工具
def parse_dt(ts) -> datetime | None:
    if not ts:
        return None
    s = str(ts).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def fmt_ts(ts) -> str:
    return (str(ts) if ts else "时间未知")[:16]


def eff_len(text) -> int:
    """有效字数：去掉 [表情] 标签、标点、空白、emoji 后剩下的字母/数字/汉字数。"""
    t = re.sub(r"\[[^\[\]\s]{1,16}\]", "", str(text))
    return sum(1 for ch in t if ch.isalnum())


def clip(text: str, n: int = 60) -> str:
    t = re.sub(r"\s+", " ", str(text)).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def qref(ref: dict, me: str, limit: int = 60) -> str:
    who = "你" if ref["speaker"] == me else "对方"
    return f"[{fmt_ts(ref['ts'])}] {who}：「{clip(ref['text'], limit)}」"


def fmt_gap(sec) -> str:
    if sec is None:
        return "无数据"
    sec = float(sec)
    if sec < 60:
        return f"{sec:.0f} 秒"
    if sec < 3600:
        return f"{sec / 60:.1f} 分钟"
    return f"{sec / 3600:.1f} 小时"


def fmt_pct(x) -> str:
    return "无数据" if x is None else f"{x * 100:.0f}%"


WEEKDAY_CN = "一二三四五六日天"


def parse_time_hint(text, ref: date | None = None):
    """从一句话里找时间线索，返回 (原词, {日期...}, loose)；找不到返回 None。
    loose=True 表示没给年份（如「5月5日」），只比月日，不卡年份。"""
    if not text:
        return None
    s = str(text)
    ref = ref or date.today()

    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日号]?", s)
    if m:
        try:
            return m.group(0), {date(int(m.group(1)), int(m.group(2)), int(m.group(3)))}, False
        except ValueError:
            pass

    m = re.search(r"大前天|前天|昨天|昨日|昨晚|今天|今日|今晚", s)
    if m:
        delta = {"大前天": 3, "前天": 2, "昨天": 1, "昨日": 1, "昨晚": 1,
                 "今天": 0, "今日": 0, "今晚": 0}[m.group(0)]
        return m.group(0), {ref - timedelta(days=delta)}, False

    m = re.search(r"(\d+)\s*天前", s)
    if m:
        return m.group(0), {ref - timedelta(days=int(m.group(1)))}, False

    m = re.search(r"上(?:周|星期|礼拜)([一二三四五六日天])?", s)
    if m:
        this_mon = ref - timedelta(days=ref.weekday())
        last_mon = this_mon - timedelta(days=7)
        if m.group(1):
            return m.group(0), {last_mon + timedelta(days=WEEKDAY_CN.index(m.group(1)))}, False
        return m.group(0), {last_mon + timedelta(days=i) for i in range(7)}, False

    m = re.search(r"(?:这|本)(?:周|星期|礼拜)([一二三四五六日天])?", s)
    if m:
        mon = ref - timedelta(days=ref.weekday())
        if m.group(1):
            d = mon + timedelta(days=WEEKDAY_CN.index(m.group(1)))
            if d > ref:
                d -= timedelta(days=7)
            return m.group(0), {d}, False
        return m.group(0), {mon + timedelta(days=i) for i in range(7) if mon + timedelta(days=i) <= ref}, False

    m = re.search(r"(上个月|上月)(\d{1,2})[日号]?", s)
    if m:
        last_day = date(ref.year, ref.month, 1) - timedelta(days=1)
        if m.group(2):
            day = min(int(m.group(2)), last_day.day)
            return m.group(0), {date(last_day.year, last_day.month, day)}, False
        return m.group(0), {date(last_day.year, last_day.month, d)
                            for d in range(1, last_day.day + 1)}, False

    m = re.search(r"(\d{1,2})月(\d{1,2})[日号]", s)
    if m:
        try:
            d = date(ref.year, int(m.group(1)), int(m.group(2)))
            if d > ref:
                d = date(ref.year - 1, int(m.group(1)), int(m.group(2)))
            return m.group(0), {d}, True
        except ValueError:
            pass

    m = re.search(r"(?:周|星期|礼拜)([一二三四五六日天])", s)
    if m:
        idx = WEEKDAY_CN.index(m.group(1))
        diff = (ref.weekday() - idx) % 7
        return m.group(0), {ref - timedelta(days=diff)}, False
    return None


def fmt_date_set(dates) -> str:
    ds = sorted(dates)
    if not ds:
        return ""
    if len(ds) == 1:
        return ds[0].isoformat()
    if all((ds[i + 1] - ds[i]).days == 1 for i in range(len(ds) - 1)):
        return f"{ds[0].isoformat()} ~ {ds[-1].isoformat()}"
    return "、".join(d.isoformat() for d in ds[:5]) + ("…" if len(ds) > 5 else "")


def find_time_hint(text) -> str | None:
    r = parse_time_hint(text)
    return r[0] if r else None


def ref_of(msgs: list[dict], i: int) -> dict:
    m = msgs[i]
    return {"idx": i, "ts": m.get("ts"), "speaker": m["speaker"], "text": m["text"]}


# ============================================================ 分析主体
def analyze(msgs: list[dict], me: str, other: str, claims: list[str],
            claim_source: str, me_source: str, skipped: list[str],
            all_msgs: list[dict] | None = None,
            quotes: list[str] | None = None) -> dict:
    n = len(msgs)
    dt = [parse_dt(m.get("ts")) for m in msgs]
    mine = [i for i, m in enumerate(msgs) if m["speaker"] == me]
    theirs = [i for i, m in enumerate(msgs) if m["speaker"] == other]
    m_count, o_count = len(mine), len(theirs)
    time_ok = n >= 2 and sum(1 for d in dt if d) / n >= 0.8

    # ---- 时间跨度
    dates = [d for d in dt if d]
    span_days = (max(dates).date() - min(dates).date()).days + 1 if dates else None

    # ---- 我是否已"加入恋爱"
    me_joined = any(ME_ROMANCE_RE.search(msgs[i]["text"]) for i in mine)
    heart_idx = next((i for i in mine if ME_ROMANCE_RE.search(msgs[i]["text"])), None)
    start_date = min(dates).date() if dates else None
    end_date = max(dates).date() if dates else None
    heart_date = dt[heart_idx].date() if heart_idx is not None and dt[heart_idx] else None
    heart_days = (end_date - heart_date).days + 1 if heart_date and end_date else None

    # ---- 会话发起（间隔 >2h 算新会话）
    init_me = init_other = None
    session_starts: list[tuple[int, str]] = []
    if time_ok:
        init_me = init_other = 0
        for i in range(n):
            new = i == 0
            if not new and dt[i - 1] and dt[i]:
                new = (dt[i] - dt[i - 1]).total_seconds() > 2 * 3600
            if new:
                session_starts.append((i, msgs[i]["speaker"]))
                if msgs[i]["speaker"] == me:
                    init_me += 1
                else:
                    init_other += 1

    # ---- 回复间隔：接手对方连发后的第一条自己的消息
    my_lat: list[float] = []
    their_lat: list[float] = []
    if time_ok:
        for i in range(1, n):
            if msgs[i]["speaker"] != msgs[i - 1]["speaker"]:
                if not dt[i] or not dt[i - 1]:
                    continue
                gap = (dt[i] - dt[i - 1]).total_seconds()
                if 0 <= gap <= 86400:
                    (my_lat if msgs[i]["speaker"] == me else their_lat).append(gap)

    def lat_stat(samples: list[float]):
        if not samples:
            return None
        return {
            "n": len(samples),
            "median_s": float(median(samples)),
            "under60": sum(1 for x in samples if x <= 60) / len(samples),
        }

    # ---- 连发（同一人连续 ≥2 条；断档 >6h 也算断）
    runs: list[tuple[str, list[int]]] = []
    for i in range(n):
        new = i == 0 or msgs[i]["speaker"] != msgs[i - 1]["speaker"]
        if not new and time_ok and dt[i] and dt[i - 1]:
            new = (dt[i] - dt[i - 1]).total_seconds() > 6 * 3600
        if new:
            runs.append((msgs[i]["speaker"], [i]))
        else:
            runs[-1][1].append(i)
    my_double = sum(1 for s, ids in runs if s == me and len(ids) >= 2)
    their_double = sum(1 for s, ids in runs if s == other and len(ids) >= 2)

    # ---- 配对辅助
    def next_mine(i: int, max_look: int = 6):
        for k in range(i + 1, min(n, i + 1 + max_look)):
            if msgs[k]["speaker"] == me:
                return k
        return None

    def reply_within(i: int, j: int, minutes: int) -> bool:
        if not time_ok or not dt[i] or not dt[j]:
            return True
        gap = (dt[j] - dt[i]).total_seconds()
        return 0 <= gap <= minutes * 60

    def my_run_from(j: int) -> int:
        cnt = 0
        k = j
        while k < n and msgs[k]["speaker"] == me:
            if cnt > 0 and time_ok and dt[k] and dt[k - 1]:
                if (dt[k] - dt[k - 1]).total_seconds() > 10 * 60:
                    break
            cnt += 1
            k += 1
        return cnt

    # ---- ① 礼貌当关心
    polite: list[dict] = []
    for i in theirs:
        t = msgs[i]["text"].strip()
        if len(t) > 30:
            continue
        if not (POLITE_EXACT.match(t) or POLITE_CONTAIN.search(t)):
            continue
        j = next_mine(i)
        rec = {"i": i, "reply": j, "misread": False, "kind": None}
        if j is not None and reply_within(i, j, 30):
            if STRONG_FLIRT_ME.search(msgs[j]["text"]):
                rec["misread"] = True
                rec["kind"] = "情绪升级"
            elif (not CARELIKE_RE.search(t)) and my_run_from(j) >= 2:
                rec["misread"] = True
                rec["kind"] = "连发续聊"
        polite.append(rec)
    misread_n = sum(1 for p in polite if p["misread"])

    # ---- ② 玩笑当暗示
    joke_pairs: list[dict] = []
    for i in theirs:
        t = msgs[i]["text"].strip()
        if len(t) > 60 or not JOKE_RE.search(t):
            continue
        taken = None
        for k in range(i + 1, min(n, i + 4)):
            if msgs[k]["speaker"] == me and TAKEN_RE.search(msgs[k]["text"]):
                if reply_within(i, k, 120):
                    taken = k
                    break
        if taken is not None:
            joke_pairs.append({"joke": i, "taken": taken})

    # ---- ③ 普通聊天 -> 双向奔赴（我的恋爱化表述）
    overread = [i for i in mine if OVERREAD_RE.search(msgs[i]["text"])]
    mutual = [i for i in mine if MUTUAL_RE.search(msgs[i]["text"])]
    brain = sorted(set(overread) | set(mutual))

    # ---- 对方的信号（带语境回看：强信号之后对方自己说「开玩笑的」→ 玩笑）
    def classify_their_at(i: int) -> str | None:
        text = msgs[i]["text"]
        kind = their_strong_kind(text)
        if kind != "strong":
            return kind
        # 只看对方的下一条：30 分钟内出现「开玩笑的 / 别当真」等撤回语
        for k in range(i + 1, min(n, i + 4)):
            if msgs[k]["speaker"] != other:
                continue
            if time_ok and dt[i] and dt[k]:
                gap = (dt[k] - dt[i]).total_seconds()
                if gap < 0 or gap > 30 * 60:
                    break
            nxt = msgs[k]["text"]
            if RETRACT_RE.search(nxt) and not NEG_RETRACT_RE.search(nxt):
                return "joke"
            break
        # 「哈哈哈……算了 / 而已」这种明显打趣
        if "哈哈" in text and re.search(r"算了|而已|开玩笑|别当真", text):
            return "joke"
        return "strong"

    strong: list[int] = []
    joke_strong: list[int] = []
    ambig: list[int] = []
    for i in theirs:
        kind = classify_their_at(i)
        if kind == "strong":
            strong.append(i)
        elif kind == "joke":
            joke_strong.append(i)
        elif kind == "ambiguous":
            ambig.append(i)

    weak_candidates = sorted(
        {i for i in theirs if WEAK_CARE_RE.search(msgs[i]["text"])}
        | {p["i"] for p in polite}
    )

    # ---- 温度走向：按消息条数对半分前后两段，看 TA 那一侧的投入变化
    warmth = None
    if time_ok and n >= 12:
        mid = n // 2
        lat_idx: dict[int, float] = {}
        for i in range(1, n):
            if msgs[i]["speaker"] != msgs[i - 1]["speaker"] and dt[i] and dt[i - 1]:
                gap = (dt[i] - dt[i - 1]).total_seconds()
                if 0 <= gap <= 86400:
                    lat_idx[i] = gap

        def _seg(lo: int, hi: int) -> dict:
            sm = [i for i in range(lo, hi) if msgs[i]["speaker"] == me]
            so = [i for i in range(lo, hi) if msgs[i]["speaker"] == other]
            inits = [(i, s) for i, s in session_starts if lo <= i < hi]
            ini_me = sum(1 for _, s in inits if s == me)
            ini_o = sum(1 for _, s in inits if s == other)
            lats = [lat_idx[i] for i in range(lo, hi)
                    if i in lat_idx and msgs[i]["speaker"] == other]
            dts = [dt[i] for i in range(lo, hi) if dt[i]]
            return {
                "from": min(dts).strftime("%Y-%m-%d") if dts else None,
                "to": max(dts).strftime("%Y-%m-%d") if dts else None,
                "n": hi - lo, "me": len(sm), "other": len(so),
                "other_share": round(len(so) / max(1, hi - lo), 3),
                "init_me": ini_me, "init_other": ini_o,
                "init_other_share": (round(ini_o / (ini_me + ini_o), 3)
                                     if (ini_me + ini_o) else None),
                "other_median_s": float(median(lats)) if lats else None,
                "other_avg_chars": (round(sum(len(msgs[i]["text"]) for i in so) / len(so), 1)
                                    if so else None),
                "me_avg_chars": (round(sum(len(msgs[i]["text"]) for i in sm) / len(sm), 1)
                                 if sm else None),
            }

        a, b = _seg(0, mid), _seg(mid, n)
        if min(a["me"], a["other"], b["me"], b["other"]) >= 2:
            warm = cold = 0
            reasons: list[str] = []
            if a["init_other_share"] is not None and b["init_other_share"] is not None:
                delta = round((b["init_other_share"] - a["init_other_share"]) * 100)
                pair = (f"{a['init_other_share'] * 100:.0f}%→"
                        f"{b['init_other_share'] * 100:.0f}%")
                if delta >= 15:
                    warm += 1
                    reasons.append(f"TA 主动开聊占比上升 {delta:+d} 个百分点（{pair}）")
                elif delta <= -15:
                    cold += 1
                    reasons.append(f"TA 主动开聊占比下降 {delta:+d} 个百分点（{pair}）")
            la, lb = a["other_median_s"], b["other_median_s"]
            if la is not None and lb is not None and la > 0 and abs(lb - la) >= 60:
                ratio = lb / la
                if ratio <= 0.67:
                    warm += 1
                    reasons.append(f"TA 回复变快：中位数 {fmt_gap(la)}→{fmt_gap(lb)}")
                elif ratio >= 1.5:
                    cold += 1
                    reasons.append(f"TA 回复变慢：中位数 {fmt_gap(la)}→{fmt_gap(lb)}")
            ca, cb = a["other_avg_chars"], b["other_avg_chars"]
            if ca and cb and ca >= 2:
                if cb >= ca * 1.2:
                    warm += 1
                    reasons.append(f"TA 每条字数变多：{ca}→{cb} 字")
                elif cb <= ca * 0.8:
                    cold += 1
                    reasons.append(f"TA 每条字数变少：{ca}→{cb} 字")
            da = (b["other_share"] - a["other_share"]) * 100
            if da >= 10:
                warm += 1
                reasons.append(f"TA 的消息占比上升 {da:+.0f} 个百分点")
            elif da <= -10:
                cold += 1
                reasons.append(f"TA 的消息占比下降 {da:+.0f} 个百分点")
            if warm == 0 and cold == 0:
                verdict = "基本平稳"
            elif warm > cold:
                verdict = "升温"
            elif cold > warm:
                verdict = "降温"
            else:
                verdict = "冷热参半"
            warmth = {
                "verdict": verdict, "warm": warm, "cold": cold,
                "reasons": reasons, "first": a, "second": b,
            }

    # ---- 回复敷衍度：接手对方连发后的第一条消息
    turns = {"me": 0, "other": 0}
    short = {"me": 0, "other": 0}
    long_short = {"me": 0, "other": 0}
    effort_samples: list[dict] = []
    effort_sample_keys: set[tuple[int, int]] = set()

    def _add_effort_sample(kind: str, ids_a: list[int], ids_b: list[int]) -> None:
        key = (ids_a[-1], ids_b[0])
        if key in effort_sample_keys or len(effort_samples) >= 4:
            return
        effort_sample_keys.add(key)
        effort_samples.append({"from": ref_of(msgs, ids_a[-1]), "to": ref_of(msgs, ids_b[0]), "kind": kind})

    for k in range(len(runs) - 1):
        sp_a, ids_a = runs[k]
        sp_b, ids_b = runs[k + 1]
        if sp_a == sp_b:
            continue
        if time_ok:
            d_a, d_b = dt[ids_a[-1]], dt[ids_b[0]]
            if not d_a or not d_b:
                continue
            if (d_b - d_a).total_seconds() > 2 * 3600:
                continue  # 隔了 2 小时以上算新会话，不算回应
        who = "me" if sp_b == me else "other"
        turns[who] += 1
        first_txt = msgs[ids_b[0]]["text"]
        first_eff = eff_len(first_txt)
        if ("?" not in first_txt and "？" not in first_txt
                and 0 < first_eff <= 2):
            short[who] += 1
            if who == "other":
                _add_effort_sample("short", ids_a, ids_b)
        a_eff = sum(eff_len(msgs[i]["text"]) for i in ids_a)
        b_eff = sum(eff_len(msgs[i]["text"]) for i in ids_b)
        b_has_q = any(("?" in msgs[i]["text"] or "？" in msgs[i]["text"]) for i in ids_b)
        if a_eff >= 15 and 0 < b_eff <= 5 and not b_has_q:
            long_short[who] += 1
            if who == "other":
                _add_effort_sample("long_short", ids_a, ids_b)
    effort = {
        "turns": turns,
        "short": short,
        "short_rate": {
            w: (round(short[w] / turns[w], 3) if turns[w] else None)
            for w in ("me", "other")
        },
        "long_short": long_short,
        "samples": effort_samples,
    }

    # ---- 主张核验（幻觉检测）
    claim_results: list[dict] = []
    for claim in claims:
        claim = claim.strip()
        res = {"claim": claim, "verdict": "无法核实", "weight": None,
               "note": "", "hits": [], "negated": claim_negated(claim)}
        if CLAIM_SELF_RE.search(claim):
            res["note"] = ("这说的是你自己的感受，不需要用 TA 的话来证明，"
                           "记录也核验不了。想核验的是 TA 那边，换成「TA 喜欢我」这类说法。")
        elif CLAIM_EXCLUSIVE_RE.search(claim):
            res["note"] = ("「只对我」这类排他主张，一对一的聊天记录证明不了——"
                           "记录里没有 TA 对别人怎么样的信息。能核验的是 TA 对你说了什么。")
        elif CLAIM_INIT_RE.search(claim):
            if init_me is None or init_other is None:
                res["note"] = "记录里没有可用的时间戳，无法统计谁主动开新会话。"
            elif init_other > init_me:
                res.update(verdict="成立", weight=0.0,
                           note=f"按间隔 2 小时以上算新会话：TA 主动开 {init_other} 次，"
                                f"你 {init_me} 次，确实是 TA 更主动。但主动找你聊天 ≠ 喜欢。")
            elif init_other > 0:
                res.update(verdict="部分成立", weight=0.5,
                           note=f"TA 主动开新会话 {init_other} 次，你 {init_me} 次——"
                                "TA 会主动，但不比你多。")
            else:
                res.update(verdict="幻觉（与记录不符）", weight=1.0,
                           note=f"记录里 TA 一次都没主动开过新会话（你 {init_me} 次），"
                                "每次都是你先开口。")
        elif CLAIM_DAILY_RE.search(claim):
            their_days = {dt[i].date() for i in theirs if dt[i]}
            all_days = {d.date() for d in dt if d}
            if not time_ok or not all_days:
                res["note"] = "记录里没有可用的时间戳，无法统计聊天天数。"
            else:
                span = (max(all_days) - min(all_days)).days + 1
                ratio = len(their_days) / span if span else 0.0
                if ratio >= 0.8:
                    res.update(verdict="成立", weight=0.0,
                               note=f"记录跨 {span} 天，TA 在其中 {len(their_days)} 天发过消息，"
                                    "确实接近每天都聊。但天天聊 ≠ 喜欢。")
                elif ratio >= 0.4:
                    res.update(verdict="部分成立", weight=0.5,
                               note=f"记录跨 {span} 天，TA 只在其中 {len(their_days)} 天发过消息，"
                                    "谈不上每天。")
                else:
                    res.update(verdict="幻觉（与记录不符）", weight=1.0,
                               note=f"记录跨 {span} 天，TA 只在其中 {len(their_days)} 天发过消息，"
                                    "离「每天都找我」差得远。")
        elif CLAIM_EFFORT_RE.search(claim):
            turns_o = effort["turns"]["other"]
            rate = effort["short_rate"]["other"] or 0.0
            ls = effort["long_short"]["other"]
            if turns_o < 5:
                res["note"] = (f"TA 的回应轮次只有 {turns_o} 次，样本太小，"
                               "「敷衍」这类主张核验不了。")
            else:
                detail = (f"TA 回应 {turns_o} 轮，短回（≤2 字）占 {rate * 100:.0f}%"
                          f"（{effort['short']['other']} 次），"
                          f"你发长段后 TA 短回 {ls} 次；"
                          f"对比你自己的短回占比 {(effort['short_rate']['me'] or 0.0) * 100:.0f}%。")
                if rate >= 0.4 or ls >= 3:
                    res.update(verdict="成立", weight=0.0, note=detail)
                elif rate >= 0.2 or ls >= 1:
                    res.update(verdict="部分成立", weight=0.5,
                               note=detail + "有敷衍的成分，但不是常态。")
                else:
                    res.update(verdict="幻觉（与记录不符）", weight=1.0,
                               note=detail + "这个短回比例谈不上敷衍。")
        elif CLAIM_TREND_RE.search(claim):
            if not warmth:
                res["note"] = ("记录太少或没有时间戳，算不出温度走向，"
                               "「变冷淡」这类趋势主张核验不了。")
            else:
                detail = (f"温度走向判为「{warmth['verdict']}」"
                          + ("；" + "；".join(warmth["reasons"]) if warmth["reasons"] else
                             "，前后两段 TA 的投入没有明显变化") + "。")
                if warmth["verdict"] == "降温":
                    res.update(verdict="成立", weight=0.0,
                               note=detail + "数据支持你的感觉。")
                elif warmth["verdict"] == "升温":
                    res.update(verdict="幻觉（与记录不符）", weight=1.0,
                               note=detail + "和你说的正好相反，TA 后半段投入更多。")
                else:
                    res.update(verdict="部分成立", weight=0.5,
                               note=detail + "没有单边变冷的证据，冷热信号互相抵消或基本平稳。")
        elif CLAIM_BACKUP_RE.search(claim):
            res["note"] = ("「备胎」说的是 TA 和其他人的关系，一对一的聊天记录里没有这部分信息，"
                           "核验不了。能核验的是 TA 对你有多投入——看主动次数、回复速度和明确信号。")
        elif CLAIM_HOTCOLD_RE.search(claim):
            if time_ok and their_lat:
                med = float(median(their_lat))
                longest = max(their_lat) / 3600
                res["note"] = (f"「忽冷忽热」是感受，记录判不了冷热。数据摆这里：TA 回复间隔"
                               f"中位数 {med / 60:.0f} 分钟，最长一次隔了 {longest:.1f} 小时，"
                               f"主动开新会话 {init_other or 0} 次（你 {init_me or 0} 次）。")
            else:
                res["note"] = "「忽冷忽热」是感受，记录判不了冷热；且记录缺少时间戳，连回复间隔都算不了。"
        elif CLAIM_AMBIG_RE.search(claim):
            if strong:
                res.update(verdict="成立", weight=0.0,
                           note=f"记录里有 {len(strong)} 条明确好感信号——这已经不只是暧昧了，"
                                "建议直接确认关系。")
            elif joke_strong or ambig:
                res.update(verdict="部分成立", weight=0.5,
                           note=f"有 {len(joke_strong)} 条玩笑式、{len(ambig)} 条朋友式信号，"
                                "氛围确实沾点暧昧，但没有一条是明确表态，暧昧也可能只是你的读法。")
            else:
                res.update(verdict="幻觉（与记录不符）", weight=1.0,
                           note="记录里找不到暧昧信号：没有明确好感，也没有玩笑式试探，"
                                "就是普通聊天。")
        elif CLAIM_SLOW_RE.search(claim):
            if not time_ok or not their_lat:
                res["note"] = "记录里没有可用的时间戳，无法计算回复速度和未回复比例。"
            else:
                med = float(median(their_lat))
                # 会话（间隔 >2 小时切分）里以你收尾的比例 ≈ 你说完没人接的频率
                sessions = ends_with_me = 0
                for i in range(n):
                    if not dt[i]:
                        continue
                    nxt = dt[i + 1] if i + 1 < n else None
                    if nxt is None or (nxt - dt[i]).total_seconds() > 2 * 3600:
                        sessions += 1
                        if msgs[i]["speaker"] == me:
                            ends_with_me += 1
                unans = ends_with_me / sessions if sessions else 0.0
                detail = (f"TA 回复间隔中位数 {med / 60:.0f} 分钟；"
                          f"{sessions} 段会话里 {ends_with_me} 段以你收尾（{unans:.0%}）。"
                          "记录看不到「已读」，只能看回没回。")
                if med >= 1800 or (unans >= 0.75 and sessions >= 4):
                    res.update(verdict="成立", weight=0.0, note=detail + "确实回得慢/经常不接话。")
                elif med >= 300 or (unans >= 0.6 and sessions >= 5):
                    res.update(verdict="部分成立", weight=0.5, note=detail + "不算秒回，但也谈不上爱答不理。")
                else:
                    res.update(verdict="幻觉（与记录不符）", weight=1.0,
                               note=detail + "TA 回得并不慢，这个印象和记录对不上。")
        elif CLAIM_QUICK_RE.search(claim):
            if not time_ok or not their_lat:
                res["note"] = "记录里没有可用的时间戳，无法计算回复速度。"
            else:
                med = float(median(their_lat))
                if med <= 60:
                    res.update(verdict="成立", weight=0.0,
                               note=f"对方回复间隔中位数 {med:.0f} 秒，确实回得快。"
                                    "但回复快只说明回复快，不等于喜欢。")
                elif med <= 300:
                    res.update(verdict="部分成立", weight=0.5,
                               note=f"对方回复间隔中位数约 {med / 60:.1f} 分钟，谈不上秒回。")
                else:
                    res.update(verdict="幻觉（与记录不符）", weight=1.0,
                               note=f"对方回复间隔中位数约 {med / 60:.1f} 分钟，并不快。")
        else:
            feeling = bool(CLAIM_FEELING_RE.search(claim))
            terms: list[str] = []
            if feeling:
                # 「TA 喜欢我」这类主张：找对你有明确情感指向的句子
                terms += [
                    r"(?:喜欢|爱)(?:着|过)?你(?![们的人家做穿说写唱画弹跳])",
                    r"想你了|好想你|很想你|我也想你|我想你(?![帮应知说问请来去看听做])",
                    r"想见你",
                    r"吃醋",
                    r"(?:做|当)我(?:的)?(?:女|男)?朋友",
                    r"(?:我们|咱俩|咱们?)(?:在一起|谈恋爱|交往)",
                    r"对你有(?:意思|好感)",
                ]
            if re.search(r"喜欢|爱|心动|暗恋|好感|有意思|没意思|没感觉|表白", claim):
                terms += [r"(?:喜欢|爱)(?:着|过)?你(?![们的人家做穿说写唱画弹跳])", r"对你有(?:意思|好感)"]
            if re.search(r"想我|想念|想你|想见", claim):
                terms += [r"想你", r"想见你"]
            if "吃醋" in claim:
                terms += [r"吃醋"]
            if re.search(r"在一起|恋爱|交往|情侣|男女朋友|男朋友|女朋友|对象|表白", claim):
                terms += [r"在一起", r"谈恋爱", r"交往",
                          r"做我(?:的)?(?:女|男)?朋友", r"当我(?:的)?(?:女|男)?朋友",
                          r"喜欢", r"爱"]
            if re.search(r"关心|在意|在乎|照顾|体贴", claim):
                terms += [r"关心", r"在意", r"在乎", r"照顾", r"体贴",
                          r"早点休息", r"多喝热水", r"注意安全", r"别熬夜",
                          r"记得吃饭", r"辛苦了"]
            if CLAIM_WEAK_RE.search(claim):
                terms += [r"约", r"见面", r"见一面", r"请你吃", r"我请你", r"我请客",
                          r"一起出去", r"一起吃", r"出来玩", r"出来吃", r"出来见"]
            terms = list(dict.fromkeys(terms))
            if not terms:
                res["note"] = "主张里没有可检索的关键词；换一种说法试试（如『TA 说过喜欢我』『TA 秒回我』）。"
                claim_results.append(res)
                continue

            hit_idx = [i for i in theirs
                       if any(re.search(term, msgs[i]["text"]) for term in terms)]
            res["hits"] = [ref_of(msgs, i) for i in hit_idx[:5]]
            kinds = {}
            for i in hit_idx:
                kinds[i] = classify_their_at(i)
            has_strong = any(k == "strong" for k in kinds.values())
            has_joke = any(k == "joke" for k in kinds.values())
            has_ambig = any(k == "ambiguous" for k in kinds.values())
            hint = parse_time_hint(claim)
            dated_n = 0
            in_range = False
            strong_in_range = False
            if hint and hit_idx:
                md = {(x.month, x.day) for x in hint[1]} if hint[2] else None
                for i in hit_idx:
                    if dt[i] is None:
                        continue
                    dated_n += 1
                    ok = ((dt[i].month, dt[i].day) in md) if hint[2] else (dt[i].date() in hint[1])
                    if ok:
                        in_range = True
                        if kinds.get(i) == "strong":
                            strong_in_range = True
                res["when"] = hint[0]
                res["expected_text"] = (
                    "、".join(f"{x.month}月{x.day}日" for x in sorted(hint[1]))
                    if hint[2] else fmt_date_set(hint[1])
                )

            if feeling:
                if has_strong:
                    if hint and dated_n and not strong_in_range:
                        res.update(verdict="幻觉（时间对不上）", weight=0.75,
                                   note=f"字面上有明确信号，但不在你说的时段（{res.get('expected_text', '')}）；"
                                        "请核对时间。")
                    elif hint:
                        note = ("字面上找到了明确的情感信号，时间也对得上；请结合上下文确认对方是否认真。"
                                if dated_n and strong_in_range else
                                "字面上找到了明确的情感信号；记录缺少时间戳，时间无法核对。")
                        res.update(verdict="成立", weight=0.0, note=note)
                    else:
                        res.update(verdict="成立", weight=0.0,
                                   note="字面上找到了明确的情感信号；请结合上下文确认对方是否认真，"
                                        "以及这句是不是在回应你。")
                elif hit_idx:
                    if has_joke and not has_ambig:
                        res.update(verdict="幻觉（玩笑当表白）", weight=0.75,
                                   note="找到的句子都带着玩笑标记（如『开玩笑』『逗你』），很难当证据。")
                    elif has_ambig:
                        res.update(verdict="幻觉（过度解读）", weight=0.5,
                                   note="有相关句子，但更像是普通相处/朋友关心，推不出「喜欢」。")
                    else:
                        res.update(verdict="幻觉（过度解读）", weight=0.5,
                                   note="有沾边的句子，但没有一句明确表达喜欢；大概率是你读多了。")
                else:
                    res.update(verdict="幻觉（查无此条）", weight=1.0,
                               note="记录里找不到任何相关原话。找不到证据不等于 TA 一定不喜欢——"
                                    "只说明这个结论在聊天记录里没有支撑。")
            else:
                if hit_idx:
                    if hint and dated_n and not in_range:
                        res.update(verdict="幻觉（时间对不上）", weight=0.75,
                                   note=f"相关句子存在，但不在你说的时段（{res.get('expected_text', '')}）；"
                                        "请核对时间。")
                    else:
                        note = "相关句子存在。但记住：关心 / 见面 / 请你吃东西 ≠ 喜欢。"
                        if hint and in_range:
                            note = "相关句子存在，时间也对得上。但记住：关心 / 见面 / 请你吃东西 ≠ 喜欢。"
                        res.update(verdict="成立", weight=0.0, note=note)
                else:
                    res.update(verdict="幻觉（查无此条）", weight=1.0,
                               note="记录里找不到相关原话。")
        if res["negated"]:
            # 否定主张反着判；判错方向是「低估好感」，不是自作多情，权重一律 0
            if res["verdict"] == "成立":
                res.update(verdict="幻觉（与记录不符）", weight=0.0,
                           note="这是否定主张，但记录里恰恰有相反的证据。"
                                f"原核验：{res['note']} 指数不因此升高。")
            elif res["verdict"].startswith("幻觉"):
                res.update(verdict="成立", weight=0.0,
                           note="记录里确实找不到能推翻你这个否定主张的证据，"
                                f"你的判断和记录一致。原核验：{res['note']}")
            elif res["verdict"] == "部分成立":
                res.update(weight=0.0,
                           note=f"{res['note']} 这是否定主张，指数不因此升高。")
        claim_results.append(res)

    weights_pool = [c["weight"] for c in claim_results if c["weight"] is not None]
    S4 = (sum(weights_pool) / len(weights_pool)) if weights_pool else None

    # ---- 指数分量
    total = m_count + o_count
    asym = (m_count - o_count) / total if total else 0.0
    pos_asym = clamp(asym)
    if time_ok and init_me is not None and (init_me + init_other) > 0:
        init_asym = clamp((init_me - init_other) / (init_me + init_other))
        S1 = 0.6 * pos_asym + 0.4 * init_asym
    else:
        S1 = pos_asym
    brain_density = len(brain) / max(1, m_count) * 100
    S2 = clamp(brain_density / 5.0)
    S3 = clamp(misread_n / len(polite)) if polite else None

    values = {"s1": S1, "s2": S2, "s3": S3, "s4": S4}
    if S4 is not None:
        weights = {"s1": 0.30, "s2": 0.20, "s3": 0.25, "s4": 0.25}
    else:
        weights = {"s1": 0.40, "s2": 0.30, "s3": 0.30}
    avail = [k for k in weights if values[k] is not None]
    tw = sum(weights[k] for k in avail)
    score = 100 * sum(weights[k] / tw * values[k] for k in avail) if tw else 0.0
    reciprocal_factor = 0.35 if strong else 1.0
    score *= reciprocal_factor
    capped = False
    if not me_joined:
        capped = True
        score = min(score, 15.0)
    score = round(score, 2)

    # ---- 关系状态
    if strong:
        them_status = "已加入（检测到明确信号，需你确认）"
        them_view = "有明确表示"
    elif joke_strong:
        them_status = "尚未加入（只有玩笑式表达，未采信）"
        them_view = "普通朋友"
    else:
        them_status = "尚未加入"
        them_view = "普通朋友"
    you_view = "暧昧期" if me_joined else "普通朋友（未入场）"
    participants = int(me_joined) + (1 if strong else 0)

    # ---- 一句话总结
    if strong:
        one_liner = ("先等等——记录里有对方明确的表态，这可能不是自作多情；"
                     "别让 AI 替你判案，去亲口确认。")
    elif not me_joined:
        one_liner = "记录里没有找到你的心动信号——这题可能不是你。"
    elif score >= 80:
        one_liner = "单人恋爱进度 100%：TA 负责存在，你负责恋爱。"
    elif score >= 60:
        one_liner = "你负责心动，TA 负责客气，配合得相当默契。"
    elif score >= 40:
        one_liner = "有点意思，但主要意思是你自己想出来的。"
    elif score >= 20:
        one_liner = "友情以上，恋爱未满——主要是你这边满。"
    else:
        one_liner = "目前还很正常，先别急着幸福。"

    # ---- 证据引用
    def ref(i):
        return ref_of(msgs, i)

    def pair_refs(rec):
        return {"from": ref(rec["from"]), "to": ref(rec["to"]), "kind": rec["kind"]}

    polite_misread = [
        {"from": ref(p["i"]), "to": ref(p["reply"]), "kind": p["kind"]}
        for p in polite if p["misread"] and p["reply"] is not None
    ]
    joke_refs = [
        {"from": ref(p["joke"]), "to": ref(p["taken"])} for p in joke_pairs
    ]

    stats = {
        "init": {"me": init_me, "other": init_other},
        "latency": {"me": lat_stat(my_lat), "other": lat_stat(their_lat)},
        "avg_chars": {
            "me": round(sum(len(msgs[i]["text"]) for i in mine) / max(1, m_count), 1),
            "other": round(sum(len(msgs[i]["text"]) for i in theirs) / max(1, o_count), 1),
        },
        "double": {"me": my_double, "other": their_double},
    }

    range_text = None
    if dates:
        range_text = f"{fmt_ts(min(dates).isoformat(sep=' '))} ~ {fmt_ts(max(dates).isoformat(sep=' '))}"

    counts = {
        "polite": len(polite),
        "misread": misread_n,
        "joke_taken": len(joke_pairs),
        "mutual": len(mutual),
        "overread": len(overread),
        "brain": len(brain),
        "weak_candidates": len(weak_candidates),
        "brain_density_per100": round(brain_density, 2),
    }

    # ---- 引文核对：用户以为 TA 说过的原话，是否真的在记录里、是否出自 TA
    def _norm_quote(s: str) -> str:
        return re.sub(r"[\W_]+", "", str(s)).lower()

    quote_checks = []
    source_msgs = all_msgs if all_msgs is not None else msgs
    for raw_q in (quotes or []):
        if isinstance(raw_q, dict):
            q = str(raw_q.get("text", "")).strip()
            when = raw_q.get("when")
            wanted = raw_q.get("speaker", "other")
        else:
            q = str(raw_q).strip()
            when = None
            wanted = "other"
        if wanted not in ("me", "other"):
            wanted = "other"
        if not q:
            continue
        nq = _norm_quote(q)
        hint = parse_time_hint(when) if when else None
        rec: dict = {"quote": q, "verdict": "", "hits": [], "speaker": wanted}
        if when:
            rec["when"] = str(when)
            if hint:
                if hint[2]:
                    rec["expected_text"] = "、".join(
                        f"{d.month}月{d.day}日" for d in sorted(hint[1])
                    )
                else:
                    rec["expected_text"] = fmt_date_set(hint[1])
                rec["expected_dates"] = sorted(d.isoformat() for d in hint[1])
        if len(nq) < 2:
            rec["verdict"] = "无法核对（太短）"
            quote_checks.append(rec)
            continue
        hits_other, hits_me, hits_other_people = [], [], []
        for m in source_msgs:
            nm = _norm_quote(m.get("text", ""))
            if not nm or nq not in nm:
                continue
            ref_item = {"ts": m.get("ts"), "speaker": m["speaker"], "text": m["text"]}
            if m["speaker"] == other:
                hits_other.append(ref_item)
            elif m["speaker"] == me:
                hits_me.append(ref_item)
            else:
                hits_other_people.append(ref_item)
        rec["counts"] = {"me": len(hits_me), "other": len(hits_other),
                         "others": len(hits_other_people)}
        primary = hits_me if wanted == "me" else hits_other
        fallback = hits_other if wanted == "me" else hits_me
        base = "在你说过的消息中找到" if wanted == "me" else "在对方消息中找到"
        if primary:
            rec["hits"] = primary[:5]
            rec["count"] = len(primary)
            if hint:
                dated = 0
                in_range = False
                for h in primary:
                    hd = parse_dt(h.get("ts"))
                    if hd is not None:
                        dated += 1
                        if hint[2]:
                            hit_ok = (hd.month, hd.day) in {(d.month, d.day) for d in hint[1]}
                        else:
                            hit_ok = hd.date() in hint[1]
                        if hit_ok:
                            in_range = True
                if dated == 0:
                    rec["verdict"] = base + "（时间无法核对）"
                elif in_range:
                    rec["verdict"] = base + "（时间对得上）"
                else:
                    rec["verdict"] = "时间对不上（原话不在你说的时段）"
            else:
                rec["verdict"] = base
        elif fallback:
            rec["verdict"] = "只有 TA 说过" if wanted == "me" else "只有你说过"
            rec["hits"] = fallback[:5]
            rec["count"] = len(fallback)
        elif hits_other_people:
            names = sorted({h["speaker"] for h in hits_other_people})
            rec["verdict"] = "出自别人（" + "、".join(names) + "）"
            rec["hits"] = hits_other_people[:5]
            rec["count"] = len(hits_other_people)
        else:
            rec["verdict"] = "查无此句（幻觉）"
        quote_checks.append(rec)

    # ---- 时间锚点
    def _dstr(d):
        return d.isoformat() if d else None

    last_other_init = max((i for i, s in session_starts if s == other), default=None)
    last_me_init = max((i for i, s in session_starts if s == me), default=None)
    last_other_dt = dt[last_other_init] if last_other_init is not None else None
    last_me_dt = dt[last_me_init] if last_me_init is not None else None
    anchors = {
        "first_date": _dstr(start_date),
        "heart_date": _dstr(heart_date),
        "heart_days": heart_days,
        "last_other_init": _dstr(last_other_dt.date()) if last_other_dt else None,
        "days_since_other_init": (end_date - last_other_dt.date()).days if last_other_dt and end_date else None,
        "last_me_init": _dstr(last_me_dt.date()) if last_me_dt else None,
        "days_since_me_init": (end_date - last_me_dt.date()).days if last_me_dt and end_date else None,
    }

    # ---- 按月趋势
    trend: list[dict] = []
    peak_month = None
    if time_ok:
        months: dict[str, dict] = {}
        for i, m in enumerate(msgs):
            if dt[i] is None:
                continue
            key = dt[i].strftime("%Y-%m")
            rec = months.setdefault(key, {
                "month": key, "total": 0, "me": 0, "other": 0, "brain": 0,
                "init_me": 0, "init_other": 0, "polite": 0, "misread": 0,
            })
            rec["total"] += 1
            rec["me" if m["speaker"] == me else "other"] += 1
        for i in brain:
            if dt[i] is not None:
                months[dt[i].strftime("%Y-%m")]["brain"] += 1
        for i, s in session_starts:
            if dt[i] is not None:
                rec = months[dt[i].strftime("%Y-%m")]
                rec["init_me" if s == me else "init_other"] += 1
        for p in polite:
            if dt[p["i"]] is not None:
                rec = months[dt[p["i"]].strftime("%Y-%m")]
                rec["polite"] += 1
                if p["misread"]:
                    rec["misread"] += 1
        trend = [months[k] for k in sorted(months)]
        for t in trend:
            t["brain_per100"] = round(t["brain"] / max(1, t["me"]) * 100, 1)
        with_brain = [t for t in trend if t["brain"] > 0]
        if with_brain:
            peak_month = max(with_brain, key=lambda t: t["brain_per100"])

    # ---- 冷场 / 破冰（相邻消息间隔 ≥ 1 天）
    silences: dict = {"count": 0, "breaker_me": 0, "breaker_other": 0,
                      "longest": None, "sample": []}
    if time_ok:
        gaps = []
        for i in range(1, n):
            if not dt[i] or not dt[i - 1]:
                continue
            sec = (dt[i] - dt[i - 1]).total_seconds()
            if sec >= 86400:
                gaps.append({
                    "days": round(sec / 86400, 1),
                    "from_ts": fmt_ts(msgs[i - 1].get("ts")),
                    "to_ts": fmt_ts(msgs[i].get("ts")),
                    "breaker": "me" if msgs[i]["speaker"] == me else "other",
                })
        if gaps:
            silences = {
                "count": len(gaps),
                "breaker_me": sum(1 for g in gaps if g["breaker"] == "me"),
                "breaker_other": sum(1 for g in gaps if g["breaker"] == "other"),
                "longest": max(gaps, key=lambda g: g["days"]),
                "sample": sorted(gaps, key=lambda g: -g["days"])[:5],
            }

    # ---- 相处细节：连续聊天、每天先说、深夜、笑与表情、首尾
    streak = {"chat_days": 0, "longest": 0, "current": 0}
    daily_openers = {"me": 0, "other": 0}
    rhythm = {"late_me": 0, "late_other": 0, "peak_hour": None, "peak_weekday": None}
    tone = {"laugh_me": 0, "laugh_other": 0, "emoji_me": 0, "emoji_other": 0}
    bookends = {"first": None, "last": None}
    if msgs:
        bookends["first"] = "me" if msgs[0]["speaker"] == me else "other"
        bookends["last"] = "me" if msgs[-1]["speaker"] == me else "other"
    if time_ok:
        day_list = sorted({d.date() for d in dt if d})
        streak["chat_days"] = len(day_list)
        longest = cur = 1 if day_list else 0
        for a, b in zip(day_list, day_list[1:]):
            if (b - a).days == 1:
                cur += 1
                longest = max(longest, cur)
            else:
                cur = 1
        streak["longest"] = longest if day_list else 0
        streak["current"] = cur if day_list else 0
        seen_days = set()
        hours_count: dict[int, int] = {}
        weekdays_count: dict[int, int] = {}
        for i in range(n):
            if dt[i] is None:
                continue
            day = dt[i].date()
            if day not in seen_days:
                seen_days.add(day)
                daily_openers["me" if msgs[i]["speaker"] == me else "other"] += 1
            hour = dt[i].hour
            hours_count[hour] = hours_count.get(hour, 0) + 1
            wd = dt[i].weekday()
            weekdays_count[wd] = weekdays_count.get(wd, 0) + 1
            if hour >= 23 or hour < 5:
                rhythm["late_me" if msgs[i]["speaker"] == me else "late_other"] += 1
        if hours_count:
            rhythm["peak_hour"] = max(hours_count, key=hours_count.get)
        if weekdays_count:
            rhythm["peak_weekday"] = max(weekdays_count, key=weekdays_count.get)
    laugh_re = re.compile(r"哈哈|hhh|嘿嘿|笑死", re.IGNORECASE)
    emoji_re = re.compile(r"\[[^\[\]\s]{1,8}\]|[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    for i in mine:
        tx = msgs[i]["text"]
        if laugh_re.search(tx):
            tone["laugh_me"] += 1
        if emoji_re.search(tx):
            tone["emoji_me"] += 1
    for i in theirs:
        tx = msgs[i]["text"]
        if laugh_re.search(tx):
            tone["laugh_other"] += 1
        if emoji_re.search(tx):
            tone["emoji_other"] += 1

    # ---- 置信度
    if n < 50 or m_count < 15 or o_count < 15 or (span_days is not None and span_days < 3):
        confidence = {
            "level": "low", "label": "低（样本偏小）",
            "note": f"样本 {n} 条 / {span_days if span_days else '?'} 天，指数和结论仅供参考，"
                    "别急着给自己或 TA 下定义。",
        }
    elif n < 200 or span_days is None or span_days < 7:
        confidence = {
            "level": "medium", "label": "中",
            "note": f"样本 {n} 条 / {span_days if span_days else '?'} 天，可以看个大概。",
        }
    else:
        confidence = {
            "level": "high", "label": "高",
            "note": f"样本 {n} 条 / {span_days if span_days else '?'} 天。",
        }

    # ---- 反方证据（TA 也可能在意你的量化迹象）
    q_me = sum(1 for i in mine if QUESTION_RE.search(msgs[i]["text"].strip()))
    q_other = sum(1 for i in theirs if QUESTION_RE.search(msgs[i]["text"].strip()))
    my_stat, their_stat = lat_stat(my_lat), lat_stat(their_lat)
    items: list[str] = []
    if time_ok and init_other is not None and init_me is not None:
        if init_other >= init_me and init_other >= 2:
            items.append(f"TA 主动开新会话 {init_other} 次，你 {init_me} 次")
        elif init_other > 0:
            items.append(f"TA 主动开过 {init_other} 次新会话（你 {init_me} 次）——不算多，但不是零")
    if my_stat and their_stat:
        if their_stat["median_s"] <= my_stat["median_s"] or their_stat["under60"] >= my_stat["under60"]:
            items.append(
                f"TA 回复间隔中位数 {fmt_gap(their_stat['median_s'])}（你 {fmt_gap(my_stat['median_s'])}），"
                f"TA 秒回率 {fmt_pct(their_stat['under60'])}（你 {fmt_pct(my_stat['under60'])}）"
            )
    if their_double >= 2:
        items.append(f"TA 连发（连续 ≥2 条）{their_double} 次")
    if o_count and q_other:
        o_rate = q_other / o_count
        m_rate = q_me / max(1, m_count)
        if o_rate >= 0.1 or q_other >= q_me:
            items.append(
                f"TA 发问 {q_other} 次（占 TA 消息 {o_rate * 100:.0f}%），"
                f"你发问 {q_me} 次（{m_rate * 100:.0f}%）"
            )
    if weak_candidates:
        items.append(f"TA 说过 {len(weak_candidates)} 次关心/客套话（早点休息、注意安全、哈哈…）——朋友也会说")
    if stats["avg_chars"]["other"] > stats["avg_chars"]["me"]:
        items.append(f"TA 平均每条 {stats['avg_chars']['other']:.1f} 字，你 {stats['avg_chars']['me']:.1f} 字")
    if strong:
        items.append(f"TA 有 {len(strong)} 条明确情感表达（需确认是否认真）")
    if silences.get("count") and silences["breaker_other"] >= silences["breaker_me"] and silences["breaker_other"] > 0:
        items.append(f"冷场（间隔 ≥1 天）后 TA 先开口 {silences['breaker_other']} 次，"
                     f"你 {silences['breaker_me']} 次")
    counter_evidence = {
        "items": items or ["从主动发起、回复速度、发问、字数这几项看，TA 那一侧没有明显偏向你的量化信号（不代表不喜欢）。"],
        "note": "这些不能证明喜欢，只是把数据的另一面也摆出来：别急着只往坏处想。",
    }

    # ---- 关系状态（时间锚点版）
    days_your = heart_days if me_joined and heart_days is not None else span_days
    days_them = span_days
    waiting_days = heart_days if me_joined else None

    data = {
        "meta": {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "run_id": uuid.uuid4().hex[:10],
            "n": n,
            "me": me,
            "other": other,
            "me_source": me_source,
            "skipped_speakers": skipped,
            "claim_source": claim_source,
            "time_ok": time_ok,
            "range": range_text,
        },
        "days": span_days,
        "messages": {"me": m_count, "other": o_count, "total": total},
        "index": {
            "value": score,
            "components": {
                "one_sided": round(S1, 4),
                "brain_density": round(S2, 4),
                "polite_misread_rate": round(S3, 4) if S3 is not None else None,
                "claim_hallucination_rate": round(S4, 4) if S4 is not None else None,
            },
            "weights": weights,
            "reciprocal_factor": reciprocal_factor,
            "capped_not_joined": capped,
        },
        "relationship": {
            "participants": participants,
            "me_joined": me_joined,
            "them_joined": bool(strong),
            "me_status": "已加入恋爱" if me_joined else "尚未加入恋爱",
            "them_status": them_status,
            "you_view": you_view,
            "them_view": them_view,
            "days_known": span_days,
            "days_your": days_your,
            "days_them": days_them,
            "waiting_days": waiting_days,
        },
        "confidence": confidence,
        "anchors": anchors,
        "trend": trend,
        "peak_month": peak_month,
        "silences": silences,
        "streak": streak,
        "daily_openers": daily_openers,
        "rhythm": rhythm,
        "tone": tone,
        "bookends": bookends,
        "effort": effort,
        "warmth": warmth,
        "quote_checks": quote_checks,
        "counter_evidence": counter_evidence,
        "counts": counts,
        "claims": claim_results,
        "their_signals": {
            "strong": [ref(i) for i in strong],
            "joke": [ref(i) for i in joke_strong],
            "ambiguous": [ref(i) for i in ambig],
            "uncertain": [],
            "weak_sample": [ref(i) for i in weak_candidates[:8]],
            "weak_count": len(weak_candidates),
        },
        "polite_misread": polite_misread,
        "joke_taken": joke_refs,
        "mutual": [ref(i) for i in mutual],
        "overread": [ref(i) for i in overread],
        "stats": stats,
        "one_liner": one_liner,
        "comparison": None,
        "history": None,
        "review": {"applied": False},
        "review_items": [],
    }
    data["profile"] = profile_for(data["index"]["components"], weights, score,
                                  bool(strong), me_joined)
    return data


# ============================================================ 复核 / 分数 / 历史
CLAIM_WEIGHTS = {
    "成立": 0.0,
    "部分成立": 0.5,
    "无法核实": None,
    "幻觉（玩笑当表白）": 0.75,
    "幻觉（过度解读）": 0.5,
    "幻觉（查无此条）": 1.0,
    "幻觉（与记录不符）": 1.0,
    "幻觉（时间对不上）": 0.75,
    "幻觉": 1.0,
}


def score_from_components(comp: dict, strong: bool, me_joined: bool):
    """复核后重算指数；返回 (score, reciprocal_factor, weights)。"""
    s4 = comp.get("claim_hallucination_rate")
    if s4 is not None:
        weights = {"s1": 0.30, "s2": 0.20, "s3": 0.25, "s4": 0.25}
    else:
        weights = {"s1": 0.40, "s2": 0.30, "s3": 0.30}
    values = {"s1": comp.get("one_sided"), "s2": comp.get("brain_density"),
              "s3": comp.get("polite_misread_rate"), "s4": s4}
    avail = [k for k in weights if values.get(k) is not None]
    tw = sum(weights[k] for k in avail)
    score = 100 * sum(weights[k] / tw * values[k] for k in avail) if tw else 0.0
    factor = 0.35 if strong else 1.0
    score *= factor
    if not me_joined:
        score = min(score, 15.0)
    return round(score, 2), factor, weights


def one_liner_for(score: float, strong: bool, me_joined: bool) -> str:
    if strong:
        return ("先等等——记录里有对方明确的表态，这可能不是自作多情；"
                "别让 AI 替你判案，去亲口确认。")
    if not me_joined:
        return "记录里没有找到你的心动信号——这题可能不是你。"
    if score >= 80:
        return "单人恋爱进度 100%：TA 负责存在，你负责恋爱。"
    if score >= 60:
        return "你负责心动，TA 负责客气，配合得相当默契。"
    if score >= 40:
        return "有点意思，但主要意思是你自己想出来的。"
    if score >= 20:
        return "友情以上，恋爱未满——主要是你这边满。"
    return "目前还很正常，先别急着幸福。"


def status_for(strong: bool, joke_strong: bool) -> tuple[str, str]:
    """返回 (them_status, them_view)。"""
    if strong:
        return "已加入（检测到明确信号，需你确认）", "有明确表示"
    if joke_strong:
        return "尚未加入（只有玩笑式表达，未采信）", "普通朋友"
    return "尚未加入", "普通朋友"


PROFILE_TYPES = {
    "one_sided": ("主动上头型", "你的消息比对方多出一截——热情主要从你这边来。"),
    "brain_density": ("内心戏导演型", "你没多少实锤，心里却已经拍完一整部连续剧——导演、编剧、主演都是你。"),
    "polite_misread_rate": ("客套翻译机型", "TA 一句「谢谢 / 好的 / 哈哈」，你都能翻译成「在意」——这台翻译机该关机了。"),
    "claim_hallucination_rate": ("证据炼金术师型", "你手里的「证据」多半经不起逐字核对——炼金术不是化学。"),
}


def profile_for(components: dict, weights: dict, score: float, strong: bool,
                me_joined: bool) -> dict:
    """根据四个分量的加权贡献给「自作多情类型」。"""
    if not me_joined:
        return {"key": "observer", "name": "旁观者型",
                "line": "记录里还没看到你上头的证据——这题可能不是你。"}
    if strong:
        return {"key": "mutual", "name": "双向候选人",
                "line": "对方也有明确表态——先别急着给自己贴自作多情标签，去确认。"}
    if score < 20:
        return {"key": "clear", "name": "清醒旁观型",
                "line": "数据没看出多少自作多情，先别自我怀疑。"}
    pairs = [("one_sided", "s1"), ("brain_density", "s2"),
             ("polite_misread_rate", "s3"), ("claim_hallucination_rate", "s4")]
    best_key, best_val = None, 0.0
    for ck, wk in pairs:
        v = components.get(ck)
        if v is None:
            continue
        val = float(v) * float(weights.get(wk, 0))
        if val > best_val:
            best_val, best_key = val, ck
    if not best_key:
        return {"key": "balanced", "name": "均衡观察型",
                "line": "各项都不突出——目前看还算正常。"}
    name, line = PROFILE_TYPES[best_key]
    return {"key": best_key, "name": name, "line": line}


def _ctx_windows(msgs: list[dict], marks: list[int], me: str, radius: int = 2,
                 cap: int = 18) -> list[dict]:
    mark_set = set(marks)
    included: set[int] = set()
    for m in marks:
        for j in range(max(0, m - radius), min(len(msgs), m + radius + 1)):
            included.add(j)
    out = []
    for j in sorted(included)[:cap]:
        msg = msgs[j]
        out.append({
            "who": "你" if msg["speaker"] == me else "对方",
            "ts": msg.get("ts"),
            "text": msg["text"],
            "target": j in mark_set,
        })
    return out


REVIEW_LEGEND = {
    "claim": "主张核验：成立 / 幻觉（玩笑当表白）/ 幻觉（过度解读）/ 幻觉（查无此条）/ 无法核实",
    "signal": "TA 的信号：明确好感（认真、直接或半直接）/ 玩笑（明显打趣）/ 普通相处（朋友也会说）/ 不确定",
    "polite": "礼貌配对：确实误读（对方只是客套，你当成了暧昧）/ 正常互动",
    "joke": "玩笑配对：真的当真了（你把玩笑当暗示去确认）/ 正常打趣",
    "overread": "你的脑补：脑补（替对方补了没说过的心理活动）/ 有依据（上下文确有铺垫）",
    "mutual": "双向奔赴：过度定义关系（普通聊天被你定义成恋爱）/ 正常表达（只是说自己的感受）",
}


def build_review_tasks(msgs: list[dict], data: dict, me: str, other: str) -> dict:
    tasks: list[dict] = []

    def add(task_id: str, kind: str, labels: list[str], rule_guess: str,
            marks: list[int], radius: int, **extra) -> None:
        task = {
            "id": task_id, "kind": kind, "labels": labels,
            "rule_guess": rule_guess,
            "context": _ctx_windows(msgs, marks, me, radius=radius),
        }
        task.update(extra)
        tasks.append(task)

    for k, cl in enumerate(data.get("claims", [])):
        hits = [h["idx"] for h in cl.get("hits", []) if isinstance(h.get("idx"), int)]
        if not hits:
            continue
        add(f"claim-{k}", "claim",
            ["成立", "幻觉（玩笑当表白）", "幻觉（过度解读）", "幻觉（查无此条）",
             "幻觉（时间对不上）", "幻觉（与记录不符）", "无法核实"],
            cl["verdict"], hits[:3], 1, claim=cl["claim"], claim_index=k)

    guesses = {"strong": "明确好感", "joke": "玩笑", "ambiguous": "普通相处"}
    limits = {"strong": 8, "joke": 6, "ambiguous": 4}
    for bucket in ("strong", "joke", "ambiguous"):
        for r in data["their_signals"].get(bucket, [])[:limits[bucket]]:
            add(f"signal-{r['idx']}", "signal",
                ["明确好感", "玩笑", "普通相处", "不确定"],
                guesses[bucket], [r["idx"]], 2)

    for p in data.get("polite_misread", [])[:8]:
        add(f"polite-{p['from']['idx']}-{p['to']['idx']}", "polite",
            ["确实误读", "正常互动"], "确实误读",
            [p["from"]["idx"], p["to"]["idx"]], 1, kind_hint=p.get("kind"))

    for p in data.get("joke_taken", [])[:6]:
        add(f"joke-{p['from']['idx']}-{p['to']['idx']}", "joke",
            ["真的当真了", "正常打趣"], "真的当真了",
            [p["from"]["idx"], p["to"]["idx"]], 1)

    for r in data.get("overread", [])[:8]:
        add(f"overread-{r['idx']}", "overread", ["脑补", "有依据"], "脑补",
            [r["idx"]], 2)

    for r in data.get("mutual", [])[:6]:
        add(f"mutual-{r['idx']}", "mutual", ["过度定义关系", "正常表达"],
            "过度定义关系", [r["idx"]], 2)

    return {
        "schema": 1,
        "generated_at": data["meta"]["generated_at"],
        "instructions": (
            "对每条任务读 context（target=true 是待判断的消息，其余是上下文），"
            "从 labels 里选一个，写成一个 JSON 数组保存为 review.json："
            '[{"id":"signal-12","label":"玩笑","reason":"一句话，引用原话"}]。'
            "只依据给出的 context 判断；拿不准选保守项（不确定/正常互动/正常表达）。"
        ),
        "legend": REVIEW_LEGEND,
        "tasks": tasks,
    }


# ---------------------------------------------------------------- 历史（复诊）
def default_history_dir() -> Path:
    # 优先级：环境变量 > 已有的旧版 DSH 目录（老用户历史不断档）> XDG 数据目录
    env = os.environ.get("ZIZUO_DUOQING_HISTORY_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    legacy = Path.home() / ".dsh" / "zizuo-duoqing" / "history"
    if legacy.exists():
        return legacy
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base / "zizuo-duoqing" / "history"


def _history_key(me: str, other: str) -> str:
    return f"{me}→{other}"


def load_history_records(file: Path) -> list[dict]:
    if not file.exists():
        return []
    recs = []
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            recs.append(obj)
    return recs


def compare_with_history(history_dir: Path, data: dict) -> dict | None:
    file = Path(history_dir) / "records.jsonl"
    key = _history_key(data["meta"]["me"], data["meta"]["other"])
    recs = [r for r in load_history_records(file) if r.get("key") == key]
    if not recs:
        return None
    prev = recs[-1]
    try:
        prev_index = float(prev["index"])
    except (KeyError, TypeError, ValueError):
        return None
    return {
        "prev_index": prev_index,
        "prev_time": prev.get("time") or prev.get("generated_at") or "上次",
        "prev_n": prev.get("n"),
        "delta": round(data["index"]["value"] - prev_index, 2),
    }


def history_series(history_dir: Path, me: str, other: str) -> list[dict]:
    """同一对「你→对方」的历史指数（按记录顺序）。"""
    file = Path(history_dir) / "records.jsonl"
    key = _history_key(me, other)
    out = []
    for r in load_history_records(file):
        if r.get("key") != key:
            continue
        try:
            out.append({
                "time": r.get("time") or r.get("generated_at") or "",
                "index": float(r["index"]),
            })
        except (KeyError, TypeError, ValueError):
            continue
    return out


def record_history(history_dir: Path, data: dict) -> str:
    file = Path(history_dir) / "records.jsonl"
    file.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "id": data["meta"]["run_id"],
        "time": data["meta"]["generated_at"],
        "key": _history_key(data["meta"]["me"], data["meta"]["other"]),
        "me": data["meta"]["me"], "other": data["meta"]["other"],
        "n": data["meta"]["n"], "days": data.get("days"),
        "index": data["index"]["value"],
        "participants": data["relationship"]["participants"],
        "reviewed": False,
    }
    with file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    data["history"] = {"file": str(file), "id": data["meta"]["run_id"]}
    return str(file)


def update_history_record(file: str, run_id: str, data: dict) -> None:
    p = Path(file)
    if not p.exists():
        return
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            out.append(line)
            continue
        if isinstance(obj, dict) and obj.get("id") == run_id:
            obj["index"] = data["index"]["value"]
            obj["participants"] = data["relationship"]["participants"]
            obj["reviewed"] = bool(data.get("review", {}).get("applied"))
            out.append(json.dumps(obj, ensure_ascii=False))
        else:
            out.append(line)
    p.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8")


# ============================================================ 入口
def load_messages(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8-sig")
    out: list[dict] = []
    stripped = raw.lstrip()
    if stripped.startswith("["):
        try:
            arr = json.loads(raw)
            if isinstance(arr, list):
                out = [x for x in arr if isinstance(x, dict)]
        except json.JSONDecodeError:
            out = []
    if not out:
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    msgs = []
    for m in out:
        if "text" not in m or "speaker" not in m:
            continue
        msgs.append({
            "ts": m.get("ts"),
            "speaker": str(m["speaker"]),
            "text": str(m["text"]).strip(),
        })
    msgs = [m for m in msgs if m["text"]]
    for i, m in enumerate(msgs, 1):
        m["i"] = i
    return msgs


def main() -> int:
    ap = argparse.ArgumentParser(description="自作多情检测分析器")
    ap.add_argument("input", help="normalize.py 产出的 messages.jsonl")
    ap.add_argument("--me", help="你的昵称（聊天记录里的名字）")
    ap.add_argument("--other", help="对方的昵称")
    ap.add_argument("--claim", action="append", default=[],
                    help="要核实的主张，可多次传入；不传默认核验『TA 喜欢我』")
    ap.add_argument("--quote", action="append", default=[],
                    help="你以为 TA 说过的原话，可多次传入；主张里引号括住的话也会自动核对")
    ap.add_argument("--quote-when", action="append", default=[],
                    help="与 --quote 按顺序对应的时间短语（如 上周 / 5月1日）；可省")
    ap.add_argument("--quote-me", action="append", default=[],
                    help="你以为自己说过的原话，可多次传入（核对你这一侧）")
    ap.add_argument("--quote-me-when", action="append", default=[],
                    help="与 --quote-me 按顺序对应的时间短语；可省")
    ap.add_argument("--redact", action="store_true",
                    help="输出脱敏版报告/诊断书：真实昵称替换成 A/B/C 匿名代号")
    ap.add_argument("--redact-labels",
                    help="自定义匿名代号，如 '甲,乙'（第 1 个是你，第 2 个是对方，可再给其他人）")
    ap.add_argument("--no-default-claim", action="store_true",
                    help="不核验默认主张（指数改为三分量）")
    ap.add_argument("--out", default="zizuo-report",
                    help="输出目录（analysis.json / report.md / card.html / review_tasks.json）")
    ap.add_argument("--history-dir",
                    help="复诊历史目录（默认：环境变量 ZIZUO_DUOQING_HISTORY_DIR，"
                         "或已有的 ~/.dsh/zizuo-duoqing/history，"
                         "或 ~/.local/share/zizuo-duoqing/history）")
    ap.add_argument("--no-history", action="store_true", help="不读写复诊历史")
    args = ap.parse_args()

    p = Path(args.input)
    if not p.exists():
        print(f"找不到文件：{p}", file=sys.stderr)
        return 2
    msgs = load_messages(p)
    if len(msgs) < 2:
        print("消息太少（<2 条），分析不了。", file=sys.stderr)
        return 1

    counts = Counter(m["speaker"] for m in msgs)
    me, other, me_source = args.me, args.other, "arg"
    if (me and me not in counts) or (other and other not in counts):
        if "我" in counts and set(counts) <= {"我", "对方"}:
            print("（导出文件用方向标记了说话人：按 我 / 对方 处理）")
            me, other, me_source = "我", "对方", "labels"
        else:
            print("昵称不在说话人列表里。可选：" + "、".join(f"{k}({v})" for k, v in counts.most_common()), file=sys.stderr)
            return 2
    if not me and not other:
        if len(counts) < 2:
            print("只识别到一个说话人，无法区分你和对方。请检查导出格式或手动补全。", file=sys.stderr)
            return 1
        if "我" in counts:
            me = "我"
            other = max((s for s in counts if s != "我"), key=lambda s: counts[s])
            me_source = "labels"
            print(f"（按导出文件的方向/我标记识别：你=我，对方={other}）")
        else:
            top = counts.most_common(2)
            me, other = top[0][0], top[1][0]
            me_source = "auto"
            print(f"（未指定昵称，自动识别：你={me}（消息较多），对方={other}）")
    elif me and not other:
        other = max((s for s in counts if s != me), key=lambda s: counts[s])
    elif other and not me:
        me = max((s for s in counts if s != other), key=lambda s: counts[s])
    if me == other:
        print("你和对方是同一个昵称，请用 --me / --other 指定不同的人。", file=sys.stderr)
        return 1

    skipped = sorted({s for s in counts if s not in (me, other)})
    filtered = [m for m in msgs if m["speaker"] in (me, other)]
    for i, m in enumerate(filtered, 1):
        m["i"] = i

    claims = [c for c in args.claim if c and c.strip()]
    claim_source = "arg"
    if not claims and not args.no_default_claim:
        claims = ["TA 喜欢我"]
        claim_source = "default"
    elif not claims:
        claim_source = "none"

    quotes: list[dict] = []
    whens = list(args.quote_when or [])
    for i, raw in enumerate(args.quote):
        q = str(raw).strip() if raw else ""
        if not q:
            continue
        when = whens[i].strip() if i < len(whens) and whens[i] else None
        quotes.append({"text": q, "when": when, "speaker": "other"})
    me_whens = list(args.quote_me_when or [])
    for i, raw in enumerate(args.quote_me):
        q = str(raw).strip() if raw else ""
        if not q:
            continue
        when = me_whens[i].strip() if i < len(me_whens) and me_whens[i] else None
        quotes.append({"text": q, "when": when, "speaker": "me"})
    for cl in claims:
        hint = find_time_hint(cl)
        attribution = ("me" if re.search(r"我[^，。]{0,6}(?:说过|讲过|问过|回过|发过|提过)", cl)
                       else "other")
        for m in re.finditer(r"[「『“\"]([^」』”\"]{2,80})[」』”\"]", cl):
            qq = m.group(1).strip()
            if qq:
                quotes.append({"text": qq, "when": hint, "speaker": attribution})
    seen_quotes = set()
    uniq_quotes = []
    for item in quotes:
        key = (item["text"], item.get("when"), item.get("speaker"))
        if key in seen_quotes:
            continue
        seen_quotes.add(key)
        uniq_quotes.append(item)
    quotes = uniq_quotes

    data = analyze(filtered, me, other, claims, claim_source, me_source, skipped,
                   all_msgs=msgs, quotes=quotes)

    data["history_series"] = []
    if not args.no_history:
        hdir = Path(args.history_dir) if args.history_dir else default_history_dir()
        prev_series = history_series(hdir, me, other)
        data["comparison"] = compare_with_history(hdir, data)
        record_history(hdir, data)
        data["history_series"] = prev_series[-9:] + [{
            "time": data["meta"]["generated_at"],
            "index": data["index"]["value"],
        }]

    if args.redact_labels:
        labels = [x.strip() for x in re.split(r"[,，/、\s]+", args.redact_labels) if x.strip()]
        if len(labels) < 2:
            print("--redact-labels 至少要有两个代号，例如 '甲,乙'", file=sys.stderr)
            return 2
        args.redact = True
        data["meta"]["redact_labels"] = labels
    if args.redact:
        data["meta"]["redact"] = True
    view = redact_data(data) if args.redact else data
    report = render_report(view)
    card = build_card(view)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in ("analysis.baseline.json", "analysis.redacted.json", "review.json"):
        sp = out_dir / stale
        if sp.exists():
            sp.unlink()
    (out_dir / "analysis.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.redact:
        (out_dir / "analysis.redacted.json").write_text(
            json.dumps(view, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    (out_dir / "report.md").write_text(report, encoding="utf-8")
    (out_dir / "card.html").write_text(card, encoding="utf-8")
    (out_dir / "share.txt").write_text(share_text(view), encoding="utf-8")
    tasks = build_review_tasks(filtered, data, me, other)
    (out_dir / "review_tasks.json").write_text(
        json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    out_data = view
    rel = out_data["relationship"]
    day_y = rel.get("days_your")
    day_t = rel.get("days_them")
    wait = rel.get("waiting_days")
    print(f"报告：{out_dir / 'report.md'}")
    print(f"一页诊断书：{out_dir / 'card.html'}")
    print(f"复核任务：{out_dir / 'review_tasks.json'}（{len(tasks['tasks'])} 条待 LLM 语义复核）")
    print(f"自作多情指数：{out_data['index']['value']:.2f}%（置信度：{out_data['confidence']['label']}）")
    print(f"你的视角：{rel['you_view']} · 第 {day_y if day_y else '?'} 天 ／ "
          f"对方的视角：{rel['them_view']} · 第 {day_t if day_t else '?'} 天")
    print(f"恋爱参与人数：{rel['participants']}/2（{rel['me_status']}；{rel['them_status']}；"
          f"已等待 {wait if wait is not None else '?'} 天）")
    if out_data.get("comparison"):
        cmp_ = out_data["comparison"]
        print(f"复诊对比：上次 {cmp_['prev_index']:.2f}% → 本次 {out_data['index']['value']:.2f}%"
              f"（{cmp_['delta']:+.2f} 个百分点）")
    verdicts = Counter(cl["verdict"] for cl in out_data["claims"])
    if out_data["claims"]:
        print("幻觉检测：" + "，".join(f"{k} {v} 条" for k, v in verdicts.items())
              + f"；明确信号 {len(out_data['their_signals']['strong'])} 条；"
              + f"朋友式关心 {out_data['counts']['weak_candidates']} 条")
    for q in out_data.get("quote_checks", []):
        print(f"引文：「{q['quote']}」→ {q['verdict']}")
    cc = out_data["counts"]
    print(f"礼貌当关心 {cc['misread']} 次 ／ 玩笑当暗示 {cc['joke_taken']} 次 ／ "
          f"脑补双向奔赴 {cc['mutual']} 条 ／ 脑补内心戏 {cc['overread']} 条")
    if tasks["tasks"]:
        print("下一步：读 review_tasks.json，逐条给出 label+reason 写入 review.json，"
              f"再运行 python3 {Path(__file__).with_name('review_apply.py')} {out_dir} {out_dir / 'review.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
