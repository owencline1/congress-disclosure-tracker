"""Trade-data sources. Right now: FMP stable congressional feeds (free tier).

The rest of the package only knows about `Trade` objects, so swapping or
adding a source later (Apify, a scraper, the frozen snapshot) means writing one
class here and nothing else changes.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from .schema import Trade, from_fmp

_CACHE = Path(__file__).resolve().parents[1] / "data" / "cache"
_FMP_BASE = "https://financialmodelingprep.com/stable"


class FMPSource:
    """Pulls House + Senate disclosures from FMP's stable `*-latest` feeds.

    FREE-TIER REALITY (measured June 2026):
      * Only page 0 is allowed (page>=1 -> HTTP 402).
      * A `limit` param is capped at 20 — BUT omitting it returns 100 rows.
      * `*-trades?name=` (per-member) is paid-only.
    So free tier = the 100 most-recent disclosures per chamber (~last year).
    Set `paid=True` (and bump `max_pages`) once on a plan that allows paging.

    Responses are cached per (chamber, page) for `cache_ttl_hours` so repeated
    runs in a day don't eat the 250-request free-tier budget.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        paid: bool = False,
        max_pages: int = 40,
        cache_ttl_hours: int = 12,
    ) -> None:
        self.api_key = api_key or os.environ.get("FMP_API_KEY", "")
        if not self.api_key:
            raise RuntimeError("No FMP_API_KEY (set it in .env or the environment).")
        self.paid = paid
        # Free tier is hard-capped to a single page; only paginate when paid.
        self.max_pages = max_pages if paid else 1
        self.cache_ttl_seconds = cache_ttl_hours * 3600
        _CACHE.mkdir(parents=True, exist_ok=True)

    def _get(self, endpoint: str, page: int) -> list[dict]:
        cache_file = _CACHE / f"fmp_{endpoint}_p{page}.json"
        if cache_file.exists():
            age = time.time() - cache_file.stat().st_mtime
            if age < self.cache_ttl_seconds:
                return json.loads(cache_file.read_text(encoding="utf-8"))

        # Omit `limit` on the free tier (the param is capped at 20; omitting it
        # yields 100). Only send `page` when paging is actually allowed.
        q = {"apikey": self.api_key}
        if self.paid:
            q["page"] = page
        url = f"{_FMP_BASE}/{endpoint}?{urllib.parse.urlencode(q)}"
        with urllib.request.urlopen(url, timeout=30) as r:
            data = json.loads(r.read())
        if not isinstance(data, list):
            # FMP returns {"Error Message": ...} on auth/tier problems
            raise RuntimeError(f"FMP {endpoint} error: {data}")
        cache_file.write_text(json.dumps(data), encoding="utf-8")
        return data

    def _pull_chamber(self, endpoint: str, chamber: str) -> list[Trade]:
        trades: list[Trade] = []
        for page in range(self.max_pages):
            rows = self._get(endpoint, page)
            if not rows:
                break
            trades.extend(from_fmp(row, chamber) for row in rows)
            if not self.paid or len(rows) < 100:
                break  # free tier: one page only; paid: stop on a short page
        return trades

    def fetch_all(self) -> list[Trade]:
        return (
            self._pull_chamber("senate-latest", "senate")
            + self._pull_chamber("house-latest", "house")
        )


def group_by_member(trades: list[Trade]) -> "dict[str, list[Trade]]":
    out: "dict[str, list[Trade]]" = defaultdict(list)
    for t in trades:
        if t.member:
            out[t.member].append(t)
    return dict(out)


def filter_since(trades: list[Trade], since: date) -> list[Trade]:
    """Keep trades on/after `since` (by transaction date)."""
    return [t for t in trades if t.transaction_date and t.transaction_date >= since]
