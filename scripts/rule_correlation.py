#!/usr/bin/env python3
"""
rule_correlation.py - jo rules survive karte hain, woh ek saath fire karte hain ya alag?

SAWAAL JO KOI NAHI POOCHHTA. Chaar rules survive karte hain: 22, 25, 26, 27. Site unhe chaar alag
cheezein dikhati hai. Par agar chaaron ek hi hafte fire karte hain, woh chaar rules nahi - woh ek rule
hai chaar naam ke saath, aur portfolio mein unhe jodne ka koi fayda nahi.

DO METRIC
  signal_overlap   kitne percent windows mein dono ne ek saath signal diya
  return_corr      unke window returns ka correlation

OVERLAP SE ZYADA CORRELATION MATTERS. Do rules alag-alag fire kar sakte hain par wahi return de sakte
hain - agar dono momentum hain, toh alag signal bhi ek hi tarah kamate hain. Correlation woh pakadta
hai, overlap nahi.

Usage
-----
  python rule_correlation.py --out docs/rule_correlation.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load(p):
    import pandas as pd
    d = pd.read_parquet(p)
    col = "date" if "date" in d.columns else d.columns[0]
    d[col] = pd.to_datetime(d[col])
    c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(col)
    d = d[d[c] > 0]
    return d.set_index(col)[c].astype("float64")


def build_rules(macro):
    """The four that survived, each as a window-indexed return series."""
    import numpy as np
    import pandas as pd

    out = {}
    HOLD = 20

    # 22 cross-index relative value
    try:
        a = load(macro / "nifty_index.parquet")
        b = load(macro / "banknifty_index.parquet")
        r = (a / b).dropna()
        z = (r - r.rolling(60).mean()) / r.rolling(60).std()
        rv, zv = r.to_numpy(), z.to_numpy()
        idx = [i for i in range(60, len(rv) - HOLD) if np.isfinite(zv[i]) and abs(zv[i]) > 2]
        vals = [-np.sign(zv[i]) * (rv[i + HOLD] / rv[i] - 1) * 100 for i in idx]
        out["22 cross-index pair"] = pd.Series(vals, index=r.index[idx])
    except Exception:
        pass

    # 25 turn of the month
    try:
        s = load(macro / "nifty_index.parquet")
        c = s.to_numpy()
        idx = []
        for i in range(1, len(s) - 3):
            if s.index[i].month != s.index[i + 1].month:
                idx.append(i)
        vals = [(c[i + 3] / c[i] - 1) * 100 for i in idx]
        out["25 turn of month"] = pd.Series(vals, index=s.index[idx])
    except Exception:
        pass

    # 26 crude Donchian
    try:
        s = load(macro / "crude_wti.parquet")
        c = s.to_numpy()
        hi = pd.Series(c).rolling(20).max().shift(1).to_numpy()
        idx = [i for i in range(20, len(c) - HOLD)
               if np.isfinite(hi[i]) and c[i] > hi[i]]
        vals = [(c[i + HOLD] / c[i] - 1) * 100 for i in idx]
        out["26 crude breakout"] = pd.Series(vals, index=s.index[idx])
    except Exception:
        pass

    # 27 gold-silver ratio
    try:
        g = load(macro / "gold_futures.parquet")
        si = load(macro / "silver_futures.parquet")
        r = (g / si).dropna()
        z = (r - r.rolling(60).mean()) / r.rolling(60).std()
        rv, zv = r.to_numpy(), z.to_numpy()
        idx = [i for i in range(60, len(rv) - HOLD) if np.isfinite(zv[i]) and zv[i] > 2]
        vals = [(rv[i + HOLD] / rv[i] - 1) * 100 for i in idx]
        out["27 gold-silver ratio"] = pd.Series(vals, index=r.index[idx])
    except Exception:
        pass

    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Do the surviving rules fire together or separately?")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    rules = build_rules(Path(args.macro))
    if len(rules) < 2:
        print(f"only {len(rules)} rules built - need at least two to compare")
        return 1

    names = list(rules)
    # overlap on signal dates
    overlap = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            da, db = rules[a].index, rules[b].index
            common = da.intersection(db)
            n_common = len(common)
            n_union = len(da.union(db))
            overlap[f"{a} | {b}"] = {
                "same_day_pct": round(100 * n_common / max(1, n_union), 1),
                "common_days": int(n_common),
            }

    # correlation of returns on the calendar, where both have a value
    frame = pd.DataFrame({k: v for k, v in rules.items()})
    corr = frame.corr(min_periods=5)
    corr_out = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = corr.loc[a, b]
            corr_out[f"{a} | {b}"] = round(float(v), 3) if np.isfinite(v) else None

    # POSITIVE CORRELATION IS THE PROBLEM, NOT NEGATIVE. The first version flagged any pair above 0.5
    # in absolute terms and called it "one bet", which put a pair at -0.61 in the same bucket as one
    # at +0.61. Those are opposites: +0.61 means two rules earning the same thing, -0.61 means they
    # move against each other and offset. A negative pair is a hedge, and calling it redundant is
    # exactly backwards.
    high = [k for k, v in corr_out.items() if v is not None and v > 0.5]
    hedges = [k for k, v in corr_out.items() if v is not None and v < -0.5]
    out = {
        "rules": names,
        "counts": {k: int(len(v)) for k, v in rules.items()},
        "overlap": overlap,
        "correlation": corr_out,
        "high_correlation_pairs": high,
        "hedge_pairs": hedges,
        "what": ("Whether the rules that survived are actually different rules. Overlap counts signal "
                 "dates in common; correlation compares their window returns."),
        "note": ("Correlation matters more than overlap. Two rules can fire on different days and "
                 "still earn the same thing - if both are momentum, the signal dates differ and the "
                 "returns do not. A pair above +0.5 is one bet with two names and adding the second "
                 "diversifies nothing. A pair below -0.5 is the opposite: the two offset each other, "
                 "which is a hedge rather than a redundancy, and the two should not be described the "
                 "same way."),
    }

    print(f"{len(names)} rules")
    for k, v in out["counts"].items():
        print(f"  {k:<26} {v:>4} signals")
    print(f"\n{'pair':<50} {'corr':>7} {'same-day':>9}")
    print("-" * 70)
    for k in corr_out:
        c = corr_out[k]
        o = overlap[k]["same_day_pct"]
        print(f"{k:<50} {(f'{c:+.2f}' if c is not None else 'n/a'):>7} {o:>8.1f}%")
    if high:
        print(f"\n{len(high)} pair(s) above +0.5 - one bet with two names, not two rules:")
        for k in high:
            print(f"  {k}  {corr_out[k]:+.2f}")
    if hedges:
        print(f"\n{len(hedges)} pair(s) below -0.5 - these offset each other, which is a hedge:")
        for k in hedges:
            print(f"  {k}  {corr_out[k]:+.2f}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
