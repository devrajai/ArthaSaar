#!/usr/bin/env python3
"""
check_step_order.py - koi step apne hi consumer se pehle chalta hai kya.

TEEN BAAR YEH BUG AAYA, TEEN ALAG SHAKL MEIN.

  1. Sync step freshness gate ke NEECHE tha, toh gate ne woh data dekha jo abhi sync hua hi nahi
  2. Bhavcopy fetch data/candles/today.parquet mein likhta tha, aur recap daily.parquet padhta tha
  3. Bhavcopy fetch step 9t par tha, aur gate step 5d par - gate ne 800 lines pehle data judge kiya

Teeno ek hi cheez hain: ek step ka output doosre step ka input hai, par woh doosra pehle chalta hai.
YAML padh kar yeh dikh nahi sakta, kyunki YAML mein "input" ka koi concept nahi hota.

YEH SCRIPT KYA KARTI HAI. Ek declared dependency list ke against step numbers compare karti hai.
  producer  woh step jo ek file likhta hai
  consumer  woh step jo wahi file padhta hai
Agar consumer producer se pehle hai, woh failure hai.

Usage
-----
  python check_step_order.py --pipeline .github/workflows/pipeline.yml
  python check_step_order.py --strict      # exit 1 on any violation
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# producer script fragment -> consumer script fragment, and why the order matters
DEPS = [
    ("nse_bhavcopy.py", "check_freshness.py",
     "the freshness gate reads the archive the bhavcopy fetch updates"),
    ("merge_bhavcopy_archive.py", "check_freshness.py",
     "the merge is what makes the archive current before the gate reads it"),
    ("merge_bhavcopy_archive.py", "build_recap.py",
     "recap reads data/candles/daily.parquet, which the merge writes"),
    ("merge_bhavcopy_archive.py", "build_home_facts.py",
     "home_facts takes its session from recap, which takes it from the archive"),
    ("sync_stock_history.py", "check_freshness.py",
     "the gate also watches data/stock_history, which the sync fills"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description="Is any step running before the step that feeds it?")
    ap.add_argument("--pipeline", default=".github/workflows/pipeline.yml")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    p = Path(args.pipeline)
    if not p.exists():
        print(f"{p} nahi mila")
        return 1
    text = p.read_text(encoding="utf-8")

    # step name -> character position, so order is the order the runner sees
    steps = []
    for m in re.finditer(r'^\s+- name:\s*"([^"]+)"', text, re.M):
        steps.append((m.group(1), m.start()))

    def first_pos(fragment):
        """Where a script first appears in the file, or None."""
        i = text.find(fragment)
        return i if i >= 0 else None

    def step_at(pos):
        """Which step owns a character position."""
        owner = None
        for name, start in steps:
            if start <= pos:
                owner = name
            else:
                break
        return owner

    problems, ok = [], []
    for prod, cons, why in DEPS:
        pp, cp = first_pos(prod), first_pos(cons)
        if pp is None or cp is None:
            continue
        if pp < cp:
            ok.append((prod, cons, why))
        else:
            problems.append({
                "producer": prod, "consumer": cons,
                "producer_step": step_at(pp), "consumer_step": step_at(cp),
                "why": why,
            })

    print(f"{len(steps)} steps | {len(ok)} dependency order(s) correct | {len(problems)} wrong")
    if problems:
        print("\nA step runs before the step that feeds it:")
        for x in problems:
            print(f"  {x['consumer']} ({x['consumer_step']})")
            print(f"    runs before {x['producer']} ({x['producer_step']})")
            print(f"    because {x['why']}")
    else:
        print("\nevery declared dependency runs in the right order")

    if args.strict and problems:
        print(f"\nSTRICT: {len(problems)} ordering problem(s) - failing")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
