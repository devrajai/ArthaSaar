#!/usr/bin/env python3
"""collect_fo_snapshot.py - Roz ka F&O option chain snapshot, aage ke liye.

KYUN. Trap indicator, straddle index, IV rank aur options simulator - chaaron ke liye
strike-level premium chahiye. Backfill (1,965 din) Colab mein ho raha hai; yeh script uska
aage ka hissa hai: roz ek file, taaki 6 mahine baad 6 mahine ka data apne aap ho.

KYA KARTA HAI. NSE ka daily fo bhavcopy (zip) download karta hai, sirf options rakhta hai
(futures ka apna data pehle se hai), aur mahine ki parquet file mein append karta hai:
    data/fo/options/OPT_YYYY-MM.parquet

SAAF BAAT. NSE ka archive bahar se rate-limited aur kai baar blocked hai. Agar aaj file na
mile to script chup-chaap 0 par exit karti hai - pipeline nahi tootti. Jo din miss hue, wo
miss hue; koi backfill nahi hota. Isliye backfill alag chalta hai (Colab cell).

USAGE
    python scripts/collect_fo_snapshot.py             # aaj ka
    python scripts/collect_fo_snapshot.py --date 2026-12-19
"""
from __future__ import annotations

import argparse
import io
import sys
import time
import urllib.request
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

OUT_DIR = Path("data/fo/options")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
       "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
URLS = [
    "https://archives.nseindia.com/content/historical/DERIVATIVES/{Y}/{M}/fo{D}{M}{Y}bhav.csv.zip",
    "https://nsearchives.nseindia.com/content/historical/DERIVATIVES/{Y}/{M}/fo{D}{M}{Y}bhav.csv.zip",
]
KEEP = ["date", "INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP",
        "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS", "OPEN_INT", "CHG_IN_OI"]


def fetch(day: date):
    import pandas as pd
    for tpl in URLS:
        url = tpl.format(Y=day.year, M=MON[day.month - 1], D=f"{day.day:02d}")
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept": "*/*", "Accept-Language": "en-IN,en"})
            with urllib.request.urlopen(req, timeout=45) as r:
                raw = r.read()
            if not raw or raw[:2] != b"PK":
                continue
            zf = zipfile.ZipFile(io.BytesIO(raw))
            df = pd.read_csv(io.BytesIO(zf.read(zf.namelist()[0])))
            df.columns = [c.strip().upper() for c in df.columns]
            if "INSTRUMENT" not in df.columns:
                continue
            df = df[df["INSTRUMENT"].astype(str).str.upper().str.startswith("OPT")]
            if df.empty:
                continue
            df["date"] = day.isoformat()
            return df[[c for c in KEEP if c in df.columns]]
        except Exception:
            continue
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYY-MM-DD, default aaj")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("collect_fo: pandas nahi")
        return 0

    day = date.fromisoformat(args.date) if args.date else date.today()
    # weekend par NSE file nahi hoti - pichhle Friday tak peeche jao
    tries = 0
    while day.weekday() >= 5 and tries < 5:
        day -= timedelta(days=1)
        tries += 1

    print("collect_fo: %s" % day)
    df = fetch(day)
    if df is None or df.empty:
        print("  aaj ki file nahi mili (NSE block ya holiday) - chhod rahe hain")
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"OPT_{day.year}-{day.month:02d}.parquet"

    if out.exists():
        old = pd.read_parquet(out)
        old = old[old["date"] != day.isoformat()]      # dobara chala to duplicate na ho
        df = pd.concat([old, df], ignore_index=True)
    df = df.drop_duplicates(subset=[c for c in ["date", "SYMBOL", "EXPIRY_DT",
                                                "STRIKE_PR", "OPTION_TYP"] if c in df.columns])
    df.to_parquet(out, index=False)
    print("  %d rows, total %d rows in %s (%.1f MB)"
          % (len(df[df["date"] == day.isoformat()]), len(df), out.name,
             out.stat().st_size / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
