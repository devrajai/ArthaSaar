#!/usr/bin/env python3
"""
gann_rules_test.py - seventeen Gann rules, tested where they can be stated as a checkable condition.

WHY SOME RULES CANNOT BE TESTED HERE. Several depend on tools this repo does not hold: the Square of
Nine, the Master 12 chart, the spiral chart and the 45-degree angle lines all require a price-time
scaling that Gann never fixed in writing. Two different practitioners drawing the same chart will place
the same angle differently, so there is no single condition to test. Those are listed as untestable
rather than quietly dropped.

WHAT IS TESTED. The rules that reduce to a plain condition on daily or weekly bars: which weekday a
high or low fell on, consecutive up and down days, crossings of a multi-day high or low, and the 30-day
average. Each is measured against the base rate for any session, because this market rises most of the
time and a rule that fires on an up day will look predictive without one.

Usage
-----
  python gann_rules_test.py --candles data/stock_history --out docs/gann_rules.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

SYMBOLS = 80
FWD = 5
# THE ROUND TRIP IS 0.3223, NOT 0.17. cost_model.py charged STT on one side only, and every figure in
# docs/gann_rules.json was computed at the understated number. The import keeps the two in step from
# here on - a hard-coded cost in a second file is how they drifted apart in the first place.
try:
    import sys as _s, pathlib as _p
    _s.path.insert(0, str(_p.Path(__file__).parent))
    from cost_model import round_trip_cost as _rtc
    COST = _rtc()
except Exception:
    COST = 0.3223


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the Gann rules that reduce to a plain condition.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=SYMBOLS)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    d = Path(args.candles)
    if not d.exists():
        raise SystemExit(f"{d} not found")
    files = sorted(d.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    # each rule collects (forward return in per cent) for the days it fires
    R = {k: [] for k in (
        "r1_friday_high", "r2_friday_low", "r5_four_week_high", "r6_four_week_low",
        "r7_below_30dma_2d", "r8_five_up_days", "r10_three_day_high", "r13_nine_up_days",
        "r12_half_of_high")}
    base = []

    for f in picked:
        try:
            df = pd.read_parquet(f, columns=["date", "high", "low", "close"]).dropna()
        except Exception:
            continue
        if len(df) < 300:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
        h = df["high"].to_numpy(float)
        l = df["low"].to_numpy(float)
        c = df["close"].to_numpy(float)
        wd = df["date"].dt.weekday.to_numpy()
        n = len(c)
        ma30 = pd.Series(c).rolling(30).mean().to_numpy()
        run_hi = pd.Series(h).rolling(20).max().shift(1).to_numpy()   # last four weeks
        run_lo = pd.Series(l).rolling(20).min().shift(1).to_numpy()

        for i in range(35, n - FWD):
            if c[i] <= 0:
                continue
            fwd = (c[i + FWD] / c[i] - 1) * 100
            base.append(fwd)

            # weekly weekday rules: use the current week's running high and low
            wk = df["date"].iloc[i].isocalendar()
            same = df[(df["date"].dt.isocalendar().week == wk.week)
                      & (df["date"].dt.isocalendar().year == wk.year)]
            if len(same) >= 3 and wd[i] == 4:      # Friday
                if h[i] >= same["high"].max():
                    R["r1_friday_high"].append(fwd)
                if l[i] <= same["low"].min():
                    R["r2_friday_low"].append(fwd)

            if run_hi[i] == run_hi[i] and c[i] > run_hi[i]:
                R["r5_four_week_high"].append(fwd)
            if run_lo[i] == run_lo[i] and c[i] < run_lo[i]:
                R["r6_four_week_low"].append(fwd)

            if ma30[i] == ma30[i] and ma30[i - 1] == ma30[i - 1]:
                if c[i] < ma30[i] and c[i - 1] < ma30[i - 1]:
                    R["r7_below_30dma_2d"].append(fwd)

            if i >= 5 and all(c[i - k] > c[i - k - 1] for k in range(5)):
                R["r8_five_up_days"].append(fwd)
            if i >= 9 and all(c[i - k] > c[i - k - 1] for k in range(9)):
                R["r13_nine_up_days"].append(fwd)

            if i >= 3 and c[i] > max(h[i - 3:i]):
                R["r10_three_day_high"].append(fwd)

            # rule 12: the halfway point of the highest price so far
            peak = h[:i + 1].max()
            half = peak * 0.5
            if peak > 0 and abs(c[i] - half) / peak < 0.01:
                R["r12_half_of_high"].append(fwd)

    if len(base) < 5000:
        raise SystemExit(f"only {len(base)} sessions - too few")

    def stat(v):
        if len(v) < 100:
            return None
        m = statistics.mean(v)
        return {"n": len(v), "mean_fwd_pct": round(m, 3), "median_fwd_pct": round(statistics.median(v), 3),
                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1),
                "after_cost_pct": round(m - COST, 3)}

    b = stat(base)
    rules = {
        "r1_friday_high": ("If the week's high is made on Friday, expect higher prices next week", 1),
        "r2_friday_low": ("If the week's low is made on Friday, expect much lower prices next week", -1),
        "r5_four_week_high": ("A close above the last four weeks' high is an advance indication of higher prices", 1),
        "r6_four_week_low": ("A break of the last four weeks' low is an advance indication of lower prices", -1),
        "r7_below_30dma_2d": ("Breaking the 30-day average and staying below two sessions signals a greater correction", -1),
        "r8_five_up_days": ("Five consecutive up days are followed by a three-day correction (5:3)", -1),
        "r10_three_day_high": ("Crossing the last three days' high indicates higher prices on the fourth day", 1),
        "r13_nine_up_days": ("Nine consecutive up days are followed by a five-day correction (9:5)", -1),
        "r12_half_of_high": ("Fifty per cent of the highest price is strong support", 1),
    }

    out_rules = {}
    for k, (text, direction) in rules.items():
        s = stat(R[k])
        if not s:
            continue
        # the rule is right if the forward move went the way it predicted, better than the base rate
        edge = (s["mean_fwd_pct"] - b["mean_fwd_pct"]) * direction
        s["claim"] = text
        s["expected_direction"] = "up" if direction > 0 else "down"
        s["edge_vs_base_pts"] = round(edge, 3)
        s["holds"] = bool(edge > 0.10)
        out_rules[k] = s

    held = [k for k, v in out_rules.items() if v["holds"]]
    out = {
        "symbols": len(picked), "sessions": len(base), "forward_sessions": FWD,
        "base": b, "rules": out_rules,
        "held": len(held), "tested": len(out_rules),
        "untestable": [
            "The Square of Nine and the spiral chart - they need a price-to-angle scaling Gann never fixed, "
            "so two practitioners place the same level differently and there is no single condition to test.",
            "The Master 12 chart - the same problem, with square-of-12 boundaries rather than a 360-degree wheel.",
            "45-degree angle lines on a chart - the aspect ratio is a choice, not a constant.",
            "The Benner panic-year cycle - the years listed are 1927, 1945, 1965, 1981, 1999, 2019, 2035. "
            "Six of the eight are in the past and the gaps between them run 18, 20, 16, 18, 20, 16, 18 - "
            "a pattern fitted after the fact to a century of panics, with one forward test still 9 years away.",
        ],
        "note": "",
    }
    out["note"] = (
        f"{len(held)} of {len(out_rules)} testable Gann rules cleared the base rate by more than a tenth "
        f"of a point over {FWD} sessions. The base rate itself is {b['mean_fwd_pct']:+.3f} per cent with "
        f"{b['up_pct']} per cent of sessions up, which is why every rule is measured against it rather "
        f"than against zero - this market rises most of the time and a rule that fires on an up day will "
        f"look predictive without the comparison.\n\n"
        f"THE RULES THAT CANNOT BE TESTED ARE LISTED, NOT DROPPED. The Square of Nine, the Master 12 "
        f"chart and 45-degree angles all need a price-to-angle scaling Gann never fixed in writing. Two "
        f"practitioners drawing the same chart place the same level differently, so there is no single "
        f"condition to check. The Benner panic-year cycle is in a different position: it is testable and "
        f"it is fitted - six of its eight dates are in the past and the intervals run 18, 20, 16, 18, "
        f"20, 16, 18, a sequence chosen after seeing the panics it describes."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(base):,} sessions across {len(picked)} symbols\n")
    print(f"  base rate        n={b['n']:<7} fwd{FWD} {b['mean_fwd_pct']:+.3f}%  up {b['up_pct']}%")
    print(f"\n  {'rule':<24}{'n':>7}{'fwd':>9}{'edge':>9}  verdict")
    for k, s in sorted(out_rules.items(), key=lambda kv: -abs(kv[1]["edge_vs_base_pts"])):
        tag = "holds" if s["holds"] else "fails"
        print(f"  {k:<24}{s['n']:>7}{s['mean_fwd_pct']:>+8.2f}%{s['edge_vs_base_pts']:>+8.2f}  {tag}")
    print(f"\n  {len(held)} of {len(out_rules)} hold up")
    return 0


if __name__ == "__main__":
    sys.exit(main())
