#!/usr/bin/env python3
"""
trade_tools.py - scanner, position sizing and trade planning on Indian market data.

WHY THIS EXISTS
The Day Trader skill ships eleven tools built on US data: Nasdaq symbol lists, SEC EDGAR, House
Clerk disclosures. Porting them means replacing the data, not the ticker format. Three of the eleven
map onto data this repo already holds, and they are here. The rest do not, and are named at the
bottom of this file rather than faked.

  scan   walk every symbol's daily bars and report the ones that meet a stated condition
  size   how many shares a given risk allows, and what that costs
  plan   a stop and target from the stock's own volatility, with the break-even hit rate

None of these place an order, suggest a trade, or say what to buy. They answer arithmetic questions
about a plan the reader already has in mind.

Usage
-----
  python trade_tools.py scan --pattern breakout --limit 20
  python trade_tools.py scan --pattern volume --limit 20
  python trade_tools.py scan --pattern near52w --limit 20
  python trade_tools.py size --entry 1400 --stop 1350 --capital 100000 --risk-pct 1
  python trade_tools.py plan --symbol RELIANCE --entry 1400 --atr-mult 2
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

DATA = Path("data/stock_history")
INDEX_SKIP = {"^NSEI", "^NSEBANK", "^BSESN"}


def _pd():
    try:
        import pandas as pd
        return pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required: pip install pandas pyarrow")


def bars(symbol_path: Path):
    pd = _pd()
    df = pd.read_parquet(symbol_path)
    if not {"date", "open", "high", "low", "close"}.issubset(df.columns):
        return None
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    return df if len(df) >= 60 else None


def atr(df, n: int = 14) -> float:
    """Average true range over the last n bars. The stock's own recent daily swing."""
    hi, lo, cl = df["high"], df["low"], df["close"]
    prev = cl.shift(1)
    tr = (hi - lo).abs()
    tr = tr.combine((hi - prev).abs(), max).combine((lo - prev).abs(), max)
    v = tr.tail(n).mean()
    return float(v) if v == v else 0.0


# ---------------------------------------------------------------------------------------------
# scan
# ---------------------------------------------------------------------------------------------
def scan(pattern: str, limit: int, data_dir: Path) -> int:
    files = sorted(data_dir.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {data_dir}")
    hits = []
    for f in files:
        df = bars(f)
        if df is None:
            continue
        sym = f.name.replace("_NS.parquet", "")
        last = df.iloc[-1]
        prev = df.iloc[-2]
        close = float(last["close"])
        if close <= 0:
            continue
        chg = (close / float(prev["close"]) - 1) * 100 if float(prev["close"]) else 0.0

        if pattern == "breakout":
            # close above the highest high of the prior 20 sessions
            window = df.iloc[-21:-1]
            if len(window) < 20:
                continue
            hi20 = float(window["high"].max())
            if close > hi20:
                hits.append({"symbol": sym, "close": round(close, 2), "chg_pct": round(chg, 2),
                             "broke_above": round(hi20, 2),
                             "pct_over": round((close / hi20 - 1) * 100, 2)})

        elif pattern == "volume":
            # today's volume against the 20-session median
            if "volume" not in df.columns:
                continue
            med = float(df["volume"].iloc[-21:-1].median() or 0)
            vol = float(last.get("volume") or 0)
            if med > 0 and vol > med * 2.5:
                hits.append({"symbol": sym, "close": round(close, 2), "chg_pct": round(chg, 2),
                             "vol_x": round(vol / med, 2)})

        elif pattern == "near52w":
            # within 3% of the 52-week high, and at least 30 bars of history
            window = df.tail(252)
            if len(window) < 120:
                continue
            hi52 = float(window["high"].max())
            if hi52 > 0 and close >= hi52 * 0.97:
                hits.append({"symbol": sym, "close": round(close, 2), "chg_pct": round(chg, 2),
                             "hi52": round(hi52, 2),
                             "from_high_pct": round((close / hi52 - 1) * 100, 2)})

        elif pattern == "atr":
            # a stock moving more than 3% of its own price in a day, on average
            a = atr(df)
            if close > 0 and a / close * 100 > 3:
                hits.append({"symbol": sym, "close": round(close, 2), "chg_pct": round(chg, 2),
                             "atr_pct": round(a / close * 100, 2)})
        else:
            raise SystemExit(f"unknown pattern {pattern!r}: use breakout, volume, near52w or atr")

    if pattern in ("breakout", "near52w"):
        hits.sort(key=lambda x: x.get("pct_over", x.get("from_high_pct", 0)), reverse=True)
    elif pattern == "volume":
        hits.sort(key=lambda x: -x["vol_x"])
    else:
        hits.sort(key=lambda x: -x["atr_pct"])

    print(f"{pattern}: {len(hits)} of {len(files)} symbols matched, from {data_dir}")
    for h in hits[:limit]:
        extra = "  ".join(f"{k}={v}" for k, v in h.items() if k not in ("symbol", "close", "chg_pct"))
        print(f"  {h['symbol']:<14} {h['close']:>10,.2f}  {h['chg_pct']:>+6.2f}%  {extra}")
    if len(hits) > limit:
        print(f"  ... and {len(hits) - limit} more")
    print("\nA match is a fact about past bars, not a reason to trade. Nothing here is advice.")
    return 0


# ---------------------------------------------------------------------------------------------
# size
# ---------------------------------------------------------------------------------------------
def size(entry: float, stop: float, capital: float, risk_pct: float) -> int:
    risk_per_share = entry - stop
    if risk_per_share <= 0:
        raise SystemExit("for a long trade the stop must be below the entry")
    budget = capital * risk_pct / 100
    qty = int(budget // risk_per_share)
    cost = qty * entry
    print(f"entry {entry:,.2f}  stop {stop:,.2f}  risk per share {risk_per_share:,.2f}")
    print(f"capital {capital:,.0f}  risking {risk_pct}% = {budget:,.0f}")
    print()
    print(f"  quantity that keeps the loss at {budget:,.0f}:  {qty}")
    print(f"  position value at entry:  {cost:,.0f}  ({cost / capital * 100:.1f}% of capital)")
    if cost > capital:
        print(f"  WARNING: that position needs {cost:,.0f} and the capital is {capital:,.0f}.")
        print(f"  The risk fits but the money does not. Either widen the stop or use fewer shares.")
    print()
    print("Excludes brokerage, STT, stamp duty and slippage, which add roughly 0.3 to 0.6 per cent")
    print("round trip on delivery and more on intraday. Not advice.")
    return 0


# ---------------------------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------------------------
def plan(symbol: str, entry: float, atr_mult: float, data_dir: Path, days: int) -> int:
    s = symbol.upper().replace(".NS", "").replace("_NS", "")
    f = data_dir / f"{s}_NS.parquet"
    if not f.exists():
        raise SystemExit(f"no data for {s}")
    df = bars(f)
    if df is None:
        raise SystemExit(f"{s} has too little history")
    a = atr(df)
    if a <= 0:
        raise SystemExit(f"could not compute an ATR for {s}")
    stop = entry - a * atr_mult
    risk = entry - stop
    print(f"{s}  ATR(14) = {a:,.2f}  ({a / entry * 100:.2f}% of price)")
    print(f"entry {entry:,.2f}  stop {stop:,.2f}  (stop is {atr_mult}x ATR below entry)")
    print()
    print("  break-even hit rate at various targets, before costs:")
    for r in (1.0, 1.5, 2.0, 3.0, 4.0):
        target = entry + risk * r
        need = 1 / (1 + r) * 100
        print(f"    {r:>3.1f}R  target {target:>10,.2f}   needs {need:>5.1f}% of decided trades to break even")
    print()
    print(f"To find out whether this stock actually clears that bar, run:")
    print(f"  python scripts/time_machine.py --symbol {s} --entry {entry:.2f} "
          f"--stop {stop:.2f} --target {entry + risk * 2:.2f} --days {days}")
    print()
    print("A stop at a multiple of ATR is a common convention, not a recommendation. Costs are excluded.")
    return 0


# ---------------------------------------------------------------------------------------------
# What is NOT here, and why
# ---------------------------------------------------------------------------------------------
NOT_PORTED = """
The other seven tools from that pack are deliberately absent:

  entry      needs intraday bars. This repo holds daily only, so an entry tool would be guessing at
             a level it cannot see.
  broker     places orders. This site does not, and a SEBI-registered intermediary is required to.
  pelosi     reads US House Clerk disclosures. India has no equivalent public feed, and inventing
             a mapping would produce a tool that answers a question nobody asked.
  alerts     needs a scheduler and a delivery channel. The Telegram pipeline already does this.
  analyst    overlays an opinion on the data. The site's rule is analysis, not calls.
  budget     already covered by the SIP planner and the charges page.
  news       already collected nightly into news.json and shown on the site.

A tool that cannot get its data is worse than no tool: it answers confidently from a stale or
borrowed source. Three working tools beat eleven broken ones.
"""

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Scanner, sizing and planning on Indian daily data.")
    ap.add_argument("--data", default=str(DATA))
    sub = ap.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("scan")
    sc.add_argument("--pattern", default="breakout",
                    choices=["breakout", "volume", "near52w", "atr"])
    sc.add_argument("--limit", type=int, default=20)

    sz = sub.add_parser("size")
    sz.add_argument("--entry", type=float, required=True)
    sz.add_argument("--stop", type=float, required=True)
    sz.add_argument("--capital", type=float, required=True)
    sz.add_argument("--risk-pct", type=float, default=1.0)

    pl = sub.add_parser("plan")
    pl.add_argument("--symbol", required=True)
    pl.add_argument("--entry", type=float, required=True)
    pl.add_argument("--atr-mult", type=float, default=2.0)
    pl.add_argument("--days", type=int, default=10)

    ap.add_argument("--not-ported", action="store_true", help="Print what is missing and why")

    a = ap.parse_args()
    if getattr(a, "not_ported", False):
        print(NOT_PORTED)
        sys.exit(0)
    d = Path(a.data)
    if a.cmd == "scan":
        sys.exit(scan(a.pattern, a.limit, d))
    if a.cmd == "size":
        sys.exit(size(a.entry, a.stop, a.capital, a.risk_pct))
    if a.cmd == "plan":
        sys.exit(plan(a.symbol, a.entry, a.atr_mult, d, a.days))
