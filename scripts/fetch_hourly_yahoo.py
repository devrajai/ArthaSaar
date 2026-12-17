#!/usr/bin/env python3
"""
fetch_hourly_yahoo.py - Indian stocks ka 2-saal hourly data, Yahoo se, free.

KYUN YEH. Repo ke paas intraday sirf 6 hafte ka hai - NSE free mein usse zyada nahi deta. Yahoo 730
din tak hourly deta hai, bina key, bina account, bina paisa. Woh 6 hafte ko 2 saal tak le jata hai,
aur gap fill, BTST aur settlement jaise test possible ho jate hain jo 6 hafte par nahi ho sakte.

KYA MILTA HAI, AUR KYA NAHI
  60-min, 730 din   ~5,100 bars per stock   <- yeh leta hai
  15-min, 60 din    ~1,490 bars             <- nahi, 60 din bahut kam hai
  5-min,  60 din    ~4,470 bars             <- nahi
  Daily, 10y                                <- pehle se data/stock_history mein hai

SEEMA JO FILE MEIN LIKHI HAI. 2 saal se aage hourly nahi milta. Aur hourly bar 9:15-15:30 ke beech
ka hai, toh ek din mein 6-7 bars - 24 nahi. Gap fill ke liye woh kaafi hai; options scalp ke liye
nahi.

RESUME. Har 200 stocks ke baad ek file likhta hai. Interrupt ho to dobara chalao, wahin se shuru
hoga - 2,666 calls ke beech rukna normal hai.

Usage
-----
  python fetch_hourly_yahoo.py --out data/intraday/hourly_2y.parquet
  python fetch_hourly_yahoo.py --limit 50          # pehle 50 par test
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}
RANGE = "730d"
INTERVAL = "60m"


def fetch(sym, rng=RANGE, interval=INTERVAL, timeout=25):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(sym)}?range={rng}&interval={interval}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def fetch_hourly_yahoo(universe="docs/universe.json", candles="data/stock_history",
                       out="data/intraday/hourly_2y.parquet", limit=0, sleep=1.6):
    """
    Colab se seedha call karne ke liye. Yeh wahi kaam karta hai jo CLI karta hai.

    UNIVERSE KAISE MILTA HAI. Pehle diya gaya path, phir docs/universe.json, phir GitHub se download,
    phir data/stock_history ke file naam. Colab mein universe.json Drive par nahi hota - woh repo ke
    docs/ mein hai - aur isi wajah se pehla run 0 symbols par ruk gaya.
    """
    return _run(universe, candles, out, limit, sleep)


def _run(universe, candles, out, limit, sleep) -> int:
    ap = argparse.ArgumentParser(description="Two years of hourly bars for Indian stocks, from Yahoo.")
    args = type("A", (), {"universe": universe, "candles": candles, "out": out,
                          "limit": limit, "sleep": sleep})()

    import pandas as pd

    # symbols: prefer the universe file, fall back to the candle folder names
    syms = []
    up = Path(args.universe)
    if up.exists():
        try:
            raw = json.loads(up.read_text())
            if isinstance(raw, list):
                syms = [str(x).replace(".NS", "") for x in raw if x]
            elif isinstance(raw, dict):
                for k in ("symbols", "rows", "stocks", "universe"):
                    if isinstance(raw.get(k), list):
                        syms = [str(x if isinstance(x, str) else x.get("symbol", ""))
                                .replace(".NS", "") for x in raw[k]]
                        break
        except Exception:
            pass
    if not syms:
        # THE UNIVERSE LIVES IN THE REPO, NOT ON DRIVE. In Colab the Drive path does not exist, so
        # fetch it rather than silently ending up with zero symbols - which is exactly what the first
        # run did: "symbols: 0" and an exit, with nothing saying why.
        try:
            req = urllib.request.Request(
                "https://raw.githubusercontent.com/devrajai/ArthaSaar/main/docs/universe.json",
                headers=UA)
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = json.loads(r.read())
            if isinstance(raw, dict) and isinstance(raw.get("rows"), list):
                syms = [str(x.get("symbol", "")).replace(".NS", "")
                        for x in raw["rows"] if isinstance(x, dict) and x.get("symbol")]
            print(f"universe downloaded from GitHub: {len(syms):,} symbols")
        except Exception as e:
            print(f"universe download failed: {str(e)[:60]}")
    if not syms:
        syms = sorted(p.stem.replace("_NS", "") for p in Path(args.candles).glob("*.parquet"))
    if not syms:
        print("No symbols. Pass universe= with a JSON path, or run from the repo root where "
              "docs/universe.json exists.")
        return 1
    syms = [s for s in dict.fromkeys(syms) if s]
    if args.limit:
        syms = syms[: args.limit]
    print(f"symbols: {len(syms):,}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    state_p = out.with_suffix(".state.json")
    done = {}
    if state_p.exists():
        try:
            done = json.loads(state_p.read_text())
        except Exception:
            done = {}
    print(f"already fetched: {len(done):,}")

    frames = []
    if out.exists():
        try:
            frames.append(pd.read_parquet(out))
            print(f"existing bars: {len(frames[0]):,}")
        except Exception:
            pass

    batch, failed = [], []
    t0 = time.time()
    # THE ETA WAS NONSENSE. The divisor was (i - len(done) + 1), and len(done) counts every symbol
    # already finished from previous runs as well as this one - so after a resume it was larger than
    # i, the max(1, ...) clamped it to 1, and a run that took seventeen minutes reported eight
    # thousand minutes remaining. Counted directly now.
    fetched_this_run = 0
    for i, sym in enumerate(syms, 1):
        if sym in done:
            continue
        fetched_this_run += 1
        try:
            js = fetch(f"{sym}.NS")
            res = js["chart"]["result"][0]
            ts = res.get("timestamp") or []
            if not ts:
                done[sym] = "empty"
                continue
            q = res["indicators"]["quote"][0]
            d = pd.DataFrame({
                "symbol": sym,
                "datetime": pd.to_datetime(ts, unit="s", utc=True).tz_localize(None),
                "open": q.get("open"), "high": q.get("high"),
                "low": q.get("low"), "close": q.get("close"),
                "volume": q.get("volume"),
            }).dropna(subset=["close"])
            d = d[d["close"] > 0]
            if not d.empty:
                batch.append(d)
            done[sym] = "ok" if not d.empty else "empty"
        except Exception as e:
            failed.append((sym, str(e)[:40]))
            done[sym] = "failed"

        if i % 200 == 0:
            if batch:
                frames.extend(batch); batch = []
                a = pd.concat(frames, ignore_index=True)
                a = a.drop_duplicates(["symbol", "datetime"]).sort_values(["symbol", "datetime"])
                a.to_parquet(out, index=False)
                frames = [a]
            state_p.write_text(json.dumps(done))
            el = time.time() - t0
            per = el / max(1, fetched_this_run)
            left = (len(syms) - i) * per
            print(f"  {i:,}/{len(syms):,} | {len(pd.concat(frames, ignore_index=True)):,} bars | "
                  f"{el/60:.1f}m | ~{left/60:.0f}m left")
        time.sleep(args.sleep)

    if batch:
        frames.extend(batch)
    if frames:
        a = pd.concat(frames, ignore_index=True)
        a = a.drop_duplicates(["symbol", "datetime"]).sort_values(["symbol", "datetime"])
        a.to_parquet(out, index=False)
        state_p.write_text(json.dumps(done))
        print(f"\n{len(a):,} bars | {a.symbol.nunique():,} symbols -> {out}")
        print(f"  {a.datetime.min()} to {a.datetime.max()}")
        print(f"  {(time.time()-t0)/60:.1f} min | failed: {len(failed)}")
    else:
        print("koi bar nahi mila")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Two years of hourly bars for Indian stocks, from Yahoo.")
    ap.add_argument("--universe", default="docs/universe.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="data/intraday/hourly_2y.parquet")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=1.6)
    a = ap.parse_args()
    return _run(a.universe, a.candles, a.out, a.limit, a.sleep)


if __name__ == "__main__":
    sys.exit(main())
