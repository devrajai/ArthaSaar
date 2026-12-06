#!/usr/bin/env python3
"""
quant_math.py - sixteen deterministic calculators for Vidhi AI.

WHY THIS EXISTS
A language model asked "what is the lot cost at 6.65" will produce a confident wrong number. Every
formula here computes instead of guessing: the answer is arithmetic, reproducible, and cannot drift.

Each function is checked against the worked example printed with it in the source list, so a change
that breaks the maths fails the test rather than shipping.

Usage
-----
  python scripts/quant_math.py            # run the 16 self-tests
  python scripts/quant_math.py --json     # print a machine-readable table
"""

from __future__ import annotations

import json
import math
import sys

TRADING_DAYS = 252
RISK_FREE = 6.11     # India 91-day T-bill, December 2026
GSEC_10Y = 7.30      # 10-year Government of India bond


# ---------------------------------------------------------------- 1. options and volatility

def expected_move(spot: float, vix: float, sessions: int = 1) -> dict:
    """India VIX is annualised; divide by sqrt(252) for one session, scale by sqrt(n) for more."""
    one_day_pct = vix / math.sqrt(TRADING_DAYS)
    pct = one_day_pct * math.sqrt(sessions)
    return {"pct": pct, "points": spot * pct / 100}


def straddle_move(call: float, put: float, factor: float = 0.85) -> float:
    """The swing the option market is pricing, at 85% of the ATM straddle."""
    return (call + put) * factor


def futures_basis(fut: float, spot: float, days: int) -> float:
    """Annualised cost of carry, in per cent."""
    return (fut - spot) / spot * (365 / days) * 100


def put_call_parity(spot: float, strike: float, rate_pct: float, days: int) -> float:
    """C - P for the same strike. Positive because the strike earns interest."""
    t = days / 365
    return spot - strike * math.exp(-(rate_pct / 100) * t)


# ---------------------------------------------------------------- 2. risk and survival

def position_size(capital: float, risk_pct: float, entry: float, stop: float) -> dict:
    """Shares to buy so a stop-out costs only the planned slice of the account."""
    per_share = abs(entry - stop)
    if per_share <= 0:
        return {"shares": 0, "risk_amount": 0}
    risk_amount = capital * risk_pct / 100
    return {"shares": int(risk_amount / per_share), "risk_amount": risk_amount,
            "per_share": per_share}


def expectancy(win_rate: float, avg_win: float, avg_loss: float) -> float:
    """Average rupees per trade. win_rate as a percentage."""
    w = win_rate / 100
    return w * avg_win - (1 - w) * avg_loss


def kelly(win_rate: float, payoff_ratio: float) -> dict:
    """Full Kelly, and the half-Kelly most institutions actually use."""
    w = win_rate / 100
    full = w - (1 - w) / payoff_ratio
    return {"full_pct": full * 100, "half_pct": full * 100 / 2}


def recovery_needed(drawdown_pct: float) -> float:
    """Gain required to get back to even, in per cent."""
    d = abs(drawdown_pct) / 100
    return (1 / (1 - d) - 1) * 100 if d < 1 else float("inf")


# ---------------------------------------------------------------- 3. backtest proof

def sharpe(annual_return: float, vol: float, rf: float = RISK_FREE) -> float:
    return (annual_return - rf) / vol if vol else 0.0


def sortino(annual_return: float, downside_vol: float, rf: float = RISK_FREE) -> float:
    return (annual_return - rf) / downside_vol if downside_vol else 0.0


def calmar(cagr: float, max_drawdown: float) -> float:
    return cagr / abs(max_drawdown) if max_drawdown else 0.0


def profit_factor(gross_wins: float, gross_losses: float) -> float:
    return gross_wins / gross_losses if gross_losses else float("inf")


def t_stat(mean_excess: float, stdev: float, n: int) -> float:
    """One-sample t against a zero excess return. Below 1.96 in absolute value is noise."""
    if stdev <= 0 or n < 2:
        return 0.0
    return mean_excess / (stdev / math.sqrt(n))


# ---------------------------------------------------------------- 4. market and valuation

def delivery_spike(today: float, avg20: float) -> float:
    return today / avg20 if avg20 else 0.0


def atr_stop(entry: float, atr: float, k: float = 2.0) -> float:
    return entry - k * atr


def earnings_yield(pe: float) -> float:
    return 100 / pe if pe else 0.0


def earnings_yield_spread(pe: float, gsec: float = GSEC_10Y) -> float:
    return earnings_yield(pe) - gsec


def cagr(start: float, end: float, years: float) -> float:
    if start <= 0 or years <= 0:
        return 0.0
    return ((end / start) ** (1 / years) - 1) * 100


def sip_future_value(monthly: float, annual_pct: float, years: int) -> float:
    """Annuity due: each instalment compounds one extra period because it is paid at the start."""
    i = annual_pct / 100 / 12
    n = years * 12
    if i == 0:
        return monthly * n
    return monthly * ((math.pow(1 + i, n) - 1) / i) * (1 + i)


# ---------------------------------------------------------------- self-test

CASES = [
    ("expected move, 1 day", lambda: expected_move(25300, 14.0, 1)["points"], 223.0, 1.0),
    ("expected move, 5 days", lambda: expected_move(25300, 14.0, 5)["points"], 499.0, 1.0),
    ("straddle move", lambda: straddle_move(180, 170), 297.5, 0.01),
    ("futures basis", lambda: futures_basis(25410, 25300, 15), 10.58, 0.01),
    ("put-call parity", lambda: put_call_parity(25300, 25300, 6.11, 15), 63.45, 0.05),
    ("position size", lambda: position_size(500000, 1, 1000, 960)["shares"], 125, 0),
    ("expectancy", lambda: expectancy(45, 12000, 6000), 2100, 1),
    ("kelly full", lambda: kelly(45, 2.0)["full_pct"], 17.5, 0.01),
    ("kelly half", lambda: kelly(45, 2.0)["half_pct"], 8.75, 0.01),
    ("recovery from -50%", lambda: recovery_needed(-50), 100.0, 0.01),
    ("recovery from -75%", lambda: recovery_needed(-75), 300.0, 0.01),
    ("sharpe", lambda: sharpe(18.0, 14.0), 0.85, 0.01),
    ("sortino", lambda: sortino(18.0, 9.0), 1.32, 0.01),
    ("calmar", lambda: calmar(18, 12), 1.50, 0.01),
    ("profit factor", lambda: profit_factor(450000, 225000), 2.00, 0.01),
    ("t-stat (noise)", lambda: t_stat(0.08, 3.5, 189), 0.31, 0.02),
    ("delivery spike", lambda: delivery_spike(1800000, 600000), 3.0, 0.01),
    ("ATR stop", lambda: atr_stop(1000, 24, 2), 952.0, 0.01),
    ("earnings yield", lambda: earnings_yield(22.0), 4.55, 0.01),
    ("earnings yield spread", lambda: earnings_yield_spread(22.0), -2.75, 0.01),
    ("CAGR", lambda: cagr(100000, 250000, 5), 20.11, 0.02),
    ("SIP future value", lambda: sip_future_value(10000, 12, 10), 2323391, 400),
]


def main() -> int:
    if "--json" in sys.argv:
        rows = []
        for name, fn, want, tol in CASES:
            got = fn()
            rows.append({"case": name, "want": want, "got": round(got, 4),
                         "ok": abs(got - want) <= tol})
        print(json.dumps(rows, indent=1))
        return 0

    fails = 0
    for name, fn, want, tol in CASES:
        try:
            got = fn()
        except Exception as e:
            print(f"  FAIL  {name:<26} threw {type(e).__name__}")
            fails += 1
            continue
        ok = abs(got - want) <= tol
        if not ok:
            fails += 1
        print(f"  {'ok  ' if ok else 'FAIL'}  {name:<26} {got:>14,.2f}  (expected {want:,.2f})")

    print(f"\n{len(CASES) - fails} of {len(CASES)} formulas match their worked example")
    if fails:
        print("A mismatch means the arithmetic changed. Fix before shipping.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
