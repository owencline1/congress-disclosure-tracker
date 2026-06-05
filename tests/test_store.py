"""Offline tests for the accumulation store. Run: py -3.14 tests/test_store.py"""

import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from congress_suspicious.schema import Trade
from congress_suspicious.store import TradeStore


def _t(member="Jane Doe", ticker="AAA", txd=date(2026, 1, 2),
       tx_type="Purchase", amount="$1,001 - $15,000"):
    return Trade(member=member, chamber="house", ticker=ticker,
                 asset_description="", tx_type=tx_type, amount=amount,
                 transaction_date=txd, disclosure_date=None)


def test_merge_dedups_repeated_pulls():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "trades.json"
        s = TradeStore(path)
        first = [_t(ticker="AAA"), _t(ticker="BBB")]
        assert s.merge(first) == 2
        # same two trades pulled again (as happens every run) -> nothing added
        assert s.merge([_t(ticker="AAA"), _t(ticker="BBB")]) == 0
        # one genuinely new trade
        assert s.merge([_t(ticker="CCC")]) == 1
        assert len(s) == 3


def test_persistence_round_trip():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "trades.json"
        s = TradeStore(path)
        s.merge([_t(ticker="AAA", txd=date(2025, 6, 1)),
                 _t(ticker="BBB", txd=date(2026, 3, 1))])
        s.save()
        # reload from disk
        s2 = TradeStore(path)
        assert len(s2) == 2
        stats = s2.stats()
        assert stats["total_trades"] == 2
        assert stats["earliest"] == "2025-06-01"
        assert stats["latest"] == "2026-03-01"


def test_distinct_fields_are_distinct_trades():
    with tempfile.TemporaryDirectory() as d:
        s = TradeStore(Path(d) / "trades.json")
        # same ticker/date/member but different type + amount = different trades
        s.merge([_t(tx_type="Purchase", amount="$1,001 - $15,000")])
        added = s.merge([_t(tx_type="Sale", amount="$1,001 - $15,000")])
        assert added == 1
        added2 = s.merge([_t(tx_type="Purchase", amount="$15,001 - $50,000")])
        assert added2 == 1
        assert len(s) == 3


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(fns)}/{len(fns)} passed")
