#!/usr/bin/env python3
"""
build_scoreboard.py - "kaun sahi tha" - har claim source ka record.

KYA DIKHATA HAI. Teen tarah ke sources:
  1. Is repo ke apne rules - audit_ledger.json se, 34 claims
  2. Public commentators - prediction_ledger.json se, jo bhi record hua
  3. Har ek ka baseline - kyunki 50% se upar hona kuch nahi kehta agar baseline bhi 50% ho

KYUN YEH PAGE ZAROORI. Har market site apna gyaan bechti hai. Koi apna record nahi dikhati. Yeh page
wahi karta hai - aur jab kisi channel ka score 51% ho, to "coin flip" likha jata hai, "expert" nahi.

Usage
-----
  python build_scoreboard.py --audit docs/audit_ledger.json --predictions docs/prediction_ledger.json --out docs/scoreboard.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the claim scoreboard.")
    ap.add_argument("--audit", default="docs/audit_ledger.json")
    ap.add_argument("--predictions", default="docs/prediction_ledger.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    out = {"repo_rules": None, "commentators": [], "note": ""}

    # ---- 1. this repo's own tested rules ------------------------------------------------
    apath = Path(args.audit)
    if apath.exists():
        a = json.loads(apath.read_text())
        claims = a.get("claims") or []
        counts = a.get("counts") or {}
        holds = counts.get("holds") or sum(1 for c in claims if c.get("verdict") == "holds")
        fails = counts.get("fails") or sum(1 for c in claims if c.get("verdict") == "fails")
        untest = counts.get("untestable") or sum(1 for c in claims if c.get("verdict") == "untestable")
        out["repo_rules"] = {
            "total": len(claims),
            "holds": holds,
            "fails": fails,
            "untestable": untest,
            "hold_pct": round(100 * holds / max(len(claims), 1), 1),
            "updated": a.get("updated"),
            "survivors": [c.get("claim") for c in claims if c.get("verdict") == "holds"][:12],
        }

    # ---- 2. public commentators ---------------------------------------------------------
    ppath = Path(args.predictions)
    if ppath.exists():
        p = json.loads(ppath.read_text())
        for e in p.get("entries") or []:
            claims = e.get("claims") or []
            scored = e.get("scored")
            out["commentators"].append({
                "id": e.get("id"),
                "source": e.get("source"),
                "made_on": e.get("made_on"),
                "for_date": e.get("for_date"),
                "claims": len(claims),
                "scored": bool(scored),
                "correct": (e.get("outcome") or {}).get("correct") if scored else None,
                "hit_pct": (e.get("outcome") or {}).get("hit_pct") if scored else None,
                "baseline_pct": 50.0,
            })

    # ---- 3. the honest headline ---------------------------------------------------------
    n_scored = sum(1 for c in out["commentators"] if c["scored"])
    out["note"] = (
        f"This repo's own rules: {out['repo_rules']['holds'] if out['repo_rules'] else 0} of "
        f"{out['repo_rules']['total'] if out['repo_rules'] else 0} tested claims survived. "
        f"Public commentators: {n_scored} of {len(out['commentators'])} recorded predictions have been "
        f"scored so far. A hit rate is only meaningful against a coin flip and only after about fifty "
        f"calls, so nothing here is a verdict on any channel yet.")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")
    print(out["note"])
    if out["repo_rules"]:
        r = out["repo_rules"]
        print(f"\n  repo rules: {r['holds']} hold, {r['fails']} fail, {r['untestable']} untestable "
              f"({r['hold_pct']}% hold)")
    print(f"  commentators tracked: {len(out['commentators'])}, scored: {n_scored}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
