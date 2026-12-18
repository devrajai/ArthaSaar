#!/usr/bin/env python3
"""
merge_bhavcopy_archive.py - naye bhavcopy ko daily archive mein jodo.

PROBLEM. Pipeline ke do hisse alag sources padh rahe the. Alerts aur rule library data/stock_history se
padhte hain, jo 17 December tak pahunch gaya. recap aur home_facts data/candles/daily.parquet se padhte
hain, jo 16 December par ruk gaya - aur isliye "Today in one line" ek session peeche dikh raha tha jabki
agla data maujood tha.

Wajah yeh thi ki naya bhavcopy fetcher data/candles/today.parquet likhta hai, aur woh archive se juda hi
nahi tha. Yeh script woh jod deti hai.

KYA KARTI HAI
  naya file padho
  purane archive mein woh sessions hata do jo naye file mein hain (overwrite, duplicate nahi)
  dono jodo, date par sort karo
  wapas likho

IDEMPOTENT. Do baar chalao, doosri baar kuch nahi badalta - kyunki same date ke rows pehle hata diye
jate hain. Ek merge jo dobara chalane par duplicate banaye woh bug hai, feature nahi.

Usage
-----
  python merge_bhavcopy_archive.py --new data/candles/today.parquet --archive data/candles/daily.parquet
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Append a fetched bhavcopy into the daily archive.")
    ap.add_argument("--new", required=True)
    ap.add_argument("--archive", default="data/candles/daily.parquet")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import pandas as pd

    np_ = Path(args.new)
    ap_ = Path(args.archive)
    if not np_.exists():
        print(f"{np_} nahi mila")
        return 1

    new = pd.read_parquet(np_)
    if not len(new):
        print("naya file khaali hai")
        return 1
    new["date"] = pd.to_datetime(new["date"]).dt.strftime("%Y-%m-%d")
    new_dates = set(new["date"].unique())
    print(f"new: {len(new):,} rows, sessions {sorted(new_dates)}")

    if not ap_.exists():
        if args.dry_run:
            print(f"archive missing - would create it with {len(new):,} rows")
            return 0
        ap_.parent.mkdir(parents=True, exist_ok=True)
        new.to_parquet(ap_, index=False)
        print(f"archive created with {len(new):,} rows -> {ap_}")
        return 0

    old = pd.read_parquet(ap_)
    old["date"] = pd.to_datetime(old["date"]).dt.strftime("%Y-%m-%d")
    before = old["date"].nunique()

    # drop the sessions the new file carries, then append - so a re-run cannot duplicate
    overlap = set(old["date"].unique()) & new_dates
    kept = old[~old["date"].isin(new_dates)]

    # align columns: the archive may carry fewer fields than the fresh fetch
    cols = [c for c in old.columns if c in new.columns]
    missing = [c for c in old.columns if c not in new.columns]
    for c in missing:
        kept = kept.copy()
    merged = pd.concat([kept, new[cols]], ignore_index=True)
    merged = merged.drop_duplicates(subset=["date", "symbol"]) if "symbol" in merged.columns \
        else merged.drop_duplicates(subset=["date"])
    merged = merged.sort_values("date")

    after = merged["date"].nunique()
    print(f"archive: {before} sessions -> {after} sessions "
          f"({len(merged):,} rows, {len(overlap)} replaced)")
    if missing:
        print(f"  columns only in the archive, left as null on new rows: {missing[:6]}")

    if args.dry_run:
        print("dry run - nothing written")
        return 0

    tmp = ap_.with_suffix(".tmp.parquet")
    merged.to_parquet(tmp, index=False)
    tmp.replace(ap_)
    print(f"-> {ap_}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
