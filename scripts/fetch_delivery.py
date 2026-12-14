#!/usr/bin/env python3
"""
fetch_delivery.py - keep a growing history of NSE delivery data.

WHY THIS FILE EXISTS. The repo already published docs/delivery.json, but it is a ONE-DAY snapshot:
2,793 stocks, replaced every night. The daily price archive is open, high, low, close and volume
only, so delivery percentage - the one measure that separates someone accumulating a stock from
someone day-trading it - had no history anywhere in the repo.

THE SOURCE is NSE's security-wise bhavcopy, sec_bhavdata_full, which carries DELIV_QTY and DELIV_PER
per symbol per day. It is a different file from the OHLCV bhavcopy and it is reachable from the
archives server, which is the host that answers when the main API returns 403.

INCREMENTAL BY DESIGN. It reads what is already stored, works out which dates are missing, and
fetches only those. A nightly run adds one row set; a backfill adds many; a re-run adds nothing.

Usage
-----
  python fetch_delivery.py --backfill 60          # the last 60 calendar days
  python fetch_delivery.py --latest               # just the most recent session
  python fetch_delivery.py --date 2026-12-09
  python fetch_delivery.py --status               # what is held, without fetching
"""

from __future__ import annotations

import argparse
import io
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

BASE = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d}.csv"
# A USER AGENT WITH A URL IN IT IS REFUSED. The polite-looking version, with a contact link for the
# site, timed out on every request while the same string without the URL returned 405 KB immediately.
# NSE's archive server appears to reject the plus-URL form, so the plain one is used and the site is
# named here instead. Checked both ways before choosing.
UA = "Mozilla/5.0 (compatible; ArthaSaar/1.0)"
STORE = "data/nse/delivery.parquet"
COLS = ["SYMBOL", "SERIES", "DATE1", "PREV_CLOSE", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE",
        "LAST_PRICE", "CLOSE_PRICE", "AVG_PRICE", "TTL_TRD_QNTY", "TURNOVER_LACS",
        "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER"]


def fetch_day(d: date):
    """One session's delivery file, or None when the exchange was shut."""
    url = BASE.format(d=d.strftime("%d%m%Y"))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
    except Exception:
        return None
    if not raw or len(raw) < 2000:
        return None
    return raw


def parse(raw):
    import pandas as pd
    try:
        df = pd.read_csv(io.BytesIO(raw), skipinitialspace=True)
    except Exception:
        return None
    df.columns = [c.strip().upper() for c in df.columns]
    if "DELIV_PER" not in df.columns or "SYMBOL" not in df.columns:
        return None
    keep = [c for c in COLS if c in df.columns]
    df = df[keep].copy()
    # equity series only: the file also carries trade-for-trade and other series, and mixing them
    # makes a delivery percentage that is not comparable across rows
    if "SERIES" in df.columns:
        df = df[df["SERIES"].astype(str).str.strip() == "EQ"]
    for c in ("DELIV_QTY", "DELIV_PER", "TTL_TRD_QNTY", "CLOSE_PRICE", "TURNOVER_LACS",
              "NO_OF_TRADES", "PREV_CLOSE", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "LAST_PRICE"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip()
    # the file's date column is '09-Dec-2026'; normalise so it joins with everything else
    df["date"] = pd.to_datetime(df["DATE1"], format="%d-%b-%Y", errors="coerce")
    df = df.dropna(subset=["date"])
    df = df.drop(columns=["DATE1"], errors="ignore")
    return df


def load_store(path: Path):
    import pandas as pd
    if not path.exists():
        return None
    try:
        return pd.read_parquet(path)
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Keep a growing NSE delivery history.")
    ap.add_argument("--store", default=STORE)
    ap.add_argument("--backfill", type=int, default=0, help="days back from today")
    ap.add_argument("--date", default="")
    ap.add_argument("--latest", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    store = Path(args.store)
    have = load_store(store)

    if args.status:
        if have is None or have.empty:
            print("no delivery history stored yet")
            return 0
        d = pd.to_datetime(have["date"])
        print(f"delivery history: {len(have):,} rows, {d.dt.date.nunique()} sessions")
        print(f"  from {d.min().date()} to {d.max().date()}")
        print(f"  symbols on the latest session: {have[have['date'] == have['date'].max()]['SYMBOL'].nunique()}")
        return 0

    held = set()
    if have is not None and not have.empty:
        held = set(pd.to_datetime(have["date"]).dt.date)

    if args.date:
        targets = [date.fromisoformat(args.date)]
    elif args.backfill:
        today = date.today()
        targets = [today - timedelta(days=k) for k in range(args.backfill)]
    elif args.latest:
        today = date.today()
        targets = [today - timedelta(days=k) for k in range(8)]
    else:
        targets = [date.today() - timedelta(days=k) for k in range(3)]

    targets = [t for t in targets if t.weekday() < 5 and t not in held]
    targets.sort(reverse=True)
    if not targets:
        print("nothing missing - the store already holds every date asked for")
        return 0

    frames = []
    got = 0
    for t in targets:
        raw = fetch_day(t)
        if raw is None:
            continue
        df = parse(raw)
        if df is None or df.empty:
            continue
        frames.append(df)
        got += 1
        print(f"  {t}  {len(df):,} symbols")

    if not frames:
        print("no new sessions fetched - holidays, or the archive did not answer")
        return 0

    new = pd.concat(frames, ignore_index=True)
    if have is not None and not have.empty:
        combined = pd.concat([have, new], ignore_index=True)
    else:
        combined = new
    combined = combined.drop_duplicates(subset=["date", "SYMBOL"], keep="last")
    combined = combined.sort_values(["date", "SYMBOL"]).reset_index(drop=True)

    store.parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(store, index=False)

    d = pd.to_datetime(combined["date"])
    print(f"\nwrote {store}")
    print(f"  {len(combined):,} rows across {d.dt.date.nunique()} sessions, "
          f"{d.min().date()} to {d.max().date()}")
    print(f"  added {got} session(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
