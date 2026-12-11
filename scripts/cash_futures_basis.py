#!/usr/bin/env python3
"""
cash_futures_basis.py - the gap between a share and its future, and what it annualises to.

THE CLAIM BEING TESTED. Futures trade above the share because the money is not paid until expiry, so
the interest to that date sits in the price. Buy the share, sell the future, hold to expiry, and the
gap is locked. That is cash-and-carry arbitrage, and its return should equal the risk-free rate -
which is why the video calls it "as much as an FD".

IF THE BASIS SITS AT THE RISK-FREE RATE, THE MARKET IS EFFICIENT AND THE VIDEO IS RIGHT. If it
deviates, there is something to measure. Either answer is worth having, and neither can be reached
without the futures price - which is why this only became possible once fut_close was published.

WHAT IT CANNOT DO YET. It needs a run for each date, because futures.json holds one session. The
history builds up one line per day; a test of the claim needs a few dozen of them.

Usage
-----
  python cash_futures_basis.py --futures data/futures.json --out docs/basis_history.json
  python cash_futures_basis.py --futures data/futures.json --report
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

RISK_FREE = 6.5      # per cent a year, roughly the repo rate


def load(path: Path):
    d = json.loads(path.read_text())
    return d


def closes_for(symbols, candles: Path):
    """Latest close per symbol from the daily parquet store, for the cash leg."""
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")
    out = {}
    for s in symbols:
        f = candles / f"{s}_NS.parquet"
        if not f.exists():
            continue
        try:
            df = pd.read_parquet(f, columns=["date", "close"])
        except Exception:
            continue
        if df.empty:
            continue
        df = df.dropna(subset=["close"]).sort_values("date")
        if df.empty:
            continue
        out[s] = (float(df["close"].iloc[-1]), str(df["date"].iloc[-1])[:10])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Cash-futures basis and its annualised return.")
    ap.add_argument("--futures", default="data/futures.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="docs/basis_history.json")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--min-pct", type=float, default=0.05,
                    help="Ignore gaps smaller than this per cent, where rounding dominates")
    args = ap.parse_args()

    fp = Path(args.futures)
    if not fp.exists():
        raise SystemExit(f"{fp} not found")
    d = load(fp)
    stocks = d.get("stocks") or []
    priced = [s for s in stocks if s.get("fut_close")]
    if not priced:
        print("no futures prices in the file - fut_close is not being published yet")
        print("run the analytics step once after this change and the field will appear")
        return 0

    cash = closes_for([s["symbol"] for s in priced], Path(args.candles))
    rows = []
    for s in priced:
        sym = s["symbol"]
        if sym not in cash:
            continue
        spot, asof = cash[sym]
        fut = float(s["fut_close"])
        if spot <= 0 or fut <= 0:
            continue
        gap = fut - spot
        pct = gap / spot * 100
        if abs(pct) < args.min_pct:
            continue
        rows.append({"symbol": sym, "spot": round(spot, 2), "fut": round(fut, 2),
                     "gap": round(gap, 2), "gap_pct": round(pct, 3), "as_of": asof})

    rows.sort(key=lambda r: -r["gap_pct"])
    if not rows:
        print("no usable pairs: futures prices present but no matching cash closes")
        return 0

    # the annualised figure needs days to expiry, which the file does not carry; report the raw gap
    # and its per-cent size, and say plainly that the annualisation is not available yet
    out = Path(args.out)
    hist = {"updated": d.get("date"), "rows": rows,
            "note": "Days to expiry are not in the source file, so the gap is published as a per "
                    "cent rather than annualised. A true cash-and-carry return needs the expiry "
                    "date; without it any annual figure would be invented."}
    out.parent.mkdir(parents=True, exist_ok=True)
    prev = []
    if out.exists():
        try:
            prev = json.loads(out.read_text()).get("history") or []
        except Exception:
            prev = []
    prev = [h for h in prev if h.get("date") != d.get("date")]
    prev.append({"date": d.get("date"), "count": len(rows),
                 "median_gap_pct": round(statistics.median([r["gap_pct"] for r in rows]), 3),
                 "max_gap_pct": rows[0]["gap_pct"], "min_gap_pct": rows[-1]["gap_pct"]})
    hist["history"] = sorted(prev, key=lambda h: str(h.get("date")))
    out.write_text(json.dumps(hist, ensure_ascii=False, indent=1))
    print(f"wrote {out}: {len(rows)} pairs, median gap "
          f"{statistics.median([r['gap_pct'] for r in rows]):+.3f}%, "
          f"sessions recorded {len(hist['history'])}")

    if args.report:
        print(f"\n{'symbol':<14}{'cash':>10}{'future':>10}{'gap':>9}{'gap %':>8}")
        for r in rows[:12]:
            print(f"  {r['symbol']:<12}{r['spot']:>10,.2f}{r['fut']:>10,.2f}"
                  f"{r['gap']:>9,.2f}{r['gap_pct']:>+8.3f}")
        print("\nThe gap should sit at the risk-free rate over the days to expiry. Days to expiry")
        print("are not in the source file, so no annual figure is shown - one would be invented.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
