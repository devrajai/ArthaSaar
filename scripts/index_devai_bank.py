#!/usr/bin/env python3
"""
index_devai_bank.py - bank shards ko qa_index mein jodo.

PROBLEM. Dev AI ka jawab do jagah se aata hai: qa_index.json batata hai kaunsa sawaal kis shard mein hai,
aur phir woh shard load hota hai. Maine docs/devai_bank/bipo.json banaya - 315 IPO question-answer
pairs - par usse qa_index mein kabhi joda hi nahi. Toh woh 315 pairs file mein hain, gzip hue, deploy
hue, aur kisi ne unhe kabhi retrieve nahi kiya.

Yeh aathva mauka hai is hafte jab kuch banaya gaya, commit hua, aur kisi ne use padha nahi.

YEH SCRIPT. Har bank shard padhti hai jo index mein nahi hai, aur uske pairs ko qa_index mein jodti hai.
Idempotent - jo pehle se indexed hai woh dobara nahi jaata.

Usage
-----
  python index_devai_bank.py --bank docs/devai_bank --index docs/qa_index.json
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path


def read_shard(p):
    if p.name.endswith(".gz"):
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Add any bank shard that the index does not know about.")
    ap.add_argument("--bank", default="docs/devai_bank")
    ap.add_argument("--index", default="docs/qa_index.json.gz")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    bank = Path(args.bank)
    idx = Path(args.index)
    if not bank.exists():
        print(f"{bank} nahi mila")
        return 1
    if not idx.exists():
        print(f"{idx} nahi mila")
        return 1

    data = json.loads(gzip.decompress(idx.read_bytes()).decode("utf-8")) if idx.suffix == ".gz" else json.loads(idx.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else (data.get("rows") or data.get("index") or [])

    # what the index already knows
    known = set()
    for r in rows:
        if isinstance(r, (list, tuple)) and len(r) >= 2:
            known.add(r[1])
        elif isinstance(r, dict) and r.get("section"):
            known.add(r["section"])

    shards = {}
    for f in sorted(bank.iterdir()):
        if f.name.endswith(".json.gz"):
            shards[f.name[:-3].removesuffix(".json")] = f
        elif f.name.endswith(".json"):
            shards[f.stem] = f

    missing = {k: v for k, v in shards.items() if k not in known}
    print(f"bank shards: {len(shards)} | indexed: {len(known)} | not indexed: {len(missing)}")

    added = 0
    for sec, path in sorted(missing.items()):
        try:
            d = read_shard(path)
        except Exception as e:
            print(f"  {sec}: unreadable ({type(e).__name__})")
            continue
        pairs = d.get("pairs") or []
        n = 0
        for p in pairs:
            q = p.get("q") if isinstance(p, dict) else None
            if not q:
                continue
            rows.append([q, sec])
            n += 1
        added += n
        print(f"  {sec}: +{n} pairs ({path.name})")

    if not added:
        print("nothing to add")
        return 0

    if args.dry_run:
        print(f"dry run - would add {added}")
        return 0

    if isinstance(data, list):
        out = rows
    else:
        data[("rows" if "rows" in data else "index")] = rows
        out = data
    raw_out = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if idx.suffix == ".gz":
        with gzip.GzipFile(filename="", mode="wb", fileobj=open(idx, "wb"), mtime=0, compresslevel=9) as _fh:
            _fh.write(raw_out)
    else:
        idx.write_bytes(raw_out)
    print(f"\nindex: {len(rows):,} entries (+{added})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
