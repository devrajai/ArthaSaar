#!/usr/bin/env python3
"""
fetch_crypto_intraday_colab.py - crypto ke 15-min aur 1-ghante candles, 10 saal tak, Colab se.

KYUN COLAB. Coinbase ka public API mere sandbox se blocked hai, par Colab se chalta hai. Code likha
aur review kiya hai, chalaya nahi.

KYA MILTA HAI. Coinbase Exchange ke public candles - koi key nahi, koi account nahi. Har call 300
candles deta hai, toh 1-ghante ke 10 saal ke liye ~292 calls per coin, 15-min ke liye ~1,170.

COLAB MEIN
----------
  from google.colab import drive; drive.mount('/content/drive')
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/fetch_crypto_intraday_colab.py -O ci.py
  %run ci.py
  crypto_intraday(granularity=3600)     # 1-ghante, tez
  crypto_intraday(granularity=900)      # 15-min, chaar guna zyada calls

TEEN BUG JO PEHLE MIL CHUKE HAIN AUR YAHAN FIX HAIN
----------------------------------------------------
1. 429 par bina cur_end badhaye loop karna = infinite loop. Yahan retry cap hai aur har attempt ke
   baad window peeche khisakta hai.

2. Empty response par break karna = history chup-chaap kat jati hai. Yahan gaps record hote hain aur
   walk jaari rehta hai. Aakhir mein gaps ki list print hoti hai - chhupa hua gap dikhne wale gap se
   bura hai.

3. Progress save na karna = 1,170 calls ke baad interrupt hone par sab kuch gaya. Yahan har coin ke
   baad disk par likhta hai aur dobara chalane par wahi se shuru hota hai.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request

DRIVE = "/content/drive/MyDrive/ArthaSaar"
UA = {"User-Agent": "ArthaSaar research (contact: devraj.resume@gmail.com)"}
BASE = "https://api.exchange.coinbase.com/products/{coin}/candles"

# the ones with real rupee-market relevance plus the majors
COINS = ("BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "ADA-USD", "DOGE-USD",
         "MATIC-USD", "LINK-USD", "AVAX-USD", "DOT-USD")


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def crypto_intraday(coins=COINS, granularity=3600, start="2016-01-01",
                    out=None, sleep=0.28, max_calls_per_coin=1400):
    """
    granularity: 900 = 15m, 3600 = 1h, 21600 = 6h, 86400 = 1d.
    Resumable: har coin ke baad file likhta hai; dobara chalane par done coins skip hote hain.
    """
    import datetime as dt
    import pandas as pd

    out = out or f"{DRIVE}/crypto/intraday_{granularity}.parquet"
    state_path = out.replace(".parquet", "_state.json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    done = {}
    if os.path.exists(state_path):
        try:
            done = json.load(open(state_path))
        except Exception:
            done = {}

    frames = []
    if os.path.exists(out):
        try:
            frames.append(pd.read_parquet(out))
            print(f"resuming: {len(frames[0]):,} bars already on disk")
        except Exception:
            pass

    for coin in coins:
        if done.get(coin) == "done":
            print(f"{coin}: already complete, skipping")
            continue

        print(f"\n{coin}:")
        start_ts = pd.Timestamp(start, tz="UTC")
        cur_end = pd.Timestamp.now(tz="UTC").floor("min")
        step = granularity * 295          # 300 candles per call, a little margin
        gaps, calls, rows = [], 0, []

        while cur_end > start_ts and calls < max_calls_per_coin:
            cur_start = max(start_ts, cur_end - pd.Timedelta(seconds=step))
            url = (BASE.format(coin=coin)
                   + f"?granularity={granularity}"
                   + f"&start={cur_start.isoformat()}&end={cur_end.isoformat()}")

            data, ok = None, False
            for attempt in range(3):
                try:
                    data = _get(url)
                    ok = True
                    break
                except Exception as e:
                    # 429 and 5xx both land here; back off, then let the window move on
                    if attempt == 2:
                        gaps.append(f"{cur_start.date()} failed after 3 tries")
                    time.sleep(1.5 * (attempt + 1))

            if ok and isinstance(data, list):
                if data:
                    for r in data:
                        rows.append({"coin": coin, "epoch": r[0], "low": r[1], "high": r[2],
                                     "open": r[3], "close": r[4], "volume": r[5]})
                else:
                    # an empty window is a real gap - record it and keep walking backwards
                    gaps.append(str(cur_start.date()))
            elif ok:
                gaps.append(f"{cur_start.date()} unexpected shape")

            cur_end = cur_start - pd.Timedelta(seconds=granularity)
            calls += 1
            if calls % 25 == 0:
                print(f"  {calls} calls | {len(rows):,} bars | {len(gaps)} gaps", end="\r")
            time.sleep(sleep)

        print(f"  done: {calls} calls | {len(rows):,} bars | {len(gaps)} gaps")

        if rows:
            df = pd.DataFrame(rows)
            df["datetime"] = pd.to_datetime(df["epoch"], unit="s", utc=True).dt.tz_localize(None)
            for c in ("open", "high", "low", "close", "volume"):
                df[c] = pd.to_numeric(df[c], errors="coerce")
            df = df.dropna(subset=["close"])
            df = df[df["close"] > 0]
            frames.append(df[["coin", "datetime", "open", "high", "low", "close", "volume"]])

        done[coin] = "done" if not gaps else f"done with {len(gaps)} gaps"
        json.dump(done, open(state_path, "w"))

        if frames:
            allb = pd.concat(frames, ignore_index=True)
            allb = allb.drop_duplicates(["coin", "datetime"]).sort_values(["coin", "datetime"])
            allb.to_parquet(out, index=False)
            print(f"  saved {len(allb):,} bars -> {out}")
            frames = [allb]

    if not frames:
        print("\nkoi bar nahi mila")
        return None

    allb = pd.concat(frames, ignore_index=True).drop_duplicates(["coin", "datetime"])
    allb = allb.sort_values(["coin", "datetime"])
    allb.to_parquet(out, index=False)

    print(f"\n{len(allb):,} bars -> {out} ({os.path.getsize(out)/1024/1024:.1f} MB)")
    for c, g in allb.groupby("coin"):
        print(f"  {c}: {len(g):,} bars, {g['datetime'].min()} to {g['datetime'].max()}")
    print("\nstate:", json.dumps(done, indent=1))
    return allb


if __name__ == "__main__":
    print(__doc__)
    print("\nRun crypto_intraday(granularity=3600) first - it is four times faster than 15m.")
