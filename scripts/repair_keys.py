#!/usr/bin/env python3
"""
repair_keys.py - make shadowed questions win their own query again.

THE PROBLEM IT FIXES
The audit of 20,183 questions found 6,018 that never win their own query, because a near-identical
question scores higher. "How does SIP rupee cost averaging work?" and "What is rupee cost averaging
in a SIP?" both exist with good answers, and only one can ever be found.

WHAT IT DOES
For each shadowed question it works out which words belong to that question and not to the one
shadowing it, and appends them as extra matching keys in the index. A reader typing the
distinguishing word then lifts the right entry above the generic one.

The index entry grows from [question, section] to [question, section, [extra words]]. The page adds
those words to the comparison, so no question text changes and nothing on screen moves.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

STOP = set("""the a an is are was were of to in on for and or what how why when where which who
did do does me my i it that this these those with be been being can could should would may might
will shall about into from than then there their they them its at by as if so such not no
kya hai hota hoti kare karta kaise kitna kaun mujhe mera""".split())


def words(text):
    out = set()
    for w in re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower()).split():
        if len(w) > 2 and w not in STOP:
            out.add(w)
    return out


def stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def score(q, k):
    if not q or not k:
        return 0.0
    hit = len(q & k)
    if hit < min(2, len(q)):
        return 0.0
    return hit / min(len(k), len(q))


def main():
    ap = argparse.ArgumentParser(description="Give shadowed questions distinguishing keys.")
    ap.add_argument("--index", default="docs/qa_index.json")
    ap.add_argument("--out", default="docs/qa_index.json")
    ap.add_argument("--min-gain", type=float, default=0.85)
    ap.add_argument("--max-extra", type=int, default=6)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    p = Path(args.index)
    if not p.exists():
        print(p, "not found")
        return 0
    idx = json.loads(p.read_text())
    if not isinstance(idx, list) or not idx:
        print("index empty")
        return 0

    rows = []
    for item in idx:
        q, sec = item[0], item[1]
        extras = list(item[2]) if len(item) > 2 and isinstance(item[2], list) else []
        rows.append([str(q), str(sec), extras])

    stems = [{stem(w) for w in words(r[0])} | {stem(w) for w in r[2]} for r in rows]

    postings = defaultdict(set)
    for i, ws in enumerate(stems):
        for w in ws:
            postings[w].add(i)

    repaired = 0
    for i, r in enumerate(rows):
        t = stems[i]
        if not t:
            continue
        cand = set()
        for w in t:
            cand |= postings[w]
        cand.discard(i)
        if not cand:
            continue
        best, best_s = -1, 0.0
        for j in cand:
            sc = score(t, stems[j])
            if sc > best_s:
                best_s, best = sc, j
        if best < 0 or best_s <= args.min_gain:
            continue

        only_here = t - stems[best]
        pick = sorted((w for w in only_here if len(w) > 3), key=lambda w: (-len(w), w))[: args.max_extra]
        if not pick:
            continue
        have = {stem(x) for x in r[2]}
        fresh = [w for w in pick if w not in have]
        if not fresh:
            continue
        r[2] = (r[2] + fresh)[: args.max_extra]
        repaired += 1

    print("repaired %s of %s entries" % (format(repaired, ","), format(len(rows), ",")))

    if args.dry_run:
        shown = 0
        for r in rows:
            if r[2] and shown < 3:
                print("  %r\n    + %s" % (r[0][:56], r[2]))
                shown += 1
        return 0

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
    print("wrote %s (%.0f KB)" % (args.out, os.path.getsize(args.out) / 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
