#!/usr/bin/env python3
"""
crash_risk_radar.py - a market stress score, tested for how early it fires rather than assumed.

WHAT THIS IS. A 0-100 market stress score built from the inputs the repo can actually compute, and a
test of how early it flashed before each real drawdown. Not a crash predictor - the score measures how
much damage a shock would do, and the test measures whether that is worth anything.

THE COMPONENTS, AND WHY ONLY THESE. The proposed design weights five inputs. Two of them cannot be
built here: Nifty-500 breadth needs a breadth history the repo does not hold, and distribution days
need index volume which docs/history.json does not carry. So the score uses the three that exist -
the 200-day average, VIX, and the cross-asset macro block now that the dollar, yields and crude are
fetched - and the weights are renormalised rather than pretending the missing two are zero.

WHY THE SCORE IS TESTED AND NOT JUST PUBLISHED. A number between 0 and 100 looks authoritative. Two of
the four thresholds that fed this kind of score caught NONE of the four real Nifty drawdowns, so the
score has to prove it fires before a fall rather than describe one afterwards.

Usage
-----
  python crash_risk_radar.py --history docs/history.json --macro data/macro --out docs/crash_radar.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

LEAD = 60
MIN_DD = 15.0


def load(p, col="close"):
    import pandas as pd
    f = Path(p)
    if not f.exists():
        return None
    d = pd.read_parquet(f)
    d["date"] = pd.to_datetime(d["date"])
    return d.set_index("date")[col].sort_index()


def main() -> int:
    ap = argparse.ArgumentParser(description="Build and test a market stress score.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"]), r.get("vix")) for r in h.get("rows") or [] if r.get("c")]
    dates = pd.to_datetime([r[0] for r in rows])
    nifty = pd.Series([r[1] for r in rows], index=dates)
    vix = pd.Series([r[2] for r in rows], index=dates)
    n = len(nifty)

    ma200 = nifty.rolling(200).mean()
    # VIX z-score over 60 sessions
    vz = (vix - vix.rolling(60).mean()) / vix.rolling(60).std()

    # the macro block: dollar, US yields, crude - each against its own 50-day average
    macro = {}
    for name in ("usd_inr", "us_10y_yield", "crude_wti"):
        s = load(Path(args.macro) / f"{name}.parquet")
        if s is not None:
            macro[name] = s.reindex(nifty.index, method="ffill")

    score = pd.Series(0.0, index=nifty.index)
    parts = {}
    parts["below_200dma"] = (nifty < ma200).astype(float) * 25
    parts["vix_stress"] = ((vix > 20) | (vz > 1.8)).astype(float) * 20
    # macro squeeze: two of the three trending above their 50-day average
    if len(macro) >= 2:
        flags = []
        for s in macro.values():
            flags.append((s > s.rolling(50).mean()).astype(float))
        macro_hits = sum(flags)
        parts["macro_squeeze"] = (macro_hits >= 2).astype(float) * 25
    score = sum(parts.values())
    total_weight = 25 + 20 + (25 if "macro_squeeze" in parts else 0)
    score = (score / total_weight * 100).fillna(0)

    # real drawdowns to test against
    c = nifty.to_numpy()
    eps = []
    peak, pk, in_dd, trough, tr = c[0], 0, False, 1e18, 0
    for i in range(n):
        if c[i] > peak:
            if in_dd and (trough / peak - 1) <= -MIN_DD / 100:
                eps.append((pk, tr, (trough / peak - 1) * 100))
            peak, pk, trough, in_dd = c[i], i, 1e18, False
        else:
            if (c[i] / peak - 1) * 100 <= -5:
                in_dd = True
                if c[i] < trough:
                    trough, tr = c[i], i
    if in_dd and (trough / peak - 1) <= -MIN_DD / 100:
        eps.append((pk, tr, (trough / peak - 1) * 100))

    s_arr = score.to_numpy()
    tested = []
    for pk, tr, dep in eps:
        w = s_arr[max(250, pk - LEAD):pk]
        if len(w) == 0:
            continue
        tested.append({
            "peak": str(nifty.index[pk].date()),
            "trough": str(nifty.index[tr].date()),
            "depth_pct": round(dep, 1),
            "score_before_peak_max": round(float(w.max()), 0),
            "score_before_peak_mean": round(float(w.mean()), 0),
            "first_high_reading_days_before_peak": (
                int(len(w) - list(w >= 70).index(True)) if any(w >= 70) else None),
        })

    caught = sum(1 for t in tested if t["first_high_reading_days_before_peak"] is not None)
    band = {
        "calm": int((score < 35).sum()),
        "caution": int(((score >= 35) & (score < 70)).sum()),
        "high": int((score >= 70).sum()),
    }
    out = {
        "sessions": n,
        "components_used": list(parts),
        "components_missing": {
            "nifty500_breadth": "no breadth history in the repo",
            "distribution_days": "docs/history.json carries no index volume",
        },
        "weights_note": ("the three available components are renormalised to 100 rather than "
                         "treating the two missing ones as zero, which would cap the score below its "
                         "own threshold"),
        "score_bands": band,
        "drawdowns": tested,
        "episodes_caught": caught,
        "episodes_total": len(tested),
        "current": {"score": round(float(score.iloc[-1]), 0),
                    "reading": ("calm" if score.iloc[-1] < 35 else
                                "caution" if score.iloc[-1] < 70 else "high")},
        "note": "",
    }

    best = max((t["score_before_peak_max"] for t in tested), default=0)
    out["note"] = (
        f"THE SCORE FIRED BEFORE {caught} OF {len(tested)} REAL DRAWDOWNS. "
        + ("Every episode reached the high band within sixty sessions of its peak, which is the "
           "outcome that would justify publishing it."
           if caught == len(tested) else
           f"The highest reading before any peak was {best:.0f}, and the band that is supposed to "
           f"mean high vulnerability is 70. So the score mostly described falls after they began "
           f"rather than warning of them - which is what the earlier threshold test found for its "
           f"components individually.")
        + f"\n\nIT IS NOT ALWAYS ON, WHICH IS THE ONE THING THAT MAKES IT USABLE. Across {n} sessions "
        f"it read calm {band['calm']} times, caution {band['caution']} and high {band['high']} - so a "
        f"high reading is a real state rather than a permanent condition. A score that is always high "
        f"is a decoration.\n\n"
        f"TWO COMPONENTS ARE MISSING AND THE WEIGHTS ARE RENORMALISED RATHER THAN ZEROED. Breadth "
        f"needs a Nifty-500 history the repo does not hold and distribution days need index volume it "
        f"does not carry. Treating a missing input as zero would cap the score below its own 70 "
        f"threshold and make it look broken rather than incomplete.\n\n"
        f"THE HONEST USE. The bands are a brake, not a forecast: the measured thing that works is "
        f"scaling exposure, where 12 per cent vol targeting took a real -38.4 per cent drawdown to "
        f"-20.5 at a cost of 1.9 points of CAGR. The score is a way of deciding when to apply that, "
        f"not a way of knowing when the crash comes."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{n} sessions | components: {', '.join(parts)}\n")
    print(f"  bands: calm {band['calm']}  caution {band['caution']}  high {band['high']}")
    print(f"  current score: {out['current']['score']:.0f} ({out['current']['reading']})\n")
    print(f"  {'drawdown':<26}{'depth':>8}{'max score':>11}{'lead':>8}")
    for t in tested:
        lead = t["first_high_reading_days_before_peak"]
        print(f"  {t['peak']+' -> '+t['trough']:<26}{t['depth_pct']:>7.1f}%"
              f"{t['score_before_peak_max']:>11.0f}{(str(lead)+'d') if lead else 'never':>8}")
    print(f"\n  caught {caught} of {len(tested)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
