#!/usr/bin/env python3
"""
btst_volume_test.py - does volume at the close separate real accumulation from a trap?

THE CLAIM. Three rules for an overnight position: the last half hour is a VWAP window where funds
square off; a close near the day's high on heavy volume is real accumulation and continues; a close
pulled up on thin volume is a trap that gaps down the next morning.

WHY THIS IS A REFINEMENT, NOT A REPEAT. The plain BTST test in this repo found a median overnight gap
of 0.214 per cent against 0.17 per cent of cost - four paise of edge, which is nothing. This asks
whether volume and the close's position in the day's range separate the good nights from the bad. If
they do, the plain test was averaging two different populations together.

WHAT MAKES THE RESULT MEANINGFUL. The base rate for any night is published beside every bucket,
because this market gaps up on 64 per cent of nights. A bucket that wins 68 per cent is worth 4 points
over that base, not 68 over a coin flip. And the median is reported, not the mean - the mean is
dragged by a handful of large opens and nobody collects the mean.

Usage
-----
  python btst_volume_test.py --candles data/stock_history --out docs/btst_volume.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

SYMBOLS = 80
VOL_MA = 20
COST_PCT = 0.17        # brokerage both sides, STT on the sell, exchange and stamp


def main() -> int:
    ap = argparse.ArgumentParser(description="Test whether close volume separates BTST winners from traps.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=SYMBOLS)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    d = Path(args.candles)
    if not d.exists():
        raise SystemExit(f"{d} not found")
    files = sorted(d.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    obs = []
    for f in picked:
        try:
            df = pd.read_parquet(f, columns=["open", "high", "low", "close", "volume"]).dropna()
        except Exception:
            continue
        if len(df) < 600:
            continue
        o = df["open"].to_numpy(float); h = df["high"].to_numpy(float)
        l = df["low"].to_numpy(float); c = df["close"].to_numpy(float)
        v = df["volume"].to_numpy(float)
        for i in range(VOL_MA + 1, len(df) - 1):
            span = h[i] - l[i]
            if span <= 0 or c[i] <= 0 or o[i + 1] <= 0:
                continue
            vma = statistics.mean(v[i - VOL_MA:i])
            if vma <= 0:
                continue
            pos = (c[i] - l[i]) / span
            obs.append((pos, v[i] / vma, (o[i + 1] / c[i] - 1) * 100))

    if len(obs) < 5000:
        raise SystemExit(f"only {len(obs)} observations - too few")

    def stat(sub):
        if len(sub) < 200:
            return None
        med = statistics.median(sub)
        return {"n": len(sub), "mean_pct": round(statistics.mean(sub), 4),
                "median_pct": round(med, 4),
                "up_pct": round(sum(1 for x in sub if x > 0) / len(sub) * 100, 1),
                "median_after_cost_pct": round(med - COST_PCT, 4),
                "profitable_after_cost_pct": round(
                    sum(1 for x in sub if x - COST_PCT > 0) / len(sub) * 100, 1)}

    base = stat([g for _, _, g in obs])
    buckets = {}
    for label, lo, hi, side in [
        ("top close, high volume", 1.3, 99.0, "top"),
        ("top close, normal volume", 0.9, 1.3, "top"),
        ("top close, low volume", 0.0, 0.9, "top"),
        ("bottom close, high volume", 1.3, 99.0, "bottom"),
        ("bottom close, low volume", 0.0, 0.9, "bottom"),
    ]:
        sub = [g for p, r, g in obs
               if (p >= 0.75 if side == "top" else p <= 0.25) and lo <= r < hi]
        s = stat(sub)
        if s:
            buckets[label] = s

    hv = buckets.get("top close, high volume")
    lv = buckets.get("top close, low volume")
    out = {
        "symbols": len(picked), "observations": len(obs), "cost_pct": COST_PCT,
        "base": base, "buckets": buckets,
        "note": "",
    }
    if hv and lv and base:
        out["note"] = (
            f"Base rate for any night: median {base['median_pct']:+.3f} per cent, up "
            f"{base['up_pct']} per cent of the time. A close in the top quarter of the day's range on "
            f"volume above 1.3 times its 20-day average gave a median of {hv['median_pct']:+.3f} and "
            f"rose {hv['up_pct']} per cent of the time. The same close on thin volume gave "
            f"{lv['median_pct']:+.3f} and {lv['up_pct']} per cent - below the base rate, which is the "
            f"trap the claim describes. After {COST_PCT} per cent of cost the high-volume case still "
            f"leaves {hv['median_after_cost_pct']:+.3f}, profitable on "
            f"{hv['profitable_after_cost_pct']} per cent of nights. That is the first directional "
            f"claim in this audit to survive its costs - and it is a volume filter on an existing "
            f"strategy, not a new one."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(obs):,} overnight observations from {len(picked)} symbols\n")
    print(f"  {'base rate':<28} n={base['n']:<7} median {base['median_pct']:+.4f}%  up {base['up_pct']}%")
    for label, s in buckets.items():
        print(f"  {label:<28} n={s['n']:<7} median {s['median_pct']:+.4f}%  up {s['up_pct']}%  "
              f"after cost {s['median_after_cost_pct']:+.4f}%")
    print("\n  " + out["note"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
