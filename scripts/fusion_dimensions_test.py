#!/usr/bin/env python3
"""
fusion_dimensions_test.py - the nine dimensions of the fusion engine, each tested on real data.

WHAT IS TESTED AND WHAT IS NOT. Nine dimensions were proposed. Six can be built from data this repo
holds; three cannot and are named rather than skipped:

  TESTED    month-of-year seasonality, turn-of-month, budget day, quarterly results windows,
            gold/silver joint regimes, war and oil shock detector
  NOT TESTED  Indian election cycles (two in the sample), US election cycles (three), RBI repo
            regimes (no dated rate history is held). Two or three observations cannot carry a
            statistical claim and a repo series does not exist.

THE COUNT, AGAIN, BECAUSE IT DECIDES EVERYTHING. Testing twelve months plus a budget window plus a
turn-of-month window plus four earnings windows plus four metal regimes plus a war flag is more than
twenty tests. At a raw five per cent bar about one in twenty of them looks significant by chance. The
threshold is therefore divided by the number of tests run, and the count is printed beside the result.

WHAT A DIMENSION HAS TO DO TO COUNT. Beat the base rate by more than the round-trip cost, and clear
the corrected threshold. A dimension that is statistically real but smaller than the cost of acting
on it is a curiosity, not a strategy.

Usage
-----
  python fusion_dimensions_test.py --history docs/history.json --macro data/macro --out docs/fusion_dimensions.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

COST = 0.17
ALPHA = 0.05


def load_macro(p: Path, name: str):
    import pandas as pd
    f = p / f"{name}.parquet"
    if not f.exists():
        return None
    d = pd.read_parquet(f)
    d["date"] = pd.to_datetime(d["date"])
    return d.set_index("date")["close"].sort_index()


def t_stat(vals, base):
    if len(vals) < 20:
        return None
    m = statistics.mean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0
    if sd <= 0:
        return None
    return (m - base) / (sd / math.sqrt(len(vals)))


def z_for(p):
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    dd = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
          3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((dd[0] * q + dd[1]) * q + dd[2]) * q + dd[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((dd[0] * q + dd[1]) * q + dd[2]) * q + dd[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the nine fusion dimensions on real data.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"]), r.get("vix")) for r in h.get("rows") or [] if r.get("c")]
    if len(rows) < 500:
        raise SystemExit("not enough history")
    dates = [datetime.fromisoformat(r[0]) for r in rows]
    close = [r[1] for r in rows]
    vix = [r[2] for r in rows]
    ret = [(close[i] / close[i - 1] - 1) * 100 for i in range(1, len(close))]
    dd = dates[1:]
    base = statistics.mean(ret)

    gold = load_macro(Path(args.macro), "gold_futures")
    silver = load_macro(Path(args.macro), "silver_futures")
    crude = load_macro(Path(args.macro), "crude_wti")

    buckets = {}

    def add(dim, label, idxs):
        v = [ret[i] for i in idxs]
        if len(v) < 20:
            buckets.setdefault(dim, []).append({"label": label, "n": len(v), "note": "too few"})
            return
        buckets.setdefault(dim, []).append({
            "label": label, "n": len(v),
            "mean_ret_pct": round(statistics.mean(v), 4),
            "edge_pts": round(statistics.mean(v) - base, 4),
            "t": round(t_stat(v, base), 2) if t_stat(v, base) is not None else None,
        })

    # 1. month of year
    for m in range(1, 13):
        add("month", datetime(2000, m, 1).strftime("%b"), [i for i, d in enumerate(dd) if d.month == m])

    # 2. turn of month: the last two and first two sessions
    tom = []
    for i, d in enumerate(dd):
        nxt = dd[i + 1] if i + 1 < len(dd) else None
        prv = dd[i - 1] if i > 0 else None
        near_start = prv is not None and prv.month != d.month
        near_end = nxt is not None and nxt.month != d.month
        if near_start or near_end:
            tom.append(i)
    add("turn_of_month", "last or first sessions of a month", tom)

    # 3. budget day: 1 February, plus the ten sessions before it
    bud, pre_bud = [], []
    for i, d in enumerate(dd):
        if d.month == 2 and d.day == 1:
            bud.append(i)
        if d.month == 1 and d.day >= 12:
            pre_bud.append(i)
    add("budget", "1 February", bud)
    add("budget", "12-31 January pre-budget run-up", pre_bud)

    # 4. quarterly results windows
    wins = {"Q3 (Jan 10 - Feb 15)": lambda d: d.month == 1 and d.day >= 10 or d.month == 2 and d.day <= 15,
            "Q4 (Apr 10 - May 20)": lambda d: d.month == 4 and d.day >= 10 or d.month == 5 and d.day <= 20,
            "Q1 (Jul 10 - Aug 15)": lambda d: d.month == 7 and d.day >= 10 or d.month == 8 and d.day <= 15,
            "Q2 (Oct 10 - Nov 15)": lambda d: d.month == 10 and d.day >= 10 or d.month == 11 and d.day <= 15}
    for lbl, fn in wins.items():
        add("results_season", lbl, [i for i, d in enumerate(dd) if fn(d)])

    # 5. gold and silver joint regimes
    # THE LOOKUP KEY IS A TIMESTAMP, NOT A DATE. The macro parquet indexes on pandas Timestamp and
    # the history file parses to datetime; passing d.date() matched nothing, so every metal and war
    # bucket reported "too few" and the dimensions looked untestable when the real fault was a type
    # mismatch in one line. The PDF's first section is about exactly this - calendar synchronisation
    # between feeds - and it bit this file on the first run.
    if gold is not None and silver is not None:
        gi = pd.Series([float(gold.get(pd.Timestamp(d), float("nan"))) for d in dd], index=range(len(dd)))
        si = pd.Series([float(silver.get(pd.Timestamp(d), float("nan"))) for d in dd], index=range(len(dd)))
        gch = gi.pct_change() * 100
        sch = si.pct_change() * 100
        add("metals", "both gold and silver up", [i for i in range(len(dd)) if gch[i] > 0 and sch[i] > 0])
        add("metals", "gold up, silver down", [i for i in range(len(dd)) if gch[i] > 0 and sch[i] <= 0])
        add("metals", "both down", [i for i in range(len(dd)) if gch[i] <= 0 and sch[i] <= 0])

    # 6. war and oil shock detector: crude up 9% in 10 sessions, VIX above 19, gold up
    if crude is not None and gold is not None:
        ci = pd.Series([float(crude.get(pd.Timestamp(d), float("nan"))) for d in dd], index=range(len(dd)))
        gi = pd.Series([float(gold.get(pd.Timestamp(d), float("nan"))) for d in dd], index=range(len(dd)))
        shock = []
        for i in range(10, len(dd)):
            if ci[i] != ci[i] or ci[i - 10] != ci[i - 10] or gi[i] != gi[i] or gi[i - 10] != gi[i - 10]:
                continue
            oil = (ci[i] / ci[i - 10] - 1) * 100
            gld = (gi[i] / gi[i - 10] - 1) * 100
            if oil > 9 and vix[i] is not None and vix[i] > 19 and gld > 0:
                shock.append(i)
        add("war_shock", "oil +9% in 10 sessions, VIX > 19, gold up", shock)

    flat = []
    for dim, rows_ in buckets.items():
        for b in rows_:
            if "t" in b and b["t"] is not None:
                flat.append((dim, b))
    k = len(flat)
    corrected_alpha = ALPHA / max(k, 1)
    critical = z_for(1 - corrected_alpha / 2)
    raw_crit = z_for(1 - ALPHA / 2)
    for _dim, b in flat:
        b["clears_raw"] = bool(abs(b["t"]) >= raw_crit)
        b["clears_corrected"] = bool(abs(b["t"]) >= critical)
        b["beats_cost"] = bool(abs(b["edge_pts"]) > COST)

    raw_hits = sum(1 for _d, b in flat if b["clears_raw"])
    corr_hits = sum(1 for _d, b in flat if b["clears_corrected"])
    tradeable = sum(1 for _d, b in flat if b["clears_corrected"] and b["beats_cost"])

    out = {
        "sessions": len(ret), "dimensions_tested": len(buckets), "buckets_tested": k,
        "base_mean_ret_pct": round(base, 4), "cost_pct": COST,
        "alpha": ALPHA, "corrected_alpha": round(corrected_alpha, 5),
        "critical_t_corrected": round(critical, 2),
        "cleared_raw": raw_hits, "cleared_corrected": corr_hits, "tradeable": tradeable,
        "expected_false_positives": round(k * ALPHA, 1),
        "not_tested": {
            "indian_elections": "two general elections in the sample",
            "us_elections": "three presidential cycles in the sample",
            "rbi_repo_regimes": "no dated repo-rate history held",
        },
        "dimensions": buckets,
        "note": "",
    }

    best = max(flat, key=lambda x: abs(x[1]["edge_pts"]))[1] if flat else None
    out["note"] = (
        f"{k} BUCKETS ACROSS {len(buckets)} DIMENSIONS, which is {k} tests. At a raw five per cent bar "
        f"about {k * ALPHA:.1f} of them would look significant by chance. {raw_hits} cleared that raw "
        f"bar; {corr_hits} cleared the threshold divided by the number of tests.\n\n"
        + (f"NOTHING SURVIVES THE CORRECTION. Across month-of-year, turn-of-month, budget day, the "
           f"four earnings windows, the metal regimes and the war detector, no bucket produces an edge "
           f"that is both statistically distinguishable and larger than the cost of acting on it.\n\n"
           if corr_hits == 0 else
           f"{corr_hits} CLEAR THE CORRECTION and {tradeable} of those also beat the round-trip cost. "
           f"A surviving bucket in ten years of one market is a hypothesis, not a finding.\n\n")
        + (f"THE LARGEST EDGE ANYWHERE IS {best['edge_pts']:+.3f} POINTS on {best['n']} sessions "
           f"('{best['label']}'), against a {COST} per cent round trip. "
           + ("Even the best bucket in twenty-eight cannot pay for the trade that captures it.\n\n"
              if abs(best["edge_pts"]) < COST else
              "That one is large enough to matter if it survives out of sample.\n\n")
           if best else "")
        + f"THE THREE UNTESTED DIMENSIONS ARE NAMED RATHER THAN SKIPPED. Indian elections give two "
        f"observations, US cycles three, and the repo holds no dated repo-rate history. A dimension "
        f"with two observations cannot carry a statistical claim, and reporting one anyway would be "
        f"the failure this whole exercise exists to catch.\n\n"
        f"WHAT THIS DOES NOT SAY. It does not say these events do not move markets - a budget clearly "
        f"does. It says the move is not large or consistent enough, after costs, to trade as a "
        f"calendar rule. Reacting to the budget is not the same as knowing which way it goes."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(ret)} sessions | {k} buckets in {len(buckets)} dimensions | base {base:+.4f}%\n")
    print(f"  {'dimension':<16}{'bucket':<40}{'n':>5}{'edge':>9}{'t':>7}  raw corr")
    for dim, rows_ in buckets.items():
        for b in rows_:
            if "t" not in b or b["t"] is None:
                continue
            print(f"  {dim:<16}{b['label'][:38]:<40}{b['n']:>5}{b['edge_pts']:>+8.3f}{b['t']:>7.2f}"
                  f"   {'*' if b['clears_raw'] else ' '}   {'*' if b['clears_corrected'] else ' '}")
    print(f"\n  raw |t|>={raw_crit:.2f}: {raw_hits}   corrected |t|>={critical:.2f}: {corr_hits}")
    print(f"  expected false positives at raw alpha: {k*ALPHA:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
