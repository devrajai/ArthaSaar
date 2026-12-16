#!/usr/bin/env python3
"""
build_bulk_deals_json.py - bulk aur block deals site ke liye, client ke naam ke saath.

KYA YEH DEALS MEIN ALAG HAI. NSE ka bulk.csv client ka naam deta hai - kaun khareeda. Woh
information price mein nahi hoti. Block deals ka discount ~0 nikla kyunki woh reference price ke
+-1% band mein execute hote hain; asli discount bulk deals mein hota hai.

SEEMA JO FILE MEIN LIKHI HAI. NSE ka bulk.csv sirf US DIN ka data deta hai - 178 rows, ek hi date.
Das saal ka history free mein nahi milta. Toh yeh file aaj se aage bharegi; jo din pehle ke nahi
hain woh nahi hain. Ek saal mein ~250 din banenge.

Usage
-----
  python build_bulk_deals_json.py --parquet data/nse/bulk_deals.parquet --out docs/bulk_deals.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish bulk and block deals for the site.")
    ap.add_argument("--parquet", default="data/nse/bulk_deals.parquet")
    ap.add_argument("--out", default="")
    ap.add_argument("--limit", type=int, default=400)
    args = ap.parse_args()

    import pandas as pd

    p = Path(args.parquet)
    if not p.exists():
        print(f"{p} nahi mila")
        return 1

    d = pd.read_parquet(p)
    if d.empty:
        print("koi deal nahi")
        return 1

    d["qty"] = pd.to_numeric(d["qty"], errors="coerce")
    d["price"] = pd.to_numeric(d["price"], errors="coerce")
    d["value_cr"] = (d["qty"] * d["price"] / 1e7).round(2)
    d = d.dropna(subset=["qty", "price"])
    d = d.sort_values(["date", "value_cr"], ascending=[False, False])

    days = sorted(d["date"].unique(), reverse=True)
    rows = d.head(args.limit)

    # who is behind the buying, by name - the part the price cannot tell you
    by_client = (d.groupby("client")["value_cr"].sum()
                 .sort_values(ascending=False).head(12).reset_index())
    by_symbol = (d.groupby("symbol")["value_cr"].sum()
                 .sort_values(ascending=False).head(12).reset_index())

    out = {
        "as_of": days[0] if days else None,
        "days_covered": len(days),
        "deals": int(len(d)),
        "note": (f"{len(days)} session{'s' if len(days) != 1 else ''} of deals, {len(d):,} rows. "
                 f"NSE serves only the current day's bulk file, so history starts when this "
                 f"collector started rather than ten years ago - unlike every other table on this "
                 f"site, this one cannot be backfilled. Bulk deals carry the client name, which is "
                 f"the part the price does not tell you. Value is quantity times price, the traded "
                 f"value, not a recommendation."),
        "caveat": ("A deal is a completed trade, not a signal. This site has not tested whether "
                   "bulk-deal buying precedes anything, and until it does, the table says who "
                   "traded and how much - nothing about what happens next."),
        "rows": rows[["date", "deal_type", "symbol", "company", "client", "side",
                      "qty", "price", "value_cr"]].to_dict(orient="records"),
        "top_clients": by_client.to_dict(orient="records"),
        "top_symbols": by_symbol.to_dict(orient="records"),
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        import os
        print(f"wrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")

    print(f"days: {len(days)} | deals: {len(d)} | top: {days[0] if days else '-'}")
    print(f"biggest: {rows.iloc[0]['symbol']} {rows.iloc[0]['client'][:30]} "
          f"₹{rows.iloc[0]['value_cr']} Cr")
    return 0


if __name__ == "__main__":
    sys.exit(main())
