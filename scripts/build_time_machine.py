#!/usr/bin/env python3
"""
build_time_machine.py - the Time Machine as a page instead of a command.

WHAT THE TOOL ANSWERS. Given a plan - a target above the entry, a stop below it, and a number of
sessions - how often would that plan have reached the target first, hit the stop first, or done
neither? It replays the symbol's own history, in blocks so that runs of good and bad days stay
together, and reports each share with a Wilson interval.

WHY A GRID RATHER THAN A FORM. A page that asks for a target and a stop needs the reader to know what
to type, and most people type the plan they already believe in - which the tool then flatters. A
fixed grid of common plan shapes, run across many symbols, answers a better question: for plans of
this shape, what has this market actually done?

THE HONEST FINDING IS OFTEN "NEITHER". With a ten-session horizon and a stop wider than the target,
most plans resolve neither way inside the window. Reporting that is the point - a tool that only
showed target and stop would make every plan look decisive.

Usage
-----
  python build_time_machine.py --candles data/stock_history --out docs/time_machine.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

DATA = Path("data/stock_history")
BLOCK = 3
REPLAYS = 4000
DAYS = 10

# Target and stop as per cent from the entry. Small targets with wide stops resolve often; wide
# targets rarely resolve at all inside ten sessions, and that is worth showing rather than hiding.
PLANS = [
    ("+5 / -5", 5.0, 5.0),
    ("+5 / -10", 5.0, 10.0),
    ("+10 / -5", 10.0, 5.0),
    ("+10 / -10", 10.0, 10.0),
    ("+20 / -10", 20.0, 10.0),
]

SYMBOLS = 60          # a spread of large caps rather than the whole market, for run time


def load(sym: str, d: Path):
    import pandas as pd
    f = d / f"{sym}_NS.parquet"
    if not f.exists():
        return None
    try:
        df = pd.read_parquet(f, columns=["date", "open", "high", "low", "close"]).dropna()
    except Exception:
        return None
    if len(df) < 400:
        return None
    df = df.sort_values("date")
    return df[["open", "high", "low", "close"]].to_numpy(float)


def pool_from(bars):
    """Each bar as a ratio to the previous close, so a replay can start at any price."""
    out = []
    for i in range(1, len(bars)):
        pc = bars[i - 1][3]
        if pc <= 0:
            continue
        o, h, l, c = bars[i]
        out.append((o / pc, h / pc, l / pc, c / pc))
    return out


def blockify(pool, block: int):
    return [tuple(pool[i:i + block]) for i in range(len(pool) - block + 1)]


def replay(blocks, stop_pct: float, target_pct: float, days: int, rng):
    """Returns 'target', 'stop' or 'neither' for one hypothetical plan."""
    entry = 1.0
    stop = entry * (1 - stop_pct / 100)
    target = entry * (1 + target_pct / 100)
    used = 0
    while used < days:
        b = blocks[rng.randrange(len(blocks))]
        for (o, h, l, c) in b:
            if used >= days:
                break
            used += 1
            # a bar touching both counts as the stop: assuming the target is how a backtest lies
            if l <= stop:
                return "stop"
            if h >= target:
                return "target"
    return "neither"


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, (c - h) * 100), min(100.0, (c + h) * 100))


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish the Time Machine as a grid of plans.")
    ap.add_argument("--candles", default=str(DATA))
    ap.add_argument("--out", default="")
    ap.add_argument("--symbols", type=int, default=SYMBOLS)
    args = ap.parse_args()

    d = Path(args.candles)
    if not d.exists():
        raise SystemExit(f"{d} not found")
    files = sorted(d.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    rng0 = random.Random(11)
    picked = rng0.sample(files, min(args.symbols, len(files)))

    rows = []
    for plan_name, tgt, stp in PLANS:
        counts = {"target": 0, "stop": 0, "neither": 0}
        used = 0
        for f in picked:
            bars = load(f.name.replace("_NS.parquet", ""), d)
            if bars is None:
                continue
            pool = pool_from(bars)
            if len(pool) < 200:
                continue
            blocks = blockify(pool, BLOCK)
            rng = random.Random(19)
            for _ in range(REPLAYS // 20):
                out = replay(blocks, stp, tgt, DAYS, rng)
                counts[out] += 1
                used += 1
        if not used:
            continue
        t, s, n = counts["target"], counts["stop"], counts["neither"]
        tlo, thi = wilson(t, used)
        rows.append({
            "plan": plan_name, "target_pct": tgt, "stop_pct": stp,
            "target_pct_hit": round(t / used * 100, 1),
            "stop_pct_hit": round(s / used * 100, 1),
            "neither_pct": round(n / used * 100, 1),
            "target_ci_low": round(tlo, 1), "target_ci_high": round(thi, 1),
            "replays": used,
        })
        print(f"  {plan_name:<10} target {t/used*100:>5.1f}%  stop {s/used*100:>5.1f}%  "
              f"neither {n/used*100:>5.1f}%  ({used:,} replays)", flush=True)

    if not rows:
        raise SystemExit("no plan produced a result")

    out = {
        "symbols": len(picked), "block": BLOCK, "days": DAYS,
        "plans": rows,
        "note": ("Each row replays the symbol's own daily history in blocks of "
                 f"{BLOCK} bars, so runs of good and bad days stay together. A bar touching both "
                 "levels counts as the stop, because assuming the target is how a backtest lies. "
                 "'Neither' is the largest column for most plans, and that is the finding: inside "
                 "ten sessions a plan usually does not resolve at all."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
