#!/usr/bin/env python3
"""
combine_bhavcopy.py - sirf combine karo. Dobara download nahi.

KYUN YEH ALAG FILE HAI. Tumne 2,700 din download kar liye hain - woh Drive par CSV ke roop mein
hain. Sirf unhe ek parquet mein jodna baaki hai. Poora collector dobara chalane ki zaroorat nahi.

PURANA COMBINE KYUN FAIL HOTA THA. Woh har file ka frame ek list mein rakhta tha aur phir concat
karta tha: 2,700 files x ~3,000 rows = 8 million rows, frames ke liye 6-8 GB, concat ke waqt double.
Colab free mein 12.7 GB hai, toh woh ant mein mar jata tha - 94% download ke baad.

YEH FILE EK-EK FILE LIKHTI HAI, parquet writer se, aur har 100 files par progress dikhati hai.
Memory flat rehti hai, aur tumhe dikhta hai ki chal raha hai.

COLAB MEIN
----------
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/combine_bhavcopy.py -O cb.py
  %run cb.py
  combine()

Ya folder doosra hai to:
  combine('/content/drive/MyDrive/ArthaSaar/gaps/bhavcopy')
"""

import glob
import os
import time


def combine(folder=None, out=None, batch_note=100):
    """
    CSV files ko ek parquet mein jodo. Incremental, progress ke saath.

    Returns dict ya None agar kuch na mile.
    """
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pqmod

    if folder is None:
        folder = "/content/drive/MyDrive/ArthaSaar/gaps/bhavcopy"
    if out is None:
        out = os.path.join(folder, "delivery_all.parquet")

    files = sorted(glob.glob(os.path.join(folder, "*.csv")))
    print(f"folder: {folder}")
    print(f"csv files: {len(files):,}")
    if not files:
        print("\nkoi CSV nahi mili. Folder path check karo.")
        print("  collect_bhavcopy() se download hui files yahan honi chahiye.")
        return None

    if os.path.exists(out):
        try:
            os.remove(out)
            print(f"purana {os.path.basename(out)} hata diya")
        except Exception as e:
            print(f"purana file nahi hata: {e}")

    RENAME = {"TOTTRDQTY": "TTL_TRD_QNTY", "TOTTRDVAL": "TURNOVER_LACS",
              "TIMESTAMP": "DATE1", "TOTALTRADES": "NO_OF_TRADES",
              "PREVCLOSE": "PREV_CLOSE", "LAST": "LAST_PRICE"}
    KEEP = ("SYMBOL", "SERIES", "DATE1", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE",
            "CLOSE_PRICE", "AVG_PRICE", "TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER")

    writer = None
    schema = None
    total = 0
    skipped = 0
    first_date = None
    last_date = None
    t0 = time.time()

    print("\nshuru... (har 100 files par progress)\n")

    for i, path in enumerate(files, 1):
        try:
            d = pd.read_csv(path, on_bad_lines="skip", engine="python")
        except Exception:
            skipped += 1
            continue
        if d.empty:
            skipped += 1
            continue

        d.columns = [str(c).strip().upper() for c in d.columns]
        d = d.rename(columns={k: v for k, v in RENAME.items() if k in d.columns})
        if "DATE1" not in d.columns:
            skipped += 1
            continue

        # filter and shrink BEFORE keeping anything
        if "SERIES" in d.columns:
            d["SERIES"] = d["SERIES"].astype(str).str.strip()
            d = d[d["SERIES"] == "EQ"]
        if d.empty:
            continue

        d = d[[c for c in KEEP if c in d.columns]]
        for c in ("CLOSE_PRICE", "AVG_PRICE", "DELIV_PER", "TTL_TRD_QNTY"):
            if c in d.columns:
                d[c] = pd.to_numeric(d[c], errors="coerce")

        dt = pd.to_datetime(d["DATE1"], errors="coerce", dayfirst=True).dropna()
        if len(dt):
            lo, hi = dt.min().date(), dt.max().date()
            first_date = lo if first_date is None or lo < first_date else first_date
            last_date = hi if last_date is None or hi > last_date else last_date

        table = pa.Table.from_pandas(d, preserve_index=False)
        if writer is None:
            schema = table.schema
            writer = pqmod.ParquetWriter(out, schema)
        else:
            table = table.cast(schema)
        writer.write_table(table)
        total += len(d)

        if i % batch_note == 0:
            el = time.time() - t0
            rate = i / el if el else 0
            left = (len(files) - i) / rate if rate else 0
            print(f"  {i:,} / {len(files):,} files · {total:,} rows · "
                  f"{el:.0f}s lage · ~{left:.0f}s bache")

    if writer is None:
        print("\nkoi file padhi nahi ja saki. CSV format check karo.")
        return None

    writer.close()
    el = time.time() - t0

    print(f"\ndone: {total:,} rows · {el:.0f}s")
    print(f"  likha: {out}  ({os.path.getsize(out)/1024/1024:.1f} MB)")
    if first_date and last_date:
        print(f"  dates: {first_date} to {last_date}")
    print(f"  skip hui: {skipped} files")
    print(f"  delivery column: {'hai' if schema and 'DELIV_PER' in schema.names else 'nahi'}")

    # quick read-back so the result is proven, not assumed
    try:
        chk = pqmod.read_table(out, columns=["DELIV_PER"])
        col = chk.column("DELIV_PER").to_pandas()
        filled = col.notna().sum()
        print(f"  read-back: {filled:,} of {len(col):,} rows mein delivery hai "
              f"({100*filled/max(len(col),1):.0f}%)")
    except Exception as e:
        print(f"  read-back fail: {str(e)[:60]}")

    return {"rows": total, "path": out, "first": str(first_date) if first_date else None,
            "last": str(last_date) if last_date else None, "skipped": skipped,
            "seconds": round(el)}


if __name__ == "__main__":
    combine()
