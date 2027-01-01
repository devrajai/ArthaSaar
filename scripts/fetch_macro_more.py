#!/usr/bin/env python3
"""
fetch_macro_more.py - forex aur bond yields, 10+ saal, Yahoo se.

KYUN. data/macro mein sirf us_10y hai bond side par, aur forex sirf 2 saal ka. Currency aur rate
cycle ke bina koi macro strategy test nahi hoti - aur woh do cheezein har Indian equity decision ko
affect karti hain.

KYA LAATA HAI:
  USD/INR, EUR/INR, GBP/INR, JPY/INR   - rupee ke against
  DXY                                  - dollar index
  US 10Y, US 2Y, US 30Y                - yield curve
  India 10Y (agar Yahoo par mile)      - G-Sec

YIELD CURVE KYUN. 2Y-10Y inversion recession ka sabse purana signal hai. Bina 2Y ke woh calculate
nahi hota, aur data/macro mein sirf 10Y tha.

Usage
-----
  python fetch_macro_more.py --out data/macro
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import urllib.request
import urllib.parse
import json

UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}

# Yahoo symbol -> filename
SERIES = {
    "USDINR=X": "usd_inr",
    "EURINR=X": "eur_inr",
    "GBPINR=X": "gbp_inr",
    "JPYINR=X": "jpy_inr",
    "DX-Y.NYB": "dollar_index",
    "^TNX": "us_10y_yield",
    "^IRX": "us_13w_yield",
    "^FVX": "us_5y_yield",
    "^TYX": "us_30y_yield",
    "^NSEI": "nifty_index",
    "^NSEBANK": "banknifty_index",
}


def fetch(sym, rng="10y", interval="1d"):
    """Yahoo chart API - no key, no wrapper library."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}"
           f"?range={rng}&interval={interval}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def main() -> int:
    ap = argparse.ArgumentParser(description="Forex and bond yields from Yahoo.")
    ap.add_argument("--out", default="data/macro")
    ap.add_argument("--range", default="10y")
    args = ap.parse_args()

    import pandas as pd

    os.makedirs(args.out, exist_ok=True)
    ok = 0
    for sym, name in SERIES.items():
        try:
            js = fetch(sym, args.range)
        except Exception as e:
            print(f"  {sym:<12} FAIL {str(e)[:50]}")
            continue
        try:
            res = js["chart"]["result"][0]
            ts = res["timestamp"]
            close = res["indicators"]["quote"][0]["close"]
        except Exception:
            print(f"  {sym:<12} no data")
            continue
        d = pd.DataFrame({
            "date": pd.to_datetime(ts, unit="s", utc=True).tz_localize(None).normalize(),
            "close": close,
        }).dropna()
        # a today-dated bar fetched before the 15:30 IST close is a live price, not a close
        try:
            from market_clock import guard
            m = guard(d["date"].dt.strftime("%Y-%m-%d").tolist(), script="fetch_macro_more", symbol=sym)
            if not all(m):
                print(f"  {sym:<12} dropped today's partial bar ({m.count(False)})")
                d = d[m]
        except Exception:
            pass
        if d.empty:
            print(f"  {sym:<12} empty")
            continue
        p = os.path.join(args.out, name + ".parquet")
        d.to_parquet(p, index=False)
        ok += 1
        print(f"  {sym:<12} {len(d):>6,} rows  {d['date'].min().date()} to {d['date'].max().date()}")
        time.sleep(0.6)

    print(f"\n{ok} of {len(SERIES)} series written to {args.out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
