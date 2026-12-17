#!/usr/bin/env python3
"""
build_charts_mf.py - mutual fund NAV charts, apni alag file mein.

KYUN ALAG. 4.77 million NAV rows hain. Jab woh stocks, ETFs aur macro series ke saath ek hi process mein
banaye gaye, sandbox ka 1.6 GB khatam ho gaya aur file likhi hi nahi gayi. Alag file ka matlab hai site
usse tab load karti hai jab koi fund kholta hai, aur baaki charts usse pehle aa jate hain.

CHUNAV. Har scheme ke poori history hai, par 21,715 schemes ke charts nahi ban sakte. Sabse lambi
history wali 150 schemes li jati hain - woh purani hain, aur unka chart dekhne layak hai.

Usage
-----
  python build_charts_mf.py --nav data/mf/nav_direct_growth.parquet --out docs/charts_mf.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DAILY_DAYS = 250
TOP_N = 150


def compact(dates, closes, daily_days=DAILY_DAYS):
    import pandas as pd
    s = pd.Series(closes, index=pd.to_datetime(dates)).dropna()
    s = s[s > 0].sort_index()
    if len(s) < 30:
        return []
    cutoff = s.index.max() - pd.Timedelta(days=365)
    recent, older = s[s.index >= cutoff], s[s.index < cutoff]
    out = []
    if len(older) > 10:
        out += [[d.strftime("%Y-%m-%d"), round(float(v), 3)]
                for d, v in older.resample("W").last().dropna().items()]
    out += [[d.strftime("%Y-%m-%d"), round(float(v), 3)] for d, v in recent.items()]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Mutual fund NAV charts, in their own file.")
    ap.add_argument("--nav", default="data/mf/nav_direct_growth.parquet")
    ap.add_argument("--out", default="docs/charts_mf.json")
    ap.add_argument("--top", type=int, default=TOP_N)
    args = ap.parse_args()

    import pyarrow.parquet as pqmod

    nav = Path(args.nav)
    if not nav.exists():
        print(f"{nav} nahi mila")
        return 1

    # PASS ONE: which schemes are worth charting, by row count. Nothing is materialised but counts.
    counts, meta = {}, {}
    pf = pqmod.ParquetFile(nav)
    for b in pf.iter_batches(batch_size=100_000, columns=["code", "scheme", "category"]):
        d = b.to_pandas()
        for code, g in d.groupby("code", sort=False):
            counts[code] = counts.get(code, 0) + len(g)
            if code not in meta:
                meta[code] = (str(g["scheme"].iloc[0])[:70], str(g["category"].iloc[0]))
    keep = set(sorted(counts, key=lambda k: -counts[k])[: args.top])
    print(f"schemes: {len(counts):,} | charting {len(keep)}")

    # PASS TWO: pull only those rows
    buckets = {}
    for b in pf.iter_batches(batch_size=100_000, columns=["code", "date", "nav"]):
        d = b.to_pandas()
        d = d[d["code"].isin(keep)].dropna(subset=["nav"])
        for code, g in d.groupby("code", sort=False):
            s = buckets.setdefault(code, {"d": [], "v": []})
            s["d"].append(g["date"].to_numpy())
            s["v"].append(g["nav"].to_numpy("float64"))

    import numpy as np
    rows = []
    for code, s in buckets.items():
        dates = np.concatenate(s["d"])
        vals = np.concatenate(s["v"])
        ser = compact(dates, vals)
        if len(ser) < 20:
            continue
        name, cat = meta.get(code, ("", ""))
        rows.append({"symbol": str(code), "name": name, "category": cat, "points": len(ser),
                     "last": ser[-1][1], "from": ser[0][0], "to": ser[-1][0], "series": ser})

    rows.sort(key=lambda r: -r["points"])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        fh.write('{"what":' + json.dumps(
            "Daily NAV for the last year and weekly before that, for the schemes with the longest "
            "history. Direct plans only, growth option only.") + ',"funds":[')
        for i, r in enumerate(rows):
            if i:
                fh.write(",")
            fh.write(json.dumps(r, separators=(",", ":")))
        fh.write("]}")

    print(f"  {len(rows)} funds -> {out} ({out.stat().st_size/1024/1024:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
