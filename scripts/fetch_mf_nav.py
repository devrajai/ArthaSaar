#!/usr/bin/env python3
"""
fetch_mf_nav.py - mutual fund NAV history, so alpha and beta can actually be measured.

WHY THIS IS A SEPARATE COLLECTOR. mf_data.json carries SIP returns and holding periods, which is
enough to compare a fund's headline number with another's. It is not enough to say whether the fund
beat the market or simply took more risk: that needs each fund's own NAV series against a benchmark,
over the same dates.

WHAT AMFI PUBLISHES, AND WHICH ENDPOINT. The daily NAVAll.txt file holds one NAV per scheme - today's.
Building ten years from that would take ten years. The portal's history report takes a date range and
returns every scheme's NAV across it, which is one call for the whole period.

BOTH ARE TRIED. The history endpoint is the one that produces a usable series; NAVAll.txt is the
fallback, and a run that only gets the fallback appends one more day to a series that grows.

WHAT THIS DOES NOT DO. It does not rank funds, does not pick one, and does not say a fund is good. It
writes NAV series. What anyone concludes from them is their business.

Usage
-----
  python fetch_mf_nav.py --from 2016-01-01 --to 2026-12-31 --out data/mf_nav
  python fetch_mf_nav.py --daily-only --out data/mf_nav
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import sys
import urllib.request
from pathlib import Path

HISTORY = ("https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx"
           "?frmdt={frm}&todt={to}&mf=0")
DAILY = "https://www.amfiindia.com/spages/NAVAll.txt"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar/1.0; +https://arthasaar.vercel.app)"}


def fetch(url: str, timeout: int = 90) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    for enc in ("utf-8", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def parse_daily(text: str):
    """NAVAll.txt: scheme code;ISIN;ISIN;name;nav;date, with fund-house headers between sections."""
    rows = []
    for line in text.splitlines():
        parts = line.split(";")
        if len(parts) < 6:
            continue
        code = parts[0].strip()
        if not code.isdigit():
            continue
        name = parts[3].strip()
        try:
            nav = float(parts[4].strip())
        except ValueError:
            continue
        date = parts[5].strip()
        if nav <= 0 or not name:
            continue
        rows.append({"code": code, "name": name, "nav": nav, "date": date})
    return rows


def parse_history(text: str):
    """The history report is semicolon separated with a header line partway down."""
    rows = []
    started = False
    for line in text.splitlines():
        if "Scheme Code" in line and "Net Asset Value" in line:
            started = True
            continue
        if not started:
            continue
        parts = [p.strip() for p in line.split(";")]
        if len(parts) < 8:
            continue
        code = parts[0]
        if not code.isdigit():
            continue
        try:
            nav = float(parts[4])
        except (ValueError, IndexError):
            continue
        date = parts[7] if len(parts) > 7 else ""
        # AMFI writes dates as dd-MMM-yyyy
        try:
            d = dt.datetime.strptime(date, "%d-%b-%Y").date().isoformat()
        except ValueError:
            continue
        name = parts[3]
        if nav > 0 and name:
            rows.append({"code": code, "name": name, "nav": nav, "date": d})
    return rows


def write_store(rows, out: Path, source: str):
    """One parquet per scheme is too many files; one long table is simpler to grow and to query."""
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")
    out.mkdir(parents=True, exist_ok=True)
    f = out / "nav_history.parquet"
    new = pd.DataFrame(rows)
    new["date"] = pd.to_datetime(new["date"], errors="coerce")
    new = new.dropna(subset=["date", "nav"])
    if new.empty:
        print("nothing to write")
        return 0
    if f.exists():
        try:
            old = pd.read_parquet(f)
            merged = pd.concat([old, new], ignore_index=True)
        except Exception:
            merged = new
    else:
        merged = new
    merged = merged.drop_duplicates(subset=["code", "date"], keep="last")
    merged = merged.sort_values(["code", "date"])
    merged.to_parquet(f, index=False)
    print(f"wrote {f}: {len(merged):,} rows, {merged['code'].nunique():,} schemes, "
          f"{merged['date'].min().date()} to {merged['date'].max().date()} (from {source})")
    return len(merged)


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch mutual fund NAV history from AMFI.")
    ap.add_argument("--from", dest="frm", default="")
    ap.add_argument("--to", dest="to", default="")
    ap.add_argument("--out", default="data/mf_nav")
    ap.add_argument("--daily-only", action="store_true")
    args = ap.parse_args()

    out = Path(args.out)
    total = 0

    if not args.daily_only:
        to = args.to or dt.date.today().isoformat()
        frm = args.frm or (dt.date.today() - dt.timedelta(days=3650)).isoformat()
        url = HISTORY.format(frm=f"{frm[:10]}", to=f"{to[:10]}")
        try:
            text = fetch(url)
            rows = parse_history(text)
            print(f"history report: {len(rows):,} NAV rows parsed")
            if rows:
                total = write_store(rows, out, "history report")
        except Exception as e:
            print(f"history report failed: {str(e)[:120]}")
            print("falling back to the daily file, which appends one day at a time")

    # the daily file is always worth reading: it catches today even when history fails
    try:
        text = fetch(DAILY)
        rows = parse_daily(text)
        print(f"daily file: {len(rows):,} schemes")
        if rows:
            total = write_store(rows, out, "daily file") or total
    except Exception as e:
        print(f"daily file failed: {str(e)[:120]}")

    if not total:
        print("no NAV data written - both endpoints failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
