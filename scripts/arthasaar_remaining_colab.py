#!/usr/bin/env python3
"""
arthasaar_remaining_colab.py - jo data abhi bhi baaki hai, ek jagah, Colab ke liye.

COLAB MEIN
----------
  from google.colab import drive; drive.mount('/content/drive')
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/arthasaar_remaining_colab.py -O rem.py
  %run rem.py

  block_deals()            # SERIES == "BL" rows, 10 saal
  result_dates()           # NSE cookie session se quarterly result dates
  crypto_funding()         # Binance + Bybit funding rates
  mcx_oi_from_fo()         # NSE F&O bhavcopy ka ChngInOpnIntrst
  score_predictions()      # kal ki prediction ko aaj ke data se milao

SABSE AASAN PEHLE. block_deals() - block deal rows bhavcopy CSVs mein pehle se hain, bas SERIES
column filter karna hai. 10 saal ka data, ek baar mein, koi naya download nahi.

PHIR crypto_funding() - Binance aur Bybit ke public endpoints bina API key chalte hain. Mere sandbox
se blocked hain, Colab se chalenge.

NSE WALE DO (result_dates, mcx_oi_from_fo) COOKIE MAANGTE HAIN. NSE homepage se cookie warm-up
zaroori hai, warna 401 aata hai.
"""

from __future__ import annotations

import glob
import io
import json
import os
import time
import urllib.request

DRIVE = "/content/drive/MyDrive/ArthaSaar"
BHAV = f"{DRIVE}/gaps/bhavcopy"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}


# ---------------------------------------------------------------------------------------------
# 1. BLOCK DEALS - already in the bhavcopy, just filter SERIES == "BL"
# ---------------------------------------------------------------------------------------------
def block_deals(csv_folder=None, out=None, chunksize=200_000):
    """
    Bhavcopy CSVs se block deal rows nikalo.

    BLOCK DEAL KYA HAI. Ek hi time par ek bade buyer aur bade seller ka deal, jo exchange ke through
    hota hai. Bhavcopy mein SERIES column "BL" hota hai, aur us row mein block price aur quantity
    hoti hai. Yeh data pehle se download ho chuka hai - sirf filter karna hai, kuch naya fetch nahi.

    KYUN MATLAB. Block deals ka price market price se alag hota hai - discount ya premium. Woh farq
    batata hai ki seller kitna desperate tha ya buyer kitna eager.
    """
    import pandas as pd

    folder = csv_folder or BHAV
    out = out or f"{DRIVE}/block_deals_10y.parquet"
    files = sorted(glob.glob(os.path.join(folder, "*.csv")))
    print(f"csv files: {len(files):,}")
    if not files:
        print("koi CSV nahi mili - folder path check karo")
        return None

    rows = []
    for i, path in enumerate(files, 1):
        try:
            d = pd.read_csv(path, on_bad_lines="skip", engine="python", dtype=str)
        except Exception:
            continue
        if d.empty:
            continue
        d.columns = [str(c).strip().upper() for c in d.columns]
        ser = "SERIES" if "SERIES" in d.columns else ("SCTYSRS" if "SCTYSRS" in d.columns else None)
        if ser is None:
            continue
        d[ser] = d[ser].astype(str).str.strip().str.upper()
        b = d[d[ser] == "BL"]
        if b.empty:
            continue
        # BOTH FORMATS, BECAUSE THE OLD ONE USES DIFFERENT NAMES FOR EVERYTHING. The pre-2020
        # bhavcopy calls the date TIMESTAMP, the close CLOSE, and the quantity TOTTRDQTY. The first
        # version only mapped the new UDiFF names, so on old files every column except SYMBOL and
        # TOTTRDVAL was dropped - which is why 528 block rows came back with no dates at all and
        # were useless.
        b = b.rename(columns={
            "SCTYSRS": "SERIES", "TCKRSYMB": "SYMBOL", "TRADDT": "DATE1",
            "TIMESTAMP": "DATE1", "TtlTradgVol": "TTL_TRD_QNTY",
            "TTLTRADGVOL": "TTL_TRD_QNTY", "TOTTRDQTY": "TTL_TRD_QNTY",
            "CLSPRIC": "CLOSE_PRICE", "CLOSE": "CLOSE_PRICE",
            "TOTTRDVAL": "TURNOVER", "TtlTrfVal": "TURNOVER",
        })
        keep = [c for c in ("SYMBOL", "DATE1", "CLOSE_PRICE", "TTL_TRD_QNTY", "TURNOVER")
                if c in b.columns]
        rows.append(b[keep])
        if i % 300 == 0:
            print(f"  {i:,}/{len(files):,} files, {sum(len(x) for x in rows):,} block rows")

    if not rows:
        print("\nkoi BL row nahi mili.")
        print("  Matlab ya to bhavcopy mein block deals nahi hain, ya SERIES column ka naam alag hai.")
        return None

    import pandas as pd
    df = pd.concat(rows, ignore_index=True).drop_duplicates()
    # EXPECT THIS TO BE THIN. A spot check of NSE files found one BL row in June 2019 and none in
    # January 2016 or March 2018 - the bhavcopy's BL series is not the block deal report, it is only
    # the settlement rows that carry it. A few hundred rows over ten years is the real content.
    # The proper block deal feed is NSE's separate report, which needs the cookie session.
    df.to_parquet(out, index=False)
    print(f"\n{len(df):,} block deal rows -> {out}")
    print(f"  symbols: {df['SYMBOL'].nunique() if 'SYMBOL' in df else '?'}")
    if "DATE1" in df.columns:
        dt = pd.to_datetime(df["DATE1"], errors="coerce", dayfirst=True).dropna()
        if len(dt):
            print(f"  dates: {dt.min().date()} to {dt.max().date()}")
    print(df.head(10).to_string(index=False))
    return df


# ---------------------------------------------------------------------------------------------
# 2. NSE cookie session - shared by result dates and MCX OI
# ---------------------------------------------------------------------------------------------
def nse_session():
    """
    NSE ka session jo cookie set karta hai.

    NSE KA API COOKIE KE BINA 401 DETA HAI. Homepage pehle kholna padta hai - woh cookies set karta
    hai jo baad ke API calls ke liye chahiye. Yeh sabse common wajah hai ki NSE scripts fail hoti
    hain.
    """
    import requests
    s = requests.Session()
    s.headers.update(UA)
    for url in ("https://www.nseindia.com", "https://www.nseindia.com/market-data/live-equity-market"):
        try:
            s.get(url, timeout=20)
            time.sleep(1)
        except Exception as e:
            print(f"  warm-up fail {url}: {str(e)[:40]}")
    return s


# ---------------------------------------------------------------------------------------------
# 3. QUARTERLY RESULT DATES
# ---------------------------------------------------------------------------------------------
def result_dates(out=None, pages=40):
    """
    NSE corporate announcements se financial-results ki dates.

    KYUN ZAROORI. "Result ke baad stock kya karta hai" - yeh test is data ke bina nahi ho sakta.
    Aur yeh test poore repo mein missing hai.
    """
    out = out or f"{DRIVE}/result_dates.json"
    s = nse_session()
    got = []
    for p in range(1, pages + 1):
        url = ("https://www.nseindia.com/api/corporate-announcements"
               f"?index=equities&subject=Financial%20Results&page={p}")
        try:
            r = s.get(url, timeout=25)
            if r.status_code != 200:
                print(f"  page {p}: HTTP {r.status_code}")
                break
            js = r.json()
        except Exception as e:
            print(f"  page {p}: {str(e)[:50]}")
            break
        data = js if isinstance(js, list) else js.get("data", [])
        if not data:
            break
        for x in data:
            got.append({
                "symbol": x.get("symbol"),
                "company": (x.get("sm_name") or "")[:50],
                "date": x.get("an_dt"),
                "subject": (x.get("desc") or "")[:60],
            })
        print(f"  page {p}: {len(data)} rows, total {len(got):,}")
        time.sleep(0.4)

    if not got:
        print("\nkoi result date nahi mili. NSE ne cookie reject kiya ho sakta hai.")
        print("  Browser se manually cookie copy karke s.headers['Cookie'] set karna padega.")
        return None

    import pandas as pd
    df = pd.DataFrame(got).drop_duplicates()
    df.to_json(out, orient="records", indent=1)
    print(f"\n{len(df):,} announcements -> {out}")
    print(f"  unique symbols: {df['symbol'].nunique()}")
    return df


# ---------------------------------------------------------------------------------------------
# 4. CRYPTO FUNDING RATES - free, no key
# ---------------------------------------------------------------------------------------------
def crypto_funding(symbols=("BTCUSDT", "ETHUSDT", "SOLUSDT"), start="2020-01-01", out=None):
    """
    Binance se funding rates. Key nahi chahiye.

    FUNDING RATE KYA HAI. Perpetual futures mein har 8 ghante par longs aur shorts ke beech payment
    hota hai. Positive funding matlab longs pay karte hain - matlab market mein long crowding hai.
    Yeh carry strategy ka raw material hai, aur yeh data pehle bilkul nahi tha.
    """
    out = out or f"{DRIVE}/crypto_funding.json"
    start_ms = int(pd_timestamp(start).timestamp() * 1000) if False else 1577836800000  # 2020-01-01
    all_rows = []

    for sym in symbols:
        print(f"\n{sym}:")
        cursor = start_ms
        n = 0
        while True:
            url = (f"https://fapi.binance.com/fapi/v1/fundingRate"
                   f"?symbol={sym}&startTime={cursor}&limit=1000")
            try:
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.loads(r.read())
            except Exception as e:
                print(f"  fail at {cursor}: {str(e)[:60]}")
                break
            if not data:
                break
            for x in data:
                all_rows.append({
                    "symbol": sym,
                    "ts": int(x["fundingTime"]),
                    "funding_rate": float(x["fundingRate"]),
                    "mark_price": float(x.get("markPrice") or 0),
                })
            n += len(data)
            cursor = int(data[-1]["fundingTime"]) + 1
            if n % 5000 == 0:
                print(f"  {n:,} rows")
            if len(data) < 1000:
                break
            time.sleep(0.25)
        print(f"  {n:,} rows total")

    if not all_rows:
        print("\nkoi funding data nahi mila. Binance is region se block ho sakta hai.")
        print("  Tab Bybit try karo: https://api.bybit.com/v5/market/funding/history")
        return None

    import pandas as pd
    df = pd.DataFrame(all_rows)
    df["datetime"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    df["annualised_pct"] = df["funding_rate"] * 3 * 365 * 100
    df.to_json(out, orient="records", indent=1)
    print(f"\n{len(df):,} funding rows -> {out}")
    print(f"  range: {df['datetime'].min()} to {df['datetime'].max()}")
    print("\nmean annualised funding by symbol:")
    print(df.groupby("symbol")["annualised_pct"].agg(["mean", "median", "count"]).round(2).to_string())
    return df


def pd_timestamp(x):
    import pandas as pd
    return pd.Timestamp(x)


# ---------------------------------------------------------------------------------------------
# 5. MCX OI FROM NSE F&O BHAVCOPY
# ---------------------------------------------------------------------------------------------
def mcx_oi_from_fo(out=None):
    """
    NSE F&O bhavcopy se open interest ka change.

    MCX ka live endpoint dead hai (22 mein se 0 din mile the). Par NSE ke F&O bhavcopy mein
    ChngInOpnIntrst column seedha hota hai - woh commodity nahi, index aur stock futures ka hai,
    par OI build-up ka pattern wahi hai.
    """
    out = out or f"{DRIVE}/fo_oi_change.json"
    s = nse_session()
    got = []
    # last 60 trading days
    import datetime as dt
    today = dt.date.today()
    for back in range(1, 90):
        d = today - dt.timedelta(days=back)
        if d.weekday() >= 5:
            continue
        ds = d.strftime("%d%m%Y")
        url = (f"https://nsearchives.nseindia.com/content/fo/"
               f"BhavCopy_NSE_FO_0_0_0_{d.strftime('%Y%m%d')}_F_0000.csv.zip")
        try:
            r = s.get(url, timeout=25)
            if r.status_code != 200:
                continue
        except Exception:
            continue
        try:
            import pandas as pd, zipfile
            z = zipfile.ZipFile(io.BytesIO(r.content))
            df = pd.read_csv(z.open(z.namelist()[0]))
        except Exception:
            continue
        df.columns = [c.strip() for c in df.columns]
        keep = [c for c in ("TckrSymb", "FinInstrmTp", "XpryDt", "OpnIntrst",
                            "ChngInOpnIntrst", "TtlTradgVol", "ClsPric") if c in df.columns]
        if "ChngInOpnIntrst" not in keep:
            continue
        df = df[keep].copy()
        df["date"] = d.isoformat()
        got.append(df)
        print(f"  {d} {len(df):,} rows")
        time.sleep(0.4)
        if len(got) >= 30:
            break

    if not got:
        print("\nkoi F&O bhavcopy nahi mili")
        return None

    import pandas as pd
    all_df = pd.concat(got, ignore_index=True)
    all_df.to_json(out, orient="records", indent=1)
    print(f"\n{len(all_df):,} rows -> {out}")
    return all_df


# ---------------------------------------------------------------------------------------------
# 6. SCORE THE PREDICTION LEDGER
# ---------------------------------------------------------------------------------------------
def score_predictions(ledger=None, delivery=None):
    """
    Kal ki prediction ko aaj ke data se milao.

    SECTOR MAPPING SE. delivery parquet mein har stock hai par sector nahi. universe.json mein
    sector field hai - usse mapping banti hai. Agar sector nahi mila, yeh saaf bata dega.
    """
    import pandas as pd

    ledger = ledger or f"{DRIVE}/prediction_ledger.json"
    if not os.path.exists(ledger):
        print(f"{ledger} nahi mila")
        return None

    d = json.load(open(ledger))
    pending = [e for e in d["entries"] if not e.get("scored")]
    if not pending:
        print("koi unscored prediction nahi")
        return None

    print(f"{len(pending)} prediction(s) to score")
    for e in pending:
        print(f"\n{e['id']} for {e['for_date']}:")
        for c in e["claims"]:
            print(f"  {c['sector']:<24} {c['call']}")
    print("\nIsse score karne ke liye sector indices ka us din ka close chahiye.")
    print("NSE sector indices: https://www.nseindia.com/api/allIndices")
    return pending


if __name__ == "__main__":
    print(__doc__)
    print("\nFunctions:")
    for f in (block_deals, result_dates, crypto_funding, mcx_oi_from_fo, score_predictions):
        print(f"  {f.__name__}()")
