# -*- coding: utf-8 -*-
"""Push trade action helper.

根据 ``operation_advice``、当前价格以及组合快照，把 LLM 给出的定性
建议（买入/加仓/减仓/卖出/观望…）翻译成"实操股数 + 名义金额"，用
于日度分析报告的推送行，让用户直接看到"今天要买多少股/减多少股"。

设计取舍（来自与用户对齐的参数，2026-04）：
        * 买入/加仓：优先按组合快照 ``sizing.single_position_limit_pct``
            对应的权益口袋计算单笔目标金额，再同时受可用现金与剩余暴露
            空间约束；若快照缺少 sizing 字段，才回退到可用现金的固定比例。
            A 股再按 100 股一手向下取整。
    * 减仓：卖掉当前持仓的 1/3（向下取整到整手）。
    * 卖出 / 强烈卖出：视作清仓，卖出全部持仓股数。
    * 持有 / 观望 / 未识别：不输出实操行。
    * 无法获取现价或组合快照：静默跳过，不影响原报告。

本模块仅负责"计算建议股数"，不会真的下单，也不会改变现有分析主流程。
"""

from __future__ import annotations

import logging
from math import floor
from typing import Any, Dict, Iterable, Mapping, Optional

from data_provider.base import canonical_stock_code

logger = logging.getLogger(__name__)


# 固定参数（用户 2026-04 对齐确认）
DEFAULT_PUSH_ACCOUNT_ID = 2
DEFAULT_BUY_CASH_PCT = 25.0          # 旧快照回退：可用现金 25%
DEFAULT_TRIM_FRACTION = 1.0 / 3.0    # 减仓：当前持仓的 1/3

# advice 关键词到语义的匹配顺序（优先级从上往下，先匹配的生效）
# 注意：把更具体的（加仓 / 减仓 / 清仓 / 强烈卖出）放在宽泛的关键词之前。
_ADVICE_RULES: tuple[tuple[str, str], ...] = (
    ("加仓", "add"),
    ("accumulate", "add"),
    ("add position", "add"),
    ("减仓", "trim"),
    ("reduce", "trim"),
    ("trim", "trim"),
    ("清仓", "sell"),
    ("强烈卖出", "sell"),
    ("strong sell", "sell"),
    ("卖出", "sell"),
    ("sell", "sell"),
    ("强烈买入", "buy"),
    ("strong buy", "buy"),
    ("买入", "buy"),
    ("buy", "buy"),
    ("持有", "none"),
    ("hold", "none"),
    ("观望", "none"),
    ("watch", "none"),
    ("wait", "none"),
)


def _classify_advice(advice: Any) -> str:
    """把自由文本 advice 归类到 {buy, add, trim, sell, none}。"""
    if advice is None:
        return "none"
    text = str(advice).strip().lower()
    if not text:
        return "none"
    for keyword, kind in _ADVICE_RULES:
        if keyword.lower() in text:
            return kind
    return "none"


def _safe_float(value: Any) -> Optional[float]:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if numeric != numeric:  # NaN
        return None
    return numeric


def _infer_market(code: str) -> str:
    """从股票代码推断市场，用于确定手数（A 股 100，港股美股 1）。"""
    raw = str(code or "").strip().lower()
    if not raw:
        return "cn"
    if raw.startswith("hk") or raw.startswith("hkex"):
        return "hk"
    # 纯字母代码视为美股（AAPL、TSLA 等）
    if raw.isalpha():
        return "us"
    # 含字母 + 数字混合（如 BABA、700.HK）再细分
    if "." in raw:
        suffix = raw.split(".")[-1]
        if suffix == "hk":
            return "hk"
        if suffix in ("sh", "sz", "bj"):
            return "cn"
    # 默认 A 股 6 位数字
    return "cn"


def _lot_size_for_market(market: str) -> int:
    return 100 if market == "cn" else 1


def _floor_to_lot(shares: float, lot_size: int) -> int:
    if shares <= 0 or lot_size <= 0:
        return 0
    return int(floor(shares / lot_size) * lot_size)


def _find_position_shares(
    snapshot: Mapping[str, Any],
    symbol: str,
) -> float:
    """在 snapshot 里找指定 symbol 的总持仓股数（跨账户累加）。"""
    target = canonical_stock_code(symbol or "")
    if not target:
        return 0.0
    total = 0.0
    accounts = snapshot.get("accounts") if isinstance(snapshot, Mapping) else None
    if not isinstance(accounts, Iterable):
        return 0.0
    for account in accounts:
        if not isinstance(account, Mapping):
            continue
        positions = account.get("positions") or []
        for pos in positions:
            if not isinstance(pos, Mapping):
                continue
            if canonical_stock_code(pos.get("symbol") or "") != target:
                continue
            qty = _safe_float(pos.get("quantity"))
            if qty is None:
                qty = _safe_float(pos.get("shares"))
            if qty is not None:
                total += max(0.0, qty)
    return total


def _format_text(
    *,
    verb_key: str,
    shares: int,
    notional: float,
    currency: str,
    language: str,
) -> str:
    lang = (language or "zh").lower()
    if lang.startswith("en"):
        verb_map = {
            "buy": "Buy",
            "add": "Add",
            "trim": "Trim",
            "sell": "Sell all",
        }
        verb = verb_map.get(verb_key, verb_key.title())
        return f"💰 Action: {verb} {shares} shares (≈{notional:,.2f} {currency})"
    verb_map_zh = {
        "buy": "买入",
        "add": "加仓",
        "trim": "减仓",
        "sell": "清仓",
    }
    verb = verb_map_zh.get(verb_key, verb_key)
    return f"💰 实操建议：{verb} {shares} 股（约 {notional:,.2f} {currency}）"


def _resolve_buy_budget(
    *,
    portfolio_snapshot: Mapping[str, Any],
    buy_cash_pct: float,
) -> float:
    sizing = portfolio_snapshot.get("sizing") if isinstance(portfolio_snapshot, Mapping) else None
    if isinstance(sizing, Mapping):
        available_cash = _safe_float(sizing.get("available_cash_to_buy"))
    else:
        available_cash = None
    if available_cash is None:
        available_cash = _safe_float(portfolio_snapshot.get("total_cash")) or 0.0
    available_cash = max(0.0, available_cash)

    if not isinstance(sizing, Mapping):
        return available_cash * max(0.0, buy_cash_pct) / 100.0

    total_equity = max(0.0, _safe_float(portfolio_snapshot.get("total_equity")) or 0.0)
    single_position_limit_pct = _safe_float(sizing.get("single_position_limit_pct"))
    remaining_exposure_amount = _safe_float(sizing.get("remaining_exposure_amount"))

    if single_position_limit_pct is None:
        target_budget = available_cash * max(0.0, buy_cash_pct) / 100.0
    else:
        target_budget = total_equity * max(0.0, single_position_limit_pct) / 100.0

    budget_candidates = [target_budget, available_cash]
    if remaining_exposure_amount is not None:
        budget_candidates.append(max(0.0, remaining_exposure_amount))
    return min(budget_candidates)


def compute_trade_action(
    *,
    advice: Any,
    symbol: str,
    price: Any,
    portfolio_snapshot: Optional[Mapping[str, Any]],
    report_language: str = "zh",
    buy_cash_pct: float = DEFAULT_BUY_CASH_PCT,
    trim_fraction: float = DEFAULT_TRIM_FRACTION,
) -> Optional[Dict[str, Any]]:
    """根据建议+现价+组合快照，返回一个实操动作字典。

    返回 ``None`` 表示不产生实操行（advice 是持有/观望、无快照、无价等）。
    返回字典字段：
        ``side``:     ``buy`` / ``add`` / ``trim`` / ``sell``
        ``shares``:   建议股数（>=0，整手）
        ``notional``: 建议名义金额（约数）
        ``currency``: 名义金额使用的币种
        ``text``:     准备直接放进报告/推送的一行文字
    """
    kind = _classify_advice(advice)
    if kind == "none":
        return None
    if not portfolio_snapshot or not isinstance(portfolio_snapshot, Mapping):
        return None
    safe_price = _safe_float(price)
    if safe_price is None or safe_price <= 0:
        return None

    currency = str(portfolio_snapshot.get("currency") or "CNY")
    market = _infer_market(symbol)
    lot_size = _lot_size_for_market(market)
    current_shares = _find_position_shares(portfolio_snapshot, symbol)
    has_position = current_shares > 0

    sizing = portfolio_snapshot.get("sizing") if isinstance(portfolio_snapshot, Mapping) else None
    # 决定 side 语义
    if kind == "buy":
        side = "add" if has_position else "buy"
    elif kind == "add":
        if not has_position:
            # 建议加仓但系统里没仓位，降级成普通买入
            side = "buy"
        else:
            side = "add"
    elif kind == "trim":
        if not has_position:
            return None
        side = "trim"
    elif kind == "sell":
        if not has_position:
            return None
        side = "sell"
    else:  # 理论不可达
        return None

    if side in ("buy", "add"):
        budget = _resolve_buy_budget(
            portfolio_snapshot=portfolio_snapshot,
            buy_cash_pct=buy_cash_pct,
        )
        raw_shares = budget / safe_price if safe_price > 0 else 0.0
        shares = _floor_to_lot(raw_shares, lot_size)
        if shares <= 0:
            return None
        notional = shares * safe_price
    elif side == "trim":
        raw_shares = current_shares * max(0.0, trim_fraction)
        shares = _floor_to_lot(raw_shares, lot_size)
        if shares <= 0:
            return None
        notional = shares * safe_price
    else:  # sell all
        shares = _floor_to_lot(current_shares, lot_size)
        if shares <= 0:
            # 持有零散股（不足一手），直接给出全部
            shares = int(max(0.0, current_shares))
        if shares <= 0:
            return None
        notional = shares * safe_price

    text = _format_text(
        verb_key=side,
        shares=shares,
        notional=notional,
        currency=currency,
        language=report_language,
    )
    return {
        "side": side,
        "shares": shares,
        "notional": round(notional, 2),
        "currency": currency,
        "text": text,
    }


def load_push_portfolio_snapshot(
    *,
    account_id: int = DEFAULT_PUSH_ACCOUNT_ID,
) -> Optional[Dict[str, Any]]:
    """Lazy 读一次组合快照；任何异常都降级成 ``None``，保证不影响主流程。"""
    try:
        from src.services.portfolio_service import PortfolioService

        svc = PortfolioService()
        return svc.get_portfolio_snapshot(account_id=account_id)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(
            "load_push_portfolio_snapshot failed (account_id=%s): %s",
            account_id,
            exc,
        )
        return None
