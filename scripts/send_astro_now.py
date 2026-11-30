#!/usr/bin/env python3
"""Send the two astrology messages for one specific prediction, on demand."""
import json, os, re, sys, urllib.parse, urllib.request

TOKEN = re.sub(r"\s+", "", os.environ.get("TG_TOKEN") or os.environ.get("TELEGRAM") or "")
CHATS = [c.strip() for c in (os.environ.get("TG_CHAT_ID") or "").strip().split(",") if c.strip()]

M1 = """\U0001F52E <b>Astrology channel \u2014 today's claim</b>
<i>30 Nov 2026</i>

<b>30 November Share Market Prediction</b>
<a href="https://youtube.com/shorts/sO1-nT900Ug">Watch the short</a>

Said: <b>no direction in the title</b> \u2014 it names the date and nothing else, so this one cannot be scored as right or wrong, and it is not.

<b>What this weekday has actually done</b>
Monday: Nifty rose on 57.5% of 492 sessions, average -0.032%.

This is the channel's claim, not this site's view. We do not give calls."""

M2 = """\U0001F4CA <b>Astrology channel \u2014 how the day went</b>
<i>30 Nov 2026</i>

<b>30 November Share Market Prediction</b>
Said: no direction in the title
Nifty moved: <b>+2.12%</b> \u2014 closed 26,150.55, up from 25,607.20
Verdict: <b>not scored</b> \u2014 the title never said which way.

<b>Running record</b>
15 predictions collected \u00b7 0 stated a direction \u00b7 0 scored

Scored only where the title stated a direction. A date with no direction is shown with the outcome beside it and is not counted either way.
The channel's claims, not this site's view."""


def send(text):
    if not TOKEN or not CHATS:
        print(f"CANNOT SEND - token {'set' if TOKEN else 'MISSING'}, {len(CHATS)} chats")
        return False
    ok = True
    for chat in CHATS:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML",
                                       "disable_web_page_preview": "false"}).encode()
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=25) as r:
                print(f"  -> http {r.status}")
        except Exception as e:
            print(f"  send failed: {type(e).__name__}: {str(e)[:90]}")
            ok = False
    return ok


print("message 1:", send(M1))
print("message 2:", send(M2))
