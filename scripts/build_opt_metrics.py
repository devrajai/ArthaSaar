#!/usr/bin/env python3
"""build_opt_metrics.py - IV rank, straddle VRP, aur worthless expiry.

DATA (Colab se, 2019-2026):
  data/fo/opt_daily_iv_straddle.parquet   3,69,202 rows - ATM IV, implied move, actual move,
                                          iv_rank_252d, straddle_seller_win
  data/fo/opt_worthless_expiry.parquet    17,871 rows  - har expiry, OI ka kitna hissa zero hua

TEEN PANEL
  IV        har index ka ATM IV, uska 252-din rank aur percentile, aur poori history
  VRP       straddle ka implied move vs asli move - option seller kitni baar jeeta, kitne point se
  Worthless expiry par OI ka kitna hissa zero par band hua - index aur saal ke hisaab se

SAAF BAAT. IV rank batata hai IV apni saal bhar ki range mein kahan hai - yeh nahi ki options
mehnge hain. Straddle ka implied vs actual ek average hai; usme spread bada hota hai, aur
average jeetna har trade ka jeetna nahi. Worthless % option LIKHNE wale ka jeet hai - kharidne
wale ke liye wahi number ulta hai.
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
IV_SRC = Path("data/fo/opt_daily_iv_straddle.parquet")
WORTH_SRC = Path("data/fo/opt_worthless_expiry.parquet")
OUT = DOCS / "opt_metrics.json"


def thin(vals, n=60):
    if len(vals) <= n:
        return vals
    step = len(vals) / n
    return [vals[int(i * step)] for i in range(n - 1)] + [vals[-1]]


def expiry_regime(df):
    """Hamara data kis expiry-cycle par bana hai - naapa hua, maana hua nahi.

    KYUN ZAROORI. Agar SEBI weekly expiry band karta hai to 8-saal ka max pain / PCR / OI walls
    series structurally badal jayega. Us waqt purana aur naya mila kar galat conclusion nikalna
    aasan hai. Isliye card par likhna chahiye ki data kis cycle ka hai.

    Aur measurement ne ek cheez khud bata di jo main maan nahi raha tha: NIFTY aur BANKNIFTY ka
    median expiry gap 28 DIN hai, 7 nahi. Yaani yeh data zyadatar MONTHLY expiry ka hai. Sirf
    MIDCPNIFTY (7 din) aur FINNIFTY (44% weekly) mein weekly hissa hai.
    """
    out = []
    idx = df[df["is_index"] == True]      # noqa: E712
    for sym, g in idx.groupby("symbol", sort=False):
        e = sorted(g["near_expiry"].dt.date.unique())
        if len(e) < 10:
            continue
        gaps = [(e[i + 1] - e[i]).days for i in range(len(e) - 1)]
        if not gaps:
            continue
        med = sorted(gaps)[len(gaps) // 2]
        weekly = sum(1 for x in gaps if x <= 10) / len(gaps) * 100
        out.append({
            "symbol": sym,
            "expiries": len(e),
            "median_gap_days": med,
            "weekly_share": round(weekly, 0),
            "cycle": "weekly" if med <= 10 else "monthly",
            "first": str(e[0]),
            "last": str(e[-1]),
        })
    out.sort(key=lambda r: r["symbol"])
    return out


def main() -> int:
    try:
        import pandas as pd
    except ImportError:
        print("opt_metrics: pandas nahi")
        return 0
    if not IV_SRC.exists():
        print("opt_metrics: %s nahi mili" % IV_SRC)
        return 0

    df = pd.read_parquet(IV_SRC)
    df["date"] = pd.to_datetime(df["date"])

    

# ---------------------------------------------------------------- IV rank
    iv_rows = []
    for sym, g in df.groupby("symbol", sort=False):
        g = g.sort_values("date")
        v = g.dropna(subset=["atm_iv_pct"])
        if len(v) < 60:
            continue
        last = v.iloc[-1]
        iv_rows.append({
            "symbol": sym,
            "is_index": bool(last.get("is_index")),
            "date": last["date"].date().isoformat(),
            "iv": round(float(last["atm_iv_pct"]), 1),
            "rank": None if pd.isna(last.get("iv_rank_252d")) else round(float(last["iv_rank_252d"]), 0),
            "pct": None if pd.isna(last.get("iv_pct_252d")) else round(float(last["iv_pct_252d"]), 0),
            "days": int(len(v)),
            "spark": thin([round(float(x), 1) for x in v["atm_iv_pct"].tail(500)]),
        })
    idx_iv = [r for r in iv_rows if r["is_index"]]
    stk_iv = [r for r in iv_rows if not r["is_index"]]
    idx_iv.sort(key=lambda r: r["symbol"])
    stk_iv.sort(key=lambda r: -(r["pct"] or 0))

    # ---------------------------------------------------------------- VRP
    vrp = []
    for sym, g in df.groupby("symbol", sort=False):
        g = g.dropna(subset=["implied_move_pct", "actual_move_pct"])
        # MIDCPNIFTY KA 2022 MEAN 42.77% AUR MAX 231% THA. Wo asli implied move nahi ho sakta -
        # illiquid strikes par straddle ka price spot ke saamne absurd ho jata hai. 30% se upar
        # wale rows hata diye (66 rows). Isi wajah se uska "edge" +11.56% dikha raha tha.
        g = g[(g["implied_move_pct"] > 0) & (g["implied_move_pct"] <= 30)]
        if len(g) < 30:
            continue
        imp = g["implied_move_pct"].to_numpy("float64")
        act = g["actual_move_pct"].to_numpy("float64")
        win = g["straddle_seller_win"].dropna()
        vrp.append({
            "symbol": sym,
            "is_index": bool(g.iloc[-1].get("is_index")),
            "n": int(len(g)),
            "implied": round(float(imp.mean()), 2),
            "actual": round(float(act.mean()), 2),
            "edge_pts": round(float(imp.mean() - act.mean()), 2),
            "win_pct": round(float(win.mean() * 100), 1) if len(win) else None,
            "median_ratio": round(float(statistics.median(imp / act)), 2) if (act > 0).all() else None,
        })
    vrp.sort(key=lambda r: (-int(r["is_index"]), -r["edge_pts"]))

    # ---------------------------------------------------------------- worthless
    worth = []
    if WORTH_SRC.exists():
        w = pd.read_parquet(WORTH_SRC)
        w["year"] = pd.to_datetime(w["near_expiry"]).dt.year
        for sym, g in w.groupby("symbol", sort=False):
            if len(g) < 5:
                continue
            by_year = {}
            for y, gg in g.groupby("year"):
                by_year[str(int(y))] = round(float(gg["worthless_oi_pct"].median()), 1)
            worth.append({
                "symbol": sym,
                "expiries": int(len(g)),
                "oi_pct": round(float(g["worthless_oi_pct"].median()), 1),
                "strikes_pct": round(float(g["worthless_strikes_pct"].median()), 1),
                "by_year": by_year,
            })
        worth.sort(key=lambda r: -r["oi_pct"])

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": df["date"].max().date().isoformat(),
        "iv": idx_iv,
        "stock_iv": stk_iv,
        "vrp": vrp,
        "worthless": worth,
        "regime": expiry_regime(df),
        "note": ("IV rank batata hai ATM IV apni 252-din range mein kahan hai - yeh nahi ki options "
                 "mehnge hain. VRP = straddle ka implied move minus asli move; edge positive matlab "
                 "option seller ko zyada mila. Win% batata hai kitni expiries mein seller jeeta. "
                 "Worthless % = expiry par OI ka kitna hissa zero par band hua - yeh likhne wale ka "
                 "jeet hai, kharidne wale ke liye wahi number ulta. Sab averages hain, guarantee "
                 "nahi. REGIME: yeh data kis expiry cycle par bana hai, woh naapa gaya hai - "
                 "median gap 7 din se kam ho to weekly, warna monthly. Agar SEBI weekly expiry "
                 "band karta hai to yeh series structurally badal jayegi."),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("opt_metrics: %.0f KB" % (OUT.stat().st_size / 1024))
    print("  iv %d indices + %d stocks | vrp %d | worthless %d"
          % (len(idx_iv), len(stk_iv), len(vrp), len(worth)))
    for r in idx_iv:
        print("   %-12s IV %.1f%% | rank %s | pct %s" % (r["symbol"], r["iv"], r["rank"], r["pct"]))
    for r in vrp[:5]:
        print("   %-12s implied %.2f%% actual %.2f%% edge %+.2f | seller win %s%%"
              % (r["symbol"], r["implied"], r["actual"], r["edge_pts"], r["win_pct"]))
    for r in worth[:3]:
        print("   %-12s worthless %.1f%% of OI over %d expiries" % (r["symbol"], r["oi_pct"], r["expiries"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
