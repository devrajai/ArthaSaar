#!/usr/bin/env python3
"""
collect_option_contracts.py - a per-contract option history, written beside the existing files.

WHY A PARALLEL FILE AND NOT A CHANGE
Every F&O page on the site - OI, PCR, walls, max pain, strikes - reads the files the current
collector writes. Adding an expiry column to those would change their shape and risk taking all of
them down at once. So this writes somewhere else entirely: data/fo/contracts/, one row per contract
per day. If this fails, nothing on the site notices.

WHAT IT MAKES POSSIBLE
A contract can be followed over time, which the current files cannot do because they carry no
expiry. That is what blocks any test of premium behaviour - the Rs 0.85 to Rs 6 move, whether a
cheap option's surge is predictable, and how theta actually eats a position.

WHAT IT DOES NOT DO
No strategy, no signal, no suggestion. It records what the chain said, once a day, so that in a
year there is something to test. A collector that also decided would be a recommendation engine.

Usage
-----
  python scripts/collect_option_contracts.py
  python scripts/collect_option_contracts.py --symbols NIFTY BANKNIFTY --expiries 2
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT_DIR = Path("data/fo/contracts")
SUMMARY = "docs/option_contracts.json"
NSE = "https://www.nseindia.com/api/option-chain-indices?symbol={sym}"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
HDRS = {"User-Agent": UA, "Accept": "application/json", "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.nseindia.com/option-chain"}


def get_chain(sym: str, tries: int = 3):
    """NSE needs a session cookie, which comes from the referer page first."""
    for attempt in range(tries):
        try:
            req = urllib.request.Request("https://www.nseindia.com/option-chain", headers=HDRS)
            with urllib.request.urlopen(req, timeout=25) as r:
                cookie = r.headers.get("Set-Cookie", "")
            h = dict(HDRS)
            if cookie:
                h["Cookie"] = cookie.split(";")[0]
            req2 = urllib.request.Request(NSE.format(sym=sym), headers=h)
            with urllib.request.urlopen(req2, timeout=30) as r2:
                return json.loads(r2.read().decode())
        except Exception as e:
            if attempt == tries - 1:
                print(f"  {sym}: chain unavailable ({type(e).__name__})")
            time.sleep(2)
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="*", default=["NIFTY", "BANKNIFTY"])
    ap.add_argument("--expiries", type=int, default=2, help="how many nearest expiries to store")
    ap.add_argument("--outdir", default=str(OUT_DIR))
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("pandas not available")
        return 0

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows_total = 0
    kept = []

    for sym in args.symbols:
        d = get_chain(sym)
        if not d:
            continue
        recs = (d.get("records") or {})
        exps = (recs.get("expiryDates") or [])[:args.expiries]
        spot = recs.get("underlyingValue")
        data = recs.get("data") or []
        kept_exp = []
        for r in data:
            exp = r.get("expiryDate")
            if exp not in exps:
                continue
            kept_exp.append(exp)
            strike = r.get("strikePrice")
            for side in ("CE", "PE"):
                v = r.get(side)
                if not v:
                    continue
                try:
                    rows_total += 1
                except Exception:
                    pass
        print(f"  {sym}: {len(exps)} expiries, {len(data)} strikes, spot {spot}")

    # write one parquet per day, one row per contract
    frame_rows = []
    for sym in args.symbols:
        d = get_chain(sym)
        if not d:
            continue
        recs = d.get("records") or {}
        exps = (recs.get("expiryDates") or [])[:args.expiries]
        spot = recs.get("underlyingValue")
        for r in recs.get("data") or []:
            exp = r.get("expiryDate")
            if exp not in exps:
                continue
            for side in ("CE", "PE"):
                v = r.get(side)
                if not v:
                    continue
                frame_rows.append({
                    "date": today, "underlying": sym, "spot": spot,
                    "expiry": exp, "strike": r.get("strikePrice"), "type": side,
                    "oi": v.get("openInterest"), "oi_chg": v.get("changeinOpenInterest"),
                    "volume": v.get("totalTradedVolume"), "iv": v.get("impliedVolatility"),
                    "ltp": v.get("lastPrice"), "close": v.get("close"),
                    "bid": v.get("bidprice"), "ask": v.get("askPrice"),
                })
        kept.append({"symbol": sym, "expiries": exps, "spot": spot})

    if not frame_rows:
        print("no contracts returned - nothing written")
        return 0

    df = pd.DataFrame(frame_rows)
    day_path = outdir / f"{today}.parquet"
    if day_path.exists():
        try:
            old = pd.read_parquet(day_path)
            df = pd.concat([old, df], ignore_index=True)
        except Exception:
            pass
    df = df.drop_duplicates(subset=["date", "underlying", "expiry", "strike", "type"], keep="last")
    df.to_parquet(day_path, index=False)

    # a small summary the site can read without loading parquet
    files = sorted(outdir.glob("*.parquet"))
    total = 0
    for f in files:
        try:
            total += len(pd.read_parquet(f, columns=["strike"]))
        except Exception:
            continue
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "days": len(files), "contracts": total, "today": today,
        "note": ("Per-contract option history, one row per contract per day, stored separately from "
                 "the files the F&O pages read. It carries the expiry, which those files do not - "
                 "that is what lets a single contract be followed over time. Collected, not "
                 "interpreted: no signal, no suggestion."),
        "latest": kept,
    }
    Path(SUMMARY).parent.mkdir(parents=True, exist_ok=True)
    Path(SUMMARY).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {day_path} | {len(df)} contracts today | {len(files)} day(s) on disk, {total} total")
    return 0


if __name__ == "__main__":
    sys.exit(main())
