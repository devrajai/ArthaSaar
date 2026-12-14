#!/usr/bin/env python3
"""
astro_vs_random.py - astrology claims ke hit rate ko random dates ke saamne rakhta hai.

KYA NAYA HAI YEHAN. Pehle main astro_calendar_test.py mein 27 Nakshatras test kar chuka hoon aur
kuch nahi bacha. Par woh sawaal alag tha: "kya calendar divisions mein signal hai". Yeh sawaal alag
hai: "jo claims actually kiye gaye, woh sach hue ya nahi, aur woh random guessing se behtar hai ya
nahi".

KYUN RANDOM BASELINE ZAROORI HAI. 6 mein se 4 sahi = 67%. Yeh accha lagta hai. Par agar aap 10
random dates utha kar "upar jayega" bol dein, toh bhi kuch sahi honge - kyunki market historically
~55% din upar jaata hai. Isliye asli sawaal yeh hai: 67% 55% se kitna behtar hai, aur us farq ko
6 observations support karti hain ya nahi.

Usage
-----
  python astro_vs_random.py --astro docs/astro_predictions.json --history docs/history.json --out docs/astro_vs_random.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Astrology hit rate vs random dates.")
    ap.add_argument("--astro", default="docs/astro_predictions.json")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    idx = {d: c for d, c in rows}
    sess = [d for d, _ in rows]
    nxt = {sess[i]: sess[i + 1] for i in range(len(sess) - 1)}

    # the base rate: how often did the market go up on any given day
    ups = sum(1 for i in range(1, len(rows)) if rows[i][1] > rows[i - 1][1])
    base_up = ups / (len(rows) - 1) * 100

    ap_ = Path(args.astro)
    if not ap_.exists():
        raise SystemExit(f"{ap_} nahi mila")
    a = json.loads(ap_.read_text())
    preds = a.get("predictions") or []

    scored = []
    for p in preds:
        d = p.get("predicted_for")
        direction = (p.get("stated_direction") or "").lower()
        if not d or direction not in ("up", "down"):
            continue
        # the outcome is the next session's move from that date
        if d not in nxt:
            continue
        cur, nx = idx.get(d), idx.get(nxt[d])
        if cur is None or nx is None:
            continue
        moved_up = nx > cur
        right = (moved_up and direction == "up") or ((not moved_up) and direction == "down")
        scored.append({"date": d, "said": direction, "moved": "up" if moved_up else "down",
                       "right": right})

    if not scored:
        raise SystemExit("koi dated directional claim nahi mila")

    hits = sum(1 for s in scored if s["right"])
    hit_pct = hits / len(scored) * 100

    # random baseline: pick the same number of random dates, always say "up", and count hits
    rng = random.Random(11)
    sims = []
    dates = sess[:-1]
    for _ in range(2000):
        pick = rng.sample(dates, len(scored))
        h_ = sum(1 for d in pick if idx[nxt[d]] > idx[d])
        sims.append(h_ / len(pick) * 100)
    sims.sort()
    better = sum(1 for x in sims if x < hit_pct) / len(sims) * 100

    # and the p-value style reading: how often does random reach this hit rate
    reach = sum(1 for x in sims if x >= hit_pct) / len(sims) * 100

    out = {
        "dated_directional_claims": len(scored),
        "hits": hits,
        "hit_pct": round(hit_pct, 1),
        "market_base_up_pct": round(base_up, 1),
        "random_always_up_median_pct": round(statistics.median(sims), 1),
        "random_reaches_this_pct": round(reach, 1),
        "beats_random_pct": round(better, 1),
        "claims": scored,
        "note": "",
    }
    out["note"] = (
        f"{hits} of {len(scored)} sahi — {hit_pct:.0f}%. Par market apne aap "
        f"{base_up:.1f}% din upar jaata hai, isliye 'upar jayega' bolna already "
        f"{base_up:.0f}% ke aas paas hota hai. Random dates par always-up strategy ka median "
        f"{statistics.median(sims):.0f}% nikalta hai. {hit_pct:.0f}% ko random 2000 runs mein "
        f"{reach:.0f}% baar chhua ja sakta hai.\n\n"
        + (f"YEH CHANCE SE ALAG NAHI HAI. {len(scored)} observations se koi hit rate nahi banta — "
           f"6 calls mein 4 sahi aur 6 calls mein 2 sahi dono chance se aate hain. Yeh record hai, "
           f"rate nahi, aur record ko rate ki tarah padhna hi woh galti hai jisse yeh repo bachna "
           f"chahta hai."
           if reach > 5 else
           f"YEH CHANCE SE ALAG DIKH RAHA HAI, par {len(scored)} observations bahut kam hain — "
           f"ek record jo 5% se kam baar random mein aata hai abhi bhi ek hypothesis hai, finding nahi.")
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(scored)} dated claims | {hits} sahi = {hit_pct:.0f}%")
    print(f"  market base rate (any day up): {base_up:.1f}%")
    print(f"  random dates, always up:       {statistics.median(sims):.0f}%")
    print(f"  random isse {reach:.0f}% baar pahunchta hai")
    for s in scored[:8]:
        print(f"    {s['date']}  said {s['said']:<4}  moved {s['moved']:<4}  {'OK' if s['right'] else 'X'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
