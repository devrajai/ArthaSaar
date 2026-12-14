#!/usr/bin/env python3
"""
seasonality_extended.py - mahina-wise, 6-mahine aur saal-wise behaviour, har asset ke liye.

KYA NAYA HAI. Pehle maine sirf Nifty ka month-of-year test kiya tha (fusion_dimensions mein) aur
November ke alawa kuch nahi bacha. Yeh file wahi cheez zyada assets par karti hai - gold, silver,
crude, USD/INR, Bitcoin - kyunki seasonality alag-alag assets mein alag hoti hai, aur ek asset ka
pattern doosre par nahi chalta.

TEEN HORIZONS:
  mahina-wise   har mahine ka average return
 6-mahine      har 6-mahine window (Jan-Jun, Jul-Dec) ka return
  saal-wise     har saal ka return

COUNT KI HONESTY. 12 mahine x 5 assets = 60 tests. 5% bar par ~3 chance se significant dikhenge.
Isliye har table ke saath count aur corrected threshold dono diye jaate hain, aur koi bhi number
jo corrected bar clear na kare woh finding nahi hai.

Usage
-----
  python seasonality_extended.py --history docs/history.json --macro data/macro --out docs/seasonality_extended.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ALPHA = 0.05
MIN_N = 8


def z_for(p):
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def load_series(path: Path):
    if not path.exists():
        return None
    try:
        import pandas as pd
        d = pd.read_parquet(path)
        d["date"] = pd.to_datetime(d["date"])
        return d.set_index("date")["close"].sort_index()
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Month, 6-month aur yearly seasonality.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]

    import pandas as pd
    series = {"Nifty 50": pd.Series([r[1] for r in rows],
                                    index=pd.to_datetime([r[0] for r in rows])).sort_index()}
    m = Path(args.macro)
    for name, label in [("gold_futures", "Gold"), ("silver_futures", "Silver"),
                        ("crude_wti", "Crude"), ("usd_inr", "USD/INR"), ("bitcoin", "Bitcoin")]:
        s = load_series(m / f"{name}.parquet")
        if s is not None and len(s) > 1000:
            series[label] = s

    out = {"assets": {}, "monthly": {}, "half_yearly": {}, "yearly": {}, "note": ""}

    # monthly returns per asset
    monthly = {}
    for label, s in series.items():
        mo = s.resample("ME").last().pct_change().dropna() * 100
        monthly[label] = mo
        by_m = {}
        for i, name in enumerate(MONTHS, start=1):
            v = mo[mo.index.month == i]
            if len(v) < MIN_N:
                continue
            by_m[name] = {"n": len(v), "mean_pct": round(float(v.mean()), 2),
                          "median_pct": round(float(v.median()), 2),
                          "up_pct": round(float((v > 0).mean() * 100), 0)}
        out["monthly"][label] = by_m

    # count the tests and set the corrected threshold
    k = sum(len(v) for v in out["monthly"].values())
    corrected_alpha = ALPHA / max(k, 1)

    # z-score per month against that asset's own monthly distribution
    flags = 0
    for label, by_m in out["monthly"].items():
        mo = monthly[label]
        mu, sd = float(mo.mean()), float(mo.std())
        for name, r in by_m.items():
            if sd > 0:
                z = (r["mean_pct"] - mu) / (sd / math.sqrt(r["n"]))
                r["z"] = round(z, 2)
                r["clears_corrected"] = bool(abs(z) >= z_for(1 - corrected_alpha / 2))
                if r["clears_corrected"]:
                    flags += 1

    # half-yearly
    for label, s in series.items():
        hy = s.resample("6ME").last().pct_change().dropna() * 100
        by_h = {}
        for half, months in [("Jan-Jun", [1, 2, 3, 4, 5, 6]), ("Jul-Dec", [7, 8, 9, 10, 11, 12])]:
            v = hy[hy.index.month.isin(months)]
            if len(v) < 5:
                continue
            by_h[half] = {"n": len(v), "mean_pct": round(float(v.mean()), 2),
                          "up_pct": round(float((v > 0).mean() * 100), 0)}
        out["half_yearly"][label] = by_h

    # yearly
    for label, s in series.items():
        yr = s.resample("YE").last().pct_change().dropna() * 100
        out["yearly"][label] = {str(i.year): round(float(v), 1) for i, v in yr.items()}

    out["assets"] = list(series)
    out["tests"] = k
    out["corrected_threshold_z"] = round(z_for(1 - corrected_alpha / 2), 2)
    out["clears_corrected"] = flags

    # the strongest monthly finding per asset
    lines = []
    for label, by_m in out["monthly"].items():
        if not by_m:
            continue
        best = max(by_m.items(), key=lambda kv: kv[1]["mean_pct"])
        worst = min(by_m.items(), key=lambda kv: kv[1]["mean_pct"])
        lines.append(f"{label}: sabse accha mahina {best[0]} ({best[1]['mean_pct']:+.2f}%, "
                     f"{best[1]['up_pct']:.0f}% baar upar), sabse kharaab {worst[0]} "
                     f"({worst[1]['mean_pct']:+.2f}%)")
    out["note"] = (
        f"{k} MAHINA-TESTS {len(series)} ASSETS PAR. 5% bar par ~{k*ALPHA:.0f} chance se "
        f"significant dikhenge. Corrected threshold z >= {out['corrected_threshold_z']:.2f}, aur "
        f"usse {flags} clear karte hain.\n\n" + " | ".join(lines) +
        "\n\nSAAF BAAT: mahina-wise seasonality 12 observations per mahina par banti hai (10 saal = "
        "10 observations). Corrected threshold clear karne wala koi bhi number bhi ek hypothesis hai, "
        "finding nahi - aur ek asset ka pattern doosre par nahi chalta, jo khud ek warning hai."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(series)} assets | {k} month-tests | corrected z >= {out['corrected_threshold_z']:.2f}\n")
    for label, by_m in out["monthly"].items():
        print(f"  {label}:")
        for name, r in by_m.items():
            mark = " *" if r.get("clears_corrected") else ""
            print(f"    {name:<4} {r['mean_pct']:>+6.2f}%  up {r['up_pct']:>3.0f}%  n={r['n']}{mark}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
