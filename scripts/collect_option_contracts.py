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


BHAV = ("https://nsearchives.nseindia.com/content/fo/"
        "BhavCopy_NSE_FO_0_0_0_{ymd}_F_bhavcopy.zip")


def fetch_bhavcopy(day: str):
    """The F&O bhavcopy: every contract, with expiry, strike, type and OI.

    NSE's live option-chain endpoint refuses cloud IPs, and it only ever shows today. The bhavcopy
    is the same data as a file, carries the expiry the live JSON omits, and can be pulled for any
    past session - so this both works and backfills.
    """
    import io
    import zipfile
    try:
        import pandas as pd
    except ImportError:
        return None
    ymd = day.replace("-", "")
    url = BHAV.format(ymd=ymd)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                name = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
                if not name:
                    return None
                df = pd.read_csv(z.open(name))
            return df
        except Exception as e:
            if attempt == 2:
                print(f"  bhavcopy {day}: unavailable ({type(e).__name__})")
            time.sleep(2)
    return None


def norm_fo(df, day: str):
    """NSE renamed these columns across file versions; fold both sets into one."""
    if df is None or df.empty:
        return None
    m = {}
    for canon, cands in {
        "symbol": ["TckrSymb", "SYMBOL", "symbol"],
        "expiry": ["XpryDt", "EXPIRY_DT", "expiry"],
        "strike": ["StrkPric", "STRIKE_PR", "strike"],
        "type": ["OptnTp", "OPTION_TYP", "type"],
        "oi": ["OpnIntrst", "OPEN_INT", "oi"],
        "oi_chg": ["ChngInOpnIntrst", "CHG_IN_OI", "oi_chg"],
        "volume": ["TtlTradgVol", "CONTRACTS", "volume"],
        "ltp": ["LastPric", "SETTLE_PR", "ltp"],
        "close": ["ClsPric", "CLOSE", "close"],
    }.items():
        for c in cands:
            if c in df.columns:
                m[canon] = c
                break
    if "type" not in m or "strike" not in m or "expiry" not in m:
        return None
    out = pd.DataFrame({k: df[v] for k, v in m.items()})
    out = out[out["type"].astype(str).str.upper().isin(["CE", "PE"])]
    out["date"] = day
    out["expiry"] = pd.to_datetime(out["expiry"], errors="coerce").dt.strftime("%Y-%m-%d")
    for c in ("strike", "oi", "oi_chg", "volume", "ltp", "close"):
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
    day = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    df = norm_fo(fetch_bhavcopy(day), day)
    if df is None or df.empty:
        print(f"no contracts for {day} - nothing written")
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
