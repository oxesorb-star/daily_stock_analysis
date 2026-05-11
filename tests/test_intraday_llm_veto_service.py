# -*- coding: utf-8 -*-
"""Tests for IntradayLLMVetoService (B 方案窄触发否决门)."""

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.litellm_stub import ensure_litellm_stub

ensure_litellm_stub()

from src.config import Config
from src.services.intraday_llm_veto_service import IntradayLLMVetoService


def _base_hunter(priority="high", escalate=True, risk_flags=None):
    return {
        "code": "600000",
        "signal_side": "buy",
        "priority": priority,
        "escalate_to_review": escalate,
        "score": 0.78,
        "risk_flags": list(risk_flags or []),
    }


def _base_bundle(code="600000", **realtime_overrides):
    realtime = {
        "price": 10.0,
        "change_pct": 0.02,
        "volume": 12000,
        "is_st": False,
        "is_halt": False,
        "is_delist_warning": False,
    }
    realtime.update(realtime_overrides)
    return {
        "code": code,
        "stock_name": "测试股",
        "market": "sh",
        "realtime": realtime,
        "news_cards": [],
    }


def _base_confirmation(status="confirmed"):
    return {"status": status, "checks": {}}


class TestIntradayLLMVetoServiceDisabled(unittest.TestCase):
    def test_disabled_by_default(self):
        config = Config()
        service = IntradayLLMVetoService(config)
        self.assertFalse(service.enabled)
        self.assertFalse(
            service.should_invoke(
                _base_hunter(),
                _base_bundle(is_st=True),
                _base_confirmation(),
            )
        )

    def test_evaluate_returns_pass_when_disabled(self):
        service = IntradayLLMVetoService(Config())
        result = service.evaluate(
            _base_bundle(is_st=True),
            _base_hunter(risk_flags=["价格偏离 MA5 过大"]),
            _base_confirmation(),
        )
        self.assertEqual(result["action"], "pass")
        self.assertEqual(result["stage"], "llm_veto")


class TestIntradayLLMVetoServiceShouldInvoke(unittest.TestCase):
    def _build(self):
        config = Config(
            intraday_llm_veto_enabled=True,
            intraday_llm_veto_litellm_model="ollama/qwen3:8b",
        )
        adapter = MagicMock()
        adapter.is_available = True
        with patch(
            "src.services.intraday_llm_veto_service.LLMToolAdapter",
            return_value=adapter,
        ):
            return IntradayLLMVetoService(config), adapter

    def test_priority_medium_skipped(self):
        service, _ = self._build()
        self.assertTrue(service.enabled)
        self.assertFalse(
            service.should_invoke(
                _base_hunter(priority="medium", risk_flags=["价格偏离 MA5 过大"]),
                _base_bundle(),
                _base_confirmation(),
            )
        )

    def test_confirmation_pending_skipped(self):
        service, _ = self._build()
        self.assertFalse(
            service.should_invoke(
                _base_hunter(risk_flags=["价格偏离 MA5 过大"]),
                _base_bundle(),
                _base_confirmation(status="pending"),
            )
        )

    def test_no_risk_tag_skipped(self):
        service, _ = self._build()
        self.assertFalse(
            service.should_invoke(
                _base_hunter(),  # no risk_flags, no is_st
                _base_bundle(),
                _base_confirmation(),
            )
        )

    def test_st_flag_triggers(self):
        service, _ = self._build()
        self.assertTrue(
            service.should_invoke(
                _base_hunter(),
                _base_bundle(is_st=True),
                _base_confirmation(),
            )
        )

    def test_trend_weakening_prefix_triggers(self):
        service, _ = self._build()
        self.assertTrue(
            service.should_invoke(
                _base_hunter(risk_flags=["趋势转弱：MA10 下穿 MA20"]),
                _base_bundle(),
                _base_confirmation(status="ready"),
            )
        )


class TestIntradayLLMVetoServiceEvaluate(unittest.TestCase):
    def setUp(self):
        # Isolate shared cache per-test to avoid cross-run pollution.
        self._cache_dir = tempfile.TemporaryDirectory()
        self._env_patch = patch.dict(
            os.environ,
            {"LLM_CACHE_DIR": self._cache_dir.name, "LLM_CACHE_ENABLED": "true"},
        )
        self._env_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._cache_dir.cleanup()

    def _make_adapter(self, content):
        adapter = MagicMock()
        adapter.is_available = True
        adapter.call_text.return_value = SimpleNamespace(
            provider="ollama",
            model="ollama/qwen3:8b",
            usage={"prompt_tokens": 80, "completion_tokens": 40, "total_tokens": 120},
            content=content,
        )
        return adapter

    def _build(self, adapter):
        config = Config(
            intraday_llm_veto_enabled=True,
            intraday_llm_veto_litellm_model="ollama/qwen3:8b",
            intraday_llm_veto_daily_budget=5,
            intraday_llm_veto_per_code_daily_limit=1,
        )
        with patch(
            "src.services.intraday_llm_veto_service.LLMToolAdapter",
            return_value=adapter,
        ), patch(
            "src.services.intraday_llm_veto_service.persist_llm_usage"
        ):
            return IntradayLLMVetoService(config)

    def test_veto_decision_parsed(self):
        adapter = self._make_adapter(
            '{"action": "veto", "confidence": 0.9,'
            ' "reasons": ["放量下跌破位", "盘中涨幅过大后转弱"]}'
        )
        service = self._build(adapter)
        result = service.evaluate(
            _base_bundle(is_st=True),
            _base_hunter(risk_flags=["价格偏离 MA5 过大"]),
            _base_confirmation(),
        )
        self.assertEqual(result["action"], "veto")
        self.assertAlmostEqual(result["confidence"], 0.9, places=3)
        self.assertEqual(len(result["reasons"]), 2)
        self.assertIn("realtime:is_st", result["matched_risk_tags"])
        self.assertIn("risk_flag:价格偏离 MA5 过大", result["matched_risk_tags"])

    def test_invalid_json_fail_open(self):
        adapter = self._make_adapter("not a json at all")
        service = self._build(adapter)
        result = service.evaluate(
            _base_bundle(),
            _base_hunter(risk_flags=["价格偏离 MA5 过大"]),
            _base_confirmation(),
        )
        self.assertEqual(result["action"], "pass")

    def test_exception_fail_open(self):
        adapter = MagicMock()
        adapter.is_available = True
        adapter.call_text.side_effect = TimeoutError("model timeout")
        service = self._build(adapter)
        result = service.evaluate(
            _base_bundle(),
            _base_hunter(risk_flags=["价格偏离 MA5 过大"]),
            _base_confirmation(),
        )
        self.assertEqual(result["action"], "pass")
        self.assertTrue(any("call error" in r for r in result["reasons"]))

    def test_cache_hit_skips_adapter(self):
        adapter = self._make_adapter(
            '{"action": "pass", "confidence": 0.4, "reasons": ["ok"]}'
        )
        service = self._build(adapter)
        bundle = _base_bundle(is_st=True)
        hunter = _base_hunter(risk_flags=["价格偏离 MA5 过大"])
        conf = _base_confirmation()

        # First call → miss, adapter invoked once, result cached.
        first = service.evaluate(bundle, hunter, conf)
        self.assertEqual(first["action"], "pass")
        self.assertEqual(adapter.call_text.call_count, 1)

        # Fresh service instance reads same cache dir; adapter must NOT be called.
        adapter_again = self._make_adapter(
            '{"action": "veto", "confidence": 0.99, "reasons": ["should not be used"]}'
        )
        service2 = self._build(adapter_again)
        second = service2.evaluate(bundle, hunter, conf)
        self.assertEqual(second["action"], "pass")  # came from cache, NOT veto
        self.assertEqual(adapter_again.call_text.call_count, 0)


if __name__ == "__main__":
    unittest.main()
