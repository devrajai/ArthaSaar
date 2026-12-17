#!/usr/bin/env python3
"""
build_proxies.py - do series jo ASLI nahi hain, aur woh saaf likhti hain.

Yeh file do cheezein publish karti hai jinke baare mein site ko jhooth bolna aasan hota:

1. INDIA 10-YEAR YIELD. RBI koi free daily series publish nahi karta. Jo hai woh gilt funds ke NAV se
   reconstruct kiya gaya hai - FRED ka monthly number anchor hai, aur beech ka daily movement gilt
   fund returns se aata hai. Columns khud batate hain: gilt_tri_index, fund_count,
   implied_yield_chg_bps. Yeh RBI ka number nahi hai.

2. MCX GOLD AUR SILVER. MCX ka apna free endpoint nahi hai. Jo hai woh COMEX price x USD/INR x
   (1 + customs duty) hai - filename khud kehta hai duty_adjusted_proxy. Yeh MCX ka settlement price
   nahi hai: local premium, basis aur MCX ka apna open interest isme nahi hain.

DONO "estimated" label ke saath publish hote hain, aur har card par likha jata hai ki woh kisse derived
hai. Ek proxy jo asli bataya jaye, asli series se bura hai.

Usage
-----
  python build_proxies.py --macro data/macro --out-dir docs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish the two derived series, labelled as derived.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out-dir", default="docs")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    macro = Path(args.macro)
    outd = Path(args.out_dir)
    outd.mkdir(parents=True, exist_ok=True)

    # ---------------- bond ----------------
    bp = macro / "india_10y_daily_hybrid.parquet"
    if bp.exists():
        b = pd.read_parquet(bp)
        b["date"] = pd.to_datetime(b["date"])
        b = b.dropna(subset=["india_10y_yield_pct"]).sort_values("date")
        col = "india_10y_yield_pct"
        series = [[str(d.date()), round(float(v), 3)] for d, v in zip(b["date"], b[col])]
        latest = float(b[col].iloc[-1])
        y = b["date"].dt.year
        annual = {str(int(k)): round(float(v), 2) for k, v in b.groupby(y)[col].mean().items()}
        bond = {
            "updated": str(b["date"].iloc[-1].date()),
            "series": series,
            "count": len(series),
            "latest": round(latest, 2),
            "low": round(float(b[col].min()), 2),
            "high": round(float(b[col].max()), 2),
            "annual_mean": annual,
            "estimated": True,
            "derived_from": ("Gilt fund NAV returns, anchored to the FRED monthly India 10-year series. "
                             "The daily movement comes from gilt fund returns, not from RBI."),
            "note": ("THIS IS NOT THE RBI SERIES. RBI publishes no free daily 10-year G-Sec series, so "
                     "this is reconstructed: FRED's monthly number sets the level and gilt fund returns "
                     "set the day-to-day change. The columns gilt_tri_index and fund_count in the source "
                     "file are what give it away. It tracks the direction and the shape; it will not "
                     "match the official yield to the basis point, and it should never be quoted as if "
                     "it were."),
        }
        (outd / "india_bond.json").write_text(json.dumps(bond, ensure_ascii=False, separators=(",", ":")))
        print(f"india_bond.json: {len(series):,} points, latest {latest:.2f}%, "
              f"range {bond['low']}-{bond['high']}")
    else:
        print(f"{bp} nahi mila, bond skip")

    # ---------------- mcx proxy ----------------
    mp = macro / "mcx_10y_duty_adjusted_proxy.csv"
    if mp.exists():
        m = pd.read_csv(mp)
        m["date"] = pd.to_datetime(m["date"])
        m = m.dropna(subset=["est_india_gold_10g_inr"]).sort_values("date")
        gold = [[str(d.date()), round(float(v))] for d, v in
                zip(m["date"], m["est_india_gold_10g_inr"])]
        silver = [[str(d.date()), round(float(v))] for d, v in
                  zip(m["date"], m["est_india_silver_1kg_inr"]) if pd.notna(v)]
        duties = sorted({round(float(x), 2) for x in m["customs_duty_pct"].dropna().unique()})
        mcx = {
            "updated": str(m["date"].iloc[-1].date()),
            "gold_10g": gold,
            "silver_1kg": silver,
            "count": len(gold),
            "latest_gold_10g": round(float(m["est_india_gold_10g_inr"].iloc[-1])),
            "latest_silver_1kg": (round(float(m["est_india_silver_1kg_inr"].iloc[-1]))
                                  if pd.notna(m["est_india_silver_1kg_inr"].iloc[-1]) else None),
            "duty_rates_seen": duties,
            "estimated": True,
            "derived_from": ("COMEX gold and silver in dollars, times USD/INR, times one plus the "
                             "customs duty in force on that date."),
            "note": ("THIS IS NOT AN MCX PRICE. MCX has no free endpoint. What is here is COMEX times "
                     "the rupee times the import duty, which is why the duty column takes five "
                     "different values across the series - 6, 10, 10.75, 12.5 and 15 per cent, each one "
                     "a real change in Indian customs duty. It misses the local premium, the basis "
                     "between MCX and COMEX, and MCX's own open interest. Use it for direction and for "
                     "the duty effect; do not quote it as the MCX close."),
        }
        (outd / "mcx_proxy.json").write_text(json.dumps(mcx, ensure_ascii=False, separators=(",", ":")))
        print(f"mcx_proxy.json: {len(gold):,} points, gold Rs {mcx['latest_gold_10g']:,} per 10g, "
              f"duty {duties}")
    else:
        print(f"{mp} nahi mila, MCX skip")

    return 0


if __name__ == "__main__":
    sys.exit(main())
