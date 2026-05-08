# -*- coding: utf-8 -*-
"""Tests for schedule-mode intraday watchlist and position monitors."""

import os
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.litellm_stub import ensure_litellm_stub

ensure_litellm_stub()

from src.services.intraday_monitor_service import (
    _is_final_buy_watch_state,
    prepare_intraday_watch_scan_startup_data,
    run_intraday_position_monitor_once,
    run_intraday_watch_scan_once,
)


class _DummyNotifier:
    def __init__(self, allow_send: bool = True, persistent_store=None):
        self.allow_send = allow_send
        self.sent = []
        self.cooldown_checks = []
        self.cooldown_marks = []
        self._persistent_store = persistent_store if persistent_store is not None else {}

    @staticmethod
    def _to_datetime(value):
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        text = str(value).strip()
        if not text:
            return None
        return datetime.fromisoformat(text)

    @staticmethod
    def _serialize_datetime(value):
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.isoformat()
        return str(value)

    def is_available(self):
        return True

    def should_send_with_cooldown(self, cooldown_key, cooldown_minutes=None, current_time=None):
        self.cooldown_checks.append(cooldown_key)
        if not self.allow_send:
            return False
        state = self.get_persistent_intraday_state(state_key=cooldown_key, cooldown_key=cooldown_key)
        last_sent_at = self._to_datetime((state or {}).get("last_sent_at"))
        if last_sent_at is None:
            return True
        now = current_time or datetime.now()
        effective_minutes = 30 if cooldown_minutes is None else max(0, int(cooldown_minutes))
        return (now - last_sent_at).total_seconds() >= effective_minutes * 60

    def mark_sent_with_cooldown(self, cooldown_key, current_time=None):
        self.cooldown_marks.append(cooldown_key)
        sent_at = current_time or datetime.now()
        self.upsert_persistent_intraday_state(
            state_key=cooldown_key,
            event_type="cooldown",
            cooldown_key=cooldown_key,
            action_or_trigger="cooldown",
            last_seen_at=sent_at,
            last_sent_at=sent_at,
        )

    def get_persistent_intraday_state(self, *, state_key=None, cooldown_key=None):
        if state_key and state_key in self._persistent_store:
            return dict(self._persistent_store[state_key])
        if cooldown_key:
            matches = [
                dict(item)
                for item in self._persistent_store.values()
                if item.get("cooldown_key") == cooldown_key
            ]
            if matches:
                matches.sort(
                    key=lambda item: (
                        item.get("last_sent_at") or "",
                        item.get("last_seen_at") or "",
                    ),
                    reverse=True,
                )
                return matches[0]
        return None

    def upsert_persistent_intraday_state(self, **kwargs):
        state_key = str(kwargs["state_key"])
        row = dict(self._persistent_store.get(state_key) or {"state_key": state_key})
        row["event_type"] = kwargs.get("event_type", row.get("event_type", "intraday"))
        for key in (
            "cooldown_key",
            "stock_code",
            "signal_id",
            "thesis_id",
            "action_or_trigger",
            "watch_confirm_status",
            "source_query_id",
            "payload_hash",
        ):
            value = kwargs.get(key)
            if value is not None:
                row[key] = value
        if row.get("first_seen_at") is None:
            row["first_seen_at"] = self._serialize_datetime(
                kwargs.get("first_seen_at") or kwargs.get("last_seen_at") or datetime.now()
            )
        if kwargs.get("last_seen_at") is not None:
            row["last_seen_at"] = self._serialize_datetime(kwargs.get("last_seen_at"))
        if row.get("first_sent_at") is None and (kwargs.get("first_sent_at") is not None or kwargs.get("last_sent_at") is not None):
            row["first_sent_at"] = self._serialize_datetime(kwargs.get("first_sent_at") or kwargs.get("last_sent_at"))
        if kwargs.get("last_sent_at") is not None:
            row["last_sent_at"] = self._serialize_datetime(kwargs.get("last_sent_at"))
        self._persistent_store[state_key] = row
        return dict(row)

    def send(self, content, email_stock_codes=None):
        self.sent.append((content, email_stock_codes))
        return True

    def should_push_result(self, result):
        decision_type = str(getattr(result, "decision_type", "") or "").strip().lower()
        advice = str(getattr(result, "operation_advice", "") or "")
        return decision_type in {"buy", "sell"} or advice in {"加仓", "减仓"}

    def get_notification_action(self, result):
        advice = str(getattr(result, "operation_advice", "") or "")
        if advice == "加仓":
            return "add"
        if advice == "减仓":
            return "reduce"
        decision_type = str(getattr(result, "decision_type", "") or "").strip().lower()
        if decision_type == "buy":
            return "buy"
        if decision_type == "sell":
            return "sell"
        return None


class TestIntradayMonitorService(unittest.TestCase):
    def test_final_buy_watch_state_accepts_soft_confirm_timing(self):
        self.assertTrue(
            _is_final_buy_watch_state(
                {
                    "gate_status": "caution",
                    "watch_confirm_status": "ready",
                    "intraday_timeframe_confirmation": {
                        "watch_status": "ready",
                        "gate_status": "caution",
                        "quality_15m": {"quality": "confirmed_breakout"},
                        "timing_5m": {"timing": "chase_risk", "available": True},
                    },
                }
            )
        )
        self.assertFalse(
            _is_final_buy_watch_state(
                {
                    "gate_status": "caution",
                    "watch_confirm_status": "ready",
                    "intraday_timeframe_confirmation": {
                        "watch_status": "ready",
                        "gate_status": "caution",
                        "quality_15m": {"quality": "confirmed_breakout"},
                        "timing_5m": {"timing": "wait_pullback", "available": True},
                    },
                }
            )
        )

    def test_watch_scan_filters_inactive_markets_and_disables_history_outputs(self):
        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="report",
            stock_list=["600519", "AAPL"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
            max_workers=3,
            trading_watch_confirm_enabled=False,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=2)
        notifier = _DummyNotifier()
        pipeline = MagicMock()
        pipeline.run.return_value = ["done"]

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.StockAnalysisPipeline",
            return_value=pipeline,
        ) as pipeline_cls, patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            side_effect=lambda market, current_time=None: market == "cn",
        ):
            results = run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519", "AAPL"],
            )

        self.assertEqual(results, ["done"])
        kwargs = pipeline_cls.call_args.kwargs
        self.assertEqual(kwargs["query_source"], "schedule_intraday_watch_scan")
        self.assertFalse(kwargs["save_analysis_history"])
        self.assertFalse(kwargs["save_local_report"])
        self.assertTrue(kwargs["config"].single_stock_notify)
        pipeline.run.assert_called_once_with(
            stock_codes=["600519"],
            dry_run=False,
            send_notification=True,
            merge_notification=False,
        )

    def test_watch_scan_runs_previous_session_data_check_before_cn_session(self):
        from src.services import intraday_monitor_service as monitor_module

        monitor_module._INTRADAY_PREMARKET_DATA_CHECKS.clear()
        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="report",
            stock_list=["600519"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
            trading_watch_confirm_enabled=True,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=1)

        with patch(
            "src.services.intraday_monitor_service.get_market_now",
            return_value=datetime(2026, 4, 15, 9, 5, 0),
        ), patch(
            "src.services.intraday_monitor_service.is_market_open",
            return_value=True,
        ), patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=False,
        ), patch(
            "src.services.intraday_monitor_service.IntradayTimeframeConfirmationService",
        ) as confirmation_cls:
            confirmation_cls.return_value.check_previous_session_data_readiness.return_value = {
                "checked_codes": 1,
                "session_date": "2026-04-14",
                "periods": {
                    "60m": {"ok_codes": 1, "failed_codes": 0},
                    "15m": {"ok_codes": 1, "failed_codes": 0},
                    "5m": {"ok_codes": 1, "failed_codes": 0},
                },
                "failures": [],
            }
            results = run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
                current_time=datetime(2026, 4, 15, 9, 5, 0),
            )

        self.assertEqual(results, [])
        confirmation_cls.return_value.check_previous_session_data_readiness.assert_called_once_with(
            ["600519"],
            current_time=datetime(2026, 4, 15, 9, 5, 0),
        )
        monitor_module._INTRADAY_PREMARKET_DATA_CHECKS.clear()

    def test_startup_prepare_fetches_previous_session_even_outside_premarket_window(self):
        from src.services import intraday_monitor_service as monitor_module

        monitor_module._INTRADAY_PREMARKET_DATA_CHECKS.clear()
        config = SimpleNamespace(trading_watch_confirm_enabled=False)
        current_time = datetime(2026, 4, 15, 16, 10, 0)

        with patch(
            "src.services.intraday_monitor_service.get_market_now",
            return_value=current_time,
        ), patch(
            "src.services.intraday_monitor_service.IntradayTimeframeConfirmationService",
        ) as confirmation_cls:
            confirmation_cls.return_value.check_previous_session_data_readiness.return_value = {
                "checked_codes": 1,
                "session_date": "2026-04-14",
                "periods": {
                    "60m": {"ok_codes": 1, "failed_codes": 0},
                    "15m": {"ok_codes": 1, "failed_codes": 0},
                    "5m": {"ok_codes": 1, "failed_codes": 0},
                },
                "failures": [],
            }
            prepare_intraday_watch_scan_startup_data(
                config=config,
                stock_codes=["600519"],
                current_time=current_time,
            )

        confirmation_cls.return_value.check_previous_session_data_readiness.assert_called_once_with(
            ["600519"],
            current_time=current_time,
        )
        monitor_module._INTRADAY_PREMARKET_DATA_CHECKS.clear()

    def test_watch_scan_atomic_mode_sends_structured_intraday_alerts(self):
        from src.analyzer import AnalysisResult

        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="atomic",
            stock_list=["600519"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=1)
        notifier = _DummyNotifier()
        pipeline = MagicMock()
        pipeline.max_workers = 1
        pipeline.config = SimpleNamespace(report_type="brief")
        pipeline.process_single_stock.return_value = AnalysisResult(
            code="600519",
            name="贵州茅台",
            sentiment_score=78,
            trend_prediction="看多",
            operation_advice="买入",
            decision_type="buy",
            analysis_summary="等待回踩后的买入机会。",
            current_price=1450.0,
            change_pct=2.35,
            dashboard={
                "core_conclusion": {"one_sentence": "回踩确认后偏多。"},
                "battle_plan": {
                    "sniper_points": {
                        "ideal_buy": "1440-1450",
                        "stop_loss": "1398",
                        "take_profit": "1515",
                    }
                },
            },
            trading_discipline={
                "gate_status": "open",
                "watch_confirm_status": "confirmed",
                "thesis_lifecycle_label": "active",
                "position_advice_no_position": "按计划执行最终买入。",
            },
        )

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.StockAnalysisPipeline",
            return_value=pipeline,
        ) as pipeline_cls, patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            results = run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
            )

        self.assertEqual(len(results), 1)
        kwargs = pipeline_cls.call_args.kwargs
        self.assertFalse(kwargs["config"].single_stock_notify)
        pipeline.process_single_stock.assert_called_once()
        pipeline.run.assert_not_called()
        self.assertEqual(notifier.cooldown_checks, ["schedule_intraday_watch_scan:600519:buy"])
        self.assertEqual(notifier.cooldown_marks, ["schedule_intraday_watch_scan:600519:buy"])
        self.assertEqual(notifier.sent[0][1], ["600519"])
        self.assertIn("日内买入指令", notifier.sent[0][0])
        self.assertIn("关键位：", notifier.sent[0][0])
        self.assertIn("下一步：", notifier.sent[0][0])
        persisted_states = [
            row for row in notifier._persistent_store.values()
            if row.get("event_type") == "watch_signal"
        ]
        self.assertEqual(len(persisted_states), 1)
        persisted_state = persisted_states[0]
        self.assertEqual(persisted_state.get("watch_confirm_status"), "confirmed")
        self.assertEqual(persisted_state.get("cooldown_key"), "schedule_intraday_watch_scan:600519:buy")

    def test_watch_scan_atomic_mode_only_pushes_once_when_pending_signal_finally_confirms(self):
        from src.analyzer import AnalysisResult

        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="atomic",
            stock_list=["600519"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=1)
        shared_store = {}
        notifier = _DummyNotifier(persistent_store=shared_store)
        pipeline = MagicMock()
        pipeline.max_workers = 1
        pipeline.config = SimpleNamespace(report_type="brief")
        anchor_time = datetime(2026, 1, 2, 10, 0, 0)

        def _build_result(status: str, gate_status: str, position_advice: str):
            return AnalysisResult(
                code="600519",
                name="贵州茅台",
                sentiment_score=74,
                trend_prediction="看多",
                operation_advice="买入",
                decision_type="buy",
                analysis_summary="先进入观察池，等待确认后再执行。",
                current_price=1452.0,
                change_pct=1.1,
                dashboard={
                    "core_conclusion": {"one_sentence": "先观察，确认后可执行。"},
                    "battle_plan": {
                        "sniper_points": {
                            "ideal_buy": "1448-1455",
                            "stop_loss": "1398",
                            "take_profit": "1518",
                        }
                    },
                },
                trading_discipline={
                    "signal_id": "sig_watch_pending",
                    "thesis_id": "thesis_watch_pending",
                    "gate_status": gate_status,
                    "watch_confirm_status": status,
                    "watch_mode_recommendation": "observe",
                    "min_observe_minutes": 30,
                    "feature_flags": ["watch_confirm"],
                    "generated_at": anchor_time.isoformat(),
                    "thesis_lifecycle_label": "candidate",
                    "position_advice_no_position": position_advice,
                },
            )

        pipeline.process_single_stock.side_effect = [
            _build_result("pending", "caution", "先观察确认。"),
            _build_result("ready", "open", "继续等最终确认。"),
            _build_result("confirmed", "open", "按计划执行最终买入。"),
        ]

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.StockAnalysisPipeline",
            return_value=pipeline,
        ), patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
                current_time=anchor_time,
            )
            run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
                current_time=anchor_time + timedelta(minutes=10),
            )
            run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
                current_time=anchor_time + timedelta(minutes=45),
            )

        self.assertEqual(len(notifier.sent), 1)
        self.assertIn("watch=confirmed", notifier.sent[0][0])
        self.assertIn("日内买入指令", notifier.sent[0][0])
        state = notifier.get_persistent_intraday_state(state_key="sig_watch_pending") or {}
        self.assertEqual(state.get("watch_confirm_status"), "confirmed")
        self.assertIsNotNone(state.get("first_seen_at"))
        self.assertIsNotNone(state.get("last_sent_at"))

    def test_watch_scan_timeframe_confirmation_sends_only_confirmed_final_buy(self):
        from src.analyzer import AnalysisResult

        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="atomic",
            stock_list=["600519"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=1)
        shared_store = {}
        notifier = _DummyNotifier(persistent_store=shared_store)
        pipeline = MagicMock()
        pipeline.max_workers = 1
        pipeline.config = SimpleNamespace(report_type="brief")
        confirmation_service = MagicMock()
        anchor_time = datetime(2026, 4, 15, 10, 0, 0)

        def _build_result():
            return AnalysisResult(
                code="600519",
                name="贵州茅台",
                sentiment_score=79,
                trend_prediction="看多",
                operation_advice="买入",
                decision_type="buy",
                analysis_summary="等待分钟线确认后再执行。",
                current_price=1455.0,
                change_pct=1.4,
                dashboard={
                    "core_conclusion": {"one_sentence": "先看分钟线确认。"},
                    "battle_plan": {
                        "sniper_points": {
                            "ideal_buy": "1450-1456",
                            "stop_loss": "1402",
                            "take_profit": "1518",
                        }
                    },
                },
                trading_discipline={
                    "signal_id": "sig_watch_timeframe",
                    "thesis_id": "thesis_watch_timeframe",
                    "gate_status": "open",
                    "watch_confirm_status": "pending",
                    "watch_mode_recommendation": "observe",
                    "min_observe_minutes": 30,
                    "feature_flags": ["watch_confirm"],
                    "generated_at": anchor_time.isoformat(),
                    "thesis_lifecycle_label": "candidate",
                    "position_advice_no_position": "先观察。",
                },
            )

        pipeline.process_single_stock.side_effect = [
            _build_result(),
            _build_result(),
            _build_result(),
        ]
        confirmation_service.confirm.side_effect = [
            {
                "status": "pending",
                "watch_status": "pending",
                "lock_pending": True,
                "gate_status": "caution",
                "gate_reason": "15m 还没确认。",
                "watch_mode_recommendation": "observe",
                "recommended_observe_minutes": 30,
                "note": "60m 顺势，15m 尚未确认。",
                "checklist": ["15m 仍需确认。"],
                "position_advice_no_position": "15m 未确认，先观察。",
            },
            {
                "status": "pending",
                "watch_status": "pending",
                "lock_pending": True,
                "gate_status": "caution",
                "gate_reason": "15m 还没确认。",
                "watch_mode_recommendation": "observe",
                "recommended_observe_minutes": 30,
                "note": "60m 顺势，15m 尚未确认。",
                "checklist": ["15m 仍需确认。"],
                "position_advice_no_position": "15m 未确认，先观察。",
            },
            {
                "status": "confirmed",
                "watch_status": "confirmed",
                "lock_pending": False,
                "gate_status": "open",
                "gate_reason": "60m/15m/5m 已确认。",
                "watch_mode_recommendation": "direct",
                "recommended_observe_minutes": 0,
                "note": "60m 顺势，15m 与 5m 已确认。",
                "checklist": ["60m/15m/5m 已共振。"],
                "position_advice_no_position": "60m/15m/5m 已共振，可分批试仓。",
            },
        ]

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.StockAnalysisPipeline",
            return_value=pipeline,
        ), patch(
            "src.services.intraday_monitor_service.IntradayTimeframeConfirmationService",
            return_value=confirmation_service,
        ), patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
                current_time=anchor_time,
            )
            run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
                current_time=anchor_time + timedelta(minutes=45),
            )
            run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
                current_time=anchor_time + timedelta(minutes=50),
            )

        self.assertEqual(len(notifier.sent), 1)
        self.assertIn("watch=confirmed", notifier.sent[0][0])
        self.assertIn("日内买入指令", notifier.sent[0][0])
        self.assertNotIn("watch=pending", "\n".join(message for message, _ in notifier.sent))
        self.assertNotIn("watch=ready", "\n".join(message for message, _ in notifier.sent))
        state = notifier.get_persistent_intraday_state(state_key="sig_watch_timeframe") or {}
        self.assertEqual(state.get("watch_confirm_status"), "confirmed")

    def test_watch_scan_atomic_mode_ignores_overlay_gate_config_for_live_buy_push(self):
        from src.analyzer import AnalysisResult

        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="atomic",
            intraday_overlay_push_gate_enabled=True,
            stock_list=["600519"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=1)
        notifier = _DummyNotifier()
        pipeline = MagicMock()
        pipeline.max_workers = 1
        pipeline.config = SimpleNamespace(
            report_type="brief",
            intraday_overlay_push_gate_enabled=True,
            intraday_overlay_regime_mode="v2",
            intraday_overlay_hedge_profile="bear_attack",
            intraday_overlay_expectancy_mode="defensive_only",
            intraday_overlay_hedge_gate_mode="weak_expectancy_or_target",
            intraday_overlay_hedge_gate_expectancy_threshold=0.35,
            intraday_overlay_hedge_gate_target_long_threshold=0.12,
        )
        pipeline._get_intraday_prefilter_snapshot.return_value = {
            "compact_fact_bundle": {
                "history_summary": {"latest_close": 1400.0, "latest_ma20": 1410.0}
            }
        }
        pipeline.fetcher_manager = MagicMock()
        pipeline.process_single_stock.return_value = AnalysisResult(
            code="600519",
            name="贵州茅台",
            sentiment_score=78,
            trend_prediction="看多",
            operation_advice="买入",
            decision_type="buy",
            analysis_summary="等待回踩后的买入机会。",
            current_price=1450.0,
            change_pct=2.35,
            trading_discipline={
                "gate_status": "open",
                "watch_confirm_status": "confirmed",
                "thesis_lifecycle_label": "active",
                "position_advice_no_position": "按计划执行最终买入。",
            },
        )

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.StockAnalysisPipeline",
            return_value=pipeline,
        ), patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            results = run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519"],
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(len(notifier.sent), 1)
        self.assertIn("日内买入指令", notifier.sent[0][0])

    def test_position_monitor_pushes_stop_loss_alert(self):
        config = SimpleNamespace(intraday_position_monitor_enabled=True)
        notifier = _DummyNotifier()
        portfolio_snapshot = {
            "accounts": [
                {
                    "account_name": "模拟账户",
                    "positions": [
                        {
                            "symbol": "600519",
                            "market": "cn",
                            "quantity": 100,
                            "avg_cost": 100,
                            "last_price": 98,
                            "stop_loss_price": 95,
                            "take_profit_price": 120,
                        }
                    ],
                }
            ]
        }
        quote = SimpleNamespace(price=94.0, name="贵州茅台")

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.PortfolioService",
        ) as portfolio_service_cls, patch(
            "src.services.intraday_monitor_service.DataFetcherManager",
        ) as fetcher_cls, patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            portfolio_service_cls.return_value.get_portfolio_snapshot.return_value = portfolio_snapshot
            fetcher_cls.return_value.get_realtime_quote.return_value = quote

            alerts = run_intraday_position_monitor_once(config=config)

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["symbol"], "600519")
        self.assertEqual(alerts[0]["trigger_type"], "stop_loss")
        self.assertEqual(
            notifier.cooldown_checks,
            ["schedule_intraday_position:模拟账户:600519:stop_loss"],
        )
        self.assertEqual(
            notifier.cooldown_marks,
            ["schedule_intraday_position:模拟账户:600519:stop_loss"],
        )
        self.assertEqual(notifier.sent[0][1], ["600519"])
        self.assertIn("触发止损线", notifier.sent[0][0])

    def test_position_monitor_atomic_mode_uses_structured_risk_alert(self):
        config = SimpleNamespace(
            intraday_position_monitor_enabled=True,
            intraday_push_mode="atomic",
        )
        notifier = _DummyNotifier()
        portfolio_snapshot = {
            "accounts": [
                {
                    "account_name": "模拟账户",
                    "positions": [
                        {
                            "symbol": "600519",
                            "market": "cn",
                            "quantity": 100,
                            "avg_cost": 100,
                            "last_price": 98,
                            "stop_loss_price": 95,
                            "take_profit_price": 120,
                        }
                    ],
                }
            ]
        }
        quote = SimpleNamespace(price=94.0, name="贵州茅台")

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.PortfolioService",
        ) as portfolio_service_cls, patch(
            "src.services.intraday_monitor_service.DataFetcherManager",
        ) as fetcher_cls, patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            portfolio_service_cls.return_value.get_portfolio_snapshot.return_value = portfolio_snapshot
            fetcher_cls.return_value.get_realtime_quote.return_value = quote

            alerts = run_intraday_position_monitor_once(config=config)

        self.assertEqual(len(alerts), 1)
        self.assertIn("日内风控", notifier.sent[0][0])
        self.assertIn("止损线", notifier.sent[0][0])
        self.assertIn("下一步：", notifier.sent[0][0])

    def test_position_monitor_skips_sandbox_parity_sub_book_accounts(self):
        config = SimpleNamespace(
            intraday_position_monitor_enabled=True,
            intraday_stop_monitor_enabled=True,
            intraday_sub_book_enabled=True,
            intraday_sub_books=(("pro30_book", 3, frozenset({"600519"})),),
        )
        notifier = _DummyNotifier()
        portfolio_snapshot = {
            "accounts": [
                {
                    "account_id": 3,
                    "account_name": "pro30_book",
                    "positions": [
                        {
                            "symbol": "600519",
                            "market": "cn",
                            "quantity": 100,
                            "avg_cost": 100,
                            "last_price": 98,
                            "stop_loss_price": 95,
                            "take_profit_price": 120,
                        }
                    ],
                }
            ]
        }
        quote = SimpleNamespace(price=94.0, name="贵州茅台")

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.PortfolioService",
        ) as portfolio_service_cls, patch(
            "src.services.intraday_monitor_service.DataFetcherManager",
        ) as fetcher_cls, patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            portfolio_service_cls.return_value.get_portfolio_snapshot.return_value = portfolio_snapshot
            fetcher_cls.return_value.get_realtime_quote.return_value = quote

            alerts = run_intraday_position_monitor_once(config=config)

        self.assertEqual(alerts, [])
        self.assertEqual(notifier.sent, [])
        self.assertEqual(notifier.cooldown_checks, [])
        self.assertEqual(notifier.cooldown_marks, [])

    def test_position_monitor_skips_stale_last_price_when_live_quote_missing(self):
        config = SimpleNamespace(intraday_position_monitor_enabled=True)
        notifier = _DummyNotifier()
        portfolio_snapshot = {
            "accounts": [
                {
                    "account_name": "模拟账户",
                    "positions": [
                        {
                            "symbol": "600519",
                            "market": "cn",
                            "quantity": 100,
                            "avg_cost": 100,
                            "last_price": 94,
                            "stop_loss_price": 95,
                            "take_profit_price": 120,
                        }
                    ],
                }
            ]
        }

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.PortfolioService",
        ) as portfolio_service_cls, patch(
            "src.services.intraday_monitor_service.DataFetcherManager",
        ) as fetcher_cls, patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            portfolio_service_cls.return_value.get_portfolio_snapshot.return_value = portfolio_snapshot
            fetcher_cls.return_value.get_realtime_quote.return_value = None

            alerts = run_intraday_position_monitor_once(config=config)

        self.assertEqual(alerts, [])
        self.assertEqual(notifier.sent, [])
        self.assertEqual(notifier.cooldown_checks, [])
        self.assertEqual(notifier.cooldown_marks, [])

    def test_watch_scan_hunter_prefilter_only_keeps_selected_codes(self):
        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="report",
            intraday_hunter_enabled=True,
            intraday_hunter_min_score=0.55,
            intraday_hunter_include_news=False,
            intraday_local_review_enabled=False,
            stock_list=["600519", "300750"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
            max_workers=2,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=2)
        notifier = _DummyNotifier()
        pipeline = MagicMock()
        pipeline.run.return_value = ["hunter-picked"]
        pipeline.build_intraday_compact_fact_bundle.side_effect = [
            {
                "code": "600519",
                "trend": {
                    "signal_score": 72,
                    "buy_signal": "买入",
                    "trend_status": "多头排列",
                    "bias_ma5": 0.02,
                    "support_ma5": True,
                },
                "realtime": {"change_pct": 0.01, "volume_ratio": 1.2},
                "chip": {"profit_ratio": 0.4, "concentration_90": 0.12},
                "data_gaps": [],
            },
            {
                "code": "300750",
                "trend": {
                    "signal_score": 30,
                    "buy_signal": "观望",
                    "trend_status": "盘整",
                    "bias_ma5": 0.08,
                    "support_ma5": False,
                },
                "realtime": {"change_pct": -0.08, "volume_ratio": 1.9},
                "chip": {"profit_ratio": 0.92, "concentration_90": 0.3},
                "data_gaps": [],
            },
        ]

        with patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.StockAnalysisPipeline",
            return_value=pipeline,
        ), patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            results = run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519", "300750"],
            )

        self.assertEqual(results, ["hunter-picked"])
        pipeline.run.assert_called_once_with(
            stock_codes=["600519"],
            dry_run=False,
            send_notification=True,
            merge_notification=False,
        )
        self.assertEqual(pipeline.register_intraday_prefilter_snapshot.call_count, 2)

    def test_watch_scan_local_review_only_keeps_full_review_candidates(self):
        config = SimpleNamespace(
            intraday_watch_scan_enabled=True,
            intraday_save_analysis_history=False,
            intraday_push_mode="report",
            intraday_hunter_enabled=True,
            intraday_hunter_min_score=0.55,
            intraday_hunter_include_news=False,
            intraday_local_review_enabled=True,
            intraday_local_review_litellm_model="ollama/qwen3:8b",
            intraday_local_review_timeout_seconds=30,
            intraday_local_review_max_output_tokens=700,
            stock_list=["600519", "000001"],
            refresh_stock_list=lambda: None,
            single_stock_notify=False,
            max_workers=2,
        )
        args = SimpleNamespace(no_notify=False, no_context_snapshot=False, workers=2)
        notifier = _DummyNotifier()
        pipeline = MagicMock()
        pipeline.run.return_value = ["local-review-picked"]
        pipeline.build_intraday_compact_fact_bundle.side_effect = [
            {
                "code": "600519",
                "trend": {
                    "signal_score": 72,
                    "buy_signal": "买入",
                    "trend_status": "多头排列",
                    "bias_ma5": 0.02,
                    "support_ma5": True,
                },
                "realtime": {"change_pct": 0.01, "volume_ratio": 1.2},
                "chip": {"profit_ratio": 0.4, "concentration_90": 0.12},
                "data_gaps": [],
            },
            {
                "code": "000001",
                "trend": {
                    "signal_score": 69,
                    "buy_signal": "买入",
                    "trend_status": "弱势多头",
                    "bias_ma5": 0.025,
                    "support_ma5": True,
                },
                "realtime": {"change_pct": 0.008, "volume_ratio": 1.1},
                "chip": {"profit_ratio": 0.45, "concentration_90": 0.14},
                "data_gaps": [],
            },
        ]
        local_review_service = MagicMock()
        local_review_service.enabled = True
        local_review_service.evaluate.side_effect = [
            {
                "code": "600519",
                "signal_side": "buy",
                "action": "full_review",
                "escalate_to_full_analysis": True,
                "confidence": 0.8,
            },
            {
                "code": "000001",
                "signal_side": "buy",
                "action": "watch",
                "escalate_to_full_analysis": False,
                "confidence": 0.52,
            },
        ]

        # Phase 3 Wave 1 默认通过 INTRADAY_DISABLE_LLM_PATH=true 短路 LocalReview；
        # 本用例验证 LocalReview 过滤语义，需要显式关闭 kill-switch。
        with patch.dict(
            os.environ, {"INTRADAY_DISABLE_LLM_PATH": "false"}, clear=False,
        ), patch(
            "src.services.intraday_monitor_service.NotificationService",
            return_value=notifier,
        ), patch(
            "src.services.intraday_monitor_service.StockAnalysisPipeline",
            return_value=pipeline,
        ), patch(
            "src.services.intraday_monitor_service.IntradayLocalReviewService",
            return_value=local_review_service,
        ), patch(
            "src.services.intraday_monitor_service.is_market_session_active",
            return_value=True,
        ):
            results = run_intraday_watch_scan_once(
                config=config,
                args=args,
                stock_codes=["600519", "000001"],
            )

        self.assertEqual(results, ["local-review-picked"])
        pipeline.run.assert_called_once_with(
            stock_codes=["600519"],
            dry_run=False,
            send_notification=True,
            merge_notification=False,
        )
        self.assertEqual(local_review_service.evaluate.call_count, 2)

    def test_prefilter_uses_rule_execution_gate_when_llm_path_disabled(self):
        """Phase 3 Wave 5: env=true switches prefilter to IntradayRuleExecutionGate."""
        from src.services.intraday_monitor_service import (
            _prefilter_intraday_watch_candidates,
        )

        config = SimpleNamespace(
            intraday_hunter_enabled=True,
            intraday_hunter_min_score=0.55,
            intraday_hunter_include_news=False,
        )
        pipeline = MagicMock()
        pipeline.max_workers = 1
        pipeline.config = config
        pipeline.build_intraday_compact_fact_bundle.side_effect = [
            {
                "code": "600519",
                "stock_name": "贵州茅台",
                "trend": {
                    "signal_score": 90,
                    "buy_signal": "强烈买入",
                    "trend_status": "强势多头",
                    "volume_status": "放量上涨",
                    "bias_ma5": 0.01,
                    "support_ma5": True,
                },
                "realtime": {"change_pct": 2.5, "volume_ratio": 1.8, "price": 1700.0},
                "chip": {"profit_ratio": 0.6, "concentration_90": 0.15},
                "data_gaps": [],
            },
            {
                "code": "300750",
                "stock_name": "宁德时代",
                "trend": {
                    "signal_score": 20,
                    "buy_signal": "观望",
                    "trend_status": "空头排列",
                    "volume_status": "放量下跌",
                    "bias_ma5": -0.05,
                    "support_ma5": False,
                },
                "realtime": {"change_pct": -3.2, "volume_ratio": 2.2, "price": 200.0},
                "chip": {"profit_ratio": 0.1, "concentration_90": 0.4},
                "data_gaps": [],
            },
        ]

        with patch.dict(os.environ, {"INTRADAY_DISABLE_LLM_PATH": "true"}, clear=False):
            selected, snapshots = _prefilter_intraday_watch_candidates(
                pipeline=pipeline,
                config=config,
                stock_codes=["600519", "300750"],
            )

        self.assertIn("600519", selected)
        self.assertNotIn("300750", selected)
        self.assertIn("rule_execution_decision", snapshots["600519"])
        self.assertTrue(snapshots["600519"]["rule_execution_decision"]["passed"])
        self.assertEqual(
            snapshots["600519"]["rule_execution_decision"]["reason"],
            "hunter_passed_proxy_skipped",
        )

    def test_rule_only_analyzer_builds_result_without_llm(self):
        from src.services.intraday_rule_only_analyzer import (
            build_rule_only_analysis_result,
        )

        snapshot = {
            "compact_fact_bundle": {
                "code": "600519",
                "stock_name": "贵州茅台",
                "report_language": "zh",
                "realtime": {"price": 1705.12, "change_pct": 2.35, "name": "贵州茅台"},
                "trend": {
                    "trend_status": "强势多头",
                    "volume_status": "放量上涨",
                    "bias_ma5": 0.01,
                    "signal_score": 92,
                    "ma5": 1700.0,
                },
            },
            "hunter_decision": {
                "actionable": True,
                "signal_side": "buy",
                "signal_score": 92,
                "normalized_score": 0.85,
                "priority": "high",
                "reasons": ["强势多头", "放量上涨"],
            },
            "rule_execution_decision": {
                "passed": True,
                "reason": "hunter_passed_proxy_skipped",
                "stage_failed": None,
            },
        }
        result = build_rule_only_analysis_result(
            code="600519",
            snapshot=snapshot,
            query_id="q1",
        )
        self.assertTrue(result.success)
        self.assertEqual(result.decision_type, "buy")
        self.assertEqual(result.operation_advice, "买入")
        self.assertAlmostEqual(result.current_price, 1705.12, places=2)
        self.assertAlmostEqual(result.change_pct, 2.35, places=2)
        self.assertEqual(result.sentiment_score, 85)
        self.assertEqual(result.trend_prediction, "强烈看多")
        self.assertIn("intraday_rule_only", result.agent_metadata)
        meta = result.agent_metadata["intraday_rule_only"]
        self.assertEqual(meta["signal_side"], "buy")
        self.assertTrue(meta["actionable"])
        self.assertIn("rule_execution", meta)

    def test_post_confirmation_proxy_veto_rejects_bull_trap(self):
        from src.analyzer import AnalysisResult
        from src.services.intraday_monitor_service import (
            _apply_post_confirmation_proxy_veto,
        )

        result = AnalysisResult(
            code="300750",
            name="宁德时代",
            sentiment_score=45,
            trend_prediction="震荡",
            operation_advice="买入",
            decision_type="buy",
            analysis_summary="弱势",
            dashboard={
                "data_perspective": {
                    "price_position": {"bias_ma5": 0.0},
                }
            },
        )
        result.agent_metadata = {
            "intraday_rule_only": {
                "signal_side": "buy",
                "actionable": True,
                "signal_score": 40,
                "normalized_score": 0.40,
                "trend_status": "弱势多头",
                "volume_status": "放量下跌",
            }
        }
        result.trading_discipline = {
            "intraday_timeframe_confirmation": {
                "status": "pending",
                "quality_15m": {"quality": "bull_trap"},
                "timing_5m": {"timing": "open_noise", "available": True},
            }
        }
        reason = _apply_post_confirmation_proxy_veto(result)
        self.assertIsNotNone(reason)
        self.assertIn("proxy_hard@55", reason)
        self.assertIn("signal_score=40.0", reason)
        self.assertIn("normalized_score=0.4000", reason)
        self.assertIn("trend_status=弱势多头", reason)
        self.assertIn("volume_status=放量下跌", reason)
        self.assertIn("quality_15m=bull_trap", reason)
        self.assertIn("timing_5m=open_noise", reason)
        self.assertIn("bias_ma5=0.0000", reason)
        self.assertFalse(
            result.agent_metadata["intraday_rule_only"]["post_confirmation_proxy"]["passed"]
        )

    def test_atomic_alert_logs_observe_only_summary_clearly(self):
        from src.analyzer import AnalysisResult
        from src.services.intraday_monitor_service import (
            _push_intraday_watch_atomic_alerts,
        )

        notifier = _DummyNotifier()
        result = AnalysisResult(
            code="600519",
            name="贵州茅台",
            sentiment_score=78,
            trend_prediction="看多",
            operation_advice="买入",
            decision_type="buy",
            analysis_summary="等待确认后的最终买点。",
            current_price=1450.0,
            change_pct=2.35,
            trading_discipline={
                "gate_status": "open",
                "watch_confirm_status": "ready",
                "signal_id": "sig-ready",
            },
            dashboard={
                "data_perspective": {
                    "price_position": {"bias_ma5": 0.01},
                }
            },
        )
        result.agent_metadata = {
            "intraday_rule_only": {
                "signal_side": "buy",
                "actionable": True,
                "signal_score": 80,
                "normalized_score": 0.85,
            }
        }
        confirmation_service = MagicMock()
        confirmation_service.confirm.return_value = {
            "status": "ready",
            "watch_status": "ready",
            "gate_status": "open",
            "gate_reason": "15m 已确认，等待 5m 入场节奏。",
            "note": "尚未到最终买点。",
            "quality_15m": {"quality": "confirmed_breakout"},
            "timing_5m": {"timing": "entry_ready", "available": True},
        }

        with patch(
            "src.services.intraday_monitor_service.Config.get_instance",
            return_value=SimpleNamespace(
                intraday_stop_monitor_enabled=True,
                intraday_sub_book_enabled=False,
                intraday_sub_books=(),
            ),
        ), self.assertLogs("src.services.intraday_monitor_service", level="INFO") as captured:
            sent_count = _push_intraday_watch_atomic_alerts(
                notifier=notifier,
                results=[result],
                current_time=datetime(2026, 4, 27, 10, 10, 17),
                confirmation_service=confirmation_service,
            )

        self.assertEqual(sent_count, 0)
        joined = "\n".join(captured.output)
        self.assertIn("尚未达到 sandbox-parity 最终买点", joined)
        self.assertIn("watch=ready/confirmed 且 5m=favorable/neutral/chase_risk", joined)
        self.assertIn("proxy_score=71.0", joined)
        self.assertIn("reason=pass", joined)
        self.assertIn("15m=confirmed_breakout", joined)
        self.assertIn("5m=entry_ready", joined)
        self.assertIn("atomic 推送汇总：候选=1，已推送=0", joined)
        self.assertIn("观察态跳过=1", joined)

    def test_atomic_alert_soft_confirm_ready_chase_risk_enters_rank_topk(self):
        from src.analyzer import AnalysisResult
        from src.services.intraday_monitor_service import (
            _push_intraday_watch_atomic_alerts,
        )

        notifier = _DummyNotifier()
        result = AnalysisResult(
            code="600519",
            name="贵州茅台",
            sentiment_score=80,
            trend_prediction="看多",
            operation_advice="买入",
            decision_type="buy",
            analysis_summary="soft-confirm 候选。",
            current_price=1450.0,
            change_pct=2.35,
            trading_discipline={
                "gate_status": "caution",
                "watch_confirm_status": "ready",
                "signal_id": "sig-soft-confirm",
                "position_advice_no_position": "按 soft-confirm 口径进入排序。",
            },
            dashboard={
                "data_perspective": {
                    "price_position": {"bias_ma5": 0.01},
                }
            },
        )
        result.agent_metadata = {
            "intraday_rule_only": {
                "signal_side": "buy",
                "actionable": True,
                "signal_score": 80,
                "normalized_score": 0.85,
                "priority": "medium",
                "trend_status": "多头排列",
                "volume_status": "放量上涨",
            }
        }
        confirmation_service = MagicMock()
        confirmation_service.confirm.return_value = {
            "status": "ready",
            "watch_status": "ready",
            "gate_status": "caution",
            "gate_reason": "60m/15m 已确认，5m 动量较强，交给 proxy 排序。",
            "note": "soft-confirm 候选。",
            "quality_15m": {"quality": "confirmed_breakout"},
            "timing_5m": {"timing": "chase_risk", "available": True},
        }

        with patch(
            "src.services.intraday_monitor_service.Config.get_instance",
            return_value=SimpleNamespace(
                intraday_stop_monitor_enabled=True,
                intraday_sub_book_enabled=False,
                intraday_sub_books=(),
                intraday_proxy_review_mode="proxy_rank_topk_v1",
                intraday_proxy_min_score=55.0,
            ),
        ), patch(
            "src.services.push_trade_action_service.load_push_portfolio_snapshot",
            return_value={"total_equity": 90000.0, "total_market_value": 0.0},
        ), patch(
            "src.services.push_trade_action_service._find_position_shares",
            return_value=0.0,
        ), patch(
            "src.services.intraday_monitor_service.NotificationBuilder.build_intraday_signal_alert",
            return_value="600519:buy",
        ), self.assertLogs("src.services.intraday_monitor_service", level="INFO") as captured:
            sent_count = _push_intraday_watch_atomic_alerts(
                notifier=notifier,
                results=[result],
                current_time=datetime(2026, 5, 7, 13, 45, 0),
                confirmation_service=confirmation_service,
            )

        self.assertEqual(sent_count, 1)
        self.assertEqual(len(notifier.sent), 1)
        joined = "\n".join(captured.output)
        self.assertIn("已达到 sandbox-parity 最终买点", joined)
        self.assertIn("watch=ready", joined)
        self.assertIn("proxy_rank_topk_v1 候选=1", joined)

    def test_resolve_intraday_watch_discipline_preserves_timeframe_confirmation(self):
        from src.services.intraday_monitor_service import (
            _format_intraday_confirmation_debug,
            _resolve_intraday_watch_discipline,
        )

        result = SimpleNamespace(
            query_id="q1",
            trading_discipline={
                "gate_status": "caution",
                "watch_confirm_status": "ready",
                "intraday_timeframe_confirmation": {
                    "status": "ready",
                    "watch_status": "ready",
                    "gate_status": "caution",
                    "gate_reason": "60m 和 15m 已经站住，但 5m 入场节奏还不够舒服。",
                    "watch_mode_recommendation": "observe",
                    "recommended_observe_minutes": 0,
                    "note": "等待 5m 回踩不破后再试仓。",
                    "periods": {
                        "60m": {"ok": True, "rows": 24, "source": "TickFlowFetcher", "error": None},
                        "15m": {"ok": True, "rows": 32, "source": "TickFlowFetcher", "error": None},
                        "5m": {"ok": True, "rows": 48, "source": "TickFlowFetcher+realtime:tickflow", "error": None},
                    },
                    "quality_15m": {"quality": "confirmed_breakout"},
                    "timing_5m": {
                        "timing": "wait_pullback",
                        "available": True,
                        "volume_ratio": 0.72,
                        "deviation_fast_pct": -0.35,
                        "recent_return_pct": -0.42,
                    },
                },
            },
        )
        result.resolve_trading_discipline = MagicMock(
            return_value={
                "gate_status": "open",
                "gate_reason": "当前信号可执行，但仍需严格遵守止损和仓位纪律。",
                "watch_confirm_status": "ready",
                "signal_id": "sig-ready",
            }
        )

        discipline = _resolve_intraday_watch_discipline(
            result,
            current_time=datetime(2026, 5, 7, 11, 20),
        )

        self.assertEqual(discipline.get("gate_status"), "caution")
        self.assertEqual(
            discipline.get("gate_reason"),
            "60m 和 15m 已经站住，但 5m 入场节奏还不够舒服。",
        )
        self.assertEqual(discipline.get("watch_confirm_status"), "ready")
        debug = _format_intraday_confirmation_debug(discipline)
        self.assertIn("confirm_status=ready", debug)
        self.assertIn("confirm_gate=caution", debug)
        self.assertIn("15m=confirmed_breakout", debug)
        self.assertIn("5m=wait_pullback", debug)
        self.assertIn("vol_ratio=0.72", debug)
        self.assertNotIn("60m_rows=24@TickFlowFetcher", debug)
        self.assertNotIn("5m_rows=48@TickFlowFetcher+realtime:tickflow", debug)

    def test_format_intraday_confirmation_debug_expands_period_details_when_payload_is_abnormal(self):
        from src.services.intraday_monitor_service import _format_intraday_confirmation_debug

        discipline = {
            "intraday_timeframe_confirmation": {
                "status": "ready",
                "watch_status": "ready",
                "gate_status": "caution",
                "gate_reason": "5m 时点缺失。",
                "quality_15m": {"quality": "confirmed_breakout"},
                "timing_5m": {"timing": "missing", "available": False},
                "periods": {
                    "60m": {"ok": True, "rows": 24, "source": "TickFlowFetcher", "error": None},
                    "15m": {"ok": False, "rows": 0, "source": None, "error": "insufficient_rows<12>"},
                    "5m": {"ok": True, "rows": 48, "source": "TickFlowFetcher+realtime:tickflow", "error": None},
                },
            }
        }

        debug = _format_intraday_confirmation_debug(discipline)

        self.assertIn("15m_rows=0@none err=insufficient_rows<12>", debug)
        self.assertIn("60m_rows=24@TickFlowFetcher", debug)

    def test_format_intraday_confirmation_debug_marks_unavailable_children_as_not_evaluated(self):
        from src.services.intraday_monitor_service import _format_intraday_confirmation_debug

        discipline = {
            "intraday_timeframe_confirmation": {
                "status": "unavailable",
                "periods": {
                    "60m": {"ok": False, "rows": 0, "source": "TickFlowFetcher", "error": "insufficient_rows<8>"},
                    "15m": {"ok": True, "rows": 12, "source": "TickFlowFetcher", "error": None},
                    "5m": {"ok": True, "rows": 36, "source": "TickFlowFetcher", "error": None},
                },
            }
        }

        debug = _format_intraday_confirmation_debug(discipline)

        self.assertIn("15m=not_evaluated", debug)
        self.assertIn("5m=not_evaluated", debug)

    def test_atomic_alert_rank_topk_selects_per_sub_book(self):
        from src.analyzer import AnalysisResult
        from src.services.intraday_monitor_service import (
            _push_intraday_watch_atomic_alerts,
        )

        notifier = _DummyNotifier()
        confirmation_service = MagicMock()
        confirmation_service.confirm.return_value = {
            "status": "confirmed",
            "watch_status": "confirmed",
            "gate_status": "open",
            "gate_reason": "15m/5m 共振确认。",
            "note": "已到最终买点。",
            "quality_15m": {"quality": "confirmed_breakout"},
            "timing_5m": {"timing": "favorable", "available": True},
        }

        def _build_result(code, signal_score, normalized_score, priority):
            result = AnalysisResult(
                code=code,
                name=f"股票{code}",
                sentiment_score=80,
                trend_prediction="看多",
                operation_advice="买入",
                decision_type="buy",
                analysis_summary="候选等待最终推送。",
                current_price=12.3,
                change_pct=2.1,
                trading_discipline={
                    "gate_status": "open",
                    "watch_confirm_status": "confirmed",
                    "signal_id": f"sig-{code}",
                },
                dashboard={
                    "data_perspective": {
                        "price_position": {"bias_ma5": 0.02},
                    }
                },
            )
            result.agent_metadata = {
                "intraday_rule_only": {
                    "signal_side": "buy",
                    "actionable": True,
                    "signal_score": signal_score,
                    "normalized_score": normalized_score,
                    "priority": priority,
                    "trend_status": "多头排列",
                    "volume_status": "放量上涨",
                }
            }
            return result

        pro_codes = ["000001", "000063", "000333", "000737", "000807"]
        style_codes = ["002049", "002241", "002415", "002624", "002938"]
        results = [
            _build_result(code, 95 - index, 0.95 - index * 0.01, "high" if index == 0 else "medium")
            for index, code in enumerate(pro_codes)
        ]
        results.extend(
            _build_result(code, 75 - index, 0.75 - index * 0.01, "high" if index == 0 else "medium")
            for index, code in enumerate(style_codes)
        )

        sub_books = (
            ("pro30_book", 3, frozenset(pro_codes)),
            ("styleC30_book", 4, frozenset(style_codes)),
        )

        with patch(
            "src.services.intraday_monitor_service.Config.get_instance",
            return_value=SimpleNamespace(
                intraday_stop_monitor_enabled=True,
                intraday_sub_book_enabled=True,
                intraday_sub_books=sub_books,
                intraday_proxy_review_mode="proxy_rank_topk_v1",
                intraday_proxy_min_score=55.0,
            ),
        ), patch(
            "src.services.push_trade_action_service.load_push_portfolio_snapshot",
            return_value={"total_equity": 90000.0, "total_market_value": 0.0},
        ), patch(
            "src.services.push_trade_action_service._find_position_shares",
            return_value=0.0,
        ), patch(
            "src.services.intraday_monitor_service.NotificationBuilder.build_intraday_signal_alert",
            side_effect=lambda result, action=None: f"{result.code}:{action}",
        ), self.assertLogs("src.services.intraday_monitor_service", level="INFO") as captured:
            sent_count = _push_intraday_watch_atomic_alerts(
                notifier=notifier,
                results=results,
                current_time=datetime(2026, 5, 1, 10, 10, 0),
                confirmation_service=confirmation_service,
            )

        self.assertEqual(sent_count, 8)
        sent_codes = [codes[0] for _, codes in notifier.sent]
        self.assertEqual(
            sent_codes,
            [
                "000001",
                "000063",
                "000333",
                "000737",
                "002049",
                "002241",
                "002415",
                "002624",
            ],
        )
        joined = "\n".join(captured.output)
        self.assertIn("book=pro30_book account_id=3 proxy_rank_topk_v1 候选=5，slots=4，入选=4，抑制=1", joined)
        self.assertIn("book=styleC30_book account_id=4 proxy_rank_topk_v1 候选=5，slots=4，入选=4，抑制=1", joined)
        self.assertIn("rank抑制=2", joined)


if __name__ == "__main__":
    unittest.main()
