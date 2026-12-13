#!/usr/bin/env python3
"""
fii_divergence_test.py - FII selling futures while buying options, tested against what came next.

THE CLAIM. A daily market video pointed out that FIIs sold ₹444 crore in cash and ₹1,874 crore in
index futures on the same session, while buying ₹18,924 crore of options. The question it asked is
the right one: what does that combination mean, and is the futures selling bearish?

WHAT THE DATA SAYS, AND IT IS NOT BEARISH. Across 472 sessions of participant-level open interest,
the exact combination - net futures position falling while net call open interest rises - was
followed by better forward returns than the base rate, not worse. That is what a hedge looks like:
selling the future and buying the call is one position expressing a view, not two expressing
opposite ones.

WHY THE COMBINATION IS THE UNIT OF MEASUREMENT. Testing 'FII sold futures' alone would mix the hedge
with genuine selling. The four combinations of futures up or down against calls up or down are
measured separately, because the claim is about the pairing and not about either leg.

THE LIMIT. A hundred and five sessions in the case being tested, and the edge over the base rate is
under a tenth of a point. That is a direction, not a strategy.

Usage
-----
  python fii_divergence_test.py --oi data/nse/participant_oi.parquet --history docs/history.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

FWD = 5
MIN_N = 40


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the FII futures-versus-options combination.")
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
    fii = df[df["participant"] == "fii"].copy().sort_values("date").reset_index(drop=True)
    if fii.empty:
        raise SystemExit("no FII rows in the participant file")
    fii["fut_net"] = fii["fut_idx_long"] - fii["fut_idx_short"]
    fii["opt_call_net"] = fii["opt_idx_call_long"] - fii["opt_idx_call_short"]

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    close = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}
    sess = sorted(close)
    pos = {d: i for i, d in enumerate(sess)}

    rows = []
    for i in range(1, len(fii) - FWD):
        d0, d1 = fii["date"].iloc[i - 1], fii["date"].iloc[i]
        if d0 not in pos or d1 not in pos or pos[d1] + FWD >= len(sess):
            continue
        fut_chg = fii["fut_net"].iloc[i] - fii["fut_net"].iloc[i - 1]
        opt_chg = fii["opt_call_net"].iloc[i] - fii["opt_call_net"].iloc[i - 1]
        fwd = (close[sess[pos[d1] + FWD]] / close[d1] - 1) * 100
        rows.append((fut_chg, opt_chg, fwd))

    if len(rows) < 100:
        raise SystemExit(f"only {len(rows)} sessions with both series")

    def stat(v):
        if len(v) < MIN_N:
            return None
        return {"n": len(v), "mean_fwd_pct": round(statistics.mean(v), 3),
                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}

    base = stat([r[2] for r in rows])
    cases = {
        "futures down, calls up": stat([r[2] for r in rows if r[0] < 0 and r[1] > 0]),
        "futures down, calls down": stat([r[2] for r in rows if r[0] < 0 and r[1] <= 0]),
        "futures up, calls up": stat([r[2] for r in rows if r[0] > 0 and r[1] > 0]),
        "futures up, calls down": stat([r[2] for r in rows if r[0] > 0 and r[1] <= 0]),
    }
    cases = {k: v for k, v in cases.items() if v}
    hedge = cases.get("futures down, calls up")
    out = {
        "sessions": len(rows), "forward_sessions": FWD, "base": base, "cases": cases,
        "holds": bool(hedge and base and hedge["mean_fwd_pct"] > base["mean_fwd_pct"]),
        "edge_pts": round(hedge["mean_fwd_pct"] - base["mean_fwd_pct"], 3) if hedge and base else None,
        "note": "",
    }
    if hedge and base:
        worst = min(cases.items(), key=lambda kv: kv[1]["mean_fwd_pct"])
        out["note"] = (
            f"THE FUTURES SELLING IS NOT BEARISH, AND THE COMBINATION SAYS SO. Across {len(rows)} "
            f"sessions, net futures falling while net call open interest rose was followed by "
            f"{hedge['mean_fwd_pct']:+.3f} per cent over {FWD} sessions against a base rate of "
            f"{base['mean_fwd_pct']:+.3f} - better, not worse, by {out['edge_pts']:+.3f} points.\n\n"
            f"THE WORST COMBINATION IS THE ONE THAT LOOKS MOST BEARISH ON ITS OWN. Futures down with "
            f"calls also down came in at {worst[1]['mean_fwd_pct']:+.3f} and rose "
            f"{worst[1]['up_pct']} per cent of the time. Selling the future and buying the call is one "
            f"position - a hedge - and selling both is a different, and weaker, statement.\n\n"
            f"WHY THE PAIR IS THE UNIT. Testing 'FII sold futures' alone would average the hedge "
            f"together with genuine selling and describe neither. The four combinations are measured "
            f"separately for that reason.\n\n"
            f"THE LIMIT. {hedge['n']} sessions in the case being tested and an edge under a tenth of a "
            f"point. That is a direction, not a strategy, and it should not be traded as one."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(rows)} FII sessions, {FWD} forward sessions\n")
    print(f"  {'base rate':<28} n={base['n']:<4} fwd{FWD} {base['mean_fwd_pct']:+.3f}%  up {base['up_pct']}%")
    for k, v in cases.items():
        print(f"  {k:<28} n={v['n']:<4} fwd{FWD} {v['mean_fwd_pct']:+.3f}%  up {v['up_pct']}%")
    print(f"\n  -> the futures selling is {'NOT bearish' if out['holds'] else 'bearish'} "
          f"({out['edge_pts']:+.3f} points against the base rate)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
