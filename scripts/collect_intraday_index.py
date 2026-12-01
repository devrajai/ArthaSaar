#!/usr/bin/env python3
"""
collect_intraday_index.py - accumulate 5-minute bars for the indices, for good.

WHY THIS EXISTS
---------------
The site can already test whether Panchak days are weaker on a daily close-to-close basis. It
cannot say anything about intraday behaviour, because the 5-minute archive holds about 60 symbols
over a few sessions - nowhere near enough Panchak days to measure.

Yahoo will only serve 5-minute bars for the last ~60 days. There is no free route to ten years of
intraday history in one request. So this file does the only thing that works: it appends every day,
forever. Each run pulls the last 60 days, merges them into a parquet by timestamp, and drops
duplicates. After a year of runs the file covers a year; the Panchak intraday test becomes possible
when it covers enough, and not before.

That is slow on purpose. A single request that pretends to give ten years would be a lie.

Usage
-----
  python scripts/collect_intraday_index.py
  python scripts/collect_intraday_index.py --symbols ^NSEI ^NSEBANK --interval 5m
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

SYMBOLS = {
    "^NSEI": "NIFTY 50",
    "^NSEBANK": "BANK NIFTY",
    "^CNXIT": "NIFTY IT",
    "^CNXAUTO": "NIFTY AUTO",
    "^CNXPHARMA": "NIFTY PHARMA",
    "^CNXMETAL": "NIFTY METAL",
    "^CNXINFRA": "NIFTY INFRA",
    "^CNXFMCG": "NIFTY FMCG",
    "^CNXENERGY": "NIFTY ENERGY",
    "^CNXPSUBANK": "NIFTY PSU BANK",
    "^CNXREALTY": "NIFTY REALTY",
}

OUT_DIR = Path("data/intraday_index")
COLS = ["symbol", "ts", "open", "high", "low", "close", "volume"]


def safe(sym: str) -> str:
    return sym.replace("^", "").replace("/", "_")


def fetch(sym: str, interval: str, period: str) -> pd.DataFrame:
    """One symbol, last `period`. Returns an empty frame rather than raising, so one bad index
    cannot stop the rest of the run."""
    try:
        import yfinance as yf
    except ImportError:
        print("  yfinance not installed")
        return pd.DataFrame()
    try:
        df = yf.Ticker(sym).history(period=period, interval=interval, auto_adjust=False)
    except Exception as e:
        print(f"  {sym}: fetch failed ({type(e).__name__})")
        return pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.reset_index()
    tcol = "Datetime" if "Datetime" in df.columns else ("Date" if "Date" in df.columns else None)
    if not tcol:
        return pd.DataFrame()
    out = pd.DataFrame({
        "symbol": sym,
        "ts": pd.to_datetime(df[tcol], utc=True),
        "open": df.get("Open"), "high": df.get("High"),
        "low": df.get("Low"), "close": df.get("Close"),
        "volume": df.get("Volume", 0),
    })
    return out.dropna(subset=["close"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="*", default=list(SYMBOLS))
    ap.add_argument("--interval", default="5m")
    ap.add_argument("--period", default="60d", help="Yahoo caps 5m at about 60 days")
    ap.add_argument("--outdir", default=str(OUT_DIR))
    args = ap.parse_args()

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    total_new = 0

    for sym in args.symbols:
        path = outdir / f"{safe(sym)}.parquet"
        fresh = fetch(sym, args.interval, args.period)
        if fresh.empty:
            print(f"  {sym}: nothing returned")
            continue

        if path.exists():
            try:
                old = pd.read_parquet(path)
                before = len(old)
                merged = pd.concat([old, fresh], ignore_index=True)
            except Exception:
                before = 0
                merged = fresh
        else:
            before = 0
            merged = fresh

        merged["ts"] = pd.to_datetime(merged["ts"], utc=True)
        merged = (merged.drop_duplicates(subset=["symbol", "ts"], keep="last")
                        .sort_values("ts").reset_index(drop=True))
        for c in COLS:
            if c not in merged.columns:
                merged[c] = None
        merged = merged[COLS]
        merged.to_parquet(path, index=False)

        added = len(merged) - before
        total_new += max(0, added)
        first = merged["ts"].min().strftime("%Y-%m-%d") if len(merged) else "-"
        last = merged["ts"].max().strftime("%Y-%m-%d") if len(merged) else "-"
        print(f"  {SYMBOLS.get(sym, sym):<18} {len(merged):>7} bars  {first} to {last}  (+{added})")

    # a small summary the site can read without loading any parquet
    try:
        rows = []
        for f in sorted(outdir.glob("*.parquet")):
            try:
                d = pd.read_parquet(f, columns=["symbol", "ts"])
            except Exception:
                continue
            if d.empty:
                continue
            rows.append({
                "symbol": d["symbol"].iloc[0],
                "file": f.name,
                "bars": int(len(d)),
                "from": d["ts"].min().strftime("%Y-%m-%d"),
                "to": d["ts"].max().strftime("%Y-%m-%d"),
                "sessions": int(d["ts"].dt.date.nunique()),
            })
        payload = {
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "interval": args.interval,
            "count": len(rows),
            "note": ("5-minute index bars, accumulated daily. Yahoo serves about 60 days per "
                     "request, so the history only grows as the job runs. The Panchak intraday test "
                     "needs years of this, not days."),
            "series": rows,
        }
        Path("docs/intraday_index.json").write_text(
            __import__("json").dumps(payload, separators=(",", ":"), ensure_ascii=False))
        print(f"-> docs/intraday_index.json | {len(rows)} indices, {total_new} new bars this run")
    except Exception as e:
        print(f"  summary not written: {type(e).__name__}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
