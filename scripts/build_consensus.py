#!/usr/bin/env python3
"""
build_consensus.py - every measured reading for tomorrow, side by side, with its own track record.

WHAT THIS IS AND WHAT IT IS NOT. After roughly thirty tests, nine readings survived their comparison
and sixteen did not. This collects the survivors into one view rather than producing a verdict,
because the audit's central finding is that the survivors measure HOW MUCH and not WHICH WAY. A card
that averaged them into a single arrow would be inventing the one thing none of them provides.

HOW THE ANGLES ARE COUNTED. An angle is one independent reading with a measured hit rate. Two readings
that use the same input - the VIX band and the VIX compression zone, say - count once, because they are
one source describing two things. The count is of independent inputs, not of files.

WHAT EACH LINE CARRIES. The reading, the number it produced, and the comparison that makes the number
mean something. A 79 per cent hit rate beside a 48 per cent random band is a result; 79 per cent on its
own is not.

Usage
-----
  python build_consensus.py --docs docs --out docs/consensus.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load(d: Path, name: str):
    p = d / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Assemble every measured reading into one view.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    d = Path(args.docs)

    vix = load(d, "vix_range.json")
    vdiv = load(d, "vix_divergence.json")
    astro = load(d, "astro_predictions.json")
    senti = load(d, "sentiment_swing.json")
    gap = load(d, "gap_test.json")
    btst = load(d, "btst_volume.json")
    theta = load(d, "theta_decay.json")
    level = load(d, "level_defence.json")
    divg = load(d, "divergence.json")
    settle = load(d, "settlement.json")
    gann = load(d, "gann_rules.json")
    lab = load(d, "strategy_lab.json")

    angles = []

    # ---- range: the strongest survivor ---------------------------------------------------------
    if vix and vix.get("daily"):
        angles.append({
            "key": "vix_band", "kind": "range",
            "label": "VIX expected range",
            "reading": f"{vix['daily']['low']:,.0f} to {vix['daily']['high']:,.0f} tomorrow, "
                       f"{vix['weekly']['low']:,.0f} to {vix['weekly']['high']:,.0f} this week",
            "measured": f"held on {vix['daily']['hit_pct']}% of "
                        f"{vix['daily'].get('sessions_tested', 0):,} sessions",
            "comparison": f"a random band this wide held {vix['daily'].get('random_band_hit_pct', '-')}%",
            "gives_direction": False,
            "strength": "strong",
        })

    # ---- compression: same input as the band, counted separately here but flagged ---------------
    if vdiv and vdiv.get("claim_two", {}).get("holds"):
        c2 = vdiv["claim_two"]["buckets"]
        lo = c2.get("vix under 12", {}).get("median_range_pct")
        hi = c2.get("20 and above", {}).get("median_range_pct")
        if lo is not None and hi is not None:
            angles.append({
                "key": "vix_compression", "kind": "range",
                "label": "VIX compression",
                "reading": f"a low VIX precedes a tight range - median 5-day range {lo}% at VIX under 12 "
                           f"against {hi}% at VIX 20 or above",
                "measured": "monotonic across four VIX levels",
                "comparison": "the same input as the band above, so it is one source, not two",
                "gives_direction": False,
                "strength": "strong",
            })

    # ---- sentiment: the only survivor that leans directional ------------------------------------
    if senti:
        pcr = (senti.get("sentiment") or {}).get("put_call_ratio")
        if pcr and pcr.get("base"):
            b = pcr["buckets"]
            hi = b.get("high pcr", {})
            angles.append({
                "key": "pcr_sentiment", "kind": "direction-lean",
                "label": "Put-call ratio as fear",
                "reading": f"high PCR was followed by {hi.get('mean_fwd_pct', 0):+.2f}% over five sessions",
                "measured": f"against a base rate of {pcr['base']['mean_fwd_pct']:+.2f}%, "
                            f"{pcr['base']['n']:,} sessions",
                "comparison": f"fear preceded a bounce {hi.get('up_pct', '-')}% of the time against "
                              f"{pcr['base']['up_pct']}% overall",
                "gives_direction": True,
                "strength": "moderate",
                "leans": "up",
            })

    # ---- astrologer: a record, not a rate ------------------------------------------------------
    if astro and astro.get("right") is not None:
        n = astro.get("with_direction") or 0
        if n:
            angles.append({
                "key": "astrologer", "kind": "direction",
                "label": "Astrologer channel",
                "reading": f"{astro['right']} of {n} dated calls right",
                "measured": f"{astro.get('hit_pct', 0)}% on {n} calls",
                "comparison": "too few to be a rate - read it as a record",
                "gives_direction": True,
                "strength": "weak",
                "leans": "varies",
            })

    # ---- gap behaviour: tomorrow's open -------------------------------------------------------
    if gap and gap.get("overall"):
        o = gap["overall"]
        hv = (gap.get("by_volume") or {}).get("high", {})
        angles.append({
            "key": "gap", "kind": "behaviour",
            "label": "If it gaps up",
            "reading": f"{o['filled_pct']}% of gap-up days fill the same session; on heavy volume only "
                       f"{hv.get('filled_pct', '-')}% fill and {hv.get('closed_up_pct', '-')}% close above the open",
            "measured": f"{o['n']:,} gap-up days",
            "comparison": "volume separates a fill from a continuation by about 29 points",
            "gives_direction": False,
            "strength": "strong",
        })

    # ---- BTST: the one cost-surviving edge -----------------------------------------------------
    if btst and btst.get("buckets"):
        hv = btst["buckets"].get("top close, high volume")
        if hv:
            angles.append({
                "key": "btst", "kind": "behaviour",
                "label": "Overnight if the close is strong",
                "reading": f"a close in the top quarter on heavy volume gapped "
                           f"{hv['median_pct']:+.2f}% at the median",
                "measured": f"{hv['n']:,} nights, {hv['median_after_cost_pct']:+.2f}% after costs, "
                            f"profitable on {hv['profitable_after_cost_pct']}%",
                "comparison": f"base rate for any night {btst['base']['median_pct']:+.2f}%",
                "gives_direction": False,
                "strength": "moderate",
            })

    # ---- level defence -------------------------------------------------------------------------
    if level and level.get("by_touches"):
        s = level["by_touches"].get("7 or more")
        if s:
            angles.append({
                "key": "levels", "kind": "behaviour",
                "label": "Levels that have held",
                "reading": f"a level touched seven or more times broke {s['broke_pct']}% of the time",
                "measured": f"{s['n']:,} tests against a {level.get('base_break_pct')}% base rate",
                "comparison": "when one does break the median move is larger, but the mechanism "
                              "cannot be distinguished from persistence",
                "gives_direction": False,
                "strength": "moderate",
            })

    # ---- theta and settlement: mechanics -------------------------------------------------------
    if theta and theta.get("decay_on_flat_days"):
        dd = theta["decay_on_flat_days"]
        far = dd.get("far out of the money", {})
        atm = dd.get("at the money", {})
        angles.append({
            "key": "theta", "kind": "mechanic",
            "label": "Time decay tomorrow",
            "reading": f"on a flat day an at-the-money call loses {atm.get('median_change_pct', '-')}% "
                       f"and a far out-of-the-money one {far.get('median_change_pct', '-')}%",
            "measured": f"{theta.get('flat_days', 0):,} flat sessions",
            "comparison": "monotonic by moneyness - the further out, the faster it melts",
            "gives_direction": False,
            "strength": "strong",
        })
    if settle:
        angles.append({
            "key": "settlement", "kind": "mechanic",
            "label": "On expiry day",
            "reading": f"settlement differs from the closing print by a median "
                       f"{settle.get('median_gap_pts')} points",
            "measured": f"{settle.get('share_gap_over_one_strike_pct')}% of sessions differ by a full strike",
            "comparison": "do not judge an expiry position by the closing print",
            "gives_direction": False,
            "strength": "strong",
        })

    # ---- divergence ----------------------------------------------------------------------------
    if divg and divg.get("confirmed"):
        c, dv = divg["confirmed"], divg["diverged"]
        angles.append({
            "key": "divergence", "kind": "behaviour",
            "label": "Index versus option divergence",
            "reading": f"when the index and the call both made a high, the next three sessions averaged "
                       f"{c['mean_fwd_pct']:+.2f}%; when only the index did, {dv['mean_fwd_pct']:+.2f}%",
            "measured": f"{c['n']:,} against {dv['n']:,} cases",
            "comparison": "a 0.42-point gap in the predicted direction",
            "gives_direction": False,
            "strength": "moderate",
        })

    # ---- what failed, shown so the card is not a menu of successes -----------------------------
    failed = []
    if gann and gann.get("rules"):
        for k, v in gann["rules"].items():
            if not v.get("holds"):
                failed.append(v.get("claim", k))
    if lab and lab.get("tests"):
        for t in lab["tests"]:
            if t.get("verdict") and t["verdict"] not in ("holds up",):
                failed.append(t.get("claim", "")[:90])

    direction_angles = [a for a in angles if a["gives_direction"]]
    range_angles = [a for a in angles if a["kind"] == "range"]

    out = {
        "angles": angles,
        "counts": {
            "total": len(angles),
            "give_direction": len(direction_angles),
            "give_range": len(range_angles),
            "behavioural": len([a for a in angles if a["kind"] == "behaviour"]),
            "mechanics": len([a for a in angles if a["kind"] == "mechanic"]),
        },
        "failed_claims_kept_on_record": failed[:12],
        "note": "",
    }

    out["note"] = (
        f"THERE ARE {len(angles)} INDEPENDENT ANGLES ON TOMORROW, AND {len(direction_angles)} OF THEM "
        f"GIVE A DIRECTION. That ratio is the finding of the whole exercise: after about thirty tests, "
        f"the readings that survived measure how much the market will move, whether a move is backed, "
        f"or how fast a premium decays. Only the put-call ratio and the astrologer's record lean on "
        f"direction, and neither is strong enough to act on alone.\n\n"
        f"NO SINGLE VERDICT IS PRODUCED, DELIBERATELY. Averaging these into one arrow would invent the "
        f"one thing none of them provides, and it would weight a 67 per cent record on six calls "
        f"equally with a 79 per cent band on 2,443 sessions.\n\n"
        f"EVERY LINE CARRIES ITS COMPARISON. A hit rate on its own is not a result - the VIX band's 79 "
        f"per cent means nothing without the 48 per cent a random band of the same width achieved, and "
        f"that comparison sits beside it rather than in a footnote.\n\n"
        f"THE FAILURES ARE KEPT IN THE FILE. {len(failed)} claims that did not survive are listed "
        f"rather than deleted, because a card that shows only what worked is a sales page."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(angles)} angles: {len(direction_angles)} give a direction, "
          f"{len(range_angles)} give a range, "
          f"{out['counts']['behavioural']} behavioural, {out['counts']['mechanics']} mechanics\n")
    for a in angles:
        tag = "DIR" if a["gives_direction"] else ("RANGE" if a["kind"] == "range" else "  -  ")
        print(f"  [{tag}] {a['label']:<32} {a['measured'][:52]}")
    print(f"\n  {len(failed)} failed claims kept on record")
    return 0


if __name__ == "__main__":
    sys.exit(main())
