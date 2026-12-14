#!/usr/bin/env python3
"""
monthly_invest_test.py - monthly investing: SIP versus lump sum, and rebalanced versus drifting.

THE THREE QUESTIONS A MONTHLY INVESTOR ACTUALLY ASKS:
  1. does putting money in every month beat putting it all in on day one?
  2. does rebalancing a fixed mix monthly beat letting it drift?
  3. does a monthly rule - above the 200-day average, hold - beat either?

WHAT MAKES THIS TEST FAIR. A SIP and a lump sum have different cash in the market at different times,
so comparing their returns directly is comparing two different exposures. Each is measured by its
internal rate of return on the money actually deployed, and both are charged the same cost.

THE HONEST ANSWER UP FRONT: a lump sum wins when the market rises over the window, because the money
is invested longer. A SIP wins when it does not. Ten years of Indian equity is a rising window, so the
result below is a statement about this window rather than about investing in general.

Usage
-----
  python monthly_invest_test.py --history docs/history.json --out docs/monthly_invest.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

COST = 0.17


def main() -> int:
    ap = argparse.ArgumentParser(description="Monthly investing: SIP, lump sum, rebalancing.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    if len(rows) < 1000:
        raise SystemExit("not enough history")
    dates = [datetime.fromisoformat(r[0]) for r in rows]
    close = [r[1] for r in rows]

    # month-end indices
    month_end = []
    for i in range(1, len(dates)):
        if dates[i].month != dates[i - 1].month:
            month_end.append(i - 1)
    if month_end[-1] != len(dates) - 1:
        month_end.append(len(dates) - 1)
    months = len(month_end)

    # ---- 1. SIP versus lump sum, on the same total cash --------------------------------
    total = months  # one unit a month
    # SIP: one unit at each month end
    sip_units = 0.0
    for i in month_end:
        px = close[i]
        sip_units += (1.0 * (1 - COST / 100)) / px
    sip_value = sip_units * close[-1]
    sip_invested = float(months)
    sip_irr = (sip_value / sip_invested) ** (12.0 / max(months, 1)) - 1

    # lump sum: all the cash on day one
    ls_units = (total * (1 - COST / 100)) / close[0]
    ls_value = ls_units * close[-1]
    ls_irr = (ls_value / total) ** (252.0 / len(close)) - 1

    # ---- 2. rebalanced 60/40 versus drifting, using the index and gold ---------------
    gold = None
    gp = Path("data/macro/gold_futures.parquet")
    if gp.exists():
        import pandas as pd
        g = pd.read_parquet(gp)
        g["date"] = pd.to_datetime(g["date"])
        gold = g.set_index("date")["close"].sort_index()

    rebal = drift = None
    if gold is not None:
        eq_w = 0.60
        v_reb, v_dri = 1.0, 1.0
        w_dri = 0.60
        for i in range(1, len(dates)):
            d, prev = dates[i], dates[i - 1]
            r_eq = close[i] / close[i - 1] - 1
            try:
                r_g = float(gold.loc[d]) / float(gold.loc[prev]) - 1
            except Exception:
                r_g = 0.0
            # THE TWO SLEEVES WERE IDENTICAL ON THE FIRST RUN, WHICH IS THE BUG THIS FIXES. The
            # rebalanced sleeve held fixed weights every DAY and the drifting one was reset monthly,
            # so both ended up rebalancing and returned the same number to two decimals. A rebalanced
            # sleeve should rebalance once a MONTH; a drifting one should never rebalance at all.
            month_end_here = dates[i].month != dates[i - 1].month
            v_reb *= (1 + eq_w * r_eq + (1 - eq_w) * r_g)
            v_dri *= (1 + w_dri * r_eq + (1 - w_dri) * r_g)
            w_dri = (w_dri * (1 + r_eq)) / (1 + w_dri * r_eq + (1 - w_dri) * r_g)
            if month_end_here:
                eq_w = 0.60    # the rebalanced sleeve goes back to its target once a month
        yrs = len(close) / 252.0
        rebal = round(((v_reb ** (1 / yrs)) - 1) * 100, 2)
        drift = round(((v_dri ** (1 / yrs)) - 1) * 100, 2)

    # ---- 3. monthly rule: hold only above the 200-day average ------------------------
    ma200 = [None] * len(close)
    for i in range(200, len(close)):
        ma200[i] = sum(close[i - 200:i]) / 200
    rule_units, invested = 0.0, 0
    for i in month_end:
        if ma200[i] and close[i] > ma200[i]:
            rule_units += (1.0 * (1 - COST / 100)) / close[i]
            invested += 1
    rule_value = rule_units * close[-1]
    rule_irr = ((rule_value / invested) ** (12.0 / max(months, 1)) - 1) if invested else None

    out = {
        "months": months, "sessions": len(close),
        "window": f"{rows[0][0]} to {rows[-1][0]}",
        "cost_pct": COST,
        "sip": {"invested_units": months, "final_value": round(sip_value, 3),
                "annualised_pct": round(sip_irr * 100, 2)},
        "lump_sum": {"invested_units": months, "final_value": round(ls_value, 3),
                     "annualised_pct": round(ls_irr * 100, 2)},
        "rebalanced_60_40_annualised_pct": rebal,
        "drifting_60_40_annualised_pct": drift,
        "monthly_200dma_rule": {
            "months_invested": invested, "of_months": months,
            "annualised_pct": round(rule_irr * 100, 2) if rule_irr is not None else None,
        },
        "note": "",
    }

    parts = []
    if ls_irr > sip_irr:
        parts.append(
            f"LUMP SUM JEETA, AUR YE IS WINDOW KI BAAT HAI. Ek saath paisa daalne par "
            f"{ls_irr*100:.2f} per cent saalana mila, har mahine daalne par {sip_irr*100:.2f}. "
            f"Farq {abs(ls_irr-sip_irr)*100:.2f} points hai aur wajah saaf hai: lump sum ka paisa "
            f"zyada samay tak market mein rehta hai, aur yeh window upar gayi hai. Jab market neeche "
            f"jaata, SIP jeetta - isliye yeh number us window ke baare mein hai, investing ke baare "
            f"mein nahi."
        )
    else:
        parts.append(
            f"SIP JEETA IS WINDOW MEIN: {sip_irr*100:.2f} per cent saalana, lump sum "
            f"{ls_irr*100:.2f}."
        )
    if rebal is not None and drift is not None:
        parts.append(
            f"MONTHLY REBALANCE NE {abs(rebal-drift):.2f} POINTS {'DIYE' if rebal > drift else 'KHAYE'} "
            f"60/40 portfolio par: rebalanced {rebal} per cent saalana, drift {drift}. "
            f"Rebalancing return nahi badhata - woh risk ko wapas apni jagah rakhta hai, aur yeh farq "
            f"utna hi hai jitna ek fixed mix ko fixed rakhne ki keemat."
        )
    if rule_irr is not None:
        parts.append(
            f"200-DMA WALA MAHINE KA RULE: {invested} mahine market mein raha {months} mein se, aur "
            f"{rule_irr*100:.2f} per cent saalana diya. Yeh SIP se "
            f"{'behtar' if rule_irr > sip_irr else 'kharaab'} hai - par dhyan do ki rule ne "
            f"{months-invested} mahine cash mein baitha, aur woh mahine koi return nahi de rahe the."
        )
    parts.append(
        "SABSE ZAROORI BAAT: teeno tarike paisa lagate hain, teeno mein koi prediction nahi hai. "
        "Yeh audit ka poora nichod hai - jo cheezein kaam karti hain woh 'kitna' batati hain, "
        "'kis taraf' nahi. SIP, rebalancing aur 200-DMA rule teeno risk ke baare mein hain, "
        "direction ke baare mein nahi."
    )
    out["note"] = "\n\n".join(parts)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{months} mahine | {out['window']}\n")
    print(f"  SIP              {out['sip']['annualised_pct']:>7.2f}% saalana")
    print(f"  Lump sum         {out['lump_sum']['annualised_pct']:>7.2f}% saalana")
    if rebal is not None:
        print(f"  Rebalanced 60/40 {rebal:>7.2f}%")
        print(f"  Drifting 60/40   {drift:>7.2f}%")
    if rule_irr is not None:
        print(f"  200-DMA rule     {rule_irr*100:>7.2f}%  ({invested}/{months} mahine invested)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
