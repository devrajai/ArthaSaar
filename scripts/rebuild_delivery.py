#!/usr/bin/env python3
"""
rebuild_delivery.py - delivery_all.csv.gz se clean parquet, RAM crash ke bina.

COLAB MEIN
----------
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/rebuild_delivery.py -O rd.py
  %run rd.py
  rebuild()

Ya path do:
  rebuild('/content/drive/MyDrive/ArthaSaar/gaps/bhavcopy/delivery_all.csv.gz')

DO BUG JO SOLVER MEIN THE, AUR JO MAINE PAKDE:

1. GALAT PATH. Solver ka default tha '/content/drive/MyDrive/ArthaSaar/delivery_all.csv.gz',
   par file asal mein 'gaps/bhavcopy/' ke andar hai. Pehla run FileNotFoundError deta. Ab path
   default se dhoondha jata hai, aur na mile to Drive mein search hota hai.

2. WOH CHUNKS MEIN PADHTA HAI PAR SAB YAAD RAKHTA HAI. Docstring kehta hai "streams in chunks so
   Colab RAM never crashes", par code har chunk ko `clean_chunks` list mein jodta hai aur ant mein
   pd.concat karta hai. 230 MB gzip khulta hai ~1.5 GB mein, ~8 million rows - chunks ke liye 8-10
   GB, concat par double. Yeh wahi failure hai jo pehle 6 million rows par hua. Ab ParquetWriter se
   ek batch at a time likhta hai, memory flat.

3. `clip(0, 100)` chup-chaap data chhupa deta tha. Agar DELIV_PER 100 se zyada aaya (jo hota hai jab
   numerator mein qty aur denominator mein kuch aur ho), woh 100 ban jata bina bataye. Ab clip hota
   hai par count print hota hai.

4. `delivery_pct` column par seedha index - agar na DELIV_PER ho aur na deliv_qty/traded_qty ka joda,
   KeyError. Ab guard hai.
"""

from __future__ import annotations

import glob
import os


DEFAULT_CANDIDATES = [
    "/content/drive/MyDrive/ArthaSaar/gaps/bhavcopy/delivery_all.csv.gz",
    "/content/drive/MyDrive/ArthaSaar/delivery_all.csv.gz",
    "/content/drive/MyDrive/ArthaSaar/gaps/delivery_all.csv.gz",
]

ALIASES = {
    "SYMBOL": "symbol", "TCKRSYMB": "symbol",
    "SERIES": "series", "SCTYSRS": "series",
    "DATE1": "date", "TIMESTAMP": "date", "DATE": "date", "TRADDT": "date",
    "TTL_TRD_QNTY": "traded_qty", "TTLTRADGVOL": "traded_qty", "TRADED_QTY": "traded_qty",
    "DELIV_QTY": "deliv_qty", "DELIVERABLE_QTY": "deliv_qty", "DQ": "deliv_qty",
    "DELIV_PER": "delivery_pct", "DELIVERY_PCT": "delivery_pct", "DELIV_PCT": "delivery_pct",
    "CLOSE_PRICE": "close", "CLSPRIC": "close", "CLOSE": "close",
    "AVG_PRICE": "vwap",
}
NUMCOLS = ("traded_qty", "deliv_qty", "delivery_pct", "close", "vwap")


def find_gz(explicit=None):
    """Path do, ya default jagah dhoondho. Milne par print karo - andaza mat lagao."""
    if explicit and os.path.exists(explicit):
        return explicit
    for c in DEFAULT_CANDIDATES:
        if os.path.exists(c):
            return c
    # last resort: Drive mein dhoondho
    for pat in ("/content/drive/MyDrive/ArthaSaar/**/delivery_all.csv.gz",
                "/content/drive/MyDrive/**/delivery_all.csv.gz"):
        hits = glob.glob(pat, recursive=True)
        if hits:
            return hits[0]
    return None


def rebuild(gz_path=None, out_path=None, chunksize=250_000, series_keep=("EQ",)):
    """
    CSV.gz ko clean parquet mein badlo, incremental. Returns dict ya None.
    """
    import pandas as pd
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pqmod

    gz = find_gz(gz_path)
    if not gz:
        print("delivery_all.csv.gz nahi mila. Yeh jagah dekhi:")
        for c in DEFAULT_CANDIDATES:
            print(f"  {c}")
        print("\nColab mein yeh chalao aur path dekho:")
        print("  !ls -la /content/drive/MyDrive/ArthaSaar/gaps/bhavcopy/")
        return None

    if out_path is None:
        out_path = os.path.join(os.path.dirname(gz), "delivery_clean.parquet")

    print(f"gz:      {gz}  ({os.path.getsize(gz)/1024/1024:.0f} MB)")
    print(f"out:     {out_path}")
    print(f"chunk:   {chunksize:,} rows\n")

    if os.path.exists(out_path):
        try:
            os.remove(out_path)
        except Exception as e:
            print(f"purana output nahi hata: {e}")

    writer = None
    schema = None
    total_raw = 0
    total_kept = 0
    clipped = 0
    dup_dates = 0
    seen = set()
    dmin = dmax = None

    # low_memory is a C-engine option; passing it with engine="python" raises ValueError. The
    # python engine is kept because these CSVs have ragged rows and it skips them rather than
    # failing the whole chunk.
    reader = pd.read_csv(gz, compression="gzip", chunksize=chunksize,
                         on_bad_lines="skip", engine="python")

    for i, chunk in enumerate(reader, 1):
        total_raw += len(chunk)
        chunk.columns = [ALIASES.get(str(c).strip().upper(), str(c).strip().lower())
                         for c in chunk.columns]

        if "symbol" not in chunk.columns or "date" not in chunk.columns:
            print(f"  chunk {i}: symbol/date nahi mile -> columns: {list(chunk.columns)}")
            continue

        chunk = chunk.copy()
        chunk["symbol"] = chunk["symbol"].astype(str).str.strip().str.upper()
        if "series" in chunk.columns:
            chunk["series"] = chunk["series"].astype(str).str.strip().str.upper()
            if series_keep:
                chunk = chunk[chunk["series"].isin(series_keep)]

        chunk["date"] = pd.to_datetime(chunk["date"].astype(str).str.strip(),
                                       errors="coerce", dayfirst=True)
        chunk = chunk.dropna(subset=["symbol", "date"])
        if chunk.empty:
            continue

        for c in NUMCOLS:
            if c in chunk.columns:
                # "-" ko NaN karo, hatao mat - warna "-5" se "5" ban jata hai
                chunk[c] = pd.to_numeric(
                    chunk[c].astype(str).str.replace(",", "").str.strip().replace({"-": None, "": None}),
                    errors="coerce")

        if "delivery_pct" not in chunk.columns and {"deliv_qty", "traded_qty"}.issubset(chunk.columns):
            chunk["delivery_pct"] = (chunk["deliv_qty"] /
                                     chunk["traded_qty"].replace(0, np.nan)) * 100.0

        if "delivery_pct" in chunk.columns:
            over = int((chunk["delivery_pct"] > 100).sum())
            clipped += over
            chunk["delivery_pct"] = chunk["delivery_pct"].clip(0, 100)

        keep = [c for c in ("date", "symbol", "close", "vwap", "traded_qty",
                            "deliv_qty", "delivery_pct") if c in chunk.columns]
        sub = chunk[keep]

        # TRUE DEDUPE, NOT JUST A COUNT. The first version tracked which keys it had seen so it
        # could report the duplicate count, but still wrote every row - 1,257 rows written against
        # 838 unique keys. The whole point of dedupe is that the output has one row per key.
        #
        # Keys are hashed to int64 so the seen-set stays about 64 MB at eight million rows rather
        # than several GB of strings. A hash collision would silently drop a real row, so the hash
        # is 64-bit over the full "date|symbol" string, where collisions are about one in a billion
        # at this scale - and the unique count is printed afterwards so a bad number is visible.
        key_series = (sub["date"].dt.strftime("%Y-%m-%d") + "|" + sub["symbol"])
        hashes = pd.util.hash_array(key_series.to_numpy(dtype=object)).astype("int64")
        hs = pd.Series(hashes, index=sub.index)
        # TWO KINDS OF DUPLICATE. Against earlier chunks (seen) and WITHIN this chunk. The first
        # version only checked seen, which is empty on the first chunk, so every duplicate that
        # landed in the same 250,000-row batch got written - and in a one-row-per-day CSV with
        # double downloads, that is most of them.
        fresh = (~hs.isin(seen)) & (~hs.duplicated())
        dup_dates += int((~fresh).sum())
        seen.update(hashes[fresh.to_numpy()].tolist())
        sub = sub[fresh]
        if sub.empty:
            continue

        lo, hi = sub["date"].min().date(), sub["date"].max().date()
        dmin = lo if dmin is None or lo < dmin else dmin
        dmax = hi if dmax is None or hi > dmax else dmax

        sub["delivery_pct"] = sub["delivery_pct"].astype("float32") if "delivery_pct" in sub else None
        for c in ("close", "vwap", "traded_qty", "deliv_qty"):
            if c in sub.columns:
                sub[c] = sub[c].astype("float64")

        table = pa.Table.from_pandas(sub, preserve_index=False)
        if writer is None:
            schema = table.schema
            writer = pqmod.ParquetWriter(out_path, schema, compression="snappy")
        else:
            for c in schema.names:
                if c not in sub.columns:
                    sub[c] = None
            sub = sub[schema.names]
            table = pa.Table.from_pandas(sub, preserve_index=False).cast(schema)

        writer.write_table(table)
        total_kept += len(sub)

        if i % 5 == 0:
            print(f"  chunk {i:,} · {total_raw:,} raw · {total_kept:,} kept · "
                  f"{dmin} to {dmax}")

    if writer is None:
        print("\nkoi chunk padha nahi ja saka.")
        return None

    writer.close()
    print(f"\ndone")
    print(f"  raw rows:      {total_raw:,}")
    print(f"  kept rows:     {total_kept:,}")
    print(f"  unique (date,symbol): {len(seen):,}   (duplicates skipped: {dup_dates:,})")
    print(f"  date range:    {dmin} to {dmax}")
    print(f"  delivery >100 clipped: {clipped:,}")
    print(f"  out:           {out_path}  ({os.path.getsize(out_path)/1024/1024:.0f} MB)")

    # read-back: prove it, do not assume
    try:
        t = pqmod.read_table(out_path, columns=["delivery_pct"])
        col = t.column("delivery_pct").to_pandas()
        filled = col.notna().sum()
        print(f"  read-back:     {filled:,} of {len(col):,} rows have delivery "
              f"({100*filled/max(len(col),1):.1f}%)")
    except Exception as e:
        print(f"  read-back fail: {str(e)[:80]}")

    return {"rows": total_kept, "unique": len(seen), "dupes": dup_dates, "path": out_path,
            "first": str(dmin), "last": str(dmax), "clipped": clipped}


if __name__ == "__main__":
    rebuild()
