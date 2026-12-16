#!/usr/bin/env python3
"""
direct_vs_regular.py - 1% expense gap ka asli cost, naapa hua NAV par.

CLAIM. Regular plans direct se ~1% zyada TER lete hain, aur 15-20 saal mein woh lakhon ban jata hai.
Pack kehta hai "Rs 8 lakh to Rs 20+ lakh" 15,000/month SIP par.

KYA KAR RAHE HAIN. Regular plan ka NAV file mein nahi hai. Toh hum woh karte hain jo zyada honest hai:
asli direct-plan NAV lete hain, aur dekhte hain ki wahi fund 1% zyada fee ke saath kya deta. Yeh
arithmetic hai asli return par, koi anuman nahi - aur yeh woh cheez hai jo regular plan mein hoti.

DO NUMBER. Ek average fund par, ek top-quartile fund par. Kyunki gap fixed nahi hota - jo fund zyada
detA hai, uspar 1% ka nuksan bhi zyada hota hai.

Usage
-----
  python direct_vs_regular.py --nav nav.parquet --out docs/direct_vs_regular.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

GAP_PCT = 1.0          # the usual direct-to-regular expense difference
SIP = 15000.0          # the pack's own example
YEARS = (10, 15, 20)
SUSPECT = 35.0


def main() -> int:
    ap = argparse.ArgumentParser(description="What a 1% expense gap costs, on real fund returns.")
    ap.add_argument("--nav", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.nav)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    cols = ["code", "scheme", "category", "date", "nav"]
    rows = []

    def flush(g):
        g = g.dropna(subset=["nav"])
        g = g[g["nav"] > 0]
        if len(g) < 800:
            return
        g = g.sort_values("date")
        dates = pd.to_datetime(g["date"]).to_numpy()
        nav = g["nav"].to_numpy(dtype="float64")
        target = dates[-1] - np.timedelta64(int(10 * 365.25), "D")
        i = np.searchsorted(dates, target)
        if i >= len(dates) or dates[i] > target + np.timedelta64(20, "D"):
            return
        span = (dates[-1] - dates[i]) / np.timedelta64(1, "D") / 365.25
        if span < 9.5:
            return
        c = ((nav[-1] / nav[i]) ** (1 / span) - 1) * 100
        if c <= 0 or c > SUSPECT:
            return
        rows.append({"code": int(g["code"].iloc[0]), "scheme": str(g["scheme"].iloc[0])[:80],
                     "category": str(g["category"].iloc[0])[:50], "cagr_10y": round(c, 2)})

    cur, buf = None, []
    for b in pqmod.ParquetFile(p).iter_batches(batch_size=100_000, columns=cols):
        d = b.to_pandas()
        for code, g in d.groupby("code", sort=False):
            if code != cur:
                if cur is not None:
                    flush(pd.concat(buf, ignore_index=True))
                cur, buf = code, []
            buf.append(g)
    if cur is not None:
        flush(pd.concat(buf, ignore_index=True))

    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit("koi fund 10-saal ka poora nahi nikla")
    print(f"funds with a full ten-year window: {len(df):,}")

    med = float(df["cagr_10y"].median())
    q75 = float(df["cagr_10y"].quantile(0.75))
    print(f"  median 10y CAGR {med:.2f}%  |  top quartile {q75:.2f}%")

    def sip_fv(rate, years, monthly=SIP):
        i = rate / 100 / 12
        n = years * 12
        return monthly * ((pow(1 + i, n) - 1) / i) * (1 + i)

    out = {"gap_pct": GAP_PCT, "monthly_sip": SIP,
           "funds": int(len(df)), "median_cagr_10y": round(med, 2),
           "top_quartile_cagr_10y": round(q75, 2), "windows": {}}

    print(f"\nSIP of Rs {SIP:,.0f} a month, same fund, {GAP_PCT}% more expense:")
    print(f"  {'years':>6} {'at fund rate':>16} {'1% lower':>16} {'difference':>14}")
    print("  " + "-" * 56)
    for base_label, base in (("median", med), ("top quartile", q75)):
        w = {}
        for y in YEARS:
            a = sip_fv(base, y)
            b = sip_fv(base - GAP_PCT, y)
            w[f"{y}y"] = {"direct": round(a), "regular": round(b), "difference": round(a - b)}
            print(f"  {y:>6} {a:>16,.0f} {b:>16,.0f} {a-b:>14,.0f}   ({base_label} fund {base:.2f}%)")
        out["windows"][base_label.replace(" ", "_")] = {
            "cagr": round(base, 2), "rows": w,
            "difference_15y": w["15y"]["difference"],
            "difference_20y": w["20y"]["difference"],
        }
        print()

    d15 = out["windows"]["median"]["difference_15y"]
    d20 = out["windows"]["median"]["difference_20y"]
    claim_lo, claim_hi = 800000, 2000000

    # SEMANTICS, INVERTED ONCE ALREADY. The first version called this "understated" when the
    # measured figure came in below the claimed range - but a claim that promises more than the
    # arithmetic delivers is OVERSTATED, not understated. The words describe the claim, not the
    # measurement.
    if claim_lo <= d15 <= claim_hi:
        verdict = "supported"
    elif d15 < claim_lo:
        verdict = "overstated"
    else:
        verdict = "understated"
    out["verdict"] = verdict
    out["note"] = (
        f"Regular plan NAVs are not in this file, so the gap is computed rather than observed: the "
        f"same {len(df):,} direct plans measured over their own ten-year windows, then re-run with "
        f"{GAP_PCT} per cent more expense. On the median fund (a ten-year CAGR of {med:.2f} per cent) "
        f"a Rs {SIP:,.0f} monthly SIP over 15 years ends Rs {d15:,.0f} smaller and over 20 years "
        f"Rs {d20:,.0f} smaller. The circulating pack claims Rs 8 lakh to Rs 20+ lakh over 15 to 20 "
        f"years at this monthly amount. Measured, the 15-year figure is Rs {d15:,.0f} - "
        f"{'inside' if claim_lo <= d15 else 'below'} the claimed range. "
        f"The gap grows with the return, so a top-quartile fund loses more: Rs "
        f"{out['windows']['top_quartile']['difference_20y']:,.0f} over 20 years.")

    print(f"VERDICT: claim {out['verdict'].upper()} | pack says Rs 8L-20L over 15-20y")
    print(f"measured: 15y Rs {d15:,.0f} | 20y Rs {d20:,.0f}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
