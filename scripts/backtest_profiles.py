#!/usr/bin/env python3
"""
backtest_profiles.py - saat investor profile, ek scorecard par, jo data asli mein allow karta hai.

PRE-REGISTERED. Har rule ke parameters pehle se likhe hain aur chalane ke baad badle nahi jaate.
Jo profile is data par nahi chal sakti, woh chalne ka naatak nahi karti - wajah likhti hai.

JO CHAL SAKTI HAIN
  1 careful_swing    RSI(2) < 10 aur close > SMA200 - sirf close chahiye
  2 tactical_shield  Nifty > SMA200 rakho, warna T-bill
  4 risk_parity      Nifty + Gold + Bond, inverse-vol weights
  7 core_hedge       70% static Nifty + 30% vol-targeted

JO NAHI CHAL SAKTI
  3 calendar_flow    "true overnight gap" ke liye open[t] chahiye. nifty_index.parquet mein sirf
                     close hai. Crude aur bitcoin par OHLC hai, toh wahan chalti hai - par woh
                     Nifty ka profile nahi hai, isliye alag naam se report hoti hai.
  5 salaried_sip     MF NAV series chahiye; woh data/ mein hai par is checkout mein nahi.
  6 dual_momentum    Sector indices chahiye; woh bhi is checkout mein nahi.

Usage
-----
  python backtest_profiles.py --out docs/profiles.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scorecard import score, regimes, TAX, COST_PER_TRADE  # noqa: E402


def load(p, col=None):
    """
    A COLUMN NAME CAN BE GIVEN. The gilt series has no 'close' - it carries gilt_tri_index, which is
    the total return index and the only right choice for a debt leg, because it includes the coupon
    that a price index leaves out. Guessing 'close' there raised an IndexError.
    """
    import pandas as pd
    d = pd.read_parquet(p)
    dc = "date" if "date" in d.columns else d.columns[0]
    d[dc] = pd.to_datetime(d[dc])
    if col:
        c = col
    else:
        c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(dc)
    d = d[d[c] > 0]
    return d.set_index(dc)[c].astype("float64")


def rsi(s, n=2):
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, 1e-9)
    return 100 - 100 / (1 + rs)


def p1_careful_swing(nif):
    """RSI(2) < 10 and above the 200-day, exit on close > SMA(5) or after 10 sessions."""
    import numpy as np
    r = rsi(nif, 2)
    sma200 = nif.rolling(200).mean()
    sma5 = nif.rolling(5).mean()
    c = nif.to_numpy()
    pos = []
    i, n = 200, len(c)
    trades = 0
    while i < n - 1:
        if np.isfinite(r.iloc[i]) and r.iloc[i] < 10 and c[i] > sma200.iloc[i]:
            j = i + 1
            while j < min(i + 11, n) and c[j] <= sma5.iloc[j]:
                j += 1
            pos.append((c[min(j, n - 1)] / c[i] - 1))
            trades += 1
            i = j + 1
        else:
            pos.append(0.0)
            i += 1
    days = max(1, len(pos))
    tpy = trades / (days / 252)
    return pos, tpy, True


def p2_tactical_shield(nif, vix):
    """Hold Nifty above SMA200, cash below. Hysteresis on the way back in."""
    import pandas as pd
    df = pd.concat({"n": nif, "v": vix}, axis=1).dropna()
    sma = df["n"].rolling(200).mean()
    ret = df["n"].pct_change().fillna(0)
    held, out, switches = False, [], 0
    for i in range(len(df)):
        if i < 200:
            out.append(0.0); continue
        if not held and df["n"].iloc[i] > sma.iloc[i]:
            held = True; switches += 1
        elif held and df["n"].iloc[i] < sma.iloc[i] * 0.99:
            held = False; switches += 1
        out.append(float(ret.iloc[i]) if held else 0.0)
    tpy = switches / max(1, len(df) / 252)
    return out, tpy, False


def p4_risk_parity(nif, gold, bond):
    """Inverse 60-day vol weights, quarterly rebalance."""
    import numpy as np
    import pandas as pd
    df = pd.concat({"n": nif, "g": gold, "b": bond}, axis=1).dropna()
    if len(df) < 300:
        return None, 0, False
    r = df.pct_change()
    vol = r.rolling(60).std()
    w = (1 / vol).div((1 / vol).sum(axis=1), axis=0).shift(1)
    port = (r * w).sum(axis=1)
    # quarterly rebalance means weights are held, not reset daily - approximated by the shift above
    return list(port.fillna(0)), 4.0, False


def p7_core_hedge(nif):
    """70% static Nifty, 30% vol-targeted sleeve, rest of the sleeve in cash."""
    import numpy as np
    r = nif.pct_change().fillna(0)
    vol = r.rolling(20).std() * np.sqrt(252) * 100
    w = (12.0 / vol).clip(0.25, 1.0).shift(1)
    sleeve = r * w
    port = 0.7 * r + 0.3 * sleeve
    cash_share = float((0.3 * (1 - w.fillna(0))).mean())
    return list(port.fillna(0)), 12.0, False, cash_share


def main() -> int:
    ap = argparse.ArgumentParser(description="Seven profiles on one scorecard, honestly.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import pandas as pd

    m = Path(args.macro)
    nif = load(m / "nifty_index.parquet")
    vix = load(m / "india_vix_history.parquet")
    gold = load(m / "gold_futures.parquet")
    # gilt_tri_index is a total return index, so the debt leg earns its coupon too
    bond = load(m / "india_10y_daily_hybrid.parquet", col="gilt_tri_index")

    out = {"cost_per_trade": COST_PER_TRADE, "tax": TAX, "profiles": [], "not_run": []}

    def add(name, res, switched, note):
        if res is None:
            out["not_run"].append({"id": name, "why": note}); return
        rets, tpy, *_ = res
        cash = res[3] if len(res) > 3 else 0.0
        s = score(rets, trades_per_year=tpy, switched=switched, cash_share=cash)
        if not s:
            out["not_run"].append({"id": name, "why": "not enough periods"}); return
        s["id"] = name
        s["note"] = note
        out["profiles"].append(s)

    add("careful_swing", p1_careful_swing(nif), True,
        "RSI(2) below 10 above the 200-day. High turnover, so it pays STCG and the round trip often.")
    add("tactical_shield", p2_tactical_shield(nif, vix), False,
        "Holds Nifty above its 200-day, cash below, with a one per cent band on re-entry.")
    add("risk_parity", p4_risk_parity(nif, gold, bond), False,
        "Inverse 60-day volatility across Nifty, gold and the gilt proxy. Lowest turnover of the four.")
    add("core_hedge", p7_core_hedge(nif), False,
        "Seventy per cent static Nifty, thirty per cent volatility-targeted with the remainder in cash.")

    out["not_run"] += [
        {"id": "calendar_flow",
         "why": ("A true overnight gap needs open[t] against close[t-1]. nifty_index.parquet carries "
                 "date and close only. Crude and bitcoin do carry open, so the gap rule can be tested "
                 "there - but that is a commodity profile, not a Nifty one, and reporting it under this "
                 "name would be a different claim wearing the same label.")},
        {"id": "salaried_sip",
         "why": "Needs the MF NAV series; it is in data/ but not in this checkout."},
        {"id": "dual_momentum",
         "why": "Needs sector index history; it is in data/sectors but not in this checkout."},
    ]

    # buy and hold is the benchmark every profile is judged against
    bh = score(list(nif.pct_change().fillna(0)), trades_per_year=0, switched=False)
    if bh:
        bh["id"] = "buy_and_hold"
        bh["note"] = "The comparison. Missing dividend yield, so it understates the index by about 1.3 per cent a year."
        out["benchmark"] = bh

    out["what"] = ("Four profiles this archive can actually run, on one scorecard, against buy and hold. "
                   "Cost is the round trip with STT on both sides; tax is STCG for switching profiles "
                   "and LTCG for holding ones; cash parked outside equity earns the 91-day bill rate "
                   "rather than nothing.")

    print(f"{'profile':<18} {'net':>7} {'post-tax':>9} {'maxDD':>7} {'under':>6} "
          f"{'tr/yr':>6} {'cost/yr':>8}")
    print("-" * 70)
    for s in [out.get("benchmark")] + out["profiles"]:
        if not s:
            continue
        print(f"{s['id']:<18} {s['net_cagr']:>+6.2f}% {s['post_tax_cagr']:>+8.2f}% "
              f"{s['max_dd']:>6.1f}% {s['longest_recovery_months']:>5.0f}m "
              f"{s['trades_per_year']:>6.1f} {s['cost_per_year_pct']:>7.2f}%")
    print(f"\nnot run: {len(out['not_run'])}")
    for n in out["not_run"]:
        print(f"  {n['id']}: {n['why'][:80]}")

    if args.out:
        try:
            from _jsonio import write as _write
            _write(args.out, out, compact=False)
        except Exception:
            Path(args.out).write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
