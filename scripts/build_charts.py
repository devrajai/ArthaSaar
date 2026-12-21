#!/usr/bin/env python3
"""
build_charts.py - har asset class ke liye compact chart series, site padh sake aisi shakal mein.

PROBLEM. Stock, index, commodity, forex, ETF aur mutual fund - sabka data repo mein hai. Site par chart
nahi hai, kyunki chart ke liye jo file chahiye thi woh kabhi bani hi nahi. charts.json aur series.json
dono missing the.

LIVE NAHI, AUR YEH THEEK HAI. Live price ke liye exchange-licensed vendor ya broker ka market-data API
chahiye, aur woh paid hota hai. Ek page jo pichhle das saal ki shakal dikhata hai usse live ki zaroorat
nahi - usse sirf yeh batana hai ki line kab ki hai.

SIZE. 2,666 stocks x 2,700 din = 72 lakh numbers. Woh browser mein nahi jayega. Isliye:
  - pichhle ek saal ke liye DAILY
  - usse pehle WEEKLY
Yeh 72 lakh ko ~15 lakh kar deta hai, aur shakal waisi hi dikhti hai.

Usage
-----
  python build_charts.py --out-dir docs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DAILY_DAYS = 250
MAX_STOCKS = 250


def compact(dates, closes, daily_days=DAILY_DAYS):
    """Daily for the last year, weekly before that. Returns [[iso_date, close], ...]."""
    import numpy as np
    import pandas as pd

    s = pd.Series(closes, index=pd.to_datetime(dates)).dropna()
    s = s[s > 0].sort_index()
    if len(s) < 30:
        return []
    cutoff = s.index.max() - pd.Timedelta(days=365)
    recent = s[s.index >= cutoff]
    older = s[s.index < cutoff]
    out = []
    if len(older) > 10:
        wk = older.resample("W").last().dropna()
        out += [[d.strftime("%Y-%m-%d"), round(float(v), 2)] for d, v in wk.items()]
    out += [[d.strftime("%Y-%m-%d"), round(float(v), 2)] for d, v in recent.items()]
    return out


def _split_actions():
    """{SYMBOL: [(ex_date, factor), ...]} from the corporate-actions file.

    WHY THE CHART SERIES ARE ADJUSTED. The archive these are built from is RAW. EICHERMOT starts at
    Rs 20,103 in 2019 and ends at Rs 8,411 because of a split, so its ten-year "path" reads as a
    collapse. 59 of 250 stocks show a split-sized single step. Anything that reads a return off
    this file - the screener, the pattern tests, the compounder screen - inherits the error, so it
    is corrected here, once, at the point the series is written.
    """
    import csv
    from datetime import datetime as _dt

    path = Path("data/corporate_actions/splits_bonuses.csv")
    out = {}
    if not path.exists():
        return out
    try:
        for r in csv.DictReader(path.open(encoding="utf-8")):
            sym = (r.get("symbol") or "").strip().upper()
            try:
                f = float(r.get("factor") or "")
                d = _dt.fromisoformat(str(r.get("ex_date"))[:10])
            except Exception:
                continue
            if sym and 0 < f < 1.5:
                out.setdefault(sym, []).append((d, f))
    except Exception:
        return {}
    return out


def _apply_splits(dates, closes, acts):
    """Multiply every point before an ex-date by that action's factor, cumulatively."""
    if not acts:
        return closes
    import numpy as np

    out = closes.copy()
    for ex_date, factor in acts:
        out[dates < np.datetime64(ex_date)] *= factor
    return out


def read_parquet_series(p: Path):
    import pandas as pd
    d = pd.read_parquet(p)
    if "date" not in d.columns or "close" not in d.columns:
        return None, None
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["close"]).sort_values("date")
    return d["date"].to_numpy(), d["close"].to_numpy("float64")


def main() -> int:
    ap = argparse.ArgumentParser(description="Compact chart series per asset class.")
    ap.add_argument("--out-dir", default="docs")
    ap.add_argument("--max-stocks", type=int, default=MAX_STOCKS)
    args = ap.parse_args()

    import pandas as pd

    outd = Path(args.out_dir)
    outd.mkdir(parents=True, exist_ok=True)
    summary = {}

    # ---------- indices, forex, commodities from macro ----------
    macro = Path("data/macro")
    groups = {"indices": [], "forex": [], "commodities": []}
    INDEX_KEYS = {"nifty_index", "banknifty_index", "nifty100", "nifty500", "nifty_midcap50",
                  "sp500", "nasdaq", "dow", "nikkei", "hangseng", "india_vix_history"}
    FX_KEYS = {"usd_inr", "eur_inr", "gbp_inr", "jpy_inr", "usdcny", "eurusd", "gbpusd",
               "usdjpy", "dollar_index"}
    COMM_KEYS = {"gold_futures", "silver_futures", "crude_wti", "crude_brent", "copper_futures",
                 "natural_gas", "corn_futures", "wheat_futures", "bitcoin", "ethereum"}

    if macro.exists():
        for f in sorted(macro.glob("*.parquet")):
            key = f.stem
            try:
                dt, cl = read_parquet_series(f)
                if dt is None or len(cl) < 60:
                    continue
                ser = compact(dt, cl)
                if not ser:
                    continue
                rec = {"symbol": key.replace("_", " ").title(), "points": len(ser),
                       "last": ser[-1][1], "from": ser[0][0], "to": ser[-1][0], "series": ser}
                if key in INDEX_KEYS:
                    groups["indices"].append(rec)
                elif key in FX_KEYS:
                    groups["forex"].append(rec)
                elif key in COMM_KEYS:
                    groups["commodities"].append(rec)
            except Exception:
                continue

    # ---------- ETFs ----------
    etfs = []
    etf_dir = Path("data/etf")
    if etf_dir.exists():
        for f in sorted(etf_dir.glob("*.parquet")):
            try:
                dt, cl = read_parquet_series(f)
                if dt is None or len(cl) < 120:
                    continue
                ser = compact(dt, cl)
                if not ser:
                    continue
                etfs.append({"symbol": f.stem.replace("_NS", ""), "points": len(ser),
                             "last": ser[-1][1], "from": ser[0][0], "to": ser[-1][0],
                             "series": ser})
            except Exception:
                continue

    # ---------- stocks: the largest by last close is a poor proxy, so take the widest history ----------
    stocks = []
    sh = Path("data/stock_history")
    if sh.exists():
        cand = []
        for f in sorted(sh.glob("*.parquet")):
            try:
                dt, cl = read_parquet_series(f)
                if dt is None or len(cl) < 250:
                    continue
                cand.append((len(cl), f, dt, cl))
            except Exception:
                continue
        cand.sort(key=lambda x: -x[0])
        acts_all = _split_actions()
        suspect = 0
        for _, f, dt, cl in cand[: args.max_stocks]:
            cl = _apply_splits(dt, cl, acts_all.get(f.stem.replace("_NS", "").upper()) or [])
            ser = compact(dt, cl)
            if not ser:
                continue
            # A STEP THIS BIG IS NOT A MARKET MOVE. It is a split, a bonus or a demerger whose
            # record is missing from data/corporate_actions/splits_bonuses.csv, so the adjustment
            # above could not be applied - EICHERMOT is one, its 1:10 split is not in that file.
            # The series is published with a flag rather than dropped (the chart is still the only
            # one we have) or silently drawn as a collapse that never happened.
            worst = 0.0
            for i in range(1, len(ser)):
                if ser[i - 1][1]:
                    worst = min(worst, ser[i][1] / ser[i - 1][1] - 1)
            row = {"symbol": f.stem.replace("_NS", ""), "points": len(ser),
                   "last": ser[-1][1], "from": ser[0][0], "to": ser[-1][0], "series": ser}
            if worst < -0.5:
                row["unadjusted_step"] = round(worst * 100, 1)
                suspect += 1
            stocks.append(row)

    # Mutual funds are built by build_charts_mf.py into their own file. Trying to hold 4.77 million
    # NAV rows alongside the stocks, ETFs and macro series exhausted a 1.6 GB sandbox every time, and
    # a 5 MB chart file that loads on demand is better than one that never gets written at all.
    mfs = []

    if suspect:
        print("  %d series carry an unexplained step over 50%% - a split or demerger missing from "
              "the corporate-actions file; they are flagged, not adjusted" % suspect)

    payload = {
        "indices": groups["indices"],
        "forex": groups["forex"],
        "commodities": groups["commodities"],
        "etf": etfs[:120],
        "stocks": stocks,
        "mf": [],
        "what": ("Daily closes for the last year and weekly closes before that, per instrument. "
                 "Not live: an exchange-licensed feed or a broker's market-data API is needed for "
                 "that, and neither is free."),
        "note": ("This is history, not a quote. The last point in each series carries its own date, so "
                 "a reader can see how old it is rather than assuming it is today's. Nothing here is "
                 "a projection."),
    }
    # WRITTEN IN PIECES, NOT AS ONE STRING. Building the whole document with json.dumps and then
    # write_text held every series twice - once as objects and once as a single string - and the
    # sandbox ran out of memory at 1.6 GB. Streaming the sections keeps only one list live at a time.
    p = outd / "charts.json"
    keys = ("indices", "forex", "commodities", "etf", "stocks", "mf")
    with p.open("w", encoding="utf-8") as fh:
        fh.write("{")
        for k in ("what", "note"):
            fh.write(f'"{k}":' + json.dumps(payload[k]) + ",")
        for i, k in enumerate(keys):
            fh.write(f'"{k}":[')
            rows = payload[k]
            for j, rec in enumerate(rows):
                if j:
                    fh.write(",")
                fh.write(json.dumps(rec, separators=(",", ":")))
            fh.write("]")
            if i < len(keys) - 1:
                fh.write(",")
            payload[k] = len(rows)
        fh.write("}")

    size = p.stat().st_size / 1024 / 1024
    for k in keys:
        print(f"  {k:<12} {payload[k]:>4} series")
    print(f"\nwrote {p} ({size:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
