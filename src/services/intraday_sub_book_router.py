# -*- coding: utf-8 -*-
"""Intraday sub-book (子账本) 路由。

把盘中候选股票路由到对应的策略子账本（account_id + 账本名），让
``push_trade_action_service.compute_trade_action`` 基于对应子账本自己的
可用现金 / 持仓去算"建议买多少 / 减多少"，实现与沙盒
``replay_config_dual_pool_*_w55m.json`` 同源的资金隔离语义：
pro30_book 与 styleC30_book 各自 90k、互不抢资金，和 2026-04-18
冻结的 52.05% 双池最优版本对齐（见
``docs/intraday-live-vs-sandbox-gap-and-subbook-plan-20260420.md`` §3.2、§5）。

严格边界（对应 AGENTS.md 与上述文档 §0）：
    - 本模块只决定 "提醒侧用哪个账户算仓位建议"，不触发任何自动下单；
    - 子账本本身由用户在 portfolio 模块手工创建（这里不建账户、不改数据库）；
    - ``INTRADAY_SUB_BOOK_ENABLED=false`` 或 JSON 解析失败时整体退化回
      原行为（单账户默认 DEFAULT_PUSH_ACCOUNT_ID=2），保证不影响主流程。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Mapping, Optional, Sequence

from data_provider.base import canonical_stock_code

logger = logging.getLogger(__name__)


_BOOK_NAME_KEY = "name"
_ACCOUNT_ID_KEY = "account_id"
_SYMBOLS_KEY = "symbols"


def normalize_sub_books(raw_books: Any) -> tuple:
    """把原始 JSON 解析结果规范化成元组结构。

    返回形如 ``(("pro30_book", 3, frozenset({"000001", ...})), ...)``。
    任何结构异常的条目会被丢弃并 warning，不抛异常，上层只需把
    "健康条目" 用起来即可。
    """
    if not raw_books:
        return tuple()
    if not isinstance(raw_books, Sequence):
        logger.warning(
            "INTRADAY_SUB_BOOKS_JSON must decode to a list of objects, got %r",
            type(raw_books).__name__,
        )
        return tuple()

    normalized = []
    seen_account_ids: set = set()
    seen_names: set = set()
    for index, entry in enumerate(raw_books):
        if not isinstance(entry, Mapping):
            logger.warning("INTRADAY_SUB_BOOKS_JSON[%d] is not an object; skipped", index)
            continue

        name = str(entry.get(_BOOK_NAME_KEY) or "").strip()
        if not name:
            logger.warning("INTRADAY_SUB_BOOKS_JSON[%d] missing 'name'; skipped", index)
            continue
        if name in seen_names:
            logger.warning("INTRADAY_SUB_BOOKS_JSON: duplicate name %r; later one skipped", name)
            continue

        account_raw = entry.get(_ACCOUNT_ID_KEY)
        try:
            account_id = int(account_raw)
        except (TypeError, ValueError):
            logger.warning(
                "INTRADAY_SUB_BOOKS_JSON[%s] has invalid account_id=%r; skipped",
                name,
                account_raw,
            )
            continue
        if account_id <= 0:
            logger.warning(
                "INTRADAY_SUB_BOOKS_JSON[%s] account_id must be > 0; skipped",
                name,
            )
            continue
        if account_id in seen_account_ids:
            logger.warning(
                "INTRADAY_SUB_BOOKS_JSON: duplicate account_id=%d (book=%s); later one skipped",
                account_id,
                name,
            )
            continue

        symbols_raw = entry.get(_SYMBOLS_KEY) or []
        if not isinstance(symbols_raw, Sequence) or isinstance(symbols_raw, (str, bytes)):
            logger.warning(
                "INTRADAY_SUB_BOOKS_JSON[%s] symbols must be a list; skipped",
                name,
            )
            continue

        symbol_set: set = set()
        for sym in symbols_raw:
            canonical = canonical_stock_code(str(sym or "").strip())
            if canonical:
                symbol_set.add(canonical)
        if not symbol_set:
            logger.warning(
                "INTRADAY_SUB_BOOKS_JSON[%s] has no valid symbols; skipped",
                name,
            )
            continue

        seen_names.add(name)
        seen_account_ids.add(account_id)
        normalized.append((name, account_id, frozenset(symbol_set)))

    return tuple(normalized)


def resolve_sub_book_for(
    symbol: str,
    *,
    sub_books: Sequence[Any],
) -> Optional[Dict[str, Any]]:
    """根据股票代码查出它归属的子账本，命中返回 ``{'name', 'account_id'}``，否则 None。"""
    if not sub_books:
        return None
    canonical = canonical_stock_code(str(symbol or "").strip())
    if not canonical:
        return None
    for entry in sub_books:
        # 兼容 normalize_sub_books 返回的 tuple 结构与调用方可能直接塞进来的 dict
        if isinstance(entry, tuple) and len(entry) == 3:
            name, account_id, symbol_set = entry
        elif isinstance(entry, Mapping):
            name = str(entry.get(_BOOK_NAME_KEY) or "")
            try:
                account_id = int(entry.get(_ACCOUNT_ID_KEY))
            except (TypeError, ValueError):
                continue
            symbol_set = frozenset(
                canonical_stock_code(str(s or "").strip())
                for s in (entry.get(_SYMBOLS_KEY) or [])
            )
        else:
            continue
        if canonical in symbol_set:
            return {"name": name, "account_id": account_id}
    return None
