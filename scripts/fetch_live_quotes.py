#!/usr/bin/env python3
"""
fetch_live_quotes.py - Yahoo se live quotes, har 15 minute par.

KYA "LIVE" KA MATLAB HAI YAHAN. Yahoo ka chart endpoint `regularMarketPrice` deta hai, jo exchange ka
aakhri traded price hai - real-time nahi, par 15 minute se purana nahi. Isliye file apna
`fetched_at` aur har symbol ka `market_time` dono likhti hai, aur site woh dikhati hai. "Live" likh
kar purana price dikhana woh jhooth hai jo yeh repo baar baar rok chuka hai.

YAHOO KA v7 QUOTE ENDPOINT 401 DETA HAI. Ab usme crumb chahiye. v8 chart endpoint woh nahi maangta,
aur wahi use hota hai - range=1d&interval=5m se price aur previous close dono mil jate hain.

KYA NAHI MILTA. Indian individual stocks ke liye .NS symbols hain par unka live quote har stock ke liye
ek call hai - 2,666 calls har 15 minute. Woh Yahoo rate-limit kar dega. Isliye yahan sirf indices,
commodities, forex aur crypto hain, aur stocks apne EOD archive par chalte hain.

Usage
-----
  python fetch_live_quotes.py --out docs/live.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}

SYMBOLS = [
    ("^NSEI", "Nifty 50", "index", ""),
    ("^BSESN", "Sensex", "index", ""),
    ("^NSEBANK", "Bank Nifty", "index", ""),
    ("^CNXIT", "Nifty IT", "index", ""),
    ("^NSEMDCP50", "Nifty Midcap 50", "index", ""),
    ("^INDIAVIX", "India VIX", "index", ""),
    ("GC=F", "Gold (COMEX)", "commodity", "USD/oz"),
    ("SI=F", "Silver (COMEX)", "commodity", "USD/oz"),
    ("CL=F", "Crude WTI", "commodity", "USD/bbl"),
    ("BZ=F", "Crude Brent", "commodity", "USD/bbl"),
    ("HG=F", "Copper", "commodity", "USD/lb"),
    ("INR=X", "USD/INR", "forex", ""),
    ("EURINR=X", "EUR/INR", "forex", ""),
    ("GBPINR=X", "GBP/INR", "forex", ""),
    ("BTC-USD", "Bitcoin", "crypto", "USD"),
    ("ETH-USD", "Ethereum", "crypto", "USD"),
]


def fetch(sym, timeout=20):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(sym)}?range=1d&interval=5m")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read())


def main() -> int:
    ap = argparse.ArgumentParser(description="Live quotes from Yahoo, with their own timestamps.")
    ap.add_argument("--out", default="docs/live.json")
    args = ap.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    rows, failed = [], []
    for sym, name, kind, unit in SYMBOLS:
        try:
            d = fetch(sym)
            meta = d["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice")
            prev = meta.get("chartPreviousClose")
            if price is None:
                failed.append(sym)
                continue
            chg = ((price - prev) / prev * 100) if prev else None
            mt = meta.get("regularMarketTime")
            rows.append({
                "symbol": sym, "name": name, "kind": kind, "unit": unit,
                "price": round(float(price), 2),
                "prev_close": round(float(prev), 2) if prev else None,
                "change_pct": round(chg, 2) if chg is not None else None,
                "market_time": (dt.datetime.fromtimestamp(mt, dt.timezone.utc)
                                .strftime("%Y-%m-%dT%H:%M:%SZ") if mt else None),
                "currency": meta.get("currency"),
            })
        except Exception as e:
            failed.append(f"{sym}:{type(e).__name__}")
        time.sleep(0.5)

    if not rows:
        print("koi quote nahi mila")
        return 1

    # how stale is the freshest quote - this is what the page shows instead of saying 'live'
    newest = max((r["market_time"] for r in rows if r["market_time"]), default=None)
    age_min = None
    if newest:
        t = dt.datetime.strptime(newest, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        age_min = round((now - t).total_seconds() / 60, 1)

    out = {
        "fetched_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "newest_market_time": newest,
        "age_minutes": age_min,
        "count": len(rows),
        "quotes": rows,
        "what": ("Yahoo's last traded price per instrument, refreshed by the pipeline. This is not a "
                 "real-time exchange feed - that needs a licensed vendor or a broker's market-data "
                 "API - so every row carries its own market_time and the page prints the age."),
        "note": ("Individual Indian stocks are not here. One call per symbol across 2,666 symbols "
                 "every fifteen minutes is what Yahoo rate-limits, so stocks stay on the end-of-day "
                 "archive and this file covers indices, commodities, currencies and crypto."),
        "failed": failed,
    }

    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, separators=(",", ":")))
    print(f"{len(rows)} quotes | newest market time {newest} | age {age_min} min | "
          f"failed {len(failed)}")
    for r in rows[:6]:
        print(f"  {r['name']:<18} {r['price']:>12} {r['change_pct']:>+7}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
