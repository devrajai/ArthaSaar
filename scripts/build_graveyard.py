#!/usr/bin/env python3
"""
build_graveyard.py - har test jo fail hua, aur kyun.

KYUN YEH PAGE HONA CHAHIYE. Repo mein 294 grid tests hain aur 245 fail hue. Abhi woh "What survived"
mein chhupe hain - matlab site apni jeet dikhati hai aur apni haar chhupati hai. Woh wahi survivorship
hai jo yeh repo stocks ke saath naap chuka hai, sirf tests ke saath.

EK SITE JO APNI HAAR DIKHATI HAI, uspar bharosa kiya ja sakta hai. Ek site jo sirf jeet dikhati hai,
usse pata nahi chalta ki usne kya try kiya aur kya nahi.

YEH KYA NIKALTA HAI
  har fail test, uske numbers ke saath
  family ke hisaab se: kaunsa signal family sabse zyada fail hui
  sabse bada fail, aur sabse kareebi fail (jo cost ke aas-paas ruka)

Usage
-----
  python build_graveyard.py --grid docs/strategy_grid.json --out docs/graveyard.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Every test that failed, and how close it came.")
    ap.add_argument("--grid", default="docs/strategy_grid.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    p = Path(args.grid)
    if not p.exists():
        print(f"{p} nahi mila")
        return 1

    g = json.loads(p.read_text(encoding="utf-8"))
    rows = g.get("all") or []
    if not rows:
        print("grid mein 'all' nahi hai")
        return 1

    failed = [r for r in rows if r.get("verdict") == "fails"]
    survived = [r for r in rows if r.get("verdict") == "survives"]

    # the ones that came closest are the most useful - they say where the edge almost was
    failed.sort(key=lambda r: -r.get("net_after_cost_pct", -999))
    near = failed[:15]
    worst = sorted(failed, key=lambda r: r.get("net_after_cost_pct", 0))[:10]

    by_signal = {}
    for r in rows:
        s = r.get("signal", "?")
        b = by_signal.setdefault(s, {"tests": 0, "failed": 0, "best_net": -999})
        b["tests"] += 1
        if r.get("verdict") == "fails":
            b["failed"] += 1
        b["best_net"] = max(b["best_net"], r.get("net_after_cost_pct", -999))
    for s, b in by_signal.items():
        b["fail_pct"] = round(100 * b["failed"] / b["tests"], 1) if b["tests"] else None
        b["best_net"] = round(b["best_net"], 3)

    out = {
        "cost_pct": g.get("cost_pct"),
        "tests": len(rows),
        "survived": len(survived),
        "failed": len(failed),
        "failed_pct": round(100 * len(failed) / len(rows), 1) if rows else None,
        "by_signal": sorted(by_signal.items(), key=lambda kv: -kv[1]["failed"]),
        "near_misses": near,
        "worst": worst,
        "what": ("Every claim tested here, including the ones that lost. The near misses are listed "
                 "first because a rule that missed by a tenth of a point says more about where the "
                 "edge almost was than a rule that missed by fifty."),
        "note": ("This page exists because the alternative is a site that only shows winners, which is "
                 "the same survivorship this repo already measured in stock returns. A test that "
                 "failed is a result, not an embarrassment."),
    }

    print(f"{len(rows)} tests | {len(survived)} survived | {len(failed)} failed "
          f"({out['failed_pct']}%)")
    print(f"\n{'signal':<16} {'tests':>6} {'failed':>7} {'fail%':>7} {'best net':>10}")
    print("-" * 50)
    for s, b in out["by_signal"]:
        print(f"{s:<16} {b['tests']:>6} {b['failed']:>7} {b['fail_pct']:>6}% {b['best_net']:>+9.3f}")
    print("\nclosest failures:")
    for r in near[:5]:
        print(f"  {r['asset']:<16} {r['signal']:<14} {r['horizon']:>3}d  net {r['net_after_cost_pct']:>+7.3f}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        import os
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
