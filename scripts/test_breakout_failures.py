#!/usr/bin/env python3
"""
test_breakout_failures.py - "80% of breakouts fail" sach hai kya?

CLAIM. Ek teaching series mein saaf kaha gaya: "80% of breakouts fail", khaas kar jab breakout se
pehle 5-6 lagatar ek hi rang ke candles ka V-shape rally ho (early buyers profit book karte hain aur
stop-loss hunt hota hai).

YEH TEST. Do buckets, dono par ek hi rule.
  A  breakout jiske pehle 5+ lagatar up candles (V-shape) - claim kehta hai yahan fail zyada honge
  B  breakout jo tight consolidation base se aaya - claim kehta hai yahan fail kam honge

FAIL ka matlab: breakout ke baad HOLD sessions mein price entry se neeche band hua. Yeh ek definition
hai, aur main use saaf likh raha hoon - "fail" ka koi ek matlab nahi hota, aur chunna padta hai.

COST. 0.3223 round trip, STT dono taraf.

Usage
-----
  python test_breakout_failures.py --out docs/breakout_test.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.3223
HOLD = 10
LOOKBACK = 20          # the breakout is a 20-day high
V_RUN = 5              # consecutive up candles that make it a V-shape


def load(p):
    import pandas as pd
    d = pd.read_parquet(p)
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["close"]).sort_values("date")
    return d.set_index("date")["close"].astype("float64")


def find_breakouts(c):
    """
    Every 20-day high, split by what came before it. Returns two lists of (index, forward return).
    """
    import numpy as np
    n = len(c)
    v, base = [], []
    hi = c.rolling(LOOKBACK).max().shift(1)

    for i in range(LOOKBACK + V_RUN, n - HOLD):
        if not np.isfinite(hi.iloc[i]) or c.iloc[i] <= hi.iloc[i]:
            continue
        up_run = 0
        for j in range(i, max(i - 8, 0), -1):
            if c.iloc[j] > c.iloc[j - 1]:
                up_run += 1
            else:
                break
        fwd = float((c.iloc[i + HOLD] / c.iloc[i] - 1) * 100)

        # tight base: the twenty sessions before the breakout moved less than 4 per cent end to end
        window = c.iloc[i - LOOKBACK:i]
        tight = float((window.max() / window.min() - 1) * 100) < 4.0

        if up_run >= V_RUN:
            v.append({"i": i, "fwd": fwd, "run": up_run})
        elif tight:
            base.append({"i": i, "fwd": fwd, "run": up_run})
    return v, base


def summarise(rows):
    import numpy as np
    if len(rows) < 20:
        return None
    f = np.array([r["fwd"] for r in rows])
    net = f - COST
    return {
        "n": int(len(f)),
        "fail_pct": round(100 * float((net < 0).mean()), 1),
        "mean_net_pct": round(float(net.mean()), 3),
        "median_net_pct": round(float(np.median(net)), 3),
        "worst_pct": round(float(net.min()), 2),
        "best_pct": round(float(net.max()), 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Do 80 per cent of breakouts fail?")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np

    series = {
        "Nifty 50": "nifty_index",
        "Bank Nifty": "banknifty_index",
        "Nifty Midcap 50": "nifty_midcap50",
        "Nifty 500": "nifty500",
        "Crude WTI": "crude_wti",
        "Bitcoin": "bitcoin",
    }

    out = {"hold_sessions": HOLD, "lookback": LOOKBACK, "v_run": V_RUN,
           "cost": COST, "indices": {}, "what": "", "note": ""}

    for label, fname in series.items():
        p = Path(args.macro) / f"{fname}.parquet"
        if not p.exists():
            continue
        try:
            c = load(p)
        except Exception:
            continue
        v, base = find_breakouts(c)
        sv, sb = summarise(v), summarise(base)
        if not sv and not sb:
            continue
        out["indices"][label] = {"v_shape": sv, "tight_base": sb, "span": [str(c.index[0].date()), str(c.index[-1].date())]}

    # the claim, tested where there is enough data
    v_all = [d["v_shape"]["fail_pct"] for d in out["indices"].values() if d.get("v_shape")]
    b_all = [d["tight_base"]["fail_pct"] for d in out["indices"].values() if d.get("tight_base")]
    out["claim"] = {
        "stated": "80 per cent of breakouts fail, worse after a five-candle run",
        "v_shape_mean_fail_pct": round(float(np.mean(v_all)), 1) if v_all else None,
        "tight_base_mean_fail_pct": round(float(np.mean(b_all)), 1) if b_all else None,
        "v_shape_series": len(v_all),
        "tight_base_series": len(b_all),
    }
    if v_all:
        out["claim"]["verdict"] = (
            "the 80 per cent figure is high" if np.mean(v_all) < 70 else
            "consistent with the claim")

    out["what"] = ("Every twenty-day high in six series, split by what preceded it: five or more "
                   "consecutive up candles, or a tight base. Fail means the price closed below the "
                   "breakout level ten sessions later, net of the round trip.")
    out["note"] = ("Fail is a definition, not a fact. A breakout that closed below entry after ten "
                   "sessions failed this test; a trader with a wider stop or a longer horizon would "
                   "call some of those winners. The number is comparable across the two buckets and "
                   "should not be read as 'the trade lost money'.")

    print(f"{'series':<18} {'V-shape n':>10} {'fail':>6} {'tight n':>8} {'fail':>6}")
    print("-" * 54)
    for k, d in out["indices"].items():
        sv, sb = d.get("v_shape"), d.get("tight_base")
        print(f"{k:<18} {(sv['n'] if sv else 0):>10} "
              f"{(str(sv['fail_pct'])+'%' if sv else '-'):>6} "
              f"{(sb['n'] if sb else 0):>8} "
              f"{(str(sb['fail_pct'])+'%' if sb else '-'):>6}")
    c = out["claim"]
    print(f"\nclaim: {c['stated']}")
    print(f"  V-shape breakouts fail:   {c['v_shape_mean_fail_pct']}%")
    print(f"  tight-base breakouts fail: {c['tight_base_mean_fail_pct']}%")
    if c.get("verdict"):
        print(f"  verdict: {c['verdict']}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
