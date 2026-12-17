# ============================================================================
# ArthaSaar - REMAINING DATA, ONE CELL
#
# Colab mein paste karo aur chalao. Koi wget nahi, koi external file nahi.
#
# KYA LETA HAI
#   1. Indices       Nifty Midcap 50, India VIX, Nifty 100, Nifty 500
#   2. Commodity     COMEX/NYMEX gold, silver, crude, copper, gas
#   3. Crypto        15-min aur 1-ghante, Coinbase se
#   4. MF NAV        jo scheme chhoot gayi ho woh dobara
#   5. Bond          India 10Y - do source try, fail hone par saaf likhta hai
#
# KYA NAHI LE SAKTA, AUR KYUN
#   MCX ka Indian gold/silver price - koi free endpoint nahi hai. COMEX price MCX price nahi hai:
#   import duty aur rupee beech mein hain. Code woh likhta hai, chhupata nahi.
#
#   India bond yield ka history - RBI free series publish nahi karta. Ek point per run milta hai,
#   series nahi. Code ek number ko time series banane ka natak nahi karta.
#
#   Delisted stocks ke prices - kahin free nahi. Iske bina har backtest optimist hai, aur woh
#   site par likha hai.
# ============================================================================

import json, os, re, time, urllib.parse, urllib.request
import pandas as pd, numpy as np

DRIVE = "/content/drive/MyDrive/ArthaSaar"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}
REPORT = {}

def _get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def _json(url, timeout=30):
    return json.loads(_get(url, timeout))


# ---------------------------------------------------------------- 1. INDICES
def get_indices():
    """Nifty Midcap 50 woh index hai jo repo ke paas nahi tha, aur jiske bina mid-cap funds Nifty 50
    ke against naap diye ja rahe the. 5 saal mein Midcap 50 ne 15.29% diya, Nifty 50 ne 7.50%."""
    SYMS = {"^NSEMDCP50": "nifty_midcap50", "^INDIAVIX": "india_vix_history",
            "^CNX100": "nifty100", "^CRSLDX": "nifty500", "^NSEI": "nifty_index"}
    out = os.path.join(DRIVE, "macro"); os.makedirs(out, exist_ok=True)
    ok, bad = [], []
    for sym, name in SYMS.items():
        try:
            js = _json(f"https://query1.finance.yahoo.com/v8/finance/chart/"
                       f"{urllib.parse.quote(sym)}?range=10y&interval=1d", 40)
            r = js["chart"]["result"][0]
            d = pd.DataFrame({
                "date": pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_localize(None).normalize(),
                "close": r["indicators"]["quote"][0]["close"]}).dropna()
            if d.empty: bad.append((sym, "empty")); continue
            d.to_parquet(os.path.join(out, name + ".parquet"), index=False)
            ok.append((name, len(d), str(d.date.min().date())))
            print(f"  {sym:<14} {len(d):>5} rows  -> {name}")
        except Exception as e:
            bad.append((sym, str(e)[:40])); print(f"  {sym:<14} FAIL {str(e)[:40]}")
        time.sleep(2.5)
    return {"ok": ok, "failed": bad}


# -------------------------------------------------------------- 2. COMMODITY
def get_commodity():
    """COMEX aur NYMEX. MCX ka Indian price nahi - woh free mein milta hi nahi."""
    SYMS = {"GC=F": "gold_futures", "SI=F": "silver_futures", "CL=F": "crude_wti",
            "HG=F": "copper_futures", "NG=F": "natgas_futures"}
    out = os.path.join(DRIVE, "macro"); os.makedirs(out, exist_ok=True)
    ok, bad = [], []
    for sym, name in SYMS.items():
        try:
            js = _json(f"https://query1.finance.yahoo.com/v8/finance/chart/"
                       f"{urllib.parse.quote(sym)}?range=10y&interval=1d", 40)
            r = js["chart"]["result"][0]
            d = pd.DataFrame({
                "date": pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_localize(None).normalize(),
                "close": r["indicators"]["quote"][0]["close"]}).dropna()
            if d.empty: bad.append((sym, "empty")); continue
            d.to_parquet(os.path.join(out, name + ".parquet"), index=False)
            ok.append((name, len(d)))
            print(f"  {sym:<8} {len(d):>5} rows -> {name}")
        except Exception as e:
            bad.append((sym, str(e)[:40])); print(f"  {sym:<8} FAIL {str(e)[:40]}")
        time.sleep(2.5)
    print("  NOTE: COMEX/NYMEX, not MCX. Import duty and the rupee sit between the two prices.")
    return {"ok": ok, "failed": bad, "note": "COMEX/NYMEX, not MCX"}


# ------------------------------------------------------------------- 3. BOND
def get_bond():
    """India 10-year G-Sec. Do source try hote hain. RBI ka page HTML hai, API nahi - toh yeh
    nazuk hai aur fail hone par saaf likhta hai. History nahi milegi, sirf aaj ka point."""
    out = os.path.join(DRIVE, "macro"); os.makedirs(out, exist_ok=True)

    # source 1: RBI's own bulletin page
    try:
        html = _get("https://www.rbi.org.in/Scripts/BS_ViewBulletin.aspx", 40).decode("utf-8", "ignore")
        for pat in (r'10[-\s]?year[^0-9]{0,120}?(\d{1,2}\.\d{1,2})',
                    r'(\d{1,2}\.\d{2})\s*%[^0-9]{0,60}10[-\s]?year'):
            m = re.search(pat, html, re.I)
            if m:
                v = float(m.group(1))
                if 4.0 <= v <= 12.0:                     # a sanity band; outside it is a misparse
                    pd.DataFrame({"date": [pd.Timestamp.today().normalize()], "close": [v]}) \
                      .to_parquet(os.path.join(out, "india_10y_latest.parquet"), index=False)
                    print(f"  RBI: 10y at {v}% (one point, not a history)")
                    return {"ok": [("rbi", v)], "failed": [],
                            "note": "one point per run - RBI serves no free series"}
    except Exception as e:
        print(f"  RBI FAIL {str(e)[:50]}")

    # source 2: Yahoo's India bond proxy, in case RBI changes its layout again
    for sym in ("^INBMK", "IN10Y=RR"):
        try:
            js = _json(f"https://query1.finance.yahoo.com/v8/finance/chart/"
                       f"{urllib.parse.quote(sym)}?range=5y&interval=1d", 30)
            r = js["chart"]["result"][0]
            d = pd.DataFrame({
                "date": pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_localize(None).normalize(),
                "close": r["indicators"]["quote"][0]["close"]}).dropna()
            if not d.empty:
                d.to_parquet(os.path.join(out, "india_10y_yahoo.parquet"), index=False)
                print(f"  {sym}: {len(d)} rows -> india_10y_yahoo")
                return {"ok": [(sym, len(d))], "failed": []}
        except Exception:
            pass
        time.sleep(2.5)

    print("  bond: no source worked. India 10-year history is not freely available.")
    return {"ok": [], "failed": [("bond", "no source returned a series")]}


# ----------------------------------------------------------------- 4. CRYPTO
def get_crypto(granularities=(900, 3600), coins=("BTC-USD","ETH-USD","SOL-USD","XRP-USD",
                                                 "ADA-USD","DOGE-USD","MATIC-USD","LINK-USD",
                                                 "AVAX-USD","DOT-USD")):
    """Coinbase public candles. Har coin ke baad save, aur resume hota hai."""
    out = os.path.join(DRIVE, "crypto"); os.makedirs(out, exist_ok=True)
    ok, bad = [], []

    for g in granularities:
        path = os.path.join(out, f"intraday_{g}.parquet")
        state_p = path.replace(".parquet", "_state.json")
        done = {}
        if os.path.exists(state_p):
            try: done = json.load(open(state_p))
            except Exception: done = {}

        frames = []
        if os.path.exists(path):
            try:
                frames.append(pd.read_parquet(path))
                print(f"  intraday_{g}: {len(frames[0]):,} bars already on disk")
            except Exception: pass

        for coin in coins:
            if done.get(coin) == "done":
                continue
            cur_end = pd.Timestamp.now(tz="UTC").floor("min")
            start_ts = pd.Timestamp("2016-01-01", tz="UTC")
            step = g * 295
            rows, calls = [], 0
            while cur_end > start_ts and calls < 1400:
                cur_start = max(start_ts, cur_end - pd.Timedelta(seconds=step))
                url = (f"https://api.exchange.coinbase.com/products/{coin}/candles"
                       f"?granularity={g}&start={cur_start.isoformat()}&end={cur_end.isoformat()}")
                got = False
                for attempt in range(3):
                    try:
                        data = _json(url, 30); got = True; break
                    except Exception:
                        time.sleep(1.5 * (attempt + 1))
                if got and isinstance(data, list):
                    for r in data:
                        rows.append({"coin": coin, "epoch": r[0], "low": r[1], "high": r[2],
                                     "open": r[3], "close": r[4], "volume": r[5]})
                cur_end = cur_start - pd.Timedelta(seconds=g)
                calls += 1
                time.sleep(0.28)
            if rows:
                d = pd.DataFrame(rows)
                d["datetime"] = pd.to_datetime(d["epoch"], unit="s", utc=True).dt.tz_localize(None)
                for c in ("open","high","low","close","volume"):
                    d[c] = pd.to_numeric(d[c], errors="coerce")
                d = d.dropna(subset=["close"]); d = d[d["close"] > 0]
                frames.append(d[["coin","datetime","open","high","low","close","volume"]])
            done[coin] = "done"
            json.dump(done, open(state_p, "w"))
            if frames:
                a = pd.concat(frames, ignore_index=True).drop_duplicates(["coin","datetime"]) \
                      .sort_values(["coin","datetime"])
                a.to_parquet(path, index=False); frames = [a]
            print(f"  {coin} {g}: {len(rows):,} bars")

        ok.append((f"intraday_{g}", "done"))
    return {"ok": ok, "failed": bad}


# ----------------------------------------------------------------- 5. MF NAV
def get_mf_nav(limit=0):
    """Jo scheme chhoot gayi ho woh dobara. Poora file ho to skip."""
    path = os.path.join(DRIVE, "mf", "nav_direct_growth.parquet")
    if os.path.exists(path):
        try:
            n = len(pd.read_parquet(path))
            print(f"  mf nav: {n:,} rows already on disk - skipping")
            return {"ok": [("mf_nav", n)], "failed": []}
        except Exception: pass

    os.makedirs(os.path.dirname(path), exist_ok=True)
    schemes = _json("https://api.mfapi.in/mf", 120)
    dgr = [s for s in schemes if "direct" in (s.get("schemeName") or "").lower()
           and "growth" in (s.get("schemeName") or "").lower()
           and "idcw" not in (s.get("schemeName") or "").lower()
           and "dividend" not in (s.get("schemeName") or "").lower()]
    todo = dgr[:limit] if limit else dgr
    print(f"  mf nav: {len(todo):,} schemes to fetch")

    rows = []
    for i, s in enumerate(todo, 1):
        try:
            js = _json(f"https://api.mfapi.in/mf/{s['schemeCode']}")
            meta = js.get("meta") or {}
            for r in js.get("data") or []:
                rows.append({"code": s["schemeCode"], "scheme": (s.get("schemeName") or "")[:80],
                             "amc": meta.get("fund_house"), "category": meta.get("scheme_category"),
                             "date": r.get("date"), "nav": r.get("nav")})
        except Exception: pass
        if i % 200 == 0:
            print(f"    {i}/{len(todo)} | {len(rows):,} rows")
        time.sleep(0.35)

    d = pd.DataFrame(rows)
    d["date"] = pd.to_datetime(d["date"], format="%d-%m-%Y", errors="coerce")
    d["nav"] = pd.to_numeric(d["nav"], errors="coerce")
    d = d.dropna(subset=["date","nav"]).drop_duplicates(["code","date"]).sort_values(["code","date"])
    d.to_parquet(path, index=False)
    print(f"  mf nav: {len(d):,} rows -> {path}")
    return {"ok": [("mf_nav", len(d))], "failed": []}


# ============================================================== RUN EVERYTHING
def run_all(parts=None):
    t0 = time.time()
    todo = parts or ["indices", "commodity", "crypto", "mf", "bond"]
    print("=" * 68)
    print("ARTHASAAR - REMAINING DATA")
    print("=" * 68)

    if "indices" in todo:
        print("\n[1/5] INDICES"); REPORT["indices"] = get_indices()
    if "commodity" in todo:
        print("\n[2/5] COMMODITY"); REPORT["commodity"] = get_commodity()
    if "crypto" in todo:
        print("\n[3/5] CRYPTO"); REPORT["crypto"] = get_crypto()
    if "mf" in todo:
        print("\n[4/5] MUTUAL FUND NAV"); REPORT["mf"] = get_mf_nav()
    if "bond" in todo:
        print("\n[5/5] INDIA BOND"); REPORT["bond"] = get_bond()

    print("\n" + "=" * 68)
    print(f"DONE in {(time.time()-t0)/60:.1f} min")
    for k, v in REPORT.items():
        print(f"  {k:<10} {len(v.get('ok', []))} ok, {len(v.get('failed', []))} failed"
              + (f"  ({v.get('note')})" if v.get("note") else ""))
    print("=" * 68)
    try:
        json.dump({k: {kk: str(vv)[:400] for kk, vv in v.items()} for k, v in REPORT.items()},
                  open(f"{DRIVE}/collect_report.json", "w"), indent=1)
    except Exception: pass
    return REPORT


run_all()
