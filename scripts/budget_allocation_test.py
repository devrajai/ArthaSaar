#!/usr/bin/env python3
"""
budget_allocation_test.py - jis sector ko budget mein zyada mila, woh agle saal chala?

YEH WOH SAWAAL HAI JO BINA DATA KE JHOOTH THA. Ab 9 saal ka data hai (2017-18 se 2025-26), ministry
ke hisaab se capital-asset allocation, aur har saal ke sector returns.

TEST: har budget saal mein sectors ko allocation ke hisaab se rank karo, phir dekho ki top-half
sectors ne bottom-half se behtar return diya ya nahi, agle 12 mahine mein.

SAAF BAAT: 9 saal = 9 observations. Yeh kisi conclusion ke liye kaafi nahi hai, aur main isko
finding nahi kahunga chahe number kuch bhi aaye.

Usage
-----
  python budget_allocation_test.py --alloc docs/budget_allocation.json --candles data/stock_history --sectors docs/sectors.json --out docs/budget_allocation_test.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

MONTH_END = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


def main() -> int:
    ap = argparse.ArgumentParser(description="Allocation ke hisaab se sector chala?")
    ap.add_argument("--alloc", default="docs/budget_allocation.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--sectors", default="docs/sectors.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    ap_ = Path(args.alloc)
    if not ap_.exists():
        raise SystemExit(f"{ap_} nahi mila - pehle build_budget_allocation.py chalao")
    alloc = json.loads(ap_.read_text())
    sector_totals = alloc.get("sector_totals_crore") or {}

    sp = Path(args.sectors)
    if not sp.exists():
        raise SystemExit(f"{sp} nahi mila")
    sec = json.loads(sp.read_text()).get("sectors") or []

    # sector -> members
    members = {}
    for s in sec:
        name = s.get("name")
        syms = [x.get("symbol") for x in (s.get("stocks") or []) if x.get("symbol")]
        if name and syms:
            members[name] = syms

    cp = Path(args.candles)
    # sirf sector members ke prices
    want = {x for v in members.values() for x in v}
    px = {}
    for sym in want:
        f = cp / f"{sym}_NS.parquet"
        if not f.exists():
            continue
        try:
            d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
        except Exception:
            continue
        d["date"] = pd.to_datetime(d["date"])
        px[sym] = d.set_index("date")["close"].sort_index()
    print(f"  {len(px)} of {len(want)} sector members loaded")

    results = []
    for yr, totals in sorted(sector_totals.items()):
        start_year = int(yr.split("-")[0])
        # budget Feb mein aata hai; agle 12 mahine = Feb se agla Feb
        d0 = pd.Timestamp(f"{start_year}-02-01")
        d1 = pd.Timestamp(f"{start_year + 1}-02-01")
        # allocation rank
        ranked = [(k, v) for k, v in totals.items() if k in members and v > 0]
        if len(ranked) < 4:
            continue
        ranked.sort(key=lambda x: -x[1])
        half = len(ranked) // 2
        top = [k for k, _ in ranked[:half]]
        bot = [k for k, _ in ranked[half:]]

        def ret(sectors):
            vals = []
            for s in sectors:
                rs = []
                for sym in members.get(s, []):
                    ser = px.get(sym)
                    if ser is None:
                        continue
                    seg = ser[(ser.index >= d0) & (ser.index < d1)]
                    if len(seg) < 100:
                        continue
                    rs.append(float(seg.iloc[-1] / seg.iloc[0] - 1) * 100)
                if rs:
                    vals.append(statistics.mean(rs))
            return statistics.mean(vals) if vals else None

        rt, rb = ret(top), ret(bot)
        if rt is None or rb is None:
            continue
        results.append({
            "budget_year": yr,
            "window": f"{d0.date()} to {d1.date()}",
            "top_half_return_pct": round(rt, 2),
            "bottom_half_return_pct": round(rb, 2),
            "top_minus_bottom_pts": round(rt - rb, 2),
            "top_sectors": top[:4],
        })

    if not results:
        raise SystemExit("koi saal measure nahi hua")

    diffs = [r["top_minus_bottom_pts"] for r in results]
    wins = sum(1 for d in diffs if d > 0)
    mean_d = statistics.mean(diffs)

    out = {
        "years_measured": len(results),
        "top_half_beat_bottom_half": wins,
        "mean_top_minus_bottom_pts": round(mean_d, 2),
        "median_pts": round(statistics.median(diffs), 2),
        "per_year": results,
        "what_this_is": alloc.get("what_this_is"),
        "note": "",
    }
    out["note"] = (
        f"{len(results)} SAAL MEIN SE {wins} MEIN top-half sectors ne bottom-half ko haraya. "
        f"Average farq {mean_d:+.2f} points, median {statistics.median(diffs):+.2f}. "
        + ("Yeh 50% ke aas paas hai - allocation se sector chalne ka koi pattern nahi mila."
           if abs(wins - len(results) / 2) <= 1 else
           f"Yeh 50% se door hai, par {len(results)} observations par koi conclusion nahi nikalta.")
        + "\n\nSAAF BAAT: (1) yeh capital-asset grants hain, total allocation nahi; (2) 9 saal = 9 "
          "observations, jo kisi bhi statistical claim ke liye kam hai; (3) sector membership ek "
          "snapshot hai, toh 2017 ke sectors 2026 ke members se measure hue hain - survivorship "
          "bias hai. Yeh test sawaal ka jawab dene ki koshish hai, jawab nahi."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"\n{len(results)} saal | top-half ne {wins} baar jeeta\n")
    print(f"  {'budget year':<13}{'top half':>10}{'bottom half':>13}{'farq':>9}")
    for r in results:
        print(f"  {r['budget_year']:<13}{r['top_half_return_pct']:>+9.2f}%"
              f"{r['bottom_half_return_pct']:>+12.2f}%{r['top_minus_bottom_pts']:>+8.2f}")
    print(f"\n  mean {mean_d:+.2f} pts | median {statistics.median(diffs):+.2f} pts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
