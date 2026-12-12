#!/usr/bin/env python3
"""
fii_dii_test.py - does the cash-market flow predict the next session?

THE CLAIM. A widely repeated one: when FIIs and DIIs both buy in the cash market, the market trends.
The video adds a warning that the cash figure alone misleads because institutions hedge in futures -
which is a fair point and one this repo cannot yet test, because it holds no FII futures positioning.
What it CAN test is the plain cash claim, and that is what this does.

WHY IT PUBLISHES A REFUSAL FOR NOW. docs/fii_dii.json began accumulating on 4 December 2026 and holds
six sessions. Six observations cannot say anything about a daily signal, and a script that printed a
percentage from six rows would be worse than one that prints nothing. So this refuses until the
history reaches a usable length, and says how far along it is.

WHAT IT MEASURES WHEN THERE IS ENOUGH.
  both buying      FII > 0 and DII > 0
  both selling     FII < 0 and DII < 0
  split            anything else
and for each, the next session's Nifty move. The comparison that matters is both-buying against the
base rate for any session, not against both-selling alone - a market that rises most days will make
every subset look predictive.

Usage
-----
  python fii_dii_test.py --fii docs/fii_dii.json --history docs/history.json
  python fii_dii_test.py --out docs/fii_dii_test.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

MIN_SESSIONS = 100        # about five months before any figure is published


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the FII/DII cash-flow claim.")
    ap.add_argument("--fii", default="docs/fii_dii.json")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    fp = Path(args.fii)
    if not fp.exists():
        raise SystemExit(f"{fp} not found")
    fii = json.loads(fp.read_text())
    hist = fii.get("history") or []

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    close = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}

    sessions = sorted(close)
    pos = {d: i for i, d in enumerate(sessions)}

    both_buy, both_sell, split, all_moves = [], [], [], []
    for r in hist:
        d = str(r.get("date"))[:10]
        f, g = r.get("fii"), r.get("dii")
        if f is None or g is None or d not in pos:
            continue
        i = pos[d]
        if i + 1 >= len(sessions):
            continue
        nxt = (close[sessions[i + 1]] / close[d] - 1) * 100
        all_moves.append(nxt)
        if f > 0 and g > 0:
            both_buy.append(nxt)
        elif f < 0 and g < 0:
            both_sell.append(nxt)
        else:
            split.append(nxt)

    have = len(all_moves)
    base = round(statistics.mean(all_moves), 3) if all_moves else None
    base_up = round(sum(1 for x in all_moves if x > 0) / len(all_moves) * 100, 1) if all_moves else None

    out = {
        "sessions_recorded": len(hist),
        "sessions_usable": have,
        "sessions_needed": MIN_SESSIONS,
        "ready": have >= MIN_SESSIONS,
        "base_mean_pct": base, "base_up_pct": base_up,
        "both_buy": None, "both_sell": None, "split": None,
        "note": "",
    }

    def stat(v):
        if not v:
            return None
        return {"n": len(v), "mean_pct": round(statistics.mean(v), 3),
                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}

    out["both_buy"] = stat(both_buy)
    out["both_sell"] = stat(both_sell)
    out["split"] = stat(split)

    if not out["ready"]:
        out["note"] = (
            f"Refusing to publish a result on {have} sessions. docs/fii_dii.json began accumulating on "
            f"4 December 2026 and needs about {MIN_SESSIONS} usable sessions - roughly five months - "
            f"before a daily signal can be measured. A percentage printed from six rows would be noise "
            f"presented as evidence, which is the failure this whole audit exists to catch. The test "
            f"runs nightly and will report as soon as the history is long enough."
        )
    else:
        bb = out["both_buy"]
        out["note"] = (
            f"{have} usable sessions. Both buying averaged {bb['mean_pct']:+.3f} per cent on the next "
            f"session and rose {bb['up_pct']} per cent of the time, against a base rate of {base:+.3f} "
            f"and {base_up} per cent for any session. The comparison that matters is against that base "
            f"rate, not against both-selling - a market that rises most days makes every subset look "
            f"predictive. FII futures positioning is not held by this repo, so the video's central "
            f"point about hedging in F&O cannot be tested here at all."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"FII/DII sessions recorded: {len(hist)}  usable: {have}  needed: {MIN_SESSIONS}")
    if not out["ready"]:
        print(f"\n  NOT READY. {MIN_SESSIONS - have} more sessions needed - about "
              f"{(MIN_SESSIONS - have) / 21:.0f} months of trading.")
        print("  The test runs nightly and reports when the history is long enough.")
        print("\n  " + out["note"])
        return 0

    print(f"\n  base rate: {base:+.3f}% on the next session, up {base_up}% of the time")
    for label, st in (("both buying", out["both_buy"]), ("both selling", out["both_sell"]),
                      ("split", out["split"])):
        if st:
            print(f"  {label:<14} n={st['n']:<4} mean {st['mean_pct']:+.3f}%  up {st['up_pct']}%")
    print("\n  " + out["note"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
