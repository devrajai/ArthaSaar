#!/usr/bin/env python3
"""
telegram_astro.py - the astrology channel's prediction, morning and evening.

Two messages, and the difference between them is the point.

MORNING  what the channel has published for today, in its own words, plus what this site's own
         history says about that weekday. It is labelled as the channel's claim throughout, because
         sending "focus this sector" as though it were our view would be a tip, and this site does
         not give tips.

EVENING  what was claimed this morning, what the Nifty actually did, and the running record. A
         prediction whose title never stated a direction is reported as exactly that - not scored
         as right, not scored as wrong.

Usage
-----
  python scripts/telegram_astro.py --when morning
  python scripts/telegram_astro.py --when evening
  TG_DRY=1 python scripts/telegram_astro.py --when morning
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

TOKEN = re.sub(r"\s+", "", os.environ.get("TG_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "")
CHATS = [c.strip() for c in (os.environ.get("TG_CHAT_ID") or "").strip().split(",") if c.strip()]
DRY = os.environ.get("TG_DRY") == "1"

PRED = "docs/astro_predictions.json"
HIST = "docs/history.json"
IST = timezone(timedelta(hours=5, minutes=30))


def jload(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def send(text):
    if DRY:
        print("---- would send ----")
        print(text)
        print("--------------------")
        return True
    if not TOKEN or not CHATS:
        # This used to print the message and return success. A run that cannot send reported
        # green, so a missing secret looked exactly like a delivered message - which is how a
        # first astrology message went nowhere while the workflow said it had succeeded.
        print(f"CANNOT SEND - token {'set' if TOKEN else 'MISSING'}, "
              f"{len(CHATS)} chat(s) configured")
        return False
    ok = True
    for chat in CHATS:
        data = urllib.parse.urlencode({
            "chat_id": chat, "text": text, "disable_web_page_preview": "true",
        }).encode()
        try:
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=25) as r:
                if r.status != 200:
                    ok = False
        except Exception as e:
            print(f"send failed ({type(e).__name__})")
            ok = False
    return ok


def nifty_move(day):
    """Percent change of the Nifty close on that date, from this site's own history."""
    h = jload(HIST) or {}
    prev = None
    for r in h.get("rows") or []:
        try:
            d, c = str(r["d"])[:10], float(r["c"])
        except Exception:
            continue
        if prev is not None and prev:
            if d == day:
                return round((c / prev - 1) * 100, 3)
        prev = c
    return None


def weekday_stats(day):
    """How often the Nifty rose on this weekday, and its average move."""
    h = jload(HIST) or {}
    want = datetime.fromisoformat(day).strftime("%A")
    vals, prev = [], None
    for r in h.get("rows") or []:
        try:
            d, c = str(r["d"])[:10], float(r["c"])
            wd = datetime.fromisoformat(d).strftime("%A")
        except Exception:
            continue
        if prev is not None and prev:
            if wd == want:
                vals.append((c / prev - 1) * 100)
        prev = c
    if not vals:
        return None
    up = sum(1 for x in vals if x > 0) / len(vals) * 100
    return {"day": want, "n": len(vals), "up": up, "mean": sum(vals) / len(vals)}


def clean_title(t):
    """Drop the hashtag tail. "#stockmarket #stocks #drvinaybajrnagi" is a discovery tag, not part
    of what the channel said, and it was making every message read like an advert."""
    import re
    t = re.sub(r"\s*#\w+", "", str(t or "")).strip()
    t = re.sub(r"\s{2,}", " ", t)
    return t[:90]


def morning(today):
    d = jload(PRED)
    lines = ["\U0001F52E *Astrology channel \u2014 today's claim*", f"_{today}_", ""]
    if not d or not d.get("predictions"):
        lines += ["No predictions collected yet from the tracked channel.",
                  "The channel was added to the pipeline recently; the first videos appear after "
                  "the next collection run."]
        return "\n".join(lines)

    # Only a video whose title carries a date is a prediction. The channel also posts explainers
    # like "Stock Market Me Paisa Kamane Ka Secret", and counting those as predictions made the
    # record read twenty-three when eighteen were dated and none of them stated a direction.
    dated = [x for x in d["predictions"] if x.get("predicted_for")]
    todays = [x for x in dated if x.get("predicted_for") == today]

    if not todays:
        lines += [f"No dated prediction for {today} yet.",
                  "The channel usually posts in the evening for the next session."]
    else:
        for x in todays[:2]:
            lines.append(f"*{clean_title(x['title'])}*")
            said = x.get("stated_direction")
            if said:
                lines.append("It says: *" + said.upper() + "*")
            else:
                lines.append("It gives no direction in the title or description.")
                lines.append("_The call is spoken in the video, and this pipeline cannot read audio - "
                             "so there is nothing here to score._")
            lines.append("")

    # the record, so the message always says where the channel stands
    scored = [x for x in dated if x.get("correct") is not None]
    right = sum(1 for x in scored if x["correct"])
    lines.append("*The record so far*")
    if scored:
        lines.append(f"{len(dated)} dated predictions \u00b7 {len(scored)} scored \u00b7 "
                     f"{right} right ({right/len(scored)*100:.0f}%)")
    else:
        lines.append(f"{len(dated)} dated predictions collected, none scored yet.")
        lines.append("Scoring needs a stated direction, and this channel does not state one in text.")
    lines.append("")

    st = weekday_stats(today)
    if st:
        lines += ["*What this weekday has actually done*",
                  f"{st['day']}: Nifty rose on {st['up']:.1f}% of {st['n']} sessions, "
                  f"average {st['mean']:+.3f}%.",
                  ""]

    lines += ["This is the channel's claim, not this site's view. We do not give calls.",
              "Tonight you get what the market actually did."]
    return "\n".join(lines)


def evening(today):
    d = jload(PRED)
    lines = ["\U0001F4CA *Astrology channel \u2014 how the call went*", f"_{today}_", ""]
    if not d or not d.get("predictions"):
        lines += ["Nothing collected to score yet."]
        return "\n".join(lines)

    todays = [x for x in d["predictions"] if x.get("predicted_for") == today]
    moved = nifty_move(today)

    if not todays:
        lines.append(f"The channel published no prediction for {today}.")
    else:
        for x in todays[:3]:
            said = x.get("stated_direction")
            lines.append(f"*{clean_title(x['title'])}*")
            lines.append("Said: " + (said.upper() if said else "no direction in the title"))
            if moved is not None:
                lines.append(f"Nifty moved: {moved:+.2f}%")
                if said:
                    want = "up" if moved > 0 else ("down" if moved < 0 else "flat")
                    verdict = "RIGHT" if want == said else ("flat \u2014 no call" if want == "flat" else "WRONG")
                    lines.append(f"Verdict: *{verdict}*")
                else:
                    lines.append("Verdict: not scored \u2014 the title never said which way.")
            else:
                lines.append("Nifty move for this date is not in our history yet.")
            lines.append("")

    if moved is None:
        lines.append("Market data for today has not been published yet; the score will fill in "
                     "on the next run.")

    # running record
    scored = [x for x in d["predictions"] if x.get("correct") is not None]
    right = sum(1 for x in scored if x["correct"])
    lines += ["*Running record*",
              f"{d.get('count', 0)} predictions collected \u00b7 "
              f"{len(scored)} stated a direction \u00b7 {right} right"
              + (f" ({right/len(scored)*100:.0f}%)" if scored else ""),
              "",
              "Scored only where the title stated a direction. A date with no direction is shown "
              "with the outcome beside it and is not counted either way.",
              "The channel's claims, not this site's view."]
    return "\n".join(lines)


# THE DISCLAIMER IS ONE STRING AND EVERY MESSAGE CARRIES IT. A message that reports another
# creator's directional call needs to say what it is in the same breath, and a footer that lives in
# two places drifts. This is appended by main() rather than by morning() and evening(), so a third
# message added later cannot forget it.
DISCLAIMER = (
    "\n\u2014\n"
    "Educational record only. This reports what a public channel claimed and what the market "
    "actually did. It is not investment advice, not a recommendation, and not a call. "
    "Consult a SEBI-registered investment adviser before acting."
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--when", choices=["morning", "evening"], required=True)
    ap.add_argument("--date", default="")
    args = ap.parse_args()

    today = args.date or datetime.now(IST).date().isoformat()
    text = (morning(today) if args.when == "morning" else evening(today)) + DISCLAIMER
    ok = send(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
