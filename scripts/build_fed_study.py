#!/usr/bin/env python3
"""
build_fed_study.py - what the Nifty does after an FOMC decision.

WHY. The Economy page carries the Fed dates, and docs/events.json already records the Nifty's
move on the day of each decision. But the statement lands at 2 pm ET, which is 00:30 IST the
next morning - after the Indian close - so the session that reacts is the NEXT one, and that
number was nowhere.

WHAT IT DOES. Takes the FOMC decision dates the site already holds (docs/events.json, entered
from the Federal Reserve's own calendar) and reads the Nifty's close from the daily history:
the move on the decision date and the move on the session after it, against the median move of
any session.

NOT A FORECAST, AND NOT A SIGNAL. Sixteen decisions is a small sample and one of them
(18 March 2026, -3.26%) is bigger than the rest put together.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/fed_study.json"
EVENTS = "docs/events.json"
NIFTY = "data/macro/nifty_index.parquet"


def main() -> int:
    try:
        import pandas as pd
    except Exception as e:
        print("pandas missing:", e)
        return 1

    ev = json.loads(Path(EVENTS).read_text(encoding="utf-8"))
    fed = [e for e in (ev.get("market_events") or []) if e.get("kind") == "fed"]
    if not fed:
        print("no fed rows in events.json")
        return 1

    df = pd.read_parquet(NIFTY, columns=["date", "close"]).dropna().sort_values("date")
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    s = df.set_index("date")["close"].astype(float)
    r = s.pct_change() * 100

    rows, missing = [], []
    for e in fed:
        d = str(e.get("date") or "")[:10]
        if d not in r.index:
            missing.append(d)
            continue
        i = r.index.get_loc(d)
        same = float(r.iloc[i])
        nxt = float(r.iloc[i + 1]) if i + 1 < len(r) else None
        rows.append({"date": d, "same_pct": round(same, 2),
                     "next_date": r.index[i + 1] if nxt is not None else None,
                     "next_pct": round(nxt, 2) if nxt is not None else None})

    if not rows:
        print("no fed date matched a session")
        return 1

    same = [x["same_pct"] for x in rows]
    nxt = [x["next_pct"] for x in rows if x["next_pct"] is not None]
    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n": len(rows),
        "base": {"median_abs_pct": round(float(r.abs().median()), 2),
                 "up_pct": round(100.0 * float((r > 0).mean()), 1)},
        "same_day": {"median_abs_pct": round(statistics.median([abs(v) for v in same]), 2),
                     "mean_pct": round(statistics.mean(same), 2),
                     "up_pct": round(100.0 * sum(1 for v in same if v > 0) / len(same), 1)},
        "next_day": {"median_abs_pct": round(statistics.median([abs(v) for v in nxt]), 2),
                     "mean_pct": round(statistics.mean(nxt), 2),
                     "up_pct": round(100.0 * sum(1 for v in nxt if v > 0) / len(nxt), 1)},
        "rows": rows,
        "missing": missing,
        "note": ("FOMC decision dates from the Federal Reserve calendar (docs/events.json); "
                 "Nifty close from the site's daily history. The statement is at 2 pm ET = "
                 "00:30 IST next morning, so the session that reacts is the one AFTER the date."),
        "cautions": [
            "Sixteen decisions is a small sample.",
            "One day (18 March 2026) is larger than the rest combined.",
            "A day after a Fed meeting is not a trading rule and nothing here is a forecast.",
        ],
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"fed_study.json: {out['n']} decisions | next-day median {out['next_day']['median_abs_pct']}% "
          f"(base {out['base']['median_abs_pct']}%) | up {out['next_day']['up_pct']}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
