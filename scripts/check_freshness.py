#!/usr/bin/env python3
"""
check_freshness.py - fail loudly when the price archive is stale.

WHY THIS EXISTS
The pipeline logged "Wrote data/candles/daily.parquet | 3,510 symbols, 3,502,926 rows,
2019-01-01 -> 2026-10-23" on 5 December. It reported success. The archive was six weeks old.

Nothing caught it, because every check looked at whether the file was WRITTEN, not at what date the
data inside it reached. A writer that re-saves a cached file passes every test you can write about
its exit code.

This reads the newest date in the archive and refuses to let a build pass if it is behind. The
distinction that matters: indices.json and the news feed were fresh, so the site looked current while
every chart and technical was computed on October prices.

Usage
-----
  python scripts/check_freshness.py                  # exits 1 if stale
  python scripts/check_freshness.py --max-lag 4      # override the tolerance
  python scripts/check_freshness.py --json           # machine-readable
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

# THESE THREE ARE GIT-IGNORED BY DESIGN, so they can never exist on a fresh CI checkout. The
# watchdog used to treat that as fatal and went red on every single run - which is worse than no
# watchdog, because a check that is always red cannot tell you when something actually breaks.
# They are watched when present, and their absence is expected rather than an alarm; the
# per-symbol archive below is the one that has to be current.
OPTIONAL_ARCHIVES = {
    "data/candles/daily.parquet",
    "data/candles/daily_adj.parquet",
    "data/candles/cm_daily.parquet",
}

ARCHIVES = [
    "data/candles/daily.parquet",
    "data/candles/daily_adj.parquet",
    "data/candles/cm_daily.parquet",
    # THE PER-SYMBOL ARCHIVE WAS NOT WATCHED AT ALL, and it is the one six analysis steps read.
    # It sat at 2026-11-30 for two weeks while every archive this file did watch was current, so
    # the gate reported zero lag and let the run through on stale prices.
    "data/stock_history",
]

OUT = Path("docs/archive_health.json")

# Four calendar days covers a normal weekend plus one holiday. NSE closes for roughly 15 days a
# year; anything longer than this and the archive is genuinely behind, not merely between sessions.
DEFAULT_MAX_LAG = 4


def newest_date(path: Path):
    """The latest session in an archive, however the date column happens to be typed."""
    try:
        import pandas as pd
    except ImportError:
        return None, "pandas not installed"

    if not path.exists():
        return None, "file missing"

    # A FOLDER OF PER-SYMBOL FILES IS NOT A PARQUET FILE. data/stock_history holds one file per
    # symbol, so read_parquet on the folder raises. The newest session in the folder is the newest
    # across its files, and reading every one of them would cost more than it tells us - so this
    # samples the most recently modified files, which is where the newest bar will be.
    if path.is_dir():
        files = sorted(path.glob("*.parquet"), key=lambda f: f.stat().st_mtime, reverse=True)
        if not files:
            return None, "folder has no parquet files"
        best = None
        for f in files[:20]:
            try:
                dd = pd.read_parquet(f, columns=["date"])
                if len(dd) == 0:
                    continue
                s_ = pd.to_datetime(dd["date"], errors="coerce", utc=True)
                m = s_.max()
                if m is not None and (best is None or m > best):
                    best = m
            except Exception:
                continue
        if best is None:
            return None, "no readable dates in the folder"
        return best.date(), f"{len(files):,} symbol files"

    try:
        d = pd.read_parquet(path, columns=["date"])
    except Exception as e:
        return None, f"unreadable ({type(e).__name__}: {str(e)[:60]})"

    if len(d) == 0:
        return None, "empty"

    # Mixed dtypes are one of the ways this fails silently: rows appended as strings or as
    # timezone-aware stamps get dropped by a coerce that the caller never checks.
    try:
        s = pd.to_datetime(d["date"], errors="coerce", utc=True)
    except Exception as e:
        return None, f"date column unusable ({type(e).__name__})"

    dropped = int(s.isna().sum())
    if dropped and dropped == len(s):
        return None, "every date failed to parse"

    return s.max().date(), (f"{dropped:,} unparseable dates" if dropped else None)


def main() -> int:
    ap = argparse.ArgumentParser()
    # --max-age is accepted as an alias: the pipeline's step 12 already calls the script that way,
    # and a mismatch between a flag name and its caller is a silent break waiting to happen.
    ap.add_argument("--max-lag", "--max-age", dest="max_lag", type=int, default=DEFAULT_MAX_LAG)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    today = dt.date.today()
    report = {"checked_at": str(today), "max_lag_days": args.max_lag, "archives": []}
    worst = 0
    stale = []

    for rel in ARCHIVES:
        p = Path(rel)
        latest, note = newest_date(p)
        row = {"path": rel, "newest": str(latest) if latest else None,
               "note": note, "lag_days": None, "stale": True}
        if latest:
            lag = (today - latest).days
            row["lag_days"] = lag
            row["stale"] = lag > args.max_lag
            worst = max(worst, lag)
            if row["stale"]:
                stale.append(row)
        else:
            stale.append(row)
        report["archives"].append(row)

    # THE VERDICT IS ABOUT THE ARCHIVES THAT MUST BE THERE. A git-ignored file being absent is not
    # staleness, and treating it as such is what kept this check red every single run.
    required_stale = [r for r in stale if r.get("path") not in OPTIONAL_ARCHIVES]
    report["stale"] = bool(required_stale)
    report["worst_lag_days"] = worst
    report["optional_absent"] = sorted(r["path"] for r in stale
                                       if r.get("path") in OPTIONAL_ARCHIVES and not r["newest"])

    # Written even when healthy, so the site can show it and a reader can see the date the prices
    # actually reach - not the date the file was written.
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=1))
    else:
        for r in report["archives"]:
            if r["newest"]:
                flag = "STALE" if r["stale"] else "ok"
                print(f"  {flag:5}  {r['path']:<34} newest {r['newest']}  "
                      f"({r['lag_days']} days)" + (f"  [{r['note']}]" if r["note"] else ""))
            else:
                print(f"  MISS   {r['path']:<34} {r['note']}")

    if required_stale:
        missing = [r for r in required_stale if not r["newest"]]
        if missing:
            print(f"\nFATAL: {len(missing)} archive(s) could not be read at all, so freshness "
                  f"cannot be established.")
            print("A missing archive is not the same as a stale one - treat it as worse.")
        else:
            print(f"\nFATAL: the price archive is behind. Worst lag {worst} days, tolerance "
                  f"{args.max_lag}.")
        print("Every chart, technical and backtest is computed on those older prices, even though")
        print("indices.json and the news feed look current. Fix the ingestion before shipping.")
        return 1

    print(f"\nArchive fresh: newest session {today - dt.timedelta(days=worst)}, "
          f"{worst} days behind today, within the {args.max_lag} day tolerance.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
