#!/usr/bin/env python3
"""
volume_spike_test.py - volume spike ke baad kya hota hai?

SAWAAL. Jab kisi stock ka volume uske 20-din average ka 3 guna ho jaye, aur price upar band ho -
kya agle 5, 10, 20 session mein woh badhta hai?

KYUN YEH TEST. Yeh har YouTube video mein sunne ko milta hai: "volume spike ke saath breakout".
Kabhi test nahi hua is repo mein. Ab data hai - 4.7 million rows, 2016-2026, adjusted prices.

TEEN GROUPS, KYUNKI SIRF SPIKE DEKHNA KAAMI HAI:
  spike_up    - volume 3x aur price up (jo sab kehte hain)
  spike_down  - volume 3x aur price down
  no_spike    - baaki sab din (baseline)

Agar spike_up sirf spike_down se behtar hai par no_spike se nahi, to spike ka koi matlab nahi.
Agar spike_up no_spike se behtar hai, to kuch hai.

Usage
-----
  python volume_spike_test.py --parquet data/nse/delivery_adjusted.parquet --out docs/volume_spike.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.17
HORIZONS = (5, 10, 20)


def main() -> int:
    ap = argparse.ArgumentParser(description="Does a volume spike predict anything?")
    ap.add_argument("--parquet", default="data/nse/delivery_adjusted.parquet")
    ap.add_argument("--mult", type=float, default=3.0, help="volume multiple of the 20-day mean")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    pf = pqmod.ParquetFile(p)
    cols = [c for c in ("date", "symbol", "close", "traded_qty") if c in pf.schema_arrow.names]
    if "traded_qty" not in cols:
        raise SystemExit(f"traded_qty nahi mila; columns: {pf.schema_arrow.names}")

    # SORT ONCE, THEN STREAM SYMBOL BY SYMBOL. Holding every symbol in a dict exhausted the sandbox -
    # it died allocating 21 KiB, which means nothing was left. pyarrow sorts the whole file with a
    # bounded memory pool, and because the output is ordered by symbol the rows for one symbol arrive
    # together, so each can be processed and freed as it completes.
    import tempfile
    tmp = tempfile.mktemp(suffix=".parquet")
    tbl = pqmod.read_table(p, columns=cols)
    tbl = tbl.sort_by([("symbol", "ascending"), ("date", "ascending")])
    pqmod.write_table(tbl, tmp)
    del tbl
    print(f"sorted to a temp file, {len(cols)} columns")

    acc = {"spike_up": {h: [] for h in HORIZONS},
           "spike_down": {h: [] for h in HORIZONS},
           "no_spike": {h: [] for h in HORIZONS}}
    days_used = 0
    n_symbols = 0

    def flush(d, c, q):
        nonlocal days_used
        if len(c) < 40:
            return
        vol_ma = pd.Series(q).rolling(20).mean().shift(1).to_numpy()
        ret1 = np.concatenate([[np.nan], c[1:] / c[:-1] - 1]) * 100
        with np.errstate(invalid="ignore", divide="ignore"):
            ratio = q / vol_ma
        spike = ratio >= args.mult
        up = ret1 > 0
        valid = np.isfinite(ratio) & np.isfinite(ret1)
        days_used += int(valid.sum())
        for h in HORIZONS:
            if len(c) <= h:
                continue
            fwd = ((c[h:] / c[:-h] - 1) * 100).astype("float32")
            su = spike[:-h] & up[:-h] & valid[:-h]
            sd = spike[:-h] & ~up[:-h] & valid[:-h]
            ns = ~spike[:-h] & valid[:-h]
            if su.any():
                acc["spike_up"][h].append(fwd[su])
            if sd.any():
                acc["spike_down"][h].append(fwd[sd])
            if ns.any():
                acc["no_spike"][h].append(fwd[ns])

    cur_sym, dchunk, cchunk, qchunk = None, [], [], []
    for b in pqmod.ParquetFile(tmp).iter_batches(batch_size=250_000, columns=cols):
        d = b.to_pandas().dropna(subset=["close", "traded_qty"])
        d = d[(d["close"] > 0) & (d["traded_qty"] > 0)]
        if d.empty:
            continue
        d["symbol"] = d["symbol"].astype(str).str.upper()
        for sym, g in d.groupby("symbol", sort=False):
            if sym != cur_sym:
                if cur_sym is not None:
                    flush(np.concatenate(dchunk), np.concatenate(cchunk).astype("float64"),
                          np.concatenate(qchunk))
                    n_symbols += 1
                cur_sym, dchunk, cchunk, qchunk = sym, [], [], []
            dchunk.append(g["date"].to_numpy().astype("datetime64[D]").astype("int32"))
            cchunk.append(g["close"].to_numpy(dtype="float32"))
            qchunk.append(g["traded_qty"].to_numpy(dtype="float64"))
    if cur_sym is not None:
        flush(np.concatenate(dchunk), np.concatenate(cchunk).astype("float64"),
              np.concatenate(qchunk))
        n_symbols += 1

    try:
        import os
        os.remove(tmp)
    except Exception:
        pass
    print(f"symbols processed: {n_symbols:,} | valid days: {days_used:,}")

    out = {"multiple": args.mult, "horizons": {}, "note": ""}
    lines = []
    for h in HORIZONS:
        res = {}
        for k in acc:
            # float32 keeps the final join at about 17 MB instead of 33 - the 4.6 million row
            # concatenation is what failed last, after the whole scan had already succeeded
            arr = (np.concatenate(acc[k][h]).astype("float32")
                   if acc[k][h] else np.array([], dtype="float32"))
            if len(arr) < 100:
                continue
            res[k] = {"n": int(len(arr)), "mean_pct": round(float(arr.mean()), 3),
                      "median_pct": round(float(np.median(arr)), 3),
                      "up_pct": round(100 * float((arr > 0).mean()), 1)}
        if "spike_up" not in res or "no_spike" not in res:
            continue
        edge = res["spike_up"]["mean_pct"] - res["no_spike"]["mean_pct"]
        res["edge_vs_baseline_pts"] = round(edge, 3)
        res["net_after_cost_pct"] = round(edge - COST, 3)
        res["verdict"] = ("survives" if edge - COST > 0 else "fails")
        out["horizons"][f"{h}d"] = res
        lines.append(
            f"{h:>2}d: spike_up {res['spike_up']['mean_pct']:+.3f}% (n={res['spike_up']['n']:,}) | "
            f"spike_down {res.get('spike_down',{}).get('mean_pct',float('nan')):+.3f}% | "
            f"no_spike {res['no_spike']['mean_pct']:+.3f}% | "
            f"edge {edge:+.3f} pts | net {edge-COST:+.3f}% -> {res['verdict']}")

    print(f"\nvolume >= {args.mult}x its 20-day average\n")
    print("\n".join(lines))
    out["note"] = " ".join(lines)
    out["days_scanned"] = days_used

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
