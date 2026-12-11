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
        days = s.get("days_to_expiry")
        # THE ANNUALISED FIGURE ONLY EXISTS WHEN THE DAYS DO. A gap of 11 rupees on a 1,340 share is
        # 0.82 per cent - meaningless until you know it is over 46 days, at which point it is 6.6 a
        # year and comparable with an FD. Without the expiry date the honest output is the per cent
        # alone, so that is what is written.
        ann = None
        if isinstance(days, (int, float)) and days and days > 0:
            ann = round(pct * 365.0 / float(days), 2)
        rows.append({"symbol": sym, "spot": round(spot, 2), "fut": round(fut, 2),
                     "gap": round(gap, 2), "gap_pct": round(pct, 3),
                     "days_to_expiry": days if isinstance(days, (int, float)) else None,
                     "annual_pct": ann, "as_of": asof})

    rows.sort(key=lambda r: -r["gap_pct"])
    if not rows:
        print("no usable pairs: futures prices present but no matching cash closes")
        return 0

    # the annualised figure needs days to expiry, which the file does not carry; report the raw gap
    # and its per-cent size, and say plainly that the annualisation is not available yet
    out = Path(args.out)
    anns = [r["annual_pct"] for r in rows if r["annual_pct"] is not None]
    hist = {"updated": d.get("date"), "rows": rows,
            "median_annual_pct": round(statistics.median(anns), 2) if anns else None,
            "note": ("Annualised against days to expiry from the same bhavcopy. A gap of 0.8 per "
                     "cent over 46 days is 6.6 per cent a year, which is the point of the "
                     "measurement: cash-and-carry should return the risk-free rate and nothing more."
                     if anns else
                     "Days to expiry were not in the source file for these rows, so the gap is "
                     "published as a per cent rather than annualised. Any annual figure without the "
                     "expiry date would be invented.")}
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
                 "median_annual_pct": round(statistics.median(anns), 2) if anns else None,
                 "max_gap_pct": rows[0]["gap_pct"], "min_gap_pct": rows[-1]["gap_pct"]})
    hist["history"] = sorted(prev, key=lambda h: str(h.get("date")))
    # PROGRESS, SO "TWENTY SESSIONS" IS A NUMBER A READER CAN WATCH. A file that silently fills is
    # indistinguishable from one that stopped writing, which is exactly how a stale page looks live.
    need = 20
    got = len(hist["history"])
    ann_series = [h["median_annual_pct"] for h in hist["history"]
                  if h.get("median_annual_pct") is not None]
    hist["progress"] = {
        "sessions": got,
        "needed": need,
        "ready": got >= need,
        "mean_annual_pct": round(statistics.mean(ann_series), 2) if ann_series else None,
        "median_annual_pct": round(statistics.median(ann_series), 2) if ann_series else None,
        "risk_free_pct": RISK_FREE,
        "gap_from_risk_free": (round(statistics.mean(ann_series) - RISK_FREE, 2)
                               if ann_series else None),
        "reading": ("collecting - a test needs at least twenty sessions"
                    if got < need else
                    "enough sessions to compare the basis against the risk-free rate"),
    }
    out.write_text(json.dumps(hist, ensure_ascii=False, indent=1))
    print(f"wrote {out}: {len(rows)} pairs, median gap "
          f"{statistics.median([r['gap_pct'] for r in rows]):+.3f}%, "
          f"sessions recorded {len(hist['history'])}")

    if args.report:
        print(f"\n{'symbol':<14}{'cash':>10}{'future':>10}{'gap':>9}{'gap %':>8}")
        for r in rows[:12]:
            a = f"{r['annual_pct']:>+8.1f}%" if r["annual_pct"] is not None else f"{'-':>9}"
            print(f"  {r['symbol']:<12}{r['spot']:>10,.2f}{r['fut']:>10,.2f}"
                  f"{r['gap']:>9,.2f}{r['gap_pct']:>+8.3f}{a}")
        if anns:
            print(f"\nmedian annualised {statistics.median(anns):+.2f}% against a risk-free rate of "
                  f"about {RISK_FREE}%")
            print("Cash-and-carry should return the risk-free rate. Well above it is either a real "
                  "gap or a stale cash close; well below it means costs eat the trade.")
        else:
            print("\nDays to expiry were not available, so no annual figure is shown.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
