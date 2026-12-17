#!/usr/bin/env python3
"""
refresh_vix.py - India VIX ka daily history, vix.json mein.

KYA GALAT THA. vix.json 2 December par ruk gaya tha - 2,451 points the, par 15 din purane. File
khoobsoorat dikh rahi thi aur stale thi, jo sabse kharab combination hai: koi error nahi, sirf purana
number.

SOURCE. ^INDIAVIX Yahoo par, 10 saal daily. NSE ka apna endpoint cookies maangta hai aur roz badalta
hai; Yahoo wahi series deta hai bina us natak ke.

PERCENTILE KA WINDOW. Note kehta hai "trailing two years (about 504 sessions)". Woh hisaab dobara
lagta hai har baar, purane percentile ko reuse nahi kiya jata - warna window slide hone par number
galat ho jata.

Usage
-----
  python refresh_vix.py --parquet data/macro/india_vix_history.parquet --out docs/vix.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

WINDOW = 504          # about two years of sessions


def main() -> int:
    ap = argparse.ArgumentParser(description="Refresh India VIX history.")
    ap.add_argument("--parquet", default="data/macro/india_vix_history.parquet")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    p = Path(args.parquet)
    if not p.exists():
        print(f"{p} nahi mila")
        return 1

    d = pd.read_parquet(p)
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["close"]).sort_values("date")
    d = d[d["close"] > 0]
    if len(d) < 100:
        print("bahut kam rows")
        return 1

    series = [[str(x.date()), round(float(v), 2)] for x, v in zip(d["date"], d["close"])]
    vals = d["close"].to_numpy(dtype="float64")
    latest = float(vals[-1])
    win = vals[-WINDOW:] if len(vals) >= WINDOW else vals

    out = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "series": series,
        "count": len(series),
        "latest": round(latest, 2),
        "note": ("India VIX is the NSE's 30-day implied volatility index, computed from Nifty option "
                 "prices. The percentile is against a trailing two years (about 504 sessions), not "
                 "the full file, and it is recomputed on every refresh rather than carried forward - "
                 "a percentile from a window that has moved is a wrong number that looks right."),
        "low_2y": round(float(win.min()), 2),
        "high_2y": round(float(win.max()), 2),
        "percentile_2y": round(100 * float((win <= latest).mean()), 1),
        "window_2y_sessions": int(len(win)),
        "low_all": round(float(vals.min()), 2),
        "high_all": round(float(vals.max()), 2),
        "source": "Yahoo ^INDIAVIX daily closes, refreshed nightly",
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        import os
        print(f"wrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")

    print(f"series: {out['count']:,} points | {series[0][0]} to {series[-1][0]}")
    print(f"latest {out['latest']} | 2y range {out['low_2y']}-{out['high_2y']} "
          f"| percentile {out['percentile_2y']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
