#!/usr/bin/env python3
"""
ghost_trader_claims_test.py - the two claims from a five-part free F&O course that were not already tested.

WHAT THE COURSE TEACHES, AND WHAT HAS ALREADY BEEN MEASURED HERE:
  accumulation then compression then breakout   TESTED as vol_contraction: -0.34 per cent out of
                                                sample, one year in ten positive. Fails.
  gap fill or continuation                      TESTED in gap_test: 75.8 per cent fill, and volume
                                                separates fill from continuation by 29 points.
  trendline drawn from gap pivots               not testable as stated - which swing counts is a
                                                judgement, and a rule that needs one is not a rule.
  Panchak dates                                 TESTED as the 27-Nakshatra audit: 0 of 27 survive.
  open interest quadrants                        TESTED: the claim is inverted.

THE TWO THAT ARE NEW, AND BOTH ARE STATED PRECISELY ENOUGH TO CHECK:

  1. THE MOTHER CANDLE. A large candle whose range contains the range of the candles around it, after
     which the move continues in the mother candle's direction. Tested as: today's high exceeds
     yesterday's high and today's low is below yesterday's low - an outside bar - and the close is in
     the upper or lower third of the bar. That is the mechanical reading of the idea.

  2. ENTER ON THE BREAKOUT, NOT BEFORE. The course says the premium gets stuck if you buy before the
     breakout, so enter as it happens. Tested as: a 20-day high break, entered on the break day versus
     entered on the day the price first comes within 1 per cent of the prior high - the "before" case.

Usage
-----
  python ghost_trader_claims_test.py --candles data/stock_history --out docs/ghost_trader_claims.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

COST = 0.17
FWD = 10
MIN_N = 100


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the mother candle and the breakout-timing claim.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=250)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    files = sorted(Path(args.candles).glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {args.candles}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    mother, base_all = [], []
    on_break, before_break = [], []

    for f in picked:
        try:
            d = pd.read_parquet(f, columns=["open", "high", "low", "close"]).dropna()
        except Exception:
            continue
        if len(d) < 400:
            continue
        d = d.reset_index(drop=True)
        h, l, c = d["high"].to_numpy(float), d["low"].to_numpy(float), d["close"].to_numpy(float)

        for i in range(25, len(d) - FWD):
            fwd = (c[i + FWD] / c[i] - 1) * 100
            base_all.append(fwd)

            # 1. the mother candle: an outside bar with the close in its outer third
            rng_bar = h[i] - l[i]
            if rng_bar > 0 and h[i] > h[i - 1] and l[i] < l[i - 1]:
                pos = (c[i] - l[i]) / rng_bar
                if pos >= 0.66:
                    mother.append(fwd)          # bullish mother: expect continuation up
                elif pos <= 0.34:
                    mother.append(-fwd)         # bearish mother: expect continuation down

            # 2. breakout timing: enter on the break versus just before it
            prior_high = max(h[i - 20:i])
            if c[i] > prior_high:
                on_break.append(fwd)
            elif prior_high > 0 and 0.99 * prior_high <= c[i] < prior_high:
                before_break.append(fwd)

    def s(v):
        if len(v) < MIN_N:
            return None
        return {"n": len(v), "mean_pct": round(statistics.mean(v), 3),
                "median_pct": round(statistics.median(v), 3),
                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1),
                "after_cost_pct": round(statistics.mean(v) - COST, 3)}

    base = s(base_all)
    m = s(mother)
    ob = s(on_break)
    bb = s(before_break)

    out = {
        "symbols": len(picked), "forward_sessions": FWD, "cost_pct": COST,
        "base": base,
        "mother_candle": m,
        "breakout_on_the_day": ob,
        "breakout_just_before": bb,
        "already_tested_elsewhere": {
            "accumulation_compression": "vol_contraction in rule_harness: -0.34% out of sample, "
                                        "1 of 10 years positive",
            "gap_theory": "gap_test: 75.8% fill, volume separates fill from continuation",
            "panchak_dates": "astro_calendar_test: 0 of 27 Nakshatras survive the correction",
            "open_interest": "oi_quadrant_test: the claim is inverted",
        },
        "note": "",
    }

    parts = []
    if m and base:
        edge = m["mean_pct"] - base["mean_pct"]
        parts.append(
            f"THE MOTHER CANDLE {'WORKS' if edge > 0.1 else 'DOES NOT WORK'} AS STATED. An outside bar "
            f"with the close in its outer third was followed by {m['mean_pct']:+.3f} per cent over "
            f"{FWD} sessions in the mother candle's direction, against a base rate of "
            f"{base['mean_pct']:+.3f} - an edge of {edge:+.3f} points on {m['n']:,} cases. After "
            f"{COST} per cent of cost that is {m['after_cost_pct']:+.3f}.")
    if ob and bb:
        gap = ob["mean_pct"] - bb["mean_pct"]
        parts.append(
            f"ENTER ON THE BREAKOUT, NOT BEFORE, IS {'RIGHT' if gap > 0 else 'WRONG'} ON THIS DATA. "
            f"Entering on the day of a 20-day high break returned {ob['mean_pct']:+.3f} per cent over "
            f"{FWD} sessions; entering when price first came within one per cent of the same high "
            f"returned {bb['mean_pct']:+.3f}. The difference is {gap:+.3f} points in favour of "
            f"{'waiting for the break' if gap > 0 else 'entering early'}.")
    parts.append(
        "WHAT THE COURSE TEACHES THAT HAS ALREADY BEEN MEASURED HERE, WITH THE RESULTS. Accumulation "
        "then compression then breakout was tested as a volatility-contraction rule: minus 0.34 per "
        "cent out of sample, positive in one year of ten. Gap theory was tested: 75.8 per cent of "
        "gap-up days fill, and volume separates a fill from a continuation by 29 points. Panchak dates "
        "fall inside the 27-Nakshatra audit where nothing survived. And the open-interest quadrants "
        "the course leans on are inverted in this data.\n\n"
        "ONE CLAIM CANNOT BE TESTED AS STATED. The trendline drawn from gap pivots needs a judgement "
        "about which swing counts, so two people drawing it on the same chart place it differently. A "
        "rule that needs that judgement is not a rule, and writing one would test the choice rather "
        "than the idea."
    )
    out["note"] = "\n\n".join(parts)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(picked)} symbols, {FWD}-session forward window, costs {COST}%\n")
    print(f"  {'test':<34}{'n':>9}{'mean':>9}{'up':>7}{'after cost':>12}")
    for lbl, v in [("base rate, any day", base), ("mother candle", m),
                   ("enter on the breakout", ob), ("enter just before", bb)]:
        if not v:
            print(f"  {lbl:<34}   too few"); continue
        print(f"  {lbl:<34}{v['n']:>9}{v['mean_pct']:>+8.3f}%{v['up_pct']:>6.1f}%{v['after_cost_pct']:>+11.3f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
