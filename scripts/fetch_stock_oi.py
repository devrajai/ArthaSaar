#!/usr/bin/env python3
"""
fetch_stock_oi.py - stock futures ka open interest, roz append hota hua.

KYUN YEH ALAG SCRIPT HAI. data/parquet/fo/ ke daily files mein open interest column hi nahi hai -
unme sirf OHLC hai. Isliye jo bhi OI history banti thi woh 28 October par jam gayi: pipeline roz
bhavcopy la raha tha, par OI us file mein tha hi nahi. aggregate_oi_history.py index-level PCR banata
hai option chains se, stock futures ka positioning nahi.

KYA NIKALTA HAI. NSE ke UDiFF F&O bhavcopy se sirf FinInstrmTp == "STF" (stock futures). Options ko
chhodna zaroori hai: ek hi symbol ke options alag-alag strikes par hote hain, toh unka OI jodne se
number ka koi matlab nahi rehta.

SIRF APPEND. Purani rows kabhi rewrite nahi hoti. Jo history padh rahe hain, unke neeche se zameen
khisakna unke liye chhoti history se bura hai.

Usage
-----
  python fetch_stock_oi.py --days 30 --out data/oi/stock_oi_history.parquet
  python fetch_stock_oi.py --seed data/fo/oi_change_30d.parquet
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
import zipfile
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
COLS = ["date", "symbol", "expiry", "oi", "oi_change", "volume", "close"]


def session():
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    try:
        s.get("https://www.nseindia.com/market-data/live-equity-market", timeout=25)
    except Exception:
        pass
    return s


def fetch_day(s, d):
    """One day's stock futures OI, or None."""
    import pandas as pd
    url = ("https://nsearchives.nseindia.com/content/fo/"
           f"BhavCopy_NSE_FO_0_0_0_{d.strftime('%Y%m%d')}_F_0000.csv.zip")
    try:
        r = s.get(url, timeout=40)
        if r.status_code != 200:
            return None
        z = zipfile.ZipFile(io.BytesIO(r.content))
        df = pd.read_csv(z.open(z.namelist()[0]))
    except Exception:
        return None
    df.columns = [str(c).strip() for c in df.columns]
    if "FinInstrmTp" not in df.columns:
        return None
    df = df[df["FinInstrmTp"].astype(str).str.strip() == "STF"]
    if df.empty:
        return None
    keep = {"TckrSymb": "symbol", "XpryDt": "expiry", "OpnIntrst": "oi",
            "ChngInOpnIntrst": "oi_change", "TtlTradgVol": "volume", "ClsPric": "close"}
    df = df[[c for c in keep if c in df.columns]].rename(columns=keep)
    df["date"] = d.isoformat()
    for c in ("oi", "oi_change", "volume", "close"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def main() -> int:
    ap = argparse.ArgumentParser(description="Append stock futures open interest.")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--out", default="data/oi/stock_oi_history.parquet")
    ap.add_argument("--seed", default="", help="existing parquet to seed the history from")
    args = ap.parse_args()

    import datetime as dt
    import pandas as pd

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    have = None
    if out.exists():
        have = pd.read_parquet(out)
        print(f"existing history: {len(have):,} rows, {have['date'].nunique()} sessions")
    elif args.seed and os.path.exists(args.seed):
        seed = pd.read_parquet(args.seed)
        ren = {"TckrSymb": "symbol", "XpryDt": "expiry", "OpnIntrst": "oi",
               "ChngInOpnIntrst": "oi_change", "TtlTradgVol": "volume", "ClsPric": "close"}
        seed = seed.rename(columns={k: v for k, v in ren.items() if k in seed.columns})
        if "FinInstrmTp" in seed.columns:
            seed = seed[seed["FinInstrmTp"].astype(str).str.strip() == "STF"]
        keep = [c for c in COLS if c in seed.columns]
        have = seed[keep].copy()
        if "expiry" in have.columns:
            have["expiry"] = pd.to_datetime(have["expiry"], errors="coerce").dt.strftime("%Y-%m-%d")
        print(f"seeded from {args.seed}: {len(have):,} rows, {have['date'].nunique()} sessions")

    known = set(have["date"].unique()) if have is not None and "date" in have.columns else set()
    s = session()

    today = dt.date.today()
    added = 0
    for back in range(1, args.days + 1):
        d = today - dt.timedelta(days=back)
        if d.weekday() >= 5:
            continue
        if d.isoformat() in known:
            continue
        df = fetch_day(s, d)
        if df is None:
            continue
        have = df if have is None else pd.concat([have, df], ignore_index=True)
        known.add(d.isoformat())
        added += 1
        print(f"  {d}: {len(df):,} futures rows (total sessions {len(known)})")
        time.sleep(0.5)

    if have is None:
        print("kuch nahi mila")
        return 1

    have = have[[c for c in COLS if c in have.columns]]
    have = have.drop_duplicates(subset=["date", "symbol", "expiry"], keep="last")
    have = have.sort_values(["date", "symbol"])
    have.to_parquet(out, index=False)

    print(f"\n{len(have):,} rows -> {out} ({os.path.getsize(out)/1024/1024:.1f} MB)")
    print(f"  sessions: {have['date'].nunique()} | symbols: {have['symbol'].nunique()}")
    print(f"  range: {have['date'].min()} to {have['date'].max()}")
    print(f"  new sessions added this run: {added}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
