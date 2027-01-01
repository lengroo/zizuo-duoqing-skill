# 手机端导出微信聊天记录：GitHub 工具与输入方式

用户问「微信聊天记录怎么导出」「手机能不能导」时看这里。安装、授权、导出由用户在手机上完成；
你不要替用户点微信、不要安装 APK。导出后拿到文件路径再跑 skill。

## A. 有 root

### 1. x0wlx/WeChatExport（首选：手机端直接出 TXT / JSON）

- 形态：LSPosed 模块（libxposed API 101/102），需要 root + 新版 LSPosed。
- 实测：Android 微信 8.0.81 / Android 14；Releases 有 APK（v2.8.2 约 100KB）。
- 链接：https://github.com/x0wlx/WeChatExport （Releases 页有 APK）
- 步骤：
  1. 安装 APK；LSPosed 里启用「微信记录导出」，作用域勾「微信」；
  2. 强行停止微信后重开；打开桌面「微信记录导出」，顶部显示 `● 已挂载`；
  3. 选联系人 / 时间段 / 是否包含图片 →「立即导出」；
  4. ZIP 在 `内部存储/Documents/微信导出/`（回退 `Download/微信导出/`）。
- 解压后直接能喂给 skill：
  - `<会话名>.txt`：`[2024-05-01 12:00:00] 昵称: 内容`（一行一条）
  - `<会话名>.json`：`[{"time": "...", "who": "昵称", "send": 1, "text": "..."}]`
  - normalize.py 都认（JSON 的说话人字段是 `who`）。

### 2. WenChunTech/WeTrace（微迹：独立 APK，不用 LSPosed）

- 形态：独立 root App（`com.wetrace.app`），Android 10+，用 `su` 只读复制 `EnMicroMsg.db` 快照本地解密。
- 实测：微信 8.0.80；导出 HTML / SVG / Excel / CSV / PNG 长图到 `Download/WeTrace`。
- 链接：https://github.com/WenChunTech/WeTrace （公开仓库不含解密模块，用 Releases 的 APK）
- 给 skill 用：选 **CSV**。表头是
  `会话,发送时间,发送者,方向,消息类型,内容`，方向为 `我 / 对方 / 系统`。
  normalize.py 认这个表头；如果 CSV 有多个会话，加 `--conversation <会话名>`。
- Excel/HTML/SVG 不能直接读；PNG 长图可以当截图看，但太长会糊，优先 CSV。

### 3. ppwwyyxx/wechat-dump（老牌，做备选）

- https://github.com/ppwwyyxx/wechat-dump —— root 手机 + Python，解析 EnMicroMsg.db 并渲染 HTML。
- 更新偏慢，对新版微信不一定跟得上；新机优先前两个。

### 4. bugdealerovo/wechat-macos-txt-exporter（root + Termux 路线）

- https://github.com/bugdealerovo/wechat-macos-txt-exporter —— 安卓 root 路线是在手机/电脑上跑
  `python3 android_export.py`，直接出 TXT / CSV；新项目，未大规模验证。

## B. 免 root

### 1. chenweilie/pagecopy（截图 OCR → 剪贴板文本）

- https://github.com/chenweilie/pagecopy —— Android 8.0+，APK 约 46MB（自带离线中文 OCR）。
- 微信登录后的界面不向无障碍暴露节点，所以它用「截屏 + OCR + 位移拼接」自动翻页；
  结果进剪贴板，可另存 txt。输出形如：
  `小红（2024年3月1日 09:15:22）：内容`；续行可能是 `　　小明：内容`。
- normalize.py 已能直接读这种格式（`parse_pagecopy`）；浅色主题更准。

### 2. yueqiwu/wechat-shots（自动翻页截图）

- https://github.com/yueqiwu/wechat-shots —— 无线 ADB 自动翻页截图，或录屏转截图；
  输出不重复的截图/长图（APK 在项目 README 给的官网，不在 GitHub Releases）。
- 产物交给 skill 的「截图转写」路线：`read_image` 看图 → 写成 `[时间] 我/对方: 内容` → normalize.py。

## C. 拿到文件后怎么跑

```bash
# TXT / JSON / CSV（WeChatExport、WeTrace 等）
python3 <skill>/scripts/normalize.py <导出文件> -o /tmp/zizuo-duoqing/messages.jsonl
python3 <skill>/scripts/normalize.py multi.csv -o messages.jsonl --conversation 林晚   # CSV 多会话时
python3 <skill>/scripts/analyze.py messages.jsonl --me 我 --other 对方 --out /tmp/zizuo-duoqing/out
```

- WeChatExport 的 TXT 说话人是真实昵称；它的 JSON 带 `send`、WeTrace CSV 带方向，脚本会把「你发的」记成 `我`。
  WeTrace CSV 里对方消息保留发送者昵称——所以 `--me 我 --other <CSV 里对方的昵称>`（或让脚本按 `我` 标签自动认你）。
- 只从 GitHub Releases / 项目 README 的官方地址下载；让用户自行检查是否要安装。导出文件放
  `/sdcard/Download/` 或 `/sdcard/Documents/` 下，直接读它，不用先复制。
- 这些工具都很新（2026-12 前后出现，star 不多）；先导出一个小会话试格式，再导全部。
