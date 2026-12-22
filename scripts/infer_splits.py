#!/usr/bin/env python3
"""infer_splits.py - Price data se missing splits/bonus infer karo.

PROBLEM. data/corporate_actions/splits_bonuses.csv mein 495 actions hain (396 symbols), par
archive ke 899 symbols mein aise price jumps hain jo split ya bonus ke bina samjhaaye nahi ja
sakte. MELSTAR: 208.5 -> 4.25 (-98%) aur phir 4.25 -> 346.5 (+8053%). Pehla ek split hai jise
adjust nahi kiya gaya; doosra uska ulta.

Yeh har jagah chubhta hai - HV, compounder screen, charts, rule backtest. Jo return us jump ke
aas-paas banta hai wo jhooth hai.

KAISE. Split aur bonus ka ek hi asar hota hai: price NEECHE aata hai, aur ek saaf ratio mein
(1:2 par aadha, 1:10 par dasva hissa). To:

  - sirf NEECHE ke jumps dekho (price upar jana split nahi ho sakta)
  - ratio ko saaf ratios ki list par snap karo (1/2, 1/3, 1/4, 1/5, 1/10, 1/20, 1/25, 1/50)
  - 8% se zyada door ho to chhod do - wo asli crash ho sakta hai

UPAR KE JUMPS KO NAHI CHHUTE. 518 jumps upar ke hain aur unme ratio 2, 3, 4 common hai. Wo
asli rally bhi ho sakti hai (news par double) aur reverse split bhi. Bina source ke adjust
karna jhooth hoga, isliye unhe sirf report karte hain - ek list mein, taaki koi dekh sake.

OUTPUT. data/corporate_actions/splits_inferred.csv - wahi columns jo haath se bhari file mein
hain, plus `source=inferred` aur `confidence`. Jo actions pehle se CSV mein hain, unhe skip
karte hain - warna double adjustment ho jayega.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ARCH = Path("data/stock_history")
KNOWN = Path("data/corporate_actions/splits_bonuses.csv")
OUT = Path("data/corporate_actions/splits_inferred.csv")
REVIEW = Path("data/corporate_actions/splits_needs_review.csv")

# split/bonus ke saaf ratios. Bonus 1:1 -> 0.5, 1:2 -> 0.667, 2:1 -> 0.333
# Split aur bonus ke saaf ratios. 1/9 aur 1/8 pehle list mein NAHI the - isliye AAKASH ka
# -89% (ratio 0.110) aur ACCURACY ka -88.3% (0.117) "no clean ratio" mein chala gaya, jabki
# dono 1:8 bonus (0.111) hi hain. Ratios ki list adhoori thi, detection nahi.
CLEAN = {
    1 / 2: "1:2 (price half)",
    2 / 3: "1:2 bonus",
    1 / 3: "2:1 bonus",
    1 / 4: "1:3 bonus",
    1 / 5: "1:4 bonus",
    1 / 6: "1:5 bonus",
    1 / 8: "1:7 bonus",
    1 / 9: "1:8 bonus",
    1 / 10: "1:9 bonus",
    1 / 12: "1:11 bonus",
    1 / 15: "1:14 bonus",
    1 / 20: "1:19 bonus",
    1 / 25: "1:24 bonus",
    1 / 50: "1:49 bonus",
    1 / 100: "1:99 bonus",
}
TOL = 0.08          # 8% se zyada door = asli move, split nahi
DROP = -0.45        # sirf 45% se zyada neeche


def snap(ratio):
    best = min(CLEAN, key=lambda x: abs(x - ratio) / x)
    if abs(best - ratio) / best <= TOL:
        return best, CLEAN[best]
    return None, None


def main() -> int:
    try:
        import numpy as np
        import pandas as pd
    except ImportError:
        print("infer: pandas/numpy nahi")
        return 0
    if not ARCH.exists():
        print("infer: archive nahi")
        return 0

    # pehle se kya pata hai
    known = set()
    if KNOWN.exists():
        with open(KNOWN, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                known.add((r["symbol"].strip().upper(), r["ex_date"][:10]))
    print("infer: %d known actions" % len(known))

    inferred, review = [], []
    files = sorted(ARCH.glob("*_NS.parquet"))
    for f in files:
        try:
            df = pd.read_parquet(f, columns=["date", "close"]).dropna().sort_values("date")
        except Exception:
            continue
        if len(df) < 50:
            continue
        c = df["close"].to_numpy("float64")
        if (c <= 0).any():
            continue
        r = c[1:] / c[:-1] - 1
        idx = np.where(np.abs(r) > 0.45)[0]
        if not len(idx):
            continue
        sym = f.stem.replace("_NS", "").upper()
        for i in idx:
            d = str(df["date"].iloc[i + 1])[:10]
            ratio = float(c[i + 1] / c[i])
            row = {"symbol": sym, "ex_date": d,
                   "before": round(float(c[i]), 2), "after": round(float(c[i + 1]), 2),
                   "move_pct": round(float(r[i]) * 100, 1), "ratio": round(ratio, 6)}

            if r[i] > 0:
                # upar ka jump - split nahi. Insaan ko dekhna padega.
                review.append({**row, "why": "price jumped up - real rally or reverse split"})
                continue
            if (sym, d) in known:
                continue                      # pehle se CSV mein hai, double na karo
            fac, label = snap(ratio)
            if fac is None:
                review.append({**row, "why": "drop but no clean split ratio"})
                continue
            inferred.append({**row, "factor": round(fac, 6), "type": "split",
                             "label": label, "source": "inferred",
                             "confidence": "high" if abs(fac - ratio) / fac < 0.03 else "medium"})

    cols = ["symbol", "ex_date", "factor", "type", "label", "before", "after",
            "move_pct", "ratio", "source", "confidence"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in sorted(inferred, key=lambda x: (x["symbol"], x["ex_date"])):
            w.writerow(r)

    with open(REVIEW, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["symbol", "ex_date", "before", "after",
                                           "move_pct", "ratio", "why"], extrasaction="ignore")
        w.writeheader()
        for r in sorted(review, key=lambda x: (x["symbol"], x["ex_date"])):
            w.writerow(r)

    print("infer: %d splits inferred -> %s" % (len(inferred), OUT))
    print("infer: %d need a human look -> %s" % (len(review), REVIEW))
    by_sym = len({r["symbol"] for r in inferred})
    print("infer: %d symbols covered" % by_sym)
    import collections
    print("  ratios:", collections.Counter(r["label"] for r in inferred).most_common(6))
    print("  confidence:", collections.Counter(r["confidence"] for r in inferred))
    return 0


if __name__ == "__main__":
    sys.exit(main())
