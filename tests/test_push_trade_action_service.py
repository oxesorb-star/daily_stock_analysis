import os
import sys
import unittest


sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


from src.services.push_trade_action_service import compute_trade_action


class TestComputeTradeAction(unittest.TestCase):
    def _snapshot(
        self,
        *,
        total_cash: float,
        total_equity: float,
        remaining_exposure_amount: float,
        single_position_limit_pct: float = 25.0,
    ):
        return {
            "currency": "CNY",
            "total_cash": total_cash,
            "total_equity": total_equity,
            "sizing": {
                "available_cash_to_buy": total_cash,
                "remaining_exposure_amount": remaining_exposure_amount,
                "single_position_limit_pct": single_position_limit_pct,
            },
            "accounts": [{"positions": []}],
        }

    def test_buy_uses_single_position_limit_pct_against_equity(self):
        snapshot = self._snapshot(
            total_cash=75011.39,
            total_equity=92420.39,
            remaining_exposure_amount=61148.33,
        )

        action = compute_trade_action(
            advice="买入",
            symbol="600009",
            price=10.0,
            portfolio_snapshot=snapshot,
        )

        self.assertIsNotNone(action)
        self.assertEqual(action["side"], "buy")
        self.assertEqual(action["shares"], 2300)
        self.assertEqual(action["notional"], 23000.0)

    def test_buy_budget_is_capped_by_remaining_exposure(self):
        snapshot = self._snapshot(
            total_cash=90000.0,
            total_equity=100000.0,
            remaining_exposure_amount=18000.0,
        )

        action = compute_trade_action(
            advice="买入",
            symbol="600519",
            price=10.0,
            portfolio_snapshot=snapshot,
        )

        self.assertIsNotNone(action)
        self.assertEqual(action["shares"], 1800)
        self.assertEqual(action["notional"], 18000.0)

    def test_buy_falls_back_to_cash_pct_when_sizing_missing(self):
        snapshot = {
            "currency": "CNY",
            "total_cash": 90000.0,
            "accounts": [{"positions": []}],
        }

        action = compute_trade_action(
            advice="买入",
            symbol="600519",
            price=10.0,
            portfolio_snapshot=snapshot,
        )

        self.assertIsNotNone(action)
        self.assertEqual(action["shares"], 2200)
        self.assertEqual(action["notional"], 22000.0)


if __name__ == "__main__":
    unittest.main()