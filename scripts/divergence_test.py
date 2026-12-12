#!/usr/bin/env python3
"""
divergence_test.py - index versus option divergence, on contracts that keep their identity.

THE CLAIM. 'Nifty makes a new high but the call option chart does not, and that is a smart money
trap.' The mechanism is sound: index up with call buyers absent means heavy writing above, or theta
and implied volatility falling.

WHY THE OBVIOUS TEST IS INVALID, AND WHAT THIS DOES INSTEAD. Tracking 'the at-the-money call' gives a
series that changes contract every few days - 71 different strikes across 241 sessions in this data,
and 63 different expiries. A price that becomes a different contract has no meaningful previous high,
and comparing it to itself produces divergence almost every time by construction.

So this follows FIXED contracts: one strike and one expiry, from the first session it appears to the
last. 'Did this option make a new high' then means what it says. Each contract is tested only over the
days it exists, and only against the index highs over that same window.

WHAT THE RESULT CAN AND CANNOT SAY. Contracts live about a week here, so the forward window is short
and the sample is small. A result is a description of those contracts, not a settled verdict on the
claim - and the count is published beside every figure.

Usage
-----
  python divergence_test.py --chains data/fo/contracts --history docs/history.json
"""

from __future__ import annotations

import argparse
import glob
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

LOOKBACK = 10          # sessions for 'a new high'
FWD = 3                # sessions ahead to measure
MIN_DAYS = 4           # a contract needs this many sessions to be usable


def _pd():
    import pandas as pd
    return pd


def main() -> int:
    ap = argparse.ArgumentParser(description="Test index/option divergence on fixed contracts.")
    ap.add_argument("--chains", default="data/fo/contracts")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    pd = _pd()
    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    hist = json.loads(hp.read_text())
    close = {str(r["d"])[:10]: float(r["c"]) for r in hist.get("rows") or [] if r.get("c")}
    if not close:
        raise SystemExit("history has no closes")

    files = sorted(glob.glob(str(Path(args.chains) / "*.parquet")))
    if not files:
        raise SystemExit(f"no chains in {args.chains}")

    # contract -> [(date, ltp)] for call options
    series = defaultdict(list)
    for f in files:
        d = Path(f).stem
        if d not in close:
            continue
        try:
            ch = pd.read_parquet(f)
        except Exception:
            continue
        n = ch[(ch["symbol"].astype(str) == "NIFTY") & (ch["type"] == "CE")]
        for _, r in n.iterrows():
            try:
                k = float(r["strike"]); ltp = float(r["ltp"]); exp = str(r["expiry"])
            except (TypeError, ValueError):
                continue
            if pd.isna(ltp) or ltp <= 0:
                continue
            series[(exp, k)].append((d, ltp))

    sessions = sorted(close)
    idx_pos = {d: i for i, d in enumerate(sessions)}

    confirmed, diverged = [], []
    contracts_used = 0
    for (exp, k), pts in series.items():
        pts = sorted(pts)
        if len(pts) < MIN_DAYS:
            continue
        contracts_used += 1
        dates = [p[0] for p in pts]
        ltps = [p[1] for p in pts]
        for i in range(LOOKBACK, len(pts)):
            d = dates[i]
            pos = idx_pos.get(d)
            if pos is None or pos + FWD >= len(sessions):
                continue
            # the index over the same lookback window of SESSIONS
            win = sessions[max(0, pos - LOOKBACK):pos + 1]
            idx_hi = max(close[x] for x in win)
            spot = close[d]
            if spot < idx_hi:            # not at an index high - the claim does not apply
                continue
            opt_hi = max(ltps[max(0, i - LOOKBACK):i + 1])
            opt_now = ltps[i]
            try:
                fwd = (float(close[sessions[pos + FWD]]) / float(spot) - 1) * 100
            except (TypeError, ValueError, ZeroDivisionError):
                continue
            if opt_now >= opt_hi:
                confirmed.append(fwd)
            else:
                diverged.append(fwd)

    n_c = len(confirmed)
    n_d = len(diverged)
    if n_c + n_d < 10:
        raise SystemExit(f"only {n_c + n_d} observations - too few to report")

    def stat(v):
        v = [x for x in v if isinstance(x, (int, float))]
        if not v:
            return {"n": 0, "mean_fwd_pct": None, "median_fwd_pct": None, "up_pct": None}
        return {"n": len(v), "mean_fwd_pct": round(statistics.mean(v), 3),
                "median_fwd_pct": round(statistics.median(v), 3),
                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}

    out = {
        "contracts_used": contracts_used,
        "lookback_sessions": LOOKBACK, "forward_sessions": FWD,
        "confirmed": stat(confirmed),
        "diverged": stat(diverged),
        "difference_pts": round(statistics.mean(confirmed) - statistics.mean(diverged), 3)
                          if n_c and n_d else None,
        "confirmed_zero": n_c == 0,
        "note": ("Each contract is one strike and one expiry, followed across the sessions it exists, "
                 "so 'a new high' compares the same instrument with itself. Contracts live about a "
                 "week in this data, which makes the forward window short and the sample small - the "
                 "counts are beside every figure. Divergence is only counted on days when the index "
                 "was itself at a high over the same lookback."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    def show(label, st):
        if st["n"] == 0:
            print(f"  {label:<36} n=0")
        else:
            print(f"  {label:<36} n={st['n']:<4} mean {st['mean_fwd_pct']:+.3f}%  up {st['up_pct']}%")

    print(f"{contracts_used} fixed contracts, {LOOKBACK}-session lookback, {FWD} sessions ahead\n")
    show("index high, option ALSO at a high:", out["confirmed"])
    show("index high, option NOT at a high:", out["diverged"])
    if out["difference_pts"] is not None:
        print(f"\n  difference: {out['difference_pts']:+.3f} points")
    if n_c == 0:
        print("\n  NO CONFIRMED CASE AT ALL. That is not a finding about the market - it is a finding")
        print("  about the test. A call option loses time value every session, so its high is almost")
        print("  always in its past; 'the option did not make a new high' is therefore true by")
        print("  construction on nearly every day. A signal that is true whenever the contract is")
        print("  decaying cannot distinguish a trap from ordinary theta.")
        print("\n  The claim needs the option to be able to make a new high, which means comparing")
        print("  implied volatility or the premium against time value removed - not the raw price.")
    else:
        print("\n  The claim predicts divergence leads to weaker forward returns. A negative difference")
        print("  supports it; a difference near zero means the signal carries nothing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
