#!/usr/bin/env python3
"""
build_manifest.py - har published file ka session date, ek jagah.

KYUN. Do bugs is hafte isi wajah se aaye: pipeline ke do hisse alag files padh rahe the.

  1. Freshness gate data/stock_history dekhta tha, aur usse sync karne wala step gate ke NEECHE tha
  2. Bhavcopy data/candles/today.parquet mein likhta tha, aur recap data/candles/daily.parquet padhta tha

Dono mein ek hissa aage tha aur doosra peeche, aur kisi ko pata nahi chala. 196 steps hain, 50
workflows, aur har ek apni file padhta hai - teesri baar hoga.

YEH KYA KARTA HAI. Har docs/*.json kholta hai, usme se session date nikaalta hai (kai field naam
hain), aur sabko ek manifest mein likhta hai. Phir batata hai kaunse files baaki se peeche hain.

FAIL KAB. --strict ke saath, agar koi file max_lag se zyada peeche ho to exit code 1. Pipeline usse
loudly fail kar sakti hai instead of publishing a page where half the cards are from different days.

Usage
-----
  python build_manifest.py --docs docs --out docs/data_manifest.json
  python build_manifest.py --strict --max-lag 3
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

# The field names different builders happened to use for "which session is this".
DATE_KEYS = ("as_of", "asof", "session", "updated", "generated", "date", "market_date",
             "latest_date", "data_asof", "last_session", "checked_at")

# A file whose newest value is older than the newest file overall by more than this is behind.
DEFAULT_LAG = 3


def _as_date(v):
    if v is None:
        return None
    s = str(v)[:10]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d-%b-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _find_date(obj, depth=0):
    """Look for a session date near the top of the document, not anywhere in it."""
    if depth > 2 or not isinstance(obj, dict):
        return None
    for k in DATE_KEYS:
        if k in obj:
            d = _as_date(obj[k])
            if d:
                return d
    # one level in, for files that wrap their payload
    for v in obj.values():
        if isinstance(v, dict):
            d = _find_date(v, depth + 1)
            if d:
                return d
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="One manifest of what session every published file covers.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="docs/data_manifest.json")
    ap.add_argument("--max-lag", type=int, default=DEFAULT_LAG)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    docs = Path(args.docs)
    files = sorted(docs.glob("*.json"))
    if not files:
        print(f"{docs} mein koi json nahi")
        return 1

    rows = []
    for f in files:
        if f.name == "data_manifest.json":
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        dt = _find_date(d) if isinstance(d, dict) else None
        size = f.stat().st_size
        rows.append({"file": f.name, "session": dt.isoformat() if dt else None,
                     "bytes": size})

    dated = [r for r in rows if r["session"]]
    undated = [r for r in rows if not r["session"]]
    if not dated:
        print("koi file apna session date nahi bata rahi")
        return 1

    newest = max(date.fromisoformat(r["session"]) for r in dated)
    for r in dated:
        lag = (newest - date.fromisoformat(r["session"])).days
        r["lag_days"] = lag
        r["behind"] = lag > args.max_lag

    behind = [r for r in dated if r["behind"]]
    behind.sort(key=lambda r: -r["lag_days"])

    out = {
        "checked_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "newest_session": newest.isoformat(),
        "max_lag_days": args.max_lag,
        "files": len(rows),
        "dated": len(dated),
        "undated": len(undated),
        "behind": len(behind),
        "behind_list": [{"file": r["file"], "session": r["session"], "lag_days": r["lag_days"]}
                        for r in behind[:40]],
        "undated_list": [r["file"] for r in undated][:60],
        "what": ("The session date of every published JSON, in one place. Two parts of this pipeline "
                 "have already read different files and disagreed about which day it was; this is the "
                 "check that would have caught both."),
        "note": ("A file counts as behind when its own session date is more than the allowed lag "
                 "behind the newest file in the folder. Undated files are listed separately - a file "
                 "that cannot say which session it covers cannot be checked at all."),
    }
    Path(args.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

    print(f"{len(rows)} files | {len(dated)} dated | {len(undated)} undated | newest {newest}")
    if behind:
        print(f"\n{len(behind)} file(s) more than {args.max_lag} days behind:")
        for r in behind[:12]:
            print(f"  {r['file']:<38} {r['session']}  ({r['lag_days']}d)")
    else:
        print(f"\nevery dated file is within {args.max_lag} days of {newest}")

    if args.strict and behind:
        print(f"\nSTRICT: {len(behind)} file(s) behind - failing")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
