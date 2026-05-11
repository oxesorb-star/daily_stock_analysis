# -*- coding: utf-8 -*-

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from data_provider.realtime_types import RealtimeSource, UnifiedRealtimeQuote
from src.services.intraday_stop_monitor_service import _resolve_current_price


class _DummyFetcher:
    def __init__(self, quote):
        self.quote = quote
        self.calls = []

    def get_realtime_quote(self, symbol):
        self.calls.append(symbol)
        return self.quote


class ResolveCurrentPriceTestCase(unittest.TestCase):
    def test_resolve_current_price_accepts_unified_quote_object(self):
        fetcher = _DummyFetcher(
            UnifiedRealtimeQuote(
                code="600879",
                name="航天电子",
                source=RealtimeSource.TICKFLOW,
                price=23.82,
            )
        )

        price, name = _resolve_current_price(
            fetcher,
            "600879",
            {"name": "旧名称", "last_price": 24.8},
        )

        self.assertEqual(fetcher.calls, ["600879"])
        self.assertEqual(price, 23.82)
        self.assertEqual(name, "航天电子")

    def test_resolve_current_price_falls_back_to_position_last_price(self):
        fetcher = _DummyFetcher(
            UnifiedRealtimeQuote(
                code="300454",
                name="深信服",
                source=RealtimeSource.TICKFLOW,
                price=None,
            )
        )

        price, name = _resolve_current_price(
            fetcher,
            "300454",
            {"name": "深信服", "last_price": 104.29},
        )

        self.assertEqual(price, 104.29)
        self.assertEqual(name, "深信服")


if __name__ == "__main__":
    unittest.main()