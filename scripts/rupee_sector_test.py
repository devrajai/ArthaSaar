#!/usr/bin/env python3
"""
rupee_sector_test.py - rupee girne par IT aur pharma chalta hai?

CLAIM. Jab rupee dollar ke against girta hai, export karne wali companies ko fayda hota hai - unka
revenue dollars mein, kharch rupee mein. Yeh India ki sabse purani market belief hai.

TEST. Jab USD/INR 20 din mein 2% ya zyada badhta hai (rupee girta hai), agle 20 aur 60 din mein IT
aur pharma ka return unke apne non-trigger dinon se behtar hota hai?

BASELINE KYUN. Rupee girne ke dinon mein poora market gir sakta hai. Isliye comparison same sector ke
normal dinon se hai - warna market ki girawat rupee ka effect lag jati.

Usage
-----
  python rupee_sector_test.py --macro data/macro --candles data/stock_history --out docs/rupee_sector.json
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

COST = 0.17
TRIGGER_PCT = 2.0
LOOKBACK = 20
HORIZONS = (20, 60)

IT = {"INFY", "TCS", "WIPRO", "HCLTECH", "TECHM", "LTIM", "MPHASIS", "PERSISTENT",
      "COFORGE", "LTTS", "KPITTECH", "CYIENT", "TATAELXSI", "SONACOMS"}
PHARMA = {"SUNPHARMA", "DRREDDY", "CIPLA", "DIVISLAB", "LUPIN", "AUROPHARMA", "TORNTPHARM",
          "ALKEM", "BIOCON", "GLENMARK", "IPCALAB", "ZYDUSLIFE", "LAURUSLABS", "AJANTPHARM",
          "NATCOPHARM", "GRANULES"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Does a falling rupee lift IT and pharma?")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    fx_path = os.path.join(args.macro, "usd_inr.parquet")
    if not os.path.exists(fx_path):
        raise SystemExit(f"{fx_path} nahi mila")
    fx = pd.read_parquet(fx_path)
    fx["date"] = pd.to_datetime(fx["date"])
    fx = fx.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    fx["chg"] = fx["close"].pct_change(LOOKBACK) * 100
    trig = set(fx.loc[fx["chg"] >= TRIGGER_PCT, "date"].dt.normalize())
    print(f"USD/INR: {len(fx):,} rows | {fx['date'].min().date()} to {fx['date'].max().date()}")
    print(f"rupee fell {TRIGGER_PCT}%+ over {LOOKBACK} sessions on {len(trig):,} days")
    if len(trig) < 30:
        print("itne trigger dinon se kuch nahi nikalega")
        return 1

    acc = {g: {h: {"t": [], "b": []} for h in HORIZONS} for g in ("IT", "PHARMA")}
    files = sorted(glob.glob(os.path.join(args.candles, "*.parquet")))
    print(f"stock files: {len(files):,}")
    used = {"IT": 0, "PHARMA": 0}
    for f in files:
        sym = Path(f).stem.replace("_NS", "")
        grp = "IT" if sym in IT else ("PHARMA" if sym in PHARMA else None)
        if not grp:
            continue
        try:
            d = pd.read_parquet(f, columns=["date", "close"])
        except Exception:
            continue
        d = d.dropna(subset=["close"])
        d = d[d["close"] > 0]
        if len(d) < 120:
            continue
        d["date"] = pd.to_datetime(d["date"]).dt.normalize()
        d = d.sort_values("date").reset_index(drop=True)
        c = d["close"].to_numpy(dtype="float64")
        is_t = d["date"].isin(trig).to_numpy()
        used[grp] += 1
        for h in HORIZONS:
            if len(c) <= h:
                continue
            fwd = (c[h:] / c[:-h] - 1) * 100
            if is_t[:-h].any():
                acc[grp][h]["t"].append(fwd[is_t[:-h]])
            if (~is_t[:-h]).any():
                acc[grp][h]["b"].append(fwd[~is_t[:-h]])

    print(f"sector symbols: IT {used['IT']}, PHARMA {used['PHARMA']}")
    if not used["IT"] and not used["PHARMA"]:
        print("koi sector symbol nahi mila")
        return 1

    out = {"trigger_pct": TRIGGER_PCT, "lookback": LOOKBACK, "trigger_days": len(trig),
           "sectors": {}, "note": ""}
    lines = []
    for g in ("IT", "PHARMA"):
        for h in HORIZONS:
            if not acc[g][h]["t"] or not acc[g][h]["b"]:
                continue
            t = np.concatenate(acc[g][h]["t"]).astype("float32")
            b = np.concatenate(acc[g][h]["b"]).astype("float32")
            if len(t) < 200:
                continue
            tm, bm = float(t.mean()), float(b.mean())
            edge = tm - bm
            out["sectors"].setdefault(g, {})[f"{h}d"] = {
                "trigger_n": int(len(t)), "trigger_mean_pct": round(tm, 3),
                "baseline_n": int(len(b)), "baseline_mean_pct": round(bm, 3),
                "edge_pts": round(edge, 3), "net_after_cost_pct": round(edge - COST, 3),
                "verdict": "survives" if edge - COST > 0 else "fails",
            }
            lines.append(f"{g:<7} {h:>2}d: rupee-fall days {tm:+.3f}% vs other days {bm:+.3f}% "
                         f"| edge {edge:+.3f} pts | net {edge-COST:+.3f}% -> "
                         f"{'survives' if edge-COST > 0 else 'fails'}")

    print()
    print("\n".join(lines) if lines else "kuch nateeja nahi")
    out["note"] = (f"A trigger day is one where USD/INR rose at least {TRIGGER_PCT} per cent over "
                   f"{LOOKBACK} sessions. Forward returns compare against the same sector's own "
                   f"non-trigger days, so a market-wide fall is not counted as a rupee effect. "
                   + " ".join(lines))
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
