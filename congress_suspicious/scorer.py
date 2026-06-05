"""The scoring logic: per-trade flags -> 2+ rule -> per-member share.

Design decisions locked with the user:
  * A trade is "suspicious" only if it trips >= 2 of the flag rules (the 2+
    rule). Any-one-flag was rejected as too noisy.
  * Flag rules (v1):
      F1 committee_overlap  - traded in a sector the member's committee oversees
      F2 earnings_timing    - traded within N days before an earnings report
      F3 leverage           - the position is an option / derivative
  * Abnormal post-trade RETURN is deliberately NOT a flag. It rewards luck,
    not information (the year's top "earner" just held NVDA-heavy ETFs).
    We expose it as context only, never as a suspicion flag.
  * Late filing (STOCK Act 45-day rule) is tracked SEPARATELY as a compliance
    signal, not blended into the suspicion share.

Providers are injected so this module needs no network and is unit-testable:
  sector_of(ticker)      -> Optional[str]
  earnings_dates(ticker) -> list[date]
  sectors_for_member(member) -> set[str]
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable, Iterable, Optional

from .schema import Trade

SectorOf = Callable[[str], Optional[str]]
EarningsDates = Callable[[str], "list[date]"]
SectorsForMember = Callable[[str], "set[str]"]


@dataclass
class ScoreConfig:
    earnings_window_days: int = 14   # "before an earnings report" window for F2
    min_flags_suspicious: int = 2    # the 2+ rule
    flag_threshold: float = 0.30     # member flagged if >= 30% of trades suspicious
    min_trades: int = 5              # below this, % is too noisy to report a verdict


@dataclass
class MemberScore:
    member: str
    n_trades: int                 # tradeable-equity trades considered
    n_suspicious: int
    suspicious_pct: float         # n_suspicious / n_trades
    flagged: bool                 # suspicious_pct >= threshold AND enough trades
    enough_data: bool             # n_trades >= min_trades
    n_late_filings: int           # separate compliance signal
    flag_breakdown: dict          # {"committee_overlap": x, "earnings_timing": y, ...}

    def as_dict(self) -> dict:
        return {
            "member": self.member,
            # NOTE: this is the share of trades matching red-flag patterns,
            # NOT a probability of wrongdoing. Label accordingly downstream.
            "suspicious_pct": round(self.suspicious_pct, 3),
            "n_trades": self.n_trades,
            "n_suspicious": self.n_suspicious,
            "flagged": self.flagged,
            "enough_data": self.enough_data,
            "n_late_filings": self.n_late_filings,
            "flag_breakdown": self.flag_breakdown,
        }


def flag_trade(
    trade: Trade,
    *,
    sector_of: SectorOf,
    earnings_dates: EarningsDates,
    member_sectors: "set[str]",
    config: ScoreConfig,
) -> list[str]:
    """Return the list of flag names this trade trips. Mutates trade.flags too."""
    flags: list[str] = []

    # F1 committee-sector overlap
    if trade.ticker and member_sectors:
        sec = sector_of(trade.ticker)
        if sec and sec in member_sectors:
            flags.append("committee_overlap")

    # F2 earnings timing: trade lands within `window` days *before* an earnings date.
    # NOTE: measured at ~16.6% on real data vs ~15.5% expected by chance — i.e.
    # near-zero lift as written (no direction/magnitude check). See DISCLAIMER.md.
    if trade.ticker and trade.transaction_date:
        window = config.earnings_window_days
        for ed in earnings_dates(trade.ticker):
            delta = (ed - trade.transaction_date).days
            if 0 <= delta <= window:
                flags.append("earnings_timing")
                break

    # F3 leverage / options
    if trade.is_option:
        flags.append("leverage")

    trade.flags = flags
    return flags


def score_member(
    member: str,
    trades: Iterable[Trade],
    *,
    sector_of: SectorOf,
    earnings_dates: EarningsDates,
    sectors_for_member: SectorsForMember,
    config: Optional[ScoreConfig] = None,
) -> MemberScore:
    config = config or ScoreConfig()
    member_sectors = sectors_for_member(member) or set()

    considered = [t for t in trades if t.is_tradeable_equity]
    n_suspicious = 0
    n_late = 0
    breakdown = {"committee_overlap": 0, "earnings_timing": 0, "leverage": 0}

    for t in considered:
        flags = flag_trade(
            t,
            sector_of=sector_of,
            earnings_dates=earnings_dates,
            member_sectors=member_sectors,
            config=config,
        )
        for f in flags:
            breakdown[f] = breakdown.get(f, 0) + 1
        if len(flags) >= config.min_flags_suspicious:
            n_suspicious += 1
        if t.is_late_filing:
            n_late += 1

    n = len(considered)
    pct = (n_suspicious / n) if n else 0.0
    enough = n >= config.min_trades
    return MemberScore(
        member=member,
        n_trades=n,
        n_suspicious=n_suspicious,
        suspicious_pct=pct,
        flagged=enough and pct >= config.flag_threshold,
        enough_data=enough,
        n_late_filings=n_late,
        flag_breakdown=breakdown,
    )


def rank_members(
    trades_by_member: "dict[str, list[Trade]]",
    *,
    sector_of: SectorOf,
    earnings_dates: EarningsDates,
    sectors_for_member: SectorsForMember,
    config: Optional[ScoreConfig] = None,
) -> "list[MemberScore]":
    scores = [
        score_member(
            m, ts,
            sector_of=sector_of,
            earnings_dates=earnings_dates,
            sectors_for_member=sectors_for_member,
            config=config,
        )
        for m, ts in trades_by_member.items()
    ]
    # Members with enough data first, then by suspicious share.
    scores.sort(key=lambda s: (s.enough_data, s.suspicious_pct), reverse=True)
    return scores
