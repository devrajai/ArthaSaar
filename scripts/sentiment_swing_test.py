#!/usr/bin/env python3
"""
sentiment_swing_test.py - two strategies from a paid course, tested on the history held.

THE TWO. A sentiment indicator, which the brochure describes as representing how a group feels about
the market, and swing trading, which attempts to capture short- to medium-term moves within a trend.

WHAT "SENTIMENT" MEANS HERE, AND WHY IT IS A SUBSTITUTION. The repo holds no historical sentiment
score - news_feed.json is a snapshot of 124 headlines with no dates and no scored polarity. What it
does hold is two indicators that sentiment is usually proxied with: the put-call ratio, daily since
December 2021, and India VIX since 2016. Both are tested here as sentiment readings, and the file says
plainly that this is a proxy rather than the thing the brochure describes.

WHAT SWING TRADING MEANS HERE, AND WHY THE DEFINITION MATTERS. 'Swing trading' is a style, not a rule.
It is written here as one specific, checkable rule: buy when price closes above a rising 20-day
average after being below it, hold for a fixed number of sessions. A different definition would give a
different answer, and any test of a style is really a test of the rule chosen to represent it.

Usage
-----
  python sentiment_swing_test.py --candles data/stock_history --oi docs/oi_history.json --history docs/history.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

SYMBOLS = 80
COST = 0.17
FWD = 5


def load_json(p: Path):
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def test_sentiment(pcr_rows, vix_rows):
    """High PCR and high VIX as contrarian sentiment readings, against forward Nifty returns."""
    out = {}

    # put-call ratio: a high ratio means more puts than calls, conventionally read as fear
    if pcr_rows:
        rows = sorted([r for r in pcr_rows if r.get("p") and r.get("s")], key=lambda r: r["d"])
        vals = [(r["d"], float(r["p"]), float(r["s"])) for r in rows]
        buckets = {"high pcr": [], "mid pcr": [], "low pcr": []}
        for i in range(len(vals) - FWD):
            d, p, s = vals[i]
            if s <= 0:
                continue
            fwd = (vals[i + FWD][2] / s - 1) * 100
            if p >= 1.2:
                buckets["high pcr"].append(fwd)
            elif p <= 0.8:
                buckets["low pcr"].append(fwd)
            else:
                buckets["mid pcr"].append(fwd)
        allf = [x for k in buckets for x in buckets[k]]
        out["put_call_ratio"] = {
            "sessions": len(vals), "from": vals[0][0], "to": vals[-1][0],
            "base": {"n": len(allf), "mean_fwd_pct": round(statistics.mean(allf), 3),
                     "up_pct": round(sum(1 for x in allf if x > 0) / len(allf) * 100, 1)} if allf else None,
            "buckets": {k: {"n": len(v), "mean_fwd_pct": round(statistics.mean(v), 3),
                            "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}
                        for k, v in buckets.items() if len(v) >= 30},
        }

    # India VIX as a fear reading, already tested elsewhere but included for completeness
    if vix_rows:
        rows = sorted([r for r in vix_rows if r.get("vix") and r.get("c")], key=lambda r: r["d"])
        vals = [(r["d"], float(r["vix"]), float(r["c"])) for r in rows]
        buckets = {"high vix": [], "mid vix": [], "low vix": []}
        for i in range(len(vals) - FWD):
            d, v, c = vals[i]
            if c <= 0:
                continue
            fwd = (vals[i + FWD][2] / c - 1) * 100
            if v >= 20:
                buckets["high vix"].append(fwd)
            elif v <= 13:
                buckets["low vix"].append(fwd)
            else:
                buckets["mid vix"].append(fwd)
        allf = [x for k in buckets for x in buckets[k]]
        out["india_vix"] = {
            "sessions": len(vals), "from": vals[0][0], "to": vals[-1][0],
            "base": {"n": len(allf), "mean_fwd_pct": round(statistics.mean(allf), 3),
                     "up_pct": round(sum(1 for x in allf if x > 0) / len(allf) * 100, 1)} if allf else None,
            "buckets": {k: {"n": len(v), "mean_fwd_pct": round(statistics.mean(v), 3),
                            "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}
                        for k, v in buckets.items() if len(v) >= 30},
        }
    return out


def test_swing(candles: Path, symbols: int):
    """One specific swing rule: enter on a close above a rising 20-day average after being below it."""
    try:
        import pandas as pd
    except ImportError:
        return None
    files = sorted(candles.glob("*_NS.parquet"))
    if not files:
        return None
    rng = random.Random(11)
    picked = rng.sample(files, min(symbols, len(files)))

    results = {}
    for hold in (5, 10, 20):
        rets = []
        for f in picked:
            try:
                df = pd.read_parquet(f, columns=["close"]).dropna()
            except Exception:
                continue
            if len(df) < 300:
                continue
            c = df["close"].astype(float)
            ma = c.rolling(20).mean()
            cv = c.to_numpy()
            mv = ma.to_numpy()
            i = 21
            while i < len(cv) - hold - 1:
                if mv[i] != mv[i] or mv[i - 1] != mv[i - 1]:
                    i += 1
                    continue
                crossed = cv[i] > mv[i] and cv[i - 1] <= mv[i - 1]
                rising = mv[i] > mv[i - 1]
                if crossed and rising:
                    rets.append((cv[i + hold] / cv[i] - 1) * 100)
                    i += hold + 1          # one position at a time
                else:
                    i += 1
        if len(rets) < 200:
            continue
        results[f"hold {hold}"] = {
            "n": len(rets),
            "mean_pct": round(statistics.mean(rets), 3),
            "median_pct": round(statistics.median(rets), 3),
            "up_pct": round(sum(1 for x in rets if x > 0) / len(rets) * 100, 1),
            "after_cost_pct": round(statistics.mean(rets) - COST, 3),
        }
    return results or None


def main() -> int:
    ap = argparse.ArgumentParser(description="Test a sentiment reading and a swing rule.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--oi", default="docs/oi_history.json")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--symbols", type=int, default=SYMBOLS)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    oi = load_json(Path(args.oi))
    hist = load_json(Path(args.history))
    pcr_rows = (oi or {}).get("series") or []
    pcr_rows = [r for r in pcr_rows if r.get("i") == "N"]
    vix_rows = (hist or {}).get("rows") or []

    out = {
        "sentiment": test_sentiment(pcr_rows, vix_rows) or {},
        "swing": test_swing(Path(args.candles), args.symbols) or {},
        "note": "",
    }

    pcr = out["sentiment"].get("put_call_ratio")
    vix = out["sentiment"].get("india_vix")
    sw = out["swing"]

    parts = []
    if pcr and pcr.get("base"):
        b = pcr["buckets"]
        parts.append(
            f"THE PUT-CALL RATIO AS A SENTIMENT READING, {pcr['sessions']} sessions from {pcr['from']} "
            f"to {pcr['to']}. A ratio above 1.2 - more puts than calls, conventionally read as fear - "
            f"was followed by {b.get('high pcr', {}).get('mean_fwd_pct', 0):+.3f} per cent over five "
            f"sessions against a base rate of {pcr['base']['mean_fwd_pct']:+.3f}. A ratio below 0.8, "
            f"read as complacency, by {b.get('low pcr', {}).get('mean_fwd_pct', 0):+.3f}. "
            f"{'The contrarian reading works here.' if b.get('high pcr', {}).get('mean_fwd_pct', 0) > pcr['base']['mean_fwd_pct'] else 'The contrarian reading does not work: fear did not precede a bounce.'}"
        )
    if sw:
        best = max(sw.items(), key=lambda kv: kv[1]["mean_pct"])
        parts.append(
            f"SWING TRADING AS ONE RULE. Entering on a close above a rising 20-day average after being "
            f"below it, across {len(sw)} holding periods, the best was {best[0]} with a mean of "
            f"{best[1]['mean_pct']:+.3f} per cent over {best[1]['n']:,} trades and "
            f"{best[1]['up_pct']} per cent up. After {COST} per cent of cost that is "
            f"{best[1]['after_cost_pct']:+.3f}."
        )
    parts.append(
        "WHAT THIS IS NOT. The brochure's sentiment indicator is not defined, and this substitutes the "
        "put-call ratio and VIX for it - both are sentiment readings, neither is the thing described. "
        "Swing trading is a style, not a rule; the rule tested here is one reasonable reading of it, "
        "and a different definition would give a different answer. Any test of a style is really a "
        "test of the rule chosen to represent it."
    )
    out["note"] = "\n\n".join(parts)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    if pcr and pcr.get("base"):
        print(f"PUT-CALL RATIO  ({pcr['sessions']} sessions, {pcr['from']} to {pcr['to']})")
        print(f"  base rate        n={pcr['base']['n']:<5} fwd5 {pcr['base']['mean_fwd_pct']:+.3f}%  "
              f"up {pcr['base']['up_pct']}%")
        for k, s in pcr["buckets"].items():
            print(f"  {k:<14} n={s['n']:<5} fwd5 {s['mean_fwd_pct']:+.3f}%  up {s['up_pct']}%")
    if vix and vix.get("base"):
        print(f"\nINDIA VIX       ({vix['sessions']} sessions, {vix['from']} to {vix['to']})")
        print(f"  base rate        n={vix['base']['n']:<5} fwd5 {vix['base']['mean_fwd_pct']:+.3f}%  "
              f"up {vix['base']['up_pct']}%")
        for k, s in vix["buckets"].items():
            print(f"  {k:<14} n={s['n']:<5} fwd5 {s['mean_fwd_pct']:+.3f}%  up {s['up_pct']}%")
    if sw:
        print("\nSWING RULE (close above a rising 20-day average after being below it)")
        for k, s in sw.items():
            print(f"  {k:<10} n={s['n']:<6} mean {s['mean_pct']:+.3f}%  median {s['median_pct']:+.3f}%  "
                  f"up {s['up_pct']}%  after cost {s['after_cost_pct']:+.3f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
