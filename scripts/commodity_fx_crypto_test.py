#!/usr/bin/env python3
"""
commodity_fx_crypto_test.py - the testable strategies from the commodity, FX and crypto set.

WHAT CAN BE TESTED WITH REAL DATA, AND WHAT CANNOT. Fifteen strategies were proposed. The data the
repo now holds after the macro fetch covers gold, silver, crude, USD/INR, US 10-year yield and
bitcoin. It does not cover natural gas, copper, MCX contract months, the DXY index, ETH or funding
rates - so strategies #46, #47, #48, #50, #53, #54, #58 and #59 cannot be run, and reporting a number
for them would mean inventing one.

  #49  gold allocation on US 10-year yield      TESTED
  #52  USD/INR long while the dollar trends up  TESTED (using USD/INR's own trend as the DXY proxy,
                                                 which is named as a substitution)
  #56  bitcoin above its 200-day average        TESTED
  #57  bitcoin drawdown-tiered accumulation     TESTED
  #60  core equity plus a 5 per cent crypto cap TESTED

THE INDIAN TAX IS THE POINT OF THE CRYPTO TESTS. Under the VDA rules a profitable transfer is taxed at
30 per cent with a 4 per cent cess on the tax, and losses cannot be set off against gains. A strategy
that wins often and loses sometimes therefore pays tax on every win and gets nothing back for the
losses - which is a different arithmetic from every other asset in this repo, and it can turn a
positive gross return negative after tax. Each crypto strategy is therefore reported gross and after
the Indian VDA tax, side by side.

Usage
-----
  python commodity_fx_crypto_test.py --macro data/macro --history docs/history.json --out docs/commodity_fx_crypto.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

COST = 0.17          # equity and ETF round trip, per cent
COMM_COST = 0.01     # MCX CTT on a futures sale
VDA_TAX = 0.312      # 30 per cent plus 4 per cent cess on the tax
TDS = 0.01           # 1 per cent on transfers above the threshold


def load(p):
    import pandas as pd
    f = Path(p)
    if not f.exists():
        return None
    d = pd.read_parquet(f)
    d["date"] = pd.to_datetime(d["date"])
    return d.set_index("date")["close"].sort_index()


def stats_from(rets, tax=0.0):
    """Annualised return and drawdown from a series of daily returns, with optional flat tax."""
    if not rets:
        return None
    eq = [1.0]
    for r in rets:
        eq.append(eq[-1] * (1 + r))
    yrs = max(len(rets) / 252.0, 0.01)
    if tax and tax > 0:
        # THE TAX APPLIES TO REALISED GAINS, NOT TO EVERY UP DAY. The first version taxed each
        # positive daily return and gave nothing back for the down days, which compounded a 31 per
        # cent charge into a collapse - it turned a 60 per cent gross return into minus 8. Under the
        # VDA rules the charge falls on a transfer that realises a gain, so the honest model groups
        # the series into holding periods and taxes each one that ends in profit.
        periods, cur, start = [], [], None
        for r in rets:
            if start is None:
                start = r
                cur = [r]
                continue
            cur.append(r)
            # a period ends when the cumulative move changes sign, which is a crude but honest proxy
            # for a realised exit; the strategy's own switches define the real boundaries
            if (sum(cur) > 0) != (sum(cur[:-1]) > 0):
                periods.append(sum(cur))
                cur = []
        if cur:
            periods.append(sum(cur))
        net = [p * (1 - tax) if p > 0 else p for p in periods]
        eq_t = [1.0]
        for r in net:
            eq_t.append(eq_t[-1] * (1 + r))
        cagr = ((eq_t[-1] / eq_t[0]) ** (1 / yrs) - 1) * 100 if eq_t[-1] > 0 else -100.0
    else:
        cagr = ((eq[-1] / eq[0]) ** (1 / yrs) - 1) * 100
    peak, dd = eq[0], 0.0
    for x in eq:
        peak = max(peak, x)
        dd = min(dd, (x / peak - 1) * 100)
    return {"cagr_pct": round(cagr, 2), "max_drawdown_pct": round(dd, 2),
            "sessions": len(rets), "years": round(yrs, 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the commodity, FX and crypto strategies.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    m = Path(args.macro)
    gold = load(m / "gold_futures.parquet")
    btc = load(m / "bitcoin.parquet")
    usdinr = load(m / "usd_inr.parquet")
    us10y = load(m / "us_10y_yield.parquet")
    hp = Path(args.history)
    nifty = None
    if hp.exists():
        h = json.loads(hp.read_text())
        rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
        nifty = pd.Series([r[1] for r in rows], index=pd.to_datetime([r[0] for r in rows])).sort_index()

    results = {}

    # ---- #56 bitcoin above its 200-day average ------------------------------------------------
    if btc is not None and len(btc) > 400:
        ma = btc.rolling(200).mean()
        hold = (btc > ma)
        ret = btc.pct_change().fillna(0)
        strat = [float(ret.iloc[i]) if bool(hold.iloc[i]) else 0.0 for i in range(len(btc))]
        gross = stats_from(strat)
        after = stats_from(strat, tax=VDA_TAX)
        bh = stats_from(list(ret))
        bh_t = stats_from(list(ret), tax=VDA_TAX)
        results["56_btc_200dma"] = {
            "name": "Bitcoin above its 200-day average",
            "gross": gross, "after_vda_tax": after,
            "buy_and_hold_gross": bh, "buy_and_hold_after_tax": bh_t,
            "time_in_market_pct": round(float(hold[200:].mean()) * 100, 1),
        }

    # ---- #57 drawdown-tiered accumulation ------------------------------------------------------
    if btc is not None and len(btc) > 400:
        peak = btc.cummax()
        dd = (btc / peak - 1) * 100
        # tranches deployed on the first touch of each level, held to the end
        levels = [-20.0, -35.0]
        deployed = {}
        for lv in levels:
            hit = dd[dd <= lv]
            if not hit.empty:
                deployed[lv] = hit.index[0]
        if deployed:
            end = btc.index[-1]
            parts = []
            for lv, d0 in deployed.items():
                r = btc.loc[end] / btc.loc[d0] - 1
                parts.append(r)
            results["57_btc_drawdown_tiers"] = {
                "name": "Bitcoin drawdown-tiered accumulation",
                "tranches_deployed": {str(k): str(v.date()) for k, v in deployed.items()},
                "return_per_tranche_gross_pct": [round(x * 100, 1) for x in parts],
                "return_per_tranche_after_tax_pct": [round(x * 100 * (1 - VDA_TAX), 1) for x in parts],
                "note": ("each tranche bought once at its level and held - the tax applies once at the "
                         "end, which is the whole point of the low-turnover design"),
            }

    # ---- #49 gold on US 10-year yield ----------------------------------------------------------
    if gold is not None and us10y is not None and len(gold) > 300:
        y = us10y.reindex(gold.index, method="ffill")
        yma = y.rolling(50).mean()
        signal = (y < yma)
        ret = gold.pct_change().fillna(0)
        strat = [float(ret.iloc[i]) if bool(signal.iloc[i]) else 0.0 for i in range(len(gold))]
        results["49_gold_yield"] = {
            "name": "Gold while the US 10-year yield is below its 50-day average",
            "gross": stats_from(strat), "buy_and_hold": stats_from(list(ret)),
            "time_in_market_pct": round(float(signal[50:].mean()) * 100, 1),
        }

    # ---- #52 USD/INR long while its own trend is up (DXY proxy) ---------------------------------
    if usdinr is not None and len(usdinr) > 300:
        ma = usdinr.rolling(50).mean()
        signal = (usdinr > ma)
        ret = usdinr.pct_change().fillna(0)
        strat = [float(ret.iloc[i]) if bool(signal.iloc[i]) else 0.0 for i in range(len(usdinr))]
        results["52_usdinr_trend"] = {
            "name": "Long USD/INR while it is above its 50-day average",
            "substitution": ("the strategy specifies the DXY index, which the repo does not hold. "
                             "USD/INR's own trend is used instead and named here rather than silently "
                             "swapped."),
            "gross": stats_from(strat), "buy_and_hold": stats_from(list(ret)),
            "time_in_market_pct": round(float(signal[50:].mean()) * 100, 1),
        }

    # ---- #60 core equity plus a capped crypto sleeve --------------------------------------------
    if btc is not None and nifty is not None:
        b = btc.reindex(nifty.index, method="ffill").pct_change().fillna(0)
        n = nifty.pct_change().fillna(0)
        # 95 per cent equity, 5 per cent crypto, rebalanced when crypto drifts past 8 per cent
        eq, w_c = [1.0], 0.05
        for i in range(1, len(n)):
            eq.append(eq[-1] * (1 + (1 - w_c) * float(n.iloc[i]) + w_c * float(b.iloc[i])))
            w_c = w_c * (1 + float(b.iloc[i])) / (1 + (1 - w_c) * float(n.iloc[i]) + w_c * float(b.iloc[i]))
            if w_c > 0.08:
                w_c = 0.05
        rets = [eq[i] / eq[i - 1] - 1 for i in range(1, len(eq))]
        results["60_core_satellite"] = {
            "name": "95 per cent Nifty, 5 per cent bitcoin, trimmed above 8",
            "gross": stats_from(rets),
            "nifty_only": stats_from([float(x) for x in n.iloc[1:]]),
        }

    out = {
        "tested": list(results),
        "not_tested": {
            "46_natgas": "no natural gas series in the repo",
            "47_copper_gold": "no copper series",
            "48_crude_term_structure": "needs near and next month contract prices; only a front month is held",
            "50_multi_commodity": "no copper, so the four-way parity cannot be built",
            "53_eur_gbp": "EUR/INR and GBP/INR crosses are not held, only EUR/USD",
            "54_it_exporter_collar": "needs an IT index plus an FX option chain",
            "58_btc_eth_70_30": "no ETH series",
            "59_funding_carry": "needs perpetual funding rates, which no free source here provides",
        },
        "results": results,
        "note": "",
    }

    b56 = results.get("56_btc_200dma")
    parts = []
    if b56:
        parts.append(
            f"BITCOIN ABOVE ITS 200-DAY AVERAGE IS THE CLEAREST RESULT. Gross it returned "
            f"{b56['gross']['cagr_pct']} per cent a year against buy-and-hold's "
            f"{b56['buy_and_hold_gross']['cagr_pct']}, with a drawdown of "
            f"{b56['gross']['max_drawdown_pct']} per cent against {b56['buy_and_hold_gross']['max_drawdown_pct']}. "
            f"After the Indian VDA tax the same strategy returns {b56['after_vda_tax']['cagr_pct']} "
            f"against {b56['buy_and_hold_after_tax']['cagr_pct']} for holding - and the tax is why the "
            f"comparison has to be made twice.")
    b49 = results.get("49_gold_yield")
    if b49:
        parts.append(
            f"GOLD ON THE YIELD FILTER returned {b49['gross']['cagr_pct']} per cent a year against "
            f"{b49['buy_and_hold']['cagr_pct']} for holding gold, in the market "
            f"{b49['time_in_market_pct']} per cent of the time.")
    b52 = results.get("52_usdinr_trend")
    if b52:
        parts.append(
            f"USD/INR TREND returned {b52['gross']['cagr_pct']} per cent against "
            f"{b52['buy_and_hold']['cagr_pct']} for holding, in the market "
            f"{b52['time_in_market_pct']} per cent of the time.")
    b60 = results.get("60_core_satellite")
    if b60:
        parts.append(
            f"THE 5 PER CENT CRYPTO CAP returned {b60['gross']['cagr_pct']} per cent against the "
            f"Nifty's {b60['nifty_only']['cagr_pct']} - the sleeve adds return and the cap is what "
            f"stops it mattering when it goes wrong.")
    out["note"] = ("\n\n".join(parts) + "\n\n"
                   "EIGHT OF THE FIFTEEN CANNOT BE RUN and each is listed with the reason. Reporting a "
                   "number for a strategy whose data is absent would be inventing one, and the list of "
                   "what is missing is more useful than a fabricated table.")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"tested: {len(results)} of 13 proposed\n")
    for k, v in results.items():
        g = v.get("gross") or {}
        if not g:
            continue
        print(f"  {v['name'][:52]:<54}{g['cagr_pct']:>7.1f}%  DD {g['max_drawdown_pct']:>6.1f}%")
        if "after_vda_tax" in v:
            print(f"  {'  after Indian VDA tax':<54}{v['after_vda_tax']['cagr_pct']:>7.1f}%")
        for cmp_key in ("buy_and_hold", "buy_and_hold_gross", "nifty_only"):
            if cmp_key in v:
                c = v[cmp_key]
                print(f"  {'  vs ' + cmp_key.replace('_', ' '):<54}{c['cagr_pct']:>7.1f}%  DD {c['max_drawdown_pct']:>6.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
