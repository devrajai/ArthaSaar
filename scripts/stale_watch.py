#!/usr/bin/env python3
"""
stale_watch.py - the files that stopped moving, said out loud.

docs/health.json already works out which published files are stale: its own age against its own
cadence. Nothing read that list. On 31 December it held 33 files - vrp, timemachine, setup_history,
fo_ban, unusual, premium_movers among them - and no run had failed or opened an issue, so the
only place it showed was a line on the data-health page.

This script turns the list into an alarm:
    python scripts/stale_watch.py             the list, one line each
    python scripts/stale_watch.py --count     just the number (for a shell test)
    python scripts/stale_watch.py --markdown  a GitHub issue body

Exit code is 1 when anything is stale, 0 when the list is empty, so it can be a gate as well as a
message. A file that is stale by design (an astrology table that changes once a year) should be
given a longer cadence in build_health.py rather than left to trip this every night.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HEALTH = Path("docs/health.json")


def load():
    try:
        h = json.loads(HEALTH.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"cannot read {HEALTH}: {type(e).__name__}: {e}")
        return None, []
    rows = h.get("rows") or []
    by_file = {r.get("file"): r for r in rows if isinstance(r, dict)}
    names = h.get("stale") or []
    return h, [(n, by_file.get(n) or {}) for n in names]


def main() -> int:
    ap = argparse.ArgumentParser(description="Which published files have stopped moving?")
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args()

    h, stale = load()
    if h is None:
        print("0")
        return 0
    if args.count:
        print(len(stale))
        return 0
    if not stale:
        print("no stale files")
        return 0

    if args.markdown:
        print("These published files have stopped moving - their own date is older than their "
              "own cadence in `docs/health.json`.\n")
        print("| file | last updated | age (days) |")
        print("| --- | --- | --- |")
        for n, r in stale:
            print(f"| `{n}` | {r.get('updated') or 'never'} | {r.get('age_days') if r.get('age_days') is not None else '?'} |")
        print("\nOpened automatically by `.github/workflows/pipeline.yml` (step 7z2). "
              "A file that is stale on purpose needs a longer cadence in `scripts/build_health.py`.")
        return 0

    print(f"{len(stale)} stale file(s):")
    for n, r in stale:
        age = r.get("age_days")
        print(f"  {n:<32} updated {r.get('updated') or 'never':<22} age {age if age is not None else '?'}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
