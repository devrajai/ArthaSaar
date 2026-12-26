#!/usr/bin/env python3
"""
build_moneytalks_lessons.py - Groww Moneytalks se lessons, survivorship caveat ke saath.

YEH ARCHIVE SAAF HAI. 51 transcripts, 2025-05 se 2026-12, koi astrology nahi, koi vastu nahi. Fund
managers, CA, aur planners method samjhate hain. Woh padhne layak hai.

PAR EK KHATRA HAI JO TITLE MEIN HI DIKHTA HAI:
  "How I Built a Rs 35 Crore Portfolio & Retired at 29"
  "How an IT Engineer Became Fund Manager in AMC with Rs 1.5 Lakh Crore of AUM"
  "How Neeraj Arora Built a Rs 30 Crore Corpus"

Yeh kahaniyan sach hain aur woh seekhne layak hain. Par woh SURVIVORSHIP BIAS hain narrative ke roop
mein: hum usse sun rahe hain jo safal hua. Jo hazaaron log wahi kiya aur safal nahi hue, unka koi
podcast nahi hota. Ek kahani ko lesson banana bina yeh kehne ke theek nahi hai.

ISLIYE SCRIPT DO TARAH KE LESSON BANATI HAI
  method     - balance sheet kaise padhein, MF kaise chunein, salary kaise baantein
  story      - kisi ne kya kiya - AUR har story ke saath woh caveat jo usse imandaar banati hai

STORY WALE LESSON KA what_would_prove_it_wrong ALAG HAI: woh method ko galat nahi sabit karta, woh
batata hai ki kahani se kya nahi seekha ja sakta.

Usage
-----
  python build_moneytalks_lessons.py --transcripts data/transcripts_moneytalks --out docs/learn_moneytalks.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# A title that tells one person's outcome rather than a method.
STORY = [r"\bcrore\b", r"\bbuilt\b", r"\bbecame\b", r"\bretired\b", r"\bcorpus\b",
         r"\baum\b", r"\bportfolio &", r"\bhow i\b"]

METHOD = [
    ("balance_sheet", [r"balance\s*sheet", r"financial\s*statement", r"annual\s*report"],
     "Reading a balance sheet",
     "A balance sheet is the one place a company cannot round off the awkward parts, which is why "
     "reading it is slower and more useful than reading about it.",
     "Take twenty companies, split them by a balance-sheet signal, and compare forward returns. If the "
     "split does not separate, the signal described the company and did not predict it."),
    ("mf_selection", [r"mutual\s*fund", r"\bmf\b", r"\bnav\b", r"\bsip\b", r"fund\s*manager"],
     "Choosing a mutual fund",
     "The fund that won last year is not the fund that wins next year, and the expense ratio is the one "
     "input that is certain in advance.",
     "Rank funds by trailing return, then check where that rank sits three years later. If the rank "
     "does not persist, past return was not a selection criterion."),
    ("salary", [r"salary", r"budget", r"\b50-30-20\b", r"10-30-50", r"save"],
     "Allocating a salary",
     "A split is a starting point, not a rule, and the part that matters is which slice grows.",
     "Take the same salary and apply the split for ten years with real returns on each slice. If the "
     "outcome is dominated by the equity slice, the percentages were never the variable."),
    ("tax", [r"\btax\b", r"80c", r"ltcg", r"stcg", r"capital\s*gain"],
     "Tax and the order of operations",
     "Tax is a certain cost and a return is not, so the order in which you save and the account you "
     "use changes the outcome more than a better stock pick does.",
     "Compute the same portfolio with and without the tax treatment. If the difference exceeds the "
     "spread between a good and an average fund, tax was the larger decision."),
    ("risk", [r"risk", r"diversif", r"asset\s*allocation", r"drawdown"],
     "Diversification and what it actually does",
     "Diversification does not raise the return, it narrows the range of outcomes, which is a "
     "different promise and a smaller one.",
     "Compare a concentrated and a diversified portfolio over the same period. If the diversified one "
     "returns the same with a narrower range, that is the whole benefit and it is enough."),
]


def is_story(title):
    t = title.lower()
    return any(re.search(p, t) for p in STORY)


def pick(title, text):
    low = (title + " " + text[:4000]).lower()
    for key, words, lesson, why, wrong in METHOD:
        if any(re.search(w, low) for w in words):
            return key, lesson, why, wrong
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Groww Moneytalks into lessons, with the survivorship caveat.")
    ap.add_argument("--transcripts", default="data/transcripts_moneytalks")
    ap.add_argument("--out", default="docs/learn_moneytalks.json")
    args = ap.parse_args()

    files = sorted(Path(args.transcripts).glob("*.txt"))
    if not files:
        print(f"no transcripts in {args.transcripts}")
        return 1

    def dkey(p):
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})", p.stem)
        return (m.group(2) if m else "9999", int(m.group(1)) if m else 999)

    files = sorted(files, key=dkey)

    lessons, stories = {}, {}
    skipped = 0
    for f in files:
        safe_stem = f.stem.encode("utf-8", "replace").decode("utf-8")
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", safe_stem)
        if not m:
            skipped += 1
            continue
        date, title = m.group(2), m.group(3).replace("_", " ").strip()
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            skipped += 1
            continue

        if is_story(title):
            key = re.sub(r"[^a-z]+", "_", title.lower())[:44].strip("_")
            if key not in stories:
                stories[key] = {
                    "title": title[:140],
                    "date": date,
                    "kind": "one person's outcome",
                    "caveat": ("This is one account of a result. The people who followed a similar path "
                               "and did not reach it are not on the channel, and they are the larger "
                               "group. What transfers is the method described, not the number at the "
                               "end."),
                    "what_would_show_it_does_not_transfer": (
                        "Apply the described method to a hundred starting points and count how many "
                        "reach the same outcome. If most do not, the account describes a survivor and "
                        "the method was not the difference."),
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
            "id": f"G{len(lessons) + 1}",
            "title": lesson,
            "concept": title[:150],
            "why_it_matters": why,
            "worked_example": f"From the episode of {date}: {title[:110]}.",
            "what_would_prove_it_wrong": wrong,
            "source": {"date": date, "video": m.group(1), "channel": "Moneytalks by Groww"},
        }

    out = {
        "module": "Moneytalks by Groww",
        "note": ("Education only. Method episodes become lessons with the measurement that would "
                 "undermine them. Episodes that describe one person's outcome are recorded separately "
                 "with the caveat that the unsuccessful majority is not in the archive."),
        "sections": [{"id": "G", "title": "From Moneytalks", "lessons": list(lessons.values())}],
        "outcome_stories": list(stories.values()),
        "counts": {"transcripts": len(files), "lessons": len(lessons),
                   "outcome_stories": len(stories), "skipped": skipped},
        "what": ("Fifty-one long-form episodes from a finance channel with no astrology in it. The "
                 "split that matters is method against outcome, because one teaches a process and the "
                 "other teaches a result."),
    }

    try:
        from _jsonio import write as _write
        _write(args.out, out, compact=False)
    except Exception:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{len(files)} transcripts | {len(lessons)} lessons | "
          f"{len(stories)} outcome stories | {skipped} skipped")
    for l in lessons.values():
        print(f"  {l['id']}  {l['title']:<40} {l['source']['date']}")
    if stories:
        print(f"\n  one person's outcome, caveated ({len(stories)}):")
        for s in list(stories.values())[:4]:
            print(f"    {s['date']}  {s['title'][:66]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
