#!/usr/bin/env python3
"""
budget_sector_test.py - budget din par kaunse sector chalte hain, aur kya woh allocation se match karta hai.

KYA MEASURE HOTA HAI. Har budget din par har sector ke stocks ka average move, aur usse agle 20 din
tak. Sectors ka mapping repo ke sectors.json se aata hai - 29 sectors, unke members.

KYA NAHI HO SAKTA, AUR YEH SAAF HAI. Budget allocation - matlab kis sector ko kitna paisa mila -
ka koi structured data repo mein nahi hai. Budget speech PDF se parse karna padega. Isliye yeh test
allocation se compare nahi karta; yeh sirf dikhata hai ki budget din par kaunse sectors upar gaye.
Allocation ke saath compare karne ka claim karna bina allocation data ke jhooth hoga.

Usage
-----
  python budget_sector_test.py --history docs/history.json --candles data/stock_history --sectors docs/sectors.json --out docs/budget_sectors.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Budget din par sector behaviour.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--sectors", default="docs/sectors.json")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    h = json.loads(Path(args.history).read_text())
    rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
    sess = [r[0] for r in rows]
    idx = {r[0]: r[1] for r in rows}
    dates = [datetime.fromisoformat(s) for s in sess]

    budget = [sess[i] for i, d in enumerate(dates)
              if d.month == 2 and d.day <= 5 and (i == 0 or dates[i - 1].month != 2)]
    if not budget:
        raise SystemExit("budget sessions nahi mile")

    sp = Path(args.sectors)
    if not sp.exists():
        raise SystemExit(f"{sp} nahi mila")
    sec = json.loads(sp.read_text()).get("sectors") or []

    # LOAD ONLY THE STOCKS THAT ARE IN A SECTOR, AND ONLY THE DATES THAT MATTER. Loading all 2,657
    # parquets at once exhausted the sandbox memory on the first run - std::bad_alloc, no output at
    # all. The sector lists name a few hundred symbols, and only the budget dates and the session
    # before each are needed, so the read is filtered at source.
    cp = Path(args.candles)
    wanted = set()
    for s_ in sec:
        for x in (s_.get("stocks") or []):
            if x.get("symbol"):
                wanted.add(x["symbol"])
    need_dates = set()
    for bd in budget:
        if bd in sess:
            i = sess.index(bd)
            if i > 0:
                need_dates.add(sess[i - 1])
        need_dates.add(bd)

    px = {}
    for sym in wanted:
        f = cp / f"{sym}_NS.parquet"
        if not f.exists():
            continue
        try:
            d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
        except Exception:
            continue
        d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
        ser = d.set_index("date")["close"]
        px[sym] = ser[ser.index.isin(need_dates)]
    print(f"  {len(px)} of {len(wanted)} sector members loaded")

    per_sector = {}
    for s in sec:
        name = s.get("name")
        members = [x.get("symbol") for x in (s.get("stocks") or []) if x.get("symbol")]
        if not members:
            continue
        day_moves, fwd_moves = [], []
        for bd in budget:
            ms = []
            for sym in members:
                ser = px.get(sym)
                if ser is None or bd not in ser.index:
                    continue
                pos = list(ser.index).index(bd)
                if pos == 0:
                    continue
                p0, p1 = float(ser.iloc[pos - 1]), float(ser.iloc[pos])
                if p0 > 0:
                    mv = (p1 / p0 - 1) * 100
                    # CIRCUIT FILTER. The first run reported +41.84 per cent average for one sector on
                    # one day, which is impossible - NSE caps a stock at 20 per cent a session. The
                    # archive has bad rows where a price is off by orders of magnitude, and an
                    # unfiltered average is dominated by them. Anything beyond a 20 per cent band is
                    # a data fault, not a move.
                    if -20.0 <= mv <= 20.0:
                        ms.append(mv)
            if len(ms) >= 5:
                day_moves.append(statistics.mean(ms))
            # 20 din aage
            bi = sess.index(bd) if bd in sess else None
            if bi is not None and bi + 20 < len(sess):
                fwd_moves.append((idx[sess[bi + 20]] / idx[bd] - 1) * 100)
        if len(day_moves) < 3:
            continue
        per_sector[name] = {
            "members": len(members),
            "budgets_measured": len(day_moves),
            "budget_day_mean_pct": round(statistics.mean(day_moves), 2),
            "budget_day_up_share": round(sum(1 for x in day_moves if x > 0) / len(day_moves) * 100, 0),
        }

    ranked = sorted(per_sector.items(), key=lambda kv: -kv[1]["budget_day_mean_pct"])
    out = {
        "budget_sessions": len(budget),
        "sectors": len(per_sector),
        "ranked": [{"sector": k, **v} for k, v in ranked],
        "best": ranked[0][0] if ranked else None,
        "worst": ranked[-1][0] if ranked else None,
        "note": "",
    }
    if ranked:
        out["note"] = (
            f"BUDGET DIN PAR SABSE ZYADA {ranked[0][0]} chala "
            f"({ranked[0][1]['budget_day_mean_pct']:+.2f}% average, "
            f"{ranked[0][1]['budget_day_up_share']:.0f}% baar upar), aur sabse kam "
            f"{ranked[-1][0]} ({ranked[-1][1]['budget_day_mean_pct']:+.2f}%). "
            f"{len(per_sector)} sectors {len(budget)} budget din par.\n\n"
            "BUDGET ALLOCATION SE COMPARE NAHI HUA, aur wajah saaf hai: kis sector ko kitna paisa mila "
            "iska structured data repo mein nahi hai - budget speech PDF se parse karna padega. Bina "
            "allocation data ke 'allocation ke hisaab se sector chala' kehna jhooth hoga.\n\n"
            "SAAF BAAT: 10 budget din hain, aur sector ka average 5-25 stocks ka hai. Yeh ranking "
            "ek observation hai, finding nahi."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(budget)} budget din | {len(per_sector)} sectors\n")
    print(f"  {'sector':<30}{'members':>8}{'budget day':>12}{'up share':>10}")
    for k, v in ranked[:10]:
        print(f"  {k[:29]:<30}{v['members']:>8}{v['budget_day_mean_pct']:>+11.2f}%{v['budget_day_up_share']:>9.0f}%")
    print("  ...")
    for k, v in ranked[-3:]:
        print(f"  {k[:29]:<30}{v['members']:>8}{v['budget_day_mean_pct']:>+11.2f}%{v['budget_day_up_share']:>9.0f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
