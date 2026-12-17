#!/usr/bin/env python3
"""
nse_bhavcopy.py - NSE ka bhavcopy, apna code, koi package nahi.

KYUN APNA. `jugaad-data` kaam karta hai, par woh usi NSE ke upar ek wrapper hai. Wrapper ka matlab
hai ki jab NSE URL badle, tumhe kisi aur ke release ka intezaar karna padta hai - aur NSE URL badalta
rehta hai. Yeh file seedha NSE se leti hai, do formats jaanti hai, aur dono fail hon par saaf kehti
hai kyun.

DO FORMAT, AUR YEH JAAN-BOOJH KAR HAI
  UDIFF   BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip    naya format, zipped, 3,700+ symbols
  legacy  sec_bhavdata_full_DDMMYYYY.csv                    purana format, plain CSV, EQ + series

NSE COOKIE MAANGTA HAI. Bina warm-up ke woh 401 ya empty body deta hai. Ek GET homepage par teen
cookies set karta hai, aur uske baad archives khulte hain. Yeh sabse aam wajah hai ki log "NSE ne
block kar diya" samajhte hain jab actually cookie nahi tha.

RETRY. Teen koshish, badhte hue wait ke saath. NSE aksar pehli call par 200 deta hai par empty body -
isliye body ka size bhi check hota hai, sirf status code nahi.

Usage
-----
  python nse_bhavcopy.py --date 2026-12-16
  python nse_bhavcopy.py --date 2026-12-16 --out data/candles/2026-12-16.parquet
  python nse_bhavcopy.py --range 2026-12-01 2026-12-17 --out data/candles/
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import sys
import time
import zipfile
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
WARMUP = "https://www.nseindia.com/market-data/live-equity-market"
UDIFF = ("https://nsearchives.nseindia.com/content/cm/"
         "BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip")
LEGACY = ("https://nsearchives.nseindia.com/products/content/"
          "sec_bhavdata_full_{dmy}.csv")
MIN_BYTES = 5000


def _session():
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                      "Accept": "*/*", "Referer": "https://www.nseindia.com/"})
    try:
        s.get(WARMUP, timeout=25)
    except Exception:
        pass
    return s


def _norm(df):
    """One shape whichever format arrived. Columns differ between the two routes."""
    import pandas as pd
    cols = {c.lower().strip(): c for c in df.columns}

    def pick(*names):
        for n in names:
            if n.lower() in cols:
                return cols[n.lower()]
        return None

    need = pick("tckrsymb", "symbol", "ch_symbol")
    if need is None:
        raise ValueError(f"no symbol column in {list(df.columns)[:8]}")

    # EVERY OPTIONAL COLUMN IS GUARDED. The first version did df[pick(...)] directly, so a format
    # without a trades column produced KeyError: None and every route "failed" - the error named a
    # missing column while the file itself had arrived fine.
    def col(*names, numeric=True):
        c = pick(*names)
        if c is None:
            return pd.Series([float("nan")] * len(df))
        return pd.to_numeric(df[c], errors="coerce") if numeric else df[c].astype(str).str.strip()

    out = pd.DataFrame({
        "symbol": df[need].astype(str).str.strip(),
        "series": col("sctysrs", "series", "ch_series", numeric=False).fillna(""),
        "date": col("traddt", "date1", "mtimestamp", numeric=False),
        "open": col("opnpric", "open", "ch_opening_price"),
        "high": col("hghpric", "high", "ch_trade_high_price"),
        "low": col("lwpric", "low", "ch_trade_low_price"),
        "close": col("clspric", "close", "ch_closing_price"),
        "prev_close": col("prvsclsgpric", "prevclose", "ch_previous_cls_price"),
        "volume": col("ttltradgvol", "tottrdqty", "ch_tot_traded_qty"),
        "value": col("ttltrfval", "tottrdval", "ch_tot_traded_val"),
        "trades": col("ttlnbftrad", "total trades", "ch_total_trades"),
    })
    out = out.dropna(subset=["close"])
    out = out[out["close"] > 0]
    return out.reset_index(drop=True)


def _udiff(s, day):
    import pandas as pd
    url = UDIFF.format(ymd=day.strftime("%Y%m%d"))
    r = s.get(url, timeout=40)
    if r.status_code != 200 or len(r.content) < MIN_BYTES:
        raise ValueError(f"status {r.status_code}, {len(r.content)} bytes")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        name = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
        if not name:
            raise ValueError(f"no csv inside {z.namelist()[:3]}")
        raw = z.read(name)
    return _norm(pd.read_csv(io.BytesIO(raw)))


def _legacy(s, day):
    import pandas as pd
    url = LEGACY.format(dmy=day.strftime("%d%m%Y"))
    r = s.get(url, timeout=40)
    if r.status_code != 200 or len(r.content) < MIN_BYTES:
        raise ValueError(f"status {r.status_code}, {len(r.content)} bytes")
    df = pd.read_csv(io.StringIO(r.content.decode("utf-8", "replace")))
    df.columns = [c.strip() for c in df.columns]
    return _norm(df)


def fetch(day: dt.date, session=None, tries=3, verbose=True):
    """
    Returns (DataFrame, source). Raises with both reasons when every route and retry fails.
    UDIFF first because it carries more series; legacy second because it is a different endpoint
    and a layout change on one rarely takes both down on the same day.
    """
    s = session or _session()
    problems = []
    for attempt in range(1, tries + 1):
        for name, fn in (("udiff", _udiff), ("legacy", _legacy)):
            t0 = time.time()
            try:
                df = fn(s, day)
                if not len(df):
                    raise ValueError("empty frame")
                if verbose:
                    print(f"  {day} {name}: {len(df):,} rows, {df['symbol'].nunique():,} symbols, "
                          f"{time.time()-t0:.1f}s")
                return df, name
            except Exception as e:
                problems.append(f"{name}#{attempt}: {type(e).__name__}: {str(e)[:70]}")
                if verbose:
                    print(f"  {day} {name} attempt {attempt}: {problems[-1]}")
        if attempt < tries:
            time.sleep(2 * attempt)
            s = _session()          # cookies expire; a fresh warm-up costs one request
    raise RuntimeError(f"{day}: every route failed -> " + " | ".join(problems[-4:]))


def main() -> int:
    ap = argparse.ArgumentParser(description="NSE bhavcopy, directly, no wrapper package.")
    ap.add_argument("--date", default="")
    ap.add_argument("--range", nargs=2, default=None, metavar=("FROM", "TO"))
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import pandas as pd

    days = []
    if args.range:
        a = dt.date.fromisoformat(args.range[0])
        b = dt.date.fromisoformat(args.range[1])
        d = a
        while d <= b:
            if d.weekday() < 5:          # NSE does not publish on a weekend
                days.append(d)
            d += dt.timedelta(days=1)
    else:
        days = [dt.date.fromisoformat(args.date) if args.date else dt.date.today()]

    s = _session()
    frames, failures = [], []
    for d in days:
        try:
            df, src = fetch(d, session=s)
            df["source"] = src
            frames.append(df)
        except Exception as e:
            failures.append(str(e)[:120])
        time.sleep(0.6)

    if not frames:
        print("kuch nahi mila")
        for f in failures:
            print("  ", f)
        return 1

    all_df = pd.concat(frames, ignore_index=True)
    print(f"\n{len(all_df):,} rows | {all_df['symbol'].nunique():,} symbols | "
          f"{all_df['date'].nunique()} sessions | failed {len(failures)}")

    if args.out:
        out = Path(args.out)
        if out.suffix == ".parquet" or not args.range:
            out.parent.mkdir(parents=True, exist_ok=True)
            all_df.to_parquet(out, index=False)
            print(f"-> {out}")
        else:
            out.mkdir(parents=True, exist_ok=True)
            for d, g in all_df.groupby("date"):
                g.to_parquet(out / f"{d}.parquet", index=False)
            print(f"-> {out}/ ({all_df['date'].nunique()} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
