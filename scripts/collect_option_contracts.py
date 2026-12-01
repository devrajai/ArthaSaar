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


def fetch_bhavcopy(day: str):
    """The F&O bhavcopy, through the repo's own nse_source module.

    That module already knows both the modern and the legacy file names, retries, and raises a
    distinct error for a non-trading day - which is why this does not hand-roll a URL. NSE's live
    option-chain endpoint refuses cloud IPs and only ever shows today; the bhavcopy carries the
    expiry the live JSON omits and can be pulled for any past session, so it both works and
    backfills.
    """
    import sys
    from datetime import date as _date
    try:
        import pandas as pd
    except ImportError:
        print("  pandas not installed")
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from nse_source import build_source, download, parse, NotATradingDay
    except Exception as e:
        print(f"  could not import nse_source: {type(e).__name__}: {e}")
        return None
    d = _date.fromisoformat(day)
    try:
        src = build_source("fo", d)
        raw = download(src)
        return parse(raw, "fo", src, d)
    except NotATradingDay:
        print(f"  {day}: not a trading day")
        return None
    except Exception as e:
        print(f"  bhavcopy {day}: {type(e).__name__}: {str(e)[:140]}")
        return None


def norm_fo(df, day: str):
    """nse_source already returns a canonical schema that includes expiry, strike, opt_type, oi,
    oi_change, volume, last and lot - so this only renames, it does not re-derive."""
    if df is None or df.empty:
        return None
    import pandas as pd
    need = {"expiry", "strike", "opt_type"}
    if not need.issubset(df.columns):
        print(f"  unexpected columns: {list(df.columns)[:12]}")
        return None
    out = pd.DataFrame({
        "symbol": df.get("symbol"),
        "expiry": df.get("expiry"),
        "strike": df.get("strike"),
        "type": df.get("opt_type"),
        "oi": df.get("oi"),
        "oi_chg": df.get("oi_change"),
        "volume": df.get("volume"),
        "ltp": df.get("last"),
        "close": df.get("close"),
        "lot": df.get("lot"),
    })
    out = out[out["type"].astype(str).str.upper().isin(["CE", "PE"])]
    out["date"] = day
    out["expiry"] = pd.to_datetime(out["expiry"], errors="coerce").dt.strftime("%Y-%m-%d")
    for c in ("strike", "oi", "oi_chg", "volume", "ltp", "close", "lot"):
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce")
    return out.dropna(subset=["strike", "expiry"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="*", default=["NIFTY", "BANKNIFTY"])
    ap.add_argument("--date", default="")
    ap.add_argument("--outdir", default=str(OUT_DIR))
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("pandas not available")
        return 0

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    # NSE publishes the F&O bhavcopy after the close, usually around 18:00 IST. A run earlier than
    # that finds nothing for today, so it walks back to the last session that has a file rather than
    # reporting an empty day as if the market had not traded.
    from datetime import timedelta
    if args.date:
        days = [args.date]
    else:
        base = datetime.now(timezone.utc).date()
        days = [(base - timedelta(days=k)).isoformat() for k in range(0, 7)]

    df = None
    day = None
    for cand in days:
        got = norm_fo(fetch_bhavcopy(cand), cand)
        if got is not None and not got.empty:
            df, day = got, cand
            break
    if df is None or df.empty:
        print(f"no contracts in the last {len(days)} day(s) - nothing written")
        return 0

    want = set(s.upper() for s in args.symbols)
    df = df[df["symbol"].astype(str).str.upper().isin(want)]
    if df.empty:
        print(f"no rows for {sorted(want)} on {day}")
        return 0

    day_path = outdir / f"{day}.parquet"
    if day_path.exists():
        try:
            old = pd.read_parquet(day_path)
            df = pd.concat([old, df], ignore_index=True)
        except Exception:
            pass
    df = df.drop_duplicates(subset=["date", "symbol", "expiry", "strike", "type"], keep="last")
    df.to_parquet(day_path, index=False)

    files = sorted(outdir.glob("*.parquet"))
    total = 0
    for f in files:
        try:
            total += len(pd.read_parquet(f, columns=["strike"]))
        except Exception:
            continue
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "days": len(files), "contracts": total, "latest_date": day,
        "note": ("Per-contract option history from NSE's F&O bhavcopy, one row per contract per day, "
                 "stored separately from the files the F&O pages read. It carries the expiry, which "
                 "those files do not - that is what lets a single contract be followed over time. "
                 "Collected, not interpreted: no signal, no suggestion."),
        "by_symbol": df.groupby("symbol").size().to_dict(),
    }
    Path(SUMMARY).parent.mkdir(parents=True, exist_ok=True)
    Path(SUMMARY).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {day_path} | {len(df)} contracts | {len(files)} day(s), {total} total")
    return 0


if __name__ == "__main__":
    sys.exit(main())
