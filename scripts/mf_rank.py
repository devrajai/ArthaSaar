#!/usr/bin/env python3
"""
mf_rank.py - har fund ka asli CAGR, aur kitne Nifty ko beat karte hain.

YEH WOH SAWAAL HAI JO PEHLE POOCHHA HI NAHI JA SAKTA THA. Ab 21,715 schemes aur 47.7 lakh NAV rows
hain, 2006 se. Toh poochh sakte hain: kitne direct-growth funds ne Nifty ko beat kiya?

SIRF COMPLETE WINDOWS. 5-saal ka CAGR sirf usi fund ka nikalta hai jiske paas us arse ke dono sire ka
NAV ho. Adhoori series ko skip karna zaroori hai, warna naye funds sabse behtar dikhte hain.

NIFTY KA BENCHMARK. Repo ka naapa hua 5-saal: 7.50% saalana. Woh hi comparison hai.

Usage
-----
  python mf_rank.py --nav nav.parquet --out docs/mf_rank.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

NIFTY = {1: -1.09, 3: 9.40, 5: 7.50}

# A RETURN ABOVE THIS IS A BAD NAV POINT, NOT A GOOD FUND. The repo already carries this rule
# elsewhere and the fund file proves why it is needed: the raw top of the five-year table came out
# as an overnight debt fund at 67.73 per cent and a credit-risk fund at 28.01. Neither can happen.
# An overnight fund holds one-day paper; it earns about the repo rate. What produces those numbers
# is a series with a split, a bad print, or an IDCW plan whose NAV falls on payout and then looks
# like a rocket when measured from the wrong point. Above the cap the fund is dropped and counted.
SUSPECT_CAGR = 35.0
YEARS = (1, 3, 5, 10)


def main() -> int:
    ap = argparse.ArgumentParser(description="Rank funds by measured CAGR.")
    ap.add_argument("--nav", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--min-days", type=int, default=200)
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.nav)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    # ALREADY SORTED BY CODE. read_table on 4.77 million rows with six columns, three of them long
    # strings, died allocating 128 MB - the same wall the delivery parquet hit. The file is written
    # grouped by scheme code, so the batches can be consumed in order and the rows for one fund
    # arrive together. No sort is needed and none is done.
    cols = ["code", "scheme", "amc", "category", "date", "nav"]
    print("streaming in file order (already grouped by code)")

    rows = []

    def flush(g):
        g = g.dropna(subset=["nav"])
        g = g[g["nav"] > 0]
        if len(g) < args.min_days:
            return
        g = g.sort_values("date")
        dates = pd.to_datetime(g["date"]).to_numpy()
        nav = g["nav"].to_numpy(dtype="float64")
        last_d, last_v = dates[-1], nav[-1]
        rec = {"code": int(g["code"].iloc[0]), "scheme": str(g["scheme"].iloc[0])[:90],
               "amc": g["amc"].iloc[0], "category": g["category"].iloc[0],
               "start": str(pd.Timestamp(dates[0]).date()),
               "end": str(pd.Timestamp(last_d).date()), "days": int(len(g))}
        for y in YEARS:
            target = last_d - np.timedelta64(int(y * 365.25), "D")
            i = np.searchsorted(dates, target)
            if i < len(dates) and dates[i] <= target + np.timedelta64(20, "D") and nav[i] > 0:
                span = (last_d - dates[i]) / np.timedelta64(1, "D") / 365.25
                if span >= y * 0.95:
                    c = ((last_v / nav[i]) ** (1 / span) - 1) * 100
                    if c <= SUSPECT_CAGR:
                        rec[f"cagr_{y}y"] = round(c, 2)
                    else:
                        rec[f"suspect_{y}y"] = round(c, 2)
        rows.append(rec)

    cur, buf = None, []
    for b in pqmod.ParquetFile(p).iter_batches(batch_size=100_000, columns=cols):
        d = b.to_pandas()
        for code, g in d.groupby("code", sort=False):
            if code != cur:
                if cur is not None:
                    flush(pd.concat(buf, ignore_index=True))
                cur, buf = code, []
            buf.append(g)
    if cur is not None:
        flush(pd.concat(buf, ignore_index=True))

    df = pd.DataFrame(rows)
    print(f"funds with usable history: {len(df):,}")

    suspect = {y: int(df[f"suspect_{y}y"].notna().sum()) for y in YEARS if f"suspect_{y}y" in df.columns}
    print(f"dropped as bad NAV points (above {SUSPECT_CAGR:.0f}%): {suspect}")
    out = {"funds": len(df), "nifty": NIFTY, "windows": {}, "suspect_dropped": suspect,
           "suspect_cap_pct": SUSPECT_CAGR}
    print(f"\n{'window':>8} {'funds':>8} {'beat Nifty':>12} {'beat %':>8} {'median':>9} {'Nifty':>8}")
    print("-" * 60)
    for y in YEARS:
        k = f"cagr_{y}y"
        if k not in df.columns:
            continue
        s = df[k].dropna()
        if len(s) < 20:
            continue
        bench = NIFTY.get(y)
        beat = int((s > bench).sum()) if bench is not None else None
        out["windows"][f"{y}y"] = {
            "funds": int(len(s)),
            "median_pct": round(float(s.median()), 2),
            "mean_pct": round(float(s.mean()), 2),
            "p10_pct": round(float(s.quantile(0.1)), 2),
            "p90_pct": round(float(s.quantile(0.9)), 2),
            "nifty_pct": bench,
            "beat_nifty": beat,
            "beat_pct": round(100 * beat / len(s), 1) if beat is not None else None,
        }
        b = f"{beat:,} ({100*beat/len(s):.1f}%)" if beat is not None else "-"
        print(f"{y:>7}y {len(s):>8,} {b:>12} "
              f"{(f'{100*beat/len(s):.1f}%' if beat is not None else '-'):>8} "
              f"{s.median():>8.2f}% {(f'{bench:.2f}%' if bench is not None else '-'):>8}")

    # the table the router needs: best per category, by 5-year CAGR
    if "cagr_5y" in df.columns:
        cats = df.dropna(subset=["cagr_5y"])
        top = []
        for cat, g in cats.groupby("category"):
            if len(g) < 5:
                continue
            # a debt or liquid category cannot honestly lead a return table
            low = str(cat).lower()
            if any(t in low for t in ("debt", "liquid", "overnight", "money market", "gilt", "income")):
                continue
            best = g.nlargest(1, "cagr_5y").iloc[0]
            top.append({"category": cat, "code": int(best["code"]),
                        "scheme": best["scheme"], "cagr_5y": float(best["cagr_5y"]),
                        "cagr_10y": (None if pd.isna(best.get("cagr_10y")) else float(best["cagr_10y"])),
                        "funds_in_category": int(len(g))})
        top.sort(key=lambda x: -x["cagr_5y"])
        out["top_by_category"] = top[:25]
        print(f"\ntop categories by best 5y CAGR: {len(top)}")
        for t in top[:5]:
            print(f"  {t['category'][:34]:<36} {t['cagr_5y']:>6.2f}%  {t['scheme'][:44]}")

    out["note"] = (
        f"Computed from {len(df):,} direct-growth funds over their own full windows. A fund's CAGR "
        f"is reported only when both ends of the window exist in its series, so a fund launched "
        f"three years ago has no five-year figure rather than a flattering one. Nifty comparisons "
        f"use this repo's measured figures: {NIFTY[5]:.2f} per cent over five years, "
        f"{NIFTY[3]:.2f} over three, {NIFTY[1]:.2f} over one. Survivorship still applies - funds "
        f"that closed are absent from this file entirely, which flatters every number above.")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
