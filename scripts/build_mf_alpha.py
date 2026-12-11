#!/usr/bin/env python3
"""
build_mf_alpha.py - beta, alpha and drawdown for every fund with enough NAV history.

THE QUESTION THIS ANSWERS. A fund returning 14 per cent a year sounds good until you notice the index
returned 15. Alpha is the return left after the market's part is taken out - it is the number that
separates a manager from a beta exposure with a fee attached.

WHY CONSISTENCY MATTERS MORE THAN THE RANK. Ranking funds by ten-year alpha puts whoever had one good
year at the top. So this also computes alpha over rolling three-year windows and reports the share of
those windows where it was positive. A fund with a 3 per cent alpha in one window and minus 2 in the
next has no alpha; it has a style that was in favour once.

WHAT IT DOES NOT DO. It does not rank funds as good or bad, does not recommend one, and does not
account for exit loads, expense ratios or the tax difference between fund categories. Every figure is
arithmetic on published NAV.

Usage
-----
  python build_mf_alpha.py --nav data/mf_nav/nav_history.parquet --out docs/mf_alpha.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

BENCH_FILE = "docs/history.json"     # Nifty closes, used as the market leg
MIN_POINTS = 500                     # about two years of sessions
ROLL_YEARS = 3


def load_nifty():
    try:
        d = json.loads(Path(BENCH_FILE).read_text())
    except Exception:
        return {}
    out = {}
    for r in d.get("rows") or []:
        c = r.get("c")
        if c:
            out[str(r["d"])[:10]] = float(c)
    return out


def stats(fund_navs, bench, min_points=MIN_POINTS):
    """Beta, alpha, Sharpe and max drawdown from aligned NAV and index levels."""
    dates = sorted(set(fund_navs) & set(bench))
    if len(dates) < min_points:
        return None
    f = [fund_navs[d] for d in dates]
    m = [bench[d] for d in dates]
    rf = [x for x in f if x > 0]
    rm = [x for x in m if x > 0]
    if len(rf) < min_points or len(rm) < min_points:
        return None

    fr = [math.log(f[i] / f[i - 1]) for i in range(1, len(f)) if f[i - 1] > 0 and f[i] > 0]
    mr = [math.log(m[i] / m[i - 1]) for i in range(1, len(m)) if m[i - 1] > 0 and m[i] > 0]
    n = min(len(fr), len(mr))
    if n < min_points - 1:
        return None
    fr, mr = fr[:n], mr[:n]

    mf, mm = statistics.mean(fr), statistics.mean(mr)
    cov = sum((fr[i] - mf) * (mr[i] - mm) for i in range(n)) / (n - 1)
    var = sum((x - mm) ** 2 for x in mr) / (n - 1)
    if var == 0:
        return None
    beta = cov / var
    alpha_daily = mf - beta * mm
    alpha_annual = alpha_daily * 252 * 100

    sd = statistics.stdev(fr) * math.sqrt(252)
    sharpe = (mf * 252 - 0.065) / sd if sd > 0 else None

    peak, mdd = f[0], 0.0
    for x in f:
        peak = max(peak, x)
        if peak > 0:
            mdd = max(mdd, (peak - x) / peak * 100)

    total = (f[-1] / f[0]) ** (252 / n) - 1 if f[0] > 0 else None
    return {
        "points": n, "from": dates[0], "to": dates[-1],
        "cagr_pct": round(total * 100, 2) if total is not None else None,
        "beta": round(beta, 3),
        "alpha_pct": round(alpha_annual, 2),
        "sharpe": round(sharpe, 2) if sharpe is not None else None,
        "max_dd_pct": round(mdd, 1),
    }


def rolling_alpha(fund_navs, bench, years=ROLL_YEARS):
    """Share of rolling windows where alpha was positive.

    A single ten-year alpha can be made by one good stretch. A fund that is positive in most
    three-year windows is a different animal from one that is positive because of 2020.
    """
    dates = sorted(set(fund_navs) & set(bench))
    if len(dates) < MIN_POINTS:
        return None
    step = 252 * years
    if len(dates) < step + 60:
        return None
    out = []
    for start in range(0, len(dates) - step, 63):      # quarterly starts
        win = dates[start:start + step]
        s = stats({d: fund_navs[d] for d in win}, {d: bench[d] for d in win}, min_points=60)
        if s and s["alpha_pct"] is not None:
            out.append(s["alpha_pct"])
    if not out:
        return None
    return {"windows": len(out),
            "positive_pct": round(sum(1 for a in out if a > 0) / len(out) * 100, 1),
            "median_alpha_pct": round(statistics.median(out), 2)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Beta, alpha and drawdown for every fund with history.")
    ap.add_argument("--nav", default="data/mf_nav/nav_history.parquet")
    ap.add_argument("--out", default="")
    ap.add_argument("--top", type=int, default=40)
    args = ap.parse_args()

    navp = Path(args.nav)
    if not navp.exists():
        raise SystemExit(f"{navp} not found - run fetch_mf_nav.py first")
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    df = pd.read_parquet(navp)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    df = df.dropna(subset=["date", "nav"])
    bench = load_nifty()
    if not bench:
        raise SystemExit(f"{BENCH_FILE} missing or empty - the market leg is required")

    rows = []
    for code, g in df.groupby("code"):
        series = dict(zip(g["date"], g["nav"].astype(float)))
        s = stats(series, bench)
        if not s:
            continue
        name = str(g["name"].iloc[-1]) if "name" in g.columns and len(g) else code
        s["code"] = str(code)
        s["name"] = name[:70]
        roll = rolling_alpha(series, bench)
        if roll:
            s.update({"roll_windows": roll["windows"],
                      "roll_positive_pct": roll["positive_pct"],
                      "roll_median_alpha_pct": roll["median_alpha_pct"]})
        rows.append(s)

    if not rows:
        print("no fund had enough history to measure")
        return 1

    rows.sort(key=lambda r: -(r.get("alpha_pct") or -999))
    pos = sum(1 for r in rows if (r.get("alpha_pct") or 0) > 0)
    out = {
        "funds_measured": len(rows),
        "with_positive_alpha": pos,
        "positive_pct": round(pos / len(rows) * 100, 1),
        "median_alpha_pct": round(statistics.median([r["alpha_pct"] for r in rows]), 2),
        "median_beta": round(statistics.median([r["beta"] for r in rows]), 2),
        "best": rows[:args.top],
        "worst": rows[-min(10, len(rows)):],
        "note": "Alpha is the return left after the market's part is removed, against the Nifty from "
                "docs/history.json. Exit loads, expense ratios and tax are not modelled. A high "
                "ten-year alpha can come from one good stretch, so rolling three-year windows are "
                "reported beside it - a fund positive in most windows is a different animal from one "
                "carried by a single year.",
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(rows)} funds measured | {pos} with positive alpha ({out['positive_pct']}%)")
    print(f"median alpha {out['median_alpha_pct']:+.2f}% | median beta {out['median_beta']}")
    print("\ntop by ten-year alpha:")
    for r in rows[:6]:
        roll = f"  rolling {r.get('roll_positive_pct', '-')}% positive" if r.get("roll_windows") else ""
        print(f"  {r['name'][:44]:<46} a {r['alpha_pct']:>+6.2f}%  b {r['beta']:.2f}{roll}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
