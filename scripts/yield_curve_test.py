#!/usr/bin/env python3
"""
yield_curve_test.py - US yield curve invert hone par Nifty kya karta hai?

CLAIM. Jab short-term yield long-term se zyada ho jaye (curve invert), 6-18 mahine mein recession aur
equity correction aata hai. Yeh recession forecasting ka sabse purana signal hai.

KYA TEST KAR RAHE HAIN. Jab 3-month yield 10-year se upar chala jaye, agle 63, 126 aur 252 session
mein Nifty ka return unke normal dinon se kam hai?

EK ZAROORI BAAT. Inversion ek STATE hai, event nahi - mahino tak rehta hai. Toh har inverted din ko
alag ginna galat hoga; woh ek hi episode ko sau baar gin dega. Isliye har inversion EPISODE ko ek baar
gina jata hai: jis din curve negative hua, wahi entry point.

Usage
-----
  python yield_curve_test.py --macro data/macro --out docs/yield_curve.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

COST = 0.17
HORIZONS = (63, 126, 252)


def main() -> int:
    ap = argparse.ArgumentParser(description="Does a US yield-curve inversion precede Nifty weakness?")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    def load(name):
        p = os.path.join(args.macro, name + ".parquet")
        if not os.path.exists(p):
            return None
        d = pd.read_parquet(p)
        d["date"] = pd.to_datetime(d["date"])
        return d.dropna(subset=["close"]).sort_values("date").set_index("date")["close"]

    short = load("us_13w_yield")
    long_ = load("us_10y_yield")
    nifty = load("nifty_index")
    if short is None or long_ is None:
        raise SystemExit("us_13w_yield ya us_10y_yield nahi mila - fetch_macro_more.py chalao")
    if nifty is None:
        raise SystemExit("nifty_index nahi mila")

    spread = (long_ - short).dropna()
    print(f"spread: {len(spread):,} days | {spread.index.min().date()} to {spread.index.max().date()}")
    print(f"range {spread.min():.2f} to {spread.max():.2f} | inverted on {100*(spread<0).mean():.1f}% of days")

    # one entry per EPISODE, not per day
    neg = (spread < 0).to_numpy()
    dates = spread.index
    entries = []
    for i in range(1, len(neg)):
        if neg[i] and not neg[i - 1]:
            entries.append(dates[i])
    print(f"inversion episodes (first day of each): {len(entries)}")

    n = nifty.reset_index()
    n.columns = ["date", "close"]
    n["date"] = pd.to_datetime(n["date"]).dt.normalize()
    n = n.sort_values("date").reset_index(drop=True)
    c = n["close"].to_numpy(dtype="float64")
    dnum = n["date"].to_numpy().astype("datetime64[D]").astype("int32")

    out = {"inverted_pct_of_days": round(100 * float((spread < 0).mean()), 1),
           "episodes": len(entries), "horizons": {}, "note": ""}
    lines = []
    for h in HORIZONS:
        fwd_all = (c[h:] / c[:-h] - 1) * 100
        m = np.zeros(len(fwd_all), dtype=bool)
        for e in entries:
            i = int(np.searchsorted(dnum, np.datetime64(e).astype("datetime64[D]").astype("int32")))
            if 0 <= i < len(fwd_all):
                m[i] = True
        if m.sum() < 3:
            lines.append(f"{h:>3}d: only {int(m.sum())} episodes landed in range, too few to judge")
            continue
        a = fwd_all[m]
        b = fwd_all[~m]
        edge = float(a.mean() - b.mean())
        out["horizons"][f"{h}d"] = {
            "episode_n": int(m.sum()), "episode_mean_pct": round(float(a.mean()), 2),
            "normal_mean_pct": round(float(b.mean()), 2),
            "edge_pts": round(edge, 3),
            "verdict": "supports" if edge < -COST else ("no edge" if abs(edge) < COST else "opposite"),
        }
        lines.append(f"{h:>3}d: after an inversion began {a.mean():+.2f}% (n={int(m.sum())}) vs "
                     f"otherwise {b.mean():+.2f}% | edge {edge:+.2f} pts -> "
                     f"{out['horizons'][f'{h}d']['verdict']}")

    print()
    print("\n".join(lines))
    out["note"] = ("An entry is the first day of each inversion episode, not every inverted day - "
                   "inversion lasts months and counting each day would weight one episode hundreds "
                   "of times. With so few episodes this is a small sample and the verdict reflects "
                   "direction, not a tradeable edge. " + " ".join(lines))
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
