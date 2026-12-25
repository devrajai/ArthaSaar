#!/usr/bin/env python3
"""
build_intraday.py - recent 5-minute bars for the chart page and detail-window timeframe switch.

Yahoo keeps 5-minute bars for about 60 days and 1-minute for about 7, so this is a rolling
recent window, not an archive. It writes the 5-minute bars only; 15- and 30-minute are resampled
in the browser, which is a third of the file size and the same information.

Each bar now carries open, high, low, close and volume alongside the unix timestamp, because
the chart page draws candles and volume from them. `t` and `c` are unchanged, so older readers
(the intraday clock, the trap studies, the stock sheet sparkline) keep working.

The fetch tries yfinance first (it split-adjusts) and falls back to Yahoo's v8 chart endpoint
over plain urllib when yfinance is not installed, so a bare Python can still build the file.

Usage
-----
  python scripts/build_intraday.py                    # Nifty 50 + indices, 5 sessions
  python scripts/build_intraday.py --days 10 --limit 120

Output: docs/intraday_recent.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/intraday_recent.json"
INDICES = "docs/indices.json"
SCREENER = "docs/screener.json"
ALWAYS = ["^NSEI", "^NSEBANK", "^BSESN"]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _load(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return None


def pick(limit):
    syms = list(ALWAYS)
    ix = _load(INDICES) or {}
    for i in (ix.get("indices") or []):
        if i.get("id") == "nifty50":
            syms += [(c.get("symbol") or "") + ".NS" for c in (i.get("constituents") or []) if c.get("symbol")]
            break
    scr = _load(SCREENER) or {}
    for r in sorted((scr.get("rows") or []), key=lambda r: -(r.get("mcap") or r.get("turnover") or 0)):
        if r.get("symbol"):
            syms.append(r["symbol"] + ".NS")
        if len(syms) >= limit:
            break
    seen, out = set(), []
    for s in syms:
        if s and s not in seen:
            seen.add(s); out.append(s)
    return out


def _bars_from_yf(df):
    """Turn a yfinance 5m frame into the compact OHLCV shape. None when it is unusable."""
    need = ("Open", "High", "Low", "Close", "Volume")
    if df is None or df.empty or any(k not in df.columns for k in need):
        return None
    cols = {}
    for k in need:
        col = df[k]
        if hasattr(col, "columns"):
            col = col.iloc[:, 0]
        cols[k] = col
    out = {"t": [], "o": [], "h": [], "l": [], "c": [], "v": []}
    close = cols["Close"].dropna()
    if len(close) < 10:
        return None
    for ts in close.index:
        c = cols["Close"].get(ts)
        if c is None or c != c:
            continue
        vals = {}
        for k in ("Open", "High", "Low", "Volume"):
            v = cols[k].get(ts)
            vals[k] = v
        o = vals["Open"] if vals["Open"] == vals["Open"] and vals["Open"] is not None else c
        h = vals["High"] if vals["High"] == vals["High"] and vals["High"] is not None else c
        l = vals["Low"] if vals["Low"] == vals["Low"] and vals["Low"] is not None else c
        v = vals["Volume"] if vals["Volume"] == vals["Volume"] and vals["Volume"] is not None else 0
        out["t"].append(int(ts.timestamp()))
        out["o"].append(round(float(o), 2))
        out["h"].append(round(float(h), 2))
        out["l"].append(round(float(l), 2))
        out["c"].append(round(float(c), 2))
        out["v"].append(int(v))
    return out if len(out["c"]) >= 10 else None


def _bars_from_yahoo(sym, days):
    """Stdlib fallback: same v8 chart endpoint yfinance calls. No key, no extra package."""
    import urllib.parse
    import urllib.request
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(sym)
           + f"?interval=5m&range={max(1, int(days))}d&includePrePost=false")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        d = json.loads(r.read().decode())
    res = (d.get("chart") or {}).get("result") or []
    if not res:
        return None
    r0 = res[0]
    ts = r0.get("timestamp") or []
    q = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
    closes = q.get("close") or []

    def at(key, i):
        arr = q.get(key) or []
        return arr[i] if i < len(arr) else None

    out = {"t": [], "o": [], "h": [], "l": [], "c": [], "v": []}
    for i, t in enumerate(ts):
        if i >= len(closes):
            break
        c = closes[i]
        if c is None:
            continue
        o = at("open", i)
        h = at("high", i)
        l = at("low", i)
        v = at("volume", i)
        out["t"].append(int(t))
        out["o"].append(round(float(o if o is not None else c), 2))
        out["h"].append(round(float(h if h is not None else c), 2))
        out["l"].append(round(float(l if l is not None else c), 2))
        out["c"].append(round(float(c), 2))
        out["v"].append(int(v) if v is not None else 0)
    return out if len(out["c"]) >= 10 else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--sleep", type=float, default=0.2)
    args = ap.parse_args()

    try:
        import yfinance as yf
    except Exception:
        yf = None

    syms = pick(args.limit)
    period = f"{max(1, args.days)}d"
    print(f"fetching {len(syms)} symbol(s), {period} at 5m via "
          + ("yfinance" if yf is not None else "Yahoo chart API (stdlib)"))

    series, failed = {}, []
    for i, sym in enumerate(syms, 1):
        bars = None
        try:
            if yf is not None:
                df = yf.download(sym, period=period, interval="5m", progress=False,
                                 auto_adjust=True, threads=False)
                bars = _bars_from_yf(df)
            if bars is None:
                bars = _bars_from_yahoo(sym, args.days)
            if bars is None:
                # Yahoo answers an unknown or untraded symbol with an empty chart, not an error.
                failed.append(sym)
                continue
            series[sym] = bars
        except Exception as e:
            failed.append(sym)
            print(f"  {sym:16s} FAILED ({type(e).__name__})")
        import time as _t; _t.sleep(args.sleep)
        if i % 20 == 0:
            print(f"  {i}/{len(syms)} kept {len(series)}")

    if not series:
        print("nothing fetched - leaving the existing file alone")
        return 0

    Path(args.out).write_text(json.dumps({
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(series),
        "interval": "5m",
        "days": args.days,
        "note": ("5-minute OHLCV bars from Yahoo Finance (unofficial, delayed, not a licensed feed). "
                 "Yahoo keeps 5-minute bars for about 60 days, so this is a rolling recent "
                 "window. 15- and 30-minute are resampled in the browser. Index volume is 0 "
                 "because Yahoo does not carry index volume."),
        "failed": failed[:30],
        "series": series,
    }, separators=(",", ":"), ensure_ascii=False))
    print(f"\n-> {args.out}  {Path(args.out).stat().st_size/1024:.0f} KB | {len(series)} symbols")
    return 0


if __name__ == "__main__":
    _rc = main()
    import os as _os, sys as _sys
    _sys.stdout.flush(); _sys.stderr.flush()
    _os._exit(_rc)
