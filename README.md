# congress-disclosure-tracker

A learning project that tracks U.S. congressional stock-trade disclosures and
exposes them through an **MCP server** and a **CLI**. It does two things:

1. **Disclosure & late-filing tracking (the reliable part).** Pulls members'
   trades and surfaces objective **STOCK Act late filings** — a filing is
   provably late (>45 days) or it isn't.
2. **Experimental anomaly flags (the honest-but-weak part).** A heuristic
   "suspicion" score over committee-sector overlap, earnings timing, and
   options use. I **measured this against chance and it barely beats it** — the
   earnings flag is statistically noise. It's kept as a transparent experiment,
   not a finding.

> ⚠️ **This is not an insider-trading detector.** Insider trading is a *legal*
> finding requiring proof of trading on material non-public information —
> something disclosure data cannot establish. The "suspicion" score is the
> share of trades tripping mechanical rules, nothing more. **Read
> [DISCLAIMER.md](DISCLAIMER.md)** for the measured limitations before trusting
> any number here.

## The experimental flags

A trade is "flagged" only if it trips **2 or more** of these (one alone is too
noisy — and see DISCLAIMER.md for how little signal these carry):

| Flag | Meaning |
|------|---------|
| `committee_overlap` | traded in a sector the member's committee oversees |
| `earnings_timing`   | traded within N days before an earnings report |
| `leverage`          | the position is an option / derivative |

Deliberately **not** a flag:
- **Post-trade return** — rewards luck, not information. Shown as context only.
- **Late filing** (STOCK Act 45-day rule) — tracked *separately* as the one
  objective, verifiable signal (see the `late` command).

A member is **flagged** when their suspicious share ≥ `FLAG_THRESHOLD` (default
0.30) **and** they have ≥ `MIN_TRADES` trades (default 10) — below that the
percentage is too noisy to mean anything.

## Quick start

```bash
py -3.14 -m pip install -r requirements.txt
cp .env.example .env          # add your FREE FMP key (financialmodelingprep.com)
py -3.14 -m pytest -q          # offline tests for the scoring core
```

### CLI

```bash
py -3.14 -m congress_suspicious.cli members          # who's in the data window
py -3.14 -m congress_suspicious.cli rank             # rank by suspicious %
py -3.14 -m congress_suspicious.cli score "Gottheimer"
py -3.14 -m congress_suspicious.cli trades "Gottheimer"   # the actual flagged trades
py -3.14 -m congress_suspicious.cli late             # STOCK Act late filings (objective)
py -3.14 -m congress_suspicious.cli update           # pull latest into the growing store
```

### Growing the dataset over time (free)

The free tier only shows the ~100 most-recent disclosures per chamber *right
now*. `update` merges each pull into a local, de-duplicated store
(`data/store/trades.json`, git-ignored), so the dataset **accumulates going
forward** — run it on a schedule and the history grows for $0:

```bash
# e.g. a daily cron / Hermes job:
py -3.14 -m congress_suspicious.cli update
```

All scoring commands read from the store once it exists. Caveats: it only
captures data from when you *start* running it (no backfill), and because FMP
provides no per-trade ID, dedup is by content — two truly-identical disclosure
lines in the same filing collapse to one (rare).

### MCP server

```bash
py -3.14 -m congress_suspicious.server
# register with an MCP client, e.g. Claude Code:
#   claude mcp add congress-suspicious -- py -3.14 -m congress_suspicious.server
```

Tools: `rank_suspicious`, `score_member`, `member_flagged_trades`,
`rank_late_filings`, `update_store`, `list_active_traders`.

## Data source & its limits

Trades come from **FMP's free tier** (`stable/senate-latest`, `stable/house-latest`).
Measured reality of the free tier: **page-0 only, no per-name query**, so it
returns the **~100 most-recent disclosures per chamber (~last year)**. Most of
Congress is therefore invisible; only recently-active traders are scorable.
`FMPSource(paid=True)` unlocks pagination on a paid plan.

Committee membership: the free, current `unitedstates/congress-legislators`
data. Sector + earnings dates: `yfinance` (disk-cached). The committee→sector
map in `committees.py` is **deliberately tight and documented per line** — broad
mappings make the overlap flag fire on everything and stop discriminating.

## Layout

```
congress_suspicious/
  schema.py       normalized Trade + source adapters
  scorer.py       flag rules, 2+ rule, per-member share  (offline, unit-tested)
  committees.py   member -> committees -> sectors  (documented, tight mapping)
  sources.py      FMP trade-data adapter (free-tier aware)
  sectors.py      ticker -> sector + earnings dates (yfinance, cached)
  store.py        accumulating, de-duplicated trade store (grows over time)
  pipeline.py     wires providers into the scorer
  server.py       MCP tools
  cli.py          command-line entry point
tests/            offline tests for the scorer
```

## Known limitations

See [DISCLAIMER.md](DISCLAIMER.md). In short: 45-day data delay, dollar-range
amounts, no ground truth to validate against, thin free-tier slice, and scores
that move with the (judgment-based) committee→sector map.

## Setup notes

- Your FMP key lives in `.env`, which is git-ignored — it will **not** be
  committed. Each user supplies their own free key.
- `data/cache/` (API + market-data caches) is also git-ignored.
