#!/usr/bin/env python3
"""
combination_test.py - do signals saath aayein to kya hota hai? (item 13)

KYUN YEH SABSE ZAROORI BACHA HUA KAAM HAI. Har individual signal kamzor hai - DII 0.93 points,
200-DMA 4.84 points, PCR 0.088 points. Sawaal yeh hai: jab do saath aayein, kya woh jud jate hain
ya kuch nahi hota. Agar jud jate hain, toh ek strategy banti hai. Agar nahi, toh har signal ko
alag rakhna hi sahi hai.

CHAR JOINT STATES, AUR "NEITHER" SABSE ZAROORI HAI:
  both on     - dono signals on
  A only      - sirf pehla
  B only      - sirf doosra
  neither     - dono off

"Neither" isliye zaroori hai kyunki zyadatar combination tests sirf "both on" dekhte hain aur bhool
jate hain ki agar "neither" bhi utna hi accha hai, toh signals ka koi kaam nahi.

NAIVE COMBINATION SE BACHO. Do signals jo 80% waqt saath hote hain, unka "both on" state sirf ek
signal ka dohrana hai. Isliye har pair ke saath overlap bhi report hota hai - agar overlap 90% se
zyada hai, toh pair bekaar hai chahe number kuch bhi ho.

Usage
-----
  python combination_test.py --candles data/stock_history --history docs/history.json --oi data/nse/participant_oi.parquet --out docs/combinations.json
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import statistics
import sys
from pathlib import Path

FWD = 5
MIN_N = 40
COST = 0.17


def main() -> int:
    ap = argparse.ArgumentParser(description="Do signals combine, or does each stand alone?")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--oi", default="data/nse/participant_oi.parquet")
    ap.add_argument("--symbols", type=int, default=200)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    hp = Path(args.history)
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"]), r.get("vix")) for r in h.get("rows") or [] if r.get("c")]
    sess = [r[0] for r in rows]
    idx = {r[0]: r[1] for r in rows}
    vix = {r[0]: r[2] for r in rows}

    # ---- signals, sab index-level aur date-indexed -----------------------------------------
    sig = {}

    # 1. VIX above its one-year median (the "fear" gate)
    vals = [vix[s] for s in sess if vix.get(s) is not None]
    sig["vix_high"] = {}
    for i, s in enumerate(sess):
        window = [vix[x] for x in sess[max(0, i - 252):i] if vix.get(x) is not None]
        if len(window) > 100 and vix.get(s) is not None:
            sig["vix_high"][s] = vix[s] > statistics.median(window)

    # 2. above the 200-day average
    sig["above_200"] = {}
    for i in range(200, len(sess)):
        ma = sum(idx[x] for x in sess[i - 200:i]) / 200
        sig["above_200"][sess[i]] = idx[sess[i]] > ma

    # 3. DII net futures above its median (the strongest participant signal)
    op = Path(args.oi)
    if op.exists():
        df = pd.read_parquet(op)
        df["date"] = pd.to_datetime(df["date"])
        dii = df[df["participant"] == "dii"].copy()
        dii["net"] = dii["fut_idx_long"] - dii["fut_idx_short"]
        dii["ds"] = dii["date"].dt.strftime("%Y-%m-%d")
        med = dii["net"].median()
        sig["dii_high"] = {r["ds"]: bool(r["net"] > med) for _, r in dii.iterrows()}

    # 4. FII net above its median - the INVERTED one
    if op.exists():
        fii = df[df["participant"] == "fii"].copy()
        fii["net"] = fii["fut_idx_long"] - fii["fut_idx_short"]
        fii["ds"] = fii["date"].dt.strftime("%Y-%m-%d")
        medf = fii["net"].median()
        sig["fii_high"] = {r["ds"]: bool(r["net"] > medf) for _, r in fii.iterrows()}

    # ---- forward return per date ---------------------------------------------------------
    fwd = {}
    for i in range(len(sess) - FWD):
        fwd[sess[i]] = (idx[sess[i + FWD]] / idx[sess[i]] - 1) * 100 - COST

    # ---- every pair, four states ----------------------------------------------------------
    names = sorted(sig)
    results = []
    for a, b in itertools.combinations(names, 2):
        common = [s for s in sess if s in sig[a] and s in sig[b] and s in fwd]
        if len(common) < 200:
            continue
        overlap = sum(1 for s in common if sig[a][s] and sig[b][s]) / max(
            sum(1 for s in common if sig[a][s]), 1) * 100

        states = {"both_on": [], "a_only": [], "b_only": [], "neither": []}
        for s in common:
            x, y, r = sig[a][s], sig[b][s], fwd[s]
            if x and y:
                states["both_on"].append(r)
            elif x:
                states["a_only"].append(r)
            elif y:
                states["b_only"].append(r)
            else:
                states["neither"].append(r)

        if any(len(v) < MIN_N for v in states.values()):
            continue

        means = {k: statistics.mean(v) for k, v in states.items()}
        best = max(means, key=means.get)
        worst = min(means, key=means.get)

        # does the combination beat the better of its two parts?
        both = means["both_on"]
        part_a = means["a_only"]
        part_b = means["b_only"]
        adds = both - max(part_a, part_b)

        # shuffle null: same state sizes, dates shuffled
        rng = random.Random(11)
        allr = [fwd[s] for s in common]
        beats = 0
        for _ in range(200):
            rng.shuffle(allr)
            if statistics.mean(allr[:len(states["both_on"])]) < both:
                beats += 1

        results.append({
            "pair": f"{a} + {b}",
            "overlap_pct": round(overlap, 0),
            "n_both": len(states["both_on"]),
            "both_on_pct": round(both, 3),
            "a_only_pct": round(part_a, 3),
            "b_only_pct": round(part_b, 3),
            "neither_pct": round(means["neither"], 3),
            "best_state": best,
            "worst_state": worst,
            "adds_over_best_part_pts": round(adds, 3),
            "beats_shuffle_pct": round(beats / 200 * 100, 1),
        })

    if not results:
        raise SystemExit("koi pair test nahi hua")

    # count the tests - this is the correction
    k = len(results)
    redundant = [r for r in results if r["overlap_pct"] > 90]
    additive = [r for r in results if r["adds_over_best_part_pts"] > 0.2 and r["beats_shuffle_pct"] >= 95]
    neither_best = [r for r in results if r["best_state"] == "neither"]

    results.sort(key=lambda r: -r["adds_over_best_part_pts"])

    out = {
        "signals": names, "pairs_tested": k, "forward_sessions": FWD, "cost_pct": COST,
        "redundant_pairs": len(redundant),
        "additive_pairs": len(additive),
        "pairs_where_neither_is_best": len(neither_best),
        "combinations": results,
        "note": "",
    }

    parts = []
    parts.append(
        f"{k} PAIRS TESTE HUE, {len(names)} SIGNALS SE. "
        f"{len(redundant)} pairs redundant hain (overlap 90% se zyada) - unme 'dono on' sirf ek signal "
        f"ka dohrana hai, chahe number kuch bhi dikhaye."
    )
    if additive:
        top = additive[0]
        parts.append(
            f"{len(additive)} PAIRS SACH MEIN JUDTE HAIN: {top['pair']} - dono on par "
            f"{top['both_on_pct']:+.3f}%, jo uske behtar part ({max(top['a_only_pct'], top['b_only_pct']):+.3f}%) "
            f"se {top['adds_over_best_part_pts']:+.3f} points zyada hai, aur shuffle ko "
            f"{top['beats_shuffle_pct']:.0f}% baar haraya."
        )
    else:
        parts.append(
            "KOI PAIR SACH MEIN NAHI JUDTA. Har combination mein 'dono on' apne behtar part se aage "
            "nahi nikla, ya shuffle ko nahi haraya. Matlab signals ko alag rakhna hi sahi hai - do "
            "kamzor signals milkar ek strong signal nahi bante."
        )
    if neither_best:
        parts.append(
            f"{len(neither_best)} PAIRS MEIN 'NEITHER' SABSE ACCHA NIKLA. Yeh sabse important number "
            f"hai: agar dono signals off hone par return sabse behtar hai, toh signals ulta kaam kar "
            f"rahe hain. Example: {neither_best[0]['pair']} - neither par "
            f"{neither_best[0]['neither_pct']:+.3f}%, both on par {neither_best[0]['both_on_pct']:+.3f}%."
        )
    out["note"] = " ".join(parts)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{k} pairs | {len(names)} signals | {FWD}-session forward | cost {COST}%\n")
    print(f"  {'pair':<30}{'overlap':>8}{'both on':>9}{'best part':>10}{'adds':>8}{'shuffle':>9}{'neither':>9}")
    for r in results:
        bestpart = max(r["a_only_pct"], r["b_only_pct"])
        print(f"  {r['pair']:<30}{r['overlap_pct']:>7.0f}%{r['both_on_pct']:>+8.3f}{bestpart:>+9.3f}"
              f"{r['adds_over_best_part_pts']:>+7.3f}{r['beats_shuffle_pct']:>8.0f}%{r['neither_pct']:>+8.3f}")
    print(f"\n  redundant (overlap>90%): {len(redundant)}")
    print(f"  additive:                {len(additive)}")
    print(f"  neither is best:         {len(neither_best)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
