#!/usr/bin/env python3
"""
self_score.py - site ka apna report card, roz.

KYA HAI YEH. Site jo claims karti hai, unka apna score. Kitne test hue, kitne tikte hain, kaunse
measure shuffled random ko harate hain, astrology ka record kya hai, aur trial log mein kitne trials
hain. Yeh page site ke khud ke khilaf gawahi deta hai.

KYUN YEH PAGE HONA CHAHIYE. Har doosri site apni jeet dikhati hai. Jo site apni haar dikhaye, woh
doosri tarah ki site hai. Aur jab tak yeh page hai, koi bhi naya claim aate hi yeh dikh jayega ki
woh kis list mein ja raha hai.

Usage
-----
  python self_score.py --docs docs --out docs/self_score.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def J(p: Path):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Site ka apna report card.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    d = Path(args.docs)
    ledger = J(d / "audit_ledger.json")
    parts = J(d / "participant_buckets.json")
    astro = J(d / "astro_vs_random.json")
    trial = None
    tp = d / "trial_log.jsonl"
    if tp.exists():
        try:
            lines = [l for l in tp.read_text().splitlines() if l.strip()]
            trial = len(lines)
        except Exception:
            trial = None

    cards = []

    if ledger:
        c = ledger.get("counts") or {}
        cards.append({
            "label": "Claims tested",
            "value": c.get("tested", 0),
            "detail": f"{c.get('holds',0)} tikte hain · {c.get('fails',0)} fail · "
                      f"{c.get('untestable',0)} test nahi ho sakte",
            "verdict": "mixed",
        })

    if parts:
        for name, r in (parts.get("participants") or {}).items():
            a = r.get("net_above_median")
            if not a:
                continue
            beats = r.get("beats_shuffle_pct", 0)
            cards.append({
                "label": f"{name.upper()} net position",
                "value": f"{beats:.0f}%",
                # THE DETAIL TEXT HAS TO MATCH THE VERDICT. The first version said "shuffle ko haraya"
                # for every participant, including FII and Pro whose 6 per cent means the opposite -
                # they were beaten BY the shuffle, which is the interesting finding and was being
                # described as a win.
                "detail": ((f"shuffle ko {beats:.0f}% baar haraya · median se upar wale din agle 5 "
                            f"session {a['mean_pct']:+.3f}%") if beats >= 50 else
                           (f"shuffle se peeche ({beats:.0f}%) · matlab INVERTED: net upar hone par "
                            f"market neeche, {a['mean_pct']:+.3f}%")),
                "verdict": "holds" if beats >= 95 else ("inverted" if beats <= 5 else "noise"),
            })

    if astro:
        cards.append({
            "label": "Astrology record",
            "value": f"{astro.get('hits',0)}/{astro.get('dated_directional_claims',0)}",
            "detail": f"{astro.get('hit_pct',0)}% sahi · random isse "
                      f"{astro.get('random_reaches_this_pct',0):.0f}% baar pahunchta hai",
            "verdict": "noise" if astro.get("random_reaches_this_pct", 100) > 5 else "holds",
        })

    if trial:
        cards.append({
            "label": "Trials logged",
            "value": trial,
            "detail": "jitne zyada trials, utna zyada chance ki koi ek luck se sahi lage",
            "verdict": "info",
        })

    holds = sum(1 for c in cards if c["verdict"] == "holds")
    noise = sum(1 for c in cards if c["verdict"] in ("noise", "inverted"))
    out = {
        "cards": cards,
        "holds": holds,
        "noise": noise,
        "note": ("Yeh page site ke khud ke khilaf gawahi deta hai. Har doosri site apni jeet dikhati "
                 "hai; yeh apni haar bhi dikhata hai. Aur jab tak yeh page hai, koi bhi naya claim "
                 "aate hi dikh jayega ki woh kis list mein ja raha hai."),
        "disclaimer": ("Analysis hai, salah nahi. Koi buy/sell call nahi. Past performance future ki "
                       "guarantee nahi."),
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(cards)} cards | {holds} hold | {noise} noise/inverted\n")
    for c in cards:
        print(f"  {c['label']:<24} {str(c['value']):>10}   [{c['verdict']}]  {c['detail'][:56]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
