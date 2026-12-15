#!/usr/bin/env python3
"""
candle_reversal_test.py - "8 se 13 candle ke baad reversal hota hai" - kya sach hai?

CLAIM. WAY2LAABH (15 Dec 2026) ne kaha: "mark to market theory ke according jab bhi koi girta hai,
usme clear cut reversal hone ke chances zyada hain 8 se 13 candle ke baad."

KYA TEST KAR RAHE HAIN. Agar kisi stock ke N lagatar red candles aaye, to agle kuch session mein
reversal (up move) ki sambhavna badh jati hai? Aur kya woh 8-13 ke beech sabse zyada hai?

KYUN YEH TEST ZAROORI. Yeh ek specific, measurable claim hai - aur is repo mein aisa claim pehle test
nahi hua. Video ne 15-min candles ka zikr kiya; hamare paas daily hai, toh daily par test karte hain
aur woh file mein likh diya hai.

BASELINE. Har N ke liye, "N red candles ke baad agle 5 session ka return" ko "kisi bhi random din ke
baad agle 5 session ke return" se compare karte hain. Bina baseline ke "reversal hota hai" ka koi
matlab nahi - market mein 53% din up hote hain, toh reversal to hamesha "hota" hai.

Usage
-----
  python candle_reversal_test.py --parquet data/nse/delivery_adjusted.parquet --out docs/candle_reversal.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.17
FWD = 5
MAX_RUN = 16


def main() -> int:
    ap = argparse.ArgumentParser(description="Does a reversal follow 8 to 13 consecutive red candles?")
    ap.add_argument("--parquet", default="data/nse/delivery_adjusted.parquet")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod
    import tempfile
    import os

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    tmp = tempfile.mktemp(suffix=".parquet")
    tbl = pqmod.read_table(p, columns=["date", "symbol", "close"])
    tbl = tbl.sort_by([("symbol", "ascending"), ("date", "ascending")])
    pqmod.write_table(tbl, tmp)
    del tbl
    print("sorted, streaming per symbol")

    # for each run length N: forward returns after exactly N consecutive red candles
    sums = {n: 0.0 for n in range(1, MAX_RUN + 1)}
    counts = {n: 0 for n in range(1, MAX_RUN + 1)}
    base_sum = 0.0
    base_n = 0
    n_sym = 0

    def flush(c):
        nonlocal base_sum, base_n
        if len(c) < FWD + 20:
            return
        ret = np.concatenate([[np.nan], c[1:] / c[:-1] - 1]) * 100
        fwd = np.full(len(c), np.nan)
        fwd[:-FWD] = (c[FWD:] / c[:-FWD] - 1) * 100
        red = ret < 0
        # running count of consecutive red candles ending at each row
        run = np.zeros(len(c), dtype="int32")
        for i in range(1, len(c)):
            run[i] = run[i - 1] + 1 if red[i] else 0
        valid = np.isfinite(fwd) & np.isfinite(ret)
        base_sum += float(np.nansum(fwd[valid]))
        base_n += int(valid.sum())
        for n in range(1, MAX_RUN + 1):
            m = valid & (run == n)
            if m.any():
                sums[n] += float(np.nansum(fwd[m]))
                counts[n] += int(m.sum())

    cur, buf = None, []
    for b in pqmod.ParquetFile(tmp).iter_batches(batch_size=250_000, columns=["date", "symbol", "close"]):
        d = b.to_pandas().dropna(subset=["close"])
        d = d[d["close"] > 0]
        if d.empty:
            continue
        d["symbol"] = d["symbol"].astype(str).str.upper()
        for sym, g in d.groupby("symbol", sort=False):
            if sym != cur:
                if cur is not None:
                    flush(np.concatenate(buf).astype("float64")); n_sym += 1
                cur, buf = sym, []
            buf.append(g["close"].to_numpy(dtype="float32"))
    if cur is not None:
        flush(np.concatenate(buf).astype("float64")); n_sym += 1
    try:
        os.remove(tmp)
    except Exception:
        pass

    base = base_sum / base_n if base_n else float("nan")
    print(f"symbols: {n_sym:,} | baseline days: {base_n:,} | baseline {FWD}d mean {base:+.3f}%\n")

    out = {"forward_sessions": FWD, "baseline_mean_pct": round(base, 3), "runs": {}, "note": ""}
    print(f"  {'red run':>8}{'n':>10}{'mean':>10}{'edge':>9}{'net':>9}")
    print("  " + "-" * 46)
    lines = []
    for n in range(1, MAX_RUN + 1):
        if counts[n] < 500:
            continue
        m = sums[n] / counts[n]
        edge = m - base
        net = edge - COST
        out["runs"][str(n)] = {"n": counts[n], "mean_pct": round(m, 3),
                               "edge_pts": round(edge, 3), "net_after_cost_pct": round(net, 3)}
        print(f"  {n:>8}{counts[n]:>10,}{m:>+9.3f}%{edge:>+8.3f}{net:>+8.3f}")

    # is the 8-13 band better than the rest?
    band = [n for n in range(8, 14) if str(n) in out["runs"]]
    rest = [n for n in out["runs"] if int(n) not in band]
    if band:
        bmean = sum(out["runs"][str(n)]["mean_pct"] * out["runs"][str(n)]["n"] for n in band) / \
                sum(out["runs"][str(n)]["n"] for n in band)
        rmean = (sum(out["runs"][n]["mean_pct"] * out["runs"][n]["n"] for n in rest) /
                 sum(out["runs"][n]["n"] for n in rest)) if rest else float("nan")
        out["band_8_13_mean_pct"] = round(bmean, 3)
        out["other_runs_mean_pct"] = round(rmean, 3)
        out["band_vs_other_pts"] = round(bmean - rmean, 3)
        out["band_vs_baseline_pts"] = round(bmean - base, 3)
        out["verdict"] = ("survives" if bmean - base - COST > 0 and bmean > rmean else "fails")
        lines.append(
            f"8-13 red candles: mean {bmean:+.3f}% over the next {FWD} sessions. "
            f"Other run lengths {rmean:+.3f}%. Baseline {base:+.3f}%. "
            f"Band beats baseline by {bmean-base:+.3f} points, which is "
            f"{'above' if bmean-base-COST > 0 else 'below'} the {COST} per cent round trip. "
            f"Verdict: {out['verdict']}.")
        print()
        print(lines[-1])

    out["note"] = " ".join(lines) or "insufficient data"
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
