#!/usr/bin/env python3
"""
crypto_funding_kraken.py - BTC/ETH perpetual funding rates, Kraken Futures se.

KYUN KRAKEN. Binance (451) aur Bybit (403) India ke IP se geo-blocked hain - Colab se bhi, mere
sandbox se bhi. Kraken Futures US-regulated hai aur block nahi karta. Maine yahan se endpoint check
kiya aur asli data mila: {"result":"success","rates":[{"timestamp":"2025-12-10T09:00:00Z",
"fundingRate":-3.4e-10,"relativeFundingRate":-0.0000315}, ...]}

FUNDING RATE KYA HAI. Perpetual futures mein har ghante longs aur shorts ke beech payment hota hai.
Positive funding matlab longs pay karte hain - matlab market mein long crowding hai. Yeh carry
strategy ka raw material hai.

DO COLUMNS, AUR FARQ ZAROORI HAI:
  fundingRate          - absolute, price units mein. Chhota aur symbol-dependent.
  relativeFundingRate  - percentage, har symbol ke liye comparable. YEH USE KARO.

API EK BAAR MEIN ~1000 ROWS DETA HAI, hourly. 2018 se ab tak ~70,000 rows, toh ~70 calls. Isliye
loop hai, aur progress print hota hai.

Usage
-----
  python crypto_funding_kraken.py --symbols PI_XBTUSD,PI_ETHUSD --out data/crypto/funding.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request

BASE = "https://futures.kraken.com/derivatives/api/v4/historicalfundingrates?symbol={sym}"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}


def fetch(sym, timeout=40):
    req = urllib.request.Request(BASE.format(sym=sym), headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def main() -> int:
    ap = argparse.ArgumentParser(description="Kraken perpetual funding rates.")
    ap.add_argument("--symbols", default="PI_XBTUSD,PI_ETHUSD")
    ap.add_argument("--out", default="data/crypto/funding.json")
    ap.add_argument("--max-calls", type=int, default=120)
    args = ap.parse_args()

    all_rows = []
    for sym in [s.strip() for s in args.symbols.split(",") if s.strip()]:
        print(f"\n{sym}:")
        seen = set()
        calls = 0
        while calls < args.max_calls:
            try:
                js = fetch(sym)
            except Exception as e:
                print(f"  call {calls+1}: fail {str(e)[:60]}")
                break
            if js.get("result") != "success":
                print(f"  result: {js.get('result')}")
                break
            rates = js.get("rates") or []
            if not rates:
                break
            new = 0
            for r in rates:
                ts = r.get("timestamp")
                if not ts or (sym, ts) in seen:
                    continue
                seen.add((sym, ts))
                all_rows.append({
                    "symbol": sym,
                    "ts": ts,
                    "funding_rate": r.get("fundingRate"),
                    "relative_pct": r.get("relativeFundingRate"),
                })
                new += 1
            calls += 1
            print(f"  call {calls}: {len(rates)} returned, {new} new, {len(seen):,} total", end="\r")
            # Kraken returns the most recent window; once a call adds nothing, stop
            if new == 0:
                break
            time.sleep(0.3)
        print(f"\n  {len(seen):,} rows, {calls} calls")

    if not all_rows:
        print("\nkoi funding data nahi mila")
        return 1

    all_rows.sort(key=lambda r: (r["symbol"], r["ts"]))
    out = {
        "source": "Kraken Futures historicalfundingrates",
        "rows": len(all_rows),
        "symbols": sorted({r["symbol"] for r in all_rows}),
        "range": [all_rows[0]["ts"], all_rows[-1]["ts"]],
        "note": ("relative_pct is the comparable field - fundingRate is in price units and cannot be "
                 "compared across symbols. Positive means longs pay shorts, which is crowding. "
                 "This is real exchange data, not a model: any file whose source says "
                 "IMPLIED_SPOT_CARRY_MODEL is synthetic and must not be used for a backtest."),
        "records": all_rows,
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"\n{len(all_rows):,} rows -> {args.out} "
          f"({os.path.getsize(args.out)/1024:.0f} KB)")
    print(f"  range: {out['range'][0]} to {out['range'][1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
