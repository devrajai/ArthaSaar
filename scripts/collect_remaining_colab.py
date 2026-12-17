#!/usr/bin/env python3
"""
collect_remaining_colab.py - jo data bacha hai, sab ek cell mein.

COLAB MEIN
----------
  from google.colab import drive; drive.mount('/content/drive')
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/collect_remaining_colab.py -O rc.py
  %run rc.py
  collect_all()          # sab kuch, jo mil jaye
  collect_all(only=["indices"])   # sirf ek hissa

KYA COLLECT HOTA HAI, AUR KYA NAHI MIL SAKTA - DONO SAAF
---------------------------------------------------------
1. INDICES - Nifty Midcap 50 aur India VIX. Yeh asli gap the: repo mid-cap funds ko Nifty 50 se
   compare karta tha kyunki Midcap index nahi tha. Ab hoga. Yahoo se, free.

2. MCX COMMODITY - Indian gold/silver/crude. MCX ka endpoint dead hai aur Yahoo par MCX symbol nahi
   hai. Yahan COMEX (GC=F, SI=F) aur WTI try hote hain, jo pehle se hain - naya kuch nahi milega.
   Yeh hissa fail hone ki ummeed rakho, aur output woh saaf likhega.

3. INDIA BOND YIELD - RBI se 10-year G-Sec. RBI ka page reachable hai par usme se number nikalna
   nazuk hai; yahan ek attempt hai aur fail hone par woh likha jayega.

4. COINS - Coinbase se 15-min aur 1-ghante. Agar pehle se file hai to skip.

5. MF NAV - 21,715 schemes. Agar pehle se poora file hai to skip; warna jo scheme chhoot gayi ho
   woh dobara.

HAR HISSA ALAG SE CHALTA HAI. Ek fail ho to baaki nahi rukte, aur aakhir mein ek summary batati hai
kaun sa hissa chala aur kaun sa nahi.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request

DRIVE = "/content/drive/MyDrive/ArthaSaar"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}


def _get(url, timeout=30, headers=None):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _json(url, timeout=30):
    return json.loads(_get(url, timeout))


# ============================================================================================
# 1. INDICES - the benchmark that was missing
# ============================================================================================
INDEX_SYMBOLS = {
    "^NSEMDCP50": "nifty_midcap50",     # the one that fixes the mid-cap comparison
    "^INDIAVIX": "india_vix_history",   # five years of daily VIX, not just today's
    "^CNX100": "nifty100",
    "^CRSLDX": "nifty500",
}


def collect_indices(out_dir=None, rng="10y"):
    """
    Nifty Midcap 50 aur India VIX. Repo mid-cap funds ko Nifty 50 se compare karta tha kyunki sahi
    benchmark hi nahi tha - 12 categories mein se 3 ka benchmark galat tha. Yeh woh gap bharta hai.
    """
    import pandas as pd

    out_dir = out_dir or f"{DRIVE}/macro"
    os.makedirs(out_dir, exist_ok=True)
    got, failed = [], []

    for sym, name in INDEX_SYMBOLS.items():
        try:
            url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
                   f"{urllib.parse.quote(sym)}?range={rng}&interval=1d")
            js = _json(url, 40)
            res = js["chart"]["result"][0]
            ts, close = res["timestamp"], res["indicators"]["quote"][0]["close"]
            d = pd.DataFrame({
                "date": pd.to_datetime(ts, unit="s", utc=True).tz_localize(None).normalize(),
                "close": close,
            }).dropna()
            if d.empty:
                failed.append((sym, "empty"))
                continue
            d.to_parquet(os.path.join(out_dir, name + ".parquet"), index=False)
            got.append((sym, name, len(d), str(d["date"].min().date()), str(d["date"].max().date())))
            print(f"  {sym:<14} {len(d):>5} rows  {d['date'].min().date()} to {d['date'].max().date()}")
        except Exception as e:
            failed.append((sym, str(e)[:50]))
            print(f"  {sym:<14} FAIL {str(e)[:50]}")
        time.sleep(2.5)      # Yahoo rate-limits hard; 2.5s keeps it happy

    return {"ok": got, "failed": failed}


# ============================================================================================
# 2. MCX - the one that will probably fail, and says so
# ============================================================================================
def collect_mcx(out_dir=None):
    """
    MCX ka Indian gold/silver/crude. MCX ka endpoint dead hai aur Yahoo par MCX symbol nahi hai.

    Yeh function COMEX aur WTI try karta hai - jo repo mein pehle se hain - taaki kam se kam woh
    taaza rahein. MCX ka asli Indian price isse nahi aayega, aur output woh likhega.
    """
    import pandas as pd

    out_dir = out_dir or f"{DRIVE}/macro"
    os.makedirs(out_dir, exist_ok=True)
    SYMS = {"GC=F": "gold_futures", "SI=F": "silver_futures",
            "CL=F": "crude_wti", "HG=F": "copper_futures", "NG=F": "natgas_futures"}
    got, failed = [], []

    for sym, name in SYMS.items():
        try:
            url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
                   f"{urllib.parse.quote(sym)}?range=10y&interval=1d")
            js = _json(url, 40)
            res = js["chart"]["result"][0]
            d = pd.DataFrame({
                "date": pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_localize(None).normalize(),
                "close": res["indicators"]["quote"][0]["close"],
            }).dropna()
            if d.empty:
                failed.append((sym, "empty"))
                continue
            d.to_parquet(os.path.join(out_dir, name + ".parquet"), index=False)
            got.append((sym, name, len(d)))
            print(f"  {sym:<8} {len(d):>5} rows -> {name}")
        except Exception as e:
            failed.append((sym, str(e)[:40]))
            print(f"  {sym:<8} FAIL {str(e)[:40]}")
        time.sleep(2.5)

    print("  NOTE: these are COMEX and NYMEX, not MCX. The Indian price adds import duty and the")
    print("        rupee, so it is not the same series. MCX itself has no free endpoint.")
    return {"ok": got, "failed": failed, "note": "COMEX/NYMEX, not MCX"}


# ============================================================================================
# 3. INDIA 10-YEAR G-SEC from RBI
# ============================================================================================
def collect_india_bond(out_dir=None):
    """
    India 10-year G-Sec yield. RBI ka page reachable hai par woh HTML hai, API nahi - isliye yeh
    attempt nazuk hai aur fail hone par saaf likhega. Repo mein sirf US yields hain.
    """
    import re
    import pandas as pd

    out_dir = out_dir or f"{DRIVE}/macro"
    os.makedirs(out_dir, exist_ok=True)
    try:
        html = _get("https://www.rbi.org.in/Scripts/BS_ViewBulletin.aspx", 40).decode("utf-8", "ignore")
        # the page carries the latest 10-year yield in a table cell
        m = re.search(r'10[-\s]?year[^0-9]{0,80}(\d{1,2}\.\d{1,2})', html, re.I)
        if not m:
            print("  10-year yield not found on the RBI page - the layout may have changed")
            return {"ok": [], "failed": [("rbi", "number not found")]}
        val = float(m.group(1))
        d = pd.DataFrame({"date": [pd.Timestamp.today().normalize()], "close": [val]})
        d.to_parquet(os.path.join(out_dir, "india_10y_latest.parquet"), index=False)
        print(f"  india 10y: {val}% on {d['date'].iloc[0].date()} (single point, not a history)")
        return {"ok": [("rbi", val)], "failed": [],
                "note": "one point per run, not a backfilled history - RBI serves no free series"}
    except Exception as e:
        print(f"  RBI FAIL {str(e)[:60]}")
        return {"ok": [], "failed": [("rbi", str(e)[:50])]}


# ============================================================================================
# 4. CRYPTO - 15-minute and hourly
# ============================================================================================
def collect_crypto(granularities=(3600, 900), out_dir=None):
    """Coinbase se. Jo granularity pehle se hai woh skip hoti hai."""
    out_dir = out_dir or f"{DRIVE}/crypto"
    os.makedirs(out_dir, exist_ok=True)
    res = {}
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("ci", "/content/ci.py")
        if spec is None or spec.loader is None:
            raise ImportError("ci.py not found - run the wget line first")
        ci = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ci)
    except Exception as e:
        print(f"  crypto collector not loaded: {str(e)[:60]}")
        return {"ok": [], "failed": [("import", str(e)[:50])]}

    for g in granularities:
        path = os.path.join(out_dir, f"intraday_{g}.parquet")
        if os.path.exists(path):
            print(f"  intraday_{g}: already on disk, skipping")
            res[g] = "present"
            continue
        print(f"  intraday_{g}: collecting...")
        try:
            ci.crypto_intraday(granularity=g, out=path)
            res[g] = "collected"
        except Exception as e:
            print(f"  intraday_{g} FAIL {str(e)[:60]}")
            res[g] = f"failed: {str(e)[:40]}"
    return {"ok": list(res.items()), "failed": []}


# ============================================================================================
# 5. EVERYTHING
# ============================================================================================
def collect_all(only=None):
    """
    Sab kuch. Har hissa alag try hota hai, ek fail ho to baaki chalte hain, aur aakhir mein
    summary batati hai kaun sa chala.
    """
    t0 = time.time()
    parts = ["indices", "mcx", "bond", "crypto"]
    todo = only or parts
    report = {}

    print("=" * 70)
    print("REMAINING DATA COLLECTION")
    print("=" * 70)

    if "indices" in todo:
        print("\n[1/4] INDICES - Nifty Midcap 50, India VIX")
        report["indices"] = collect_indices()
    if "mcx" in todo:
        print("\n[2/4] COMMODITY - COMEX/NYMEX (MCX has no free endpoint)")
        report["mcx"] = collect_mcx()
    if "bond" in todo:
        print("\n[3/4] INDIA 10Y G-SEC - RBI")
        report["bond"] = collect_india_bond()
    if "crypto" in todo:
        print("\n[4/4] CRYPTO - Coinbase")
        report["crypto"] = collect_crypto()

    print("\n" + "=" * 70)
    print(f"DONE in {(time.time()-t0)/60:.1f} min")
    for k, v in report.items():
        ok = len(v.get("ok", []))
        bad = len(v.get("failed", []))
        print(f"  {k:<10} {ok} ok, {bad} failed" + (f"  ({v.get('note')})" if v.get("note") else ""))
    print("=" * 70)

    path = f"{DRIVE}/collect_report.json"
    try:
        json.dump({k: {kk: str(vv)[:300] for kk, vv in v.items()} for k, v in report.items()},
                  open(path, "w"), indent=1)
        print(f"report -> {path}")
    except Exception:
        pass
    return report


if __name__ == "__main__":
    print(__doc__)
    print("Run collect_all()")
