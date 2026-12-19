#!/usr/bin/env python3
"""
fetch_sector_indices.py - NSE ke sector indices ka daily history.

KYUN. data/sectors/ folder exist hi nahi karta tha, aur usi wajah se strategy 28 (dual-momentum sector
rotation) "no sample" par ruki - 45 strategies mein se ek jo testable thi par data ke bina nahi chali.

Site par sectors.json hai, par woh ek snapshot hai: aaj ka sector return. History nahi, toh "kaunsa
sector kis regime mein chala" ka koi jawab nahi de sakte.

NSE har sector index ka daily bhavcopy deta hai, free, usi UDiFF format mein jo equity ke liye use hota
hai. Bas index ke liye alag endpoint hai.

KYA MILTA HAI. Nifty Bank, IT, Pharma, Auto, FMCG, Metal, Realty, Energy, PSU Bank, Media, Infra,
Financial Services - har ek ka daily close, saal bhar ka.

Usage
-----
  python fetch_sector_indices.py --out data/sectors/
  python fetch_sector_indices.py --days 400
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
WARMUP = "https://www.nseindia.com/market-data/live-equity-market"
# THE UDIFF INDEX FILE 404s. NSE publishes index closes at a different path and in a different shape:
# ind_close_all_DDMMYYYY.csv, a plain CSV with no zip. The UDiFF name that works for the equity and
# F&O bhavcopies does not exist for indices, and guessing it from the pattern cost a run.
IDX_CSV = ("https://nsearchives.nseindia.com/content/indices/"
           "ind_close_all_{dmy}.csv")
MIN_BYTES = 2000


def _session():
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                      "Referer": "https://www.nseindia.com/"})
    try:
        s.get(WARMUP, timeout=25)
    except Exception:
        pass
    return s


def fetch_day(day, s=None, tries=2):
    import pandas as pd

    s = s or _session()
    for attempt in range(1, tries + 1):
        try:
            r = s.get(IDX_CSV.format(dmy=day.strftime("%d%m%Y")), timeout=45)
            if r.status_code != 200 or len(r.content) < MIN_BYTES:
                raise ValueError(f"status {r.status_code}, {len(r.content)} bytes")
            df = pd.read_csv(io.StringIO(r.content.decode("utf-8", "replace")))
            df.columns = [c.strip() for c in df.columns]
            cols = {c.lower(): c for c in df.columns}

            def pick(*names):
                for n in names:
                    if n.lower() in cols:
                        return cols[n.lower()]
                return None

            idx = pick("Index Name", "Index", "TckrSymb")
            if idx is None:
                raise ValueError(f"no index column: {list(df.columns)[:8]}")
            close = pick("Close", "ClsPric", "Closing Index Value")
            if close is None:
                raise ValueError("no close column")

            return pd.DataFrame({
                "date": day.strftime("%Y-%m-%d"),
                "index": df[idx].astype(str).str.strip(),
                "close": pd.to_numeric(df[close], errors="coerce"),
            }).dropna()
        except Exception:
            if attempt < tries:
                time.sleep(2)
                s = _session()
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="NSE sector index history, daily.")
    ap.add_argument("--out", default="data/sectors")
    ap.add_argument("--days", type=int, default=400)
    args = ap.parse_args()

    import pandas as pd

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "sector_indices.parquet"

    frames = []
    if target.exists():
        frames.append(pd.read_parquet(target))
        print(f"existing: {frames[0]['date'].nunique()} sessions")

    have = set()
    if frames:
        have = set(frames[0]["date"].unique())

    today = dt.date.today()
    days = []
    d = today
    while len(days) < args.days:
        if d.weekday() < 5 and d.isoformat() not in have:
            days.append(d)
        d -= dt.timedelta(days=1)
        if (today - d).days > args.days * 2:
            break

    print(f"fetching {len(days)} session(s)")
    s = _session()
    got = 0
    for day in days:
        df = fetch_day(day, s)
        if df is not None and len(df):
            frames.append(df)
            got += 1
            if got % 20 == 0:
                print(f"  {got}/{len(days)} ...")
        time.sleep(0.4)

    if not frames:
        print("nothing fetched")
        return 1

    all_df = pd.concat(frames, ignore_index=True)
    all_df = all_df.drop_duplicates(subset=["date", "index"]).sort_values(["date", "index"])
    all_df.to_parquet(target, index=False)
    print(f"\n{len(all_df):,} rows | {all_df['index'].nunique()} indices | "
          f"{all_df['date'].nunique()} sessions")
    print(f"-> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
