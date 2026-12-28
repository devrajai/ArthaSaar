#!/usr/bin/env python3
"""
prune_qa_index.py - drop index entries that have no answer in any bank shard.

WHY. qa_index.json.gz carried 157,925 questions, but 15,503 of them have no answer anywhere:
the i01-i20 shards hold 500 pairs against 1,000 indexed questions, the 01-20 sections were
indexed with no shard file at all, and a few other shards are short too. A reader who asked
one of those got "no answer" after the matcher had already spent a shard fetch on it - and the
matcher could pick such a question over a real one, so a good question could be shadowed.

WHAT IT DOES. Reads every bank shard, keeps the set of question texts that have a pair, and
rewrites the index with only those entries. Idempotent: a second run drops nothing.

Usage
-----
  python scripts/prune_qa_index.py --bank docs/devai_bank --index docs/qa_index.json.gz
  python scripts/prune_qa_index.py --dry-run
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path


def read_json(p: Path):
    if p.name.endswith(".gz"):
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Drop index entries with no answer in the bank.")
    ap.add_argument("--bank", default="docs/devai_bank")
    ap.add_argument("--index", default="docs/qa_index.json.gz")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    bank = Path(args.bank)
    idx = Path(args.index)
    if not bank.exists() or not idx.exists():
        print("bank or index not found")
        return 1

    data = read_json(idx)
    rows = data if isinstance(data, list) else (data.get("rows") or data.get("index") or [])

    answered: dict[str, set[str]] = {}
    shard_files = sorted(f for f in bank.iterdir() if f.name.endswith(".json.gz") or f.name.endswith(".json"))
    for f in shard_files:
        sec = f.name[:-8] if f.name.endswith(".json.gz") else f.stem
        try:
            d = read_json(f)
        except Exception:
            continue
        answered[sec] = {p.get("q") for p in (d.get("pairs") or []) if isinstance(p, dict) and p.get("q")}

    kept, dropped = [], 0
    dropped_by_sec: dict[str, int] = {}
    for r in rows:
        q = r[0] if isinstance(r, (list, tuple)) and r else None
        sec = r[1] if isinstance(r, (list, tuple)) and len(r) > 1 else None
        if q is not None and sec in answered and q in answered[sec]:
            kept.append(r)
        else:
            dropped += 1
            dropped_by_sec[str(sec)] = dropped_by_sec.get(str(sec), 0) + 1

    print(f"index: {len(rows):,} entries | answered: {len(kept):,} | dropped: {dropped:,}")
    if dropped_by_sec:
        top = sorted(dropped_by_sec.items(), key=lambda x: -x[1])[:8]
        print("  biggest gaps:", ", ".join(f"{k}:{v}" for k, v in top))

    if args.dry_run or not dropped:
        return 0

    out = kept if isinstance(data, list) else None
    if out is None:
        data[("rows" if "rows" in data else "index")] = kept
        out = data
    raw = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if idx.suffix == ".gz":
        with gzip.GzipFile(filename="", mode="wb", fileobj=open(idx, "wb"), mtime=0, compresslevel=9) as fh:
            fh.write(raw)
    else:
        idx.write_bytes(raw)
    print(f"wrote {idx} ({idx.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
