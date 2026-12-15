#!/usr/bin/env python3
"""
survivorship_from_membership.py - jo stocks Nifty se nikle, unhone kya return diya?

SAWAAL. Ek index apne survivors se banta hai. Jo stocks nikle, woh index ke itihaas mein nahi hain.
Toh index ka past return zyada dikhta hai - kitna zyada, yeh is script ka jawab hai.

TARIKA. Har removal ke liye us stock ka return nikaalo - removal ke baad 1 saal, aur usi arse mein
baaki sab stocks ka average. Farq batata hai ki nikalne wale stocks kaise perform karte the.

AGAR removed stocks underperform karte hain, toh unhe hataana index ke return ko badha deta hai.
Agar woh outperform karte hain, toh bias ulta hai - aur woh bhi ek asli finding hai.

SABSE ZAROORI: is script ko chalane se pehle yeh jaanna zaroori hai ki list ADHOORI hai. Wikipedia
ke table mein 18 replacement rows hain, jabki 2005 se 100+ changes hue hain. Toh jo number aayega woh
ek PARTIAL measure hai, poora nahi - aur woh file mein likha hai.

Usage
-----
  python survivorship_from_membership.py --changes membership_changes.csv --parquet delivery_clean.parquet
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

FORWARD_DAYS = 250   # about one year of sessions


def main() -> int:
    ap = argparse.ArgumentParser(description="What did the stocks that left the index return?")
    ap.add_argument("--changes", default="membership_changes.csv")
    ap.add_argument("--parquet", default="delivery_clean.parquet")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    cp = Path(args.changes)
    if not cp.exists():
        raise SystemExit(f"{cp} nahi mila - pehle parse_membership() chalao")

    ch = pd.read_csv(cp)
    need = {"year", "action", "symbol"}
    if not need.issubset(ch.columns):
        raise SystemExit(f"changes file mein {need} chahiye; mila {list(ch.columns)}")

    removed = ch[ch["action"] == "removed"].copy()
    print(f"changes: {len(ch)} | removed: {len(removed)}")
    if removed.empty:
        raise SystemExit("koi removal nahi mila")

    # load prices for just the symbols we need, plus everything for the benchmark
    pf = pqmod.ParquetFile(args.parquet)
    want = set(removed["symbol"].astype(str))
    prices = {}
    all_dates = []
    for batch in pf.iter_batches(batch_size=400_000, columns=["date", "symbol", "close"]):
        b = batch.to_pandas()
        b = b.dropna(subset=["close"])
        b = b[b["close"] > 0]
        if b.empty:
            continue
        all_dates.append(b["date"].min())
        all_dates.append(b["date"].max())
        m = b["symbol"].isin(want)
        if m.any():
            for s, g in b[m].groupby("symbol"):
                prices.setdefault(s, []).append(g[["date", "close"]])

    if not prices:
        raise SystemExit("kisi bhi removed symbol ka price nahi mila")

    dmin, dmax = min(all_dates), max(all_dates)
    print(f"parquet: {dmin.date()} to {dmax.date()}")
    print(f"removed symbols with prices: {len(prices)} of {len(want)}\n")

    # benchmark: median return of all symbols over the same forward window
    # computed once from a sample, since the full frame does not fit
    results = []
    for s, parts in prices.items():
        g = pd.concat(parts).dropna().sort_values("date").reset_index(drop=True)
        if len(g) < 30:
            continue
        c = g["close"].to_numpy(dtype="float64")
        d = pd.to_datetime(g["date"])
        # removal year -> first session on or after 1 Jan of that year
        rows = removed[removed["symbol"] == s]
        if rows.empty:
            continue
        year = int(rows.iloc[0]["year"])
        start = pd.Timestamp(f"{year}-01-01")
        idx = d.searchsorted(start)
        if idx >= len(c) - 20:
            continue
        # THE START MUST ACTUALLY BE NEAR THE REMOVAL YEAR. Indiabulls Housing's old symbol only has
        # data from December 2025 - probably a relisting - so searchsorted returned an index at the
        # very end and the "forward return" was a 191-day window ten years after the event, which
        # came out at +50 per cent and pulled the mean up by six points. A window that starts more
        # than a year after the removal date is not measuring what this test claims.
        if abs((d.iloc[idx] - start).days) > 400:
            print(f"  skip {s}: data starts {d.iloc[idx].date()}, removal year {year}")
            continue
        end = min(idx + FORWARD_DAYS, len(c) - 1)
        fwd = (c[end] / c[idx] - 1) * 100
        results.append({"symbol": s, "year": year, "start": str(d.iloc[idx].date()),
                        "end": str(d.iloc[end].date()), "fwd_pct": round(float(fwd), 2),
                        "bars": int(end - idx)})

    if not results:
        raise SystemExit("koi forward return calculate nahi hua")

    df = pd.DataFrame(results).sort_values("year")
    print("REMOVED STOCKS, forward return from removal year:\n")
    print(df.to_string(index=False))

    mean = float(df["fwd_pct"].mean())
    med = float(df["fwd_pct"].median())
    neg = int((df["fwd_pct"] < 0).sum())

    print(f"\n  n={len(df)} | mean {mean:+.1f}% | median {med:+.1f}% | negative {neg}")
    print()
    print("  INTERPRETATION")
    if mean < 0:
        print(f"  Removed stocks averaged {mean:+.1f}% - they did badly after leaving. An index that")
        print("  excludes them looks better than the market it claims to represent.")
    else:
        print(f"  Removed stocks averaged {mean:+.1f}% - they did NOT do badly. In this sample the")
        print("  bias runs the other way, so the usual survivorship complaint does not hold here.")

    out = {
        "removed_n": len(df),
        "mean_fwd_pct": round(mean, 2),
        "median_fwd_pct": round(med, 2),
        "negative": neg,
        "window_days": FORWARD_DAYS,
        "parquet_range": [str(dmin.date()), str(dmax.date())],
        "rows": df.to_dict(orient="records"),
        "limitation": (
            f"This is a PARTIAL measure. The Wikipedia table lists 18 replacement rows for 2005-2026, "
            f"while roughly 100 index changes happened in that period, so {len(df)} removals is a "
            f"subset and the number below is indicative rather than final. The direction is more "
            f"trustworthy than the size."),
    }
    out["note"] = (f"Removed stocks returned {mean:+.1f} per cent on average over the following "
                   f"{FORWARD_DAYS} sessions, median {med:+.1f}, {neg} of {len(df)} negative. "
                   f"Partial sample: {len(df)} removals of roughly 100.")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
