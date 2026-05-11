# -*- coding: utf-8 -*-
"""Tests for the optional intraday local review stage."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.litellm_stub import ensure_litellm_stub

ensure_litellm_stub()

from src.config import Config
from src.services.intraday_local_review_service import IntradayLocalReviewService


class TestIntradayLocalReviewService(unittest.TestCase):
    def test_local_review_parses_json_and_marks_full_review(self):
        config = Config(
            intraday_local_review_enabled=True,
            intraday_local_review_litellm_model="ollama/qwen3:8b",
            intraday_local_review_timeout_seconds=30,
            intraday_local_review_max_output_tokens=700,
        )
        adapter = MagicMock()
        adapter.is_available = True
        adapter.call_text.return_value = SimpleNamespace(
            provider="ollama",
            model="ollama/qwen3:8b",
            usage={"prompt_tokens": 100, "completion_tokens": 80, "total_tokens": 180},
            content="""{
                "code": "600519",
                "action": "full_review",
                "confidence": 0.82,
                "summary": "缩量回踩后的多头延续机会，值得交给完整分析继续确认。",
                "key_points": ["多头排列未破坏", "量比温和放大"],
                "risks": ["仍需确认午后承接"],
                "next_focus": ["观察回踩支撑是否继续有效"]
            }""",
        )

        with patch(
            "src.services.intraday_local_review_service.LLMToolAdapter",
            return_value=adapter,
        ), patch(
            "src.services.intraday_local_review_service.persist_llm_usage",
        ) as persist_usage:
            service = IntradayLocalReviewService(config)
            decision = service.evaluate(
                {
                    "code": "600519",
                    "stock_name": "贵州茅台",
                    "trend": {"signal_score": 72, "buy_signal": "买入", "trend_status": "多头排列"},
                    "realtime": {"change_pct": 0.01, "volume_ratio": 1.2},
                    "chip": {"profit_ratio": 0.4, "concentration_90": 0.12},
                    "data_gaps": [],
                },
                {
                    "code": "600519",
                    "signal_side": "buy",
                    "priority": "medium",
                    "actionable": True,
                    "escalate_to_review": True,
                    "signal_score": 72,
                    "normalized_score": 0.72,
                    "reasons": ["趋势保持 多头排列"],
                    "risk_flags": [],
                    "data_gaps": [],
                },
            )

        self.assertTrue(service.enabled)
        self.assertEqual(decision["action"], "full_review")
        self.assertTrue(decision["escalate_to_full_analysis"])
        self.assertEqual(decision["model_used"], "ollama/qwen3:8b")
        persist_usage.assert_called_once()

    def test_local_review_disables_itself_without_model(self):
        service = IntradayLocalReviewService(
            Config(
                intraday_local_review_enabled=True,
                intraday_local_review_litellm_model="",
            )
        )
        self.assertFalse(service.enabled)


if __name__ == "__main__":
    unittest.main()