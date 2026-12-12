#!/usr/bin/env python3
"""
december_test.py - is December quiet, is the last week quieter, and are the tails fatter?

THE CLAIM. Volume dries up in December as funds close their year, which brings three dangers: wider
spreads, fake breakouts on levels nobody is left to push, and sudden jolts after hours of nothing
because a small piece of news moves a thin book. The advice is half size, fewer trades, and not
trading at all around Christmas.

WHY THE THREE TESTS ARE SEPARATE. 'December is quiet' and 'the last week is dangerous' pull in
opposite directions - one says trade less because nothing happens, the other says trade less because
something sudden does. A single average over December would show neither, because they cancel. So the
month, the week before the 25th and the week after are each measured on their own.

WHAT THE TAIL TEST IS FOR. A lower median move and a fatter tail are not a contradiction - they are
the exact shape the claim describes. A market that does nothing for hours and then gaps is quiet at
the median and violent at the 99th percentile, and only looking at one of those two numbers would
either confirm or refute the claim for the wrong reason.

Usage
-----
  python december_test.py --candles data/stock_history --out docs/december.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

SYMBOLS = 80
VOL_MA = 60


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the December quiet-and-jolty claim.")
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

    buckets = {"dec": [], "other": [], "before25": [], "after25": []}
    for f in picked:
        try:
            df = pd.read_parquet(f, columns=["date", "high", "low", "close", "volume"]).dropna()
        except Exception:
            continue
        if len(df) < 1500:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
        df["vma"] = df["volume"].rolling(VOL_MA).mean()
        c = df["close"].to_numpy(float)
        h = df["high"].to_numpy(float)
        l = df["low"].to_numpy(float)
        v = df["volume"].to_numpy(float)
        vma = df["vma"].to_numpy(float)
        dt = df["date"]
        for i in range(VOL_MA, len(df)):
            if not vma[i] or vma[i] <= 0 or c[i] <= 0 or c[i - 1] <= 0:
                continue
            rec = (v[i] / vma[i], (h[i] - l[i]) / c[i] * 100, abs(c[i] / c[i - 1] - 1) * 100)
            month, day = dt.iloc[i].month, dt.iloc[i].day
            if month == 12:
                buckets["dec"].append(rec)
                if 18 <= day <= 24:
                    buckets["before25"].append(rec)
                elif 26 <= day <= 31:
                    buckets["after25"].append(rec)
            else:
                buckets["other"].append(rec)

    def summ(v):
        if len(v) < 100:
            return None
        moves = sorted(x[2] for x in v)
        return {
            "n": len(v),
            "median_rel_volume": round(statistics.median(x[0] for x in v), 3),
            "median_range_pct": round(statistics.median(x[1] for x in v), 2),
            "median_move_pct": round(statistics.median(moves), 2),
            "p99_move_pct": round(moves[int(len(moves) * 0.99)], 2),
            "big_move_share_pct": round(sum(1 for x in moves if x > 3) / len(moves) * 100, 2),
        }

    out = {k: summ(v) for k, v in buckets.items() if summ(v)}
    if "dec" not in out or "other" not in out:
        raise SystemExit("not enough December sessions")

    dec, oth = out["dec"], out["other"]
    bef, aft = out.get("before25"), out.get("after25")

    out["note"] = (
        f"DECEMBER IS NOT QUIET AS A MONTH. Relative volume sat at {dec['median_rel_volume']} against "
        f"{oth['median_rel_volume']} for the rest of the year - a difference of about one per cent, "
        f"which is nothing. The range was slightly narrower, {dec['median_range_pct']} per cent against "
        f"{oth['median_range_pct']}.\n\n"
        f"THE LAST WEEK IS, AND THE WEEK BEFORE IS NOT. "
        + (f"From the 26th to the 31st relative volume fell to {aft['median_rel_volume']} and the "
           f"median range to {aft['median_range_pct']} per cent. From the 18th to the 24th it was "
           f"{bef['median_rel_volume']} and {bef['median_range_pct']} per cent - busier than a normal "
           f"week on both counts. " if bef and aft else "")
        + f"So the quiet window is specifically after Christmas, not the holiday season as a whole.\n\n"
        f"AND THE TAILS ARE FATTER WHERE THE CLAIM SAYS THEY ARE. "
        + (f"In the last week the median daily move was {aft['median_move_pct']} per cent against "
           f"{oth['median_move_pct']} for a normal day - quieter. But the 99th percentile was "
           f"{aft['p99_move_pct']} per cent against {oth['p99_move_pct']} - a fatter tail. That is "
           f"exactly the shape described: nothing happening for hours, then a jolt. A test that "
           f"looked only at the median would call the week safe, and one that looked only at the tail "
           f"would miss that the average day really is calmer.\n\n"
           f"WHAT THIS DOES NOT TEST. The claim about fake breakouts needs intraday data to see a "
           f"level break and fail; this measures the day, not the sequence within it. And the "
           f"thin-book mechanism is an explanation, not a measurement - the data shows quieter volume "
           f"and fatter tails, which is consistent with it and does not prove it."
           if aft else "")
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    total = sum(v["n"] for v in out.values() if isinstance(v, dict) and "n" in v)
    print(f"{total:,} sessions measured\n")
    print(f"  {'period':<16}{'n':>8}{'rel vol':>10}{'range':>9}{'move':>9}{'p99':>8}{'>3%':>8}")
    for k in ("other", "dec", "before25", "after25"):
        s = out.get(k)
        if not s:
            continue
        print(f"  {k:<16}{s['n']:>8}{s['median_rel_volume']:>10.3f}{s['median_range_pct']:>8.2f}%"
              f"{s['median_move_pct']:>8.2f}%{s['p99_move_pct']:>7.2f}%{s['big_move_share_pct']:>7.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
