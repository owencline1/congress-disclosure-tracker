# Disclaimer — read before using or citing this tool

This project assigns a **"suspicious %"** to **named, living public officials**.
That number is easy to misread, so be precise about what it is and is not.

## What the score IS

The fraction of a member's **publicly disclosed** trades that trip mechanical
red-flag rules:

- the trade is in a market **sector their committee oversees**,
- it landed **within ~2 weeks of an earnings report**, and/or
- it was an **option / leveraged** position.

A trade is counted only if it trips **2 or more** of these.

## What the score is NOT

- It is **NOT** a probability that anyone committed insider trading, or any
  crime. Insider trading is a **legal finding** requiring proof that someone
  traded on **material, non-public information in breach of a duty** — which
  public disclosure data **cannot** establish.
- It is **NOT** validated. There is essentially no public ground truth (almost
  no sitting member has been convicted of trading on their own disclosures), so
  the tool's accuracy **cannot be measured**. It is a heuristic flagger, not a
  trained or tested classifier.
- The number is **sensitive to arbitrary choices** in this repo — especially
  the committee→sector mapping. Reasonable changes to that map move scores
  materially. Treat the figure as a lens, not a measurement.

## Measured on real data (June 2026, ~187 trades)

We checked how often each flag fires, to see whether it carries real signal:

- `earnings_timing` fired on **16.6%** of trades — essentially identical to the
  **~15.5% expected by pure chance** (a 14-day window inside a ~90-day earnings
  quarter). **On this sample it shows no detectable signal**; it is close to
  noise. So a "suspicious" trade is largely "committee overlap + a coin flip."
  Weight the suspicion score accordingly — and prefer the late-filing signal.
- `committee_overlap` fired on 12.8% (it discriminates, after the map was
  tightened), `leverage` on 2.1% (rare but objective).
- Only ~4% of trades trip the 2-flag bar; none trip all three.

This is exactly why the score is a lens, not a measurement.

## Known limitations

- Disclosures are delayed up to **45 days** (STOCK Act) — never real-time.
- Amounts are **dollar ranges**, not exact values.
- On the free data tier this only sees the **~100 most-recent disclosures per
  chamber**, so most of Congress is invisible and only recently-active traders
  are scorable.
- Spouse/dependent trades, blind trusts, and outside money managers look
  identical to self-directed trades in the data.

## How to use it responsibly

Treat outputs as **"trades that may be worth a closer look,"** never as an
accusation. The one objective signal here is the **late-filing count** (a
filing is provably late or it isn't); everything else is inference. If you
publish or repeat any output, carry this framing with it.
