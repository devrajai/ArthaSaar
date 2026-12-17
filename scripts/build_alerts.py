#!/usr/bin/env python3
"""
build_alerts.py - aaj kya asaadharan hai, aur past mein woh kitne baar hua.

ALERT KYA HAI AUR KYA NAHI. "Volume 3x median hai" ek observation hai. "Volume 3x hai isliye khareedo"
salaah hai. Yeh script pehla likhta hai aur doosra kabhi nahi - har alert ke saath uske past
follow-through ka count aur baseline aata hai, taaki reader khud faisla kare.

CHAAR ALERT, CHAAR ALAG TARAH KE
  volume    aaj ka volume 20-din median ka 3x se zyada
  range     aaj ka high-low range 20-din average ka 2x se zyada
  gap       aaj ka open kal ke close se 3% se zyada door
  streak    lagatar 5 ya zyada din ek hi taraf

HAR EK KE SAATH: kitne stocks mein aaj hua, aur us condition ke baad historically kya hua - mean
forward return, win rate, aur baseline. Baseline ke bina number bekaar hai.

SEEMA. Yeh daily bars par chalta hai. Volume spike ka follow-through repo mein pehle naapa ja chuka hai
aur woh Indian stocks par NEGATIVE nikla - normal din se 0.32 points kharaab. Toh alert ka
follow-through column bhi negative dikhayega. Woh sahi hai. Alert ka kaam batana hai ki kya hua, yeh
nahi ki aage kya hoga.

Usage
-----
  python build_alerts.py --candles data/stock_history --out docs/alerts.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

VOL_MULT = 3.0
RANGE_MULT = 2.0
GAP_PCT = 3.0
STREAK = 5
HORIZON = 5
MIN_N = 200


def main() -> int:
    ap = argparse.ArgumentParser(description="What is unusual today, with its past follow-through.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    files = sorted(Path(args.candles).glob("*.parquet"))
    if args.limit:
        files = files[: args.limit]
    if not files:
        print(f"{args.candles} mein koi parquet nahi")
        return 1

    today = []
    hist = {k: [] for k in ("volume", "range", "gap", "streak")}
    base_pool = []
    used = 0
    last_date = None

    for f in files:
        sym = f.stem.replace("_NS", "")
        try:
            d = pd.read_parquet(f, columns=["date", "open", "high", "low", "close", "volume"])
        except Exception:
            continue
        d["date"] = pd.to_datetime(d["date"])
        d = d.dropna().sort_values("date")
        d = d[d["close"] > 0]
        if len(d) < 120:
            continue

        c = d["close"].to_numpy("float64")
        o = d["open"].to_numpy("float64")
        h = d["high"].to_numpy("float64")
        l = d["low"].to_numpy("float64")
        v = d["volume"].to_numpy("float64")
        if last_date is None or d["date"].iloc[-1] > last_date:
            last_date = d["date"].iloc[-1]
        used += 1

        volmed = pd.Series(v).rolling(20).median().shift(1).to_numpy()
        rng = (h - l) / c * 100
        rngavg = pd.Series(rng).rolling(20).mean().shift(1).to_numpy()
        prev_c = np.concatenate([[np.nan], c[:-1]])
        with np.errstate(invalid="ignore", divide="ignore"):
            gap = (o - prev_c) / prev_c * 100
            volx = v / volmed

        up = np.concatenate([[False], c[1:] > c[:-1]])
        run = np.zeros(len(c), dtype=int)
        for i in range(1, len(c)):
            run[i] = run[i - 1] + 1 if up[i] == up[i - 1] else 1

        # forward return, so each condition can be scored against its own baseline
        if len(c) > HORIZON:
            fwd = np.full(len(c), np.nan)
            fwd[:-HORIZON] = (c[HORIZON:] / c[:-HORIZON] - 1) * 100
            base_pool.append(fwd[np.isfinite(fwd)])

            for key, mask in (
                ("volume", np.isfinite(volx) & (volx >= VOL_MULT)),
                ("range", np.isfinite(rngavg) & (rngavg > 0) & (rng >= rngavg * RANGE_MULT)),
                ("gap", np.isfinite(gap) & (np.abs(gap) >= GAP_PCT)),
                ("streak", run >= STREAK),
            ):
                got = fwd[mask & np.isfinite(fwd)]
                if len(got):
                    hist[key].append(got.astype("float32"))

        # today's flags
        i = len(c) - 1
        if np.isfinite(volx[i]) and volx[i] >= VOL_MULT:
            today.append({"symbol": sym, "kind": "volume", "value": round(float(volx[i]), 2),
                          "what": f"volume is {volx[i]:.1f}x its 20-day median",
                          "close": round(float(c[i]), 2)})
        if np.isfinite(rngavg[i]) and rngavg[i] > 0 and rng[i] >= rngavg[i] * RANGE_MULT:
            today.append({"symbol": sym, "kind": "range", "value": round(float(rng[i]), 2),
                          "what": f"day range is {rng[i]:.1f}%, against a 20-day average of "
                                  f"{rngavg[i]:.1f}%",
                          "close": round(float(c[i]), 2)})
        if np.isfinite(gap[i]) and abs(gap[i]) >= GAP_PCT:
            today.append({"symbol": sym, "kind": "gap", "value": round(float(gap[i]), 2),
                          "what": f"opened {gap[i]:+.1f}% away from the previous close",
                          "close": round(float(c[i]), 2)})
        if run[i] >= STREAK:
            today.append({"symbol": sym, "kind": "streak", "value": int(run[i]),
                          "what": f"{run[i]} sessions in a row {'up' if up[i] else 'down'}",
                          "close": round(float(c[i]), 2)})

    if not used:
        print("koi usable series nahi")
        return 1

    base = float(np.concatenate(base_pool).mean()) if base_pool else None
    scored = {}
    for k, chunks in hist.items():
        if not chunks:
            continue
        a = np.concatenate(chunks)
        if len(a) < MIN_N:
            continue
        mean = float(a.mean())
        scored[k] = {
            "n": int(len(a)),
            "mean_fwd_pct": round(mean, 3),
            "baseline_pct": round(base, 3) if base is not None else None,
            "edge_pts": round(mean - base, 3) if base is not None else None,
            "win_pct": round(100 * float((a > 0).mean()), 1),
            "median_pct": round(float(np.median(a)), 3),
        }

    out = {
        "as_of": str(last_date.date()) if last_date is not None else None,
        "symbols_scanned": used,
        "horizon": HORIZON,
        "baseline_pct": round(base, 3) if base is not None else None,
        "today_count": len(today),
        "today": sorted(today, key=lambda x: -abs(x["value"]))[:120],
        "follow_through": scored,
        "what": ("What was unusual on the latest session, and what that condition has preceded "
                 "historically. Every follow-through figure is against the same universe's mean "
                 f"{HORIZON}-session return, not against zero."),
        "note": ("An alert describes what happened. It does not say what to do, and the follow-through "
                 "column is the reason: this repo has already measured the volume-spike condition at "
                 "-0.32 points against a normal day on Indian stocks, so the honest number beside a "
                 "volume alert is a negative one. If the column were flattering, that would be the "
                 "surprising result."),
    }

    print(f"as of {out['as_of']} | {used:,} symbols | {len(today)} alerts today")
    print(f"\n{'condition':<10} {'n':>8} {'mean fwd':>10} {'baseline':>10} {'edge':>8} {'win':>7}")
    print("-" * 58)
    for k, v in scored.items():
        print(f"{k:<10} {v['n']:>8,} {v['mean_fwd_pct']:>9.3f}% {v['baseline_pct']:>9.3f}% "
              f"{v['edge_pts']:>+7.3f} {v['win_pct']:>6.1f}%")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        import os
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
