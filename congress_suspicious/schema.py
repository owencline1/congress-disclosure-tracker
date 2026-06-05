"""Normalized trade schema + parsing helpers.

Every data source (FMP, the frozen senate-stock-watcher dump, a future
scraper) gets adapted into this one shape so the scorer never has to care
where the data came from.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

# Disclosed amounts are RANGES, not exact values (a STOCK Act quirk). We keep
# the raw string and also a midpoint estimate for rough sizing — never treat
# the midpoint as real money.
_AMOUNT_MIDPOINTS = {
    "$1,001 - $15,000": 8000,
    "$15,001 - $50,000": 32500,
    "$50,001 - $100,000": 75000,
    "$100,001 - $250,000": 175000,
    "$250,001 - $500,000": 375000,
    "$500,001 - $1,000,000": 750000,
    "$1,000,001 - $5,000,000": 3000000,
    "$5,000,001 - $25,000,000": 15000000,
    "$25,000,001 - $50,000,000": 37500000,
    "$50,000,000 +": 50000000,
}


def amount_midpoint(amount: Optional[str]) -> Optional[int]:
    """Best-effort midpoint of a disclosed dollar range. None if unknown."""
    if not amount:
        return None
    return _AMOUNT_MIDPOINTS.get(amount.strip())


def parse_date(value) -> Optional[date]:
    """Accept the handful of date formats these filings show up in."""
    if value is None or value == "" or value == "--":
        return None
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


@dataclass
class Trade:
    """One disclosed transaction line, normalized."""

    member: str                       # "Ron L Wyden"
    chamber: str                      # "senate" | "house"
    ticker: Optional[str]             # "NVDA" (None for non-equity / blank filings)
    asset_description: str            # "NVIDIA Corporation"
    tx_type: str                      # "Purchase" | "Sale (Full)" | "Sale (Partial)" | ...
    amount: Optional[str]             # raw disclosed range string
    transaction_date: Optional[date]
    disclosure_date: Optional[date]   # when it was filed (None if source omits it)
    owner: Optional[str] = None       # "Self" | "Spouse" | "Joint" | ...
    asset_type: Optional[str] = None  # "Stock" | "Stock Option" | ...
    ptr_link: Optional[str] = None
    bioguide: Optional[str] = None    # filled in later by the committee matcher

    # populated by the scorer; kept on the object so callers can see *why*
    flags: list[str] = field(default_factory=list)

    @property
    def midpoint(self) -> Optional[int]:
        return amount_midpoint(self.amount)

    @property
    def is_purchase(self) -> bool:
        return "purchase" in self.tx_type.lower() or "buy" in self.tx_type.lower()

    @property
    def is_option(self) -> bool:
        """Leveraged/derivative position rather than plain buy-and-hold."""
        hay = " ".join(
            x for x in (self.asset_type, self.asset_description, self.tx_type) if x
        ).lower()
        return any(w in hay for w in ("option", " call", " put", "warrant", "future"))

    @property
    def is_tradeable_equity(self) -> bool:
        """Only score real security trades — skip blank lines, exchanges, etc."""
        if not self.ticker or self.ticker in ("--", "N/A", ""):
            return False
        t = (self.asset_type or "").lower()
        if t and not any(w in t for w in ("stock", "option", "etf", "equity", "fund")):
            return False
        return True

    @property
    def filing_lag_days(self) -> Optional[int]:
        if self.transaction_date and self.disclosure_date:
            return (self.disclosure_date - self.transaction_date).days
        return None

    @property
    def is_late_filing(self) -> bool:
        """STOCK Act requires filing within 45 days. Separate compliance flag."""
        lag = self.filing_lag_days
        return lag is not None and lag > 45


def from_senate_watcher(row: dict) -> Trade:
    """Adapt a senate-stock-watcher / efdsearch JSON row into a Trade."""
    return Trade(
        member=row.get("senator", "").strip(),
        chamber="senate",
        ticker=(row.get("ticker") or "").strip() or None,
        asset_description=row.get("asset_description", "").strip(),
        tx_type=row.get("type", "").strip(),
        amount=row.get("amount"),
        transaction_date=parse_date(row.get("transaction_date")),
        disclosure_date=parse_date(row.get("disclosure_date")),
        owner=row.get("owner"),
        asset_type=row.get("asset_type"),
        ptr_link=row.get("ptr_link"),
    )


def dedup_key(t: "Trade") -> str:
    """Stable identity for a trade across repeated pulls, so the accumulation
    store never double-counts a disclosure it has already seen.

    Includes disclosure_date: it's fixed per filing (so it's stable across
    pulls of the same trade) but differs between two separately-filed trades
    that otherwise share ticker/date/type/amount — which keeps us from
    wrongly collapsing genuinely distinct trades. FMP gives no per-trade ID,
    so two identical lines within the SAME filing still collapse (rare, and
    truly indistinguishable in the data).
    """
    td = t.transaction_date.isoformat() if t.transaction_date else ""
    dd = t.disclosure_date.isoformat() if t.disclosure_date else ""
    return "|".join([
        (t.member or "").strip().lower(),
        t.chamber,
        (t.ticker or "").strip().upper(),
        (t.asset_description or "").strip().lower(),
        td,
        dd,
        (t.tx_type or "").strip().lower(),
        (t.amount or "").strip(),
        (t.owner or "").strip().lower(),
    ])


def to_record(t: "Trade") -> dict:
    """Trade -> plain JSON-safe dict (dates as ISO strings; flags omitted —
    they're recomputed at score time)."""
    return {
        "member": t.member,
        "chamber": t.chamber,
        "ticker": t.ticker,
        "asset_description": t.asset_description,
        "tx_type": t.tx_type,
        "amount": t.amount,
        "transaction_date": t.transaction_date.isoformat() if t.transaction_date else None,
        "disclosure_date": t.disclosure_date.isoformat() if t.disclosure_date else None,
        "owner": t.owner,
        "asset_type": t.asset_type,
        "ptr_link": t.ptr_link,
    }


def from_record(d: dict) -> Trade:
    """Inverse of to_record()."""
    return Trade(
        member=d["member"],
        chamber=d["chamber"],
        ticker=d.get("ticker"),
        asset_description=d.get("asset_description", ""),
        tx_type=d.get("tx_type", ""),
        amount=d.get("amount"),
        transaction_date=parse_date(d.get("transaction_date")),
        disclosure_date=parse_date(d.get("disclosure_date")),
        owner=d.get("owner"),
        asset_type=d.get("asset_type"),
        ptr_link=d.get("ptr_link"),
    )


def from_fmp(row: dict, chamber: str) -> Trade:
    """Adapt an FMP stable/senate-latest or stable/house-latest row into a Trade.

    FMP gives first/last name separately (cleaner to match than the watcher
    format) and an ISO disclosureDate, so we get the filing lag for free.
    """
    first = (row.get("firstName") or "").strip()
    last = (row.get("lastName") or "").strip()
    member = (row.get("office") or f"{first} {last}").strip()
    return Trade(
        member=member,
        chamber=chamber,
        ticker=(row.get("symbol") or "").strip() or None,
        asset_description=(row.get("assetDescription") or "").strip(),
        tx_type=(row.get("type") or "").strip(),
        amount=row.get("amount"),
        transaction_date=parse_date(row.get("transactionDate")),
        disclosure_date=parse_date(row.get("disclosureDate")),
        owner=row.get("owner"),
        asset_type=row.get("assetType"),
        ptr_link=row.get("link"),
    )


def from_house_watcher(row: dict) -> Trade:
    """Adapt a house-stock-watcher JSON row into a Trade."""
    return Trade(
        member=row.get("representative", "").strip(),
        chamber="house",
        ticker=(row.get("ticker") or "").strip() or None,
        asset_description=row.get("asset_description", "").strip(),
        tx_type=row.get("type", "").strip(),
        amount=row.get("amount"),
        transaction_date=parse_date(row.get("transaction_date")),
        disclosure_date=parse_date(row.get("disclosure_date")),
        owner=row.get("owner"),
        asset_type=row.get("asset_type"),
        ptr_link=row.get("ptr_link"),
    )
