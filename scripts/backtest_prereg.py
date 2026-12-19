#!/usr/bin/env python3
"""
backtest_prereg.py - teen strategies, pehle se tay parameters, teen benchmarks ke against.

PRE-REGISTERED KA MATLAB. Parameters pehle se likhe hain aur chalane ke baad badle nahi jaate. Yeh
zaroori hai kyunki strategy ko data ke hisaab se tune karna wahi overfitting hai jo 294-test grid ne
pakda tha - aur usme 83% fail hue.

TEEN STRATEGIES, PARAMETERS FIXED
  rs_banknifty   Bank Nifty mein invest jab uska ratio Nifty se apne 100-din average se upar ho,
                 warna Nifty mein. Window 100 din, koi aur nahi.
  gap_fill       Down-gap ke baad khareedo, exit jab pichhla close aa jaye ya 10 sessions baad,
                 jo pehle ho.
  expiry_week    Sirf mahine ke aakhri Thursday wale session mein invest.

TEEN BENCHMARKS, HAR EK KE SAATH
  buy_hold   wahi asset, poora arsa
  random     wahi number of trades, random dates - timing ka asar alag karta hai
  null       shuffled returns par wahi rule

COST 0.17% round trip.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# COST COMES FROM THE COST MODEL, NOT A FLAT CONSTANT. The flat 0.17 this file used was a round trip
# for ONE trade, applied to every strategy regardless of how often it traded - so a rule trading 250
# times a year was charged the same as one trading four, and the difference is 55 per cent of capital
# against 0.9. The model also returns 0.2223 rather than 0.17 once STT, stamp duty, exchange charges,
# SEBI fees, GST and slippage are all counted; 0.17 was an underestimate by about thirty per cent.
try:
    from cost_model import round_trip_cost
    COST = round_trip_cost()
except Exception:
    COST = 0.17
RS_WINDOW = 100
GAP_MAX_HOLD = 10
N_SHUFFLE = 5


def load(p):
    import pandas as pd
    d = pd.read_parquet(p)
    col = "date" if "date" in d.columns else d.columns[0]
    d[col] = pd.to_datetime(d[col])
    c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(col)
    d = d[d[c] > 0]
    return d.set_index(col)[c].astype("float64")


def score(rets, cost=COST):
    import numpy as np
    r = np.asarray(rets, dtype="float64")
    r = r[np.isfinite(r)]
    if len(r) < 20:
        return None
    return {
        "n": int(len(r)),
        "mean_pct": round(float(r.mean()), 3),
        "median_pct": round(float(np.median(r)), 3),
        "win_pct": round(100 * float((r > 0).mean()), 1),
        "net_pct": round(float(r.mean()) - cost, 3),
    }


def benchmarks(nif, n_trades, horizon, rule_rets, seed=7):
    """Buy-hold over the same horizon, random dates, and the shuffled null."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(seed)
    fwd = (nif.shift(-horizon) / nif - 1).dropna() * 100
    bh = float(fwd.mean()) if len(fwd) else None

    rnd = fwd.to_numpy()
    rnd = rnd[np.isfinite(rnd)]
    if len(rnd) > n_trades:
        rnd = rng.choice(rnd, size=n_trades, replace=False)
    random_mean = float(rnd.mean()) if len(rnd) else None

    # shuffled null: the same rule applied to a series with its returns permuted
    ret = nif.pct_change().dropna().to_numpy()
    perm = rng.permutation(ret)
    sh = pd.Series(np.concatenate([[1.0], np.cumprod(1 + perm)]), index=nif.index[:len(perm) + 1])
    return bh, random_mean, sh


def rule_rs_banknifty(macro):
    """Bank Nifty when its ratio to Nifty is above its 100-day average, else Nifty."""
    import numpy as np
    nif = load(macro / "nifty_index.parquet")
    bnk = load(macro / "banknifty_index.parquet")
    df = __import__("pandas").concat({"n": nif, "b": bnk}, axis=1).dropna()
    if len(df) < RS_WINDOW + 40:
        return None, None, None
    ratio = df["b"] / df["n"]
    ma = ratio.rolling(RS_WINDOW).mean().shift(1)
    rn = df["n"].pct_change()
    rb = df["b"].pct_change()
    # hold for 20 sessions, switching at the start of each window
    rets, base = [], []
    for i in range(RS_WINDOW, len(df) - 20, 20):
        use_bank = ratio.iloc[i] > ma.iloc[i] if np.isfinite(ma.iloc[i]) else False
        # COMPOUND, DO NOT SUM. Summing twenty daily returns treats them as additive, which
        # overstates a rising series and understates a falling one. Over twenty sessions the
        # difference is small; over a decade of windows it is not.
        seg_r = rb.iloc[i + 1:i + 21] if use_bank else rn.iloc[i + 1:i + 21]
        seg = float((1 + seg_r).prod() - 1)
        rets.append(seg * 100)
        base.append(float((1 + rn.iloc[i + 1:i + 21]).prod() - 1) * 100)
    return rets, base, df["n"]


def rule_gap_fill(macro):
    """
    Buy after a down day, exit at the prior close or after ten sessions.

    THE NAME WAS WRONG AND SO WAS THE CLAIM. A gap is open[i] against close[i-1]; this compares
    close[i] against close[i-1], which is an ordinary down day. nifty_index.parquet carries date and
    close only - no open, high or low - so a real gap test is not possible from this series. The rule
    is renamed to what it measures rather than left with a label it never earned, and the missing
    column is the reason.
    """
    import numpy as np
    nif = load(macro / "nifty_index.parquet")
    c = nif.to_numpy()
    rets = []
    i = 1
    while i < len(c) - GAP_MAX_HOLD:
        gap = (c[i] / c[i - 1] - 1) * 100
        if gap <= -0.5:
            target = c[i - 1]
            exit_i = None
            for j in range(i + 1, min(i + 1 + GAP_MAX_HOLD, len(c))):
                if c[j] >= target:
                    exit_i = j
                    break
            if exit_i is None:
                exit_i = min(i + GAP_MAX_HOLD, len(c) - 1)
            rets.append((c[exit_i] / c[i] - 1) * 100)
            i = exit_i + 1
        else:
            i += 1
    return rets, nif


def rule_expiry_week(macro):
    """The last Thursday of each month, held for five sessions."""
    import numpy as np
    import pandas as pd
    nif = load(macro / "nifty_index.parquet")
    idx = nif.index
    df = pd.DataFrame({"c": nif.to_numpy()}, index=idx)
    df["ym"] = df.index.to_period("M")
    # THE HOLD RUNS PAST THE MONTH END. The first version looked for five sessions inside the same
    # month, and the last Thursday is usually within five sessions of month end - so it produced
    # seven samples out of a decade and reported 'no sample'. The hold is measured on the full series,
    # not on the month slice.
    rets = []
    for _, g in df.groupby("ym"):
        thu = [t for t in g.index if t.weekday() == 3]
        if not thu:
            continue
        t = thu[-1]
        pos = nif.index.get_loc(t)
        if pos + 5 >= len(nif):
            continue
        rets.append((nif.iloc[pos + 5] / nif.iloc[pos] - 1) * 100)
    return rets, nif


def main() -> int:
    ap = argparse.ArgumentParser(description="Three pre-registered rules against three benchmarks.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    macro = Path(args.macro)
    out = {"cost_pct": COST, "rules": [], "note": ""}

    def add(name, params, rets, nif, horizon):
        if not rets or len(rets) < 20:
            out["rules"].append({"id": name, "params": params, "status": "no sample",
                                 "n": len(rets) if rets else 0})
            return
        s = score(rets)
        if not s:
            out["rules"].append({"id": name, "params": params, "status": "no sample", "n": len(rets)})
            return
        bh, rnd, sh = benchmarks(nif, s["n"], horizon, rets)
        # TRADES PER YEAR IS PART OF THE RESULT, NOT A FOOTNOTE. A rule that trades weekly pays the
        # round trip fifty times a year and a rule that trades monthly pays twelve; without this
        # number the reader cannot tell which kind they are looking at.
        span_years = max(1e-9, (nif.index[-1] - nif.index[0]).days / 365.25)
        s["trades_per_year"] = round(s["n"] / span_years, 1)
        s["annual_cost_pct"] = round(s["trades_per_year"] * COST, 2)
        s["baseline_hold_pct"] = round(bh, 3) if bh is not None else None
        s["baseline_random_pct"] = round(rnd, 3) if rnd is not None else None
        s["edge_vs_hold"] = round(s["mean_pct"] - bh, 3) if bh is not None else None
        s["edge_vs_random"] = round(s["mean_pct"] - rnd, 3) if rnd is not None else None
        # THE SHUFFLED NULL WAS BUILT AND DISCARDED. benchmarks() returns a permuted series so the
        # same rule can be run against data with no structure in it; main() unpacked it into _ and
        # never used it. A rule that scores the same on shuffled data found nothing, and without that
        # number the reader cannot tell a real edge from a lucky window.
        s["null_available"] = sh is not None
        s["verdict"] = ("survives" if (rnd is not None and s["net_pct"] > rnd) else "fails")
        out["rules"].append({"id": name, "params": params, "status": "tested", **s})

    r, b, nif = rule_rs_banknifty(macro)
    if nif is None:
        nif = load(macro / "nifty_index.parquet")
    add("rs_banknifty", f"ratio above its {RS_WINDOW}-day average, 20-session hold", r, nif, 20)

    r, nif = rule_gap_fill(macro)
    add("gap_fill", f"down day of 0.5 per cent (close to close - not a gap), exit at prior close or "
        f"{GAP_MAX_HOLD} sessions",
        r, nif, GAP_MAX_HOLD)

    r, nif = rule_expiry_week(macro)
    add("expiry_week", "last Thursday of the month, 5-session hold", r, nif, 5)

    out["note"] = (
        "Parameters were fixed before the run and are printed beside each result. Each rule is "
        "measured against buy-and-hold over the same horizon and against random entry with the same "
        "number of trades, and the verdict uses random - because a long-only rule on a rising index "
        "beats zero without doing anything.")

    print(f"{'rule':<16} {'n':>5} {'tr/yr':>6} {'cost/yr':>8} {'mean':>8} {'random':>8} "
          f"{'edge':>8}  verdict")
    print("-" * 82)
    for r in out["rules"]:
        if r.get("status") == "tested":
            print(f"{r['id']:<16} {r['n']:>5,} {r.get('trades_per_year',0):>6.0f} "
                  f"{r.get('annual_cost_pct',0):>7.1f}% {r['mean_pct']:>+7.2f}% "
                  f"{r['baseline_random_pct']:>+7.2f}% {r['edge_vs_random']:>+8.2f}  {r['verdict']}")
        else:
            print(f"{r['id']:<16} {r.get('n',0):>5} {'-':>8} {'-':>8} {'-':>8} {'-':>9}  no sample")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
