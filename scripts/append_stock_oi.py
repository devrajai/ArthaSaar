#!/usr/bin/env python3
"""
append_stock_oi.py - roz ka stock open interest, archive mein jodo.

KYUN. data/oi/oi_history.parquet mein index OI 2019 se hai - 1,964 sessions. Par
stock_oi_history.parquet mein sirf 32 sessions hain, October 2026 se. Toh har stock-level OI test
"30 sessions" par chalta hai aur kuch bhi nahi keh sakta.

YEH AAGE SE JAMA KARTA HAI, PEECHE SE NAHI. NSE ka F&O bhavcopy sirf aaj ka deta hai - uski history
free mein nahi milti. Toh yeh script roz chalti hai aur ek din jodti hai. Ek saal mein 250 sessions ho
jayenge, aur woh kisi subscription ke bina.

IDEMPOTENT. Same date pehle hata kar likhi jati hai, toh dobara chalane par duplicate nahi banta -
pipeline failure par retry normal hai.

Usage
-----
  python append_stock_oi.py --out data/oi/stock_oi_history.parquet
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
WARMUP = "https://www.nseindia.com/market-data/live-equity-market"
FO_ZIP = ("https://nsearchives.nseindia.com/content/fo/"
          "BhavCopy_NSE_FO_0_0_0_{ymd}_F_0000.csv.zip")
MIN_BYTES = 5000


def _session():
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                      "Referer": "https://www.nseindia.com/"})
    try:
        s.get(WARMUP, timeout=25)
    except Exception:
        pass
    return s


def fetch_fo(day, s=None, tries=3):
    """Stock option open interest from the F&O bhavcopy. One row per symbol and expiry."""
    import pandas as pd

    s = s or _session()
    problems = []
    for attempt in range(1, tries + 1):
        try:
            url = FO_ZIP.format(ymd=day.strftime("%Y%m%d"))
            r = s.get(url, timeout=45)
            if r.status_code != 200 or len(r.content) < MIN_BYTES:
                raise ValueError(f"status {r.status_code}, {len(r.content)} bytes")
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                name = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
                if not name:
                    raise ValueError("no csv in zip")
                raw = z.read(name)
            df = pd.read_csv(io.BytesIO(raw))
            df.columns = [c.strip() for c in df.columns]

            cols = {c.lower(): c for c in df.columns}
            def pick(*names):
                for n in names:
                    if n.lower() in cols:
                        return cols[n.lower()]
                return None

            need = pick("TckrSymb", "SYMBOL")
            if need is None:
                raise ValueError(f"no symbol column: {list(df.columns)[:8]}")

            # stock options only: OPTSTK, not OPTIDX or futures
            inst = pick("FinInstrmTp", "INSTRUMENT")
            opt = pick("OptnTp", "OPTION_TYP")
            out = pd.DataFrame({
                "date": day.strftime("%Y-%m-%d"),
                "symbol": df[need].astype(str).str.strip(),
                "expiry": df[pick("XpryDt", "EXPIRY_DT")].astype(str) if pick("XpryDt", "EXPIRY_DT") else "",
                "instrument": df[inst].astype(str) if inst else "",
                "option": df[opt].astype(str) if opt else "",
                "oi": pd.to_numeric(df[pick("OpnIntrst", "OPEN_INT")], errors="coerce"),
                "oi_change": pd.to_numeric(df[pick("ChngInOpnIntrst", "CHG_IN_OI")], errors="coerce"),
                "volume": pd.to_numeric(df[pick("TtlTradgVol", "CONTRACTS")], errors="coerce"),
                "close": pd.to_numeric(df[pick("ClsPric", "SETTLE_PR")], errors="coerce"),
            })
            # THE INSTRUMENT CODES ARE STO, IDO, STF AND IDF - NOTHING CONTAINS THE WORD "OPT".
            # The first version filtered on "OPT" in the instrument name, matched nothing, and
            # reported "no rows" on a file holding 41,540 of them. The codes mean:
            #   STO stock option   IDO index option   STF stock future   IDF index future
            # Stock options are STO; that is the series this archive is for.
            if "instrument" in out.columns and out["instrument"].str.len().any():
                out = out[out["instrument"].str.upper().isin(["STO"])]
            out = out.dropna(subset=["oi"])
            out = out[out["oi"] > 0]
            # one row per symbol: total open interest across strikes and both sides
            agg = out.groupby(["date", "symbol"], as_index=False).agg(
                expiry=("expiry", "max"), oi=("oi", "sum"),
                oi_change=("oi_change", "sum"), volume=("volume", "sum"))
            return agg
        except Exception as e:
            problems.append(f"attempt {attempt}: {type(e).__name__}: {str(e)[:70]}")
            if attempt < tries:
                time.sleep(2 * attempt)
                s = _session()
    raise RuntimeError(" | ".join(problems))


def main() -> int:
    ap = argparse.ArgumentParser(description="Append today's stock open interest to the archive.")
    ap.add_argument("--out", default="data/oi/stock_oi_history.parquet")
    ap.add_argument("--date", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import pandas as pd

    if args.date:
        day = dt.date.fromisoformat(args.date)
        print(f"stock OI for {day}")
        try:
            new = fetch_fo(day)
        except Exception as e:
            print(f"fetch failed: {str(e)[:140]}")
            return 1
    else:
        day = dt.date.today()
        new = None
        last_err = ""
        for back in range(6):
            cand = day - dt.timedelta(days=back)
            if cand.weekday() >= 5:
                continue
            print(f"stock OI try {cand}")
            try:
                new = fetch_fo(cand)
                day = cand
                break
            except Exception as e:
                last_err = str(e)[:140]
        if new is None:
            print(f"fetch failed: {last_err}")
            return 1

    if not len(new):
        print("no rows")
        return 1
    print(f"  {len(new):,} symbols, {int(new['oi'].sum()):,} total OI")

    out = Path(args.out)
    if out.exists():
        old = pd.read_parquet(out)
        before = old["date"].nunique()
        # idempotent: drop this date if it is already there, then append
        old = old[old["date"] != new["date"].iloc[0]]
        merged = pd.concat([old, new], ignore_index=True)
    else:
        before = 0
        merged = new

    merged = merged.drop_duplicates(subset=["date", "symbol"]).sort_values(["date", "symbol"])
    after = merged["date"].nunique()
    print(f"archive: {before} dates -> {after} dates ({len(merged):,} rows)")

    if args.dry_run:
        print("dry run - nothing written")
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.parquet")
    merged.to_parquet(tmp, index=False)
    tmp.replace(out)
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
