#!/usr/bin/env python3
"""
build_strategy_tester.py - a grid of strategies against symbols, so a choice shows a measured result.

WHAT THIS IS FOR. A strategy tester that lets someone pick a strategy and a stock needs an answer for
that combination. Computing it in the browser is impossible - the history is on the server. Computing
it on demand for every visitor is expensive and slow. So it is precomputed: every strategy against
every symbol in a fixed list, each with its out-of-sample return, its win rate, and whether it beat
its own time-shuffled self.

WHY THE NULL COLUMN IS NOT OPTIONAL. A grid of returns alone is a menu of the best-looking numbers.
Adding "did this beat its own shuffled self" turns it into a record: a strategy that cannot beat a
version of itself with the timing broken has no edge, whatever its return says.

WHAT IT DOES NOT COVER. Option strategies need a decade of option chains and this repo holds 241
sessions, so they are listed with a reason rather than a number. Intraday strategies need minute bars
for ten years. A grid that filled those in would be inventing.

Usage
-----
  python build_strategy_tester.py --candles data/stock_history --out docs/strategy_tester.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

STRATEGIES = [
    ("ma_cross", "20/100-day moving average cross", "Long when the 20-day average is above the 100-day"),
    ("breakout", "20-day high breakout", "Long when the close exceeds the highest high of the last 20 sessions"),
    ("rsi", "RSI below 40", "Long when 14-day RSI falls under 40"),
    ("momentum", "60-day momentum", "Long when the price is higher than it was 60 sessions ago"),
]

UNSUPPORTED = [
    ("Short strangle", "Needs ten years of option chains; this repo holds 241 sessions"),
    ("Iron condor", "Same - option chains"),
    ("Calendar and diagonal spreads", "Needs two expiries priced on the same day, for a decade"),
    ("Gamma scalping", "Needs intraday bars and a live delta hedge"),
    ("Expiry-day theta", "Needs expiry-day chains across years"),
    ("Opening range breakout", "Only 66 sessions of intraday bars are held"),
    ("BTST / STBT", "Testable on daily data - and the costs take the edge; see the strategy lab"),
]

SYMBOLS = 120
HORIZON_HALF = None       # split the history in two


def _pd():
    import pandas as pd
    return pd


def load(sym, d: Path):
    pd = _pd()
    f = d / f"{sym}_NS.parquet"
    if not f.exists():
        return None
    try:
        df = pd.read_parquet(f, columns=["date", "open", "high", "low", "close"]).dropna()
    except Exception:
        return None
    if len(df) < 500:
        return None
    return df.sort_values("date").reset_index(drop=True)


def signal(df, rule):
    c = df["close"]
    if rule == "ma_cross":
        return (c.rolling(20).mean() > c.rolling(100).mean()).fillna(False)
    if rule == "breakout":
        return (c > df["high"].rolling(20).max().shift(1)).fillna(False)
    if rule == "rsi":
        d = c.diff()
        up = d.clip(lower=0).rolling(14).mean()
        dn = (-d.clip(upper=0)).rolling(14).mean()
        rs = up / dn.replace(0, 1e-9)
        return ((100 - 100 / (1 + rs)) < 40).fillna(False)
    if rule == "momentum":
        return (c / c.shift(60) - 1 > 0).fillna(False)
    return None


def run(df, sig, risk_pct=1.0, atr_mult=2.0, cost_bps=10.0):
    """Same engine as rule_backtest: next-open entry, ATR stop, no leverage."""
    pd = _pd()
    hi, lo, cl = df["high"], df["low"], df["close"]
    prev = cl.shift(1)
    tr = (hi - lo).abs().combine((hi - prev).abs(), max).combine((lo - prev).abs(), max)
    atr = tr.rolling(14).mean()
    cash = 100000.0
    trades, pos = [], None
    for i in range(1, len(df)):
        row = df.iloc[i]
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        if pos:
            if l <= pos["stop"]:
                px = min(o, pos["stop"])
                cash += pos["qty"] * px * (1 - cost_bps / 10000)
                trades.append((px - pos["entry"]) / (pos["entry"] - pos["stop0"]))
                pos = None
            elif not bool(sig.iloc[i - 1]):
                cash += pos["qty"] * o * (1 - cost_bps / 10000)
                trades.append((o - pos["entry"]) / (pos["entry"] - pos["stop0"]))
                pos = None
        if pos is None and bool(sig.iloc[i - 1]) and i > 20:
            a = float(atr.iloc[i - 1] or 0)
            if a > 0 and o > a * atr_mult:
                stop = o - a * atr_mult
                risk = o - stop
                qty = int(min(cash * risk_pct / 100 / risk, cash // o))
                if qty > 0:
                    cash -= qty * o * (1 + cost_bps / 10000)
                    pos = {"qty": qty, "entry": o, "stop": stop, "stop0": stop}
    if pos:
        c = float(df.iloc[-1]["close"])
        cash += pos["qty"] * c * (1 - cost_bps / 10000)
        trades.append((c - pos["entry"]) / (pos["entry"] - pos["stop0"]))
    return {
        "return_pct": round((cash / 100000.0 - 1) * 100, 1),
        "trades": len(trades),
        "win_pct": round(sum(1 for t in trades if t > 0) / len(trades) * 100, 1) if trades else 0.0,
    }


def shifted(sig, k):
    v = list(sig)
    n = len(v)
    k = k % n
    return v[-k:] + v[:-k] if k else v


def main() -> int:
    ap = argparse.ArgumentParser(description="Precompute a strategy x symbol grid.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    ap.add_argument("--symbols", type=int, default=SYMBOLS)
    ap.add_argument("--null", type=int, default=6, help="Shifted copies per pair (0 = skip)")
    args = ap.parse_args()

    d = Path(args.candles)
    if not d.exists():
        raise SystemExit(f"{d} not found")
    files = sorted(d.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    rng0 = random.Random(11)
    picked = rng0.sample(files, min(args.symbols, len(files)))
    pd = _pd()

    grid = {}
    for f in picked:
        sym = f.name.replace("_NS.parquet", "")
        df = load(sym, d)
        if df is None:
            continue
        row = {}
        for rule, _label, _desc in STRATEGIES:
            try:
                sig = signal(df, rule)
            except Exception:
                continue
            if sig is None or not bool(sig.any()):
                continue
            half = len(df) // 2
            sub = df.iloc[half:].reset_index(drop=True)
            ss = sig.iloc[half:].reset_index(drop=True)
            if len(sub) < 60:
                continue
            r = run(sub, ss)
            beat = None
            if args.null:
                base = run(df, sig)["return_pct"]
                rng = random.Random(19)
                worse = 0
                for _ in range(args.null):
                    k = rng.randrange(30, len(df) - 30)
                    rr = run(df, pd.Series(shifted(sig, k)))
                    if rr["return_pct"] < base:
                        worse += 1
                beat = round(worse / args.null * 100, 0)
            r["beat_shuffled_pct"] = beat
            row[rule] = r
        if row:
            grid[sym] = row

    if not grid:
        raise SystemExit("no symbol produced a result")

    # per-strategy summary across the grid
    summary = {}
    for rule, label, desc in STRATEGIES:
        vals = [g[rule] for g in grid.values() if rule in g]
        if not vals:
            continue
        rets = [v["return_pct"] for v in vals]
        beats = [v["beat_shuffled_pct"] for v in vals if v.get("beat_shuffled_pct") is not None]
        summary[rule] = {
            "label": label, "description": desc, "symbols": len(vals),
            "median_return_pct": round(statistics.median(rets), 1),
            "share_profitable_pct": round(sum(1 for x in rets if x > 0) / len(rets) * 100, 1),
            "median_beat_shuffled_pct": round(statistics.median(beats), 0) if beats else None,
        }

    out = {
        "strategies": summary,
        "unsupported": [{"name": n, "why": w} for n, w in UNSUPPORTED],
        "symbols": grid,
        "symbol_count": len(grid),
        "note": ("Out-of-sample returns after costs, split halfway through each symbol's history. "
                 "beat_shuffled_pct is the share of time-shifted copies of the same signal that this "
                 "rule beat - a rule that cannot clear 50 has no timing edge, whatever its return. "
                 "Option and intraday strategies are listed with a reason instead of a number, "
                 "because the data to compute them is not held."),
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        print(f"wrote {args.out}")

    print(f"{len(grid)} symbols x {len(summary)} strategies")
    for rule, s in summary.items():
        print(f"  {rule:<10} median {s['median_return_pct']:>+6.1f}%  "
              f"profitable on {s['share_profitable_pct']:>5.1f}%  "
              f"beat shuffled {s['median_beat_shuffled_pct']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
