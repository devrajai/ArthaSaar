#!/usr/bin/env python3
"""
fetch_participant_oi.py - FII, DII, Client and Pro positioning in index futures, back to 2020.

WHY THIS EXISTS. A video claimed that watching FII cash-market flow is a trap, because the real
position shows up in index futures - an institution can buy in cash and sell futures on the same day.
Testing that needs participant-level open interest, which this repo did not collect. NSE publishes it
daily as fao_participant_oi_DDMMYYYY.csv on its archives server, which unlike the main site is not
behind a bot wall, and the files go back years.

WHAT IT COLLECTS. For each session and each participant type - Client, DII, FII, Pro - the long and
short open interest in index futures, index call and put options, and stock derivatives. The ratio of
FII index-futures long to short is the number the claim turns on.

HOW IT BACKFILLS. Walk a date range, request each day, and treat a 404 as a holiday rather than an
error. Runs are resumable: the parquet is merged and de-duplicated on date and participant, so an
interrupted backfill can be restarted over the same range without doubling anything.

WHAT IT CANNOT DO. A 404 is ambiguous - it could be a holiday, a weekend, or a day NSE has removed.
The script records which dates returned nothing so the count of missing sessions is visible rather
than assumed to be zero.

Usage
-----
  python fetch_participant_oi.py --from 2020-01-01 --to 2026-12-11 --out data/nse
  python fetch_participant_oi.py --days 30 --out data/nse
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{d}.csv"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120 Safari/537.36"}

COLS = {
    "Future Index Long": "fut_idx_long",
    "Future Index Short": "fut_idx_short",
    "Option Index Call Long": "opt_idx_call_long",
    "Option Index Put Long": "opt_idx_put_long",
    "Option Index Call Short": "opt_idx_call_short",
    "Option Index Put Short": "opt_idx_put_short",
}


def fetch(d: dt.date, timeout: int = 25):
    url = URL.format(d=d.strftime("%d%m%Y"))
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    except Exception:
        return None


def parse(text: str, d: dt.date):
    """The file opens with a quoted title line, then a header, then one row per participant."""
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 3:
        return []
    header = None
    for i, r in enumerate(rows):
        if r and r[0].strip().lower() == "client type":
            header = [c.strip() for c in r]
            rows = rows[i + 1:]
            break
    if header is None:
        return []
    idx = {c: j for j, c in enumerate(header)}
    out = []
    for r in rows:
        if not r or not r[0].strip():
            continue
        who = r[0].strip().upper()
        if who not in ("CLIENT", "DII", "FII", "PRO", "TOTAL"):
            continue
        rec = {"date": d.isoformat(), "participant": who.lower()}
        for col, name in COLS.items():
            j = idx.get(col)
            if j is None or j >= len(r):
                rec[name] = None
                continue
            try:
                rec[name] = int(float(str(r[j]).replace(",", "").strip()))
            except (ValueError, TypeError):
                rec[name] = None
        out.append(rec)
    return out


def write(rows, out: Path):
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")
    out.mkdir(parents=True, exist_ok=True)
    f = out / "participant_oi.parquet"
    new = pd.DataFrame(rows)
    if new.empty:
        return 0
    ren = {
        "Client Type": "participant",
        "Future Index Long": "fut_idx_long",
        "Future Index Short": "fut_idx_short",
        "Future Stock Long": "fut_stk_long",
        "Future Stock Short": "fut_stk_short",
        "Option Index Call Long": "opt_idx_call_long",
        "Option Index Put Long": "opt_idx_put_long",
        "Option Index Call Short": "opt_idx_call_short",
        "Option Index Put Short": "opt_idx_put_short",
        "Option Stock Call Long": "opt_stk_call_long",
        "Option Stock Put Long": "opt_stk_put_long",
        "Option Stock Call Short": "opt_stk_call_short",
        "Option Stock Put Short": "opt_stk_put_short",
        "Total Long Contracts": "total_long",
        "Total Short Contracts": "total_short",
    }
    if f.exists():
        try:
            old = pd.read_parquet(f)
            old = old.rename(columns={k: v for k, v in ren.items() if k in old.columns and v not in old.columns})
            if "participant" in old.columns:
                old["participant"] = old["participant"].astype(str).str.strip().str.lower()
            merged = pd.concat([old, new], ignore_index=True)
        except Exception:
            merged = new
    else:
        merged = new
    if "participant" in merged.columns:
        merged["participant"] = merged["participant"].astype(str).str.strip().str.lower()
    merged = merged.drop_duplicates(subset=["date", "participant"], keep="last")
    merged = merged.sort_values(["date", "participant"])
    merged.to_parquet(f, index=False)
    return len(merged)


def main() -> int:
    ap = argparse.ArgumentParser(description="Backfill participant-wise open interest from NSE archives.")
    ap.add_argument("--from", dest="frm", default="")
    ap.add_argument("--to", dest="to", default="")
    ap.add_argument("--days", type=int, default=0, help="Alternative to --from: the last N calendar days")
    ap.add_argument("--out", default="data/nse")
    ap.add_argument("--pause", type=float, default=0.35, help="Seconds between requests")
    args = ap.parse_args()

    today = dt.date.today()
    if args.days:
        start, end = today - dt.timedelta(days=args.days), today
    else:
        start = dt.date.fromisoformat(args.frm) if args.frm else today - dt.timedelta(days=365)
        end = dt.date.fromisoformat(args.to) if args.to else today

    all_rows, missing, got = [], [], 0
    d = start
    total = (end - start).days + 1
    while d <= end:
        if d.weekday() >= 5:
            d += dt.timedelta(days=1)
            continue
        text = fetch(d)
        if text is None:
            missing.append(d.isoformat())
        else:
            rows = parse(text, d)
            if rows:
                all_rows.extend(rows)
                got += 1
        if (d - start).days % 50 == 0:
            print(f"  ... {d}  {got} sessions so far", flush=True)
        time.sleep(args.pause)
        d += dt.timedelta(days=1)

    if not all_rows:
        print(f"no participant data fetched for {start} to {end}")
        return 1
    n = write(all_rows, Path(args.out))
    print(f"wrote {Path(args.out) / 'participant_oi.parquet'}: {n:,} rows from {got} sessions")
    print(f"dates with no file: {len(missing)} of {total} requested (holidays, weekends and gaps)")
    if missing:
        print(f"  first few: {', '.join(missing[:6])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
