#!/usr/bin/env python3
"""
crypto_volume_spike_test.py - "volume spike matlab bada move aane wala hai" - crypto par sach hai?

YEH TEST 15-MINUTE PAR HI HO SAKTA THA. 1-ghante par volume aggregate ho jata hai, toh asli spike
dikhta hi nahi. 15-minute par woh dikhta hai.

CLAIM. Jab volume apne 20-bar average se 3 guna ho jaye aur price upar ho, agle kuch bars mein bada
move aata hai. Yeh wahi claim hai jo YouTube channels repeat karte hain, aur jo Indian stocks par
fail hua - 4.6 million din par, spike ke baad ka return normal din se 0.32 points KHARAAB tha.

TEEN HORIZON. 4 bars (1 ghanta), 16 bars (4 ghante), 96 bars (1 din).

BASELINE KYUN. Crypto ka sample upar ki taraf jhuka hai. Agar spike ke baad +0.05% aata hai aur
normal bar par +0.08%, toh spike KHARAAB hai - aur "+0.05%" akela dekhne se woh pata nahi chalta.

COST. 0.20% round trip. 4-bar horizon par woh akele poora edge kha jata hai.

Usage
-----
  python crypto_volume_spike_test.py --parquet intraday_900.parquet --out docs/crypto_volume.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.20
VOL_MULT = 3.0
LOOKBACK = 20
HORIZONS = (4, 16, 96)
MIN_N = 500


def main() -> int:
    ap = argparse.ArgumentParser(description="Does a volume spike precede a bigger move in crypto?")
    ap.add_argument("--parquet", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    pf = pqmod.ParquetFile(p)
    print(f"rows: {pf.metadata.num_rows:,} | streaming per coin")

    acc = {h: {"spike": [], "base": []} for h in HORIZONS}
    per_coin = {}
    cur, buf = None, []

    def flush(coin, g):
        g = g.dropna(subset=["close", "volume"]).sort_values("datetime")
        g = g[(g["close"] > 0) & (g["volume"] > 0)]
        if len(g) < 200:
            return
        c = g["close"].to_numpy(dtype="float64")
        v = g["volume"].to_numpy(dtype="float64")

        volma = pd.Series(v).rolling(LOOKBACK).mean().shift(1).to_numpy()
        with np.errstate(invalid="ignore", divide="ignore"):
            volx = v / volma
        up = np.concatenate([[False], c[1:] > c[:-1]])
        spike = (volx >= VOL_MULT) & up & np.isfinite(volma)

        rec = {"bars": int(len(g)), "spikes": int(spike.sum()),
               "spike_pct": round(100 * float(spike.mean()), 2)}
        for h in HORIZONS:
            if len(c) <= h:
                continue
            fwd = ((c[h:] / c[:-h] - 1) * 100).astype("float32")
            m = spike[:-h]
            if m.any():
                acc[h]["spike"].append(fwd[m])
            acc[h]["base"].append(fwd)
        per_coin[coin] = rec

    for b in pf.iter_batches(batch_size=200_000, columns=["coin", "datetime", "close", "volume"]):
        d = b.to_pandas()
        for coin, g in d.groupby("coin", sort=False):
            if coin != cur:
                if cur is not None:
                    flush(cur, pd.concat(buf, ignore_index=True))
                cur, buf = coin, []
            buf.append(g)
    if cur is not None:
        flush(cur, pd.concat(buf, ignore_index=True))

    print(f"coins: {len(per_coin)} | "
          f"spikes: {sum(x['spikes'] for x in per_coin.values()):,}\n")

    out = {"vol_multiple": VOL_MULT, "cost_pct": COST, "coins": per_coin,
           "horizons": {}, "note": ""}
    print(f"  {'bars':>5} {'n':>9} {'spike':>9} {'base':>9} {'edge':>8} {'net':>8} {'verdict':>10}")
    print("  " + "-" * 64)
    lines = []
    for h in HORIZONS:
        if not acc[h]["spike"]:
            continue
        s = np.concatenate(acc[h]["spike"]).astype("float32")
        b = np.concatenate(acc[h]["base"]).astype("float32")
        if len(s) < MIN_N:
            continue
        sm, bm = float(s.mean()), float(b.mean())
        edge = sm - bm
        out["horizons"][f"{h}bars"] = {
            "n": int(len(s)), "spike_mean_pct": round(sm, 3),
            "baseline_mean_pct": round(bm, 3), "edge_pts": round(edge, 3),
            "net_after_cost_pct": round(edge - COST, 3),
            "verdict": "survives" if edge - COST > 0 else "fails",
        }
        v = "survives" if edge - COST > 0 else "fails"
        print(f"  {h:>5} {len(s):>9,} {sm:>8.3f}% {bm:>8.3f}% {edge:>+7.3f} {edge-COST:>+7.3f} {v:>10}")
        lines.append(f"{h} bars: spike {sm:+.3f} per cent against a {bm:+.3f} per cent baseline.")

    print()
    for l in lines:
        print(l)

    out["note"] = (
        f"A spike is volume at {VOL_MULT}x its 20-bar average on a bar where price rose. Forward "
        f"returns compare against all bars, not against zero, because crypto drifts upward and a "
        f"positive number alone says nothing. Cost is {COST} per cent round trip. This test could "
        f"not run on hourly data - hourly volume aggregates and the spike disappears into the "
        f"average. " + " ".join(lines))

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
