#!/usr/bin/env python3
"""
collect_option_chain.py - roz ka poora option chain, strike aur premium ke saath.

KYUN YEH SABSE ZAROORI COLLECTOR HAI. 45 strategies mein 34 option structures hain - condors,
butterflies, calendars, ratio spreads - aur woh isliye test nahi ho sakti ki archive mein strike-level
chain nahi hai. Sirf 30 sessions ka aggregate open interest hai, jo uske liye kaafi nahi.

NSE ka F&O bhavcopy wahi chain deta hai, free, roz. Woh 41,000 rows deta hai: har strike, har expiry,
har side, premium aur open interest ke saath. Abhi tak usme se sirf OI nikaal kar baaki phenk diya ja
raha tha.

YEH AAGE SE JAMA KARTA HAI. NSE aaj ka file deta hai, kal ka nahi. Toh ek run ek session jodta hai:
250 sessions mein ek saal, aur tab woh 34 strategies testable ho jayengi. Deri ka matlab hai data jo
kabhi nahi milega, isliye aaj shuru karna zaroori hai.

KYA RAKHTA HAI. Sirf woh columns jo ek option test ke liye chahiye: symbol, expiry, strike, side
(CE/PE), close premium, settle, open interest, change in OI, volume, underlying price. Baaki 30 columns
chhod deta hai - woh storage hain, aur storage GitHub par mehnga hai.

IDEMPOTENT. Same date pehle hata kar likhi jati hai.

Usage
-----
  python collect_option_chain.py --date 2026-12-18 --out data/fo/option_chain.parquet
  python collect_option_chain.py --dry-run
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
KEEP = ["date", "symbol", "instrument", "expiry", "strike", "option",
        "close", "settle", "oi", "oi_change", "volume", "underlying"]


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


def fetch_chain(day, s=None, tries=3):
    import pandas as pd

    s = s or _session()
    problems = []
    for attempt in range(1, tries + 1):
        try:
            r = s.get(FO_ZIP.format(ymd=day.strftime("%Y%m%d")), timeout=60)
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

            sym = pick("TckrSymb", "SYMBOL")
            inst = pick("FinInstrmTp", "INSTRUMENT")
            if sym is None or inst is None:
                raise ValueError(f"missing columns: {list(df.columns)[:8]}")

            out = pd.DataFrame({
                "date": day.strftime("%Y-%m-%d"),
                "symbol": df[sym].astype(str).str.strip(),
                "instrument": df[inst].astype(str).str.strip(),
                "expiry": df[pick("XpryDt", "EXPIRY_DT")].astype(str) if pick("XpryDt", "EXPIRY_DT") else "",
                "strike": pd.to_numeric(df[pick("StrkPric", "STRIKE_PR")], errors="coerce")
                          if pick("StrkPric", "STRIKE_PR") else 0.0,
                "option": df[pick("OptnTp", "OPTION_TYP")].astype(str) if pick("OptnTp", "OPTION_TYP") else "",
                "close": pd.to_numeric(df[pick("ClsPric", "CLOSE")], errors="coerce"),
                "settle": pd.to_numeric(df[pick("SttlmPric", "SETTLE_PR")], errors="coerce"),
                "oi": pd.to_numeric(df[pick("OpnIntrst", "OPEN_INT")], errors="coerce"),
                "oi_change": pd.to_numeric(df[pick("ChngInOpnIntrst", "CHG_IN_OI")], errors="coerce"),
                "volume": pd.to_numeric(df[pick("TtlTradgVol", "CONTRACTS")], errors="coerce"),
                "underlying": pd.to_numeric(df[pick("UndrlygPric", "UNDERLYING_VALUE")], errors="coerce")
                              if pick("UndrlygPric", "UNDERLYING_VALUE") else None,
            })

            # options only, stock and index both - a condor on Nifty is as testable as one on a stock
            out = out[out["instrument"].isin(["STO", "IDO"])]
            out = out[out["option"].isin(["CE", "PE"])]
            out = out.dropna(subset=["close"])
            out = out[out["close"] > 0]
            out = out.drop_duplicates(subset=["date", "symbol", "expiry", "strike", "option"])
            return out[KEEP].reset_index(drop=True)
        except Exception as e:
            problems.append(f"attempt {attempt}: {type(e).__name__}: {str(e)[:80]}")
            if attempt < tries:
                time.sleep(2 * attempt)
                s = _session()
    raise RuntimeError(" | ".join(problems))


def main() -> int:
    ap = argparse.ArgumentParser(description="Daily option chain, strikes and premiums included.")
    ap.add_argument("--out", default="data/fo/option_chain.parquet")
    ap.add_argument("--date", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import pandas as pd

    if args.date:
        day = dt.date.fromisoformat(args.date)
        print(f"option chain for {day}")
        try:
            new = fetch_chain(day)
        except Exception as e:
            print(f"fetch failed: {str(e)[:160]}")
            return 1
    else:
        day = dt.date.today()
        new = None
        last_err = ""
        for back in range(6):
            cand = day - dt.timedelta(days=back)
            if cand.weekday() >= 5:
                continue
            print(f"option chain try {cand}")
            try:
                new = fetch_chain(cand)
                day = cand
                break
            except Exception as e:
                last_err = str(e)[:160]
        if new is None:
            print(f"fetch failed: {last_err}")
            return 1

    if not new.len if hasattr(new, "len") else not len(new):
        print("no rows")
        return 1
    print(f"  {len(new):,} contracts | {new['symbol'].nunique()} symbols | "
          f"{new['expiry'].nunique()} expiries | {new['strike'].nunique()} strikes")

    out = Path(args.out)
    if out.exists():
        old = pd.read_parquet(out)
        before = old["date"].nunique()
        old = old[old["date"] != new["date"].iloc[0]]
        merged = pd.concat([old, new], ignore_index=True)
    else:
        before = 0
        merged = new
    merged = merged.drop_duplicates(subset=["date", "symbol", "expiry", "strike", "option"])
    merged = merged.sort_values(["date", "symbol", "expiry", "strike", "option"])
    print(f"archive: {before} sessions -> {merged['date'].nunique()} sessions "
          f"({len(merged):,} rows)")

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
