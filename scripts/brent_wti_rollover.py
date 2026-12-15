#!/usr/bin/env python3
"""
brent_wti_rollover.py - kya rollover cost Brent-WTI ka $0.40 edge kha jata hai?

KYA PROBLEM HAI. Backtest $0.40 net per trade dikhaya, costs ke baad. Par woh cost sirf brokerage aur
slippage thi. Futures mein ek aur cost hai jo backtest mein nahi thi: ROLLOVER.

Jab contract expire hota hai, aap agle month mein roll karte hain. Roll par aap do contracts ke beech
ka farq dete hain. Crude mein woh aksar 0.3-0.5% hota hai. Ek 20-din ke trade mein har leg ka ek roll
aata hai, matlab do rolls per trade.

YEH FILE TEEN CHEEZEIN KARTI HAI:
  1. rollover cost ko trade mein add karti hai, teen assumptions par
  2. dekhti hai ki kitne trades rollover ke aas paas band hue
  3. sensitivity: kitna rollover cost lagta hai edge khatam karne ke liye

ASSUMPTIONS, SAAF-SAAF:
  - har leg ka ek roll per 20-din trade (monthly contract)
  - roll cost 0.3%, 0.5%, 0.8% (teen scenarios)
  - Brent aur WTI alag roll dates par, toh dono legs par alag roll

Usage
-----
  python brent_wti_rollover.py --macro data/macro --out docs/brent_wti_rollover.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

LEG_COST_PCT = 0.05
ROUND_TRIP_COST = LEG_COST_PCT * 4


def main() -> int:
    ap = argparse.ArgumentParser(description="Rollover cost ka asar.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--z-window", type=int, default=120)
    ap.add_argument("--hold", type=int, default=20)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    m = Path(args.macro)
    def load(n):
        p = m / f"{n}.parquet"
        d = pd.read_parquet(p)
        d["date"] = pd.to_datetime(d["date"])
        return d.set_index("date")["close"].sort_index()

    b, w = load("crude_brent"), load("crude_wti")
    j = pd.concat([b.rename("brent"), w.rename("wti")], axis=1, sort=True).dropna()
    spread = j["brent"] - j["wti"]
    z = (spread - spread.rolling(args.z_window).mean()) / spread.rolling(args.z_window).std()

    trades = []
    i = args.z_window
    n = len(spread)
    while i < n - args.hold - 1:
        zi = z.iloc[i]
        if pd.isna(zi):
            i += 1
            continue
        if zi > 1.0:
            side, entry = "short", float(spread.iloc[i])
        elif zi < -1.0:
            side, entry = "long", float(spread.iloc[i])
        else:
            i += 1
            continue
        exit_i = i + args.hold
        exit_px = float(spread.iloc[exit_i])
        gross = (entry - exit_px) if side == "short" else (exit_px - entry)
        notional = float(j["brent"].iloc[i]) + float(j["wti"].iloc[i])
        friction = notional * ROUND_TRIP_COST / 100
        trades.append({
            "date": str(spread.index[i].date()), "exit_date": str(spread.index[exit_i].date()),
            "gross": gross, "friction": friction, "notional": notional,
            "entry_month": spread.index[i].month, "exit_month": spread.index[exit_i].month,
        })
        i = exit_i + 1

    if not trades:
        raise SystemExit("koi trade nahi bana")

    gross_mean = statistics.mean([t["gross"] for t in trades])
    friction_mean = statistics.mean([t["friction"] for t in trades])
    net_before_roll = gross_mean - friction_mean

    # rollover cost: 2 legs, 1 roll each, at a % of each leg's price
    scenarios = {}
    for pct in (0.3, 0.5, 0.8, 1.2):
        rolls = []
        for t in trades:
            per_leg = (t["notional"] / 2) * pct / 100
            rolls.append(per_leg * 2)     # two legs
        roll_mean = statistics.mean(rolls)
        net = net_before_roll - roll_mean
        survives = net > 0
        scenarios[f"{pct}%"] = {
            "roll_cost_mean_usd": round(roll_mean, 2),
            "net_after_roll_usd": round(net, 2),
            "survives": survives,
        }

    # how many trades cross a month boundary (i.e. include a roll)
    crossing = sum(1 for t in trades if t["exit_month"] != t["entry_month"])

    # breakeven rollover cost
    per_trade_notional = statistics.mean([t["notional"] for t in trades])
    # net_before_roll - (notional * pct/100) = 0  ->  pct = net_before_roll/notional*100
    breakeven_pct = (net_before_roll / per_trade_notional) * 100 if per_trade_notional else None

    out = {
        "trades": len(trades),
        "gross_mean_usd": round(gross_mean, 2),
        "friction_mean_usd": round(friction_mean, 2),
        "net_before_rollover_usd": round(net_before_roll, 2),
        "mean_notional_usd": round(per_trade_notional, 1),
        "trades_crossing_a_month": crossing,
        "rollover_scenarios": scenarios,
        "breakeven_rollover_pct": round(breakeven_pct, 2) if breakeven_pct else None,
        "note": "",
    }

    survives_at = [k for k, v in scenarios.items() if v["survives"]]
    dies_at = [k for k, v in scenarios.items() if not v["survives"]]

    out["note"] = (
        f"BACKTEST KA $0.40 EDGE ROLLOVER SE PEHLE KA HAI. Gross ${gross_mean:+.2f}, brokerage aur "
        f"slippage ${friction_mean:.2f}, net ${net_before_roll:+.2f}.\n\n"
        f"ROLLOVER COST ADD KARNE PAR:\n"
        + "\n".join(f"  {k} per leg per roll -> ${v['roll_cost_mean_usd']:.2f} cost, "
                    f"net ${v['net_after_roll_usd']:+.2f} {'- TIKA' if v['survives'] else '- MARA'}"
                    for k, v in scenarios.items())
        + f"\n\nBREAKEVEN: {breakeven_pct:.2f}% per leg per roll. Usse zyada rollover cost par "
          f"strategy negative ho jati hai.\n\n"
        + (f"YEH ROLLOVER KE BAAD BHI TIKA, par sirf tab jab roll cost {', '.join(survives_at)} tak "
           f"rahe. Asli crude rollover aksar 0.3-0.5% hota hai, toh margin patla hai - par hai."
           if survives_at and "0.3%" in survives_at else
           "YEH ROLLOVER KE BAAD NAHI TIKA. Jo $0.40 edge dikh raha tha woh rollover cost se kam hai. "
           "Spread mean-revert karta hai, par tradeable nahi hai.")
        + f"\n\n{crossing} of {len(trades)} trades ek month boundary cross karte hain, matlab unme "
          f"rollover aata hai. Aur ek caveat: yeh sirf ek roll per leg maan raha hai. Agar contract "
          f"do baar roll ho, cost double."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(trades)} trades\n")
    print(f"  gross            ${gross_mean:+.2f}")
    print(f"  brokerage+slip   ${friction_mean:.2f}")
    print(f"  net before roll  ${net_before_roll:+.2f}")
    print()
    for k, v in scenarios.items():
        mark = "TIKA" if v["survives"] else "MARA"
        print(f"  roll {k:<5} -> ${v['roll_cost_mean_usd']:.2f}  net ${v['net_after_roll_usd']:+.2f}  [{mark}]")
    print(f"\n  breakeven rollover: {breakeven_pct:.2f}% per leg per roll")
    return 0


if __name__ == "__main__":
    sys.exit(main())
