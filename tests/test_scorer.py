"""Offline tests for the scoring core. Run: py -3.14 -m pytest -q
(or just: py -3.14 tests/test_scorer.py)
"""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from congress_suspicious.schema import Trade
from congress_suspicious.scorer import ScoreConfig, score_member, flag_trade


# --- fake providers (no network) ---------------------------------------
SECTORS = {"LMT": "Defense", "RTX": "Defense", "NVDA": "Technology", "JPM": "Financials"}
EARNINGS = {"NVDA": [date(2024, 2, 21)], "JPM": [date(2024, 1, 12)]}


def sector_of(t):
    return SECTORS.get(t)


def earnings_dates(t):
    return EARNINGS.get(t, [])


def make(ticker, tx_type="Purchase", txd=None, asset_type="Stock", desc=""):
    return Trade(
        member="Test Member", chamber="house", ticker=ticker,
        asset_description=desc or ticker, tx_type=tx_type, amount="$15,001 - $50,000",
        transaction_date=txd, disclosure_date=None, asset_type=asset_type,
    )


def test_committee_overlap_alone_is_not_suspicious():
    """One flag must NOT cross the 2+ bar."""
    t = make("LMT", txd=date(2024, 6, 1))  # defense sector overlap only
    flags = flag_trade(t, sector_of=sector_of, earnings_dates=earnings_dates,
                       member_sectors={"Defense"}, config=ScoreConfig())
    assert flags == ["committee_overlap"]
    assert len(flags) < 2  # not suspicious on its own


def test_overlap_plus_earnings_timing_is_suspicious():
    """Defense stock + bought 10 days before earnings = 2 flags = suspicious."""
    t = make("NVDA", txd=date(2024, 2, 14))  # 7 days before 2/21 earnings
    flags = flag_trade(t, sector_of=sector_of, earnings_dates=earnings_dates,
                       member_sectors={"Technology"}, config=ScoreConfig())
    assert set(flags) == {"committee_overlap", "earnings_timing"}
    assert len(flags) >= 2


def test_option_plus_overlap_is_suspicious():
    t = make("LMT", asset_type="Stock Option", desc="LMT call option",
             txd=date(2024, 6, 1))
    flags = flag_trade(t, sector_of=sector_of, earnings_dates=earnings_dates,
                       member_sectors={"Defense"}, config=ScoreConfig())
    assert set(flags) == {"committee_overlap", "leverage"}


def test_earnings_window_is_respected():
    """A trade 60 days before earnings should NOT trip the timing flag."""
    t = make("NVDA", txd=date(2023, 12, 1))  # way before 2/21
    flags = flag_trade(t, sector_of=sector_of, earnings_dates=earnings_dates,
                       member_sectors=set(), config=ScoreConfig())
    assert "earnings_timing" not in flags


def test_member_score_threshold_and_breakdown():
    trades = [
        make("NVDA", txd=date(2024, 2, 14)),   # overlap + timing  -> suspicious
        make("LMT", asset_type="Stock Option", desc="LMT put",
             txd=date(2024, 6, 1)),            # leverage (+overlap) -> suspicious
        make("KO", txd=date(2024, 5, 1)),      # unknown sector, no timing -> clean
        make("PG", txd=date(2024, 5, 1)),      # clean
        make("WMT", txd=date(2024, 5, 1)),     # clean
    ]
    s = score_member(
        "Test Member", trades,
        sector_of=sector_of, earnings_dates=earnings_dates,
        sectors_for_member=lambda m: {"Technology", "Defense"},
        config=ScoreConfig(flag_threshold=0.30, min_trades=5),
    )
    assert s.n_trades == 5
    assert s.n_suspicious == 2
    assert abs(s.suspicious_pct - 0.40) < 1e-9
    assert s.flagged is True            # 40% >= 30% threshold, and >= 5 trades
    assert s.enough_data is True
    assert s.flag_breakdown["committee_overlap"] >= 1


def test_thin_data_not_flagged_even_if_high_pct():
    """2 trades both suspicious = 100% but too little data to call it."""
    trades = [
        make("NVDA", txd=date(2024, 2, 14)),
        make("LMT", asset_type="Stock Option", desc="LMT call", txd=date(2024, 6, 1)),
    ]
    s = score_member(
        "Thin Member", trades,
        sector_of=sector_of, earnings_dates=earnings_dates,
        sectors_for_member=lambda m: {"Technology", "Defense"},
        config=ScoreConfig(min_trades=5),
    )
    assert s.suspicious_pct == 1.0
    assert s.enough_data is False
    assert s.flagged is False  # guarded by min_trades


if __name__ == "__main__":
    # allow running without pytest installed
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
        passed += 1
    print(f"\n{passed}/{len(fns)} passed")
