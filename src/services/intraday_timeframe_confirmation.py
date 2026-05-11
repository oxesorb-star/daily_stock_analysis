# -*- coding: utf-8 -*-
"""Deterministic 60m/15m/5m confirmation for schedule-mode intraday watch signals."""

from __future__ import annotations

import logging
from datetime import datetime, time
from threading import RLock
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from data_provider import DataFetcherManager
from data_provider.base import normalize_stock_code
from src.analyzer import AnalysisResult
from src.config import get_config
from src.core.trading_calendar import get_market_for_stock

logger = logging.getLogger(__name__)

_PERIOD_COUNTS = {
    "60m": 24,
    "15m": 32,
    "5m": 48,
}

_PERIOD_REFRESH_COUNTS = {
    "60m": 3,
    "15m": 3,
    "5m": 3,
}

_MIN_ROWS = {
    "60m": 8,
    "15m": 12,
    "5m": 12,
}


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _pct_change(current: Optional[float], base: Optional[float]) -> float:
    if current is None or base in (None, 0):
        return 0.0
    return (float(current) - float(base)) / float(base) * 100.0


def _shadow_ratio(row: pd.Series) -> float:
    high = _safe_float(row.get("high"))
    low = _safe_float(row.get("low"))
    close = _safe_float(row.get("close"))
    open_price = _safe_float(row.get("open"))
    if None in {high, low, close, open_price}:
        return 0.0
    span = float(high) - float(low)
    if span <= 0:
        return 0.0
    return max(0.0, float(high) - max(float(close), float(open_price))) / span


def _normalize_frame(df: pd.DataFrame, *, period: str) -> pd.DataFrame:
    work_df = df.copy() if df is not None else pd.DataFrame()
    if work_df.empty:
        return work_df
    work_df = work_df.sort_values("date").reset_index(drop=True)
    numeric_columns = ["open", "high", "low", "close", "volume"]
    for column in numeric_columns:
        if column in work_df.columns:
            work_df[column] = pd.to_numeric(work_df[column], errors="coerce")
    work_df = work_df.dropna(subset=["close", "high", "low", "volume"])
    minimum_rows = _MIN_ROWS.get(period, 8)
    if len(work_df) < minimum_rows:
        return pd.DataFrame()
    return work_df.reset_index(drop=True)


def _market_session_risk(
    *,
    stock_code: str,
    current_time: Optional[datetime],
    change_pct: Optional[float],
) -> Optional[str]:
    if current_time is None:
        return None

    market = get_market_for_stock(stock_code)
    if market != "cn":
        return None

    current_clock = current_time.time()
    if time(9, 30) <= current_clock < time(9, 45):
        return "open_noise"
    if time(11, 25) <= current_clock <= time(13, 5):
        return "midday_break"
    if current_clock >= time(14, 30):
        return "tail_risk"
    if change_pct is not None and float(change_pct) >= 9.3:
        return "limit_chase_risk"
    return None


class IntradayTimeframeConfirmationService:
    """Evaluate 60m/15m/5m minute bars for intraday watch-confirm decisions."""

    def __init__(self, fetcher_manager: Optional[DataFetcherManager] = None) -> None:
        self.fetcher_manager = fetcher_manager or DataFetcherManager()
        self._period_cache = self._ensure_shared_period_cache()
        self._period_cache_lock = self._ensure_shared_period_cache_lock()

    def _ensure_shared_period_cache(self) -> Dict[Tuple[str, str], Dict[str, Any]]:
        shared_cache = getattr(
            self.fetcher_manager,
            "_intraday_confirmation_period_cache",
            None,
        )
        if not isinstance(shared_cache, dict):
            shared_cache = {}
            setattr(
                self.fetcher_manager,
                "_intraday_confirmation_period_cache",
                shared_cache,
            )
        return shared_cache

    def _ensure_shared_period_cache_lock(self) -> RLock:
        shared_lock = getattr(
            self.fetcher_manager,
            "_intraday_confirmation_period_cache_lock",
            None,
        )
        if shared_lock is None:
            shared_lock = RLock()
            setattr(
                self.fetcher_manager,
                "_intraday_confirmation_period_cache_lock",
                shared_lock,
            )
        return shared_lock

    def _current_cache_session_key(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _reset_cache_if_new_session(self) -> None:
        session_key = self._current_cache_session_key()
        current_session_key = getattr(
            self.fetcher_manager,
            "_intraday_confirmation_cache_session_key",
            None,
        )
        if current_session_key == session_key:
            return
        with self._period_cache_lock:
            current_session_key = getattr(
                self.fetcher_manager,
                "_intraday_confirmation_cache_session_key",
                None,
            )
            if current_session_key == session_key:
                return
            self._period_cache.clear()
            setattr(
                self.fetcher_manager,
                "_intraday_confirmation_cache_session_key",
                session_key,
            )

    def _get_cached_period_payload(
        self,
        stock_code: str,
        period: str,
    ) -> Optional[Dict[str, Any]]:
        with self._period_cache_lock:
            return self._period_cache.get((stock_code, period))

    def _set_cached_period_payload(
        self,
        stock_code: str,
        period: str,
        payload: Dict[str, Any],
    ) -> None:
        with self._period_cache_lock:
            self._period_cache[(stock_code, period)] = payload

    def _merge_period_payload(
        self,
        *,
        period: str,
        existing_payload: Optional[Dict[str, Any]],
        incoming_df: pd.DataFrame,
        source: Optional[str],
        max_rows: int,
    ) -> Dict[str, Any]:
        frames: List[pd.DataFrame] = []
        existing_source = None
        if isinstance(existing_payload, dict):
            existing_source = existing_payload.get("source")
            existing_df = existing_payload.get("data")
            if isinstance(existing_df, pd.DataFrame) and not existing_df.empty:
                frames.append(existing_df)
        if incoming_df is not None and not incoming_df.empty:
            frames.append(incoming_df)

        if not frames:
            return self._build_period_payload(
                period=period,
                df=pd.DataFrame(),
                source=source or existing_source,
            )

        merged_df = pd.concat(frames, ignore_index=True)
        if "date" in merged_df.columns:
            merged_df = (
                merged_df.sort_values("date")
                .drop_duplicates(subset=["date"], keep="last")
                .reset_index(drop=True)
            )
        if max_rows > 0 and len(merged_df) > max_rows:
            merged_df = merged_df.tail(max_rows).reset_index(drop=True)
        return self._build_period_payload(
            period=period,
            df=merged_df,
            source=source or existing_source,
        )

    def prefetch_periods(self, stock_codes: List[str]) -> None:
        batch_fetch = getattr(self.fetcher_manager, "get_intraday_data_batch", None)
        if not callable(batch_fetch):
            return

        self._reset_cache_if_new_session()

        normalized_codes = [
            normalize_stock_code(stock_code)
            for stock_code in (stock_codes or [])
            if str(stock_code or "").strip()
        ]
        normalized_codes = list(dict.fromkeys(code for code in normalized_codes if code))
        if not normalized_codes:
            return

        prefetched_entries = 0
        refreshed_entries = 0
        for period, count in _PERIOD_COUNTS.items():
            missing_codes = [
                stock_code for stock_code in normalized_codes
                if self._get_cached_period_payload(stock_code, period) is None
            ]
            warm_codes = [
                stock_code for stock_code in normalized_codes
                if stock_code not in missing_codes
            ]

            if missing_codes:
                try:
                    batch_results = batch_fetch(missing_codes, period=period, count=count)
                except Exception as exc:  # pragma: no cover - fail-open guard
                    logger.info("[IntradayConfirm] 批量获取 %s 分钟线失败: %s", period, exc)
                else:
                    for stock_code, payload in (batch_results or {}).items():
                        if not isinstance(payload, tuple) or len(payload) != 2:
                            continue
                        df, source = payload
                        normalized_code = normalize_stock_code(stock_code)
                        self._set_cached_period_payload(
                            normalized_code,
                            period,
                            self._build_period_payload(
                                period=period,
                                df=df,
                                source=source,
                            ),
                        )
                        prefetched_entries += 1

            refresh_count = _PERIOD_REFRESH_COUNTS.get(period, 0)
            if warm_codes and refresh_count > 0:
                try:
                    refresh_results = batch_fetch(
                        warm_codes,
                        period=period,
                        count=refresh_count,
                    )
                except Exception as exc:  # pragma: no cover - fail-open guard
                    logger.info("[IntradayConfirm] 批量刷新 %s 分钟线失败: %s", period, exc)
                else:
                    for stock_code, payload in (refresh_results or {}).items():
                        if not isinstance(payload, tuple) or len(payload) != 2:
                            continue
                        df, source = payload
                        normalized_code = normalize_stock_code(stock_code)
                        self._set_cached_period_payload(
                            normalized_code,
                            period,
                            self._merge_period_payload(
                                period=period,
                                existing_payload=self._get_cached_period_payload(normalized_code, period),
                                incoming_df=df,
                                source=source,
                                max_rows=count,
                            ),
                        )
                        refreshed_entries += 1

        if prefetched_entries > 0 or refreshed_entries > 0:
            logger.info(
                "[IntradayConfirm] 批量预取分钟线完成: codes=%s cold=%s refresh=%s",
                len(normalized_codes),
                prefetched_entries,
                refreshed_entries,
            )

    def confirm(
        self,
        result: AnalysisResult,
        *,
        action: Optional[str] = None,
        current_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        config = get_config()
        if not getattr(config, "trading_watch_confirm_enabled", False):
            return {"status": "skipped", "skip_reason": "watch_confirm_disabled"}

        action_key = str(action or getattr(result, "decision_type", "") or "").strip().lower()
        if action_key not in {"buy", "add"}:
            return {"status": "skipped", "skip_reason": "non_entry_action"}

        period_payload = self._fetch_periods(result.code)
        if not period_payload.get("60m", {}).get("ok") or not period_payload.get("15m", {}).get("ok"):
            return {
                "status": "unavailable",
                "watch_status": None,
                "summary": self._localize(
                    result,
                    zh="分钟线确认不可用，沿用现有观察窗与日线判断。",
                    en="Intraday confirmation is unavailable; keep the existing observation window.",
                ),
                "periods": self._serialize_periods(period_payload),
            }

        structure_60m = self._analyze_60m(period_payload["60m"]["data"])
        quality_15m = self._analyze_15m(period_payload["15m"]["data"])
        timing_5m = self._analyze_5m(
            period_payload.get("5m", {}).get("data"),
            breakout_level=quality_15m.get("breakout_level"),
            stock_code=result.code,
            current_time=current_time,
            change_pct=_safe_float(getattr(result, "change_pct", None)),
        )
        confirmation = self._build_confirmation(
            result=result,
            period_payload=period_payload,
            structure_60m=structure_60m,
            quality_15m=quality_15m,
            timing_5m=timing_5m,
        )
        # Phase 3 Wave 5: expose raw quality/timing dicts so that the live
        # rule-only path can feed them back into IntradayRuleProxyGate for a
        # post-confirmation proxy_hard@55 veto. Additive only; existing
        # consumers ignore unknown keys.
        if isinstance(confirmation, dict):
            confirmation.setdefault("quality_15m", dict(quality_15m))
            confirmation.setdefault("timing_5m", dict(timing_5m))
        return confirmation

    def _fetch_periods(self, stock_code: str) -> Dict[str, Dict[str, Any]]:
        self._reset_cache_if_new_session()
        payload: Dict[str, Dict[str, Any]] = {}
        normalized_code = normalize_stock_code(stock_code)
        for period, count in _PERIOD_COUNTS.items():
            cached_payload = self._get_cached_period_payload(normalized_code, period)
            if cached_payload is not None:
                payload[period] = cached_payload
                continue
            try:
                df, source = self.fetcher_manager.get_intraday_data(stock_code, period=period, count=count)
                period_payload = self._build_period_payload(period=period, df=df, source=source)
                self._set_cached_period_payload(normalized_code, period, period_payload)
                payload[period] = period_payload
            except Exception as exc:  # pragma: no cover - defensive fallback
                logger.info("[IntradayConfirm] %s 获取 %s 分钟线失败: %s", stock_code, period, exc)
                payload[period] = {
                    "ok": False,
                    "data": pd.DataFrame(),
                    "rows": 0,
                    "source": None,
                    "error": str(exc),
                }
        return payload

    @staticmethod
    def _build_period_payload(
        *,
        period: str,
        df: pd.DataFrame,
        source: Optional[str],
    ) -> Dict[str, Any]:
        normalized = _normalize_frame(df, period=period)
        return {
            "ok": not normalized.empty,
            "data": normalized,
            "rows": int(len(normalized)),
            "source": source,
            "error": None if not normalized.empty else f"insufficient_rows<{_MIN_ROWS.get(period, 0)}>",
        }

    def _analyze_60m(self, df: pd.DataFrame) -> Dict[str, Any]:
        closes = df["close"].astype(float)
        highs = df["high"].astype(float)
        latest_close = float(closes.iloc[-1])
        fast_ma = float(closes.rolling(4).mean().iloc[-1])
        slow_ma = float(closes.rolling(8).mean().iloc[-1])
        recent_high = float(highs.tail(8).max())
        slope_pct = _pct_change(latest_close, float(closes.iloc[-8]))
        near_resistance = recent_high > latest_close and _pct_change(recent_high, latest_close) <= 0.8

        if latest_close >= fast_ma >= slow_ma and slope_pct >= -0.5:
            structure = "bullish"
        elif latest_close < slow_ma and fast_ma < slow_ma:
            structure = "bearish"
        else:
            structure = "neutral"

        return {
            "structure": structure,
            "structure_ok": structure == "bullish",
            "fast_ma": fast_ma,
            "slow_ma": slow_ma,
            "slope_pct": round(slope_pct, 2),
            "near_resistance": near_resistance,
        }

    def _analyze_15m(self, df: pd.DataFrame) -> Dict[str, Any]:
        closes = df["close"].astype(float)
        highs = df["high"].astype(float)
        lows = df["low"].astype(float)
        volumes = df["volume"].astype(float)

        latest = df.iloc[-1]
        fast_ma = float(closes.rolling(3).mean().iloc[-1])
        slow_ma = float(closes.rolling(6).mean().iloc[-1])
        latest_close = float(closes.iloc[-1])
        latest_high = float(highs.iloc[-1])
        latest_low = float(lows.iloc[-1])

        prev_window = df.iloc[-9:-1] if len(df) >= 9 else df.iloc[:-1]
        breakout_level = float(prev_window["high"].max()) if not prev_window.empty else None
        support_level = float(prev_window["low"].min()) if not prev_window.empty else None
        avg_volume = float(prev_window["volume"].astype(float).tail(8).mean()) if not prev_window.empty else 0.0
        latest_volume = float(volumes.iloc[-1])
        volume_ratio = latest_volume / avg_volume if avg_volume > 0 else 0.0
        upper_shadow_ratio = _shadow_ratio(latest)

        breakout_confirmed = bool(
            breakout_level is not None
            and latest_close > breakout_level * 1.001
            and volume_ratio >= 1.15
            and upper_shadow_ratio <= 0.35
        )
        bull_trap = bool(
            breakout_level is not None
            and latest_high > breakout_level * 1.002
            and (
                latest_close <= breakout_level * 1.0005
                or volume_ratio < 0.95
                or upper_shadow_ratio > 0.45
            )
        )
        pullback_ready = bool(
            fast_ma >= slow_ma
            and latest_close >= fast_ma * 0.998
            and latest_low <= fast_ma * 1.003
            and volume_ratio <= 1.1
            and latest_close >= slow_ma
        )
        bear_trap_recovery = bool(
            support_level is not None
            and latest_low < support_level * 0.997
            and latest_close > support_level
            and latest_close >= fast_ma * 0.995
        )

        if breakout_confirmed:
            quality = "confirmed_breakout"
        elif bull_trap:
            quality = "bull_trap"
        elif bear_trap_recovery:
            quality = "bear_trap_recovery"
        elif pullback_ready:
            quality = "pullback_ready"
        else:
            quality = "unconfirmed"

        return {
            "quality": quality,
            "fast_ma": fast_ma,
            "slow_ma": slow_ma,
            "breakout_level": breakout_level,
            "support_level": support_level,
            "volume_ratio": round(volume_ratio, 2),
            "upper_shadow_ratio": round(upper_shadow_ratio, 2),
        }

    def _analyze_5m(
        self,
        df: Optional[pd.DataFrame],
        *,
        breakout_level: Optional[float],
        stock_code: str,
        current_time: Optional[datetime],
        change_pct: Optional[float],
    ) -> Dict[str, Any]:
        session_risk = _market_session_risk(
            stock_code=stock_code,
            current_time=current_time,
            change_pct=change_pct,
        )
        if df is None or df.empty:
            return {
                "available": False,
                "timing": "unavailable",
                "session_risk": session_risk,
            }

        closes = df["close"].astype(float)
        volumes = df["volume"].astype(float)
        latest = df.iloc[-1]
        latest_close = float(closes.iloc[-1])
        latest_low = float(df["low"].astype(float).iloc[-1])
        fast_ma = float(closes.rolling(5).mean().iloc[-1])
        slow_ma = float(closes.rolling(10).mean().iloc[-1])
        reference_close = float(closes.iloc[-4]) if len(closes) >= 4 else float(closes.iloc[0])
        avg_volume = float(volumes.iloc[-13:-1].mean()) if len(volumes) >= 13 else float(volumes.mean())
        latest_volume = float(volumes.iloc[-1])
        volume_ratio = latest_volume / avg_volume if avg_volume > 0 else 0.0
        deviation_fast_pct = _pct_change(latest_close, fast_ma)
        recent_return_pct = _pct_change(latest_close, reference_close)
        upper_shadow_ratio = _shadow_ratio(latest)
        retest_breakout = bool(
            breakout_level is not None
            and latest_close >= breakout_level
            and latest_low <= breakout_level * 1.003
        )

        if session_risk:
            timing = session_risk
        elif (
            fast_ma >= slow_ma
            and latest_close >= slow_ma
            and deviation_fast_pct <= 1.2
            and upper_shadow_ratio <= 0.35
            and volume_ratio >= 0.9
            and (retest_breakout or recent_return_pct >= -0.6)
        ):
            timing = "favorable"
        elif deviation_fast_pct > 1.2 or recent_return_pct > 1.8 or upper_shadow_ratio > 0.45:
            timing = "chase_risk"
        elif latest_close >= slow_ma:
            timing = "neutral"
        else:
            timing = "wait_pullback"

        return {
            "available": True,
            "timing": timing,
            "session_risk": session_risk,
            "volume_ratio": round(volume_ratio, 2),
            "deviation_fast_pct": round(deviation_fast_pct, 2),
            "recent_return_pct": round(recent_return_pct, 2),
        }

    def _build_confirmation(
        self,
        *,
        result: AnalysisResult,
        period_payload: Dict[str, Dict[str, Any]],
        structure_60m: Dict[str, Any],
        quality_15m: Dict[str, Any],
        timing_5m: Dict[str, Any],
    ) -> Dict[str, Any]:
        structure_label = self._structure_label(result, structure_60m)
        quality_label = self._quality_label(result, quality_15m)
        timing_label = self._timing_label(result, timing_5m)
        summary_prefix = f"60m {structure_label}，15m {quality_label}"
        periods = self._serialize_periods(period_payload)

        if not structure_60m.get("structure_ok"):
            return {
                "status": "pending",
                "watch_status": "pending",
                "lock_pending": True,
                "gate_status": "caution",
                "gate_reason": self._localize(
                    result,
                    zh="60m 结构还没有完全顺起来，先观察不抢跑。",
                    en="The 60m structure is not aligned yet; keep observing before entry.",
                ),
                "watch_mode_recommendation": "observe",
                "recommended_observe_minutes": 30,
                "note": f"{summary_prefix}，先等 60m 结构更稳。",
                "summary": f"{summary_prefix}，暂不抢跑。",
                "trap_risk": "none",
                "checklist": [
                    self._localize(result, zh="60m 结构未完全顺势。", en="60m structure is not fully aligned."),
                    self._localize(result, zh="等待 15m/5m 再次同步转强。", en="Wait for 15m and 5m to turn together."),
                ],
                "position_advice_no_position": self._localize(
                    result,
                    zh="60m 结构未走稳，先观察，不急着进场。",
                    en="The 60m structure is not stable yet; stay patient before entering.",
                ),
                "periods": periods,
            }

        if quality_15m.get("quality") in {"bull_trap", "unconfirmed"}:
            return {
                "status": "pending",
                "watch_status": "pending",
                "lock_pending": True,
                "gate_status": "caution",
                "gate_reason": self._localize(
                    result,
                    zh="15m 真假突破还没确认，警惕诱多。",
                    en="The 15m breakout is not confirmed yet; watch for a bull trap.",
                ),
                "watch_mode_recommendation": "observe",
                "recommended_observe_minutes": 30,
                "note": f"{summary_prefix}，警惕 15m 诱多。",
                "summary": f"{summary_prefix}，先别追。",
                "trap_risk": "bull_trap" if quality_15m.get("quality") == "bull_trap" else "none",
                "checklist": [
                    self._localize(result, zh="15m 放量/回踩确认仍不足。", en="15m volume or retest confirmation is still missing."),
                    self._localize(result, zh="等待 15m 再次收稳后再看 5m。", en="Wait for a cleaner 15m close before checking 5m timing."),
                ],
                "position_advice_no_position": self._localize(
                    result,
                    zh="15m 有诱多风险，等回踩和量能二次确认后再试仓。",
                    en="There is 15m bull-trap risk; wait for a cleaner retest before entry.",
                ),
                "periods": periods,
            }

        if timing_5m.get("timing") in {"open_noise", "midday_break", "tail_risk", "limit_chase_risk"}:
            session_note = self._timing_note(result, timing_5m)
            observe_minutes = 15 if timing_5m.get("timing") == "open_noise" else 20
            return {
                "status": "pending",
                "watch_status": "pending",
                "lock_pending": True,
                "gate_status": "caution",
                "gate_reason": session_note,
                "watch_mode_recommendation": "observe",
                "recommended_observe_minutes": observe_minutes,
                "note": f"{summary_prefix}，但 {timing_label}。",
                "summary": f"{summary_prefix}，{timing_label}。",
                "trap_risk": "none",
                "checklist": [session_note],
                "position_advice_no_position": session_note,
                "periods": periods,
            }

        if not timing_5m.get("available"):
            return {
                "status": "ready",
                "watch_status": "ready",
                "lock_pending": False,
                "gate_status": "caution",
                "gate_reason": self._localize(
                    result,
                    zh="60m 和 15m 已基本确认，但 5m 时点还没拿到。",
                    en="60m and 15m are aligned, but 5m timing is unavailable.",
                ),
                "watch_mode_recommendation": "observe",
                "recommended_observe_minutes": 0,
                "note": f"{summary_prefix}，5m 时点缺失，先按观察执行。",
                "summary": f"{summary_prefix}，5m 缺失。",
                "trap_risk": "bear_trap" if quality_15m.get("quality") == "bear_trap_recovery" else "none",
                "checklist": [
                    self._localize(result, zh="60m 顺势。", en="60m structure is aligned."),
                    self._localize(result, zh="15m 已确认。", en="15m quality is confirmed."),
                    self._localize(result, zh="5m 时点暂缺，别追价。", en="5m timing is missing; do not chase the move."),
                ],
                "position_advice_no_position": self._localize(
                    result,
                    zh="15m 已确认，但 5m 时点缺失，等下一轮 5m 再决定是否试仓。",
                    en="15m is confirmed, but 5m timing is missing. Wait for the next 5m setup.",
                ),
                "periods": periods,
            }

        if timing_5m.get("timing") in {"favorable", "neutral"}:
            timing_key = str(timing_5m.get("timing") or "").strip().lower()
            quality_phrase = self._localize(
                result,
                zh="放量确认" if quality_15m.get("quality") == "confirmed_breakout" else "缩量回踩/修复确认",
                en="confirmed breakout" if quality_15m.get("quality") == "confirmed_breakout" else "confirmed pullback/reclaim",
            )
            timing_phrase = self._localize(
                result,
                zh="5m 节奏正常" if timing_key == "favorable" else "5m 节奏可接受",
                en="5m timing is favorable" if timing_key == "favorable" else "5m timing is acceptable",
            )
            timing_checklist = self._localize(
                result,
                zh="5m 未追高且节奏正常。" if timing_key == "favorable" else "5m 未失速，允许按冻结基线口径执行。",
                en="5m timing is favorable without chasing." if timing_key == "favorable" else "5m timing is acceptable and still tradable under the frozen baseline rules.",
            )
            return {
                "status": "confirmed",
                "watch_status": "confirmed",
                "lock_pending": False,
                "gate_status": "open",
                "gate_reason": self._localize(
                    result,
                    zh="60m/15m/5m 已完成顺势确认。",
                    en="60m, 15m, and 5m are aligned for execution.",
                ),
                "watch_mode_recommendation": "direct",
                "recommended_observe_minutes": 0,
                "note": f"60m {structure_label}，15m {quality_phrase}，{timing_phrase}。",
                "summary": f"60m {structure_label}，15m {quality_phrase}，{timing_phrase}。",
                "trap_risk": "bear_trap" if quality_15m.get("quality") == "bear_trap_recovery" else "none",
                "checklist": [
                    self._localize(result, zh="60m 顺势。", en="60m structure is aligned."),
                    self._localize(result, zh="15m 已确认。", en="15m quality is confirmed."),
                    timing_checklist,
                ],
                "position_advice_no_position": self._localize(
                    result,
                    zh="60m/15m/5m 已共振，可按计划分批试仓。",
                    en="60m, 15m, and 5m are aligned; you can start scaling in.",
                ),
                "periods": periods,
            }

        return {
            "status": "ready",
            "watch_status": "ready",
            "lock_pending": False,
            "gate_status": "caution",
            "gate_reason": self._localize(
                result,
                zh="60m 和 15m 已经站住，但 5m 入场节奏还不够舒服。",
                en="60m and 15m are aligned, but 5m timing is not ideal yet.",
            ),
            "watch_mode_recommendation": "observe",
            "recommended_observe_minutes": 0,
            "note": f"{summary_prefix}，{timing_label}。",
            "summary": f"{summary_prefix}，{timing_label}。",
            "trap_risk": "bear_trap" if quality_15m.get("quality") == "bear_trap_recovery" else "none",
            "checklist": [
                self._localize(result, zh="60m 顺势。", en="60m structure is aligned."),
                self._localize(result, zh="15m 已确认。", en="15m quality is confirmed."),
                self._localize(result, zh="等待 5m 回踩不破后再试仓。", en="Wait for a cleaner 5m retest before entry."),
            ],
            "position_advice_no_position": self._localize(
                result,
                zh="15m 已确认，等待 5m 回踩不破后再分批试仓。",
                en="15m is confirmed; wait for a cleaner 5m retest before scaling in.",
            ),
            "periods": periods,
        }

    @staticmethod
    def _serialize_periods(period_payload: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        return {
            period: {
                "ok": bool(payload.get("ok")),
                "rows": int(payload.get("rows") or 0),
                "source": payload.get("source"),
                "error": payload.get("error"),
            }
            for period, payload in period_payload.items()
        }

    @staticmethod
    def _localize(result: AnalysisResult, *, zh: str, en: str) -> str:
        language = str(getattr(result, "report_language", "zh") or "zh").strip().lower()
        return en if language == "en" else zh

    def _structure_label(self, result: AnalysisResult, structure_60m: Dict[str, Any]) -> str:
        structure = structure_60m.get("structure")
        if structure == "bullish":
            return self._localize(result, zh="顺势", en="aligned")
        if structure == "bearish":
            return self._localize(result, zh="偏弱", en="weak")
        return self._localize(result, zh="中性", en="mixed")

    def _quality_label(self, result: AnalysisResult, quality_15m: Dict[str, Any]) -> str:
        mapping = {
            "confirmed_breakout": self._localize(result, zh="放量突破确认", en="breakout confirmed"),
            "bull_trap": self._localize(result, zh="冲高回落/诱多", en="bull trap risk"),
            "bear_trap_recovery": self._localize(result, zh="下破修复/偏诱空洗盘", en="bear-trap recovery"),
            "pullback_ready": self._localize(result, zh="缩量回踩确认", en="pullback confirmed"),
            "unconfirmed": self._localize(result, zh="尚未确认", en="not confirmed"),
        }
        return mapping.get(str(quality_15m.get("quality") or "unconfirmed"), mapping["unconfirmed"])

    def _timing_label(self, result: AnalysisResult, timing_5m: Dict[str, Any]) -> str:
        mapping = {
            "favorable": self._localize(result, zh="5m 节奏正常", en="5m timing is favorable"),
            "chase_risk": self._localize(result, zh="5m 追高风险偏大", en="5m chase risk is elevated"),
            "neutral": self._localize(result, zh="5m 还可再等回踩", en="5m can wait for a cleaner retest"),
            "wait_pullback": self._localize(result, zh="5m 需要等回踩", en="5m needs a pullback first"),
            "open_noise": self._localize(result, zh="处于开盘噪音段", en="the market is still in the opening noise window"),
            "midday_break": self._localize(result, zh="处于午盘衔接时段", en="the market is in the lunch-session transition"),
            "tail_risk": self._localize(result, zh="处于尾盘失真段", en="the market is in the late-session distortion window"),
            "limit_chase_risk": self._localize(result, zh="接近涨停不宜追", en="the move is too close to limit-up to chase"),
            "unavailable": self._localize(result, zh="5m 时点缺失", en="5m timing is unavailable"),
        }
        return mapping.get(str(timing_5m.get("timing") or "unavailable"), mapping["unavailable"])

    def _timing_note(self, result: AnalysisResult, timing_5m: Dict[str, Any]) -> str:
        mapping = {
            "open_noise": self._localize(result, zh="开盘前 15 分钟噪音较大，先等盘面稳定。", en="The first 15 minutes are noisy; wait for the tape to settle."),
            "midday_break": self._localize(result, zh="午盘衔接时段容易失真，先等下午重新放量。", en="The lunch-session transition is noisy; wait for the afternoon session."),
            "tail_risk": self._localize(result, zh="14:30 以后尾盘失真偏大，今天不追，等下一轮确认。", en="Late-session distortion is elevated after 14:30; do not chase today."),
            "limit_chase_risk": self._localize(result, zh="价格接近涨停，性价比不佳，别硬追。", en="The move is too close to limit-up to chase."),
        }
        return mapping.get(str(timing_5m.get("timing") or ""), self._timing_label(result, timing_5m))