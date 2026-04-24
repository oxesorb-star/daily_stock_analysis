# -*- coding: utf-8 -*-
"""Tests for 60m/15m/5m intraday confirmation service."""

import os
import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.analyzer import AnalysisResult
from src.services.intraday_timeframe_confirmation import (
    IntradayTimeframeConfirmationService,
)


class _DummyFetcherManager:
    def __init__(self, responses, batch_responses=None):
        self.responses = dict(responses)
        self.batch_responses = dict(batch_responses or {})
        self.calls = []
        self.batch_calls = []

    def get_intraday_data(self, stock_code, *, period="1m", count=None):
        self.calls.append((stock_code, period, count))
        response = self.responses[period]
        if isinstance(response, Exception):
            raise response
        return response

    def get_intraday_data_batch(self, stock_codes, *, period="1m", count=None):
        self.batch_calls.append((tuple(stock_codes), period, count))
        response = self.batch_responses.get(period, {})
        if isinstance(response, Exception):
            raise response
        return response


def _make_frame(rows, *, freq, default_volume=1000.0, start=None):
    start = pd.Timestamp(start or "2026-04-15 09:30:00")
    freq_text = str(freq)
    if not any(char.isdigit() for char in freq_text):
        freq_text = f"1{freq_text}"
    step = pd.Timedelta(freq_text)
    data = []
    for index, item in enumerate(rows):
        if isinstance(item, dict):
            close = float(item["close"])
            open_price = float(item.get("open", close - 0.03))
            high = float(item.get("high", max(open_price, close) + 0.05))
            low = float(item.get("low", min(open_price, close) - 0.05))
            volume = float(item.get("volume", default_volume))
        else:
            close = float(item)
            open_price = close - 0.03
            high = close + 0.05
            low = close - 0.05
            volume = float(default_volume)
        data.append(
            {
                "date": start + step * index,
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
                "amount": close * volume,
            }
        )
    return pd.DataFrame(data)


class IntradayTimeframeConfirmationServiceTestCase(unittest.TestCase):
    def _make_result(self):
        return AnalysisResult(
            code="600519",
            name="贵州茅台",
            sentiment_score=78,
            trend_prediction="看多",
            operation_advice="买入",
            decision_type="buy",
            analysis_summary="等待分钟线确认。",
            current_price=1450.0,
            change_pct=1.5,
            report_language="zh",
        )

    def test_confirm_marks_signal_confirmed_when_60_15_5_align(self):
        fetcher_manager = _DummyFetcherManager(
            {
                "60m": (
                    _make_frame([10.0, 10.1, 10.2, 10.3, 10.35, 10.45, 10.55, 10.7], freq="h"),
                    "TickFlowFetcher",
                ),
                "15m": (
                    _make_frame(
                        [
                            10.00,
                            10.03,
                            10.05,
                            10.08,
                            10.10,
                            10.12,
                            10.15,
                            10.18,
                            10.22,
                            10.25,
                            {"open": 10.26, "high": 10.30, "low": 10.24, "close": 10.27, "volume": 900},
                            {"open": 10.28, "high": 10.52, "low": 10.27, "close": 10.50, "volume": 2200},
                        ],
                        freq="15min",
                    ),
                    "TickFlowFetcher",
                ),
                "5m": (
                    _make_frame(
                        [
                            10.18,
                            10.20,
                            10.23,
                            10.25,
                            10.28,
                            10.31,
                            10.35,
                            10.38,
                            10.40,
                            10.43,
                            10.46,
                            10.48,
                            10.49,
                            {"open": 10.49, "high": 10.53, "low": 10.47, "close": 10.51, "volume": 1300},
                            {"open": 10.50, "high": 10.56, "low": 10.49, "close": 10.54, "volume": 1400},
                        ],
                        freq="5min",
                    ),
                    "TickFlowFetcher",
                ),
            }
        )
        service = IntradayTimeframeConfirmationService(fetcher_manager=fetcher_manager)

        with patch(
            "src.services.intraday_timeframe_confirmation.get_config",
            return_value=SimpleNamespace(trading_watch_confirm_enabled=True),
        ):
            confirmation = service.confirm(
                self._make_result(),
                action="buy",
                current_time=datetime(2026, 4, 15, 10, 25, 0),
            )

        self.assertEqual(confirmation.get("status"), "confirmed")
        self.assertEqual(confirmation.get("watch_status"), "confirmed")
        self.assertEqual(confirmation.get("gate_status"), "open")
        self.assertIn("可按计划分批试仓", confirmation.get("position_advice_no_position") or "")
        self.assertTrue(confirmation.get("periods", {}).get("60m", {}).get("ok"))
        self.assertTrue(confirmation.get("periods", {}).get("15m", {}).get("ok"))
        self.assertTrue(confirmation.get("periods", {}).get("5m", {}).get("ok"))

    def test_prefetch_periods_warms_cache_and_reuses_batch_frames(self):
        frame_60m = _make_frame([10.0, 10.1, 10.2, 10.3, 10.35, 10.45, 10.55, 10.7], freq="h")
        frame_15m = _make_frame(
            [
                10.00,
                10.03,
                10.05,
                10.08,
                10.10,
                10.12,
                10.15,
                10.18,
                10.22,
                10.25,
                {"open": 10.26, "high": 10.30, "low": 10.24, "close": 10.27, "volume": 900},
                {"open": 10.28, "high": 10.52, "low": 10.27, "close": 10.50, "volume": 2200},
            ],
            freq="15min",
        )
        frame_5m = _make_frame(
            [
                10.18,
                10.20,
                10.23,
                10.25,
                10.28,
                10.31,
                10.35,
                10.38,
                10.40,
                10.43,
                10.46,
                10.48,
                10.49,
                {"open": 10.49, "high": 10.53, "low": 10.47, "close": 10.51, "volume": 1300},
                {"open": 10.50, "high": 10.56, "low": 10.49, "close": 10.54, "volume": 1400},
            ],
            freq="5min",
        )
        fetcher_manager = _DummyFetcherManager(
            responses={},
            batch_responses={
                "60m": {"600519": (frame_60m, "TickFlowFetcher")},
                "15m": {"600519": (frame_15m, "TickFlowFetcher")},
                "5m": {"600519": (frame_5m, "TickFlowFetcher")},
            },
        )
        service = IntradayTimeframeConfirmationService(fetcher_manager=fetcher_manager)
        service.prefetch_periods(["600519"])

        with patch(
            "src.services.intraday_timeframe_confirmation.get_config",
            return_value=SimpleNamespace(trading_watch_confirm_enabled=True),
        ):
            confirmation = service.confirm(
                self._make_result(),
                action="buy",
                current_time=datetime(2026, 4, 15, 10, 25, 0),
            )

        self.assertEqual(confirmation.get("status"), "confirmed")
        self.assertEqual(fetcher_manager.calls, [])
        self.assertEqual(
            fetcher_manager.batch_calls,
            [
                (("600519",), "60m", 24),
                (("600519",), "15m", 32),
                (("600519",), "5m", 48),
            ],
        )

    def test_prefetch_periods_reuses_shared_cache_and_only_refreshes_tail_batch(self):
        manager = _DummyFetcherManager(
            responses={},
            batch_responses={
                "60m": {
                    "600519": (_make_frame(list(range(100, 124)), freq="60min"), "TickFlowFetcher"),
                },
                "15m": {
                    "600519": (_make_frame(list(range(200, 232)), freq="15min"), "TickFlowFetcher"),
                },
                "5m": {
                    "600519": (_make_frame(list(range(300, 348)), freq="5min"), "TickFlowFetcher"),
                },
            },
        )

        first_service = IntradayTimeframeConfirmationService(fetcher_manager=manager)
        with patch.object(first_service, "_current_cache_session_key", return_value="2026-04-24"):
            first_service.prefetch_periods(["600519"])

        manager.batch_responses = {
            "60m": {
                "600519": (
                    _make_frame([500, 501, 502], freq="60min", start="2026-04-16 09:30:00"),
                    "TickFlowFetcher",
                ),
            },
            "15m": {
                "600519": (
                    _make_frame([600, 601, 602], freq="15min", start="2026-04-16 09:30:00"),
                    "TickFlowFetcher",
                ),
            },
            "5m": {
                "600519": (
                    _make_frame([700, 701, 702], freq="5min", start="2026-04-15 13:30:00"),
                    "TickFlowFetcher",
                ),
            },
        }

        second_service = IntradayTimeframeConfirmationService(fetcher_manager=manager)
        with patch.object(second_service, "_current_cache_session_key", return_value="2026-04-24"):
            second_service.prefetch_periods(["600519"])

        self.assertEqual(
            manager.batch_calls,
            [
                (("600519",), "60m", 24),
                (("600519",), "15m", 32),
                (("600519",), "5m", 48),
                (("600519",), "60m", 3),
                (("600519",), "15m", 3),
                (("600519",), "5m", 3),
            ],
        )

        cache_60m = second_service._period_cache[("600519", "60m")]["data"]
        cache_15m = second_service._period_cache[("600519", "15m")]["data"]
        cache_5m = second_service._period_cache[("600519", "5m")]["data"]
        self.assertEqual(len(cache_60m), 24)
        self.assertEqual(len(cache_15m), 32)
        self.assertEqual(len(cache_5m), 48)
        self.assertEqual(float(cache_60m["close"].iloc[-1]), 502.0)
        self.assertEqual(float(cache_15m["close"].iloc[-1]), 602.0)
        self.assertEqual(float(cache_5m["close"].iloc[-1]), 702.0)

    def test_prefetch_periods_resets_shared_cache_when_session_changes(self):
        manager = _DummyFetcherManager(
            responses={},
            batch_responses={
                "60m": {
                    "600519": (_make_frame(list(range(100, 124)), freq="60min"), "TickFlowFetcher"),
                },
                "15m": {
                    "600519": (_make_frame(list(range(200, 232)), freq="15min"), "TickFlowFetcher"),
                },
                "5m": {
                    "600519": (_make_frame(list(range(300, 348)), freq="5min"), "TickFlowFetcher"),
                },
            },
        )

        first_service = IntradayTimeframeConfirmationService(fetcher_manager=manager)
        with patch.object(first_service, "_current_cache_session_key", return_value="2026-04-24"):
            first_service.prefetch_periods(["600519"])

        manager.batch_responses = {
            "60m": {
                "600519": (_make_frame(list(range(400, 424)), freq="60min"), "TickFlowFetcher"),
            },
            "15m": {
                "600519": (_make_frame(list(range(500, 532)), freq="15min"), "TickFlowFetcher"),
            },
            "5m": {
                "600519": (_make_frame(list(range(600, 648)), freq="5min"), "TickFlowFetcher"),
            },
        }

        second_service = IntradayTimeframeConfirmationService(fetcher_manager=manager)
        with patch.object(second_service, "_current_cache_session_key", return_value="2026-04-25"):
            second_service.prefetch_periods(["600519"])

        self.assertEqual(
            manager.batch_calls,
            [
                (("600519",), "60m", 24),
                (("600519",), "15m", 32),
                (("600519",), "5m", 48),
                (("600519",), "60m", 24),
                (("600519",), "15m", 32),
                (("600519",), "5m", 48),
            ],
        )
        cache_60m = second_service._period_cache[("600519", "60m")]["data"]
        self.assertEqual(float(cache_60m["close"].iloc[0]), 400.0)
        self.assertEqual(float(cache_60m["close"].iloc[-1]), 423.0)

    def test_confirm_degrades_to_ready_when_5m_fetch_is_unavailable(self):
        fetcher_manager = _DummyFetcherManager(
            {
                "60m": (
                    _make_frame([10.0, 10.1, 10.2, 10.3, 10.35, 10.45, 10.55, 10.7], freq="h"),
                    "TickFlowFetcher",
                ),
                "15m": (
                    _make_frame(
                        [10.00, 10.03, 10.05, 10.08, 10.10, 10.12, 10.15, 10.18, 10.22, 10.25, 10.27, {"open": 10.28, "high": 10.52, "low": 10.27, "close": 10.50, "volume": 2200}],
                        freq="15min",
                    ),
                    "TickFlowFetcher",
                ),
                "5m": RuntimeError("tickflow timeout"),
            }
        )
        service = IntradayTimeframeConfirmationService(fetcher_manager=fetcher_manager)

        with patch(
            "src.services.intraday_timeframe_confirmation.get_config",
            return_value=SimpleNamespace(trading_watch_confirm_enabled=True),
        ):
            confirmation = service.confirm(self._make_result(), action="buy")

        self.assertEqual(confirmation.get("status"), "ready")
        self.assertEqual(confirmation.get("watch_status"), "ready")
        self.assertEqual(confirmation.get("gate_status"), "caution")
        self.assertFalse(confirmation.get("periods", {}).get("5m", {}).get("ok"))

    def test_confirm_accepts_neutral_5m_timing_for_frozen_parity(self):
        fetcher_manager = _DummyFetcherManager(
            {
                "60m": (
                    _make_frame([10.0, 10.1, 10.2, 10.3, 10.35, 10.45, 10.55, 10.7], freq="h"),
                    "TickFlowFetcher",
                ),
                "15m": (
                    _make_frame(
                        [
                            10.00,
                            10.03,
                            10.05,
                            10.08,
                            10.10,
                            10.12,
                            10.15,
                            10.18,
                            10.22,
                            10.25,
                            {"open": 10.26, "high": 10.30, "low": 10.24, "close": 10.27, "volume": 900},
                            {"open": 10.28, "high": 10.52, "low": 10.27, "close": 10.50, "volume": 2200},
                        ],
                        freq="15min",
                    ),
                    "TickFlowFetcher",
                ),
                "5m": (
                    _make_frame(
                        [
                            10.18,
                            10.20,
                            10.23,
                            10.25,
                            10.28,
                            10.31,
                            10.35,
                            10.38,
                            10.40,
                            10.43,
                            10.46,
                            10.48,
                            {"open": 10.48, "high": 10.50, "low": 10.47, "close": 10.49, "volume": 400},
                        ],
                        freq="5min",
                        default_volume=2000.0,
                    ),
                    "TickFlowFetcher",
                ),
            }
        )
        service = IntradayTimeframeConfirmationService(fetcher_manager=fetcher_manager)

        with patch(
            "src.services.intraday_timeframe_confirmation.get_config",
            return_value=SimpleNamespace(trading_watch_confirm_enabled=True),
        ):
            confirmation = service.confirm(
                self._make_result(),
                action="buy",
                current_time=datetime(2026, 4, 15, 10, 25, 0),
            )

        self.assertEqual(confirmation.get("status"), "confirmed")
        self.assertEqual(confirmation.get("watch_status"), "confirmed")
        self.assertEqual(confirmation.get("gate_status"), "open")
        self.assertIn("节奏可接受", confirmation.get("summary") or "")

    def test_confirm_keeps_pending_when_15m_shows_bull_trap(self):
        fetcher_manager = _DummyFetcherManager(
            {
                "60m": (
                    _make_frame([10.0, 10.1, 10.2, 10.3, 10.35, 10.45, 10.55, 10.7], freq="h"),
                    "TickFlowFetcher",
                ),
                "15m": (
                    _make_frame(
                        [
                            10.00,
                            10.03,
                            10.05,
                            10.08,
                            10.10,
                            10.12,
                            10.15,
                            10.18,
                            10.22,
                            10.25,
                            {"open": 10.26, "high": 10.30, "low": 10.24, "close": 10.27, "volume": 900},
                            {"open": 10.28, "high": 10.55, "low": 10.26, "close": 10.29, "volume": 800},
                        ],
                        freq="15min",
                    ),
                    "TickFlowFetcher",
                ),
                "5m": (
                    _make_frame([10.18, 10.20, 10.23, 10.25, 10.28, 10.31, 10.35, 10.38, 10.40, 10.43, 10.46, 10.48], freq="5min"),
                    "TickFlowFetcher",
                ),
            }
        )
        service = IntradayTimeframeConfirmationService(fetcher_manager=fetcher_manager)

        with patch(
            "src.services.intraday_timeframe_confirmation.get_config",
            return_value=SimpleNamespace(trading_watch_confirm_enabled=True),
        ):
            confirmation = service.confirm(self._make_result(), action="buy")

        self.assertEqual(confirmation.get("status"), "pending")
        self.assertEqual(confirmation.get("watch_status"), "pending")
        self.assertTrue(confirmation.get("lock_pending"))
        self.assertEqual(confirmation.get("trap_risk"), "bull_trap")
        self.assertGreaterEqual(int(confirmation.get("recommended_observe_minutes") or 0), 30)

    def test_confirm_keeps_pending_during_opening_noise_window(self):
        fetcher_manager = _DummyFetcherManager(
            {
                "60m": (
                    _make_frame([10.0, 10.1, 10.2, 10.3, 10.35, 10.45, 10.55, 10.7], freq="h"),
                    "TickFlowFetcher",
                ),
                "15m": (
                    _make_frame(
                        [10.00, 10.03, 10.05, 10.08, 10.10, 10.12, 10.15, 10.18, 10.22, 10.25, 10.27, {"open": 10.28, "high": 10.52, "low": 10.27, "close": 10.50, "volume": 2200}],
                        freq="15min",
                    ),
                    "TickFlowFetcher",
                ),
                "5m": (
                    _make_frame([10.18, 10.20, 10.23, 10.25, 10.28, 10.31, 10.35, 10.38, 10.40, 10.43, 10.46, 10.48, 10.50, 10.52], freq="5min"),
                    "TickFlowFetcher",
                ),
            }
        )
        service = IntradayTimeframeConfirmationService(fetcher_manager=fetcher_manager)

        with patch(
            "src.services.intraday_timeframe_confirmation.get_config",
            return_value=SimpleNamespace(trading_watch_confirm_enabled=True),
        ):
            confirmation = service.confirm(
                self._make_result(),
                action="buy",
                current_time=datetime(2026, 4, 15, 9, 35, 0),
            )

        self.assertEqual(confirmation.get("status"), "pending")
        self.assertEqual(confirmation.get("watch_status"), "pending")
        self.assertTrue(confirmation.get("lock_pending"))
        self.assertIn("开盘", confirmation.get("position_advice_no_position") or "")