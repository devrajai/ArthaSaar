#!/usr/bin/env python3
"""build_mcx_spot.py - publish recent MCX spot snapshot from data/mcx/spot_recent.csv.

Pure stdlib. Reconciles the existing CSV (which refreshes when accessible) with data/mcx/_status.json
so the UI can display real spot prices alongside an honest timestamp and reachability note.
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SRC = Path("data/mcx/spot_recent.csv")
STATUS = Path("data/mcx/_status.json")
OUT = Path("docs/mcx_spot.json")


def _f(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def main() -> int:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status_note = ""
    probe_reachable = None
    if STATUS.exists():
        try:
            st = json.loads(STATUS.read_text(encoding="utf-8"))
            probe_reachable = st.get("reachable")
            if probe_reachable is False:
                status_note = (
                    "Note: periodic runner probe (mcx-probe.yml) reported HTTP 403, so this table "
                    "shows the latest snapshot saved when MCX spot was reachable."
                )
        except Exception:
            pass

    rows = []
    latest_date = ""
    if SRC.exists():
        with SRC.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh)
            for r in reader:
                comm = (r.get("Commodity") or "").strip()
                price = _f(r.get("Spot Price (Rs.)"))
                if not comm or price is None:
                    continue
                dt_s = (r.get("Date") or "").strip()
                if dt_s > latest_date:
                    latest_date = dt_s
                rows.append({
                    "commodity": comm,
                    "unit": (r.get("Unit") or "").strip(),
                    "location": (r.get("Location") or "").strip(),
                    "price_inr": round(price, 2),
                    "chg_pct": _f(r.get("Up/Down")),
                    "date": dt_s,
                })

    rows.sort(key=lambda x: x["commodity"])
    payload = {
        "updated": now,
        "as_of": latest_date,
        "source": "MCX spot archive (data/mcx/spot_recent.csv)",
        "probe_reachable": probe_reachable,
        "count": len(rows),
        "rows": rows,
        "note": status_note or "Spot prices in INR for the stated unit and delivery location.",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"mcx_spot: {len(rows)} commodities (as_of={latest_date}) -> {OUT} ({OUT.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
