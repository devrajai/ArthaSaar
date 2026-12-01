#!/usr/bin/env python3
"""
indicator_daily.py - a daily reading of every indicator, and a running record of whether each
one has been predicting anything.

WHAT THIS STORES
----------------
docs/indicator_daily.json - one entry per session: every indicator's reading that day, and the
direction it implies. It grows by one row a day and is never rewritten.

WHY THE OUTCOME IS SCORED SEPARATELY
------------------------------------
An indicator's reading today cannot be scored today. The forward return it implies only exists
later, so this file records what was said, and a second pass fills in what happened once the
horizon has passed. That is the only honest way to keep a live record: a scoreboard that updates
itself the same day is measuring nothing.

Usage
-----
  python scripts/indicator_daily.py            # record today, score anything now due
  python scripts/indicator_daily.py --score    # only score past readings
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/indicator_daily.json"
HIST = "docs/history.json"
HORIZONS = (5, 10, 21)


def jload(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def sma(v, k):
    o = [None] * len(v); s = 0.0
    for i, x in enumerate(v):
        s += x
        if i >= k: s -= v[i - k]
        if i >= k - 1: o[i] = s / k
    return o


def ema_any(v, k):
    o = [None] * len(v); a = 2 / (k + 1); p = None
    for i, x in enumerate(v):
        if x is None: continue
        p = x if p is None else x * a + p * (1 - a)
        o[i] = p
    return o


def rsi(v, k=14):
    o = [None] * len(v); g = l = 0.0
    for i in range(1, len(v)):
        ch = v[i] - v[i - 1]; up = max(ch, 0); dn = max(-ch, 0)
        if i <= k:
            g += up; l += dn
            if i == k:
                g /= k; l /= k
                o[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
        else:
            g = (g * (k - 1) + up) / k; l = (l * (k - 1) + dn) / k
            o[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return o


def readings(C):
    """Every indicator's state on the last bar, plus the direction it implies."""
    n = len(C)
    i = n - 1
    s20, s50, s200 = sma(C, 20), sma(C, 50), sma(C, 200)
    e12, e26 = ema_any(C, 12), ema_any(C, 26)
    macd = [None if (e12[j] is None or e26[j] is None) else e12[j] - e26[j] for j in range(n)]
    msig = ema_any(macd, 9)
    r14 = rsi(C, 14)
    roc63 = (C[i] / C[i - 63] - 1) * 100 if n > 63 and C[i - 63] else None

    out = {}
    def put(name, value, direction):
        out[name] = {"value": None if value is None else round(float(value), 4),
                     "implies": direction}

    if r14[i] is not None:
        put("RSI(14)", r14[i], "up" if r14[i] < 30 else ("down" if r14[i] > 70 else "none"))
    if macd[i] is not None and msig[i] is not None:
        put("MACD", macd[i] - msig[i], "up" if macd[i] > msig[i] else "down")
    if s50[i] is not None:
        put("Price vs SMA 50", (C[i] / s50[i] - 1) * 100, "up" if C[i] > s50[i] else "down")
    if s200[i] is not None:
        put("Price vs SMA 200", (C[i] / s200[i] - 1) * 100, "up" if C[i] > s200[i] else "down")
    if s50[i] is not None and s200[i] is not None:
        put("SMA 50 vs 200", (s50[i] / s200[i] - 1) * 100, "up" if s50[i] > s200[i] else "down")
    if roc63 is not None:
        put("ROC(63)", roc63, "up" if roc63 > 15 else ("down" if roc63 < -15 else "none"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--backfill", action="store_true",
                    help="record every session in history, then score them")
    args = ap.parse_args()

    h = jload(HIST) or {}
    rows = [(r["d"], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    if not rows:
        print("history.json unreadable")
        return 1
    dates = [d for d, _ in rows]
    C = [c for _, c in rows]
    n = len(C)
    px = dict(rows)

    d = jload(OUT) or {"entries": []}
    entries = {e["date"]: e for e in d.get("entries") or []}
    added = 0

    if args.backfill:
        # record every session in the history so the tally has a real track record from day one,
        # rather than starting empty and taking a month to say anything
        for i in range(200, n):
            dt = dates[i]
            if dt in entries:
                continue
            entries[dt] = {"date": dt, "close": C[i],
                           "readings": readings(C[:i + 1]), "scored": {}}
        added = len(entries)
        print(f"backfilled {added} sessions")

    if not args.score and not args.backfill:
        last = dates[-1]
        if last not in entries:
            entries[last] = {"date": last, "close": C[-1], "readings": readings(C),
                             "scored": {}}
            added += 1
            print(f"recorded {last}: {len(entries[last]['readings'])} indicators")

    # score anything whose horizon has now passed
    scored = 0
    for dt, e in entries.items():
        if dt not in dates:
            continue
        i = dates.index(dt)
        for hz in HORIZONS:
            if i + hz >= n:
                continue
            key = f"{hz}d"
            if key in (e.get("scored") or {}):
                continue
            fwd = (C[i + hz] / C[i] - 1) * 100
            row = {}
            for name, r in (e.get("readings") or {}).items():
                imp = r.get("implies")
                if imp == "none":
                    row[name] = {"implied": "none", "forward": round(fwd, 2), "right": None}
                else:
                    actual = "up" if fwd > 0 else ("down" if fwd < 0 else "flat")
                    row[name] = {"implied": imp, "forward": round(fwd, 2),
                                 "right": None if actual == "flat" else (imp == actual)}
            e.setdefault("scored", {})[key] = row
            scored += 1

    # a running hit rate per indicator, across every scored reading
    tally = {}
    for e in entries.values():
        for key, row in (e.get("scored") or {}).items():
            for name, v in row.items():
                t = tally.setdefault(name, {"n": 0, "right": 0, "sum_fwd": 0.0})
                t["sum_fwd"] += v["forward"]
                if v.get("right") is not None:
                    t["n"] += 1
                    t["right"] += 1 if v["right"] else 0
    for name, t in tally.items():
        t["hit"] = round(t["right"] / t["n"] * 100, 1) if t["n"] else None
        t["mean_fwd"] = round(t["sum_fwd"] / max(1, t["n"]), 2) if t["n"] else None

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": ("A daily reading of every indicator, and the forward outcome once it exists. A "
                 "reading is recorded today and scored later - a scoreboard that updates itself the "
                 "same day is measuring nothing."),
        "latest": dates[-1],
        # NO CAP. This was [:400] and it silently threw away the backfilled history on the first
        # daily run - the tally fell from 2,265 sessions to 401 and every hit rate was recomputed on
        # a fraction of the data. A record that quietly deletes its own past is not a record.
        "entries": sorted(entries.values(), key=lambda e: e["date"], reverse=True),
        "tally": tally,
    }
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {OUT} | {len(entries)} entries, {added} new, {scored} newly scored")
    for name, t in sorted(tally.items()):
        if t["n"]:
            print(f"   {name:<20} n={t['n']:<4} right {t['hit']}%  mean fwd {t['mean_fwd']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
