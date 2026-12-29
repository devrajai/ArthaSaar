#!/usr/bin/env python3
"""
build_gold_silver_ratio.py - the gold/silver ratio with its own ten-year history.

WHY. commodities.json carries the ratio for 60 sessions only (about three months), so the card
could say "86.5 today" and nothing about whether that is high or low. The repo already holds
ten years of gold and silver futures in data/macro/, so the ratio can be computed for every
session they share - 2,514 days.

WHAT IT WRITES  docs/gold_silver_ratio.json
  value, date, change_1w / 1m / 1y
  series  [[date, ratio], ...]  (two decimals)
  stats   min / max with their dates, median, mean, p10, p90, the percentile of today, n
  yearly  average, low and high of the ratio per calendar year

The ratio is gold close divided by silver close, both from the same futures file pair, so a
price gap between two sources never leaks in. It is a relative measure: a high ratio means
silver is cheap against gold, not that either metal is going up.

Usage: python3 scripts/build_gold_silver_ratio.py
"""
from __future__ import annotations

import datetime as dt
import json
import statistics
import sys
from pathlib import Path

GOLD = Path("data/macro/gold_futures.parquet")
SILVER = Path("data/macro/silver_futures.parquet")
OUT = Path("docs/gold_silver_ratio.json")


def main() -> int:
    try:
        import pandas as pd
    except ImportError:
        print("pandas not available")
        return 1
    if not GOLD.exists() or not SILVER.exists():
        print("gold or silver futures file missing")
        return 1

    g = pd.read_parquet(GOLD, columns=["date", "close"]).rename(columns={"close": "gold"})
    s = pd.read_parquet(SILVER, columns=["date", "close"]).rename(columns={"close": "silver"})
    m = g.merge(s, on="date", how="inner").dropna()
    m = m[(m["gold"] > 0) & (m["silver"] > 0)].sort_values("date")
    if m.empty:
        print("no overlapping sessions")
        return 1

    m["ratio"] = (m["gold"] / m["silver"]).round(2)
    series = [[str(r.date)[:10], float(r.ratio)] for r in m.itertuples(index=False)]

    vals = [x[1] for x in series]
    last_date, last = series[-1]

    def back(days: int):
        cut = (dt.date.fromisoformat(last_date) - dt.timedelta(days=days)).isoformat()
        for d, v in reversed(series):
            if d <= cut:
                return v
        return None

    def chg(days: int):
        b = back(days)
        return round((last / b - 1.0) * 100.0, 1) if b else None

    sv = sorted(vals)
    n = len(sv)

    def pct_at(p: float):
        return sv[min(n - 1, max(0, int(round(p * (n - 1)))))]

    lo = min(series, key=lambda x: x[1])
    hi = max(series, key=lambda x: x[1])
    below = sum(1 for v in vals if v <= last)

    yearly = {}
    for d, v in series:
        y = d[:4]
        yearly.setdefault(y, []).append(v)
    yrows = [{
        "year": y,
        "avg": round(statistics.mean(vs), 1),
        "low": round(min(vs), 1),
        "high": round(max(vs), 1),
        "n": len(vs),
    } for y, vs in sorted(yearly.items())]

    out = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": last_date,
        "value": last,
        "change_1w": chg(7),
        "change_1m": chg(31),
        "change_1y": chg(366),
        "series": series,
        "stats": {
            "n": n,
            "min": lo[1], "min_date": lo[0],
            "max": hi[1], "max_date": hi[0],
            "median": round(statistics.median(vals), 2),
            "mean": round(statistics.mean(vals), 2),
            "p10": round(pct_at(0.10), 1),
            "p90": round(pct_at(0.90), 1),
            "percentile": round(100.0 * below / n, 1),
        },
        "yearly": yrows,
        "note": (
            "Gold close divided by silver close, both from the same pair of futures files, one "
            "reading per session they share. A high ratio means an ounce of gold buys more silver - "
            "silver is cheap against gold. It is a relative measure and not a signal on either metal."
        ),
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"gold_silver_ratio.json: {n} sessions, {series[0][0]} to {last_date}, "
          f"value {last}, percentile {out['stats']['percentile']}, {OUT.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
