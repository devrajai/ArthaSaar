#!/usr/bin/env python3
"""
rename_etf_symbols.py - follow an NSE ticker rename in data/stock_history.

WHY. NSE circular NSE/CML/77115 (26 October 2026) renamed 13 SBI Funds Management ETFs and
changed their symbols with effect from 30 October 2026. The per-symbol archive kept the old
files, so they stopped on 23 October and Yahoo answers 404 for the old tickers - the twelve
"failed" symbols in the fill were exactly these ETFs.

WHAT IT DOES. For each old -> new pair: read the old file, fetch the new symbol's bars from
Yahoo after the old file's last date, write the merged series under the new symbol, delete the
old file. The ISIN is the same security, so the price series continues.

Usage:  python scripts/rename_etf_symbols.py [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
import urllib.request
from pathlib import Path

HIST = Path("data/stock_history")
CHART = ("https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
         "?period1={p1}&period2={p2}&interval=1d")
UA = {"User-Agent": "Mozilla/5.0"}

# NSE/CML/77115, 26 Oct 2026, effective 30 Oct 2026 (LIQUIDSBI has no new symbol).
RENAMES = {
    "SETFNIFBK": "SBIBANKNIF",
    "SBIETFPB": "SBIPVTBNK",
    "SETFNN50": "SBINEXT50",
    "SBIETFIT": "SBIIT",
    "SBIETFCON": "SBICONS",
    "SETF10GILT": "SBI10YGILT",
    "SETFNIF50": "SBINIFTY50",
    "SBIETFQLTY": "SBIQUALITY",
    "SBINEQWETF": "SBIEQLWT50",
    "SBIBPB": "SBIPSUBNK",
    "SETFGOLD": "SBIGOLD",
    "SBINMID150": "SBIMID150",
}


def fetch(sym: str, p1: int, p2: int):
    url = CHART.format(sym=sym, p1=p1, p2=p2)
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25).read()
    r = (json.loads(raw).get("chart") or {}).get("result") or []
    if not r:
        return []
    ts = r[0].get("timestamp") or []
    q = ((r[0].get("indicators") or {}).get("quote") or [{}])[0]
    out = []
    for i, t in enumerate(ts):
        c = (q.get("close") or [None])[i]
        if c is None:
            continue
        out.append({"ts": float(t),
                    "date": dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d"),
                    "open": q.get("open")[i], "high": q.get("high")[i], "low": q.get("low")[i],
                    "close": c, "volume": (q.get("volume") or [None])[i] or 0})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import pandas as pd

    p2 = int(time.time()) + 86400
    for old, new in RENAMES.items():
        fo = HIST / f"{old}_NS.parquet"
        fn = HIST / f"{new}_NS.parquet"
        if not fo.exists():
            print(f"  {old}: no file, skipped")
            continue
        d = pd.read_parquet(fo)
        d["date"] = pd.to_datetime(d["date"])
        last = d["date"].max()
        p1 = int(last.replace(tzinfo=dt.timezone.utc).timestamp()) + 86400
        try:
            got = fetch(new + ".NS", p1, p2)
        except Exception as e:  # noqa: BLE001
            print(f"  {old} -> {new}: fetch failed ({type(e).__name__}: {str(e)[:50]})")
            continue
        new_rows = pd.DataFrame(got)
        if len(new_rows):
            new_rows["date"] = pd.to_datetime(new_rows["date"])
            keep = [c for c in d.columns if c in new_rows.columns]
            merged = pd.concat([d[keep], new_rows[keep]], ignore_index=True)
            merged = merged.drop_duplicates(subset=["date"], keep="first").sort_values("date")
        else:
            merged = d
        print(f"  {old} -> {new}: {len(d)} rows to {last.date()}, +{len(merged) - len(d)} rows, "
              f"now to {merged['date'].max().date()}")
        if args.dry_run:
            continue
        merged.to_parquet(fn, index=False)
        fo.unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
