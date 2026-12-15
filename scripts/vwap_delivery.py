#!/usr/bin/env python3
"""
vwap_delivery.py - closing auction pressure aur genuine accumulation, bhavcopy se.

KYA NAYA HAI. Mera delivery parquet roz banta hai aur usme AVG_PRICE (session VWAP) aur LAST_PRICE
already hain - par maine kabhi unhe use nahi kiya. Yeh file unhe use karti hai.

TEEN METRICS:
  1. CLOSING AUCTION PRESSURE  = (Close - VWAP) / VWAP * 100
     Close VWAP se upar band hua matlab din ke aakhri hisse mein kharidari aayi. Neeche matlab
     becne wale haavi rahe.

  2. VWAP DRIFT ATR-MEIN      = (Close - VWAP) / ATR14
     Wahi cheez, par volatility se normalised - taaki ek volatile stock aur ek shaant stock
     compare ho sakein.

  3. GENUINE ACCUMULATION      = high delivery (>55%) AND close above VWAP
     Delivery matlab log ne share demat mein rakha. Close VWAP se upar matlab din ke average se
     upar kharida. DONO saath = asli accumulation. Sirf delivery = kuch nahi, kyunki intraday
     trade bhi delivery mein convert ho sakta hai agar hold kar liya jaye.

SAAF BAAT: delivery data sirf 25 sessions ka hai (2026-11-05 se 2026-12-11). Yeh metrics ban
jayenge par BACKTEST NAHI HO SAKTE - 25 sessions se koi test nahi banta. Collector roz chal raha
hai, ek saal baad yeh 250 sessions ka hoga.

Usage
-----
  python vwap_delivery.py --delivery data/nse/delivery.parquet --out docs/vwap_delivery.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Closing auction pressure aur genuine accumulation.")
    ap.add_argument("--delivery", default="data/nse/delivery.parquet")
    ap.add_argument("--atr-days", type=int, default=14)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    dp = Path(args.delivery)
    if not dp.exists():
        raise SystemExit(f"{dp} nahi mila")
    df = pd.read_parquet(dp)
    if "AVG_PRICE" not in df.columns:
        raise SystemExit("AVG_PRICE column nahi hai - bhavcopy format badla hai")

    # sirf EQ series - BL (block deal) rows alag hain aur unse chart corrupt hota hai
    if "SERIES" in df.columns:
        df["SERIES"] = df["SERIES"].astype(str).str.strip()
        df = df[df["SERIES"] == "EQ"]
    for c in ("CLOSE_PRICE", "AVG_PRICE", "HIGH_PRICE", "LOW_PRICE", "DELIV_PER"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["CLOSE_PRICE", "AVG_PRICE"])
    df = df[df["AVG_PRICE"] > 0]

    # closing auction pressure
    df["auction_pct"] = (df["CLOSE_PRICE"] - df["AVG_PRICE"]) / df["AVG_PRICE"] * 100

    # ATR-normalised: har symbol ke apne range ka median
    if "HIGH_PRICE" in df.columns and "LOW_PRICE" in df.columns:
        df["range"] = df["HIGH_PRICE"] - df["LOW_PRICE"]
        atr = df.groupby("SYMBOL")["range"].transform(
            lambda s: s.rolling(args.atr_days, min_periods=3).mean())
        df["auction_atr"] = ((df["CLOSE_PRICE"] - df["AVG_PRICE"]) / atr).replace(
            [float("inf"), float("-inf")], None)
    else:
        df["auction_atr"] = None

    # genuine accumulation
    if "DELIV_PER" in df.columns:
        df["delivery_high"] = df["DELIV_PER"] > 55
        df["above_vwap"] = df["CLOSE_PRICE"] > df["AVG_PRICE"]
        df["genuine_accumulation"] = df["delivery_high"] & df["above_vwap"]
    else:
        df["genuine_accumulation"] = False

    latest = df["date"].max() if "date" in df.columns else None
    today = df[df["date"] == latest] if latest is not None else df

    def pack(sub):
        if len(sub) == 0:
            return []
        out = []
        for _, r in sub.iterrows():
            out.append({
                "symbol": r["SYMBOL"],
                "close": round(float(r["CLOSE_PRICE"]), 2),
                "vwap": round(float(r["AVG_PRICE"]), 2),
                "auction_pct": round(float(r["auction_pct"]), 2),
                "auction_atr": (round(float(r["auction_atr"]), 2)
                                if r.get("auction_atr") is not None
                                and r["auction_atr"] == r["auction_atr"] else None),
                "delivery_pct": (round(float(r["DELIV_PER"]), 1)
                                 if r.get("DELIV_PER") is not None
                                 and r["DELIV_PER"] == r["DELIV_PER"] else None),
                "genuine_accumulation": bool(r["genuine_accumulation"]),
            })
        return out

    strong = pack(today[today["genuine_accumulation"]].sort_values("auction_pct", ascending=False).head(20))
    weak = pack(today[(today.get("DELIV_PER", 0) < 35) &
                      (today["CLOSE_PRICE"] < today["AVG_PRICE"])].sort_values("auction_pct").head(20))

    sessions = df["date"].nunique() if "date" in df.columns else 1
    out = {
        "as_of": str(latest),
        "sessions_held": int(sessions),
        "symbols_today": int(today["SYMBOL"].nunique()),
        "genuine_accumulation_count": int(today["genuine_accumulation"].sum()),
        "strong_accumulation": strong,
        "weak_hands": weak,
        "mean_auction_pct": round(float(today["auction_pct"].mean()), 3),
        "note": "",
    }
    out["note"] = (
        f"CLOSING AUCTION PRESSURE se pata chalta hai ki din ke aakhri hisse mein kharidari aayi ya "
        f"becne wale haavi rahe: close VWAP se upar matlab kharidari, neeche matlab becna. Aaj "
        f"{out['symbols_today']} symbols mein average {out['mean_auction_pct']:+.3f} per cent.\n\n"
        f"GENUINE ACCUMULATION = high delivery AND close above VWAP. Aaj {out['genuine_accumulation_count']} "
        f"stocks mein dono saath hain. Delivery akela kaafi nahi - intraday trade bhi delivery mein "
        f"convert ho sakta hai agar hold kar liya jaye. Close above VWAP batata hai ki din ke average "
        f"se upar kharida gaya, matlab jaldbazi nahi thi.\n\n"
        f"SAAF BAAT: {sessions} SESSIONS KA DATA HAI. Yeh metrics ban gaye par BACKTEST NAHI HO SAKTE - "
        f"25 sessions se koi test nahi banta. Collector roz chalta hai; ek saal baad yeh 250 sessions "
        f"ka hoga aur tab test ho sakega. Abhi yeh ek daily board hai, ek proven signal nahi."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"as of {latest} | {sessions} sessions | {out['symbols_today']} symbols\n")
    print(f"  genuine accumulation: {out['genuine_accumulation_count']} stocks")
    print(f"  average auction pressure: {out['mean_auction_pct']:+.3f}%\n")
    print(f"  {'symbol':<14}{'close':>9}{'vwap':>9}{'auction':>9}{'deliv':>7}  genuine")
    for r in strong[:10]:
        print(f"  {r['symbol']:<14}{r['close']:>9,.1f}{r['vwap']:>9,.1f}"
              f"{r['auction_pct']:>+8.2f}%{(r['delivery_pct'] or 0):>6.1f}%  {'YES' if r['genuine_accumulation'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
