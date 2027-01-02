#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把聊天记录转成统一 JSONL，供 analyze.py 使用。

支持：带时间戳的 TXT（微信 / QQ 常见导出）、行内「时间 昵称: 内容」、
对话格式「昵称: 内容」（适合手打或截图转写）、以及字段名各异的 JSON。

用法:
    python3 normalize.py 聊天记录.txt -o messages.jsonl
    python3 normalize.py 聊天记录.json -o messages.jsonl
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

# ---------------------------------------------------------------- 时间解析

_DATE = r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}[日]?"
_TS_FULL = _DATE + r"(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?"
_TS_STRICT = _DATE + r"[ T]\d{1,2}:\d{2}(?::\d{2})?"

HDR_TS_INLINE = re.compile(
    r"^\[?(?P<ts>" + _TS_STRICT + r")\]?\s+(?P<name>[^:：]+?)\s*[:：]\s*(?P<text>.*)$"
)
HDR_TS_NAME = re.compile(
    r"^\[?(?P<ts>" + _TS_STRICT + r")\]?\s+(?P<name>.+?)\s*[:：]?\s*$"
)
HDR_NAME_TS = re.compile(
    r"^(?P<name>[^:：]{1,60}?)\s+\[?(?P<ts>" + _TS_STRICT + r")\]?\s*[:：]?\s*$"
)
DATE_ONLY = re.compile(
    r"^[\s#>\-=*—─]*?(?P<d>" + _DATE + r")(?:\s*(?:星期|周)[一二三四五六日天])?"
    r"[\s#>\-=*—─]*$"
)
DIALOG = re.compile(
    r"^(?:\[(?P<ts>[^\]]{1,40})\]\s*)?(?P<name>[^:：]{1,30}?)\s*[:：]\s*(?P<text>.+?)\s*$"
)
PAGECOPY_LINE = re.compile(
    r"^[ \u3000]*(?P<name>[^（(：:]{1,25})[（(](?P<ts>[^）)]{6,40})[）)]\s*[:：]\s*(?P<text>.*)$"
)
# WhatsApp 安卓导出：「2024/5/1 20:12 - 昵称: 内容」；美式：「5/1/24, 8:12 PM - Name: text」
WA_ANDROID = re.compile(
    r"^(?P<ts>\d{4}/\d{1,2}/\d{1,2} \d{1,2}:\d{2}(?::\d{2})?) - "
    r"(?P<name>[^:：]+?)[:：]\s*(?P<text>.*)$"
)
WA_US = re.compile(
    r"^(?P<mo>\d{1,2})/(?P<d>\d{1,2})/(?P<y>\d{2,4}), "
    r"(?P<h>\d{1,2}):(?P<mi>\d{2})(?::(?P<sec>\d{2}))?\s*(?P<ampm>[AP]M) - "
    r"(?P<name>[^:：]+?)[:：]\s*(?P<text>.*)$"
)
WA_SYSTEM = re.compile(
    r"^(?:\d{4}/\d{1,2}/\d{1,2} \d{1,2}:\d{2}(?::\d{2})?"
    r"|\d{1,2}/\d{1,2}/\d{2,4}, \d{1,2}:\d{2}(?::\d{2})?\s*[AP]M) - [^:：]+$"
)


def to_iso(value) -> str | None:
    """把各种时间写法转成 'YYYY-MM-DD HH:MM:SS' 或 'YYYY-MM-DD'。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if 35000 <= float(value) <= 60000:  # Excel 日期序列号（见下）
            dt = datetime(1899, 12, 30) + timedelta(days=float(value))
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        sec = float(value)
        if sec > 1e12:          # 毫秒
            sec /= 1000.0
        if sec < 1e8 or sec > 4e9:
            return None
        try:
            return datetime.fromtimestamp(sec).strftime("%Y-%m-%d %H:%M:%S")
        except (OverflowError, OSError, ValueError):
            return None
    s = str(value).strip()
    if not s:
        return None
    if re.fullmatch(r"\d{10,13}", s):
        return to_iso(int(s))
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        # Excel 日期序列号（xlsx 真日期单元格读出来是这种数字，如 45413.854 = 2024-05-01 20:30）
        v = float(s)
        if 35000 <= v <= 60000:  # 约 1995–2064，聊天记录的合理范围
            dt = datetime(1899, 12, 30) + timedelta(days=v)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
    s2 = (
        s.replace("年", "-")
        .replace("月", "-")
        .replace("日", " ")
        .replace("T", " ")
        .replace("/", "-")
    )
    s2 = re.sub(r"\s+", " ", s2).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s2, fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S" if "%H" in fmt else "%Y-%m-%d")
        except ValueError:
            continue
    m = re.match(
        r"^(\d{4})-(\d{1,2})-(\d{1,2})(?: (\d{1,2}):(\d{2})(?::(\d{2}))?)?", s2
    )
    if m:
        try:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if m.group(4) is not None:
                dt = datetime(
                    y, mo, d, int(m.group(4)), int(m.group(5)), int(m.group(6) or 0)
                )
                return dt.strftime("%Y-%m-%d %H:%M:%S")
            return datetime(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


def clean_name(name) -> str:
    n = str(name)
    n = n.strip().strip(":：").strip()
    # QQ 导出常见「昵称(123456)」/「昵称（123456）」
    n = re.sub(r"[（(\[【]\s*\d{4,12}\s*[)）\]】]\s*$", "", n).strip()
    n = re.sub(r"\s+", " ", n)
    return n


PLACEHOLDER_RE = re.compile(
    r"^[<\[【(（]?\s*(?:图片|语音|表情|动画表情|视频|文件|位置|转账|红包|微信红包|"
    r"名片|链接|小程序|聊天记录|撤回了一条消息|对方撤回了一条消息|你撤回了一条消息|"
    r"系统消息|拍一拍|视频通话|语音通话|Media omitted|媒体文件已省略|图片已省略)\s*[>\]】)）]?$"
)


def is_placeholder(text: str) -> bool:
    """纯占位消息（[图片]、[语音]、[表情]…），不参与关键词分析。"""
    return bool(PLACEHOLDER_RE.match(str(text).strip()))


def read_text_auto(path: Path) -> str:
    """自动识别编码：UTF-8（含 BOM）/ UTF-16（有 BOM）→ 回退 GB18030 → UTF-8 替换。"""
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- TXT 解析


def parse_txt_dialog(text: str) -> list[dict]:
    """行格式「[时间] 昵称: 内容」，一行一条消息。"""
    msgs: list[dict] = []
    cur: dict | None = None
    matched = 0
    total_nonempty = 0
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        total_nonempty += 1
        m = DIALOG.match(s)
        if m:
            matched += 1
            cur = {
                "ts": to_iso(m.group("ts")) if m.group("ts") else None,
                "speaker": clean_name(m.group("name")),
                "text": m.group("text").strip(),
            }
            msgs.append(cur)
        elif cur is not None:
            cur["text"] += "\n" + s
    if total_nonempty == 0:
        return []
    # 至少一半的行带「说话人: 」才认作对话格式，避免把普通文本误当对话
    if matched < 2 or matched / total_nonempty < 0.5:
        return []
    return msgs


def parse_pagecopy(text: str) -> list[dict]:
    """PageCopy（截图 OCR）输出：「昵称（2024年3月1日 09:15:22）：内容」。"""
    msgs: list[dict] = []
    cur: dict | None = None
    matched = 0
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("===") or re.match(r"^导出时间\s*[:：]", s):
            continue
        m = PAGECOPY_LINE.match(s)
        if m and to_iso(m.group("ts")):
            matched += 1
            cur = {
                "ts": to_iso(m.group("ts")),
                "speaker": clean_name(m.group("name")),
                "text": m.group("text").strip(),
            }
            msgs.append(cur)
            continue
        m = DIALOG.match(s)
        if m:
            cur = {
                "ts": to_iso(m.group("ts")) if m.group("ts") else None,
                "speaker": clean_name(m.group("name")),
                "text": m.group("text").strip(),
            }
            msgs.append(cur)
            continue
        if cur is not None:
            cur["text"] = (cur["text"] + "\n" + s) if cur["text"] else s
    if matched == 0:
        return []
    return msgs


def parse_txt(text: str) -> list[dict]:
    """带时间戳的导出格式。返回 [] 表示没识别出来。"""
    msgs: list[dict] = []
    cur: dict | None = None

    def flush() -> None:
        nonlocal cur
        if cur and cur.get("text", "").strip():
            cur["text"] = cur["text"].strip()
            msgs.append(cur)
        cur = None

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = raw.strip()
        if not s:
            flush()
            continue
        if DATE_ONLY.match(s):
            flush()
            continue
        m = WA_ANDROID.match(s)
        if m:
            flush()
            cur = {"ts": to_iso(m.group("ts")), "speaker": clean_name(m.group("name")),
                   "text": m.group("text").strip()}
            continue
        m = WA_US.match(s)
        if m:
            flush()
            y = int(m.group("y"))
            y += 2000 if y < 100 else 0
            h = int(m.group("h")) % 12 + (12 if m.group("ampm") == "PM" else 0)
            try:
                ts = datetime(y, int(m.group("mo")), int(m.group("d")), h,
                              int(m.group("mi")), int(m.group("sec") or 0)
                              ).strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                ts = None
            cur = {"ts": ts, "speaker": clean_name(m.group("name")),
                   "text": m.group("text").strip()}
            continue
        if WA_SYSTEM.match(s):
            flush()  # WhatsApp 系统消息（加密提示等），不算任何人说的
            continue
        m = HDR_TS_INLINE.match(s)
        if m:
            flush()
            cur = {
                "ts": to_iso(m.group("ts")),
                "speaker": clean_name(m.group("name")),
                "text": m.group("text").strip(),
            }
            continue
        m = HDR_TS_NAME.match(s)
        if m:
            flush()
            cur = {
                "ts": to_iso(m.group("ts")),
                "speaker": clean_name(m.group("name")),
                "text": "",
            }
            continue
        m = HDR_NAME_TS.match(s)
        if m:
            flush()
            cur = {
                "ts": to_iso(m.group("ts")),
                "speaker": clean_name(m.group("name")),
                "text": "",
            }
            continue
        if cur is not None:
            cur["text"] = (cur["text"] + "\n" + s) if cur["text"] else s
    flush()
    return msgs


# ---------------------------------------------------------------- JSON 解析

TEXT_KEYS = (
    "text", "content", "message", "msg", "body", "contentText",
    "messageText", "textContent", "消息", "内容",
)
SPEAKER_KEYS = (
    "sender", "name", "nickname", "from", "user", "username", "userName",
    "speaker", "talker", "senderName", "senderNickName", "senderNickname",
    "sender_name", "displayName", "display_name", "remark", "alias", "who",
    "发送者", "昵称", "联系人",
)
TS_KEYS = (
    "time", "timestamp", "date", "datetime", "createTime", "CreateTime",
    "sendTime", "SendTime", "msgTime", "timeStr", "strTime", "CreateTimeStr",
    "ts", "Date", "Time", "发送时间",
)
LIST_BONUS_KEYS = ("messages", "msgs", "records", "data", "list", "items", "chat", "history")


def _pick(mapping: dict, keys) -> object | None:
    for k in keys:
        if k in mapping and mapping[k] not in (None, ""):
            return mapping[k]
    return None


def _text_of(d: dict) -> str | None:
    v = _pick(d, TEXT_KEYS)
    if v is None:
        return None
    if isinstance(v, dict):
        inner = _pick(v, ("text", "content", "title", "desc"))
        return str(inner) if inner not in (None, "") else None
    if isinstance(v, (list, tuple)):
        # Telegram Desktop 导出：text 是实体数组，元素为字符串或 {"type":..,"text":..}
        parts = []
        for part in v:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("text") not in (None, ""):
                parts.append(str(part["text"]))
        return "".join(parts) or None
    return str(v)


def _speaker_of(d: dict) -> str | None:
    v = _pick(d, SPEAKER_KEYS)
    if v is None:
        return None
    if isinstance(v, dict):
        v = _pick(v, ("name", "nickname", "displayName", "remark", "id", "userName"))
    if v is None:
        return None
    return clean_name(v)


def _ts_of(d: dict) -> str | None:
    return to_iso(_pick(d, TS_KEYS))


SEND_KEYS = ("send", "isSend", "is_send", "isSelf", "self")
DIR_KEYS = ("direction", "dir")


def _direction_of(d: dict) -> str | None:
    """导出文件自带的发送方向（我和对方谁发的）。"""
    for k in SEND_KEYS:
        if k in d and d[k] not in (None, ""):
            v = d[k]
            if isinstance(v, bool):
                return "我" if v else "对方"
            if isinstance(v, (int, float)):
                return "我" if int(v) == 1 else ("对方" if int(v) == 0 else None)
            s = str(v).strip().lower()
            if s in ("1", "true", "self", "me", "out", "sent", "我", "发送", "发出"):
                return "我"
            if s in ("0", "false", "other", "peer", "in", "received", "对方", "接收", "收到"):
                return "对方"
    for k in DIR_KEYS:
        if k in d and d[k]:
            s = str(d[k]).strip().lower()
            if s in ("1", "true", "self", "me", "out", "sent", "我", "发送", "发出"):
                return "我"
            if s in ("0", "false", "other", "peer", "in", "received", "对方", "接收", "收到"):
                return "对方"
    return None


def _walk_lists(obj, path=(), depth=0):
    if depth > 8:
        return
    if isinstance(obj, list):
        yield path, obj
        for i, v in enumerate(obj[:30]):
            yield from _walk_lists(v, path + (str(i),), depth + 1)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_lists(v, path + (str(k),), depth + 1)


def parse_json(data) -> list[dict]:
    best = None
    best_score = 0
    for path, lst in _walk_lists(data):
        if not lst:
            continue
        score = 0
        for item in lst[:200]:
            if isinstance(item, dict) and _text_of(item) is not None:
                score += 1
        if score == 0:
            continue
        bonus = 2 if (path and path[-1] in LIST_BONUS_KEYS) else 0
        if score + bonus > best_score:
            best_score = score + bonus
            best = lst
    if not best:
        return []
    msgs: list[dict] = []
    for item in best:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "service":  # Telegram 系统事件（置顶/建群等）
            continue
        text = _text_of(item)
        if text is None or not text.strip():
            continue
        speaker = _speaker_of(item) or "未知"
        mapped = _direction_of(item)
        if mapped:
            speaker = mapped
        msgs.append(
            {"ts": _ts_of(item), "speaker": speaker, "text": text.strip()}
        )
    return msgs


# ---------------------------------------------------------------- CSV 解析
CSV_ALIASES = {
    "time": ("发送时间", "时间", "time", "timestamp", "date", "datetime", "时间戳", "sendtime"),
    "speaker": ("发送者", "发送人", "说话人", "昵称", "speaker", "sender", "name", "who", "from"),
    "direction": ("方向", "direction", "issend", "是否我发", "收发"),
    "text": ("内容", "消息", "正文", "text", "content", "message", "msg"),
    "conversation": ("会话", "对话", "conversation", "chat", "contact", "联系人", "群名"),
}


def _norm_header(value: str) -> str:
    return re.sub(r"\s+", "", str(value)).strip().lower()


def parse_csv(text: str) -> list[dict]:
    """CSV（如 WeTrace 微迹）：表头 会话,发送时间,发送者,方向,消息类型,内容。"""
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    header: dict[str, int] | None = None
    msgs: list[dict] = []
    for row in reader:
        if not row or all(not c.strip() for c in row):
            continue
        if header is None:
            norm = [_norm_header(c) for c in row]
            mapping: dict[str, int] = {}
            for i, h in enumerate(norm):
                for key, aliases in CSV_ALIASES.items():
                    if key not in mapping and h in {_norm_header(a) for a in aliases}:
                        mapping[key] = i
                        break
            if "text" in mapping and ("speaker" in mapping or "direction" in mapping):
                header = mapping
            continue

        def cell(key: str) -> str:
            i = header.get(key)
            return row[i].strip() if i is not None and i < len(row) else ""

        text_cell = cell("text")
        if not text_cell:
            continue
        speaker = cell("speaker")
        direction = cell("direction").lower()
        if direction:
            if direction in {"我", "me", "out", "发送", "发出", "sent", "self"}:
                speaker = "我"
            elif direction in {"对方", "other", "in", "接收", "收到", "received"}:
                # 保留发送者昵称（群聊/多联系人时不会全并成「对方」）
                speaker = speaker or "对方"
            elif direction in {"系统", "system"}:
                continue
        if not speaker:
            speaker = "未知"
        msgs.append({
            "ts": to_iso(cell("time")),
            "speaker": clean_name(speaker),
            "text": text_cell,
            "_conv": cell("conversation"),
        })
    return msgs


def _xml_local(tag: str) -> str:
    return str(tag).rsplit("}", 1)[-1]


def _xlsx_col(ref: str) -> int:
    m = re.match(r"([A-Za-z]+)", str(ref or ""))
    if not m:
        return -1
    n = 0
    for ch in m.group(1).upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _xlsx_cell(c, shared: list[str]) -> str:
    t = c.get("t") or ""
    v = ""
    for ch in c:
        if _xml_local(ch.tag) == "v":
            v = ch.text or ""
            break
    if t == "s":
        try:
            return shared[int(v)]
        except (ValueError, IndexError):
            return v
    if t == "inlineStr":
        return "".join(el.text or "" for el in c.iter() if _xml_local(el.tag) == "t")
    if t == "b":
        return "TRUE" if v == "1" else "FALSE"
    return v


def parse_xlsx(blob: bytes) -> list[dict]:
    """读 .xlsx（WeTrace / 常见 Excel 导出）：逐个工作表试，找到能识别的表头就按 CSV 规则解析。"""
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        return []
    with zf:
        shared: list[str] = []
        for name in zf.namelist():
            if not name.endswith("sharedStrings.xml"):
                continue
            try:
                root = ET.fromstring(zf.read(name))
            except ET.ParseError:
                break
            for si in root:
                if _xml_local(si.tag) != "si":
                    continue
                parts = [el.text or "" for el in si.iter() if _xml_local(el.tag) == "t"]
                shared.append("".join(parts))
            break
        sheets = sorted(n for n in zf.namelist()
                        if n.startswith("xl/worksheets/") and n.endswith(".xml"))
        for name in sheets:
            try:
                root = ET.fromstring(zf.read(name))
            except ET.ParseError:
                continue
            rows: list[list[str]] = []
            for row_el in root.iter():
                if _xml_local(row_el.tag) != "row":
                    continue
                cells: dict[int, str] = {}
                nxt = 0
                for c in row_el:
                    if _xml_local(c.tag) != "c":
                        continue
                    col = _xlsx_col(c.get("r", ""))
                    if col < 0:
                        col = nxt
                    cells[col] = _xlsx_cell(c, shared)
                    nxt = col + 1
                if cells:
                    width = max(cells) + 1
                    rows.append([cells.get(j, "") for j in range(width)])
            if not rows:
                continue
            buf = io.StringIO()
            writer = csv.writer(buf)
            for row in rows:
                writer.writerow(row)
            msgs = parse_csv(buf.getvalue())
            if msgs:
                return msgs
    return []


def looks_like_csv(text: str) -> bool:
    if not text.strip():
        return False
    first = text.lstrip("\ufeff").splitlines()[0]
    if "," not in first and "，" not in first:
        return False
    has_time = any(k in first for k in ("发送时间", "时间", "time", "timestamp"))
    has_text = any(k in first for k in ("内容", "消息", "text", "content"))
    return has_time and has_text


# ---------------------------------------------------------------- 收尾 / 输出


def finalize(msgs: list[dict], default_speaker: str = "未知",
             aliases: dict | None = None, drop_placeholders: bool = True,
             dedupe: bool = True) -> list[dict]:
    aliases = aliases or {}
    fixed = []
    seen = set()
    for m in msgs:
        text = str(m.get("text", "")).strip()
        if not text:
            continue
        if drop_placeholders and is_placeholder(text):
            continue
        speaker = clean_name(m.get("speaker") or default_speaker) or default_speaker
        speaker = aliases.get(speaker, speaker)
        ts = to_iso(m.get("ts"))
        if dedupe and ts is not None:
            key = (ts, speaker, text)
            if key in seen:
                continue
            seen.add(key)
        fixed.append({"ts": ts, "speaker": speaker, "text": text})

    # 全是时间戳时按时间稳定排序；否则若首尾明显倒序就整体反转
    parsed = [to_iso(m["ts"]) for m in fixed]
    if fixed and all(parsed) and all(len(ts) > 10 for ts in parsed):
        order = sorted(
            range(len(fixed)),
            key=lambda i: (datetime.strptime(parsed[i], "%Y-%m-%d %H:%M:%S"), i),
        )
        fixed = [fixed[i] for i in order]
    elif fixed and parsed[0] and parsed[-1] and parsed[0] > parsed[-1]:
        fixed.reverse()

    for i, m in enumerate(fixed, 1):
        m["i"] = i
    return fixed


def write_jsonl(msgs: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for m in msgs:
            f.write(
                json.dumps(
                    {"i": m["i"], "ts": m["ts"], "speaker": m["speaker"], "text": m["text"]},
                    ensure_ascii=False,
                )
                + "\n"
            )


def summarize(msgs: list[dict]) -> None:
    from collections import Counter

    print(f"已标准化 {len(msgs)} 条消息")
    speakers = Counter(m["speaker"] for m in msgs)
    print("说话人（消息数）：" + "、".join(f"{n} {c}" for n, c in speakers.most_common(12)))
    ts = [m["ts"] for m in msgs if m["ts"]]
    if ts:
        print(f"时间范围：{ts[0]} ~ {ts[-1]}")


SUPPORTED_HINT = (
    "无法识别该聊天格式。请把记录整理成下面的行格式后重试：\n"
    "  [2024-05-01 12:00] 我: 内容\n"
    "  [2024-05-01 12:05] 对方: 内容\n"
    "（没有时间就省掉 [时间]；每行一条消息。）"
)


def parse_file(p: Path) -> tuple[list[dict], bool, str]:
    """解析单个文件，返回 (msgs, is_csv, 识别到的格式说明)。"""
    if p.suffix.lower() == ".xlsx":
        msgs = parse_xlsx(p.read_bytes())
        if msgs:
            return msgs, True, "XLSX"
        raise ValueError("XLSX 里没找到可识别的聊天记录表头（需含 内容/消息 列和 发送者/方向 列）")
    raw = read_text_auto(p)
    msgs: list[dict] = []
    is_csv = False
    kind = ""
    if p.suffix.lower() == ".json":
        try:
            msgs = parse_json(json.loads(raw))
        except json.JSONDecodeError as e:
            raise ValueError(f"JSON 解析失败：{e}") from e
    elif p.suffix.lower() == ".csv":
        msgs = parse_csv(raw)
        is_csv = True
        kind = "CSV"
    else:
        msgs = parse_txt(raw)
        page = parse_pagecopy(raw)
        dialog = parse_txt_dialog(raw)

        def _score(ms: list[dict]) -> tuple[int, int]:
            # 带时间戳的解析优先：对话格式会把「2024/5/1 20:12 - …」误切成说话人
            return (sum(1 for m in ms if m.get("ts")), len(ms))

        if page and _score(page) >= _score(msgs):
            msgs = page
            kind = "PageCopy 转写"
        elif dialog and _score(dialog) > _score(msgs):
            msgs = dialog
            kind = "对话格式"
        if not msgs:
            try:
                msgs = parse_json(json.loads(raw))
                kind = "JSON"
            except json.JSONDecodeError:
                pass
        if not msgs and looks_like_csv(raw):
            msgs = parse_csv(raw)
            is_csv = True
            kind = "CSV"
    return msgs, is_csv, kind


def main() -> int:
    ap = argparse.ArgumentParser(description="聊天记录标准化为 JSONL")
    ap.add_argument("inputs", nargs="+", help="聊天记录文件（txt / json / csv / xlsx，可多个合并去重）")
    ap.add_argument("-o", "--out", default="messages.jsonl", help="输出 JSONL 路径")
    ap.add_argument("--conversation", help="CSV/XLSX 含多个会话时，指定要分析的会话名（或名字的一部分）")
    ap.add_argument("--alias", action="append", default=[],
                    help="把两个名字并成一个人：旧名=新名，可多次（如 --alias '小明=张伟'）")
    ap.add_argument("--keep-placeholders", action="store_true",
                    help="保留 [图片]/[语音] 这类纯占位消息（默认忽略）")
    args = ap.parse_args()

    aliases = {}
    for item in args.alias:
        if "=" in item:
            a, b = item.split("=", 1)
            a, b = clean_name(a), clean_name(b)
            if a and b:
                aliases[a] = b

    msgs: list[dict] = []
    is_csv = False
    for inp in args.inputs:
        p = Path(inp)
        if not p.exists():
            print(f"找不到文件：{p}", file=sys.stderr)
            return 2
        try:
            part, csv_flag, kind = parse_file(p)
        except ValueError as e:
            print(f"{p.name}: {e}", file=sys.stderr)
            return 2
        if not part:
            print(f"（{p.name} 没识别出消息，跳过）", file=sys.stderr)
            continue
        msgs.extend(part)
        is_csv = is_csv or csv_flag
        note = f"（{kind}）" if kind else ""
        print(f"{p.name}: {len(part)} 条{note}")

    # CSV 可能包含多个会话（WeTrace 导出所选会话时不拆分会话）
    if is_csv:
        convs = sorted({m.get("_conv", "") for m in msgs if m.get("_conv")})
        if len(convs) > 1:
            if not args.conversation:
                print("这个表格文件（CSV/XLSX）包含多个会话：", file=sys.stderr)
                for c in convs[:12]:
                    print(f"  - {c}", file=sys.stderr)
                print("请加 --conversation <会话名> 指定要分析的那一个，再重试。", file=sys.stderr)
                return 1
            chosen = [c for c in convs if c == args.conversation]
            if not chosen:
                chosen = [c for c in convs if args.conversation in c]
            if len(chosen) != 1:
                print("--conversation 没有唯一匹配到会话。可选：", file=sys.stderr)
                for c in convs[:12]:
                    print(f"  - {c}", file=sys.stderr)
                return 1
            msgs = [m for m in msgs if m.get("_conv") == chosen[0]]
        elif len(convs) == 1 and args.conversation and args.conversation not in convs[0]:
            print(f"--conversation 不匹配：文件里只有「{convs[0]}」", file=sys.stderr)
            return 1

    if not args.keep_placeholders:
        dropped = sum(1 for m in msgs if is_placeholder(m.get("text", "")))
        if dropped:
            print(f"（忽略 {dropped} 条纯占位消息：图片/语音/表情等）")
    msgs = finalize(msgs, aliases=aliases, drop_placeholders=not args.keep_placeholders)
    if not msgs:
        print(SUPPORTED_HINT, file=sys.stderr)
        return 1

    out = Path(args.out)
    write_jsonl(msgs, out)
    summarize(msgs)
    print(f"输出：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
