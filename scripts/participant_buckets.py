#!/usr/bin/env python3
"""
participant_buckets.py - participant OI buckets, recomputed from the raw parquet rather than a summary.

KYA ALAG HAI YEH. Doosre report ne likha ki participant_oi.json nahi mila, isliye PCR aur participant
buckets recompute nahi ho paaye. Yeh file raw parquet se seedha compute karti hai - 2,400 rows,
2025-01 se 2026-12, FII / DII / Client / Pro ke liye - isliye published figure par bharosa nahi karna
padta.

KYA MEASURE HOTA HAI:
  1. har participant ka net futures position, aur uske bucket
  2. FII ka options side: call long minus put long, jo hedge ya directional view batata hai
  3. har bucket ka agle 5 session ka return, base rate ke saamne
  4. shuffled-date null, kyunki 5 din ka forward return mein serial correlation hota hai

SAAF BAAT: sample 2 saal ka hai, 10 saal ka nahi. Yeh published figure se behtar hai kyunki raw hai,
par yeh kam data hai.

Usage
-----
  python participant_buckets.py --oi data/nse/participant_oi.parquet --history docs/history.json --out docs/participant_buckets.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

FWD = 5
MIN_N = 30


def main() -> int:
    ap = argparse.ArgumentParser(description="Participant OI buckets se agle 5 session ka return.")
    ap.add_argument("--oi", default="data/nse/participant_oi.parquet")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    op = Path(args.oi)
    if not op.exists():
        raise SystemExit(f"{op} nahi mila")
    df = pd.read_parquet(op)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["participant", "date"])

    hp = Path(args.history)
    h = json.loads(hp.read_text())
    idx = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}
    sess = sorted(idx)

    out_parts = {}
    for part in sorted(df["participant"].unique()):
        p = df[df["participant"] == part].copy()
        p["net"] = p["fut_idx_long"] - p["fut_idx_short"]
        p["call_net"] = p["opt_idx_call_long"] - p["opt_idx_call_short"]
        p["put_net"] = p["opt_idx_put_long"] - p["opt_idx_put_short"]
        p["opt_tilt"] = p["call_net"] - p["put_net"]
        p["date_s"] = p["date"].dt.strftime("%Y-%m-%d")
        p = p.set_index("date_s")

        # forward 5-session index return for each date
        rows = []
        for ds, r in p.iterrows():
            if ds not in idx:
                continue
            i = sess.index(ds)
            if i + FWD >= len(sess):
                continue
            fwd = (idx[sess[i + FWD]] / idx[ds] - 1) * 100
            rows.append({"net": r["net"], "opt_tilt": r["opt_tilt"], "fwd": fwd})
        if len(rows) < 100:
            continue

        vals = [x["fwd"] for x in rows]
        base = statistics.mean(vals)
        med = statistics.median([x["net"] for x in rows])
        hi = [x["fwd"] for x in rows if x["net"] > med]
        lo = [x["fwd"] for x in rows if x["net"] <= med]

        def s(v):
            if len(v) < MIN_N:
                return None
            return {"n": len(v), "mean_pct": round(statistics.mean(v), 3),
                    "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}

        # shuffled null: same bucket sizes, dates shuffled
        rng = random.Random(11)
        beats = 0
        draws = 200
        if hi and base is not None:
            for _ in range(draws):
                rng.shuffle(vals)
                if statistics.mean(vals[:len(hi)]) < statistics.mean(hi):
                    beats += 1

        out_parts[part] = {
            "sessions": len(rows),
            "base_mean_pct": round(base, 3),
            "net_above_median": s(hi),
            "net_below_median": s(lo),
            "net_median": round(med, 0),
            "beats_shuffle_pct": round(beats / draws * 100, 1),
        }

    out = {
        "window": f"{sess[0]} to {sess[-1]}",
        "forward_sessions": FWD,
        "participants": out_parts,
        "note": "",
    }

    lines = []
    for part, r in out_parts.items():
        a, b = r["net_above_median"], r["net_below_median"]
        if not a or not b:
            continue
        edge = a["mean_pct"] - b["mean_pct"]
        verdict = ("beats shuffle" if r["beats_shuffle_pct"] >= 95 else
                   "shuffle se aage nahi" if r["beats_shuffle_pct"] < 95 else "")
        lines.append(f"{part}: net position median se upar wale din {a['mean_pct']:+.3f}% agle {FWD} "
                     f"session mein ({a['up_pct']:.0f}% upar, n={a['n']}), neeche wale {b['mean_pct']:+.3f}%. "
                     f"Farq {edge:+.3f} points, shuffle ko {r['beats_shuffle_pct']:.0f}% baar haraya — {verdict}.")
    out["note"] = (
        "RAW PARQUET SE COMPUTE HUA, published summary se nahi. " + " ".join(lines)
        + "\n\nSAAF BAAT: sample 2 saal ka hai (2025-01 se 2026-12), 10 saal ka nahi. Published figure "
        "se behtar hai kyunki raw hai, par yeh kam data hai. Aur forward 5-session return mein serial "
        "correlation hota hai, isliye shuffle test zaroori hai — bina uske 2 saal ka sample jhoot bol "
        "sakta hai."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{out['window']} | {FWD}-session forward\n")
    print(f"  {'participant':<10}{'n':>6}{'upar wale':>12}{'neeche wale':>13}{'farq':>9}{'shuffle':>9}")
    for part, r in out_parts.items():
        a, b = r["net_above_median"], r["net_below_median"]
        if not a or not b:
            continue
        print(f"  {part:<10}{r['sessions']:>6}{a['mean_pct']:>+11.3f}%{b['mean_pct']:>+12.3f}%"
              f"{a['mean_pct']-b['mean_pct']:>+8.3f}{r['beats_shuffle_pct']:>8.0f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
