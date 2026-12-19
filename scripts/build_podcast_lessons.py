#!/usr/bin/env python3
"""
build_podcast_lessons.py - podcast interviews se lessons, aur astrology ko claim ki tarah.

YEH ARCHIVE MILA-JULA HAI. 67 episodes, 2024-07 se 2026-12, aur unme do bilkul alag cheezein hain:

  trading interviews   - traders aur investors apna method samjhate hain
  vastu, astrology     - wealth ke liye upay, rashi, numerology

EK HI MOULD MEIN DAALNA DONO KO KHARAAB KAREGA. Trading interviews se lesson ban sakta hai, kyunki
unka method testable hai. Vastu se lesson nahi ban sakta, kyunki uska koi test nahi hai - aur usse
lesson banana site ke apne rule ko todta hai, jo learn card par likha hai:

  "Numerology, astrology and similar claims are taught as claims to test, not as evidence."

TOH YEH SCRIPT DO CHEEZEIN KARTI HAI
  1. trading episodes se lesson, har ek ke saath what_would_prove_it_wrong
  2. astrology episodes ko "claims_to_test" mein daalti hai - lesson nahi, claim - aur saaf likhti hai
     ki iska koi test maujood nahi hai

DOOSRA HISSA ZYADA ZAROORI HAI. Ek site jo vastu ko lesson bana deti hai, woh apne baaki saare numbers
par bharosa kho deti hai. Unhe claim ke roop mein rakhna honest hai; unhe chhupana bhi nahi, kyunki
log unhe poochhte hain.

Usage
-----
  python build_podcast_lessons.py --transcripts data/transcripts_podcasts --out docs/learn_podcasts.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Titles or openings that mark content with no test behind it.
UNTESTABLE = [r"vastu", r"astrolog", r"numerolog", r"jyotish", r"rashi", r"grah\s*shanti",
              r"upay", r"उपाय", r"वास्तु", r"राशि", r"ज्योतिष", r"अंक\s*ज्योतिष"]

# Trading topics, each with the measurement that would show it does not work.
TOPICS = [
    ("discipline", ["discipline", "emotion", "psychology", "patience", "anubhav", "अनुशासन"],
     "Discipline across a long career",
     "Every interview that lasts an hour eventually says the same thing: the method was not the hard "
     "part, repeating it was.",
     "Take the same entry rule and apply it to a trader's own log with the missed trades included. If "
     "the trades taken and the trades skipped perform the same, discipline was not the variable."),
    ("risk", ["risk", "position size", "sizing", "capital", "drawdown", "रिस्क"],
     "Surviving the drawdown",
     "A method that returns twenty per cent a year and loses forty in a bad one is a different object "
     "from one that returns twelve and loses eight.",
     "Simulate the same rule at several sizes and compare the worst drawdown, not the return. If a size "
     "cannot survive its own worst run, the rule was never the problem."),
    ("process", ["process", "system", "rule", "backtest", "सिस्टम", "प्रोसेस"],
     "A written process versus a remembered one",
     "A rule you can state in one sentence can be tested. A rule you can only describe after the trade "
     "cannot, and that is the difference between the two kinds of interview.",
     "Ask for the rule in one sentence, then apply it mechanically to ten years. If the result depends "
     "on which trades you would have taken, the rule was never the one being followed."),
    ("learning", ["learn", "mistake", "loss", "galti", "सीख", "गलती"],
     "What a loss teaches that a win does not",
     "Losses carry information about the process; wins mostly carry information about the market.",
     "Sort trades by outcome and check whether the losing ones share a reason the winning ones do not. "
     "If they do not, the loss was variance and there is nothing to learn from it."),
    ("crypto", ["crypto", "bitcoin", "बिटकॉइन"],
     "Crypto and equity are not the same trade",
     "The same rule applied to an asset with four times the volatility produces four times the "
     "drawdown, and that is a sizing question before it is a strategy question.",
     "Run the rule on both and compare drawdown rather than return. If the crypto drawdown exceeds what "
     "the position size can survive, the rule is not transferable at that size."),
    ("ipo", ["ipo", "listing", "allotment", "आईपीओ"],
     "The IPO game and who it is for",
     "The listing-day pop is a transfer between the people who got an allotment and the people who "
     "bought at the open, and only one side of that is a strategy.",
     "Compare the return from buying at the open against the return from holding from the issue price. "
     "If the two differ by the size of the pop, the pop was the whole return."),
]


def untestable(title):
    t = title.lower()
    return any(re.search(p, t) for p in UNTESTABLE)


def pick(title, text):
    low = (title + " " + text[:4000]).lower()
    for key, words, lesson, why, wrong in TOPICS:
        if any(w in low for w in words):
            return key, lesson, why, wrong
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Podcast interviews into lessons, astrology into claims.")
    ap.add_argument("--transcripts", default="data/transcripts_podcasts")
    ap.add_argument("--out", default="docs/learn_podcasts.json")
    args = ap.parse_args()

    files = sorted(Path(args.transcripts).glob("*.txt"))
    if not files:
        print(f"no transcripts in {args.transcripts}")
        return 1

    def dkey(path):
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})", path.stem)
        return (m.group(2) if m else "9999", int(m.group(1)) if m else 999)

    files = sorted(files, key=dkey)

    lessons, claims = {}, {}
    skipped = 0
    for f in files:
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", f.stem)
        if not m:
            skipped += 1
            continue
        date, title = m.group(2), m.group(3).replace("_", " ").strip()
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            skipped += 1
            continue

        if untestable(title):
            key = re.sub(r"[^a-z]+", "_", title.lower())[:40].strip("_")
            if key not in claims:
                claims[key] = {
                    "title": title[:120],
                    "date": date,
                    "status": "no test exists",
                    "why": ("This episode offers a practice with no stated mechanism that could be "
                            "measured against an alternative. It is recorded because people ask about "
                            "it, and marked untestable because inventing a test would be worse than "
                            "saying there is none."),
                }
            continue

        got = pick(title, text)
        if not got:
            skipped += 1
            continue
        key, lesson, why, wrong = got
        if key in lessons:
            continue
        lessons[key] = {
            "id": f"P{len(lessons) + 1}",
            "title": lesson,
            "concept": title[:150],
            "why_it_matters": why,
            "worked_example": f"From the interview of {date}: {title[:110]}.",
            "what_would_prove_it_wrong": wrong,
            "source": {"date": date, "video": m.group(1), "channel": "Podcasts"},
        }

    out = {
        "module": "Podcast interviews",
        "note": ("Education only. Trading interviews become lessons, each paired with the measurement "
                 "that would show it does not work. Content about vastu, astrology or numerology is "
                 "recorded as a claim with no test, not as a lesson - the site's own rule is that "
                 "such claims are taught as claims to test, not as evidence."),
        "sections": [
            {"id": "P", "title": "From podcast interviews", "lessons": list(lessons.values())},
        ],
        "claims_to_test": list(claims.values()),
        "counts": {"transcripts": len(files), "lessons": len(lessons),
                   "untestable_claims": len(claims), "skipped": skipped},
        "what": ("Long-form interviews turned into lessons, and the episodes with no measurable claim "
                 "recorded separately rather than taught."),
    }

    try:
        from _jsonio import write as _write
        _write(args.out, out, compact=False)
    except Exception:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{len(files)} transcripts | {len(lessons)} lessons | "
          f"{len(claims)} untestable claims | {skipped} skipped")
    for l in lessons.values():
        print(f"  {l['id']}  {l['title']:<44} {l['source']['date']}")
    if claims:
        print(f"\n  recorded as claims, not lessons ({len(claims)}):")
        for c in list(claims.values())[:4]:
            print(f"    {c['date']}  {c['title'][:64]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
