# Ricequant RQData 接入与四年期使用建议

本文档只覆盖当前仓库已经落地或已经确认可落地的 Ricequant 使用路径，目标是把你拿到的米筐教育资格尽量转化成可执行的研究资产，而不是停留在“以后可以接”。

## 1. 先说结论

- Ricequant 支持实时数据。
  - 拉取型实时接口：`current_snapshot`、`current_minute`、`get_live_ticks`、`get_live_minute_price_change_rate`
  - 推送型实时接口：`LiveMarketDataClient` websocket
- 股票 / ETF 的 `get_price()` 在日线和分钟线下默认使用前复权，即 `adjust_type='pre'`。
- tick 数据不做复权，开盘集合竞价相关接口也不属于复权语义范围。
- 对我们当前仓库来说，最稳的接法不是把米筐散落在业务代码里直接调用，而是作为 `data_provider/` 里的一个可选 provider 接入，继续复用现有优先级、缓存、容错和 fallback 机制。

## 2. 当前仓库已经怎么接

本轮已经新增一个默认关闭的可选 provider：

- `data_provider/rqdata_fetcher.py`
- `data_provider/base.py`
- `.env.example`
- `scripts/rqdata_smoke.py`

设计约束：

- 默认关闭，只有 `RQDATA_ENABLED=true` 且用户名密码存在时才启用。
- 运行时动态 import `rqdatac`，未安装或登录失败时自动降级，不拖垮主流程。
- 当前先覆盖最值钱的三类能力：A 股 / ETF 日线、分钟线、实时快照。
- 如需让实时行情优先走米筐，请显式把 `rqdata` 写到 `REALTIME_SOURCE_PRIORITY` 前面；不写时仍保持原有优先级链。

这意味着：

- 你可以先把米筐当成增强数据源接进来，不需要推翻现在的多数据源体系。
- 未来如果米筐额度、速度或字段表现好，再逐步把更多链路切到它上面，而不是一次性大迁移。

## 3. 安装与烟测 Checklist

### 3.1 安装

在当前虚拟环境执行：

```powershell
pip install rqdatac
```

### 3.2 环境变量

在 `.env` 里至少补这几项：

```env
RQDATA_ENABLED=true
RQDATA_USERNAME=你的账号或 license
RQDATA_PASSWORD=你的密码或 license key
RQDATA_PRIORITY=1
RQDATA_ADJUST_TYPE=pre
```

如需把实时优先级显式写死，也可以加：

```env
REALTIME_SOURCE_PRIORITY=rqdata,tickflow,tushare,tencent,akshare_sina,efinance,akshare_em
```

### 3.3 烟测脚本

```powershell
python scripts/rqdata_smoke.py --symbol 000001.SZ --days 10
```

脚本会依次验证：

- `rqdatac` 是否可导入
- 账号是否能登录
- `id_convert` 是否能把代码转成 order_book_id
- `get_price(..., frequency="1d")` 是否返回前复权日线
- `current_snapshot()` 是否能拿到盘中快照
- `current_minute()` 是否能拿到分钟级实时数据

如果你本机还没安装 `rqdatac`，脚本会直接报错退出，不会误导你以为 provider 已可用。

## 4. 这四年最值得优先榨干的数据

不要一上来就摊太多线。对你现在的系统和目标，优先级建议如下。

### 4.1 第一优先级：前复权分钟线 + 实时快照

这是最容易直接转化为执行质量和信号稳定性的部分。

能做什么：

- 用更干净的前复权分钟线替换当前分钟级 fallback 数据源中的噪声较高环节。
- 让 intraday Hunter / 多周期确认 / 盘中止盈止损使用同一口径的分钟线和快照来源。
- 减少因为不同数据源复权口径不一致导致的均线、涨跌幅、区间位置漂移。

为什么值钱：

- 你当前主系统最靠近收益的一段是盘中候选筛选、确认和执行提醒，这一段比“再加十个慢因子”更容易立刻产生质量提升。
- 盘中链路对分钟线连续性、复权一致性和快照稳定性非常敏感。

### 4.2 第二优先级：集合竞价与 live tick

这部分更偏执行层增强，不一定直接提高信号本身，但能明显改善入场时机和风控反应。

优先可看的接口：

- `get_live_ticks`
- `current_snapshot`
- `get_open_auction_info`
- `get_auction_info`

适合的用途：

- 识别高开低走、冲高回落、开盘弱转强等 opening regime
- 给现有 `proxy_hard` 和多周期确认加一个“开盘微结构”过滤层
- 更早识别异常放量与盘口失真，减少一开盘就追高

注意：

- tick 不复权，所以它更适合做盘中微结构和执行过滤，不适合直接替代主日线/分钟线因子口径。

### 4.3 第三优先级：更稳定的标的元数据与映射体系

看起来不起眼，但对工程长期收益率有帮助，因为它能减少错票、漏票、跨市场映射错误。

可直接用的能力：

- `id_convert`
- `instruments`
- `all_instruments`

适合做什么：

- 统一 stock code 到 `order_book_id`
- 做股票 / ETF / 指数 / 行业成分的静态元数据缓存
- 后面接行业、主题、可交易状态、上市退市过滤时都更顺手

### 4.4 第四优先级：因子研究与横截面扩展

这部分潜力最大，但最容易拖慢项目，所以建议在前 1-3 项稳定后再做。

建议先围绕现有框架做，不要另起炉灶：

- 横截面动量：3 日 / 5 日 / 10 日 / 20 日相对强度
- 位置因子：距 20 日高点、20 日区间分位、MA5/MA10/MA20 偏离
- 量价质量：量比、放量突破、缩量回踩、换手率质量
- 开盘结构：集合竞价强弱、开盘 5 分钟价量配合
- 板块联动：行业 / 概念热度扩散强度

更现实的目标不是“因为多了米筐就自然提高收益率”，而是：

- 降低噪声数据造成的误判
- 把已有有效规则跑得更稳
- 让你后续做消融、A/B、回放时使用一致的数据底座

## 5. 面向当前系统的分阶段路线

### Phase 1：把米筐当成可选 provider 跑通

目标：

- 安装 `rqdatac`
- 跑通 `scripts/rqdata_smoke.py`
- 在本地 `.env` 开启 `RQDATA_ENABLED=true`
- 用现有回放 / 实时链路观察 provider 命中率、速度和降级行为

判定标准：

- 不影响现有主流程
- 缺包 / 登录失败时 fail-open
- 关键接口返回稳定，不出现明显口径漂移

### Phase 2：把分钟线和实时快照接入盘中关键链路

目标：

- 让 intraday 候选筛选、多周期确认、止盈止损优先读 RQData
- 对比 TickFlow / Tencent / Akshare 口径差异
- 明确哪些字段米筐更稳，哪些字段仍保留原 provider 兜底

重点不是“全量替换”，而是“把最敏感的链路先换成更稳的数据”。

### Phase 3：做高 ROI 因子专题

建议先做三条，不要同时开十条：

1. 开盘竞价 + 开盘 5 分钟强弱过滤
2. 分钟级放量突破 / 缩量回踩质量因子
3. 板块相对强度 + 个股相对强度联动

每条都用你现有的 replay / sandbox / live 提醒链路做最小闭环验证，再决定是否保留。

## 6. 目前已知边界

- 当前 skeleton 先只处理 A 股 / ETF；港股、美股、北交所没有在这个 provider 里展开。
- 现在只接了日线、分钟线、实时快照，websocket push、tick 深用、基本面与更高阶研究接口还没接。
- 机器上目前还没安装 `rqdatac`，所以本轮只完成了代码骨架与编译验证，未做真实账户在线烟测。

## 7. 建议你接下来先做什么

按投入产出比排序：

1. 先在本机装 `rqdatac`，跑一遍 `scripts/rqdata_smoke.py`
2. 确认分钟线和实时快照在你的账户下是否稳定、是否有限频或字段限制
3. 再决定要不要把 RQData 提升为 intraday 默认首选 provider

在这之前，不建议直接大规模重写因子框架。