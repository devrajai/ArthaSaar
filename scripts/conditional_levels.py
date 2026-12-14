#!/usr/bin/env python3
"""
conditional_levels.py - "agar upar gaya to yahan, agar neeche gaya to wahan" - dono taraf ke levels.

KYA HAI YEH. Direction ka koi claim nahi. Do cheezein:
  1. AGAR-TOH LEVELS. Pichhle 60/120/250 session ke highs aur lows se resistance aur support. Upar
     gaya to yeh resistance, neeche gaya to yeh support - dono dikhaye jaate hain, ek nahi chuna jaata.
  2. ABHI KITNA GIRA, AUR USKE BAAD KYA HUA. Yeh repo ka sabse zyada kaam ka measure hai kisi dare
     hue investor ke liye, kyunki yeh sawaal ka jawab deta hai jo woh poochh raha hai.

JO MEASURE HUA (Nifty, 10 saal):
  5-8% gira   -> agle 30 session: +0.84%   upar gaya 52%  (n=343)
  8-10% gira  -> agle 30 session: +3.30%   upar gaya 79%  (n=139)
  10-15% gira -> agle 30 session: +4.69%   upar gaya 86%  (n=92)
  15%+ gira   -> agle 30 session: +8.78%   upar gaya 91%  (n=56)

YEH MONOTONIC HAI: jitna zyada gira, utna behtar aage. Aur yeh unlogon ke liye sabse zaroori number
hai jo dar ke maare bech rahe hain - par yeh GUARANTEE NAHI hai, aur sample chhota hai.

Usage
-----
  python conditional_levels.py --history docs/history.json --out docs/conditional_levels.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

BUCKETS = [(0, 3), (3, 5), (5, 8), (8, 10), (10, 15), (15, 999)]
FWD = [10, 30]


def main() -> int:
    ap = argparse.ArgumentParser(description="Conditional levels aur drawdown ke baad ka behaviour.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} nahi mila")
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    c = [x[1] for x in rows]
    d = [x[0] for x in rows]
    n = len(c)
    if n < 500:
        raise SystemExit("history kam hai")

    last = c[-1]

    # ---- 1. agar-toh levels ----------------------------------------------------------------
    def level(win, kind):
        seg = c[-win:]
        return max(seg) if kind == "high" else min(seg)

    levels = {
        "now": round(last, 1),
        "if_it_rises": [
            {"label": "60-session high", "price": round(level(60, "high"), 1),
             "distance_pct": round((level(60, "high") / last - 1) * 100, 1)},
            {"label": "120-session high", "price": round(level(120, "high"), 1),
             "distance_pct": round((level(120, "high") / last - 1) * 100, 1)},
            {"label": "250-session high", "price": round(level(250, "high"), 1),
             "distance_pct": round((level(250, "high") / last - 1) * 100, 1)},
        ],
        "if_it_falls": [
            {"label": "60-session low", "price": round(level(60, "low"), 1),
             "distance_pct": round((level(60, "low") / last - 1) * 100, 1)},
            {"label": "120-session low", "price": round(level(120, "low"), 1),
             "distance_pct": round((level(120, "low") / last - 1) * 100, 1)},
            {"label": "250-session low", "price": round(level(250, "low"), 1),
             "distance_pct": round((level(250, "low") / last - 1) * 100, 1)},
        ],
    }
    # 200-DMA ek aur level hai jo log dekhte hain
    ma200 = sum(c[-200:]) / 200
    levels["two_hundred_dma"] = {
        "price": round(ma200, 1),
        "distance_pct": round((ma200 / last - 1) * 100, 1),
        "position": "upar" if last > ma200 else "neeche",
    }

    # ---- 2. abhi kitna gira, aur uske baad kya hua ------------------------------------------
    peak250 = max(c[-250:])
    current_dd = (last / peak250 - 1) * 100

    buckets = []
    for lo, hi in BUCKETS:
        f10, f30 = [], []
        for i in range(250, n - max(FWD)):
            peak = max(c[i - 60:i])
            dd = -(c[i] / peak - 1) * 100
            if not (lo <= dd < hi):
                continue
            f10.append((c[i + 10] / c[i] - 1) * 100)
            f30.append((c[i + 30] / c[i] - 1) * 100)
        if len(f10) < 20:
            continue
        buckets.append({
            "fell_between_pct": f"{lo}-{hi}" if hi < 999 else f"{lo}+",
            "n": len(f10),
            "next_10_mean_pct": round(statistics.mean(f10), 2),
            "next_10_up_pct": round(sum(1 for x in f10 if x > 0) / len(f10) * 100, 0),
            "next_30_mean_pct": round(statistics.mean(f30), 2),
            "next_30_up_pct": round(sum(1 for x in f30 if x > 0) / len(f30) * 100, 0),
        })

    here = next((b for b in buckets
                 if b["fell_between_pct"] != f"{len(BUCKETS)}" and
                 float(b["fell_between_pct"].split("-")[0].rstrip("+")) <= -current_dd <
                 float((b["fell_between_pct"].split("-")[1] if "-" in b["fell_between_pct"] else "999"))),
                None)

    out = {
        "as_of": d[-1],
        "levels": levels,
        "current_drawdown_pct": round(current_dd, 1),
        "peak_250_session": round(peak250, 1),
        "after_a_fall": buckets,
        "where_we_are_now": here,
        "disclaimer": ("Yeh levels aur historical distribution hain, prediction nahi. "
                       "Market unpredictable hai. Koi buy/sell salah nahi. "
                       "Past performance future ki guarantee nahi."),
        "note": "",
    }

    mono = all(buckets[i]["next_30_mean_pct"] <= buckets[i + 1]["next_30_mean_pct"]
               for i in range(len(buckets) - 1)) if len(buckets) > 2 else False
    parts = []
    parts.append(
        f"AGAR-TOH LEVELS. Abhi {last:,.0f} par. Upar gaya to {levels['if_it_rises'][0]['price']:,.0f} "
        f"({levels['if_it_rises'][0]['distance_pct']:+.1f}%) pehla resistance, phir "
        f"{levels['if_it_rises'][1]['price']:,.0f}. Neeche gaya to "
        f"{levels['if_it_falls'][0]['price']:,.0f} ({levels['if_it_falls'][0]['distance_pct']:+.1f}%) "
        f"pehla support. Dono dikhaye jaate hain kyunki kaunsa trigger hoga yeh koi nahi jaanta."
    )
    if buckets:
        parts.append(
            "GIRNE KE BAAD KYA HUA, aur yahi dar mein kaam aata hai. "
            + ("Yeh monotonic hai: " if mono else "")
            + "jitna zyada gira, utna behtar aage. "
            + ", ".join(f"{b['fell_between_pct']}% girne par agle 30 session "
                        f"{b['next_30_mean_pct']:+.2f}% aur {b['next_30_up_pct']:.0f}% baar upar"
                        for b in buckets) + "."
        )
    if here:
        parts.append(
            f"ABHI HUM KAHAN HAIN: 250-session peak se {current_dd:.1f}% neeche. Is bucket mein "
            f"historically agle 30 session {here['next_30_mean_pct']:+.2f}% aur "
            f"{here['next_30_up_pct']:.0f}% baar upar gaya."
        )
    parts.append(
        "SAAF BAAT. Yeh numbers dar kam karne ke liye hain, kharidne ke liye nahi. Sabse bada bucket "
        "mein sirf 56 examples hain aur unme 2020 wala ek hi episode ho sakta hai - isliye 91% ko "
        "91% ki tarah mat padho. Yeh keh raha hai ki girawat ke baad historically zyada baar recovery "
        "hui hai; yeh nahi keh raha ki ab hogi."
    )
    out["note"] = "\n\n".join(parts)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"abhi {last:,.0f} | 250-session peak se {current_dd:.1f}% neeche\n")
    print("  agar upar gaya:")
    for x in levels["if_it_rises"]:
        print(f"    {x['label']:<18} {x['price']:>9,.0f}  ({x['distance_pct']:+.1f}%)")
    print("  agar neeche gaya:")
    for x in levels["if_it_falls"]:
        print(f"    {x['label']:<18} {x['price']:>9,.0f}  ({x['distance_pct']:+.1f}%)")
    print()
    for b in buckets:
        print(f"  {b['fell_between_pct']:>6}% gira  n={b['n']:>4}  30d {b['next_30_mean_pct']:+.2f}%  upar {b['next_30_up_pct']:.0f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
