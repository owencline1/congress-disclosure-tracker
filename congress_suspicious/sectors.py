"""Market-data providers for the scorer: ticker -> sector (F1) and ticker ->
earnings dates (F2). Backed by yfinance, cached to disk because Yahoo is slow
and rate-limits hard.

Both functions are defensive: on any failure they return a neutral value
(None / []) so a flaky network degrades coverage rather than crashing a score.
yfinance's sector strings ("Technology", "Financial Services", "Industrials",
...) are the same vocabulary used in committees.py's mapping — keep them aligned.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Optional

_CACHE = Path(__file__).resolve().parents[1] / "data" / "cache"
_SECTOR_CACHE = _CACHE / "sectors.json"
_EARNINGS_CACHE = _CACHE / "earnings.json"


def _load(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save(path: Path, data: dict) -> None:
    _CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class MarketData:
    """Lazily-loaded, disk-cached sector + earnings lookups."""

    def __init__(self) -> None:
        self._sectors: dict[str, Optional[str]] = _load(_SECTOR_CACHE)
        self._earnings: dict[str, list[str]] = _load(_EARNINGS_CACHE)
        self._yf = None  # import lazily so offline tests never need yfinance

    def _yf_mod(self):
        if self._yf is None:
            import yfinance as yf
            self._yf = yf
        return self._yf

    def sector_of(self, ticker: str) -> Optional[str]:
        t = ticker.upper().strip()
        if t in self._sectors:                 # cached (incl. cached "miss" = None)
            return self._sectors[t]
        sector = None
        try:
            info = self._yf_mod().Ticker(t).info
            sector = info.get("sector") or None
        except Exception:
            sector = None
        self._sectors[t] = sector
        _save(_SECTOR_CACHE, self._sectors)
        return sector

    def earnings_dates(self, ticker: str) -> list:
        t = ticker.upper().strip()
        if t in self._earnings:
            return [date.fromisoformat(d) for d in self._earnings[t]]
        dates: list[str] = []
        try:
            df = self._yf_mod().Ticker(t).get_earnings_dates(limit=24)
            if df is not None and len(df):
                for idx in df.index:
                    try:
                        dates.append(idx.date().isoformat())
                    except Exception:
                        continue
        except Exception:
            dates = []
        self._earnings[t] = dates
        _save(_EARNINGS_CACHE, self._earnings)
        return [date.fromisoformat(d) for d in dates]

    def warm(self, tickers) -> None:
        """Pre-fetch a batch so scoring isn't interleaved with slow lookups."""
        for t in sorted({x.upper().strip() for x in tickers if x}):
            self.sector_of(t)
            self.earnings_dates(t)
