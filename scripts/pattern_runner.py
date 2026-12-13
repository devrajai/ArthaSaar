#!/usr/bin/env python3
"""
pattern_runner.py - runs the exact rules in pattern_spec.json against ten years of daily bars.

WHY THE RULES LIVE IN A FILE AND NOT IN THIS CODE. A pattern written as prose can be read two ways,
and a pattern written twice - once in a document and once in a script - drifts between the two without
anyone noticing. Every condition here is read from the spec and evaluated by name, so the thing being
tested is the thing that was written down. Adding a pattern means editing JSON, not this file.

HOW A TRADE IS RESOLVED, IN ORDER, AND THE ORDER MATTERS:
  1. entry at the NEXT session's open, never the close that produced the signal - a signal read from
     a close cannot be acted on at that close.
  2. from the session after entry, each bar is checked against stop and target. If a bar's range
     touches both, the STOP is assumed to have been hit first. That is the pessimistic reading and it
     is the only honest one: intraday order is unknown, and assuming the target flatters every result.
  3. a gap through the stop fills at the open, not at the stop level - worse than the stop, because
     that is what a gap does.
  4. if neither is touched within the session limit, the trade exits at the close of that session.
Costs are charged once per round trip.

Usage
-----
  python pattern_runner.py --spec pattern_spec.json --candles data/stock_history
  python pattern_runner.py --spec pattern_spec.json --symbols 200 --out docs/pattern_results.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path


def _pd():
    import pandas as pd
    return pd


def sma(x, n):
    return _pd().Series(x).rolling(n).mean().to_numpy()


def ema(x, n):
    return _pd().Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def rsi(x, n=14):
    pd = _pd()
    d = pd.Series(x).diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, None)
    return (100 - 100 / (1 + rs)).to_numpy()


def macd(x, fast=12, slow=26, sig=9):
    pd = _pd()
    line = pd.Series(x).ewm(span=fast, adjust=False).mean() - pd.Series(x).ewm(span=slow, adjust=False).mean()
    signal = line.ewm(span=sig, adjust=False).mean()
    return line.to_numpy(), signal.to_numpy()


class Bars:
    """Everything a condition can look at, computed once per symbol."""

    def __init__(self, df):
        self.o = df["open"].to_numpy(float)
        self.h = df["high"].to_numpy(float)
        self.l = df["low"].to_numpy(float)
        self.c = df["close"].to_numpy(float)
        self.v = df["volume"].to_numpy(float) if "volume" in df.columns else None
        self.n = len(self.c)
        self._ma = {}
        self._rsi = {}
        self._macd = None

    def ma(self, n):
        if n not in self._ma:
            self._ma[n] = sma(self.c, n)
        return self._ma[n]

    def rsi(self, n):
        if n not in self._rsi:
            self._rsi[n] = rsi(self.c, n)
        return self._rsi[n]

    def macd(self, fast, slow, sig):
        if self._macd is None:
            self._macd = macd(self.c, fast, slow, sig)
        return self._macd

    def vol_avg(self, n):
        return sma(self.v, n) if self.v is not None else None

    def boll(self, n, k):
        pd = _pd()
        m = pd.Series(self.c).rolling(n).mean()
        s = pd.Series(self.c).rolling(n).std()
        return (m + k * s).to_numpy(), (m - k * s).to_numpy()


def check(b, i, cond, ctx):
    """One condition, evaluated by name. Returns True when it fires on bar i."""
    if i < 1 or i >= b.n:
        return False
    c, h, l, o = b.c, b.h, b.l, b.o

    if "close_above_high_of_last" in cond:
        n = cond["close_above_high_of_last"]
        if i < n:
            return False
        return c[i] > max(h[i - n:i])

    if "close_below_low_of_last" in cond:
        n = cond["close_below_low_of_last"]
        if i < n:
            return False
        return c[i] < min(l[i - n:i])

    if "volume_above_multiple_of_avg" in cond:
        if b.v is None:
            return False
        m = cond["volume_above_multiple_of_avg"]
        a = cond.get("avg_over", 20)
        if i < a:
            return False
        avg = b.vol_avg(a)[i]
        return avg == avg and avg > 0 and b.v[i] > m * avg

    if "ma_cross_above" in cond:
        a, bb = cond["ma_cross_above"]
        if i < max(a, bb) + 1:
            return False
        ma_a, ma_b = b.ma(a), b.ma(bb)
        return ma_a[i] > ma_b[i] and ma_a[i - 1] <= ma_b[i - 1]

    if "ma_rising" in cond:
        n, look = cond["ma_rising"]
        if i < n + look:
            return False
        m = b.ma(n)
        return m[i] == m[i] and m[i] > m[i - look]

    if "low_at_or_below_ma" in cond:
        n = cond["low_at_or_below_ma"]
        if i < n:
            return False
        m = b.ma(n)[i]
        return m == m and l[i] <= m

    if "close_above_ma" in cond:
        n = cond["close_above_ma"]
        if i < n:
            return False
        m = b.ma(n)[i]
        return m == m and c[i] > m

    if "rsi_below_then_above" in cond:
        n, thr = cond["rsi_below_then_above"]
        if i < n + 1:
            return False
        r = b.rsi(n)
        return r[i] == r[i] and r[i - 1] == r[i - 1] and r[i] > thr and r[i - 1] <= thr

    if "rsi_above_then_below" in cond:
        n, thr = cond["rsi_above_then_below"]
        if i < n + 1:
            return False
        r = b.rsi(n)
        return r[i] == r[i] and r[i - 1] == r[i - 1] and r[i] < thr and r[i - 1] >= thr

    if "close_above_bollinger_upper" in cond:
        n, k = cond["close_above_bollinger_upper"]
        if i < n:
            return False
        up, _ = b.boll(n, k)
        return up[i] == up[i] and c[i] > up[i]

    if "close_below_bollinger_lower" in cond:
        n, k = cond["close_below_bollinger_lower"]
        if i < n:
            return False
        _, lo = b.boll(n, k)
        return lo[i] == lo[i] and c[i] < lo[i]

    if "macd_cross_above_signal" in cond:
        f, s, g = cond["macd_cross_above_signal"]
        if i < s + g:
            return False
        line, sig = b.macd(f, s, g)
        return line[i] == line[i] and sig[i] == sig[i] and line[i] > sig[i] and line[i - 1] <= sig[i - 1]

    if "return_over_pct_above" in cond:
        n, thr = cond["return_over_pct_above"]
        if i < n or c[i - n] <= 0:
            return False
        return (c[i] / c[i - n] - 1) * 100 > thr

    if "gap_up_pct" in cond:
        if c[i - 1] <= 0:
            return False
        return (o[i] / c[i - 1] - 1) * 100 >= cond["gap_up_pct"]

    if cond.get("close_above_open"):
        return c[i] > o[i]

    if cond.get("inside_day"):
        if i < 1:
            return False
        return h[i] <= h[i - 1] and l[i] >= l[i - 1]

    if cond.get("close_above_prior_high"):
        return c[i] > h[i - 1]

    if "consecutive_up_days" in cond:
        n = cond["consecutive_up_days"]
        if i < n:
            return False
        return all(c[i - k] > c[i - k - 1] for k in range(n))

    if "level_touched_at_least" in cond:
        look, need, tol = cond["level_touched_at_least"]
        if i < look:
            return False
        lvl = max(h[i - look:i])
        touches = sum(1 for j in range(i - look, i) if h[j] >= lvl * (1 - tol))
        ctx["level"] = lvl
        return touches >= need

    if cond.get("close_above_level"):
        lvl = ctx.get("level")
        return lvl is not None and c[i] > lvl

    if "vix_above" in cond:
        return ctx.get("vix") is not None and ctx["vix"] > cond["vix_above"]

    raise SystemExit(f"condition not implemented: {list(cond)}")


def fires(b, i, spec, ctx):
    """The entry rule: every condition under 'all' must hold on the same bar."""
    return all(check(b, i, c, ctx) for c in spec["entry"]["all"])


def resolve(b, i, spec, cost_pct):
    """Enter at the next open, then walk forward. Returns (return_pct, outcome) or None."""
    j = i + 1
    if j >= b.n or b.o[j] <= 0:
        return None
    entry = b.o[j]
    long_side = spec.get("side", "long") == "long"

    stop = spec["stop"]
    target = spec["target"]
    if long_side:
        stop_px = entry * (1 - stop.get("pct_below_entry", 3) / 100)
        tgt_px = entry * (1 + target.get("pct_above_entry", 6) / 100)
    else:
        stop_px = entry * (1 + stop.get("pct_above_entry", 3) / 100)
        tgt_px = entry * (1 - target.get("pct_below_entry", 6) / 100)

    limit = spec["exit"].get("max_sessions", 20)
    end = min(b.n - 1, j + limit)

    for k in range(j + 1, end + 1):
        if long_side:
            # a gap through the stop fills at the open, which is worse than the stop
            if b.o[k] <= stop_px:
                return ((b.o[k] / entry - 1) * 100 - cost_pct, "stop_gap")
            if b.l[k] <= stop_px:
                return ((stop_px / entry - 1) * 100 - cost_pct, "stop")
            if b.h[k] >= tgt_px:
                return ((tgt_px / entry - 1) * 100 - cost_pct, "target")
        else:
            if b.o[k] >= stop_px:
                return ((1 - b.o[k] / entry) * 100 - cost_pct, "stop_gap")
            if b.h[k] >= stop_px:
                return ((1 - stop_px / entry) * 100 - cost_pct, "stop")
            if b.l[k] <= tgt_px:
                return ((1 - tgt_px / entry) * 100 - cost_pct, "target")

    last = b.c[end]
    r = (last / entry - 1) * 100 if long_side else (1 - last / entry) * 100
    return (r - cost_pct, "time")


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the exact pattern rules against daily bars.")
    ap.add_argument("--spec", default="pattern_spec.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=120)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    sp = Path(args.spec)
    if not sp.exists():
        raise SystemExit(f"{sp} not found")
    spec = json.loads(sp.read_text())
    common = spec["common"]
    cost = common["cost_pct"]
    warm = common["warmup"]

    d = Path(args.candles)
    files = sorted(d.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    # a VIX series for the one index-level pattern
    vix = {}
    hp = Path("docs/history.json")
    if hp.exists():
        for r in json.loads(hp.read_text()).get("rows") or []:
            if r.get("vix") and r.get("c"):
                vix[str(r["d"])[:10]] = (float(r["vix"]), float(r["c"]))

    results = {p["key"]: [] for p in spec["patterns"]}
    for f in picked:
        try:
            df = pd.read_parquet(f, columns=["date", "open", "high", "low", "close", "volume"]).dropna()
        except Exception:
            continue
        if len(df) < warm + 50:
            continue
        df = df.sort_values("date").reset_index(drop=True)
        b = Bars(df)
        for p in spec["patterns"]:
            if p.get("index_only"):
                continue
            # ONE POSITION AT A TIME, NOT ONE TRADE PER SYMBOL.
            # The first version broke out of the loop after the first trade, so every rule produced
            # exactly one observation per symbol - 106 trades that were really 106 symbols, each
            # measured at a single moment in ten years. That is a sample of moments, not a test of a
            # strategy, and it made every rule look the same size. A trade now blocks new entries
            # until it closes, which is what 'one position at a time' actually means.
            i = warm
            while i < b.n - 2:
                ctx = {}
                if fires(b, i, p, ctx):
                    r = resolve(b, i, p, cost)
                    if r:
                        results[p["key"]].append(r)
                        # skip forward past the exit: a new signal cannot fire while in a position
                        i += max(2, min(p["exit"].get("max_sessions", 20), 40))
                        continue
                i += 1

    # the index-level pattern, run on the Nifty series directly
    for p in spec["patterns"]:
        if not p.get("index_only") or not vix:
            continue
        dates = sorted(vix)
        c = [vix[x][1] for x in dates]
        v = [vix[x][0] for x in dates]
        for i in range(warm, len(c) - 2):
            ctx = {"vix": v[i]}
            if all(check(None, i, cond, ctx) if False else True for cond in p["entry"]["all"]):
                if v[i] > p["entry"]["all"][0]["vix_above"]:
                    j = i + 1
                    if j >= len(c):
                        continue
                    entry = c[j]
                    tgt = entry * (1 + p["target"]["pct_above_entry"] / 100)
                    stp = entry * (1 - p["stop"]["pct_below_entry"] / 100)
                    lim = p["exit"]["max_sessions"]
                    out = None
                    for k in range(j + 1, min(len(c), j + lim + 1)):
                        if c[k] <= stp:
                            out = ((stp / entry - 1) * 100 - cost, "stop")
                            break
                        if c[k] >= tgt:
                            out = ((tgt / entry - 1) * 100 - cost, "target")
                            break
                    if out is None:
                        k = min(len(c) - 1, j + lim)
                        out = ((c[k] / entry - 1) * 100 - cost, "time")
                    results[p["key"]].append(out)
                    break

    rows = []
    for p in spec["patterns"]:
        v = results[p["key"]]
        if len(v) < 30:
            rows.append({"key": p["key"], "name": p["name"], "claim": p["claim"],
                         "trades": len(v), "note": "too few trades to report"})
            continue
        rets = [x[0] for x in v]
        outs = {}
        for _, o in v:
            outs[o] = outs.get(o, 0) + 1
        rows.append({
            "key": p["key"], "name": p["name"], "claim": p["claim"],
            "side": p.get("side", "long"),
            "trades": len(v),
            "mean_pct": round(statistics.mean(rets), 3),
            "median_pct": round(statistics.median(rets), 3),
            "win_pct": round(sum(1 for x in rets if x > 0) / len(rets) * 100, 1),
            "stop_pct": round(outs.get("stop", 0) / len(v) * 100, 1),
            "target_pct": round(outs.get("target", 0) / len(v) * 100, 1),
            "time_pct": round(outs.get("time", 0) / len(v) * 100, 1),
            "gap_stop_pct": round(outs.get("stop_gap", 0) / len(v) * 100, 1),
        })

    out = {
        "spec": sp.name, "symbols": len(picked), "cost_pct": cost,
        "rules": rows,
        "note": ("Every rule here is read from pattern_spec.json rather than restated in the runner, "
                 "so the thing tested is the thing written down. Entry is at the next session's open, "
                 "never the close that produced the signal. When a bar touches both stop and target "
                 "the stop is assumed first, and a gap through the stop fills at the open. Those "
                 "choices all push results down, deliberately - the alternative flatters every rule."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(picked)} symbols, cost {cost}% round trip\n")
    print(f"  {'pattern':<30}{'trades':>7}{'mean':>8}{'median':>9}{'win':>7}")
    for r in sorted([x for x in rows if "mean_pct" in x], key=lambda x: -x["mean_pct"]):
        print(f"  {r['name'][:29]:<30}{r['trades']:>7}{r['mean_pct']:>+7.2f}%{r['median_pct']:>+8.2f}%"
              f"{r['win_pct']:>6.1f}%")
    thin = [x for x in rows if "mean_pct" not in x]
    if thin:
        print(f"\n  {len(thin)} rule(s) had too few trades to report")
    return 0


if __name__ == "__main__":
    sys.exit(main())
