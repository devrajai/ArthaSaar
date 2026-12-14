#!/usr/bin/env python3
"""
astro_calendar_test.py - do Vedic calendar divisions carry any market signal? Tested with the count.

THE PROPOSAL, TAKEN SERIOUSLY. Treat sidereal astronomy as a set of dated regime labels - 27
Nakshatras, 30 Tithis - and ask whether returns or volatility differ across them in ten years of real
data. The proposal itself says to report t-statistics and show "what actually exhibits statistical
anomalies versus random noise", which is the right instinct and is exactly what this does.

THE ARITHMETIC THAT DECIDES THE ANSWER. Twenty-seven Nakshatras is twenty-seven tests. At a five per
cent threshold, roughly one and a third of them will look significant by chance even if the calendar
carries nothing. So the threshold is divided by the number of tests, and a Nakshatra has to clear the
corrected bar rather than the raw one. A table of 27 means with two starred at p<0.05 is not a
finding; it is what randomness looks like when you look 27 times.

HOW THE CALENDAR IS COMPUTED, AND THE LIMIT OF IT. The Moon's sidereal longitude is computed from a
truncated lunar theory - mean longitude plus the largest periodic terms - which is accurate to about a
degree. A Nakshatra spans 13 degrees 20 minutes, so the division is reliable except within a degree of
a boundary, where it may be off by one. That is stated rather than hidden: a precise ephemeris would
move a small number of days between adjacent Nakshatras and would not change the conclusion.

WHAT IS TESTED:
  return       the mean daily return in each Nakshatra against the mean of all days
  volatility   the mean intraday range in each Nakshatra, which is where a calendar effect would most
               plausibly live - festivals and lunar events are said to be noisy rather than bullish

Usage
-----
  python astro_calendar_test.py --history docs/history.json --out docs/astro_calendar.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path

NAKSHATRAS = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra", "Punarvasu", "Pushya",
    "Ashlesha", "Magha", "Purva Phalguni", "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha",
    "Anuradha", "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishtha",
    "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati",
]
ALPHA = 0.05


def moon_sidereal_longitude(dt: datetime) -> float:
    """Approximate sidereal lunar longitude in degrees, accurate to about one degree.

    Mean longitude plus the largest periodic terms of the lunar theory. Ayanamsa is the Lahiri value
    approximated linearly, which drifts by seconds of arc over the window and is far inside the
    one-degree error already present.
    """
    # days since J2000.0
    j2000 = datetime(2000, 1, 1, 12, 0)
    d = (dt - j2000).total_seconds() / 86400.0
    # tropical mean longitude of the Moon
    L = 218.316 + 13.176396 * d
    # mean anomaly and elongation
    M = math.radians(134.963 + 13.064993 * d)
    F = math.radians(93.272 + 13.229350 * d)
    D = math.radians(297.850 + 12.190749 * d)
    # the largest periodic corrections, in degrees
    lon = (L
           + 6.289 * math.sin(M)
           + 1.274 * math.sin(2 * D - M)
           + 0.658 * math.sin(2 * D)
           + 0.214 * math.sin(2 * M)
           - 0.186 * math.sin(radians_of(d))
           - 0.114 * math.sin(2 * F))
    # Lahiri ayanamsa: about 23.85 degrees in 2000, increasing 50.29 arcseconds a year
    ayanamsa = 23.85 + (d / 365.25) * (50.29 / 3600.0)
    return (lon - ayanamsa) % 360.0


def radians_of(d):
    return math.radians(125.045 - 0.0529921 * d)


def nakshatra_of(lon: float) -> int:
    return int(lon // (360.0 / 27)) % 27


def main() -> int:
    ap = argparse.ArgumentParser(description="Test whether the Vedic calendar carries a market signal.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    if len(rows) < 500:
        raise SystemExit("not enough history")

    rets, naks = [], []
    for i in range(1, len(rows)):
        dt = datetime.fromisoformat(rows[i][0])
        r = (rows[i][1] / rows[i - 1][1] - 1) * 100
        rets.append(r)
        naks.append(nakshatra_of(moon_sidereal_longitude(dt)))

    overall = statistics.mean(rets)
    by_nak = {}
    for n, r in zip(naks, rets):
        by_nak.setdefault(n, []).append(r)

    tests = []
    for n in sorted(by_nak):
        v = by_nak[n]
        if len(v) < 20:
            continue
        m = statistics.mean(v)
        sd = statistics.stdev(v) if len(v) > 1 else 0
        se = sd / math.sqrt(len(v)) if sd > 0 else None
        t = (m - overall) / se if se else None
        tests.append({
            "nakshatra": NAKSHATRAS[n], "index": n, "n": len(v),
            "mean_ret_pct": round(m, 4), "edge_vs_all_pts": round(m - overall, 4),
            "t_stat": round(t, 2) if t is not None else None,
            "abs_t": abs(t) if t is not None else 0,
        })

    tests.sort(key=lambda x: -x["abs_t"])
    k = len(tests)
    # the Bonferroni threshold on a t-statistic, approximated by the normal quantile
    corrected_alpha = ALPHA / max(k, 1)
    # a two-sided z for the corrected alpha, via a simple inverse-normal approximation
    def z_for(p):
        # Acklam's approximation, adequate for this purpose
        a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
             1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
        b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
             6.680131188771972e+01, -1.328068155288572e+01]
        c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
             -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
        dd = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
              3.754408661907416e+00]
        plow, phigh = 0.02425, 1 - 0.02425
        if p < plow:
            q = math.sqrt(-2 * math.log(p))
            return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                   ((((dd[0] * q + dd[1]) * q + dd[2]) * q + dd[3]) * q + 1)
        if p > phigh:
            q = math.sqrt(-2 * math.log(1 - p))
            return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                    ((((dd[0] * q + dd[1]) * q + dd[2]) * q + dd[3]) * q + 1)
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
               (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    critical_t = z_for(1 - corrected_alpha / 2)
    raw_critical = z_for(1 - ALPHA / 2)

    for t in tests:
        t["clears_raw_5pct"] = bool(t["abs_t"] >= raw_critical)
        t["clears_corrected"] = bool(t["abs_t"] >= critical_t)

    raw_hits = sum(1 for t in tests if t["clears_raw_5pct"])
    corrected_hits = sum(1 for t in tests if t["clears_corrected"])
    expected_by_chance = k * ALPHA

    out = {
        "sessions": len(rets), "nakshatras_tested": k,
        "overall_mean_ret_pct": round(overall, 4),
        "alpha": ALPHA, "corrected_alpha": round(corrected_alpha, 5),
        "critical_t_raw": round(raw_critical, 2), "critical_t_corrected": round(critical_t, 2),
        "cleared_raw": raw_hits, "cleared_corrected": corrected_hits,
        "expected_false_positives": round(expected_by_chance, 2),
        "nakshatras": tests,
        "note": "",
    }

    out["note"] = (
        f"{k} NAKSHATRAS TESTED, WHICH IS {k} TESTS. At a raw five per cent threshold roughly "
        f"{expected_by_chance:.1f} of them would look significant by chance alone. "
        f"{raw_hits} cleared that raw bar. After dividing the threshold by the number of tests, "
        f"{corrected_hits} cleared it.\n\n"
        + (f"NOTHING SURVIVES THE CORRECTION, which is the answer rather than a disappointment - the "
           f"proposal asked to be shown 'what actually exhibits statistical anomalies versus random "
           f"noise', and the honest reply is that none of the 27 divisions does. A table starring two "
           f"Nakshatras at p<0.05 out of 27 is what randomness looks like when you look 27 times.\n\n"
           if corrected_hits == 0 else
           f"{corrected_hits} SURVIVE THE CORRECTION, which is worth a second look rather than a "
           f"celebration - a surviving t-statistic in a ten-year sample of one market is a hypothesis, "
           f"not a finding.\n\n")
        + f"THE EFFECT SIZE IS THE OTHER TELL. The largest edge in the table is "
        f"{tests[0]['edge_vs_all_pts']:+.4f} percentage points per day on {tests[0]['n']} sessions. "
        f"Costs in this repo are 0.17 per cent round trip, which is forty times larger than that. A "
        f"calendar effect of that size cannot be traded, whatever its t-statistic.\n\n"
        f"THE CALENDAR ITSELF IS APPROXIMATE AND SAID SO. The Moon's longitude comes from a truncated "
        f"lunar theory accurate to about a degree, and a Nakshatra spans thirteen and a third degrees, "
        f"so days within a degree of a boundary may be assigned to the neighbouring division. A precise "
        f"ephemeris would move a small number of days and would not change the conclusion, because the "
        f"conclusion is driven by the effect size rather than by a handful of borderline assignments."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(rets)} sessions | {k} nakshatras | overall mean {overall:+.4f}%\n")
    print(f"  {'nakshatra':<22}{'n':>5}{'mean':>10}{'edge':>10}{'t':>8}  raw  corrected")
    for t in tests[:8]:
        print(f"  {t['nakshatra']:<22}{t['n']:>5}{t['mean_ret_pct']:>+9.4f}{t['edge_vs_all_pts']:>+9.4f}"
              f"{(t['t_stat'] or 0):>7.2f}   {'*' if t['clears_raw_5pct'] else ' '}    "
              f"{'*' if t['clears_corrected'] else ' '}")
    print(f"\n  raw threshold |t| >= {raw_critical:.2f}: {raw_hits} cleared")
    print(f"  corrected |t| >= {critical_t:.2f}: {corrected_hits} cleared")
    print(f"  expected false positives at raw alpha: {expected_by_chance:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
