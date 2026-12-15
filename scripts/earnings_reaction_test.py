#!/usr/bin/env python3
"""
earnings_reaction_test.py - result announcement ke baad stock kya karta hai?

SAWAAL. 74,883 result announcements, 2019-2024. Har ek ke baad stock kya karta hai - aur kya woh
reaction aage badhta hai ya palat jata hai?

EK DETAIL JO SAB KUCH BADAL DETI HAI: ANNOUNCEMENT KA TIME. NSE ka timestamp batata hai ki filing
kab broadcast hui. Agar 15:30 ke baad hui, toh us din ka close us information ko reflect nahi karta -
reaction agle din shuru hota hai. Isliye har event ka "day 0" alag hota hai: market hours mein
announce hua to wahi din, warna agla session. Yeh cheez ignore karna ek look-ahead bug hai jo har
earnings study mein milta hai.

TEEN TEST:
  1. Result ke din ka move (day 0) - normal din se alag hai?
  2. Uske baad 5 aur 20 session - continuation ya reversal?
  3. Gap ke hisaab se - bada gap up ke baad kya hota hai?

Usage
-----
  python earnings_reaction_test.py --results data/nse/result_dates.csv \
      --parquet data/nse/delivery.parquet --out docs/earnings_reaction.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.17
MARKET_CLOSE = (15, 30)


def main() -> int:
    ap = argparse.ArgumentParser(description="What happens after a result announcement?")
    ap.add_argument("--results", default="data/nse/result_dates.csv")
    ap.add_argument("--parquet", default="data/nse/delivery.parquet")
    ap.add_argument("--out", default="")
    ap.add_argument("--max-events", type=int, default=0)
    ap.add_argument("--actions", default="", help="splits and bonuses CSV")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    rp = Path(args.results)
    if not rp.exists():
        raise SystemExit(f"{rp} nahi mila")

    ev = pd.read_csv(rp)
    ev["ts"] = pd.to_datetime(ev["date"], errors="coerce")
    ev = ev.dropna(subset=["ts", "symbol"])
    ev["symbol"] = ev["symbol"].astype(str).str.upper()
    print(f"announcements: {len(ev):,} | symbols: {ev['symbol'].nunique():,}")
    print(f"range: {ev['ts'].min().date()} to {ev['ts'].max().date()}")

    # after-close announcements react the next session
    late = (ev["ts"].dt.hour > MARKET_CLOSE[0]) | (
        (ev["ts"].dt.hour == MARKET_CLOSE[0]) & (ev["ts"].dt.minute >= MARKET_CLOSE[1]))
    ev["after_close"] = late
    print(f"after-close announcements: {int(late.sum()):,} ({100*late.mean():.1f}%)")

    # one event per symbol per day - duplicates are the same filing
    ev = ev.assign(day=ev["ts"].dt.normalize())
    ev = ev.drop_duplicates(["symbol", "day"])
    print(f"unique symbol-days: {len(ev):,}\n")

    # SPLITS AND BONUSES MUST BE REMOVED FROM THE RETURNS. The first run of this test gave a day-0
    # mean of +5.03 per cent against a median of -0.80, with 430 events moving more than 90 per cent
    # and a 99.9th percentile of +1052. Those are not earnings reactions, they are unadjusted
    # corporate actions: a 10-for-1 split looks like a 90 per cent fall.
    actions = {}
    ap_path = Path(args.actions) if args.actions else Path("ca_full.csv")
    if ap_path.exists():
        ca = pd.read_csv(ap_path)
        ca["ex_date"] = pd.to_datetime(ca["ex_date"], errors="coerce")
        ca = ca.dropna(subset=["ex_date"])
        for sym, g in ca.groupby("symbol"):
            actions[str(sym).upper()] = list(zip(
                g["ex_date"].to_numpy().astype("datetime64[D]").astype("int32"),
                g["factor"].astype(float).tolist()))
        print(f"corporate actions loaded: {len(ca):,} for {len(actions):,} symbols")
    else:
        print("no corporate actions file - returns will NOT be adjusted for splits")

    def adj_factor(sym, lo, hi):
        """Combined factor for every split/bonus of this symbol inside the window."""
        f = 1.0
        for day, fac in actions.get(sym, ()):
            if lo < day <= hi:
                f *= fac
        return f

    want = set(ev["symbol"])
    pf = pqmod.ParquetFile(args.parquet)
    per = {}
    for batch in pf.iter_batches(batch_size=400_000, columns=["date", "symbol", "close"]):
        b = batch.to_pandas()
        b = b.dropna(subset=["close"])
        b = b[b["close"] > 0]
        if b.empty:
            continue
        b["symbol"] = b["symbol"].astype(str).str.upper()
        m = b["symbol"].isin(want)
        if not m.any():
            continue
        b = b[m]
        # BOOLEAN MASKS, NOT groupby. A groupby on every 400,000-row batch builds index arrays
        # that need more memory than this sandbox has - it died allocating 2.6 MB. Masks and numpy
        # arrays for the two columns we actually need cost a fraction of that.
        syms = b["symbol"].to_numpy()
        day = b["date"].to_numpy().astype("datetime64[D]").astype("int32")
        cl = b["close"].to_numpy(dtype="float32")
        for s in np.unique(syms):
            mm = syms == s
            per.setdefault(s, []).append((day[mm], cl[mm]))

    print(f"symbols with prices: {len(per):,} of {len(want):,}")

    # build the event table
    rows = []
    for s, parts in per.items():
        d = np.concatenate([x[0] for x in parts])
        c = np.concatenate([x[1] for x in parts]).astype("float64")
        o = np.argsort(d, kind="stable")
        d, c = d[o], c[o]
        if len(c) < 60:
            continue
        e = ev[ev["symbol"] == s]
        if e.empty:
            continue
        for _, r in e.iterrows():
            day = np.datetime64(r["ts"].date()).astype("datetime64[D]").astype("int32")
            idx = int(np.searchsorted(d, day))
            # after-close or a non-trading day -> the next session is day 0
            if r["after_close"] and idx < len(d) and d[idx] == day:
                idx += 1
            if idx <= 0 or idx >= len(c) - 21:
                continue
            # divide the raw ratio by the split factor so a 10-for-1 looks flat, not -90%
            k0 = adj_factor(s, int(d[idx - 1]), int(d[idx]))
            k5 = adj_factor(s, int(d[idx]), int(d[idx + 5]))
            k20 = adj_factor(s, int(d[idx]), int(d[idx + 20]))
            r0 = ((c[idx] / c[idx - 1]) / k0 - 1) * 100
            f5 = ((c[idx + 5] / c[idx]) / k5 - 1) * 100
            f20 = ((c[idx + 20] / c[idx]) / k20 - 1) * 100
            rows.append({"symbol": s, "day0": r0, "f5": f5, "f20": f20,
                         "after_close": bool(r["after_close"]),
                         "adjusted": k0 != 1.0 or k5 != 1.0 or k20 != 1.0})
        per[s] = None

    if not rows:
        print("\nkoi event match nahi hua")
        return 1

    df = pd.DataFrame(rows)
    print(f"matched events: {len(df):,}\n")

    n_adj = int(df["adjusted"].sum()) if "adjusted" in df.columns else 0
    print(f"events adjusted for a split or bonus: {n_adj:,} ({100*n_adj/max(len(df),1):.1f}%)")
    out = {"events": len(df), "adjusted_events": n_adj, "horizons": {}, "note": ""}
    lines = []

    # 1. the day-0 move itself, with the untrimmed figure shown beside the trimmed one so the
    #    outlier problem is visible rather than hidden by the choice of statistic
    raw_mean = float(df["day0"].mean())
    trim = df[df["day0"].abs() <= 50]
    m0 = float(trim["day0"].mean())
    out["day0"] = {
        "raw_n": int(len(df)), "raw_mean_pct": round(raw_mean, 3),
        "trimmed_n": int(len(trim)), "trimmed_mean_pct": round(m0, 3),
        "trimmed_median_pct": round(float(trim["day0"].median()), 3),
        "trimmed_up_pct": round(100 * float((trim["day0"] > 0).mean()), 1),
        "excluded_outliers": int(len(df) - len(trim)),
    }
    lines.append(f"DAY 0: raw mean {raw_mean:+.3f}% (outliers in), trimmed mean {m0:+.3f}% "
                 f"median {trim['day0'].median():+.3f}% up {100*(trim['day0']>0).mean():.1f}%")
    df = trim

    # 2. continuation vs reversal, split by the sign of day 0
    up = df[df["day0"] > 0]
    dn = df[df["day0"] < 0]
    for h, col in (("5d", "f5"), ("20d", "f20")):
        u = float(up[col].mean()); dd = float(dn[col].mean())
        spread = u - dd
        out["horizons"][h] = {
            "after_up_day0_n": int(len(up)), "after_up_mean_pct": round(u, 3),
            "after_down_day0_n": int(len(dn)), "after_down_mean_pct": round(dd, 3),
            "spread_pts": round(spread, 3),
            "net_after_cost_pct": round(spread - COST, 3),
            "verdict": "continuation" if spread > COST else
                       "reversal" if spread < -COST else "no edge",
        }
        lines.append(f"{h}: after an up day {u:+.3f}% | after a down day {dd:+.3f}% | "
                     f"spread {spread:+.3f} pts | net {spread-COST:+.3f}% -> "
                     f"{out['horizons'][h]['verdict']}")

    # 3. big gap-ups
    big = df[df["day0"] > 5]
    if len(big) > 200:
        out["big_gap_up"] = {
            "n": int(len(big)),
            "f5_mean_pct": round(float(big["f5"].mean()), 3),
            "f20_mean_pct": round(float(big["f20"].mean()), 3),
            "f5_median_pct": round(float(big["f5"].median()), 3),
            "negative_f20_pct": round(100 * float((big["f20"] < 0).mean()), 1),
        }
        lines.append(f"GAP UP over 5%: n={len(big):,} | next 5d {big['f5'].mean():+.3f}% | "
                     f"next 20d {big['f20'].mean():+.3f}% | "
                     f"{100*(big['f20']<0).mean():.1f}% negative over 20d")

    # 4. after-close vs intraday announcements
    ac = df[df["after_close"]]
    ic = df[~df["after_close"]]
    if len(ac) > 200 and len(ic) > 200:
        out["timing"] = {
            "after_close_n": int(len(ac)), "after_close_day0_pct": round(float(ac["day0"].mean()), 3),
            "intraday_n": int(len(ic)), "intraday_day0_pct": round(float(ic["day0"].mean()), 3),
        }
        lines.append(f"TIMING: after-close announcements move {ac['day0'].mean():+.3f}% on day 0, "
                     f"intraday ones {ic['day0'].mean():+.3f}%")

    print("\n".join(lines))
    out["note"] = " ".join(lines)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
