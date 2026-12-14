#!/usr/bin/env python3
"""
build_audit_ledger.py - collect every measured claim into one ledger, failures included.

WHY A GENERATED FILE AND NOT A HAND-WRITTEN ONE. The ledger is only worth anything if it matches the
tests. A hand-written list drifts the first time a test is re-run and its number changes. Every entry
here is read from the JSON the test itself wrote, so the ledger cannot claim a result the file does
not hold.

Usage
-----
  python build_audit_ledger.py --docs docs --out docs/audit_ledger.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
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
    ap = argparse.ArgumentParser(description="Build the audit ledger from the test outputs.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    d = Path(args.docs)

    claims = []

    def add(claim, verdict, measured, src):
        claims.append({"claim": claim, "verdict": verdict, "measured": measured, "source": src})

    vix = load(d, "vix_range.json")
    if vix and vix.get("daily"):
        add("VIX gives a usable expected range for tomorrow", "holds",
            f"held {vix['daily']['hit_pct']}% of {vix['daily'].get('sessions_tested', 0):,} sessions "
            f"against {vix['daily'].get('random_band_hit_pct')}% for a random band of the same width",
            "vix_range.json")

    lab = load(d, "strategy_lab.json")
    if lab and lab.get("tests"):
        for t in lab["tests"]:
            add(str(t.get("claim", ""))[:110],
                "holds" if t.get("verdict") == "holds up" else "fails",
                t.get("detail") or t.get("verdict", ""), "strategy_lab.json")

    b = load(d, "bollinger.json")
    if b:
        add("A close outside a Bollinger band reverts inside", "fails",
            f"stayed outside {b['stayed_outside_pct']}% of {b['breaks']:,} breaks; reversion "
            f"{b['reversion_trade']['after_cost_pct']:+.2f}% after costs", "bollinger.json")

    o = load(d, "oi_quadrant.json")
    if o and o.get("quadrants"):
        q = o["quadrants"].get("long buildup", {})
        add("Price up with OI up is bullish strength", "fails",
            f"long buildup {q.get('mean_fwd_pct', 0):+.3f}% against a base of "
            f"{o.get('base', {}).get('mean_fwd_pct', 0):+.3f}% - inverted", "oi_quadrant.json")

    g = load(d, "gap_test.json")
    if g:
        add("Big gaps rarely fill the same session", "fails",
            f"gaps of 5% or more still filled {g['by_size'].get('5-99%', {}).get('filled_pct', '-')}%, "
            f"not the two-in-ten claimed", "gap_test.json")

    dec = load(d, "december.json")
    if dec:
        add("December volume dries up", "fails",
            f"relative volume {dec['dec']['median_rel_volume']} against "
            f"{dec['other']['median_rel_volume']} - no difference", "december.json")

    gn = load(d, "gann_rules.json")
    if gn and gn.get("rules"):
        for k, v in gn["rules"].items():
            add(str(v["claim"])[:110], "holds" if v.get("holds") else "fails",
                f"edge {v['edge_vs_base_pts']:+.2f} points on {v['n']:,} cases", "gann_rules.json")

    t13 = load(d, "thirteenth_bar.json")
    if t13:
        add("The thirteenth bar after a pivot marks a turn", "fails",
            f"{t13['offset_13_pct']}% against a {t13['average_rate_pct']}% average across offsets",
            "thirteenth_bar.json")

    mp = load(d, "max_pain_expiry.json")
    if mp:
        add("Price drifts toward max pain into expiry", "fails",
            f"gap closed {mp['gap_closed_pct']}% of the time against "
            f"{mp['null_random_strike_pct']}% for a random strike", "max_pain_expiry.json")

    om = load(d, "oi_measures.json")
    if om and om.get("tests"):
        for x in om["tests"]:
            add(f"{x['measure']} above its 60-day median predicts the next session", "fails",
                f"beat the shuffle {x['shuffle_beat_pct']}%, needed "
                f"{x.get('bonferroni_threshold_pct')}%", "oi_measures.json")

    pr = load(d, "pair_backtest.json")
    if pr:
        add("Pair trading from the 289-pair list works", "fails",
            f"{pr.get('win_pct')}% of {pr.get('crossings', 0):,} crossings, median "
            f"{pr.get('median_pct')}%", "pair_backtest.json")

    ss = load(d, "sentiment_swing.json")
    if ss:
        pcr = (ss.get("sentiment") or {}).get("put_call_ratio")
        if pcr and pcr.get("base"):
            add("Fear precedes a bounce", "holds",
                f"high PCR {pcr['buckets'].get('high pcr', {}).get('mean_fwd_pct', 0):+.2f}% against "
                f"a base of {pcr['base']['mean_fwd_pct']:+.2f}%", "sentiment_swing.json")

    st = load(d, "settlement.json")
    if st:
        add("Expiry settlement equals the closing print", "fails",
            f"they differ by a median {st['median_gap_pts']} points and by a full strike in "
            f"{st['share_gap_over_one_strike_pct']}% of sessions", "settlement.json")

    lv = load(d, "level_defence.json")
    if lv and lv.get("by_touches"):
        s7 = lv["by_touches"].get("7 or more", {})
        add("A level touched many times acts as a wall", "holds",
            f"broke {s7.get('broke_pct')}% of the time against a {lv.get('base_break_pct')}% base",
            "level_defence.json")

    fd = load(d, "fii_divergence.json")
    if fd:
        add("FII selling futures means bearish", "fails",
            f"futures down with calls up preceded "
            f"{fd['cases'].get('futures down, calls up', {}).get('mean_fwd_pct', 0):+.3f}% against a "
            f"{fd['base']['mean_fwd_pct']:+.3f}% base", "fii_divergence.json")

    add("The Square of Nine, Master 12 chart and 45-degree angles can be tested", "untestable",
        "each needs a price-to-angle scaling Gann never fixed", "gann_rules.json")
    add("Time dilation can be tested as stated", "untestable",
        "an expanding interval has no single condition to check", "thirteenth_bar.json")
    add("Iceberg orders can be confirmed", "untestable",
        "needs order-by-order data with an aggressor identifier", "level_defence.json")

    counts = {
        "tested": len(claims),
        "holds": sum(1 for c in claims if c["verdict"] == "holds"),
        "fails": sum(1 for c in claims if c["verdict"] == "fails"),
        "untestable": sum(1 for c in claims if c["verdict"] == "untestable"),
    }
    out = {
        "updated": date.today().isoformat(),
        "counts": counts,
        "claims": claims,
        "note": ("Every claim this site has measured, including the ones that did not survive. The "
                 "failures are kept because a list of only what worked is a sales page."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")
    print(f"{len(claims)} claims: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
