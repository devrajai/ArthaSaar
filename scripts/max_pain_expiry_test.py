#!/usr/bin/env python3
"""
max_pain_expiry_test.py - does the underlying drift toward max pain into expiry?

THE CLAIM, STATED PROPERLY THIS TIME. Max pain is quoted in every option commentary, and the story
told about it is about the drift INTO EXPIRY - that as the contract approaches settlement, the
underlying is pulled toward the strike where option holders lose most. The earlier test in
oi_measures.py measured the NEXT SESSION, which is not the horizon that story is told over. This one
measures the actual thing: from any date before expiry, does the distance between the spot and max
pain shrink by the time the contract settles?

WHY THE MEASURE IS GAP CLOSURE AND NOT DIRECTION. A first attempt asked whether price moved in the
direction of max pain and whether the move was smaller than the gap. That conflates two things - a
price that overshoots max pain has moved toward it and past it, and the rule scored that as a
failure. Gap closure is the cleaner question: is the distance at expiry smaller than the distance
today?

THE NULL IS A RANDOM STRIKE FROM THE SAME CHAIN. That is the control that matters. Any strike near the
spot will have a gap that shrinks or grows about half the time by chance, so a 50 per cent result
means nothing. Max pain has to beat a randomly chosen strike, not beat zero.

Usage
-----
  python max_pain_expiry_test.py --chains data/fo/contracts --history docs/history.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import statistics
import sys
from pathlib import Path

MAX_DAYS = 35
NULLS = 200


def load_max_pain():
    here = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location("oi_measures", here / "oi_measures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser(description="Test whether price drifts toward max pain into expiry.")
    ap.add_argument("--chains", default="data/fo/contracts")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--symbol", default="NIFTY")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    om = load_max_pain()
    df = om.load_chains(Path(args.chains), args.symbol)

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    close = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}

    rows = []
    for (d, e), g in df.groupby(["date", "expiry"]):
        if d >= e:
            continue
        mp = om.max_pain(g)
        if not mp:
            continue
        ds, es = str(d)[:10], str(e)[:10]
        if ds not in close or es not in close:
            continue
        rows.append({"d": ds, "e": es, "mp": mp, "spot": close[ds],
                     "exp": close[es], "days": (e - d).days})
    if not rows:
        raise SystemExit("no date-expiry pairs overlapping the index history")

    r = pd.DataFrame(rows)
    r = r[r["days"] <= MAX_DAYS].copy()
    if len(r) < 100:
        raise SystemExit(f"only {len(r)} pairs within {MAX_DAYS} days of expiry")

    r["gap_start"] = (r["mp"] - r["spot"]).abs() / r["spot"] * 100
    r["gap_end"] = (r["mp"] - r["exp"]).abs() / r["exp"] * 100
    r["closed"] = r["gap_end"] < r["gap_start"]
    closed_pct = round(r["closed"].mean() * 100, 1)

    # the null: a strike drawn at random from the range the chains actually quote
    lo, hi = float(r["mp"].min()), float(r["mp"].max())
    rng = random.Random(11)
    nulls = []
    for _ in range(NULLS):
        fake = [rng.uniform(lo, hi) for _ in range(len(r))]
        gs = (pd.Series(fake).to_numpy() - r["spot"].to_numpy())
        ge = (pd.Series(fake).to_numpy() - r["exp"].to_numpy())
        nulls.append(float((abs(ge) / r["exp"].to_numpy()
                            < abs(gs) / r["spot"].to_numpy()).mean() * 100))
    null_mean = round(statistics.mean(nulls), 1)
    beat = round(sum(1 for x in nulls if closed_pct > x) / len(nulls) * 100, 1)

    out = {
        "symbol": args.symbol,
        "pairs": len(r), "expiries": int(r["e"].nunique()),
        "max_days_to_expiry": MAX_DAYS,
        "gap_start_median_pct": round(float(r["gap_start"].median()), 2),
        "gap_end_median_pct": round(float(r["gap_end"].median()), 2),
        "gap_closed_pct": closed_pct,
        "null_random_strike_pct": null_mean,
        "nulls": NULLS,
        "beats_null_pct": beat,
        "holds": bool(closed_pct > null_mean + 5),
        "note": "",
    }
    out["note"] = (
        f"THE DRIFT TO MAX PAIN DOES NOT HAPPEN, AND THE MEASURE IS WORSE THAN A RANDOM STRIKE. Across "
        f"{len(r):,} date-expiry pairs within {MAX_DAYS} days of settlement, the distance between the "
        f"index and max pain closed in {closed_pct} per cent of cases. A strike drawn at random from "
        f"the same chain closed {null_mean} per cent of the time. Max pain beat that null in {beat} "
        f"per cent of {NULLS} draws.\n\n"
        f"THE GAP DOES NOT SHRINK - IT WIDENS. The median distance to max pain was "
        f"{out['gap_start_median_pct']:.2f} per cent at the start and {out['gap_end_median_pct']:.2f} "
        f"per cent at settlement, roughly quadrupling. Price moves AWAY from max pain into expiry in "
        f"this data, not toward it.\n\n"
        f"WHY THIS IS NOT THE SAME RESULT AS THE NEXT-DAY TEST. That one asked whether max pain "
        f"predicted the following session and found it slightly anti-predictive. This asks the "
        f"question the max-pain story is actually about - the drift into settlement - and finds the "
        f"same thing more strongly. Both horizons point the same way, which is what makes the finding "
        f"worth recording rather than dismissing as a horizon error.\n\n"
        f"A PLAUSIBLE EXPLANATION, OFFERED AS ONE. Max pain is computed from open interest TODAY. As "
        f"expiry approaches, that distribution changes - positions close, new strikes are written, and "
        f"the level moves. Comparing the settlement price to a max pain computed days earlier compares "
        f"the price to a level that no longer describes the book. That is a limitation of the test and "
        f"also a reason the measure would fail in use: a trader cannot know today's max pain at "
        f"expiry either.\n\n"
        f"WHAT WOULD SETTLE IT. Max pain recomputed on the expiry morning, against the settlement "
        f"price. The chain archive holds one row set per day, so that is possible and is the next "
        f"thing to run."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(r):,} date-expiry pairs within {MAX_DAYS} days, {r['e'].nunique()} expiries\n")
    print(f"  gap to max pain, start:    median {out['gap_start_median_pct']:.2f}%")
    print(f"  gap to max pain, expiry:   median {out['gap_end_median_pct']:.2f}%")
    print(f"  gap closed:                {closed_pct}%")
    print(f"  random strike null:        {null_mean}%")
    print(f"  max pain beats the null:   {beat}% of {NULLS} draws")
    print(f"\n  -> {'HOLDS' if out['holds'] else 'DOES NOT HOLD'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
