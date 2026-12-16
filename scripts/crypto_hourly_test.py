#!/usr/bin/env python3
"""
crypto_hourly_test.py - crypto ka 24/7 hona kaam karta hai ya nahi?

DO CLAIM, EK HI FILE MEIN.

1. HOURLY MOMENTUM. "Ek upar wala ghanta agle ghante ka signal hai." Crypto 24/7 chalta hai, toh
   yeh test sabse saaf hai - koi opening gap nahi, koi session break nahi.

2. WEEKEND. "Crypto hafte ke saat din chalta hai, toh weekend mein kuch alag hota hai" - ya ulta,
   "weekend mein liquidity kam hoti hai isliye woh bekar hai." Dono claims testable hain.

BASELINE KYUN ZAROORI. Crypto ka poora sample upar ki taraf jhuka hua hai. Agar har ghanta +0.02%
deta hai, toh "upar wale ghante ke baad +0.03%" ka matlab signal hai - aur "+0.03%" akela dekhne se
woh pata nahi chalta. Isliye har nateeja poore sample ke baseline ke saath aata hai.

COST. Crypto spot par ~0.10% per side (India ke exchanges par zyada). Round trip 0.20% se kam nahi,
toh hourly par woh har edge kha jata hai.

Usage
-----
  python crypto_hourly_test.py --parquet intraday_3600.parquet --out docs/crypto_hourly.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.20          # round trip, per cent
MIN_N = 500


def main() -> int:
    ap = argparse.ArgumentParser(description="Hourly momentum and the weekend effect in crypto.")
    ap.add_argument("--parquet", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    d = pd.read_parquet(p)
    d["datetime"] = pd.to_datetime(d["datetime"])
    d = d.dropna(subset=["close"])
    d = d[d["close"] > 0]
    d = d.sort_values(["coin", "datetime"])

    out = {"cost_pct": COST, "coins": {}, "note": ""}
    lines = []

    print(f"{'coin':<10} {'bars':>8} {'momentum':>10} {'base':>8} {'edge':>8} "
          f"{'weekend':>9} {'base':>8} {'edge':>8}")
    print("-" * 76)

    for coin, g in d.groupby("coin"):
        if len(g) < MIN_N:
            continue
        g = g.reset_index(drop=True)
        r = g["close"].pct_change() * 100
        r = r.dropna()
        if len(r) < MIN_N:
            continue

        # ---- 1. hourly momentum: does the previous hour's sign predict this hour's return? ----
        prev_up = (r.shift(1) > 0)
        after_up = r[prev_up & r.notna()]
        after_dn = r[(~prev_up) & r.notna()]
        base = float(r.mean())

        # ---- 2. weekend: Saturday and Sunday against the rest ----
        wd = g["datetime"].dt.day_of_week.to_numpy()[1:]
        is_wk = (wd >= 5)
        wk = r[is_wk]
        nonwk = r[~is_wk]

        rec = {"bars": int(len(r)), "baseline_mean_pct": round(base, 4)}
        if len(after_up) >= MIN_N and len(after_dn) >= MIN_N:
            au, ad = float(after_up.mean()), float(after_dn.mean())
            rec["momentum"] = {
                "after_up_n": int(len(after_up)), "after_up_mean_pct": round(au, 4),
                "after_down_n": int(len(after_dn)), "after_down_mean_pct": round(ad, 4),
                "spread_pts": round(au - ad, 4),
                "edge_vs_base_pts": round(au - base, 4),
                "net_after_cost_pct": round(au - base - COST, 4),
                "verdict": "survives" if au - base - COST > 0 else "fails",
            }
        if len(wk) >= MIN_N and len(nonwk) >= MIN_N:
            w, nw = float(wk.mean()), float(nonwk.mean())
            rec["weekend"] = {
                "weekend_n": int(len(wk)), "weekend_mean_pct": round(w, 4),
                "weekday_n": int(len(nonwk)), "weekday_mean_pct": round(nw, 4),
                "spread_pts": round(w - nw, 4),
                "net_after_cost_pct": round(w - nw - COST, 4),
                "verdict": "survives" if w - nw - COST > 0 else "fails",
            }
        out["coins"][coin] = rec

        m = rec.get("momentum", {})
        w2 = rec.get("weekend", {})
        print(f"{coin:<10} {len(r):>8,} "
              f"{m.get('after_up_mean_pct', 0):>9.4f}% {base:>7.4f}% "
              f"{m.get('edge_vs_base_pts', 0):>7.4f} "
              f"{w2.get('weekend_mean_pct', 0):>8.4f}% {base:>7.4f}% "
              f"{w2.get('spread_pts', 0):>7.4f}")

    # ---- the pooled answer, because ten coins are not ten independent tests ----
    def pool(key, field):
        vals = [c[key][field] for c in out["coins"].values() if key in c]
        return (round(float(np.mean(vals)), 4), len(vals)) if vals else (None, 0)

    mom_edge, n_mom = pool("momentum", "edge_vs_base_pts")
    wk_spread, n_wk = pool("weekend", "spread_pts")
    mom_pass = sum(1 for c in out["coins"].values()
                   if c.get("momentum", {}).get("verdict") == "survives")
    wk_pass = sum(1 for c in out["coins"].values()
                  if c.get("weekend", {}).get("verdict") == "survives")

    out["summary"] = {
        "momentum_mean_edge_pts": mom_edge,
        "momentum_coins": n_mom,
        "momentum_survived": mom_pass,
        "weekend_mean_spread_pts": wk_spread,
        "weekend_coins": n_wk,
        "weekend_survived": wk_pass,
    }

    lines.append(f"Hourly momentum: mean edge {mom_edge} points across {n_mom} coins, "
                 f"{mom_pass} survived the {COST} per cent round trip.")
    lines.append(f"Weekend: mean spread {wk_spread} points across {n_wk} coins, "
                 f"{wk_pass} survived.")

    print()
    for l in lines:
        print(l)

    out["note"] = (
        "Both tests compare against the coin's own mean hourly return rather than against zero, "
        "because crypto's whole sample drifts upward - a positive number alone says nothing. "
        f"Cost is {COST} per cent round trip, which is what an Indian exchange charges and more than "
        f"a global one. Ten coins are not ten independent tests: they move together, so a result that "
        f"survives on one and fails on nine is one result, not nine. " + " ".join(lines))

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
