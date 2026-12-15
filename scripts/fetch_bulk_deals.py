#!/usr/bin/env python3
"""
fetch_bulk_deals.py - bulk aur block deals, roz append hote hue.

KYUN BULK, BLOCK NAHI. Block deals ka discount ~0 nikla kyunki NSE ka block window reference price ke
+-1% band mein hi execute hota hai. Asli 3-8% institutional discount BULK deals mein hota hai, jo
alag feed hai.

SEEMA JO SAAF BATANI HAI: NSE ka bulk.csv sirf US DIN ka data deta hai - 178 rows, ek hi date. Das
saal ka history free mein nahi milta. Isliye yeh script roz chalti hai aur append karti hai; ek saal
mein ~250 din banenge. Backfill ka koi rasta nahi hai, aur file mein yeh likha hai.

FILE FORMAT:
  Date, Symbol, Security Name, Client Name, Buy/Sell, Quantity Traded, Trade Price, Remarks

CLIENT NAME KYUN ZAROORI. Yeh batata hai KAUN khareed raha - mutual fund, FII, ya retail. Woh
information price mein nahi hoti.

Usage
-----
  python fetch_bulk_deals.py --out data/nse/bulk_deals.parquet
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}
FEEDS = {
    "bulk": "https://nsearchives.nseindia.com/content/equities/bulk.csv",
    "block": "https://nsearchives.nseindia.com/content/equities/block.csv",
}


def fetch(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def main() -> int:
    ap = argparse.ArgumentParser(description="Append NSE bulk and block deals.")
    ap.add_argument("--out", default="data/nse/bulk_deals.parquet")
    args = ap.parse_args()

    import pandas as pd

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    have = None
    if out.exists():
        have = pd.read_parquet(out)
        print(f"existing: {len(have):,} rows, {have['date'].nunique()} days")
    known = set(have["date"].unique()) if have is not None else set()

    frames = []
    for kind, url in FEEDS.items():
        try:
            raw = fetch(url)
        except Exception as e:
            print(f"  {kind}: fetch fail {str(e)[:50]}")
            continue
        try:
            d = pd.read_csv(io.BytesIO(raw))
        except Exception:
            print(f"  {kind}: parse fail")
            continue
        if d.empty or "Date" not in d.columns:
            continue
        d = d[d["Date"].astype(str).str.upper() != "NO RECORDS"]
        if d.empty:
            print(f"  {kind}: no records today")
            continue
        d.columns = [str(c).strip() for c in d.columns]
        d["date"] = pd.to_datetime(d["Date"], format="%d-%b-%Y", errors="coerce")
        d = d.dropna(subset=["date"])
        d["date"] = d["date"].dt.strftime("%Y-%m-%d")
        d["deal_type"] = kind
        ren = {"Symbol": "symbol", "Security Name": "company", "Client Name": "client",
               "Buy/Sell": "side", "Quantity Traded": "qty",
               "Trade Price / Wght. Avg. Price": "price", "Remarks": "remarks"}
        d = d.rename(columns={k: v for k, v in ren.items() if k in d.columns})
        keep = [c for c in ("date", "deal_type", "symbol", "company", "client", "side",
                            "qty", "price", "remarks") if c in d.columns]
        d = d[keep]
        frames.append(d)
        print(f"  {kind}: {len(d):,} rows for {d['date'].iloc[0]}")
        time.sleep(0.5)

    if not frames:
        print("\nkoi naya data nahi")
        if have is not None:
            print(f"purana file waisa hi hai: {len(have):,} rows")
        return 1

    new = pd.concat(frames, ignore_index=True)
    new = new[~new["date"].isin(known)]
    if new.empty:
        print("\naaj ka data pehle se hai")
        return 0

    combined = pd.concat([have, new], ignore_index=True) if have is not None else new
    combined = combined.drop_duplicates(subset=["date", "deal_type", "symbol", "client", "side", "qty"])
    combined = combined.sort_values(["date", "deal_type", "symbol"])
    combined.to_parquet(out, index=False)

    print(f"\n{len(new):,} new rows appended")
    print(f"{len(combined):,} rows -> {out} ({os.path.getsize(out)/1024:.0f} KB)")
    print(f"  days: {combined['date'].nunique()} | range: {combined['date'].min()} to {combined['date'].max()}")
    print(f"  NOTE: history starts from the first run of this script - NSE serves only today's file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
