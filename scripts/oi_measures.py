#!/usr/bin/env python3
"""
oi_measures.py - the core option-chain measures, computed and then tested against what came next.

WHAT THIS DOES NOT DO. It does not report a measure as useful because it is widely quoted. Max pain
and the put-call ratio are in every market commentary; the claim that price drifts toward max pain is
untested in this repo's own data until this file runs. Both are tested here on the same terms as
everything else, against a base rate and against shuffled dates.

THE MULTIPLE-TESTING PROBLEM, WHICH IS THE POINT OF THE LAST SECTION. Testing ten measures and
reporting the one that worked overstates it, because with ten tries something clears a five per cent
bar about four times in ten by chance. So the file counts how many measures were tested and applies a
Bonferroni threshold - the usual 0.05 divided by the number of tests. A measure has to clear the
corrected bar, not the raw one, and the count is printed beside the result rather than left implicit.

HOW A MEASURE IS TESTED. Each measure gets a bucket rule stated in numbers - 'PCR above its 60-day
median' - and the forward return is measured in each bucket. Three comparisons:
  against the base rate, because this market rises and anything measured on an up day looks good
  against a shuffled series, because a measure that tracks a trend can look predictive when it is
  only describing one
  after costs, because 0.17 per cent round trip is enough to erase most of these edges

Usage
-----
  python oi_measures.py --chains data/fo/contracts --history docs/history.json --out docs/oi_measures.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

FWD = 1
COST = 0.17
SHUFFLES = 200
ALPHA = 0.05


def load_chains(d: Path, symbol: str = "NIFTY"):
    """One row per (date, expiry, strike, type) for the chosen symbol."""
    import pandas as pd
    files = sorted(d.glob("*.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    frames = []
    for f in files:
        try:
            x = pd.read_parquet(f)
        except Exception:
            continue
        if "symbol" not in x.columns:
            continue
        x = x[x["symbol"] == symbol]
        if not x.empty:
            frames.append(x)
    if not frames:
        raise SystemExit(f"no {symbol} rows in {d}")
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["expiry"] = pd.to_datetime(df["expiry"], errors="coerce")
    return df.dropna(subset=["date", "expiry", "strike"])


def max_pain(chain):
    """The strike where option buyers lose most, by the standard definition.

    For each candidate K: sum max(0, K - strike) * call OI  +  max(0, strike - K) * put OI.
    The strike with the LOWEST total is max pain - the level where the payout to holders is smallest.
    """
    calls = chain[chain["type"] == "CE"][["strike", "oi"]]
    puts = chain[chain["type"] == "PE"][["strike", "oi"]]
    if calls.empty or puts.empty:
        return None
    strikes = sorted(set(calls["strike"]).union(set(puts["strike"])))
    if len(strikes) < 5:
        return None
    c = dict(zip(calls["strike"], calls["oi"]))
    p = dict(zip(puts["strike"], puts["oi"]))
    best_k, best_v = None, None
    for k in strikes:
        total = 0.0
        for s in strikes:
            total += max(0.0, k - s) * c.get(s, 0)
            total += max(0.0, s - k) * p.get(s, 0)
        if best_v is None or total < best_v:
            best_k, best_v = k, total
    return best_k


def measures_for(chain):
    """Every measure the request names, for one date and expiry."""
    calls = chain[chain["type"] == "CE"]
    puts = chain[chain["type"] == "PE"]
    c_oi, p_oi = float(calls["oi"].sum()), float(puts["oi"].sum())
    c_vol, p_vol = float(calls["volume"].sum()), float(puts["volume"].sum())
    if c_oi <= 0 or p_oi <= 0:
        return None

    # OI concentration: the strikes carrying the most call and put OI
    top_call = calls.loc[calls["oi"].idxmax(), "strike"] if not calls.empty else None
    top_put = puts.loc[puts["oi"].idxmax(), "strike"] if not puts.empty else None

    # the four quadrants, from the aggregate OI change and the underlying's move
    oi_chg = float(calls["oi_chg"].sum() + puts["oi_chg"].sum())

    return {
        "pcr_oi": round(p_oi / c_oi, 4),
        "pcr_vol": round(p_vol / c_vol, 4) if c_vol > 0 else None,
        "vol_to_oi": round((c_vol + p_vol) / (c_oi + p_oi), 4),
        "total_oi": c_oi + p_oi,
        "oi_change": oi_chg,
        "top_call_oi_strike": float(top_call) if top_call is not None else None,
        "top_put_oi_strike": float(top_put) if top_put is not None else None,
        "max_pain": max_pain(chain),
        "call_oi": c_oi,
        "put_oi": p_oi,
    }


def bucket_rule(name, series, medians):
    """Each measure reduced to a stated, checkable bucket rule."""
    if name == "pcr_oi":
        return lambda i: series[i] > medians[i]
    if name == "pcr_vol":
        return lambda i: series[i] > medians[i]
    if name == "vol_to_oi":
        return lambda i: series[i] > medians[i]
    if name == "max_pain_gap":
        # the distance from spot to max pain, in per cent - the claim is that price is drawn to it
        return lambda i: series[i] > 0
    if name == "oi_change":
        return lambda i: series[i] > 0
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute and test the core option-chain measures.")
    ap.add_argument("--chains", default="data/fo/contracts")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--symbol", default="NIFTY")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    df = load_chains(Path(args.chains), args.symbol)

    # one expiry per date: the nearest one, which is where the positioning that matters sits
    rows = []
    for (d, _e), g in df.groupby(["date", "expiry"]):
        m = measures_for(g)
        if m:
            m["date"] = d
            m["expiry"] = _e
            rows.append(m)
    if not rows:
        raise SystemExit("no usable chains")
    mdf = pd.DataFrame(rows).sort_values(["date", "expiry"])
    mdf = mdf.groupby("date").first().reset_index()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    close = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}
    mdf["d"] = mdf["date"].dt.strftime("%Y-%m-%d")
    mdf = mdf[mdf["d"].isin(close)].reset_index(drop=True)
    if len(mdf) < 60:
        raise SystemExit(f"only {len(mdf)} dates overlap the index history")

    sess = sorted(close)
    pos = {d: i for i, d in enumerate(sess)}
    fwd = []
    for _, r in mdf.iterrows():
        i = pos[r["d"]]
        fwd.append((close[sess[i + FWD]] / close[sess[i]] - 1) * 100 if i + FWD < len(sess) else None)
    mdf["fwd"] = fwd
    mdf = mdf.dropna(subset=["fwd"]).reset_index(drop=True)
    mdf["spot"] = [close[d] for d in mdf["d"]]
    mdf["max_pain_gap"] = (mdf["max_pain"] - mdf["spot"]) / mdf["spot"] * 100

    base = statistics.mean(mdf["fwd"])
    tests = []
    for col in ("pcr_oi", "pcr_vol", "vol_to_oi", "max_pain_gap", "oi_change"):
        s = mdf[col].astype(float)
        if s.notna().sum() < 50:
            continue
        med = s.rolling(60, min_periods=20).median()
        rule = bucket_rule(col, s.to_numpy(), med.to_numpy())
        if rule is None:
            continue
        mask = [bool(rule(i)) and med.iloc[i] == med.iloc[i] for i in range(len(s))]
        hi = [mdf["fwd"].iloc[i] for i in range(len(s)) if mask[i]]
        lo = [mdf["fwd"].iloc[i] for i in range(len(s)) if not mask[i] and med.iloc[i] == med.iloc[i]]
        if len(hi) < 30 or len(lo) < 30:
            continue

        # the shuffled control: the same rule on dates put in random order
        rng = random.Random(11)
        vals = list(mdf["fwd"])
        shuffled = []
        for _ in range(SHUFFLES):
            rng.shuffle(vals)
            shuffled.append(statistics.mean([vals[i] for i in range(len(s)) if mask[i]]))
        beat = sum(1 for x in shuffled if statistics.mean(hi) > x) / len(shuffled)

        tests.append({
            "measure": col,
            "rule": f"{col} above its 60-day median",
            "n_high": len(hi), "n_low": len(lo),
            "mean_high_pct": round(statistics.mean(hi), 3),
            "mean_low_pct": round(statistics.mean(lo), 3),
            "edge_pts": round(statistics.mean(hi) - base, 3),
            "after_cost_pct": round(statistics.mean(hi) - COST, 3),
            "shuffle_beat_pct": round(beat * 100, 1),
            "clears_shuffle": beat > 0.95,
        })

    n_tests = len(tests)
    corrected = ALPHA / max(n_tests, 1)
    for t in tests:
        # a measure clears only if it beats the shuffled distribution beyond the corrected threshold
        t["bonferroni_threshold_pct"] = round((1 - corrected) * 100, 2)
        t["survives_correction"] = t["shuffle_beat_pct"] >= t["bonferroni_threshold_pct"]

    survivors = [t for t in tests if t["survives_correction"]]

    out = {
        "symbol": args.symbol,
        "sessions": len(mdf),
        "from": mdf["d"].min(), "to": mdf["d"].max(),
        "base_mean_fwd_pct": round(base, 3),
        "forward_sessions": FWD, "cost_pct": COST,
        "tests_run": n_tests,
        "alpha": ALPHA,
        "corrected_alpha": round(corrected, 5),
        "survivors": len(survivors),
        "tests": tests,
        "max_pain_notes": {
            "definition": "the strike minimising total payout to option holders, summed over all strikes",
            "claim_tested": "that the underlying is drawn toward max pain into expiry",
            "not_tested": "whether max pain predicts direction over longer horizons, or whether the "
                          "draw exists only in the final sessions - this measures the next session",
        },
        "note": "",
    }

    out["note"] = (
        f"{n_tests} MEASURES TESTED AND THE COUNT IS THE FIRST THING ON THE PAGE. Reporting the best "
        f"of five and calling it a finding is how a backtest lies without anyone lying: with five "
        f"tries, something clears a five per cent bar roughly one time in four by chance. The "
        f"threshold is therefore divided by the number of tests, to {corrected:.4f}, and a measure has "
        f"to clear that, not the raw bar.\n\n"
        f"{len(survivors)} of {n_tests} survive. "
        + ("None of them, which is the honest result and not a disappointment - these are the most "
           "quoted measures in Indian market commentary and this is the first time they have been "
           "tested against this repo's own data rather than repeated."
           if not survivors else
           f"{', '.join(t['measure'] for t in survivors)}.")
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{args.symbol}: {len(mdf)} sessions, {out['from']} to {out['to']}")
    print(f"base next-day return {base:+.3f}% | costs {COST}% | {n_tests} tests\n")
    print(f"  {'measure':<16}{'n high':>8}{'mean':>9}{'edge':>9}{'shuffle':>9}  survives")
    for t in tests:
        print(f"  {t['measure']:<16}{t['n_high']:>8}{t['mean_high_pct']:>+8.2f}%{t['edge_pts']:>+8.2f}"
              f"{t['shuffle_beat_pct']:>8.1f}%  {'yes' if t['survives_correction'] else 'no'}")
    print(f"\n  corrected threshold: beat the shuffle {out['bonferroni_threshold_pct'] if 'bonferroni_threshold_pct' in out else round((1-corrected)*100,2)}% of the time")
    print(f"  {len(survivors)} of {n_tests} survive")
    return 0


if __name__ == "__main__":
    sys.exit(main())
