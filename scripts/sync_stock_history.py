#!/usr/bin/env python3
"""
sync_stock_history.py - data/candles/daily.parquet ko per-symbol files mein todo.

KYA GALAT THA. Pipeline ke chhah steps `data/stock_history/*.parquet` padhte hain - rule harness,
daily board, budget tests, pairs test, budget behaviour. Par KOI STEP USE LIKHTA HI NAHI tha. Woh
folder 2026-11-30 par jam gaya, aur har naya analysis usi purane data se chal raha tha.

Iske saath ek doosri dikkat thi: freshness gate (check_freshness.py) sirf data/candles/*.parquet
check karta hai, stock_history ko nahi. Toh gate pass ho jata tha jabki ek archive do hafte peeche tha.

YEH FILE WOH GAP BHARTI HAI. data/candles/daily.parquet roz banta hai aur fresh rehta hai. Yeh use
per-symbol parquet files mein todti hai, jis format ko chhah scripts already samajhti hain - isliye
un chhah scripts mein ek line bhi badalni nahi padi.

Usage
-----
  python sync_stock_history.py --source data/candles/daily.parquet --out data/stock_history
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Split the daily candle archive into per-symbol files.")
    ap.add_argument("--source", default="data/candles/daily.parquet")
    ap.add_argument("--out", default="data/stock_history")
    ap.add_argument("--suffix", default="_NS")
    ap.add_argument("--min-rows", type=int, default=60,
                    help="skip symbols with fewer rows than this")
    ap.add_argument("--extra", action="append", default=[],
                    help="another candle archive to fill gaps from (repeatable). Rows the main "
                         "source does not have for a symbol+date are appended.")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    src = Path(args.source)
    if not src.exists():
        # try the adjusted archive before giving up
        alt = src.with_name("daily_adj.parquet")
        if alt.exists():
            src = alt
        else:
            raise SystemExit(f"{src} nahi mila - aur {alt} bhi nahi")

    print(f"reading {src}")
    d = pd.read_parquet(src)
    if d.empty:
        raise SystemExit("archive khaali hai")

    cols = {c.lower(): c for c in d.columns}
    sym_col = cols.get("symbol") or cols.get("ticker") or cols.get("sym")
    date_col = cols.get("date") or cols.get("dt")
    if not sym_col or not date_col:
        raise SystemExit(f"symbol/date column nahi mila. columns: {list(d.columns)[:12]}")

    d = d.rename(columns={sym_col: "symbol", date_col: "date"})
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d.dropna(subset=["date", "symbol"])
    d["symbol"] = d["symbol"].astype(str).str.strip()

    # GAP FILL FROM A SECOND ARCHIVE.
    #
    # data/candles/daily.parquet (the Drive / release archive) carries about 3,400 symbols.
    # data/candles/cm_daily.parquet, built from the exchange's own bhavcopy, carries about
    # 5,300. The 476 files that stopped on 23 October 2026 were simply symbols that exist in
    # the bhavcopy archive and not in the other one, so the sync never wrote another bar for
    # them. Rows the main source already has win; the extra archive only fills what is missing.
    for ep in (args.extra or []):
        p2 = Path(ep)
        if not p2.exists():
            print(f"  extra archive missing, skipped: {p2}")
            continue
        try:
            e = pd.read_parquet(p2)
        except Exception as ex:  # noqa: BLE001
            print(f"  extra archive unreadable, skipped: {p2} ({type(ex).__name__})")
            continue
        ec = {c.lower(): c for c in e.columns}
        esym = ec.get("symbol") or ec.get("ticker") or ec.get("sym")
        edate = ec.get("date") or ec.get("dt")
        if not esym or not edate:
            print(f"  extra archive has no symbol/date column, skipped: {p2.name}")
            continue
        e = e.rename(columns={esym: "symbol", edate: "date"})
        e["date"] = pd.to_datetime(e["date"], errors="coerce")
        e = e.dropna(subset=["date", "symbol"])
        e["symbol"] = e["symbol"].astype(str).str.strip()
        keep = [c for c in d.columns if c in e.columns]
        e = e[keep]
        before = len(d)
        d = pd.concat([d, e], ignore_index=True)
        d = d.drop_duplicates(subset=["symbol", "date"], keep="first")
        print(f"  extra {p2.name}: {len(e):,} rows, {len(d) - before:+,} added after dedupe")

    d = d.sort_values(["symbol", "date"])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    written = 0
    skipped = 0
    newest = None
    behind = []          # written files whose last bar is older than the newest session
    for sym, g in d.groupby("symbol", sort=False):
        if len(g) < args.min_rows:
            skipped += 1
            continue
        name = sym if sym.endswith(args.suffix) else f"{sym}{args.suffix}"
        # .NS suffix already in the name? normalise
        if name.endswith(".NS" + args.suffix):
            name = name[: -len(args.suffix)]
        p = out / f"{name}.parquet"
        g.drop(columns=["symbol"]).to_parquet(p, index=False)
        written += 1
        m = g["date"].max()
        if newest is None or m > newest:
            newest = m
        behind.append((name, m))

    print(f"  {written} symbols likhe, {skipped} chhode (under {args.min_rows} rows)")
    print(f"  newest date: {newest.date() if newest is not None else 'n/a'}")
    if newest is not None:
        late = [n for n, m in behind if m < newest]
        if late:
            print(f"  {len(late)} symbol(s) still end before {newest.date()} "
                  f"(e.g. {', '.join(late[:8])})")
            print("  ::warning title=Some per-symbol files are behind::"
                  f"{len(late)} of {written} end before {newest.date()}")
        else:
            print("  every symbol reaches the newest session")
    print(f"  folder: {out}")

    if newest is not None:
        lag = (pd.Timestamp.now().normalize() - newest.normalize()).days
        print(f"  lag from today: {lag} din")
        if lag > 7:
            print(f"  ::warning title=Stock history still behind::newest bar is {lag} days old")
    return 0


if __name__ == "__main__":
    sys.exit(main())
