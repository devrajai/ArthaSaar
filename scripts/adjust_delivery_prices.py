#!/usr/bin/env python3
"""
adjust_delivery_prices.py - delivery parquet ke prices ko splits aur bonuses ke liye adjust karo.

KYUN. Bhavcopy ke prices raw hain. Jab 10 rupaye ka share 2 rupaye ka ho jata hai (10:2 split), toh
agla din -80% dikhta hai. Woh girawat nahi hai, sirf share tuta hai. Bina adjust kiye har return,
har 200-DMA, har delivery signal ganda hai.

KAISE. NSE ke corporate actions se factor aata hai: 10 -> 2 ka factor 0.2 hai, aur "Bonus 3:1" ka
0.25. Har action ke liye, ex-date se PEHLE ke saare prices ko factor se multiply karte hain - taaki
poori series ek hi scale par ho. Yeh back-adjustment hai, jo Yahoo aur NSE dono karte hain.

MEMORY. 4.7 million rows ek saath nahi aate. Ek batch padho, usi batch mein adjust karo, likh do -
kuch bhi accumulate nahi hota. Adjustment sirf row ki apni date par depend karta hai, kisi doosri
row par nahi, isliye batch-wise karna bilkul theek hai.

Usage
-----
  python adjust_delivery_prices.py --parquet data/nse/delivery.parquet \
      --actions data/corporate_actions/splits_bonuses.csv \
      --out data/nse/delivery_adjusted.parquet
"""

from __future__ import annotations

import argparse
import os
import sys


def main() -> int:
    ap = argparse.ArgumentParser(description="Back-adjust delivery prices for splits and bonuses.")
    ap.add_argument("--parquet", default="data/nse/delivery.parquet")
    ap.add_argument("--actions", default="data/corporate_actions/splits_bonuses.csv")
    ap.add_argument("--out", default="data/nse/delivery_adjusted.parquet")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pqmod

    if not os.path.exists(args.parquet):
        raise SystemExit(f"{args.parquet} nahi mila")
    if not os.path.exists(args.actions):
        raise SystemExit(f"{args.actions} nahi mila")

    ca = pd.read_csv(args.actions)
    ca["ex_date"] = pd.to_datetime(ca["ex_date"], errors="coerce")
    ca = ca.dropna(subset=["ex_date"])
    ca["symbol"] = ca["symbol"].astype(str).str.upper()

    actions = {}
    for s, g in ca.groupby("symbol"):
        actions[s] = list(zip(
            g["ex_date"].to_numpy().astype("datetime64[D]").astype("int32"),
            g["factor"].astype(float).tolist()))
    print(f"actions: {len(ca):,} for {len(actions):,} symbols")

    pf = pqmod.ParquetFile(args.parquet)
    cols = pf.schema_arrow.names
    print(f"columns: {cols}")

    writer = None
    schema = None
    total = 0
    adjusted_symbols = set()
    changed_rows = 0

    for bi, b in enumerate(pf.iter_batches(batch_size=250_000, columns=cols), 1):
        g = b.to_pandas()
        g["symbol"] = g["symbol"].astype(str).str.upper()
        g["date"] = pd.to_datetime(g["date"])

        day = g["date"].to_numpy().astype("datetime64[D]").astype("int32")
        syms = g["symbol"].to_numpy()
        cum = np.ones(len(g), dtype="float64")

        for s in np.unique(syms):
            acts = actions.get(s)
            if not acts:
                continue
            m = syms == s
            dsub = day[m]
            f = np.ones(int(m.sum()), dtype="float64")
            for ex, fac in acts:
                f *= np.where(dsub < ex, fac, 1.0)
            if (f != 1.0).any():
                cum[m] = f
                adjusted_symbols.add(s)

        changed_rows += int((cum != 1.0).sum())
        for c in ("close", "vwap"):
            if c in g.columns:
                g[c] = g[c].astype("float64") * cum

        g = g[cols]
        t = pa.Table.from_pandas(g, preserve_index=False)
        if writer is None:
            schema = t.schema
            writer = pqmod.ParquetWriter(args.out, schema, compression="snappy")
        else:
            t = t.cast(schema)
        writer.write_table(t)
        total += len(g)
        print(f"  batch {bi:,} | {total:,} rows | {len(adjusted_symbols):,} symbols", end="\r")

    print()
    if writer is None:
        print("kuch nahi likha")
        return 1
    writer.close()

    print(f"\n{total:,} rows -> {args.out}")
    print(f"  symbols with an adjustment: {len(adjusted_symbols):,}")
    print(f"  rows whose price changed:   {changed_rows:,} ({100*changed_rows/max(total,1):.2f}%)")
    print(f"  size: {os.path.getsize(args.out)/1024/1024:.0f} MB")

    # prove it: the biggest single-day moves should be far fewer after adjustment
    # READ-BACK ON A SAMPLE, NOT THE WHOLE FILE. groupby over 4.7 million rows needs an int64 index
    # array of the same length and died allocating 36 MB. Checking the symbols that were actually
    # adjusted is both cheaper and more to the point - those are the ones that could still be wrong.
    print("\nread-back check (adjusted symbols only):")
    if not adjusted_symbols:
        print("  koi symbol adjust nahi hua")
        return 0
    sample = sorted(adjusted_symbols)[:120]
    frames = []
    for b in pqmod.ParquetFile(args.out).iter_batches(
            batch_size=400_000, columns=["date", "symbol", "close"]):
        d = b.to_pandas()
        d["symbol"] = d["symbol"].astype(str).str.upper()
        m = d["symbol"].isin(sample)
        if m.any():
            frames.append(d[m])
        if sum(len(x) for x in frames) > 900_000:
            break
    if not frames:
        print("  sample rows nahi mile")
        return 0
    chk = pd.concat(frames, ignore_index=True)
    chk["date"] = pd.to_datetime(chk["date"])
    chk = chk.sort_values(["symbol", "date"])
    chk["ret"] = chk.groupby("symbol")["close"].pct_change() * 100
    big = chk[chk["ret"].abs() > 50]
    print(f"  {len(sample)} adjusted symbols, {len(chk):,} rows")
    print(f"  days with |move| > 50%: {len(big):,} ({100*len(big)/max(len(chk),1):.3f}%)")
    if len(big):
        print("  worst remaining:")
        print(big.nlargest(5, "ret")[["symbol", "date", "ret"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
