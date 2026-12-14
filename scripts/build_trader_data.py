#!/usr/bin/env python3
"""
build_trader_data.py - the exchange-side inputs a trader needs, from what this repo actually holds.

WHAT IS BUILT HERE, AND FROM WHERE:
  lot size history     from the F&O chain archive, which carries the lot per row per date. This is
                       the one trader input the repo already had without anyone noticing - the
                       contract files record the lot in force on each day, so a position sized in
                       2024 is sized with the 2024 lot, not today's.
  circuit distance     from docs/circuits.json, which lists the stocks at the upper and lower band.
                       That is a snapshot, so it gives today's bands and not a history.
  contract count       how many strikes are quoted per expiry, which is a rough liquidity proxy.

WHAT CANNOT BE BUILT, STATED RATHER THAN SKIPPED:
  MWPL and open interest limits   NSE publishes these daily but the repo holds no history, so a
                                  usage series cannot be reconstructed. A snapshot would be
                                  look-ahead if back-filled.
  margin requirements             SPAN and exposure margins are published daily and not held. They
                                  also change intraday, which a daily file would misrepresent.
  brokerage and tax schedules     dated charge tables are not held. The 0.17 per cent used across
                                  this repo is a single blended figure, not a per-year schedule.
  holiday calendar                not held; inferred from bar gaps elsewhere, which is not the same.
  pre-open and auction data       not held.
  order book depth                intraday and paid; cannot be reconstructed from daily bars.

Usage
-----
  python build_trader_data.py --chains data/fo/contracts --circuits docs/circuits.json --out docs/trader_data.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def lot_history(chains: Path, symbol: str = "NIFTY"):
    """The lot in force on each date, read from the chain archive."""
    import pandas as pd
    files = sorted(chains.glob("*.parquet"))
    if not files:
        return []
    rows = []
    for f in files:
        try:
            d = pd.read_parquet(f)
        except Exception:
            continue
        if "symbol" not in d.columns or "lot" not in d.columns:
            continue
        d = d[d["symbol"] == symbol]
        if d.empty:
            continue
        lots = d["lot"].dropna().unique()
        if len(lots) == 0:
            continue
        rows.append({"date": str(d["date"].iloc[0])[:10],
                     "lot": int(max(lots)),
                     "strikes_quoted": int(d["strike"].nunique()) if "strike" in d.columns else None,
                     "expiries_quoted": int(d["expiry"].nunique()) if "expiry" in d.columns else None})
    rows.sort(key=lambda r: r["date"])
    # only keep the dates where the lot actually changed, which is what a sizing rule needs
    changes = []
    last = None
    for r in rows:
        if r["lot"] != last:
            changes.append(r)
            last = r["lot"]
    return changes


def circuit_snapshot(path: Path):
    if not path.exists():
        return None
    try:
        d = json.loads(path.read_text())
    except Exception:
        return None
    return {
        "date": d.get("date"),
        "upper_count": d.get("n_uc") or len(d.get("uc") or []),
        "lower_count": d.get("n_lc") or len(d.get("lc") or []),
        "at_upper": (d.get("uc") or [])[:20],
        "at_lower": (d.get("lc") or [])[:20],
        "note": ("a snapshot of which stocks are at their band today. It is not a history, and "
                 "back-filling it would be look-ahead, so distance-to-circuit is available for "
                 "today and not for a past date."),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the exchange-side trader inputs.")
    ap.add_argument("--chains", default="data/fo/contracts")
    ap.add_argument("--circuits", default="docs/circuits.json")
    ap.add_argument("--symbol", default="NIFTY")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    lots = lot_history(Path(args.chains), args.symbol)
    circ = circuit_snapshot(Path(args.circuits))

    out = {
        "lot_history": lots,
        "lot_changes": max(len(lots) - 1, 0),
        "circuits": circ,
        "not_available": {
            "mwpl_usage": "NSE publishes MWPL daily; the repo holds no history, and a snapshot "
                          "back-filled into the past would be look-ahead",
            "margin_requirements": "SPAN and exposure margins are not held, and they move intraday, "
                                   "which a daily file would misrepresent",
            "charge_schedules": "dated brokerage, STT and GST tables are not held; the 0.17 per cent "
                                "used across this repo is one blended figure, not a per-year schedule",
            "holiday_calendar": "not held; trading days are inferred from bar gaps elsewhere",
            "pre_open_auction": "not held",
            "order_book_depth": "intraday and paid; cannot be reconstructed from daily bars",
        },
        "note": ("The lot history is the useful part and it was already in the repo - the chain files "
                 "record the lot in force on each date, so a position can be sized with the lot that "
                 "applied when it was opened rather than today's."),
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{args.symbol} lot history: {len(lots)} change(s) across {args.symbol}")
    for r in lots:
        print(f"  {r['date']}  lot {r['lot']:>5}  strikes {r.get('strikes_quoted')}  "
              f"expiries {r.get('expiries_quoted')}")
    if circ:
        print(f"\ncircuits on {circ['date']}: {circ['upper_count']} at the upper band, "
              f"{circ['lower_count']} at the lower")
    return 0


if __name__ == "__main__":
    sys.exit(main())
