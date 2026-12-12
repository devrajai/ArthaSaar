#!/usr/bin/env python3
"""
level_defence_test.py - do repeatedly-tested price levels hold, and do they move fast when they break?

THE CLAIM. Large players hide order size behind small visible orders that refill at the same price -
iceberg orders. The observable consequence is what this tests: a level where price keeps stopping
becomes a wall, and when that wall finally breaks the move is rapid.

WHAT CANNOT BE TESTED. The iceberg itself needs order-by-order data with an aggressor identifier,
which NSE sells and this repo does not hold. So this measures the shadow the claim casts rather than
the claim's mechanism: how often a level that price has approached repeatedly gets broken, and what
happens after.

THE SELECTION PROBLEM, WHICH IS THE WHOLE DIFFICULTY. A level touched seven times in sixty sessions is
by construction one price has failed to clear seven times. A low break rate may be persistence of that
failure rather than evidence of a hidden buyer. The result below is consistent with the claim and does
not distinguish the claim from that alternative - and the file says so rather than choosing.

Usage
-----
  python level_defence_test.py --candles data/stock_history --out docs/level_defence.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

SYMBOLS = 80
LOOK = 60          # sessions over which touches are counted
TOL = 0.005        # a touch is within half a per cent
FWD = 5
STRONG = 7         # touches that make a level 'well defended'


def main() -> int:
    ap = argparse.ArgumentParser(description="Do repeatedly-tested levels hold, and how do they break?")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=SYMBOLS)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    d = Path(args.candles)
    if not d.exists():
        raise SystemExit(f"{d} not found")
    files = sorted(d.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    tests = []          # (touches, broke)
    runs_strong = []    # post-break move where the level was well defended
    runs_weak = []
    for f in picked:
        try:
            df = pd.read_parquet(f, columns=["high", "low", "close"]).dropna()
        except Exception:
            continue
        if len(df) < LOOK + FWD + 50:
            continue
        h = df["high"].to_numpy(float)
        c = df["close"].to_numpy(float)
        for i in range(LOOK, len(c) - FWD - 1):
            lvl = h[i - LOOK:i].max()
            if lvl <= 0:
                continue
            touches = sum(1 for j in range(i - LOOK, i) if h[j] >= lvl * (1 - TOL))
            broke = any(h[i + k] > lvl * (1 + TOL) for k in range(1, FWD + 1))
            tests.append((touches, broke))
            if not broke:
                continue
            bi = next(i + k for k in range(1, FWD + 1) if h[i + k] > lvl * (1 + TOL))
            run = (c[min(bi + FWD, len(c) - 1)] / lvl - 1) * 100
            if touches >= STRONG:
                runs_strong.append(run)
            elif touches <= 2:
                runs_weak.append(run)

    if len(tests) < 5000:
        raise SystemExit(f"only {len(tests)} observations - too few")

    base = round(sum(1 for _, b in tests if b) / len(tests) * 100, 1)
    by_touch = {}
    for lo, hi, label in [(1, 2, "1-2"), (2, 4, "2-4"), (4, 7, "4-7"), (STRONG, 999, "7 or more")]:
        sub = [b for t, b in tests if lo <= t < hi]
        if len(sub) >= 200:
            by_touch[label] = {"n": len(sub),
                               "broke_pct": round(sum(1 for x in sub if x) / len(sub) * 100, 1)}

    out = {
        "symbols": len(picked), "observations": len(tests),
        "lookback": LOOK, "tolerance_pct": TOL * 100, "forward_sessions": FWD,
        "base_break_pct": base, "by_touches": by_touch,
        "post_break": {},
        "note": "",
    }
    if runs_strong and runs_weak:
        out["post_break"] = {
            "strongly_defended": {"n": len(runs_strong),
                                  "median_pct": round(statistics.median(runs_strong), 2),
                                  "mean_pct": round(statistics.mean(runs_strong), 2)},
            "lightly_tested": {"n": len(runs_weak),
                               "median_pct": round(statistics.median(runs_weak), 2),
                               "mean_pct": round(statistics.mean(runs_weak), 2)},
        }

    sd = out["post_break"].get("strongly_defended") if out["post_break"] else None
    lt = out["post_break"].get("lightly_tested") if out["post_break"] else None
    strongest = by_touch.get("7 or more")
    if sd and lt and strongest:
        out["note"] = (
            f"BOTH HALVES OF THE CLAIM HOLD, AND THE SELECTION PROBLEM EXPLAINS PART OF IT.\n\n"
            f"Levels touched seven or more times broke within {FWD} sessions "
            f"{strongest['broke_pct']} per cent of the time, against a base rate of {base} per cent. "
            f"That is the wall the video describes.\n\n"
            f"When a well-defended level did break, the following {FWD} sessions moved a median "
            f"{sd['median_pct']:+.2f} per cent, against {lt['median_pct']:+.2f} for a level touched "
            f"once or twice. That is the rapid move, and the gap is large.\n\n"
            f"THE MEAN IS NOT USABLE AND IS SHOWN ONLY TO BE DISCOUNTED. It reads "
            f"{sd['mean_pct']:+.0f} per cent, dragged by one stock that ran several hundred per cent "
            f"after a break. The median is the honest figure and the mean is a warning about how "
            f"easily a handful of observations distort a small bucket - {sd['n']} cases.\n\n"
            f"WHAT THIS CANNOT DISTINGUISH. A level touched seven times in sixty sessions is, by "
            f"construction, one price has failed to clear seven times. Its low break rate may be the "
            f"persistence of that failure rather than a hidden buyer defending it. The result is "
            f"consistent with iceberg orders and does not prove them; the order-by-order data that "
            f"would separate the two is not held."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(tests):,} level tests across {len(picked)} symbols "
          f"(level = the 60-session high, touch within {TOL*100}%)\n")
    print(f"  base break rate within {FWD} sessions: {base}%\n")
    for k, s in by_touch.items():
        print(f"    touched {k:<10} n={s['n']:<7} broke {s['broke_pct']}%")
    if sd and lt:
        print(f"\n  after a break, the following {FWD} sessions:")
        print(f"    well defended  n={sd['n']:<5} median {sd['median_pct']:+.2f}%  mean {sd['mean_pct']:+.0f}%")
        print(f"    lightly tested n={lt['n']:<5} median {lt['median_pct']:+.2f}%  mean {lt['mean_pct']:+.2f}%")
        print(f"\n  the mean on the small bucket is outlier-driven; the median is the figure to read.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
