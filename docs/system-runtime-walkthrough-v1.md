# 系统运行时逻辑讲解 v1（Rule-only 审计视角）

本文围绕 **Phase 3 Wave 1-5 完成之后的当前代码状态** 描述从进程启动到盘中推送的完整链路，仅讲"现在实际运行的是什么"，不讲历史方案。作为当前默认对照，全程对照的是 [data/baselines/dual_pool_rank_topk_v1_4y_to_20260430_20260506.json](../data/baselines/dual_pool_rank_topk_v1_4y_to_20260430_20260506.json) 这份已冻结的 rank-top-k 4y 基线：long-only `54.31%`，overlay 参考 `70.8%`。旧 `52.05/26.85/59.92` 文档只保留作历史档案，不再作为当前默认口径。

**当前结论（2026-05-08 刷新）**：盘中 watch 扫描在默认环境（`INTRADAY_DISABLE_LLM_PATH=true`）下**完全不调 LLM**——预筛、完整分析、推送前最终否决全部由规则链承担；在当前本地 `.env`（`INTRADAY_SUB_BOOK_ENABLED=true` 且 `INTRADAY_STOP_MONITOR_ENABLED=true`）下，`INTRADAY_PROXY_REVIEW_MODE=auto` 会解析为 `proxy_rank_topk_v1@55`，只对已经到达 soft-confirm 最终买点的候选做子账本内 top-k 终排：`watch=ready/confirmed` 且 `timing_5m=favorable/neutral/chase_risk` 可进排序，`wait_pullback` 与 session risk 仍保持观察。`intraday_watch_scan` 现在固定保持 10 分钟节拍，按各市场常规开盘后的 10 分钟 tick 启动：A 股首轮为 09:30，第二轮为 09:40，之后 09:50、10:00 依次推进，午休和收盘后由 scheduler 运行条件保持待机；schedule 启动时会先拉取上一完整交易日分钟线，给首轮盘中确认做准备。每日复盘（market_review）仍保留 LLM，不在本轮 scope。

**T+1 说明**：`max_hold_trading_days=8` 是"**交易日**"，不是 5m bar；[src/services/intraday_replay_service.py](../src/services/intraday_replay_service.py) 顶部注释明确 "The replay enforces A-share T+1: a stock bought on a given trading date cannot [be sold same day]"，入场后最早 T+1 交易日开盘才可退出，持仓窗口约 ≈ 10 个自然日。`decision_interval_bars=2`（每 10 分钟一次决策）只影响 ticks 粒度，不影响 T+1 锁仓。

相关文档：
- [docs/baseline-factor-groups-v1.md](./baseline-factor-groups-v1.md) — legacy 1y/2024 基线因子拆解（历史参考，非当前默认基线）
- [docs/baseline-hypothesis-v1.md](./baseline-hypothesis-v1.md) — legacy F1-F6 一句话假设（历史参考）
- [docs/intraday-rule-only-migration-plan-v1.md](./intraday-rule-only-migration-plan-v1.md) — 盘中去 LLM 目标架构

---

## 0. 术语与边界

- **盘中审计（intraday watch scan）**：盘中对自选池跑的轻量扫描链路，是本轮去 LLM 的主战场。
- **每日复盘（daily / market review）**：收盘后跑的完整 LLM 报告，**不在本轮去 LLM 范围**，保留唯一 LLM 入口。
- **沙盒 replay**：`IntradayReplayService`，用历史数据重放双池策略，是冻结基线的产出引擎；`model_review_mode=proxy_hard` 在这里是**确定性代理门**，不是真实 LLM 调用。
- **kill-switch**：[src/services/intraday_monitor_service.py](../src/services/intraday_monitor_service.py) 里的 `_intraday_llm_path_disabled()` 读 `INTRADAY_DISABLE_LLM_PATH`（默认 `true`）。

## 1. 进程启动

入口：[main.py](../main.py)。

1. **环境加载**：顶部 `setup_env()` 读 `.env` → 写入 `os.environ`；随后 `_INITIAL_PROCESS_ENV` 快照冻结初始环境，用于后续"哪些 key 是从 .env 来的"判定。本地 `.env` 已显式写入 `INTRADAY_DISABLE_LLM_PATH=true`。
2. **代理设置**（非 CI）：`USE_PROXY=true` 时把 `http_proxy / https_proxy` 指向本地 `PROXY_HOST:PROXY_PORT`。
3. **参数解析**：`parse_args()` 识别 `--schedule / --serve[--only] / --market-review / --debug / --dry-run / --stocks / --force-run / --no-notify / --single-notify` 等；任何一次调用只能选一种主模式。
4. **日志初始化**：`setup_logging()` 按配置（级别、file handler、结构化字段）写入 `logs/` 与控制台。

## 2. 模式分发（`main.main()`）

按 CLI 参数走一条路径，彼此互斥：

- `--serve[-only]`：起 FastAPI [server.py](../server.py)（uvicorn），Web / 桌面端通过 [api/](../api/) 暴露的 REST+SSE 访问；定时任务是否同时起取决于 `--serve`（并行启动定时）还是 `--serve-only`（只起 HTTP，不跑定时）。
- `--schedule`：进入 `_run_scheduler_mode`，注册周期任务（下节展开）。
- `--market-review`：只跑大盘复盘，不动个股。
- 默认（无主模式）：跑一次 `run_full_analysis`，不常驻。
- `is_startup_immediate_run=True`（服务热身）会额外关停**推送**（`notifications_enabled_for_run=False`、复盘推送 `market_review_push_allowed=False`），避免服务刚启动就把热身跑的通知刷出去。

交易日过滤由 [_compute_trading_day_filter](../main.py) 完成：逐只按市场与 `get_open_markets_today()` 比对，**全都休市则跳过整个 run**（可 `--force-run` 绕过）；复盘区域由 `compute_effective_region` 决定是否降级为空。

## 3. 定时模式（`--schedule`）

[main.py](../main.py) `_run_scheduler_mode` 向 [src/scheduler.py](../src/scheduler.py) 注册三个独立任务：

1. **每日分析** `run_full_analysis`：按 `SCHEDULE_TIMES`（如 `09:00,15:30`）触发；每次跑之前 `config.refresh_stock_list()` 热加载 `.env` 里的 `STOCK_LIST`。
2. **盘中持仓监控** `intraday_position_monitor_task`（依赖 `intraday_position_monitor_enabled=true`）：每 `INTRADAY_POSITION_MONITOR_INTERVAL_MINUTES`（默认 2 分钟）跑一次；先执行 `run_intraday_position_monitor_once` 做 legacy 静态 `stop_loss_price / take_profit_price` 巡检，但命中 `INTRADAY_SUB_BOOKS_JSON` 的 sandbox-parity 子账本会自动跳过；随后再执行 [intraday_stop_monitor_service.py](../src/services/intraday_stop_monitor_service.py) 处理 tight_minus2 + max_hold 的动态卖点。
3. **盘中 watch 扫描** `intraday_watch_scan_task`（依赖 `intraday_watch_scan_enabled=true`）：schedule 启动时先执行上一完整交易日分钟线准备；随后固定每 10 分钟按开盘 tick 启动一次，A 股为 `09:30` 第一轮、`09:40` 第二轮、`09:50` 第三轮，午后从 `13:00` 继续；受 scheduler 30 秒轮询粒度影响实际触发会有秒级偏移；若当前没有任何自选股所属市场处于连续竞价时段，scheduler 只推进检查点并保持待机，不进入 `run_intraday_watch_scan_once` → 本文第 5 节的主链路。

三条任务相互独立、各自节拍、互不阻塞；`is_market_session_active()` 在各 task 内部做"交易时段过滤"，非交易时段直接 return。

## 4. 每日分析（`run_full_analysis` → `StockAnalysisPipeline.run`）

[src/core/pipeline.py](../src/core/pipeline.py) 的 `StockAnalysisPipeline` 是"个股 + 复盘"的中心调度：

1. 构造阶段实例化 `DataFetcherManager`（多数据源 fallback：TickFlow / TuShare / akshare / eastmoney / baostock / longbridge / yfinance）、`GeminiAnalyzer`、`StockTrendAnalyzer`、`NotificationService`、`SearchService` 等；`SearchService` 初始化失败只警告不中断。
2. `run()` 用 `ThreadPoolExecutor(max_workers=config.max_workers)` 并行跑 `_process_single_stock`：数据抓取 → 技术分析 → 可选新闻搜索 → LLM 分析（`GeminiAnalyzer` / `analyzer_service`）→ 结果聚合。
3. 延迟 `analysis_delay` 秒后跑大盘复盘 [src/core/market_review.py](../src/core/market_review.py)，产出 `market_report`（唯一仍保留的 LLM 入口）。
4. 推送：按 `single_stock_notify`/`merge_email_notification` 决定"逐股推送"还是"合并大单"；盘中调度强制 `single_stock_notify=True` 且跳过复盘长消息。

**这条路径与本轮去 LLM 无关**：个股 + 每日复盘按原规格保留 LLM。

## 5. 盘中 watch 扫描（当前实际链路：完整去 LLM）

[src/services/intraday_monitor_service.py](../src/services/intraday_monitor_service.py) `run_intraday_watch_scan_once`：

**默认状态（`INTRADAY_DISABLE_LLM_PATH=true`）下这条链路完全不调 LLM**。三个关键层都换成了规则：

1. **Prefilter 层**：`_prefilter_intraday_watch_candidates` 通过 `IntradayRuleExecutionGate(skip_proxy=True, hunter_min_score=0.55, proxy_mode=proxy_hard, proxy_min_score=55)` 决定是否进入完整分析（Wave 5 接入；Wave 4 parity 已证 7/7 bundle 与旧 live 路径等价）。`IntradayLocalReviewService` / `IntradayLLMVetoService` 仍被 kill-switch 从构造器起就短路。
2. **完整分析层**：`_run_intraday_watch_scan_atomic_once` 在 kill-switch 开启时给 `pipeline.process_single_stock(..., rule_only=True)` 打标；pipeline 新分支走 [src/services/intraday_rule_only_analyzer.py](../src/services/intraday_rule_only_analyzer.py) `build_rule_only_analysis_result()` 从 prefilter snapshot（`compact_fact_bundle` + `hunter_decision` + `rule_execution_decision`）**直接合成 AnalysisResult**，`model_used="rule_only/hunter+proxy_hard"`，不触碰 `GeminiAnalyzer`。
3. **推送前最终否决**：`_push_intraday_watch_atomic_alerts` 在 `IntradayTimeframeConfirmationService.confirm()` 产出 `quality_15m / timing_5m` 之后，对带 `intraday_rule_only` 标记的 buy/add 结果追加 `_apply_post_confirmation_proxy_veto()`——按**冻结基线的 `proxy_hard @ min_score=55`** 做最后一道门，分数 <55 的直接跳过推送；审计回写 `agent_metadata.intraday_rule_only.post_confirmation_proxy`。

边界说明：
- 仅 `INTRADAY_DISABLE_LLM_PATH=false`（非默认）时才走旧的 `pipeline.process_single_stock(..., rule_only=False)` + `GeminiAnalyzer.analyze` 完整路径；生产 `.env` 已显式写 true。
- `_apply_post_confirmation_proxy_veto` 只对 **rule-only 结果**生效（按 `agent_metadata.intraday_rule_only` 存在与否判定），对 LLM 路径结果零影响，迁移可回滚。
- 每日复盘（market_analyzer）的 LLM 入口**不变**。

### 5.1 选池与时段过滤

- `stock_codes = config.intraday_watch_codes`（不配置则回退到 `STOCK_LIST`）。
- `_filter_codes_for_active_session(codes)` 按每只股票映射市场、再问 `is_market_session_active(market, now)`，非交易时段一律剔除。

### 5.2 预筛主链（`_prefilter_intraday_watch_candidates`）

当前默认环境（`INTRADAY_DISABLE_LLM_PATH=true`）下实际执行的步骤：

1. `intraday_hunter_enabled=false` → 直接返回全量股票（老行为）。
2. `intraday_hunter_enabled=true` → 走规则链：
   1. **Fact bundle 构建**：`pipeline.build_intraday_compact_fact_bundle(code)` 并发构造每只股票的 compact fact（60m/15m/5m 指标快照 + Hunter 所需字段）。失败按 **fail-closed** 跳过该股票。
   2. **Hunter 打分** [IntradayHunterService](../src/services/hunter_service.py)：输入 fact bundle，输出 `{actionable, signal_side, normalized_score, reasons, priority, risk_flags, ...}`。
   3. **Rule Execution Gate 选通**（Wave 5 接入）：`IntradayRuleExecutionGate(skip_proxy=True, hunter_min_score=0.55, proxy_mode=proxy_hard, proxy_min_score=55).evaluate(fact_bundle)` 判定是否 `passed`。`skip_proxy=True` 原因：prefilter 阶段 `quality_15m / timing_5m` 尚未算出，proxy 推迟到推送前由 §5.5 执行。决策写回 `snapshots[code]["rule_execution_decision"] = {passed, reason, stage_failed}`。
   4. **（已废弃路径，仅 env=false 才触发）本地 8B 复审 / LLM 否决门**：生产默认永远跳过。
3. 返回 `(selected_codes, snapshots)`；`snapshots[code]` 被 `rule_only` 分析链路**直接拿来合成 `AnalysisResult`**，无二次数据抓取。

对应离线验证：
- [scripts/smoke_live_llm_path_killed.py](../scripts/smoke_live_llm_path_killed.py)：env=true 时两条 LLM 构造器均**未**被调用；env=false 时 LocalReview 构造器被触达。
- [scripts/smoke_rule_execution_gate_parity.py](../scripts/smoke_rule_execution_gate_parity.py)：7 合成 bundle live 路径 vs gate(skip_proxy=True) 完全一致（both 4 / only-live 0 / only-gate 0）。
- [scripts/smoke_intraday_rule_only_path.py](../scripts/smoke_intraday_rule_only_path.py)：env=true 时 `rule_execution_decision` 正确登记，且 patch `GeminiAnalyzer` 构造器抛 AssertionError 时链路仍跑通（证明不被实例化）。

### 5.3 完整分析层（Rule-only 合成，Wave 5 新增）

`pipeline.process_single_stock(..., rule_only=True)` 从 `_get_intraday_prefilter_snapshot(code)` 拿到 §5.2 注册的 snapshot，走 [build_rule_only_analysis_result()](../src/services/intraday_rule_only_analyzer.py)：
- `normalized_score → sentiment_score (0-100)`
- `hunter_decision.signal_side + actionable → operation_advice / decision_type`（买入/卖出/观望 → buy/sell/hold）
- `trend.trend_status → trend_prediction`（强势多头 → 强烈看多 等）
- `realtime.price / change_pct → current_price / change_pct`
- `dashboard.core_conclusion + data_perspective.price_position` 补齐 NotificationBuilder 所需字段
- `agent_metadata.intraday_rule_only` 记录来源（`IntradayRuleExecutionGate+Hunter`）、signal_side、signal_score、normalized_score、priority、reasons、rule_execution_decision，`model_used="rule_only/hunter+proxy_hard"`

snapshot 缺失时**fail-closed**（log warning + 返回 None），绝不偷偷回退到 LLM。

### 5.4 多周期确认（post-analysis）

[IntradayTimeframeConf，rmationService](../src/services/intraday_timeframe_confirmation.py) 对 rule-only `AnalysisResult` 照常生效，对 `buy/add` 动作算 `confirmed_breakout / bull_trap / entry_ready / open_noise` 等，并把 `quality_15m / timing_5m` 附回 `result.trading_discipline["intraday_timeframe_confirmation"]`（Wave 5 在 `confirm()` 里用 `setdefault` 暴露，供 §5.5 使用）。当前 live 迁入 soft-confirm 口径：`60m` 与 `15m` 已对齐后，`timing_5m=favorable/neutral/chase_risk` 都允许进入 final-buy 排序；`wait_pullback`、`open_noise`、`tail_risk`、`limit_chase_risk` 等仍不进入最终买点。

### 5.5 推送前最终 proxy 终排（Wave 5 新增，主系统多头链默认 rank top-k）

`_evaluate_post_confirmation_proxy_gate(result, mode=..., min_score=...)` 只对带 `intraday_rule_only` 标记的结果生效：
- 从 `result.trading_discipline["intraday_timeframe_confirmation"]` 读 `quality_15m / timing_5m`；从 `agent_metadata.intraday_rule_only` 读 `signal_score / normalized_score / signal_side / actionable`；从 `dashboard.data_perspective.price_position` 读 `bias_ma5`；拼出最小 fact_bundle + hunter_decision。
- live 读取 `INTRADAY_PROXY_REVIEW_MODE`；默认 `auto`。当且仅当主系统多头链同时开启 `INTRADAY_SUB_BOOK_ENABLED=true` 与 `INTRADAY_STOP_MONITOR_ENABLED=true` 时，`auto` 会解析成 `proxy_rank_topk_v1`，否则回退到 `proxy_hard`。
- 调 `IntradayRuleProxyGate.evaluate(..., mode=resolved_mode, min_score=55.0)`。若 resolved_mode 是 `proxy_hard` / `proxy_soft` / `proxy_band_v1`，行为与沙盒同名模式一致；若是 `proxy_rank_topk_v1`，则这一层只打分不 veto。
- `proxy_rank_topk_v1` 下，atomic push 会先把同一轮已到 soft-confirm 最终买点的候选按子账本分组，再按 `proxy_score / normalized_score / priority` 排序，只放行各自 top-k；soft-confirm 口径为 `watch=ready/confirmed` 且 `timing_5m=favorable/neutral/chase_risk`，继续排除 `wait_pullback`；top-k 上限仍按沙盒冻结的 `80% / 25%` 口径换算，并结合该账本当前快照的剩余暴露槽位。
- 无论结果如何，`agent_metadata.intraday_rule_only.post_confirmation_proxy = {mode, score, passed, downgraded, reason}` 回写作为审计证据。

这次迁移的边界仍然只覆盖双池多头 final-buy 主链；overlay / hedge、多空叠加和自动下单依旧不在生产侧接入范围内。

### 5.6 推送 & 子账本

- `NotificationBuilder` 组装原子提醒，`push_trade_action_service.compute_trade_action` 给出建议股数，`intraday_sub_book_router` 把建议路由到对应子账本（`pro30_book` / `styleC30_book`）独立快照。
- 买入侧金额优先按该子账本快照的 `total_equity × single_position_limit_pct` 计算单笔目标，再同时受 `available_cash_to_buy` 与 `remaining_exposure_amount` 约束；在当前默认口径下就是每本账按 **25% 权益口袋** 给出建议，而不是简单按剩余现金的 25% 缩水。
- `INTRADAY_STOP_MONITOR_ENABLED=true` 时 `add/reduce` 级别的模糊建议被 [intraday_stop_monitor_service](../src/services/intraday_stop_monitor_service.py) 接管（tight_minus2 + max_hold=8 的时间强退），atomic 推送跳过以避免双推；命中 `intraday_sub_books` 的账户也会从 legacy 静态 `stop_loss_price / take_profit_price` 巡检里跳过，避免两套卖点同时发消息。
- 飞书里显示的 `current_price` 来自 `result.current_price`，它直接取自 realtime quote；分钟线只用于 `_augment_historical_with_realtime()` 重新计算均线/趋势因子，不是飞书价格字段的直接来源。

## 6. 沙盒 Replay（冻结基线的唯一产出引擎）

[src/services/intraday_replay_service.py](../src/services/intraday_replay_service.py)：

1. `run_intraday_replay.py` 从 JSON 配置（`replay_config_*.json`）构造 `IntradayReplayConfig` → `IntradayReplayService.run()`。
2. 内部按日/按分钟推进：Hunter 预筛 → 多周期确认 → `_compute_model_proxy_score`（**Wave 1 后改为薄 facade 调用 [IntradayRuleProxyGate](../src/services/intraday_rule_proxy_gate.py)，bit-for-bit 等价**）→ tier sizing → stop profile → max_hold → decision interval。
3. 产出 `summary.json` + `trades.csv` + `config_snapshot.json` → 由 [scripts/decompose_baseline_factors.py](../scripts/decompose_baseline_factors.py) 做三方互证（manifest 期望 vs summary vs trades 重算）。

沙盒与生产的语义差异由 [docs/intraday-rule-only-migration-plan-v1.md](./intraday-rule-only-migration-plan-v1.md) §4 记录（股票池 / 子账本 / 决策节拍 / 推送契约 / history 落库）。

## 7. Phase 3 Wave 1-5 改动汇总

| Wave | 文件 | 作用 | 是否接入 live |
| --- | --- | --- | --- |
| 1 | [intraday_rule_proxy_gate.py](../src/services/intraday_rule_proxy_gate.py) | `_compute_model_proxy_score` 改薄 facade | ✅ 已接入 replay；70000 样本 parity 0 mismatches |
| 1 | `_intraday_llm_path_disabled()` + `INTRADAY_DISABLE_LLM_PATH` env | kill-switch 默认 true，包住 LocalReview + LLMVeto live 调用 | ✅ 已接入 live prefilter |
| 2 | [intraday_rule_execution_gate.py](../src/services/intraday_rule_execution_gate.py) | `Hunter + RuleProxyGate` 复合门，单一 `evaluate()` 出口 | ✅ Wave 5 接入 `_prefilter_intraday_watch_candidates` |
| 3 | [scripts/smoke_live_llm_path_killed.py](../scripts/smoke_live_llm_path_killed.py) | 离线 mock live 证明 kill-switch 可达两个分支 | — |
| 4 | `RuleExecutionGateConfig.skip_proxy: bool = False` + 短路分支 | prefilter 阶段跳过 proxy，proxy 推迟到推送前 | ✅ Wave 5 启用 |
| 5 | [intraday_rule_only_analyzer.py](../src/services/intraday_rule_only_analyzer.py) + `pipeline.process_single_stock(rule_only=True)` + `_evaluate_post_confirmation_proxy_gate` + `confirm()` 暴露 quality/timing | 盘中完整分析不调 LLM，推送前按 resolved proxy mode 终审；当前主系统多头链默认是 `proxy_rank_topk_v1` + soft-confirm final-buy | ✅ 已接入 live，默认生效 |

`docs/baseline-factor-groups-v1.md` 在 2026-04-20 冻结为 **5 alpha + 1 risk**；Phase 1-A/1-B/1-C 已完成，Phase 2-A/2-B 规格到位但**尚未**进入消融复跑。

## 8. 自检矩阵（本次已跑一遍）

| 检查 | 方式 | 结果 |
| --- | --- | --- |
| Rule execution gate 核心 4 场景 | `scripts/smoke_rule_execution_gate.py` | OK（强多头 / weak hunter / sell_side / mid_score fallback） |
| Live prefilter vs gate(skip_proxy=True) parity | `scripts/smoke_rule_execution_gate_parity.py` | 4 PICKED / 3 skipped / 0 divergence |
| Rule proxy gate vs legacy 70000 样本 | `scripts/smoke_rule_proxy_gate_parity.py` | mismatches=0 |
| `INTRADAY_DISABLE_LLM_PATH` env 解析 10 组 | `scripts/smoke_intraday_disable_llm_path.py` | 全绿 |
| Live kill-switch 两条分支可达 | `scripts/smoke_live_llm_path_killed.py` | env=true 不调 LLM / env=false 触达 LocalReview 构造器 |
| **Wave 5 完整去 LLM 链路 4 步验证** | `scripts/smoke_intraday_rule_only_path.py` | prefilter 登记 rule_execution_decision ✓ / rule_only AnalysisResult 合成 ✓ / 强样本 proxy=79.6 pass ✓ / 弱样本 proxy=32.0 reject ✓ / patch `GeminiAnalyzer` 为 AssertionError 证明不被实例化 ✓ |
| **IntradayMonitorService 回归单测** | `pytest tests/test_intraday_monitor_service.py -q` | 覆盖 ready+chase_risk soft-confirm 进入 rank-top-k、ready+wait_pullback 仍观察、子账本 top-k 与日志口径 |
| 当前 rank baseline 真源 | `data/baselines/dual_pool_rank_topk_v1_4y_to_20260430_20260506.json` + `data/bt_output_mf/summary_baseline_4y_to_20260430_proxy_rank_topk_v1.json` | long-only `54.31%`，selected overlay `70.8%` |
| 当前 soft-confirm 迁移 run | `rerun_hunter_rule_only_proxy_rank_topk_v1_soft_confirm_4y_to_20260430_{pro30,styleC30}_20260507` | long-only `63.99% / 1739 trades`，已迁入 live final-buy |

## 9. 当前链路已知边界（非 bug，属于"尚未做"）

1. `IntradayLocalReviewService` / `IntradayLLMVetoService` 代码仍在仓库里，只是被 env kill-switch 默认屏蔽（构造器短路），生产环境永远不会触达；如要物理删除需要走单独迁移。
2. `_apply_post_confirmation_proxy_veto` 依赖 `IntradayTimeframeConfirmationService.confirm()` 产出的 `quality_15m / timing_5m`；目前只在 `buy/add` 分支触发，如果未来对其他 action 也要做 proxy 把关，需要显式扩展 `_push_intraday_watch_atomic_alerts` 分支。
3. `rule_only` 分析失败（snapshot 缺失）时 fail-closed 返回 None——本轮对该 code 完全不推，不会自动降级到 LLM；这是刻意行为。
4. 每日复盘（market_analyzer）仍使用 LLM，不在本轮 scope。
5. Phase 2-A 消融矩阵 9 个槽只做了"产物可用性"校验，还没有"改一个因子跑一把"的真正消融复跑。

## 10. 慢牛情形下是否能做到正收益

**结论：参数与现行链路一致时，预期可以拿到正收益，但上限会被冻结基线的退出规则锁住，不会拿到全部的 beta。**

客观依据：
- 当前默认冻结基线是 rank-top-k 4y long-only **54.31%**，且同窗 overlay 参考达到 **70.8%**；`data/baselines/ablation_matrix_v2_rank_topk_results.md` 里的同窗 control 也显示 hard/off/band 都落后于 rank，说明这条链在较长窗口里具备稳定正收益能力。
- 多头型因子（F1 趋势 MA 对齐 + bias_ma5、F3 15m/5m 量价确认、F4 proxy_score 排序）在上行趋势下命中率明显高于震荡；Hunter 的 `priority` 配合 `normalized ≥ 0.55` 会让选股在多头阶段 actionable 密度上升。
- 当前默认的 `proxy_rank_topk_v1` 终排会优先保留高质量候选，并把 bull_trap / 盘口 noise 压到排序尾部；若回退到 legacy 单账户链，才会重新落回 `proxy_hard@55` 一刀切否决。

需要注意的结构性损耗：
- **tight_minus2 止损 + max_hold_trading_days=8（交易日，约两个自然周）**：A 股 T+1 已由 [intraday_replay_service.py](../src/services/intraday_replay_service.py) 顶部注释显式强制；入场在 bar t 则最早在 T+1 交易日才可退出。慢牛中频繁的"小回抽→tight_minus2 触发"会把一段连贯行情切成多段短线，累积收益 < buy-and-hold；但 max_hold 上限本身 ≈ 两周，不会强行"秒出"。
- **固定双池（F2 整窗口冻结，不做动态换池）**：慢牛通常伴随板块轮动，池内股票错过风口时链路不会主动补新标的，这是设计上的保守面。
- **`add/reduce` 在 sandbox-parity 下被统一忽略**：子账本 `pro30_book` / `styleC30_book` 仓位管理由 tight_minus2 接管，上行中不会加倍仓。
- **F4 proxy_score 非单调**：Phase 1-A 归因显示 `[60,65)` 贡献最正、`[75,100)` 反而累计亏损；意味着"极高分入场"实际上是反向信号，慢牛里也成立。

量化预期（基于两基线外推，非 forward-test）：
- **慢牛场景**（指数年化 15-25%，板块轮动温和）：链路预期年化正收益，区间大致落在基线 OOS 的 **+20% 到 +40% 量级**；相对指数可能跑平或小幅跑输，但回撤控制显著优于纯 beta（tight_minus2 的主要价值）。
- **极端强势单边慢牛**（极少数板块拉升 > 50%）：**正收益但明显跑输**——退出规则会反复截断，alpha 被吃掉一部分；若要更贴近 beta，需要在池选择或 max_hold 层做独立调整，属于 Phase 2-A 消融矩阵议题，不应临时改冻结基线参数。
- **慢牛转震荡**：正收益优势扩大，这是当前 rank 基线最擅长的阶段，proxy_score 终排与 top-k 容量约束的价值最大化。

一句话总结：**冻结基线是"趋势确认 + 紧止损"风格，慢牛赚稳不赚尽**；若想在慢牛里追求更高弹性，改动应该走 Phase 2-A 消融（F6 退出规则 / F2 池选择）而不是回退到 LLM。

## 11. 下一步候选（等用户选）

A. **Phase 2-A 消融矩阵**：按 9 个槽的既定顺序逐槽复跑（tight_minus2 on/off、max_hold=8 vs 16、单池 vs 双池…），产出具体数字——慢牛情形下尤其有意义。
B. **积累线上观察数据**：保留当前链路，收集 N 个交易日的 `agent_metadata.intraday_rule_only.post_confirmation_proxy` 审计记录，验证 live 否决率与 sandbox 是否一致。
C. **删除 LegacyLLM 代码**：物理清理 `IntradayLocalReviewService` / `IntradayLLMVetoService`（env=false 分支彻底去除），减少维护面；需要单独 PR + 迁移说明。

本文可作为交付给别人看"系统现在长什么样"的一份入口文档。
