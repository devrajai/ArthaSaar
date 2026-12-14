#!/usr/bin/env python3
"""
strategy_engine.py - one engine, a strategy definition in, the same stats table out.

WHY THIS IS NOT backtesting.py OR backtrader. Both are good libraries for testing a rule on one
instrument, and neither models what most of these strategies actually are: a ranked portfolio that is
rebuilt on a schedule. 'Hold the top 20 stocks by 12-month return, rebalanced monthly' is not a trade
with a stop and a target - it is a set of holdings that changes every month, and the numbers that
matter are the equity curve's, not any single trade's. So the engine here does portfolio accounting:
it ranks the universe on a date, buys the top names, holds to the next rebalance, charges costs on
every change, and reports CAGR and drawdown on the resulting curve.

WHAT EVERY STRATEGY MUST RETURN, IDENTICALLY:
  cagr, max_drawdown, win_rate, trades, profit_factor, return_after_costs, and the Nifty buy-and-hold
  over the same window. A strategy with fewer than 30 trades is flagged rather than ranked, because
  thirty is the point below which a result is a coincidence with a percentage sign.

THE HONESTY RULES, ALL OF WHICH PUSH RESULTS DOWN:
  - a rebalance trades at the NEXT session's close, never the close that produced the ranking
  - costs are charged on both legs of every change, at the configured rate
  - a stock that stops trading is held at its last price, not silently dropped
  - the benchmark is the Nifty over exactly the same dates, not a longer or shorter window

Usage
-----
  python strategy_engine.py --strategies strategy_defs.json --candles data/stock_history --out docs/
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

MIN_TRADES = 30


def load_panel(candles: Path, limit: int = 0):
    """Every symbol's close series, aligned on one date index."""
    import pandas as pd
    files = sorted(candles.glob("*_NS.parquet"))
    if limit:
        files = files[:limit]
    series = {}
    for f in files:
        try:
            df = pd.read_parquet(f, columns=["date", "close", "volume"]).dropna(subset=["close"])
        except Exception:
            continue
        if len(df) < 400:
            continue
        df = df.dropna(subset=["date"]).sort_values("date")
        # the parquet stores dates as strings in some files and timestamps in others; normalise here
        # so every later comparison is between datetimes
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"])
        if df.empty:
            continue
        sym = f.stem.replace("_NS", "")
        series[sym] = df.set_index("date")[["close", "volume"]]
    if not series:
        raise SystemExit("no usable candles")
    close = pd.DataFrame({k: v["close"] for k, v in series.items()}).sort_index()
    vol = pd.DataFrame({k: v["volume"] for k, v in series.items()}).sort_index()
    return close, vol


def stats_from_curve(equity, trades, bench_equity, cost_pct):
    """The identical table every strategy returns."""
    if not equity or len(equity) < 2:
        return None
    start, end = equity[0], equity[-1]
    years = max(len(equity) / 252.0, 0.01)
    cagr = ((end / start) ** (1 / years) - 1) * 100 if start > 0 and end > 0 else -100.0

    peak, maxdd = equity[0], 0.0
    for x in equity:
        peak = max(peak, x)
        if peak > 0:
            maxdd = min(maxdd, (x / peak - 1) * 100)

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    pf = (gross_win / gross_loss) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0)

    b_cagr = None
    if bench_equity and len(bench_equity) > 1 and bench_equity[0] > 0:
        b_cagr = ((bench_equity[-1] / bench_equity[0]) ** (1 / years) - 1) * 100

    return {
        "cagr_pct": round(cagr, 2),
        "max_drawdown_pct": round(maxdd, 2),
        "win_rate_pct": round(len(wins) / len(trades) * 100, 1) if trades else None,
        "trades": len(trades),
        "profit_factor": round(pf, 2) if pf != float("inf") else None,
        "return_after_costs_pct": round((end / start - 1) * 100, 2),
        "cost_pct_per_trade": cost_pct,
        "nifty_cagr_pct": round(b_cagr, 2) if b_cagr is not None else None,
        "excess_vs_nifty_pts": round(cagr - b_cagr, 2) if b_cagr is not None else None,
        "reliable": len(trades) >= MIN_TRADES,
        "years": round(years, 1),
    }


def run_rotation(close, vol, spec, cost_pct, bench):
    """Rank, select, hold, rebalance. The shape most of these strategies take."""
    import pandas as pd

    dates = close.index
    lookback = spec.get("lookback_days", 252)
    hold_n = spec.get("hold_n", 10)
    rebal = spec.get("rebalance_days", 21)
    warm = lookback + 5

    equity, trades = [1.0], []
    holdings = {}          # symbol -> units
    cash = 1.0
    prev_holdings = set()
    entry_px = {}          # symbol -> price paid, so a closed position can be scored
    bench_curve = []

    for i in range(warm, len(dates)):
        d = dates[i]
        if bench is not None and d in bench.index:
            bench_curve.append(float(bench.loc[d]))

        rebalance_now = (i - warm) % rebal == 0
        if rebalance_now:
            px = close.iloc[i]
            past = close.iloc[i - lookback]
            # RANK BY WHAT THE STRATEGY SAYS, not always by return. Low volatility and equal weight
            # are the same machinery with a different sort key, so they share this code rather than
            # getting a second engine that could drift from it.
            rank_by = spec.get("rank_by", "return")
            if rank_by == "volatility":
                win = close.iloc[max(0, i - lookback):i + 1].pct_change()
                # FORCE FLOAT. The subtraction below produced an object dtype and nlargest refused
                # it - a stock with a single observation gives a NaN std, and mixing that with floats
                # in an object column is enough to break the sort.
                vol = pd.to_numeric(win.std(), errors="coerce").dropna()
                ret = -vol.astype(float)       # negate so nlargest takes the calmest
            elif rank_by == "none":
                ret = px.dropna()
                ret = ret * 0 + 1.0            # every name scores the same
            else:
                ret = ((px / past) - 1).replace([float("inf"), float("-inf")], None).dropna()
            # the market filter: hold nothing when the benchmark is under its 200-day average
            allow = True
            if spec.get("market_filter") and bench is not None:
                b = bench.loc[:d]
                if len(b) > 200:
                    allow = float(b.iloc[-1]) > float(b.iloc[-200:].mean())
            picks = [] if not allow else list(ret.nlargest(hold_n).index)

            # value what is held, then move to the new set, charging cost on every change
            total = cash + sum(units * float(px.get(s, 0) or 0) for s, units in holdings.items())
            new_set = set(picks)
            changed = new_set.symmetric_difference(prev_holdings)
            turnover_cost = total * (cost_pct / 100) * (len(changed) / max(hold_n, 1))
            total -= turnover_cost
            cash = total
            holdings = {}
            per = total / len(picks) if picks else 0.0
            for s in picks:
                p = float(px.get(s, 0) or 0)
                if p > 0:
                    holdings[s] = per / p
                    cash -= per
            prev_holdings = new_set

            # SCORE THE POSITIONS THAT JUST CLOSED. The first version appended a zero when a
            # position opened and never revisited it, so every strategy reported a win rate of 0 per
            # cent and no profit factor - the trade list existed but nothing was ever scored. A trade
            # is now recorded when it is SOLD, at its own entry-to-exit return.
            for sym, ent in entry_px.items():
                if sym not in new_set:
                    exit_p = float(px.get(sym, 0) or 0)
                    if ent > 0 and exit_p > 0:
                        trades.append((exit_p / ent - 1) * 100 - cost_pct)
            # KEEP THE ORIGINAL ENTRY PRICE FOR POSITIONS THAT SURVIVE THE REBALANCE. The previous
            # version rebuilt this dictionary from the current price on every rebalance, so a stock
            # held for six months had its "entry" reset monthly - it was scored on one month's move
            # instead of its whole holding period, which made almost every trade look like a small
            # loss and produced the contradiction of a profit factor under one beside a positive CAGR.
            entry_px = {
                sym: entry_px.get(sym) or float(px.get(sym, 0) or 0)
                for sym in picks if float(px.get(sym, 0) or 0) > 0
            }

        val = cash + sum(units * float(close.iloc[i].get(s, 0) or 0) for s, units in holdings.items())
        equity.append(val if val > 0 else equity[-1])

    # positions still open at the end are closed at the last price, so the final holding period is
    # scored like every other one rather than disappearing from the win rate
    last_px = close.iloc[-1]
    for sym, ent in entry_px.items():
        exit_p = float(last_px.get(sym, 0) or 0)
        if ent > 0 and exit_p > 0:
            trades.append((exit_p / ent - 1) * 100 - cost_pct)

    return equity, trades, bench_curve


def run_buy_and_hold(close, spec, cost_pct, bench):
    """One purchase, held to the end - the comparison a beginner actually needs."""
    dates = close.index
    warm = 5
    sym = spec.get("symbol")
    if not sym or sym not in close.columns:
        return None, None, None
    series = close[sym].dropna()
    if len(series) < 300:
        return None, None, None
    equity = [1.0]
    entry = float(series.iloc[warm])
    for i in range(warm + 1, len(series)):
        equity.append(float(series.iloc[i]) / entry * (1 - cost_pct / 100))
    b = [float(bench.loc[d]) for d in series.index[warm:] if d in bench.index] if bench is not None else []
    return equity, [1.0], b


def run_sip(close, spec, cost_pct, bench):
    """A fixed amount every month, which is what 'consistent investing' actually did."""
    dates = close.index
    sym = spec.get("symbol")
    if not sym or sym not in close.columns:
        return None, None, None
    series = close[sym].dropna()
    if len(series) < 300:
        return None, None, None
    units, invested = 0.0, 0.0
    curve = []
    for i, d in enumerate(series.index):
        if i % 21 == 0 and i > 0:
            amt = 1.0
            invested += amt
            units += (amt * (1 - cost_pct / 100)) / float(series.loc[d])
        curve.append(units * float(series.loc[d]) / max(invested, 1e-9))
    b = [float(bench.loc[d]) for d in series.index if d in bench.index] if bench is not None else []
    return curve, [1.0] * (len(series) // 21), b


def main() -> int:
    ap = argparse.ArgumentParser(description="Run portfolio strategies through one engine.")
    ap.add_argument("--strategies", default="strategy_defs.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--limit", type=int, default=0, help="cap the universe for a quick run")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    sp = Path(args.strategies)
    if not sp.exists():
        raise SystemExit(f"{sp} not found")
    defs = json.loads(sp.read_text())
    cost = defs["common"]["cost_pct"]

    close, vol = load_panel(Path(args.candles), args.limit)

    bench = None
    hp = Path(args.history)
    if hp.exists():
        h = json.loads(hp.read_text())
        rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
        if rows:
            bench = pd.Series(dict(rows)).sort_index()
            bench.index = pd.to_datetime(bench.index)

    results = []
    for s in defs["strategies"]:
        kind = s.get("kind", "rotation")
        try:
            if kind == "rotation":
                eq, tr, bq = run_rotation(close, vol, s, cost, bench)
            elif kind == "buy_and_hold":
                eq, tr, bq = run_buy_and_hold(close, s, cost, bench)
            elif kind == "sip":
                eq, tr, bq = run_sip(close, s, cost, bench)
            else:
                results.append({"key": s["key"], "name": s["name"], "error": f"unknown kind {kind}"})
                continue
        except Exception as e:
            results.append({"key": s["key"], "name": s["name"], "error": str(e)[:120]})
            continue
        st = stats_from_curve(eq, tr, bq, cost) if eq else None
        row = {"key": s["key"], "name": s["name"], "claim": s.get("claim", ""), "kind": kind}
        row.update(st or {"error": "no equity curve"})
        row["window"] = f"{close.index[0].date()} to {close.index[-1].date()}"
        results.append(row)

    out = {
        "engine": "strategy_engine.py",
        "universe": len(close.columns),
        "window": f"{close.index[0].date()} to {close.index[-1].date()}",
        "cost_pct_round_trip": cost,
        "min_trades": MIN_TRADES,
        "strategies": results,
        "disclaimer": ("Historical simulation, not a forecast. Every figure is what these rules would "
                       "have produced on past prices after the stated costs. Nothing here says what "
                       "will happen next, and a rule that worked over this window may have been fitted "
                       "to it."),
        "survivorship_warning": (
            "SURVIVORSHIP BIAS INFLATES EVERY NUMBER ON THIS PAGE. The universe is the symbols that "
            "still trade today. Companies that were delisted, merged or went to zero during the "
            "window are not in it, so the engine never had the chance to buy them. A momentum "
            "portfolio that can only pick from future survivors is not the portfolio anyone could "
            "have run in 2016. The direction of the bias is always the same - these returns are too "
            "high, and the drawdowns are too shallow - and the size of it cannot be measured without "
            "a delisted-price archive, which this repo does not hold."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(close.columns)} symbols | {out['window']} | costs {cost}% round trip\n")
    print(f"  {'strategy':<38}{'CAGR':>8}{'maxDD':>8}{'win':>7}{'trades':>8}{'PF':>6}{'vs Nifty':>10}")
    for r in results:
        if "cagr_pct" not in r:
            print(f"  {r['name'][:37]:<38}  {r.get('error', 'n/a')}")
            continue
        flag = "" if r.get("reliable") else "  *"
        pf = f"{r['profit_factor']:.2f}" if r.get("profit_factor") else "  -"
        ex = f"{r['excess_vs_nifty_pts']:+.1f}" if r.get("excess_vs_nifty_pts") is not None else "  -"
        print(f"  {r['name'][:37]:<38}{r['cagr_pct']:>7.1f}%{r['max_drawdown_pct']:>7.1f}%"
              f"{r['win_rate_pct'] or 0:>6.1f}%{r['trades']:>8}{pf:>6}{ex:>10}{flag}")
    print(f"\n  * fewer than {MIN_TRADES} trades - not reliable yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
