#!/usr/bin/env python3
"""
fetch_bhavcopy_fallback.py - bhavcopy do raste se, aur jo pehle chale woh jeete.

KYUN YEH BANAYA. NSE ka direct download 14 December se fail ho raha tha, aur pipeline ka freshness
gate usi par ruk gaya. Ek hi raste par nirbhar rehna wahi galti thi. `jugaad-data` package wahi UDiFF
bhavcopy deta hai, ek call mein, aur test mein 16 December ka poora file 0.1 second mein aaya.

  direct NSE    https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv
  jugaad-data   bhavcopy_udiff_raw(date) -> CSV string -> DataFrame

TEEN CHEEZEIN JO TEST SE PATA CHALIN
  3,718 symbols milte hain, hamare 2,666 se zyada - GB (sovereign gold bond) aur doosri series bhi
  aati hain, sirf EQ nahi
  0.1 second per session, direct download se tez
  CH_TIMESTAMP ek din peeche hota hai, TradDt sahi hota hai - isliye TradDt use hota hai

YE FILE NAHI LIKHTI. Yeh sirf fetch karke return karti hai, taaki jo script isse bulaye woh apna
output likhe. Ek hi jagah likhna, warna do writers ek doosre ko overwrite karenge.

Usage
-----
  from fetch_bhavcopy_fallback import fetch_bhavcopy
  df, source = fetch_bhavcopy(date(2026, 12, 16))
"""

from __future__ import annotations

import datetime as dt
import io
import sys
import time
import urllib.request


def _norm(df):
    """One shape from either route, so callers do not branch on the source."""
    import pandas as pd

    cols = {c.lower(): c for c in df.columns}

    def pick(*names):
        for n in names:
            if n.lower() in cols:
                return cols[n.lower()]
        return None

    out = pd.DataFrame({
        "symbol": df[pick("TckrSymb", "SYMBOL", "CH_SYMBOL")].astype(str).str.strip(),
        "series": df[pick("SctySrs", "SERIES", "CH_SERIES")].astype(str).str.strip(),
        "date": df[pick("TradDt", "DATE1", "mTIMESTAMP")].astype(str),
        "open": pd.to_numeric(df[pick("OpnPric", "OPEN", "CH_OPENING_PRICE")], errors="coerce"),
        "high": pd.to_numeric(df[pick("HghPric", "HIGH", "CH_TRADE_HIGH_PRICE")], errors="coerce"),
        "low": pd.to_numeric(df[pick("LwPric", "LOW", "CH_TRADE_LOW_PRICE")], errors="coerce"),
        "close": pd.to_numeric(df[pick("ClsPric", "CLOSE", "CH_CLOSING_PRICE")], errors="coerce"),
        "prev_close": pd.to_numeric(df[pick("PrvsClsgPric", "PREVCLOSE", "CH_PREVIOUS_CLS_PRICE")],
                                    errors="coerce"),
        "volume": pd.to_numeric(df[pick("TtlTradgVol", "TOTTRDQTY", "CH_TOT_TRADED_QTY")],
                                errors="coerce"),
        "value": pd.to_numeric(df[pick("TtlTrfVal", "TOTTRDVAL", "CH_TOT_TRADED_VAL")],
                               errors="coerce"),
    })
    out = out.dropna(subset=["close"])
    out = out[out["close"] > 0]
    return out.reset_index(drop=True)


def _via_jugaad(day: dt.date):
    import pandas as pd
    from jugaad_data.nse import NSEArchives

    raw = NSEArchives().bhavcopy_udiff_raw(day)
    if not raw or len(raw) < 1000:
        raise ValueError(f"jugaad returned {len(raw) if raw else 0} characters")
    return _norm(pd.read_csv(io.StringIO(raw)))


def _via_direct(day: dt.date):
    import pandas as pd

    stamp = day.strftime("%d%m%Y")
    url = f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{stamp}.csv"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=45) as r:
        body = r.read()
    if len(body) < 5000:
        raise ValueError(f"direct returned {len(body)} bytes")
    df = pd.read_csv(io.StringIO(body.decode("utf-8", "replace")))
    df.columns = [c.strip() for c in df.columns]
    return _norm(df)


def fetch_bhavcopy(day: dt.date, verbose=True):
    """
    Returns (DataFrame, source_name). Raises only when both routes fail.
    The order is jugaad first because it was the faster of the two in testing, and direct second
    because it needs no package at all - so a broken dependency is not a broken pipeline.
    """
    errors = []
    for name, fn in (("jugaad-data", _via_jugaad), ("direct-nse", _via_direct)):
        t0 = time.time()
        try:
            df = fn(day)
            if df is None or not len(df):
                raise ValueError("empty frame")
            if verbose:
                print(f"  {name}: {len(df):,} rows, {df['symbol'].nunique():,} symbols, "
                      f"{time.time()-t0:.1f}s")
            return df, name
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__}: {str(e)[:90]}")
            if verbose:
                print(f"  {name} failed: {errors[-1]}")
    raise RuntimeError("both routes failed -> " + " | ".join(errors))


if __name__ == "__main__":
    d = dt.date.today()
    if len(sys.argv) > 1:
        d = dt.date.fromisoformat(sys.argv[1])
    print(f"bhavcopy for {d}")
    df, src = fetch_bhavcopy(d)
    print(f"\nsource: {src}")
    print(df.head(5).to_string(index=False))
    print(f"\nseries: {df['series'].value_counts().head(6).to_dict()}")
