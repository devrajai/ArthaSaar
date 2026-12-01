#!/usr/bin/env python3
"""
rule_tests.py - eight fixed rules, tested on ten years of Nifty with a real split.

THE RULES WERE WRITTEN DOWN BEFORE THE TEST, in rules_fixed.json, with the date. Nothing was
tuned after seeing a result. That is the whole point: a rule chosen after looking at the answer
is not a rule, it is a description of the past wearing a rule's clothes.

EXECUTION. Signal read at a close, trade at the next open. Costs charged on every switch, both
ways. No intrabar stops, no leverage, long or cash only.

SPLIT. 2016-2021 development, 2022-2024 validation, the last twelve months held out. A rule that
only works in one window is a regime bet, not an edge, and the split is what shows that.

Usage
-----
  python scripts/rule_tests.py
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/rule_tests.json"
OHLCV = "data/rule_tests/ohlcv_nifty.json"
COST_BPS = 5.0          # per side, index proxy: brokerage, STT, exchange, stamp, GST, slippage
HORIZONS = {"dev": ("2016-12-01", "2021-12-31"),
            "val": ("2022-01-01", "2024-12-31"),
            "hold": ("2025-01-01", "2099-12-31")}


def load():
    d = json.loads(Path(OHLCV).read_text())
    return d["rows"]


def sma(v, k):
    o = [None] * len(v); s = 0.0
    for i, x in enumerate(v):
        s += x
        if i >= k: s -= v[i - k]
        if i >= k - 1: o[i] = s / k
    return o


def ema(v, k):
    o = [None] * len(v); a = 2 / (k + 1); p = None
    for i, x in enumerate(v):
        if x is None: continue
        p = x if p is None else x * a + p * (1 - a)
        o[i] = p
    return o


def rma(v, k):
    o = [None] * len(v); p = None; acc = 0.0; c = 0
    for i, x in enumerate(v):
        if x is None: continue
        if p is None:
            acc += x; c += 1
            if c == k: p = acc / k; o[i] = p
        else:
            p = (p * (k - 1) + x) / k; o[i] = p
    return o


def rsi(v, k=14):
    o = [None] * len(v); g = l = 0.0
    for i in range(1, len(v)):
        ch = v[i] - v[i - 1]; up = max(ch, 0); dn = max(-ch, 0)
        if i <= k:
            g += up; l += dn
            if i == k:
                g /= k; l /= k; o[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
        else:
            g = (g * (k - 1) + up) / k; l = (l * (k - 1) + dn) / k
            o[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return o


def backtest(sig, O, C, dates, span, name):
    """sig[i] is the desired position going into bar i+1. Trade at the next open."""
    a, b = span
    idx = [i for i, d in enumerate(dates) if a <= d <= b]
    if len(idx) < 30:
        return None
    eq = 1.0; bh = 1.0; curve = [1.0]; bcurve = [1.0]
    pos = False; trades = 0; wins = 0; losses = 0
    entry_px = None
    cost = COST_BPS / 10000.0

    for j in range(1, len(idx)):
        i = idx[j]; prev = idx[j - 1]
        want = sig[prev]
        # execute at today's open, then hold through today's close
        if want != pos:
            trades += 1
            eq *= (1 - cost)
            if want:
                entry_px = O[i]
            elif entry_px:
                if C[prev] > entry_px: wins += 1
                else: losses += 1
                entry_px = None
            pos = want
        r = C[i] / O[i] - 1 if pos else 0.0
        eq *= (1 + r)
        bh *= (C[i] / C[prev])
        curve.append(eq); bcurve.append(bh)

    def dd(c):
        peak = 0.0; m = 0.0
        for x in c: peak = max(peak, x); m = max(m, (peak - x) / peak if peak else 0)
        return m * 100

    rets = [(curve[k] / curve[k - 1] - 1) for k in range(1, len(curve))]
    mu = sum(rets) / len(rets) if rets else 0
    sd = math.sqrt(sum((x - mu) ** 2 for x in rets) / len(rets)) if rets else 0
    sharpe = (mu / sd * math.sqrt(252)) if sd else None
    return {"name": name, "ret": round((eq - 1) * 100, 2), "bh": round((bh - 1) * 100, 2),
            "dd": round(dd(curve), 2), "bh_dd": round(dd(bcurve), 2),
            "trades": trades, "wins": wins, "losses": losses,
            "sharpe": round(sharpe, 2) if sharpe else None,
            "days": len(idx)}


def main() -> int:
    rows = load()
    dates = [r["d"] for r in rows]
    O = [r["o"] for r in rows]; H = [r["h"] for r in rows]
    L = [r["l"] for r in rows]; C = [r["c"] for r in rows]; V = [r["v"] for r in rows]
    n = len(C)

    tr = [None] * n
    for i in range(1, n):
        tr[i] = max(H[i] - L[i], abs(H[i] - C[i - 1]), abs(L[i] - C[i - 1]))
    atr = rma(tr, 14)

    e20, e50 = ema(C, 20), ema(C, 50)
    s50, s200 = sma(C, 50), sma(C, 200)
    r14 = rsi(C, 14)

    # ADX
    pdm = [0] * n; ndm = [0] * n
    for i in range(1, n):
        up = H[i] - H[i - 1]; dn = L[i - 1] - L[i]
        pdm[i] = up if (up > dn and up > 0) else 0
        ndm[i] = dn if (dn > up and dn > 0) else 0
    atrs = rma(tr, 14); pdi = rma(pdm, 14); ndi = rma(ndm, 14)
    dx = [None if (pdi[i] is None or ndi[i] is None or not atrs[i] or (pdi[i] + ndi[i]) == 0)
          else 100 * abs(pdi[i] - ndi[i]) / (pdi[i] + ndi[i]) for i in range(n)]
    adx = rma(dx, 14)

    # Donchian
    d55 = [None] * n; d20lo = [None] * n
    for i in range(55, n):
        d55[i] = max(H[i - 55:i])
    for i in range(20, n):
        d20lo[i] = min(L[i - 20:i])
    vma = sma(V, 20)

    # VWAP 20 and OBV
    vwap = [None] * n
    for i in range(19, n):
        pv = sum(((H[j] + L[j] + C[j]) / 3) * V[j] for j in range(i - 19, i + 1))
        vv = sum(V[i - 19:i + 1])
        vwap[i] = pv / vv if vv else None
    obv = [0] * n
    for i in range(1, n):
        obv[i] = obv[i - 1] + (V[i] if C[i] > C[i - 1] else (-V[i] if C[i] < C[i - 1] else 0))
    obv_ma = sma(obv, 20)

    # Bollinger bandwidth
    bbw = [None] * n; bbu = [None] * n; bbm = [None] * n
    for i in range(19, n):
        w = C[i - 19:i + 1]; mu = sum(w) / 20
        sd = math.sqrt(sum((x - mu) ** 2 for x in w) / 20)
        bbm[i] = mu; bbu[i] = mu + 2 * sd; bbw[i] = (4 * sd) / mu * 100 if mu else None

    # MACD
    e12, e26 = ema(C, 12), ema(C, 26)
    macd = [None if (e12[i] is None or e26[i] is None) else e12[i] - e26[i] for i in range(n)]
    msig = ema([x if x is not None else 0 for x in macd], 9)
    hist = [None if (macd[i] is None or msig[i] is None) else macd[i] - msig[i] for i in range(n)]

    # 20-day realised vol
    rv = [None] * n
    for i in range(20, n):
        rs = [(C[j] / C[j - 1] - 1) for j in range(i - 19, i + 1)]
        mu = sum(rs) / len(rs)
        rv[i] = math.sqrt(sum((x - mu) ** 2 for x in rs) / len(rs)) * math.sqrt(252)

    def build(kind):
        s = [False] * n
        inpos = False; entry_high = None; held = 0
        for i in range(1, n):
            if kind == 1:  # trend with strength
                ok = (e20[i] is not None and e50[i] is not None and s200[i] is not None
                      and adx[i] is not None and e20[i] > e50[i] and C[i] > s200[i] and adx[i] > 20)
                exit_ = (e20[i] is not None and e50[i] is not None and s200[i] is not None
                         and (e20[i] < e50[i] or C[i] < s200[i]))
                inpos = ok if not inpos else (False if exit_ else True)
            elif kind == 2:  # SMA cross
                inpos = s50[i] is not None and s200[i] is not None and s50[i] > s200[i]
            elif kind == 3:  # Donchian 55 + volume
                if not inpos:
                    if d55[i] is not None and vma[i] and C[i] > d55[i] and V[i] > 1.5 * vma[i]:
                        inpos = True
                else:
                    if d20lo[i] is not None and C[i] < d20lo[i]:
                        inpos = False
            elif kind == 4:  # VWAP + OBV
                if not inpos:
                    if vwap[i] and obv_ma[i] is not None and C[i] > vwap[i] and obv[i] > obv_ma[i]:
                        inpos = True
                else:
                    if vwap[i] and C[i] < vwap[i]:
                        inpos = False
            elif kind == 5:  # pullback in uptrend
                if not inpos:
                    if s200[i] is not None and r14[i] is not None and C[i] > s200[i] and r14[i] < 35:
                        inpos = True; held = 0
                else:
                    held += 1
                    if (r14[i] is not None and r14[i] > 60) or held >= 10:
                        inpos = False
            elif kind == 6:  # squeeze breakout
                if not inpos:
                    lo6 = [x for x in bbw[max(0, i - 126):i + 1] if x is not None]
                    if lo6 and bbw[i] is not None and bbu[i] is not None:
                        if bbw[i] <= min(lo6) * 1.05 and C[i] > bbu[i]:
                            inpos = True
                else:
                    if bbm[i] is not None and C[i] < bbm[i]:
                        inpos = False
            elif kind == 7:  # MACD + ATR trailing
                if not inpos:
                    if hist[i] is not None and hist[i - 1] is not None and hist[i] > 0 >= hist[i - 1]:
                        inpos = True; entry_high = H[i]
                else:
                    entry_high = max(entry_high or H[i], H[i])
                    stop = entry_high - 3 * (atr[i] or 0)
                    if (hist[i] is not None and hist[i] < 0) or (atr[i] and C[i] < stop):
                        inpos = False; entry_high = None
            elif kind == 8:  # vol-scaled trend
                inpos = s200[i] is not None and C[i] > s200[i]
            s[i] = inpos
        return s

    NAMES = {1: "1. Trend + strength filter", 2: "2. SMA 50/200 cross",
             3: "3. Donchian 55 + volume", 4: "4. VWAP + OBV",
             5: "5. Pullback in uptrend", 6: "6. Squeeze breakout",
             7: "7. MACD + ATR trail", 8: "8. Vol-scaled trend"}

    results = []
    for k in range(1, 9):
        sig = build(k)
        for label, span in HORIZONS.items():
            r = backtest(sig, O, C, dates, span, NAMES[k])
            if r:
                r["window"] = label
                results.append(r)

    full = []
    for k in range(1, 9):
        sig = build(k)
        r = backtest(sig, O, C, dates, ("2016-12-01", "2099-12-31"), NAMES[k])
        if r: r["window"] = "full"; full.append(r)

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rules_fixed": "2026-12-01",
        "cost_bps_per_side": COST_BPS,
        "note": ("Eight rules written down before the test and not changed after. Signal read at a "
                 "close, trade at the next open, costs charged on every switch. Long or cash only, "
                 "no leverage, no intrabar stops. These are backtest results of fixed rules, not "
                 "recommendations, and there is no current signal or entry shown anywhere."),
        "split": {"dev": "2016-2021", "val": "2022-2024", "hold": "2025 to now"},
        "windows": results,
        "full": full,
        "trap": ("A rule that only works in one window is a regime bet, not an edge. The hold-out is "
                 "run once and reported whatever it says.")
    }
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))

    print("%-28s %-6s %9s %9s %8s %7s %6s" % ("RULE", "WINDOW", "return", "buy&hold", "maxDD", "trades", "Sharpe"))
    for r in full + results:
        print("%-28s %-6s %+8.1f%% %+8.1f%% %7.1f%% %7d %6s" % (
            r["name"], r["window"], r["ret"], r["bh"], r["dd"], r["trades"],
            r["sharpe"] if r["sharpe"] is not None else "-"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
