#!/usr/bin/env python3
"""
build_nfp_study.py - what the Nifty does around the US jobs report, charted like the Fed card.

THE EVENT. The US Employment Situation (non-farm payrolls) is released at 8:30 am ET, which is
7:00 pm IST - after the Indian close. So the session that reacts to it is the NEXT one, and the
Friday itself only carries the anticipation.

WHICH FRIDAY. NFP is normally the first Friday of the month. The BLS schedule moves it in some
months (2025: 10 Jan, 7 Feb, 7 Mar, 4 Apr, 2 May, 1 Aug, 5 Sep, 20 Nov; 2026: 9 Jan, 11 Feb,
6 Mar, 3 Apr), and those dates are corrected here from the published schedule. Every other
month uses the first Friday. A month the Nifty did not trade on that Friday is skipped.

NOT A FORECAST. 111 observations; the largest are the COVID shock and the April 2025 tariff
sell-off, and one of them moves the average on its own.
"""
from __future__ import annotations

import datetime as dt
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/nfp_study.json"
NIFTY = "data/macro/nifty_index.parquet"
FROM_YEAR, TO_YEAR = 2017, 2026

# Dates the BLS schedule moved off the first Friday (read from bls.gov/schedule/<year>/).
CORRECTIONS = {
    # 4 July 2025 was a US holiday (Independence Day) - the June report came on the Thursday
    "2025-07-04": "2025-07-03",
    # March 2024: the February report slipped a week
    "2024-03-01": "2024-03-08",
    "2025-01-03": "2025-01-10", "2025-02-07": "2025-02-07", "2025-03-07": "2025-03-07",
    "2025-04-04": "2025-04-04", "2025-05-02": "2025-05-02", "2025-08-01": "2025-08-01",
    "2025-09-05": "2025-09-05", "2025-11-07": "2025-11-20",
    "2026-01-02": "2026-01-09", "2026-02-06": "2026-02-11", "2026-03-06": "2026-03-06",
    "2026-04-03": "2026-04-03",
}


def first_friday(y: int, m: int) -> str:
    d = dt.date(y, m, 1)
    while d.weekday() != 4:
        d += dt.timedelta(days=1)
    return d.isoformat()


def main() -> int:
    try:
        import pandas as pd
    except Exception as e:
        print("pandas missing:", e)
        return 1

    df = pd.read_parquet(NIFTY, columns=["date", "close"]).dropna().sort_values("date")
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    r = df.set_index("date")["close"].astype(float).pct_change() * 100

    dates = []
    for y in range(FROM_YEAR, TO_YEAR + 1):
        for m in range(1, 13):
            d = first_friday(y, m)
            dates.append(CORRECTIONS.get(d, d))
    dates = sorted(set(dates))

    rows, skipped = [], []
    for d in dates:
        if d not in r.index:
            skipped.append(d)          # the Nifty did not trade that Friday
            continue
        i = r.index.get_loc(d)
        nxt = r.iloc[i + 1] if i + 1 < len(r) else None
        rows.append({"date": d, "same_pct": round(float(r.iloc[i]), 2),
                     "next_date": r.index[i + 1] if nxt is not None else None,
                     "next_pct": round(float(nxt), 2) if nxt is not None else None})

    if not rows:
        print("no NFP date matched a session")
        return 1

    same = [x["same_pct"] for x in rows]
    nxt = [x["next_pct"] for x in rows if x["next_pct"] is not None]
    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n": len(rows), "skipped": len(skipped),
        "base": {"median_abs_pct": round(float(r.abs().median()), 2),
                 "up_pct": round(100.0 * float((r > 0).mean()), 1),
                 "ge_1_pct": round(100.0 * float((r.abs() >= 1).mean()), 1)},
        "same_day": {"median_abs_pct": round(statistics.median([abs(v) for v in same]), 2),
                     "mean_pct": round(statistics.mean(same), 2),
                     "up_pct": round(100.0 * sum(1 for v in same if v > 0) / len(same), 1)},
        "next_day": {"median_abs_pct": round(statistics.median([abs(v) for v in nxt]), 2),
                     "mean_pct": round(statistics.mean(nxt), 2),
                     "up_pct": round(100.0 * sum(1 for v in nxt if v > 0) / len(nxt), 1),
                     "ge_1_pct": round(100.0 * sum(1 for v in nxt if abs(v) >= 1) / len(nxt), 1)},
        "rows": rows,
        "note": ("US Employment Situation (non-farm payrolls) days, 2017-2026: the first Friday "
                 "of each month, corrected where the BLS schedule moved it. The release is at "
                 "8:30 am ET = 7:00 pm IST, after the Indian close, so the reacting session is "
                 "the one after the date."),
        "cautions": [
            "The first Friday is the rule, not a guarantee - a few months move and those are "
            "corrected from the BLS schedule for 2025 and 2026 only.",
            "A month the Nifty did not trade on that Friday is skipped (%d here)." % len(skipped),
            "The biggest days are the COVID shock and the April 2025 tariff sell-off.",
            "Nothing here is a forecast or a trading rule.",
        ],
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"nfp_study.json: {out['n']} NFP days | next session median {out['next_day']['median_abs_pct']}% "
          f"(base {out['base']['median_abs_pct']}%) | up {out['next_day']['up_pct']}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
