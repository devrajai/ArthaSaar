#!/usr/bin/env python3
"""
crypto_us_open_test.py - US stock market khulne par crypto kuch alag karta hai?

CLAIM. Crypto 24/7 chalta hai par uski liquidity aur attention US equity hours ke aas-paas aati hai.
Toh "US open ke baad crypto mein zyada movement hota hai" - aur usse trade kiya ja sakta hai.

YEH TEST 15-MINUTE PAR HI HO SAKTA HAI. 1-ghante par US open (13:30 UTC) ek bar ke beech mein girta
hai, toh uski asar dikhti hi nahi. 15-minute par woh theek 13:30 wale bar par padta hai.

DO CHEEZEIN NAAPTE HAIN
  1. VOLATILITY  - US open ke 2 ghante mein absolute move bada hai kya
  2. DIRECTION   - us window mein return poore sample se behtar hai kya

VOLATILITY KA JAWAB TRADEABLE NAHI HAI, aur file woh likhti hai. "Yahan zyada hilta hai" ek
observation hai, strategy nahi - usse paisa banane ke liye direction chahiye, aur woh alag sawaal hai.

WINDOW. US equity market 13:30 UTC (19:00 IST) par khulta hai, Monday se Friday. Yahan 13:30-15:30 UTC
dekha jata hai, aur baaki sab baseline.

Usage
-----
  python crypto_us_open_test.py --parquet intraday_900.parquet --out docs/crypto_us_open.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.20
MIN_N = 300


def main() -> int:
    ap = argparse.ArgumentParser(description="Does crypto behave differently around the US open?")
    ap.add_argument("--parquet", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.parquet)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    pf = pqmod.ParquetFile(p)
    print(f"rows: {pf.metadata.num_rows:,}")

    win_ret, win_abs, base_ret, base_abs = [], [], [], []
    per_coin = {}
    cur, buf = None, []

    def flush(coin, g):
        g = g.dropna(subset=["close"]).sort_values("datetime")
        g = g[g["close"] > 0]
        if len(g) < 500:
            return
        dtv = pd.to_datetime(g["datetime"])
        c = g["close"].to_numpy(dtype="float64")
        r = np.concatenate([[np.nan], (c[1:] / c[:-1] - 1) * 100])

        hour = dtv.dt.hour.to_numpy()
        minute = dtv.dt.minute.to_numpy()
        dow = dtv.dt.day_of_week.to_numpy()

        # 13:30 to 15:30 UTC, weekdays only - the US cash session's first two hours
        mins = hour * 60 + minute
        in_win = (mins >= 13 * 60 + 30) & (mins < 15 * 60 + 30) & (dow < 5)
        ok = np.isfinite(r)

        wr, br = r[in_win & ok], r[(~in_win) & ok]
        if len(wr) < MIN_N or len(br) < MIN_N:
            return
        win_ret.append(wr.astype("float32"))
        base_ret.append(br.astype("float32"))
        win_abs.append(np.abs(wr).astype("float32"))
        base_abs.append(np.abs(br).astype("float32"))
        per_coin[coin] = {
            "bars": int(len(r)), "window_bars": int(in_win.sum()),
            "window_abs_move_pct": round(float(np.abs(wr).mean()), 3),
            "baseline_abs_move_pct": round(float(np.abs(br).mean()), 3),
        }

    for b in pf.iter_batches(batch_size=200_000, columns=["coin", "datetime", "close"]):
        d = b.to_pandas()
        for coin, g in d.groupby("coin", sort=False):
            if coin != cur:
                if cur is not None:
                    flush(cur, pd.concat(buf, ignore_index=True))
                cur, buf = coin, []
            buf.append(g)
    if cur is not None:
        flush(cur, pd.concat(buf, ignore_index=True))

    if not win_ret:
        raise SystemExit("koi window nahi mila")

    wr = np.concatenate(win_ret); br = np.concatenate(base_ret)
    wa = np.concatenate(win_abs); ba = np.concatenate(base_abs)

    vol_ratio = float(wa.mean() / ba.mean())
    ret_edge = float(wr.mean() - br.mean())

    out = {
        "window": "13:30-15:30 UTC, Monday to Friday (US cash open, first two hours)",
        "cost_pct": COST,
        "volatility": {
            "window_mean_abs_pct": round(float(wa.mean()), 4),
            "baseline_mean_abs_pct": round(float(ba.mean()), 4),
            "ratio": round(vol_ratio, 3),
            "n_window": int(len(wa)),
            "verdict": ("more volatile" if vol_ratio > 1.10 else
                        "no real difference" if vol_ratio > 0.90 else "less volatile"),
        },
        "direction": {
            "window_mean_pct": round(float(wr.mean()), 4),
            "baseline_mean_pct": round(float(br.mean()), 4),
            "edge_pts": round(ret_edge, 4),
            "net_after_cost_pct": round(ret_edge - COST, 4),
            "n_window": int(len(wr)),
            "verdict": "survives" if ret_edge - COST > 0 else "fails",
        },
        "coins": per_coin,
    }

    print(f"\nwindow bars: {len(wr):,} | baseline: {len(br):,}")
    print(f"\nVOLATILITY")
    print(f"  window   {out['volatility']['window_mean_abs_pct']:.4f}% average absolute move")
    print(f"  baseline {out['volatility']['baseline_mean_abs_pct']:.4f}%")
    print(f"  ratio    {vol_ratio:.3f}x -> {out['volatility']['verdict']}")
    print(f"\nDIRECTION")
    print(f"  window   {out['direction']['window_mean_pct']:+.4f}% per bar")
    print(f"  baseline {out['direction']['baseline_mean_pct']:+.4f}%")
    print(f"  edge     {ret_edge:+.4f} pts | net after {COST}% cost "
          f"{ret_edge-COST:+.4f} -> {out['direction']['verdict']}")

    out["note"] = (
        f"US cash market opens at 13:30 UTC. The window is its first two hours on weekdays, which at "
        f"15-minute granularity is eight bars. Volatility in that window is {vol_ratio:.2f} times the "
        f"rest of the day - an observation, not a strategy: knowing a market will move more does not "
        f"say which way, and the direction test is the one that decides. Direction edge is "
        f"{ret_edge:+.4f} points against a {COST} per cent round trip, so "
        f"{'it survives' if ret_edge - COST > 0 else 'it does not pay for the trade'}. "
        f"This test needed 15-minute data: at hourly granularity 13:30 UTC falls inside a bar and the "
        f"window cannot be isolated.")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
