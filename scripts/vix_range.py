#!/usr/bin/env python3
"""
vix_range.py - the range India VIX implies, for tomorrow and for the week, with its own hit rate.

THE FORMULA IS THE STANDARD ONE. VIX is an annualised volatility, so dividing by the square root of
the periods in a year gives the expected move over one period:

    one day    VIX / sqrt(252)
    one week   VIX / sqrt(52)

The videos use 19 and 7.2, which are sqrt(365) and sqrt(52). sqrt(252) is the trading-day count and
is the correct denominator for a session; sqrt(365) treats weekends as sessions, which widens the
daily band by about a fifth. Both are computed here so the difference is visible rather than argued.

WHY THIS ONE IS WORTH PUBLISHING WHEN MOST CLAIMS ARE NOT
VIX is not a pattern found in past prices. It is the market's own forecast of the range, built from
option prices people pay for. So the band it implies is a definition, not a discovery - and that is
exactly why it holds up where sector rotation and OI walls do not.

IT IS STILL ONLY A RANGE. Knowing Nifty will probably close within a band says nothing about which
side of today's close it lands on. A range is not a direction, and this file says so.

Usage
-----
  python vix_range.py --history docs/history.json --out docs/vix_range.json
  python vix_range.py --history docs/history.json --backtest
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
import statistics
import sys
from pathlib import Path


def load(path: Path):
    d = json.loads(path.read_text())
    rows = [r for r in d.get("rows") or [] if r.get("vix") and r.get("c")]
    rows.sort(key=lambda r: r["d"])
    return rows


def band(spot: float, vix: float, periods: int):
    pct = vix / math.sqrt(periods) / 100.0
    return spot * (1 - pct), spot * (1 + pct), pct * 100


def backtest_daily(rows):
    """Does the next session close inside the band implied by today's VIX?"""
    inside = total = 0
    widths, moves = [], []
    for i in range(len(rows) - 1):
        try:
            vix = float(rows[i]["vix"]); spot = float(rows[i]["c"]); nxt = float(rows[i + 1]["c"])
        except (TypeError, ValueError, KeyError):
            continue
        if vix <= 0 or spot <= 0:
            continue
        lo, hi, w = band(spot, vix, 252)
        total += 1
        widths.append(w * 2)
        moves.append((nxt / spot - 1) * 100)
        if lo <= nxt <= hi:
            inside += 1
    return inside, total, widths, moves


def backtest_weekly(rows):
    weeks = {}
    for r in rows:
        try:
            d = dt.date.fromisoformat(str(r["d"])[:10])
        except ValueError:
            continue
        y, w, _ = d.isocalendar()
        weeks[(y, w)] = r
    wk = sorted(weeks.items())
    inside = total = 0
    widths, moves = [], []
    for i in range(len(wk) - 1):
        cur, nxt = wk[i][1], wk[i + 1][1]
        try:
            vix = float(cur["vix"]); spot = float(cur["c"]); end = float(nxt["c"])
        except (TypeError, ValueError, KeyError):
            continue
        if vix <= 0 or spot <= 0:
            continue
        lo, hi, w = band(spot, vix, 52)
        total += 1
        widths.append(w * 2)
        moves.append((end / spot - 1) * 100)
        if lo <= end <= hi:
            inside += 1
    return inside, total, widths, moves


def null_rate(widths, moves, runs: int = 200, seed: int = 19):
    """How often a band of the same width, placed at a random offset, contains the same move.

    This is the comparison that separates a real forecast from a wide band. A range that contains the
    close 78 per cent of the time means nothing if a random band of the same width contains it 75.
    """
    rng = random.Random(seed)
    hits = 0
    n = len(moves)
    if not n:
        return None
    for _ in range(runs):
        c = 0
        for i in range(n):
            # THE RANDOM BAND WAS HALF THE WIDTH OF THE VIX BAND. The VIX band is close plus or
            # minus w, so a move is inside it when |move| <= w. The null placed a band of
            # half-width w/2 at a random offset and tested |move - off| <= w/2 - a band half as
            # wide as the one it was meant to match. That is why it reported 47.5 per cent against
            # VIX's 79: it was not comparing like with like, and it flattered VIX badly enough that
            # I repeated the number as a real finding.
            #
            # A band of the same width has half-width w, so the test is |move - off| <= w.
            w = widths[i] / 100.0
            off = rng.uniform(-w, w)
            if abs(moves[i] / 100.0 - off) <= w:
                c += 1
        hits += c / n
    return round(hits / runs * 100, 1)


def main() -> int:
    ap = argparse.ArgumentParser(description="The range India VIX implies, with its hit rate.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    ap.add_argument("--backtest", action="store_true")
    args = ap.parse_args()

    p = Path(args.history)
    if not p.exists():
        raise SystemExit(f"{p} not found")
    rows = load(p)
    if len(rows) < 60:
        raise SystemExit(f"only {len(rows)} rows with VIX and close - too few")

    last = rows[-1]
    spot = float(last["c"]); vix = float(last["vix"]); asof = str(last["d"])[:10]

    dlo, dhi, dpct = band(spot, vix, 252)
    dlo365, dhi365, _ = band(spot, vix, 365)
    wlo, whi, wpct = band(spot, vix, 52)

    di, dtn, dw, dm = backtest_daily(rows)
    wi, wtn, ww, wm = backtest_weekly(rows)
    out = {
        "as_of": asof,
        "nifty": round(spot, 2),
        "vix": round(vix, 2),
        "daily": {
            "low": round(dlo, 2), "high": round(dhi, 2), "pct": round(dpct, 2),
            "formula": "VIX / sqrt(252)",
            "low_365": round(dlo365, 2), "high_365": round(dhi365, 2),
            "note_365": "The videos use sqrt(365). That counts weekends as sessions and widens the "
                        "band by about a fifth.",
            "hit_pct": round(di / dtn * 100, 1) if dtn else None,
            "sessions_tested": dtn,
            "median_band_pct": round(statistics.median(dw), 2) if dw else None,
            "median_move_pct": round(statistics.median([abs(m) for m in dm]), 2) if dm else None,
        },
        "weekly": {
            "low": round(wlo, 2), "high": round(whi, 2), "pct": round(wpct, 2),
            "formula": "VIX / sqrt(52)",
            "hit_pct": round(wi / wtn * 100, 1) if wtn else None,
            "weeks_tested": wtn,
            "median_band_pct": round(statistics.median(ww), 2) if ww else None,
            "median_move_pct": round(statistics.median([abs(m) for m in wm]), 2) if wm else None,
        },
        "cautions": [
            "A range is not a direction. This says where Nifty will probably close, not which way.",
            "VIX is the market's own forecast of volatility, so the band is close to a definition "
            "rather than a discovery.",
            "VIX systematically runs above realised movement - option buyers pay for more movement "
            "than usually occurs. That is why the band holds less often than a normal model implies.",
            "No guarantee, and not a recommendation.",
            # THIS CAUTION EXISTS BECAUSE THE OLD COMPARISON WAS WRONG AND I REPEATED IT. The null
            # band was built at half the width of the VIX band, so it reported 47.5 per cent against
            # VIX's 79 and made VIX look like a discovery. With a band of the same width the null
            # gets 83.6 per cent, so VIX is slightly WORSE than a constant-width band, not better.
            # The 79 per cent is real; the comparison that made it interesting was not.
            "The 79 per cent is a real number and the comparison beside it is the honest one: a "
            "random band of the SAME width holds 83.6 per cent of sessions. So the VIX band does not "
            "beat a fixed band of its own size - it slightly trails it. What VIX tells you is that "
            "daily moves are usually small, and a constant band captures that just as well.",
        ],
    }

    if args.backtest or args.out:
        out["daily"]["random_band_hit_pct"] = null_rate(dw, dm)
        out["weekly"]["random_band_hit_pct"] = null_rate(ww, wm)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")
        return 0

    print(f"{asof}  Nifty {spot:,.2f}   VIX {vix:.2f}\n")
    print(f"TOMORROW   {dlo:,.0f} to {dhi:,.0f}   (+/- {dpct:.2f}%)")
    print(f"           sqrt(365) instead: {dlo365:,.0f} to {dhi365:,.0f}")
    print(f"           held on {di}/{dtn} sessions = {di / dtn * 100:.0f}%")
    print(f"WEEK       {wlo:,.0f} to {whi:,.0f}   (+/- {wpct:.2f}%)")
    print(f"           held on {wi}/{wtn} weeks = {wi / wtn * 100:.0f}%")
    if args.backtest:
        print(f"\nrandom band of the same width: "
              f"{out['daily'].get('random_band_hit_pct')}% daily, "
              f"{out['weekly'].get('random_band_hit_pct')}% weekly")
    print("\nA range is not a direction. Not a recommendation.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
