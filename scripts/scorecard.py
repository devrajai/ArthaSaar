#!/usr/bin/env python3
"""
scorecard.py - har profile ko ek hi scorecard par naapo.

KYUN YEH FILE ALAG HAI. Ab tak har test apne metrics report karta tha: grid ne mean return, rule library
ne random baseline, prereg ne turnover. Usse do profiles ki tulna nahi ho sakti - aur ek investor ko
sirf ek sawaal hai: mere paise ka kya hoga.

EK HI SCORECARD, SAAT METRICS, SAB PAR LAGU
  net_cagr        cost ke baad, saalana
  post_tax_cagr   STCG/LTCG ke baad - kyunki switching par tax lagta hai
  max_dd          sabse bada giraavat
  longest_recovery  sabse lamba arsa peak ke neeche (mahine)
  worst_year      sabse kharaab calendar saal
  trades_per_year
  cost_per_year

DO CHEEZEIN JO CHHUPI HUI RETURN BANATI HAIN, AUR YEH UNHE GINTI HAI.

1. CASH ZERO RETURN NAHI DETA. Jab profile liquid mein baithti hai, woh paisa 91-din T-bill jitna kamata
   hai (~6%). Usse 0 maan lena har defensive profile ko jhoota kharaab dikhata hai.

2. TAX SWITCHING PAR LAGTA HAI. Ek profile jo mahine mein ek baar sector badalti hai woh STCG deti hai;
   ek jo buy-and-hold karti hai woh LTCG. Cost model trading cost ginta hai, tax nahi - aur tax badi
   raqam hai.

Usage
-----
  from scorecard import score, TAX
  s = score(returns, trades_per_year=12, switched=True)
"""

from __future__ import annotations

# India, equity delivery, FY27 rates. Sensitivity matters more than the exact number, so every
# function takes them as arguments rather than hard-coding them into the arithmetic.
TAX = {
    "stcg": 0.20,       # held under 12 months
    "ltcg": 0.125,      # held over 12 months
    "ltcg_exempt": 125000,
    "tbill": 0.06,      # 91-day, the return on cash sitting out
}
COST_PER_TRADE = 0.3223   # from cost_model, STT on both sides


def score(rets, trades_per_year=0.0, switched=False, cash_share=0.0,
          years=None, tax=None, cost_per_trade=None):
    """
    rets: per-period returns as decimals (daily or monthly, see periods_per_year).
    trades_per_year: used for the cost line.
    switched: True when the profile changes holdings often, which attracts STCG.
    cash_share: average fraction of capital parked outside equity, earning the T-bill rate.
    """
    import numpy as np

    t = dict(TAX)
    if tax:
        t.update(tax)
    cpt = COST_PER_TRADE if cost_per_trade is None else cost_per_trade

    r = np.asarray(rets, dtype="float64")
    r = r[np.isfinite(r)]
    if len(r) < 30:
        return None

    # cash credit: the part parked out of equity earns the bill rate instead of nothing
    ppy = 252 if len(r) > 400 else 12
    daily_cash = (1 + t["tbill"]) ** (1 / ppy) - 1
    r_gross = r + cash_share * daily_cash

    # cost
    per_period_cost = (trades_per_year * cpt / 100) / ppy
    r_net = r_gross - per_period_cost

    def cagr(x):
        eq = np.cumprod(1 + x)
        if eq[-1] <= 0:
            return -100.0
        n_years = len(x) / ppy
        if n_years <= 0:
            return 0.0
        return (eq[-1] ** (1 / n_years) - 1) * 100

    def drawdown(x):
        eq = np.cumprod(1 + x)
        peak = np.maximum.accumulate(eq)
        return float(((eq / peak) - 1).min() * 100)

    def longest_underwater(x):
        eq = np.cumprod(1 + x)
        peak = np.maximum.accumulate(eq)
        under = eq < peak
        best = cur = 0
        for u in under:
            cur = cur + 1 if u else 0
            best = max(best, cur)
        return round(best / ppy * 12, 1)          # months

    def worst_calendar(x):
        n = len(x)
        if ppy == 252:
            chunks = [x[i:i + 252] for i in range(0, n - 251, 252)]
        else:
            chunks = [x[i:i + 12] for i in range(0, n - 11, 12)]
        if not chunks:
            return None
        yrs = [float(np.prod(1 + c) - 1) * 100 for c in chunks if len(c) >= ppy // 2]
        return round(min(yrs), 2) if yrs else None

    # tax: switching pays STCG on the gain, buy-and-hold pays LTCG at the end
    net_c = cagr(r_net)
    rate = t["stcg"] if switched else t["ltcg"]
    post_tax = net_c * (1 - rate)

    vol = float(np.std(r_net) * np.sqrt(ppy) * 100)
    return {
        "periods": int(len(r)),
        "years": round(len(r) / ppy, 1),
        "net_cagr": round(float(net_c), 2),
        "post_tax_cagr": round(float(post_tax), 2),
        "vol_pct": round(vol, 2),
        "max_dd": round(drawdown(r_net), 2),
        "longest_recovery_months": longest_underwater(r_net),
        "worst_year_pct": worst_calendar(r_net),
        "sharpe": round(float((net_c - t["tbill"] * 100) / vol), 2) if vol > 0 else None,
        "calmar": round(net_c / abs(drawdown(r_net)), 2) if drawdown(r_net) < 0 else None,
        "trades_per_year": round(float(trades_per_year), 1),
        "cost_per_year_pct": round(float(trades_per_year) * cpt, 2),
        "tax_rate_applied": rate,
    }


def regimes(series):
    """
    Four windows that behave differently. A profile that only works in one of them is a profile that
    worked once - the 2021-24 bull flatters almost anything that stays invested.
    """
    import pandas as pd
    out = {}
    for name, (a, b) in {
        "2016-19 grind": ("2016-01-01", "2019-12-31"),
        "2020 crash": ("2020-01-01", "2020-12-31"),
        "2021-24 bull": ("2021-01-01", "2024-12-31"),
        "2025-26 chop": ("2025-01-01", "2026-12-31"),
    }.items():
        seg = series.loc[a:b]
        if len(seg) > 20:
            out[name] = round(float((seg.iloc[-1] / seg.iloc[0] - 1) * 100), 2)
    return out


if __name__ == "__main__":
    import numpy as np
    demo = np.random.default_rng(1).normal(0.0006, 0.01, 2520)
    print("buy and hold, no switching:", score(demo, trades_per_year=0))
    print()
    print("monthly switching, 12 trades/yr:", score(demo, trades_per_year=12, switched=True))
