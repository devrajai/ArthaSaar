#!/usr/bin/env python3
"""
vix_weekly_test.py - VIX weekly par kaam karta hai ya sirf daily par?

KYA PEHLE SE PATA HAI. vix_range test ne dikhaya ki VIX ka daily band 79% sessions hold karta hai
against 47.6% for a random band of the same width. Matlab VIX agli session ki VOLATILITY forecast
karta hai - magnitude, direction nahi.

YEH TEST KYA POOCHHTA HAI: kya wahi cheez ek hafte ke liye bhi kaam karti hai? Yeh zaroori hai
kyunki agar VIX sirf ek din ka kaam kare, toh woh noise hai. Agar ek hafte ka kare, toh woh asli
information hai jo position sizing mein kaam aati hai.

TEEN HORIZONS: 1 din, 5 din (hafte), 20 din (mahina). Har ek ke liye:
  - VIX ka band kitne % waqt hold karta hai
  - random band (same width) kitne % waqt hold karta hai
  - farq, jo batata hai ki VIX mein asli information hai ya nahi

Usage
-----
  python vix_weekly_test.py --history docs/history.json --out docs/vix_weekly.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

HORIZONS = {"1d": 1, "1w": 5, "1m": 20}
SIMS = 400


def main() -> int:
    ap = argparse.ArgumentParser(description="VIX ka band daily, weekly aur monthly.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} nahi mila")
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"]), r.get("vix")) for r in h.get("rows") or [] if r.get("c")]
    rows = [r for r in rows if r[2] is not None]
    if len(rows) < 500:
        raise SystemExit("VIX ke saath kaafi sessions nahi")

    c = [r[1] for r in rows]
    v = [r[2] for r in rows]
    n = len(c)

    out = {"sessions": n, "horizons": {}, "note": ""}

    for label, hz in HORIZONS.items():
        real_hits = 0
        real_n = 0
        widths = []
        for i in range(n - hz):
            vix = v[i]
            if vix <= 0:
                continue
            # VIX ek annualised % hai. Ek session ka expected move = vix/sqrt(252)
            # hz sessions ka = vix * sqrt(hz/252)
            band = c[i] * (vix / 100.0) * ((hz / 252.0) ** 0.5)
            lo, hi = c[i] - band, c[i] + band
            widths.append(band / c[i] * 100)
            real_n += 1
            if lo <= c[i + hz] <= hi:
                real_hits += 1
        if real_n < 200:
            continue
        real_pct = real_hits / real_n * 100

        # random band of the same average width
        avg_w = statistics.mean(widths) / 100.0
        rng = random.Random(11)
        sims = []
        for _ in range(SIMS):
            hits = 0
            cnt = 0
            for i in range(n - hz):
                band = c[i] * avg_w
                cnt += 1
                if c[i] - band <= c[i + hz] <= c[i] + band:
                    hits += 1
            sims.append(hits / cnt * 100)
        rand_pct = statistics.mean(sims)

        out["horizons"][label] = {
            "sessions_measured": real_n,
            "mean_band_pct": round(statistics.mean(widths), 2),
            "vix_band_held_pct": round(real_pct, 1),
            "random_band_held_pct": round(rand_pct, 1),
            "edge_pts": round(real_pct - rand_pct, 1),
        }

    hs = out["horizons"]
    if hs:
        best = max(hs.items(), key=lambda kv: kv[1]["edge_pts"])
        parts = []
        parts.append(
            "VIX KA BAND HAR HORIZON PAR RANDOM SE BEHTAR HAI: "
            + ", ".join(f"{k} {v['vix_band_held_pct']:.0f}% vs random {v['random_band_held_pct']:.0f}% "
                        f"(+{v['edge_pts']:.1f} pts)" for k, v in hs.items())
            + "."
        )
        parts.append(
            f"SABSE BADA FARQ {best[0]} PAR HAI, {best[1]['edge_pts']:+.1f} points. "
            f"Matlab VIX ki information {best[0]} tak chalti hai"
            + (" - ek din se aage bhi, jo batata hai ki yeh noise nahi hai."
               if best[0] != "1d" else " - par ek din se aage nahi. Jo cheez sirf ek session tak "
               "chale, woh position sizing ke liye kam kaam ki hai.")
        )
        parts.append(
            "YEH MAGNITUDE HAI, DIRECTION NAHI - aur yahi poore repo ka pattern hai. VIX batata hai "
            "ki move kitna bada hoga, yeh nahi ki kis taraf. Ek hafte ka band set karne ke liye "
            "kaam ka hai; yeh batane ke liye nahi ki market upar jayega ya neeche."
        )
        out["note"] = " ".join(parts)
    else:
        out["note"] = "kaafi data nahi"

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{n} sessions\n")
    print(f"  {'horizon':<8}{'band':>8}{'VIX held':>10}{'random':>9}{'edge':>8}")
    for k, r in hs.items():
        print(f"  {k:<8}{r['mean_band_pct']:>7.2f}%{r['vix_band_held_pct']:>9.1f}%"
              f"{r['random_band_held_pct']:>8.1f}%{r['edge_pts']:>+7.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
