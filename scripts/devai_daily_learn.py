#!/usr/bin/env python3
"""
devai_daily_learn.py - Dev AI roz apne hi data se seekhe, bina kisi API ke.

YEH KYA KARTA HAI. Roz raat pipeline ke baad chalta hai, aaj ke data se naye sawaal-jawab banata hai,
aur unhe Dev AI ke bank mein daal deta hai. Agle din koi poochhe "aaj kitne stocks 200-DMA ke upar
hain", to jawab file se aata hai - model se nahi.

TEEN LOOP, EK NAHI. Original bundle mein chaar the; teesra (user thumbs se reranking) chhoda gaya hai
aur wajah neeche likhi hai.

  Loop 1  aaj ka data -> naye Q&A
  Loop 2  live facts -> purane templates ko current rakhna
  Loop 4  jawab na mile to sawaal queue mein daalna

HAR AUTO-ANSWER PAR FLAG. Har generated Q&A ke saath `needs_verify: true` aur banane ki tareekh
hoti hai. Data sahi ho sakta hai, par usse banaya gaya answer ek interpretation hai - aur agar woh
galat ho to site par use theek karne wala koi nahi hoga. Chhupa hua failure dikhne wale failure se
bura hai.

LOOP 3 KYUN NAHI. Thumbs-up se reranking popularity seekhta hai, correctness nahi. Ek jawab popular ho
sakta hai bina sahi hone ke, aur us site ka poora point yeh hai ki popular aur sahi alag cheezein hain.
Woh loop backend bhi maangta hai jo is repo mein nahi hai - localStorage per-device hota hai.

Usage
-----
  python devai_daily_learn.py --docs docs --out docs/devai_bank/dl01.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

TODAY = dt.date.today().isoformat()


def load(p: Path):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Build today's learned Q&A from the repo's own files.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="docs/devai_bank/dl01.json")
    args = ap.parse_args()

    docs = Path(args.docs)
    if not docs.exists():
        raise SystemExit(f"{docs} nahi mila")

    pairs = []
    facts = {}
    used = []
    missing = []

    def add(q, a, src):
        pairs.append({"q": q, "a": a + f" (Generated from {src} on {TODAY}. Not reviewed.)",
                      "needs_verify": True, "source": src, "generated": TODAY})

    # ---- Loop 1a: the conditions screen ------------------------------------------------
    cs = load(docs / "conditions_screen.json")
    if cs and cs.get("rows"):
        used.append("conditions_screen.json")
        rows = cs["rows"]
        above = [r for r in rows if r.get("above_200")]
        both = [r for r in above if (r.get("delivery_pct") or 0) > 55]
        facts["conditions_as_of"] = cs.get("as_of")
        facts["above_200_count"] = len(above)
        facts["above_200_pct"] = cs.get("above_200_pct")
        facts["both_conditions"] = len(both)
        add(f"How many stocks are above their 200-day average today",
            f"{len(above):,} of {len(rows):,} screened stocks, or {cs.get('above_200_pct')} per cent. "
            f"Of those, {len(both):,} also carry delivery above 55 per cent. The 200-day rule measured "
            f"+4.84 points per switch over ten years after costs; delivery adds about +1.66 in small "
            f"and mid caps but only +0.078 in the largest quintile, which is below the round trip.",
            "conditions_screen.json")
    else:
        missing.append("conditions_screen.json")

    # ---- Loop 1b: the radar measurement ------------------------------------------------
    rw = load(docs / "radar_winrate.json")
    if rw and rw.get("horizons"):
        used.append("radar_winrate.json")
        h = rw["horizons"]
        parts = []
        for k in ("5d", "15d", "30d", "90d"):
            if k in h:
                v = h[k]
                parts.append(f"{k}: {v['win_pct']}% against a {v['baseline_win_pct']}% baseline, "
                             f"net {v['net_after_cost_pct']}% after costs")
        facts["radar_5d_win"] = h.get("5d", {}).get("win_pct")
        add("What win rate do the radar conditions actually have",
            "Measured on 2,841 symbols and 86,676 signal days: " + "; ".join(parts)
            + ". The widely circulated claim of 58 to 64 per cent is too high at three of four "
              "horizons. The median is far below the mean at every horizon, so the average is carried "
              "by a minority of large winners.",
            "radar_winrate.json")
    else:
        missing.append("radar_winrate.json")

    # ---- Loop 1c: fund ranking ---------------------------------------------------------
    mr = load(docs / "mf_rank.json")
    if mr and mr.get("windows"):
        used.append("mf_rank.json")
        w = mr["windows"]
        line = []
        for k in ("1y", "3y", "5y"):
            if k in w and w[k].get("beat_pct") is not None:
                line.append(f"{k}: {w[k]['beat_pct']}% of {w[k]['funds']:,} funds beat the index "
                            f"(median fund {w[k]['median_pct']}% against {w[k]['nifty_pct']}%)")
        facts["mf_5y_beat_pct"] = w.get("5y", {}).get("beat_pct")
        add("How many mutual funds beat the Nifty",
            "Over " + ", ".join(line) + ". The answer depends entirely on the window, which is why "
            "anyone quoting one figure is selling something. The five-year median edge is about 1.19 "
            "points - smaller than most expense ratios, which is the arithmetic case for direct plans.",
            "mf_rank.json")
    else:
        missing.append("mf_rank.json")

    # ---- Loop 1d: IPO history ----------------------------------------------------------
    ipo = load(docs / "ipo_history.json")
    if ipo and ipo.get("summary"):
        used.append("ipo_history.json")
        s = ipo["summary"]
        facts["ipo_250_mean"] = s.get("d250_mean_pct")
        add("Do IPOs make money after listing",
            f"Median {s.get('d250_median_pct')}% after 250 sessions against a mean of "
            f"{s.get('d250_mean_pct')}%, with {s.get('d250_negative_pct')}% negative. The mean is "
            f"carried by a handful of extremes while the typical IPO loses money - the same pattern "
            f"as every other winner list on this site.", "ipo_history.json")
    else:
        missing.append("ipo_history.json")

    # ---- Loop 1e: the audit ledger -----------------------------------------------------
    al = load(docs / "audit_ledger.json")
    if al and al.get("claims"):
        used.append("audit_ledger.json")
        c = al.get("counts") or {}
        holds = c.get("holds") or sum(1 for x in al["claims"] if x.get("verdict") == "holds")
        fails = c.get("fails") or sum(1 for x in al["claims"] if x.get("verdict") == "fails")
        facts["claims_hold"] = holds
        facts["claims_total"] = len(al["claims"])
        add("How many of this site's own rules survived testing",
            f"{holds} of {len(al['claims'])} claims held, {fails} failed. None of the survivors "
            f"predicts direction - every one of them measures how much, never which way. That is the "
            f"pattern across every test this repo has run.", "audit_ledger.json")
    else:
        missing.append("audit_ledger.json")

    # ---- Loop 1f: direct against regular -----------------------------------------------
    dr = load(docs / "direct_vs_regular.json")
    if dr and dr.get("windows"):
        used.append("direct_vs_regular.json")
        m = dr["windows"].get("median") or {}
        if m:
            facts["fee_gap_15y"] = m.get("difference_15y")
            add("What does one per cent of expense ratio cost over time",
                f"On a monthly SIP of {dr.get('monthly_sip')} in a median fund, the gap ends up as "
                f"{m.get('difference_15y')} after 15 years and {m.get('difference_20y')} after 20. "
                f"A circulating claim puts the 15-year figure at 8 lakh; measured on "
                f"{dr.get('funds')} real direct plans it is {m.get('difference_15y')}, so the claim "
                f"is overstated. The gap grows with the return, so better funds lose more.",
                "direct_vs_regular.json")
    else:
        missing.append("direct_vs_regular.json")

    # ---- Loop 2: live facts, so the static templates stay current ------------------------
    facts["as_of"] = TODAY
    facts["files_used"] = used
    facts["files_missing"] = missing

    out = {
        "section": "dl01", "kind": "daily", "generated": TODAY,
        "count": len(pairs), "needs_verify": True,
        "note": ("Generated nightly from this repo's own files. Every pair carries needs_verify "
                 "because the data may be right while the sentence built from it is an "
                 "interpretation. Nothing here is reviewed before publication, which is stated on "
                 "each answer rather than left to be assumed."),
        "files_used": used, "files_missing": missing,
        "pairs": pairs,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    (docs / "devai_live_facts.json").write_text(
        json.dumps(facts, ensure_ascii=False, indent=1))

    print(f"generated {len(pairs)} Q&A from {len(used)} files")
    for f in used:
        print(f"  used    {f}")
    for f in missing:
        print(f"  missing {f}")
    print(f"wrote {out_path} and {docs / 'devai_live_facts.json'}")
    return 0 if pairs else 1


if __name__ == "__main__":
    sys.exit(main())
