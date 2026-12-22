#!/usr/bin/env python3
"""build_pf_risk.py - Portfolio X-Ray ke liye risk numbers.

KYUN. Portfolio page aaj sirf holdings ka weight aur value dikhata hai. Wo sawaal jo har
portfolio mein poochha jata hai - "mere paas asli mein kitne alag-alag bets hain?" - uska jawab
weights se nahi, correlation se aata hai. 10 stocks jo ek saath hilte hain wo 10 bets nahi hain.

KYA BANATA HAI. docs/pf_risk.json:
  symbols  per stock: sector, beta vs Nifty, vol, Mar-2020 drawdown, 2022 drawdown, 1y return
  corr     ~250 liquid stocks ka daily-return correlation matrix (compact, rounded)

SAAF BAAT. Beta aur correlation past se hain. Ek portfolio jo 2020 mein -40% girta tha, aaj bhi
wahi gir sakta hai - par yeh guarantee nahi hai, kyunki aaj ka portfolio 2020 wala portfolio nahi
hai. Mar-2020 ka number us hafte ka asli move hai, koi simulation nahi.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
ARCH = Path("data/stock_history")
OUT = DOCS / "pf_risk.json"

MAX_CORR = 250          # matrix is N x N, so this is the size cap
MIN_SESSIONS = 400      # kam se kam itna history ho to beta nikale


def load(sym):
    import pandas as pd
    f = ARCH / (sym + "_NS.parquet")
    if not f.exists():
        return None
    try:
        df = pd.read_parquet(f, columns=["date", "close"]).dropna()
    except Exception:
        return None
    if len(df) < MIN_SESSIONS:
        return None
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date").reset_index(drop=True)


def bench_series():
    """Nifty weekly closes se daily-ish benchmark. Beta ke liye weekly theek hai."""
    try:
        ch = json.loads((DOCS / "charts.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    for it in ch.get("indices", []):
        if (it.get("symbol") or "").strip().lower() == "nifty index":
            return [(p[0], float(p[1])) for p in it.get("series") or []]
    return None


def window_return(df, start, end):
    """start..end ke beech pehla aur aakhri close."""
    d = df[(df["date"] >= start) & (df["date"] <= end)]
    if len(d) < 2:
        return None
    a, b = float(d["close"].iloc[0]), float(d["close"].iloc[-1])
    return (b / a - 1) * 100 if a else None


def main() -> int:
    import pandas as pd

    try:
        st = json.loads((DOCS / "stocks.json").read_text(encoding="utf-8")).get("stocks") or {}
    except Exception:
        print("pf_risk: no stocks.json")
        return 0

    meta = {}
    for _k, v in st.items():
        s = v.get("symbol")
        if s:
            meta[s] = {"sector": v.get("sector") or "", "name": v.get("name") or s}

    # CORRELATION UNIVERSE = charts.json ke 250 stocks.
    #
    # Pehle main screener ke "turnover" par sort kar raha tha - par screener.json mein wo field
    # hai hi nahi, isliye sort chup-chaap fail hokar alphabetical ho gaya aur 450 ke cap par sirf
    # A-M ke symbols bache. TCS aur INFY tak file mein nahi the. Ab matrix un 250 symbols ka hai
    # jo site pehle se liquid maanti hai, aur per-symbol stats SAARE 2,252 ka banta hai.
    # ASLI LIQUIDITY, ASLI TRADED VALUE SE.
    #
    # charts.json ke 250 "stocks" liquid nahi hain - MELSTAR, TIKONA, HMT, EDUCOMP. Wo koi
    # turnover-ranked list nahi hai. Aur stocks.json mein market cap field hai hi nahi.
    # delivery_adjusted.parquet mein traded_qty aur close dono hain, isliye pichhle 60 session
    # ka median traded value nikaal kar top 250 chunte hain - wahi stocks jinke returns par
    # correlation ka matlab banta hai.
    corr_universe = []
    try:
        import pandas as pd
        dv = pd.read_parquet("data/nse/delivery_adjusted.parquet",
                             columns=["date", "symbol", "close", "traded_qty"])
        dv = dv.dropna(subset=["close", "traded_qty"])
        dv["date"] = pd.to_datetime(dv["date"])
        cut = dv["date"].max() - pd.Timedelta(days=90)
        dv = dv[dv["date"] >= cut]
        dv["value"] = dv["close"] * dv["traded_qty"]
        rank = dv.groupby("symbol")["value"].median().sort_values(ascending=False)
        corr_universe = [x for x in rank.index[:400] if x in meta][:250]
        print("  corr universe: %d symbols by median traded value" % len(corr_universe))
    except Exception as e:  # noqa: BLE001
        print("  corr universe fallback:", e)
        corr_universe = sorted(meta)[:250]
    order = list(meta)

    bench = bench_series()
    bdates = [d for d, _ in bench] if bench else []
    bcloses = [c for _, c in bench] if bench else []

    out = {}
    rets = {}          # daily returns for the correlation matrix
    done = 0
    for sym in order:
        df = load(sym)
        if df is None:
            continue
        done += 1
        c = df["close"].to_numpy("float64")
        d = df["date"]

        # beta vs Nifty on weekly-aligned dates
        beta = None
        if bench:
            pairs = []
            bmap = dict(zip(bdates, bcloses))
            prev_b = None
            for i in range(1, len(df)):
                key = d.iloc[i].date().isoformat()
                if key in bmap:
                    b = bmap[key]
                    if prev_b:
                        pairs.append(((c[i] / c[i - 1] - 1), (b / prev_b - 1)))
                    prev_b = b
            if len(pairs) > 30:
                sx = [p[0] for p in pairs]
                sy = [p[1] for p in pairs]
                mx, my = statistics.fmean(sx), statistics.fmean(sy)
                cov = sum((a - mx) * (b - my) for a, b in pairs) / len(pairs)
                # b yahan tuple hai, scalar nahi - (b - my) TypeError deta tha
                var = sum((by - my) ** 2 for _, by in pairs) / len(pairs)
                beta = round(cov / var, 2) if var else None

        r = c[1:] / c[:-1] - 1
        vol = round(float(r.std()) * math.sqrt(252) * 100, 1) if len(r) > 30 else None

        out[sym] = {
            "sector": meta[sym]["sector"],
            "beta": beta,
            "vol": vol,
            "dd2020": None if (window_return(df, "2020-02-01", "2020-03-31") is None)
            else round(window_return(df, "2020-02-01", "2020-03-31"), 1),
            "dd2022": None if (window_return(df, "2022-01-01", "2022-06-30") is None)
            else round(window_return(df, "2022-01-01", "2022-06-30"), 1),
            "r1y": None if (window_return(df, "2025-12-22", "2026-12-21") is None)
            else round(window_return(df, "2025-12-22", "2026-12-21"), 1),
        }
        if sym in corr_universe and len(r) >= 120:
            rets[sym] = r[-120:]

    # ---- correlation matrix on the last 120 sessions
    syms = [s for s in corr_universe if s in rets][:MAX_CORR]
    n = len(syms)
    mat = [[0.0] * n for _ in range(n)]
    if n > 1:
        import numpy as np
        m = min(len(rets[s]) for s in syms)
        X = np.array([rets[s][-m:] for s in syms])
        X = X - X.mean(axis=1, keepdims=True)
        sd = X.std(axis=1, keepdims=True)
        sd[sd == 0] = 1
        Z = X / sd
        C = (Z @ Z.T) / m
        mat = [[round(float(C[i][j]), 3) for j in range(n)] for i in range(n)]

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(out),
        "symbols": out,
        "corr": {"symbols": syms, "matrix": mat, "sessions": 120},
        "note": ("Beta Nifty ke against hai. dd2020 Feb-Mar 2020 ka asli move hai, simulation "
                 "nahi. Correlation pichhle 120 session ke daily returns se. Yeh past hai - ek "
                 "portfolio jo pehle aise girta tha, aage bhi gir sakta hai, par guarantee nahi."),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("pf_risk: %d symbols, corr %dx%d, %.0f KB"
          % (len(out), n, n, OUT.stat().st_size / 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
