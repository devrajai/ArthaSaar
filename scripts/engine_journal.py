#!/usr/bin/env python3
"""
engine_journal.py - the engine's own record: one finding a day, with its number and its file.

WHY. The site runs dozens of measured studies, but nothing wrote down what the engine learned,
when, and whether it held. A study can quietly change and nobody would notice which conclusion
moved. This writes a dated journal: each entry is a claim the repo measured, the file it came
from, the sample behind it, and a verdict.

WHAT IT DOES. Reads the study files, builds one entry per finding, and merges it into
docs/engine_journal.json. An entry already in the journal keeps its first date and its old
numbers; when a study's numbers change, the entry is marked 'changed' with the new detail, so
the record shows the movement rather than overwriting it. New findings get today's date.

Usage
-----
  python scripts/engine_journal.py --docs docs
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path


def load(docs: Path, name: str):
    p = docs / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def f(x, d=2):
    try:
        return f"{float(x):,.{d}f}"
    except Exception:
        return "n/a"


def build(docs: Path) -> list[dict]:
    out: list[dict] = []

    g = load(docs, "gann_so9.json")
    if g and g.get("gann"):
        out.append({
            "id": "gann_so9", "file": "gann_so9.json",
            "claim": "Gann Square of 9 levels are better than levels drawn at random",
            "verdict": "no edge" if str(g.get("verdict", "")).startswith("indist") else "see file",
            "detail": f"Gann {f(g['gann'].get('rate_pct'),1)}% of {g['gann'].get('tries')} tries, "
                      f"random {f(g['random'].get('rate_pct'),1)}%, z = {f(g.get('z'))}",
            "n": g["gann"].get("tries"),
        })

    m = load(docs, "max_pain_expiry.json")
    if m:
        out.append({
            "id": "max_pain_drift", "file": "max_pain_expiry.json",
            "claim": "The index drifts to max pain into expiry",
            "verdict": "fails" if not m.get("holds") else "holds",
            "detail": f"distance to max pain closed in {f(m.get('gap_closed_pct'),1)}% of "
                      f"{m.get('pairs')} pairs; a random strike {f(m.get('null_random_strike_pct'),1)}%",
            "n": m.get("pairs"),
        })

    e = load(docs, "expiry_week.json")
    if e and e.get("four_sessions_before_expiry"):
        a = e["four_sessions_before_expiry"]; b = e.get("all_other_sessions", {})
        out.append({
            "id": "expiry_week", "file": "expiry_week.json",
            "claim": "The expiry week behaves differently from other weeks",
            "verdict": "no edge",
            "detail": f"four sessions before expiry {f(a.get('mean_pct'),3)}% (n={a.get('n')}) "
                      f"against {f(b.get('mean_pct'),3)}% elsewhere; edge {f(e.get('edge_pts'),3)} pts",
            "n": a.get("n"),
        })

    ld = load(docs, "level_defence.json")
    if ld and ld.get("by_touches"):
        t = ld["by_touches"].get("7 or more", {})
        out.append({
            "id": "level_defence", "file": "level_defence.json",
            "claim": "A level touched many times holds better than one touched twice",
            "verdict": "holds",
            "detail": f"touched 7+ times broke {f(t.get('broke_pct'),1)}% of the time against a "
                      f"{f(ld.get('base_break_pct'),1)}% base, over {ld.get('observations')} observations",
            "n": ld.get("observations"),
        })

    rh = load(docs, "rule_harness.json")
    if rh:
        out.append({
            "id": "rule_harness", "file": "rule_harness.json",
            "claim": "A trading rule survives out-of-sample testing",
            "verdict": "none survived" if not rh.get("survivors") else "survivors",
            "detail": f"{rh.get('rules_tested')} rules on {rh.get('symbols')} symbols, "
                      f"in-sample {f((rh.get('is_fraction') or 0)*100,0)}% of the data, "
                      f"{len(rh.get('survivors') or [])} survived the corrected bar",
            "n": rh.get("rules_tested"),
        })

    pr = load(docs, "pattern_results.json")
    if pr and pr.get("rules"):
        rules = pr["rules"]
        pos = sum(1 for r in rules if (r.get("mean_pct") or 0) > 0)
        out.append({
            "id": "pattern_rules", "file": "pattern_results.json",
            "claim": "Classic chart patterns give an edge after cost",
            "verdict": "mostly fails",
            "detail": f"{len(rules)} rules on {pr.get('symbols')} symbols: {pos} have a positive "
                      f"mean after {f(pr.get('cost_pct'),2)}% cost",
            "n": len(rules),
        })

    dec = load(docs, "december.json")
    if dec and dec.get("dec"):
        out.append({
            "id": "december_quiet", "file": "december.json",
            "claim": "December is a quiet month for volumes and ranges",
            "verdict": "no edge",
            "detail": f"relative volume {f(dec['dec'].get('median_rel_volume'),3)} against "
                      f"{f(dec.get('other', {}).get('median_rel_volume'),3)} for the rest of the year",
            "n": dec["dec"].get("n"),
        })

    sy = load(docs, "sector_years.json")
    if sy and sy.get("winner_repeat"):
        rep = sy["winner_repeat"]
        beat = sum(1 for r in rep if r.get("beat"))
        out.append({
            "id": "sector_winner_repeat", "file": "sector_years.json",
            "claim": "Last year's winning sector keeps winning the next year",
            "verdict": "fails" if beat * 2 < len(rep) else "mixed",
            "detail": f"the year's best sector beat the all-sector median the next year in "
                      f"{beat} of {len(rep)} years",
            "n": len(rep),
        })

    mi = load(docs, "monthly_invest.json")
    if mi and mi.get("sip"):
        out.append({
            "id": "sip_vs_lump", "file": "monthly_invest.json",
            "claim": "A monthly SIP beats a lump sum in the Nifty",
            "verdict": "fails in this window",
            "detail": f"SIP {f(mi['sip'].get('annualised_pct'),2)}% a year against lump sum "
                      f"{f(mi.get('lump_sum', {}).get('annualised_pct'),2)}% over "
                      f"{mi.get('window','')} ({mi.get('months')} months)",
            "n": mi.get("months"),
        })

    ac = load(docs, "astro_calendar.json")
    if ac:
        out.append({
            "id": "nakshatra_days", "file": "astro_calendar.json",
            "claim": "Some nakshatra days carry a return edge",
            "verdict": "fails after correction",
            "detail": f"{ac.get('nakshatras_tested')} nakshatras over {ac.get('sessions')} sessions: "
                      f"{ac.get('cleared_raw')} clear the raw 5% bar, "
                      f"{ac.get('cleared_corrected')} clear the corrected one "
                      f"(about {f(ac.get('expected_false_positives'),1)} false positives expected)",
            "n": ac.get("sessions"),
        })

    vs = load(docs, "vulnerability_signals.json")
    if vs and vs.get("signals"):
        sig = vs["signals"]
        caught = max((s.get("episodes_caught") or 0) for s in sig.values()) if sig else 0
        tot = max((s.get("episodes_total") or 0) for s in sig.values()) if sig else 0
        out.append({
            "id": "drawdown_signals", "file": "vulnerability_signals.json",
            "claim": "A threshold warns before a 15% fall",
            "verdict": "no threshold caught more than half",
            "detail": f"{len(sig)} thresholds against {tot} drawdowns of "
                      f"{vs.get('min_drawdown_pct')}%+; the best caught {caught}",
            "n": tot,
        })

    ic = load(docs, "intraday_clock.json")
    if ic and ic.get("highlights"):
        h = ic["highlights"]
        out.append({
            "id": "intraday_clock", "file": "intraday_clock.json",
            "claim": "The first 30 minutes are the most active part of the day",
            "verdict": "holds in the short window",
            "detail": f"busiest slot {h.get('busiest_nifty_slot')} at "
                      f"{f(h.get('busiest_abs_5m_pct'),3)}% per 5 minutes against "
                      f"{f(h.get('quietest_abs_5m_pct'),3)}% in the quietest, over "
                      f"{ic.get('sessions_covered')} sessions - a short window",
            "n": ic.get("sessions_covered"),
        })

    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="docs/engine_journal.json")
    args = ap.parse_args()

    docs = Path(args.docs)
    outp = Path(args.out)
    today = dt.date.today().isoformat()

    old = {}
    if outp.exists():
        try:
            prev = json.loads(outp.read_text(encoding="utf-8"))
            for e in prev.get("entries", []):
                old[e.get("id")] = e
        except Exception:
            old = {}

    fresh = build(docs)
    if not fresh:
        print("no study files found - journal unchanged")
        return 1

    entries = []
    for e in fresh:
        prev = old.get(e["id"])
        e["date"] = (prev or {}).get("date", today)
        if prev and prev.get("detail") != e["detail"]:
            e["changed"] = {"from": prev.get("detail"), "on": today}
        entries.append(e)

    entries.sort(key=lambda x: (x.get("date", ""), x["id"]), reverse=True)

    out = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(entries),
        "entries": entries,
        "note": ("One entry per measured finding the repo holds: the claim, the file it came from, "
                 "the sample behind it and a verdict. An entry keeps the date it was first "
                 "recorded; when a study's numbers change the entry carries a 'changed' note with "
                 "the old detail. These are past measurements, not predictions."),
    }
    outp.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    new = [e for e in entries if e["id"] not in old]
    print(f"engine_journal: {len(entries)} entries ({len(new)} new), {outp.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
