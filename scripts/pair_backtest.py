#!/usr/bin/env python3
"""
pair_backtest.py - the pair list tested across ten years, not the last hundred sessions.

WHAT CHANGES WITH TEN YEARS. series.json holds 120 closes, so the first backfill could only test
about sixty usable days - one market regime, and a period where a 67 per cent win rate might be luck
or might be the autumn of 2026. data/stock_history carries 2,471 sessions per symbol, which is ten
years and several regimes: a pandemic crash, a two-year rally, a flat year.

A RESULT THAT HOLDS ACROSS REGIMES IS WORTH SOMETHING. A result that only holds in one is a
description of that one.

THE DISTINCTION IS KEPT FROM THE LEDGER. A z-score can return to zero because the spread moved back,
which is the trade working, or because the 60-day mean slid to the ratio, which is the z reading zero
while the money is lost. Reporting the win rate without that split is the half-truth this whole
series of scripts exists to avoid.

Usage
-----
  python pair_backtest.py --pairs data/pairs_289.txt --candles data/stock_history
  python pair_backtest.py --pairs data/pairs_289.txt --out docs/pair_backtest.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

WINDOW = 60        # lookback the z-score is computed over
HORIZON = 20       # sessions a signal is given to resolve
ENTRY = 2.0        # |z| at which a signal fires

RENAMES = {
    "BAJAJ_AUTO": "BAJAJ-AUTO", "M_M": "M&M", "NAM_INDIA": "NAM-INDIA", "GVT_D": "GVT&D",
    # ADANISOL IS ADANI ENERGY SOLUTIONS, NOT ADANI ENTERPRISES. The source abbreviates Adani Energy
    # Solutions - formerly Adani Transmission - as ADANISOL, and this mapped it to ADANIENT, a
    # different company. Both tickers exist and both have long histories, so the pairing silently
    # resolved to a real stock: the test ran, produced numbers, and every one of them was about the
    # wrong company.
    "ADANISOL": "ADANIENSOL", "JJUVANSFB": "UJJIVANSFB", "PREMIERE": "PREMIERENE",
}
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"}


def _np():
    try:
        import numpy as np
        return np
    except ImportError:
        raise SystemExit("numpy is required")


def load_pairs(path: Path):
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if "/" not in line or line.startswith("#"):
            continue
        a, b = [x.strip() for x in line.split("/", 1)]
        if a and b:
            out.append((a, b))
    return out


def closes(candles: Path, sym: str):
    """Date-indexed closes for one symbol, or None when the file is absent."""
    import pandas as pd
    sym = RENAMES.get(sym, sym)
    for name in (f"{sym}_NS.parquet", f"{sym}.NS_NS.parquet"):
        f = candles / name
        if f.exists():
            try:
                df = pd.read_parquet(f, columns=["date", "close"]).dropna()
            except Exception:
                return None
            if df.empty:
                return None
            df["date"] = df["date"].astype(str).str[:10]
            return df.set_index("date")["close"].astype(float)
    return None


def run_pair(a_s, b_s, np):
    """Every z-crossing in the overlapping history of two symbols, scored."""
    common = a_s.index.intersection(b_s.index)
    if len(common) < WINDOW + HORIZON + 5:
        return None
    common = common.sort_values()
    a = a_s.reindex(common).to_numpy(float)
    b = b_s.reindex(common).to_numpy(float)
    ok = (b > 0) & (a > 0)
    if ok.sum() < WINDOW + HORIZON + 5:
        return None
    a, b, dates = a[ok], b[ok], common[ok]
    ratio = a / b
    n = len(ratio)
    if n < WINDOW + HORIZON + 2:
        return None

    rows = []
    for i in range(WINDOW, n - HORIZON):
        w = ratio[i - WINDOW:i]
        mean = float(np.mean(w))
        sd = float(np.std(w))
        if sd == 0:
            continue
        z = (ratio[i] - mean) / sd
        if abs(z) < ENTRY:
            continue
        later = float(ratio[i + HORIZON])
        mean_later = float(np.mean(ratio[i + HORIZON - WINDOW:i + HORIZON]))
        long_a = z < 0
        r_move = (later - ratio[i]) / ratio[i] * 100
        pnl = r_move if long_a else -r_move
        m_move = (mean_later - mean) / mean * 100 if mean else 0.0
        gap0, gap1 = abs(ratio[i] - mean), abs(later - mean_later)
        if gap1 < gap0:
            why = "spread reverted" if abs(r_move) >= abs(m_move) else "the mean moved to the ratio"
        else:
            why = "neither - the gap widened"
        rows.append((str(dates[i])[:10], round(z, 2), round(pnl, 3), why,
                     "win" if pnl > 0 else "loss"))
    return rows or None


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the pair list across the full history held.")
    ap.add_argument("--pairs", default="data/pairs_289.txt")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    np = _np()
    pp = Path(args.pairs)
    if not pp.exists():
        raise SystemExit(f"{pp} not found")
    pairs = load_pairs(pp)
    candles = Path(args.candles)
    if not candles.exists():
        raise SystemExit(f"{candles} not found")

    cache = {}

    def get(sym):
        if sym not in cache:
            cache[sym] = closes(candles, sym)
        return cache[sym]

    per_pair = {}
    skipped = {"index": 0, "no_data": 0, "too_short": 0}
    all_rows = []
    for i, (a, b) in enumerate(pairs, 1):
        if a in INDICES or b in INDICES:
            skipped["index"] += 1
            continue
        sa, sb = get(a), get(b)
        if sa is None or sb is None:
            skipped["no_data"] += 1
            continue
        r = run_pair(sa, sb, np)
        if not r:
            skipped["too_short"] += 1
            continue
        per_pair[f"{a}/{b}"] = r
        all_rows.extend(r)
        if i % 40 == 0:
            print(f"  ... {i}/{len(pairs)}", flush=True)

    if not all_rows:
        raise SystemExit("no pair produced a result")

    wins = sum(1 for r in all_rows if r[4] == "win")
    why = {}
    for r in all_rows:
        why[r[3]] = why.get(r[3], 0) + 1
    pnls = [r[2] for r in all_rows]
    dates = sorted(r[0] for r in all_rows)

    ranked = sorted(per_pair.items(),
                    key=lambda kv: -sum(1 for r in kv[1] if r[4] == "win") / len(kv[1]))
    out = {
        "pairs_in_list": len(pairs), "pairs_tested": len(per_pair),
        "skipped": skipped,
        "crossings": len(all_rows), "wins": wins,
        "win_pct": round(wins / len(all_rows) * 100, 1),
        "median_pnl_pct": round(statistics.median(pnls), 2),
        "mean_pnl_pct": round(statistics.mean(pnls), 2),
        "why": {k: {"count": v, "pct": round(v / len(all_rows) * 100, 1)} for k, v in why.items()},
        "first_signal": dates[0], "last_signal": dates[-1],
        "window": WINDOW, "horizon": HORIZON, "entry": ENTRY,
        "best": [{"pair": k, "win_pct": round(sum(1 for r in v if r[4] == "win") / len(v) * 100, 1),
                  "n": len(v), "median": round(statistics.median([r[2] for r in v]), 2)}
                 for k, v in ranked[:12]],
        "worst": [{"pair": k, "win_pct": round(sum(1 for r in v if r[4] == "win") / len(v) * 100, 1),
                   "n": len(v), "median": round(statistics.median([r[2] for r in v]), 2)}
                  for k, v in ranked[-12:]],
        "note": "Every z-crossing at |z| >= 2 over the history held, scored 20 sessions later. A "
                "crossing whose gap closed because the mean moved is counted as a loss, because the "
                "trade lost. Overlapping signals on one pair are not independent observations.",
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"\n{pairs_in_list_display(out)}")
    print(f"  {out['crossings']:,} crossings from {out['pairs_tested']} pairs, "
          f"{out['first_signal']} to {out['last_signal']}")
    print(f"  {out['wins']:,} won = {out['win_pct']}%   median {out['median_pnl_pct']:+.2f}%  "
          f"mean {out['mean_pnl_pct']:+.2f}%")
    print(f"  skipped: {skipped['index']} index pairs, {skipped['no_data']} missing data, "
          f"{skipped['too_short']} too short")
    print("\n  how the gap closed:")
    for k, v in sorted(out["why"].items(), key=lambda x: -x[1]["count"]):
        print(f"    {k:<34}{v['count']:>7,}  ({v['pct']}%)")
    print("\n  best pairs:")
    for b in out["best"][:5]:
        print(f"    {b['pair']:<26}{b['win_pct']:>5.0f}% of {b['n']:<5} median {b['median']:+.2f}%")
    print("  worst pairs:")
    for b in out["worst"][-5:]:
        print(f"    {b['pair']:<26}{b['win_pct']:>5.0f}% of {b['n']:<5} median {b['median']:+.2f}%")
    print("\n  A crossing whose gap closed because the mean moved is a loss, not a win.")
    print("  Overlapping signals on one pair are not independent.")
    return 0


def pairs_in_list_display(out):
    return (f"{out['pairs_tested']} of {out['pairs_in_list']} pairs tested")


if __name__ == "__main__":
    sys.exit(main())
