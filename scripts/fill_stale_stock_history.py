#!/usr/bin/env python3
"""
fill_stale_stock_history.py - top up per-symbol files that end before the newest session.

WHY. data/stock_history/*.parquet is written by sync_stock_history.py from the daily candle
archive. When that archive comes back from the release asset frozen on 23 October 2026 and the
Yahoo self-heal is rate-limited, the symbols it could not fetch simply stop on that date - 476
files ended on 2026-10-23. The pipeline now fills them from the bhavcopy archive (step 5c
--extra), but a gap that already exists in the repo has to be closed once.

WHAT IT DOES. For every file whose last bar is older than --min-last (default 2026-10-01),
ask Yahoo for the daily bars after that date and append them. Existing rows are never changed;
a date already present is skipped.

USAGE
  python scripts/fill_stale_stock_history.py --min-last 2026-10-01
  python scripts/fill_stale_stock_history.py --dry-run
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.request
from pathlib import Path

HIST = Path("data/stock_history")
CHART = ("https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
         "?period1={p1}&period2={p2}&interval=1d")
UA = {"User-Agent": "Mozilla/5.0"}


def fetch(sym: str, p1: int, p2: int):
    url = CHART.format(sym=sym, p1=p1, p2=p2)
    try:
        raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25).read()
        d = json.loads(raw)
        r = (d.get("chart") or {}).get("result") or []
        if not r:
            return None
        res = r[0]
        ts = res.get("timestamp") or []
        q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
        out = []
        for i, t in enumerate(ts):
            c = (q.get("close") or [None])[i]
            if c is None:
                continue
            out.append({
                "ts": float(t),
                "date": dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d"),
                "open": q.get("open")[i], "high": q.get("high")[i],
                "low": q.get("low")[i], "close": c,
                "volume": (q.get("volume") or [None])[i] or 0,
            })
        return out
    except Exception as e:  # noqa: BLE001
        return {"__error__": f"{type(e).__name__}: {str(e)[:80]}"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(HIST))
    ap.add_argument("--min-last", default="2026-10-01",
                    help="only files whose last bar is older than this are topped up")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sleep", type=float, default=0.4, help="pause between requests, seconds")
    args = ap.parse_args()

    import pandas as pd

    root = Path(args.dir)
    files = sorted(root.glob("*_NS.parquet"))
    todo = []
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["date"])
            last = str(pd.to_datetime(d["date"]).max())[:10]
        except Exception:
            continue
        if args.min_last <= last < "2026-12-31":
            todo.append((f, last))
    print(f"{len(files)} files, {len(todo)} end before 2026-12-31 and at/after {args.min_last}")
    if args.dry_run:
        for f, last in todo[:20]:
            print("  ", f.name, last)
        return 0

    p2 = int(time.time()) + 86400
    filled = 0
    added_rows = 0
    failed = []
    for i, (f, last) in enumerate(todo, 1):
        sym = f.name.replace("_NS.parquet", "") + ".NS"
        p1 = int(dt.datetime.fromisoformat(last).replace(tzinfo=dt.timezone.utc).timestamp()) + 86400
        got = fetch(sym, p1, p2)
        time.sleep(args.sleep)
        if got is None:
            continue                       # nothing new (delisted, renamed, no bar)
        if isinstance(got, dict) and "__error__" in got:
            failed.append((sym, got["__error__"]))
            continue
        if not got:
            continue
        try:
            old = pd.read_parquet(f)
            old["date"] = pd.to_datetime(old["date"])
            new = pd.DataFrame(got)
            new["date"] = pd.to_datetime(new["date"])
            keep = [c for c in old.columns if c in new.columns]
            merged = pd.concat([old[keep], new[keep]], ignore_index=True)
            merged = merged.drop_duplicates(subset=["date"], keep="first").sort_values("date")
            if len(merged) > len(old):
                added_rows += len(merged) - len(old)
                merged.to_parquet(f, index=False)
                filled += 1
        except Exception as e:  # noqa: BLE001
            failed.append((sym, f"{type(e).__name__}: {str(e)[:60]}"))
        if i % 50 == 0:
            print(f"  {i}/{len(todo)} ... filled {filled}, rows +{added_rows}, failed {len(failed)}")
            sys.stdout.flush()

    print(f"done: {filled} files topped up, {added_rows:,} rows added, {len(failed)} failed")
    for s, e in failed[:15]:
        print("  fail", s, e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
