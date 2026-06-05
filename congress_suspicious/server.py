"""MCP server exposing the suspicious-trading scorer.

Run standalone:  py -3.14 -m congress_suspicious.server
Register in an MCP client (Claude Code, Hermes, etc.) pointing at that command.

Every tool result carries a `_disclaimer` so a downstream model/user can't
mistake the score for an accusation: it is the share of a member's trades that
match red-flag patterns, not a probability of any crime.
"""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP

from .pipeline import Pipeline

mcp = FastMCP("congress-suspicious")

_DISCLAIMER = (
    "Score = share of this member's trades that match red-flag patterns "
    "(committee-sector overlap, earnings timing, options). It is NOT a "
    "probability of insider trading, which is a legal finding that disclosure "
    "data cannot establish. Free-tier data = ~100 most-recent disclosures per "
    "chamber (~last year), so only recently-active traders are scorable."
)

_pipeline: Optional[Pipeline] = None


def _p() -> Pipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = Pipeline.build()
        _pipeline.trades()  # prime trade + market-data caches once
    return _pipeline


@mcp.tool()
def rank_suspicious(limit: int = 20, scorable_only: bool = True) -> dict:
    """Rank members by the share of their trades that trip the red-flag rules.

    Args:
        limit: max members to return.
        scorable_only: if True, only members with >= MIN_TRADES (default 5).
    """
    ranked = _p().rank()
    if scorable_only:
        ranked = [s for s in ranked if s.enough_data]
    return {
        "_disclaimer": _DISCLAIMER,
        "results": [s.as_dict() for s in ranked[:limit]],
    }


@mcp.tool()
def score_member(name: str) -> dict:
    """Score a single member by name (tolerant of partial/last-name matches)."""
    s = _p().score_one(name)
    if s is None:
        return {"_disclaimer": _DISCLAIMER,
                "error": f"'{name}' not found in the recent-disclosure window."}
    return {"_disclaimer": _DISCLAIMER, "result": s.as_dict()}


@mcp.tool()
def member_flagged_trades(name: str) -> dict:
    """List the actual trades behind a member's score, with their flags + filing links."""
    trades = _p().suspicious_trades(name)
    return {
        "_disclaimer": _DISCLAIMER,
        "member": name,
        "flagged_trades": [
            {
                "ticker": t.ticker,
                "asset": t.asset_description,
                "type": t.tx_type,
                "amount": t.amount,
                "transaction_date": t.transaction_date.isoformat() if t.transaction_date else None,
                "flags": t.flags,
                "late_filing": t.is_late_filing,
                "ptr_link": t.ptr_link,
            }
            for t in trades
        ],
    }


@mcp.tool()
def rank_late_filings(limit: int = 20) -> dict:
    """Rank members by STOCK Act late filings — the one OBJECTIVE signal here.

    A filing is provably late (>45 days from transaction to disclosure) or it
    isn't. Unlike the suspicion score, this is fact, not inference.
    """
    rows = _p().late_filing_ranking()
    rows = [r for r in rows if r["n_late"] > 0]
    return {"_disclaimer": _DISCLAIMER, "results": rows[:limit]}


@mcp.tool()
def update_store() -> dict:
    """Pull the latest disclosure window and merge it into the growing local
    store, so the dataset accumulates over time (free-tier workaround). Best run
    on a schedule. Returns count added + store stats."""
    return {"_disclaimer": _DISCLAIMER, **_p().refresh()}


@mcp.tool()
def list_active_traders() -> dict:
    """Show every member in the current data window and their trade count."""
    from .sources import group_by_member
    by = group_by_member(_p().trades())
    rows = sorted(
        (
            {"member": m,
             "chamber": ts[0].chamber,
             "n_trades": len([t for t in ts if t.is_tradeable_equity])}
            for m, ts in by.items()
        ),
        key=lambda r: r["n_trades"],
        reverse=True,
    )
    return {"_disclaimer": _DISCLAIMER, "members": rows}


if __name__ == "__main__":
    mcp.run()
