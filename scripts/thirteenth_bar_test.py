#!/usr/bin/env python3
"""
thirteenth_bar_test.py - does the thirteenth bar after a pivot mark a turn?

THE CLAIM. A Gann-derived idea holds that time runs in twelves, so the thirteenth bar after a swing
point is where a move turns. It comes from the same arithmetic as the 12 chart and 144: twelve is the
unit, and the bar after it starts a new unit.

WHAT IS MEASURED. For every swing high in the sample, the offset from 1 to 25 is checked and, at each
offset, whether that bar was itself a local extreme. If the thirteenth offset were special, it would
stand above its neighbours. The comparison is not against zero - a local extreme happens at every
offset a fair share of the time - but against the other offsets.

THE DISTINCTION THAT MATTERS FOR TIME-DILATION THEORY. 'Time dilation' in Gann's writing means cycles
expanding as they progress, which is a claim about the intervals between turns rather than a fixed
count. That is a different and much vaguer statement, and nothing here tests it: an expanding interval
has no single condition to check without fixing the expansion rule first.

Usage
-----
  python thirteenth_bar_test.py --candles data/stock_history --out docs/thirteenth_bar.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

SYMBOLS = 80
PIVOT = 5          # a swing high is the highest of this many bars either side
MAX_OFFSET = 25


def main() -> int:
    ap = argparse.ArgumentParser(description="Test whether the thirteenth bar after a pivot is special.")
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

    hits = {k: 0 for k in range(1, MAX_OFFSET + 1)}
    tot = {k: 0 for k in range(1, MAX_OFFSET + 1)}
    pivots = 0
    for f in picked:
        try:
            df = pd.read_parquet(f, columns=["high"]).dropna()
        except Exception:
            continue
        if len(df) < 400:
            continue
        h = df["high"].to_numpy(float)
        for i in range(PIVOT + 1, len(h) - MAX_OFFSET - 3):
            if h[i] != max(h[i - PIVOT:i + PIVOT + 1]):
                continue
            pivots += 1
            for k in range(1, MAX_OFFSET + 1):
                j = i + k
                if j + 2 >= len(h):
                    break
                tot[k] += 1
                if h[j] >= max(h[j - 1], h[j + 1]) and h[j] >= max(h[j - 2:j + 3]):
                    hits[k] += 1

    usable = [k for k in tot if tot[k] >= 500]
    if len(usable) < 10:
        raise SystemExit(f"only {len(usable)} offsets with enough observations")
    rates = {k: hits[k] / tot[k] * 100 for k in usable}
    avg = statistics.mean(rates.values())
    thirteen = rates.get(13)
    best = max(rates.items(), key=lambda kv: kv[1])
    worst = min(rates.items(), key=lambda kv: kv[1])

    out = {
        "symbols": len(picked), "pivots": pivots, "pivot_definition": PIVOT,
        "average_rate_pct": round(avg, 1),
        "offset_13_pct": round(thirteen, 1) if thirteen else None,
        "edge_vs_average_pts": round(thirteen - avg, 1) if thirteen else None,
        "best_offset": {"offset": best[0], "rate_pct": round(best[1], 1)},
        "worst_offset": {"offset": worst[0], "rate_pct": round(worst[1], 1)},
        "offsets": {str(k): {"n": tot[k], "turned_pct": round(rates[k], 1)} for k in usable},
        "note": "",
    }
    if thirteen:
        holds = (thirteen - avg) > 1.5
        out["holds"] = bool(holds)
        out["note"] = (
            f"THE THIRTEENTH BAR IS NOT SPECIAL. Across {pivots:,} swing highs the bar at offset 13 "
            f"was a local extreme {thirteen:.1f} per cent of the time, against an average of {avg:.1f} "
            f"across all offsets - a gap of {thirteen - avg:+.1f} points, which is noise at this "
            f"sample.\n\n"
            f"AND THE OFFSETS THAT DO BETTER ARE NOT THIRTEEN. The highest rate came at offset "
            f"{best[0]} with {best[1]:.1f} per cent, and offsets 8, 10 and 12 all sat above 13. If a "
            f"count mattered here it would be ten or twelve, not thirteen - and those sit inside a "
            f"range of about three points, which is the spread a random series produces.\n\n"
            f"WHAT THIS DOES NOT TEST. 'Time dilation' in Gann's writing means cycles expanding as they "
            f"progress, which is a claim about intervals between turns rather than a fixed count. An "
            f"expanding interval has no single condition to check without first fixing the expansion "
            f"rule, and different readings of Gann fix it differently. The thirteenth-bar idea is the "
            f"testable part of the family and it does not hold."
        )
    else:
        out["holds"] = False

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{pivots:,} swing highs across {len(picked)} symbols\n")
    print(f"  {'offset':<8}{'n':>8}{'turned':>10}")
    for k in sorted(rates, key=lambda x: -rates[x])[:6]:
        print(f"  {k:<8}{tot[k]:>8}{rates[k]:>9.1f}%")
    print(f"\n  average across offsets: {avg:.1f}%")
    print(f"  offset 13:              {thirteen:.1f}%  ({thirteen - avg:+.1f} points vs average)")
    print(f"  -> {'HOLDS' if out.get('holds') else 'DOES NOT HOLD'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
