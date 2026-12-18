#!/usr/bin/env python3
"""
strategy_grid.py - ek saath chalees claims, ek-ek nahi.

KYUN YEH. Pichhle kuch hafton mein maine ek-ek claim test kiya: volume spike, candle reversal, VWAP,
crypto momentum, weekend, US open. Har baar ek script, ek jawab. Usme do dikkat hain: dheema hai, aur
jo claim main test karna bhool gaya woh kabhi test nahi hua.

YEH GRID KYA KARTA HAI. Har asset par signal families ka poora grid chalata hai, har horizon par, aur
HAR nateeja likhta hai - pass ho ya fail. Jo fail hue woh bhi file mein hain, kyunki chuni hui list
jhooth bolti hai: sirf jeetne wale dikhana wohi survivorship hai jise yeh repo pehle se naap chuka hai.

GRID
  assets   Nifty, Gold, NiftyBEES, aur stocks ka basket
  signals  momentum (5/20/60 din), mean reversion (20 din se neeche), volatility regime (kam/zyada),
           day-of-week (Mon-Fri)
  horizons 5, 20, 60 sessions
  cost     0.17% round trip

HAR ROW BASELINE KE SAATH. "Momentum ke baad +0.4%" akela kuch nahi kehta jab poora sample +0.5% de
raha ho. Edge = signal ke baad ka mean minus poora sample ka mean.

Usage
-----
  python strategy_grid.py --macro data/macro --etf data/etf --out docs/strategy_grid.json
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
HORIZONS = (5, 20, 60)
MIN_N = 200


def load_series(path: Path, max_move_pct=25.0, max_daily_std=8.0):
    """
    A SINGLE BAD PRICE POISONS EVERY FORWARD RETURN THAT SPANS IT. GOLDBEES carries a close of 0.3355
    on 2019-12-19 between neighbours at 33.65, and 131.12 on 2026-01-30 against a series that runs
    22.8 to 103. Those three points produce returns of +9900 and -99 per cent, and every 5, 20 and
    60-day window covering them inherits the distortion - which is how the grid first reported a
    twelve-point Friday effect on a gold ETF.

    The repo has met this before: an overnight mutual fund printed a 67 per cent five-year CAGR and a
    35 per cent ceiling had to be added. This is the same rule applied one level down, at the bar.

    A move beyond the threshold is treated as a bad print and the bar is dropped, not the series.
    """
    import numpy as np
    import pandas as pd

    d = pd.read_parquet(path)
    d["date"] = pd.to_datetime(d["date"])
    col = "close"
    d = d.dropna(subset=[col]).sort_values("date")
    d = d[d[col] > 0].reset_index(drop=True)
    if len(d) < 50:
        return d["date"].to_numpy(), d[col].to_numpy("float64")

    # REPEAT UNTIL STABLE. Dropping one bad print can leave the next one extreme against its new
    # neighbour, so a single pass is not enough. Three passes is enough for every series here.
    for _ in range(3):
        r = d[col].pct_change() * 100
        bad = (r.abs() > max_move_pct).fillna(False)
        if not bad.any():
            break
        d = d[~bad].reset_index(drop=True)

    # A SERIES THAT IS STILL WILD AFTER CLEANING IS NOT CLEAN. GOLDBEES kept a 191 per cent daily
    # standard deviation after both bad prints were removed, which no gold ETF has ever had - so
    # something structural is wrong with the file and every result built on it would be fiction.
    # Excluded rather than reported.
    r = d[col].pct_change() * 100
    if len(r.dropna()) > 100 and float(r.std()) > max_daily_std:
        raise ValueError(f"daily std {r.std():.1f}% after cleaning - series excluded")

    return d["date"].to_numpy(), d[col].to_numpy("float64")


def signals_for(c, v=None):
    """Return {name: boolean mask aligned to bars} for every signal family."""
    import numpy as np
    import pandas as pd

    s = pd.Series(c)
    out = {}

    # momentum: trailing return over N days above zero
    for n in (5, 20, 60):
        past = s.pct_change(n).to_numpy()
        out[f"momentum_{n}d"] = np.isfinite(past) & (past > 0)

    # mean reversion: price below its 20-day average
    ma20 = s.rolling(20).mean().shift(1).to_numpy()
    out["below_20dma"] = np.isfinite(ma20) & (c < ma20)

    # volatility regime: realised 20-day vol in the bottom or top third of its own history
    r = s.pct_change()
    vol = r.rolling(20).std().shift(1).to_numpy()
    fin = np.isfinite(vol)
    if fin.sum() > 200:
        lo = np.nanpercentile(vol[fin], 33)
        hi = np.nanpercentile(vol[fin], 67)
        out["low_vol"] = fin & (vol <= lo)
        out["high_vol"] = fin & (vol >= hi)

    return out


def day_signals(dates):
    import numpy as np
    import pandas as pd
    dow = pd.to_datetime(dates).day_of_week.to_numpy()
    out = {}
    for i, name in enumerate(("mon", "tue", "wed", "thu", "fri")):
        out[f"day_{name}"] = (np.asarray(dow) == i)
    return out


def collect_asset(dates, c):
    """Return {signal: {horizon: (forward_returns_masked, all_forward_returns)}} for pooling."""
    import numpy as np

    sigs = signals_for(c)
    sigs.update(day_signals(dates))
    out = {}
    for h in HORIZONS:
        if len(c) <= h + MIN_N:
            continue
        fwd = (c[h:] / c[:-h] - 1) * 100
        for name, mask in sigs.items():
            m = mask[:-h]
            if m.sum() < 50:
                continue
            # SUMS AND COUNTS, NOT ARRAYS. Holding every symbol's forward-return vector for every
            # signal and horizon ran the sandbox out of memory at 308,836 elements per key - and the
            # mean is all that is needed downstream, so the arrays were never worth keeping.
            got = fwd[m]
            out.setdefault(name, {})[h] = (
                float(np.nansum(got)), int(np.isfinite(got).sum()),
                float(np.nansum(fwd)), int(np.isfinite(fwd).sum()),
            )
    return out


def rows_from_pool(label, pool, min_n=MIN_N):
    """
    A BASKET IS ONE TEST, NOT ONE TEST PER SYMBOL. Reporting each stock separately put the most
    volatile symbol at the top of the table with a 48-point 'edge' that was drift over the sample,
    not a signal - and 152 symbols times 33 checks is 5,000 rows where a handful of micro caps decide
    the ranking. Pooling the forward returns first makes the basket one observation.
    """
    import numpy as np

    rows = []
    for name, by_h in pool.items():
        for h, agg in by_h.items():
            ms, mc, bs, bc = agg
            if mc < min_n or bc == 0:
                continue
            base = bs / bc
            mean = ms / mc
            edge = mean - base
            rows.append({
                "asset": label, "signal": name, "horizon": h,
                "n": int(mc),
                "mean_pct": round(mean, 4),
                "baseline_pct": round(base, 4),
                "edge_pts": round(edge, 4),
                "net_after_cost_pct": round(edge - COST, 4),
                "win_pct": None,
                "verdict": "survives" if edge - COST > 0 else "fails",
            })
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Run a grid of claims across every asset held here.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--etf", default="data/etf")
    ap.add_argument("--out", default="")
    ap.add_argument("--stocks", type=int, default=300,
                    help="how many stocks from data/stock_history to include")
    args = ap.parse_args()

    import pandas as pd

    macro = Path(args.macro)
    rows = []
    used = []

    TARGETS = [
        ("Nifty 50", macro / "nifty_index.parquet"),
        ("Gold (COMEX)", macro / "gold_futures.parquet"),
        ("Silver (COMEX)", macro / "silver_futures.parquet"),
        ("Bitcoin", macro / "bitcoin.parquet"),
        ("USD/INR", macro / "usd_inr.parquet"),
        ("Nifty Midcap 50", macro / "nifty_midcap50.parquet"),
        ("NiftyBEES", Path(args.etf) / "NIFTYBEES_NS.parquet"),
        ("GoldBees", Path(args.etf) / "GOLDBEES_NS.parquet"),
    ]
    for label, p in TARGETS:
        if not p.exists():
            continue
        try:
            d, c = load_series(p)
            if len(c) < 400:
                continue
            pool = collect_asset(d, c)
            r = rows_from_pool(label, pool)
            rows.extend(r)
            used.append((label, len(c), len(r)))
            print(f"  {label:<18} {len(c):>5} bars  {len(r):>3} tests")
        except Exception as e:
            print(f"  {label:<18} FAIL {str(e)[:40]}")

    # a basket of stocks, so the grid is not only indices
    hist = Path("data/stock_history")
    if hist.exists() and args.stocks:
        files = sorted(hist.glob("*.parquet"))[: args.stocks]
        basket, done = {}, 0
        for f in files:
            try:
                d, c = load_series(f)
                if len(c) < 500:
                    continue
                for name, by_h in collect_asset(d, c).items():
                    for h, agg in by_h.items():
                        b = basket.setdefault(name, {}).setdefault(h, [0.0, 0, 0.0, 0])
                        for i in range(4):
                            b[i] += agg[i]
                done += 1
            except Exception:
                pass
        if done:
            pooled = {n: {h: tuple(v) for h, v in by_h.items()} for n, by_h in basket.items()}
            r = rows_from_pool(f"stocks ({done} symbols)", pooled)
            rows.extend(r)
            used.append((f"stocks ({done} symbols)", 0, len(r)))
            print(f"  {'stocks basket':<18} {done:>5} symbols  {len(r):>3} tests (pooled)")

    if not rows:
        print("koi test nahi chala")
        return 1

    df = pd.DataFrame(rows)
    surv = df[df["verdict"] == "survives"]
    out = {
        "cost_pct": COST,
        "tests_run": int(len(df)),
        "survived": int(len(surv)),
        "survive_pct": round(100 * len(surv) / len(df), 1),
        "assets": [{"name": a, "bars": b, "tests": t} for a, b, t in used],
        "by_signal": (df.groupby("signal")
                      .agg(tests=("verdict", "size"),
                           survived=("verdict", lambda s: int((s == "survives").sum())),
                           mean_edge=("edge_pts", "mean"))
                      .round(3).reset_index().to_dict(orient="records")),
        "best": surv.sort_values("edge_pts", ascending=False).head(15).to_dict(orient="records"),
        "worst": df.sort_values("edge_pts").head(10).to_dict(orient="records"),
        "all": df.sort_values("edge_pts", ascending=False).to_dict(orient="records"),
        "note": (
            f"{len(df)} claims across {len(used)} assets, every one compared with its own baseline and "
            f"net of a {COST} per cent round trip. {len(surv)} survived. The failures are in the file "
            f"too - a list of only the winners is the survivorship this repo already measured at minus "
            f"15.3 per cent for stocks that left the Nifty."),
    }

    print(f"\n{len(df)} tests, {len(surv)} survived ({out['survive_pct']}%)")
    print(f"\n{'signal':<16} {'tests':>6} {'survived':>9} {'mean edge':>10}")
    print("-" * 46)
    for s in sorted(out["by_signal"], key=lambda x: -x["survived"]):
        print(f"{s['signal']:<16} {s['tests']:>6} {s['survived']:>9} {s['mean_edge']:>+10.3f}")

    if len(surv):
        print(f"\nbest survivors:")
        for r in out["best"][:6]:
            print(f"  {r['asset']:<16} {r['signal']:<14} {r['horizon']:>3}d "
                  f"edge {r['edge_pts']:>+7.3f} net {r['net_after_cost_pct']:>+7.3f} n={r['n']:,}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
