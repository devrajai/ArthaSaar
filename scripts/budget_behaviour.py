#!/usr/bin/env python3
"""
budget_behaviour.py - budget day ka behaviour, aur uske baad market ko kitne din lagte hain.

KYA NAYA HAI YEHAN. Log budget ke baad "market ka direction" poochhte hain, jiska jawab is repo ke
paas nahi hai. Par ek sawaal hai jo poochha hi nahi jaata aur jiska jawab data deta hai: budget ke
baad move aane mein KITNE DIN lagte hain. Yeh timing ka sawaal hai, direction ka nahi - aur timing
past data se measure ho sakti hai.

KYA MEASURE HOTA HAI:
  1. budget din par index ka move, aur kitne stocks upar/neeche gaye (breadth)
  2. budget ke baad 1, 2, 3, 5, 10, 20 session ka cumulative move - matlab reaction kitna der tak chalta hai
  3. har budget ka alag record, taaki ek saal ka effect doosre ko chhupa na de
  4. budget se pehle ke 10 session, comparison ke liye

SAAF BAAT: 10 budget days sirf 10 observations hain. Yeh kisi strategy ke liye kaafi nahi hai. Yeh
calendar ki information hai - "budget ke baad move aksar 3-5 din mein dikhta hai" - jo planning ke
kaam aati hai, prediction ke nahi.

Usage
-----
  python budget_behaviour.py --history docs/history.json --candles data/stock_history --out docs/budget_behaviour.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

HORIZONS = [1, 2, 3, 5, 10, 20]


def main() -> int:
    ap = argparse.ArgumentParser(description="Budget day behaviour aur uske baad ka timeline.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    hp = Path(args.history)
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    sess = [r[0] for r in rows]
    idx = {r[0]: r[1] for r in rows}
    dates = [datetime.fromisoformat(s) for s in sess]

    # budget day: 1 February ka pehla trading session
    budget_idx = []
    for i, d in enumerate(dates):
        if d.month == 2 and d.day <= 5 and (i == 0 or dates[i - 1].month != 2):
            budget_idx.append(i)
    if not budget_idx:
        raise SystemExit("koi budget session nahi mila")

    episodes = []
    for bi in budget_idx:
        year = dates[bi].year
        rec = {"date": sess[bi], "year": year}
        prev = bi - 1
        rec["budget_day_pct"] = round((idx[sess[bi]] / idx[sess[prev]] - 1) * 100, 2)
        # budget se pehle 10 session
        if bi >= 11:
            rec["pre_10_session_pct"] = round((idx[sess[bi - 1]] / idx[sess[bi - 11]] - 1) * 100, 2)
        # budget ke baad ke horizons
        for hz in HORIZONS:
            j = bi + hz
            if j < len(sess):
                rec[f"after_{hz}d_pct"] = round((idx[sess[j]] / idx[sess[bi]] - 1) * 100, 2)
        episodes.append(rec)

    # breadth: budget din par kitne stocks upar/neeche
    breadth = []
    cp = Path(args.candles)
    files = sorted(cp.glob("*_NS.parquet")) if cp.exists() else []
    for ep in episodes:
        d0 = ep["date"]
        up = dn = 0
        for f in files:
            try:
                d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
            except Exception:
                continue
            d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
            s = d.set_index("date")["close"]
            if d0 not in s.index:
                continue
            pos = list(s.index).index(d0)
            if pos == 0:
                continue
            prev = float(s.iloc[pos - 1])
            cur = float(s.iloc[pos])
            if prev <= 0:
                continue
            (up := up) if False else None
            if cur > prev:
                up += 1
            elif cur < prev:
                dn += 1
        if up + dn > 50:
            breadth.append({"date": d0, "up": up, "down": dn,
                            "up_pct": round(up / (up + dn) * 100, 1)})

    # summary
    def col(key):
        return [e[key] for e in episodes if key in e]

    def s(v):
        if len(v) < 3:
            return None
        return {"n": len(v), "mean_pct": round(statistics.mean(v), 2),
                "median_pct": round(statistics.median(v), 2),
                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 0)}

    timeline = {}
    for hz in HORIZONS:
        v = col(f"after_{hz}d_pct")
        timeline[f"{hz}d"] = s(v)

    out = {
        "budget_sessions": len(episodes),
        "episodes": episodes,
        "breadth": breadth,
        "budget_day": s(col("budget_day_pct")),
        "pre_10_session": s(col("pre_10_session_pct")),
        "post_budget_timeline": timeline,
        "note": "",
    }

    bd = out["budget_day"]
    br = breadth
    # find the horizon where the cumulative move is largest - the "reaction takes this long" answer
    best_h = None
    if timeline:
        cands = [(k, v) for k, v in timeline.items() if v]
        if cands:
            best_h = max(cands, key=lambda kv: abs(kv[1]["mean_pct"]))

    parts = []
    if bd:
        parts.append(
            f"BUDGET DIN PAR: {bd['n']} budget days mein index ne average {bd['mean_pct']:+.2f}% move "
            f"kiya, aur {bd['up_pct']:.0f}% baar upar band hua. Yeh koi edge nahi hai - 10 "
            f"observations hain."
        )
    if br:
        avg_up = statistics.mean([x["up_pct"] for x in br])
        parts.append(
            f"BREADTH: budget din par average {avg_up:.0f}% stocks upar band hue. "
            + (f"Sabse broad {max(br, key=lambda x: x['up_pct'])['date']} ({max(x['up_pct'] for x in br):.0f}%), "
               f"sabse narrow {min(br, key=lambda x: x['up_pct'])['date']} ({min(x['up_pct'] for x in br):.0f}%)."
               if len(br) > 1 else "")
        )
    if best_h:
        k, v = best_h
        parts.append(
            f"MOVE KITNE DIN MEIN AATA HAI: budget ke baad sabse bada average move {k} par dikhta hai "
            f"({v['mean_pct']:+.2f}%). Timeline: "
            + ", ".join(f"{kk} {vv['mean_pct']:+.2f}%" for kk, vv in timeline.items() if vv)
            + ". Yeh timing hai, direction nahi - matlab reaction turant nahi aata, aur usse pehle ke "
              "din noise hote hain."
        )
    parts.append(
        "SAAF BAAT: 10 budget days 10 observations hain. Yeh kisi strategy ke liye kaafi nahi hai aur "
        "koi bhi number yahan chance se alag nahi hai. Jo useful hai woh calendar ki information hai - "
        "reaction aksar turant nahi aata - jo planning mein kaam aati hai, prediction mein nahi."
    )
    out["note"] = " ".join(parts)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(episodes)} budget sessions\n")
    print(f"  {'year':<6}{'date':<13}{'budget day':>12}{'pre 10d':>10}{'after 3d':>10}{'after 20d':>11}")
    for e in episodes:
        print(f"  {e['year']:<6}{e['date']:<13}{e['budget_day_pct']:>+11.2f}%"
              f"{e.get('pre_10_session_pct',0):>+9.2f}%{e.get('after_3d_pct',0):>+9.2f}%"
              f"{e.get('after_20d_pct',0):>+10.2f}%")
    print()
    for hz in HORIZONS:
        v = timeline.get(f"{hz}d")
        if v:
            print(f"  after {hz:>2}d: mean {v['mean_pct']:>+6.2f}%  up {v['up_pct']:>3.0f}%  (n={v['n']})")
    if breadth:
        print(f"\n  breadth: average {statistics.mean([x['up_pct'] for x in breadth]):.0f}% stocks upar")
    return 0


if __name__ == "__main__":
    sys.exit(main())
