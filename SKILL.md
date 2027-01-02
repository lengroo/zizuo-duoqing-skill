---
name: zizuo-duoqing
description: 自作多情检测：导入微信/QQ/WhatsApp/Telegram 聊天记录（TXT/JSON/CSV/XLSX，兼容 WeChatExport、WeTrace、PageCopy、WhatsApp 导出、Telegram Desktop JSON 等）或聊天截图（PNG/JPEG），算出自作多情指数、你的「暧昧期」天数与对方的「普通朋友」天数、恋爱参与人数（如 1/2）、把礼貌当关心/玩笑当暗示/普通聊天当双向奔赴的次数，并核验「TA 喜欢我」的证据、逐字核对引文、检测幻觉。带 LLM 逐条语义复核、置信度、反方证据、复诊对比、自作多情类型学、冷场破冰统计和一页诊断书。用户说「自作多情」「我是不是想多了」「分析一下我们的聊天记录」「TA 到底喜不喜欢我」「帮我找 TA 喜欢我的证据」「微信聊天记录怎么导出」「/zizuo-duoqing」时使用。
---

# 自作多情检测（zizuo-duoqing）

把聊天记录变成一份毒舌但诚实的「清醒报告」：你填了多少戏，TA 其实在哪个频道。
分析由本机脚本完成；你负责取数、**逐条语义复核**、呈现。脚本在 `<skill>/scripts/` 下（`<skill>` 指本技能目录）。

## 输入

- 微信/QQ/WhatsApp/Telegram 聊天记录 TXT / JSON / CSV / XLSX（兼容 WeChatExport 的 TXT/JSON、WeTrace 的 CSV/XLSX、PageCopy 的剪贴板文本、WhatsApp 安卓/iOS 导出 TXT、Telegram Desktop 导出的 JSON）；
- 聊天截图 PNG / JPEG（用视觉转写；超长图先切片，见下）；
- 用户直接粘贴在消息里的记录（一行一条 `我: 内容` 存成 txt 再标准化）。

身份：

- 「我」= 用户本人，「对方」= TA。用户说了昵称就用昵称，没提就用 `我 / 对方`。
- 导出文件自带方向时（WeChatExport JSON 的 `send`、WeTrace CSV 的 `方向`），脚本已把「你发的」记成 `我`；对方消息在 CSV 里保留发送者昵称。分析时传 `--me 我 --other <对方昵称>`（没传时脚本也能按 `我` 标签认出来）。
- 同一个人出现备注/昵称两个名字时，标准化加 `--alias "旧名=新名"`（可多次）合并。
- 用户问「怎么导出微信聊天记录」→ 按 `<skill>/references/export-tools.md` 给建议。

## 步骤

### 1. 文本记录 → 标准化

```bash
python3 <skill>/scripts/normalize.py <记录文件> [更多记录文件…] -o /tmp/zizuo-duoqing/messages.jsonl \
  [--conversation 会话名] [--alias "旧名=新名"] [--keep-placeholders]
```

看输出：条数、说话人、时间范围是否合理。要点：

- 编码自动识别（UTF-8 / UTF-16 / GB18030）；`[图片]/[语音]/[表情]` 这类纯占位消息默认忽略（加 `--keep-placeholders` 保留）。
- 多个文件可以一起传（分段导出、多张截图转写）：按时间合并，完全重复（时间+说话人+内容）的消息自动去重。
- CSV/XLSX 有多个会话会报错并列出名字 → 加 `--conversation <名字>` 选一个。
- 若说「无法识别格式」：读 `<skill>/references/formats.md`，手工整成行格式 `[时间] 我: 内容` 再试。

### 2. 聊天截图 → 转写 → 标准化

- 普通截图：用你的看图工具（如 `read_image`）看图。右侧（绿/蓝）气泡 = `我`，左侧 = `对方`；截图时间条（「昨天 21:30」「5月1日 20:12」）尽量记下。
  每行一条写入 `transcript.txt`：`[时间] 我: 内容` / `[时间] 对方: 内容`；时间不确定就省略 `[时间]`；表情写 `[表情]`，不要脑补文字。
- 超长截图（如 WeTrace 的 PNG 长图、长拼接图）先切：

  ```bash
  python3 <skill>/scripts/slice_images.py 长图.png -o /tmp/zizuo-duoqing/slices --max-height 2200 --overlap 140
  ```

  再逐张看图转写；相邻切片有重叠，按 时间 + 内容 去重。`<skill>/scripts/ocr.py` 只在装了 tesseract 时当文字草稿用，气泡归属和时间以原图为准。
- 转写文件然后 `normalize.py transcript.txt -o messages.jsonl`。

### 3. 初算

```bash
python3 <skill>/scripts/analyze.py /tmp/zizuo-duoqing/messages.jsonl \
  --me 我 --other 对方 --out /tmp/zizuo-duoqing/out
```

- 用户让你「找 TA 喜欢我的证据」「判断喜不喜欢我」→ 加 `--claim "TA 喜欢过我"`（可多次）。不传默认核验「TA 喜欢我」。
  用户的主张是否定式（「他不喜欢我」「他对我没意思」）就原样传，脚本会反着判（有明确信号 →「幻觉（与记录不符）」），且不抬高指数。
  「他主动找我」「他每天都找我聊天」这类也原样传 `--claim`，脚本用会话发起次数/聊天天数核；
  「他只对我好」核验不了（记录里没有 TA 对别人的信息），脚本会明说，别替它下结论。
  「他回我消息很慢」「他总是已读不回」「我们聊得很暧昧」「他对我忽冷忽热」「他把我当备胎」同样原样传 `--claim`。
- 用户提过自己记得的原话 → 加 `--quote "TA 说过的话"`（可多次）；主张里用「」或引号括住的话也会自动逐字核对。
  时间也记得的话，可加 `--quote-when "上周"`（与 `--quote` 按顺序对应，可省）；或把时间和引文写进同一条主张
  （如 `--claim "他上周说过「想你了」"`）。时间词（昨天/上周/上个月/5月1日/2024-05-01 等）会换算成日期，
  引文核对会多判「时间对得上 / 时间对不上 / 时间无法核对」。
  主张本身带时间词（如 `--claim "他上周说喜欢我"`）时，也会核对明确信号是否在那个时段；
  有信号但不在你说的时间 → 判「**幻觉（时间对不上）**」。
  用户记得的是**自己**说过的原话时，加 `--quote-me "你说过的话"`（可配 `--quote-me-when`）；主张里写
  「我说过「……」」也会自动算你这一侧。每条引文会同时统计「你 N 次 / TA M 次」，并给一行双向对比。
- 要给用户截图/分享时加 `--redact`：`report.md` / `card.html` / `analysis.redacted.json` 里的真实昵称
  会换成一致的匿名代号 **A（你）/ B（对方）/ C、D…（其他人）**，消息正文里的名字也会跟着换；
  `analysis.json` 仍是本机原始版。代号可自定义：`--redact-labels "甲,乙"`（第 1 个是你、第 2 个是对方，
  可再列其他人；用「甲,乙」时其他参与者自动排 丙、丁…）。
- 产物：`analysis.json`、`report.md`、`card.html`（一页诊断书，可截图分享）、`review_tasks.json`（下一步要用）。
- 同一对「你→对方」会记入复诊历史（默认 `~/.local/share/zizuo-duoqing/history/`，已有旧版 `~/.dsh/zizuo-duoqing/history/` 时继续用旧目录；可用环境变量 `ZIZUO_DUOQING_HISTORY_DIR` 或 `--history-dir` 指定）；再跑一次会自动在报告里出现「复诊对比」。不想记历史就加 `--no-history`。
  复诊对比后面会带一行「历史指数（最近 N 次）」曲线；想看完整档案可跑
  `python3 <skill>/scripts/history.py [--history-dir DIR] [--pair "你→对方"]`。
- 看输出里的「置信度」：样本 <50 条 / 任一方 <15 条 / 跨度 <3 天 → 低，必须在回复里说「样本偏小，仅供参考」。

### 4. LLM 语义复核（默认要做）

规则只负责把候选找出来；**你**负责读上下文定性，否则报告只有关键词。

1. `read` 打开 `<out>/review_tasks.json`。每条任务有 `kind`、`labels`、`rule_guess`、`context`（`target: true` 是待判断的消息，其余是上下文）。
2. 逐条从 `labels` 里选一个，写成一个 JSON 数组存到 `<out>/review.json`：

   ```json
   [{"id":"signal-12","label":"玩笑","reason":"TA 下一句自己说了『逗你的』，语境是打趣。"}]
   ```

   规矩：只依据 `context` 里给出的消息；`reason` 一句中文、尽量引用原话；拿不准选保守项（`不确定` / `正常互动` / `正常表达`）；不要为了哄用户或损用户乱改；只写任务里出现过的 `id`；没有 `context` 依据就选保守项。
3. 运行：

   ```bash
   python3 <skill>/scripts/review_apply.py /tmp/zizuo-duoqing/out /tmp/zizuo-duoqing/out/review.json
   ```

   它会校验、并入、重算指数与关系状态、重写 `report.md` / `analysis.json` / `card.html`，并打印复核后的数字。**对话里用复核后的数字。**
4. `review_tasks.json` 里 `tasks` 为空就直接跳过，说明没有可复核候选。

各类标签的含义：

| kind | 可选 label |
| --- | --- |
| claim | 成立 / 幻觉（玩笑当表白）/ 幻觉（过度解读）/ 幻觉（查无此条）/ 幻觉（时间对不上）/ 幻觉（与记录不符）/ 无法核实 |
| signal | 明确好感 / 玩笑 / 普通相处 / 不确定 |
| polite | 确实误读（对方只是客套，你当成了暧昧）/ 正常互动 |
| joke | 真的当真了（把玩笑当暗示去确认）/ 正常打趣 |
| overread | 脑补（替对方补了没说过的心理活动）/ 有依据（上下文确有铺垫） |
| mutual | 过度定义关系（把普通聊天定义成恋爱）/ 正常表达（只是说自己的感受） |

### 5. 呈现（手机阅读，简洁）

先给这组核心结论（数值照抄最终结果）：

```
自作多情指数：xx.xx%（置信度：低/中/高）
你的视角：暧昧期 · 第 X 天
对方的视角：普通朋友 · 第 Y 天
恋爱参与人数：x/2（你已加入恋爱；对方尚未加入；已等待 X 天）
```

- 没有时间戳：天数写「第 ? 天（记录无时间戳）」；「对方明确非玩笑信号」时照实说「这可能不是自作多情，建议直接确认」。
- 幻觉检测：主张结论 + 引文核对（哪些原话 TA 真说过、哪些查无此句/只有你说过/出自别人）+ 明确信号条数。
- 挑 2–3 条真实证据（原文 + 时间），并给三大误读次数：礼貌当关心、玩笑当暗示、普通聊天当双向奔赴。
- 提一句反方证据（TA 也可能在意的量化迹象）和复诊对比（如果有）；低置信度时必须提醒样本偏小。
- 带上「自作多情类型」（报告核心表里的 type name + 一句 line），以及冷场/破冰：最长冷场几天、之后谁先开口。
- 数据面板里的相处细节可以挑一两个讲：最长连续聊天几天、每天第一条消息谁多、深夜与表情/哈哈的对比、
  最后一条是谁发的——有画面感，也容易让用户自己对照。
- 按月趋势里有「脑补/百条」和最上头的月份，可以顺口提一句对方「哪个月最上头」。
- 若当前环境有卡片/可视化工具（如 DSH 的 `dsh-ui`），可选用它展示关键数字；不是必须。
- `card.html` 里的「证据筛选」可以按 幻觉/引文、礼貌、玩笑、脑补、复核、反方 筛选，顶部搜索框按关键词搜，
  还能选起止日期（只筛带时间的条目），旁边有重置按钮。
- 报告末尾、诊断书底部和 `out/share.txt` 都有「可分享文案」，可直接复制发出去（诊断书里有「复制文案」按钮）。
- 完整报告与诊断书保存到用户能拿到的位置（手机环境示例，目录按当前环境调整）：

  ```bash
  mkdir -p /sdcard/Download/DSH-Go
  cp /tmp/zizuo-duoqing/out/report.md "/sdcard/Download/DSH-Go/自作多情报告-$(date +%Y%m%d-%H%M).md"
  cp /tmp/zizuo-duoqing/out/card.html "/sdcard/Download/DSH-Go/自作多情诊断书-$(date +%Y%m%d-%H%M).html"
  ```

  告诉用户路径；`card.html` 用浏览器打开可截图/分享。目标路径不可写就留在 `/tmp/zizuo-duoqing/out/` 并说明。

### 6. 语气与边界

- 损友口吻：毒舌、好笑，但不羞辱、不给人格定性、不劝分。
- 只引用记录里真实存在的句子，截断标 `…`；不要替 TA 补「潜台词」。复核理由同样只引用上下文。
- 找不到证据就直说找不到，同时说明「找不到 ≠ 一定不喜欢，只说明记录里没有支撑」。
- 启发式算术 + 语义复核 ≠ 读心术/心理诊断；不替用户发消息，不教逼问话术。
- 隐私：脚本离线运行、不联网；不要把原始聊天记录贴到外部服务；报告只留必要摘录；工作目录用 `/tmp/zizuo-duoqing/`（或用户指定目录），不要写进 git 仓库。

## 自测

```bash
python3 <skill>/scripts/selftest.py
```

应输出多行 `PASS ...` 并以 `全部自测通过。` 结束。校准样例（两情相悦 < 普通朋友 < 自作多情）见 `<skill>/references/calibration.md`。
