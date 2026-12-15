#!/usr/bin/env python3
"""
arthasaar_macro_colab.py - 10+ saal ka commodity, forex aur crypto price history, Google Colab ke liye.

SACH PEHLE
----------
Repo mein commodity/forex ka price history NAHI hai. maine ek session mein collect kiya tha
(data/macro/ mein 9 series, ~2,500 bars each) par woh sandbox reset hone par chala gaya aur repo
mein kabhi push nahi hua. docs/macro.json mein count 0 hai, docs/commodities.json mein rows 0 hai,
aur data/mcx mein sirf ek _status.json hai.

Yeh script woh gap bhrti hai. Yahoo Finance se 10+ saal ka daily history, free, bina kisi key ke.

COLAB MEIN KAISE CHALAYEIN
--------------------------
  1. https://colab.research.google.com kholo, naya notebook
  2. yeh poori file ek cell mein paste karo
  3. `run_all()` chalao
  4. output Drive mein `MyDrive/ArthaSaar/macro/` mein jayegi - parquet files
  5. wahan se repo ke `data/macro/` mein copy karo

KAUNSE SERIES
-------------
  Commodity  GC=F (gold), SI=F (silver), CL=F (crude WTI), BZ=F (Brent), HG=F (copper),
             NG=F (natural gas), ZC=F (corn), ZW=F (wheat)
  Forex      INR=X (USD/INR), EURUSD=X, GBPUSD=X, JPY=X (USD/JPY), CNY=X (USD/CNY)
  Crypto     BTC-USD, ETH-USD, SOL-USD, XRP-USD, ADA-USD
  Index      ^GSPC (S&P 500), ^IXIC (Nasdaq), ^DJI (Dow), ^N225 (Nikkei), ^HSI (Hang Seng)
  Rates      ^TNX (US 10Y yield)

KYA NAHI MILTA
--------------
MCX ka OI - kyunki MCX ka public bhavcopy endpoint band hai (Colab mein test kiya, 22 mein se 0 din
mila). Yahoo se price milti hai, OI nahi. OI ke liye NSE ka F&O bhavcopy dekhna padega.

Usage
-----
  run_all()                  # sab series, poora history
  run_all(period="10y")      # sirf 10 saal
  run_all(symbols=["GC=F","SI=F","CL=F"])
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

# ---------------------------------------------------------------------------------------------
# DRIVE SETUP
# ---------------------------------------------------------------------------------------------
DRIVE_ROOT = "/content/drive/MyDrive/ArthaSaar/macro"
_LOCAL_ROOT = "./arthasaar_macro_data"


def drive_ready(mount=True):
    """
    Drive mount karo. Colab mein agar mount fail ho to RUKO - chup-chaap temp folder mein mat likho.

    YEH FUNCTION PEHLE GALAT THA. Agar Drive mount fail hoti, woh chup-chaap ./folder mein likh deta
    tha aur sirf ek line print karta tha. Colab band hone par woh folder gayab ho jata hai - matlab
    tumhara saara download kaam khaak. Screenshot mein files /tmp/ipykernel_4437/ mein gayi thi, jo
    exactly yahi hai.

    Ab Colab mein Drive ke bina script rukti hai, saaf message ke saath. Local python mein (jahan
    Drive hoti hi nahi) fallback theek hai.
    """
    in_colab = "google.colab" in sys.modules
    try:
        from google.colab import drive as _gd
        in_colab = True
    except ImportError:
        _gd = None

    if not in_colab or _gd is None:
        os.makedirs(_LOCAL_ROOT, exist_ok=True)
        print(f"  Colab nahi hai - local folder use ho raha hai: {_LOCAL_ROOT}")
        print(f"  (yeh sirf local python ke liye theek hai - Colab mein Drive mount karo)")
        return _LOCAL_ROOT

    if mount:
        try:
            _gd.mount("/content/drive", force_remount=False)
        except Exception as e:
            raise RuntimeError(
                f"DRIVE MOUNT FAIL: {e}\n\n"
                "Colab mein Drive mount karna zaroori hai, warna files /tmp mein jayengi aur\n"
                "Colab band hone par gayab ho jayengi.\n\n"
                "Kya karo:\n"
                "  1. Dobara chalao aur permission popup mein ALLOW dabao\n"
                "  2. Agar popup na aaye: Runtime -> Restart, phir dobara chalao\n"
                "  3. Ya manually: from google.colab import drive; drive.mount('/content/drive')\n\n"
                "Script yahan ruk rahi hai jaan-boojh kar - khaali temp folder mein likhne se behtar hai."
            )

    if not os.path.exists("/content/drive/MyDrive"):
        raise RuntimeError(
            "Drive mount hui par MyDrive nahi mila. Permission dobara do:\n"
            "  from google.colab import drive; drive.mount('/content/drive', force_remount=True)"
        )

    os.makedirs(DRIVE_ROOT, exist_ok=True)
    print(f"  ✓ Drive ready: {DRIVE_ROOT}")
    return DRIVE_ROOT



def fetch_one(name, ticker, period="max", interval="1d"):
    """
    Ek series Yahoo se utaaro. Returns (name, DataFrame) ya (name, None).

    yfinance free hai aur koi key nahi maangta. Agar Colab mein nahi hai toh install ho jata hai.
    """
    try:
        import yfinance as yf
    except ImportError:
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "yfinance"], check=False)
        import yfinance as yf

    try:
        t = yf.Ticker(ticker)
        d = t.history(period=period, interval=interval, auto_adjust=True)
        if d is None or d.empty:
            return name, None
        d = d.reset_index()
        # columns ko lowercase kar do, taaki repo ke baaki code se match kare
        d.columns = [str(c).lower().replace(" ", "_") for c in d.columns]
        # sirf zaroori columns
        keep = [c for c in ("date", "open", "high", "low", "close", "volume") if c in d.columns]
        d = d[keep]
        d["date"] = d["date"].astype(str).str[:10]
        return name, d
    except Exception as e:
        print(f"    {name} ({ticker}) fail: {str(e)[:60]}")
        return name, None


def run_all(period="max", symbols=None, use_drive=True, interval="1d"):
    """
    Sab series utaaro aur Drive mein parquet ke roop mein save karo.

    period="max" poora history deta hai - gold ke liye 2000 se, crypto ke liye 2014 se.
    """
    root = drive_ready() if use_drive else _LOCAL_ROOT
    os.makedirs(root, exist_ok=True)

    todo = {k: v for k, v in SERIES.items() if symbols is None or k in symbols}
    print(f"\n{len(todo)} series, period={period}, interval={interval}\n")

    ok, fail = [], []
    summary = []
    for name, ticker in todo.items():
        print(f"  {name} ({ticker})...", end=" ")
        nm, d = fetch_one(name, ticker, period=period, interval=interval)
        if d is None or d.empty:
            print("kuch nahi mila")
            fail.append(name)
            continue

        # parquet
        out = os.path.join(root, f"{name}.parquet")
        try:
            d.to_parquet(out, index=False)
        except Exception as e:
            print(f"parquet fail: {str(e)[:40]}")
            fail.append(name)
            continue

        years = 0.0
        try:
            import pandas as pd
            dd = pd.to_datetime(d["date"])
            years = (dd.iloc[-1] - dd.iloc[0]).days / 365.25
        except Exception:
            pass

        ok.append(name)
        summary.append({
            "name": name, "ticker": ticker, "bars": len(d),
            "from": d["date"].iloc[0], "to": d["date"].iloc[-1],
            "years": round(years, 1),
        })
        print(f"{len(d)} bars, {years:.1f} saal")

    print(f"\n{len(ok)} of {len(todo)} series mili")

    if summary:
        # ek summary JSON bhi, taaki repo ko pata rahe kya hai
        import json as _json
        with open(os.path.join(root, "_manifest.json"), "w", encoding="utf-8") as f:
            _json.dump({
                "created": datetime.utcnow().isoformat() + "Z",
                "source": "Yahoo Finance via yfinance, free, no key",
                "period": period, "interval": interval,
                "series": summary,
                "failed": fail,
                "caveats": [
                    "Yahoo ka futures data continuous contract hai - rollover ke din price jump "
                    "dikhta hai, jo asli move nahi hai.",
                    "Yahoo ka forex data indicative hai, exchange-grade nahi.",
                    "Crypto 24/7 chalta hai, toh 'daily' bar UTC midnight par band hota hai, "
                    "Indian market ke session se aligned nahi.",
                ],
            }, f, indent=1, ensure_ascii=False)
        print(f"\nmanifest: {os.path.join(root, '_manifest.json')}")

        print(f"\n{'series':<18}{'bars':>7}{'from':>13}{'to':>13}{'years':>7}")
        print("-" * 58)
        for s in summary:
            print(f"{s['name']:<18}{s['bars']:>7}{s['from']:>13}{s['to']:>13}{s['years']:>6.1f}")

    if fail:
        print(f"\nkuch nahi mila: {', '.join(fail)}")
        print("Yahoo kabhi kabhi rate-limit karta hai. 30 second ruk kar dobara chalao,")
        print("ya `run_all(symbols=['gold_futures'])` se ek-ek karke utaaro.")

    print(f"\nAb yeh files repo ke data/macro/ mein daalo.")
    return summary


def make_manifest_only(root=None):
    """Sirf yeh batao ki kya hai, bina download ke."""
    root = root or (DRIVE_ROOT if os.path.exists("/content/drive") else _LOCAL_ROOT)
    print(f"Expected output folder: {root}")
    print(f"\n{len(SERIES)} series:")
    for name, ticker in SERIES.items():
        print(f"  {name:<18} {ticker}")


if __name__ == "__main__":
    run_all()
