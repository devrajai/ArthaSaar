#!/usr/bin/env python3
"""
build_month_events.py - one month on one page: what lands, when, and what is closed.

WHY. The Economy page had a "macro radar" (the next few hand-entered events) and the results
calendar sat on another page, expiries on a third, holidays only in a config file. A reader
asking "what is coming this month" had to check four places.

SOURCES (all already published by the pipeline)
  docs/macro.json          hand-entered macro dates, from config/macro_events.json
  docs/market_status.json  the NSE holiday list for the year
  docs/oi_by_expiry.json   the expiries the exchange has open right now
  docs/calendar.json       board meetings and results, per date

A DATE THAT IS NOT IN A SOURCE IS NOT INVENTED. The card says where each line comes from.
"""
from __future__ import annotations

import calendar
import json
from datetime import date, datetime, timezone
from pathlib import Path

OUT = "docs/month_events.json"
MACRO = "docs/macro.json"
STATUS = "docs/market_status.json"
EXPIRY = "docs/oi_by_expiry.json"
CAL = "docs/calendar.json"


def load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {}


def main() -> int:
    today = datetime.now(timezone.utc).date()
    ym = f"{today.year}-{today.month:02d}"
    label = f"{calendar.month_name[today.month]} {today.year}"
    days: dict[str, dict] = {}

    def add(d: str, kind: str, text: str, note: str = ""):
        if not d.startswith(ym):
            return
        rec = days.setdefault(d, {"date": d, "items": []})
        if any(i["kind"] == kind and i["text"] == text for i in rec["items"]):
            return
        rec["items"].append({"kind": kind, "text": text, "note": note})

    # macro releases and exchange events
    for e in (load(MACRO).get("events") or []):
        d = str(e.get("date") or "")[:10]
        add(d, e.get("kind") or "macro", e.get("label") or "",
            " ".join(x for x in [(e.get("region") or ""), (e.get("time") or ""), (e.get("note") or "")] if x))

    # holidays
    st = load(STATUS)
    for h in (st.get("holidays") or []):
        if isinstance(h, (list, tuple)) and len(h) >= 2:
            add(str(h[0]), "holiday", "Market closed - " + str(h[1]), "")

    # expiries, from the exchange's own open contracts
    ex = load(EXPIRY).get("indices") or {}
    for name, rec in ex.items():
        for e in (rec.get("expiries") or []):
            d = str(e.get("expiry") or "")[:10]
            if d.startswith(ym):
                add(d, "expiry", name + " expiry", str(e.get("label") or ""))

    # results, counted per day (a full list of 40 names on one date is not a calendar line)
    for day in (load(CAL).get("days") or []):
        d = str(day.get("date") or "")[:10]
        evs = day.get("events") or []
        res = [e for e in evs if e.get("type") == "results"]
        if res:
            names = ", ".join(e.get("symbol", "") for e in res[:4])
            more = "" if len(res) <= 4 else f" +{len(res) - 4} more"
            add(d, "results", f"{len(res)} results", names + more)

    rows = [{"date": d, "weekday": date.fromisoformat(d).strftime("%a"),
             "items": days[d]["items"]} for d in sorted(days)]
    counts: dict[str, int] = {}
    for r in rows:
        for i in r["items"]:
            counts[i["kind"]] = counts.get(i["kind"], 0) + 1

    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "month": ym, "label": label, "days": rows, "counts": counts,
        "today": today.isoformat(),
        "note": ("What the site already knows about this month: macro dates entered by hand from "
                 "the official calendars (Fed, BLS, MoSPI), the NSE holiday list, the expiries the "
                 "exchange has open, and the board meetings the results calendar carries. A date "
                 "that is not in one of those sources is not shown."),
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"month_events.json: {label} - {len(rows)} days, {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
