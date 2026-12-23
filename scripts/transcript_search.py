#!/usr/bin/env python3
"""
transcript_search.py - BM25 search over the transcript index, plus a review queue.

KYA LIYA PROPOSAL SE. BM25. Woh mere keyword index se behtar hai: keyword index sirf batata hai "yeh
shabd is document mein hai", BM25 batata hai "yeh document is sawaal ke liye kitna acha hai" - term
frequency, document length aur corpus-wide rarity ko tol kar. Woh asli upgrade hai.

KYA NAHI LIYA, AUR KYUN.

1. FEEDBACK BOOSTING. Proposal har card ko thumbs_up par +0.6, thumbs_down par -0.8 deta hai. Opinion
   content par woh galat signal hai. Ek transcript ko thumbs up isliye milta hai ki banda sehmat tha,
   isliye nahi ki woh sahi tha - aur prediction content mein yeh dono ulta hote hain. Jo call sabse
   confident lagti hai wahi sabse zyada thumbs up leti hai, aur claim log ne dikhaya ki us confidence
   ka koi edge nahi hai. Yeh loop Dev AI ko theek wahi content upar dikhane ki training deta, jo data
   kehta hai kaam nahi karta.

   Feedback abhi bhi record hota hai - par rank nahi badalta. Woh review ke liye jaata hai.

2. MISSED QUERIES SE AUTO CARDS. Proposal chupchaap naye QA cards bana deta hai jab koi sawaal
   unmatched rahe. Matlab user Dev AI ka knowledge bank likh sakta hai: bees log "Nifty kal crash
   hoga?" poochhein, aur woh ek card ban jaye. Jo cheez human review ke bina seekhti hai, woh seekh
   nahi rahi - woh sirf repeat kar rahi hai.

   Missed queries ab log hoti hain ek review queue mein, cards nahi banti.

Usage
-----
  python transcript_search.py --query "tamilnad mercantile ipo" --top 5
  python transcript_search.py --log-miss "what will nifty do tomorrow"
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

K1, B = 1.5, 0.75
MISS_LOG = "data/missed_queries.jsonl"


def tokenize(text):
    t = str(text).lower()
    return (re.findall(r"[\u0900-\u097F]{2,}", t)
            + re.findall(r"[a-z]{3,}", t)
            + re.findall(r"\b\d{3,6}\b", t))


class BM25:
    def __init__(self, docs):
        self.docs = docs
        self.tf = [Counter(d.get("tokens") or []) for d in docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 0.0
        df = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(docs)
        # IDF can go to zero or negative on a tiny corpus, which makes every score zero and looks
        # like a broken search. Floor it at a small positive number.
        self.idf = {t: max(0.05, math.log(1 + (n - f + 0.5) / (f + 0.5))) for t, f in df.items()}

    def score(self, q_terms, i):
        s = 0.0
        tf, dl = self.tf[i], self.len[i] or 1
        for t in q_terms:
            f = tf.get(t, 0)
            if not f:
                continue
            idf = self.idf.get(t, 0.05)
            s += idf * (f * (K1 + 1)) / (f + K1 * (1 - B + B * dl / self.avg))
        return s

    def search(self, q, top=5):
        terms = tokenize(q)
        if not terms:
            return []
        scored = []
        for i in range(len(self.docs)):
            s = self.score(terms, i)
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        return [(round(s, 3), self.docs[i]) for s, i in scored[:top]]


def load_index(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return d.get("docs") or [], d


def main() -> int:
    ap = argparse.ArgumentParser(description="BM25 search over the transcript index.")
    ap.add_argument("--index", default="docs/transcript_index.json")
    ap.add_argument("--query", default="")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--log-miss", default="")
    args = ap.parse_args()

    if args.log_miss:
        p = Path(MISS_LOG)
        p.parent.mkdir(parents=True, exist_ok=True)
        import datetime as dt
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "query": args.log_miss,
                "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "status": "needs_review",
            }, separators=(",", ":")) + "\n")
        print(f"logged for review: {args.log_miss}")
        print("A missed query is a question to answer, not a card to generate. Nothing is added to the "
              "bank without a person deciding what the correct answer is.")
        return 0

    if not args.query:
        print("give --query or --log-miss")
        return 1

    docs, meta = load_index(args.index)
    if not docs:
        print("index empty")
        return 1
    bm = BM25(docs)
    hits = bm.search(args.query, args.top)

    if not hits:
        print(f"no match for: {args.query}")
        print(f"log it for review with: --log-miss \"{args.query}\"")
        return 0

    print(f"{len(docs)} documents | query: {args.query}\n")
    for s, d in hits:
        print(f"  [{s:>6.2f}] {d['date']}  {d['channel']}")
        print(f"           {d['title'][:88]}")
        # the shard field went when the shards were deleted to get docs/ under the deploy limit
        print(f"           {d['chars']:,} chars | episode {d['episode']}")
        print()
    print("These are opinions recorded on a date. Not predictions, not advice.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
