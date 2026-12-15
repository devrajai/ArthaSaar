#!/usr/bin/env python3
"""
fetch_mf_and_crypto_colab.py - mutual fund NAV aur crypto intraday, Colab ke liye.

KYUN COLAB. AMFI aur Coinbase dono mere sandbox se blocked hain (allowlist par nahi), par Colab se
chalte hain. Maine endpoints verify kiye hain, code chala nahi sakta.

COLAB MEIN
----------
  from google.colab import drive; drive.mount('/content/drive')
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/fetch_mf_and_crypto_colab.py -O mfc.py
  %run mfc.py
  mf_nav()                 # AMFI, 2006 se aaj tak, saare AMCs
  crypto_intraday()        # Coinbase, 15m aur 1h

1. MUTUAL FUND NAV - AMFI
=========================
AMFI ek hi text file deta hai jisme saare AMCs ki saari schemes ki latest NAV hoti hai. History ke
liye har scheme ka apna endpoint hai:
  https://api.mfapi.in/mf/{code}          - poora NAV history, ek scheme
  https://api.mfapi.in/mf                 - saari schemes ki list, code ke saath

Yeh free hai, key nahi chahiye, aur 2006 se data deta hai. Isi liye mfapi.in use kar rahe hain -
AMFI ka bulk file sirf latest deta hai.

YEH KITNA BADA KAAM HAI: ~15,000 schemes. Ek-ek call 0.5 second, toh ~2 ghante. Isliye `limit` hai -
pehle 500 schemes se shuru karo, dekho kaam karta hai, phir poora chalao.

2. CRYPTO INTRADAY - COINBASE
=============================
Coinbase Exchange public candles, granularity 900 (15m) ya 3600 (1h). 300 candles per call, toh 2
saal ke 15m ke liye ~235 calls per coin.

DO BUG JO PEHLE MIL CHUKE HAIN AUR YAHAN FIX HAIN:
  - 429 par bina cur_end badhaye loop karna = infinite loop. Yahan retry cap hai.
  - Empty response par break karna = history chup-chaap kat jati hai. Yahan gaps record hote hain
    aur walk jaari rehta hai.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request

DRIVE = "/content/drive/MyDrive/ArthaSaar"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}


def _get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# --------------------------------------------------------------------------------------------
# 1. MUTUAL FUND NAV
# --------------------------------------------------------------------------------------------
def mf_nav(limit=500, out=None, sleep=0.4):
    """
    Har scheme ka poora NAV history. limit=0 matlab saari (~15,000, ~2 ghante).
    """
    import pandas as pd

    out = out or f"{DRIVE}/mf/nav.parquet"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    print("fetching the scheme list...")
    try:
        schemes = _get("https://api.mfapi.in/mf", timeout=120)
    except Exception as e:
        print(f"scheme list fail: {str(e)[:70]}")
        return None
    print(f"schemes available: {len(schemes):,}")

    todo = schemes if not limit else schemes[:limit]
    rows = []
    failed = 0
    for i, s in enumerate(todo, 1):
        code = s.get("schemeCode")
        try:
            js = _get(f"https://api.mfapi.in/mf/{code}")
            data = js.get("data") or []
            meta = js.get("meta") or {}
            for r in data:
                rows.append({
                    "code": code,
                    "scheme": (s.get("schemeName") or "")[:80],
                    "amc": meta.get("fund_house"),
                    "category": meta.get("scheme_category"),
                    "type": meta.get("scheme_type"),
                    "date": r.get("date"),
                    "nav": r.get("nav"),
                })
        except Exception:
            failed += 1
        if i % 50 == 0:
            print(f"  {i:,}/{len(todo):,} schemes | {len(rows):,} nav rows | {failed} failed")
        time.sleep(sleep)

    if not rows:
        print("koi NAV nahi mila")
        return None

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y", errors="coerce")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    df = df.dropna(subset=["date", "nav"]).drop_duplicates(["code", "date"])
    df = df.sort_values(["code", "date"])

    df.to_parquet(out, index=False)
    print(f"\n{len(df):,} NAV rows -> {out} ({os.path.getsize(out)/1024/1024:.1f} MB)")
    print(f"  schemes: {df['code'].nunique():,} | range: {df['date'].min().date()} to {df['date'].max().date()}")
    print(f"  failed: {failed}")

    # a quick sanity number: what did a 10-year SIP actually return?
    print("\nspot check - first scheme's 10-year annualised return:")
    first = df[df["code"] == df["code"].iloc[0]].sort_values("date")
    if len(first) > 500:
        yrs = (first["date"].iloc[-1] - first["date"].iloc[0]).days / 365.25
        if yrs > 1:
            cagr = (first["nav"].iloc[-1] / first["nav"].iloc[0]) ** (1 / yrs) - 1
            print(f"  {first['scheme'].iloc[0][:50]}: {cagr*100:+.2f}% a year over {yrs:.1f} years")
    return df


# --------------------------------------------------------------------------------------------
# 2. CRYPTO INTRADAY
# --------------------------------------------------------------------------------------------
def crypto_intraday(coins=("BTC-USD", "ETH-USD"), granularity=3600,
                    start="2024-01-01", out=None, sleep=0.25):
    """
    Coinbase Exchange candles. granularity: 900 = 15m, 3600 = 1h, 86400 = 1d.
    1h over two years is about 59 calls per coin; 15m is about 235.
    """
    import datetime as dt
    import pandas as pd

    out = out or f"{DRIVE}/crypto/intraday_{granularity}.parquet"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    all_rows = []
    for coin in coins:
        print(f"\n{coin}:")
        start_ts = pd.Timestamp(start, tz="UTC")
        cur_end = pd.Timestamp.now(tz="UTC").floor("min")
        step = granularity * 295
        gaps = []
        calls = 0

        while cur_end > start_ts and calls < 400:
            cur_start = max(start_ts, cur_end - pd.Timedelta(seconds=step))
            url = (f"https://api.exchange.coinbase.com/products/{coin}/candles"
                   f"?granularity={granularity}"
                   f"&start={cur_start.isoformat()}&end={cur_end.isoformat()}")
            got = False
            for attempt in range(3):
                try:
                    data = _get(url, timeout=30)
                except Exception:
                    time.sleep(1 + attempt)
                    continue
                if isinstance(data, list) and data:
                    for r in data:
                        all_rows.append({"coin": coin, "epoch": r[0], "low": r[1], "high": r[2],
                                         "open": r[3], "close": r[4], "volume": r[5]})
                    got = True
                    break
                if isinstance(data, list) and not data:
                    gaps.append(cur_start.strftime("%Y-%m-%d"))
                    got = True
                    break
                time.sleep(1 + attempt)
            if not got:
                gaps.append(f"MISSED {cur_start.date()}")
            cur_end = cur_start - pd.Timedelta(seconds=granularity)
            calls += 1
            if calls % 10 == 0:
                print(f"  {calls} calls | {len(all_rows):,} bars", end="\r")
            time.sleep(sleep)

        print(f"  {calls} calls | {len(gaps)} empty windows")

    if not all_rows:
        print("\nkoi bar nahi mila")
        return None

    df = pd.DataFrame(all_rows)
    df["datetime"] = pd.to_datetime(df["epoch"], unit="s", utc=True).dt.tz_localize(None)
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.drop_duplicates(["coin", "datetime"]).sort_values(["coin", "datetime"])
    df = df[["coin", "datetime", "open", "high", "low", "close", "volume"]]

    df.to_parquet(out, index=False)
    print(f"\n{len(df):,} bars -> {out} ({os.path.getsize(out)/1024/1024:.1f} MB)")
    for c, g in df.groupby("coin"):
        print(f"  {c}: {len(g):,} bars, {g['datetime'].min()} to {g['datetime'].max()}")
    return df


if __name__ == "__main__":
    print(__doc__)
    print("\nRun mf_nav() or crypto_intraday() in Colab.")
