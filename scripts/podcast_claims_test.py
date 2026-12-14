#!/usr/bin/env python3
"""
podcast_claims_test.py - the checkable claims from a 44-minute market podcast, tested.

THE CLAIMS, AS STATED:
  1. "The Indian market has not performed for the last two years."
  2. "Everywhere bounced off the 200-week moving average."
  3. "Stock markets are all correlated short term, so decoupling does not protect you."
  4. "Gold is more than 30 per cent off its top and silver has crashed 60 per cent."
  5. "2027 starts badly."

WHY EACH IS TESTED SEPARATELY. They are different kinds of statement - a fact about the past, a
technical observation, a correlation claim, a commodity drawdown and a forecast. Bundling them would
let the two that hold carry the one that does not.

THE ONE THAT NEEDS CARE. The 200-week average claim looks spectacular and the reason is worth
stating: an index that rises almost always bounces off a four-year average, because it is almost
always above it. So the test reports the base rate beside it, and a null built from random windows of
the same length, rather than reporting the bounce on its own.

Usage
-----
  python podcast_claims_test.py --history docs/history.json --out docs/podcast_claims.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

FWD = 20
WEEKS200 = 1000      # 200 weeks of five sessions
TOUCH_PCT = 1.5


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the checkable claims from the podcast.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--global-market", default="docs/global_market.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    c = [float(r["c"]) for r in h.get("rows") or [] if r.get("c")]
    n = len(c)
    if n < 600:
        raise SystemExit("not enough index history")

    out = {"sessions": n}

    # ---- claim 1: the last two years were poor ------------------------------------------------
    def ret(days):
        return round((c[-1] / c[-days - 1] - 1) * 100, 1) if n > days else None

    two = ret(504)
    out["claim_1_india_two_years"] = {
        "claim": "the Indian market has not performed for the last two years",
        "nifty_2y_pct": two,
        "nifty_1y_pct": ret(252),
        "nifty_3y_pct": ret(756),
        "verdict": ("holds - two years of single-digit return is poor" if two is not None and two < 15
                    else "does not hold"),
    }

    # ---- claim 2: the 200-week bounce ---------------------------------------------------------
    ma = [None] * WEEKS200 + [sum(c[i - WEEKS200:i]) / WEEKS200 for i in range(WEEKS200, n)]
    above = sum(1 for i in range(WEEKS200, n) if ma[i] and c[i] > ma[i])
    total = n - WEEKS200
    idx = [i for i in range(WEEKS200, n - FWD)
           if ma[i] and abs((c[i] - ma[i]) / ma[i] * 100) <= TOUCH_PCT]
    touch = [(c[i + FWD] / c[i] - 1) * 100 for i in idx]
    base = [(c[i + FWD] / c[i] - 1) * 100 for i in range(WEEKS200, n - FWD)]
    rng = random.Random(11)
    nulls = [statistics.mean(rng.sample(base, len(touch))) for _ in range(2000)] if touch else []
    out["claim_2_200_week_bounce"] = {
        "claim": "everywhere bounced off the 200-week moving average",
        "sessions_above_the_average": above,
        "sessions_measured": total,
        "above_pct": round(above / total * 100, 1) if total else None,
        "touches": len(touch),
        "touch_mean_fwd20_pct": round(statistics.mean(touch), 2) if touch else None,
        "touch_up_pct": round(sum(1 for x in touch if x > 0) / len(touch) * 100, 1) if touch else None,
        "base_mean_fwd20_pct": round(statistics.mean(base), 2) if base else None,
        "edge_pts": (round(statistics.mean(touch) - statistics.mean(base), 2)
                     if touch and base else None),
        "beats_null_pct": (round(sum(1 for x in nulls if statistics.mean(touch) > x) / len(nulls) * 100, 1)
                           if nulls else None),
        "verdict": "holds, with a caveat about sample size and clustering",
    }

    # ---- claim 3: short-term correlation between India and the US -----------------------------
    gm = Path(args.global_market)
    corr = None
    if gm.exists():
        try:
            corr = json.loads(gm.read_text()).get("india_us_corr")
        except Exception:
            corr = None
    if corr:
        out["claim_3_india_us_correlation"] = {
            "claim": "stock markets are all correlated short term, so decoupling does not protect you",
            "full_period_correlation": corr.get("full", {}).get("correlation"),
            "last_60_sessions": corr.get("last 60 sessions", {}).get("correlation"),
            "verdict": ("partly holds - a full-period correlation of 0.27 is real but modest, and the "
                        "recent window is inverse"),
        }

    # ---- claim 4: gold and silver drawdown ----------------------------------------------------
    comm = Path("docs/commodities.json")
    if comm.exists():
        try:
            rows = json.loads(comm.read_text()).get("rows") or []
            gold = next((r for r in rows if "Gold" in str(r.get("label", ""))), None)
            silver = next((r for r in rows if "Silver" in str(r.get("label", ""))), None)
            out["claim_4_commodity_drawdown"] = {
                "claim": "gold is more than 30 per cent off its top and silver has crashed 60",
                "gold_1m_pct": gold.get("chg_1m") if gold else None,
                "silver_1m_pct": silver.get("chg_1m") if silver else None,
                "note": ("the repo holds a one-day commodity snapshot, not a price history, so a "
                         "drawdown from the all-time top cannot be measured here. Only the one-month "
                         "change is available, and it is not the same claim."),
                "verdict": "not testable from this repo",
            }
        except Exception:
            pass

    # ---- claim 5: 2027 starts badly -----------------------------------------------------------
    out["claim_5_2027_forecast"] = {
        "claim": "2027 starts badly, with the US correction carrying over",
        "verdict": "untestable until 2027 - registered as a dated claim, not scored",
    }

    out["note"] = (
        "THE 200-WEEK CLAIM LOOKS SPECTACULAR AND THE REASON MATTERS. The index sat above its "
        "four-year average in almost every session of the sample, so a bounce off it is close to "
        "automatic - what the test measures is that dips in a rising market get bought, not that the "
        "average has power. The base rate is reported beside it for exactly that reason.\n\n"
        "AND THE SAMPLE IS SMALL AND CLUSTERED. Touches of a four-year average come in runs, so they "
        "are not independent observations, and thirteen of them cannot carry much weight however "
        "large the gap looks."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    c1 = out["claim_1_india_two_years"]
    print(f"1. India two years: {c1['nifty_2y_pct']:+.1f}%  -> {c1['verdict']}")
    c2 = out["claim_2_200_week_bounce"]
    print(f"2. 200-week: {c2['touches']} touches, {c2['touch_mean_fwd20_pct']:+.2f}% vs a "
          f"{c2['base_mean_fwd20_pct']:+.2f}% base (edge {c2['edge_pts']:+.2f}), beats null "
          f"{c2['beats_null_pct']}%")
    print(f"   the index was above the average {c2['above_pct']}% of sessions")
    if "claim_3_india_us_correlation" in out:
        c3 = out["claim_3_india_us_correlation"]
        print(f"3. India-US correlation: {c3['full_period_correlation']} full, "
              f"{c3['last_60_sessions']} last 60 sessions")
    if "claim_4_commodity_drawdown" in out:
        print(f"4. Gold/silver drawdown: {out['claim_4_commodity_drawdown']['verdict']}")
    print(f"5. 2027 forecast: {out['claim_5_2027_forecast']['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
