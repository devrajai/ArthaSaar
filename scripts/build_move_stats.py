#!/usr/bin/env python3
"""
build_move_stats.py - how often does the Nifty move 5% in two weeks, and which months did.

WHY. A "5% move in two weeks is coming" call is made often. The question that decides whether
it means anything is the base rate: how often does a ten-session window actually move 5%? And
which months carried the biggest ones?

WHAT IT COMPUTES. The Nifty's close ten sessions earlier against today's close - a two-week
window that ends on that day - over the daily history the site holds (2017 on). Then:
  * the share of windows at or above 3%, 5% and 7%, up and down
  * the same by calendar year
  * the biggest window in each month, ranked, so "which months" has an answer
  * what the VIX implies for the same window, at the latest VIX the site holds

NOT A FORECAST. Ten sessions is ten sessions; nothing here says anything about the next ten.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/nifty_moves.json"
NIFTY = "data/macro/nifty_index.parquet"
VIX = "docs/vix.json"
WINDOW = 10          # sessions in two weeks of trading


def main() -> int:
    try:
        import pandas as pd
    except Exception as e:
        print("pandas missing:", e)
        return 1

    df = pd.read_parquet(NIFTY, columns=["date", "close"]).dropna().sort_values("date")
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    d = df["date"].tolist()
    c = df["close"].astype(float).tolist()
    if len(c) < WINDOW + 30:
        print("not enough history")
        return 1

    rows = []
    for i in range(WINDOW, len(c)):
        if not c[i - WINDOW]:
            continue
        rows.append({"date": d[i], "pct": round((c[i] / c[i - WINDOW] - 1) * 100, 2)})

    n = len(rows)
    absv = [abs(r["pct"]) for r in rows]

    def share(x):
        return round(100.0 * sum(1 for v in absv if v >= x) / n, 1)

    base = {
        "n": n, "from": d[0], "to": d[-1], "window_sessions": WINDOW,
        "ge_3": share(3), "ge_5": share(5), "ge_7": share(7),
        "up_5": round(100.0 * sum(1 for r in rows if r["pct"] >= 5) / n, 1),
        "down_5": round(100.0 * sum(1 for r in rows if r["pct"] <= -5) / n, 1),
        "median_abs": round(sorted(absv)[n // 2], 2),
        "p90_abs": round(sorted(absv)[int(n * 0.9)], 2),
    }

    # by calendar year
    by_year = {}
    for r in rows:
        y = r["date"][:4]
        b = by_year.setdefault(y, {"year": int(y), "n": 0, "ge_5": 0})
        b["n"] += 1
        if abs(r["pct"]) >= 5:
            b["ge_5"] += 1
    years = []
    for y in sorted(by_year):
        b = by_year[y]
        if b["n"] < 100:      # a part-year (the first few sessions of January) is not a year
            continue
        years.append({"year": b["year"], "n": b["n"], "ge_5": b["ge_5"],
                      "share": round(100.0 * b["ge_5"] / b["n"], 1)})

    # the biggest window of each month
    months = {}
    for r in rows:
        m = r["date"][:7]
        cur = months.get(m)
        if cur is None or abs(r["pct"]) > abs(cur["pct"]):
            months[m] = r
    month_rows = []
    for m in sorted(months):
        r = months[m]
        cnt = sum(1 for x in rows if x["date"][:7] == m)
        hits = sum(1 for x in rows if x["date"][:7] == m and abs(x["pct"]) >= 5)
        month_rows.append({"month": m, "pct": r["pct"], "date": r["date"],
                           "n": cnt, "ge_5": hits})
    month_rows.sort(key=lambda x: -abs(x["pct"]))
    top_months = month_rows[:15]

    # what the VIX implies for the same ten sessions
    vix = None
    try:
        v = json.loads(Path(VIX).read_text(encoding="utf-8"))
        s = v.get("series") or []
        if s:
            vix = {"date": s[-1][0], "value": float(s[-1][1])}
            vix["sigma_pct"] = round(vix["value"] * math.sqrt(WINDOW / 252), 2)
            vix["five_pct_in_sigma"] = round(5 / vix["sigma_pct"], 2) if vix["sigma_pct"] else None
    except Exception:
        vix = None

    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbol": "^NSEI", "base": base, "years": years,
        "top_months": top_months, "months_measured": len(month_rows),
        "vix": vix,
        "note": ("Every ten-session window in the Nifty's daily history, taken by the date it "
                 "ended. A window that overlaps another is not a separate test - the windows "
                 "share days."),
        "cautions": [
            "Overlapping windows: a 5% move counts in ten consecutive windows, so the share is "
            "a description of the series, not ten independent trials.",
            "Price only, no dividends, no costs.",
            "Nothing here says anything about the next ten sessions.",
        ],
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"nifty_moves.json: {n} windows, >=5% {base['ge_5']}% (up {base['up_5']} / down {base['down_5']})")
    print("  top months:", ", ".join(f"{m['month']} {m['pct']:+.1f}%" for m in top_months[:5]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
