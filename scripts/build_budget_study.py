#!/usr/bin/env python3
"""
build_budget_study.py - the budget day, episode by episode, charted like the Fed study.

WHY. docs/budget_behaviour.json already carries the ten budgets (2017-2026) with the day's
move, the ten sessions before and the days after - but it is published as one summary line.
The Fed card shows each decision as a bar, which is what makes a distribution readable; this
does the same for the budgets.

NOT A FORECAST. Ten budgets is ten observations. One of them (1 Feb 2021, +4.74%) is larger
than the rest together.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/budget_study.json"
BEH = "docs/budget_behaviour.json"
NIFTY = "data/macro/nifty_index.parquet"


def main() -> int:
    try:
        import pandas as pd
    except Exception as e:
        print("pandas missing:", e)
        return 1

    beh = json.loads(Path(BEH).read_text(encoding="utf-8"))
    eps = beh.get("episodes") or []
    if not eps:
        print("no episodes in budget_behaviour.json")
        return 1

    rows = [{"date": e.get("date"), "year": e.get("year"),
             "day_pct": e.get("budget_day_pct"),
             "pre_10_pct": e.get("pre_10_session_pct"),
             "after_1d_pct": e.get("after_1d_pct"),
             "after_3d_pct": e.get("after_3d_pct")} for e in eps]

    day = [x["day_pct"] for x in rows if x["day_pct"] is not None]
    after = [x["after_1d_pct"] for x in rows if x["after_1d_pct"] is not None]
    pre = [x["pre_10_pct"] for x in rows if x["pre_10_pct"] is not None]

    base = None
    try:
        df = pd.read_parquet(NIFTY, columns=["date", "close"]).dropna().sort_values("date")
        r = df["close"].astype(float).pct_change() * 100
        base = {"median_abs_pct": round(float(r.abs().median()), 2),
                "up_pct": round(100.0 * float((r > 0).mean()), 1)}
    except Exception as e:  # noqa: BLE001
        print("base rate skipped:", type(e).__name__)

    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n": len(rows),
        "base": base,
        "day": {"median_abs_pct": round(statistics.median([abs(v) for v in day]), 2),
                "mean_pct": round(statistics.mean(day), 2),
                "median_pct": round(statistics.median(day), 2),
                "up_pct": round(100.0 * sum(1 for v in day if v > 0) / len(day), 1)},
        "after_1d": {"median_abs_pct": round(statistics.median([abs(v) for v in after]), 2),
                     "mean_pct": round(statistics.mean(after), 2),
                     "up_pct": round(100.0 * sum(1 for v in after if v > 0) / len(after), 1)},
        "pre_10": {"median_pct": round(statistics.median(pre), 2),
                   "up_pct": round(100.0 * sum(1 for v in pre if v > 0) / len(pre), 1)},
        "rows": rows,
        "note": ("Budget sessions from docs/budget_behaviour.json (the Union Budget day, or the "
                 "next session when the budget fell on a holiday). One bar per budget, the day "
                 "itself."),
        "cautions": [
            "Ten budgets is ten observations.",
            "One day (1 February 2021, +4.74%) is larger than the rest together.",
            "Not a forecast and not a trading rule.",
        ],
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"budget_study.json: {out['n']} budgets | day median |move| {out['day']['median_abs_pct']}% "
          f"(base {(base or {}).get('median_abs_pct')}%) | up {out['day']['up_pct']}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
