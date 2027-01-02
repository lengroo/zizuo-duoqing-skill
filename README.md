# 自作多情检测 · zizuo-duoqing

[![selftest](https://github.com/lengroo/zizuo-duoqing-skill/actions/workflows/selftest.yml/badge.svg)](https://github.com/lengroo/zizuo-duoqing-skill/actions/workflows/selftest.yml)

> 把聊天记录变成一份毒舌但诚实的「清醒报告」。
> 它不会读心，只会把你说过的话、你补的戏、和 TA 实际说过的话放在同一页上。

一个可给支持 `SKILL.md` 的 agent（如 DSH / DeepSeek Harness）加载的 skill，也自带一套可独立运行的 Python 脚本。
导入微信/QQ/WhatsApp/Telegram 聊天记录或聊天截图，算出自作多情指数、双方视角的天数、恋爱参与人数，并逐条核验
「TA 喜欢我」的证据、引文和时间线。

---

## 功能一览

- **输入**：微信 / QQ / WhatsApp / Telegram 聊天记录 TXT、JSON、CSV、XLSX（兼容 WeChatExport、WeTrace、PageCopy、WhatsApp 导出、Telegram Desktop JSON 等），
  聊天截图 PNG/JPEG（由 AI 视觉转写；超长截图自动切片），或直接粘贴的对话文本。
- **核心数字**：
  - 自作多情指数（0–100%，带置信度）
  - 你的视角：暧昧期 · 第 X 天；对方的视角：普通朋友 · 第 Y 天
  - 恋爱参与人数 x/2；已加入 / 尚未加入；已等待天数
  - 把礼貌当关心、把玩笑当暗示、把普通聊天当双向奔赴的次数
  - **自作多情类型**：主动上头型 / 内心戏导演型 / 客套翻译机型 / 证据炼金术师型（按四个分量的加权贡献判定）
- **证据核验**：
  - 主张核验（成立 / 幻觉：玩笑当表白 / 过度解读 / 查无此条 / **时间对不上** / **与记录不符**）；主张里带时间词也会核对，否定主张（「他不喜欢我」）反着判；「他主动找我」「他每天都找我」用会话发起/聊天天数统计核验；「他回我消息很慢/已读不回」用回复间隔中位数与会话收尾比例核，「我们聊得很暧昧」按信号类型核；「他越来越冷淡了」按温度走向核，「他回我很敷衍」按短回比例与长段短回次数核；「只对我好/备胎/忽冷忽热」这类诚实标注核验不了并摆出数据
  - **引文逐字核对**：这句原话是谁说的、有没有说过、时间对不对；支持「你」和「TA」双向对比
  - **LLM 逐条语义复核**：规则先召回候选，模型读上下文逐条定性（明确好感 / 玩笑 / 朋友式关心 / 脑补…）
  - 置信度（样本量 / 跨度不足会降级并提示「仅供参考」）
  - 反方证据（TA 也可能在意你的量化迹象）
  - 时间锚点（认识天数、第一次心动/试探、最近一次主动）与按月趋势
  - **冷场与破冰**：相邻消息间隔 ≥1 天的次数、最长冷场、之后谁先开口
  - **相处细节**：聊天天数、最长连续聊天、每天谁先开口、深夜（23:00–05:00）消息、最活跃时段、
    「哈哈/嘿嘿」与带表情的消息对比（含各自占比，作息还含最活跃星期）、这段记录由谁开头谁收尾
  - **月度上头脑**：按月脑补密度（每 100 条你的消息里有多少条在加戏）与最上头的月份
  - **回复敷衍度**：回应轮次里的短回占比（有效字数 ≤2 且不是提问）、你发长段后 TA 只回 ≤5 字的次数
  - **温度走向**：按消息条数对半分前后两段，对比 TA 的主动开聊占比、回复中位数、平均字数，
    给出 升温 / 降温 / 基本平稳 / 冷热参半
  - 复诊对比与历史指数曲线（同一对「你→对方」）；`history.py` 可查看带迷你曲线图的复诊档案
- **输出**：
  - `report.md`：完整报告（Markdown）
  - `card.html`：一页诊断书（可截图/打印，支持证据分类、关键词搜索、日期筛选、复制分享文案）
  - `share.txt`：可直接复制的分享文案（每次分析、复核合并后都会刷新）
  - `analysis.json`：全部数字与证据；`analysis.redacted.json`（脱敏版）
  - 两个人工/模型可读的文件：`review_tasks.json` → `review.json`（复核流程）
- **隐私**：脚本不联网；`--redact` / `--redact-labels "甲,乙"` 输出脱敏版（A/B/C 或自定义代号，
  正文里的昵称也替换）。

---

## 快速开始

### 作为 agent skill

把整个目录放到你的 agent 的 skills 目录下（例如 DSH 是 `~/.dsh/skills/zizuo-duoqing/`），
在会话里用 `/zizuo-duoqing`，或说：

> 帮我分析聊天记录，我是不是自作多情 / 帮我找 TA 喜欢我的证据 / 微信聊天记录怎么导出

`SKILL.md` 是给 agent 的执行说明（含语义复核流程）。agent 会负责转写截图、跑脚本、
读 `review_tasks.json` 写 `review.json`、再合并重算。

### 独立使用脚本

需要 Python 3.10+（`str | None` 类型写法），其余只用标准库；长图切片需要 Pillow（可选）。

```bash
# 1) 标准化：TXT / JSON / CSV / XLSX，可多个文件合并去重
python3 scripts/normalize.py chat.txt -o messages.jsonl

# 2) 初算：生成 analysis.json / report.md / card.html / review_tasks.json
python3 scripts/analyze.py messages.jsonl --me 我 --other 对方 --out out

# 3) 语义复核（可选但推荐）：让模型按 out/review_tasks.json 写出 out/review.json
#    [{"id":"signal-12","label":"玩笑","reason":"下一句 TA 自己说了逗你的"}]
python3 scripts/review_apply.py out out/review.json
```

常用参数：

| 脚本 | 参数 |
| --- | --- |
| `normalize.py` | `--conversation 会话名`（CSV/XLSX 多会话）、`--alias "旧名=新名"`（合并昵称）、`--keep-placeholders` |
| `analyze.py` | `--claim "TA 喜欢我"`（可多次）、`--quote "TA 说过的话"`、`--quote-when "上周"`、`--quote-me "你说过的话"`、`--quote-me-when "上周"`、`--redact`、`--redact-labels "甲,乙"`、`--no-history`、`--history-dir DIR` |
| `slice_images.py` | `长图.png -o 输出目录 --max-height 2200 --overlap 140` |
| `review_apply.py` | `OUT_DIR review.json`（合并复核并重算） |
| `history.py` | `--history-dir DIR --pair "我→对方" --limit 20`（看复诊档案） |
| `selftest.py` | 无参数，跑 34 项回归自测 |

> 不传 `--claim` 时默认核验「TA 喜欢我」；不想要默认核验加 `--no-default-claim`。
> 同一对「你→对方」会记入复诊历史（默认 `~/.local/share/zizuo-duoqing/history/records.jsonl`；
> 已有旧版 `~/.dsh/zizuo-duoqing/history/` 时继续用旧目录，也可用环境变量 `ZIZUO_DUOQING_HISTORY_DIR` 指定），下次自动显示复诊对比。
> 想看完整历史：`python3 scripts/history.py --history-dir <目录>`。

---

## 目录结构

```
zizuo-duoqing/
├── SKILL.md                  # skill 说明与执行流程（agent 读这个）
├── CHANGELOG.md              # 版本记录
├── README.md                 # 本项目说明
├── LICENSE                   # MIT
├── references/
│   ├── formats.md            # 支持格式、截图转写、常见问题
│   ├── export-tools.md       # 手机端导出微信记录的 GitHub 工具与产物
│   └── calibration.md        # 校准样例与指数方向
├── scripts/
│   ├── normalize.py          # 各种导出（含 XLSX）→ 统一 JSONL（编码/别名/去重）
│   ├── analyze.py            # 指标、引文核对、复核任务、历史、脱敏入口
│   ├── render.py             # Markdown 报告 + 交互式诊断书 + 脱敏/分享文案
│   ├── review_apply.py       # 合并 LLM 复核结果并重算
│   ├── slice_images.py       # 长截图切片（Pillow，可选）
│   ├── ocr.py                # 可选 OCR 辅助（本机需装 tesseract）
│   ├── history.py            # 复诊历史查看器（迷你曲线）
│   └── selftest.py           # 34 项自测
└── examples/
    ├── demo.txt / demo-report.md / demo-card.html   # 自作多情样例
    ├── mutual.txt            # 两情相悦样例
    └── neutral.txt           # 普通朋友样例
```

## 校准

`selftest.py` 会验证三条合成样例的指数方向：

`两情相悦（约 7%） < 普通朋友（约 15%） < 自作多情（约 60%）`

详见 `references/calibration.md`。这些只是防止改词表/权重后方向跑偏的回归样例，不是心理测量标定。

## 隐私与边界

- 脚本离线运行、不联网；原始聊天记录只在本机处理。
- 报告是启发式算术 + 语义复核，**不是读心术，也不是心理诊断**；「找不到证据」只表示记录里没有支撑，
  不等于对方一定不喜欢。
- 默认 `analysis.json` 含原始摘要；要分享请用 `report.md` / `card.html` / `analysis.redacted.json`
  （加 `--redact` 后生成）。
- 仅供娱乐与自我清醒，不用于骚扰、操控或未经授权的数据获取。

## License

MIT，见 [LICENSE](LICENSE)。
