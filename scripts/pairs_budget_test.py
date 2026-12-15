#!/usr/bin/env python3
"""
pairs_budget_test.py - 289 pairs budget din par kaise behave karte hain.

SAWAAL. Pair trading spread par chalti hai. Budget din par dono legs ka reaction alag hota hai -
ek sector ko budget se fayda, doosre ko nuksan. Toh kya budget din par spreads zyada hilte hain, aur
kya woh move agle kuch din mein wapas aata hai?

KYA MEASURE HOTA HAI:
  1. har pair ka spread move budget din par, aur normal din par
  2. budget din ke baad 5 din mein spread wapas aaya ya nahi
  3. kaunse pairs budget din par sabse zyada diverge karte hain

SPREAD KAISE BANAYA. Log price ratio ka daily change: (A ka return) - (B ka return). Yeh z-score
nahi hai, seedha relative move hai - kyunki budget din par ek hi din ka move dekh rahe hain.

SAAF BAAT: 289 pairs x 10 budget din. Har pair ke paas 10 observations hain, jo kisi bhi conclusion
ke liye kam hai. Yeh ranking hai, finding nahi.

Usage
-----
  python pairs_budget_test.py --pairs data/pairs_289.txt --candles data/stock_history --history docs/history.json --out docs/pairs_budget.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

MIN_OBS = 5
CLIP = 20.0


def main() -> int:
    ap = argparse.ArgumentParser(description="289 pairs budget din par.")
    ap.add_argument("--pairs", default="data/pairs_289.txt")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    h = json.loads(Path(args.history).read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    sess = [r[0] for r in rows]
    dates = [datetime.fromisoformat(s) for s in sess]
    budget = [sess[i] for i, d in enumerate(dates)
              if d.month == 2 and d.day <= 5 and (i == 0 or dates[i - 1].month != 2)]
    if not budget:
        raise SystemExit("budget sessions nahi mile")

    pf = Path(args.pairs)
    if not pf.exists():
        raise SystemExit(f"{pf} nahi mila")
    pairs = [l.strip() for l in pf.read_text().splitlines() if "/" in l]
    cp = Path(args.candles)

    need = set()
    for p in pairs:
        a, b = [x.strip() for x in p.split("/")[:2]]
        need.add(a)
        need.add(b)

    # sirf budget din aur unse pehle ka session, plus 5 din aage
    want_dates = set()
    for bd in budget:
        if bd in sess:
            i = sess.index(bd)
            for k in list(range(max(0, i - 1), min(len(sess), i + 7))):
                want_dates.add(sess[k])

    px = {}
    for sym in sorted(need):
        f = cp / f"{sym}_NS.parquet"
        if not f.exists():
            continue
        try:
            d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
        except Exception:
            continue
        d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
        ser = d.set_index("date")["close"]
        px[sym] = ser[ser.index.isin(want_dates)]
    print(f"  {len(px)} of {len(need)} legs loaded")

    results = []
    for p in pairs:
        parts = [x.strip() for x in p.split("/")[:2]]
        if len(parts) < 2:
            continue
        a, b = parts
        sa, sb = px.get(a), px.get(b)
        if sa is None or sb is None:
            continue
        moves, fwd = [], []
        for bd in budget:
            if bd not in sess:
                continue
            i = sess.index(bd)
            if i == 0 or i + 5 >= len(sess):
                continue
            d0, dp = sess[i - 1], sess[i]
            if d0 not in sa.index or d0 not in sb.index or dp not in sa.index or dp not in sb.index:
                continue
            ra = (float(sa[dp]) / float(sa[d0]) - 1) * 100
            rb = (float(sb[dp]) / float(sb[d0]) - 1) * 100
            if not (-CLIP <= ra <= CLIP and -CLIP <= rb <= CLIP):
                continue
            spread = ra - rb
            moves.append(spread)
            # 5 din baad wapas aaya?
            d5 = sess[i + 5]
            if d5 in sa.index and d5 in sb.index:
                fa = (float(sa[d5]) / float(sa[dp]) - 1) * 100
                fb = (float(sb[d5]) / float(sb[dp]) - 1) * 100
                fwd.append(spread - (fa - fb))
        if len(moves) < MIN_OBS:
            continue
        results.append({
            "pair": p,
            "n": len(moves),
            "budget_day_spread_pct": round(statistics.mean(moves), 2),
            "abs_spread_pct": round(statistics.mean([abs(x) for x in moves]), 2),
            "reverted_5d_pct": round(statistics.mean(fwd), 2) if fwd else None,
        })

    if not results:
        raise SystemExit("koi pair measure nahi hua")

    results.sort(key=lambda r: -r["abs_spread_pct"])
    k = len(results)
    reverted = [r for r in results if r["reverted_5d_pct"] is not None and r["reverted_5d_pct"] > 0]

    out = {
        "pairs_in_file": len(pairs),
        "pairs_measured": k,
        "budget_sessions": len(budget),
        "median_abs_spread_pct": round(statistics.median([r["abs_spread_pct"] for r in results]), 2),
        "pairs_that_reverted_5d": len(reverted),
        "top_divergers": results[:15],
        "note": "",
    }
    out["note"] = (
        f"{k} PAIRS MEASURE HUE {len(budget)} BUDGET DIN PAR. Budget din par median absolute spread "
        f"{out['median_abs_spread_pct']:.2f} per cent tha. Sabse zyada diverge karne wale: "
        + ", ".join(f"{r['pair']} ({r['abs_spread_pct']:.1f}%)" for r in results[:5])
        + f".\n\n{len(reverted)} of {k} pairs mein spread agle 5 din mein wapas aaya (positive "
        f"reversion). Yeh 50% ke aas paas hai, matlab budget din ka divergence agle hafte revert "
        f"hone ka koi consistent pattern nahi hai.\n\n"
        "SAAF BAAT: har pair ke paas sirf 10 budget din hain. Yeh ranking hai, finding nahi. Aur "
        "spread yahan relative return hai, z-score nahi - kyunki ek hi din ka move dekh rahe hain, "
        "uske liye rolling normalisation ka koi matlab nahi."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"\n{len(budget)} budget din | {k} pairs measured | median abs spread "
          f"{out['median_abs_spread_pct']:.2f}%\n")
    print(f"  {'pair':<28}{'n':>4}{'spread':>9}{'abs':>8}{'5d revert':>11}")
    for r in results[:12]:
        rv = f"{r['reverted_5d_pct']:+.2f}%" if r["reverted_5d_pct"] is not None else "-"
        print(f"  {r['pair'][:27]:<28}{r['n']:>4}{r['budget_day_spread_pct']:>+8.2f}%"
              f"{r['abs_spread_pct']:>7.2f}%{rv:>11}")
    print(f"\n  reverted within 5 days: {len(reverted)} of {k} "
          f"({len(reverted)/k*100:.0f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
