#!/usr/bin/env python3
"""
archive_daily_snapshots.py - jo files roz overwrite hoti hain, unki history rakho.

PROBLEM. docs/delivery.json, docs/fo_ban.json aur docs/rollover.json har run par poori tarah overwrite
hoti hain. Aaj ki file kal ki file nahi jaanti, toh:

  delivery z-score          - kya aaj ka delivery 60 din ke average se zyada hai?
  ban-entry / ban-exit      - koi stock ban mein kab aaya aur kab nikla?
  rollover vs average       - is expiry ka rollover normal se zyada tha ya kam?

teenon sawaal history ke bina poochhe hi nahi ja sakte. Aur history aaj se banegi - woh kal se nahi
ban sakti. Isliye deri ka matlab hai data jo kabhi nahi milega.

YEH SCRIPT. Har snapshot ko ek parquet mein append karti hai, date ke saath. Idempotent - same date
pehle hata kar likhi jati hai, toh pipeline failure par retry duplicate nahi banata.

KYA NAHI KARTA. Purani history invent nahi karta. Jo aaj se pehle ka data hai woh nahi hai, aur file
yeh likhti hai instead of backfilling from memory.

Usage
-----
  python archive_daily_snapshots.py
  python archive_daily_snapshots.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# source json -> (history parquet, the shape it holds)
SOURCES = {
    "docs/delivery.json": "data/nse/delivery_history.parquet",
    "docs/fo_ban.json": "data/nse/fo_ban_history.parquet",
    "docs/rollover.json": "data/nse/rollover_history.parquet",
}


def flatten(obj, prefix=""):
    """
    A snapshot is a document of unknown shape. This turns it into flat rows so a history can hold it
    without assuming a schema that will be wrong next month - which is the reason the first version of
    a feature table ends up dropping half its columns.
    """
    rows = []
    if isinstance(obj, list):
        for x in obj:
            rows.extend(flatten(x, prefix))
    elif isinstance(obj, dict):
        # a dict of lists is a table; a dict of values is one row
        lists = {k: v for k, v in obj.items() if isinstance(v, list)}
        if lists:
            for k, v in lists.items():
                for x in v:
                    if isinstance(x, dict):
                        r = dict(x)
                        r.setdefault("_group", k)
                        rows.extend(flatten(r, prefix))
                    else:
                        # A LIST OF SCALARS IS STILL DATA. fo_ban.json carries symbols as a list of
                        # strings, and the first version only kept lists of dicts - so the ban list,
                        # the one file where the names are the whole content, archived nothing.
                        rows.append({"_group": k, "value": x})
        else:
            flat = {}
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    flat[k] = json.dumps(v, separators=(",", ":"))[:400]
                else:
                    flat[k] = v
            if flat:
                rows.append(flat)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Append today's single-day snapshots to a history.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import pandas as pd

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    added_total, skipped = 0, []

    for src, dst in SOURCES.items():
        sp = Path(src)
        if not sp.exists():
            skipped.append(f"{src} (not present)")
            continue
        try:
            obj = json.loads(sp.read_text(encoding="utf-8"))
        except Exception as e:
            skipped.append(f"{src} ({type(e).__name__})")
            continue

        rows = flatten(obj)
        if not rows:
            skipped.append(f"{src} (no rows)")
            continue

        df = pd.DataFrame(rows)
        df.insert(0, "date", today)

        dp = Path(dst)
        if dp.exists():
            old = pd.read_parquet(dp)
            before = old["date"].nunique()
            old = old[old["date"] != today]          # idempotent
            merged = pd.concat([old, df], ignore_index=True)
        else:
            before = 0
            merged = df

        # drop a fully duplicated row, keep the rest
        merged = merged.drop_duplicates()
        after = merged["date"].nunique()

        print(f"{src.split('/')[-1]:<18} {len(df):>5} rows | "
              f"{before} dates -> {after} dates")
        added_total += len(df)

        if not args.dry_run:
            dp.parent.mkdir(parents=True, exist_ok=True)
            tmp = dp.with_suffix(".tmp.parquet")
            merged.to_parquet(tmp, index=False)
            tmp.replace(dp)

    if skipped:
        print("\nskipped:")
        for x in skipped:
            print(f"  {x}")

    print(f"\n{added_total} rows {'would be ' if args.dry_run else ''}archived for {today}")
    print("History starts today. Nothing before it can be recovered, and nothing is invented.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
