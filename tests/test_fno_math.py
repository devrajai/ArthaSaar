#!/usr/bin/env python3
"""Tests for fno_math.py. Run: python tests/test_fno_math.py"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import fno_math as fm  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  -> " + detail) if detail and not cond else ""))


def test_textbook_price():
    """An at-the-money call, one year, 20% vol, 5% rate. Known value is about 10.45."""
    r = fm.bs(100, 100, 1.0, 0.20, 0.05)
    check("ATM call prices near 10.45", abs(r["price"] - 10.4506) < 0.01, f"got {r['price']:.4f}")
    check("ATM call delta near 0.637", abs(r["delta"] - 0.6368) < 0.002, f"got {r['delta']:.4f}")
    check("ATM call gamma near 0.0188", abs(r["gamma"] - 0.018762) < 0.0005, f"got {r['gamma']:.6f}")


def test_put_call_parity():
    """C - P = S - K e^(-rT). A pricing error in either leg breaks this exactly."""
    S, K, T, v, r = 100.0, 105.0, 0.5, 0.25, 0.06
    c = fm.bs(S, K, T, v, r, "call")["price"]
    p = fm.bs(S, K, T, v, r, "put")["price"]
    lhs = c - p
    rhs = S - K * math.exp(-r * T)
    check("put-call parity holds", abs(lhs - rhs) < 1e-9, f"{lhs:.10f} vs {rhs:.10f}")


def test_delta_is_the_derivative():
    """Delta must match a finite difference of the price in spot."""
    S, K, T, v, r = 100.0, 100.0, 0.5, 0.25, 0.05
    h = 0.01
    up = fm.bs(S + h, K, T, v, r)["price"]
    dn = fm.bs(S - h, K, T, v, r)["price"]
    numeric = (up - dn) / (2 * h)
    analytic = fm.bs(S, K, T, v, r)["delta"]
    check("delta matches the numeric derivative", abs(numeric - analytic) < 1e-4,
          f"{numeric:.6f} vs {analytic:.6f}")


def test_gamma_is_the_second_derivative():
    S, K, T, v, r = 100.0, 100.0, 0.5, 0.25, 0.05
    h = 0.5
    p0 = fm.bs(S, K, T, v, r)["price"]
    pup = fm.bs(S + h, K, T, v, r)["price"]
    pdn = fm.bs(S - h, K, T, v, r)["price"]
    numeric = (pup - 2 * p0 + pdn) / (h * h)
    analytic = fm.bs(S, K, T, v, r)["gamma"]
    check("gamma matches the second derivative", abs(numeric - analytic) < 1e-5,
          f"{numeric:.8f} vs {analytic:.8f}")


def test_vega_is_the_vol_derivative():
    S, K, T, r = 100.0, 100.0, 0.5, 0.05
    h = 0.001
    up = fm.bs(S, K, T, 0.25 + h, r)["price"]
    dn = fm.bs(S, K, T, 0.25 - h, r)["price"]
    numeric_per_unit = (up - dn) / (2 * h)
    analytic_per_pct = fm.bs(S, K, T, 0.25, r)["vega_per_pct"]
    check("vega matches the numeric derivative", abs(numeric_per_unit / 100 - analytic_per_pct) < 1e-4,
          f"{numeric_per_unit / 100:.6f} vs {analytic_per_pct:.6f}")


def test_theta_is_the_time_derivative():
    S, K, v, r = 100.0, 100.0, 0.25, 0.05
    h = 1.0 / 365
    later = fm.bs(S, K, 0.5 - h, v, r)["price"]
    now = fm.bs(S, K, 0.5, v, r)["price"]
    numeric_per_day = (later - now)      # one day less to expiry
    analytic = fm.bs(S, K, 0.5, v, r)["theta_per_day"]
    check("theta matches the numeric derivative", abs(numeric_per_day - analytic) < 1e-3,
          f"{numeric_per_day:.6f} vs {analytic:.6f}")


def test_implied_vol_recovers_the_input():
    """Price an option at a known volatility, then ask the solver for it back."""
    for v in (0.12, 0.20, 0.35, 0.60):
        px = fm.bs(100, 100, 0.25, v, 0.05)["price"]
        got = fm.implied_vol(px, 100, 100, 0.25, 0.05)
        check(f"implied vol recovers {v:.0%}", abs(got - v) < 1e-4, f"got {got:.6f}")


def test_realised_vol_of_a_known_series():
    """A series with a constant 1% daily log return has zero volatility; alternating has some."""
    flat = [100 * math.exp(0.01 * i) for i in range(60)]
    check("a constant return series has near-zero vol", fm.realised_vol(flat) < 1e-6)
    alt = [100.0]
    for i in range(59):
        alt.append(alt[-1] * (1.01 if i % 2 == 0 else 0.99))
    rv = fm.realised_vol(alt)
    check("an alternating series has real volatility", 0.10 < rv < 0.25, f"got {rv:.3f}")


def test_beta_recovers_a_known_model():
    """Build an asset that is exactly 1.5x the market plus a constant, and ask for beta."""
    import random
    rng = random.Random(5)
    m = [100.0]
    for _ in range(300):
        m.append(m[-1] * math.exp(rng.gauss(0, 0.01)))
    a = [100.0]
    for i in range(1, len(m)):
        rm = math.log(m[i] / m[i - 1])
        a.append(a[-1] * math.exp(1.5 * rm + 0.0002))
    r = fm.beta_alpha(a, m)
    check("beta recovers 1.5", abs(r["beta"] - 1.5) < 0.05, f"got {r['beta']:.4f}")


def test_bad_inputs_rejected():
    for args in [(0, 100, 1, 0.2), (100, 0, 1, 0.2), (100, 100, 0, 0.2), (100, 100, 1, 0)]:
        try:
            fm.bs(*args)
            ok = False
        except ValueError:
            ok = True
        check(f"rejects {args}", ok)
    try:
        fm.implied_vol(0, 100, 100, 1)
        ok = False
    except ValueError:
        ok = True
    check("rejects a zero price for implied vol", ok)


def test_no_recommendation_wording():
    src = Path(fm.__file__).read_text(encoding="utf-8").lower()
    bad = ["you should buy", "you should sell", "we recommend", "guaranteed", "sure profit"]
    found = [b for b in bad if b in src]
    check("the source carries no recommendation wording", not found, str(found))


if __name__ == "__main__":
    print("fno_math tests\n")
    for fn in [test_textbook_price, test_put_call_parity, test_delta_is_the_derivative,
               test_gamma_is_the_second_derivative, test_vega_is_the_vol_derivative,
               test_theta_is_the_time_derivative, test_implied_vol_recovers_the_input,
               test_realised_vol_of_a_known_series, test_beta_recovers_a_known_model,
               test_bad_inputs_rejected, test_no_recommendation_wording]:
        try:
            fn()
        except Exception as e:
            check(fn.__name__, False, f"{type(e).__name__}: {e}")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
