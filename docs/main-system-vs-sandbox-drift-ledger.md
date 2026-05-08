# 主系统 vs 沙盒差异台账 v1

本文档不是一次性分析报告，而是后续迁移期间持续维护的差异台账。

目标只有两个：

1. 把“当前主系统”和“当前沙盒基线”之间的差异固定成一份单一口径
2. 每次沙盒或主系统发生变更时，立即补一笔，避免迁移过程靠记忆导致口径漂移

## 1. 适用范围

本台账只记录“主系统迁移到沙盒基线”这条线上真正会影响迁移语义的内容，不记录无关的临时实验。

默认纳入台账的差异项包括：

- 股票池与路由
- hunter / proxy / confirmation 规则链
- LLM 路径与 rule-only 路径
- 子账本 / 资金隔离 / 仓位建议语义
- 止盈止损 / max_hold / T+1 / 单次 entry-exit 契约
- 调度节拍与推送契约
- overlay / hedge / regime 这类会改变 live final-buy 语义的叠加层

不纳入本台账的内容：

- 纯研究脚本的小实验，且未影响当前 frozen baseline
- market_review 这类明确不在盘中迁移 scope 的模块，除非它开始反向影响盘中主链路

## 2. 真源与对照基线

主系统当前口径，优先以这些材料为准：

- `docs/system-runtime-walkthrough-v1.md`
- `docs/CHANGELOG.md`
- 当前 `.env` / `.env.example`
- `src/services/intraday_monitor_service.py`
- `src/services/intraday_stop_monitor_service.py`
- `src/services/intraday_sub_book_router.py`

沙盒当前基线，优先以这些材料为准：

- `data/baselines/dual_pool_rank_topk_v1_4y_to_20260430_20260506.json`
- `data/bt_output_mf/summary_baseline_4y_to_20260430_proxy_rank_topk_v1.json`
- `src/services/intraday_replay_service.py`
- `data/baselines/ablation_matrix_v2_rank_topk.json`

旧的 `dual_pool_52pct_20260418`、`dual_pool_2024_27pct_20260419` 与 `overlay_feedback_4y_v2bearattackgate_r1_20260422` 仅保留作历史审计，不再作为“当前默认沙盒基线”引用。

若本台账与代码、manifest、运行中的 `.env` 不一致，以可执行代码和当前 manifest 为准，并在同一次任务里回写本台账。

## 3. 状态定义

- `已对齐`：主系统与沙盒该项语义已经同源或等价
- `部分对齐`：核心思路一致，但执行介质、审计方式或最后一层语义仍有差异
- `未对齐`：该项仍未迁入主系统，或主系统仍保留另一套逻辑
- `故意不对齐`：明确不打算迁移成同构，属于设计边界
- `待确认`：最近有改动，但还没完成核对

## 4. 当前差异矩阵（2026-05-08 口径）

| 维度 | 沙盒当前口径 | 主系统当前口径 | 状态 | 说明 |
| --- | --- | --- | --- | --- |
| 迁移边界 | replay 是完整状态机，自动推进 entry / exit / PnL / T+1 | live 仍是“分析 + 提醒 + 人工执行”，不自动下单 | 故意不对齐 | 这是产品边界，不是待修复 bug |
| 股票池 | frozen baseline 以 pro30 + styleC30 双池为主口径 | `.env` 已启用相同 60 只池子 | 已对齐 | 若未来沙盒换池，需第一时间更新本表 |
| hunter 预筛 | `hunter_min_score=0.55` | `.env` 已显式 `INTRADAY_HUNTER_ENABLED=true` 且 `INTRADAY_HUNTER_MIN_SCORE=0.55` | 已对齐 | 旧文档里“hunter 未开启”的判断已过时 |
| 盘中 LLM 依赖 | frozen baseline 本身是纯规则，`proxy_rank_topk_v1` / `proxy_hard` 都不是 LLM | 默认 `INTRADAY_DISABLE_LLM_PATH=true`，盘中 watch scan 走 rule-only | 已对齐 | 每日复盘仍保留 LLM，不在这条迁移线上 |
| prefilter 规则链 | Hunter -> 确定性 gate -> 确认链 | `IntradayRuleExecutionGate(skip_proxy=True)` + post-confirmation proxy veto | 已对齐 | proxy 被推迟到推送前执行，但语义仍与 baseline 同源 |
| 最终入场 gate | 双池多头 soft-confirm 主链允许 `watch=ready/confirmed` 且 `timing_5m=favorable/neutral/chase_risk` 的候选进入 `proxy_rank_topk_v1`，再按当前 decision tick 的 `proxy_score / normalized_score / priority` 排序，并按 `max_total_exposure_pct ÷ per_entry_capital_pct` 推导出的 top-k 尝试入场；`wait_pullback` 继续保持观察 | 开启子账本 + stop monitor 的主系统多头链会在 `_is_final_buy_watch_state()` 之后按同一 soft-confirm allow-list 放行候选，再按子账本执行 `proxy_rank_topk_v1` 终排；live 会保留当前 `intraday_timeframe_confirmation` 的 `watch_status/gate_status/gate_reason`，避免 discipline 重建回退到默认 ready/open；分钟线取数现会先试 TickFlow，再按现有 manager 优先级回退到 RQData、Efinance、Akshare 的分钟 K 线；若历史窗口已拿到，当前 5m/15m/60m bucket 还会再用 `get_realtime_quote()` 做一层 current-bar refresh，因此腾讯/新浪等实时源现在也能直接影响 live confirmation；observe-only 日志现在还会直出 `confirm_status/confirm_gate/15m/5m/period rows+source`，便于区分是 timing 未放行还是分钟线字段异常；legacy 单账户链仍可回退到 `proxy_hard@55` | 已对齐 | 这次对齐的边界仍然只是双池多头 final-buy 主链，不包含 overlay/hedge、多空腿或自动成交；本次新增的是 live 数据可用性兜底与调试可观测性补强，不改变 soft-confirm allow-list、本轮 top-k 排序或最终推送语义 |
| 决策节拍 | `decision_interval_bars=2`，约 10 分钟一轮 | `intraday_watch_scan` 固定按开盘后的 10 分钟 tick 启动：A 股为 `09:30` 第一轮、`09:40` 第二轮、`09:50` 第三轮，午后从 `13:00` 继续；scheduler 只在自选股所属市场处于连续竞价时段时放行，午休、休盘和收盘后待机；schedule 启动时先拉取上一完整交易日分钟线做首轮确认准备，不再在盘中重启时立即插队补跑 | 已对齐 | steady-state 节拍与沙盒同口径；启动准备只预热数据，不改变 final-buy、top-k 排序或推送契约 |
| 子账本 / 资金隔离 | 双池独立资本口袋，不互相抢钱 | `INTRADAY_SUB_BOOK_ENABLED=true`，`pro30_book` / `styleC30_book` 已路由 | 部分对齐 | live 已按账本算建议股数，但真实成交仍靠人工执行 |
| 仓位建议语义 | replay 内部直接按规则下“模拟仓位” | live 通过 `compute_trade_action` 输出提醒侧建议股数，现已按账本 `total_equity × 25%` 生成单笔目标，并再受现金/80% 暴露上限约束 | 部分对齐 | 资金口袋口径已对齐，但真实成交仍靠人工执行 |
| 止盈止损 | `tight_minus2` + `max_hold=8` 由 replay 自动执行 | `intraday_stop_monitor_service` 已迁入同源纪律，但只推提醒 | 部分对齐 | 退出规则同源，执行介质不同 |
| 单次 entry + 单次 exit 契约 | 当前 frozen 双池 baseline 未启用 scale-in / scale-out | 开启 stop monitor 时，`add/reduce` 推送被抑制，退出由 stop monitor 接管 | 部分对齐 | 合约方向已接近，同样仍是提醒而非自动成交 |
| T+1 / 盈亏记账 | replay 引擎内严格执行并直接体现在 `trades.csv` | live 依赖真实账户持仓与人工成交回写 | 部分对齐 | 风控提醒已考虑真实持仓，但收益统计不是 replay 同构 |
| overlay / hedge 叠加层 | 当前默认 rank 基线 manifest 同时记录 `bear_attack + gate` / `expectancy_plus_hedge`（70.8% / -12.48%），它仍属于多头主链之上的对冲叠加层 | live final-buy 默认不挂 overlay / hedge gate，主系统也未接入对冲腿执行 | 故意不对齐 | 当前默认只冻结 rank 多头主链（54.31%）与其 overlay 参考（70.8%）；live 依旧只迁入多头 final-buy，不接对冲腿 |
| 第三策略 / rebound / 20-20-60 切换 | 仍在研究/规划线 | 主系统未接入 | 未对齐 | 后续若沙盒定稿，应单独新增差异项 |
| market_review | 不属于 intraday frozen baseline | 仍保留 LLM | 故意不对齐 | 除非它开始参与盘中入场，否则不视为漂移 |

## 5. 更新规则

后续凡是命中下面任一条件，都必须在同一次任务里更新本文件：

1. 改了沙盒 frozen manifest、replay 配置、baseline 因子口径或退出纪律。
2. 改了 live 主链路的 hunter / proxy / confirmation / stop monitor / sub-book / push 契约。
3. 改了 `.env.example` 或默认开关，导致 live 默认语义变化。
4. 新增第三策略、overlay、hedge、rebound 等会改变“主系统是否仍等于 frozen baseline”的模块。

更新时至少做三件事：

1. 改“当前差异矩阵”里受影响的那一行。
2. 在下面“变更流水”新增一条记录。
3. 若这次变更不打算迁到主系统，也要明确写成 `故意不对齐` 或 `未对齐`，不能留空。

## 6. 变更流水写法

每次新增一条，不覆盖旧记录。建议格式：

| 日期 | 变更侧 | 变更项 | 影响的差异行 | 结果 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 2026-05-06 | sandbox | 将当前默认 frozen baseline 收口到 `dual_pool_rank_topk_v1_4y_to_20260430_20260506` | 盘中 LLM 依赖 / 最终入场 gate / overlay / hedge 叠加层 | 已对齐 | 之后关于“当前沙盒基线”的讨论一律以 long-only `54.31%`、overlay `70.8%` 为准；旧 `52.05/26.85/59.92` 仅保留作历史审计 |
| 2026-05-06 | live | 修正子账本买入建议金额从“25% 可用现金”改为“25% 权益口袋，并再受现金/剩余暴露约束” | 仓位建议语义 | 部分对齐 | `pro30_book` / `styleC30_book` 的飞书建议金额现和沙盒 `position_sizing_mode=compounding + tier_a/b_capital_pct=25` 同口径；仍只推提醒，不自动下单 |
| 2026-05-06 | live | 修正 `intraday_watch_scan` 从“启动时间锚定”改为“墙钟 10m 对齐”，并补充观察态跳过日志里的 `gate_reason/15m/5m` 细节 | 决策节拍 | 已对齐 | 启动于 08:23 的服务不再整天漂到 `09:34/09:44/...`；日志也能直接说明 `reason=rank_only` 下究竟是 `5m` timing 还是别的门控拦住最终买点 |
| 2026-04-25 | sandbox/live | 示例 | 决策节拍 | 已对齐 | sandbox 改为 10m，同步把 live 扫描调到 10m |

填写原则：

- `变更侧` 只能写 `sandbox`、`live`、`sandbox/live`
- `结果` 只能写 `已对齐`、`部分对齐`、`未对齐`、`故意不对齐`、`待确认`
- 如果本次只改沙盒没改主系统，不要写“已同步”，应直接写真实差异状态

## 7. 已补录的关键变更

| 日期 | 变更侧 | 变更项 | 影响的差异行 | 结果 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 2026-04-20 | sandbox | 形成一版“主系统 vs 沙盒差异评估”分析稿 | 全表 | 待确认 | 当时还是一次性分析，不是持续台账，且部分结论随后已过时 |
| 2026-04-22 | sandbox | 冻结 4y overlay hedge 基线 `bear_attack + gate` | overlay / hedge 叠加层 | 故意不对齐 | `overlay_feedback_4y_v2bearattackgate_r1_20260422.json` 把 59.92% / -15.04% 冻结为沙盒 overlay 基线，但该层未要求立即迁入 live final-buy |
| 2026-04-23 | live | final-buy 收口到 frozen parity 规则链 | prefilter 规则链 / 最终入场 gate | 已对齐 | 主系统移除 overlay push gate 对 final-buy 的干扰，仅保留 hunter + timeframe confirmation + proxy_hard@55 |
| 2026-04-23 | live | 子账本路由与 sandbox-parity stop monitor 落地 | 子账本 / 仓位建议 / 止盈止损 / 单次 entry-exit 契约 | 部分对齐 | 账本隔离与退出纪律已迁入，但 live 仍是提醒系统，不是自动执行引擎 |
| 2026-04-23 | live | 盘中默认 kill-switch 开启，完整 watch scan 去 LLM | 盘中 LLM 依赖 | 已对齐 | live watch scan 默认 rule-only，每日复盘仍保留 LLM |
| 2026-04-25 | sandbox/live | 建立本持续台账，并把维护要求写入 AGENTS | 全表 | 已对齐 | 后续任何一侧变更都应先改本文件，避免再次靠一次性分析文档追状态 |
| 2026-04-27 | sandbox | replay 新增 `proxy_band_v1` 灰区门控实验 | 最终入场 gate | 未对齐 | 仅 sandbox replay 新增“阈值下方 1 分灰区降级通过、低于灰区再拒绝”的实验模式，live 默认链路仍保持 `proxy_hard@55` |
| 2026-04-27 | sandbox | replay 新增 `proxy_rank_topk_v1` 排序实验 | 最终入场 gate | 未对齐 | 仅 sandbox replay 把 post-confirmation proxy 从硬 veto 改为排序后按 top-k 尝试入场，live 默认链路仍保持 `proxy_hard@55` |
| 2026-05-01 | live | 主系统多头 final-buy 切到 `proxy_rank_topk_v1` | 最终入场 gate | 已对齐 | `src/services/intraday_monitor_service.py` 现会在开启子账本 + stop monitor 的主系统多头链里，先完成 `confirmed + open` 判定，再按子账本把同一轮候选按 `proxy_score / normalized_score / priority` 排序，仅放行各自 top-k；overlay / hedge 仍故意不迁入 live |
| 2026-05-07 | live | 保留分钟线确认状态并补齐观察态 15m/5m 日志 | 最终入场 gate | 已对齐 | live 在 `resolve_trading_discipline()` 重建纪律快照后继续以当前 `intraday_timeframe_confirmation` 为准，观察态跳过日志会直出 `15m=<quality>`、`5m=<timing>`、`vol_ratio/dev_fast/recent_ret`，便于确认未推送是沙盒同源 timing 筛选而非数据或通知链路异常 |
| 2026-05-07 | sandbox | 新增 replay-only `entry_watch_statuses=ready+confirmed` 实验并跑完 4y 对照 | 最终入场 gate | 未对齐 | ready-entry 仅用于量化 5m timing 是否过严，live 未迁移且仍要求 `confirmed + open`；实验结果双池 long-only 从 frozen `54.31% / 1682 trades` 到 `60.01% / 1801 trades`，但 styleC30 从 `52.19%` 降至 `17.26%`，不宜直接放宽 live |
| 2026-05-07 | sandbox/live | 新增 replay-only `entry_timing_statuses=favorable/neutral/chase_risk` soft-confirm 实验，跑完 4y 后迁入 live final-buy | 最终入场 gate | 已对齐 | soft-confirm 将 ready 候选继续交给 `proxy_rank_topk_v1` 排序，但只允许 5m `favorable/neutral/chase_risk`，继续排除 `wait_pullback`；结果双池 long-only 到 `63.99% / 1739 trades`，pro30 `78.48%`、styleC30 `49.49%`；live 已按该 allow-list 放行最终买点，不迁入 ready 全放 |
| 2026-05-07 | live | 分钟线确认缓存改为同进程同交易日跨 watch scan 共享 | 决策节拍 / 最终入场 gate | 已对齐 | 只减少 60m/15m/5m K 线重复整窗拉取，后续轮次改为刷新最近 3 根并滚动合并；不改变 `ready/confirmed` 分类、top-k 排序或最终推送语义 |
| 2026-05-08 | live | 分钟线确认链补上 Efinance/Akshare 分钟 K 线回退 | 最终入场 gate | 已对齐 | `DataFetcherManager.get_intraday_data()` 在 TickFlow 失败后，现可继续沿现有优先级回退到 RQData、Efinance、Akshare 的 1m/5m/15m/30m/60m K 线；这是 live-only 的数据可用性修复，不改变 sandbox replay 口径，也不改变 `soft-confirm` 的 allow-list、本轮 top-k 排序或最终买点定义 |
| 2026-05-08 | live | 分钟线确认链补上 realtime current-bar refresh | 最终入场 gate | 已对齐 | `src/services/intraday_timeframe_confirmation.py` 现会在分钟历史窗口已存在时，再按当前交易时段 bucket 用 `DataFetcherManager.get_realtime_quote()` 刷新当前 5m/15m/60m bar；因此 `realtime_source_priority` 中已开启的腾讯/新浪源会直接进入 live confirmation，但这层只补当前 bar，不改变 sandbox replay 口径、soft-confirm allow-list 或最终 top-k 定义 |
| 2026-05-08 | live | 盘中重启时 watch scan 立即补跑，观察态日志补全 confirmation/source 明细 | 决策节拍 / 最终入场 gate | 已对齐 | steady-state 仍是墙钟 10m 节拍；新增的是“连续竞价时段内重启先补一轮”的 operational 补偿，不改变 baseline 语义。schedule 模式下若 `scheduled_stock_codes=None`，live 会回退到最新 `config.stock_list` 做市场时段判断，避免误判成 `run_immediately=false`；observe-only 日志现会直出 `confirm_status/confirm_gate/15m/5m/period rows+source`，后续可直接区分是 5m timing 未放行还是分钟线字段/来源异常 |
| 2026-05-08 | live | 60m confirmation 改按跨日历史窗口补齐，并在盘前自检前一交易日分钟线 | 最终入场 gate / 决策节拍 | 已对齐 | live confirmation 在 `current_time` 已知时，若 60m 缓存为空或不足样本，会改按“上一完成交易日 -> 当前自然日”重拉历史分钟线，不再把 TickFlow 当日内 4 根 60m 直接判成 unavailable；watch scan 在盘前窗口还会做一次“前一交易日分钟线是否可拉取”自检，便于在开盘前发现 data-provider 缺口。该变更只修复 live 的数据口径和可观测性，不改变 sandbox replay 的 soft-confirm allow-list、子账本 top-k 或最终推送契约 |
| 2026-05-08 | live | 取消盘中重启立即插队补跑，改为启动先准备上一完整交易日分钟线，再等开盘对齐的 10m tick；A 股首轮 `09:30`、第二轮 `09:40`，休盘时 scheduler 条件不放行 watch scan | 决策节拍 | 已对齐 | 运行节拍重新收口到 frozen baseline 的 10m decision tick；午休/休盘只推进后台检查点，不进入 `run_intraday_watch_scan_once`，减少无效轮询和错位扫描 |

## 8. 使用建议

以后如果用户说“沙盒这次改了什么、主系统跟上没有”，不要重新从头比一遍；先看本台账：

1. 差异矩阵有没有对应行
2. 变更流水有没有新增记录
3. 若没有，就说明这次改动没有按仓库要求落账，应先补文档再继续实现

这份文件的作用不是替代代码，而是把“迁移口径”固定成团队可持续维护的一张总表。
