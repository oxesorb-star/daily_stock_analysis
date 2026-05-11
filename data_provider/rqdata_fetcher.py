# -*- coding: utf-8 -*-
"""
===================================
RqDataFetcher - 米筐 RQData 可选数据源
===================================

定位：
1. 默认关闭，只有显式配置 `RQDATA_ENABLED=true` 且提供账号后才启用
2. 缺少 `rqdatac` 包、登录失败或接口异常时 fail-open，不影响主流程
3. 当前优先覆盖 A 股 / ETF 的日线、分钟线与实时快照场景

说明：
- 日线 / 分钟线使用 `rqdatac.get_price()`，默认沿用官方 `adjust_type='pre'`
- 实时快照使用 `rqdatac.current_snapshot()`
- 更高阶的 websocket 推送、风险因子、另类数据暂留给专题层接入
"""

from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timedelta
from threading import RLock
from typing import Any, Dict, Optional

import pandas as pd

from src.config import get_config

from .base import (
    BaseFetcher,
    DataFetchError,
    STANDARD_COLUMNS,
    _is_hk_market,
    _is_us_market,
    is_bse_code,
    normalize_stock_code,
)
from .realtime_types import RealtimeSource, UnifiedRealtimeQuote, safe_float

logger = logging.getLogger(__name__)

_DEFAULT_DISABLED_PRIORITY = 6
_DEFAULT_ENABLED_PRIORITY = 1
_SUPPORTED_INTRADAY_PERIODS = {"1m": 240, "5m": 48, "15m": 16, "30m": 8, "60m": 4}
_VALID_ADJUST_TYPES = {"none", "pre", "post", "pre_volume", "post_volume"}


class RqDataFetcher(BaseFetcher):
    """米筐 RQData 可选数据源。"""

    name = "RqDataFetcher"
    priority = int(os.getenv("RQDATA_PRIORITY", str(_DEFAULT_ENABLED_PRIORITY)))

    def __init__(self) -> None:
        self._rqdatac = None
        self._client_lock = RLock()
        self._initialized = False
        self._init_error: Optional[str] = None
        self._instrument_name_cache: Dict[str, str] = {}
        self.priority = self._determine_priority()

    @staticmethod
    def _env_bool(name: str, default: bool = False) -> bool:
        value = os.getenv(name)
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "on"}

    @staticmethod
    def _env_text(name: str) -> Optional[str]:
        value = (os.getenv(name) or "").strip()
        return value or None

    @staticmethod
    def _env_int(name: str, default: int) -> int:
        try:
            return int(os.getenv(name, str(default)))
        except (TypeError, ValueError):
            return default

    def _get_runtime_settings(self) -> Dict[str, Any]:
        config = get_config()
        enabled = bool(getattr(config, "rqdata_enabled", self._env_bool("RQDATA_ENABLED", False)))
        username = getattr(config, "rqdata_username", None) or self._env_text("RQDATA_USERNAME")
        password = getattr(config, "rqdata_password", None) or self._env_text("RQDATA_PASSWORD")
        priority = getattr(config, "rqdata_priority", self._env_int("RQDATA_PRIORITY", _DEFAULT_ENABLED_PRIORITY))
        adjust_type = getattr(config, "rqdata_adjust_type", None) or self._env_text("RQDATA_ADJUST_TYPE") or "pre"
        return {
            "enabled": enabled,
            "username": username,
            "password": password,
            "priority": int(priority),
            "adjust_type": adjust_type,
        }

    def _determine_priority(self) -> int:
        settings = self._get_runtime_settings()
        if settings["enabled"] and settings["username"] and settings["password"]:
            return self._env_int("RQDATA_PRIORITY", int(settings["priority"]))
        return _DEFAULT_DISABLED_PRIORITY

    def is_available(self) -> bool:
        return self._get_rqdatac(log_failure=False) is not None

    def _get_rqdatac(self, *, log_failure: bool) -> Optional[Any]:
        with self._client_lock:
            if self._initialized:
                return self._rqdatac

            settings = self._get_runtime_settings()
            if not settings["enabled"]:
                self._initialized = True
                self._init_error = "RQDATA_ENABLED=false"
                return None

            if not settings["username"] or not settings["password"]:
                self._initialized = True
                self._init_error = "RQDATA credentials missing"
                if log_failure:
                    logger.warning("RQData 已启用但缺少 RQDATA_USERNAME / RQDATA_PASSWORD")
                return None

            try:
                import rqdatac  # type: ignore
            except ImportError as exc:
                self._initialized = True
                self._init_error = f"rqdatac import failed: {exc}"
                if log_failure:
                    logger.warning("RQData 未安装 rqdatac，自动降级到现有数据源")
                return None

            try:
                rqdatac.init(username=settings["username"], password=settings["password"])
            except TypeError:
                rqdatac.init(settings["username"], settings["password"])
            except Exception as exc:  # pragma: no cover - 依赖外部账户与网络
                self._initialized = True
                self._init_error = f"rqdatac.init failed: {exc}"
                if log_failure:
                    logger.warning("RQData 登录失败，自动降级: %s", exc)
                return None

            self._rqdatac = rqdatac
            self._initialized = True
            self._init_error = None
            logger.info("RQData API 初始化成功")
            return self._rqdatac

    def _require_rqdatac(self) -> Any:
        client = self._get_rqdatac(log_failure=True)
        if client is None:
            raise DataFetchError(self._init_error or "RQData unavailable")
        return client

    @staticmethod
    def _normalize_adjust_type(value: Optional[str]) -> str:
        candidate = (value or "pre").strip().lower()
        return candidate if candidate in _VALID_ADJUST_TYPES else "pre"

    @staticmethod
    def _to_order_book_id(stock_code: str) -> str:
        normalized = normalize_stock_code(stock_code)

        if ".XSHG" in normalized.upper() or ".XSHE" in normalized.upper():
            return normalized.upper()

        if _is_us_market(normalized):
            raise DataFetchError(f"RQData 当前 skeleton 不处理美股代码: {stock_code}")
        if _is_hk_market(normalized):
            raise DataFetchError(f"RQData 当前 skeleton 不处理港股代码: {stock_code}")
        if is_bse_code(normalized):
            raise DataFetchError(f"RQData 当前 skeleton 不处理北交所代码: {stock_code}")
        if not normalized.isdigit() or len(normalized) != 6:
            raise DataFetchError(f"RQData 仅支持标准 6 位 A 股/ETF 代码: {stock_code}")

        sh_prefixes = ("5", "6", "9", "110", "113", "118", "204")
        exchange = "XSHG" if normalized.startswith(sh_prefixes) else "XSHE"
        return f"{normalized}.{exchange}"

    def _resolve_symbol_name(self, order_book_id: str) -> str:
        cached = self._instrument_name_cache.get(order_book_id)
        if cached is not None:
            return cached

        rqdatac = self._require_rqdatac()
        symbol = ""
        try:
            instrument = rqdatac.instruments(order_book_id)
            symbol = str(getattr(instrument, "symbol", "") or "")
        except Exception as exc:  # pragma: no cover - 非关键路径，失败不阻断
            logger.debug("RQData 获取合约名称失败 %s: %s", order_book_id, exc)

        self._instrument_name_cache[order_book_id] = symbol
        return symbol

    @staticmethod
    def _estimate_start_date_for_count(period: str, count: Optional[int]) -> str:
        bars_per_day = _SUPPORTED_INTRADAY_PERIODS.get(period, 240)
        requested = max(1, int(count or bars_per_day))
        estimated_trading_days = max(3, math.ceil(requested / bars_per_day) + 3)
        calendar_days = estimated_trading_days * 2 + 3
        return (datetime.now() - timedelta(days=calendar_days)).strftime("%Y-%m-%d")

    @staticmethod
    def _normalize_price_frame(df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty:
            return pd.DataFrame(columns=STANDARD_COLUMNS)

        work_df = df.copy()
        if isinstance(work_df, pd.Series):
            work_df = work_df.to_frame(name="close")

        work_df = work_df.reset_index()
        if "datetime" in work_df.columns and "date" not in work_df.columns:
            work_df = work_df.rename(columns={"datetime": "date"})
        if "total_turnover" in work_df.columns and "amount" not in work_df.columns:
            work_df["amount"] = work_df["total_turnover"]
        if "turnover" in work_df.columns and "amount" not in work_df.columns:
            work_df["amount"] = work_df["turnover"]
        if "date" not in work_df.columns and "index" in work_df.columns:
            work_df = work_df.rename(columns={"index": "date"})

        normalized = pd.DataFrame()
        normalized["date"] = pd.to_datetime(work_df.get("date"), errors="coerce")
        normalized["open"] = pd.to_numeric(work_df.get("open"), errors="coerce")
        normalized["high"] = pd.to_numeric(work_df.get("high"), errors="coerce")
        normalized["low"] = pd.to_numeric(work_df.get("low"), errors="coerce")
        normalized["close"] = pd.to_numeric(work_df.get("close"), errors="coerce")
        normalized["volume"] = pd.to_numeric(work_df.get("volume"), errors="coerce")
        normalized["amount"] = pd.to_numeric(work_df.get("amount"), errors="coerce")

        prev_close = pd.to_numeric(work_df.get("prev_close"), errors="coerce")
        if prev_close is not None and not prev_close.isna().all():
            normalized["pct_chg"] = ((normalized["close"] - prev_close) / prev_close) * 100.0
        else:
            normalized["pct_chg"] = normalized["close"].pct_change() * 100.0

        normalized = normalized[STANDARD_COLUMNS].copy()
        normalized = normalized.dropna(subset=["date", "close", "volume"])
        normalized = normalized.drop_duplicates(subset=["date"]).sort_values("date")
        normalized.reset_index(drop=True, inplace=True)
        return normalized

    def _fetch_raw_data(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        rqdatac = self._require_rqdatac()
        settings = self._get_runtime_settings()
        order_book_id = self._to_order_book_id(stock_code)
        adjust_type = self._normalize_adjust_type(settings["adjust_type"])

        try:
            frame = rqdatac.get_price(
                order_book_id,
                start_date=start_date,
                end_date=end_date,
                frequency="1d",
                fields=["open", "high", "low", "close", "volume", "total_turnover", "prev_close"],
                adjust_type=adjust_type,
                expect_df=True,
            )
        except Exception as exc:
            raise DataFetchError(f"RQData get_price 失败: {exc}") from exc

        if frame is None or frame.empty:
            raise DataFetchError(f"RQData 未返回 {stock_code} 日线数据")
        return frame

    def _normalize_data(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        normalized = self._normalize_price_frame(df)
        if normalized.empty:
            raise DataFetchError(f"RQData 未返回可用的标准化数据: {stock_code}")
        return normalized

    def get_intraday_data(
        self,
        stock_code: str,
        *,
        period: str = "1m",
        count: Optional[int] = None,
    ) -> pd.DataFrame:
        rqdatac = self._require_rqdatac()
        settings = self._get_runtime_settings()
        normalized_period = (period or "1m").strip().lower()
        if normalized_period not in _SUPPORTED_INTRADAY_PERIODS:
            raise DataFetchError(
                f"RQData 仅支持以下分钟周期: {', '.join(sorted(_SUPPORTED_INTRADAY_PERIODS))}"
            )

        order_book_id = self._to_order_book_id(stock_code)
        adjust_type = self._normalize_adjust_type(settings["adjust_type"])
        start_date = self._estimate_start_date_for_count(normalized_period, count)
        end_date = datetime.now().strftime("%Y-%m-%d")

        try:
            frame = rqdatac.get_price(
                order_book_id,
                start_date=start_date,
                end_date=end_date,
                frequency=normalized_period,
                fields=["open", "high", "low", "close", "volume", "total_turnover", "prev_close"],
                adjust_type=adjust_type,
                expect_df=True,
            )
        except Exception as exc:
            raise DataFetchError(f"RQData 获取 {stock_code} 分钟线失败({normalized_period}): {exc}") from exc

        normalized = self._normalize_price_frame(frame)
        if normalized.empty:
            raise DataFetchError(f"RQData 未返回 {stock_code} 分钟线数据({normalized_period})")

        if count is not None:
            normalized = normalized.tail(max(1, int(count))).reset_index(drop=True)
        return self._calculate_indicators(self._clean_data(normalized))

    def get_realtime_quote(self, stock_code: str) -> Optional[UnifiedRealtimeQuote]:
        rqdatac = self._require_rqdatac()
        order_book_id = self._to_order_book_id(stock_code)

        try:
            snapshot = rqdatac.current_snapshot(order_book_id)
        except Exception as exc:
            raise DataFetchError(f"RQData current_snapshot 失败: {exc}") from exc

        if snapshot is None:
            return None

        last_price = safe_float(getattr(snapshot, "last", None))
        prev_close = safe_float(getattr(snapshot, "prev_close", None))
        high = safe_float(getattr(snapshot, "high", None))
        low = safe_float(getattr(snapshot, "low", None))
        open_price = safe_float(getattr(snapshot, "open", None))
        total_turnover = safe_float(getattr(snapshot, "total_turnover", None))
        volume = safe_float(getattr(snapshot, "volume", None))

        change_amount = None
        change_pct = None
        if last_price is not None and prev_close not in (None, 0):
            change_amount = last_price - prev_close
            change_pct = change_amount / prev_close * 100.0

        amplitude = None
        if high is not None and low is not None and prev_close not in (None, 0):
            amplitude = (high - low) / prev_close * 100.0

        if last_price is None or last_price <= 0:
            return None

        return UnifiedRealtimeQuote(
            code=normalize_stock_code(stock_code),
            name=self._resolve_symbol_name(order_book_id),
            source=RealtimeSource.RQDATA,
            price=last_price,
            change_pct=change_pct,
            change_amount=change_amount,
            volume=int(volume) if volume is not None else None,
            amount=total_turnover,
            amplitude=amplitude,
            open_price=open_price,
            high=high,
            low=low,
            pre_close=prev_close,
        )