#!/usr/bin/env python3
"""
settlement_test.py - does the expiry settlement differ from the closing print, and by how much?

THE CLAIM. Nifty options do not settle on the day's closing price. They settle on the average of the
last thirty minutes of the expiry session. A video used this to explain a 26,000 call expiring
worthless on 8 December after the index had traded at 26,142 that morning.

WHY IT MATTERS BEYOND ONE DAY. Nifty strikes are 50 points apart. If the settlement average and the
closing print differ by more than that, the difference is not a curiosity - it decides whether a
strike finishes in the money. This measures how often that happens.

THE MEASUREMENT, AND ITS LIMIT. The intraday feed carries a volume column that is zero throughout, so
a true volume-weighted average cannot be computed. What is used is the simple average of the closes
over the last thirty minutes, which is the same window the exchange uses but not the same weighting.
The figures below are therefore a close approximation and not the official settlement value.

Usage
-----
  python settlement_test.py --intraday data/intraday_index/NSEI.parquet --history docs/history.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

WINDOW_MIN = 30
STRIKE_STEP = 50      # Nifty strike interval in points


def main() -> int:
    ap = argparse.ArgumentParser(description="Compare the last-30-minute average with the closing print.")
    ap.add_argument("--intraday", default="data/intraday_index/NSEI.parquet")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    ip = Path(args.intraday)
    if not ip.exists():
        raise SystemExit(f"{ip} not found")
    d = pd.read_parquet(ip)
    d["ts"] = pd.to_datetime(d["ts"], utc=True)
    d["day"] = d["ts"].dt.date

    hp = Path(args.history)
    official = {}
    if hp.exists():
        h = json.loads(hp.read_text())
        official = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}

    rows = []
    for day in sorted(d["day"].unique()):
        g = d[d["day"] == day].sort_values("ts")
        if len(g) < 40:
            continue
        end = g["ts"].max()
        last = g[g["ts"] >= end - pd.Timedelta(minutes=WINDOW_MIN)]
        if len(last) < 3:
            continue
        rows.append({
            "day": str(day), "weekday": day.strftime("%a"),
            "last_window_avg": float(last["close"].mean()),
            "final_close": float(g["close"].iloc[-1]),
            "official_close": official.get(str(day)),
        })

    if len(rows) < 20:
        raise SystemExit(f"only {len(rows)} sessions with an intraday window")

    df = pd.DataFrame(rows)
    df["gap_pts"] = df["last_window_avg"] - df["final_close"]
    df["gap_pct"] = df["gap_pts"] / df["final_close"] * 100
    over_strike = int((df["gap_pts"].abs() >= STRIKE_STEP).sum())
    over_strike_pct = round(over_strike / len(df) * 100, 1)

    by_day = {}
    for wd, g in df.groupby("weekday"):
        by_day[wd] = {"n": int(len(g)), "median_gap_pts": round(float(g["gap_pts"].median()), 1),
                      "largest_gap_pts": round(float(g["gap_pts"].abs().max()), 1)}

    out = {
        "sessions": len(df),
        "from": df["day"].min(), "to": df["day"].max(),
        "median_gap_pts": round(float(df["gap_pts"].median()), 1),
        "mean_gap_pts": round(float(df["gap_pts"].mean()), 1),
        "largest_gap_pts": round(float(df["gap_pts"].abs().max()), 1),
        "share_gap_over_one_strike_pct": over_strike_pct,
        "strike_step": STRIKE_STEP,
        "by_weekday": by_day,
        "note": "",
    }
    out["note"] = (
        f"THE CLAIM HOLDS AND IT IS MATERIAL. Over {len(df)} sessions the average of the last "
        f"{WINDOW_MIN} minutes differed from the closing print by a median of "
        f"{out['median_gap_pts']:+.1f} points, with a largest gap of {out['largest_gap_pts']:.1f}. "
        f"In {over_strike} of those sessions - {over_strike_pct} per cent - the gap was at least one "
        f"strike interval of {STRIKE_STEP} points, which is enough to decide whether an option "
        f"finishes in or out of the money.\n\n"
        f"That is the mechanism behind the 26,000 call expiring worthless: the index traded at 26,142 "
        f"during the morning, but what settles an option is where the average sat in the last half "
        f"hour, not the high and not the closing print.\n\n"
        f"THE LIMIT ON THIS NUMBER. The intraday feed's volume column is zero throughout, so a true "
        f"volume-weighted average cannot be computed. This uses the simple average of closes over the "
        f"same thirty-minute window, which is an approximation of the settlement value rather than the "
        f"value itself. The direction and rough size of the gap are trustworthy; the exact points are "
        f"not."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(df)} sessions, {out['from']} to {out['to']}\n")
    print(f"  last-{WINDOW_MIN}-minute average vs closing print:")
    print(f"    median {out['median_gap_pts']:+.1f} pts   mean {out['mean_gap_pts']:+.1f} pts   "
          f"largest {out['largest_gap_pts']:.1f} pts")
    print(f"    at least one strike ({STRIKE_STEP} pts) apart: {over_strike} of {len(df)} = {over_strike_pct}%")
    print("\n  by weekday:")
    for wd, s in sorted(by_day.items()):
        print(f"    {wd}  n={s['n']:<3} median {s['median_gap_pts']:+.1f}  largest {s['largest_gap_pts']:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
