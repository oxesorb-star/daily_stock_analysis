"""盘中止盈止损监控（Sandbox Parity Stop Monitor）。

本模块把沙盒 ``replay_config_dual_pool_*_w55m.json`` / ``production_mh15_smoke``
里的 ``quant_stop_profile=tight_minus2`` + ``max_hold_trading_days`` 搬到生产盘中：
对配置在 ``INTRADAY_SUB_BOOKS_JSON`` 里的子账本逐仓评估，触发止盈/止损/时间强退时
推送**带绝对数字**的卖出指令（股数、限价、预估成交额、浮动盈亏、子账本名、原因标签）。

边界：
  * 只读取 portfolio，不自动下单；用户在券商端手工按推送执行。
  * 只对 ``INTRADAY_SUB_BOOK_ENABLED=true`` 且落在 ``intraday_sub_books`` 白名单里的
    账本生效；原有 ``intraday_monitor_service`` 对其他账户的 stop_loss_price /
    take_profit_price 静态字段监控保持不变。
  * 止盈位按沙盒 ``tight_minus2`` 动态计算：
      - 峰值涨幅 ≥10% 起锁 +3%
      - 峰值涨幅 ≥5%  起锁 +1%
      - 峰值涨幅 ≥3.5% 起保本
      - 任何时候硬止损 -2%
  * max_hold：入场日 + ``INTRADAY_MAX_HOLD_TRADING_DAYS`` 个交易日后当日 14:30 起触发
    （与沙盒 ``IntradayReplayService`` 语义一致）。
  * 同一 (account_id, symbol, trigger_kind, 当日) 24h 内只推一次（冷却）。
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, time
from typing import Any, Dict, List, Optional, Tuple

from data_provider.base import DataFetcherManager
from src.config import Config
from src.notification import NotificationService
from src.services.portfolio_service import PortfolioService
from src.core.trading_calendar import get_market_for_stock, is_market_session_active

logger = logging.getLogger(__name__)


STOP_PROFILE_NAME = "tight_minus2"
QUANT_DYNAMIC_STOP_PROFILES = {
    "tight_minus2": (
        (10.0, 1.03, "strong_lock(+3%)"),
        (5.0, 1.01, "lock_profit(+1%)"),
        (3.5, 1.0, "breakeven"),
        (None, 0.98, "fixed(-2.0%)"),
    ),
}


def _quant_floor(entry_price: float, peak_high: float, profile_name: str) -> Tuple[float, str]:
    """与 ``src/services/intraday_replay_service.py::_quant_floor`` 保持一致。"""
    if entry_price <= 0:
        return 0.0, "invalid"
    tiers = QUANT_DYNAMIC_STOP_PROFILES.get(profile_name) or QUANT_DYNAMIC_STOP_PROFILES[STOP_PROFILE_NAME]
    highest_pct = (peak_high - entry_price) / entry_price * 100.0
    for threshold, floor_factor, label in tiers:
        if threshold is None:
            return entry_price * floor_factor, label
        if highest_pct >= threshold:
            return entry_price * floor_factor, label
    last_threshold, last_factor, last_label = tiers[-1]
    return entry_price * last_factor, last_label


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _quote_field(quote: Any, *field_names: str) -> Any:
    if quote is None:
        return None
    for field_name in field_names:
        if isinstance(quote, dict):
            value = quote.get(field_name)
        else:
            value = getattr(quote, field_name, None)
        if value is not None:
            return value
    return None


def _earliest_open_date(database_path: str, account_id: int, symbol: str) -> Optional[date]:
    """读 ``portfolio_position_lots`` 里该仓位最早 open_date。"""
    try:
        conn = sqlite3.connect(database_path)
        try:
            cur = conn.execute(
                "SELECT MIN(open_date) FROM portfolio_position_lots "
                "WHERE account_id=? AND UPPER(symbol)=? AND remaining_quantity > 0",
                (int(account_id), symbol.upper()),
            )
            row = cur.fetchone()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("[IntradayStop] 查询 open_date 失败 acc=%s symbol=%s: %s", account_id, symbol, exc)
        return None
    if not row or not row[0]:
        return None
    raw = row[0]
    if isinstance(raw, date):
        return raw
    try:
        return datetime.strptime(str(raw)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _fetch_peak_high_and_trading_days(
    fetcher: DataFetcherManager,
    symbol: str,
    entry_date: date,
    *,
    fallback_peak: float,
) -> Tuple[float, int]:
    """取入场日起的 5m bars，返回 (peak_high, distinct_trading_days_count)。

    ``distinct_trading_days_count`` 含入场日本身；用来判定 max_hold 真实交易日数，
    避免周末/节假日把 15 日强退变成 15 日历日。
    """
    try:
        df, _src = fetcher.get_intraday_data(symbol, period="5m", count=15 * 48 + 48)
    except Exception as exc:
        logger.warning("[IntradayStop] 取 %s 5m bars 失败，回退: %s", symbol, exc)
        return fallback_peak, 1

    if df is None or df.empty or "date" not in df.columns or "high" not in df.columns:
        return fallback_peak, 1

    try:
        import pandas as pd
        dates = pd.to_datetime(df["date"], errors="coerce")
        mask = dates.dt.date >= entry_date
        filtered = df.loc[mask]
        if filtered.empty:
            return fallback_peak, 1
        peak = float(filtered["high"].max())
        distinct_days = int(filtered["date"].astype("datetime64[ns]").dt.normalize().nunique())
    except Exception as exc:
        logger.warning("[IntradayStop] 处理 %s 5m bars 失败，回退: %s", symbol, exc)
        return fallback_peak, 1

    peak = max(peak, fallback_peak)
    return peak, max(1, distinct_days)


def _resolve_current_price(
    fetcher: DataFetcherManager,
    symbol: str,
    position: Dict[str, Any],
) -> Tuple[Optional[float], Optional[str]]:
    try:
        quote = fetcher.get_realtime_quote(symbol)
    except Exception as exc:
        logger.warning("[IntradayStop] 取 %s 实时报价失败: %s", symbol, exc)
        return None, None
    if quote is None:
        return None, None
    price = _to_float(_quote_field(quote, "price", "last", "current"))
    if price is None or price <= 0:
        last_price = _to_float(position.get("last_price"))
        if last_price is not None and last_price > 0:
            return last_price, str(position.get("name") or "")
        return None, None
    name = str(_quote_field(quote, "name") or position.get("name") or "")
    return price, name


def evaluate_stop_trigger(
    *,
    entry_price: float,
    peak_high: float,
    current_price: float,
    entry_date: date,
    today: date,
    now_time: time,
    trading_days_since_entry: int,
    max_hold_trading_days: int,
    profile_name: str = STOP_PROFILE_NAME,
) -> Optional[Dict[str, Any]]:
    """纯函数：给定输入判断是否触发退出。用于单元测试。

    返回 dict: ``{"kind": "stop"|"max_hold", "reason_label": str,
    "stop_price": float, "peak_high": float}``；未触发返回 None。
    """
    if entry_price <= 0 or current_price <= 0:
        return None
    peak_high = max(peak_high, entry_price, current_price)
    stop_price, tier_label = _quant_floor(entry_price, peak_high, profile_name)
    if stop_price > 0 and current_price <= stop_price:
        return {
            "kind": "stop",
            "reason_label": tier_label,
            "stop_price": stop_price,
            "peak_high": peak_high,
        }
    deadline_reached = trading_days_since_entry >= max_hold_trading_days + 1  # 入场日算第 1 天
    if deadline_reached and now_time >= time(14, 30):
        return {
            "kind": "max_hold",
            "reason_label": f"max_hold (>={max_hold_trading_days} 交易日, 14:30+)",
            "stop_price": current_price,
            "peak_high": peak_high,
        }
    return None


def _format_stop_alert_message(
    *,
    book_name: str,
    account_id: int,
    symbol: str,
    display_name: str,
    quantity: float,
    entry_price: float,
    entry_date: date,
    peak_high: float,
    current_price: float,
    trigger: Dict[str, Any],
    currency: str = "CNY",
) -> str:
    kind = str(trigger.get("kind") or "stop")
    reason = str(trigger.get("reason_label") or "")
    stop_price = float(trigger.get("stop_price") or 0.0)
    exit_price = current_price
    proceeds = quantity * exit_price
    pnl = (exit_price - entry_price) * quantity
    pnl_pct = (exit_price - entry_price) / entry_price * 100.0 if entry_price else 0.0
    peak_pct = (peak_high - entry_price) / entry_price * 100.0 if entry_price else 0.0

    icon = "🔴" if kind == "stop" else "⏰"
    headline_kind = "止损触发" if kind == "stop" else "时间强退"
    title = f"{icon} {headline_kind} | {display_name}({symbol}) · 账本 {book_name}"

    shares = int(round(quantity))
    lines = [
        f"标的：{display_name}({symbol})",
        f"账本：{book_name} (acc={account_id})",
        f"原因：{reason}",
        f"入场：{entry_price:.3f} × {shares} 股 = {entry_price * quantity:,.2f} {currency} ({entry_date.isoformat()})",
        f"峰值：{peak_high:.3f}（{peak_pct:+.2f}%）",
        f"现价：{exit_price:.3f}（触发线 {stop_price:.3f}）",
        f"卖出：{shares} 股 @ 限价 ≤{exit_price:.3f}（约 {proceeds:,.2f} {currency}）",
        f"盈亏：{pnl:+,.2f} {currency}（{pnl_pct:+.2f}%）",
    ]
    return f"{title}\n" + "\n".join(lines)


def run_intraday_stop_monitor_once(
    *,
    config: Config,
    current_time: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """盘中 sandbox-parity 止盈止损巡检，一次性跑完所有子账本持仓。"""
    if not getattr(config, "intraday_stop_monitor_enabled", False):
        return []
    if not getattr(config, "intraday_sub_book_enabled", False):
        logger.info("[IntradayStop] intraday_sub_book_enabled=False，跳过止损监控")
        return []
    sub_books = getattr(config, "intraday_sub_books", ()) or ()
    if not sub_books:
        logger.info("[IntradayStop] 未配置子账本，跳过")
        return []

    notifier = NotificationService()
    if not notifier.is_available():
        logger.info("[IntradayStop] 未配置通知渠道，跳过")
        return []

    max_hold = int(getattr(config, "intraday_max_hold_trading_days", 15) or 15)
    db_path = getattr(config, "database_path", "./data/stock_analysis.db")
    portfolio_service = PortfolioService()
    fetcher = DataFetcherManager()
    now = current_time or datetime.now()
    today = now.date()
    alerts: List[Dict[str, Any]] = []

    for book in sub_books:
        try:
            book_name, account_id, _symbols = book
        except Exception:
            continue
        try:
            snap = portfolio_service.get_portfolio_snapshot(
                account_id=int(account_id), as_of=today
            )
        except Exception as exc:
            logger.warning("[IntradayStop] acc=%s snapshot 失败: %s", account_id, exc)
            continue
        if not snap:
            continue

        for account in snap.get("accounts", []) or []:
            if int(account.get("account_id") or 0) != int(account_id):
                continue
            account_currency = str(account.get("base_currency") or "CNY")
            for position in account.get("positions", []) or []:
                symbol = str(position.get("symbol") or "").strip().upper()
                if not symbol:
                    continue
                quantity = _to_float(position.get("quantity")) or 0.0
                if quantity <= 0:
                    continue
                market = position.get("market") or get_market_for_stock(symbol)
                if not is_market_session_active(market, current_time=now):
                    continue
                avg_cost = _to_float(position.get("avg_cost"))
                if avg_cost is None or avg_cost <= 0:
                    continue

                entry_date = _earliest_open_date(db_path, int(account_id), symbol) or today
                current_price, quote_name = _resolve_current_price(fetcher, symbol, position)
                if current_price is None or current_price <= 0:
                    continue
                display_name = quote_name or str(position.get("name") or symbol)

                peak_high, trading_days = _fetch_peak_high_and_trading_days(
                    fetcher,
                    symbol,
                    entry_date,
                    fallback_peak=max(avg_cost, current_price),
                )

                trigger = evaluate_stop_trigger(
                    entry_price=avg_cost,
                    peak_high=peak_high,
                    current_price=current_price,
                    entry_date=entry_date,
                    today=today,
                    now_time=now.time(),
                    trading_days_since_entry=trading_days,
                    max_hold_trading_days=max_hold,
                    profile_name=STOP_PROFILE_NAME,
                )
                if trigger is None:
                    continue

                cooldown_key = (
                    f"intraday_stop_monitor:{account_id}:{symbol}:"
                    f"{today.isoformat()}:{trigger['kind']}"
                )
                if not notifier.should_send_with_cooldown(cooldown_key, current_time=now):
                    continue

                message = _format_stop_alert_message(
                    book_name=str(book_name),
                    account_id=int(account_id),
                    symbol=symbol,
                    display_name=display_name,
                    quantity=quantity,
                    entry_price=avg_cost,
                    entry_date=entry_date,
                    peak_high=peak_high,
                    current_price=current_price,
                    trigger=trigger,
                    currency=account_currency,
                )

                sent = False
                try:
                    sent = bool(notifier.send(message, email_stock_codes=[symbol]))
                except Exception as exc:
                    logger.warning("[IntradayStop] 推送失败 %s: %s", symbol, exc)
                if sent:
                    notifier.mark_sent_with_cooldown(cooldown_key, current_time=now)
                    alerts.append(
                        {
                            "account_id": int(account_id),
                            "book_name": str(book_name),
                            "symbol": symbol,
                            "kind": trigger["kind"],
                            "reason": trigger["reason_label"],
                            "current_price": current_price,
                            "stop_price": float(trigger["stop_price"]),
                            "quantity": quantity,
                        }
                    )

    if alerts:
        logger.info("[IntradayStop] 本轮触发 %d 条 sandbox-parity 退出提醒", len(alerts))
    return alerts
