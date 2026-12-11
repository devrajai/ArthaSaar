#!/usr/bin/env python3
"""
rule_backtest.py - test a rule against your own history, and against its own shuffled self.

THE NULL TEST IS THE POINT. Any rule tested on enough variants will find one that looks good on the
past. This harness runs the rule, then runs the same rule with its signal shifted sideways in time -
the on/off pattern preserved, the timing against prices destroyed. If the real rule cannot beat most
of its shifted copies, it has no timing edge; it just happened to sit on the right days.

That test does not prove a rule works. It catches the common case of a rule that only looks like it
does.

WHAT ELSE IT DOES
  - splits the history in two and reports both halves, so the second is not a second look at the
    same data
  - sizes every trade to risk a fixed fraction of cash, with the stop at a multiple of ATR
  - acts on the next open after a signal, never on the close that produced it
  - charges a cost per side
  - never uses leverage: position size is capped by available cash

WHAT IT DOES NOT DO
  - it does not model F&O lots, margin, circuit limits, liquidity gaps or taxes
  - it does not pick stocks or recommend anything
  - a good result on the past is not a forecast

Usage
-----
  python rule_backtest.py --symbol RELIANCE --rule ma_cross
  python rule_backtest.py --symbol RELIANCE --rule breakout --null 200
  python rule_backtest.py --symbol TCS --rule rsi --risk-pct 0.5 --cost-bps 15
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

DATA = Path("data/stock_history")


def _pd():
    try:
        import pandas as pd
        return pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required: pip install pandas pyarrow")


def load(symbol: str, data_dir: Path):
    pd = _pd()
    s = str(symbol).upper().replace(".NS", "").replace("_NS", "")
    p = data_dir / f"{s}_NS.parquet"
    if not p.exists():
        raise SystemExit(f"no data for {s}: {p} not found")
    df = pd.read_parquet(p)
    need = {"date", "open", "high", "low", "close"}
    if not need.issubset(df.columns):
        raise SystemExit(f"{p} is missing {need - set(df.columns)}")
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    if len(df) < 300:
        raise SystemExit(f"{s} has only {len(df)} bars - too few for a two-period test")
    return df


def atr_series(df, n: int = 14):
    hi, lo, cl = df["high"], df["low"], df["close"]
    prev = cl.shift(1)
    tr = (hi - lo).abs()
    tr = tr.combine((hi - prev).abs(), max).combine((lo - prev).abs(), max)
    return tr.rolling(n).mean()


def signal(df, rule: str):
    """A boolean series: True means 'be long from the next open'."""
    pd = _pd()
    c = df["close"]
    if rule == "ma_cross":
        fast, slow = c.rolling(20).mean(), c.rolling(100).mean()
        return (fast > slow).fillna(False)
    if rule == "breakout":
        hi20 = df["high"].rolling(20).max().shift(1)
        return (c > hi20).fillna(False)
    if rule == "rsi":
        d = c.diff()
        up = d.clip(lower=0).rolling(14).mean()
        dn = (-d.clip(upper=0)).rolling(14).mean()
        rs = up / dn.replace(0, 1e-9)
        rsi = 100 - 100 / (1 + rs)
        return (rsi < 40).fillna(False)
    if rule == "momentum":
        return (c / c.shift(60) - 1 > 0).fillna(False)
    if rule == "pcr_low":
        p = pcr_percentile(pcr_series(df))
        return pd.Series([x is not None and x <= 0.20 for x in p])
    if rule == "pcr_high":
        p = pcr_percentile(pcr_series(df))
        return pd.Series([x is not None and x >= 0.80 for x in p])
    raise SystemExit(f"unknown rule {rule!r}: ma_cross, breakout, rsi or momentum")


OI_FILE = Path("docs/oi_history.json")


def pcr_series(df, index: str = "N"):
    """PCR by date for one index, aligned to the bars in df.

    oi_history.json carries the put-call ratio and the spot per session, not raw open interest, so a
    true long-buildup quadrant cannot be rebuilt from it. What it carries is enough for the two
    questions a quadrant is used to answer: is positioning stretched, and is it moving with price.

    A day with no PCR gets None, and a rule built on it treats that as no signal rather than carrying
    the last value forward - carrying it forward would invent positioning on a day nobody measured.
    """
    try:
        d = json.loads(OI_FILE.read_text())
    except Exception:
        raise SystemExit(f"{OI_FILE} not found - the PCR rules need it")
    by_date = {}
    for r in d.get("series", []):
        if r.get("i") != index:
            continue
        v = r.get("p")
        if v is None:
            continue
        by_date[str(r.get("d"))[:10]] = float(v)
    return [by_date.get(str(row["date"])[:10]) for _, row in df.iterrows()]


def pcr_percentile(vals, window: int = 250):
    """Where today's PCR sits in its own recent range, 0 to 1. None until the window fills."""
    out, hist = [], []
    for v in vals:
        if v is None:
            out.append(None)
            continue
        hist.append(v)
        if len(hist) < 60:
            out.append(None)
            continue
        w = hist[-window:]
        out.append(sum(1 for x in w if x < v) / len(w))
    return out


def run(df, sig, risk_pct: float, atr_mult: float, cost_bps: float):
    """Walk the bars, enter on the open after a signal, exit when the signal drops or the stop hits."""
    cash = 100000.0
    equity_curve = []
    trades = []
    pos = None            # dict(qty, entry, stop, entry_i)
    atr = atr_series(df)
    for i in range(1, len(df)):
        row = df.iloc[i]
        o, hi, lo, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])

        if pos:
            # stop checked against the low of the bar, before any exit on signal
            if lo <= pos["stop"]:
                exit_px = min(o, pos["stop"])          # a gap fills at the open, not the stop
                cash += pos["qty"] * exit_px * (1 - cost_bps / 10000)
                trades.append((exit_px - pos["entry"]) / (pos["entry"] - pos["stop0"]))
                pos = None
            elif not bool(sig.iloc[i - 1]):
                cash += pos["qty"] * o * (1 - cost_bps / 10000)
                trades.append((o - pos["entry"]) / (pos["entry"] - pos["stop0"]))
                pos = None

        if pos is None and bool(sig.iloc[i - 1]) and i > 20:
            a = float(atr.iloc[i - 1] or 0)
            if a > 0 and o > a * atr_mult:
                stop = o - a * atr_mult
                risk_per_share = o - stop
                budget = cash * risk_pct / 100
                qty = int(min(budget // risk_per_share, cash // o))
                if qty > 0:
                    cash -= qty * o * (1 + cost_bps / 10000)
                    pos = {"qty": qty, "entry": o, "stop": stop, "stop0": stop, "entry_i": i}

        equity = cash + (pos["qty"] * c if pos else 0)
        equity_curve.append(equity)

    if pos:
        c = float(df.iloc[-1]["close"])
        cash += pos["qty"] * c * (1 - cost_bps / 10000)
        trades.append((c - pos["entry"]) / (pos["entry"] - pos["stop0"]))

    final = cash
    peak, maxdd = 0.0, 0.0
    for e in equity_curve:
        peak = max(peak, e)
        if peak:
            maxdd = max(maxdd, (peak - e) / peak * 100)
    return {
        "final": final,
        "return_pct": (final / 100000.0 - 1) * 100,
        "trades": len(trades),
        "win_pct": (sum(1 for t in trades if t > 0) / len(trades) * 100) if trades else 0.0,
        "avg_r": statistics.mean(trades) if trades else 0.0,
        "max_dd_pct": maxdd,
    }


def shifted(sig, k: int):
    """The signal with its on/off pattern moved k bars sideways, wrapping at the ends.

    Timing against prices is broken; the share of days in the market is preserved. That is the whole
    point: a rule with no timing edge should do about as well as its shifted copies.
    """
    vals = list(sig)
    n = len(vals)
    k = k % n
    return vals[-k:] + vals[:-k] if k else vals


def main() -> int:
    ap = argparse.ArgumentParser(description="Backtest a rule with an out-of-sample split and a null test.")
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--rule", default="ma_cross",
                    choices=["ma_cross", "breakout", "rsi", "momentum", "pcr_low", "pcr_high"])
    ap.add_argument("--risk-pct", type=float, default=1.0)
    ap.add_argument("--atr-mult", type=float, default=2.0)
    ap.add_argument("--cost-bps", type=float, default=10.0)
    ap.add_argument("--null", type=int, default=0, help="How many shifted copies to run (0 = skip)")
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    df = load(args.symbol, Path(args.data))
    sig = signal(df, args.rule)
    half = len(df) // 2
    out = {}

    for name, sl in (("in_sample", slice(0, half)), ("out_sample", slice(half, len(df)))):
        sub = df.iloc[sl].reset_index(drop=True)
        ss = sig.iloc[sl].reset_index(drop=True)
        out[name] = run(sub, ss, args.risk_pct, args.atr_mult, args.cost_bps)

    result = {"symbol": args.symbol.upper(), "rule": args.rule,
              "bars": len(df), "in_sample": out["in_sample"], "out_sample": out["out_sample"]}

    if args.null:
        full = run(df, sig, args.risk_pct, args.atr_mult, args.cost_bps)
        rng = random.Random(19)
        beats = 0
        base = full["return_pct"]
        for _ in range(args.null):
            k = rng.randrange(30, len(df) - 30)
            sh = shifted(sig, k)
            pd = _pd()
            r = run(df, pd.Series(sh), args.risk_pct, args.atr_mult, args.cost_bps)
            if r["return_pct"] >= base:
                beats += 1
        result["null"] = {"runs": args.null, "real_return_pct": round(base, 2),
                          "shifted_did_as_well_pct": round(beats / args.null * 100, 1)}

    if args.json:
        print(json.dumps(result, indent=2))
        return 0

    print(f"{result['symbol']}  {result['rule']}  {result['bars']:,} bars")
    for k in ("in_sample", "out_sample"):
        r = out[k]
        print(f"  {k:<11} return {r['return_pct']:>+8.1f}%   trades {r['trades']:>4}   "
              f"win {r['win_pct']:>5.1f}%   avg {r['avg_r']:>+5.2f}R   maxDD {r['max_dd_pct']:>5.1f}%")
    if args.null:
        n = result["null"]
        print()
        print(f"  null test: {n['runs']} shifted copies, {n['shifted_did_as_well_pct']}% did at least "
              f"as well as the real rule.")
        # A RULE CAN BEAT ITS SHUFFLED COPIES AND STILL LOSE MONEY. The null test asks whether the
        # timing carries information; it does not ask whether the result is worth having. Saying
        # "some edge" about a rule that lost money in both halves is the sort of half-truth that
        # makes a backtest dangerous, so the return is stated first and the null second.
        lost = out["out_sample"]["return_pct"] < 0
        if n["shifted_did_as_well_pct"] >= 50:
            print("  The rule did no better than its own shuffled self. No timing edge.")
        elif n["shifted_did_as_well_pct"] >= 20:
            print("  Beats most of its shuffled copies, but a fifth or more still matched it. Weak.")
        else:
            print("  Fewer than a fifth of shifted copies matched it. Encouraging, not proof.")
        if lost:
            print("  AND IT LOST MONEY OUT OF SAMPLE ANYWAY. Beating a shuffled copy of a losing rule")
            print("  is not an edge worth trading - both facts have to hold for the rule to matter.")
    print()
    print("Past data only. Costs are an assumption, taxes and lots are not modelled, and nothing")
    print("here recommends a stock or a strategy.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
