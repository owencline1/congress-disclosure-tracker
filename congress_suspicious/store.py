"""Accumulating trade store.

The FMP free tier only shows the ~100 most-recent disclosures per chamber at any
moment. By merging each pull into a local, de-duplicated store, the dataset
*grows over time for free* — every run that catches a new disclosure before it
scrolls out of the latest-100 window keeps it permanently.

Honest limit: this only accumulates GOING FORWARD. It does not backfill history
you weren't already running to capture. To be useful it has to run regularly
(e.g. a daily Hermes cron calling `cli update`).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .schema import Trade, dedup_key, from_record, to_record

_DEFAULT = Path(__file__).resolve().parents[1] / "data" / "store" / "trades.json"


class TradeStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else _DEFAULT
        self._records: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                self._records = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                self._records = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._records), encoding="utf-8")

    def merge(self, trades: list[Trade]) -> int:
        """Add any unseen trades. Returns how many were newly added."""
        added = 0
        for t in trades:
            k = dedup_key(t)
            if k not in self._records:
                self._records[k] = to_record(t)
                added += 1
        return added

    def all_trades(self) -> list[Trade]:
        return [from_record(r) for r in self._records.values()]

    def __len__(self) -> int:
        return len(self._records)

    def stats(self) -> dict:
        trades = self.all_trades()
        dated = [t.transaction_date for t in trades if t.transaction_date]
        members = {t.member for t in trades if t.member}
        return {
            "total_trades": len(trades),
            "distinct_members": len(members),
            "earliest": min(dated).isoformat() if dated else None,
            "latest": max(dated).isoformat() if dated else None,
        }
