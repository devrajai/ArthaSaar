#!/usr/bin/env python3
"""
radar_winrate_test.py - "58% win rate, +5% to +12%" - kya yeh sach hai?

CLAIM. Ek Q&A pack kehta hai ki teen conditions (200-DMA ke upar, delivery >55%, volume 1.6x) wale
stocks 5-15 din mein +5% to +12% dete hain, ~58% win rate ke saath. Doosre horizons ke liye 61% aur
64%.

YEH TEST. Wahi teen conditions, wahi horizons, 4.7 million rows par. Do cheezein naapte hain:
  WIN RATE  - kitne baar forward return positive aaya
  RETURN    - mean aur median forward return
Aur sabse zaroori: BASELINE. Har din ka win rate bhi naapte hain. Agar conditions wale din 55% hain
aur normal din 53%, toh "58% win rate" ka matlab kuch nahi - woh market ka base rate hai.

WIN RATE EK KHARAB MEASURE HAI, AUR FILE MEIN LIKHA HAI. Agar aap har baar +0.1% lete hain aur
-50% par stop lagate hain, win rate 90% ho sakta hai aur phir bhi paisa doob jaye. Isliye mean aur
median bhi chahiye, aur woh hi asli jawab dete hain.

Usage
-----
  python radar_winrate_test.py --parquet data/nse/delivery_adjusted.parquet --out docs/radar_winrate.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

COST = 0.17
HORIZONS = (5, 15, 30, 60, 90)
DELIV_MIN = 55.0
VOL_MULT = 1.6


def main() -> int:
    ap = argparse.ArgumentParser(description="What is the real win rate for the radar conditions?")
    ap.add_argument("--parquet", default="data/nse/delivery_adjusted.parquet")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    # sort once, stream per symbol - the same pattern the other tests needed
    tmp = tempfile.mktemp(suffix=".parquet")
    cols = ["date", "symbol", "close", "traded_qty", "delivery_pct"]
    tbl = pqmod.read_table(p, columns=cols)
    tbl = tbl.sort_by([("symbol", "ascending"), ("date", "ascending")])
    pqmod.write_table(tbl, tmp)
    del tbl
    print("sorted, streaming per symbol")

    acc = {h: {"sig": [], "base": []} for h in HORIZONS}
    n_sym = 0
    sig_days = 0
    all_days = 0

    def flush(g):
        nonlocal n_sym, sig_days, all_days
        if len(g) < 220:
            return
        c = g["close"].to_numpy(dtype="float64")
        q = g["traded_qty"].to_numpy(dtype="float64")
        dv = g["delivery_pct"].to_numpy(dtype="float64")

        ma200 = pd.Series(c).rolling(200).mean().to_numpy()
        volma = pd.Series(q).rolling(20).mean().shift(1).to_numpy()
        with np.errstate(invalid="ignore", divide="ignore"):
            volx = q / volma

        sig = (c > ma200) & (dv > DELIV_MIN) & (volx >= VOL_MULT) & np.isfinite(ma200)
        n_sym += 1
        sig_days += int(sig.sum())
        all_days += int(np.isfinite(ma200).sum())

        for h in HORIZONS:
            if len(c) <= h:
                continue
            fwd = ((c[h:] / c[:-h] - 1) * 100).astype("float32")
            ms = sig[:-h]
            if ms.any():
                acc[h]["sig"].append(fwd[ms])
            acc[h]["base"].append(fwd)

    cur, buf = None, []
    for b in pqmod.ParquetFile(tmp).iter_batches(batch_size=250_000, columns=cols):
        d = b.to_pandas().dropna(subset=["close", "traded_qty", "delivery_pct"])
        d = d[(d["close"] > 0) & (d["traded_qty"] > 0)]
        if d.empty:
            continue
        d["symbol"] = d["symbol"].astype(str).str.upper()
        for sym, g in d.groupby("symbol", sort=False):
            if sym != cur:
                if cur is not None:
                    flush(pd.concat(buf, ignore_index=True))
                cur, buf = sym, []
            buf.append(g)
    if cur is not None:
        flush(pd.concat(buf, ignore_index=True))
    try:
        os.remove(tmp)
    except Exception:
        pass

    print(f"symbols: {n_sym:,} | signal days: {sig_days:,} of {all_days:,} "
          f"({100*sig_days/max(all_days,1):.2f}%)\n")

    out = {"conditions": {"above_200dma": True, "delivery_min_pct": DELIV_MIN,
                          "volume_multiple": VOL_MULT},
           "signal_days": sig_days, "total_days": all_days, "horizons": {}, "note": ""}

    print(f"  {'h':>3} {'n':>9} {'win%':>7} {'mean':>9} {'median':>9} | "
          f"{'base win%':>10} {'base mean':>10} {'edge':>8} {'net':>8}")
    print("  " + "-" * 84)
    lines = []
    for h in HORIZONS:
        if not acc[h]["sig"]:
            continue
        s = np.concatenate(acc[h]["sig"]).astype("float32")
        b = np.concatenate(acc[h]["base"]).astype("float32")
        if len(s) < 500:
            continue
        win = 100 * float((s > 0).mean())
        bwin = 100 * float((b > 0).mean())
        mean = float(s.mean())
        bmean = float(b.mean())
        edge = mean - bmean
        out["horizons"][f"{h}d"] = {
            "n": int(len(s)), "win_pct": round(win, 1),
            "mean_pct": round(mean, 2), "median_pct": round(float(np.median(s)), 2),
            "baseline_win_pct": round(bwin, 1), "baseline_mean_pct": round(bmean, 2),
            "win_edge_pts": round(win - bwin, 1),
            "return_edge_pts": round(edge, 2),
            "net_after_cost_pct": round(edge - COST, 2),
            "verdict": "survives" if edge - COST > 0 else "fails",
        }
        print(f"  {h:>3} {len(s):>9,} {win:>6.1f}% {mean:>+8.2f}% {np.median(s):>+8.2f}% | "
              f"{bwin:>9.1f}% {bmean:>+9.2f}% {edge:>+7.2f} {edge-COST:>+7.2f}")
        lines.append(f"{h} sessions: win rate {win:.1f} per cent against a {bwin:.1f} per cent "
                     f"baseline, mean {mean:+.2f} per cent against {bmean:+.2f}.")

    print()
    print("CLAIM CHECK:")
    claimed = {5: 58, 15: 58, 30: 61, 90: 64}
    for h, cw in claimed.items():
        k = f"{h}d"
        if k in out["horizons"]:
            got = out["horizons"][k]["win_pct"]
            base = out["horizons"][k]["baseline_win_pct"]
            print(f"  {h:>3}d: claimed {cw}% | measured {got}% | baseline {base}% | "
                  f"{'claim plausible' if got >= cw - 2 else 'claim NOT supported'}")

    out["note"] = ("A win rate alone says nothing: a strategy that takes +0.1 per cent many times and "
                   "-50 per cent once can win 90 per cent of the time and still lose money. The mean "
                   "and median are what decide, and both are reported. Every horizon is also compared "
                   "against the base rate on all days, because a signal that wins 55 per cent of the "
                   "time in a market that rises 53 per cent of the time has almost no edge. "
                   + " ".join(lines))

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
