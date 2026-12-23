#!/usr/bin/env python3
"""
devai_index_daily.py - aaj ke learned answers ko question index mein daalo.

KYUN ALAG SCRIPT. Index 26 MB ka hai aur usse har raat poora dobara likhna waste hoga, par usme
purane dl01 entries hata kar naye daalna zaroori hai - warna file har raat badhti jayegi aur Dev AI
kal ke answer ko aaj ke answer se pehle dhoondh legi.

The published index is gzipped (docs/qa_index.json.gz) to keep the repo and deploy small. This
script reads and writes whichever form exists, preferring the .gz file, so the nightly job can
refresh the index without needing a second copy in git.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

DAILY = ["today", "today's", "latest", "current", "now", "how many", "what is the",
         "this site", "arthasaar", "measured", "actual"]


def _load_index(docs: Path):
    gz_path = docs / "qa_index.json.gz"
    plain_path = docs / "qa_index.json"
    if gz_path.exists():
        return json.loads(gzip.decompress(gz_path.read_bytes()).decode("utf-8")), gz_path
    if plain_path.exists():
        return json.loads(plain_path.read_text(encoding="utf-8")), plain_path
    return None, None


def _save_index(idx, target: Path) -> None:
    payload = json.dumps(idx, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if target.suffix == ".gz":
        # mtime=0 keeps the gzip bytes deterministic, so an unchanged index does not create a
        # spurious commit on the nightly run.
        target.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    else:
        target.write_bytes(payload)


def main() -> int:
    ap = argparse.ArgumentParser(description="Refresh the dl01 entries in the question index.")
    ap.add_argument("--docs", default="docs")
    args = ap.parse_args()

    docs = Path(args.docs)
    shard = docs / "devai_bank" / "dl01.json"
    if not shard.exists():
        print("dl01 shard missing")
        return 1

    idx, target = _load_index(docs)
    if idx is None or not isinstance(idx, list):
        print("index missing (looked for qa_index.json.gz and qa_index.json)")
        return 1

    dl = json.loads(shard.read_text(encoding="utf-8"))
    before = len(idx)

    # Yesterday's entries go first in the index, so today's must not compete with them. The old
    # check required a third element (the old extra-keys format), which missed older dl01 rows
    # written as [question, section] and let duplicates accumulate.
    idx = [e for e in idx if not (isinstance(e, list) and len(e) > 1 and e[1] == "dl01")]
    removed = before - len(idx)
    idx = [[p["q"], "dl01", DAILY] for p in dl.get("pairs", [])] + idx

    _save_index(idx, target)
    print(f"removed {removed} old dl01 entries, added {len(dl.get('pairs', []))}, "
          f"wrote {target} with {len(idx):,} entries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
