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
