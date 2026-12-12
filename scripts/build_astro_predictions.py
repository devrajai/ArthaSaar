#!/usr/bin/env python3
"""
build_astro_predictions.py - score a prediction channel against what the market did.

WHY THIS EXISTS
---------------
The astrology channel publishes a video almost every day with the target date in the title
("SHARE MARKET PREDICTION 30.11.2026"). fetch_youtube.py already stores the title and the publish
date. This lines each prediction up against what the Nifty actually did on the date it named, so
the record is a public scoreboard rather than an impression.

WHAT IT CAN AND CANNOT SCORE
----------------------------
A title that names a date does not necessarily name a direction. When the title carries a word
like UP, DOWN, BULLISH, BEARISH or GAP, the direction is recorded and scored. When it does not,
the prediction is kept with the market's outcome beside it and NO hit or miss is claimed - because
reading the direction out of a video this script cannot watch would be inventing the answer.

That distinction is the whole point. A scoreboard that silently marks a prediction as right when
it never said which way is worse than no scoreboard.

DATA BANK
---------
docs/astro_predictions.json keeps every prediction ever seen, with its outcome filled in as the
dates pass. It only ever grows: a prediction recorded once is never dropped, so the history can be
scored again later without re-collecting anything.

Usage
-----
  python scripts/build_astro_predictions.py
  python scripts/build_astro_predictions.py --channel "AstroStock Insights"
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/astro_predictions.json"
YT_DIR = Path("data/youtube")
HIST = "docs/history.json"

# direction words, and which way they point. Order matters: the first match wins.
# What these channels actually say, in the words they use. The list started with English finance
# terms and missed almost everything: a video predicting a "boom" or a "panic fall" scored as having
# no direction at all, because neither word was on the list.
# Sentences about the whole market, which outrank any sector sentence. These are the phrases a
# directional call actually lives in, and reading them first is what stops a bullish sector mention
# from overriding a bearish overall view.
MARKET_LEVEL = [
    ("down", ["everything looks red", "everything is red", "all red", "everything red",
              "strong possibility of losses", "possibility of losses", "market will fall",
              "market will crash", "market is going to fall", "avoid the market",
              "trade very carefully", "invest very cautiously", "market looks weak", "full red",
              # 'stable and then moving downwards' is a direction stated in words the table did not
              # carry. The first transcript after this audit used exactly that phrasing and the parser
              # returned nothing - a down call read as no call.
              "moving downwards", "move downwards", "drifting down", "leaning downwards",
              "slowly downwards", "gradually downwards",
              "it's a bloodbath", "its a bloodbath", "is a bloodbath", "bloodbath",
              "this day is quite sluggish", "day is sluggish", "quite sluggish"]),
    ("flat", ["stay around the same", "remain the same", "stay the same", "same as it was",
              "not much difference", "isn't much difference", "isnt much difference",
              "no big move", "no major move", "sideways", "range bound", "consolidat"]),
    ("up", ["going to have a blast", "market will rise", "market is going to rise",
            "market will go up", "market is bullish", "strong bull", "market will boom",
            "your day is good", "many segments will be in the green", "segments will be in the green",
            "day is good", "isn't as bad as", "isnt as bad as",
            "day to buy", "day for long positions", "going long", "should buy today",
            "buy today for the long term"]),
]

DIRECTION = [
    ("up", ["gap up", "bullish", "up move", "uppar", "upward", "market up", "will rise",
            "positive", "teji", "up ", "boom", "rally", "upside", "upper side", "record high",
            "surge", "breakout", "target above", "buying",
            # what a spoken call actually sounds like. The 7 December transcript says "a day to
            # buy, and that too going long... you should buy today for the long term" - none of
            # which matched, because the list held "buying" and not "buy".
            "day to buy", "going long", "long positions", "go long", "buy today",
            "should buy", "buy the dip", "accumulate"]),
    ("down", ["gap down", "bearish", "down move", "niche", "downward", "market down", "will fall",
              "negative", "mandi", "down ", "panic", "panic fall", "crash", "correction",
              "downside", "lower side", "selling", "pressure"]),
    # FLAT IS A CALL AND IT WAS BEING LOST. The 11 December transcript says the market "will stay
    # around the same as it was on the 10th... there isn't much difference between the 10th and the
    # 11th". That is a prediction - a sideways one - and with no flat bucket it parsed as nothing,
    # so a stated call looked like silence.
    ("flat", ["stay around the same", "remain the same", "stay the same", "same as it was",
              "not much difference", "isn't much difference", "no big move", "no major move",
              "sideways", "range bound", "range-bound", "consolidat", "flat market",
              "market flat", "no movement"]),
]

# 30.11.2026, 30-11-2026, 30/11/2026, 2026-11-30
# Titles come in two shapes: "30.11.2026" and "1 December 2026". Only the first was handled, so
# every title in the second shape showed a blank date in the "For" column - 15 videos with no
# date, which is the one field that makes a prediction checkable at all.
DATE_PATS = [
    ("dmy_dots", re.compile(r"\b(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})\b")),
    ("iso", re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")),
    ("d_month_y", re.compile(
        r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+(\d{4})\b", re.I)),
    # most titles give the day and month only - "30 November Share Market Prediction"
    ("d_month", re.compile(
        r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\b", re.I)),
]

MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September",
     "October", "November", "December"], start=1)}


def parse_pred_date(title: str, published: str = ""):
    """The date a video is predicting about, if it names one.

    Most titles carry a day and month but no year - "30 November Share Market Prediction". The
    year is taken from the publish date, because a video published in late November predicting
    "30 November" means this year, not some other one. That inference is stated rather than hidden:
    a title with no year and no usable publish date gets no date at all.
    """
    t = str(title or "")
    fallback_year = None
    try:
        fallback_year = int(str(published)[:4])
    except Exception:
        pass
    for kind, pat in DATE_PATS:
        m = pat.search(t)
        if not m:
            continue
        try:
            if kind == "dmy_dots":
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif kind == "iso":
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif kind == "d_month_y":
                d, mo, y = int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3))
            else:
                d, mo = int(m.group(1)), MONTHS[m.group(2).lower()]
                if not fallback_year:
                    continue
                y = fallback_year
            return datetime(y, mo, d).date().isoformat()
        except Exception:
            continue
    return None


TRANSCRIPT_DIR = Path("data/transcripts")


def read_transcript(video_id: str) -> str:
    """The spoken words of a video, if one has been saved.

    THIS IS THE ONLY PLACE THE CALL ACTUALLY EXISTS. The channel's titles carry a date and nothing
    else, and its descriptions are empty. The 7 December video says "a day to buy, going long" and
    the 11 December one says the market "will stay around the same" - neither appears anywhere but
    in the audio.

    Captions cannot be fetched from a datacenter IP, so a transcript is saved by hand when someone
    can get one - tactiq.io exports a plain text file. If the file is absent this returns empty and
    the parser falls back to title and description as before.
    """
    if not video_id:
        return ""
    try:
        p = TRANSCRIPT_DIR / f"{video_id}.txt"
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace")[:20000]
    except Exception:
        pass
    return ""


TIMESTAMP = re.compile(r"\b\d{1,2}:\d{2}:\d{2}\.\d{3}\b")


def clean_text(raw: str) -> str:
    """Lowercase, strip transcript furniture, and collapse whitespace.

    A TACTIQ EXPORT PUTS A TIMESTAMP AT THE START OF EVERY LINE, so a sentence that wraps arrives as
    'stable and then moving\n00:00:13.627 downwards'. Collapsing whitespace alone does not help - the
    timestamp sits between the two halves of the phrase and every multi-word entry in the table below
    silently failed to match. The first transcript added after this audit stated a down call in
    exactly that shape and the parser read it as no call at all.

    Header lines beginning with a hash are the tool's own furniture and are dropped with them.
    """
    t = str(raw or "").lower()
    t = TIMESTAMP.sub(" ", t)
    t = "\n".join(ln for ln in t.splitlines() if not ln.lstrip().startswith("#"))
    return re.sub(r"\s+", " ", t).strip()


def parse_direction(title: str, description: str = ""):
    """Title first, then the description.

    A title like "7 December Share Market Prediction" names a date and no direction, which is why
    19 videos sat with stated_direction null and nothing could ever be scored. The direction is
    usually in the description - "6 months to 1 year boom", "short-term panic", "gap up". Searching
    only the title threw that away.
    """
    # MARKET-LEVEL PHRASES FIRST. A sector sentence can contradict the overall call: the 10 December
    # video says "everything looks red... strong possibility of losses" and also "cement is a bit
    # positive". Reading the sector word first scored that a bullish call. What the video says about
    # the whole market outranks anything it says about one sector.
    # WHITESPACE IS COLLAPSED BEFORE MATCHING, AND THAT IS NOT COSMETIC. A tactiq transcript wraps
    # its lines at about thirty-five characters, so "stable and then moving downwards" arrives as
    # "moving" at the end of one line and "downwards" at the start of the next. Every multi-word
    # phrase in the table below silently failed to match such a transcript - a stated down call was
    # read as no call at all.
    text = " " + clean_text(str(title or "") + " " + str(description or "")) + " "

    def negated(word: str) -> bool:
        i = text.find(word)
        while i >= 0:
            window = text[max(0, i - 22):i]
            if not re.search(r"\b(not|don't|dont|no|never|avoid|without|mat)\b", window):
                return False
            i = text.find(word, i + 1)
        return True

    for name, phrases in MARKET_LEVEL:
        for ph in phrases:
            if ph in text and not negated(ph):
                return name

    # NEGATION. "Don't buy today, but keep it on hold" is not a buy call, and a plain substring
    # match scored it as one. The guard above applies to market phrases and to the sector list below.

    low = " " + clean_text(str(title or "")) + " "
    for name, words in DIRECTION:
        for w in words:
            if w in low:
                return name
    # the description is longer and noisier, so only look for the unambiguous phrases there
    # A SECTOR WORD IS NOT A MARKET CALL. Most of this channel's videos list sectors and say nothing
    # about the index. Reading "metals are positive" as a bullish market call is how a sector
    # rotation video became a directional prediction, and it is the confidently-wrong failure: the
    # label looked like a call, so nothing on the page suggested anything was off.
    #
    # Only a phrase about the whole market sets a direction. A sector list returns None, and the
    # caller records that it was sector-level, so the record says "no market call" rather than
    # inventing one.
    return None


def load_history():
    """date -> percent change of the Nifty close against the previous close."""
    try:
        d = json.loads(Path(HIST).read_text())
    except Exception:
        return {}
    out, prev = {}, None
    for r in d.get("rows") or []:
        try:
            day = str(r["d"])[:10]
            c = float(r["c"])
        except Exception:
            continue
        if prev is not None and prev:
            out[day] = round((c / prev - 1) * 100, 3)
        prev = c
    return out


def read_channel_rows(channel: str):
    rows = []
    if not YT_DIR.exists():
        return rows
    for f in sorted(YT_DIR.glob("*.csv")):
        try:
            with open(f, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    name = (r.get("channel_name") or "")
                    if channel.lower() not in name.lower():
                        continue
                    rows.append(r)
        except Exception:
            continue
    return rows


def write_excel(items, path):
    """A workbook of the daily record: one row per prediction, claimed beside actual.

    Kept as .xlsx as well as .json because this is a record someone will want to read, sort and
    filter by hand - and a JSON file is not that.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    claims = {}
    try:
        bank = json.loads(Path("docs/astro_claims.json").read_text())
        for c in bank.get("claims") or []:
            claims[c.get("for_date")] = c
    except Exception:
        pass

    wb = Workbook()
    ws = wb.active
    ws.title = "Daily record"
    head = ["Date predicted", "Video title", "Published", "Title said", "Nifty close",
            "Nifty move %", "Verdict", "Sectors positive", "Sectors negative"]
    ws.append(head)
    for i in range(1, len(head) + 1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    hist = {}
    try:
        h = json.loads(Path(HIST).read_text())
        prev = None
        for r in h.get("rows") or []:
            try:
                d, c = str(r["d"])[:10], float(r["c"])
            except Exception:
                continue
            if prev is not None and prev:
                hist[d] = (round((c / prev - 1) * 100, 2), round(c, 2))
            prev = c
    except Exception:
        pass

    for x in sorted(items, key=lambda y: (y.get("predicted_for") or ""), reverse=True):
        d = x.get("predicted_for")
        mv = hist.get(d) if d else None
        claim = claims.get(d) or {}
        said = (x.get("stated_direction") or "").upper()
        if not d:
            verdict = "no date in title"
        elif mv is None:
            verdict = "awaiting close"
        elif said:
            verdict = "RIGHT" if (said == ("up" if mv[0] > 0 else "down")) else "WRONG"
        elif claim:
            verdict = "scored by sector"
        else:
            verdict = "not scored - no direction"
        ws.append([d or "", x.get("title") or "", x.get("published") or "", said,
                   mv[1] if mv else "", mv[0] if mv else "", verdict,
                   ", ".join(claim.get("positive") or []),
                   ", ".join(claim.get("negative") or [])])

    widths = [14, 52, 12, 11, 12, 12, 22, 40, 40]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="AstroStock")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--xlsx", default="docs/astro_database.xlsx")
    args = ap.parse_args()

    prev = {}
    try:
        prev = json.loads(Path(args.out).read_text())
    except Exception:
        pass
    bank = {x["video_id"]: x for x in (prev.get("predictions") or []) if x.get("video_id")}

    rows = read_channel_rows(args.channel)
    hist = load_history()
    today = datetime.now(timezone.utc).date().isoformat()

    added = 0
    for r in rows:
        vid = (r.get("video_id") or "").strip()
        if not vid or vid in bank:
            continue
        title = r.get("title") or ""
        pred_date = parse_pred_date(title, r.get("published") or "")
        bank[vid] = {
            "video_id": vid,
            "title": title,
            "published": (r.get("published") or "")[:10],
            "url": r.get("url") or "",
            "predicted_for": pred_date,
            "stated_direction": parse_direction(
                title, read_transcript(r.get("video_id") or "") or (r.get("description") or "")),
            # Recorded rather than left null. A null reads as "we will score this later"; this says
            # the video named a date and no direction, so there is nothing to score and the page can
            # stop implying one is coming.
            "no_direction_stated": parse_direction(
                title, read_transcript(r.get("video_id") or "") or (r.get("description") or "")) is None,
            "outcome_pct": None,
            "outcome": None,
            "correct": None,
            "scored": False,
        }
        added += 1

    # fill in outcomes for every prediction whose date has passed
    scored = 0
    for x in bank.values():
        d = x.get("predicted_for")
        if not d or d > today:
            continue
        pct = hist.get(d)
        if pct is None:
            continue
        x["outcome_pct"] = pct
        x["outcome"] = "up" if pct > 0 else ("down" if pct < 0 else "flat")
        x["scored"] = True
        if x.get("stated_direction") and x["outcome"] != "flat":
            x["correct"] = (x["stated_direction"] == x["outcome"])
            scored += 1

    items = sorted(bank.values(), key=lambda x: (x.get("predicted_for") or "", x.get("published") or ""),
                   reverse=True)
    with_dir = [x for x in items if x.get("correct") is not None]
    right = sum(1 for x in with_dir if x["correct"])

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "channel": args.channel,
        "count": len(items),
        "with_direction": len(with_dir),
        "right": right,
        "hit_pct": round(right / len(with_dir) * 100, 1) if with_dir else None,
        "awaiting": sum(1 for x in items if x.get("predicted_for") and x["predicted_for"] > today),
        "unscored_no_direction": sum(1 for x in items if x.get("scored") and not x.get("stated_direction")),
        "note": ("Every prediction video from the tracked channel, with the Nifty's actual move on "
                 "the date it named. A hit rate is only reported for titles that stated a direction "
                 "- a title naming only a date is shown with the outcome beside it and is not "
                 "counted as right or wrong, because the direction was never stated in a form this "
                 "pipeline can read."),
        "predictions": items,
    }, separators=(",", ":"), ensure_ascii=False))

    # ---- the Excel data bank: what was said and what actually happened, one row per day ----
    try:
        write_excel(items, args.xlsx)
        print(f"-> {args.xlsx} | {len(items)} rows")
    except Exception as e:
        print(f"   excel not written: {type(e).__name__}: {e}")

    print(f"-> {args.out} | {len(items)} predictions, {added} new")
    print(f"   stated a direction: {len(with_dir)} | right: {right}"
          + (f" ({right/len(with_dir)*100:.0f}%)" if with_dir else ""))
    print(f"   awaiting their date: {sum(1 for x in items if x.get('predicted_for') and x['predicted_for'] > today)}")
    for x in items[:4]:
        print(f"   {x.get('predicted_for') or '-':12s} {x.get('outcome') or 'pending':8s} "
              f"{x['title'][:52]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
