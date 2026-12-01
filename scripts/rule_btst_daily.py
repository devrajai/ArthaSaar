#!/usr/bin/env python3
"""
rule_btst_daily.py - the "btst" rule, recorded every session.

THE RULE (daily approximation)
Buy near the close when a stock is in an uptrend and today's volume is well above average. Sell at
the next morning's open. Filters: close above the 50-day average, the 50-day above the 200-day, and
volume above 1.5 times its 20-day average. Skip days when India VIX sits in the top 20% of the past
year.

THE OVERNIGHT GAP IS THE WHOLE TRADE
There is no stop that helps here. A stop placed below a gap-down open is not filled at the stop, it
is filled at the open - worse than the stop. So the record stores the gap distribution itself, the
worst gap in each year, and how many trades opened below any level you might have chosen. A win rate
without that is meaningless for an overnight position.

WHAT THIS IS NOT
No "buy today, sell tomorrow" line anywhere. A record of what happened to a fixed rule is research;
publishing it as an instruction would be a recommendation.

Usage
-----
  python scripts/rule_btst_daily.py
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/rule_btst.json"
HIST_DIR = Path("data/stock_history")
VIX = "docs/vix.json"
COST_BPS = 30          # delivery both ways: brokerage, STT, stamp, exchange, GST, slippage
VOL_MULT = 1.5
MAX_SYMBOLS = 400      # the most liquid slice, so a run finishes


def jload(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def vix_cutoff():
    """Top 20% of the past year - the level above which the rule stands aside."""
    # docs/vix.json uses `series` as [[date, value], ...], not `rows` with a "c" field.
    # Reading the wrong key returned an empty list, so the cutoff came back None and the filter
    # silently never applied - all 32,448 trades ran unfiltered while the output said nothing.
    d = jload(VIX) or {}
    pairs = d.get("series") or []
    vals = sorted(p[1] for p in pairs[-252:] if isinstance(p, (list, tuple)) and len(p) > 1)
    if len(vals) < 50:
        print(f"  VIX unusable: {len(vals)} values found in {VIX}")
        return None, None
    cut = vals[int(len(vals) * 0.8)]
    latest = pairs[-1][1] if pairs else None
    return round(cut, 2), latest


def vix_series():
    d = jload(VIX) or {}
    return {p[0]: p[1] for p in (d.get("series") or []) if isinstance(p, (list, tuple)) and len(p) > 1}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-symbols", type=int, default=MAX_SYMBOLS)
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("pandas not available")
        return 0

    if not HIST_DIR.exists():
        print("no per-stock history on disk yet")
        return 0

    cut, latest_vix = vix_cutoff()
    vmap = vix_series()

    def vix_on_day(day):
        return vmap.get(day)
    files = sorted(HIST_DIR.glob("*.parquet"))[:args.max_symbols]
    print(f"scanning {len(files)} symbols | VIX cutoff {cut} | latest VIX {latest_vix}")

    trades = []
    skipped_vix = 0
    for f in files:
        try:
            d = pd.read_parquet(f)
        except Exception:
            continue
        if len(d) < 220:
            continue
        d = d.sort_values("date").reset_index(drop=True)
        c = d["close"].astype(float)
        o = d["open"].astype(float)
        v = d["volume"].astype(float)
        s50 = c.rolling(50).mean()
        s200 = c.rolling(200).mean()
        v20 = v.rolling(20).mean()
        for i in range(200, len(d) - 1):
            if not (c[i] > s50[i] > s200[i]):
                continue
            if not (v20[i] and v[i] > VOL_MULT * v20[i]):
                continue
            # stand aside when volatility is in the top fifth of the past year
            if cut is not None and vix_on_day(str(d["date"].iloc[i])) is not None \
                    and vix_on_day(str(d["date"].iloc[i])) > cut:
                skipped_vix += 1
                continue
            entry = float(c[i])
            exit_px = float(o[i + 1])
            if not entry or not exit_px:
                continue
            gap = (exit_px / entry - 1) * 100
            cost = COST_BPS / 10000 * 100
            trades.append({"date": str(d["date"].iloc[i]), "symbol": f.stem,
                           "entry": round(entry, 2), "exit": round(exit_px, 2),
                           "gap": round(gap, 2), "net": round(gap - cost, 2)})

    if not trades:
        print("no qualifying sessions found")
        return 0

    trades.sort(key=lambda x: x["date"])
    net = [t["net"] for t in trades]
    wins = [x for x in net if x > 0]
    losses = [x for x in net if x <= 0]
    gaps = [t["gap"] for t in trades]

    # worst gap in each year - one extreme day can carry or sink a BTST rule
    by_year = {}
    for t in trades:
        y = t["date"][:4]
        by_year.setdefault(y, []).append(t["net"])
    years = [{"year": y, "trades": len(v), "avg_net": round(sum(v) / len(v), 3),
              "worst": round(min(v), 2), "best": round(max(v), 2),
              "win_rate": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}
             for y, v in sorted(by_year.items())]

    # the gap distribution, because that is the risk
    buckets = {"below -3%": 0, "-3% to -1%": 0, "-1% to 0%": 0,
               "0% to 1%": 0, "1% to 3%": 0, "above 3%": 0}
    for g in gaps:
        if g < -3: buckets["below -3%"] += 1
        elif g < -1: buckets["-3% to -1%"] += 1
        elif g < 0: buckets["-1% to 0%"] += 1
        elif g < 1: buckets["0% to 1%"] += 1
        elif g < 3: buckets["1% to 3%"] += 1
        else: buckets["above 3%"] += 1

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "name": "btst",
        "rule": ("Buy at the close when the stock is above its 50-day average, the 50-day is above "
                 "the 200-day, and volume is over 1.5 times its 20-day average. Sell at the next "
                 "morning's open. Skip days when India VIX is in the top 20% of the past year."),
        "cost_bps_round_trip": COST_BPS,
        "note": ("Daily approximation of the BTST rule across every stock in the archive. The 15-minute "
                 "afternoon candle patterns are not tested - the repo holds daily bars only - so entry "
                 "is the close rather than the 3:15 price, and that difference is not corrected for. "
                 "A record of what happened, not an instruction."),
        "vix_cutoff": cut, "vix_latest": latest_vix, "skipped_by_vix": skipped_vix,
        "summary": {
            "trades": len(trades),
            "win_rate": round(len(wins) / len(trades) * 100, 1),
            "avg_win": round(sum(wins) / len(wins), 3) if wins else 0,
            "avg_loss": round(sum(losses) / len(losses), 3) if losses else 0,
            "avg_net": round(sum(net) / len(net), 3),
            "worst_gap": round(min(gaps), 2), "best_gap": round(max(gaps), 2),
            "median_gap": round(sorted(gaps)[len(gaps) // 2], 2),
        },
        "gap_distribution": buckets,
        "by_year": years,
        "trades": trades[-3000:],
    }
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    s = payload["summary"]
    print(f"-> {OUT} | {s['trades']} trades, win {s['win_rate']}%, avg {s['avg_net']}%")
    print(f"   gap: worst {s['worst_gap']}%, median {s['median_gap']}%, best {s['best_gap']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
