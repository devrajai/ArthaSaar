#!/usr/bin/env python3
"""
sip_engine.py - what a SIP into ONE chosen instrument would be worth today.

THE TRICK THAT MAKES THIS FEASIBLE
A SIP is linear in the amount: investing twice as much returns twice as much. So the engine does
not need to store an answer per amount. It stores, for each instrument and frequency, the value that
a 1-rupee SIP would have grown to - and the browser multiplies by whatever the reader enters, from
ten rupees to any figure.

WHAT IT MEASURES
For each instrument: a SIP started ten years ago and run to today, at daily, weekly, monthly and
yearly frequency, using the actual price series. It reports the multiplier, the amount invested, and
the worst the SIP ever sat below its own invested total - which is the number a real person feels.

WHAT IT DOES NOT DO
No suggestion to buy. This is what one instrument did, so the reader can compare it with another.

Usage
-----
  python scripts/sip_engine.py
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

LONG = "docs/long_history.json"
ASSETS = "docs/assets_local.json"
OUT = "docs/sip_engine.json"
FREQS = {"daily": 1, "weekly": 7, "monthly": 30, "yearly": 365}


def multipliers(dates, closes):
    """Value of a 1-rupee-per-period SIP, per frequency, plus the worst gap below invested."""
    out = {}
    n = len(closes)
    if n < 24:
        return out
    span_days = 3650  # ten years
    for name, step in FREQS.items():
        # how many contributions in ten years, and the price on each contribution date
        count = int(span_days / step)
        if count < 2:
            continue
        idx = [int(i * (n - 1) / count) for i in range(count)]
        invested = 0.0
        units = 0.0
        worst = 0.0
        for i in idx:
            p = closes[i]
            if not p:
                continue
            units += 1.0 / p
            invested += 1.0
            value = units * closes[i]
            gap = (value - invested) / invested if invested else 0
            worst = min(worst, gap)
        if not invested:
            continue
        final = units * closes[-1]
        out[name] = {
            "mult": round(final / invested, 4),
            "periods": len(idx),
            "worst_vs_invested": round(worst * 100, 1),
        }
    return out


def main() -> int:
    try:
        long = json.loads(Path(LONG).read_text())
    except Exception:
        print(f"{LONG} not present")
        return 0
    series = long.get("series") or {}

    rows = []
    for sym, v in series.items():
        d = v.get("d") or []
        c = v.get("c") or []
        if len(d) < 60 or len(c) < 60:
            continue
        m = multipliers(d, c)
        if not m:
            continue
        rows.append({
            "symbol": sym.replace(".NS", ""),
            "from": d[0], "to": d[-1], "points": len(d),
            "mult": m,
            "total_return": round((c[-1] / c[0] - 1) * 100, 1) if c[0] else None,
        })

    # commodity and index series from the planner file, as extra instruments
    try:
        A = json.loads(Path("docs/assets_local.json").read_text())
        for name, s in A.items():
            ks = sorted(s)
            d = ks
            c = [s[k] for k in ks]
            m = multipliers(d, c)
            if m:
                rows.append({"symbol": name, "from": d[0], "to": d[-1], "points": len(d),
                             "mult": m,
                             "total_return": round((c[-1] / c[0] - 1) * 100, 1) if c[0] else None})
    except Exception:
        pass

    rows.sort(key=lambda r: r["symbol"])
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(rows),
        "freqs": list(FREQS),
        "note": ("What a 1-rupee-per-period SIP would have grown to, for each instrument, from the "
                 "start of its history to today. The browser multiplies by the amount you enter, "
                 "because a SIP is linear in the amount. Past performance is not a forecast."),
        "caveat": ("Monthly history is used where that is all the site holds, so a daily or weekly "
                   "figure is an approximation of the contribution dates rather than the exact "
                   "session prices. Stocks with full daily history are exact."),
        "rows": rows,
    }
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {OUT} | {len(rows)} instruments")
    for r in rows[:5]:
        mm = r["mult"].get("monthly") or {}
        print(f"   {r['symbol']:<14} monthly x{mm.get('mult')} worst {mm.get('worst_vs_invested')}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
