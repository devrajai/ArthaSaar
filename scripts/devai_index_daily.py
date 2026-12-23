#!/usr/bin/env python3
"""
devai_index_daily.py - aaj ke learned answers ko question index mein daalo.

KYUN ALAG SCRIPT. Index 26 MB ka hai aur usse har raat poora dobara likhna waste hoga, par usme
purane dl01 entries hata kar naye daalna zaroori hai - warna file har raat badhti jayegi aur Dev AI
kal ke answer ko aaj ke answer se pehle dhoondh legi.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DAILY = ["today", "today's", "latest", "current", "now", "how many", "what is the",
         "this site", "arthasaar", "measured", "actual"]


def main() -> int:
    ap = argparse.ArgumentParser(description="Refresh the dl01 entries in the question index.")
    ap.add_argument("--docs", default="docs")
    args = ap.parse_args()

    docs = Path(args.docs)
    idx_path = docs / "qa_index.json"
    shard = docs / "devai_bank" / "dl01.json"
    if not idx_path.exists() or not shard.exists():
        print("index or dl01 shard missing")
        return 1

    idx = json.loads(idx_path.read_text())
    dl = json.loads(shard.read_text())
    before = len(idx)

    # yesterday's entries go first, so today's do not compete with them
    idx = [e for e in idx if not (len(e) > 2 and e[1] == "dl01")]
    removed = before - len(idx)
    idx = [[p["q"], "dl01", DAILY] for p in dl["pairs"]] + idx

    idx_path.write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")))
    print(f"removed {removed} old dl01 entries, added {len(dl['pairs'])}, index now {len(idx):,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
