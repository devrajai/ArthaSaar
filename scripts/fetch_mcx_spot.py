#!/usr/bin/env python3
"""
fetch_mcx_spot.py - MCX India ka spot price, roz.

KYUN YEH NAYA HAI. Maine pehle likha tha ki MCX ka koi free source nahi hai, aur COMEX price MCX price
nahi hai kyunki import duty aur rupee beech mein hain. Woh aadha sach tha: MCX ka apna endpoint band
hai, par PyPI par `mcx-data` package hai jo MCX ki spot page aur archive dono se data leta hai. Yeh
wahi package use karta hai.

DO MODE
  --recent    aaj ka spot price, saare commodities aur locations
  --archive   date range se history, commodity filter ke saath

Yeh file CSV likhti hai, parquet nahi - kyunki CSV git mein diff dikhata hai aur parquet nahi, aur ek
roz badalne wali file par diff dekhna zaroori hai.

SEEMA. Package MCX ki HTML page parse karta hai. Agar MCX layout badle to yeh toot jayega, aur tootega
saaf - zero rows, exception ke saath.

Usage
-----
  python fetch_mcx_spot.py --recent --out data/mcx/spot_recent.csv
  python fetch_mcx_spot.py --archive --from 01/12/2026 --to 17/12/2026 --commodity GOLD --out data/mcx/gold.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="MCX spot prices, free, via the mcx-data package.")
    ap.add_argument("--recent", action="store_true")
    ap.add_argument("--archive", action="store_true")
    ap.add_argument("--from", dest="from_date", default="")
    ap.add_argument("--to", dest="to_date", default="")
    ap.add_argument("--commodity", default="ALL")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    try:
        import mcxdata
    except ImportError:
        print("mcx-data not installed. pip install mcx-data")
        return 1

    try:
        if args.recent:
            df = mcxdata.mcx.get_spot_recent()
        elif args.archive:
            if not (args.from_date and args.to_date):
                print("--archive needs --from and --to as DD/MM/YYYY")
                return 1
            df = mcxdata.mcx.get_spot_archive(from_date=args.from_date,
                                              to_date=args.to_date,
                                              commodity=args.commodity)
        else:
            print("pick --recent or --archive")
            return 1
    except Exception as e:
        print(f"MCX fetch failed: {type(e).__name__}: {str(e)[:160]}")
        print("The package parses MCX's HTML page, so a layout change breaks it here rather than "
              "silently producing wrong numbers.")
        return 1

    if df is None or len(df) == 0:
        print("MCX returned no rows")
        return 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"{len(df):,} rows -> {out}")
    print(f"columns: {list(df.columns)}")
    print(df.head(3).to_string(index=False)[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
