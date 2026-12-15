#!/usr/bin/env python3
"""
delivery_control_test.py - kya delivery ka edge size aur liquidity ke baad bacha?

KYA MILA THA. Delivery alone ne 20 session mein +2.897% diya, neither ne +1.383% - 1.51 points ka
farq. Par high-delivery stocks aksar chhote aur illiquid hote hain, jinka beta zyada hota hai. Toh
woh farq delivery ka ho sakta hai ya sirf size ka.

YEH TEST. Har stock ko uske apne turnover (traded_qty x close) ke quintile mein daalo, aur phir
dekho ki HAR quintile ke andar high delivery ne low delivery se behtar kiya ya nahi. Agar farq har
quintile mein hai, toh woh delivery ka hai. Agar sirf chhote stocks mein hai, toh woh size hai.

Yeh wahi control hai jo poore repo mein missing tha - aur jiske bina koi bhi "signal" sirf beta ho
sakta hai.

Usage
-----
  python delivery_control_test.py --parquet data/nse/delivery.parquet --out docs/delivery_control.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

H = 20
COST = 0.17


def main() -> int:
    ap = argparse.ArgumentParser(description="Does delivery survive a size control?")
    ap.add_argument("--parquet", default="data/nse/delivery.parquet")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    pf = pqmod.ParquetFile(p)
    cols = [c for c in ("date", "symbol", "close", "vwap", "traded_qty", "delivery_pct")
            if c in pf.schema_arrow.names]

    per = {}
    for batch in pf.iter_batches(batch_size=400_000, columns=cols):
        b = batch.to_pandas().dropna(subset=["close", "delivery_pct", "traded_qty"])
        b = b[(b["close"] > 0) & (b["traded_qty"] > 0)]
        if b.empty:
            continue
        turnover = (b["close"].astype("float64") * b["traded_qty"].astype("float64")).to_numpy()
        day = b["date"].values.astype("datetime64[D]").astype("int32")
        cl = b["close"].values.astype("float32")
        dl = b["delivery_pct"].values.astype("float32")
        to = turnover.astype("float32")
        syms = b["symbol"].values
        for s in np.unique(syms):
            m = syms == s
            per.setdefault(s, []).append((day[m], cl[m], dl[m], to[m]))

    print(f"{len(per):,} symbols loaded\n")

    # per-symbol: forward return, delivery, and the symbol's own median turnover (a size proxy
    # NUMPY COLUMNS, NOT A LIST OF TUPLES. Building three million Python tuples costs about 200
    # bytes each - 600 MB - and that was the MemoryError. Three float32 arrays hold the same data
    # in 40 MB.
    to_arr, dl_arr, fw_arr = [], [], []
    for s, parts in per.items():
        day = np.concatenate([x[0] for x in parts])
        c = np.concatenate([x[1] for x in parts]).astype("float64")
        dl = np.concatenate([x[2] for x in parts])
        to = np.concatenate([x[3] for x in parts]).astype("float64")
        o = np.argsort(day, kind="stable")
        c, dl, to = c[o], dl[o], to[o]
        n = len(c)
        if n <= H + 30:
            continue
        med_to = float(np.median(to))
        if med_to <= 0:
            continue
        fwd = (c[H:] / c[:-H] - 1) * 100
        m = len(fwd)
        to_arr.append(np.full(m, med_to, dtype="float32"))
        dl_arr.append(dl[:m].astype("float32"))
        fw_arr.append(fwd.astype("float32"))
        per[s] = None

    if not to_arr:
        print("koi row nahi bani")
        return 1

    turnover = np.concatenate(to_arr)
    delivery = np.concatenate(dl_arr)
    fwd = np.concatenate(fw_arr)
    del to_arr, dl_arr, fw_arr
    per.clear()

    # np.digitize ON PERCENTILES, NOT pd.qcut. qcut builds several int64 index arrays the size of
    # the frame and needs 25 MB it does not have here. Five percentile cuts and a digitize is a
    # fraction of that and gives the same grouping.
    cuts = np.percentile(turnover, [20, 40, 60, 80])
    quint = np.digitize(turnover, cuts)
    high = delivery > 55
    print(f"{len(fwd):,} observations")
    print(f"quintile sizes: {[int((quint==i).sum()) for i in range(5)]}\n")

    print(f"  {'quintile':<14}{'high n':>10}{'high mean':>11}{'low n':>10}{'low mean':>11}{'gap':>9}")
    print("  " + "-" * 66)

    out = {"horizon": H, "quintiles": {}, "note": ""}
    gaps = []
    labels = ["Q1 smallest", "Q2", "Q3", "Q4", "Q5 largest"]
    for qi in range(5):
        inq = quint == qi
        hi = fwd[inq & high]
        lo = fwd[inq & ~high]
        if len(hi) < 500 or len(lo) < 500:
            continue
        gap = float(hi.mean() - lo.mean())
        gaps.append(gap)
        out["quintiles"][labels[qi]] = {
            "high_n": int(len(hi)), "high_mean_pct": round(float(hi.mean()), 3),
            "low_n": int(len(lo)), "low_mean_pct": round(float(lo.mean()), 3),
            "gap_pts": round(gap, 3),
            "net_after_cost_pct": round(float(hi.mean()) - COST, 3),
        }
        print(f"  {labels[qi]:<14}{len(hi):>10,}{hi.mean():>+10.3f}%{len(lo):>10,}{lo.mean():>+10.3f}%{gap:>+8.3f}")

    if gaps:
        pos = sum(1 for g in gaps if g > 0)
        out["quintiles_positive"] = pos
        out["quintiles_total"] = len(gaps)
        out["mean_gap_pts"] = round(sum(gaps) / len(gaps), 3)
        verdict = ("survives" if pos == len(gaps) and min(gaps) > 0 else
                   "partial" if pos >= len(gaps) - 1 else "fails")
        out["verdict"] = verdict
        note = (f"High delivery beat low delivery in {pos} of {len(gaps)} turnover quintiles, "
                f"average gap {sum(gaps)/len(gaps):+.3f} points. ")
        note += ("The gap is present inside every size band, so it is not merely a small-cap or "
                 "liquidity effect." if verdict == "survives" else
                 "The gap is not present everywhere, so part of the raw difference is size rather "
                 "than delivery." if verdict == "partial" else
                 "The gap disappears once size is held constant - the raw difference was size.")
        out["note"] = note
        print(f"\n  {note}")
        print(f"  verdict: {verdict}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
