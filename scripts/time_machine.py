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


def replay(pool, entry, stop, target, days, rng):
    """One path. Returns (outcome, r_multiple)."""
    price = entry
    risk = entry - stop
    if risk <= 0:
        return "bad", 0.0
    for _ in range(days):
        o_r, h_r, l_r, c_r = pool[rng.randrange(len(pool))]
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
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    data_dir = Path(args.data)

    if args.entry <= args.stop:
        raise SystemExit("entry must be above stop for a long trade")
    if args.target <= args.entry:
        raise SystemExit("target must be above entry for a long trade")

    bars = load_bars(args.symbol, data_dir)
    pool = build_pool(bars)
    if len(pool) < 60:
        raise SystemExit(f"only {len(pool)} usable bars for {args.symbol} - too few to replay")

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
    print(f"{args.replays:,} replays")
    print()
    print(f"  target hit first   {tgt:5.1f}%")
    print(f"  stop hit first     {stp:5.1f}%")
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
