#!/usr/bin/env python3
"""Send the 1 December 2026 astrologer call as a Telegram message."""
import os, re, sys, urllib.parse, urllib.request

TOKEN = re.sub(r"\s+", "", os.environ.get("TG_TOKEN") or os.environ.get("TELEGRAM") or "")
CHATS = [c.strip() for c in (os.environ.get("TG_CHAT_ID") or "").strip().split(",") if c.strip()]

MSG = """\U0001F52E <b>Astrologer's call \u2014 1 December 2026</b>

<b>Positive sectors</b>
\u2705 Automobiles
\u2705 Cement
\u2705 Infra
\u2705 Metals
\u2705 Pharma
\u2705 Power

<b>Negative sectors</b>
\u26A0\uFE0F Aviation
\u26A0\uFE0F Essential oils
\u26A0\uFE0F Gems and jewellery
\u26A0\uFE0F Leather and footwear
\u26A0\uFE0F Media and entertainment

<b>Not called either way</b>
Nifty and gold \u2014 the astrologer says he will start covering them daily only if enough viewers ask in the comments.

\u2014\u2014\u2014
<b>\u26A0\uFE0F Disclaimer</b>

This is not buy or sell advice, and not a recommendation on any stock, sector or index.

It is the astrologer's claim, reported for education and general analysis \u2014 so you can see what was said and, tonight, whether it held. Nothing here is a call, a target or a level.

Consult a SEBI-registered investment adviser before taking any position.

Tonight each sector gets scored against what actually moved \u2014 by index where one exists, and by representative listed stocks where it does not."""


def send(t):
    if not TOKEN or not CHATS:
        print(f"CANNOT SEND - token {'set' if TOKEN else 'MISSING'}, {len(CHATS)} chats")
        return False
    ok = True
    for chat in CHATS:
        data = urllib.parse.urlencode({"chat_id": chat, "text": t, "parse_mode": "HTML",
                                       "disable_web_page_preview": "true"}).encode()
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=25) as r:
                print(f"  -> http {r.status}")
        except Exception as e:
            print(f"  send failed: {type(e).__name__}: {str(e)[:90]}")
            ok = False
    return ok


print(MSG)
sys.exit(0 if send(MSG) else 1)
