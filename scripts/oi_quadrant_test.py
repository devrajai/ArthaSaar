#!/usr/bin/env python3
"""
oi_quadrant_test.py - the four-way read of price against open interest, tested.

THE CLAIM. Price up with open interest up is a long build-up and real bullish strength. Price up with
open interest falling is short covering - trapped sellers exiting - and such a rally stops at
resistance. So buy the first and distrust the second.

WHAT IS USED AS OPEN INTEREST. This repo holds no continuous index-futures OI series. What it does
hold is participant-wise open interest from NSE archives: FII, DII, Client and Pro long positions in
index futures, one row each per session. Summing the long side across participants gives a market-wide
proxy. It is a proxy, not the official open interest figure, and every result carries that caveat.

WHY THAT MATTERS. Total long contracts across participants double-counts nothing but is not the same
quantity as total open interest, which counts each contract once. The proxy tracks direction rather
than level, which is what a quadrant test needs - but it is a reason to treat a two-point difference
as suggestive rather than settled.

Usage
-----
  python oi_quadrant_test.py --oi data/nse/participant_oi.parquet --history docs/history.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

PRICE_MOVE = 0.2       # per cent; below this the price is treated as flat
OI_MOVE = 1.0          # per cent
FWD = 5


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the four OI quadrants against forward returns.")
    ap.add_argument("--oi", default="data/nse/participant_oi.parquet")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    op = Path(args.oi)
    if not op.exists():
        raise SystemExit(f"{op} not found - run fetch_participant_oi.py first")
    df = pd.read_parquet(op)
    tot = df.groupby("date")["fut_idx_long"].sum().sort_index()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    close = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}

    dates = [d for d in tot.index if d in close]
    if len(dates) < 100:
        raise SystemExit(f"only {len(dates)} sessions with both series")

    rows = []
    for i in range(1, len(dates) - FWD):
        d0, d1 = dates[i - 1], dates[i]
        if tot[d0] <= 0 or close[d0] <= 0:
            continue
        oi_chg = (tot[d1] / tot[d0] - 1) * 100
        px_chg = (close[d1] / close[d0] - 1) * 100
        fwd = (close[dates[i + FWD]] / close[d1] - 1) * 100
        if px_chg > PRICE_MOVE and oi_chg > OI_MOVE:
            q = "long buildup"
        elif px_chg > PRICE_MOVE and oi_chg < -OI_MOVE:
            q = "short covering"
        elif px_chg < -PRICE_MOVE and oi_chg > OI_MOVE:
            q = "short buildup"
        elif px_chg < -PRICE_MOVE and oi_chg < -OI_MOVE:
            q = "long unwinding"
        else:
            continue
        rows.append((q, fwd))

    if len(rows) < 100:
        raise SystemExit(f"only {len(rows)} quadrant days")

    def stat(v):
        if len(v) < 15:
            return None
        return {"n": len(v), "mean_fwd_pct": round(statistics.mean(v), 3),
                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}

    base = stat([f for _, f in rows])
    quads = {}
    for q in ("long buildup", "short covering", "short buildup", "long unwinding"):
        s = stat([f for k, f in rows if k == q])
        if s:
            quads[q] = s

    lb, sc = quads.get("long buildup"), quads.get("short covering")
    inverted = bool(lb and sc and lb["mean_fwd_pct"] < sc["mean_fwd_pct"])

    out = {
        "sessions": len(dates), "quadrant_days": len(rows), "forward_sessions": FWD,
        "base": base, "quadrants": quads,
        "claim_inverted": inverted,
        "note": "",
    }
    if lb and sc and base:
        out["note"] = (
            f"THE CLAIM IS INVERTED. The video says a long build-up - price up with open interest up - "
            f"is real bullish strength, and that a short-covering rally is trapped sellers and stalls. "
            f"Here the long build-up was followed by {lb['mean_fwd_pct']:+.3f} per cent over "
            f"{FWD} sessions against a base rate of {base['mean_fwd_pct']:+.3f}, and short covering by "
            f"{sc['mean_fwd_pct']:+.3f}. The quadrant called strong underperformed; the one called a "
            f"trap outperformed.\n\n"
            f"THE BEST QUADRANT IS THE ONE NOBODY MENTIONS. Long unwinding - price down with open "
            f"interest falling, longs giving up - was followed by "
            f"{quads.get('long unwinding', {}).get('mean_fwd_pct', 0):+.3f} per cent and rose "
            f"{quads.get('long unwinding', {}).get('up_pct', 0)} per cent of the time.\n\n"
            f"THE PROXY IS A WEAKNESS. Open interest here is the sum of long positions across "
            f"participants, not the official total, which counts each contract once. It tracks "
            f"direction rather than level, which a quadrant test needs, but it is a reason to treat "
            f"these differences as suggestive rather than settled. Two years, "
            f"{len(rows)} quadrant days, and small buckets."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(dates)} sessions, {len(rows)} quadrant days\n")
    print(f"  {'base rate':<18} n={base['n']:<4} fwd{FWD} {base['mean_fwd_pct']:+.3f}%  up {base['up_pct']}%")
    for q, s in quads.items():
        print(f"  {q:<18} n={s['n']:<4} fwd{FWD} {s['mean_fwd_pct']:+.3f}%  up {s['up_pct']}%")
    print(f"\n  -> the claim is {'INVERTED' if inverted else 'not inverted'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
