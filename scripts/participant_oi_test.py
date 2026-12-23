#!/usr/bin/env python3
"""
participant_oi_test.py - does FII positioning in index futures predict the next move?

THE CLAIM. 'Watching FII cash-market flow is a trap, because the real position shows up in index
futures.' The mechanism is sound: an institution can buy in cash and sell futures the same day, so
cash flow alone misleads.

WHAT THIS TESTS. The FII long-to-short ratio in index futures, against the next five sessions of the
index. If a high ratio preceded rises and a low ratio preceded falls, the claim would carry a
signal.

WHAT THE DATA SAYS, AND WHY THE ANSWER IS NOT THE ONE THE CLAIM EXPECTS. The ratio sits at a median
of 0.16 - FIIs are structurally net SHORT index futures almost all the time, because the futures book
is largely a hedge against a long cash book. A low ratio therefore does not mean bearish; it means
hedged. That is the claim's own premise, and it cuts against using the ratio as a directional signal.

Usage
-----
  python participant_oi_test.py --oi data/nse/participant_oi.parquet --history docs/history.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

FWD = 5
MIN_SESSIONS = 120


def main() -> int:
    ap = argparse.ArgumentParser(description="Test FII index-futures positioning against the index.")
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
    # Normalize raw NSE column names (from 2019-2026 Colab backfill) alongside legacy schema
    ren = {
        "Client Type": "participant",
        "Future Index Long": "fut_idx_long",
        "Future Index Short": "fut_idx_short",
        "Future Stock Long": "fut_stk_long",
        "Future Stock Short": "fut_stk_short",
    }
    df = df.rename(columns={k: v for k, v in ren.items() if k in df.columns and v not in df.columns})
    if "participant" in df.columns:
        df["participant"] = df["participant"].astype(str).str.strip().str.lower()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    close = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}
    sessions = sorted(close)
    pos = {d: i for i, d in enumerate(sessions)}

    def series(who, num, den):
        g = df[df["participant"] == who].copy()
        if g.empty:
            return pd.DataFrame()
        g["x"] = g[num] / g[den].replace(0, None)
        g = g.dropna(subset=["x"]).sort_values("date")
        g["fwd"] = g["date"].map(
            lambda d: (close[sessions[pos[d] + FWD]] / close[d] - 1) * 100
            if d in pos and pos[d] + FWD < len(sessions) else None)
        return g.dropna(subset=["fwd"])

    out = {"sessions": int(df["date"].nunique()), "forward_sessions": FWD, "tests": {}}

    for who in ("fii", "dii", "client", "pro"):
        g = series(who, "fut_idx_long", "fut_idx_short")
        if len(g) < MIN_SESSIONS:
            continue
        med = float(g["x"].median())
        g["bucket"] = pd.qcut(g["x"], 3, labels=["low", "mid", "high"], duplicates="drop")
        rows = {}
        for b in ("low", "mid", "high"):
            v = g[g["bucket"] == b]["fwd"]
            if len(v):
                rows[b] = {"n": int(len(v)), "mean_pct": round(float(v.mean()), 3),
                           "up_pct": round(float((v > 0).mean() * 100), 1)}
        base = {"n": int(len(g)), "mean_pct": round(float(g["fwd"].mean()), 3),
                "up_pct": round(float((g["fwd"] > 0).mean() * 100), 1)}
        # monotonic means low < mid < high in forward return, which is what a signal would look like
        mono = (rows.get("low") and rows.get("mid") and rows.get("high")
                and rows["low"]["mean_pct"] < rows["mid"]["mean_pct"] < rows["high"]["mean_pct"])
        out["tests"][who] = {"ratio_median": round(med, 3), "buckets": rows, "base": base,
                             "monotonic": bool(mono)}

    if not out["tests"]:
        raise SystemExit("no participant had enough history")

    fii = out["tests"].get("fii")
    if fii:
        out["note"] = (
            f"The FII index-futures long-to-short ratio has a median of {fii['ratio_median']} across "
            f"{fii['base']['n']} sessions - FIIs are structurally net short index futures, because the "
            f"futures book largely hedges a long cash book. A low ratio therefore reads as 'hedged', "
            f"not 'bearish'. That is the claim's own premise and it undercuts using the ratio as a "
            f"direction signal. Whether the buckets rise monotonically from low to high is the test: "
            f"{'they do' if fii['monotonic'] else 'they do not'}."
        )
    else:
        out["note"] = "No participant series had enough history."

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{out['sessions']} sessions, {FWD} forward sessions\n")
    for who, t in out["tests"].items():
        print(f"  {who.upper()} long/short, median {t['ratio_median']}")
        for b in ("low", "mid", "high"):
            r = t["buckets"].get(b)
            if r:
                print(f"    {b:<5} n={r['n']:<4} fwd mean {r['mean_pct']:+.3f}%  up {r['up_pct']}%")
        print(f"    base  n={t['base']['n']:<4} fwd mean {t['base']['mean_pct']:+.3f}%  "
              f"up {t['base']['up_pct']}%")
        print(f"    monotonic low->mid->high: {'yes' if t['monotonic'] else 'no'}\n")
    print("  " + out["note"])
    return 0


if __name__ == "__main__":
    _rc = main()
    import os as _os
    sys.stdout.flush(); sys.stderr.flush()
    _os._exit(_rc)
