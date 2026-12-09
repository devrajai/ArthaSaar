#!/usr/bin/env python3
"""
find_gaps.py - the assistant audits itself and names what it cannot answer well.

WHY THIS EXISTS
Every knowledge pack so far was written blind: five thousand rows at a time, with no evidence about
what the assistant actually failed on. The screenshots of 9 December show the cost - asked "one lot
money for mainboard", it replied "Which category?" and then a generic definition of a lot instead of
the figure asked for. That is a routing gap, and nothing was watching for it.

WHAT IT DOES, all offline, no model and no network
  1. NEAR-DUPLICATES. Two questions in the bank that would match each other are two answers
     competing for one query, and the loser is unreachable. Names the pairs.
  2. UNREACHABLE. A question that never wins its own query is dead weight - it cannot be answered
     because something else scores higher.
  3. THIN. Questions whose keywords are too generic (one or two common words) will match almost
     anything and pull the wrong answer up.
  4. UNCOVERED TOPICS. Words that appear often in real market questions but nowhere in the bank.

Output: docs/coverage_report.json plus a readable summary. The next pack should be written against
this list, not against a guess.

Usage
-----
  python scripts/find_gaps.py --index docs/qa_index.json --out docs/coverage_report.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

STOP = set("""the a an is are was were of to in on for and or what how why when where which who
did do does me my i it that this these those with be been being can could should would may might
will shall about into from than then there their they them its it's at by as if so such not no
kya hai hota hoti kare karta kaise kitna kaun mujhe mera""".split())

# Words a reader of an Indian market site will type, checked against what the bank actually holds.
# This is a coverage probe, not a dictionary - it is the vocabulary of the questions people ask.
PROBE = """ipo allotment lot size price band gmp kostak subject to sauda anchor investor qib hni
retail nii employee shareholder quota asba upi mandate tpin dp id client id bo id demat remat
nsdl cdsl dp charges stamp duty stt exchange transaction sebi amfi nav expense ratio exit load
aum sip step up swp stp elss index fund etf gold silver nifty banknifty sensex vix pcr max pain
open interest rollover basis premium discount hedge arbitrage momentum breakout support resistance
ema sma rsi macd bollinger atr vwap candle doji hammer engulfing gap up down circuit breaker
upper lower band price freeze asm gsm surveillance promoter pledge insider bulk block deal
dividend bonus split rights buyback record ex date t2t trade to trade be series
revenue ebitda pat margin roe roce debt equity cash flow receivable inventory payable
pe pb ev ebitda book value intrinsic dcf graham buffett lynch
repo reverse crr slr mpc rbi inflation cpi wpi iip gdp fiscal deficit budget subsidy
fii dii flows rupee dollar crude gold silver copper zinc aluminium
ipo listing gain anchor lock in offer for sale fresh issue eps restated
mutual fund nav sip folio kyc nomination
""".split()


def words(text: str) -> set[str]:
    out = set()
    for w in re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower()).split():
        if len(w) > 2 and w not in STOP:
            out.add(w)
    return out


def stem(w: str) -> str:
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def score(q: set[str], k: set[str]) -> float:
    if not q or not k:
        return 0.0
    hit = len(q & k)
    if hit < min(2, len(q)):
        return 0.0
    return hit / min(len(k), len(q))


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit the knowledge bank for gaps.")
    ap.add_argument("--index", default="docs/qa_index.json")
    ap.add_argument("--out", default="docs/coverage_report.json")
    ap.add_argument("--near", type=float, default=0.85, help="Score above which two questions collide")
    args = ap.parse_args()

    p = Path(args.index)
    if not p.exists():
        print(f"{p} not found - nothing to audit")
        return 0
    idx = json.loads(p.read_text())
    if not isinstance(idx, list) or not idx:
        print("index empty")
        return 0

    qs = [(str(q), str(sec)) for q, sec in idx]
    wordset = [words(q) for q, _ in qs]
    print(f"auditing {len(qs):,} questions")

    # 1. near-duplicates. Same words, different answer - one of them is unreachable.
    by_sig = defaultdict(list)
    for i, ws in enumerate(wordset):
        if len(ws) >= 2:
            by_sig[frozenset(stem(w) for w in ws)].append(i)
    exact = [(qs[g[0]][0], qs[g[1]][0]) for g in by_sig.values() if len(g) > 1 for _ in [0]][:0]
    exact = []
    for g in by_sig.values():
        if len(g) > 1:
            for j in range(1, len(g)):
                exact.append((qs[g[0]][0], qs[g[j]][0]))

    # 2. unreachable - does this question ever win its own query?
    #
    # Comparing every question against every other is fifteen thousand squared - two hundred million
    # comparisons, which never finishes. An inverted index means a question is only compared with
    # the ones that share at least one word, which is the only place a collision can happen.
    postings = defaultdict(set)
    stems = [{stem(w) for w in ws} for ws in wordset]
    for i, ws in enumerate(stems):
        for w in ws:
            postings[w].add(i)
    unreachable = []
    for i, (q, _) in enumerate(qs):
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
        if best >= 0 and best_s > 0.85:
            unreachable.append({"question": q, "shadowed_by": qs[best][0],
                                "score": round(best_s, 3)})

    # 3. thin - one meaningful word will match almost anything
    thin = [qs[i][0] for i, ws in enumerate(wordset) if len(ws) <= 1]

    # 4. uncovered - probe vocabulary the bank has never seen
    covered = {stem(w) for ws in wordset for w in ws}
    missing = sorted({w for w in PROBE if stem(w) not in covered})

    report = {
        "audited": len(qs),
        "sections": len({s for _, s in qs}),
        "exact_duplicate_questions": len(exact),
        "exact_duplicates_sample": exact[:10],
        "shadowed": len(unreachable),
        "shadowed_sample": unreachable[:15],
        "thin_questions": len(thin),
        "thin_sample": thin[:15],
        "uncovered_terms": len(missing),
        "uncovered_sample": missing[:40],
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2))

    print(f"\n  exact duplicate questions   {len(exact):>6,}")
    print(f"  shadowed (never wins)       {len(unreachable):>6,}")
    print(f"  thin (one-word keys)        {len(thin):>6,}")
    print(f"  uncovered probe terms       {len(missing):>6,}")
    if missing:
        print(f"\n  write the next pack against these: {', '.join(missing[:18])}")
    if exact:
        print(f"\n  duplicate example: {exact[0][0][:52]!r}")
        print(f"                  vs {exact[0][1][:52]!r}")
    print(f"\nwrote {args.out}")
    # This is an audit, not a gate. It names work; it does not block a deploy.
    return 0


if __name__ == "__main__":
    sys.exit(main())
