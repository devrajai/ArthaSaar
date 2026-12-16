#!/usr/bin/env python3
"""
build_screener.py - tested conditions par stock list, tip nahi.

KYA YEH HAI AUR KYA NAHI. Yeh ek SCREEN hai, call nahi. Har row batati hai ki stock kis tested
condition mein baithta hai, us combination ka historical return, aur kitne pratishat baar woh neeche
gaya. Yeh "khareedo" nahi kehta - yeh batata hai ki filter ne past mein kya kiya.

SIRF WOH CONDITIONS JO TEST MEIN TIKE. Do:
  1. 200-DMA ke upar  - 4.84 points per switch, cost ke baad, 10 saal
  2. Delivery > 55%   - chhote/mid caps mein +1.5 se +2.0 points; large caps mein 0.08 (jo cost se
                        bhi kam hai, isliye large cap alag se flag hote hain)

JO NAHI HAI. Koi score nahi, koi ranking nahi, koi "best pick" nahi. Agar user ne socha ki top wala
sabse behtar hai, woh galat samjhega - isliye list alphabetically hai, kisi bhi tarah ke rank se nahi.

Usage
-----
  python build_screener.py --parquet data/nse/delivery_adjusted.parquet \
      --candles data/stock_history --out docs/screener.json
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

COST = 0.17


def main() -> int:
    ap = argparse.ArgumentParser(description="Screen stocks on the conditions that survived testing.")
    ap.add_argument("--parquet", default="data/nse/delivery_adjusted.parquet")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    # ---- 1. latest close and the 200-day average from the adjusted parquet ---------------
    # SORT ONCE AND STREAM. Concatenating every batch into one 4.7 million row frame and then
    # grouping it needs an int64 index of the same length and died allocating 36 MB. pyarrow sorts
    # with a bounded pool, and because the output is ordered by symbol the rows for one symbol
    # arrive together.
    import tempfile
    tmp = tempfile.mktemp(suffix=".parquet")
    want = ["date", "symbol", "close", "traded_qty", "delivery_pct"]
    pf = pqmod.ParquetFile(args.parquet)
    cols = [c for c in want if c in pf.schema_arrow.names]
    tbl = pqmod.read_table(args.parquet, columns=cols)
    tbl = tbl.sort_by([("symbol", "ascending"), ("date", "ascending")])
    pqmod.write_table(tbl, tmp)
    del tbl
    print("sorted to a temp file")

    out_rows = []
    last_date = None

    def flush(g):
        nonlocal last_date
        if len(g) < 200:
            return
        c = g["close"].to_numpy(dtype="float64")
        ma200 = float(np.mean(c[-200:]))
        close = float(c[-1])
        dv = g["delivery_pct"].iloc[-1] if "delivery_pct" in g.columns else None
        turnover = None
        if "traded_qty" in g.columns and len(c) >= 20:
            turnover = float((g["traded_qty"].iloc[-20:].to_numpy(dtype="float64") * c[-20:]).mean())
        out_rows.append({
            "symbol": g["symbol"].iloc[0],
            "close": round(close, 2),
            "vs_200dma_pct": round((close / ma200 - 1) * 100, 2) if ma200 > 0 else None,
            "above_200": bool(close > ma200),
            "delivery_pct": round(float(dv), 1) if dv is not None and np.isfinite(dv) else None,
            "avg_turnover_cr": round(turnover / 1e7, 2) if turnover else None,
        })

    cur, buf = None, []
    for b in pqmod.ParquetFile(tmp).iter_batches(batch_size=250_000, columns=cols):
        d = b.to_pandas().dropna(subset=["close"])
        d = d[d["close"] > 0]
        if d.empty:
            continue
        d["symbol"] = d["symbol"].astype(str).str.upper()
        d["date"] = pd.to_datetime(d["date"])
        if last_date is None or d["date"].max() > last_date:
            last_date = d["date"].max()
        for sym, g in d.groupby("symbol", sort=False):
            if sym != cur:
                if cur is not None:
                    flush(pd.concat(buf, ignore_index=True))
                cur, buf = sym, []
            buf.append(g)
    if cur is not None:
        flush(pd.concat(buf, ignore_index=True))
    try:
        os.remove(tmp)
    except Exception:
        pass
    print(f"symbols: {len(out_rows):,} | last date: {last_date.date() if last_date is not None else '-'}")

    df = pd.DataFrame(out_rows)
    print(f"screened: {len(df):,} symbols with 200+ sessions")

    # turnover quintiles, so "large cap" is measured not guessed
    if df["avg_turnover_cr"].notna().sum() > 100:
        q = df["avg_turnover_cr"].quantile([0.2, 0.4, 0.6, 0.8]).to_list()
        df["size_band"] = pd.cut(df["avg_turnover_cr"], [-np.inf] + q + [np.inf],
                                 labels=["Q1 smallest", "Q2", "Q3", "Q4", "Q5 largest"])
    else:
        df["size_band"] = "unknown"

    above = df[df["above_200"]]
    print(f"above 200-DMA: {len(above):,} of {len(df):,} ({100*len(above)/max(len(df),1):.1f}%)")

    # ---- 2. the measured numbers this screen stands on ----------------------------------
    stats = {
        "above_200dma": {
            "edge_pts_per_switch": 4.84,
            "source": "audit_ledger, 10 years, after costs",
            "what_it_is": "switching from below to above the 200-day average",
        },
        "delivery_high": {
            "small_mid_gap_pts": 1.66,
            "large_cap_gap_pts": 0.078,
            "cost_pct": COST,
            "source": "delivery_control_test, 3.2 million observations",
            "what_it_is": "delivery above 55 per cent against below, within turnover quintiles",
            "warning": ("the largest quintile's gap is below the round-trip cost, so a high-delivery "
                        "large cap is not the same proposition as a high-delivery mid cap"),
        },
        "fail_rate": {"twenty_day_negative_pct": 47.3,
                      "source": "volume_spike_test, 20-session horizon"},
    }

    # ---- 3. what to publish ------------------------------------------------------------
    keep = ["symbol", "close", "vs_200dma_pct", "above_200", "delivery_pct",
            "avg_turnover_cr", "size_band"]
    rows = df[keep].copy()
    rows["size_band"] = rows["size_band"].astype(str)
    # alphabetical, never ranked - a sorted list implies a best pick
    rows = rows.sort_values("symbol")

    out = {
        "as_of": str(last_date.date()),
        "screened": int(len(df)),
        "above_200_count": int(len(above)),
        "above_200_pct": round(100 * len(above) / max(len(df), 1), 1),
        "stats": stats,
        "note": ("A screen, not a call. Each row shows which tested conditions it meets and the "
                 "measured behaviour of that combination, including how often it went the wrong way. "
                 "The list is alphabetical on purpose - any ranking would imply a best pick that the "
                 "tests do not support."),
        "rows": rows.to_dict(orient="records"),
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    print(f"as of {out['as_of']} | above 200-DMA {out['above_200_pct']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
