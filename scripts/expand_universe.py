#!/usr/bin/env python3
"""
expand_universe.py - bhavcopy mein jo symbols hain par universe mein nahi, unhe add karo.

GAP. Aaj ke bhavcopy test mein 3,719 rows aur 3,718 symbols mile. docs/universe.json mein 2,656 hain.
Farq sirf ginti ka nahi hai - SME stocks (series SM), BE, ST, aur sovereign gold bonds (GB) universe
mein hain hi nahi, toh site unhe kabhi dikhati nahi.

YEH KYA KARTA HAI. Purane universe ko rakhta hai, naye symbols ko unke series ke saath add karta hai,
aur har naye symbol ko `new: true` mark karta hai taaki site bata sake ki uska koi itihaas nahi hai.
Ek naya symbol jiska 20 din ka data hai woh purane symbol jaisa nahi dikhna chahiye.

KYA NAHI KARTA. Purane symbol ka koi field nahi badalta. Ek bhi symbol nahi hatata.

Usage
-----
  python expand_universe.py --universe docs/universe.json --bhavcopy <parquet> --out docs/universe.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# EQUITY SERIES ONLY. The bhavcopy also carries government securities (GS), sovereign gold bonds
# (GB), debentures (BZ) and index values (IV) - 916 symbols in all. Adding them to a stock universe
# would triple the count and fill the screener with 100-rupee gilts that no reader came for. EQ is the
# main board, SM is SME, BE and ST are the trade-to-trade and periodic call auction series, and all
# four are companies.
KEEP_SERIES = {"EQ", "SM", "BE", "ST"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Add symbols the bhavcopy knows and the universe does not.")
    ap.add_argument("--universe", default="docs/universe.json")
    ap.add_argument("--bhavcopy", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import pandas as pd

    up = Path(args.universe)
    u = json.loads(up.read_text(encoding="utf-8")) if up.exists() else {"rows": []}
    rows = u.get("rows", [])
    have = {r.get("symbol") for r in rows}

    b = pd.read_parquet(args.bhavcopy)
    if "symbol" not in b.columns:
        print(f"bhavcopy mein symbol column nahi: {list(b.columns)[:8]}")
        return 1
    b["symbol"] = b["symbol"].astype(str).str.strip()
    b["series"] = b["series"].astype(str).str.strip() if "series" in b.columns else ""
    latest = b.sort_values("date").groupby("symbol").last().reset_index()

    added = []
    for _, r in latest.iterrows():
        sym = r["symbol"]
        if not sym or sym in have:
            continue
        if r["series"] not in KEEP_SERIES:
            continue
        added.append({
            "symbol": sym,
            "name": sym,
            "series": r["series"],
            "close": round(float(r["close"]), 2) if pd.notna(r.get("close")) else None,
            "volume": int(r["volume"]) if pd.notna(r.get("volume")) else None,
            "new": True,
            "note": "Added from the bhavcopy; this symbol has no history in the archive yet.",
        })

    out_rows = rows + added
    by_series = {}
    for r in out_rows:
        s = r.get("series") or "?"
        by_series[s] = by_series.get(s, 0) + 1

    out = dict(u)
    out["rows"] = out_rows
    out["count"] = len(out_rows)
    out["by_series"] = by_series
    out["added_at"] = str(latest["date"].max()) if len(latest) else None
    out["note"] = (
        f"{len(added)} symbols added from the bhavcopy that the universe did not carry. They are "
        "marked new because the archive has no history for them - a symbol with twenty sessions "
        "should not be presented like one with ten years.")

    print(f"before: {len(rows):,} | adding {len(added):,} | after: {len(out_rows):,}")
    print(f"by series: {by_series}")
    for r in added[:8]:
        print(f"  + {r['symbol']:<14} {r['series']:<3} {r['close']}")

    if args.dry_run:
        print("\ndry run - nothing written")
        return 0
    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
