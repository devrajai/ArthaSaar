#!/usr/bin/env python3
"""
build_delisted.py - woh stocks jo archive mein hain par aaj trade nahi karte.

KYUN YEH SABSE ZAROORI FILE HAI. Har backtest is repo mein survivors par chala hai. Jo companies mari,
woh docs/universe.json mein nahi hain, toh koi bhi test unhe kabhi dekha hi nahi. Aur woh gir kar mari.

Repo ne khud naapa tha ki Nifty se nikalne wale stocks ne -15.3% kiya. Wahi bias har number mein hai -
294 grid tests, 12 rules, gap fill, BTST, sab mein.

DATA PEHLE SE MAUJOOD HAI. data/stock_history mein 3,524 files hain aur universe mein 2,656. Woh 868 ka
farq hi asli sawaal hai: kaunse mare, kaunse sirf universe se chhoot gaye, aur mare wale ne kya kiya.

TEEN CATEGORY
  delisted   aakhri session 60 din se purana hai - yeh mare hain
  missing    aakhri session taaza hai par universe mein nahi - coverage gap hai
  other      ETFs aur doosri series jo stock folder mein aa gayi hain

Usage
-----
  python build_delisted.py --history data/stock_history --universe docs/universe.json --out docs/delisted.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DELISTED_DAYS = 60


def main() -> int:
    ap = argparse.ArgumentParser(description="Which symbols stopped trading, and what they did before.")
    ap.add_argument("--history", default="data/stock_history")
    ap.add_argument("--universe", default="docs/universe.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    hist = Path(args.history)
    files = sorted(hist.glob("*.parquet"))
    if not files:
        print(f"{hist} mein koi parquet nahi")
        return 1

    uni = set()
    try:
        u = json.loads(Path(args.universe).read_text(encoding="utf-8"))
        uni = {r["symbol"] for r in u.get("rows", []) if r.get("symbol")}
    except Exception as e:
        print(f"universe padh nahi paya: {str(e)[:60]}")

    rows = []
    newest_overall = None
    for f in files:
        sym = f.stem.replace("_NS", "")
        try:
            d = pd.read_parquet(f, columns=["date", "close"])
        except Exception:
            continue
        if not len(d):
            continue
        d["date"] = pd.to_datetime(d["date"])
        d = d.dropna(subset=["close"])
        d = d[d["close"] > 0].sort_values("date")
        if len(d) < 20:
            continue
        last = d["date"].iloc[-1]
        if newest_overall is None or last > newest_overall:
            newest_overall = last

        c = d["close"].to_numpy("float64")
        rows.append({
            "symbol": sym,
            "first": d["date"].iloc[0].strftime("%Y-%m-%d"),
            "last": last.strftime("%Y-%m-%d"),
            "sessions": int(len(c)),
            "first_close": round(float(c[0]), 2),
            "last_close": round(float(c[-1]), 2),
            "total_return_pct": round(float((c[-1] / c[0] - 1) * 100), 2),
            "in_universe": sym in uni,
        })

    if not rows:
        print("koi usable series nahi")
        return 1

    df = pd.DataFrame(rows)
    df["days_since_last"] = (newest_overall - pd.to_datetime(df["last"])).dt.days

    # ETFs and other series landed in the stock folder; a symbol that never left is not delisted
    df["category"] = np.where(df["days_since_last"] > DELISTED_DAYS, "delisted",
                              np.where(~df["in_universe"], "missing", "current"))

    delisted = df[df["category"] == "delisted"].sort_values("days_since_last")
    missing = df[df["category"] == "missing"]
    current = df[df["category"] == "current"]

    # THE NUMBER THAT MATTERS. What did the ones that died actually return, against the ones alive?
    d_ret = delisted["total_return_pct"].dropna()
    c_ret = current["total_return_pct"].dropna()

    out = {
        "as_of": newest_overall.strftime("%Y-%m-%d"),
        "symbols": int(len(df)),
        "in_universe": int(df["in_universe"].sum()),
        "delisted": int(len(delisted)),
        "missing_from_universe": int(len(missing)),
        "current": int(len(current)),
        "survivorship": {
            "delisted_median_return_pct": round(float(d_ret.median()), 2) if len(d_ret) else None,
            "delisted_mean_return_pct": round(float(d_ret.mean()), 2) if len(d_ret) else None,
            "delisted_negative_pct": round(100 * float((d_ret < 0).mean()), 1) if len(d_ret) else None,
            "current_median_return_pct": round(float(c_ret.median()), 2) if len(c_ret) else None,
            "current_mean_return_pct": round(float(c_ret.mean()), 2) if len(c_ret) else None,
            "gap_median_pts": (round(float(c_ret.median() - d_ret.median()), 2)
                               if len(d_ret) and len(c_ret) else None),
            "note": ("The gap is what every backtest on this site has been missing. A test run only on "
                     "the current universe never sees the returns below - and those are the returns of "
                     "the companies that left."),
        },
        "delisted_rows": delisted.head(400)[
            ["symbol", "first", "last", "sessions", "first_close", "last_close",
             "total_return_pct", "days_since_last"]].to_dict(orient="records"),
        "missing_rows": missing.head(300)[
            ["symbol", "first", "last", "sessions", "last_close", "total_return_pct"]
        ].to_dict(orient="records"),
        "what": ("Symbols that stopped trading, measured against the ones still going. The universe file "
                 "holds what trades today; this holds what did not survive it."),
        "note": ("A delisted symbol is one whose last session is more than "
                 f"{DELISTED_DAYS} days behind the newest session in the archive. Returns are first to "
                 "last close in the file, not adjusted for splits, so treat the level as indicative "
                 "and the sign as the finding."),
    }

    print(f"as of {out['as_of']} | {out['symbols']:,} symbols")
    print(f"  current            {out['current']:>5,}")
    print(f"  delisted           {out['delisted']:>5,}")
    print(f"  missing from univ  {out['missing_from_universe']:>5,}")
    s = out["survivorship"]
    print(f"\ndelisted median return: {s['delisted_median_return_pct']}% "
          f"| negative {s['delisted_negative_pct']}%")
    print(f"current  median return: {s['current_median_return_pct']}%")
    print(f"GAP (current minus delisted): {s['gap_median_pts']} points")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        import os
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
