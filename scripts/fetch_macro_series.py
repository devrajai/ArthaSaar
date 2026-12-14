#!/usr/bin/env python3
"""
fetch_macro_series.py - the multi-asset history the repo was missing, from Yahoo, free.

WHY THIS FILE EXISTS. The repo held one-day snapshots for commodities, currencies and overseas
indices, so anything that needed their history - gold drawdowns, the dollar cycle, crude as a macro
input - could not be tested. Every one of them is available from Yahoo with no key, and a single
collector is cheaper than five snapshot endpoints that each go stale.

WHAT IT FETCHES, AND WHY EACH ONE:
  GC=F  gold futures       the metal the site discusses but could not chart
  SI=F  silver futures     same
  CL=F  crude oil          a macro input for India, which imports most of its crude
  INR=X USD/INR            the rupee, which turns a dollar gold move into a rupee one
  ^TNX  US 10-year yield   the rate that competes with gold and drives FII flows
  ^GSPC S&P 500            the overnight lead for the Indian open
  ^IXIC Nasdaq             the same, for technology
  BTC-USD bitcoin          an asset class the site lists and holds nothing for
  EURUSD=X euro            a cross-check on the dollar index

INCREMENTAL AND IDEMPOTENT. It writes one parquet per symbol, skips a symbol whose file is fresh,
and --force overrides. A failed fetch leaves the existing file alone rather than truncating it.

Usage
-----
  python fetch_macro_series.py --out data/macro
  python fetch_macro_series.py --out data/macro --force
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SERIES = {
    "GC=F": "gold_futures", "SI=F": "silver_futures", "CL=F": "crude_wti",
    "INR=X": "usd_inr", "^TNX": "us_10y_yield", "^GSPC": "sp500",
    "^IXIC": "nasdaq", "BTC-USD": "bitcoin", "EURUSD=X": "eurusd",
}
MAX_AGE_HOURS = 12


def fetch(symbol, rng="10y", interval="1d"):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?range={rng}&interval={interval}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.load(r)
    res = d["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    rows = []
    for i, t in enumerate(ts):
        o, h, l, c, v = q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]
        if c is None:
            continue
        rows.append({
            "date": datetime.fromtimestamp(t, timezone.utc).date().isoformat(),
            "open": o, "high": h, "low": l, "close": c, "volume": v,
        })
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch the macro and cross-asset series from Yahoo.")
    ap.add_argument("--out", default="data/macro")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--max-age-hours", type=float, default=MAX_AGE_HOURS)
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    ok = skipped = failed = 0
    for sym, name in SERIES.items():
        dest = out / f"{name}.parquet"
        if not args.force and dest.exists():
            age = (time.time() - dest.stat().st_mtime) / 3600
            if age < args.max_age_hours:
                print(f"  {name:<16} {age:>5.1f}h old - skipped")
                skipped += 1
                continue
        try:
            rows = fetch(sym)
            if len(rows) < 100:
                raise ValueError(f"only {len(rows)} rows")
            df = pd.DataFrame(rows)
            df.to_parquet(dest, index=False)
            print(f"  {name:<16} {len(df):>5} bars  {df['date'].iloc[0]} to {df['date'].iloc[-1]}")
            ok += 1
        except Exception as e:
            print(f"  {name:<16} FAILED {type(e).__name__}: {str(e)[:60]}")
            failed += 1
        time.sleep(0.4)

    print(f"\n{ok} fetched, {skipped} skipped, {failed} failed -> {out}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
