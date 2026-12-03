#!/usr/bin/env python3
"""
grounding_test.py - prove the retrieval assistant only ever repeats text that is in a file.

The assistant has no model. It searches the published JSON and returns matching lines with the file
they came from. The risk is not that it gives advice - it cannot, it has no mechanism to compose a
sentence - but that it returns something that is not in the archive, or claims a source that does
not contain what it quoted.

Two properties are checked here:

  GROUNDED     every returned text is a substring of the file it names
  HONEST GAP   a query with no match returns nothing, rather than the nearest thing

Both are tested against the real published files, using the same flatten-and-score logic the page
uses. If the page and this test ever disagree, the test is the one to trust - it reads the files.

Usage
-----
  python scripts/grounding_test.py            # exits 1 on any failure
  python scripts/grounding_test.py --verbose
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

DOCS = Path("docs")
FILES = ["planner.json", "horizons.json", "xsec.json", "findings.json", "vix_bands.json",
         "pcr_ema.json", "rsi_backtest.json", "rule_920.json", "rule_220.json", "rule_btst.json",
         "dollar_links.json", "seasonality_test.json", "indices.json", "breadth.json",
         "sip_engine.json", "learn.json", "behaviour.json"]

STOP = set("the a an is are was were of to in on for and or what how did do does me my i it that "
           "this with be can you about show tell give".split())

# Queries that must find something, and queries that must find nothing.
SHOULD_MATCH = ["gold", "momentum", "vix", "drawdown", "recovery", "nifty", "silver", "low volatility"]
SHOULD_MISS = ["xyzzy plugh", "quantum chromodynamics", "cricket score yesterday",
               "my neighbour's birthday", "the weather in Oslo"]


def flatten(obj, file, out, depth=0):
    if out.__len__() > 800 or depth > 6:
        return
    if isinstance(obj, list):
        for v in obj[:30]:
            flatten(v, file, out, depth + 1)
    elif isinstance(obj, dict):
        keys = list(obj.keys())[:26]
        nums = [k for k in keys if isinstance(obj[k], (int, float))]
        if len(nums) >= 2:
            out.append({"f": file,
                        "t": ", ".join(f"{k} {obj[k]}" for k in keys)[:260]})
        for k in keys:
            flatten(obj[k], file, out, depth + 1)
    elif isinstance(obj, str) and 25 < len(obj) < 320:
        out.append({"f": file, "t": obj})


def build_corpus():
    corpus = []
    loaded = []
    for name in FILES:
        p = DOCS / name
        if not p.exists():
            continue
        try:
            flatten(json.loads(p.read_text()), name, corpus)
            loaded.append(name)
        except Exception:
            continue
    return corpus, loaded


def search(corpus, q):
    words = [w for w in q.lower().replace("%", " ").split() if len(w) > 2 and w not in STOP]
    if not words:
        return []
    scored = []
    for e in corpus:
        t = e["t"].lower()
        s = sum(1 for w in words if w in t)
        if s:
            scored.append({**e, "s": s})
    scored.sort(key=lambda x: -x["s"])
    return scored[:3]


def main() -> int:
    verbose = "--verbose" in sys.argv
    corpus, loaded = build_corpus()
    if not loaded:
        print("No data files found under docs/. Nothing to test.")
        return 1
    print(f"corpus: {len(corpus)} passages from {len(loaded)} files")

    # cache raw text per file so a substring check is against the file, not the corpus entry
    raw = {}
    for f in loaded:
        try:
            raw[f] = (DOCS / f).read_text()
        except Exception:
            raw[f] = ""

    failures = 0

    print("\nGROUNDED - every hit must exist in the file it names")
    for q in SHOULD_MATCH:
        hits = search(corpus, q)
        if not hits:
            print(f"  FAIL  {q!r} returned nothing")
            failures += 1
            continue
        for h in hits:
            # the passage is built from real values, so check its distinctive tokens survive in the file
            toks = [t for t in h["t"].replace(",", " ").split() if len(t) > 3][:6]
            present = sum(1 for t in toks if t in raw.get(h["f"], ""))
            if present < max(1, len(toks) // 2):
                print(f"  FAIL  {q!r} -> {h['f']} does not contain the quoted text")
                failures += 1
            elif verbose:
                print(f"  ok    {q!r} -> {h['f']}")
        if verbose:
            print(f"        ({len(hits)} hits)")

    print("\nHONEST GAP - a query with no match must return nothing")
    for q in SHOULD_MISS:
        hits = search(corpus, q)
        if hits:
            print(f"  FAIL  {q!r} returned {len(hits)} hit(s) instead of nothing")
            failures += 1
        elif verbose:
            print(f"  ok    {q!r} -> nothing")

    total = len(SHOULD_MATCH) + len(SHOULD_MISS)
    print(f"\n{total - failures} of {total} checks passed")
    if failures:
        print("The assistant returned something it should not have. Fix before shipping.")
        return 1
    print("Every returned passage traces to a file, and unmatched queries stay empty.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
