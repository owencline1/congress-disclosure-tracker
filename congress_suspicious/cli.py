"""Command-line entry point so you can use the tool without writing Python.

    py -3.14 -m congress_suspicious.cli rank
    py -3.14 -m congress_suspicious.cli score "Gottheimer"
    py -3.14 -m congress_suspicious.cli trades "Gottheimer"
    py -3.14 -m congress_suspicious.cli late
    py -3.14 -m congress_suspicious.cli members

Reminder printed on every run: the score is the share of a member's trades that
match red-flag patterns, NOT a probability of insider trading.
"""

from __future__ import annotations

import argparse
import sys

_NOTE = (
    "NOTE: 'suspicious %' = share of trades matching red-flag patterns "
    "(committee overlap / earnings timing / options), NOT a probability of any "
    "crime. Free-tier data = ~100 most-recent disclosures per chamber.\n"
)


def _pipeline():
    from .pipeline import Pipeline
    p = Pipeline.build()
    p.trades()
    return p


def cmd_rank(args) -> None:
    p = _pipeline()
    ranked = p.rank()
    if not args.all:
        ranked = [s for s in ranked if s.enough_data]
    print(f"{'MEMBER':24} {'SUSP%':>6} {'TRADES':>8} {'FLAG':>5} {'LATE':>5}")
    print("-" * 52)
    for s in ranked[: args.limit]:
        print(f"{s.member[:24]:24} {s.suspicious_pct*100:5.1f}% "
              f"{str(s.n_suspicious)+'/'+str(s.n_trades):>8} "
              f"{'YES' if s.flagged else '-':>5} {s.n_late_filings:>5}")


def cmd_score(args) -> None:
    p = _pipeline()
    s = p.score_one(args.name)
    if s is None:
        print(f"'{args.name}' not in the current data window. Try 'members'.")
        return
    d = s.as_dict()
    print(f"{d['member']}")
    print(f"  suspicious: {d['suspicious_pct']*100:.1f}%  ({d['n_suspicious']}/{d['n_trades']} trades)")
    print(f"  flagged:    {d['flagged']}   (>= {p.config.flag_threshold*100:.0f}% and >= {p.config.min_trades} trades)")
    print(f"  late filings: {d['n_late_filings']}")
    print(f"  flag counts:  {d['flag_breakdown']}")


def cmd_trades(args) -> None:
    p = _pipeline()
    flagged = p.suspicious_trades(args.name)
    if not flagged:
        print(f"No flagged trades for '{args.name}' (not found, or none tripped 2+ flags).")
        return
    print(f"Flagged trades for {args.name}:")
    for t in flagged:
        td = t.transaction_date.isoformat() if t.transaction_date else "?"
        print(f"  {td}  {t.ticker:6} {t.tx_type:14} {t.amount:22} {t.flags}")


def cmd_late(args) -> None:
    p = _pipeline()
    rows = [r for r in p.late_filing_ranking() if r["n_late"] > 0]
    print("STOCK Act late filings (objective signal):")
    print(f"{'MEMBER':24} {'LATE':>5} {'/TRADES':>8} {'MAXLAG':>7}")
    print("-" * 47)
    for r in rows[: args.limit]:
        print(f"{r['member'][:24]:24} {r['n_late']:>5} {str(r['n_trades']):>8} "
              f"{str(r['max_lag_days'] or '-'):>7}")


def cmd_update(args) -> None:
    from .pipeline import Pipeline
    p = Pipeline.build(accumulate=True)
    before = len(p.store)
    result = p.refresh()
    print(f"Pulled latest disclosures; added {result['added']} new "
          f"(store: {before} -> {result['total_trades']} trades, "
          f"{result['distinct_members']} members, "
          f"{result['earliest']} -> {result['latest']}).")


def cmd_members(args) -> None:
    from .sources import group_by_member
    p = _pipeline()
    by = group_by_member(p.trades())
    rows = sorted(
        ((m, ts[0].chamber, len([t for t in ts if t.is_tradeable_equity]))
         for m, ts in by.items()),
        key=lambda r: r[2], reverse=True,
    )
    print(f"{len(rows)} members in the current window:")
    for m, ch, n in rows:
        print(f"  {m[:28]:28} {ch:7} {n:>3} trades")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="congress-suspicious", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("rank", help="rank members by suspicious share")
    r.add_argument("--limit", type=int, default=20)
    r.add_argument("--all", action="store_true", help="include thin-data members")
    r.set_defaults(func=cmd_rank)

    s = sub.add_parser("score", help="score one member")
    s.add_argument("name")
    s.set_defaults(func=cmd_score)

    t = sub.add_parser("trades", help="show a member's flagged trades")
    t.add_argument("name")
    t.set_defaults(func=cmd_trades)

    la = sub.add_parser("late", help="rank by STOCK Act late filings")
    la.add_argument("--limit", type=int, default=20)
    la.set_defaults(func=cmd_late)

    sub.add_parser("members", help="list members in the data window").set_defaults(func=cmd_members)

    sub.add_parser("update", help="pull latest disclosures into the growing store").set_defaults(func=cmd_update)

    args = parser.parse_args(argv)
    sys.stderr.write(_NOTE)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
