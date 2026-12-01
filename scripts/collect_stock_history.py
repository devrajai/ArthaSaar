#!/usr/bin/env python3
"""
collect_stock_history.py - per-stock daily OHLCV, appended every session.

WHY THIS IS THE BIGGEST GAP
series.json holds 120 closes per stock. That is why seven of ten proposed experiments could not
be run: momentum, low volatility and 52-week proximity all need years of per-stock daily bars, and
cross-sectional tests need every stock on the same date. Without this file the site can only say
what fails on the index; with it, the strategies that actually have academic support become
testable.

WHAT IT STORES
One parquet per symbol under data/stock_history/, append-only, deduplicated by date. Yahoo serves
ten years daily per symbol in one request, so the first run backfills and later runs append.

THE STOCK ITSELF IS THE RISK
A symbol that is delisted mid-history simply stops appearing. That is survivorship bias and it
flatters every backtest, so the collector records the last date it saw each symbol and the count
of bars, and the summary says plainly how many symbols have stopped updating.

Usage
-----
  python scripts/collect_stock_history.py                  # every symbol in the universe
  python scripts/collect_stock_history.py --limit 50       # a slice, for testing
  python scripts/collect_stock_history.py --resume         # only symbols not yet on disk
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

OUT_DIR = Path("data/stock_history")
SUMMARY = "docs/stock_history.json"
COLS = ["date", "open", "high", "low", "close", "volume"]


def safe(sym: str) -> str:
    return sym.replace("^", "").replace("/", "_").replace(".", "_")


def universe(path: str) -> list[str]:
    try:
        d = json.loads(Path(path).read_text())
    except Exception:
        return []
    rows = d.get("rows") or []
    out = []
    for r in rows:
        s = (r.get("symbol") or "").strip()
        if s:
            out.append(s + ".NS")
    return out


def fetch(sym: str):
    try:
        import yfinance as yf
        import pandas as pd
    except ImportError:
        return None
    try:
        df = yf.Ticker(sym).history(period="10y", interval="1d", auto_adjust=True)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    df = df.reset_index()
    col = "Date" if "Date" in df.columns else ("Datetime" if "Datetime" in df.columns else None)
    if not col:
        return None
    out = pd.DataFrame({
        "date": pd.to_datetime(df[col], utc=True).dt.strftime("%Y-%m-%d"),
        "open": df.get("Open"), "high": df.get("High"),
        "low": df.get("Low"), "close": df.get("Close"), "volume": df.get("Volume", 0),
    })
    return out.dropna(subset=["close"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="docs/universe.json")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--outdir", default=str(OUT_DIR))
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("pandas not available")
        return 0

    syms = universe(args.universe)
    if not syms:
        print(f"no symbols in {args.universe}")
        return 0
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    if args.resume:
        syms = [s for s in syms if not (outdir / f"{safe(s)}.parquet").exists()]
    if args.limit:
        syms = syms[:args.limit]

    print(f"collecting {len(syms)} symbols")
    added = 0
    for i, sym in enumerate(syms, 1):
        p = outdir / f"{safe(sym)}.parquet"
        fresh = fetch(sym)
        if fresh is None or fresh.empty:
            continue
        if p.exists():
            try:
                old = pd.read_parquet(p)
                merged = pd.concat([old, fresh], ignore_index=True)
            except Exception:
                merged = fresh
        else:
            merged = fresh
        merged = (merged.drop_duplicates(subset=["date"], keep="last")
                        .sort_values("date").reset_index(drop=True))
        for c in COLS:
            if c not in merged.columns:
                merged[c] = None
        merged[COLS].to_parquet(p, index=False)
        added += 1
        if i % 100 == 0:
            print(f"  {i}/{len(syms)} done")

    # summary for the site: what we hold, and how stale each symbol is
    files = sorted(outdir.glob("*.parquet"))
    rows = []
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["date", "close"])
        except Exception:
            continue
        if d.empty:
            continue
        rows.append({"symbol": f.stem, "bars": int(len(d)),
                     "from": str(d["date"].min()), "to": str(d["date"].max())})
    if rows:
        latest = max(r["to"] for r in rows)
        stale = [r for r in rows if r["to"] < latest]
        payload = {
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "count": len(rows),
            "latest_date": latest,
            "stale_symbols": len(stale),
            "note": ("Per-stock daily OHLCV, appended every session. A symbol that stopped updating "
                     "is likely delisted - that is survivorship bias, and a backtest limited to the "
                     "symbols still trading flatters itself. stale_symbols counts them."),
            "symbols": rows,
        }
        Path(SUMMARY).parent.mkdir(parents=True, exist_ok=True)
        Path(SUMMARY).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
        print(f"-> {SUMMARY} | {len(rows)} symbols, {len(stale)} stale, latest {latest}")

    print(f"wrote {added} symbol files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
