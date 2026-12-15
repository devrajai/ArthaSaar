#!/usr/bin/env python3
"""
corporate_actions_nse.py - splits aur bonuses, NSE se, taaki returns adjust ho sakein.

KYUN. Delivery parquet mein prices unadjusted hain. Earnings test chalaya to day-0 ka mean +5.03%
aaya jabki median -0.80% - matlab kuch events mein 90% se bade moves the. Woh earnings nahi, splits
the: 430 events mein |move| > 90%, aur 99.9th percentile +1052%. Unko hatane par mean -1.12% aata hai.

Yeh woh hi cheez hai jo user ne shuru mein kaha tha: splits aur bonuses adjust hone chahiye.

FACTOR KAISE NIKALTA HAI:
  Split "From Rs 10 To Rs 2"  -> 2/10 = 0.2       (price 5 guna gir jata hai)
  Bonus "3:1"                 -> 1/(3+1) = 0.25  (har 1 share par 3 naye, price 1/4)

Usage
-----
  python corporate_actions_nse.py --from 2019 --to 2026 --out data/corporate_actions/actions.csv
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def parse_factor(subject, face_val):
    """Subject line se adjustment factor. 1.0 matlab koi adjustment nahi."""
    if not isinstance(subject, str):
        return None, None
    s = subject.lower()

    if "split" in s or "sub-division" in s or "subdivision" in s:
        m = re.search(r"from\s+rs\.?\s*([\d.]+).*?to\s+rs\.?\s*([\d.]+)", s)
        if m:
            old, new = float(m.group(1)), float(m.group(2))
            if old > 0 and new > 0 and new < old:
                return "split", new / old
        return None, None

    if "bonus" in s:
        m = re.search(r"(\d+)\s*:\s*(\d+)", s)
        if m:
            new, old = int(m.group(1)), int(m.group(2))
            if old > 0:
                return "bonus", old / (new + old)
        return None, None

    return None, None


def main() -> int:
    ap = argparse.ArgumentParser(description="NSE splits and bonuses with adjustment factors.")
    ap.add_argument("--from", dest="y0", type=int, default=2019)
    ap.add_argument("--to", dest="y1", type=int, default=2026)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import pandas as pd
    import requests

    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    s.get("https://www.nseindia.com/market-data/live-equity-market", timeout=25)
    time.sleep(1)

    rows = []
    for y in range(args.y0, args.y1 + 1):
        url = ("https://www.nseindia.com/api/corporates-corporateActions"
               f"?index=equities&from_date=01-01-{y}&to_date=31-12-{y}")
        try:
            r = s.get(url, timeout=60)
            if r.status_code != 200:
                print(f"{y}: HTTP {r.status_code}")
                continue
            j = r.json()
        except Exception as e:
            print(f"{y}: fail {str(e)[:50]}")
            continue
        if not isinstance(j, list):
            print(f"{y}: no list")
            continue

        kept = 0
        for x in j:
            typ, factor = parse_factor(x.get("subject"), x.get("faceVal"))
            if typ is None:
                continue
            rows.append({
                "symbol": x.get("symbol"),
                "company": (x.get("comp") or "")[:50],
                "series": x.get("series"),
                "isin": x.get("isin"),
                "subject": (x.get("subject") or "")[:100],
                "ex_date": x.get("exDate"),
                "face_value": x.get("faceVal"),
                "type": typ,
                "factor": round(factor, 6),
            })
            kept += 1
        print(f"{y}: {len(j):,} actions, {kept} splits/bonuses kept (total {len(rows):,})")
        time.sleep(1.2)

    if not rows:
        print("\nkoi split ya bonus nahi mila")
        return 1

    df = pd.DataFrame(rows).drop_duplicates(["symbol", "ex_date", "type"])
    df["ex_date"] = pd.to_datetime(df["ex_date"], format="%d-%b-%Y", errors="coerce")
    df = df.dropna(subset=["ex_date"]).sort_values("ex_date")

    print(f"\n{len(df):,} splits and bonuses")
    print(f"range: {df['ex_date'].min().date()} to {df['ex_date'].max().date()}")
    print(df.groupby("type").size().to_string())
    print()
    print(df[["symbol", "ex_date", "type", "factor", "subject"]].head(8).to_string(index=False))

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        df.assign(ex_date=df["ex_date"].dt.strftime("%Y-%m-%d")).to_csv(out, index=False)
        print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
