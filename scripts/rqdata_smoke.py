#!/usr/bin/env python3

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import setup_env  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Smoke test Ricequant RQData account and APIs")
    parser.add_argument("--symbol", default="000001.SZ", help="交易所代码或米筐 order_book_id，例如 000001.SZ")
    parser.add_argument("--days", type=int, default=10, help="拉取最近多少自然日的日线")
    return parser


def main() -> int:
    setup_env()

    try:
        import rqdatac  # type: ignore
    except ImportError:
        print("rqdatac 未安装，请先执行: pip install rqdatac", file=sys.stderr)
        return 2

    username = (os.getenv("RQDATA_USERNAME") or "").strip()
    password = (os.getenv("RQDATA_PASSWORD") or "").strip()
    if not username or not password:
        print("缺少 RQDATA_USERNAME / RQDATA_PASSWORD", file=sys.stderr)
        return 2

    args = build_parser().parse_args()

    try:
        rqdatac.init(username=username, password=password)
    except TypeError:
        rqdatac.init(username, password)

    symbol = args.symbol.strip()
    try:
        order_book_id = rqdatac.id_convert(symbol)
    except Exception:
        order_book_id = symbol

    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=max(1, args.days))).strftime("%Y-%m-%d")

    print(f"RQData login ok: {username}")
    print(f"Symbol: {symbol} -> {order_book_id}")
    print(f"Daily window: {start_date} ~ {end_date}")

    daily = rqdatac.get_price(
        order_book_id,
        start_date=start_date,
        end_date=end_date,
        frequency="1d",
        fields=["open", "high", "low", "close", "volume", "total_turnover", "prev_close"],
        adjust_type="pre",
        expect_df=True,
    )
    print("\n[get_price 1d tail]")
    print(daily.tail(3))

    snapshot = rqdatac.current_snapshot(order_book_id)
    print("\n[current_snapshot]")
    print(
        {
            "last": getattr(snapshot, "last", None),
            "prev_close": getattr(snapshot, "prev_close", None),
            "open": getattr(snapshot, "open", None),
            "high": getattr(snapshot, "high", None),
            "low": getattr(snapshot, "low", None),
            "volume": getattr(snapshot, "volume", None),
            "total_turnover": getattr(snapshot, "total_turnover", None),
        }
    )

    minute = rqdatac.current_minute(order_book_id)
    print("\n[current_minute tail]")
    print(minute.tail(1) if hasattr(minute, "tail") else minute)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())