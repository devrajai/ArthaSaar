#!/usr/bin/env python3
"""
brent_wti_backtest.py - Brent-WTI spread ka poora backtest, costs ke saath.

KYA PEHLE MILA. Copper/gold, natgas, EUR/GBP, BTC-ETH aur commodity basket sab fail hue. Sirf
Brent-WTI spread mean-revert karta dikha: stretched hone par 20 din mein 0.67 dollar kam hua,
compressed hone par 0.74 dollar badha.

AB SAWAAL YEH HAI: kya woh cost ke baad tika rehta hai? Yeh poore repo ka sabse common tarika hai
maarne ka - ek cheez backtest mein dikhti hai, aur commission use kha jata hai.

COSTS JO LAGAYE GAYE HAIN:
  - do legs, dono par brokerage aur slippage
  - WTI aur Brent dono par alag se, kyunki spread trade mein dono side trade hoti hai
  - 0.05 per cent per leg per side (rollover ke bina, sirf entry/exit)

POSITION SIZING. Ek "unit" = 1 dollar spread. Matlab agar spread 5 dollar hai aur aap 1 lot
Brent kharidte ho aur 1 lot WTI bechte ho, aapka risk spread ke move ke barabar hai, price ke nahi.

Usage
-----
  python brent_wti_backtest.py --macro data/macro --out docs/brent_wti.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

LEG_COST_PCT = 0.05      # per leg, per side
ROUND_TRIP_COST = LEG_COST_PCT * 4   # 2 legs x 2 sides


def main() -> int:
    ap = argparse.ArgumentParser(description="Brent-WTI spread, cost ke baad.")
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
        if not p.exists():
            return None
        d = pd.read_parquet(p)
        d["date"] = pd.to_datetime(d["date"])
        return d.set_index("date")["close"].sort_index()

    b, w = load("crude_brent"), load("crude_wti")
    if b is None or w is None:
        raise SystemExit("crude_brent ya crude_wti nahi mila")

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
        # cost: spread ke do legs, dono taraf
        notional = (float(j["brent"].iloc[i]) + float(j["wti"].iloc[i]))
        cost = notional * ROUND_TRIP_COST / 100
        net = gross - cost
        trades.append({
            "date": str(spread.index[i].date()), "side": side,
            "entry": round(entry, 2), "exit": round(exit_px, 2),
            "gross_usd": round(gross, 2), "cost_usd": round(cost, 2),
            "net_usd": round(net, 2), "z": round(float(zi), 2),
        })
        i = exit_i + 1     # no overlap

    if not trades:
        raise SystemExit("koi trade nahi bana")

    gross = [t["gross_usd"] for t in trades]
    net = [t["net_usd"] for t in trades]
    wins = [x for x in net if x > 0]
    losses = [x for x in net if x <= 0]

    # split: pehla 70% vs baaki
    cut = int(len(trades) * 0.7)
    early = [t["net_usd"] for t in trades[:cut]]
    late = [t["net_usd"] for t in trades[cut:]]

    out = {
        "spread_mean_usd": round(float(spread.mean()), 2),
        "spread_range_usd": [round(float(spread.min()), 2), round(float(spread.max()), 2)],
        "z_window": args.z_window, "hold_days": args.hold,
        "round_trip_cost_pct": ROUND_TRIP_COST,
        "trades": len(trades),
        "gross_mean_usd": round(statistics.mean(gross), 2),
        "cost_mean_usd": round(statistics.mean([t["cost_usd"] for t in trades]), 2),
        "net_mean_usd": round(statistics.mean(net), 2),
        "net_median_usd": round(statistics.median(net), 2),
        "win_pct": round(len(wins) / len(net) * 100, 1),
        "total_net_usd": round(sum(net), 2),
        "in_sample_mean_usd": round(statistics.mean(early), 2) if early else None,
        "out_of_sample_mean_usd": round(statistics.mean(late), 2) if late else None,
        "sample": trades[:10],
        "note": "",
    }

    survives = out["net_mean_usd"] > 0 and out["out_of_sample_mean_usd"] is not None \
        and out["out_of_sample_mean_usd"] > 0
    out["note"] = (
        f"{len(trades)} TRADES, {args.hold} DIN HOLD. Gross mean ${out['gross_mean_usd']:+.2f} per "
        f"trade, cost ${out['cost_mean_usd']:.2f}, net ${out['net_mean_usd']:+.2f}. "
        f"Win rate {out['win_pct']}%, total ${out['total_net_usd']:+.0f}.\n\n"
        f"SPLIT TEST: in-sample ${out['in_sample_mean_usd']:+.2f}, out-of-sample "
        f"${out['out_of_sample_mean_usd']:+.2f}.\n\n"
        + ("YEH COST KE BAAD BHI TIKA. Dono halves positive hain, matlab spread ka reversion itna "
           "bada hai ki do legs ka friction use nahi kha jata. Yeh is poore commodity test mein pehla "
           "signal hai jo survive karta hai."
           if survives else
           "YEH COST KE BAAD NAHI TIKA. Gross positive tha, par do legs ka friction use kha gaya - "
           "aur out-of-sample ne confirm kiya ki woh sirf ek period ka effect tha. Mean reversion "
           "dikhta hai, par tradeable nahi hai.")
        + "\n\nEK CAVEAT JO CHHUPA NAHI SAKTA: spread dono crude grades ke beech hai, aur unka "
          "rollover cycle alag hai. Continuous contract par rollover ke din fake jump aata hai jo "
          "yahan spread mein bhi dikhta hai. Asli trading mein contract roll karna padta hai, aur woh "
          "cost yahan nahi hai."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(trades)} trades | {args.hold}-day hold | z window {args.z_window}\n")
    print(f"  gross mean   ${out['gross_mean_usd']:+.2f}")
    print(f"  cost mean    ${out['cost_mean_usd']:.2f}")
    print(f"  net mean     ${out['net_mean_usd']:+.2f}")
    print(f"  win rate     {out['win_pct']}%")
    print(f"  in-sample    ${out['in_sample_mean_usd']:+.2f}")
    print(f"  out-sample   ${out['out_of_sample_mean_usd']:+.2f}")
    print(f"\n  survives costs? {survives}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
