#!/usr/bin/env python3
"""
build_devai_search.py - qa_index.json se ek compact search index banao.

KYA PROBLEM HAI. docs/qa_index.json 25 MB ka hai - 147,572 questions, har ek do fields ke saath.
Browser mein woh load karna bhaari hai, aur mobile par toh bahut.

YEH FILE KYA BANATI HAI. Ek inverted index: keyword -> un shards ki list jahan woh keyword aata hai.
147,572 questions ke bajaye ~40,000 keywords, aur har keyword ke saamne sirf shard IDs - position
nahi, kyunki answer shard file se aata hai.

Yeh 25 MB ko ~2-3 MB mein le aata hai, aur gzip ke baad ~600 KB.

ORPHAN SHARDS. Index mein 20 ids (01 se 20) aise hain jinke docs/devai_bank mein files hi nahi hain -
5,000 entries. Yeh builder unhe chhod deti hai aur count report karti hai, taaki search kabhi aisa
result na de jiska answer hi na ho.

Usage
-----
  python build_devai_search.py --qa docs/qa_index.json --bank docs/devai_bank --out docs/devai_search.json
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

STOP = set("""a an the is are was were be been being of to in on at for with by from as that this these
those it its and or but if then than so such what which who whom how why when where do does did
can could should would may might must will shall you your we our they their he she his her i me my
about into over under between through during before after above below up down out off again further
once here there all any both each few more most other some no nor not only own same too very s t
just don now""".split())


def tokens(text):
    return [w for w in re.findall(r"[a-z0-9]+", str(text).lower())
            if len(w) > 2 and w not in STOP]


def main() -> int:
    ap = argparse.ArgumentParser(description="Compact search index for the Dev AI engine.")
    ap.add_argument("--qa", default="docs/qa_index.json")
    ap.add_argument("--bank", default="docs/devai_bank")
    ap.add_argument("--bank-list", default="", help="file with one shard id per line")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    qp = Path(args.qa)
    if not qp.exists():
        raise SystemExit(f"{qp} nahi mila")
    qa = json.loads(qp.read_text())
    print(f"qa_index: {len(qa):,} entries")

    # THE BANK LIST CAN COME FROM A FILE when the folder is not on disk - which is how this runs in
    # a sandbox that has the index but not the shards. Without it, have was empty, n_shards fell
    # back to 1, and the keyword filter below (len(v) < 1 * 0.6) then dropped every single keyword
    # and produced an empty index that looked like a success.
    bank = Path(args.bank)
    # BOTH .json AND .json.gz. The shards were gzipped to get docs/ under the deploy limit, and this
    # glob kept looking for *.json - so `have` came back empty, n_shards fell to 1, and the keyword
    # filter dropped everything. An empty index that reports success is the exact failure the comment
    # below was written about, reproduced by a change made after it.
    have = set()
    if bank.exists():
        for f in bank.iterdir():
            if f.name.endswith(".json.gz"):
                have.add(f.name[:-3])          # strip .gz, keep .json so the stem matches
            elif f.name.endswith(".json"):
                have.add(f.stem)
        have = {Path(x).stem for x in have}
    if not have and args.bank_list:
        bl = Path(args.bank_list)
        if bl.exists():
            have = {l.strip() for l in bl.read_text().splitlines() if l.strip()}
    print(f"bank: {len(have)} shards")

    inv = defaultdict(set)
    kept = dropped = 0
    for item in qa:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        q, sid = item[0], item[1]
        if have and sid not in have:
            dropped += 1
            continue
        kept += 1
        for t in set(tokens(q)):
            inv[t].add(sid)

    # drop keywords that appear in every shard - they do not narrow anything
    n_shards = len(have)
    before = len(inv)
    if n_shards > 3:
        inv = {k: v for k, v in inv.items() if len(v) < n_shards * 0.6}
    else:
        print("  (shard list unknown - skipping the frequency filter rather than emptying the index)")
    print(f"keywords: {before:,} -> {len(inv):,} (dropped the ones in over 60% of shards)")

    payload = {
        "built_from": qp.name,
        "entries": kept,
        "dropped_orphans": dropped,
        "shards": sorted(have),
        "index": {k: sorted(v) for k, v in sorted(inv.items())},
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    print(f"\njson: {len(raw)/1024/1024:.1f} MB")

    if args.out:
        out = Path(args.out)
        out.write_text(raw, encoding="utf-8")
        gz = out.with_suffix(out.suffix + ".gz")
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            f.write(raw)
        print(f"wrote {out} and {gz} ({gz.stat().st_size/1024:.0f} KB gzipped)")
        print(f"\nkept {kept:,} entries | dropped {dropped:,} orphans (shard file missing)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
