# Local Version History

本文件用于记录仅保存在本地仓库中的版本流水账，配合本地 git commit 做可回退留痕。

约定：

- 每完成一个需要留痕的任务，追加一个本地版本号。
- 版本号格式：`local-YYYY.MM.DD-rN`，同一天从 `r1` 开始递增。
- 自 2026-04-24 起，新追加条目需写 `北京时间 YYYY-MM-DD HH:MM`；历史条目缺少精确时间可不追补。
- 功能摘要写“这次为什么值得单独回退”。
- 精确 commit hash 以本地 git 历史为准；本文件不重复抄录 hash，避免再次改动才能补齐。

当前版本

- `local-2026.05.01-r1`（北京时间 2026-05-01 17:22）：固化“主系统多头 final-buy 已切到 `proxy_rank_topk_v1@55`”这一版；当前本地 `.env` 为 `INTRADAY_PROXY_REVIEW_MODE=auto`、`INTRADAY_SUB_BOOK_ENABLED=true`、`INTRADAY_STOP_MONITOR_ENABLED=true`，并已做运行时校验确认实际解析结果是 `proxy_rank_topk_v1@55`。本地回退价值明确：如果后续 live 推送行为需要和旧的 `proxy_hard@55` 口径做前后对照，可以直接回退这一版单独比较。
- `local-2026.04.24-r4`（北京时间 2026-04-24 13:32）：修复盘中 sandbox-parity 止损监控读取实时价的类型错误；`src/services/intraday_stop_monitor_service.py` 之前把统一行情对象 `UnifiedRealtimeQuote` 当成 `dict`，导致动态止损与时间强退在 live 轮询里长期静默失效。本地回退价值明确：如果后续观察到止损提醒行为异常，可以直接回退这一版单独比对 stop monitor 链路。
- `local-2026.04.24-r3`（北京时间 2026-04-24 13:00）：明确版本留痕新规，从本次起 `docs/CHANGELOG.md` 与 `docs/local-version-history.md` 的新增条目都补北京时间精确到分钟的时间戳；同步更新治理规则镜像，并已运行 `python scripts/check_ai_assets.py` 治理烟测。
- `local-2026.04.24-r2`：在前一版“按池批量拉分钟线”基础上，进一步把 60m/15m/5m 确认缓存提升为同一交易日内的跨扫描滚动缓存：首轮按股票池批量预热完整窗口，后续各轮只按股票池补最近 3 根 bar 并滚动合并，跨交易日自动 reset；这样继续保留原有确认逻辑和 fail-open 回退，但把 live watch scan 每轮整窗重拉的请求量再压低一层。
- `local-2026.04.24-r1`：修复盘中 watch scan 的 TickFlow 批量拉取缺口；把 60m/15m/5m 确认改成按标的池批量预取并复用缓存，同时把实时行情预取接到 TickFlow 官方 `quotes` 批量接口并在 manager 层短时复用，避免 live 链路在分钟线和 quote 两侧继续逐股请求，降低“有扫描但确认层/行情层被限流打断、最终无推送”的概率。
- `local-2026.04.23-r2`：新增 Ricequant RQData 可选 provider skeleton，完成 `.env.example` / `data_provider/` 接入闭环，并补充 `scripts/rqdata_smoke.py` 与 `docs/ricequant-rqdata-rollout-20260423.md`，用于后续本机安装验证与四年期研究路线推进。
- `local-2026.04.23-r1`：建立本地私有版本流规则，要求每次完成任务后仅本地 commit、同步维护 `docs/CHANGELOG.md` 与本文件；同时补齐 `CLAUDE.md` 的 Windows 兼容治理，允许在无法落地软链接时使用 `AGENTS.md` 文本占位文件通过本地校验。

回退提示

- 查看本地历史：`git log --oneline --decorate -n 20`
- 回退到指定版本查看：`git checkout <commit>`
- 在当前分支上撤销指定版本：`git revert <commit>`