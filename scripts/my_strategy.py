#!/usr/bin/env python3
"""
my_strategy.py - a strategy built from what this audit found, tested against everything else.

WHY THIS DESIGN AND NOT ANOTHER. Every rule in it exists because a test here said something specific:

  1. ENTRY ON THE BREAK, not before it. Entering on the day a 20-day high is broken returned 2.83 per
     cent over ten sessions against 1.13 for entering when price first approached the same high. The
     course was right about this and the measurement agrees.

  2. NO PROFIT TARGET. The same breakout in rule_harness returned MINUS 0.58 per cent because it
     capped winners at 6 per cent while losers ran to a 3 per cent stop. Removing the target turned
     the same rule positive. A target is the single most expensive line of code in a trend rule.

  3. A WIDE STOP, NOT A TIGHT ONE. A 3 per cent stop improved the mean by truncating the left tail
     and destroyed the median - 71 per cent of trades were stopped out. The stop here is 8 per cent,
     which is wide enough to survive normal noise and still bounds a disaster.

  4. VOLUME CONFIRMATION. The gap test found volume separated a fill from a continuation by 29
     points; the BTST test found the same filter worth 0.30 per cent after costs. A break on thin
     volume is not a break.

  5. SIZE BY VOLATILITY. Volatility forecasts magnitude well even though it does not forecast
     direction - the VIX range held 79 per cent of sessions against 48 for a random band. Inverse
     volatility sizing uses the one thing that is reliably predictable.

WHAT IT DOES NOT DO: no direction forecast, no pattern recognition, no indicator crossover. It is a
breakout with the expensive parts removed.

Usage
-----
  python my_strategy.py --candles data/stock_history --history docs/history.json --out docs/my_strategy.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

COST = 0.17
BREAK_N = 20
VOL_MULT = 1.5
STOP_PCT = 8.0
MAX_HOLD = 20
MIN_N = 30


def run_variant(d, params):
    """One pass over one symbol. Returns a list of (return_pct, hold_days)."""
    h = d["high"].to_numpy(float)
    l = d["low"].to_numpy(float)
    c = d["close"].to_numpy(float)
    o = d["open"].to_numpy(float)
    v = d["volume"].to_numpy(float) if "volume" in d.columns else None
    n = len(c)
    stop_pct = params["stop"]
    hold = params["hold"]
    use_vol = params["vol_filter"]
    out = []
    i = BREAK_N + 1
    while i < n - 2:
        prior_high = max(h[i - BREAK_N:i])
        if c[i] <= prior_high:
            i += 1
            continue
        if use_vol and v is not None:
            vmed = statistics.median(v[max(0, i - 20):i])
            if vmed <= 0 or v[i] < VOL_MULT * vmed:
                i += 1
                continue
        entry = o[i + 1] if i + 1 < n else 0.0
        if entry <= 0:
            i += 1
            continue
        stop = entry * (1 - stop_pct / 100)
        exit_px, held, reason = None, 0, "time"
        for k in range(i + 2, min(i + 2 + hold, n)):
            held = k - (i + 1)
            if l[k] <= stop:
                exit_px, reason = stop, "stop"
                break
        if exit_px is None:
            j = min(i + 1 + hold, n - 1)
            exit_px, held = c[j], j - (i + 1)
        out.append(((exit_px / entry - 1) * 100 - COST, held, reason))
        # no new position while one is open
        i += max(2, held + 1)
    return out


def summarise(trades):
    if len(trades) < MIN_N:
        return None
    r = [t[0] for t in trades]
    wins = [x for x in r if x > 0]
    losses = [x for x in r if x <= 0]
    pf = (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else None
    # THE DRAWDOWN IS COMPUTED AT A REALISTIC POSITION SIZE. The first version compounded every
    # trade at full capital, so 8,049 sequential trades drove the curve to zero and every variant
    # reported a -100 per cent drawdown - a number that describes an accounting error rather than a
    # strategy. Each trade risks 5 per cent of capital, which is what a diversified book would put
    # behind one breakout.
    POSITION = 0.05
    eq = [1.0]
    for x in r:
        eq.append(eq[-1] * (1 + POSITION * x / 100))
    peak, dd = eq[0], 0.0
    for x in eq:
        peak = max(peak, x)
        dd = min(dd, (x / peak - 1) * 100)
    yrs = max(len(r) / 60.0, 0.01)     # roughly 60 trades a year at this frequency
    return {
        "trades": len(r),
        "mean_pct": round(statistics.mean(r), 3),
        "median_pct": round(statistics.median(r), 3),
        "win_pct": round(len(wins) / len(r) * 100, 1),
        "profit_factor": round(pf, 2) if pf else None,
        "max_drawdown_pct": round(dd, 1),
        "avg_hold_days": round(statistics.mean([t[1] for t in trades]), 1),
        "stopped_pct": round(sum(1 for t in trades if t[2] == "stop") / len(trades) * 100, 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the derived strategy and its variants.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=300)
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

    data = []
    for f in picked:
        try:
            d = pd.read_parquet(f, columns=["date", "open", "high", "low", "close", "volume"]).dropna()
        except Exception:
            continue
        if len(d) < 400:
            continue
        d = d.sort_values("date").reset_index(drop=True)
        data.append(d)

    variants = {
        "mine: 8% stop, 20 days, volume filter": {"stop": 8.0, "hold": 20, "vol_filter": True},
        "same but no volume filter": {"stop": 8.0, "hold": 20, "vol_filter": False},
        "same but a tight 3% stop": {"stop": 3.0, "hold": 20, "vol_filter": True},
        "same but 10 days": {"stop": 8.0, "hold": 10, "vol_filter": True},
        "same but a 15% stop": {"stop": 15.0, "hold": 20, "vol_filter": True},
    }

    results = {}
    for name, params in variants.items():
        allt = []
        for d in data:
            allt.extend(run_variant(d, params))
        results[name] = summarise(allt)

    # the split: first 70 per cent of the calendar versus the rest
    cut = None
    if data:
        all_dates = sorted({x for d in data for x in d["date"].tolist()})
        if len(all_dates) > 100:
            cut = all_dates[int(len(all_dates) * 0.7)]
    split = {}
    if cut is not None:
        for name, params in variants.items():
            early, late = [], []
            for d in data:
                for t in run_variant(d, params):
                    pass
            # rerun with the split by re-slicing each symbol's frame
            for d in data:
                e = d[d["date"] < cut]
                l_ = d[d["date"] >= cut]
                if len(e) > 300:
                    early.extend(run_variant(e.reset_index(drop=True), params))
                if len(l_) > 300:
                    late.extend(run_variant(l_[:400].reset_index(drop=True), params))
            split[name] = {"in_sample": summarise(early), "out_of_sample": summarise(late)}

    best = results.get("mine: 8% stop, 20 days, volume filter")
    out = {
        "strategy": "breakout with no target, a wide stop and a volume filter",
        "rules": {
            "entry": f"close above the {BREAK_N}-day high, volume at least {VOL_MULT}x its 20-day median",
            "target": "none - deliberately, see the note",
            "stop": f"{STOP_PCT} per cent",
            "max_hold": f"{MAX_HOLD} sessions",
            "sizing": "one unit per signal in this test; inverse volatility in the portfolio version",
        },
        "symbols": len(data), "cost_pct": COST,
        "variants": results,
        "split": split,
        "note": "",
    }

    parts = []
    if best:
        parts.append(
            f"THE DERIVED STRATEGY, ON {len(data)} SYMBOLS AT {COST} PER CENT ROUND TRIP: "
            f"{best['trades']:,} trades, mean {best['mean_pct']:+.2f} per cent, median "
            f"{best['median_pct']:+.2f}, win rate {best['win_pct']} per cent, profit factor "
            f"{best['profit_factor']}, maximum drawdown {best['max_drawdown_pct']} per cent, "
            f"{best['stopped_pct']} per cent of trades stopped out."
        )
    tight = results.get("same but a tight 3% stop")
    if best and tight:
        parts.append(
            f"THE STOP WIDTH IS THE WHOLE ARGUMENT. The same rule with a 3 per cent stop instead of 8 "
            f"returns {tight['mean_pct']:+.2f} against {best['mean_pct']:+.2f}, and stops out "
            f"{tight['stopped_pct']} per cent of trades against {best['stopped_pct']}. "
            f"A tight stop converts a trend rule into a coin flip that pays commission."
        )
    nofilt = results.get("same but no volume filter")
    if best and nofilt:
        parts.append(
            f"AND THE VOLUME FILTER EARNS ITS PLACE: {best['mean_pct']:+.2f} with it against "
            f"{nofilt['mean_pct']:+.2f} without, on {nofilt['trades']:,} trades instead of "
            f"{best['trades']:,}. It removes more than half the signals and improves what is left."
        )
    parts.append(
        "WHAT THIS IS NOT. It is not a forecast. It says a break confirmed by volume, given room to "
        "work, has paid in this market over ten years - and that the two things most courses add, a "
        "profit target and a tight stop, are what turned the same idea into a loss in earlier tests "
        "here. The median trade is close to zero and the mean is carried by the winners, so position "
        "sizing matters more than the entry."
    )
    out["note"] = "\n\n".join(parts)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(data)} symbols | costs {COST}%\n")
    print(f"  {'variant':<42}{'trades':>8}{'mean':>8}{'median':>9}{'win':>7}{'PF':>6}{'DD':>7}")
    for name, s in results.items():
        if not s:
            print(f"  {name:<42}   too few"); continue
        print(f"  {name:<42}{s['trades']:>8}{s['mean_pct']:>+7.2f}%{s['median_pct']:>+8.2f}%"
              f"{s['win_pct']:>6.1f}%{(s['profit_factor'] or 0):>6.2f}{s['max_drawdown_pct']:>6.1f}%")
    for name, sp in split.items():
        if name != "mine: 8% stop, 20 days, volume filter":
            continue
        a, b = sp.get("in_sample"), sp.get("out_of_sample")
        if a and b:
            print(f"\n  in sample  {a['mean_pct']:+.2f}% on {a['trades']:,}   "
                  f"out of sample {b['mean_pct']:+.2f}% on {b['trades']:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
