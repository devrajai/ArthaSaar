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


def runs_of(sig):
    """[(start, length), ...] for each consecutive block of True in the signal.

    One run is one trade in run(): entry happens when the signal turns on and the position closes
    when it turns off. So the number of runs IS the number of trades, and the run lengths ARE the
    holding periods.
    """
    out, start = [], None
    for i, v in enumerate(sig):
        if bool(v) and start is None:
            start = i
        elif not bool(v) and start is not None:
            out.append((start, i - start))
            start = None
    if start is not None:
        out.append((start, len(sig) - start))
    return out


def permute_signal(sig, rng):
    """Same runs, same lengths, random start positions - a null that holds the cost constant.

    WHY NOT A SHIFT. This file used to rotate the whole signal by k bars. That preserves the share
    of days in the market but not the number of trades: a run that crosses the wrap point is split
    into two, so the shifted copy can trade a different number of times and pay different costs than
    the real rule. A null whose costs differ from the rule's is not a null - it is a second
    backtest with a different fee schedule, and it biases the rule upward. The same objection
    killed the block-shuffle version in the F&O harness.

    Placing the same blocks at random starts keeps trades and holding periods identical, so the only
    thing destroyed is the timing against prices. That is the question being asked.
    """
    n = len(sig)
    out = [False] * n
    runs = runs_of(sig)
    # Free slots first, then place each run into one of them. Forcing a run onto an occupied
    # stretch MERGES it with the run already there, which quietly reduces the number of trades -
    # and fewer trades means less cost, which is the exact bias this null exists to avoid. So a
    # run is only ever placed into genuinely free space; if a slot is too short it is shortened
    # to fit rather than stacked.
    for start, length in runs:
        placed = False
        for _ in range(200):
            length_try = max(1, min(length, n - 2))
            s0 = rng.randrange(1, max(2, n - length_try))
            # A run must not touch the run next to it either. Two runs placed side by side MERGE
            # into one longer run - one trade instead of two, half the cost, and the null quietly
            # becomes a cheaper strategy than the rule it is supposed to match.
            free = (not any(out[s0:s0 + length_try])
                    and not (s0 > 0 and out[s0 - 1])
                    and not (s0 + length_try < n and out[s0 + length_try]))
            if free:
                for j in range(s0, s0 + length_try):
                    out[j] = True
                placed = True
                break
        if placed:
            continue
        # no clear stretch found: shrink until one fits, so the trade still exists
        for cut in range(min(length, n - 2) - 1, 0, -1):
            s0 = rng.randrange(1, max(2, n - cut))
            if (not any(out[s0:s0 + cut])
                    and not (s0 > 0 and out[s0 - 1])
                    and not (s0 + cut < n and out[s0 + cut])):
                for j in range(s0, s0 + cut):
                    out[j] = True
                break
    return out


def run_universe(rule: str, data_dir: Path, limit: int, risk_pct: float, atr_mult: float,
                 cost_bps: float, null: int, seed: int):
    """Run one rule across every symbol and report the distribution, not one stock's story.

    ONE STOCK PROVES NOTHING. A rule that returns +16 per cent on RELIANCE tells you about RELIANCE
    that year, not about the rule. Running the same rule across hundreds of symbols answers the
    question that matters: does it work on average, and how often does it beat its own shuffled self
    when the shuffling is done per symbol.

    Reported per symbol: out-of-sample return after costs, and the share of that symbol's shifted
    copies that did at least as well. A rule with a real edge should beat most shifted copies on most
    symbols - not on one.
    """
    files = sorted(data_dir.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {data_dir}")
    if limit:
        rng0 = random.Random(seed)
        files = rng0.sample(files, min(limit, len(files)))

    rows = []
    for i, f in enumerate(files, 1):
        sym = f.name.replace("_NS.parquet", "")
        try:
            df = load(sym, data_dir)
        except SystemExit:
            continue
        except Exception:
            continue
        try:
            sig = signal(df, rule)
        except SystemExit:
            raise
        except Exception:
            continue
        half = len(df) // 2
        sub = df.iloc[half:].reset_index(drop=True)
        ss = sig.iloc[half:].reset_index(drop=True)
        if len(sub) < 60:
            continue
        r = run(sub, ss, risk_pct, atr_mult, cost_bps)

        # BUY AND HOLD, on the same window the rule was scored on. Comparing a rule only against
        # zero says nothing: in a market that rose, any long rule "works". This is the bar the rule
        # actually has to clear.
        try:
            bh = (float(sub["close"].iloc[-1]) / float(sub["close"].iloc[0]) - 1) * 100
        except Exception:
            bh = None

        beat = None
        null_share = None
        if null:
            pd = _pd()
            base = run(df, sig, risk_pct, atr_mult, cost_bps)["return_pct"]
            rng = random.Random(seed + i)
            worse = 0
            for _ in range(null):
                perm = permute_signal(list(sig), rng)
                rr = run(df, pd.Series(perm), risk_pct, atr_mult, cost_bps)
                if rr["return_pct"] < base:
                    worse += 1
            beat = worse / null * 100            # share of permutations the rule beat
            null_share = 100 - beat              # share that did at least as well as the rule
        rows.append({"symbol": sym, "return_pct": r["return_pct"], "trades": r["trades"],
                     "win_pct": r["win_pct"], "max_dd_pct": r["max_dd_pct"],
                     "bh_pct": round(bh, 2) if bh is not None else None,
                     "beat_pct": beat, "null_share_pct": null_share})
        if i % 25 == 0:
            print(f"  ... {i}/{len(files)}", flush=True)

    if not rows:
        raise SystemExit("no symbol produced a usable result")
    rets = sorted(x["return_pct"] for x in rows)
    n = len(rets)
    med = statistics.median(rets)
    beats = [x["beat_pct"] for x in rows if x["beat_pct"] is not None]
    return {
        "rule": rule, "symbols": n, "null_runs": null,
        "median_return_pct": round(med, 2),
        "mean_return_pct": round(statistics.mean(rets), 2),
        "p25_return_pct": round(rets[int(0.25 * n)], 2),
        "p75_return_pct": round(rets[int(0.75 * n)], 2),
        "share_profitable_pct": round(sum(1 for r in rets if r > 0) / n * 100, 1),
        "median_trades": int(statistics.median([x["trades"] for x in rows])),
        "median_win_pct": round(statistics.median([x["win_pct"] for x in rows]), 1),
        "median_beat_shuffled_pct": round(statistics.median(beats), 1) if beats else None,
        "share_beating_half_shuffled_pct":
            round(sum(1 for b in beats if b > 50) / len(beats) * 100, 1) if beats else None,
        "median_buy_hold_pct": round(statistics.median([x["bh_pct"] for x in rows
                                                         if x["bh_pct"] is not None]), 2)
                                if any(x["bh_pct"] is not None for x in rows) else None,
        "share_beating_buy_hold_pct": round(sum(1 for x in rows if x["bh_pct"] is not None
                                                and x["return_pct"] > x["bh_pct"])
                                            / max(1, sum(1 for x in rows if x["bh_pct"] is not None)) * 100, 1)
                                      if any(x["bh_pct"] is not None for x in rows) else None,
        "median_null_share_pct": round(statistics.median([x["null_share_pct"] for x in rows
                                                          if x["null_share_pct"] is not None]), 1)
                                 if any(x["null_share_pct"] is not None for x in rows) else None,
        "best": max(rows, key=lambda x: x["return_pct"]),
        "worst": min(rows, key=lambda x: x["return_pct"]),
    }


def self_test(walks: int = 40, null_runs: int = 60, seed: int = 7) -> int:
    """Two checks, because there are two different questions.

    CHECK 1 - IS THE NULL CALIBRATED? The signal here is RANDOM: a coin-flip pattern that knows
    nothing about the prices it is traded on. No rule can have a timing edge on data it never saw,
    so random entry timing should do at least as well as that signal about half the time. A null
    share near 0.50 means permute_signal() is unbiased - same trades, same costs, only the timing
    destroyed. If this check drifts, the null is broken and every number it produces is suspect.

    CHECK 2 - WHAT DOES A REAL RULE DO ON NOISE? ma_cross is DERIVED from prices: it turns on
    after a rise. On a random walk that means it enters after a local high, and a tight ATR stop
    takes it out on the pullback, so it should do WORSE than random timing. A null share above 0.5
    here is a true statement about the rule, not a fault in the harness. The first version of this
    test used ma_cross for check 1 as well and read 0.63 as "the null is biased" - it was the rule
    that was bad, and the test was asking the wrong question.
    """
    pd = _pd()
    rng = random.Random(seed)
    cal_shares, rule_shares = [], []

    def walk(n=400):
        price = 100.0
        rows = []
        for _ in range(n):
            price *= (1 + rng.gauss(0.0003, 0.014))
            o = price * (1 + rng.gauss(0, 0.002))
            rows.append({"date": "d", "open": o, "high": max(o, price) * 1.004,
                         "low": min(o, price) * 0.996, "close": price})
        return pd.DataFrame(rows)

    def null_share(df, sig):
        base = run(df, sig, 1.0, 2.0, 10)["return_pct"]
        worse = 0
        for _ in range(null_runs):
            if run(df, pd.Series(permute_signal(list(sig), rng)), 1.0, 2.0, 10)["return_pct"] < base:
                worse += 1
        return (null_runs - worse) / null_runs

    for _ in range(walks):
        df = walk()
        # a signal with the same shape a rule produces - blocks, not single days - but drawn
        # independently of the prices
        rand_sig = [False] * len(df)
        i = 5
        while i < len(df) - 30:
            if rng.random() < 0.55:
                length = rng.randrange(8, 45)
                for j in range(i, min(len(df), i + length)):
                    rand_sig[j] = True
                i += length
            i += rng.randrange(3, 20)
        cal_shares.append(null_share(df, pd.Series(rand_sig)))
        rule_shares.append(null_share(df, signal(df, "ma_cross")))

    cal = sum(cal_shares) / len(cal_shares)
    rule = sum(rule_shares) / len(rule_shares)
    print("self-test: %d random walks, %d permutations each" % (walks, null_runs))
    print("  check 1  null share on a RANDOM signal   %.3f   (must be about 0.50)" % cal)
    print("           spread                          %.2f - %.2f" % (min(cal_shares), max(cal_shares)))
    print("  check 2  null share for ma_cross          %.3f   (below 0.50 = the rule beats random"
          " timing; above = it does not)" % rule)
    ok = 0.42 <= cal <= 0.58
    print("  verdict  %s" % ("null is calibrated" if ok
          else "NULL IS BIASED - do not trust the null share it reports"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Backtest a rule with an out-of-sample split and a null test.")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--symbol", default="")
    ap.add_argument("--rule", default="ma_cross",
                    choices=["ma_cross", "breakout", "rsi", "momentum", "pcr_low", "pcr_high"])
    ap.add_argument("--risk-pct", type=float, default=1.0)
    ap.add_argument("--atr-mult", type=float, default=2.0)
    ap.add_argument("--cost-bps", type=float, default=10.0)
    ap.add_argument("--null", type=int, default=0, help="How many shifted copies to run (0 = skip)")
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--universe", action="store_true",
                    help="Run the rule across many symbols and report the distribution")
    ap.add_argument("--limit", type=int, default=200,
                    help="How many symbols to sample in universe mode (0 = all)")
    ap.add_argument("--seed", type=int, default=19)
    args = ap.parse_args()
    if getattr(args, "self_test", False):
        return self_test()

    if args.universe:
        u = run_universe(args.rule, Path(args.data), args.limit, args.risk_pct,
                         args.atr_mult, args.cost_bps, args.null, args.seed)
        if args.json:
            print(json.dumps(u, indent=2))
            return 0
        print(f"universe: {u['symbols']} symbols, rule {u['rule']}, out-of-sample only")
        print()
        print(f"  median return   {u['median_return_pct']:>+8.1f}%")
        print(f"  mean return     {u['mean_return_pct']:>+8.1f}%")
        print(f"  quartiles       {u['p25_return_pct']:>+8.1f}%  to  {u['p75_return_pct']:>+7.1f}%")
        print(f"  profitable on   {u['share_profitable_pct']:>8.1f}% of symbols")
        print(f"  median trades   {u['median_trades']:>8}")
        print(f"  median win rate {u['median_win_pct']:>8.1f}%")
        if u.get("median_buy_hold_pct") is not None:
            print(f"  buy and hold, same window  {u['median_buy_hold_pct']:+.1f}% median")
            print(f"  beat buy and hold on       {u['share_beating_buy_hold_pct']:.0f}% of symbols")
        if u.get("median_null_share_pct") is not None:
            # LOWER IS BETTER. The null share is how often random entry timing, with the same
            # trades and the same costs, did at least as well as the rule. 50 means the timing is
            # worth nothing; a real edge pushes it well below.
            print(f"  null share, median         {u['median_null_share_pct']:.0f}%   "
                  "(random timing did at least as well; lower is better)")
        if u["median_beat_shuffled_pct"] is not None:
            print()
            # the same fact as the null share above, from the other side - kept because "on how
            # many symbols" is a different question from "by how much"
            print(f"  beat random timing on more than half its permutations on "
                  f"{u['share_beating_half_shuffled_pct']:.0f}% of symbols")
            if u["share_beating_half_shuffled_pct"] < 60:
                print("  That is not an edge. A rule with one would clear half on most symbols,")
                print("  not on a minority of them.")
        # BEATING A SHUFFLED COPY IS NOT THE SAME AS MAKING MONEY. The null test asks whether the
        # timing carries information; it says nothing about whether the information is worth the
        # costs. A rule can beat 83 per cent of its shuffled copies and still return 1.4 per cent at
        # the median while being profitable on barely half the symbols - which is a coin flip with
        # extra steps. Both have to be said.
        if u["share_profitable_pct"] < 55 or abs(u["median_return_pct"]) < 3:
            print()
            print(f"  AND THE MONEY IS NOT THERE. Profitable on {u['share_profitable_pct']:.0f}% of "
                  f"symbols at a median of {u['median_return_pct']:+.1f}%.")
            print("  Information in the timing does not make the rule worth running: after costs it")
            print("  is a coin flip. Both facts have to hold for a rule to matter.")
        print()
        print(f"  best   {u['best']['symbol']:<12} {u['best']['return_pct']:>+8.1f}%")
        print(f"  worst  {u['worst']['symbol']:<12} {u['worst']['return_pct']:>+8.1f}%")
        print()
        print("One stock proves nothing. This is the same rule on every symbol in the sample,")
        print("out of sample, after costs. Past data only; nothing here recommends a stock.")
        return 0

    if not args.symbol:
        raise SystemExit("--symbol is required unless --universe is given")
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
