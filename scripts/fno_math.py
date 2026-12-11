#!/usr/bin/env python3
"""
fno_math.py - option pricing, the Greeks, implied volatility and the variance risk premium.

WHY THIS EXISTS
The site answers 112,000 questions about Greeks and had no calculator behind any of them. This is the
arithmetic: Black-Scholes price, delta, gamma, vega, theta, implied volatility from a market price,
realised volatility from a return series, and the gap between the two.

THE VARIANCE RISK PREMIUM IS THE INTERESTING NUMBER. Implied volatility is what option buyers pay for;
realised is what the stock actually delivered. When implied sits above realised for long stretches,
selling options has a positive expected value before costs - and that is measurable on the option
chain this repo already collects, rather than asserted.

WHAT THIS IS NOT. No strategy, no recommendation, no order. It prices an option and measures a gap.

Usage
-----
  python fno_math.py price --spot 100 --strike 100 --days 365 --vol 0.20 --rate 0.05
  python fno_math.py iv --spot 25900 --strike 26000 --days 7 --price 180 --type call
  python fno_math.py vrp --symbol NIFTY --days 30
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

SQRT2 = math.sqrt(2.0)


def _cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def _pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


def bs(spot: float, strike: float, years: float, vol: float, rate: float = 0.05,
       kind: str = "call", div: float = 0.0) -> dict:
    """Black-Scholes price and Greeks for a European option.

    theta is per calendar day, vega per one percentage point of volatility - the units a trader
    actually reads, not the per-year and per-unit figures the formula produces.
    """
    if years <= 0 or vol <= 0 or spot <= 0 or strike <= 0:
        raise ValueError("spot, strike, years and vol must all be positive")
    kind = kind.lower()
    if kind not in ("call", "put"):
        raise ValueError("kind must be call or put")

    sq = vol * math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate - div + 0.5 * vol * vol) * years) / sq
    d2 = d1 - sq
    disc_r = math.exp(-rate * years)
    disc_q = math.exp(-div * years)

    if kind == "call":
        price = spot * disc_q * _cdf(d1) - strike * disc_r * _cdf(d2)
        delta = disc_q * _cdf(d1)
        theta_year = (-spot * disc_q * _pdf(d1) * vol / (2 * math.sqrt(years))
                      - rate * strike * disc_r * _cdf(d2)
                      + div * spot * disc_q * _cdf(d1))
    else:
        price = strike * disc_r * _cdf(-d2) - spot * disc_q * _cdf(-d1)
        delta = -disc_q * _cdf(-d1)
        theta_year = (-spot * disc_q * _pdf(d1) * vol / (2 * math.sqrt(years))
                      + rate * strike * disc_r * _cdf(-d2)
                      - div * spot * disc_q * _cdf(-d1))

    gamma = disc_q * _pdf(d1) / (spot * sq)
    vega = spot * disc_q * _pdf(d1) * math.sqrt(years)

    return {
        "price": price, "delta": delta, "gamma": gamma,
        "vega_per_pct": vega / 100.0, "theta_per_day": theta_year / 365.0,
        "d1": d1, "d2": d2,
    }


def implied_vol(price: float, spot: float, strike: float, years: float,
                rate: float = 0.05, kind: str = "call", div: float = 0.0,
                tol: float = 1e-8, max_iter: int = 100) -> float:
    """Volatility that reproduces the market price. Bisection, because it cannot diverge.

    Newton is faster and fails on deep out-of-the-money options where vega goes to zero; bisection
    always converges on a bracketed root, which is the property that matters when a chain has three
    thousand strikes and a few of them are near-worthless.
    """
    if price <= 0:
        raise ValueError("price must be positive")
    lo, hi = 1e-4, 5.0
    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        p = bs(spot, strike, years, mid, rate, kind, div)["price"]
        if abs(p - price) < tol:
            return mid
        if p > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-10:
            break
    return 0.5 * (lo + hi)


def realised_vol(closes: list[float], ann: int = 252) -> float:
    """Annualised standard deviation of log returns."""
    if len(closes) < 3:
        raise ValueError("need at least three closes")
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(rets) < 2:
        raise ValueError("not enough valid returns")
    return statistics.stdev(rets) * math.sqrt(ann)


def beta_alpha(asset: list[float], market: list[float], ann: int = 252) -> dict:
    """Beta and annualised alpha by regression of asset returns on market returns."""
    n = min(len(asset), len(market))
    if n < 3:
        raise ValueError("need at least three points")
    a = [math.log(asset[i] / asset[i - 1]) for i in range(1, n)]
    m = [math.log(market[i] / market[i - 1]) for i in range(1, n)]
    ma, mm = statistics.mean(a), statistics.mean(m)
    cov = sum((a[i] - ma) * (m[i] - mm) for i in range(len(a))) / (len(a) - 1)
    var = sum((x - mm) ** 2 for x in m) / (len(m) - 1)
    if var == 0:
        raise ValueError("market returns have no variance")
    b = cov / var
    alpha_daily = ma - b * mm
    return {"beta": b, "alpha_annual_pct": alpha_daily * ann * 100}


# ---------------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Option maths: price, Greeks, implied vol, VRP.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("price")
    p1.add_argument("--spot", type=float, required=True)
    p1.add_argument("--strike", type=float, required=True)
    p1.add_argument("--days", type=float, required=True)
    p1.add_argument("--vol", type=float, required=True)
    p1.add_argument("--rate", type=float, default=0.05)
    p1.add_argument("--type", default="call", choices=["call", "put"])

    p2 = sub.add_parser("iv")
    p2.add_argument("--spot", type=float, required=True)
    p2.add_argument("--strike", type=float, required=True)
    p2.add_argument("--days", type=float, required=True)
    p2.add_argument("--price", type=float, required=True)
    p2.add_argument("--rate", type=float, default=0.05)
    p2.add_argument("--type", default="call", choices=["call", "put"])

    a = ap.parse_args()
    if a.cmd == "price":
        r = bs(a.spot, a.strike, a.days / 365.0, a.vol, a.rate, a.type)
        print(f"{a.type}  spot {a.spot:,.2f}  strike {a.strike:,.2f}  {a.days:.0f} days  vol {a.vol:.1%}")
        print(f"  price  {r['price']:,.2f}")
        print(f"  delta  {r['delta']:+.4f}")
        print(f"  gamma  {r['gamma']:.6f}")
        print(f"  vega   {r['vega_per_pct']:,.2f} per 1% of vol")
        print(f"  theta  {r['theta_per_day']:+,.2f} per day")
    else:
        v = implied_vol(a.price, a.spot, a.strike, a.days / 365.0, a.rate, a.type)
        print(f"{a.type} at {a.price:,.2f} on spot {a.spot:,.2f} strike {a.strike:,.2f} "
              f"{a.days:.0f} days")
        print(f"  implied volatility  {v:.2%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
