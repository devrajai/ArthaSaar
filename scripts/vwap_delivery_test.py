#!/usr/bin/env python3
"""
vwap_delivery_test.py - kya "high delivery + close above VWAP" aage kuch batata hai?

KYA PEHLE SE PATA HAI. Yahi metric maine pehle banaya tha, par us waqt delivery data sirf 25
sessions ka tha - koi test nahi ban sakta tha. Ab 4.7 million rows hain, 2020 se 2026 tak.

SIGNAL. Do cheezein saath:
  delivery_pct > 55   (log ne share demat mein rakha)
  close > vwap        (din ke average se upar band hua)

DONO KA MATLAB. Delivery akela kaafi nahi - intraday trade bhi delivery mein convert ho jata hai agar
buyer hold kar le. Close above VWAP batata hai ki din ke average se upar kharida gaya, matlab jaldbazi
nahi thi aur becne wale haavi nahi the. Dono saath = asli accumulation.

TEST. Har signal din ke baad 5, 10 aur 20 session ka return, baseline (sab din) ke against. Saath
mein shuffled null - signal din ko randomly hilaya jata hai, taaki pata chale ki asli signal null se
alag hai ya nahi.

Usage
-----
  python vwap_delivery_test.py --parquet data/nse/delivery.parquet --out docs/vwap_delivery.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys

import numpy as np
from pathlib import Path

COST = 0.17
HORIZONS = (5, 10, 20)


def main() -> int:
    ap = argparse.ArgumentParser(description="Test delivery plus VWAP as a forward signal.")
    ap.add_argument("--parquet", default="data/nse/delivery.parquet")
    ap.add_argument("--out", default="")
    ap.add_argument("--min-delivery", type=float, default=55.0)
    ap.add_argument("--shuffles", type=int, default=200)
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas chahiye")

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    # FLOAT32 AND FILTER FIRST. 4.7 million rows in float64 across several columns exceeds the
    # 1.6 GB this sandbox has - the first run died allocating 50 MB for a 3.3 million row frame.
    # Rows without delivery or vwap cannot be part of this test anyway, so they are dropped at read
    # time and every numeric column is downcast.
    # SYMBOL BY SYMBOL, ACCUMULATING ONLY STATISTICS. A 3.3 million row frame in pandas exceeds
    # this sandbox's 1.6 GB the moment groupby or shift allocates a copy - two attempts died
    # allocating 50 MB. Each symbol here is about 870 rows, so the working set stays small and only
    # running sums are kept.
    # PYARROW BATCHES, NOT pd.read_parquet. Reading 4.7 million rows into a pandas frame exceeds
    # this sandbox's 1.6 GB before any analysis starts - three attempts died on the same 50 MB
    # allocation, which was dropna copying the frame. Iterating parquet batches keeps the working
    # set to a few hundred thousand rows and only the per-symbol price series is retained, which is
    # what the forward returns need.
    import pyarrow.parquet as pqmod

    pf = pqmod.ParquetFile(p)
    need = {"date", "symbol", "close", "vwap", "delivery_pct"}
    cols = [c for c in pf.schema_arrow.names if c in need]
    missing = need - set(cols)
    if missing:
        raise SystemExit(f"parquet mein yeh columns nahi hain: {sorted(missing)}")

    per_symbol = {}      # symbol -> list of (date, close, signal)
    total = 0
    n_sig = n_hd = n_vw = 0
    dmin = dmax = None

    for batch in pf.iter_batches(batch_size=400_000, columns=cols):
        b = batch.to_pandas()
        b = b.dropna(subset=["close", "vwap", "delivery_pct"])
        b = b[b["close"] > 0]
        if b.empty:
            continue
        total += len(b)
        sig = (b["delivery_pct"] > args.min_delivery) & (b["close"] > b["vwap"])
        hd = b["delivery_pct"] > args.min_delivery
        vw = b["close"] > b["vwap"]
        n_sig += int(sig.sum()); n_hd += int(hd.sum()); n_vw += int(vw.sum())
        lo, hi = b["date"].min(), b["date"].max()
        dmin = lo if dmin is None or lo < dmin else dmin
        dmax = hi if dmax is None or hi > dmax else dmax
        # NUMPY PER SYMBOL, NOT TOLIST. tolist() on a datetime column builds millions of Python
        # objects and blew the MemoryError that killed this run. Dates become int days, closes
        # float32, signals bool - a few hundred bytes per symbol per batch instead of thousands.
        day = b["date"].values.astype("datetime64[D]").astype("int32")
        cl = b["close"].values.astype("float32")
        sg = sig.values.astype(bool)
        syms = b["symbol"].values
        for sym in pd.unique(syms):
            m = syms == sym
            per_symbol.setdefault(sym, []).append((day[m], cl[m], sg[m]))

    print(f"{total:,} rows with close, vwap and delivery")
    print(f"{len(per_symbol):,} symbols | {dmin.date()} to {dmax.date()}\n")
    print(f"signal days: {n_sig:,} ({100*n_sig/max(total,1):.1f}% of rows)")
    print(f"  high delivery only:  {n_hd:,}")
    print(f"  above vwap only:     {n_vw:,}\n")

    acc = {h: {"sig": [], "base": [], "non": []} for h in HORIZONS}
    for sym, parts in per_symbol.items():
        day = np.concatenate([p[0] for p in parts])
        c = np.concatenate([p[1] for p in parts]).astype("float64")
        sg = np.concatenate([p[2] for p in parts])
        order = np.argsort(day, kind="stable")
        c = c[order]; sg = sg[order]
        n = len(c)
        if n < 30:
            continue
        for h in HORIZONS:
            if n <= h:
                continue
            # FLOAT32, AND ONLY WHAT THE NULL NEEDS. Holding three horizons of 3.3 million
            # float64 arrays is 78 MB of raw data plus pandas overhead, which is past what is left
            # after the parquet read. float32 halves it and the null only needs the mean.
            fwd = ((c[h:] / c[:-h] - 1) * 100).astype("float32")
            m = sg[:-h]
            acc[h]["base"].append(fwd)
            if m.any():
                acc[h]["sig"].append(fwd[m])
            # THE NULL MUST COME FROM NON-SIGNAL DAYS. Sampling random days from the whole pool
            # includes the 600,000 signal days themselves, so the null is contaminated by the very
            # thing being tested and every result looks like it beats chance. This keeps the
            # non-signal days separately.
            if (~m).any():
                acc[h]["non"].append(fwd[~m])

    lines = []
    out = {"horizons": {}, "note": ""}
    for h in HORIZONS:
        if not acc[h]["sig"]:
            continue
        sig = np.concatenate(acc[h]["sig"])
        base = np.concatenate(acc[h]["base"])
        non = np.concatenate(acc[h]["non"]) if acc[h]["non"] else base
        acc[h] = None   # free the pieces now that the joined arrays exist
        if len(sig) < 500:
            continue

        sig_mean = float(sig.mean()); sig_med = float(np.median(sig))
        base_mean = float(base.mean()); up = float((sig > 0).mean() * 100)

        # NUMPY INDICES WITH REPLACEMENT, NOT rng.sample. random.sample(range(n), k) builds a list
        # of the whole population first, which is a MemoryError at 3.3 million rows. Sampling with
        # replacement is the right null anyway: the question is what a random set of days of the
        # same size would have returned, and independence is fine for that.
        rng = np.random.default_rng(19)
        k = min(len(sig), len(non))
        nulls = [float(non[rng.integers(0, len(non), k)].mean()) for _ in range(args.shuffles)]
        beat = sum(1 for x in nulls if x < sig_mean) / len(nulls) * 100
        null_mean = float(np.mean(nulls))

        net = sig_mean - COST
        verdict = "survives" if net > 0 and beat > 95 else "fails"
        out["horizons"][f"{h}d"] = {
            "signal_n": int(len(sig)), "signal_mean_pct": round(sig_mean, 3),
            "signal_median_pct": round(sig_med, 3), "signal_up_pct": round(up, 1),
            "base_n": int(len(base)), "base_mean_pct": round(base_mean, 3),
            "edge_pts": round(sig_mean - base_mean, 3),
            "net_after_cost_pct": round(net, 3),
            "non_signal_n": int(len(non)), "non_signal_mean_pct": round(null_mean, 3),
            "beats_shuffle_pct": round(beat, 1), "verdict": verdict,
        }
        lines.append(
            f"{h:>2}d: n={len(sig):,} mean {sig_mean:+.3f}% median {sig_med:+.3f}% up {up:.1f}% | "
            f"base {base_mean:+.3f}% | edge {sig_mean-base_mean:+.3f} pts | "
            f"net {net:+.3f}% | non-signal {null_mean:+.3f}% | shuffle {beat:.0f}% -> {verdict}")

    out["note"] = " ".join(lines)
    print("\n".join(lines))
    out["note"] = " ".join(lines)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
