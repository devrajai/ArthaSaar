#!/usr/bin/env python3
"""
build_gann_dates.py - Gann's seasonal dates, tested against the Nifty's own history.

THE CLAIM. W. D. Gann's "Seasonal Changes on Stocks" letter names dates on which "stocks make
important bottoms and tops": 22 December, 5-6 January, 5 February, 21 March, 6 May, 22 June,
7 July, 8 August, 23 September, 8 November - and a second list every 30 degrees from 22
December (21 Jan, 19 Feb, 20 Apr, 22 May, 23 Jul, 23 Aug, 23 Oct, 22 Nov).

THE TEST. For every one of those dates, in every year the Nifty's daily history covers, take
the session on or after the date. A "turn" is that session being a swing high or low - its
close is the highest or lowest of the five sessions either side. Then the same count over every
session, which is what chance alone gives. A date that beats the baseline by more than noise
would (|z| >= 2) is a date that did something; the rest are a calendar.

WHAT IT IS NOT. A forecast, a signal, or a date to trade. Gann's own letter says the date does
not give direction, and neither does this file.

Output: docs/gann_dates.json
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/gann_dates.json"
HIST = "docs/index_history.json"
SYMBOL = "^NSEI"
SWING = 5           # sessions either side of a session for it to count as a swing high / low

# The seasonal dates from the letter, and the 30-degree dates that follow it.
SEASONAL = [
    ("12-22", "22 December", "Winter quarter begins (winter solstice)"),
    ("01-05", "5-6 January", "15 days from 22 December"),
    ("02-05", "5 February", "45 days from 22 December"),
    ("03-21", "21 March", "90 days - spring equinox"),
    ("05-06", "6 May", "46 days from 21 March, 135 degrees"),
    ("06-22", "22 June", "93 days from 21 March - summer solstice"),
    ("07-07", "7 July", "15 days from 22 June"),
    ("08-08", "8 August", "47 days from 22 June, 45 degrees"),
    ("09-23", "23 September", "93 days from 22 June - autumn equinox"),
    ("11-08", "8 November", "46 days from 23 September, 45 degrees"),
]
MONTHLY = [
    ("01-21", "21 January", "30 degrees from 22 December"),
    ("02-19", "19 February", "60 degrees"),
    ("04-20", "20 April", "120 degrees"),
    ("05-22", "22 May", "150 degrees"),
    ("07-23", "23 July", "210 degrees"),
    ("08-23", "23 August", "240 degrees"),
    ("10-23", "23 October", "300 degrees"),
    ("11-22", "22 November", "330 degrees"),
]


def z_binom(hits, n, p):
    """z of a count against a baseline rate p."""
    if n <= 0:
        return None
    sd = math.sqrt(p * (1 - p) / n)
    return round((hits / n - p) / sd, 2) if sd > 0 else None


def main() -> int:
    try:
        ih = json.loads(Path(HIST).read_text(encoding="utf-8"))
    except Exception as e:
        print("no index_history.json:", e)
        return 1
    ix = next((x for x in (ih.get("indices") or []) if x.get("symbol") == SYMBOL), None)
    if not ix:
        print(f"{SYMBOL} not in index_history.json")
        return 1

    rows = ix.get("daily") or []
    dates = [r[0] for r in rows]
    closes = [float(r[4]) for r in rows]
    n = len(rows)
    if n < 200:
        print("not enough sessions")
        return 1

    # a swing high / low: the close is the extreme of the window either side
    swing = [False] * n
    for i in range(SWING, n - SWING):
        win = closes[i - SWING:i + SWING + 1]
        swing[i] = closes[i] == max(win) or closes[i] == min(win)
    base_n = sum(1 for i in range(SWING, n - SWING) if swing[i])
    base_sessions = n - 2 * SWING
    base_p = base_n / base_sessions if base_sessions else 0

    years = sorted({d[:4] for d in dates})
    # first session on or after a date, per year
    def session_for(md, year):
        for i, d in enumerate(dates):
            if d >= f"{year}-{md}":
                return i
        return None

    def test_list(lst):
        out = []
        for md, label, note in lst:
            hits = tries = 0
            for y in years:
                i = session_for(md, y)
                if i is None or i < SWING or i > n - SWING - 1:
                    continue
                tries += 1
                if swing[i]:
                    hits += 1
            out.append({
                "md": md, "label": label, "note": note,
                "years": tries, "hits": hits,
                "hit_pct": round(100.0 * hits / tries, 1) if tries else None,
                "baseline_pct": round(base_p * 100, 1),
                "z": z_binom(hits, tries, base_p),
            })
        return out

    seasonal = test_list(SEASONAL)
    monthly = test_list(MONTHLY)

    # all the seasonal dates pooled
    tot_h = sum(x["hits"] for x in seasonal)
    tot_n = sum(x["years"] for x in seasonal)

    # does the year's high or low fall near a Gann date?
    year_extremes = []
    all_md = [x[0] for x in SEASONAL]
    for y in years:
        idx = [i for i, d in enumerate(dates) if d[:4] == y]
        if len(idx) < 100:
            continue
        hi = max(idx, key=lambda i: closes[i])
        lo = min(idx, key=lambda i: closes[i])
        near = False
        for md in all_md:
            i = session_for(md, y)
            if i is None:
                continue
            if abs(i - hi) <= SWING or abs(i - lo) <= SWING:
                near = True
        year_extremes.append({
            "year": int(y), "high_date": dates[hi], "high": round(closes[hi], 2),
            "low_date": dates[lo], "low": round(closes[lo], 2), "near_a_gann_date": near,
        })
    near_n = sum(1 for x in year_extremes if x["near_a_gann_date"])

    # THE BASELINE FOR "near a date". Ten dates with five sessions either side cover a large part
    # of the year, so a high or low lands near one by luck most years. The share of sessions that
    # sit within the window gives the chance for one extreme: 1 - (1 - p)^2 for a high and a low.
    covered = set()
    for y in years:
        for md in all_md:
            i = session_for(md, y)
            if i is None:
                continue
            for k in range(max(0, i - SWING), min(n, i + SWING + 1)):
                covered.add(k)
    cover_p = len(covered) / n if n else 0
    expected_near_pct = round((1 - (1 - cover_p) ** 2) * 100, 1)

    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbol": SYMBOL, "name": ix.get("name") or SYMBOL,
        "from": dates[0], "to": dates[-1], "sessions": n,
        "swing_window": SWING,
        "baseline": {"sessions": base_sessions, "swings": base_n,
                     "pct": round(base_p * 100, 1)},
        "seasonal": seasonal,
        "monthly": monthly,
        "pooled": {"hits": tot_h, "tries": tot_n,
                   "hit_pct": round(100.0 * tot_h / tot_n, 1) if tot_n else None,
                   "baseline_pct": round(base_p * 100, 1),
                   "z": z_binom(tot_h, tot_n, base_p)},
        "year_extremes": year_extremes,
        "years_near_a_date": near_n,
        "years_measured": len(year_extremes),
        "coverage_pct_of_sessions": round(cover_p * 100, 1),
        "expected_near_pct_by_chance": expected_near_pct,
        "near_pct": round(100.0 * near_n / len(year_extremes), 1) if year_extremes else None,
        "note": (
            "For each Gann date, the session on or after it in every year the history covers, and "
            "whether that session was a swing high or low - the highest or lowest close of the "
            "five sessions either side. The baseline is the same count over every session. A date "
            "beats it only if |z| >= 2."
        ),
        "cautions": [
            "Ten years is about ten tries per date: one lucky year moves a hit rate by 10 points.",
            "A swing high or low of a 5-session window is common - see the baseline before "
            "reading any hit rate as a signal.",
            "Gann's letter is about US stocks in the 1900s; the Nifty has traded since 1996 and "
            "this file covers the daily history the site holds.",
            "A date says nothing about direction, which is Gann's own caveat.",
        ],
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"gann_dates.json: {n} sessions {dates[0]}..{dates[-1]}, baseline {base_p*100:.1f}% swings")
    for x in seasonal:
        print(f"  {x['label']:<14} {x['hits']}/{x['years']}  {x['hit_pct']}%  z={x['z']}")
    print(f"  pooled {tot_h}/{tot_n} = {100.0*tot_h/tot_n:.1f}%  z={out['pooled']['z']}")
    print(f"  years whose high or low was near a date: {near_n}/{len(year_extremes)} "
          f"({100.0*near_n/len(year_extremes):.0f}%) - chance alone gives {expected_near_pct}% "
          f"(the dates cover {cover_p*100:.0f}% of sessions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
