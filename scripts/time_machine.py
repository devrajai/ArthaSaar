#!/usr/bin/env python3
"""
time_machine.py - replay a planned trade thousands of times before you take it.

ADAPTED FROM THE DAY TRADER SKILL (github.com/Jakeschincariol/day-trader-skill, MIT,
Copyright (c) 2026 Jake Schincariol). The original replays the rest of an intraday session from
5-minute bars fetched from Yahoo. This version replays a multi-day trade from the daily bars this
repo already holds for 3,000 Indian symbols, because:

  - Yahoo rate-limits and returns 429 from a datacenter address, so the original cannot fetch.
  - There is no 5-minute NSE history in this repo, only daily.
  - Seven years of local daily bars is a better pool than sixty days of borrowed intraday.

THE METHOD IS THE SAME, and it is sound:
  1. For every past bar, record how it moved relative to the previous close:
     open/prev, high/prev, low/prev, close/prev.
  2. Start a replay at the entry price and walk forward. For each step, pick one past bar at random
     from the pool and scale it to the current price.
  3. A stop is checked before a target inside the same bar, so a bar that touches both counts as the
     stop. That is the conservative call and the original makes it too.
  4. Repeat thousands of times. The share that hit the target first is the honest odds of the plan,
     before costs and before slippage.

WHAT THIS IS NOT. It is not a forecast, and it is not a backtest of a strategy. It answers one
narrow question: given how this stock has actually moved day to day, how often would this particular
entry/stop/target combination have worked? Nothing here places an order or recommends a trade.

Usage
-----
  python time_machine.py --symbol RELIANCE --entry 1400 --stop 1350 --target 1500
  python time_machine.py --symbol TCS --entry 3200 --stop 3100 --target 3450 --days 20 --replays 20000
  python time_machine.py --symbol INFY --entry 1500 --stop 1450 --target 1620 --json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

DATA = Path("data/stock_history")


def load_bars(symbol: str, data_dir: Path = DATA) -> list[dict]:
    """Daily OHLCV for a symbol, oldest first. Accepts RELIANCE, RELIANCE.NS or RELIANCE_NS."""
    s = str(symbol).upper().replace(".NS", "").replace("_NS", "").replace(".BO", "")
    p = data_dir / f"{s}_NS.parquet"
    if not p.exists():
        raise SystemExit(f"no data for {s}: {p} does not exist")
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas is required: pip install pandas pyarrow")
    df = pd.read_parquet(p)
    need = {"date", "open", "high", "low", "close"}
    if not need.issubset(df.columns):
        raise SystemExit(f"{p} is missing columns: {need - set(df.columns)}")
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    return df.to_dict("records")


def build_pool(bars: list[dict]) -> list[tuple]:
    """Each bar as a ratio to the previous close.

    A ratio pool rather than a price pool, because the replay starts from whatever entry price the
    plan uses. A bar that opened 1.01x the prior close and closed 0.98x carries the same shape at
    1,400 rupees as at 140.
    """
    pool = []
    for i in range(1, len(bars)):
        prev = float(bars[i - 1]["close"])
        if prev <= 0:
            continue
        o, h, l, c = (float(bars[i][k]) for k in ("open", "high", "low", "close"))
        if min(o, h, l, c) <= 0:
            continue
        pool.append((o / prev, h / prev, l / prev, c / prev))
    return pool


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """A 95 per cent interval for a proportion, good at small counts.

    A point estimate from ten thousand replays looks precise and is not: the replays resample only
    the bars the stock actually has, so the uncertainty is in the pool, not in the replay count.
    Wilson rather than the normal approximation because at 9 per cent the normal interval runs below
    zero and reads as a negative probability.
    """
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, centre - half) * 100, min(1.0, centre + half) * 100)


def block_pool(pool, block: int = 3):
    """Consecutive runs of bars, so a replay keeps short-term momentum and follow-through.

    Single-bar resampling destroys the relationship between one day and the next: it can produce a
    +6 per cent day followed by a -6 per cent day as easily as two +6 per cent days, which real
    markets do not do at equal rates. Resampling runs of three keeps some of that structure.
    """
    if block <= 1 or len(pool) < block:
        return [(b,) for b in pool]
    return [tuple(pool[i:i + block]) for i in range(len(pool) - block + 1)]


def replay(pool, entry, stop, target, days, rng):
    """One path. Returns (outcome, r_multiple)."""
    price = entry
    risk = entry - stop
    if risk <= 0:
        return "bad", 0.0
    steps = 0
    while steps < days:
        chunk = pool[rng.randrange(len(pool))]
        # a plain pool is a list of bars; block_pool wraps each bar in a one-tuple. Accept both so a
        # caller that forgets to block still works rather than failing on an unpack.
        if chunk and isinstance(chunk[0], (int, float)):
            chunk = (chunk,)
        # THE CHECKS HAVE TO BE INSIDE THE PER-BAR LOOP. They sat outside it, one indent to the left,
        # which caused three separate errors at once: only the LAST bar of a block was tested, so a
        # stop hit on bar one or two of a three-bar block was missed; every bar in the block was
        # scaled from the same starting price instead of chaining; and `price = close` never ran
        # inside the loop, so the block never advanced the path. The page builder checks each bar,
        # which is why the CLI and the published numbers could disagree.
        for (o_r, h_r, l_r, c_r) in chunk:
            if steps >= days:
                break
            steps += 1
            o = price * o_r
            hi = price * h_r
            lo = price * l_r
            close = price * c_r
            # stop before target, and the open is checked first because a gap through the stop is a
            # worse fill than an intraday touch
            if o <= stop:
                return "stop", -1.0
            if o >= target:
                return "target", (target - entry) / risk
            if lo <= stop:
                return "stop", -1.0
            if hi >= target:
                return "target", (target - entry) / risk
            price = close
    return "neither", (price - entry) / risk


def main() -> int:
    ap = argparse.ArgumentParser(description="Replay a planned trade against this stock's own history.")
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--entry", type=float, required=True)
    ap.add_argument("--stop", type=float, required=True)
    ap.add_argument("--target", type=float, required=True)
    ap.add_argument("--days", type=int, default=10, help="How many sessions the trade may run (default 10)")
    ap.add_argument("--replays", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=19)
    ap.add_argument("--block", type=int, default=3, help="Bars per resampled block (1 = independent)")
    ap.add_argument("--pool", default="", help="Path to a bars folder, if not the default")
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    data_dir = Path(args.data)

    if args.entry <= args.stop:
        raise SystemExit("entry must be above stop for a long trade")
    if args.target <= args.entry:
        raise SystemExit("target must be above entry for a long trade")

    bars = load_bars(args.symbol, data_dir)
    single = build_pool(bars)
    if len(single) < 60:
        raise SystemExit(f"only {len(single)} usable bars for {args.symbol} - too few to replay")
    pool = block_pool(single, args.block)

    rng = random.Random(args.seed)
    outs, rs = [], []
    for _ in range(args.replays):
        o, r = replay(pool, args.entry, args.stop, args.target, args.days, rng)
        outs.append(o)
        rs.append(r)

    n = len(outs)
    tgt = outs.count("target") / n * 100
    stp = outs.count("stop") / n * 100
    nei = outs.count("neither") / n * 100
    risk = args.entry - args.stop
    reward = args.target - args.entry
    r_mult = reward / risk if risk else 0

    decided = outs.count("target") + outs.count("stop")
    breakeven = (1 / (1 + r_mult) * 100) if r_mult > 0 else 0
    edge = (tgt / (decided / n * 100) * 100) - breakeven if decided else 0

    rs_sorted = sorted(rs)
    med = statistics.median(rs_sorted)
    p10 = rs_sorted[int(0.10 * n)]
    p90 = rs_sorted[int(0.90 * n)]

    result = {
        "symbol": args.symbol.upper().replace(".NS", ""),
        "bars_in_pool": len(pool),
        "history_from": str(bars[0]["date"])[:10],
        "history_to": str(bars[-1]["date"])[:10],
        "entry": args.entry, "stop": args.stop, "target": args.target,
        "days": args.days, "replays": args.replays,
        "target_pct": round(tgt, 2), "stop_pct": round(stp, 2), "neither_pct": round(nei, 2),
        "target_ci95": [round(x, 1) for x in wilson(outs.count("target"), n)],
        "stop_ci95": [round(x, 1) for x in wilson(outs.count("stop"), n)],
        "block": args.block, "bars_resampled": len(single),
        "r_multiple_at_target": round(r_mult, 2),
        "breakeven_needed_pct": round(breakeven, 2),
        "edge_pct": round(edge, 2),
        "median_r": round(med, 2), "r_p10": round(p10, 2), "r_p90": round(p90, 2),
    }

    if args.json:
        print(json.dumps(result, indent=2))
        return 0

    print(f"{result['symbol']}  {result['history_from']} to {result['history_to']}  "
          f"({result['bars_in_pool']:,} bars in the pool)")
    print(f"plan: entry {args.entry:,.2f}  stop {args.stop:,.2f}  target {args.target:,.2f}  "
          f"risk 1R = {risk:,.2f}  reward = {r_mult:.2f}R  horizon {args.days} sessions")
    print(f"{args.replays:,} replays, resampling blocks of {args.block} from {len(single):,} bars")
    print()
    tl, th = wilson(outs.count("target"), n)
    sl, sh = wilson(outs.count("stop"), n)
    print(f"  target hit first   {tgt:5.1f}%   (95% CI {tl:.1f} to {th:.1f})")
    print(f"  stop hit first     {stp:5.1f}%   (95% CI {sl:.1f} to {sh:.1f})")
    print(f"  neither            {nei:5.1f}%   (still open at the horizon)")
    print()
    print(f"  at {r_mult:.2f}R you need {breakeven:.1f}% of decided trades just to break even.")
    if decided:
        won = tgt / (decided / n * 100) * 100
        print(f"  this plan won {won:.1f}% of decided trades  ->  edge {edge:+.1f} points")
    print(f"  median outcome {med:+.2f}R   (10th {p10:+.2f}R to 90th {p90:+.2f}R)")
    print()
    print("Resampled from this stock's own daily bars. Not a forecast, not a backtest of a strategy,")
    print("and it excludes brokerage, taxes and slippage. Nothing here is advice.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
