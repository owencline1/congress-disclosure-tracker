"""Offline tests for Trade schema behaviors. Run: py -3.14 tests/test_schema.py"""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from congress_suspicious.schema import Trade, amount_midpoint, from_fmp, parse_date


def _t(**kw):
    base = dict(member="X", chamber="house", ticker="AAA", asset_description="",
                tx_type="Purchase", amount=None, transaction_date=None,
                disclosure_date=None)
    base.update(kw)
    return Trade(**base)


def test_late_filing_uses_45_day_rule():
    on_time = _t(transaction_date=date(2026, 1, 1), disclosure_date=date(2026, 2, 1))  # 31d
    late = _t(transaction_date=date(2026, 1, 1), disclosure_date=date(2026, 4, 1))     # ~90d
    assert on_time.is_late_filing is False
    assert late.is_late_filing is True
    assert late.filing_lag_days == 90


def test_late_filing_unknown_when_no_disclosure_date():
    t = _t(transaction_date=date(2026, 1, 1), disclosure_date=None)
    assert t.filing_lag_days is None
    assert t.is_late_filing is False  # can't prove late => not flagged


def test_option_detection():
    assert _t(asset_type="Stock Option").is_option is True
    assert _t(asset_description="AAPL call option").is_option is True
    assert _t(asset_type="Stock").is_option is False


def test_tradeable_equity_filter():
    assert _t(ticker="AAPL", asset_type="Stock").is_tradeable_equity is True
    assert _t(ticker=None).is_tradeable_equity is False
    assert _t(ticker="--").is_tradeable_equity is False
    assert _t(ticker="ABC", asset_type="Corporate Bond").is_tradeable_equity is False


def test_amount_midpoint():
    assert amount_midpoint("$1,001 - $15,000") == 8000
    assert amount_midpoint("garbage") is None
    assert amount_midpoint(None) is None


def test_parse_date_formats():
    assert parse_date("01/15/2026") == date(2026, 1, 15)
    assert parse_date("2026-01-15") == date(2026, 1, 15)
    assert parse_date("--") is None
    assert parse_date("") is None


def test_from_fmp_adapter():
    row = {
        "symbol": "NVDA", "disclosureDate": "2026-06-02",
        "transactionDate": "2026-05-08", "firstName": "Sheldon",
        "lastName": "Whitehouse", "office": "Sheldon Whitehouse",
        "owner": "Spouse", "assetDescription": "NVIDIA Corp",
        "assetType": "Stock", "type": "Sale", "amount": "$100,001 - $250,000",
        "link": "http://example/ptr",
    }
    t = from_fmp(row, "senate")
    assert t.member == "Sheldon Whitehouse"
    assert t.chamber == "senate"
    assert t.ticker == "NVDA"
    assert t.transaction_date == date(2026, 5, 8)
    assert t.filing_lag_days == 25  # on time


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(fns)}/{len(fns)} passed")
