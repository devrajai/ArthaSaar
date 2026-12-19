#!/usr/bin/env python3
"""
gann_so9_test.py - Gann Square of 9 levels, tested against random angles.

CLAIM. Gann's Square of 9 turns a swing pivot into a ladder of support and resistance levels. Price
is said to react where it lands on that ladder. The angles are 45, 90, 180, 270 and 360 degrees.

THE ONLY TEST THAT MATTERS. A level drawn on a chart will be "hit" often, because prices are
continuous and any fixed level gets crossed eventually. The question is not whether price reacted at
the Gann level - it is whether it reacted there more often than at an arbitrary level the same
distance away. So every Gann angle is paired with a prime-shifted angle, and both are scored the same
way on the same pivots.

IF THE TWO ARE THE SAME, THE GEOMETRY IS DECORATION. That is a real finding and it gets published.

CAUSALITY. A swing pivot is not knowable on the day it happens - it is only a pivot once price has
moved away from it. Pivots are confirmed here with a look-forward of CONFIRM bars, and the level can
only be tested from the bar after confirmation. Testing from the pivot bar itself would use the future.

Usage
-----
  python gann_so9_test.py --out docs/gann_so9.json
  python gann_so9_test.py --self-test
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

ANGLES = (45, 90, 180, 270, 360)
# Prime shifts, so the null levels are not multiples of the Gann angles and cannot coincide with them.
NULL_SHIFTS = (17, 23, 29, 31, 37)
CONFIRM = 10          # bars either side before a pivot counts as confirmed
REACT_WINDOW = 5      # sessions in which a touch must produce a reaction
REACT_PCT = 0.004     # a reaction is a move of 0.4 per cent away from the level
COST = 0.3223


def so9(p0, degrees):
    """Gann Square of 9: one 180-degree step adds 1 to the square root of the price."""
    return (math.sqrt(p0) + degrees / 180.0) ** 2


def find_pivots(closes, confirm=CONFIRM):
    """
    Swing highs and lows, confirmed only after `confirm` bars have passed.

    Returns (index, kind, price, confirmed_at). The caller may only use a pivot from confirmed_at.
    """
    out = []
    n = len(closes)
    for i in range(confirm, n - confirm):
        win = closes[i - confirm:i + confirm + 1]
        c = closes[i]
        if c >= max(win):
            out.append((i, "high", c, i + confirm))
        elif c <= min(win):
            out.append((i, "low", c, i + confirm))
    return out


def reacted(closes, start, level, window=REACT_WINDOW, pct=REACT_PCT):
    """
    Did price touch the level within `window` bars and then move `pct` away from it?

    A touch is the level falling inside the bar's range. With closes only, a touch is a close within
    pct of the level - which is a weaker test, and the file says so rather than implying OHLC.
    """
    n = len(closes)
    for j in range(start, min(start + window, n)):
        if abs(closes[j] - level) / level <= pct:
            # the reaction is measured over the same window, after the touch
            for k in range(j + 1, min(j + window + 1, n)):
                move = (closes[k] - level) / level
                if abs(move) >= pct:
                    return True
            return False
    return False


def run(closes, pivots, shifts):
    """Score every angle, Gann and shifted, identically."""
    hits = {a: 0 for a in shifts}
    tries = {a: 0 for a in shifts}
    n = len(closes)

    for (_i, _kind, price, confirmed_at) in pivots:
        if confirmed_at + REACT_WINDOW + 1 >= n:
            continue
        for a in shifts:
            for sign in (-1, 1):
                level = so9(price, sign * a)
                if level <= 0:
                    continue
                tries[a] += 1
                if reacted(closes, confirmed_at + 1, level):
                    hits[a] += 1
    return hits, tries


def main() -> int:
    ap = argparse.ArgumentParser(description="Gann Square of 9 against random angles.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        # the formula is the one thing that must be exactly right
        assert abs(so9(10000, 180) - 10201.0) < 0.01, so9(10000, 180)
        assert abs(so9(10000, -180) - 9801.0) < 0.01, so9(10000, -180)
        assert so9(10000, 360) > so9(10000, 180)
        print("self-test PASS: square of 9 formula")
        return 0

    h = Path(args.history)
    if not h.exists():
        print(f"{h} not found")
        return 1
    d = json.loads(h.read_text(encoding="utf-8"))
    rows = d.get("rows") or []
    closes = [float(r["c"]) for r in rows if r.get("c")]
    dates = [r.get("d") for r in rows if r.get("c")]
    if len(closes) < 300:
        print(f"only {len(closes)} closes - not enough")
        return 1

    pivots = find_pivots(closes)
    g_hits, g_tries = run(closes, pivots, ANGLES)
    n_hits, n_tries = run(closes, pivots, NULL_SHIFTS)

    gh, gt = sum(g_hits.values()), sum(g_tries.values())
    nh, nt = sum(n_hits.values()), sum(n_tries.values())
    gr = 100 * gh / max(1, gt)
    nr = 100 * nh / max(1, nt)

    # a two-proportion z test: is the difference bigger than chance would produce?
    p = (gh + nh) / max(1, gt + nt)
    se = math.sqrt(p * (1 - p) * (1 / max(1, gt) + 1 / max(1, nt))) if gt and nt else 0
    z = ((gh / max(1, gt)) - (nh / max(1, nt))) / se if se else 0

    out = {
        "as_of": dates[-1] if dates else None,
        "sessions": len(closes),
        "pivots": len(pivots),
        "confirm_bars": CONFIRM,
        "react_window": REACT_WINDOW,
        "react_pct": REACT_PCT,
        "gann": {"hits": gh, "tries": gt, "rate_pct": round(gr, 2)},
        "random": {"hits": nh, "tries": nt, "rate_pct": round(nr, 2),
                   "shifts": list(NULL_SHIFTS)},
        "difference_pts": round(gr - nr, 2),
        "z": round(z, 2),
        "by_angle": {str(a): {"rate_pct": round(100 * g_hits[a] / max(1, g_tries[a]), 2),
                              "n": g_tries[a]} for a in ANGLES},
        "verdict": ("indistinguishable from random" if abs(z) < 2 else
                    ("Gann angles react more often" if z > 0 else "random angles react more often")),
        "what": ("Every confirmed swing pivot, its Square of 9 levels at five angles, and the same "
                 "number of levels at prime-shifted angles. Both scored by whether price touched the "
                 "level and then moved away from it within five sessions."),
        "note": ("A level drawn anywhere gets touched, because prices move. The comparison is the "
                 "finding, not the hit rate. With closes only, a touch is a close within 0.4 per cent "
                 "of the level - a weaker test than high and low would allow, and it applies equally "
                 "to both sides."),
    }

    print(f"{len(closes):,} sessions | {len(pivots)} confirmed pivots")
    print(f"  Gann angles    {gh:>5}/{gt:<5} = {gr:>5.2f}%")
    print(f"  random angles  {nh:>5}/{nt:<5} = {nr:>5.2f}%")
    print(f"  difference     {gr - nr:+.2f} pts   z = {z:+.2f}")
    print(f"  verdict: {out['verdict']}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
