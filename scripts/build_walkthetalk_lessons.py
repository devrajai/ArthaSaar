#!/usr/bin/env python3
"""
build_walkthetalk_lessons.py - Walk The Talk se lessons, claims aur stories alag alag.

YEH ARCHIVE MONEYTALKS JAISA HAI, PAR EK TEESRI KISM LAYA HAI:

  method       - koi technique samjhata hai
  story        - ek aadmi ka nateeja ("From Rs 1,500 a Month to Crorepati")
  performance  - koi daava karta hai ki woh market ko beat karta hai ("How this fund manager beats
                 the markets with his Special strategy")

TEESRI KISM SABSE ZYADA ZAROORI HAI. Ek wealth story ko test nahi kar sakte, par "main market ko beat
karta hoon" ek aisa daava hai jise test kiya ja SAKTA hai - aur is site par test kiya jaata hai. Usse
lesson ke roop mein rakhna woh daava bina test ke sach maan lena hai.

Toh script unhe alag rakhti hai, aur har ek ke saath woh benchmark likhti hai jo check karna hoga.
Woh benchmark yahan maujood hai (Nifty, 10 saal), toh daava check ho sakta hai - par woh fund ke apne
NAV se hoga, jo is archive mein nahi hai. Script woh bhi likhti hai.

Usage
-----
  python build_walkthetalk_lessons.py --transcripts data/transcripts_walkthetalk --out docs/learn_walkthetalk.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PERF = [r"beat", r"outperform", r"alpha", r"special\s*strateg", r"super\s*return", r"multibagger"]
STORY = [r"\bcrore", r"\bcrorepati", r"from\s+\d", r"zero\s*to", r"\bbuilt\b", r"\bjourney\b",
         r"\bstory\b", r"\btop\b"]

METHOD = [
    ("sip", [r"\bsip\b", r"systematic", r"monthly\s*invest"],
     "The SIP arithmetic",
     "A monthly amount invested for a long time is dominated by the number of months, not by the "
     "return in any one of them, which is why starting early beats picking well.",
     "Take the same total invested as a lump sum at the start and as a SIP over the period. If the "
     "lump sum wins by more than the timing risk it carries, the SIP was a comfort rather than an edge."),
    ("crash", [r"crash", r"correction", r"should you buy", r"panic"],
     "What to do in a fall",
     "The question in a crash is not whether to buy, it is whether the position was sized so the fall "
     "was survivable. If it was, the answer is the same as before the fall.",
     "Compare holding through a fall against selling and re-entering, across every fall in the archive. "
     "If re-entry does not beat holding on average, the decision was emotional, not analytical."),
    ("fund_manager", [r"fund\s*manager", r"\baum\b", r"\bamc\b", r"portfolio\s*manager"],
     "How a fund manager is measured",
     "A fund is judged against its benchmark and its category, not against zero, and a manager who "
     "returned twelve per cent while the index returned fifteen did not beat anything.",
     "Compare the fund against its stated benchmark over the same window, net of the expense ratio. "
     "If the gap is inside the tracking error, the manager did not add or subtract anything."),
    ("long_term", [r"long[\s-]*term", r"30\s*year", r"decade", r"compounding"],
     "Compounding and the cost of interrupting it",
     "The reason long holding periods work is that the bad years are inside the average, not skipped "
     "by them.",
     "Compute the same holding period with the ten worst days removed and with them included. If "
     "removing them changes the answer entirely, the strategy depends on timing that nobody has."),
]


def kind(title):
    t = title.lower()
    if any(re.search(p, t) for p in PERF):
        return "performance"
    if any(re.search(p, t) for p in STORY):
        return "story"
    return "method"


def pick(title, text):
    low = (title + " " + text[:4000]).lower()
    for key, words, lesson, why, wrong in METHOD:
        if any(re.search(w, low) for w in words):
            return key, lesson, why, wrong
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Walk The Talk into lessons, claims and stories.")
    ap.add_argument("--transcripts", default="data/transcripts_walkthetalk")
    ap.add_argument("--out", default="docs/learn_walkthetalk.json")
    args = ap.parse_args()

    files = sorted(Path(args.transcripts).glob("*.txt"))
    if not files:
        print(f"no transcripts in {args.transcripts}")
        return 1

    def dkey(p):
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})", p.stem)
        return (m.group(2) if m else "9999", int(m.group(1)) if m else 999)

    files = sorted(files, key=dkey)

    lessons, stories, perf = {}, {}, {}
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

        k = kind(title)

        if k == "performance":
            key = re.sub(r"[^a-z]+", "_", title.lower())[:44].strip("_")
            if key not in perf:
                perf[key] = {
                    "title": title[:140],
                    "date": date,
                    "claim": "states or implies that a manager or method beats the market",
                    "how_to_check": ("Compare the fund against its own stated benchmark over the same "
                                     "window, net of the expense ratio. A manager who returned twelve "
                                     "per cent while the index returned fifteen did not beat it."),
                    "why_it_is_here": ("This is a testable claim, and it is not tested in this archive. "
                                       "The benchmark data exists; the fund's own NAV history for "
                                       "these specific managers does not. Recording the claim without "
                                       "the check is honest; repeating it as a lesson is not."),
                }
            continue

        if k == "story":
            key = re.sub(r"[^a-z]+", "_", title.lower())[:44].strip("_")
            if key not in stories:
                stories[key] = {
                    "title": title[:140],
                    "date": date,
                    "kind": "one person's outcome",
                    "caveat": ("This is one account of a result. The people who followed a similar path "
                               "and did not reach it are not on the channel, and they are the larger "
                               "group. What transfers is the method described, not the number."),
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
            "id": f"W{len(lessons) + 1}",
            "title": lesson,
            "concept": title[:150],
            "why_it_matters": why,
            "worked_example": f"From the episode of {date}: {title[:110]}.",
            "what_would_prove_it_wrong": wrong,
            "source": {"date": date, "video": m.group(1), "channel": "Walk The Talk"},
        }

    out = {
        "module": "Walk The Talk with Sourabh Sisodiya",
        "note": ("Education only. Techniques become lessons with a falsification test; wealth accounts "
                 "are kept with a survivorship note; performance claims are recorded with the benchmark "
                 "check they would need and are not presented as lessons."),
        "sections": [{"id": "W", "title": "From Walk The Talk", "lessons": list(lessons.values())}],
        "outcome_stories": list(stories.values()),
        "performance_claims": list(perf.values()),
        "counts": {"transcripts": len(files), "lessons": len(lessons),
                   "outcome_stories": len(stories), "performance_claims": len(perf),
                   "skipped": skipped},
        "what": ("Twenty-two interviews from a finance channel. Three kinds of content, three different "
                 "handling: a technique can be tested, an outcome cannot, and a claim of beating the "
                 "market can be tested but is not in this archive."),
    }

    try:
        from _jsonio import write as _write
        _write(args.out, out, compact=False)
    except Exception:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    c = out["counts"]
    print(f"{c['transcripts']} transcripts | {c['lessons']} lessons | "
          f"{c['outcome_stories']} stories | {c['performance_claims']} performance claims | "
          f"{c['skipped']} skipped")
    for l in lessons.values():
        print(f"  {l['id']}  {l['title']:<38} {l['source']['date']}")
    if perf:
        print("\n  performance claims, recorded not taught:")
        for x in perf.values():
            print(f"    {x['date']}  {x['title'][:66]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
