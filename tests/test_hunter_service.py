# -*- coding: utf-8 -*-
"""Tests for the intraday hunter prefilter service."""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.services.hunter_service import IntradayHunterService


class TestIntradayHunterService(unittest.TestCase):
    def test_hunter_escalates_bullish_pullback_candidate(self):
        service = IntradayHunterService(min_score=0.55)
        decision = service.evaluate(
            {
                "code": "600519",
                "stock_name": "贵州茅台",
                "trend": {
                    "signal_score": 68,
                    "buy_signal": "买入",
                    "trend_status": "多头排列",
                    "bias_ma5": 0.021,
                    "support_ma5": True,
                    "support_ma10": False,
                    "volume_status": "缩量回调",
                },
                "realtime": {
                    "change_pct": 0.018,
                    "volume_ratio": 1.35,
                },
                "chip": {
                    "profit_ratio": 0.42,
                    "concentration_90": 0.12,
                },
                "data_gaps": [],
            }
        )

        self.assertTrue(decision["escalate_to_review"])
        self.assertTrue(decision["actionable"])
        self.assertEqual(decision["signal_side"], "buy")
        self.assertIn("趋势保持 多头排列", decision["reasons"])

    def test_hunter_skips_low_quality_candidate(self):
        service = IntradayHunterService(min_score=0.55)
        decision = service.evaluate(
            {
                "code": "300750",
                "stock_name": "宁德时代",
                "trend": {
                    "signal_score": 34,
                    "buy_signal": "观望",
                    "trend_status": "盘整",
                    "bias_ma5": 0.081,
                    "support_ma5": False,
                    "support_ma10": False,
                    "volume_status": "放量下跌",
                },
                "realtime": {
                    "change_pct": -0.083,
                    "volume_ratio": 1.9,
                },
                "chip": {
                    "profit_ratio": 0.92,
                    "concentration_90": 0.30,
                },
                "data_gaps": ["chip_distribution"],
            }
        )

        self.assertFalse(decision["escalate_to_review"])
        self.assertEqual(decision["priority"], "low")
        self.assertIn("价格偏离 MA5 过大", decision["risk_flags"])


if __name__ == "__main__":
    unittest.main()