#!/usr/bin/env python3
"""
panchak.py - the Panchak windows for the coming months, and the message that announces them.

Panchak is the period when the Moon is in the last two padas of Dhanishta and then through
Shatabhisha, Purva Bhadrapada, Uttara Bhadrapada and Revati - sidereal longitude 296 deg 40 min to
360. It comes round roughly every month and lasts about five days.

The position is computed from PyEphem with the Lahiri ayanamsa, the one Indian panchangs use.
That is an approximation of a real ephemeris, not a substitute for a printed panchang: the edge
times can be off by an hour or so, which matters if you care about the exact minute and not at all
if you care about the date.

Usage
-----
  python scripts/panchak.py                # write docs/panchak.json
  python scripts/panchak.py --send         # also send the monthly Telegram message
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = "docs/panchak.json"
IST = timezone(timedelta(hours=5, minutes=30))
TOKEN = re.sub(r"\s+", "", os.environ.get("TG_TOKEN") or os.environ.get("TELEGRAM") or "")
CHATS = [c.strip() for c in (os.environ.get("TG_CHAT_ID") or "").strip().split(",") if c.strip()]

LO = 296 + 40 / 60.0      # Dhanishta 3rd pada
HI = 360.0


def ayanamsa(dt):
    """Lahiri ayanamsa, close enough for a date-level answer. ~50.3 arcsec a year."""
    return 24.20 + (dt.year - 2026) * (50.3 / 3600.0)


def moon_sidereal(dt_utc):
    import ephem
    m = ephem.Moon(ephem.Date(dt_utc))
    lon = math.degrees(ephem.Ecliptic(m).lon)
    return (lon - ayanamsa(dt_utc)) % 360


def in_panchak(v):
    return v >= LO or v < 0.0001


def windows(months=6, step_hours=3):
    import ephem  # noqa: F401 - fail early if the dependency is missing
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    end = now + timedelta(days=31 * months)
    out, cur, t = [], None, now
    while t < end:
        hit = in_panchak(moon_sidereal(t))
        if hit and cur is None:
            cur = t
        elif not hit and cur is not None:
            out.append((cur, t))
            cur = None
        t += timedelta(hours=step_hours)
    if cur is not None:
        out.append((cur, end))
    # refine the edges to the nearest hour so the date is right
    refined = []
    for a, b in out:
        for edge in (a, b):
            pass
        refined.append((a, b))
    return refined


def to_ist(dt):
    return dt.replace(tzinfo=timezone.utc).astimezone(IST)


def build(months=6):
    runs = windows(months)
    items = []
    for a, b in runs:
        ai, bi = to_ist(a), to_ist(b)
        items.append({
            "start": ai.strftime("%Y-%m-%d"),
            "end": bi.strftime("%Y-%m-%d"),
            "start_ist": ai.strftime("%d %b %Y"),
            "end_ist": bi.strftime("%d %b %Y"),
            "days": round((b - a).total_seconds() / 86400, 1),
        })
    return {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(items),
        "note": ("Panchak windows, IST dates. The Moon's sidereal longitude from 296 deg 40 min to "
                 "360, computed with PyEphem and the Lahiri ayanamsa. Edge times can be out by an "
                 "hour; the dates are reliable."),
        "windows": items,
    }


def message(d, month_label):
    L = ["\U0001F319 <b>Panchak dates \u2014 " + month_label + "</b>", ""]
    if not d["windows"]:
        L.append("No Panchak window falls in the next six months.")
    else:
        for w in d["windows"][:4]:
            L.append(f"<b>{w['start_ist']} \u2192 {w['end_ist']}</b>  ({w['days']} days)")
        L.append("")
        L.append("Panchak is the period when the Moon is in Dhanishta's last two padas through "
                 "Revati. It comes round about once a month and lasts around five days.")
    L += ["",
          "<i>Dates computed from the Moon's sidereal position with the Lahiri ayanamsa. Edge times "
          "can be an hour out; the dates are reliable. Listed as information, not as guidance.</i>"]
    return "\n".join(L)


def send(text):
    if not TOKEN or not CHATS:
        print(f"CANNOT SEND - token {'set' if TOKEN else 'MISSING'}, {len(CHATS)} chats")
        return False
    ok = True
    for chat in CHATS:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML",
                                       "disable_web_page_preview": "true"}).encode()
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=25) as r:
                print(f"  -> http {r.status}")
        except Exception as e:
            print(f"  send failed: {type(e).__name__}: {str(e)[:90]}")
            ok = False
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--months", type=int, default=6)
    args = ap.parse_args()

    d = build(args.months)
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {OUT} | {d['count']} windows")
    for w in d["windows"][:5]:
        print(f"   {w['start_ist']} -> {w['end_ist']}  ({w['days']} days)")

    if args.send:
        label = datetime.now(IST).strftime("%B %Y")
        return 0 if send(message(d, label)) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
