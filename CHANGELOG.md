# 更新记录

## v2.1.0（2027-01-02）

维护更新，算法与指数口径不变，校准样例结果不变。

- 通用化：不再绑死 DSH。README / SKILL.md 改为「支持 `SKILL.md` 的 agent」说法，
  DSH 路径保留为示例；看图、卡片、报告保存位置都改成按当前环境调整。
- 复诊历史目录：新增环境变量 `ZIZUO_DUOQING_HISTORY_DIR` 覆盖；
  已有旧版 `~/.dsh/zizuo-duoqing/history/` 时继续用旧目录（历史不断档），
  新用户默认 `~/.local/share/zizuo-duoqing/history/`（尊重 `XDG_DATA_HOME`）。
- 清理：删除 `analyze.py` 中无人调用的旧版报告渲染函数（约 170 行，含旧引擎名）。
- 自测：新增历史目录环境变量用例，共 21 项；加 GitHub Actions CI，
  push / PR 时在 Python 3.10 与 3.12 上自动跑全部自测（含 Pillow 切片用例）。

## v2.0.0（2027-01-02）

首个公开版本。

- 微信 / QQ 聊天记录 TXT、JSON、CSV 标准化（兼容 WeChatExport、WeTrace、PageCopy），
  聊天截图转写与长图切片。
- 自作多情指数、双方视角天数、恋爱参与人数、三大误读次数。
- 主张核验、引文逐字核对（双向、带时间）、LLM 逐条语义复核、置信度、反方证据、
  时间锚点、按月趋势、复诊对比。
- 输出 `report.md`、`card.html`、`analysis.json` 与脱敏版；脚本离线运行。
- 20 项回归自测与三份校准样例（两情相悦 < 普通朋友 < 自作多情）。
