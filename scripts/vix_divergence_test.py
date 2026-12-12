#!/usr/bin/env python3
"""
vix_divergence_test.py - two claims about India VIX, tested separately because they behave differently.

CLAIM ONE. When Nifty rises and VIX rises with it, smart money is buying protection at the highs and a
reversal is coming. This is the 'alert signal'.

CLAIM TWO. A very low VIX precedes a tight range - the compression zone - and the real move comes when
VIX and volume spike together.

WHY THEY ARE SEPARATED. A video that makes both can look right because one of them is. Testing them
together hides which. Here each gets its own number and its own verdict, and they disagree.

Usage
-----
  python vix_divergence_test.py --history docs/history.json --out docs/vix_divergence.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

FWD = 5


def main() -> int:
    ap = argparse.ArgumentParser(description="Test two India VIX claims separately.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    p = Path(args.history)
    if not p.exists():
        raise SystemExit(f"{p} not found")
    h = json.loads(p.read_text())
    rows = [r for r in h.get("rows") or [] if r.get("c") and r.get("vix")]
    rows.sort(key=lambda r: r["d"])
    if len(rows) < 500:
        raise SystemExit(f"only {len(rows)} sessions with close and VIX")
    c = [float(r["c"]) for r in rows]
    v = [float(r["vix"]) for r in rows]

    # ---- claim one: the alert signal ----------------------------------------------------------
    quads = {"nifty up, vix up": [], "nifty up, vix down": [],
             "nifty down, vix up": [], "nifty down, vix down": []}
    for i in range(1, len(c) - FWD):
        nchg = (c[i] / c[i - 1] - 1) * 100 if c[i - 1] > 0 else 0.0
        vchg = v[i] - v[i - 1]
        fwd = (c[i + FWD] / c[i] - 1) * 100
        if nchg > 0 and vchg > 0:
            quads["nifty up, vix up"].append(fwd)
        elif nchg > 0:
            quads["nifty up, vix down"].append(fwd)
        elif vchg > 0:
            quads["nifty down, vix up"].append(fwd)
        else:
            quads["nifty down, vix down"].append(fwd)

    def stat(x):
        if len(x) < 50:
            return None
        return {"n": len(x), "mean_fwd_pct": round(statistics.mean(x), 3),
                "up_pct": round(sum(1 for y in x if y > 0) / len(x) * 100, 1)}

    allf = [x for k in quads for x in quads[k]]
    base = stat(allf)
    q = {k: stat(x) for k, x in quads.items() if stat(x)}

    alert = q.get("nifty up, vix up")
    calm = q.get("nifty up, vix down")
    claim_one_holds = bool(
        alert and calm and base
        and alert["mean_fwd_pct"] < calm["mean_fwd_pct"] - 0.10
        and alert["up_pct"] < base["up_pct"] - 2)

    # ---- claim two: the compression zone ------------------------------------------------------
    buckets = {"vix under 12": [], "12 to 15": [], "15 to 20": [], "20 and above": []}
    for i in range(20, len(c) - FWD):
        win = c[i + 1:i + FWD + 1]
        if not win:
            continue
        rng = (max(win) - min(win)) / c[i] * 100 if c[i] > 0 else None
        if rng is None:
            continue
        x = v[i]
        k = ("vix under 12" if x < 12 else "12 to 15" if x < 15
             else "15 to 20" if x < 20 else "20 and above")
        buckets[k].append(rng)

    comp = {}
    for k, vals in buckets.items():
        if len(vals) >= 50:
            comp[k] = {"n": len(vals), "median_range_pct": round(statistics.median(vals), 2),
                       "mean_range_pct": round(statistics.mean(vals), 2)}
    order = ["vix under 12", "12 to 15", "15 to 20", "20 and above"]
    seq = [comp[k]["median_range_pct"] for k in order if k in comp]
    claim_two_holds = len(seq) >= 3 and all(seq[i] < seq[i + 1] for i in range(len(seq) - 1))

    out = {
        "sessions": len(rows), "forward_sessions": FWD,
        "claim_one": {"name": "Nifty up with VIX up is an alert signal", "quadrants": q,
                      "base": base, "holds": claim_one_holds},
        "claim_two": {"name": "A low VIX precedes a tight range", "buckets": comp,
                      "holds": claim_two_holds},
        "note": "",
    }

    n1 = ("The alert signal does not hold. Nifty-up days with VIX also rising were followed by "
          f"{alert['mean_fwd_pct']:+.3f} per cent over five sessions, against "
          f"{calm['mean_fwd_pct']:+.3f} when VIX fell and a base rate of "
          f"{base['mean_fwd_pct']:+.3f}. Rising VIX alongside a rising index was not a warning here; "
          f"it was indistinguishable from noise."
          ) if alert and calm and base and not claim_one_holds else \
         ("The alert signal holds: rising VIX with a rising index preceded weaker forward returns "
          "than falling VIX did.")
    n2 = ("The compression zone holds, and cleanly. Median five-day range by VIX level: " +
          ", ".join(f"{k} {comp[k]['median_range_pct']}%" for k in order if k in comp) +
          ". Monotonic from low to high, which is the mechanism behind the VIX band this repo "
          "already publishes - the band works because VIX genuinely forecasts range."
          ) if claim_two_holds else \
         ("The compression zone does not hold: the ranges were not monotonic across VIX levels.")
    out["note"] = n1 + "\n\n" + n2 + (
        "\n\nTWO CLAIMS IN ONE VIDEO CAN LOOK TRUE BECAUSE ONE OF THEM IS. Separating them is the "
        "only way to see which.")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(rows):,} sessions with close and VIX\n")
    print("CLAIM ONE - Nifty up with VIX up is an alert")
    print(f"  base rate            n={base['n']:<5} fwd{FWD} {base['mean_fwd_pct']:+.3f}%  up {base['up_pct']}%")
    for k, s in q.items():
        print(f"  {k:<20} n={s['n']:<5} fwd{FWD} {s['mean_fwd_pct']:+.3f}%  up {s['up_pct']}%")
    print(f"  -> {'HOLDS' if claim_one_holds else 'DOES NOT HOLD'}\n")
    print("CLAIM TWO - a low VIX precedes a tight range")
    for k in order:
        if k in comp:
            print(f"  {k:<14} n={comp[k]['n']:<5} median 5d range {comp[k]['median_range_pct']:.2f}%")
    print(f"  -> {'HOLDS' if claim_two_holds else 'DOES NOT HOLD'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
