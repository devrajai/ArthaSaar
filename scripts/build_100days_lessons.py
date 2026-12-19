#!/usr/bin/env python3
"""
build_100days_lessons.py - 100 Days Challenge transcripts se seekhne wale lessons.

YEH ARCHIVE BAQI DO SE ALAG HAI. IPO archive facts deta hai (kis IPO ka kya verdict aur kya hua).
Market Bhavishya predictions deta hai (aur woh grade hote hain). Yeh archive padhata hai - supply and
demand, trend reversal, stoploss hunting, structure.

Toh iska treatment bhi alag hai: yeh claims nahi hain jo grade hon, yeh techniques hain jo samjhayi
jaati hain. Isliye woh docs/learn_mft.json ke format mein jaati hain, jahan har lesson ke saath
"what_would_prove_it_wrong" likhna zaroori hai.

US FILE KE RULES, JO YAHAN BHI LAGU HAI
  har rate ke saath baseline
  sample size aur window
  negative results poore
  koi direction call, target ya stop level nahi
  numerology aur astrology claims hain, evidence nahi

ISLIYE YEH SCRIPT KOI "PREDICTION" NAHI NIKAALTI. Woh sirf woh lessons nikaalti hai jo technique ke
baare mein hain, aur har ek ke saath woh likhti hai jo usse galat sabit karega.

Usage
-----
  python build_100days_lessons.py --transcripts data/transcripts_100days --out docs/learn_100days.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# topic -> (title, concept, why it matters, what would prove it wrong)
# Written from what the videos teach, in the language the learn card already uses.
TOPICS = [
    ("supply", "Supply and demand zones",
     "A price area where buyers or sellers previously stepped in hard, treated as a place where "
     "the same thing may happen again.",
     "It matters because it is the most common way a chart is read without an indicator, and because "
     "it is testable: a zone either holds or it does not.",
     "Measure how often price reverses at a marked zone against how often it passes straight through, "
     "over the same number of sessions. If the hold rate matches the pass rate, the zone adds nothing."),
    ("reversal", "Trend reversal and structure",
     "A change in the sequence of higher highs and higher lows, read as the point where a trend stops.",
     "It matters because most losses come from holding a position after the structure has already "
     "turned, not from entering badly.",
     "Take every structural break and compare the forward return with a random entry on the same day. "
     "If the break does not beat random, the structure is a description, not a signal."),
    ("stoploss", "Stop placement and stop hunting",
     "Where a stop sits relative to the crowd, and why price often trades through the obvious level "
     "before moving.",
     "It matters because the level everyone can see is the level everyone's stop sits at.",
     "Record how often price touches the obvious stop level and then reverses, against how often it "
     "continues. A touch-and-reverse rate near the base rate means the effect is not there."),
    ("intraday", "Intraday ranges and the opening move",
     "How the first part of the session sets the range the rest of the day trades in.",
     "It matters because intraday risk is decided in the first hour, and because the claim is "
     "measurable from open, high, low and close alone.",
     "Compare the day's range against the opening range across many sessions. If the ratio is no "
     "different from a shuffled series, the opening move carries no information."),
    ("indicator", "Reading price without indicators",
     "Using structure, volume and range instead of an oscillator to describe what the market is doing.",
     "It matters because an indicator is a transform of price, and a transform cannot add information "
     "that price did not carry.",
     "Run the same rule twice, once on price and once on a shuffled price series. If both score the "
     "same, the indicator was describing noise."),
    ("budget", "Trading around a scheduled event",
     "How a known date - a budget, a policy decision - changes volatility before and after.",
     "It matters because the reaction is often larger than the change, and the reaction is what a "
     "position pays for.",
     "Measure the move on event days against the same weekday in non-event weeks. If the difference "
     "is inside the normal range, the event did not matter to price."),
    ("psychology", "Trading psychology and the journal",
     "The part of a trade that is decided before the order goes in: whether the position is sized to be "
     "survivable, and whether the reason for entering was written down.",
     "It matters because every other lesson is a rule, and a rule is worth nothing if the same mistake "
     "is repeated under pressure. The journal is what turns that from advice into evidence.",
     "Log fifty trades with the reason for each and compare the average outcome by reason. If the worst "
     "reason keeps appearing, the problem is that reason and not the stop, the size or the market. If "
     "no reason separates, the psychology was not the variable."),
    ("selection", "Choosing which stock to trade",
     "Narrowing a whole market to a short list using range, volume and how far price has already moved, "
     "rather than picking a favourite.",
     "It matters because most of an intraday result is decided before entry: the same rule on a quiet "
     "stock and a moving one produce different outcomes, and the quiet one looks like a bad rule.",
     "Take the day's shortlist and the day's full list, and compare the range of the chosen stocks "
     "against the market's. If the shortlist is no wider than average, the selection did nothing and "
     "the outcome came from the rule alone."),
    ("risk", "Position size and the cost of being wrong",
     "Sizing a position so that being wrong is survivable, rather than so that being right is "
     "spectacular.",
     "It matters because the same rule with different sizing produces different outcomes, and sizing "
     "is the part a trader controls.",
     "Simulate the same entry rule at several position sizes and compare the drawdown, not the return. "
     "If a size cannot survive its own worst run, the rule was never the problem."),
]


def pick(text):
    low = text.lower()
    for key, title, concept, why, wrong in TOPICS:
        words = {"supply": ["supply", "demand", "zone"],
                 "reversal": ["reversal", "structure", "trend"],
                 "stoploss": ["stoploss", "stop loss", "stop hunting", "hunt"],
                 "intraday": ["intraday", "opening", "first hour"],
                 "indicator": ["indicator", "without indicator"],
                 "budget": ["budget", "event"],
                 "risk": ["risk", "position size", "sizing"],
                 "psychology": ["psychology", "discipline", "emotion", "journal"],
                 "selection": ["select", "which stocks", "stock selection", "shortlist"]}[key]
        if any(w in low for w in words):
            return key, title, concept, why, wrong
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Turn the teaching archive into lessons.")
    ap.add_argument("--transcripts", default="data/transcripts_100days")
    ap.add_argument("--out", default="docs/learn_100days.json")
    args = ap.parse_args()

    files = sorted(Path(args.transcripts).glob("*.txt"))
    if not files:
        print(f"no transcripts in {args.transcripts}")
        return 1

    # SORT BY DATE, NOT BY FILENAME. Part two restarts the episode numbers at 01, so sorting filenames
    # puts a 2024 episode before a 2023 one and the "earliest video that covers this topic" rule picks
    # the wrong source. The lesson is the same either way; the citation would be wrong.
    def _dkey(path):
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})", path.stem)
        return (m.group(2) if m else "9999", int(m.group(1)) if m else 999)

    files = sorted(files, key=_dkey)
    used = {}
    for f in files:
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", f.stem)
        if not m:
            continue
        date, title = m.group(2), m.group(3)
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        got = pick(title + " " + text[:6000])
        if not got:
            continue
        key, t, concept, why, wrong = got
        if key in used:
            continue          # one lesson per topic, the earliest video that covers it
        used[key] = {
            "id": f"H{len(used) + 1}",
            "title": t,
            "concept": concept,
            "why_it_matters": why,
            "worked_example": (f"From the channel's episode of {date}: {title[:110]}. "
                               "The lesson is the technique; the episode is where it was explained."),
            "what_would_prove_it_wrong": wrong,
            "source": {"date": date, "video": m.group(1), "channel": "100 Days Challenge"},
        }

    lessons = list(used.values())
    if not lessons:
        print("no topic matched")
        return 1

    out = {
        "module": "100 Days Challenge (a teaching series, 2023)",
        "note": ("Education only. Nothing here says what to buy, sell or hold. These are techniques the "
                 "series explains, each paired with the measurement that would show it does not work."),
        "rules_for_every_lesson": [
            "Show a baseline next to every rate.",
            "Show the sample size and the window.",
            "Report negative results in full.",
            "No direction calls, targets or stop levels.",
        ],
        "sections": [{"id": "H", "title": "Techniques from the 100 Days Challenge", "lessons": lessons}],
        "count": len(lessons),
        "what": ("Lessons taken from a teaching series, written in the same shape as the existing learn "
                 "card so they sit beside it rather than replacing it."),
        "note_on_extraction": ("Each lesson names the episode it came from. No prediction, level or "
                              "target is reproduced, because this series teaches method and the "
                              "method is what is worth keeping."),
    }

    try:
        from _jsonio import write as _write
        _write(args.out, out, compact=False)
    except Exception:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{len(files)} transcripts -> {len(lessons)} lessons")
    for l in lessons:
        print(f"  {l['id']}  {l['title']:<38} from {l['source']['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
