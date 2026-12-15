#!/usr/bin/env python3
"""
commodity_claims_test.py - 8 commodity/forex/crypto claims jo pehle "not tested" pade the.

AB TEST HO SAKTE HAIN kyunki 24 series ka 10+ saal ka data aa gaya (gold 26 saal, copper 26 saal,
usd_inr 23 saal, bitcoin 12 saal).

 46 natgas          kya natural gas ka seasonality hai (winter demand)?
 47 copper_gold     kya copper/gold ratio risk-on ka signal hai?
 48 crude_term      Brent-WTI spread - kya woh mean-revert karta hai?
 50 multi_commodity barabar weight wali commodity basket vs single
 53 eur_gbp         EUR/GBP range - kya woh tradeable hai?
 54 it_exporter      USD/INR aur IT stocks ka rishta
 58 btc_eth_70_30   70/30 BTC-ETH portfolio vs sirf BTC
 59 funding_carry   NAHI TEST HO SAKTA - funding rate data nahi hai

Usage
-----
  python commodity_claims_test.py --macro data/macro --out docs/commodity_claims.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

COST = 0.17


def load(p: Path):
    try:
        import pandas as pd
        d = pd.read_parquet(p)
        d["date"] = pd.to_datetime(d["date"])
        return d.set_index("date")["close"].sort_index()
    except Exception:
        return None


def ret(s, days=1):
    return (s / s.shift(days) - 1) * 100


def main() -> int:
    ap = argparse.ArgumentParser(description="Commodity/forex/crypto claims.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    m = Path(args.macro)
    S = {}
    for n in ("gold_futures", "silver_futures", "crude_wti", "crude_brent", "copper_futures",
              "natural_gas", "usd_inr", "eurusd", "gbpusd", "bitcoin", "ethereum"):
        s = load(m / f"{n}.parquet")
        if s is not None and len(s) > 500:
            S[n] = s
    print(f"{len(S)} series loaded")

    out = {"tested": {}, "not_tested": {}, "note": ""}
    results = []

    # --- 46: natural gas seasonality ------------------------------------------------------
    if "natural_gas" in S:
        ng = S["natural_gas"]
        mo = ng.resample("ME").last().pct_change().dropna() * 100
        by_m = {}
        for i in range(1, 13):
            v = mo[mo.index.month == i]
            if len(v) >= 8:
                by_m[i] = {"n": len(v), "mean_pct": round(float(v.mean()), 2)}
        winter = [by_m.get(k, {}).get("mean_pct") for k in (11, 12, 1, 2)]
        summer = [by_m.get(k, {}).get("mean_pct") for k in (5, 6, 7, 8)]
        if all(v is not None for v in winter + summer):
            w, su = statistics.mean(winter), statistics.mean(summer)
            out["tested"]["46_natgas"] = {
                "winter_months_mean_pct": round(w, 2), "summer_months_mean_pct": round(su, 2),
                "gap_pts": round(w - su, 2), "by_month": by_m,
            }
            results.append(("46 natgas seasonality", w - su,
                            f"winter {w:+.2f}% vs summer {su:+.2f}%"))

    # --- 47: copper/gold as a risk-on signal ----------------------------------------------
    if "copper_futures" in S and "gold_futures" in S:
        j = pd.concat([S["copper_futures"].rename("cu"), S["gold_futures"].rename("au")],
                      axis=1, sort=True).dropna()
        ratio = j["cu"] / j["au"]
        z = (ratio - ratio.rolling(120).mean()) / ratio.rolling(120).std()
        fwd = ratio.shift(-60) / ratio - 1
        d = pd.DataFrame({"z": z, "fwd": fwd}).dropna()
        hi, lo = d[d.z > 1], d[d.z < -1]
        if len(hi) > 30 and len(lo) > 30:
            out["tested"]["47_copper_gold"] = {
                "stretched_n": len(hi), "stretched_fwd60_pct": round(float(hi.fwd.mean()) * 100, 2),
                "compressed_n": len(lo), "compressed_fwd60_pct": round(float(lo.fwd.mean()) * 100, 2),
            }
            results.append(("47 copper/gold reversion",
                            -float(hi.fwd.mean()) * 100,
                            f"z>1 -> {float(hi.fwd.mean())*100:+.2f}%, z<-1 -> {float(lo.fwd.mean())*100:+.2f}%"))

    # --- 48: Brent-WTI spread -------------------------------------------------------------
    if "crude_brent" in S and "crude_wti" in S:
        j = pd.concat([S["crude_brent"].rename("b"), S["crude_wti"].rename("w")],
                      axis=1, sort=True).dropna()
        sp = j["b"] - j["w"]
        z = (sp - sp.rolling(120).mean()) / sp.rolling(120).std()
        fwd = sp.shift(-20) - sp
        d = pd.DataFrame({"z": z, "fwd": fwd}).dropna()
        hi, lo = d[d.z > 1], d[d.z < -1]
        if len(hi) > 20 and len(lo) > 20:
            out["tested"]["48_crude_term"] = {
                "spread_mean": round(float(sp.mean()), 2),
                "stretched_n": len(hi), "stretched_spread_change": round(float(hi.fwd.mean()), 2),
                "compressed_n": len(lo), "compressed_spread_change": round(float(lo.fwd.mean()), 2),
            }
            results.append(("48 Brent-WTI mean reversion",
                            -float(hi.fwd.mean()),
                            f"z>1 -> spread {float(hi.fwd.mean()):+.2f}, z<-1 -> {float(lo.fwd.mean()):+.2f}"))

    # --- 50: equal-weight commodity basket ------------------------------------------------
    names = [n for n in ("gold_futures", "silver_futures", "crude_wti", "copper_futures",
                         "natural_gas") if n in S]
    if len(names) >= 4:
        j = pd.concat([S[n].rename(n) for n in names], axis=1, sort=True).dropna()
        basket = (1 + j.pct_change().mean(axis=1)).cumprod()
        yrs = len(basket) / 252
        cagr = (basket.iloc[-1] ** (1 / yrs) - 1) * 100
        eq = basket / basket.cummax()
        dd = (eq.min() - 1) * 100
        single = {}
        for n in names:
            s = j[n]
            c = (s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1
            single[n] = round(c * 100, 1)
        out["tested"]["50_multi_commodity"] = {
            "sessions": len(j), "years": round(yrs, 1),
            "basket_cagr_pct": round(cagr, 1), "basket_max_dd_pct": round(dd, 1),
            "single_cagr": single,
        }
        results.append(("50 commodity basket", cagr, f"CAGR {cagr:.1f}%, DD {dd:.1f}%"))

    # --- 53: EUR/GBP ----------------------------------------------------------------------
    if "eurusd" in S and "gbpusd" in S:
        j = pd.concat([S["eurusd"].rename("e"), S["gbpusd"].rename("g")], axis=1, sort=True).dropna()
        cross = j["e"] / j["g"]
        r = cross.pct_change().dropna() * 100
        ann_vol = float(r.std() * math.sqrt(252))
        z = (cross - cross.rolling(120).mean()) / cross.rolling(120).std()
        fwd = cross.shift(-60) / cross - 1
        d = pd.DataFrame({"z": z, "fwd": fwd}).dropna()
        hi, lo = d[d.z > 1], d[d.z < -1]
        out["tested"]["53_eur_gbp"] = {
            "sessions": len(cross), "annualised_vol_pct": round(ann_vol, 2),
            "stretched_n": len(hi), "stretched_fwd60_pct": round(float(hi.fwd.mean()) * 100, 2),
            "compressed_n": len(lo), "compressed_fwd60_pct": round(float(lo.fwd.mean()) * 100, 2),
        }
        results.append(("53 EUR/GBP", abs(float(hi.fwd.mean()) * 100),
                        f"vol {ann_vol:.1f}% ann, z>1 -> {float(hi.fwd.mean())*100:+.2f}%"))

    # --- 58: 70/30 BTC-ETH ----------------------------------------------------------------
    if "bitcoin" in S and "ethereum" in S:
        j = pd.concat([S["bitcoin"].rename("btc"), S["ethereum"].rename("eth")],
                      axis=1, sort=True).dropna()
        rb = j["btc"].pct_change()
        re_ = j["eth"].pct_change()
        mix = 0.7 * rb + 0.3 * re_
        port = (1 + mix).cumprod()
        btc = (1 + rb).cumprod()
        eth = (1 + re_).cumprod()
        yrs = len(j) / 365
        def cagr(x):
            return round((x.iloc[-1] ** (1 / yrs) - 1) * 100, 1)
        def dd(x):
            return round((x / x.cummax() - 1).min() * 100, 1)
        out["tested"]["58_btc_eth_70_30"] = {
            "sessions": len(j), "years": round(yrs, 1),
            "portfolio_cagr_pct": cagr(port), "portfolio_max_dd_pct": dd(port),
            "btc_cagr_pct": cagr(btc), "btc_max_dd_pct": dd(btc),
            "eth_cagr_pct": cagr(eth), "eth_max_dd_pct": dd(eth),
        }
        results.append(("58 70/30 BTC-ETH", cagr(port) - cagr(btc),
                        f"portfolio {cagr(port)}% DD {dd(port)}% vs BTC {cagr(btc)}% DD {dd(btc)}%"))

    # --- 59: funding carry - NOT POSSIBLE -------------------------------------------------
    out["not_tested"]["59_funding_carry"] = (
        "Funding rate data nahi hai. Yahoo perpetual funding rates nahi deta, aur Binance/Bybit ke "
        "endpoints sandbox se reachable nahi. Bina funding ke carry ka test jhooth hoga - funding hi "
        "carry hai."
    )
    out["not_tested"]["54_it_exporter_collar"] = (
        "USD/INR aa gaya, par IT stocks ka data data/stock_history mein hai jo abhi sync ho raha hai. "
        "Agle run ke baad test ho sakta hai."
    )

    ok = len(out["tested"])
    out["note"] = (
        f"{ok} CLAIMS TEST HO GAYE jo pehle 'not tested' pade the. "
        + " ".join(f"{n}: {d}." for n, _, d in results)
        + " Do abhi bhi nahi ho sakte, aur dono ki wajah saaf hai: funding rate data nahi hai (aur "
          "funding hi carry hai, toh bina uske test jhooth hoga), aur IT exporter test ke liye stock "
          "archive ka sync poora hona chahiye."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"\n{ok} claims tested\n")
    for n, v, d in results:
        print(f"  {n:<32} {d}")
    print(f"\nnot tested: {len(out['not_tested'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
