"""Wires every provider into the scorer and produces the rankings the MCP
server (and CLI) expose. This is the one place the pieces meet.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

from .committees import CommitteeIndex
from .schema import Trade
from .scorer import MemberScore, ScoreConfig, rank_members, score_member
from .sectors import MarketData
from .sources import FMPSource, group_by_member
from .store import TradeStore


@dataclass
class Pipeline:
    config: ScoreConfig
    source: FMPSource
    market: MarketData
    committees: CommitteeIndex
    store: Optional[TradeStore] = None
    _trades: Optional[list] = None

    @classmethod
    def build(
        cls,
        config: Optional[ScoreConfig] = None,
        *,
        paid: bool = False,
        accumulate: bool = True,
    ) -> "Pipeline":
        load_dotenv()
        cfg = config or ScoreConfig(
            earnings_window_days=int(os.environ.get("EARNINGS_WINDOW_DAYS", 14)),
            flag_threshold=float(os.environ.get("FLAG_THRESHOLD", 0.30)),
            min_trades=int(os.environ.get("MIN_TRADES", 5)),
        )
        return cls(
            config=cfg,
            source=FMPSource(paid=paid),
            market=MarketData(),
            committees=CommitteeIndex().load(),
            store=TradeStore() if accumulate else None,
        )

    def refresh(self) -> dict:
        """Pull the live latest-disclosure window and merge it into the store.
        This is what a scheduled job (e.g. daily Hermes cron) should call to
        grow the dataset over time. Returns how many trades were newly added.
        """
        if self.store is None:
            raise RuntimeError("Pipeline built with accumulate=False; no store.")
        live = self.source.fetch_all()
        added = self.store.merge(live)
        self.store.save()
        self.market.warm(t.ticker for t in live if t.ticker)
        self._trades = None  # force re-read on next access
        return {"added": added, **self.store.stats()}

    def trades(self) -> list:
        if self._trades is None:
            if self.store is not None:
                if len(self.store) == 0:
                    self.refresh()  # seed an empty store on first use
                self._trades = self.store.all_trades()
            else:
                self._trades = self.source.fetch_all()
            # warm market-data cache once for every ticker we'll touch
            self.market.warm(t.ticker for t in self._trades if t.ticker)
        return self._trades

    def _providers(self):
        return dict(
            sector_of=self.market.sector_of,
            earnings_dates=self.market.earnings_dates,
            sectors_for_member=self.committees.sectors_for_member,
            config=self.config,
        )

    def rank(self) -> list:
        by_member = group_by_member(self.trades())
        return rank_members(by_member, **self._providers())

    def late_filing_ranking(self) -> list:
        """Members ranked by STOCK Act late filings (>45 days tx->disclosure).

        This is the tool's one OBJECTIVE, verifiable signal — a filing is
        provably late or it isn't — unlike the inferential suspicion score.
        Returns dicts so it's directly serializable by the MCP server / CLI.
        """
        by_member = group_by_member(self.trades())
        rows = []
        for m, ts in by_member.items():
            eq = [t for t in ts if t.is_tradeable_equity]
            late = [t for t in eq if t.is_late_filing]
            if not eq:
                continue
            lags = [t.filing_lag_days for t in eq if t.filing_lag_days is not None]
            rows.append({
                "member": m,
                "chamber": ts[0].chamber,
                "n_trades": len(eq),
                "n_late": len(late),
                "late_pct": round(len(late) / len(eq), 3),
                "max_lag_days": max(lags) if lags else None,
            })
        rows.sort(key=lambda r: (r["n_late"], r["late_pct"]), reverse=True)
        return rows

    def score_one(self, member: str) -> Optional[MemberScore]:
        by_member = group_by_member(self.trades())
        # tolerant match: exact, else case-insensitive substring
        key = next(
            (m for m in by_member if m.lower() == member.lower()),
            next((m for m in by_member if member.lower() in m.lower()), None),
        )
        if key is None:
            return None
        return score_member(key, by_member[key], **self._providers())

    def suspicious_trades(self, member: str) -> list:
        """The actual flagged trades behind a member's score, for inspection."""
        s = self.score_one(member)
        if s is None:
            return []
        by_member = group_by_member(self.trades())
        key = next((m for m in by_member if m.lower() == member.lower()),
                   next((m for m in by_member if member.lower() in m.lower()), None))
        flagged = []
        for t in by_member[key]:
            if t.is_tradeable_equity and len(t.flags) >= self.config.min_flags_suspicious:
                flagged.append(t)
        return flagged
