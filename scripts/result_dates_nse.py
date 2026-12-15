#!/usr/bin/env python3
"""
result_dates_nse.py - quarterly result announcement dates, NSE se.

KYUN ZAROORI. "Result ke baad stock kya karta hai" - yeh test poore repo mein missing tha, kyunki
result ki date kahin nahi thi. NSE ke paas hai, bas cookie chahiye.

COOKIE KAISE. NSE ka API cookie ke bina 401 ya khaali array deta hai. Homepage ke bajaye
/market-data/live-equity-market kholna padta hai - woh 200 deta hai aur cookies set karta hai.
Homepage 403 deta hai.

EK QUARTER, NA KI POORA ITIHAAS. Bina date params ke API sirf latest quarter deta hai (Q3 FY25,
3,816 entries). from_date/to_date dene par poora arsa milta hai - ek saal ka 14,329 entries.

Usage
-----
  python result_dates_nse.py --from 2019 --to 2026 --out docs/result_dates.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def session():
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": UA,
                      "Accept": "application/json, text/plain, */*",
                      "Accept-Language": "en-US,en;q=0.9"})
    # homepage returns 403; the live market page sets the cookies we need
    for u in ("https://www.nseindia.com/market-data/live-equity-market",
              "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"):
        try:
            r = s.get(u, timeout=25)
            print(f"  warm-up {u.split('/')[-1][:40]}: {r.status_code}")
        except Exception as e:
            print(f"  warm-up fail: {str(e)[:40]}")
        time.sleep(1)
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description="NSE quarterly result announcement dates.")
    ap.add_argument("--from", dest="y0", type=int, default=2019)
    ap.add_argument("--to", dest="y1", type=int, default=2026)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import pandas as pd

    s = session()
    rows = []
    for y in range(args.y0, args.y1 + 1):
        url = ("https://www.nseindia.com/api/corporates-financial-results"
               f"?index=equities&period=Quarterly&from_date=01-01-{y}&to_date=31-12-{y}")
        try:
            r = s.get(url, timeout=60)
            if r.status_code != 200:
                print(f"{y}: HTTP {r.status_code}")
                continue
            j = r.json()
        except Exception as e:
            print(f"{y}: fail {str(e)[:50]}")
            continue
        if not isinstance(j, list) or not j:
            print(f"{y}: 0 entries")
            continue
        for x in j:
            rows.append({
                "symbol": x.get("symbol"),
                "company": (x.get("companyName") or "")[:60],
                "broadcast": x.get("broadCastDate"),
                "filing": x.get("filingDate"),
                "period": x.get("relatingTo"),
                "fy": x.get("financialYear"),
                "consolidated": x.get("consolidated"),
                "audited": x.get("audited"),
            })
        print(f"{y}: {len(j):,} entries (total {len(rows):,})")
        time.sleep(1.2)

    if not rows:
        print("\nkoi data nahi mila")
        return 1

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["broadcast"], format="%d-%b-%Y %H:%M:%S", errors="coerce")
    df = df.dropna(subset=["date", "symbol"])
    df = df.drop_duplicates(["symbol", "date", "period"])

    print(f"\n{len(df):,} rows | {df['symbol'].nunique():,} symbols")
    print(f"range: {df['date'].min().date()} to {df['date'].max().date()}")
    print()
    print(df.groupby(df["date"].dt.year).size().to_string())
    print()
    print(df[["symbol", "date", "period", "company"]].head(10).to_string(index=False))

    if args.out:
        out = {
            "source": "NSE corporates-financial-results, quarterly",
            "columns": ["symbol", "date", "period", "fy", "consolidated", "audited", "company"],
            "rows": len(df),
            "symbols": int(df["symbol"].nunique()),
            "range": [str(df["date"].min().date()), str(df["date"].max().date())],
            "note": ("Announcement timestamps, not scheduled dates. The API returns the moment the "
                     "filing was broadcast, which is what a reaction test needs - a scheduled date "
                     "would be known in advance and would leak."),
            # NO RECORDS IN THE JSON. 75,000 dicts with six string fields each is about 40 MB as
            # Python objects, and json.dumps of that exceeds the limit even compact - the first two
            # attempts left a zero-byte file. The CSV beside it carries the rows; the JSON carries
            # the summary the site needs.
            "csv": str(Path(args.out).with_suffix(".csv")),
        }
        # COMPACT, NOT INDENTED. With 60,000+ records, indent=1 builds the whole string through
        # json's pure-python chunker and blows the memory limit - the data collected fine and died
        # at the save. A CSV beside it is cheaper to read anyway.
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        csv_path = str(Path(args.out).with_suffix(".csv"))
        df[["symbol", "date", "period", "fy", "consolidated", "audited", "company"]].to_csv(
            csv_path, index=False)
        print(f"also wrote {csv_path}")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
