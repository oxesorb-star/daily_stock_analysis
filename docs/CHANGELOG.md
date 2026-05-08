# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

> For user-friendly release highlights, see the [GitHub Releases](https://github.com/ZhuLinsen/daily_stock_analysis/releases) page.

## [Unreleased]

<!-- 新条目格式：- [类型] 描述（北京时间 YYYY-MM-DD HH:MM；类型取值：新功能/改进/修复/文档/测试/chore） -->
<!-- 每条独立一行追加到本段末尾，无需分类标题，合并时冲突最小 -->

- [改进] 主系统多头 final-buy 迁入 4y soft-confirm 口径（北京时间 2026-05-07 13:55）：`src/services/intraday_monitor_service.py` 的 sandbox-parity 最终买点不再只认 `gate=open + watch=confirmed`，而是按刚跑完的 `63.99% / 1739 trades` 沙盒口径，允许 `watch=ready/confirmed` 且 5m timing 为 `favorable/neutral/chase_risk` 的候选进入 `proxy_rank_topk_v1` 子账本终排，继续排除 `wait_pullback`、`open_noise`、`tail_risk`、`limit_chase_risk` 等观察/风险态；不改变 hunter、60m/15m 硬门、proxy 排序键、top-k 暴露槽位、子账本、stop monitor、overlay/hedge 或自动成交边界。新增 `tests/test_intraday_monitor_service.py` 覆盖 ready+chase_risk 进入 rank-top-k、ready+wait_pullback 仍被挡、观察态日志口径。同步更新 `docs/system-runtime-walkthrough-v1.md` 与 `docs/main-system-vs-sandbox-drift-ledger.md`。README 未更新，因为这次属于盘中 final-buy 内部门控迁移，运行入口与配置项未变化。
- [测试] 跑完 4y `proxy_rank_topk_v1` soft-confirm 沙盒实验（北京时间 2026-05-07 13:39）：`src/services/intraday_replay_service.py` 新增 replay-only `entry_timing_statuses` allow-list，默认空值不改变冻结 confirmed-only 口径；实验在 `entry_watch_statuses=ready+confirmed` 后仅允许 5m timing 为 `favorable/neutral/chase_risk` 的候选进入 proxy 分排序，继续拦住 `wait_pullback`。新增 pro30/styleC30 soft-confirm 配置与 run，结果为 pro30 `78.48% / 864 trades`、styleC30 `49.49% / 875 trades`、双池合计 `63.99% / 1739 trades`，相比冻结 confirmed-only 双池 `54.31% / 1682 trades` 提升 `+9.68pp`，相比 ready 全放 `60.01% / 1801 trades` 也更稳；每日 entry 分布为零 entry `292/1046` 天、至少 1 笔 `754/1046` 天，最长零 entry 空窗仍为 `26` 个交易日。live final-buy 仍未迁移该实验口径。README 未更新，因为这次属于沙盒实验口径与本地 run 结果，迁移状态已同步到 `docs/main-system-vs-sandbox-drift-ledger.md`。
- [测试] 跑完 4y `proxy_rank_topk_v1` ready-entry 沙盒实验（北京时间 2026-05-07 13:06）：`src/services/intraday_replay_service.py` 新增 replay-only `entry_watch_statuses` 配置，默认仍为 `confirmed`，实验配置 `ready+confirmed` 仅用于量化 5m timing 是否过严；新增 pro30/styleC30 ready-entry 配置与 run，结果为 pro30 `102.76% / 893 trades`、styleC30 `17.26% / 908 trades`、双池合计 `60.01% / 1801 trades`，相比冻结 confirmed-only 双池 `54.31% / 1682 trades` 提升 `+5.71pp` 但 styleC30 明显走弱；每日 entry 分布从零 entry `299/1046` 天降至 `277/1046` 天，最长零 entry 空窗仍为 `26` 个交易日。live final-buy 仍保持 `confirmed + open + proxy_rank_topk_v1`，未放宽到 ready。README 未更新，因为这次属于沙盒实验口径与本地 run 结果，迁移状态已同步到 `docs/main-system-vs-sandbox-drift-ledger.md`。
- [改进] 盘中 60m/15m/5m 分钟线确认缓存改为进程级共享并补齐跨实例回归（北京时间 2026-05-07 13:06）：`src/services/intraday_timeframe_confirmation.py` 不再把分钟线缓存绑在每轮新建的 `DataFetcherManager` 上，而是在同一进程、同一交易日内跨 `StockAnalysisPipeline`/confirmation service 实例复用已扫过的 K 线，后续 watch scan 只批量刷新最近 3 根 bar，降低 TickFlow 重复整窗拉取与限流压力；跨交易日仍自动清空重建。新增 `tests/test_intraday_timeframe_confirmation.py` 覆盖跨 fetcher_manager 复用、tail refresh 与跨日 reset。README 未更新，因为这次属于盘中数据抓取稳定性修复，不改变用户运行入口。
- [修复] 盘中 final-buy 保留分钟线确认状态并在观察态日志直出 15m/5m 细节（北京时间 2026-05-07 12:23）：`src/services/intraday_monitor_service.py` 在 `resolve_trading_discipline()` 重建纪律快照后继续以当前 `intraday_timeframe_confirmation` 为准，避免 `watch_status/gate_status/gate_reason` 被默认纪律状态覆盖；观察态跳过日志现能稳定输出 `15m=<quality>`、`5m=<timing>`、`vol_ratio/dev_fast/recent_ret` 等字段，方便区分“正常被 5m 入场节奏筛掉”与真实的数据/推送链路问题。新增 `tests/test_intraday_monitor_service.py` 回归覆盖 ready 状态下的 5m 细节日志与确认状态保留。README 未更新，因为这次属于盘中 final-buy 可观测性与 live/sandbox parity 内部修复，迁移口径已同步到 `docs/main-system-vs-sandbox-drift-ledger.md`。
- [修复] Windows 后台服务 stdout/stderr 日志改为 UTF-8（北京时间 2026-05-07 08:10）：`scripts/service/start-dsa.ps1` 在启动 `python main.py --schedule --serve` 前显式设置 `PYTHONIOENCODING=utf-8` 与 `PYTHONUTF8=1`，避免 zh-CN Windows 下 `Start-Process -RedirectStandardOutput` 把 Python stdout 退化到 cp936/GBK，导致 `logs/service_stdout.log` / `logs/service_stderr.log` 用 UTF-8 打开出现整列中文乱码；Python 端 `RotatingFileHandler` 写出的 `logs/stock_analysis_*.log` 仍由代码侧 `encoding='utf-8'` 保证，不受影响。README 未更新，因为这次属于本地 Windows 服务启动脚本的编码修正。
- [文档] 将 rank-top-k 4y baseline 冻结为当前唯一默认沙盒基线（北京时间 2026-05-06 13:32）：新增 `data/baselines/dual_pool_rank_topk_v1_4y_to_20260430_20260506.json`，固化 long-only `54.31%` / overlay `70.8%`、双池 run/config 真源与 `proxy_rank_topk_v1` 冻参；`scripts/local_backtest_multiframe.py` 的 4y 默认 drift 对照现改读该 manifest，`data/bt_output_mf/summary_baseline_4y_to_20260430_proxy_rank_topk_v1.json` 同步回填 `baseline_manifest` 与新的 `frozen_expected_combined_return_pct=54.31`；`docs/main-system-vs-sandbox-drift-ledger.md`、`docs/system-runtime-walkthrough-v1.md` 与 `docs/baseline-factor-groups-v1.md` 现只把这份 rank manifest 视作当前真源，旧 `52.05/26.85/59.92` 基线降为历史档案。README 未更新，因为这次属于基线真源与迁移台账收口，详细信息已落在上述 manifest、运行文档与台账中。
- [修复] 盘中子账本推送金额改为按 25% 资本口袋口径计算（北京时间 2026-05-06 13:07）：`src/services/push_trade_action_service.py` 的买入建议不再直接用 `available_cash_to_buy × 25%`，而是优先按 `total_equity × single_position_limit_pct` 计算单笔目标金额，再与 `available_cash_to_buy`、`remaining_exposure_amount` 取最小值，和沙盒 `position_sizing_mode=compounding + tier_a/b_capital_pct=25` 的仓位语义重新对齐；`src/notification.py` 同步更新说明文案，新增 `tests/test_push_trade_action_service.py` 覆盖“25% 权益口袋”“80% 暴露上限约束”和 legacy 无 sizing 快照回退三条窄测。README 未更新，因为这次属于盘中推送仓位建议语义修正，信息已记录在 CHANGELOG、`docs/system-runtime-walkthrough-v1.md` 与 `docs/main-system-vs-sandbox-drift-ledger.md`。
- [修复] 盘中 watch scan 改为按墙钟 10 分钟边界对齐，并在观察态跳过日志中直出 resolved proxy 模式、`gate_reason` 与 15m/5m timing 细节（北京时间 2026-05-06 12:26）：`src/scheduler.py` 新增后台任务的墙钟对齐能力，`main.py` 仅对 `intraday_watch_scan` 打开该能力，避免服务在 08:23 启动后把整天扫描漂到 `09:34/09:44/...`；`src/services/intraday_monitor_service.py` 现会在每轮 watch scan 开始时记录当前 `push_mode` 与 `proxy_review`，并在 `watch=ready` / `gate!=open` 的观察态跳过日志中附带 `gate_reason`、15m 质量与 5m timing 指标，便于直接区分“rank 路径已生效但被 5m 入场节奏拦住”与真正的发送失败。README 未更新，因为这次属于盘中运行节拍与可观测性修复，信息已记录在 CHANGELOG、`docs/system-runtime-walkthrough-v1.md` 与 `docs/main-system-vs-sandbox-drift-ledger.md`。
- [chore] 记录本地主系统多头 final-buy `proxy_rank_topk_v1` 切换版本点 `local-2026.05.01-r1`，固化当前 `.env` 下 `INTRADAY_PROXY_REVIEW_MODE=auto` 且 `INTRADAY_SUB_BOOK_ENABLED=true`、`INTRADAY_STOP_MONITOR_ENABLED=true` 时自动解析到 `proxy_rank_topk_v1@55` 的本地回滚锚点（北京时间 2026-05-01 17:22）
- [新功能] 新增 `data/baselines/ablation_matrix_v2_rank_topk.json` 作为 rank-top-k 时代的消融矩阵骨架：把 `proxy_rank_topk_v1` 相对 baseline hard gate、`proxy_off`、`proxy_band_v1` 的 4y rule-only 对照独立成新矩阵，并为 cadence / max_hold / 双账本耦合排名等下一轮实验预留 gap 槽位，避免继续污染 hard55 时代的 v1 语义（北京时间 2026-05-02 13:39）
- [改进] 为 `ablation_matrix_v2_rank_topk` 补齐 G/H/I 三个 gap 的可跑资产（北京时间 2026-05-02 13:47）：新增 `scripts/build_replayfmt_union_root.py` 以合并 pro30/styleC30 replayfmt 根目录，新增 30m 节拍、nomh、coupled60 五份 4y 配置到 `data/bt_output_mf/configs_4y/`，并把 `src/services/intraday_replay_service.py` 调整为 `max_hold_trading_days<=0` 表示禁用 max_hold，便于 rank-top-k 口径干净表达 nomh 实验；`data/baselines/ablation_matrix_v2_rank_topk.json` 现同步记录 planned config / run 名和 coupled60 数据准备命令。README 未更新，因为这次属于本地沙盒实验资产与 replay 语义补齐，不改变主系统默认运行入口。
- [测试] 跑完 `ablation_matrix_v2_rank_topk` 的 G/H/I 三个 rank-top-k 槽位并回填结果（北京时间 2026-05-02 13:47）：30m 节拍对 pro30 明显变差（56.42% → 40.14%，-16.28pp），但对 styleC30 反而改善（52.19% → 59.74%，+7.54pp）；关闭 max_hold 会把 pro30 / styleC30 分别打到 -5.72% / -33.18%，确认 max_hold 仍是 rank-top-k 下的核心利润来源；把双账本独立 top-k 改成 coupled60 统一排名后，组合收益从 54.31% 降到 45.38%，说明当前 live 采用的 per-book independent top-k 仍优于单组合统一排序。同步更新 `data/baselines/ablation_matrix_v2_rank_topk.json` 与 `data/baselines/ablation_matrix_v2_rank_topk_availability.json`。
- [测试] 补齐 `ablation_matrix_v2_rank_topk` 在 2026-04-30 同窗下的 hard / proxy_off / proxy_band_v1 control，并新增 A-I 结果总表（北京时间 2026-05-02 13:47）：新增 4 份同窗 control 配置到 `data/bt_output_mf/configs_4y/`，跑出 pro30/styleC30 的 hard、off、band 同窗结果并回填到 `data/baselines/ablation_matrix_v2_rank_topk.json` 的 A-F 槽位；`data/baselines/ablation_matrix_v2_rank_topk_results.md` 现汇总 A-I 全部胜负与净差。结果上，A-F 六个 F4 槽位在 legacy 窗口和 4/30 同窗窗口里都由 rank_topk_v1 全胜，v2 当前 `open_gaps=[]`。
- [改进] 修正 `data/baselines/ablation_matrix_v1.json` 的当前仓库可用性标注：将已漂移且不再位于现有 `sandbox_runs` run_base 下的 legacy `ready` 槽位降级为 gap，仅保留当前可复核的 `4y pro30 rule-only vs proxy_off` 对照为 `ready`，并要求后续对 legacy run 先 relink 或补跑后再恢复结论位（北京时间 2026-05-02 13:38）
- [测试] 4y intraday replay 测试数据补齐到 2026-04-30（北京时间 2026-05-01 15:34）：`data/bt_cache_mf_baostock_rqpatch_20260425/` 的 60 股日线与 5m/15m/60m parquet 已从 2026-04-17 增量补到 2026-04-30，`data/bt_cache_mf_replayfmt_baostock_rqpatch_20260425/` 的 pro30/styleC30 replay csv.gz 同步重建，并新增 `data/bt_output_mf/configs_4y/replay_config_baostock_rqpatch_4y_to_20260430_{pro30,styleC30}.json` 供 4/30 窗口回放使用。README 未更新，因为这次属于本地沙盒测试数据与回放配置补齐，不改变运行入口或主系统默认行为。
- [改进] 盘中 watch scan 日志现区分“rule_only 候选”与“最终可推送买点”，并追加 atomic 推送汇总与 proxy 分数（北京时间 2026-04-27 10:28）：`src/core/pipeline.py` 不再把 `rule_only` 中间结果记录成最终买入结论，改为“候选完成（待最终门控）”；`src/services/intraday_monitor_service.py` 现会明确记录 `proxy_hard@55` 终审否决、`gate=open 且 watch=confirmed` 才算 sandbox-parity 最终买点的观察态跳过原因，并在观察态/最终买点日志中附带 post-confirmation `proxy_score` 与 `reason`，同时在每轮 atomic 扫描结束后输出候选数、终审否决数、观察态数、已持仓数等汇总，避免把“候选买入”误读为“本轮应当已推送”。README 未更新，因为这次属于盘中运行日志可观测性改进，信息已记录在 CHANGELOG 与运行日志中。
- [改进] 盘中 proxy_hard@55 否决日志现追加打分组成项（北京时间 2026-04-27 12:03）：`src/services/intraday_rule_only_analyzer.py` 现把 `trend_status` / `volume_status` 随 rule-only 元数据一起挂到结果上，`src/services/intraday_monitor_service.py` 在 post-confirmation proxy veto 日志中追加 `signal_score`、`normalized_score`、`trend_status`、`volume_status`、`quality_15m`、`timing_5m` 与 `bias_ma5`，方便区分“数据没拿到”与“已拿到但结构本身只值 50-54 分”的边界；同步补充 `tests/test_intraday_monitor_service.py` 回归断言。README 未更新，因为这次仍属于盘中调试可观测性增强，信息已记录在 CHANGELOG 与测试中。
- [改进] intraday replay 新增 `proxy_band_v1` 灰区门控烟测模式（北京时间 2026-04-27 12:49）：`src/services/intraday_rule_proxy_gate.py` 现新增 replay-only 的 `proxy_band_v1`，对 `model_proxy_min_score` 下方 1 分灰区执行“降级通过、低于灰区再拒绝”，`src/services/intraday_replay_service.py` 同步接入该模式用于替代 `proxy_hard@55` 的单点悬崖烟测；`tests/test_intraday_replay_service.py` 新增灰区降级 / 低于灰区拒绝 / replay 接受新模式三条回归断言。README 未更新，因为这次属于沙盒回放实验门控与烟测，不影响当前主系统默认行为。
- [改进] intraday replay 新增 `proxy_rank_topk_v1` 排序烟测模式（北京时间 2026-04-27 12:49）：`src/services/intraday_replay_service.py` 现支持在 confirmed 之后不再按 `proxy_hard@55` 一刀切 veto，而是先收集当前 decision tick 的候选，再按 `proxy_score` / `normalized_score` 排序，按由 `max_total_exposure_pct ÷ per_entry_capital_pct` 推导出的 top-k 上限依次尝试入场；`src/services/intraday_rule_proxy_gate.py` 为该模式改为“只打分不 veto”，`tests/test_intraday_replay_service.py` 同步补充 rank 模式、top-k 上限与 replay 接受路径的窄测。README 未更新，因为这次仍属于沙盒回放实验门控，不影响当前主系统默认行为。
- [改进] 主系统多头 final-buy 现接入 `proxy_rank_topk_v1` 子账本终排（北京时间 2026-05-01 16:23）：`src/services/intraday_monitor_service.py` 现会在开启 `INTRADAY_SUB_BOOK_ENABLED=true` 且 `INTRADAY_STOP_MONITOR_ENABLED=true` 的主系统多头链里，把同一轮已到 `confirmed + open` 的最终买点按子账本分组，再按 `proxy_score / normalized_score / priority` 排序，仅放行各自 top-k；同时保留 `INTRADAY_PROXY_REVIEW_MODE=auto|proxy_hard|proxy_rank_topk_v1|...` 与 `INTRADAY_PROXY_MIN_SCORE` 作为回滚/切换面，并在 atomic 汇总日志里新增 `rank抑制` 统计。同步更新 `src/config.py`、`src/core/config_registry.py`、`.env.example`、`tests/test_intraday_monitor_service.py`、`docs/main-system-vs-sandbox-drift-ledger.md` 与 `docs/system-runtime-walkthrough-v1.md`。README 未更新，因为这次属于盘中主链运行语义与详细配置边界调整，信息已落在上述运行文档与台账中。
- [新功能] RQData 统一特征底座新增 as-of daily views（北京时间 2026-04-26 23:22）：新增 `scripts/build_rqdata_asof_views.py`，基于本地 `labels/`、`liquidity/`、`fundamentals/`、`ownership/` 表生成 `views/fundamentals_asof_daily.parquet`、`views/ownership_asof_daily.parquet`、`views/feature_snapshot_daily.parquet` 与 `views/view_manifest.json`，把 PIT 财报、业绩预告、股东人数、大股东结构按 `披露日 <= 交易日` 收口到按交易日可消费的 snapshot。已对当前 60 支股票池、`2022-01-04 ~ 2026-04-17` 窗口完成正式生成，三张 views 各 62220 行。同步更新 `docs/rqdata-unified-data-foundation-plan-20260426.md`。README 未更新，因为这次属于专题数据底座消费层落地，信息已落在专题文档中。
- [新功能] RQData 统一特征底座补齐基本面层与筹码层事件表（北京时间 2026-04-26 23:02）：`scripts/export_rqdata_feature_store_phase1.py` 现新增 `fundamentals/pit_financials.parquet`、`fundamentals/performance_forecast.parquet`、`ownership/holder_number.parquet`、`ownership/main_shareholder.parquet` 四张事件表导出，PIT 财报按 `get_pit_financials_ex` 落地 disclosure-date/report-period 事件流，业绩预告按月度交易锚点去重收口历史公告，股东人数与大股东结构按披露日落地。已对当前 60 支股票池执行 `2022-01-04 ~ 2026-04-17` 正式导出，新增 `pit_financials` 2237 行、`performance_forecast` 737 行、`holder_number` 2217 行、`main_shareholder` 10946 行。同步更新 `docs/rqdata-unified-data-foundation-plan-20260426.md`。README 未更新，因为这次属于专题数据底座扩表与事件表落地，信息已落在专题文档中。
- [新功能] 新增 RQData Phase 1 统一特征底座导出脚本并完成首轮落表（北京时间 2026-04-26 22:17）：新增 `scripts/export_rqdata_feature_store_phase1.py`，把当前默认股票池对应的 `universe/`、`labels/`、`liquidity/` 三组表统一导出到 `data/rqdata_feature_store/`，覆盖行业、概念、ST、异常交易、换手率与股本字段，并写出 `manifests/feature_store_manifest.json`。已对 60 支股票执行 `2022-01-04 ~ 2026-04-17` 首轮正式导出，产出 `industry_daily` 62220 行、`concept_membership` 1561 行、`st_status_daily` 62220 行、`abnormal_stocks_daily` 239 行、`turnover_rate_daily` 62220 行、`shares_daily` 62220 行。同步更新 `docs/rqdata-unified-data-foundation-plan-20260426.md` 记录执行状态。README 未更新，因为这次属于专题数据底座落表与治理执行，信息已落在专题文档中。
- [文档] 新增 RQData 统一数据底座计划（北京时间 2026-04-26 21:44）：新增 `docs/rqdata-unified-data-foundation-plan-20260426.md`，把当前已落地的价格底座、尚未落表的行业/概念/换手率/财报/股东等专题数据，收口为 6 层统一目录（市场价格 / 主数据 / 标签 / 流动性 / 基本面 / 筹码）与分阶段推进计划，明确除价格层外大多数数据都应按低频事件表或日频表管理，不再散落下载。README 未更新，因为这次属于专题数据治理与落表设计，信息已落在专题文档中。
- [改进] 4y 冻结回测脚本支持临时覆写缓存根目录（北京时间 2026-04-25 19:38）：`scripts/local_backtest_multiframe.py` 新增 `--cache-root` / `--replay-fmt-root` / `--benchmark-cache-dir` 三个参数，允许在不覆盖既有 `data/bt_cache_mf` 与 `data/bt_cache_hedge` 的前提下，把 59.92 冻结窗口回放切到临时 RQData 缓存目录；`docs/ricequant-rqdata-rollout-20260423.md` 同步补充了用 RQData 底座复跑 4y 漂移检查的命令示例。README 未更新，因为这次属于专题回测与数据源验证流程，信息已落在专题文档中。
- [文档] 澄清 59.92 沙盒基线与主系统 final-buy 的对齐边界（北京时间 2026-04-25 00:26）：`docs/main-system-vs-sandbox-drift-ledger.md` 现补充 `data/baselines/overlay_feedback_4y_v2bearattackgate_r1_20260422.json` 作为已冻结的 4y overlay/hedge 基线真源，明确 `bear_attack + gate` / `expectancy_plus_hedge` 的 59.92% / -15.04% 属于对冲叠加层；同时把“主系统 final buy 已对齐”的表述收紧为只对齐 frozen 双池多头 entry 规则链（`confirmed + open + proxy_hard@55`），不等于带 overlay/hedge 的整套沙盒自动成交。
- [改进] RQData bulk 导出脚本新增 all_instruments universe 与前复权因子导出（北京时间 2026-04-25 19:12）：`scripts/download_rqdata_bulk.py` 现支持通过 `--instrument-types CS,ETF,INDX` 从米筐全量枚举个股/ETF/指数标的，支持无显式凭据时尝试复用本地登录态，并为股票/ETF 额外导出 `get_ex_factor()` 结果到 `meta/ex_factor/`，方便后续对齐同花顺前复权口径；`docs/ricequant-rqdata-rollout-20260423.md` 同步补充四年期日线与 5m/15m/60m 分钟线批量下载用法。
- [修复] 盘中 sandbox-parity 止损监控恢复读取统一实时行情对象的价格字段（北京时间 2026-04-24 13:32）：`src/services/intraday_stop_monitor_service.py` 之前把 `DataFetcherManager.get_realtime_quote()` 返回的 `UnifiedRealtimeQuote` 误当成 `dict` 处理，导致 stop monitor 在拿到实时报价后仍把 `current_price` 判空并静默跳过，动态止损/时间强退提醒无法发出；现改为同时兼容对象属性与字典字段读取，并新增 `tests/test_intraday_stop_monitor_service.py` 回归测试覆盖统一行情对象与 `last_price` 回退路径。
- [文档] 版本留痕规则新增北京时间精确时间要求（北京时间 2026-04-24 13:00）：`AGENTS.md`、`.github/copilot-instructions.md` 与 `.github/instructions/governance.instructions.md` 现在明确要求新写入 `docs/CHANGELOG.md` / `docs/local-version-history.md` 的条目带精确到分钟的时间戳；本次起按该格式执行，并继续保持扁平格式与精确 stage 的本地版本流约束。
- [改进] 盘中 60m/15m/5m 分钟线确认新增跨扫描滚动缓存（2026-04-24）：`src/services/intraday_timeframe_confirmation.py` 现在把分钟线缓存挂到共享 `fetcher_manager` 上，同一交易日内首次扫描仍按标的池批量预热完整窗口，后续扫描只按股票池批量补最近 3 根 bar 并滚动合并到既有 60m/15m/5m 窗口，避免每轮都整窗重拉；跨交易日会自动清空并重新预热，保持 fail-open 回退不变。新增 `tests/test_intraday_timeframe_confirmation.py` 烟测覆盖“第二轮只做 tail refresh”和“跨日自动 reset”两条行为。
- [修复] 盘中 watch scan 的 TickFlow 批量拉取链路补齐到分钟线与实时行情两侧（2026-04-24）：`src/services/intraday_monitor_service.py` 现在会在 atomic watch scan 开始时统一 warm up 60m/15m/5m 分钟线，`src/services/intraday_timeframe_confirmation.py` 复用批量缓存而不再对每个候选逐股逐周期拉取；同时参考 TickFlow `GET /v1/quotes` 官方文档，`data_provider/base.py` 现把实时行情预取接到 `TickFlowFetcher.batch_get_realtime_quotes()`，并通过 manager 级短 TTL cache 复用后续 `get_realtime_quote()`，减少 live watch scan 在 quote 与分钟线两侧的逐股请求和限流风险。
- [文档] 建立本地私有版本流治理（2026-04-23）：`AGENTS.md` 新增“每个完成任务本地 commit、绝不默认 push、脏工作树只精确 stage 当前任务文件”的长期规则；新增 `docs/local-version-history.md` 作为本地版本号与回退说明账本，后续每次需要留痕的任务都同步维护本文件与 `docs/CHANGELOG.md`。同时把 `CLAUDE.md` 的治理约束补成 Windows 兼容语义：优先使用软链接，权限受限时允许内容严格等于 `AGENTS.md` 的占位文件通过本地校验。
- [新功能] 新增可选 Ricequant RQData provider skeleton（2026-04-23）：`data_provider/rqdata_fetcher.py` 以默认关闭、动态 import、登录失败 fail-open 的方式接入米筐，先覆盖 A 股 / ETF 的前复权日线、分钟线与实时快照；`.env.example` 新增 `RQDATA_*` 配置示例，如需让实时优先走米筐可显式把 `rqdata` 放到 `REALTIME_SOURCE_PRIORITY` 首位；新增 `scripts/rqdata_smoke.py` 作为本地安装/登录/API 烟测脚本，另补 `docs/ricequant-rqdata-rollout-20260423.md` 记录“实时支持 + 默认前复权”结论、接入方式与四年期高 ROI 使用顺序。README 未更新，因为这次属于专题数据源接入与研究路线文档，信息已落在专题文档中。
- [修复] 主系统 final-buy parity 收口到冻结沙盒同源规则链（2026-04-23）：`src/services/intraday_monitor_service.py` 不再把 `IntradayOverlayPushGateService` 接到 live atomic 买入推送前，主系统 final buy 现只保留 `hunter_min_score=0.55 + timeframe confirmation + proxy_hard@55 + confirmed/open` 这条冻结沙盒同源规则链；同时 `run_intraday_position_monitor_once` 在 `INTRADAY_STOP_MONITOR_ENABLED=true` 且命中 `INTRADAY_SUB_BOOKS_JSON` 的账户上跳过 legacy 静态 `stop_loss_price/take_profit_price` 巡检，把 sandbox-parity 子账本的卖点统一交给 `src/services/intraday_stop_monitor_service.py`。本地 `.env` 同步默认关闭 `INTRADAY_OVERLAY_PUSH_GATE_ENABLED`，并明确 `INTRADAY_POSITION_MONITOR_INTERVAL_MINUTES=2` 仅表示卖点风控频率，不影响 10 分钟 watch scan 买点节拍。
- [修复] 盘中多周期确认恢复冻结基线的 `5m neutral` 口径（2026-04-23）：`src/services/intraday_timeframe_confirmation.py` 与 `src/services/intraday_replay_service.py` 现在在 `60m structure_ok=true`、`15m quality in {confirmed_breakout,pullback_ready,bear_trap_recovery}`、且 5m 无 session risk 时，把 `timing_5m=neutral` 也视为 `confirmed`，不再停在 `ready`。按当前主系统 overlay 参数重跑 4 年窗口后，raw replay 恢复到 `43.51% / 1651 trades / 489 wins`，overlay freeze-facing 产物恢复到 `59.92% / -15.04%`，与冻结 `bear_attack + gate` 基线重新对齐。
- [修复] 本地 4y wrapper 默认改为跟随当前主系统 overlay 配置（2026-04-23）：`scripts/local_backtest_multiframe.py` 现在通过 `src.config.get_config()` 读取当前 `.env` / 运行时里的 `INTRADAY_OVERLAY_*` 默认值，不再硬编码旧的 `v1/current/full/off`；同时 `summary_baseline_<window>.json` 在 `--window=4y` 下改为读取冻结 4y raw summary 的 `43.51%` 作为 `frozen_expected_combined_return_pct`，避免继续把 1y 的 `52.05%` 写进 4y 报告造成误读。
- [改进] 盘中 atomic watch 推送改为只在 `confirmed + open` 时发送最终买入指令，并把默认轮询节拍对齐到 10 分钟（2026-04-23）：`src/services/intraday_monitor_service.py` 在 sandbox-parity 模式下不再推送 pending/ready 观察态，只保留与沙盒 entry 等价的最终 buy；`src/notification.py` 的实操建议改为明确的 `买入/卖出 X 股 @ 限价 ≤Y（约 Z）`；`src/config.py`、`.env` 与 `.env.example` 将 `INTRADAY_WATCH_SCAN_INTERVAL_MINUTES` 默认值调整为 10，对齐 frozen baseline `decision_interval_bars=2` 的 10 分钟节拍。
- [改进] 回测反馈 PNG 现直接包含风险、风格与 Brinson 分析（2026-04-22）：`scripts/local_backtest_multiframe.py` 把已有报告数据里的 max drawdown / tracking error / rolling beta、行业平均暴露、以及 proxy Brinson 总效应与行业贡献直接画进 PNG，多看图就能先读完风险与归因摘要，不必再切换到 HTML/JSON 才能看到这三块内容。
- [修复] 4y overlay 冻结基线清单改为指向 overlay summary 产物（2026-04-22）：`scripts/local_backtest_multiframe.py` 现在额外生成 `overlay_feedback_baseline_<window>.json|png`，冻结 manifest 默认引用这组以选定 overlay 实验为主标题的产物；此前 `feedback_baseline_4y_v2bearattackgate_r1.png` 展示的是底层 replay baseline 的 43.51%，容易被误认为冻结 hedged baseline，本次已改为 `bear_attack + gate` 的 59.92% / -15.04%，并把原 replay 详细报告单独保留在 `replay_feedback_*` 字段下。
- [改进] 4y overlay feedback 增加冻结基线 manifest 与进度目录（2026-04-22）：新增 `data/baselines/overlay_feedback_4y_v2bearattackgate_r1_20260422.json`，把 `bear_attack + gate` 当前 hedge 方案冻结为 4y overlay 基线；同时按 copy-based 方式整理 `data/bt_output_mf/frozen_4y_progress_20260422/{current,history,artifacts}`，保留原始 `bt_output_mf` 产物位置不变，另附四方案对比图、gate 阈值扫描图与季度腿部拆解表，便于直接对比当前基线与历史变体的进步。
- [修复] 回测反馈 PNG 在 Windows 上增加中文字体回退（2026-04-22）：`scripts/local_backtest_multiframe.py` 绘制风格暴露与 Brinson 行业面板时，优先选择 `Microsoft YaHei` / `SimHei` 等常见 CJK 字体；在 matplotlib 默认 `DejaVu Sans` 缺字的环境里，不再把中文行业名渲染成方框或触发大批 glyph warning。
- [改进] overlay feedback PNG 升级为完整 12 格全量图（2026-04-23）：`scripts/local_backtest_multiframe.py` 现在把 overlay 选中路径（`expectancy_plus_hedge`）作为主股权曲线，调用与 baseline 同款的 `_plot_feedback_png`（6×2 共 12 面板）生成 `overlay_feedback_baseline_<window>.png`，涵盖归一化走势、回撤、月度热力图、Rolling Beta、年度收益、Top10 股票 PnL、出场理由、四方案对比、Risk Analysis（59.92% / -15.04% / Sharpe 0.976）、行业暴露、Brinson 总效应与行业贡献；废弃原先 2×2 四格 overlay 缩略图。每次生成还同步保存带日期后缀的存档副本（`*_YYYYMMDD.png`），后续重跑不覆盖历史 PNG。
- [改进] intraday replay summary 新增 live 风格的 watch 状态与消息统计（2026-04-23）：`src/services/intraday_replay_service.py` 现在在保留原有 `hunter_actionable / confirmation_passed / entries` 口径不变的同时，额外输出 `watch_status_counts`（`pending/ready/confirmed`）和经过 `proxy_hard@55 + 30 分钟冷却 + 状态跃迁` 近似后的 `watch_message_counts`，便于直接估算当前飞书链路在 4 年回放里会推多少条 pending / ready / confirmed，以及对应的最终 buy 等价次数。
- [文档] 新增 ETF 融券低风险执行清单（2026-04-22）：新增 `docs/etf-short-selling-checklist.md`，把“只做空不做多”的人工执行约束整理成一页 checklist，覆盖开户前、开仓前、持仓中、回补时、以及当前沙盒对冲结果对应的实盘边界。未同步英文版，因为这是本轮中文专题验证衍生的本地执行清单，当前仓库也没有对应的英文专题镜像文档。
- [改进] 回测反馈报告新增季度 attribution 表（2026-04-22）：`scripts/local_backtest_multiframe.py` 现在额外输出季度长腿/空头/借券费拆解，以及按季度统计的行业贡献和选股贡献，方便在 ETF 日线 proxy 条件下先做可追责的 long-short 归因，再等待更高频/更完整的数据源接入。
- [改进] 回测 overlay 新增条件化 weak 对冲门（2026-04-22）：`scripts/local_backtest_multiframe.py` 增加 `--overlay-hedge-gate-mode weak_expectancy_or_target` 以及 expectancy / target_long 两个阈值参数，仅在 weak 区间且多头端还不够防守时才保留 ETF 空头，默认关闭以保持旧行为；`src/services/portfolio_hedge_service.py` 同步新增可单测的 weak 门控函数。
- [改进] 组合对冲反馈层新增 `bear_only` 空头档位（2026-04-22）：`src/services/portfolio_hedge_service.py` 增加只在 `bear` 区间启用 offensive 强度空头、其余 regime 全部关闭空头的最小实验 profile，用于验证“保留熊市保护、尽量去掉 weak 区间上涨拖累”是否比 `bear_attack` 更接近长期收益目标；`scripts/local_backtest_multiframe.py` 同步开放 `--overlay-hedge-profile bear_only`。
- [改进] 组合对冲反馈层新增 `bear_attack` 空头档位（2026-04-22）：`src/services/portfolio_hedge_service.py` 新增最小实验 profile，规则为 `neutral_weak=0`、`weak` 保持 current、`bear` 提升到 offensive 档，用于验证“非熊市尽量不挂空、熊市再加强保护”是否比 `current` 更适合低风险执行；`scripts/local_backtest_multiframe.py` 同步开放 `--overlay-hedge-profile bear_attack`。
- [改进] 组合对冲反馈层追加最小参数化开关（2026-04-22）：`src/services/portfolio_hedge_service.py` 新增 `v2` regime 模式与 `offensive` / `max_defense` 空头档位表，`scripts/local_backtest_multiframe.py` 增加 `--overlay-regime-mode` / `--overlay-hedge-profile` / `--overlay-expectancy-mode` 三个分析层参数，默认仍保持旧行为 `v1 + current + full`。新增的 `defensive_only` 期望模式只在 `weak/bear` 下允许期望缩减多头，避免牛市/中性期被 expectancy 误伤；该改动仅影响回测反馈 overlay，不改 intraday replay 引擎与冻结 baseline 主链。
- [改进] 回测反馈导出新增 compact 结论页（2026-04-22）：`scripts/local_backtest_multiframe.py` 在原 `feedback_baseline_<window>.html` 全量报告外，追加生成 `feedback_baseline_<window>_compact.html`，只保留现有 PNG、overlay 四组实验对比、年度权衡和配置摘要，方便快速判断 v2/current/defensive_only 这类组合是否值得继续深入。README 未更新，因为这次属于专题回测反馈输出增强，信息落在脚本产物本身即可。
- [新功能] 基线回放包装脚本 `scripts/local_backtest_multiframe.py` 追加回测反馈层（2026-04-22）：在现有 1y/4y frozen-baseline replay 结束后，直接复用各子池 `summary.json + trades.csv` 生成组合级反馈产物 `data/bt_output_mf/feedback_baseline_<window>.json|png|html`，覆盖 realized equity / drawdown / yearly return / monthly heatmap / top symbols / exit reason / tier / proxy bucket 等 P0/P1 级诊断，不改 `IntradayReplayService` 引擎与冻参。当前限制已显式写入报告：权益曲线基于已实现盈亏，不含持仓期 MTM；beta、Brinson、风格暴露等仍需日级持仓和基准时序持久化后再补。README 未更新，因为这次属于专题回测反馈能力，信息落在脚本输出与反馈报告本身即可。
- [新功能] 本地 baostock 日频离线回测脚本 `scripts/local_backtest_jq_strategy.py`（2026-04-22）：绕过聚宽 Web 沙盒的数据/超时/移植偏差，在冻结双池（pro30+styleC30 共 60 只）上用 baostock 前复权日线直接本地回测 v1.2 A1/A2/A3 三个变种 + naive_momentum_weekly 基线，输出 `data/bt_output/{stats.csv, trades_*.csv, equity.png, equity.html}`（matplotlib 双面板 + plotly 交互）。初次运行需 `--download` 拉 61 个 parquet（60 股票 + sh.000300 基准）到 `data/bt_cache/*.parquet` 约 3 分钟，后续运行 ~30 秒。成本模型对齐沙盒：买佣 3bp / 卖佣 3bp / 卖方印花税 10bp / 滑点 20bp / 最低佣金 ¥5 / 100 股整手；风控对齐 intraday 基线：`HARD_STOP_PCT=-0.02`、`BREAKEVEN_PCT=0.035`、`LOCK_LV1(0.05→0.01)`、`LOCK_LV2(0.10→0.03)`、`MAX_HOLD_DAYS=8`；组合侧 `INITIAL_CASH=180000 / TOP_N=20 / MAX_EXPOSURE=0.80 / PROXY_MIN_SCORE=55`。**关键发现**：(a) 2020-01-01~2025-12-31 长窗口下四变种全部深亏（naive -46.49% / A1 -46.15% / A2 -41.55% / A3 -48.68%）vs HS300 +11.50%，最大回撤 -55%~-64%；(b) 2024-01-01~2025-12-31 短窗口下 A3 +4.28% 为唯一正收益、A1 -2.69% / A2 -4.82% / naive -9.10% vs HS300 +36.72%，策略间排序与长窗口完全不同。**根因（两条）**：(1) `tight_minus2`(-2% hard_stop) + `max_hold=8` 是 5m intraday 频率下为 `data/baselines/dual_pool_52pct_20260418.json` 基线冻参设计，在日频 K 线上 -2% 属正常噪音、每次下跌都被触发打回平，8 日强平早于任何周频调仓周期；(2) 60 股池在 2026-04 按"近 1 年表现"冻结入池，反推到 2020-2025 含 2021Q4~2024Q3 深熊段，动量 top20 在这段反复"接飞刀"。**定位**：**这不是聚宽数据的锅，也不是移植偏差**——聚宽 A2 回测 -32.43%、本仓同策略 -41.55% 差额（~9pp）可归因于成本模型和选股顺序微差，两者方向一致：A1/A2/A3 现有日频参数组合在含熊市窗口必亏。本仓 intraday baseline +52.05% 的语境是 **5m 频率 + 2025-11-03~2026-04-17 单边上涨 5.5 个月**，参数跨频率/跨周期不可直接复用。脚本**独立不 import `src/` / `data_provider/`**，首次只动 `data/bt_cache/` 和 `data/bt_output/`；无 CI 影响。**后续建议**（待用户确认）：放宽风控参数（hard_stop→-5%、max_hold→20、去 lock）重跑 + 加 F1 regime OR gate 复刻 + 成本表敏感性扫，再决定是否投入 regime-aware 版本。
- [新功能] 聚宽多因子策略 v1.1 -> v1.2 三段移植 A1/A2/A3 + 离线烟测（2026-04-21）：v1.1 回测结果 -18.70% / 基准 -6.28% / 现金占比 88.56% 暴露三个根因（F1 AND 过严导致长期空仓、F3 追涨与 F4 买跌方向冲突被线性 rank 融合抹平、`docs/baseline-factor-groups-v1.md` Phase 1-A 观察的 proxy_hard 带状非单调结构完全缺失、`bias_ma5` 惩罚缺失）。按用户要求一次性交付三个递进版本：(A1) `docs/joinquant/dsa_multi_factor_strategy_v1_2_A1.py` 只改选股打分与 F1 regime——`compute_signal_score_daily` 把 F3_rank+F4_rank 线性融合替换为单一 0-100 `signal_score` 后经 `banded_weight` 非单调映射（<55→0 / 55-65→0-1.0 / 65-70→1.0 平台 / 70-75→缓降到 0.3 / 75-85→降到 0 / ≥85→-0.2），内联 `intraday_rule_proxy_gate` 日频可测子项（trend 五态 / volume 四态 / breakout / pullback_ready / `bias_ma5` >0.04 -2 / >0.06 -4），F1 AND 改 OR（close>MA120 OR MA20 20d slope>0）把 bull 比例从 ~12% 打开到 40-50%；调度仍周频。(A2) `docs/joinquant/dsa_multi_factor_strategy_v1_2_A2.py` 保留 A1 打分，把调度从周频改日频——`run_daily('9:00')` refresh、`run_daily('14:30')` rebalance、`risk_check` 从 14:50 单点扩展到 `[10:30, 13:00, 14:30, 14:55]` 四时段，加 turnover cap（每日最多买 5 卖 5、入场后至少持 2 个交易日才允许被非强制换仓踢出），`max_hold` 限定 14:55 触发。(A3) `docs/joinquant/dsa_multi_factor_strategy_v1_2_A3.py` 保留 A2 调度，把打分严格对齐 `src/services/intraday_rule_proxy_gate.py::IntradayRuleProxyGate.compute_score` 公式——日频代理 `signal_score` 按动量(±25)+斜率(±10)+20日区间位置(+10)+波动惩罚(+2/-5) 合成 0-100，最终 `proxy_score = signal_score*0.8 + trend(五态 含强势空头-6) + volume(四态) + quality(三态优先级 breakout+4>bear_trap+2>pullback_ready+1) + timing(3日连涨+MA5斜率正+2) + bias_ma5(两档)`，用 `proxy_hard @ min_score=55` 硬否决门而非带状权重（对齐冻结参数 `model_proxy_min_score=55`）。新增 `scripts/smoke_jq_strategy_factors.py` 离线烟测（30 只合成票 × 60 日 × 6 档位 strong_up/mild_up/pullback/sideways/downtrend/exhausted），覆盖 4 项断言：(T1) `banded_weight` 非单调——[40/50/55] band=0、[65/67/70] band=1.0 峰值、[73/78/83] 缓降到 0.06、[88/95] band=-0.2 反向；(T2) `bias_ma5` 惩罚——构造 bias=0.002 CALM 与 bias=0.070 BIAS 两票，A1 BIAS score=88 经带状 reverse 到 band=-0.2、A3 BIAS score=87.47 被 `-4 bias` 扣减但动量补偿后仍 ≥55；(T3) A1 vs A3 top10 差异 symmetric_diff=14（完全不重合），A3 hard gate 对下跌段 S022-S025 全部 <55 过滤；(T4) 信息性指标——A3 在"尾部抛物线"合成票上 avg=86.52 > strong_up avg=70.33，暴露 A3 只靠 `-4 bias` 抑制不足、A1 的带状 reverse 在超买场景更保守，作为 JQ 回测对照观察点。三文件 `from jqdata import *` 仅在聚宽 Web 沙盒可用，本地只跑纯 pandas 烟测。**风险点**：A3 与 A1 在"尾部抛物线/极端超买"上方向不同，JQ 实盘回测需同时提交三个版本对照；`pyproject.toml` 未改，不影响 CI。
- [修复] 聚宽多因子策略 v1 -> v1.1（2026-04-21）：`docs/joinquant/dsa_multi_factor_strategy_v1.py` 的 v1 版调用了不存在的 `get_factor_values(context, [Factor()...], codes)`，导致 `rebalance()` 每周都走 except 分支直接 return，整个回测期从未下单，用户看到的"策略 0.00% / 基准 -6.28% / 超额 +6.70%"本质是空仓拿现金，曲线 +50% 是 alpha 而非净值。v1.1 删除自定义 `Factor` 子类，F3/F4 改为用 `get_price` 批量拉 60 日 OHLCV 在 pandas 内联计算并做 pivot + rolling；F2 行业收益从逐行业 `get_price` 改为一次批量 + pivot 降低 API 调用；`refresh_regime_and_universe` / `rebalance` / `risk_check` 关键节点加 `log.info([F1]/[F2]/[REBAL]/[F6])` 方便回测后核对实际调仓。对齐口径与 v1 一致，未改冻结的 5 alpha + 1 risk 语义。
- [文档] 聚宽多因子策略移植方案 v1（2026-04-21）：新增 `docs/joinquant/multi-factor-porting-plan-v1-20260421.md` 与 `docs/joinquant/dsa_multi_factor_strategy_v1.py`。方案明确聚宽回测引擎为 Web 沙盒（本地不可用），本地 baostock 口径与聚宽独立；按 `docs/baseline-factor-groups-v1.md` 冻结的 5 alpha + 1 risk 做映射（F1 HS300 regime 乘性开关 / F2 申万一级行业 top5 周频刷新 + 整窗口不做动态换池 / F3 日频代理含 MA 排列+斜率+距高点+量能比 4 子项 / F4 日频代理含 RSI14+close/MA20+20d 区间位置 / F6 tight_minus2 + max_hold=8 放在 `run_daily(14:50)` 巡检 / R1 固化 top_n=20、max_exposure=0.80、score_min_percentile=0.55），显式列出 v1 保真度缺口（5m 量价降维为日频量能、proxy_hard 非单调性未复刻、-2% 按 close-to-close 次日开盘补）与 v2/v3 路线图（v2 分钟频、v3 stock_margin 双边对冲）。草稿脚本可直接粘贴到聚宽 Web 回测编辑器；仅新增外部文档与脚本，不 import 本仓模块、不改 `src/` / `data_provider/` / `.env.example`。
- [修复] 盘中分钟线确认新增 Efinance/Akshare 双重回退，降低 60m/15m/5m 因单一 provider 失败而直接 unavailable 的概率（北京时间 2026-05-08 12:49）：`data_provider/efinance_fetcher.py` 新增基于 Eastmoney `ef.stock.get_quote_history(klt=1/5/15/30/60)` 的分钟线接口，`data_provider/akshare_fetcher.py` 新增基于 `ak.stock_zh_a_hist_min_em()` 的分钟线接口；`DataFetcherManager.get_intraday_data()` 在 TickFlow 失败后现可继续沿现有优先级回退到 RQData、Efinance、Akshare 分钟 K 线，不改变 `src/services/intraday_timeframe_confirmation.py` 的 `ready/confirmed` 判定口径，只补厚 live confirmation 的数据可用性。新增 `tests/test_tickflow_market_review_fallback.py` 与 `tests/test_fetcher_logging.py` 的分钟线窄测。README 未更新，因为这次属于盘中数据源 fallback 稳定性修复，不涉及运行入口、配置项或用户操作说明。
- [修复] 盘中分钟线确认现可用实时行情刷新当前 5m/15m/60m bucket（北京时间 2026-05-08 13:09）：`src/services/intraday_timeframe_confirmation.py` 在保留 TickFlow/RQData/Efinance/Akshare 分钟 K 线主链不变的前提下，新增“当前 bar 刷新”薄层：若分钟线已拿到历史窗口，则在 live confirm 时按交易时段 bucket 对齐当前 5m/15m/60m，调用 `DataFetcherManager.get_realtime_quote()` 将最新 `price/volume/amount` 覆盖进当前 bucket，并把 `periods.source` 标记为 `...+realtime:<source>`，从而让已在 `.env` 中开启的腾讯/新浪实时源真正参与最终分钟线确认。新增 `tests/test_intraday_timeframe_confirmation.py` 窄测覆盖 realtime quote 刷新当前 5m bar 且保留 5m unavailable 降级语义。README 未更新，因为这次属于盘中 confirmation 数据可用性补强，不涉及运行入口或新增配置键。
- [改进] 盘中重启时 watch scan 现会立即补跑一轮，观察态日志同步补全 confirmation/source 明细（北京时间 2026-05-08 13:38）：`main.py` 会在存在处于连续竞价时段的市场时，把 `intraday_watch_scan` 后台任务注册为 `run_immediately=true`，并在 schedule 模式下 `scheduled_stock_codes=None` 时回退到最新 `config.stock_list` 做市场时段判断，避免服务在 09:xx/13:xx 日内重启后空等到下一个 10 分钟边界；`src/services/intraday_monitor_service.py` 的 observe-only 调试现会额外打印 `confirm_status/confirm_watch/confirm_gate`、`15m/5m` 结论，以及 `60m/15m/5m` 的 rows/source/error，便于立刻区分“最终买点没满足”与“分钟线字段缺失/来源异常”。新增 `tests/test_intraday_monitor_service.py` 与 `tests/test_main_schedule_mode.py` 窄测。README 未更新，因为这次不涉及新增配置键或运行入口，只是 live 调度与诊断信息补强。
- [修复] 盘中分钟线确认的 60m 现按跨日历史窗口补齐，watch scan 盘前会自检前一交易日分钟线可用性（北京时间 2026-05-08 14:20）：`src/services/intraday_timeframe_confirmation.py` 在 live confirmation 且 `current_time` 已知时，若 60m 缓存为空或不足最小样本，会改用“上一完成交易日 -> 当前自然日”的历史窗口重拉 60m，而不再把 TickFlow 当日内 4 根 60m 直接判成 `insufficient_rows<8>`；`src/services/intraday_monitor_service.py` 同时在盘前窗口增加一次性“前一交易日分钟线可用性自检”，并把 `confirm_status=unavailable` 时原先误导性的 `15m=missing/5m=missing` 改为 `not_evaluated`。`data_provider/base.py`、`data_provider/rqdata_fetcher.py`、`data_provider/efinance_fetcher.py` 与 `data_provider/akshare_fetcher.py` 同步补齐历史分钟线日期区间透传，确保 TickFlow 失败时 fallback 仍可走跨日窗口。新增 `tests/test_intraday_timeframe_confirmation.py` 与 `tests/test_intraday_monitor_service.py` 窄测。README 未更新，因为这次属于盘中分钟线确认与运行诊断修复，不改变运行入口或新增用户配置项。

- [新功能] 冻结双池纯规则基线 manifest：新增 `data/baselines/dual_pool_52pct_20260418.json`（1y TickFlow，pro30_half `dual_pool_v1_pro30_half` + styleC30_half `dual_pool_v2_styleC30_half`，合计 +52.05% / +93,688.17，期望容差 0.05pp/1元）与 `data/baselines/dual_pool_2024_27pct_20260419.json`（2024 Baostock OOS，`baostock_2024_pro30` + `baostock_2024_styleC30`，合计 +26.85% / +48,330.21），字段登记 run_dir、配置、数据集、期望收益/PnL/初始资金、冻参（`hunter_min_score=0.55 / tight_minus2 / max_hold=8 / decision_interval_bars=2 / model_review_mode=proxy_hard / model_proxy_min_score=55 / tier 25/25 / max_exposure 80`）、`is_default_production=false`、以及“proxy_hard 是确定性代理门而非真实 LLM 调用”的澄清。
- [新功能] 基线因子解耦脚本：新增 `scripts/decompose_baseline_factors.py`，读 manifest → 三方互证（manifest 期望 vs summary.json vs trades.csv 重算，差异超容差即 `--strict` 返回 2）→ 输出组合层合并收益/回撤/胜率、per-pool tier/proxy 占比、per-symbol pnl/集中度（top10）、exit_reason 拆解（`quant_stop` / `max_hold` 计数、累计 pnl、胜率）、hold_days 分布、月度 pnl、`proxy_score` 分位，仅读不改。烟测（`--strict`）：52.05% 基线 combined_ret=52.049 / max_dd=-3.6% / win=36.53% / top10 利润份额 72.68% / max_hold 笔数占比 24.82% 贡献 +159,246，quant_stop 占比 75.18% 贡献 -65,558；2024 基线 combined_ret=26.8501 / max_dd=-7.92% / win=30.99% / top10 利润份额 76.78% / max_hold 笔数占比 18.64% 贡献 +115,836，quant_stop 占比 81.36% 贡献 -67,506；两套均 overall_pass=True。报告产物 `data/baselines/report_dual_pool_52pct_20260418.json` 与 `report_dual_pool_2024_27pct_20260419.json`。注：本脚本按 `entry_time` 合并双池得到的 combined_max_drawdown 比 CHANGELOG 早前记录的 -2.48%（按月度子窗口最差）更严，属方法差异不是数据漂移。
- [文档] 双池纯规则基线因子组 v1：新增 `docs/baseline-factor-groups-v1.md`，按用户确认口径将基线解释维度锁定为 6 alpha + 1 risk（F1 市场状态 / F2 板块强弱 / F3 趋势完整性 含并入的量价确认 / F4 回调质量 含 proxy_hard / F5 已并入 F3 / F6 持仓衰退 含 tight_minus2+max_hold / R1 独立风控参数），每个因子给出现有代码挂接点（`hunter_service.py` / `intraday_timeframe_confirmation.py` / `_compute_model_proxy_score` / `intraday_stop_monitor_service.py` 等）、基线数据支点与消融对照配置候选；声明 F2 本轮静态池、F1 regime 需外部指数对齐本轮不做、R1 本轮不做敏感性归因，作为 Phase 1 唯一口径来源。
- [测试] Phase 1-A 因子分桶烟测：`scripts/decompose_baseline_factors.py` 增加 F4 `proxy_score` 五桶（55-60/60-65/65-70/70-75/75-100）与 F6 `exit_reason × hold_days` 四桶（0-1d/2-3d/4-7d/8d+）归因字段 `f4_proxy_score_buckets` / `f6_exit_hold_buckets`，`--strict` 重跑两基线仍 `overall_pass=True`。关键信号：(a) F4 非单调——52.05% 基线 `[60,65)` 贡献 +66,824 / `[65,70)` 贡献 +26,154，而 `[75,100)` 6 笔累计 -1,122，2024 基线 `[70,75)` -2,851 / `[75,100)` -3,895，说明 proxy_score 是“中段正、高段反向”的带状因子而非越高越好；(b) F6 profit 来源高度集中——52.05% 基线 `max_hold × 8d+` 101 笔贡献 +156,333 胜率 85.15%，2024 基线 `max_hold × 8d+` 75 笔贡献 +116,278 胜率 96.00%；`quant_stop × 0-1d` 两基线分别吞 -45,015 / -43,947 胜率 9% 和 6.7%，利润-亏损结构被 8d+ max_hold 与首日 quant_stop 两端完全解释。报告产物仍落在 `data/baselines/report_dual_pool_{52pct_20260418,2024_27pct_20260419}.json`，未改业务代码。
- [新功能] Phase 1-B/1-C 基线假设表：新增 `scripts/build_hypothesis_table.py`，从两份 `report_dual_pool_*.json` 自动汇总成 `data/baselines/hypothesis_table_v1.json` 与 `docs/baseline-hypothesis-v1.md`，按 F1..F6+R1 各给一句话假设与跨基线证据数字（含 top10 利润份额 72.68%/76.78%、F4 [60,65) / [65,70) 正贡献 vs ≥75 反向、F6 max_hold×8d+ 与 quant_stop×0-1d 数字）。只读脚本，不跑 replay。
- [新功能] Phase 2-A 消融矩阵规格：新增 `data/baselines/ablation_matrix_v1.json`（9 个槽：双池 vs 单池、tight_minus2 on/off、max_hold=8 vs nomh、max_hold 扫 10/12/15、proxy 阈值 45→75 扫描、10m vs 30m 节拍、proxy 全关、2024 regime 对齐、tier 25/25 gap 标注）+ `scripts/validate_ablation_matrix.py` 可用性烟测，读每个 slot 的 `sandbox_runs/summary.json` 校验 existence，`--strict` 全绿；仅引用既有 run，不复跑。产物 `data/baselines/ablation_matrix_availability_v1.json`。
- [文档] Phase 2-B 盘中去 LLM 目标架构：新增 `docs/intraday-rule-only-migration-plan-v1.md`，给出组件所有权表（Hunter / TimeframeConfirmation / `_compute_model_proxy_score` / sub_book_router 模块函数 / stop_monitor 模块函数 / LLMVeto+LocalReview 默认关 / Daily Review 保留为唯一 LLM 入口）、沙盒→生产语义对齐表（股票池 / 子账本 / 资金隔离 / 决策节拍 / 推送契约 / history 落库）、最小必要增量（抽出 `IntradayRuleProxyGate` + `INTRADAY_DISABLE_LLM_PATH` env）。新增 `scripts/validate_migration_plan.py` 对链接路径与被引用符号做 grep 级烟测，全绿。
- [新功能] Phase 3 Wave 1 抽出 `IntradayRuleProxyGate`：新增 `src/services/intraday_rule_proxy_gate.py`（`compute_score` + `evaluate(mode, min_score)` 返回 `RuleProxyGateResult`），把 `src/services/intraday_replay_service._compute_model_proxy_score` 的评分逻辑外移；replay 函数改为薄 facade 透传。新增 `scripts/smoke_rule_proxy_gate_parity.py` 跑 70000 样本交叉对比 legacy 与新 gate 0 mismatches；重跑 `scripts/decompose_baseline_factors.py --strict` 两基线仍 `overall_pass=True`，冻结参数与数值未变。
- [新功能] Phase 3 Wave 1 盘中去 LLM 开关：新增 env `INTRADAY_DISABLE_LLM_PATH`（默认 true）。开启后 `src/services/intraday_monitor_service._prefilter_intraday_watch_candidates` 不再实例化 `IntradayLocalReviewService` 与 `IntradayLLMVetoService`，盘中链路仅保留 Hunter + 多周期确认 + `IntradayRuleProxyGate` + stop monitor，每日复盘 LLM 不受影响。新增 `scripts/smoke_intraday_disable_llm_path.py` 烟测 10 组 env 取值（None/空/true/TRUE/1/yes/false/FALSE/0/no）解析全绿；`.env.example` 同步补充该开关文案。本地 `.env` 显式写入 `INTRADAY_DISABLE_LLM_PATH=true`。
- [新功能] Phase 3 Wave 2 `IntradayRuleExecutionGate`：新增 `src/services/intraday_rule_execution_gate.py`，以 `RuleExecutionGateConfig`（默认 `hunter_min_score=0.55` / `proxy_mode=proxy_hard` / `proxy_min_score=55`）把 `IntradayHunterService` + `IntradayRuleProxyGate` 封装成单一 `evaluate()` 入口，返回 `RuleExecutionDecision(passed, reason, stage_failed, hunter_decision, proxy_result)`。仅作为预筛阶段的规则链出口；多周期确认（post-analysis）与 sizing（push_trade_action_service + sub_book_router）保持在原位不重复。本 wave 仅抽出封装、**未改动** `_prefilter_intraday_watch_candidates` 现有调用顺序，等用户显式要求再接管。新增 `scripts/smoke_rule_execution_gate.py` 覆盖 4 场景（强多头通过、弱 hunter 被 hunter 阶段拒绝、sell_side 被 side gate 拒、mid-score 若通过 hunter 则应被 proxy 拒）全绿。
- [测试] Phase 3 Wave 3 离线 live kill-switch 烟测：新增 `scripts/smoke_live_llm_path_killed.py`，用 `unittest.mock.patch` 把 `IntradayLocalReviewService` / `IntradayLLMVetoService` 改成"被实例化就抛 AssertionError"，再把 `_prefilter_intraday_watch_candidates` 喂假 pipeline + hunter 友好 fact bundle 跑两次：env=true 时 2/2 股票通过且两条 LLM 构造器均**未**被调用，并看到"跳过本地 8B 复审"/"跳过 LLM 否决门" info log；env=false 时 LocalReview 构造器被触发（AssertionError），证实 switch=false 分支依然可达 LLM 路径，kill-switch 不是死代码。
- [测试] 修复 `test_watch_scan_local_review_only_keeps_full_review_candidates`：Wave 1 引入的 `INTRADAY_DISABLE_LLM_PATH=true` 默认值会跳过 LocalReview 分支，使本地复审专属路径被 kill-switch 屏蔽；用 `patch.dict(os.environ, {"INTRADAY_DISABLE_LLM_PATH": "false"}, clear=False)` 显式走开关关闭分支，并为 `local_review_service.evaluate.side_effect` 两条 mock 字典补齐 `signal_side="buy"` 以匹配当前 `_is_buy_full_review_candidate` helper（需要 `signal_side=buy` **且** `escalate_to_full_analysis=True` 才升级）。仅改测试 fixture，未改 production code。
- [改进] Phase 3 Wave 4 准备：`RuleExecutionGateConfig` 增加 `skip_proxy: bool = False` 字段，`IntradayRuleExecutionGate.evaluate()` 在 hunter 阶段通过后若 `skip_proxy=True` 即短路返回 `passed=True reason=hunter_passed_proxy_skipped`，用于后续 live prefilter 接入（prefilter 时 quality_15m/timing_5m 尚不可得，跑 proxy 会误拒）。默认值 False 保持 replay 路径完全等价。Wave 2 原烟测（strong_bullish / weak_hunter / sell_side / mid_score）全绿；两基线 `decompose_baseline_factors.py --strict` `overall_pass=True` 不变。**未**接入 `_prefilter_intraday_watch_candidates`。
- [测试] Phase 3 Wave 4 parity 烟测：新增 `scripts/smoke_rule_execution_gate_parity.py`，对 7 组合成 fact bundle（强多头买 / 中多头买 / 弱震荡 / 卖方拒 / 中分买 / 超买买 / 低分买）对比 live prefilter 当前判据（`escalate_to_review + signal_side==buy`）与 `IntradayRuleExecutionGate(skip_proxy=True).evaluate().passed`（`actionable + _is_buy_side`）选出的 code 集，结果 4/7 被双方一致 PICKED、3/7 一致 skipped、both-only/live-only/gate-only 差集均为 0，证明两条路径在本合成数据集上的候选集**完全一致**；该烟测为未来把 prefilter 切换到 RuleExecutionGate 提供了 up-front 行为证据，避免上线才发现判据漂移。
- [文档] `docs/baseline-factor-groups-v1.md` 冻结 v1 口径：按 2026-04-20 用户确认把"待确认"清单改为决议，结构从 6+1 收敛为 **5 alpha + 1 risk**（F5 量价并入 F3 5m 子层；proxy_hard 归入 F4；tight_minus2/max_hold 合并到 F6；F2 整窗口冻结不做动态换池；R1 仅做参数快照，不做敏感性/pnl 归因），并补 §8 与 Phase 1-A/1-B/1-C 实施状态的映射。仅文档，未改代码；两基线 `scripts/decompose_baseline_factors.py --strict` 复跑 `EXIT=0`。
- [文档] `docs/system-runtime-walkthrough-v1.md` 刷新到 Wave 5 口径：把"当前盘中链路还没有做到完全不调 LLM"修正为"默认环境下完全不调 LLM"，§5 重写三层架构（Rule Execution Gate 预筛 / rule_only AnalysisResult 合成 / 推送前 proxy_hard@55 最终否决），§7 Wave 表新增 Wave 5 行并把 Wave 2/4 状态从"❌ 尚未接入"改为"✅ 已接入"，§8 自检矩阵补 `scripts/smoke_intraday_rule_only_path.py` 与 `pytest tests/test_intraday_monitor_service.py` 12 passed 两行，新增 §10「慢牛情形下是否能做到正收益」评估（结论：正收益可期但被 tight_minus2 + max_hold=8 + 固定池结构性锁住，预期落在基线 OOS +20%~+40% 区间，极端单边慢牛会跑输指数，慢牛转震荡反而放大优势）。仅文档，未改代码。
- [文档] 新增 `docs/long-short-hedge-sandbox-plan-v1-20260421.md`：把 `docs/Plan.md` V3 多空组合策略稿在沙盒里的工程落地路径固化为 Phase A-E 五期 MVP（数据接入 / Regime+HedgePosition 工具模块 / EOD 对冲钩子 / A/B/C 三组对比 / 借券成本 6-10% 敏感性），锁定 2026-04-21 用户拍板的工程参数（8% 先过方向、regime 最简版仅用 510300 MA60 + 20 日涨跌幅、广度/漂移/beta 等高级因子 V1 不做、期权推至 V2），给出每期 Go/no-go 门槛、明确不做项清单、与主系统的边界（V1 完全不影响推送链路）与前置条件（2026-04-21 推送刷屏修复需先观察 1-2 交易日稳定）。仅文档，未改代码。
- [修复] 盘中 watchlist 已持仓抑制改为读子账本路由的账户快照：`src/services/intraday_monitor_service._push_intraday_watch_atomic_alerts` 的 sandbox-parity 买入抑制分支此前固定调 `load_push_portfolio_snapshot()`（默认 `account_id=2`），在 `INTRADAY_SUB_BOOK_ENABLED=true` 场景下即使股票已在 `pro30_book` / `styleC30_book` 持仓也读不到，导致 2026-04-21 盘中出现 `601138 / 002241 / 300454` 等股票明明已在对应子账本持仓却仍被推 `action=buy` 的刷屏事故（当日下午 2 分钟内 13 条不同股票 buy 推送）。修复后沿用 `notification._compose_trade_action_block` 同款路由：先 `resolve_sub_book_for(result.code, sub_books=cfg.intraday_sub_books)` 找到该股的账本 `account_id`，再拉对应 snapshot 判定 `_find_position_shares`，未命中子账本才回退 `DEFAULT_PUSH_ACCOUNT_ID=2`；路由失败 fail-open 不阻断推送。离线回放当日 13 条推送：`601138/002241/300454` 正确被抑制，其余 10 条继续通过。
- [修复] 盘中 watchlist 新增组合层 exposure cap（沙盒 `max_total_exposure_pct=80` 冻结基线对齐）：`src/services/intraday_monitor_service._push_intraday_watch_atomic_alerts` 在已持仓抑制之后、多周期确认之前，对路由到的子账本快照判定 `total_market_value >= total_equity × 80%` 时直接拒入买入推送并记录日志。这道闸对应沙盒 `intraday_replay_service.py` 从 ~1000 confirm → 数百 entries 的最终降维；主系统此前完全没有这一层，导致 watchlist 在子账本接近满仓时仍然刷屏推送。当前 `pro30_book` invested≈38.9% / `styleC30_book`≈42.1% 未达上限，cap 今日不触发，但在连续成交后会自动起防护作用。同用路由后的 snapshot，复用已持仓判定，不新增一次 DB 查询。
- [修复] 盘中持仓风控提醒不再在拿不到实时行情时回退使用组合快照 `last_price` 做止损/止盈判定；`src/services/intraday_monitor_service.py::_resolve_position_price` 现改为 fail-closed，缺少 live quote 时直接跳过本轮阈值判断并记录日志，避免盘中用旧价误报飞书提醒。新增回归测试 `test_position_monitor_skips_stale_last_price_when_live_quote_missing`，`tests/test_intraday_monitor_service.py` 现共 9 条全绿。
- [文档] 更新 `docs/system-runtime-walkthrough-v1.md`：明确当前盘中链路只是“预筛去 LLM”，不是“盘中完整去 LLM”；候选股通过 prefilter 后仍会走 `pipeline.process_single_stock(..., skip_analysis=False)` → `GeminiAnalyzer.analyze(...)`。同时补充说明飞书里的 `current_price` 直接取自 realtime quote，分钟线仅用于均线/趋势重算，不是价格展示字段来源。
- [新功能] Phase 3 Wave 5 盘中完整去 LLM 落地（基线因子接入主系统）：新增 `src/services/intraday_rule_only_analyzer.py::build_rule_only_analysis_result()`，从 prefilter snapshot（`compact_fact_bundle + hunter_decision [+ rule_execution_decision]`）直接合成 `AnalysisResult`（含 `sentiment_score / operation_advice / decision_type / current_price / change_pct / dashboard / analysis_summary / agent_metadata["intraday_rule_only"]`），不调用任何 LLM。`src/core/pipeline.py::process_single_stock` 新增 `rule_only: bool = False` 参数，置 True 时跳过 `analyze_stock` 直接走规则合成路径并复用 `_attach_intraday_prefilter_metadata`。`src/services/intraday_monitor_service._prefilter_intraday_watch_candidates` 在 `INTRADAY_DISABLE_LLM_PATH=true` 时自动切换到 `IntradayRuleExecutionGate(skip_proxy=True, hunter_min_score=configured, proxy_mode=proxy_hard, proxy_min_score=55)`（Wave 4 parity 已证 live vs gate 路径 7/7 bundle 选股等价），snapshot 中新增 `rule_execution_decision` 字段；`_run_intraday_watch_scan_atomic_once` 在 kill-switch 开启时把 `rule_only=True` 透传到 pipeline；`_push_intraday_watch_atomic_alerts` 对 rule-only 结果在 `_apply_intraday_timeframe_confirmation` 之后追加 `_apply_post_confirmation_proxy_veto` —— 基于冻结基线的 `proxy_hard @ min_score=55` 对 `quality_15m/timing_5m`（由 `IntradayTimeframeConfirmationService.confirm()` 新附加到返回字典）做最终否决，并把 `mode/score/passed/reason` 回写到 `agent_metadata.intraday_rule_only.post_confirmation_proxy` 便于审计。至此盘中链路彻底不依赖 LLM：prefilter 没有 LLM，`analyze_stock` 被 rule-only 合成替代，最终推送前再跑一次确定性 proxy_hard@55。新增 `scripts/smoke_intraday_rule_only_path.py` 离线端到端烟测（prefilter→rule_only AnalysisResult→post-confirmation proxy 强/弱分支→patch `GeminiAnalyzer` 构造器为 AssertionError 验证 rule-only 路径未触发）全绿；`tests/test_intraday_monitor_service.py` 扩至 12 条（新增 `test_prefilter_uses_rule_execution_gate_when_llm_path_disabled` / `test_rule_only_analyzer_builds_result_without_llm` / `test_post_confirmation_proxy_veto_rejects_bull_trap`）全部 passed；同步复跑 `smoke_rule_execution_gate.py` / `smoke_rule_execution_gate_parity.py` / `smoke_live_llm_path_killed.py` 全绿；`scripts/decompose_baseline_factors.py data/baselines/dual_pool_{52pct_20260418,2024_27pct_20260419}.json --strict` 两基线 `overall_pass=true` 不变。
- [修复] 盘中 watch scan 预筛现在按成本优先改为 buy-only + fail-closed：hunter / 本地复审只有在 `signal_side=buy` 且明确升级时才进入完整 AI 分析，fact bundle / hunter / local review 失败不再“保守放行”到贵模型；同时盘中 atomic 提醒对 `buy/sell` 若因缺少现价、账户快照或整手约束无法算出具体股数，会明确写出原因而不是静默不显示，且本地 `.env` 打开 `INTRADAY_SAVE_ANALYSIS_HISTORY=true` 让盘中新分析可落到 history API 供网页查看。

- [新功能] 盘中 sandbox-parity 止盈止损监控：新增 `src/services/intraday_stop_monitor_service.py` + `INTRADAY_STOP_MONITOR_ENABLED` / `INTRADAY_MAX_HOLD_TRADING_DAYS` 两项 env。复用沙盒 `tickflow_sandbox_service.QUANT_DYNAMIC_STOP_PROFILES["tight_minus2"]`（-2% 硬止损 / +3.5% 保本 / +5% 锁 +1% / +10% 强锁 +3%）与 `max_hold_trading_days=15` 的 14:30+ 时间强退；对 `INTRADAY_SUB_BOOKS_JSON` 里的账本持仓逐仓按 `portfolio_position_lots.open_date` 算真实入场日、从 5m bars 聚合 `peak_high` 与已过交易日数，再用实时报价判定触发。推送走 `NotificationBuilder` 旁路的自建绝对数字模板（股数/限价/预估成交额/浮动盈亏/账本名/触发原因），按 `(账本,股票,触发类型,当日)` 24h 冷却。由 `main.intraday_position_monitor_task` 与持仓监控同频（默认 2 分钟）调用，仅推提醒不自动下单；需 `INTRADAY_SUB_BOOK_ENABLED=true` 才生效，关掉任一开关即自动回退旧行为。
- [改进] 盘中 atomic 推送对齐沙盒"单次 entry + 单次 exit"语义：`src/notification.py::_build_intraday_size_suggestion` 现只对 `action in {"buy","sell"}` 输出绝对股数建议；`intraday_monitor_service._push_intraday_watch_atomic_alerts` 在 `INTRADAY_STOP_MONITOR_ENABLED=true` 时对 `action in {"add","reduce"}` 直接跳过整条原子推送，把加减仓那种"模糊建议"从生产链路里摘掉，退出节奏统一交给 `intraday_stop_monitor_service` 的 tight_minus2 + max_hold 管理。未开启新开关时保持完全向后兼容（加减仓仍会推）。

- [新功能] 盘中双/多子账本路由：新增 `src/services/intraday_sub_book_router.py` + `INTRADAY_SUB_BOOK_ENABLED` / `INTRADAY_SUB_BOOKS_JSON` 两项 env。开启后盘中 atomic 提醒里的"实操建议股数"会按股票映射到对应 `portfolio account_id`（如 `pro30_book` / `styleC30_book`），调用 `load_push_portfolio_snapshot(account_id=...)` 拿该账本独立快照再跑 `compute_trade_action`，实现与沙盒 `replay_config_dual_pool_{pro30,styleC30}_w55m.json`（2026-04-18 冻结的 52.05% 双池最优版）同源的资金隔离语义（各账本 90k、互不抢钱，25% 单笔 / 80% 总敞口 / A股 100 股一手）。未开启或未命中时自动退回默认 `account_id=2` 单账户行为；JSON 解析失败会 warning + 降级，不阻塞主流程。仅影响"推送给飞书的仓位建议"，不触发任何自动下单；子账本账户仍由用户在 portfolio 模块手工创建。扩展第三策略时追加一条 JSON 条目即可，无需改代码。
- [新功能] 盘中 atomic 飞书提醒（买入/加仓/减仓/卖出信号）追加"实操建议"行，直接复用 `src/services/push_trade_action_service.compute_trade_action`，与日度报告同一套分档资金逻辑：买入/加仓按 `portfolio_snapshot` 可用现金 25%；减仓按当前持仓 1/3；卖出按整手清仓；A 股 100 股一手，港/美 1 股。组合快照通过 `load_push_portfolio_snapshot()` 懒加载，任何失败静默降级为不追加建议行，不阻塞原提醒；保持"系统仅推提醒、由人工在券商端执行"边界不变。
- [文档] `.env.example` 增补盘中 v2 生产池（pro30 + styleC30 = 60 只）`STOCK_LIST` 推荐样例与盘中 Hunter 生产链路（`INTRADAY_WATCH_SCAN_ENABLED` / `INTRADAY_HUNTER_ENABLED=true` / `INTRADAY_HUNTER_MIN_SCORE=0.55` / `INTRADAY_POSITION_MONITOR_ENABLED=true` / `INTRADAY_PUSH_MODE=atomic`）；同时标注 pro40 + styleC40 = 80 池在 2025-11-03→2026-04-17 sandbox 收益稀释约 15%，默认不启用。
- [文档] 新增并扩展 `docs/intraday-bear-regime-rebound-strategy-design-20260420.md`：第三策略（熊市超跌反弹）方案版设计稿，含二维 regime 判断（个股 MA20 + 大盘指数 MA20）、资金重分配（bear → hunter 20% / trend 20% / rebound 60%）、反弹预筛/确认/止损规则、与 hunter/trend 的边界、live 主系统接入设想、按策略子账本与推送/复盘维度，以及分阶段验证与 future work 路线，仅设计不实现。
- [文档] 新增 `docs/daily-folder-organization-20260420.md`：从整个 `daily_stock_analysis/` 仓库视角整理主系统入口、顶层目录职责、本地状态与临时目录边界、docs 当前角色以及后续目录收口建议，作为仓库级速查说明。
- [文档] 新增 `docs/intraday-live-vs-sandbox-gap-and-subbook-plan-20260420.md`：评估当前 live 主系统与沙盒最优 intraday 双池策略的差异，明确 live 仍是单一扁平资金池而非双子账本，并给出复用现有 portfolio accounts 落地 `pro30_book` / `styleC30_book` 的子账本方案与分阶段接入顺序。
- [文档] 收口 `docs/intraday-live-vs-sandbox-gap-and-subbook-plan-20260420.md` 的执行边界：新增第 0 节明确主系统仅推送飞书提醒、由人工在券商端执行，不对接下单 API、不自动交易；子账本与 `initial_capital` / `max_total_exposure_pct` 等字段仅用于生成飞书内的仓位建议与记账，不作为自动委托依据；修正正文中易被误读为"自动执行"的措辞为"建议/提醒/人工执行"。
- [改进] 本地 `.env` 显式补齐盘中 v2 沙盒最优链路开关：`INTRADAY_WATCH_SCAN_ENABLED=true` / `INTRADAY_WATCH_SCAN_INTERVAL_MINUTES=5` / `INTRADAY_HUNTER_ENABLED=true` / `INTRADAY_HUNTER_MIN_SCORE=0.55` / `INTRADAY_HUNTER_INCLUDE_NEWS=false` / `INTRADAY_POSITION_MONITOR_ENABLED=true` / `INTRADAY_POSITION_MONITOR_INTERVAL_MINUTES=2`。之前仅显式设置 `INTRADAY_PUSH_MODE=atomic`，而 `src/config.py` 默认 `intraday_hunter_enabled=False` 导致 live 实际未跑 hunter 预筛链路，与 sandbox 最优参数不一致；本次补齐后 live 至少在入口参数上对齐 sandbox v2。保持"系统仅提醒、人工在券商端执行"边界不变，仅影响候选筛选与推送链路。
- [文档] 新增 `docs/intraday-smoke-test-index.md`：集中归档所有 intraday replay / 沙盒烟测结果，冻结参数版本 v2 登记在册，并把历史两次 baostock 烟测（2024 OOS +26.85% / 2022 熊市 -16.68%）结构化录入总表与详情节；后续每次烟测直接追加到此文件，不再散落到 CHANGELOG。
- [新功能] 新增 `src/services/push_trade_action_service.py`，在日度报告（markdown / wechat / brief 三份模板）上追加"实操建议"行：根据 `operation_advice` + 实时现价 + 组合快照（`account_id=2`，硬编码），把"买入/加仓/减仓/卖出"翻译成具体股数与名义金额。固定参数：买入/加仓按可用现金 25% 计算、减仓卖出当前持仓 1/3、卖出/清仓视作全部持仓；A 股自动按 100 股向下取整，港股/美股按 1 股。任何取快照/取现价失败都静默降级，不影响原报告。
- [新功能] `EnsembleDecisionAgent` 运行时按日落盘每次决策的候选投票（模型 / 权重 / decision_type / sentiment_score）到 `data/ensemble_candidates/YYYY-MM-DD.jsonl`，供离线权重反事实回放使用；可通过 `AGENT_DECISION_ENSEMBLE_PERSIST_ENABLED=false` 关闭，`AGENT_DECISION_ENSEMBLE_PERSIST_DIR` 自定义目录。
- [新功能] 新增 `scripts/replay_ensemble_weights.py`：基于落盘候选在零 API 成本下回放任意 `AGENT_DECISION_ENSEMBLE_WEIGHTS` 组合，输出 buy/hold/sell 分布与相对基线的 flip 比例，便于权重调优前先做离线验证。
- [新功能] 盘中 LLM 哨兵（B 方案）：在 hunter + 本地 8B 复审之后追加窄触发否决门，仅在 `priority=high` 且命中高严重度风险标签（ST/临停/退市预警/问询函/放量下跌等）时调用 LLM；默认关闭，fail-open，受每日预算与单标的频控保护。入口：`src/services/intraday_llm_veto_service.py`，集成点：`src/services/intraday_monitor_service._prefilter_intraday_watch_candidates`。
- [改进] `StockAnalysisPipeline.build_intraday_compact_fact_bundle` 的 `realtime` 字段新增 `is_st` / `is_halt` / `is_delist_warning` 标签，向后兼容，供盘中哨兵与后续风控逻辑消费。
- [文档] 新增 `docs/intraday-llm-veto-plan-b-20260419-v2.md`：盘中 LLM 哨兵完整 Phase 版设计稿（触发条件、fail-open、预算与频控、验证路线）。
- [文档] 新增 `docs/baostock-intraday-execution-20260419.md`：整理 Baostock 前复权分钟线的低成本执行方案，包含能力边界、样本探测命令、数据落盘约定与接入现有 intraday replay 的操作顺序。
- [新功能] 新增 `scripts/download_baostock_intraday.py`：以 `adjustflag=2`（前复权）批量拉取 Baostock 日线 + 5m/15m/30m/60m 分钟线，并按 tickflow bulk 数据集 schema（列 `code,date,open,high,low,close,volume,amount,pct_chg,ma5,ma10,ma20,volume_ratio`；纯数字 code 文件名；分钟 `YYYY-MM-DD HH:MM:SS` end-of-bar 时间戳）直接落盘，可由 `IntradayReplayService` 原生消费。
- [测试] 2024 年 Baostock OOS 分钟级 replay（v2 参数冻结：hunter 0.55 / tight_minus2 / mh=8 / decision_interval_bars=2 / proxy_hard=55 / 复利 sizing / tier 25/25 / cap 80）：60 股（pro30 + styleC30 无重叠）从 Baostock 2024-01-01..2024-12-31 前复权下载 60 股×(242 日线 + 11616 5m + 3872 15m + 968 60m)，0 失败；replay 结果 pro30 子池 +31.81%（217 笔 / 胜率 29.95% / T+1=true），styleC30 子池 +21.89%（196 笔 / 胜率 32.14% / T+1=true），组合 180k 本金合并 +26.85%，首次在 2024 熊市 OOS 窗口上用独立数据源再次验证主系统 hunter + 60m/15m/5m 确认链的正收益能力。新增数据集 `data/baostock_bulk/baostock_combined_2024_20260419/`，配置 `replay_config_baostock_2024_{pro30,styleC30}.json`。
- [测试] 2022 年 Baostock 熊市压力测试分钟级 replay（同一冻结 v2 参数、同一 60 股池）：从 Baostock 2022-01-01..2022-12-31 前复权下载 60 股×(242 日线 + ~11616 5m + 3872 15m + 968 60m)，0 失败；replay 结果 pro30 子池 **-18.08%**（197 笔 / 胜率 30.46% / T+1=true），styleC30 子池 **-15.27%**（221 笔 / 胜率 21.72% / T+1=true），180k 本金合并 **-16.68%**（期末 149,984.16）。同期沪深 300 全年约 -21.63%，策略相对指数超额约 +4.95pp，但 2022 熊市窗口无法维持正收益；记录为 OOS 压力测试结果，不作为策略通过判据。曾遇 Baostock 12 股下载卡死，试 TickFlow 回填失败（2022 超出其历史覆盖）后重启 Baostock `--retries 5` 成功补齐。新增数据集 `data/baostock_bulk/baostock_combined_2022_20260419/`，配置 `replay_config_baostock_2022_{pro30,styleC30}.json`。
- [新功能] 新增 `src/services/intraday_replay_service.py` 与 `scripts/run_intraday_replay.py`：复用 hunter 与 60m/15m/5m 确认链做半年历史日内回放，强制 A 股 T+1，沿用 Quant 动态止损与 75% 总仓位上限；首跑（16 股，180k 本金）相对日内 daily-only 基线（5.07% 收益）跑出 12.55% 收益、37 笔交易、32.4% 胜率。
- [修复] `src/services/intraday_replay_service.py` 现在会跳过数据集最后一个交易日的新开仓，避免收尾 `dataset_end_force` 产生伪造的同日买卖，从而严格满足 A 股 T+1 回放约束；同时去除 `datetime.utcnow()` 的弃用告警。
- [文档] 新增 `docs/intraday-replay-main-system-summary-20260418.md`，汇总当前日内 replay / main_system 阶段结论、过拟合控制思路，以及把主系统推进到盘中实盘时需要补齐的状态机、仓位与执行一致性路线。
- [新功能] 日内 replay 支持按 hunter priority 分档的单仓位上限（`tier_a_capital_pct` / `tier_b_capital_pct`，默认 45 / 35）与零成本 AI 代理审查开关（`model_review_mode = off|proxy_soft|proxy_hard`，阈值 `model_proxy_min_score`），trades.csv 新增 `tier` / `proxy_score` 字段；30 只全池 6m/1y 烟测 T+1 仍然成立，1y 档位化相对 25% 扁平基线收益从 33.50% 升至 37.51%。
- [测试] 日内 replay 新增双池（dual-pool）候选配置 `replay_config_production_dual_pool_pro30.json` / `..._styleB30.json`（两池各 90k 独立子账户，v2 参数冻结不变），真 engine 1y 验证合并收益 +53.89% / maxDD -4.06%，对比单池 pro30 +61.27% / -5.50%，用 ~7.4pp 收益换 1.44pp 回撤并把最差子窗口从 -3.31% 改善至 -2.54%；附 1000 次随机 30/30 置换测试：全周期正收益 100%，所有子窗口同时为正仅 8.3%，styleB30 池 60% 制造业集中度记为外部风险（未合并为默认生产配置）。
- [测试] 双池候选 v2：在 styleB30 基础上 drop 6（300223/300316/300408/300661/600584/601877，均为半导体/光伏/电气）+ add 6（000858 五粮液、600009 上海机场、600887 伊利、601088 神华、601318 平安、601888 中免）组成 styleC30，半导体+光伏+电子集中度 50% → 30%。真 engine 合并（pro30 half + styleC30 half，180k 本金）收益 +52.05% / maxDD -2.48% / 最差子窗口 -0.52% / 最差月 -0.82% / 月度 std 4.12% / 年化夏普 ~2.87，相对 pro30 单池（+61.27% / -5.50% / -3.31% / -2.77% / 5.97% / 2.18）用 9.2pp 收益换了 55% 回撤降幅和 31% 月度波动降幅；新增 dataset `data/tickflow_bulk/tickflow_oos_styleC30_1y_20260418/` 与 config `replay_config_production_dual_pool_styleC30.json`（未合并为默认生产配置）。
- [测试] 扩股稳定性验证（sandbox）：在原 60 只基础上下载 20 只跨行业大盘蓝筹（pro 扩展 +10：600519/600036/601857/600028/601601/000651/600690/600104/600276/601939；style 扩展 +10：000568/600600/300059/000166/600309/600893/000768/601225/601390/600050），构造 pro40 + styleC40 双池，与原 pro30 + styleC30 在同一 5.5 月窗口（2025-11-03 → 2026-04-17）上做公平对比。合并双池结果：30+30 基线 +15.84% / maxDD -3.34% / 最差 3 周 -1.63%，40+40 扩股 +13.46% / maxDD -3.45% / 最差 3 周 -2.08%；扩 33% 名单后合并 DD 几乎不变（+0.11pp）、最差子窗口仅恶化 0.45pp、收益稀释约 15%，属稀释而非崩溃，佐证 30 只池并非依赖手挑赢家。新增合并 dataset `data/tickflow_bulk/tickflow_80combined_1y_20260418/` 与 4 份 configs `replay_config_dual_pool_{pro30,styleC30,pro40,styleC40}_w55m.json`（sandbox 验证，不进生产）。
- [新功能] 新增 `scripts/download_itick_intraday.py`：对接腾讯云文章提到的第三方 `api.itick.org`，支持用 token 分页拉取 A 股 `5m/15m/60m` 分钟线，并归一化导出为 replay 兼容的 `csv.gz` 结构（`intraday/{period}/{code}.csv.gz` + `manifest.json`）。定位为探索性/应急数据通道：当前已验证接口未带 token 返回 401，可确认 API 在线且需鉴权；是否适合 2024 OOS 全量拉取，仍取决于免费额度、分页稳定性与字段完整性。

- [新功能] 新增 `src/services/llm_cache_store.py`：基于 sha256 归一化键（messages + model + 采样参数）的共享 LLM 响应缓存，按 namespace / 2 字节分片落盘，原子写 + 读失败静默；默认启用，可通过 `LLM_CACHE_ENABLED=false` 关闭、`LLM_CACHE_DIR` 自定义目录、`LLM_CACHE_DRY_RUN=true` 只估算不写盘。
- [新功能] `IntradayLLMVetoService` 接入共享 LLM 缓存（namespace=`veto`）：命中缓存直接复用响应，不再重复计费；miss 才真实调用，保留既有 fail-open / 每日预算 / 单标的频控逻辑。
- [改进] 默认 ensemble 决策层的 Google 槽位从 `gemini-3.1-pro-preview` 切换为成本更低的 `gemini-3-flash-preview`；同步更新 `LITELLM_FALLBACK_MODELS` / `AGENT_DECISION_ENSEMBLE_MODELS` / `LLM_AIHUBMIX_MODELS` 注释与样例。

- [修复] 系统设置接口现在允许字段 schema 使用小数 `display_order`，避免 `/api/v1/system/config?include_schema=true` 因响应校验失败返回 500，导致设置页无法加载。
- [改进] TickFlow 参数沙盒新增 `main_system` 策略模式：可直接复用主系统趋势信号、交易纪律分档、日线止盈止损与 execution replay，并在默认沙盒配置中输出 `tier/gate/execution_mode/target_position_pct` 等主链验证字段。
- [改进] TickFlow `main_system` 沙盒进一步接入 Quant 风格动态止损/分级止盈、18 万本金整手资金回放与可选历史上下文模型分析，并在输出中新增期末资金、准确收益金额、实际股数和逐笔盈亏字段。
- [改进] TickFlow `main_system` 沙盒的资金回放现在按分档优先分配仓位，并新增 `max_total_exposure_pct` 组合总仓位闸门；默认配置会把总仓位限制在 75% 以内，同时在摘要中输出实际最大持仓占比。
- [改进] 新增 `scripts/download_tickflow_bulk.py`：可按当前 `STOCK_LIST` 和可选 TickFlow universe 一次性导出 instruments、实时快照、过去一年日线与 A 股历史分钟线到独立目录；分钟历史会走 TickFlow 历史 K 线接口并按时间窗口分块抓取，批量历史接口不可用时自动回退为逐只抓取。
- [改进] TickFlow fetcher 与批量导出脚本现在会把 `sh000001` / `sz399001` 这类 A 股指数旧别名统一归一为 `000001.SH` / `399001.SZ`，减少同码个股与指数的输出冲突。
- [新功能] 新增 `scripts/run_tickflow_sandbox.py` 与 `src/services/tickflow_sandbox_service.py`：可直接复用 TickFlow 批量落盘的 daily CSV 在小样本股票池上做 walk-forward 参数沙盒；分钟线状态会在摘要中单独诊断，但当前沙盒引擎仍保持 daily-only。
- [修复] TickFlow 批量导出的分钟历史不再误用当日日内快照接口，避免把单根 intraday snapshot 写成历史分钟档案。
- [改进] 实际运行模型路由切换为 AIHubMix `deepseek-v3.2-think` + `gemini-3.1-pro-preview` 与 OpenRouter `qwen/qwen3-235b-a22b-2507`，并将最终决策层 ensemble 权重调整为 4:3:3。
- [改进] `src/analyzer.py` 的新闻注入改为“日期 | 标题 | 一句摘要”的快讯卡片压缩格式，并显式丢弃网页详情长正文，降低提示词输入成本。
- [新功能] 新增 `oversold_rebound` 策略技能，按 Quant 观察确认逻辑要求低点抬高、收复 MA5/MA10、量能回暖后再确认超跌反弹机会。
- [文档] 新增盘中分层 AI 与推送整合方案，明确管家/猎人/轻审/终审分层、推送矩阵、配置组合与分阶段落地建议。
- [改进] 新增可选 `INTRADAY_HUNTER_*` 预筛层：盘中 watch scan 现在可先构建 compact fact bundle 并用本地规则筛选，仅让命中 hunter 的标的进入完整 AI 分析链，默认关闭以保持零回归。
- [改进] 新增可选 `INTRADAY_LOCAL_REVIEW_*` 本地 8B 复审层：hunter 命中的标的可再交给本地小模型做一次 JSON gate，仅让复审确认的候选进入完整 AI 分析链，默认关闭且失败保守放行。
- [文档] 校对 `docs/architecture/intraday-layered-ai-solution.md`：轻审契约字段、配置项命名、建议文件名与 Phase 1/Phase 2 状态已同步到实际实现（`IntradayLocalReviewDecisionSchema` 的 `action/escalate_to_full_analysis/key_points/next_focus`、`INTRADAY_LOCAL_REVIEW_*` 配置、`intraday_local_review_service.py` 等）。

- [改进] Multi-Agent 现在支持仅在最终 decision 阶段启用配置化多模型加权：会按 `AGENT_DECISION_ENSEMBLE_MODELS` 与 `AGENT_DECISION_ENSEMBLE_WEIGHTS` 并行运行多个 DecisionAgent，并把 `decision_ensemble` 元数据落入本次分析结果；technical/intel/risk/specialist 链路保持不变。
- [改进] 个股分析与单股推送默认报告档位从 `simple` 调整为 `brief`：未显式配置 `REPORT_TYPE` 时默认走 3-5 句轻量推送，保留 `simple` 与 `full` 供手动切换。
- [改进] `INTRADAY_PUSH_MODE=atomic` 的盘中 watch scan 现在按单股分析完成顺序即时发送短原子提醒，不再等待整轮自选股扫描结束后集中推送。
- [改进] schedule 模式新增 `INTRADAY_PUSH_MODE=atomic`：盘中 watch scan 会先完成分析但不再直接发长报告，改为复用 actionable filter 与 cooldown 发送原子事件消息；position monitor 同步统一为日内风控模板，收盘 Daily summary 与非盘中报告路径保持不变。
- [改进] schedule 盘中 watch-confirm 新增确定性 60m/15m/5m 分钟线确认层：60m 只看结构、15m 识别真假突破/缩量回踩、5m 只看入场时点；TickFlow 分钟线可用时增强，不可用时自动回退到原有观察窗逻辑。
- [修复] `data_provider/tickflow_fetcher.py` 现在会对 TickFlow instruments fallback 的逐只元数据请求做短重试，降低批量分钟线下载时因上游瞬时断连直接中止整批导出的概率。
- [改进] 新增 `ANALYSIS_MAX_OUTPUT_TOKENS` 与 `AGENT_MAX_OUTPUT_TOKENS` 默认输出上限，并同步压缩主分析 prompt、Agent 预注入上下文与工具回包，减少 LLM 输入输出 token 成本。
- [改进] 交易纪律 `signal_id` / `thesis_id` 现在按标的、信号日和 thesis 锚点稳定生成，盘中轮询不再因为每轮新的 `query_id` 把同一信号误判成新提醒。
- [改进] schedule 盘中推送新增持久化 `intraday_push_state`：观察池 pending 信号首次只推一次，后续 pending 不重复推；同一 signal 升级到 ready/confirmed 会再推一次，position cooldown 也可跨重启去重。
- [修复] schedule 模式的 startup immediate run 现在只发送“服务运行中”启动通知，不再触发个股汇总推送，也不会因为正好处于复盘时段而立即推送大盘复盘或创建复盘文档。
- [改进] 大盘复盘通知改为发送确定性短摘要，只保留市场总结/后市展望/风险提示/策略计划等关键信息，完整正文仍落本地报告与飞书文档。
- [测试] 补充最终决策层 ensemble 聚合与 orchestrator decision 节点切换的回归测试。
- [改进] 停用 Cloud Bridge / CloudBase / Cloudflare 静态桥接默认入口：Web 端固定使用 `direct-fastapi`，后端忽略旧 `CLOUD_BRIDGE_*` 配置，并移除未使用的 Wrangler / Cloud Bridge 部署文件。
- [改进] 分析报告与持仓链路新增交易纪律元数据：history/report 现在会暴露 signal/thesis/gate/checklist/risk 提示，portfolio 手工交易可选绑定 analysis record，并把对应止损/止盈与 thesis 摘要回放到持仓和风险预警。
- [改进] Web 首页历史报告新增“记到持仓”入口：可直接跳转到持仓页并预填股票代码与 analysis record ID，减少手工复制分析记录 ID 的操作。
- [改进] 交易纪律层补充第一批灰度基础：新增 rollout mode / watch confirm / execution gate / thesis lifecycle 开关，并在 report/history 中追加 signal attribution、观察建议与 thesis break 条件展示，默认仍保持经典分析路径。
- [改进] 交易纪律层第二批最小落地：report/history 新增 watch confirm 干跑状态与检查项，portfolio 手工交易在启用 execution gate 后会返回 advisory-only 提示，帮助在不阻断记账的前提下补充信号与仓位纪律提醒。
- [改进] 分析主链现在会显式解析并序列化 `trading_discipline` 契约：LLM 或 Agent 若返回该块会被保留，未返回时仍由现有 snapshot builder 兼容回填，保证 report/history/portfolio 使用同一份标准化纪律字段。
- [改进] watch confirm 现在从静态提示升级为最小时间窗服务：history/report 会按分析生成时间把 pending 推进为 ready，portfolio execution gate 也会在观察窗口未完成时追加 dry-run 提示，但仍保持 advisory-only，不阻断手工记账。
- [改进] 交易纪律契约新增可解释的机会分档字段：analysis/history 现在会基于 signal、gate/watch、skill 共识与 per-stock backtest execution replay 输出内部 A+/A/B/C 与外部 A/B/C 档位及解释因子。
- [改进] portfolio snapshot 与 execution gate 新增 sizing advisory：记录买入成交时会返回推荐金额、整数手股数、最大可买股数、现金/仓位限制原因，并复用 A/B/C 分档与账户容量约束生成 trial/normal/blocked 建议。
- [改进] 机器人交易记账新增显式 `/sell` 命令：卖出记录现在可以直接走 `/sell 代码 数量股 价格`，同时继续兼容 `/trade 卖出 ...`，不引入新的持仓落库路径。
- [改进] backtest 结果与汇总新增 execution replay contract：第二层会基于已持久化的 trading_discipline 输出 normal/trial/blocked 执行模式、缩放后收益与汇总统计，为后续 ABC 分档和 sizing 校准提供最小闭环。
- [改进] execution gate 规则已从 portfolio_service 抽到独立服务：绑定信号、watch confirm、止损缓冲、集中度和旧仓止损穿透的 advisory 逻辑现在统一复用，便于后续在非组合入口复用同一套闸门判断。
- [改进] thesis lifecycle 新增最小闭环：交易纪律快照会输出 candidate/watching/active/closed/invalidated 状态，history 列表与报告详情会结合绑定交易/持仓刷新该状态，Web 历史列表、报告纪律卡片和持仓表也同步展示 lifecycle 徽标。
- [改进] schedule 模式新增盘中监控闭环：交易时段内会后台轮询持仓止损/止盈与自选股买点，并按单只股票逐条推送；盘中 watch 扫描默认不写入 history、也不落本地长报告，长条复盘消息仅保留盘后时段。
- [改进] 通知推送默认改为只发 actionable 信号：买入/加仓/减仓/卖出会继续推送并保留止损/止盈与持仓建议，观望或非 actionable 的看空摘要默认跳过；可通过 `NOTIFICATION_ACTIONABLE_ONLY=false` 恢复旧行为。
- [改进] TickFlow 扩展到更完整的股票数据主链路：A/HK/US 个股日线、实时行情、股票名称/批量名称现在都会优先尝试 TickFlow，新增分钟线 manager 入口；`scripts/fetch_tushare_stock_list.py` 也改为 TickFlow 优先、Tushare 回退，同时保持现有 CSV 契约不变。
- [文档] DEPLOY.md 增加 Windows + NSSM 开机自启与旧服务移除操作说明，并同步新增相关环境变量解释。
- [文档] 补充 Windows NSSM 服务日常启停脚本说明，新增 `scripts/start-nssm-service.ps1` 与 `scripts/stop-nssm-service.ps1`，便于桌面快捷启动和停止 `DailyStockAnalysisService`。
- [修复] Windows NSSM 启停脚本新增自动提权逻辑；从普通权限双击桌面入口时会弹出 UAC 请求管理员授权，避免 `Stop-Service` / `Start-Service` 因权限不足而无效。
- [改进] `main.py` 在 Web 服务 / 定时任务模式启动成功后，若已配置 `FEISHU_WEBHOOK_URL`，会自动向飞书群机器人发送一条启动通知；发送失败仅记录日志，不阻断主流程。
- [修复] 大盘复盘推送增加“北京时间 `SCHEDULE_TIME` 单次发送 + 当日去重”保护：只有到计划时刻才允许推送复盘，同一天内其他手动运行、服务重启或重复触发仅更新本地复盘文件，不再重复推送复盘通知或重复创建飞书复盘文档。
- [改进] Web 端新增 `direct-fastapi` / `cloud-bridge` 双模式运行时骨架；第一阶段在 Cloud Bridge 模式下接入分析提交、任务轮询、本地执行器消费与历史只读访问，同时保留 FastAPI 直连作为备选路径。
- [修复] Cloud Bridge 模式下的 Web 端不再继续暴露未接通的 Agent“问股”入口与 `/api/v1/agent/*` 直连请求；当前会明确提示问股尚未接入 CloudBase 读链路，避免在 Cloudflare 静态页上被误判成云端超时。
- [改进] Cloud Bridge 问股二期新增显式开关与最小契约骨架：前端可在启用 `CLOUD_BRIDGE_AGENT_ENABLED` 后改用提交任务 + 轮询结果，本地执行器可选消费问股命令并同步技能/会话元数据，为“本地常驻执行 + CloudBase 读链路”补齐仓库内可落地部分。
- [改进] 新增独立 CloudBase `cloud-bridge-router-v2` 路由函数源码与部署配置，可在不覆盖现有 `api-server` / `quantSync` 的前提下验收分析、历史、问股、会话、技能与心跳 action。
- [新功能] Bot 新增本地持仓记账入口：支持 `/trade` 命令，以及飞书 Stream 群聊里 `@机器人 今天买了 600519 100股 1450元` 这类自然语句解析后直接写入本地 portfolio 交易表；同一平台消息会基于 `platform:message_id` 去重，避免重复记账。
- [改进] `src/services/intraday_replay_service.py` 的仓位基数新增 `position_sizing_mode`，支持从固定初始本金切到按组合净值滚动的复利 sizing；对应回放摘要会输出实际 sizing 模式。
- [文档] 更新 `docs/intraday-replay-main-system-summary-20260418.md`：补充 50 只完全不重叠股票的一年样本外分钟级烟测结果；固定本金基线收益 5.70%，复利收益 5.16%，两组 `same_day_round_trip_count` 均为 0。


- [修复] 大盘复盘链路接入 `REPORT_LANGUAGE`：`REPORT_LANGUAGE=en` 时，A 股/合并复盘的 Prompt、章节标题、模板兜底文案与通知包装标题统一改为英文，避免出现英文正文外包中文标题的问题。
- [改进] `TICKFLOW_API_KEY` 不再只用于大盘复盘增强：当前已接入 A 股前复权日线与个股实时行情；未显式配置 `REALTIME_SOURCE_PRIORITY` 时会自动把 `tickflow` 注入首位，失败后仍按现有 AkShare / efinance / Tushare 链路回退。
- [修复] `AGENT_MAX_STEPS` 在 orchestrator 多 Agent 模式下统一明确为“默认作为各子 Agent 的步数上限而非硬覆盖；TechnicalAgent 等高默认值 Agent 会被封顶、低默认值 Agent 保持原值；当用户主动调高（>10）时，再统一覆盖所有子 Agent 采用全局值”，同时修复用户设置 12 但 TechnicalAgent 仍以默认 6 步运行并报 "Agent exceeded max steps" 的问题（fixes #1026）
- [修复] Specialist（Skill）Agent 失败不再中断整个分析管线，改为与 intel/risk 相同的优雅降级策略
- [改进] Agent 超步数错误信息增加 AGENT_MAX_STEPS 调整提示，帮助用户自助排查
- [修复] **MiniMax-M2.7 模型连接测试支持** — 修复 LLM 通道连接测试在 MiniMax-M2.7 模型下返回 "Empty response" 的问题；增加了 `max_tokens` 上限（8→256）以容纳 MiniMax 思考过程，并添加 `content_blocks` 格式解析逻辑统一处理 MiniMax 响应格式差异。
- [修复] 移除 `HistoryItem` 与 `ReportSummary` 响应 Schema 中 `sentiment_score` 的 `ge=0/le=100` 约束（fixes #942）——历史库中存储的超范围负值或大于 100 的情绪评分不再触发 Pydantic ValidationError，历史列表与详情接口恢复正常返回。
- [改进] 后端股票名称解析改为优先复用前端 `stocks.index.json` 全量索引并懒加载缓存；纯后端/缺失静态资源场景静默降级回 `STOCK_NAME_MAP` 与原有数据源回退链路。
- [改进] Agent IntelAgent 新增公司公告搜索维度（上交所/深交所/cninfo）与主力资金流工具（get_capital_flow），修复 Agent 模式下公告和资金流数据经常缺失的问题
- [修复] webui_frontend.py 在 static/index.html 存在但 static/assets/ 缺失时发出明确警告，避免用户因 CSS/JS 资源缺失导致页面元素异常变大却无从排查
- [修复] `StockAnalysisPipeline` 搜索服务与社交舆情服务改为可选降级初始化：任一服务初始化异常时记录 warning 并以禁用状态继续运行，避免外部依赖抖动阻塞主分析链路与 SSE 进度回调。
- [文档] DEPLOY.md 和 deploy-webui-cloud.md 新增"UI 元素异常变大/布局错乱"排查步骤（重建 Docker 镜像或手动执行 npm run build）
- [文档] 补充飞书 Webhook 配置说明：强调 `FEISHU_WEBHOOK_URL` 是群通知必填项、`FEISHU_WEBHOOK_SECRET` 与飞书机器人「签名校验」必须两端同时启用或同时关闭、`FEISHU_APP_SECRET` 仅用于应用/Stream Bot 模式不可替代 Webhook；同步完善英文指南并在 `.env.example` 为相关配置项补充内联说明注释

- [新功能] 集成 Longbridge OpenAPI 作为美股/港股可选数据源；配置 `LONGBRIDGE_*` 后优先使用长桥获取日线与实时行情，YFinance / AkShare 兜底；未配置时行为与此前一致。长桥联调请使用 `tests/longbridge_live_smoke.py`（手动脚本，不参与 pytest 收集）。
- [文档] 澄清 README（中/英/繁）中长桥「首选 / 兜底 / 未配置不调用」的边界；`docs/README_EN.md` / `docs/README_CHT.md` 顶部导航与完整指南链接改为 `./` 相对路径，避免在文档子目录下解析错误；`LONGBRIDGE_PRINT_QUOTE_PACKAGES` 与代码及 `.env.example` 对齐为未设置时默认关闭。
- [修复] 港股名称获取失败问题 — 修复当主数据源字段缺失时无法正确回退到备用字段获取港股名称的问题（fixes #940）
- [修复] SSE 任务流断开时 CancelledError 被静默吞掉问题 — 修复 SSE 流中断时异常未向上抛出导致故障无日志可查的问题，现在正确 re-raise CancelledError（fixes #967）
- [修复] Agent SSE 流清理阶段静默吞掉后台执行器异常 — 流结束时后台任务异常现在正确记录并上报，避免错误无法感知（fixes #969）
- [文档] FAQ 补充 Ollama `OllamaException / APIConnectionError` 连接失败排障条目（Q12c），覆盖服务未启动、URL 配置错误、模型前缀缺失、模型未下载、远程防火墙等 5 个检查点
- [修复] 技能加载异常被静默吞没问题 — 在 ask.py、skills/aggregator.py、skills/router.py 的静默 except 块补充 logger.warning 日志，确保技能列表为空时有日志可查（fixes #970）
- [修复] SQLite 主写入链路现在对 `stock_daily(code,date)` 使用批量原子 upsert，并在文件型 SQLite 连接上默认启用 `WAL`、`busy_timeout` 与有限写入重试，降低批量分析和并发回写场景下的锁竞争与吞吐抖动，返回值中的“新增数”改为按本次真正插入窗口计算（并发场景不再把并行写入行误算入当前调用）。
- [修复] 优化多 Agent 与单 Agent 的预算护栏语义：当后续阶段/步骤剩余预算低于最小阈值（首阶段除外）时会主动跳过并进行降级处理；若当前已完成阶段可支持构建降级报告，则返回 `success=True` 并携带非空内容；否则返回 `success=False`、`content=""`；`run_agent_loop` 预算过低时当前仍返回失败降级语义（`success=False`、`content=""`），`AgentExecutor` 保持统一下游契约。
- [文档] 新增 `docs/architecture/quant-daily-trading-enhancement-plan.md`，系统梳理 Quant 与 Daily 在双层回测、ABC 分档、仓位股数建议与 Feishu `/sell` 命令上的融合路线与分阶段实施顺序。


- [新功能] tushare支持港股查询 — 配置了tushare凭证的用户会调用hk_daily接口获取数据，如果用户tushare权限不够依然会出现数据查询异常的情况，和改造前直接抛出不支持的异常流程相同。
- [改进] TushareFetcher `get_chip_distribution` 对港股直接返回 `None`，不调用 `cyq_chips`（港股暂不支持筹码分布）。
- [测试] 补充 `get_chip_distribution` 获取筹码分布的单元测试。
- [改进] TushareFetcher `_normalize_data` 对港股（`hk_daily`）不再对 `vol`/`amount` 做 A 股手→股、千元→元 的缩放，与 Tushare 港股字段语义一致。
- [测试] 补充 `TushareFetcher._normalize_data` 港股与 A 股/ETF 单位处理的单元测试。
- [新功能] 集成 Anspire Search 作为可选语义搜索后端; 配置 `ANSPIRE_*` 可使用Anspire Search获取实时行情及新闻资讯，未配置时行为与此前一致。Anspire Search请使用 `tests/test_anspire_search.py`（手动脚本）。
- [修复] GitHub Actions `daily_analysis.yml` 未注入 `REPORT_LANGUAGE` 环境变量，导致用户在 Secrets/Variables 中配置后不生效（fixes #1013）
- [修复] `GET /api/v1/analysis/status/{task_id}` 从数据库回填已完成任务时缺少 `current_price` / `change_pct`，导致首页报告股票名旁不显示实时价格（fixes #983）
- [改进] Specialist 多 Agent 现在会把本次 selected skills 与 skill consensus 落入分析历史，并在后续同股票分析时按历史回测表现为当前已路由出的 skill 子集做动态加权，避免额外全策略扫描也能逐步偏向更适配该股票的策略。
- [修复] 盘中 watchlist 轮询"同一股票反复推送"事故（2026-04-21 实盘 09:41-11:37 共推 169 条，20 只股票每只被推 11-15 次）。根因：`src/utils/trading_discipline.py::_build_trading_discipline_payload` 把 rule-only 每轮重写的 `thesis_summary/operation_advice` 哈希进 `signal_id`，导致同一股同一天同方向的 `signal_id` 每轮都变，`_should_send_watch_signal` 走 `previous_state is None → True` 分支每轮放行。修复两层：(1) `signal_id` 哈希种子收敛为 `code + signal_anchor_date + decision_type`，让"同股/同天/同方向"永远同 ID，`thesis_id` 继续保留叙述文本做审计；(2) `src/services/intraday_monitor_service.py::_push_intraday_watch_atomic_alerts` 的 signal_id 分支也接入 `INTRADAY_PUSH_COOLDOWN_MINUTES` 冷却（与 legacy cooldown_key 分支一致），推送成功后无论走哪条分支都 `mark_sent_with_cooldown`，作为未来回归的防御性兜底。
- [修复] 盘中已持仓仍被反复提醒"加仓"事故（2026-04-21 用户买入后 10 分钟内持续被提示加仓）。根因：上游 action 分类器依赖 `operation_advice` 文本只判出 `action="buy"`，sandbox-parity 的 "add/reduce 屏蔽"守卫只 match `action=="add"` 因此扑空；下游 `NotificationBuilder.build_intraday_signal_alert` 里 `compute_trade_action(advice="买入", portfolio_snapshot=...)` 发现 `has_position=True` 后自动把 `side` 改写为 `"add"` 生成"加仓 X 股"文案。沙盒其实有三道加仓闸（T+1、浮盈门槛、close 在 max_high 1% 内），主系统 `compute_trade_action` 全未实现。修复：`_push_intraday_watch_atomic_alerts` 在 sandbox-parity 模式下对 `action in {"buy","add"}` 统一读 `load_push_portfolio_snapshot` + `_find_position_shares`，任一账户已持有该股则直接跳过推送，把退出时机独占交给 `intraday_stop_monitor_service` 的 tight_minus2，对齐沙盒"单次入场 + 单次退出"契约。
- [改进] 盘中 watchscan 改为开盘对齐的固定 10 分钟节拍并在休盘时待机（北京时间 2026-05-08 23:11）：`src/scheduler.py` 的后台任务新增运行条件与对齐边界保持，`main.py` 不再在盘中重启时立即插队补扫，而是先调用 `prepare_intraday_watch_scan_startup_data()` 拉取上一完整交易日分钟线，再等待开盘后的 10 分钟交易时段 tick；A 股首轮为 `09:30`，第二轮为 `09:40`，之后每 10 分钟推进。`src/services/intraday_monitor_service.py` 暴露启动准备入口，`src/core/config_registry.py` 与部署/运行文档同步 10 分钟口径，漂移台账记录本次 live 调度节拍收口。README 未更新，因为本次属于 schedule 盘中节拍细化，入口命令不变，细节已落到 `docs/system-runtime-walkthrough-v1.md`、`docs/DEPLOY.md` 与 `docs/main-system-vs-sandbox-drift-ledger.md`。

## [3.12.0] - 2026-04-01

### 发布亮点

- 📊 **回测页新增"次日验证"视图** — 可按股票与日期范围查看 AI 预测 vs 次日实际涨跌，复用历史分析与 1 日回测结果，快速验证分析准确率。
- 🔧 **LLM 接入体验简化** — 用户侧文案统一收口为"主模型 / 备选模型 / 模型渠道"，不再把 LiteLLM 当作普通用户必学概念，现有配置键保持兼容。
- 🐳 **Docker / WebUI 运行时稳态补强** — 修复系统设置保存后配置不生效、启动早期日志缺失、预构建静态资源复用等问题，降低容器化部署的运维摩擦。
- 🔒 **安全与并发稳定性同步增强** — Discord 入站 Webhook 补齐 Ed25519 验签，修复并发执行时共享状态未加锁、单股推送模式通知并发复用等问题。
- 🖥️ **桌面端与定时任务细节打磨** — Windows 安装器支持自选安装目录，内置定时调度器感知运行中 SCHEDULE_TIME 变更，断点续传改按市场时区判断。

### 新功能

- 📊 **回测页新增"次日验证 / 1 日窗口"视图** — 可按股票代码与分析日期范围查看 AI 预测、次日实际涨跌及筛选区间准确率，复用历史分析与 1 日回测结果实现。
- 🏷️ **Web 设置页新增版本信息卡片** — `apps/dsa-web` 现在会在构建时注入前端包版本与构建时间，系统设置页新增只读"版本信息"区块，展示 `WebUI 版本 / 构建标识 / 构建时间`；当 `package.json` 仍为占位版本 `0.0.0` 时，会自动回退为构建标识，方便 Docker 重建后快速确认当前静态资源是否已经生效。
- 🪟 **Windows 桌面安装器支持自选安装目录** — 安装器改为支持在安装向导中自定义安装目录，安装到非默认盘符后仍沿用现有打包态目录逻辑在安装目录旁读写 `.env`、`data/stock_analysis.db` 和 `logs/desktop.log`，同时保留 `win-unpacked` 免安装分发方式。安装器仅支持当前用户安装、已禁用管理员提权（`allowElevation: false`），并通过 NSIS `.onVerifyInstDir` 阻止选择系统保护目录。

### 改进

- 🔎 **SerpAPI 正文补抓范围收敛** — 自然搜索结果不再逐条同步抓取网页正文；现在仅对极少数高位且摘要明显不足的结果，在更短超时预算内做延迟补抓，并优先复用 SerpAPI 已返回的结构化摘要，降低搜索链路尾延迟与慢站点放大风险。
- 🤖 **LLM 接入体验简化** — 面向用户的 AI 模型接入文案已统一收口为"主模型 / Agent 主模型 / 备选模型 / 模型渠道 / 高级模型路由配置"；Web 设置页、配置元数据、校验提示与中英文文档不再把 LiteLLM 当作普通用户默认必学概念，现有 `LITELLM_*` / `LLM_CHANNELS` 配置键仍保持兼容。

### 修复

- 🚀 **启动早期失败时暴露真实根因** — `python main.py` 现在通过 stderr 暴露真实根因，bootstrap 阶段不再向硬编码 `logs/` 目录写入文件日志，文件日志推迟到 `config.log_dir` 可用后创建，避免健康启动在非预期路径残留日志文件。
- 🐳 **Docker WebUI 运行时优先复用预构建静态资源** — `prepare_webui_frontend_assets()` 现在会先检查镜像内已有的 `static/index.html` 是否可直接复用；当容器运行时不包含 `apps/dsa-web` 源码目录且未安装 `npm` 时，也不会误报"未找到前端项目，无法自动构建"，从而恢复 Docker 部署后的 WebUI 打开能力。
- 🐳 **Docker WebUI 系统设置保存后配置生效** — Docker 场景下 WebUI 保存 `STOCK_LIST`、`SCHEDULE_ENABLED`、`SCHEDULE_TIME`、`SCHEDULE_RUN_IMMEDIATELY`、`RUN_IMMEDIATELY` 后，`Config` 会优先读取持久化 `.env` 中的新值，避免被容器创建时注入的旧环境变量覆盖。
- 📈 **市场复盘 LLM max_tokens 提升** — 市场复盘生成链路将 LLM `max_tokens` 从 `2048` 提升到 `8192`，降低长复盘输出因 `MAX_TOKENS` 提前截断导致内容未完成的概率。
- ⏰ **内置定时调度器感知 SCHEDULE_TIME 运行时变更** — 调度器现在会在运行中感知 WebUI 保存后的 `SCHEDULE_TIME` 变化，并在下一轮检查时重绑 daily job。
- 🪟 **Windows Release 渠道编辑器保留 MiniMax 模型前缀** — 渠道模式下填写 `minimax/<模型名>` 时，后端归一化与 Web 设置页运行时模型列表都会保留该值原样，不再误改写成 `openai/minimax/<模型名>`。
- 🤖 **Discord 入站 Webhook 补齐 Ed25519 验签** — `DiscordPlatform` 现在会基于 `X-Signature-Ed25519`、`X-Signature-Timestamp` 和原始请求体校验 Discord Interaction 签名；缺失签名头、公钥格式非法或签名不匹配时直接拒绝请求，同时对 timestamp 做 ±5 分钟时效窗口校验以防御重放攻击。
- ⚙️ **STOCK_GROUP_N / EMAIL_GROUP_N 配置关系明确化** — 明确与 `STOCK_LIST` 的关系，并在配置校验中对超出 `STOCK_LIST` 的邮件分组给出 warning。
- 🗓️ **断点续传改按市场时区和交易日历判断**（fixes #880）— 股票数据存在性检查不再直接使用服务器自然日，而是按 A 股 / 港股 / 美股各自市场时区解析"最新可复用交易日"。
- 📨 **单股推送模式不再并发复用共享通知实例** — `StockAnalysisPipeline.run()` 现在会保留个股分析并发，但把 `SINGLE_STOCK_NOTIFY=true` 下的即时通知挪到结果收集侧串行发送。
- 🔇 **实时行情降级提示收口为单次告警** — 分析主流程获取股票名称时不再提前触发一次实时行情查询，只有在全部数据源都不可用时才提示已降级为历史收盘价继续分析。
- 🔍 **A 股中文资讯搜索恢复中文优先** — `search_stock_news()` 现在会在首个 provider 主要返回英文资讯时继续尝试后续引擎，并将同批结果中的中文资讯排到前面。
- 🔒 **并发执行时共享状态补齐统一加锁** — 修复并发执行时共享状态缺少统一加锁的问题，避免多线程场景下的数据竞争。

### 测试

- 🧪 **补充设置页版本信息回归测试** — 新增 Web 设置页版本信息渲染断言，并覆盖占位版本 `0.0.0` 自动回退为构建标识的逻辑。
- 🧪 **UI 治理与关键路径回归补强** — 补充 `SidebarNav`、`ChatPage`、`BacktestPage` 等组件测试，并新增 UI governance 守卫，持续防止交互元素重新引入原生 `title` 属性或旧 `input-terminal` 样式回流。同步更新 smoke / markdown drawer 相关验证，覆盖主题升级后的关键主链路。

- [修复] 🐳 **Docker WebUI 运行时优先复用预构建静态资源** — `prepare_webui_frontend_assets()` 现在会先检查镜像内已有的 `static/index.html` 是否可直接复用；当容器运行时不包含 `apps/dsa-web` 源码目录且未安装 `npm` 时，也不会误报“未找到前端项目，无法自动构建”，从而恢复 Docker 部署后的 WebUI 打开能力。
- [改进] 🔎 **SerpAPI 正文补抓范围收敛** — 自然搜索结果不再逐条同步抓取网页正文；现在仅对极少数高位且摘要明显不足的结果，在更短超时预算内做延迟补抓，并优先复用 SerpAPI 已返回的结构化摘要，降低搜索链路尾延迟与慢站点放大风险。
- [修复] A 股和中文股票名称场景下的相关资讯搜索恢复中文优先策略：`search_stock_news()` 现在会在首个 provider 主要返回英文资讯时继续尝试后续引擎，并将同批结果中的中文资讯排到前面；同时非美股查询不再默认沿用 Brave 的 `en/US` 区域语言偏好，避免更新后被英文新闻结果占满。
- [修复] 飞书群机器人通知现在支持 `FEISHU_WEBHOOK_SECRET` / `FEISHU_WEBHOOK_KEYWORD`，并在 Web 设置与文档中明确区分 Webhook 推送和 `FEISHU_APP_ID` / `FEISHU_APP_SECRET` 应用模式，降低误配导致的推送失败。
- [改进] 🤖 **普通分析链路支持 LiteLLM 流式生成与更细任务进度** — 常规股票分析在 LLM 阶段会优先尝试 `stream=True` 并在服务端累积 chunk，首页任务 SSE 新增 `task_progress` 事件与更细的 `message/progress` 更新；仅在最终 JSON 解析成功后才持久化历史报告，不支持流式的 provider 会在首个 chunk 前自动回退到原非流式调用。
- [新功能] Web AI 模型配置支持按渠道调用 `/models` 获取可用模型，并在渠道编辑器中以多选方式写回 `LLM_{CHANNEL}_MODELS`，获取失败时仍保留手动输入作为降级路径。

## [3.11.0] - 2026-03-27

### 发布亮点

- 🎨 **Web 工作台完成一轮 UI 统一与双主题升级** — 首页、问股、回测、持仓和设置页进一步收口到统一设计 token、输入表面和状态表达；新增完整浅色主题，并支持浅色 / 深色一键切换与持久化保存。
- 🤖 **Bot / Agent 能力重新补回主分支** — 恢复 `/history`、`/strategies`、`/research` 等命令，`/ask` 继续支持多股对比与组合视角；Deep Research、事件监控与 schedule 轮询链路重新接回主线能力。
- 🔒 **安全性与运行稳态同步补强** — 修复 `X-Forwarded-For` 限流绕过风险，恢复 LiteLLM 官方 PyPI 安装路径，Tushare 初始化不再依赖本地 SDK，降低 Docker、桌面打包和环境重建时的脆弱点。
- 🖥️ **日常使用细节继续打磨** — 修复首页港股自动补全提交、登录页首屏主题闪烁、历史长股票名重叠，以及 Telegram Markdown 解析失败时整条通知发送中断等问题。

### 新功能

- 🎨 **全新浅色主题与双主题切换上线** — Web 工作台新增完整浅色主题，并支持在侧边栏中一键切换浅色 / 深色模式；主题选择会持久化保存，刷新页面后仍保持当前偏好。此次升级不是局部配色微调，而是对卡片层级、边界对比、输入表面、状态提示和页面背景做了一整套 light theme 重绘。
- 🤖 **补回主分支缺失的 Agent / Bot 能力** — `#648` / `#649` 已重新补回 `main`：Bot 恢复 `/history`、`/strategies`、`/research`，`/ask` 保留多股对比与组合视角；Deep Research 与 Event Monitor 的配置重新在 Web 设置页可见并可编辑，schedule 模式也重新接入事件告警轮询。

### 改进

- 🖥️ **核心页面统一到同一套工作台视觉语言** — `Home / Chat / Backtest / Portfolio / Settings` 进一步收口到共享设计 token、`input-surface` 输入体系、空态/错误态表达和抽屉遮罩语义，减少页面之间的视觉割裂与局部私有样式漂移。
- 💬 **问股交互可达性与反馈增强** — 问股页补强了会话导出、通知发送、消息复制、历史删除与追问上下文提示；AI 回复操作不再过度依赖 hover，触屏设备和小屏场景下也能直接触达关键按钮。
- 📊 **回测与持仓页表面和状态表达继续标准化** — 回测页筛选控件、布尔状态、结果表格与汇总卡片统一到共享输入/状态原语；持仓页的导入反馈、汇率刷新提示、空态与警示信息进一步归口到共享组件，减少页面级重复实现。
- 🧭 **导航与页面壳层协同优化** — 侧边栏主题切换、问股完成角标、移动端抽屉遮罩和主内容滚动契约进一步统一，首页、问股和回测在桌面端与移动端的切页体验更稳定。

### 测试

- 🧪 **UI 治理与关键路径回归补强** — 补充 `SidebarNav`、`ChatPage`、`BacktestPage` 等组件测试，并新增 UI governance 守卫，持续防止交互元素重新引入原生 `title` 属性或旧 `input-terminal` 样式回流。同步更新 smoke / markdown drawer 相关验证，覆盖主题升级后的关键主链路。

### 修复

- 🌗 **Web 首屏默认主题预设为深色** — `apps/dsa-web/index.html` 现在会在 React 挂载前读取本地保存的主题偏好；若没有已保存值，则立即给 `<html>` 预设 `dark` 并同步 `color-scheme`，避免首页和登录页首屏先闪出浅色主题。
- 🔐 **登录页独立主题层收口** — 登录页输入框、标签、切换按钮和按钮文案现在使用独立的 `--login-*` 视觉 token，不再继承全局浅/深主题文字色；即使浏览器缓存了浅色主题，登录页仍保持稳定的深色视觉与青色密码输入表现，避免密码圆点和文案落成黑色。
- 🖥️ **首页港股代码输入修复** — Web 首页分析输入框现在可正确接受港股代码与自动完成选中的港股项，补齐 `00700.HK` / `HK00700` 等格式识别，避免提交时误报“请输入有效的股票代码或股票名称”。

- 🔒 **认证限流 X-Forwarded-For 取值修复（CWE-345）**（#841 / #842）— `get_client_ip()` 从取 `X-Forwarded-For` 最左值改为最右值，防止攻击者通过伪造首部旋转限流桶绕过暴力破解保护；仅影响 `TRUST_X_FORWARDED_FOR=true` 且单层可信反向代理的部署场景，多级代理环境需按部署文档评估配置。
- 📦 **恢复 LiteLLM 官方 PyPI 安装并锁定安全上限** — `requirements.txt` 重新使用 `pip install litellm` 的官方 PyPI 安装路径，并在保留历史最低要求 `>=1.80.10` 的同时增加 `<1.82.7` 的安全上限，避免误装已被移除的 `1.82.7` / `1.82.8` 风险版本；Windows 桌面打包脚本也同步回退到标准 `pip install -r requirements.txt` 链路，减少特殊下载分支带来的维护成本。
- 📨 **Telegram Markdown 解析失败回退纯文本**（fixes #850）— `src/notification_sender/telegram_sender.py` 现在会在 Telegram 返回 `HTTP 400` 且包含 `can't parse entities` / Markdown 解析错误时，自动去掉 `parse_mode` 后重试纯文本发送，避免 `*ST` 等正文内容直接导致整条通知失败。
- 🔢 **A 股同码实时行情保留交易所提示**（fixes #852）— `DataFetcherManager` 与 `TushareFetcher` 现在会保留 `SZ000001` / `000001.SZ` 这类显式沪深提示，旧版 Tushare 实时行情降级分支不再把深市 `000001` 误判成 `sh000001` 上证指数。
- 🎯 **多 Agent 次优买点不再盲目复制理想买点**（fixes #851）— 当多智能体结果缺少独立 `secondary_buy` 时，仪表盘现在优先展示 `N/A` 而不是把 fallback 值硬拷贝成与 `ideal_buy` 完全相同，减少误导性的双买点展示。
- 🧩 **Tushare 初始化不再强依赖本地 SDK 包** — `TushareFetcher` 现在直接使用内置 HTTP client 访问 Tushare Pro，不再在启动阶段先 `import tushare` 才能初始化；修复了 Docker、桌面打包或环境重建后因缺少 `tushare` 包而提前报 `No module named 'tushare'` 的问题，并补充对应回归测试。
- ⚙️ **`daily_analysis` 工作流补齐 `DEEPSEEK_API_KEY` 映射** — GitHub Actions 每日分析工作流现在会正确透传 `DEEPSEEK_API_KEY`，避免云端任务配置了密钥却在运行时拿不到对应环境变量。
- 🖥️ **历史列表过长股票名称截断与悬停展示**（fixes #815）— 历史列表中过长的股票名称, 现在会按字符类型自动截断（英文15/中文8/混合10字符），默认显示截断结果，悬停时展示完整名称；解决 1920x1080 分辨率下股票名称与右侧状态标签文字重叠的问题。新增 `stockName.ts` 工具函数并补充对应测试。

### 文档

- 🧾 **README 捐赠入口更新为小红书二维码** — README 及中英文说明中的赞助入口更新为小红书二维码素材，保持展示口径一致。

## [3.10.1] - 2026-03-24

### 新功能

- 🔔 **Web 端分析推送通知开关**（#808）— 首页分析按钮旁新增「推送通知」复选框，默认勾选；取消勾选时本次分析不发送 Telegram/企业微信等推送。API `POST /api/v1/analysis/analyze` 新增 `notify` 字段（`bool`，默认 `true`），不传时行为与修改前一致，Bot 和定时任务不受影响。

### 改进

- 🖥️ **问股 / 回测页面布局与壳层协同优化** — 统一 Chat / Backtest 页面容器、共享 UI 状态和跟随问答交互路径，移除部分硬编码高度限制，让导航框架内的填充与滚动行为更连贯。
- 🎨 **全局视觉与共享组件继续收敛** — Light theme 引入动态 HSL 阴影体系，统一侧边栏激活态、告警组件对比度和聊天气泡样式，并把部分零散内联样式收口为语义化 CSS 变量，提升一致性与可维护性。

### 修复

- 🖼️ **系统设置智能导入文件选择恢复** — 修复了“系统设置 > 基础设置 > 智能导入”模块中 “选择图片 / 选择文件” 两个按钮点击无响应的问题。
- 🖥️ **移动端滚动与交互层级修复** — 解决主题切换菜单在移动端被主内容遮挡的 z-index 冲突，并恢复首页长报告场景下的正常纵向滚动，不影响其他页面现有滚动行为。
- 🧾 **Markdown 纯文本复制清洗增强** — 改进纯文本导出算法，复制分析报告时会更稳定地清除表格分隔符等 Markdown 痕迹，提升分享和归档内容的纯净度。
- 🧠 **Trading philosophy injection 覆盖 legacy + Agent 全链路**（#810）— `GeminiAnalyzer`、单 Agent 模式和 skill-aware Prompt 现在共享同一套策略注入状态；只有隐式回落到内置默认 `bull_trend` 时才保留旧的趋势型提示，显式策略选择或自定义默认 skill 不再被偷偷叠加 `MA5>MA10>MA20` 多头基线。
- 🛠️ **后端 CI 依赖安装链路稳态化**（#835）— 拆分 backend gate 阶段、为依赖安装增加重试，并把 CI 用的 `litellm` 安装来源调整为更稳定的 GitHub 源，降低依赖解析抖动导致的 backend gate 偶发失败。
- 🪟 **Windows 桌面发版构建恢复 LiteLLM 安装兼容性** — `scripts/build-backend.ps1` 现在会先过滤 `requirements.txt` 中的 LiteLLM GitHub 源包，再下载对应 tag 的 zipball 到本地移除上游可选 `enterprise/` 目录后安装，绕过 Windows runner 上 Poetry 构建 wheel 时把目录误当文件打包导致的失败；同时补上 `pip install` 退出码检查，避免依赖安装失败后只在后续 `python-multipart` 校验阶段才暴露成次生报错。

### 测试

- 🧪 **问股 / 回测 / 智能导入回归覆盖补齐** — 同步更新 E2E 冒烟期望，补充 `DashboardStateBlock`、Chat 页、智能导入文件选择与相关交互回归断言，确保近期 UI 调整后的关键路径仍可稳定通过。

## [3.10.0] - 2026-03-24

### 发布亮点

- 🔎 **自动补全与索引工具扩展到三市场** — 补全索引生成链路现在同时覆盖 A 股、港股、美股，配套新增 Tushare 股票列表抓取工具与更完整的静态索引数据，让首页搜索入口从“能用”走向“更全、更稳”。
- 🖥️ **Dashboard 与报告查看体验继续收口** — 首页 Dashboard 面板、状态边界、字体层级和完整报告表格密度完成一轮统一；报告详情也补齐了 Markdown/纯文本复制与更可靠的按钮交互，减少历史报告查看与分享时的摩擦。
- 🤖 **Agent skill 与市场语义边界更清晰** — skill bundle、默认策略、回测汇总语义和兼容接口进一步收敛；同时分析 Prompt 不再默认写死 A 股上下文，美股和港股分析也能按各自市场规则生成更贴切的内容。
- ⏰ **定时与桌面配置能力更贴近真实使用场景** — 桌面端支持 `.env` 导入导出；`python main.py --schedule --stocks ...` 也不再把启动时股票快照错误带入后续计划执行，定时任务会跟随最新保存的 `STOCK_LIST`。
### 新功能

- 💾 **桌面端 `.env` 备份/恢复入口**（#754）— 桌面模式下的系统设置页新增 `导出 .env` / `导入 .env` 按钮，可直接备份当前已保存配置，或把备份文件中的键值合并恢复到当前桌面端 `.env`；导入沿用现有 `config_version` 冲突保护与运行时重载链路，不改变现有桌面端便携模式路径。
- 📊 **Tushare 股票列表获取工具** — 新增 `scripts/fetch_tushare_stock_list.py`，支持从 Tushare Pro 获取 A股、港股、美股列表信息并保存为 CSV，配有分页读取、智能限流、错误处理和进度提示；新增对应使用文档 `docs/TUSHARE_STOCK_LIST_GUIDE.md`。
- 🔎 **索引生成脚本多市场支持** — `generate_index_from_csv.py` 重构为支持 Tushare 和 AkShare 双数据源，同时覆盖 A股、港股、美股三个市场；新增按市场分类的别名映射（A股、港股常见别名，美股常用股票英文缩写）；添加 `--source` 参数切换数据源、`--test` 参数验证模式；严格过滤美股 DUMMY 记录。
- 🔎 **索引生成脚本增强** — `generate_stock_index.py` 新增 `--test`/`-t` 测试模式和 `--verbose`/`-v` 详细输出模式，添加市场分布统计，优化 JSON 输出格式。
- 📋 **首页完整报告支持双模式复制** — 历史报告详情头部新增“复制 Markdown 源码”和“复制纯文本”工具按钮；前者保留原始 Markdown 结构，后者去除常见 Markdown 格式符号，方便分享、归档和跨报告比对。复制按钮文案会跟随 `REPORT_LANGUAGE` 保持中英文一致，避免英文报告页出现中文固定文案。
- 🧩 **个股分析页补齐关联板块展示**（#669）— A 股分析写路径现在会把 `belong_boards` 一次性写入 `fundamental_context` / `fundamental_snapshot`，结构化报告详情同步新增 `belong_boards` 与 `sector_rankings` 字段，Web 个股分析页首屏可直接展示所属板块及其是否命中当日板块涨跌榜；无数据时保持 fail-open 隐藏，不影响现有分析主流程。

### 改进

- 🖥️ **Dashboard 面板统一化（PR7-2）** — 新增 `DashboardPanelHeader` 和 `DashboardStateBlock` 作为历史、报告、资讯、任务和透明度等面板的通用组件；统一了各面板标题层级、加载/空态/错误态和 CSS 变量 token。
- 🖥️ **HomePage 状态边界收口（PR7-2）** — 引入 `useHomeDashboardState` hook，集中 `stockPoolStore` 状态选取逻辑，移除 `HomePage` 中重复的本地状态派生和回调定义。
- 🧭 **Agent skill 统一到单一配置语义** — Multi-Agent runtime、API、Web chat 和配置元数据统一围绕 `skill` 概念收敛；`/api/v1/agent/skills` 成为主发现入口，`AGENT_SKILL_*` 成为主配置面，内置 skill 元数据也开始声明默认启用、排序优先级、market regime tag 等信息，减少默认策略散落在代码里的隐式耦合。
- 🔎 **自动补全索引数据更新** — 重新生成 `stocks.index.json`，涵盖 A股、港股、美股三个市场，提升自动补全覆盖率。
- 🧾 **Dashboard 字体与完整报告表格密度微调** — 收敛首页侧栏、空状态、历史操作区的字体层级，并将完整 Markdown 报告表格 `th/td` 的内边距调整到更紧凑的 4-6px 区间，让信息密度与现有 Dashboard 视觉节奏更一致。

### 修复

- ⏰ **定时模式不再锁定启动时 CLI 股票快照** — `python main.py --schedule --stocks ...` 现在不会让后续计划执行沿用启动时的旧股票列表；定时任务每次触发前都会重新读取最新保存的 `STOCK_LIST`，确保 WebUI 或 `.env` 更新后的自选股配置能参与后续推送。
- 🌍 **LLM Prompt 按股票市场动态注入上下文** — 分析链路不再把市场规则写死成 A 股；系统 Prompt 会根据股票代码识别 A 股、港股或美股，并注入对应的角色描述与交易规则提示，减少跨市场分析出现口径错位或结论失真的问题。
- 🔎 **美股自动补全复用 ticker 去重** — `generate_index_from_csv.py` 在导入 Tushare `us_basic` CSV 时会先按 `ts_code` 折叠复用的美股 ticker，优先保留更可能仍在使用的记录，避免 `stocks.index.json` 出现重复 `canonicalCode` 后让 Web 自动补全展示历史名称或提交歧义代码。
- 🧾 **Web 报告详情复制交互稳定性修复**（#749）— `ReportDetails` 中“原始分析结果 / 分析快照”的复制按钮补齐可点击层级，避免被下方 JSON 内容覆盖；两个面板的复制提示也改为各自独立，不再出现复制一个后两个按钮同时显示“已复制”的误导反馈。
- 📊 **Agent skill 回测与兼容接口语义收敛** — `get_skill_backtest_summary` 现在要求显式传入 `skill_id`，缺失时返回明确校验提示；仓库尚未持久化真实 skill 级汇总时会返回明确的 unsupported/info 响应，并保留 `normalized` 与 `*_pct` 兼容字段，避免沿用 overall 指标误导 Agent 或用户。
- 🔧 **Skill 默认选择与兼容层行为加固** — `allowed-tools` 会继续仅作为 `SKILL.md` bundle 元数据保留，不再泄露到运行时工具选择；`/api/v1/agent/strategies` 恢复旧 payload 形状；显式传入 `skills: []` 时会清空陈旧上下文；当用户明确选择策略 skill 时不再偷偷叠加默认 bull-trend，而在 `AGENT_SKILLS` 为空时则统一只回落到单一主默认 skill。

### 测试

- 🧪 **Dashboard 组件测试覆盖率扩展（PR7-2）** — 新增 `ReportNews` 和 `TaskPanel` 测试；对 `HistoryList`、`ReportDetails`、`HomePage`、`useDashboardLifecycle` 和 `stockPoolStore` 增强了断言覆盖，包括删除回退、移动端抽屉和任务生命周期等场景。
- 🧪 **多市场索引生成测试补齐** — 新增 `tests/test_generate_index_from_csv.py`，覆盖 Tushare/AkShare 双数据源解析、多市场判断、美股 DUMMY 过滤与重复 ticker 去重等核心路径。
- 🧪 **关联板块写入与 API 契约回归** — 新增 `tests/test_pipeline_related_boards.py`，并补充分析历史与分析接口契约测试，确保 `belong_boards` / `sector_rankings` 只做增量扩展且保持 fail-open。
- 🧪 **定时模式股票列表语义回归测试** — 新增 `tests/test_main_schedule_mode.py`，覆盖定时模式忽略启动时 `--stocks` 快照、单次运行仍保留 CLI 股票覆盖的边界场景。

### 文档

- 📘 **新增 Tushare 股票列表工具文档** — 新增 `docs/TUSHARE_STOCK_LIST_GUIDE.md`，说明股票列表抓取工具的使用方法、数据格式和常见问题。
- 🌍 **补齐定时模式与关联板块的双语说明** — `docs/full-guide.md` / `docs/full-guide_EN.md` 现在明确说明 scheduled mode 会在每次执行前重新读取 `STOCK_LIST`，并同步补充个股关联板块展示能力说明，减少配置预期偏差。
- 🧭 **调整 Agent 术语兼容文案** — README、双语文档、设置页与问股界面继续以“策略”作为用户入口主称呼，同时补充 `skill` 作为内部统一命名，降低迁移期理解成本。

## [3.9.0] - 2026-03-20

### 发布亮点

- 🤖 **模型链路与报告语言更灵活** — Agent 现在可以通过 `AGENT_LITELLM_MODEL` 独立选择模型链路，普通分析与 Agent 报告也可通过 `REPORT_LANGUAGE=zh|en` 输出统一语言，减少“英文内容 + 中文壳子”这类混排问题，并允许团队分别权衡主分析与 Agent 的成本、速度和能力。
- 🔎 **首页分析体验完成一轮闭环优化** — 首页新增 A 股自动补全，支持代码、中文名、拼音和别名检索；同时 Dashboard 状态收口到统一 store，历史、报告、新闻与 Markdown 抽屉的交互更稳定，“Ask AI” 追问也会优先携带当前报告上下文。
- 💬 **通知与检索能力继续外扩** — 新增 Slack 一等通知渠道；SearXNG 在未配置自建实例时可以自动发现公共实例并按受控轮询降级；Tavily 时效新闻链路修复后，严格时效过滤不再错误丢光有效结果。
- 💼 **持仓与市场复盘链路更稳** — A 股 market review 可选接入 TickFlow 强化指数与涨跌统计；持仓账本写入改为串行化以缩小并发超卖窗口；汇率刷新入口和禁用态提示也更加清晰，减少用户误判。

### 新功能

- 🔎 **Web 股票自动补全 MVP** — 首页分析输入框新增本地索引驱动的自动补全，支持股票代码、中文名、拼音和别名匹配；选中候选后会提交 canonical code，并透传 `stock_name`、`original_query`、`selection_source` 到分析请求、任务状态和 SSE 事件；索引加载失败时自动退回旧输入模式，不阻断原有提交流程。同步补充了静态索引加载器、索引生成脚本和前后端契约测试。分阶段进行开发，第一阶段仅支持 A 股。
- 💬 **Slack 一等通知渠道** — 新增 Slack 原生通知支持，同时支持 Bot Token 和 Incoming Webhook 两种接入方式；同时配置时优先使用 Bot API，确保文本与图片发送到同一频道；Bot Token 模式支持图片上传（raw body POST，不使用 multipart）；新增 `SLACK_BOT_TOKEN`、`SLACK_CHANNEL_ID`、`SLACK_WEBHOOK_URL` 配置项，GitHub Actions 工作流同步补齐对应 Secrets 传递。
- 🌍 **报告输出语言可配置**（Issue #758）— 新增 `REPORT_LANGUAGE=zh|en`，默认 `zh`；语言设置会同步注入普通分析与 Agent Prompt，并覆盖 Markdown/Jinja 模板、通知 fallback、历史/API `report_language` 元数据及 Web 报告页固定文案，避免“英文内容 + 中文壳子”的混合输出。
- 🚀 **Agent 与普通分析模型解耦**（Issue #692）— 新增 `AGENT_LITELLM_MODEL`（留空继承 `LITELLM_MODEL`，无前缀按 `openai/<model>` 归一）；Agent 执行链路与 `/api/v1/agent/models` 的 `is_primary/is_fallback` 标记改为基于 Agent 实际模型链路；系统配置与启动期校验补齐 `AGENT_LITELLM_MODEL` 的 `unknown_model/missing_runtime_source` 检查；Web 设置页新增 Agent 主模型选择并与渠道模式运行时配置同步。
- 🔎 **SearXNG 公共实例自动发现与受控轮询**（#752）— 新增 `SEARXNG_PUBLIC_INSTANCES_ENABLED`，在未配置 `SEARXNG_BASE_URLS` 时默认从 `searx.space` 拉取公共实例列表，并按受控轮询顺序选择实例；同次请求内遇到超时、连接错误、HTTP 非 200 或无效 JSON 会自动切换到下一个实例。已配置自建实例的用户保持原有优先级与语义不变；`daily_analysis` GitHub Actions 工作流也已支持显式透传该开关并在启动日志中展示当前状态。
- 📈 **TickFlow market review enhancement** (#632) — 新增可选 `TICKFLOW_API_KEY`；配置后，A 股大盘复盘的主要指数行情优先尝试 TickFlow；若当前 TickFlow 套餐支持标的池查询，市场涨跌统计也会优先尝试 TickFlow。失败或权限不足时立即回退到现有 `AkShare / Tushare / efinance` 链路；板块涨跌榜回退顺序保持不变。接入层同时适配了真实 SDK 契约：主指数查询按单次请求上限分批拉取，并将 TickFlow 返回的比例型 `change_pct` / `amplitude` 统一转换为项目内部的百分比口径。

### 改进

- **Dashboard state slice and workspace closure** — moved Home / Dashboard state into `stockPoolStore`, consolidated history selection, report loading, task syncing, polling refresh, and markdown drawer handling under a single state slice.
- **Dashboard panel standardization** — kept the current dashboard layout contract stable while unifying history, report, news, and markdown presentation with shared tokens, standardized states, and bounded in-panel scrolling for the history list.
- **Dashboard-to-chat follow-up bridge** — routed “Ask AI” follow-ups through report-context hydration instead of direct cross-page state coupling, while keeping chat sends usable when enriched history context is still loading.
- 💼 **持仓账本并发写入串行化**（#742）— 持仓源事件写入/删除现在会在 SQLite 下先获取串行化写锁，减少并发卖出把超售流水写入账本的窗口；直接持仓写接口在锁竞争时返回 `409 portfolio_busy`，CSV 导入保持逐条提交并把 busy 计入 `failed_count`。
- 💱 **持仓页汇率手动刷新入口补齐**（#748）— Web `/portfolio` 页面现在会在“汇率状态”卡片中展示“刷新汇率”按钮，直接调用现有 `POST /api/v1/portfolio/fx/refresh` 接口；刷新后会仅重载快照与风险数据，并以内联摘要反馈“已更新 / 仍 stale / 刷新失败”的结果，减少用户对 `fxStale` 长时间停留的误解。

### 修复

- 🔎 **Web 自动补全 Enter 提交语义修正** — 股票自动补全在搜索命中候选时不再默认高亮第一项；候选列表展开但用户尚未用方向键或鼠标明确选中时，按 Enter 会继续提交原始输入，避免手动输入被第一条候选静默覆盖。
- 🌍 **补齐 `REPORT_LANGUAGE` 启动解析与历史展示本地化边界** — `Config` 在启动时继续遵循“真实环境变量优先、`.env` 兜底”的既有语义，并在两者冲突时输出显式告警，减少 `REPORT_LANGUAGE` 来源不清带来的误判；同时 `/api/v1/history/{id}` 英文详情响应会同步本地化 `sentiment_label`，历史 Markdown 也会正确识别英文 `bias_status` 的风险等级 emoji，避免出现 `乐观` 或 `🚨Safe` 这类中英混排/误报展示。
- 📰 **Tavily 时效新闻检索发布时间映射修复**（#782）— Tavily 在股票新闻和严格时效的情报维度中现在会显式使用 `topic="news"`，并兼容 `published_date` / `publishedDate` 两种发布时间字段；修复了 Tavily 明明返回结果却在后续硬过滤阶段被全部记为 `drop_unknown` 丢弃的问题，同时将机构分析、业绩预期、行业分析等分析型维度恢复为宽源搜索，不再被统一压缩成新闻模式。
- 💱 **持仓页汇率刷新禁用语义修正**（#772）— 当 `PORTFOLIO_FX_UPDATE_ENABLED=false` 时，`POST /api/v1/portfolio/fx/refresh` 现在会返回显式 `refresh_enabled=false` 与 `disabled_reason`，Web `/portfolio` 页面会明确提示“汇率在线刷新已被禁用”，不再误报“当前范围无可刷新的汇率对”。
- 🤖 **Agent timeout and config hardening** — `AGENT_ORCHESTRATOR_TIMEOUT_S` now also protects the legacy single-agent ReAct loop, parallel tool batches stop waiting once the remaining budget is exhausted, and invalid numeric `.env` values fall back to safe defaults with warnings instead of crashing startup.
- 🌐 **CORS wildcard + credentials compatibility** — `CORS_ALLOW_ALL=true` no longer combines `allow_origins=["*"]` with credentialed requests, avoiding browser-side cross-origin failures in demo/development setups.
- 🧭 **Unavailable Agent settings hidden from Web UI** — Deep Research / Event Monitor controls are now treated as compatibility-only metadata in the current branch and are removed from the Settings page to avoid exposing non-functional toggles.

### 文档

- 新增 Ollama 本地模型配置说明，同步更新 `README.md` 与 `docs/README_EN.md`（Fixes #690）
- 完善 Ollama 配置说明：`docs/full-guide.md` / `docs/full-guide_EN.md` 环境变量表与 Note 补充 `OLLAMA_API_BASE`，避免英文用户误以为 Ollama 不能作为独立配置入口；合并重复的 `OLLAMA_API_BASE` 条目为单一条目
- 明确文档同步治理边界：补充 `README.md`、专题文档、双语文档与交付说明之间的默认同步规则，减少后续文档漂移

## [3.8.0] - 2026-03-17

### 发布亮点

- 🎨 **Web 界面完成一轮骨架升级** — 新的 App Shell、侧边导航、主题能力、登录与系统设置流程已经串成统一体验，桌面端加载背景也完成对齐。
- 📈 **分析上下文继续补强** — 美股新增社交舆情情报，A 股补齐财报与分红结构化上下文，Tushare 新接入筹码分布和行业板块涨跌数据。
- 🔒 **运行稳定性与配置兼容性提升** — 退出登录会立即让旧会话失效，定时启动兼容旧配置，运行中的 `MAX_WORKERS` 调整和新闻时效窗口反馈更清晰。
- 💼 **持仓纠错链路更完整** — 超售会被前置拦截，错误交易/资金流水/公司行为可以直接删除回滚，便于修复脏数据。

### 新功能

- 📱 **美股社交舆情情报** — 新增 Reddit / X / Polymarket 社交媒体情绪数据源，为美股分析提供实时社交热度、情绪评分和提及量等补充指标；完全可选，仅在配置 `SOCIAL_SENTIMENT_API_KEY` 后对美股生效。
- 📊 **A 股财报与分红结构化增强**（Issue #710）— `fundamental_context.earnings.data` 新增 `financial_report` 与 `dividend` 字段；分红统一按“仅现金分红、税前口径”计算，并补充 `ttm_cash_dividend_per_share` 与 `ttm_dividend_yield_pct`；分析/历史 API 的 `details` 追加 `financial_report`、`dividend_metrics` 可选字段，保持 fail-open 与向后兼容。
- 🔍 **接入 Tushare 筹码与行业板块接口** — 新增筹码分布、行业板块涨跌数据获取能力，并统一纳入配置化数据源优先级；默认按上海时间区分盘中/盘后交易日取数，优先使用 Tushare 同花顺接口，必要时降级到东财。
- 🧱 **Web UI 基础骨架升级** — 重建共享设计令牌与通用组件，新增 App Shell、Theme Provider、侧边导航，并同步调整 Electron 加载背景，为 Web / Desktop 的统一体验打底。
- 🔐 **登录与系统设置流程重做** — 重构 Login、Settings 与 Auth 管理流程，补上显式的认证 setup-state 处理，并让 Web 端与运行时认证配置 API 行为对齐。
- 🧪 **前端回归与冒烟覆盖补强** — 新增并扩展登录、首页、聊天、移动端 Shell、设置页、回测入口等关键路径的组件测试与 Playwright smoke coverage。

### 变更

- 🧭 **页面接入新 Shell 布局契约** — Home、Chat、Settings、Backtest 已统一接入新的页面容器、抽屉和滚动约定，降低 UI 迁移期间的页面行为不一致。
- 💾 **设置页状态同步更稳** — 优化草稿保留、直接保存同步与冲突处理，减少模块级保存后前后端配置状态不一致的问题。
- 🎭 **登录页视觉基线回归** — 登录页恢复到既有 `006` 分支的视觉基线，同时保留新的认证状态逻辑和统一表单交互模型。
- 🏛️ **AI 协作治理资产加固** — 收敛并加强 `AGENTS.md`、`CLAUDE.md`、Copilot 指令和校验脚本的一致性约束，降低治理资产长期漂移风险。

### Added

- **Web UI foundation refresh** — rebuilt shared design tokens and common primitives, introduced the app shell, theme provider, sidebar navigation, and Electron loading background alignment for the upgraded desktop/web experience
- **Settings and auth workflow overhaul** — rebuilt the Login, Settings, and Auth management flows, added explicit auth setup-state handling, and aligned the Web UI with the runtime auth configuration APIs
- **UI regression coverage and smoke checks** — expanded targeted frontend tests and added Playwright smoke coverage for login, home, chat, mobile shell, settings, and backtest entry flows

### Changed

- **Shell-driven page integration** — aligned Home, Chat, Settings, and Backtest with the new shell layout contract so routing, drawer behavior, and page-level scrolling are consistent during the UI migration
- **Settings state consistency** — refined draft preservation, direct-save synchronization, and conflict handling so module-level saves no longer leave the page out of sync with backend config state
- **Login visual baseline** — restored the login page visual treatment to the established `006` branch baseline while keeping the newer auth-state logic and unified form interaction model

### 修复

- ⏰ **定时启动立即执行兼容旧配置**（Issue #726）— `SCHEDULE_RUN_IMMEDIATELY` 未设置时会回退读取 `RUN_IMMEDIATELY`，修复升级后旧 `.env` 在定时模式下的兼容性问题；同时澄清 `.env.example` / README 中两个配置项的适用范围，并注明 Outlook / Exchange 强制 OAuth2 暂不支持。
- 🧵 **运行期 `MAX_WORKERS` 配置生效与可解释性增强**（#633）— 修复异步分析队列未按 `MAX_WORKERS` 同步的问题；新增任务队列并发 in-place 同步机制（空闲即时生效、繁忙延后），并在设置保存反馈与运行日志中明确输出 `profile/max/effective`，减少“参数未生效”误解。
- 🔐 **退出登录立即失效现有会话** — `POST /api/v1/auth/logout` 现在会轮换 session secret，避免旧 cookie 在退出后仍可继续访问受保护接口；同浏览器标签页和并发页面会被同步登出。认证开启时，该接口也不再属于匿名白名单，未登录请求会返回 `401`，避免匿名请求触发全局 session 失效。
- 🧮 **Tushare 板块/筹码调用限流与跨日缓存修复** — 新增的 `trade_cal`、行业板块排行、筹码分布链路统一接入 `_check_rate_limit()`；交易日历缓存改为按自然日刷新，避免服务跨天运行后继续沿用旧交易日判断取数日期。
- 💼 **持仓超售拦截与错误流水恢复**（#718）— `POST /api/v1/portfolio/trades` 现在会在写入前校验可卖数量，超售返回 `409 portfolio_oversell`；持仓页新增交易 / 资金流水 / 公司行为删除能力，删除后会同步失效仓位缓存与未来快照，便于从错误流水中直接恢复。
- 📧 **邮件中文发件人名编码**（#708）— 邮件通知现在会对包含中文的 `EMAIL_SENDER_NAME` 自动做 RFC 2047 编码，并在异常路径补充 SMTP 连接清理，修复 GitHub Actions / QQ SMTP 下 `'ascii' codec can't encode characters` 导致的发送失败。
- 🐛 **港股 Agent 实时行情去重与快速路由** — 统一 `HK01810` / `1810.HK` / `01810` 等港股代码归一规则；港股实时行情改为直接走单次 `akshare_hk` 路径，避免按 A 股 source priority 重复触发同一失败接口；Agent 运行期对显式 `retriable=false` 的工具失败增加短路缓存，减少同轮分析中的重复失败调用。
- 📰 **新闻时效硬过滤与策略分窗**（#697）— 新增 `NEWS_STRATEGY_PROFILE`（`ultra_short/short/medium/long`）并与 `NEWS_MAX_AGE_DAYS` 统一计算有效窗口；搜索结果在返回后执行发布时间硬过滤（时间未知剔除、超窗剔除、未来仅容忍 1 天），并在历史 fallback 链路追加相同约束，避免旧闻再次进入“最新动态/风险警报”。

### 文档

- ☁️ **新增云服务器 Web 界面部署与访问教程**（Fixes #686）— 补充从云端部署到外部访问的落地说明，降低远程自托管门槛。
- 🌍 **补齐英文文档索引与协作文档** — 新增英文文档索引、贡献指南、Bot 命令文档，并补充中英双语 issue / PR 模板，方便中英文协作与外部贡献者理解项目入口。
- 🏷️ **本地化 README 补充 Trendshift badge** — 在多语言 README 中同步补上新版能力入口标识，减少中英文说明面不一致。

## [3.7.0] - 2026-03-15

### 新功能

- 💼 **持仓管理 P0 全功能上线**（#677，对应 Issue #627）
  - **核心账本与快照闭环**：新增账户、交易、现金流水、企业行为、持仓缓存、每日快照等核心数据模型与 API 端点；支持 FIFO / AVG 双成本法回放；同日事件顺序固定为 `现金 → 企业行为 → 交易`；持仓快照写入采用原子事务。
  - **券商 CSV 导入**：支持华泰 / 中信 / 招商首批适配，含列名别名兼容；两阶段接口（解析预览 + 确认提交）；`trade_uid` 优先、key-field hash 兜底的幂等去重；前导零股票代码完整保留。
  - **组合风险报告**：集中度风险（Top Positions + A 股板块口径）、历史回撤监控（支持回填缺失快照）、止损接近预警；多币种统一换算 CNY 口径；汲取失败时回退最近成功汇率并标记 stale。
  - **Web 持仓页**（`/portfolio`）：组合总览、持仓明细、集中度饼图、风险摘要、全组合 / 单账户切换；手工录入交易 / 资金流水 / 企业行为；内嵌账户创建入口；CSV 解析 + 提交闭环与券商选择器。
  - **Agent 持仓工具**：新增 `get_portfolio_snapshot` 数据工具，默认紧凑摘要，可选持仓明细与风险数据。
  - **事件查询 API**：新增 `GET /portfolio/trades`、`GET /portfolio/cash-ledger`、`GET /portfolio/corporate-actions`，支持日期过滤与分页。
  - **可扩展 Parser Registry**：应用级共享注册，支持运行时注册新券商；新增 `GET /portfolio/imports/csv/brokers` 发现接口。

- 🎨 **前端设计系统与原子组件库**（#662）
  - 引入渐进式双主题架构（HSL 变量化设计令牌），清理历史 Legacy CSS；重构 Button / Card / Badge / Collapsible / Input / Select 等 20+ 核心组件；新增 `clsx` + `tailwind-merge` 类名合并工具；提升历史记录、LLM 配置等页面可读性。

- ⚡ **分析 API 异步契约与启动优化**（#656）
  - 规范 `POST /api/v1/analysis/analyze` 异步请求的返回契约；优化服务启动辅助逻辑；修复前端报告类型联合定义与后端响应对齐问题。

### 修复

- 🔔 **Discord 环境变量向后兼容**（#659）：运行时新增 `DISCORD_CHANNEL_ID` → `DISCORD_MAIN_CHANNEL_ID` 的 fallback 读取；历史配置用户无需修改即可恢复 Discord Bot 通知；全部相关文档与 `.env.example` 对齐。
- 🔧 **GitHub Actions Node 24 升级**（#665）：将所有 GitHub 官方 actions 升级至 Node 24 兼容版本，消除 CI 日志中的 Node.js 20 deprecation warning（影响 2026-06-02 强制升级窗口）。
- 📅 **持仓页默认日期本地化**：手工录入表单默认日期改用本地时间（`getFullYear/Month/Date`），修复 UTC-N 时区用户在当天晚间出现日期偏移的问题。
- 🔁 **CSV 导入去重逻辑加固**：dedup hash 纳入行序号作为区分因子，确保同字段合法分笔成交不被误折叠；同时在 `trade_uid` 存在时也持久化 hash，防止混合来源重复写入。

### 变更

- `POST /api/v1/portfolio/trades` 在同账户内 `trade_uid` 冲突时返回 `409`。
- 持仓风险响应新增 `sector_concentration` 字段（增量扩展），原有 `concentration` 字段保持不变。
- 分析 API `analyze` 接口异步行为契约文档化；前端报告类型联合更新。

### 测试

- 新增持仓核心服务测试（FIFO / AVG 部分卖出、同日事件顺序、重复 `trade_uid` 返回 409、快照 API 契约）。
- 新增 CSV 导入幂等性、合法分笔成交不误去重、去重边界、风险阈值边界、汇率降级行为测试。
- 新增 Agent `get_portfolio_snapshot` 工具调用测试。
- 新增分析 API 异步契约回归测试。

## [3.6.0] - 2026-03-14

### Added
- 📊 **Web UI Design System** — implemented dual-theme architecture and terminal-inspired atomic UI components
- 📊 **UI Components Refactoring** — integrated `clsx` and `tailwind-merge` for robust class composition across Web UI

- 🗑️ **History batch deletion** — Web UI now supports multi-selection and batch deletion of analysis history; added `POST /api/v1/history/batch-delete` endpoint and `ConfirmDialog` component.
- 🔐 **Auth settings API** — new `POST /api/v1/auth/settings` endpoint to enable or disable Web authentication at runtime and set the initial admin password when needed
- openclaw Skill 集成指南 — 新增 [docs/openclaw-skill-integration.md](openclaw-skill-integration.md)，说明如何通过 openclaw Skill 调用 DSA API
- ⚙️ **LLM channel protocol/test UX** — `.env` and Web settings now share the same channel shape (`LLM_CHANNELS` + `LLM_<NAME>_PROTOCOL/BASE_URL/API_KEY/MODELS/ENABLED`); settings page adds per-channel connection testing, primary/fallback/vision model selection, and protocol-aware model prefixing
- 🤖 **Agent architecture Phase 0+1** — shared protocols (`AgentContext`, `AgentOpinion`, `StageResult`), extracted `run_agent_loop()` runner, `AGENT_ARCH` switch (`single`/`multi`), config registry entries
- 🔍 **Bot NL routing** — two-layer natural-language routing: cheap regex pre-filter (stock codes + finance keywords) → lightweight LLM intent parsing; controlled by `AGENT_NL_ROUTING=true`; supports multi-stock and strategy extraction
- 💬 **`/ask` multi-stock analysis** — comma or `vs` separated codes (max 5), parallel thread execution with 150s timeout (preserves partial results), Markdown comparison summary table at top
- 📋 **`/history` command** — per-user session isolation via `{platform}_{user_id}:{scope}` format (colon delimiter prevents prefix collision); lists both `/chat` and `/ask` sessions; view detail or clear
- 📊 **`/strategies` command** — lists available strategy YAML files grouped by category (趋势/形态/反转/框架) with ✅/⬜ activation status
- 🔧 **Backtest summary tools** — `get_strategy_backtest_summary` and `get_stock_backtest_summary` registered as read-only Agent tools
- ⚙️ **Agent auto-detection** — `is_agent_available()` auto-detects from `LITELLM_MODEL`; explicit `AGENT_MODE=true/false` takes full precedence
- 🏗️ **Multi-Agent orchestrator (Phase 2)** — `AgentOrchestrator` with 4 modes (`quick`/`standard`/`full`/`strategy`); drop-in replacement for `AgentExecutor` via `AGENT_ARCH=multi`; `BaseAgent` ABC with tool subset filtering, cached data injection, and structured `AgentOpinion` output
- 🧩 **Specialised agents (Phase 2-4)** — `TechnicalAgent` (8 tools, trend/MA/MACD/volume/pattern analysis), `IntelAgent` (news & sentiment, risk flag propagation), `DecisionAgent` (synthesis into Decision Dashboard JSON), `RiskAgent` (7 risk categories, two-level severity with soft/hard override)
- 📈 **Strategy system (Phase 3)** — `StrategyAgent` (per-strategy evaluation from YAML skills), `StrategyRouter` (rule-based regime detection → strategy selection), `StrategyAggregator` (weighted consensus with backtest performance factor)
- 🔬 **Deep Research agent (Phase 5)** — `ResearchAgent` with 3-phase approach (decompose → research sub-questions → synthesise report); token budget tracking; new `/research` bot command with aliases (`/深研`, `/deepsearch`)
- 🧠 **Memory & calibration (Phase 6)** — `AgentMemory` with prediction accuracy tracking, confidence calibration (activates after minimum sample threshold), strategy auto-weighting based on historical win rate
- 📊 **Portfolio Agent (Phase 7)** — `PortfolioAgent` for multi-stock portfolio analysis (position sizing, sector concentration, correlation risk, cross-market linkage, rebalance suggestions)
- 🔔 **Event-driven alerts (Phase 7)** — `EventMonitor` with `PriceAlert`, `VolumeAlert`, `SentimentAlert` rules; async checking, callback notifications, serializable persistence
- ⚙️ **New config entries** — `AGENT_ORCHESTRATOR_MODE`, `AGENT_RISK_OVERRIDE`, `AGENT_DEEP_RESEARCH_BUDGET`, `AGENT_MEMORY_ENABLED`, `AGENT_STRATEGY_AUTOWEIGHT`, `AGENT_STRATEGY_ROUTING` — all registered in `config.py` + `config_registry.py` (WebUI-configurable)

### Changed
- 🔐 **Auth password state semantics** — stored password existence is now tracked independently from auth enablement; when auth is disabled, `/api/v1/auth/status` returns `passwordSet=false` while preserving the saved password for future re-enable
- 🔐 **Auth settings re-enable hardening** — re-enabling auth with a stored password now requires `currentPassword`, and failed session creation rolls back the auth toggle to avoid lockout
- ♻️ **AgentExecutor refactored** — `_run_loop` delegates to shared `runner.run_agent_loop()`; removed duplicated serialization/parsing/thinking-label code
- ♻️ **Unified agent switch** — Bot, API, and Pipeline all use `config.is_agent_available()` instead of divergent `config.agent_mode` checks
- 📖 **README.md** — expanded Bot commands section (ask/chat/strategies/history), added NL routing note, updated agent mode description
- 📖 **.env.example** — added `AGENT_ARCH` and `AGENT_NL_ROUTING` configuration documentation
- 🔌 **Analysis API async contract** — `POST /api/v1/analysis/analyze` now documents distinct async `202` payloads for single-stock vs batch requests, and `report_type=full` is treated consistently with the existing full-report behavior

### Fixed
- 🐛 **Analysis API blank-code guardrails** — `POST /api/v1/analysis/analyze` now drops whitespace-only entries before batch enqueue and returns `400` when no valid stock code remains
- 🐛 **Bare `/api` SPA fallback** — unknown API paths now return JSON `404` consistently for both `/api/...` and the exact `/api` path
- 🎮 **Discord channel env compatibility** — runtime now accepts legacy `DISCORD_CHANNEL_ID` as a fallback for `DISCORD_MAIN_CHANNEL_ID`, and the docs/examples now use the same variable name as the actual workflow/config implementation
- 🐛 **Session secret rotation on Windows** — use atomic replace so auth toggles invalidate existing sessions even when `.session_secret` already exists
- 🐛 **Auth toggle atomicity** — persist `ADMIN_AUTH_ENABLED` before rotating session secret; on rotation failure, roll back to the previous auth state
- 🔧 **LLM runtime selection guardrails** — YAML 模式下渠道编辑器不再覆盖 `LITELLM_MODEL` / fallback / Vision；系统配置校验补上全部渠道禁用后的运行时来源检查，并修复 `vertexai/...` 这类协议别名模型被重复加前缀的问题
- 🐛 **Multi-stock `/ask` follow-up regressions** — portfolio overlay now shares the same timeout budget as the per-stock phase and is skipped on timeout instead of blocking the bot reply; `/history` now stores the readable per-stock summary instead of raw dashboard JSON; condensed multi-stock output now renders numeric `sniper_points` values
- 🐛 **Decision dashboard enum compatibility** — multi-agent `DecisionAgent` now keeps `decision_type` within the legacy `buy|hold|sell` contract and normalizes stray `strong_*` outputs before risk override, pipeline conversion, and downstream统计/通知汇总
- 🛟 **Multi-Agent partial-result fallback** — `IntelAgent` now caches parsed intel for downstream reuse, shared JSON parsing tolerates lightly malformed model output, and the orchestrator preserves/synthesizes a minimal dashboard on timeout or mid-pipeline parse failure instead of always collapsing to `50/观望/未知`
- 🐛 **Shared LiteLLM routing restored** — bot NL intent parsing and `ResearchAgent` planning/synthesis now reuse the same LiteLLM adapter / Router / fallback / `api_base` injection path as the main Agent flow, so `LLM_CHANNELS` / `LITELLM_CONFIG` / OpenAI-compatible deployments behave consistently
- 🐛 **Bot chat session backward compatibility** — `/chat` now keeps using the legacy `{platform}_{user_id}` session id when old history already exists, and `/history` can still list / view / clear those pre-migration sessions alongside the new `{platform}_{user_id}:chat` format
- 🐛 **EventMonitor unsupported rule rejection** — config validation/runtime loading now reject or skip alert types the monitor cannot actually evaluate yet, so schedule mode no longer silently accepts permanent no-op rules
- 🐛 **P0 基本面聚合稳定性修复** (#614) — 修复 `get_stock_info` 板块语义回归（新增 `belong_boards` 并保留 `boards` 兼容别名）、引入基本面上下文精简返回以控制 token、为基本面缓存增加最大条目淘汰，并补齐 ETF 总体状态聚合与 NaN 板块字段过滤，保证 fail-open 与最小入侵。
- 🔧 **GitHub Actions 搜索引擎环境变量补充** — 工作流新增 `MINIMAX_API_KEYS`、`BRAVE_API_KEYS`、`SEARXNG_BASE_URLS` 环境变量映射，使 GitHub Actions 用户可配置 MiniMax、Brave、SearXNG 搜索服务（此前 v3.5.0 已添加 provider 实现但缺少工作流配置）
- 🤖 **Multi-Agent runtime consistency** — `AGENT_MAX_STEPS` now propagates to each orchestrated sub-agent; added cooperative `AGENT_ORCHESTRATOR_TIMEOUT_S` budget to stop overlong pipelines before they cascade further
- 🔌 **Multi-Agent feature wiring** — `AGENT_RISK_OVERRIDE` now actively downgrades final dashboards on hard risk findings; `AGENT_MEMORY_ENABLED` now injects recent analysis memory + confidence calibration into specialised agents; multi-stock `/ask` now runs `PortfolioAgent` to add portfolio-level allocation and concentration guidance
- 🔔 **EventMonitor runtime wiring** — schedule mode can now load alert rules from `AGENT_EVENT_ALERT_RULES_JSON`, poll them at `AGENT_EVENT_MONITOR_INTERVAL_MINUTES`, and send triggered alerts through the existing notification service
- 🛠️ **Follow-up stability fixes** — multi-stock `/ask` now falls back to usable text output when dashboard JSON parsing fails; EventMonitor skips semantically invalid rules instead of aborting schedule startup; background alert polling now runs independently of the main scheduled analysis loop
- 🧪 **Multi-Agent regression coverage** — added orchestrator execution tests for `run()`, `chat()`, critical-stage failure, graceful degradation, and timeout handling
- 🧹 **PortfolioAgent cleanup** — `post_process()` now reuses shared JSON parsing and removed stale unused imports
- 🚦 **Bot async dispatch** — `CommandDispatcher` now exposes `dispatch_async()`; NL intent parsing and default command execution are offloaded from the event loop, DingTalk stream awaits async handlers directly, and Feishu stream processing is moved off the SDK callback thread
- 🌐 **Async webhook handler** — new `handle_webhook_async()` function in `bot/handler.py` for use from async contexts (e.g. FastAPI); calls `dispatch_async()` directly without thread bridging
- 🧵 **Feishu stream ThreadPoolExecutor** — replaced unbounded per-message `Thread` spawning with a capped `ThreadPoolExecutor(max_workers=8)` to prevent thread explosion under message bursts
- 🔒 **EventMonitor safety** — `_check_volume()` now safely handles `get_daily_data` returning `None` (no tuple-unpacking crash); `on_trigger` callbacks support both sync and async callables via `asyncio.to_thread`/`await`
- 🧹 **ResearchAgent dedup** — `_filtered_registry()` now delegates to `BaseAgent._filtered_registry()` instead of duplicating the filtering logic
- 🧹 **Bot trailing whitespace cleanup** — removed W291/W293 whitespace issues across `bot/handler.py`, `bot/dispatcher.py`, `bot/commands/base.py`, `bot/platforms/feishu_stream.py`, `bot/platforms/dingtalk_stream.py`
- 🐛 **Dispatcher `_parse_intent_via_llm` safety** — replaced fragile `'raw' in dir()` with `'raw' in locals()` for undefined-variable guard in `JSONDecodeError` handler
- 🐛 **筹码结构 LLM 未填写时兜底补全** (#589) — DeepSeek 等模型未正确填写 `chip_structure` 时，自动用数据源已获取的筹码数据补全，保证各模型展示一致；普通分析与 Agent 模式均生效
- 🐛 **历史报告狙击点位显示原始文本** (#452) — 历史详情页现优先展示 `raw_result.dashboard.battle_plan.sniper_points` 中的原始字符串，避免 `analysis_history` 数值列把区间、说明文字或复杂点位压缩成单个数字；保留原有数值列作为回退
- 🐛 **Session prefix collision** — user ID `123` could see sessions of user `1234` via `startswith`; fixed with colon delimiter in session_id format
- 🐛 **NL pre-filter false positives** — `re.IGNORECASE` caused `[A-Z]{2,5}` to match common English words like "hello"; removed global flag, use inline `(?i:...)` only for English finance keywords
- 🐛 **Dotted ticker in strategy args** — `_get_strategy_args()` didn't recognize `BRK.B` as a stock code, leaving it in strategy text; now accepts `TICKER.CLASS` format
- ⏱️ **efinance 长调用挂起修复** (#660) — 为所有 efinance API 调用引入 `_ef_call_with_timeout()` 包装（默认 30 秒，可通过 `EFINANCE_CALL_TIMEOUT` 配置）；使用 `executor.shutdown(wait=False)` 确保超时后不再阻塞主线程，彻底消除 81 分钟挂起问题
- 🛡️ **类型安全内容完整性检查** (#660) — `check_content_integrity()` 现在将非字符串类型的 `operation_advice` / `analysis_summary` 视为缺失字段，避免下游 `get_emoji()` 因 `dict.strip()` 崩溃
- 📄 **报告保存与通知解耦** (#660) — `_save_local_report()` 不再依赖 `send_notification` 标志触发，`--no-notify` 模式下本地报告照常保存
- 🔄 **operation_advice 字典归一化** (#660) — Pipeline 和 BacktestEngine 现在将 LLM 返回的 `dict` 格式 `operation_advice` 通过 `decision_type`（不区分大小写）映射为标准字符串，防止因模型输出格式变化导致崩溃
- 🛡️ **runner.py usage None 防护** (#660) — `response.usage` 为 `None` 时不再抛出 `AttributeError`，回退为 0 token 计数
- 📋 **orchestrator 静默失败改为日志警告** (#660) — `IntelAgent` / `RiskAgent` 阶段失败现在记录 `WARNING` 而非静默跳过，便于诊断

### Notes
- ⚠️ **Multi-worker auth toggles** — runtime auth updates are process-local; multi-worker deployments must restart/roll workers to keep auth state consistent

## [3.5.0] - 2026-03-12

### Added
- 📊 **Web UI full report drawer** (Fixes #214) — history page adds "Full Report" button to display the complete Markdown analysis report in a side drawer; new `GET /api/v1/history/{record_id}/markdown` endpoint
- 📊 **LLM cost tracking** — all LLM calls (analysis, agent, market review) recorded in `llm_usage` table; new `GET /api/v1/usage/summary?period=today|month|all` endpoint returns aggregated token usage by call type and model
- 🔍 **SearXNG search provider** (Fixes #550) — quota-free self-hosted search fallback; priority: Bocha > Tavily > Brave > SerpAPI > MiniMax > SearXNG
- 🔍 **MiniMax web search provider** — `MiniMaxSearchProvider` with circuit breaker (3 failures → 300s cooldown) and dual time-filtering; configured via `MINIMAX_API_KEYS`
- 🤖 **Agent models discovery API** — `GET /api/v1/agent/models` returns available model deployments (primary/fallback/source/api_base) for Web UI model selector
- 🤖 **Agent chat export & send** (#495) — export conversation to .md file; send to configured notification channels; new `POST /api/v1/agent/chat/send`
- 🤖 **Agent background execution** (#495) — analysis continues when switching pages; badge notification on completion; auto-cancel in-progress stream on session switch
- 📝 **Report Engine P0** — Pydantic schema validation for LLM JSON; Jinja2 templates (markdown/wechat/brief) with legacy fallback; content integrity checks with retry; brief mode (`REPORT_TYPE=brief`); history signal comparison
- 📦 **Smart import** — multi-source import from image/CSV/Excel/clipboard; Vision LLM extracts code+name+confidence; name→code resolver (local map + pinyin + AkShare); confidence-tiered confirmation
- ⚙️ **GitHub Actions LiteLLM config** — workflow supports `LITELLM_CONFIG`/`LITELLM_CONFIG_YAML` for flexible AI provider configuration
- ⚙️ **Config engine refactor & system API** (#602) — unified config registry, validation and API exposure
- 📖 **LLM configuration guide** — new `docs/LLM_CONFIG_GUIDE.md` covering 3-tier config, quick start, Vision/Agent/troubleshooting

### Fixed
- 🐛 **analyze_trend always reports No historical data** (#600) — now fetches from DB/DataFetcher instead of broken `get_analysis_context`
- 🐛 **Chip structure fallback when LLM omits it** (#589) — auto-fills from data source chip data for consistent display across models
- 🐛 **History sniper points show raw text** (#452) — prioritizes original strings over compressed numeric values
- 🐛 **GitHub Actions ENABLE_CHIP_DISTRIBUTION configurable** (#617) — no longer hardcoded, supports vars/secrets override
- 🐛 **`.env` save preserves comments and blank lines** — Web settings no longer destroys `.env` formatting
- 🐛 **Agent model discovery fixes** — legacy mode includes LiteLLM-native providers; source detection aligned with runtime; fallback deployments no longer expanded per-key
- 🐛 **Stooq US stock previous close semantics** — no longer misuses open price as previous close
- 🐛 **Stock name prefetch regression** — prioritizes local `STOCK_NAME_MAP` before remote queries
- 🐛 **AkShare limit-up/down calculation** (#555) — fixed market analysis statistics
- 🐛 **AkShare Tencent source field index & ETF quote mapping** (#579)
- 🐛 **Pytdx stock name cache pagination** (#573) — prevents cache overflow
- 🐛 **PushPlus oversized report chunking** (#489) — auto-segments long content
- 🐛 **Agent chat cancel & switch** (#495) — cancel no longer misreports as failure; fast switch no longer overwrites stream state
- 🐛 **MiniMax search status in `/status` command** (#587)
- 🐛 **config_registry duplicate BOCHA_API_KEYS** — removed duplicate dict entry that silently overwrote config

### Changed
- 🔎 **Fetcher failure observability** — logs record start/success/failure with elapsed time, failover transitions; Efinance/Akshare include upstream endpoint and classified failure categories
- ♻️ **Data source resilience & cleanup** (#602) — fallback chain optimization
- ♻️ **Image extract API response extension** — new `items` field (code/name/confidence); `codes` preserved for backward compatibility
- ♻️ **Import parse error messages** — specific failure reasons for Excel/CSV; improved logging with file type and size

### Docs
- 📖 LLM config guide refactored for clarity (#583)
- 📖 `image-extract-prompt.md` with full prompt documentation
- 📖 AkShare fallback cache TTL documentation
## [3.4.10] - 2026-03-07

### Fixed
- 🐛 **EfinanceFetcher ETF OHLCV data** (#541, #527) — switch `_fetch_etf_data` from `ef.fund.get_quote_history` (NAV-only, no OHLCV, no `beg`/`end` params) to `ef.stock.get_quote_history`; ETFs now return proper open/high/low/close/volume/amount instead of zeros; remove obsolete NAV column mappings from `_normalize_data`
- 🐛 **tiktoken 0.12.0 `Unknown encoding cl100k_base`** (#537) — pin `tiktoken>=0.8.0,<0.12.0` in requirements.txt to avoid plugin-registration regression introduced in 0.12.0
- 🐛 **Web UI API error classification** (#540) — frontend no longer treats every HTTP 400 as the same "server/network" failure; now distinguishes Agent disabled / missing params / model-tool incompatibility / upstream LLM errors / local connection failures
- 🐛 **北交所代码识别失败** (#491, #533) — 8/4/92 开头的 6 位代码现正确识别为北交所；Tushare/Akshare/Yfinance 等数据源支持 .BJ 或 bj 前缀；Baostock/Pytdx 对北交所代码显式切换数据源；避免误判上海 B 股 900xxx
- 🐛 **狙击点位解析错误** (#488, #532) — 理想买入/二次买入等字段在无「元」字时误提取括号内技术指标数字；现先截去第一个括号后内容再提取

### Added
- **Markdown-to-image for dashboard report** (#455, #535) — 个股日报汇总支持 markdown 转图片推送（Telegram、WeChat、Custom、Email），与大盘复盘行为一致
- **markdown-to-file engine** (#455) — `MD2IMG_ENGINE=markdown-to-file` 可选，对 emoji 支持更好，需 `npm i -g markdown-to-file`
- **PREFETCH_REALTIME_QUOTES** (#455) — 设为 `false` 可禁用实时行情预取，避免 efinance/akshare_em 全市场拉取
- **Stock name prefetch** (#455) — 分析前预取股票名称，减少报告中「股票xxxxx」占位符
- 📊 **分析报告模型标记** (#528, #534) — 在分析报告 meta、报告末尾、推送内容中展示 `model_used`（完整 LLM 模型名）；Agent 多轮调用时记录并展示每轮实际使用的模型（支持 fallback 切换）

### Changed
- **Enhanced markdown-to-image failure warning** (#455) — 转图失败时提示具体依赖（wkhtmltopdf 或 m2f）
- **WeChat-only image routing optimization** (#455) — 仅配置企业微信图片时，不再对完整报告做冗余转图，避免误导性失败日志
- **Stock name prefetch lightweight mode** (#455) — 名称预取阶段跳过 realtime quote 查询，减少额外网络开销

## [3.4.9] - 2026-03-06

### Added
- 🧠 **Structured config validation** — `ConfigIssue` dataclass and `validate_structured()` with severity-aware logging; `CONFIG_VALIDATE_MODE=strict` aborts startup on errors
- 🖼️ **Vision model config** — `VISION_MODEL` and `VISION_PROVIDER_PRIORITY` for image stock extraction; provider fallback (Gemini → Anthropic → OpenAI → DeepSeek) when primary fails
- 🚀 **CLI init wizard** — `python -m dsa init` 3-step interactive bootstrap (model → data source → notification), 9 provider presets, incremental merge by default
- 🔧 **Multi-channel LLM support** with visual channel editor (#494)

### Changed
- ♻️ **Vision extraction** — migrated from gemini-3 hardcode to `litellm.completion()` with configurable model and provider fallback; `OPENAI_VISION_MODEL` deprecated in favor of `VISION_MODEL`
- ♻️ **Market analyzer** — uses `Analyzer.generate_text()` for LLM calls; fixes bypass and Anthropic `AttributeError` when using non-Router path
- ♻️ **Config validation refinements** — test_env output format syncs with `validate_structured` (severity-aware ✓/✗/⚠/·); Vision key warning when `VISION_MODEL` set but no provider API key; market_analyzer test covers `generate_market_review` fallback when `generate_text` returns None
- ⚙️ **Auto-tag workflow defaults to NO tag** — only tags when commit message explicitly contains `#patch`, `#minor`, or `#major`
- ♻️ **Formatter and notification refactor** (#516)

### Fixed
- 🐛 **STOCK_LIST not refreshed on scheduled runs** — `.env` or WebUI changes to `STOCK_LIST` now hot-reload before each scheduled analysis (#529)
- 🐛 **WebUI fails to load with MIME type error** — SPA fallback route now resolves correct `Content-Type` for JS/CSS files (#520)
- 🐛 **AstrBot sender docstring misplaced** — `import time` placed before docstring in `_send_astrbot`, causing it to become dead code
- 🐛 **Telegram Markdown link escaping** — `_convert_to_telegram_markdown` escaped `[]()` characters, breaking all Markdown links in reports
- 🐛 **Duplicate `discord_bot_status` field** in Config dataclass — second declaration silently shadowed the first
- 🧹 **Unused imports** — removed `shutil`/`subprocess` from `main.py`
- 🔧 **Config validation and Vision key check** (#525)

### Docs
- 📝 Clarified GitHub Actions non-trading-day manual run controls (`TRADING_DAY_CHECK_ENABLED` + `force_run`) for Issue #461 / PR #466

## [3.4.8] - 2026-03-02

### Fixed
- 🐛 **Desktop exe crashes on startup with `FileNotFoundError`** — PyInstaller build was missing litellm's JSON data files (e.g. `model_prices_and_context_window_backup.json`). Added `--collect-data litellm` to both Windows and macOS build scripts so the files are correctly bundled in the executable.

### CI
- 🔧 Cache Electron binaries on macOS CI runners to prevent intermittent EOF download failures when fetching `electron-vX.Y.Z-darwin-*.zip` from GitHub CDN
- 🔧 Fix macOS DMG `hdiutil Resource busy` error during desktop packaging

### Docs
- 📝 Clarify non-trading-day manual run controls for GitHub Actions (`TRADING_DAY_CHECK_ENABLED` + `force_run`) (#474)

## [3.4.7] - 2026-02-28

### Added
- 🧠 **CN/US Market Strategy Blueprint System** (#395) — market review prompt injects region-specific strategy blueprints with position sizing and risk trigger recommendations

### Fixed
- 🐛 **`TRADING_DAY_CHECK_ENABLED` env var and `--force-run` for GitHub Actions** (#466)
- 🐛 **Agent pipeline preserved resolved stock names** (#464) — placeholder names no longer leak into reports
- 🐛 **Code cleanup** (#462, Fixes #422)
- 🐛 **WebUI auto-build on startup** (#460)
- 🐛 **ARCH_ARGS unbound variable** (#458)
- 🐛 **Time zone inconsistency & right panel flash** (#439)

### Docs
- 📝 Clarify potential ambiguities in code (#343)
- 📝 ENABLE_EASTMONEY_PATCH guidance for Issue #453 (#456)

## [3.4.0] - 2026-02-27

### Added
- 📡 **LiteLLM Direct Integration + Multi API Key Support** (#454, Fixes #421 #428)
  - Removed native SDKs (google-generativeai, google-genai, anthropic); unified through `litellm>=1.80.10`
  - New config: `LITELLM_MODEL`, `LITELLM_FALLBACK_MODELS`, `GEMINI_API_KEYS`, `ANTHROPIC_API_KEYS`, `OPENAI_API_KEYS`
  - Multi-key auto-builds LiteLLM Router (simple-shuffle) with 429 cooldown
  - **Breaking**: `.env` `GEMINI_MODEL` (no prefix) only for fallback; explicit config must include provider prefix

### Changed
- ♻️ **Notification Refactoring** (#435) — extracted 10 sender classes into `src/notification_sender/`

### Fixed
- 🐛 LLM NoneType crash, history API 422, sniper points extraction
- 🐛 Auto-build frontend on WebUI startup — `WEBUI_AUTO_BUILD` env var (default `true`)
- 🐛 Docker explicit project name (#448)
- 🐛 Bocha search SSL retry (#445, #446) — transient errors retry up to 3 times
- 🐛 Gemini google-genai SDK migration (Fixes #440, #444)
- 🐛 Mobile home page scrolling (Fixes #419, #433)
- 🐛 History list scroll reset (#431)
- 🐛 Settings save button false positive (fixes #417, #430)

## [3.3.22] - 2026-02-26

### Added
- 💬 **Chat History Persistence** (Fixes #400, #414) — `/chat` page survives refresh, sidebar session list
- 🎨 Project VI Assets — logo icon set, PSD, vector, banner (#425)
- 🚀 Desktop CI Auto-Release (#426) — Windows + macOS parallel builds

### Fixed
- 🐛 Agent Reasoning 400 & LiteLLM Proxy (fixes #409, #427)
- 🐛 Discord chunked sending (#413) — `DISCORD_MAX_WORDS` config
- 🐛 yfinance shared DataFrame (#412)
- 🐛 sniper_points parsing (#408)
- 🐛 Agent framework category missing (#406)
- 🐛 Date inconsistency & query id (fixes #322, #363)

## [3.3.12] - 2026-02-24

### Added
- 📈 **Intraday Realtime Technical Indicators** (Issue #234, #397) — MA calculated from realtime price, config: `ENABLE_REALTIME_TECHNICAL_INDICATORS`
- 🤖 **Agent Strategy Chat** (#367) — full ReAct pipeline, 11 YAML strategies, SSE streaming, multi-turn chat
- 📢 PushPlus Group Push — `PUSHPLUS_TOPIC` (#402)
- 📅 Trading Day Check (Issue #373, #375) — `TRADING_DAY_CHECK_ENABLED`, `--force-run`

### Fixed
- 🐛 DeepSeek reasoning mode (Issue #379, #386)
- 🐛 Agent news intel persistence (Fixes #396, #405)
- 🐛 Bare except clauses replaced with `except Exception` (#398)
- 🐛 UUID fallback for HTTP non-secure context (fixes #377, #381)
- 🐛 Docker DNS resolution (Fixes #372, #374)
- 🐛 Agent session/strategy bugs — multiple follow-up fixes for #367
- 🐛 yfinance parallel download data filtering

### Changed
- Market review strategy consistency — unified cn/us template
- Agent test assertions updated (`6 -> 11`)


## [3.2.11] - 2026-02-23

### 修复（#patch）
- 🐛 **StockTrendAnalyzer 从未执行** (Issue #357)
  - 根因：`get_analysis_context` 仅返回 2 天数据且无 `raw_data`，pipeline 中 `raw_data in context` 始终为 False
  - 修复：Step 3 直接调用 `get_data_range` 获取 90 日历天（约 60 交易日）历史数据用于趋势分析
  - 改善：趋势分析失败时用 `logger.warning(..., exc_info=True)` 记录完整 traceback

## [3.2.10] - 2026-02-22

### 新增
- ⚙️ 支持 `RUN_IMMEDIATELY` 配置项，设为 `true` 时定时任务触发后立即执行一次分析，无需等待首个定时点

### 修复
- 🐛 修复 Web UI 页面居中问题
- 🐛 修复 Settings 返回 500 错误

## [3.2.9] - 2026-02-22

### 修复
- 🐛 **ETF 分析仅关注指数走势**（Issue #274）
  - 美股/港股 ETF（如 VOO、QQQ）与 A 股 ETF 不再纳入基金公司层面风险（诉讼、声誉等）
  - 搜索维度：ETF/指数专用 risk_check、earnings、industry 查询，避免命中基金管理人新闻
  - AI 提示：指数型标的分析约束，`risk_alerts` 不得出现基金管理人公司经营风险

## [3.2.8] - 2026-02-21

### 修复
- 🐛 **BOT 与 WEB UI 股票代码大小写统一**（Issue #355）
  - BOT `/analyze` 与 WEB UI 触发分析的股票代码统一为大写（如 `aapl` → `AAPL`）
  - 新增 `canonical_stock_code()`，在 BOT、API、Config、CLI、task_queue 入口处规范化
  - 历史记录与任务去重逻辑可正确识别同一股票（大小写不再影响）

## [3.2.7] - 2026-02-20

### 新增
- 🔐 **Web 页面密码验证**（Issue #320, #349）
  - 支持 `ADMIN_AUTH_ENABLED=true` 启用 Web 登录保护
  - 首次访问在网页设置初始密码；支持「系统设置 > 修改密码」和 CLI `python -m src.auth reset_password` 重置

## [3.2.6] - 2026-02-20
### ⚠️ 破坏性变更（Breaking Changes）

- **历史记录 API 变更 (Issue #322)**
  - 路由变更：`GET /api/v1/history/{query_id}` → `GET /api/v1/history/{record_id}`
  - 参数变更：`query_id` (字符串) → `record_id` (整数)
  - 新闻接口变更：`GET /api/v1/history/{query_id}/news` → `GET /api/v1/history/{record_id}/news`
  - 原因：`query_id` 在批量分析时可能重复，无法唯一标识单条历史记录。改用数据库主键 `id` 确保唯一性
  - 影响范围：使用旧版历史详情 API 的所有客户端需同步更新

### 修复
- 修复美股（如 ADBE）技术指标矛盾：akshare 美股复权数据异常，统一美股历史数据源为 YFinance（Issue #311）
- 🐛 **历史记录查询和显示问题 (Issue #322)**
  - 修复历史记录列表查询中日期不一致问题：使用明天作为 endDate，确保包含今天全天的数据
  - 修复服务器 UI 报告选择问题：原因是多条记录共享同一 `query_id`，导致总是显示第一条。现改用 `analysis_history.id` 作为唯一标识
  - 历史详情、新闻接口及前端组件已全面适配 `record_id`
  - 新增后台轮询（每 30s）与页面可见性变更时静默刷新历史列表，确保 CLI 发起的分析完成后前端能及时同步，使用 `silent` 模式避免触发 loading 状态
- 🐛 **美股指数实时行情与日线数据** (Issue #273)
  - 修复 SPX、DJI、IXIC、NDX、VIX、RUT 等美股指数无法获取实时行情的问题
  - 新增 `us_index_mapping` 模块，将用户输入（如 SPX）映射为 Yahoo Finance 符号（如 ^GSPC）
  - 美股指数与美股股票日线数据直接路由至 YfinanceFetcher，避免遍历不支持的数据源
  - 消除重复的美股识别逻辑，统一使用 `is_us_stock_code()` 函数

### 优化
- 🎨 **首页输入栏与 Market Sentiment 布局对齐优化**
  - 股票代码输入框左缘与历史记录 glass-card 框左对齐
  - 分析按钮右缘与 Market Sentiment 外框右对齐
  - Market Sentiment 卡片向下拉伸填满格子，消除与 STRATEGY POINTS 之间的空隙
  - 窄屏时输入栏填满宽度，响应式对齐保持一致

## [3.2.5] - 2026-02-19

### 新增
- 🌍 **大盘复盘可选区域**（Issue #299）
  - 支持 `MARKET_REVIEW_REGION` 环境变量：`cn`（A股）、`us`（美股）、`both`（两者）
  - us 模式使用 SPX/纳斯达克/道指/VIX 等指数；both 模式可同时复盘 A 股与美股
  - 默认 `cn`，保持向后兼容

## [3.2.4] - 2026-02-18

### 修复
- 🐛 **统一美股数据源为 YFinance**（Issue #311）
  - akshare 美股复权数据异常，统一美股历史数据源为 YFinance
  - 修复 ADBE 等美股股票技术指标矛盾问题

## [3.2.3] - 2026-02-18

### 修复
- 🐛 **标普500实时数据缺失**（Issue #273）
  - 修复 SPX、DJI、IXIC、NDX、VIX、RUT 等美股指数无法获取实时行情的问题
  - 新增 `us_index_mapping` 模块，将用户输入（如 SPX）映射为 Yahoo Finance 符号（如 `^GSPC`）
  - 美股指数与美股股票日线数据直接路由至 YfinanceFetcher，避免遍历不支持的数据源

## [3.2.2] - 2026-02-16

### 新增
- 📊 **PE 指标支持**（Issue #296）
  - AI System Prompt 增加 PE 估值关注
- 📰 **新闻时效性筛查**（Issue #296）
  - `NEWS_MAX_AGE_DAYS`：新闻最大时效（天），默认 3，避免使用过时信息
- 📈 **强势趋势股乖离率放宽**（Issue #296）
  - `BIAS_THRESHOLD`：乖离率阈值（%），默认 5.0，可配置
  - 强势趋势股（多头排列且趋势强度 ≥70）自动放宽乖离率到 1.5 倍

## [3.2.1] - 2026-02-16

### 新增
- 🔧 **东财接口补丁可配置开关**
  - 支持 `EFINANCE_PATCH_ENABLED` 环境变量开关东财接口补丁（默认 `true`）
  - 补丁不可用时可降级关闭，避免影响主流程

## [3.2.0] - 2026-02-15

### 新增
- 🔒 **CI 门禁统一（P0）**
  - 新增 `scripts/ci_gate.sh` 作为后端门禁单一入口
  - 主 CI 改为 `backend-gate`、`docker-build`、`web-gate` 三段式
  - CI 触发改为所有 PR，避免 Required Checks 因路径过滤缺失而卡住合并
  - `web-gate` 支持前端路径变更按需触发
  - 新增 `network-smoke` 工作流承载非阻断网络场景回归
- 📦 **发布链路收敛（P0）**
  - `docker-publish` 调整为 tag 主触发，并增加发布前门禁校验
  - 手动发布增加 `release_tag` 输入与 semver/changelog 强校验
  - 发布前新增 Docker smoke（关键模块导入）
- 📝 **PR 模板升级（P0）**
  - 增加背景、范围、验证命令与结果、回滚方案、Issue 关联等必填项
- 🤖 **AI 审查覆盖增强（P0）**
  - `pr-review` 纳入 `.github/workflows/**` 范围
  - 新增 `AI_REVIEW_STRICT` 开关，可选将 AI 审查失败升级为阻断

## [3.1.13] - 2026-02-15

### 新增
- 📊 **仅分析结果摘要**（Issue #262）
  - 支持 `REPORT_SUMMARY_ONLY` 环境变量，设为 `true` 时只推送汇总，不含个股详情
  - 默认 `false`，多股时适合快速浏览

## [3.1.12] - 2026-02-15

### 新增
- 📧 **个股与大盘复盘合并推送**（Issue #190）
  - 支持 `MERGE_EMAIL_NOTIFICATION` 环境变量，设为 `true` 时将个股分析与大盘复盘合并为一次推送
  - 默认 `false`，减少邮件数量、降低被识别为垃圾邮件的风险

## [3.1.11] - 2026-02-15

### 新增
- 🤖 **Anthropic Claude API 支持**（Issue #257）
  - 支持 `ANTHROPIC_API_KEY`、`ANTHROPIC_MODEL`、`ANTHROPIC_TEMPERATURE`、`ANTHROPIC_MAX_TOKENS`
  - AI 分析优先级：Gemini > Anthropic > OpenAI
- 📷 **从图片识别股票代码**（Issue #257）
  - 上传自选股截图，通过 Vision LLM 自动提取股票代码
  - API: `POST /api/v1/stocks/extract-from-image`；支持 JPEG/PNG/WebP/GIF，最大 5MB
  - 支持 `OPENAI_VISION_MODEL` 单独配置图片识别模型
- ⚙️ **通达信数据源手动配置**（Issue #257）
  - 支持 `PYTDX_HOST`、`PYTDX_PORT` 或 `PYTDX_SERVERS` 配置自建通达信服务器

## [3.1.10] - 2026-02-15

### 新增
- ⚙️ **立即运行配置**（Issue #332）
  - 支持 `RUN_IMMEDIATELY` 环境变量，`true` 时定时任务启动后立即执行一次
- 🐛 修复 Docker 构建问题

## [3.1.9] - 2026-02-14

### 新增
- 🔌 **东财接口补丁机制**
  - 新增 `patch/eastmoney_patch.py` 修复 efinance 上游接口变更
  - 不影响其他数据源的正常运行

## [3.1.8] - 2026-02-14

### 新增
- 🔐 **Webhook 证书校验开关**（Issue #265）
  - 支持 `WEBHOOK_VERIFY_SSL` 环境变量，可关闭 HTTPS 证书校验以支持自签名证书
  - 默认保持校验，关闭存在 MITM 风险，仅建议在可信内网使用

## [3.1.7] - 2026-02-14

### 修复
- 🐛 修复包导入错误（package import error）

## [3.1.6] - 2026-02-13

### 修复
- 🐛 修复 `news_intel` 中 `query_id` 不一致问题

## [3.1.5] - 2026-02-13

### 新增
- 📷 **Markdown 转图片通知**（Issue #289）
  - 支持 `MARKDOWN_TO_IMAGE_CHANNELS` 配置，对 Telegram、企业微信、自定义 Webhook（Discord）、邮件发送图片格式报告
  - 邮件为内联附件，增强对不支持 HTML 客户端的兼容性
  - 需安装 `wkhtmltopdf` 和 `imgkit`

## [3.1.4] - 2026-02-12

### 新增
- 📧 **股票分组发往不同邮箱**（Issue #268）
  - 支持 `STOCK_GROUP_N` + `EMAIL_GROUP_N` 配置，不同股票组报告发送到对应邮箱
  - 大盘复盘发往所有配置的邮箱

## [3.1.3] - 2026-02-12

### 修复
- 🐛 修复 Docker 内运行时通过页面修改配置报错 `[Errno 16] Device or resource busy` 的问题

## [3.1.2] - 2026-02-11

### 修复
- 🐛 修复 Docker 一致性问题，解决关键批次处理与通知 Bug

## [3.1.1] - 2026-02-11

### 变更
- ♻️ `API_HOST` → `WEBUI_HOST`：Docker Compose 配置项统一

## [3.1.0] - 2026-02-11

### 新增
- 📊 **ETF 支持增强与代码规范化**
  - 统一各数据源 ETF 代码处理逻辑
  - 新增 `canonical_stock_code()` 统一代码格式，确保数据源路由正确

## [3.0.5] - 2026-02-08

### 修复
- 🐛 修复信号 emoji 与建议不一致的问题（复合建议如"卖出/观望"未正确映射）
- 🐛 修复 `*ST` 股票名在微信/Dashboard 中 markdown 转义问题
- 🐛 修复 `idx.amount` 为 None 时大盘复盘 TypeError
- 🐛 修复分析 API 返回 `report=None` 及 ReportStrategy 类型不一致问题
- 🐛 修复 Tushare 返回类型错误（dict → UnifiedRealtimeQuote）及 API 端点指向

### 新增
- 📊 大盘复盘报告注入结构化数据（涨跌统计、指数表格、板块排名）
- 🔍 搜索结果 TTL 缓存（500 条上限，FIFO 淘汰）
- 🔧 Tushare Token 存在时自动注入实时行情优先级
- 📰 新闻摘要截断长度 50→200 字

### 优化
- ⚡ 补充行情字段请求限制为最多 1 次，减少无效请求

## [3.0.4] - 2026-02-07

### 新增
- 📈 **回测引擎** (PR #269)
  - 新增基于历史分析记录的回测系统，支持收益率、胜率、最大回撤等指标评估
  - WebUI 集成回测结果展示

## [3.0.3] - 2026-02-07

### 修复
- 🐛 修复狙击点位数据解析错误问题 (PR #271)

## [3.0.2] - 2026-02-06

### 新增
- ✉️ 可配置邮件发送者名称 (PR #272)
- 🌐 外国股票支持英文关键词搜索

## [3.0.1] - 2026-02-06

### 修复
- 🐛 修复 ETF 实时行情获取、市场数据回退、企业微信消息分块问题
- 🔧 CI 流程简化

## [3.0.0] - 2026-02-06

### 移除
- 🗑️ **移除旧版 WebUI**
  - 删除基于 `http.server.ThreadingHTTPServer` 的旧版 WebUI（`web/` 包）
  - 旧版 WebUI 的功能已完全被 FastAPI（`api/`）+ React 前端替代
  - `--webui` / `--webui-only` 命令行参数标记为弃用，自动重定向到 `--serve` / `--serve-only`
  - `WEBUI_ENABLED` / `WEBUI_HOST` / `WEBUI_PORT` 环境变量保持兼容，自动转发到 FastAPI 服务
  - `webui.py` 保留为兼容入口，启动时直接调用 FastAPI 后端
  - Docker Compose 中移除 `webui` 服务定义，统一使用 `server` 服务

### 变更
- ♻️ **服务层重构**
  - 将 `web/services.py` 中的异步任务服务迁移至 `src/services/task_service.py`
  - Bot 分析命令（`bot/commands/analyze.py`）改为使用 `src.services.task_service`
  - Docker 环境变量 `WEBUI_HOST`/`WEBUI_PORT` 更名为 `API_HOST`/`API_PORT`（旧名仍兼容）

## [2.3.0] - 2026-02-01

### 新增
- 🇺🇸 **增强美股支持** (Issue #153)
  - 实现基于 Akshare 的美股历史数据获取 (`ak.stock_us_daily()`)
  - 实现基于 Yfinance 的美股实时行情获取（优先策略）
  - 增加对不支持数据源（Tushare/Baostock/Pytdx/Efinance）的美股代码过滤和快速降级

### 修复
- 🐛 修复 AMD 等美股代码被误识别为 A 股的问题 (Issue #153)

## [2.2.5] - 2026-02-01

### 新增
- 🤖 **AstrBot 消息推送** (PR #217)
  - 新增 AstrBot 通知渠道，支持推送到 QQ 和微信
  - 支持 HMAC SHA256 签名验证，确保通信安全
  - 通过 `ASTRBOT_URL` 和 `ASTRBOT_TOKEN` 配置

## [2.2.4] - 2026-02-01

### 新增
- ⚙️ **可配置数据源优先级** (PR #215)
  - 支持通过环境变量（如 `YFINANCE_PRIORITY=0`）动态调整数据源优先级
  - 无需修改代码即可优先使用特定数据源（如 Yahoo Finance）

## [2.2.3] - 2026-01-31

### 修复
- 📦 更新 requirements.txt，增加 `lxml_html_clean` 依赖以解决兼容性问题

## [2.2.2] - 2026-01-31

### 修复
- 🐛 修复代理配置区分大小写问题 (fixes #211)

## [2.2.1] - 2026-01-31

### 修复
- 🐛 **YFinance 兼容性修复** (PR #210, fixes #209)
  - 修复新版 yfinance 返回 MultiIndex 列名导致的数据解析错误

## [2.2.0] - 2026-01-31

### 新增
- 🔄 **多源回退策略增强**
  - 实现了更健壮的数据获取回退机制 (feat: multi-source fallback strategy)
  - 优化了数据源故障时的自动切换逻辑

### 修复
- 🐛 修复 analyzer 运行后无法通过改 .env 文件的 stock_list 内容调整跟踪的股票

## [2.1.14] - 2026-01-31

### 文档
- 📝 更新 README 和优化 auto-tag 规则

## [2.1.13] - 2026-01-31

### 修复
- 🐛 **Tushare 优先级与实时行情** (Fixed #185)
  - 修复 Tushare 数据源优先级设置问题
  - 修复 Tushare 实时行情获取功能

## [2.1.12] - 2026-01-30

### 修复
- 🌐 修复代理配置在某些情况下的区分大小写问题
- 🌐 修复本地环境禁用代理的逻辑

## [2.1.11] - 2026-01-30

### 优化
- 🚀 **飞书消息流优化** (PR #192)
  - 优化飞书 Stream 模式的消息类型处理
  - 修改 Stream 消息模式默认为关闭，防止配置错误运行时报错

## [2.1.10] - 2026-01-30

### 合并
- 📦 合并 PR #154 贡献

## [2.1.9] - 2026-01-30

### 新增
- 💬 **微信文本消息支持** (PR #137)
  - 新增微信推送的纯文本消息类型支持
  - 添加 `WECHAT_MSG_TYPE` 配置项

## [2.1.8] - 2026-01-30

### 修复
- 🐛 修正日志中 API 提供商显示错误 (PR #197)

## [2.1.7] - 2026-01-30

### 修复
- 🌐 禁用本地环境的代理设置，避免网络连接问题

## [2.1.6] - 2026-01-29

### 新增
- 📡 **Pytdx 数据源 (Priority 2)**
  - 新增通达信数据源，免费无需注册
  - 多服务器自动切换
  - 支持实时行情和历史数据
- 🏷️ **多源股票名称解析**
  - DataFetcherManager 新增 `get_stock_name()` 方法
  - 新增 `batch_get_stock_names()` 批量查询
  - 自动在多数据源间回退
  - Tushare 和 Baostock 新增股票名称/列表方法
- 🔍 **增强搜索回退**
  - 新增 `search_stock_price_fallback()` 用于数据源全部失败时
  - 新增搜索维度：市场分析、行业分析
  - 最大搜索次数从 3 增加到 5
  - 改进搜索结果格式（每维度 4 条结果）

### 改进
- 更新搜索查询模板以提高相关性
- 增强 `format_intel_report()` 输出结构

## [2.1.5] - 2026-01-29

### 新增
- 📡 新增 Pytdx 数据源和多源股票名称解析功能

## [2.1.4] - 2026-01-29

### 文档
- 📝 更新赞助商信息

## [2.1.3] - 2026-01-28

### 文档
- 📝 重构 README 布局
- 🌐 新增繁体中文翻译 (README_CHT.md)

### 修复
- 🐛 修复 WebUI 无法输入美股代码问题
  - 输入框逻辑改成所有字母都转换成大写
  - 支持 `.` 的输入（如 `BRK.B`）

## [2.1.2] - 2026-01-27

### 修复
- 🐛 修复个股分析推送失败和报告路径问题 (fixes #166)
- 🐛 修改 CR 错误，确保微信消息最大字节配置生效

## [2.1.1] - 2026-01-26

### 新增
- 🔧 添加 GitHub Actions auto-tag 工作流
- 📡 添加 yfinance 兜底数据源及数据缺失警告

### 修复
- 🐳 修复 docker-compose 路径和文档命令
- 🐳 Dockerfile 补充 copy src 文件夹 (fixes #145)

## [2.1.0] - 2026-01-25

### 新增
- 🇺🇸 **美股分析支持**
  - 支持美股代码直接输入（如 `AAPL`, `TSLA`）
  - 使用 YFinance 作为美股数据源
- 📈 **MACD 和 RSI 技术指标**
  - MACD：趋势确认、金叉死叉信号（零轴上金叉⭐、金叉✅、死叉❌）
  - RSI：超买超卖判断（超卖⭐、强势✅、超买⚠️）
  - 指标信号纳入综合评分系统
- 🎮 **Discord 推送支持** (PR #124, #125, #144)
  - 支持 Discord Webhook 和 Bot API 两种方式
  - 通过 `DISCORD_WEBHOOK_URL` 或 `DISCORD_BOT_TOKEN` + `DISCORD_MAIN_CHANNEL_ID` 配置
- 🤖 **机器人命令交互**
  - 钉钉机器人支持 `/分析 股票代码` 命令触发分析
  - 支持 Stream 长连接模式
- 🌡️ **AI 温度参数可配置** (PR #142)
  - 支持自定义 AI 模型温度参数
- 🐳 **Zeabur 部署支持**
  - 添加 Zeabur 镜像部署工作流
  - 支持 commit hash 和 latest 双标签

### 重构
- 🏗️ **项目结构优化**
  - 核心代码移至 `src/` 目录，根目录更清爽
  - 文档移至 `docs/` 目录
  - Docker 配置移至 `docker/` 目录
  - 修复所有 import 路径，保持向后兼容
- 🔄 **数据源架构升级**
  - 新增数据源熔断机制，单数据源连续失败自动切换
  - 实时行情缓存优化，批量预取减少 API 调用
  - 网络代理智能分流，国内接口自动直连
- 🤖 Discord 机器人重构为平台适配器架构

### 修复
- 🌐 **网络稳定性增强**
  - 自动检测代理配置，对国内行情接口强制直连
  - 修复 EfinanceFetcher 偶发的 `ProtocolError`
  - 增加对底层网络错误的捕获和重试机制
- 📧 **邮件渲染优化**
  - 修复邮件中表格不渲染问题 (#134)
  - 优化邮件排版，更紧凑美观
- 📢 **企业微信推送修复**
  - 修复大盘复盘推送不完整问题
  - 增强消息分割逻辑，支持更多标题格式
  - 增加分批发送间隔，避免限流丢失
- 👷 **CI/CD 修复**
  - 修复 GitHub Actions 中路径引用的错误

## [2.0.0] - 2026-01-24

### 新增
- 🇺🇸 **美股分析支持**
  - 支持美股代码直接输入（如 `AAPL`, `TSLA`）
  - 使用 YFinance 作为美股数据源
- 🤖 **机器人命令交互** (PR #113)
  - 钉钉机器人支持 `/分析 股票代码` 命令触发分析
  - 支持 Stream 长连接模式
  - 支持选择精简报告或完整报告
- 🎮 **Discord 推送支持** (PR #124)
  - 支持 Discord Webhook 推送
  - 添加 Discord 环境变量到工作流

### 修复
- 🐳 修复 WebUI 在 Docker 中绑定 0.0.0.0 (fixed #118)
- 🔔 修复飞书长连接通知问题
- 🐛 修复 `analysis_delay` 未定义错误
- 🔧 启动时 config.py 检测通知渠道，修复已配置自定义渠道情况下仍然提示未配置问题

### 改进
- 🔧 优化 Tushare 优先级判断逻辑，提升封装性
- 🔧 修复 Tushare 优先级提升后仍排在 Efinance 之后的问题
- ⚙️ 配置 TUSHARE_TOKEN 时自动提升 Tushare 数据源优先级
- ⚙️ 实现 4 个用户反馈 issue (#112, #128, #38, #119)

## [1.6.0] - 2026-01-19

### 新增
- 🖥️ WebUI 管理界面及 API 支持（PR #72）
  - 全新 Web 架构：分层设计（Server/Router/Handler/Service）
  - 核心 API：支持 `/analysis` (触发分析), `/tasks` (查询进度), `/health` (健康检查)
  - 交互界面：支持页面直接输入代码并触发分析，实时展示进度
  - 运行模式：新增 `--webui-only` 模式，仅启动 Web 服务
  - 解决了 [#70](https://github.com/ZhuLinsen/daily_stock_analysis/issues/70) 的核心需求（提供触发分析的接口）
- ⚙️ GitHub Actions 配置灵活性增强（[#79](https://github.com/ZhuLinsen/daily_stock_analysis/issues/79)）
  - 支持从 Repository Variables 读取非敏感配置（如 STOCK_LIST, GEMINI_MODEL）
  - 保持对 Secrets 的向下兼容

### 修复
- 🐛 修复企业微信/飞书报告截断问题（[#73](https://github.com/ZhuLinsen/daily_stock_analysis/issues/73)）
  - 移除 notification.py 中不必要的长度硬截断逻辑
  - 依赖底层自动分片机制处理长消息
- 🐛 修复 GitHub Workflow 环境变量缺失（[#80](https://github.com/ZhuLinsen/daily_stock_analysis/issues/80)）
  - 修复 `CUSTOM_WEBHOOK_BEARER_TOKEN` 未正确传递到 Runner 的问题

## [1.5.0] - 2026-01-17

### 新增
- 📲 单股推送模式（[#55](https://github.com/ZhuLinsen/daily_stock_analysis/issues/55)）
  - 每分析完一只股票立即推送，不用等全部分析完
  - 命令行参数：`--single-notify`
  - 环境变量：`SINGLE_STOCK_NOTIFY=true`
- 🔐 自定义 Webhook Bearer Token 认证（[#51](https://github.com/ZhuLinsen/daily_stock_analysis/issues/51)）
  - 支持需要 Token 认证的 Webhook 端点
  - 环境变量：`CUSTOM_WEBHOOK_BEARER_TOKEN`

## [1.4.0] - 2026-01-17

### 新增
- 📱 Pushover 推送支持（PR #26）
  - 支持 iOS/Android 跨平台推送
  - 通过 `PUSHOVER_USER_KEY` 和 `PUSHOVER_API_TOKEN` 配置
- 🔍 博查搜索 API 集成（PR #27）
  - 中文搜索优化，支持 AI 摘要
  - 通过 `BOCHA_API_KEYS` 配置
- 📊 Efinance 数据源支持（PR #59）
  - 新增 efinance 作为数据源选项
- 🇭🇰 港股支持（PR #17）
  - 支持 5 位代码或 HK 前缀（如 `hk00700`、`hk1810`）

### 修复
- 🔧 飞书 Markdown 渲染优化（PR #34）
  - 使用交互卡片和格式化器修复渲染问题
- ♻️ 股票列表热重载（PR #42 修复）
  - 分析前自动重载 `STOCK_LIST` 配置
- 🐛 钉钉 Webhook 20KB 限制处理
  - 长消息自动分块发送，避免被截断
- 🔄 AkShare API 重试机制增强
  - 添加失败缓存，避免重复请求失败接口

### 改进
- 📝 README 精简优化
  - 高级配置移至 `docs/full-guide.md`


## [1.3.0] - 2026-01-12

### 新增
- 🔗 自定义 Webhook 支持
  - 支持任意 POST JSON 的 Webhook 端点
  - 自动识别钉钉、Discord、Slack、Bark 等常见服务格式
  - 支持配置多个 Webhook（逗号分隔）
  - 通过 `CUSTOM_WEBHOOK_URLS` 环境变量配置

### 修复
- 📝 企业微信长消息分批发送
  - 解决自选股过多时内容超过 4096 字符限制导致推送失败的问题
  - 智能按股票分析块分割，每批添加分页标记（如 1/3, 2/3）
  - 批次间隔 1 秒，避免触发频率限制

## [1.2.0] - 2026-01-11

### 新增
- 📢 多渠道推送支持
  - 企业微信 Webhook
  - 飞书 Webhook（新增）
  - 邮件 SMTP（新增）
  - 自动识别渠道类型，配置更简单

### 改进
- 统一使用 `NOTIFICATION_URL` 配置，兼容旧的 `WECHAT_WEBHOOK_URL`
- 邮件支持 Markdown 转 HTML 渲染

## [1.1.0] - 2026-01-11

### 新增
- 🤖 OpenAI 兼容 API 支持
  - 支持 DeepSeek、通义千问、Moonshot、智谱 GLM 等
  - Gemini 和 OpenAI 格式二选一
  - 自动降级重试机制

## [1.0.0] - 2026-01-10

### 新增
- 🎯 AI 决策仪表盘分析
  - 一句话核心结论
  - 精确买入/止损/目标点位
  - 检查清单（✅⚠️❌）
  - 分持仓建议（空仓者 vs 持仓者）
- 📊 大盘复盘功能
  - 主要指数行情
  - 涨跌统计
  - 板块涨跌榜
  - AI 生成复盘报告
- 🔍 多数据源支持
  - AkShare（主数据源，免费）
  - Tushare Pro
  - Baostock
  - YFinance
- 📰 新闻搜索服务
  - Tavily API
  - SerpAPI
- 💬 企业微信机器人推送
- ⏰ 定时任务调度
- 🐳 Docker 部署支持
- 🚀 GitHub Actions 零成本部署

### 技术特性
- Gemini AI 模型（gemini-3-flash-preview）
- 429 限流自动重试 + 模型切换
- 请求间延时防封禁
- 多 API Key 负载均衡
- SQLite 本地数据存储

---

[Unreleased]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.11.0...HEAD
[3.11.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.10.1...v3.11.0
[3.10.1]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.10.0...v3.10.1
[3.10.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.9.0...v3.10.0
[3.9.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.8.0...v3.9.0
[3.8.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.7.0...v3.8.0
[3.7.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.6.0...v3.7.0
[3.6.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.5.0...v3.6.0
[3.5.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.4.10...v3.5.0
[3.4.10]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.4.9...v3.4.10
[3.4.9]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.4.8...v3.4.9
[3.4.8]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.4.7...v3.4.8
[3.4.7]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.4.0...v3.4.7
[3.4.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.3.22...v3.4.0
[3.3.22]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.3.12...v3.3.22
[3.3.12]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.2.11...v3.3.12
[3.2.11]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v3.2.10...v3.2.11
[2.3.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.2.5...v2.3.0
[2.2.5]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.2.4...v2.2.5
[2.2.4]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.2.3...v2.2.4
[2.2.3]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.2.2...v2.2.3
[2.2.2]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.2.1...v2.2.2
[2.2.1]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.2.0...v2.2.1
[2.2.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.14...v2.2.0
[2.1.14]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.13...v2.1.14
[2.1.13]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.12...v2.1.13
[2.1.12]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.11...v2.1.12
[2.1.11]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.10...v2.1.11
[2.1.10]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.9...v2.1.10
[2.1.9]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.8...v2.1.9
[2.1.8]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.7...v2.1.8
[2.1.7]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.6...v2.1.7
[2.1.6]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.5...v2.1.6
[2.1.5]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.4...v2.1.5
[2.1.4]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.3...v2.1.4
[2.1.3]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.2...v2.1.3
[2.1.2]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v1.6.0...v2.0.0
[1.6.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/ZhuLinsen/daily_stock_analysis/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/ZhuLinsen/daily_stock_analysis/releases/tag/v1.0.0
