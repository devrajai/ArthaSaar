#!/usr/bin/env python3
"""
intraday_three_tests.py - teen sawaal jo sirf intraday data se poochhe ja sakte hain.

YEH TEENO 6 HAFTE KE DATA PAR NAHI HO SAKTE THE. 2 saal, 2,661 stocks, 99 lakh hourly bars.

1. GAP FILL. Stock gap-up khulta hai - din mein woh gap bharta hai ya nahi? Yeh har intraday
   trader ka pehla sawaal hai.

2. BTST. Aaj 3:15 par khareedo, kal 9:15 par bech do. "Buy Today Sell Tomorrow" - naam hi strategy
   jaisa hai. 2 saal par naapa.

3. OVERNIGHT vs INTRADAY. Din ka return kahan banta hai - raat mein ya 9:15 se 3:30 ke beech?
   Agar raat mein banta hai to intraday trading bekaar hai, aur agar din mein banta hai to overnight
   holding bekaar hai. Dono nahi ho sakte.

COST. 0.17% round trip, jo repo ke baaki tests mein hai.

Usage
-----
  python intraday_three_tests.py --parquet hourly_2y.parquet --out docs/intraday_three.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

COST = 0.17
MIN_N = 2000


def main() -> int:
    ap = argparse.ArgumentParser(description="Gap fill, BTST and the overnight share of return.")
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
    print(f"rows: {pf.metadata.num_rows:,} | streaming per symbol")

    # gap fill
    gap_up_n = gap_up_filled = 0
    gap_dn_n = gap_dn_filled = 0
    # BTST and overnight
    btst, overnight, intraday = [], [], []
    per_sym = 0
    cur, buf = None, []

    def flush(g):
        nonlocal gap_up_n, gap_up_filled, gap_dn_n, gap_dn_filled, per_sym
        g = g.dropna(subset=["open", "high", "low", "close"]).sort_values("datetime")
        if len(g) < 200:
            return
        g = g[g["close"] > 0]
        if len(g) < 200:
            return

        day = g["datetime"].dt.date
        agg = g.groupby(day).agg(o=("open", "first"), h=("high", "max"),
                                 l=("low", "min"), c=("close", "last"),
                                 n=("close", "size")).reset_index()
        agg = agg[agg["n"] >= 4]          # a real session, not a stub
        if len(agg) < 50:
            return
        per_sym += 1

        o = agg["o"].to_numpy("float64"); h = agg["h"].to_numpy("float64")
        lo = agg["l"].to_numpy("float64"); c = agg["c"].to_numpy("float64")
        prev_c = np.concatenate([[np.nan], c[:-1]])

        with np.errstate(invalid="ignore", divide="ignore"):
            gap = (o - prev_c) / prev_c * 100

        # 1. GAP FILL: did the session trade back through the previous close?
        up = (gap > 0.5) & np.isfinite(gap)
        dn = (gap < -0.5) & np.isfinite(gap)
        gap_up_n += int(up.sum())
        gap_up_filled += int((lo[up] <= prev_c[up]).sum())      # the gap was closed
        gap_dn_n += int(dn.sum())
        gap_dn_filled += int((h[dn] >= prev_c[dn]).sum())

        # 2. BTST: today's close to tomorrow's open
        with np.errstate(invalid="ignore", divide="ignore"):
            bt = (o[1:] - c[:-1]) / c[:-1] * 100
        bt = bt[np.isfinite(bt)]
        if len(bt) >= 50:
            btst.append(bt.astype("float32"))

        # 3. OVERNIGHT vs INTRADAY on the same sessions
        with np.errstate(invalid="ignore", divide="ignore"):
            on = (o[1:] - c[:-1]) / c[:-1] * 100          # close to next open
            iday = (c[1:] - o[1:]) / o[1:] * 100          # next open to next close
        m = np.isfinite(on) & np.isfinite(iday)
        if m.sum() >= 50:
            overnight.append(on[m].astype("float32"))
            intraday.append(iday[m].astype("float32"))

    for b in pf.iter_batches(batch_size=300_000,
                             columns=["symbol", "datetime", "open", "high", "low", "close"]):
        d = b.to_pandas()
        for sym, g in d.groupby("symbol", sort=False):
            if sym != cur:
                if cur is not None:
                    flush(pd.concat(buf, ignore_index=True))
                cur, buf = sym, []
            buf.append(g)
    if cur is not None:
        flush(pd.concat(buf, ignore_index=True))

    print(f"symbols used: {per_sym:,}\n")

    out = {"cost_pct": COST, "symbols": per_sym, "tests": {}, "note": ""}
    lines = []

    # ---- 1. gap fill -------------------------------------------------------------------
    if gap_up_n and gap_dn_n:
        fu = 100 * gap_up_filled / gap_up_n
        fd = 100 * gap_dn_filled / gap_dn_n
        out["tests"]["gap_fill"] = {
            "gap_up_n": gap_up_n, "gap_up_filled_pct": round(fu, 1),
            "gap_down_n": gap_dn_n, "gap_down_filled_pct": round(fd, 1),
            "what": "a gap above 0.5 per cent, and whether the session traded back through the "
                    "previous close",
        }
        print(f"1. GAP FILL")
        print(f"   gap up   {gap_up_n:>8,} days | filled {fu:>5.1f}%")
        print(f"   gap down {gap_dn_n:>8,} days | filled {fd:>5.1f}%")
        lines.append(f"A gap up of more than half a per cent filled the same session "
                     f"{fu:.1f} per cent of the time across {gap_up_n:,} days, and a gap down "
                     f"{fd:.1f} per cent across {gap_dn_n:,}.")

    # ---- 2. BTST -----------------------------------------------------------------------
    if btst:
        b = np.concatenate(btst)
        if len(b) >= MIN_N:
            mean = float(b.mean()); win = 100 * float((b > 0).mean())
            net = mean - COST
            out["tests"]["btst"] = {
                "n": int(len(b)), "mean_pct": round(mean, 4), "win_pct": round(win, 1),
                "median_pct": round(float(np.median(b)), 4),
                "net_after_cost_pct": round(net, 4),
                "verdict": "survives" if net > 0 else "fails",
            }
            print(f"\n2. BTST (buy at close, sell at next open)")
            print(f"   n {len(b):,} | mean {mean:+.4f}% | median {np.median(b):+.4f}% | "
                  f"win {win:.1f}% | net {net:+.4f}% -> "
                  f"{'survives' if net > 0 else 'fails'}")
            lines.append(f"Buying at the close and selling at the next open returned {mean:+.4f} per "
                         f"cent on average over {len(b):,} overnight holds, with a median of "
                         f"{np.median(b):+.4f} and {win:.1f} per cent positive. After the {COST} per "
                         f"cent round trip that is {net:+.4f} per cent.")

    # ---- 3. overnight vs intraday ------------------------------------------------------
    if overnight:
        on = np.concatenate(overnight); idy = np.concatenate(intraday)
        if len(on) >= MIN_N:
            om, im = float(on.mean()), float(idy.mean())
            out["tests"]["overnight_vs_intraday"] = {
                "n": int(len(on)),
                "overnight_mean_pct": round(om, 4),
                "intraday_mean_pct": round(im, 4),
                # A SHARE OF A NEGATIVE TOTAL IS NONSENSE. om/(om+im) gave 765.7 per cent when the
                # intraday leg was negative - a number that cannot mean anything. The useful
                # statement is simply whether the whole return sits overnight, which the two means
                # already say.
                "overnight_carries_all": bool(om > 0 and im < 0),
            }
            print(f"\n3. OVERNIGHT vs INTRADAY (same sessions)")
            print(f"   overnight {om:+.4f}% | intraday {im:+.4f}% | "
                  + ("all of the return sits overnight" if om > 0 > im else "mixed"))
            lines.append(f"On the same sessions the overnight return averaged {om:+.4f} per cent and "
                         f"the intraday return {im:+.4f}.")

    out["caveats"] = [
        "Equal weighted, so micro caps dominate the sample. Their quoted open is often not a price "
        "you could have traded - the spread alone can exceed the 0.36 per cent overnight return.",
        "Survivorship: only stocks still listed are here. Companies that died are absent, and they "
        "died by falling.",
        "The BTST figure is the unconditional overnight drift, not a signal. It says holding "
        "overnight paid; it does not say which stock to hold, and buying all 2,447 every night is "
        "not a strategy anyone can run.",
        "An overnight hold is one bar, so these observations are close to independent - unlike the "
        "overlapping windows that weaken the longer-horizon tests.",
    ]

    out["note"] = ("All three need intraday bars and none of them could run on the six-week file. "
                   "A session is counted only when it has at least four hourly bars, so a half day "
                   "or a data stub cannot masquerade as a full day. Cost is 0.17 per cent round "
                   "trip, the same figure used elsewhere in this repo. " + " ".join(lines))

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
