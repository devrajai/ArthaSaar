#!/usr/bin/env python3
"""
build_ipo_history.py - IPO performance, listing date se nikaali hui.

KYUN YEH RASTA. NSE ka IPO API sirf current issues deta hai (6 entries), history nahi. Par hamare
paas data/stock_history mein har stock ki poori price series hai - aur uski PEHLI date hi listing
date hai (jo stocks 2016 ke baad list hue).

TOH YEH KYA NIKALTA HAI:
  listing_date     - stock ki pehli trading date
  first_day_pct    - pehle din ka move (listing se close tak)
  d30_pct          - 30 session baad
  d250_pct         - 1 saal baad
  max_dd_pct       - listing ke baad ka sabse bada drawdown

SEEMA JO FILE MEIN LIKHI HAI. Jo stock 2016 se pehle list hua, uska "listing date" 2016-01-01
dikhega - woh uska IPO nahi, sirf hamare data ka shuru hai. Unhe alag flag kiya jata hai.

Usage
-----
  python build_ipo_history.py --candles data/stock_history --out docs/ipo_history.json
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

# THE ARCHIVE'S OWN START DATE, NOT A GUESS. 134 of the first 300 files begin on 2016-11-30 -
# that is when this repo's price history starts, not when those companies listed. Comparing against
# a hardcoded 2016-01-01 put every one of them into the "new listing" bucket and produced a
# +3671 per cent IPO return for KIOCL, which is simply ten years of ordinary holding.
ARCHIVE_START_TOLERANCE_DAYS = 20


def main() -> int:
    ap = argparse.ArgumentParser(description="IPO performance from listing dates.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    ap.add_argument("--max-files", type=int, default=0)
    args = ap.parse_args()

    import pandas as pd

    files = sorted(glob.glob(os.path.join(args.candles, "*.parquet")))
    if args.max_files:
        files = files[: args.max_files]
    print(f"files: {len(files):,}")
    if not files:
        raise SystemExit(f"{args.candles} mein kuch nahi mila")

    rows = []
    skipped = 0
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["date", "close"])
        except Exception:
            skipped += 1
            continue
        if len(d) < 5:
            skipped += 1
            continue
        d = d.dropna(subset=["close"])
        d = d[d["close"] > 0]
        if len(d) < 5:
            skipped += 1
            continue
        d["date"] = pd.to_datetime(d["date"])
        d = d.sort_values("date").reset_index(drop=True)
        c = d["close"].to_numpy(dtype="float64")
        first = d["date"].iloc[0]
        sym = Path(f).stem.replace("_NS", "")

        at_data_start = False   # set after the archive start is known
        row = {
            "symbol": sym,
            "listing_date": str(first.date()),
            "at_data_start": at_data_start,
            "first_close": round(float(c[0]), 2),
            "d30_pct": round((c[min(29, len(c) - 1)] / c[0] - 1) * 100, 2) if len(c) > 1 else None,
            "d250_pct": round((c[min(249, len(c) - 1)] / c[0] - 1) * 100, 2) if len(c) > 1 else None,
            "sessions": int(len(c)),
        }
        peak = c[0]
        mdd = 0.0
        for x in c:
            peak = max(peak, x)
            mdd = min(mdd, (x / peak - 1) * 100)
        row["max_dd_pct"] = round(mdd, 2)
        rows.append(row)

    if not rows:
        print("koi row nahi bani")
        return 1

    df = pd.DataFrame(rows)

    # the archive start is whatever date most symbols share as their first session
    first_counts = df["listing_date"].value_counts()
    archive_start = first_counts.index[0] if len(first_counts) else "2016-01-01"
    start_ts = pd.Timestamp(archive_start)
    print(f"archive start detected: {archive_start} "
          f"({int(first_counts.iloc[0]) if len(first_counts) else 0} symbols begin there)")
    df["at_data_start"] = pd.to_datetime(df["listing_date"]) <= start_ts + pd.Timedelta(
        days=ARCHIVE_START_TOLERANCE_DAYS)
    new_listings = df[~df["at_data_start"]]
    print(f"\n{len(df):,} symbols | {len(new_listings):,} listed after {archive_start} "
          f"| {skipped} files skipped")

    if len(new_listings):
        print(f"\nby listing year:")
        print(new_listings["listing_date"].str[:4].value_counts().sort_index().to_string())
        print(f"\nfirst 30 sessions after listing: mean {new_listings['d30_pct'].mean():+.2f}% "
              f"median {new_listings['d30_pct'].median():+.2f}%")
        print(f"first 250 sessions:              mean {new_listings['d250_pct'].mean():+.2f}% "
              f"median {new_listings['d250_pct'].median():+.2f}%")
        print(f"negative at 250 sessions:        {100*(new_listings['d250_pct']<0).mean():.1f}%")
        print(f"\nbest 5:")
        print(new_listings.nlargest(5, "d250_pct")[["symbol","listing_date","d250_pct"]].to_string(index=False))
        print(f"\nworst 5:")
        print(new_listings.nsmallest(5, "d250_pct")[["symbol","listing_date","d250_pct"]].to_string(index=False))

    out = {
        "source": "listing dates derived from the first session in data/stock_history",
        "symbols": len(df),
        "listed_after_2016": int(len(new_listings)),
        "archive_start": archive_start,
        "caveat": (f"Any symbol whose first session falls within {ARCHIVE_START_TOLERANCE_DAYS} days "
                   f"of {archive_start}, the archive start, was already trading "
                   f"when our data begins, so its listing date is not its IPO date and it is flagged "
                   f"at_data_start. NSE's own IPO API returns only current issues, so issue price "
                   f"and subscription are not in this file - only what price did after listing."),
        "summary": {
            "d30_mean_pct": round(float(new_listings["d30_pct"].mean()), 2) if len(new_listings) else None,
            "d250_mean_pct": round(float(new_listings["d250_pct"].mean()), 2) if len(new_listings) else None,
            "d250_median_pct": round(float(new_listings["d250_pct"].median()), 2) if len(new_listings) else None,
            "d250_negative_pct": round(100 * float((new_listings["d250_pct"] < 0).mean()), 1) if len(new_listings) else None,
        },
        "rows": df.to_dict(orient="records"),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
