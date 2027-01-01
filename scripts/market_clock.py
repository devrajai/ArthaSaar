#!/usr/bin/env python3
"""
market_clock.py - a day is only a close once the session has ended.

WHY. Yahoo's daily bar for a day still in progress is the last traded price, not a close. On
31 December 2026 the morning pipeline run (dispatched 08:49 IST) fetched the index series at
10:21 IST and every file written afterwards carried 25,110.50 / 25,123.35 / 25,225.65 as that
day's Nifty close - four files, four different values, none of them the exchange's 25,309.90.

WHAT THIS DOES. session_closed() says whether today's NSE session has finished (15:30 IST, on a
weekday). drop_partial_today() removes a today-dated bar while it has not, so a fetcher that
uses it can only ever write a session that has actually closed. The next run (23:00 IST, or the
next morning) writes the real close.

A weekend needs no guard: there is no session to be in the middle of.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
CLOSE_HH, CLOSE_MM = 15, 30      # NSE equity close, IST


def now_ist() -> datetime:
    return datetime.now(IST)


def session_closed(now: datetime | None = None) -> bool:
    """True when today's session has finished (or today is a weekend)."""
    now = now or now_ist()
    if now.weekday() >= 5:
        return True
    return (now.hour, now.minute) >= (CLOSE_HH, CLOSE_MM)


def drop_partial_today(iso_dates, now: datetime | None = None):
    """(kept, dropped) - the dates without a today-dated entry while the session is still open."""
    dates = [str(d)[:10] for d in iso_dates]
    if session_closed(now):
        return dates, 0
    today = (now or now_ist()).date().isoformat()
    kept = [d for d in dates if d != today]
    return kept, len(dates) - len(kept)


def keep_mask(iso_dates, now: datetime | None = None):
    """Boolean list, False for a today-dated bar taken before the close."""
    dates = [str(d)[:10] for d in iso_dates]
    if session_closed(now):
        return [True] * len(dates)
    today = (now or now_ist()).date().isoformat()
    return [d != today for d in dates]


# ---------------------------------------------------------------------------------------------
# WHAT THE GUARD DROPPED
# ---------------------------------------------------------------------------------------------
DROPS = "docs/market_clock.json"


def note_drop(script, symbol, date, now=None):
    """Remember that a today-dated bar was dropped, so the site can show it."""
    import json
    from pathlib import Path
    now = now or now_ist()
    try:
        cur = json.loads(Path(DROPS).read_text(encoding="utf-8"))
    except Exception:
        cur = {}
    drops = [d for d in (cur.get("drops") or []) if isinstance(d, dict)]
    drops.append({"at": now.strftime("%Y-%m-%dT%H:%M:%S%z"), "script": script,
                  "symbol": symbol, "date": date})
    cur = {"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "drops": drops[-60:],
           "count": len(drops[-60:]),
           "note": ("Bars the market clock refused: a today-dated bar fetched before the 15:30 IST "
                    "close is a live price, not a close, so the fetcher drops it and the next run "
                    "writes the real one.")}
    try:
        Path(DROPS).parent.mkdir(parents=True, exist_ok=True)
        Path(DROPS).write_text(json.dumps(cur, separators=(",", ":")), encoding="utf-8")
    except Exception:
        pass


def _read():
    import json
    from pathlib import Path
    try:
        return json.loads(Path(DROPS).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(cur):
    import json
    from pathlib import Path
    try:
        Path(DROPS).parent.mkdir(parents=True, exist_ok=True)
        Path(DROPS).write_text(json.dumps(cur, separators=(",", ":")), encoding="utf-8")
    except Exception:
        pass


def guard(iso_dates, script="", symbol="", now=None):
    """keep_mask(), and record what was checked and what was dropped.

    The file is written on every call - not only when a bar is dropped - so the site can say
    "checked, nothing dropped" as well as list the drops. Without that the page would be blank
    on every day the guard had nothing to do, which reads the same as the guard not running.
    """
    now = now or now_ist()
    dates = [str(d)[:10] for d in iso_dates]
    mask = keep_mask(dates, now)
    dropped = not all(mask)
    cur = _read()
    drops = [d for d in (cur.get("drops") or []) if isinstance(d, dict)]
    if dropped:
        today = now.date().isoformat()
        drops.append({"at": now.strftime("%Y-%m-%dT%H:%M:%S%z"), "script": script,
                      "symbol": symbol, "date": today})
    cur = {
        "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session_closed": session_closed(now),
        "drops": drops[-60:],
        "count": len(drops[-60:]),
        "last_check": {"at": now.strftime("%Y-%m-%dT%H:%M:%S%z"), "script": script, "symbol": symbol,
                       "dropped": bool(dropped)},
        "note": ("Bars the market clock refused: a today-dated bar fetched before the 15:30 IST "
                 "close is a live price, not a close, so the fetcher drops it and the next run "
                 "writes the real one."),
    }
    _write(cur)
    return mask
