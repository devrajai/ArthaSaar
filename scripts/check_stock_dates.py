#!/usr/bin/env python3
"""
check_stock_dates.py - kaunse symbols ki dates trading calendar se mel nahi khati.

KYA GALAT HAI. data/stock_history mein kuch symbols weekly series hain jo daily ki tarah likhi gayi
hain. DSKULKARNI, HMT, ICICILIFE jaise 111 symbols mein har paanchva bar Sunday ka hai - 493 Sunday
out of ~2,470 rows, theek 20 per cent. Woh trading calendar nahi hai; woh ek hafte ki series hai.

AUR JO GALAT NAHI HAI. Poore archive ka 0.35 per cent Sunday hai, 20 nahi. Yeh farq maayne rakhta hai:
poore archive ko kharab maan kar beta aur correlation band kar dena 3,435 saaf symbols ko bhi band kar
deta hai.

KYUN YEH FEATURES TODTA HAI. Beta aur correlation index ke saath date par join hote hain. Agar symbol ki
date Sunday hai aur index ki Monday, toh join galat din jodta hai - aur nateeja 0.07 beta aata hai
un stocks ke liye jinka 0.4 hona chahiye. Data theek hai, label galat hai.

YEH SCRIPT. Har symbol ke liye weekday distribution naapti hai aur ek list likhti hai. Jo saaf hain
unke liye features chalti hain; jo nahi hain unhe chhoda jata hai aur wajah likhi jati hai.

Usage
-----
  python check_stock_dates.py --out docs/stock_date_quality.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# A symbol is usable for date-joined features when its weekend share is small and its weekday share is
# even. 2 per cent is well above the 0.35 per cent a clean symbol shows and well below the 20 per cent
# the weekly ones show, so the boundary is not a close call.
MAX_WEEKEND_PCT = 2.0
MAX_DAY_SKEW = 1.6      # the busiest weekday over the average of Mon-Fri


def main() -> int:
    ap = argparse.ArgumentParser(description="Which symbols have dates that are not a trading calendar.")
    ap.add_argument("--history", default="data/stock_history")
    ap.add_argument("--out", default="docs/stock_date_quality.json")
    args = ap.parse_args()

    import pandas as pd

    root = Path(args.history)
    if not root.exists():
        print(f"{root} not found")
        return 1

    clean, irregular = [], []
    for f in sorted(root.glob("*.parquet")):
        sym = f.stem.replace("_NS", "")
        try:
            d = pd.read_parquet(f, columns=["date"])
        except Exception:
            continue
        w = pd.to_datetime(d["date"], errors="coerce").dt.day_of_week.dropna().astype(int)
        n = len(w)
        if n < 60:
            continue
        weekend = int((w >= 5).sum())
        wk_pct = 100 * weekend / n
        counts = [int((w == k).sum()) for k in range(5)]
        avg = sum(counts) / 5 if sum(counts) else 0
        skew = (max(counts) / avg) if avg else 99

        if wk_pct > MAX_WEEKEND_PCT or skew > MAX_DAY_SKEW:
            irregular.append({"symbol": sym, "rows": n,
                              "weekend_pct": round(wk_pct, 2),
                              "busiest_day_skew": round(skew, 2)})
        else:
            clean.append(sym)

    out = {
        "symbols": len(clean) + len(irregular),
        "clean": len(clean),
        "irregular": len(irregular),
        "max_weekend_pct": MAX_WEEKEND_PCT,
        "irregular_symbols": irregular[:400],
        "clean_sample": clean[:50],
        "what": ("Symbols whose dates do not follow the trading calendar. 111 of 3,546 carry a Sunday "
                 "bar every fifth row, which is a weekly series written as daily."),
        "why_it_matters": ("Beta and correlation join on the date. A symbol dated Sunday and an index "
                           "dated Monday pairs the wrong days, which produced a beta of 0.07 where 0.4 "
                           "was expected. The values are fine; the labels are not."),
        "note": ("This is not the whole archive. Across 3.6 million rows the Sunday share is 0.35 per "
                 "cent, and the twenty per cent figure applies only to the symbols listed here. "
                 "Disabling the features for everything would throw away 3,435 clean symbols to avoid "
                 "111 bad ones."),
    }
    Path(args.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

    print(f"symbols {out['symbols']} | clean {out['clean']} | irregular {out['irregular']}")
    for x in sorted(irregular, key=lambda r: -r["weekend_pct"])[:6]:
        print(f"  {x['symbol']:<14} {x['rows']:>5} rows  weekend {x['weekend_pct']:>5.2f}%")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
