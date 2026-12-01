#!/usr/bin/env python3
"""
build_mf_nav.py - publish a compact NAV summary for the site from the parquet archive.

The parquet is the full record and stays out of the site: hundreds of thousands of rows is not
something to ship to a phone. This writes one small file with, per scheme, the last 250 NAV points
and the numbers a fund page actually needs - return over 1, 3 and 5 years, the worst fall, and the
annualised volatility.

Usage
-----
  python scripts/build_mf_nav.py
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

SRC = "data/mf/nav_history.parquet"
OUT = "docs/mf_nav.json"
POINTS = 250


def main() -> int:
    try:
        import pandas as pd
    except ImportError:
        print("pandas not available")
        return 0
    p = Path(SRC)
    if not p.exists():
        print(f"{SRC} not present - nothing to publish yet")
        return 0
    try:
        df = pd.read_parquet(p)
    except Exception as e:
        print(f"could not read the archive: {type(e).__name__}: {e}")
        return 0
    if df.empty:
        print("archive is empty")
        return 0

    need = {"scheme_code", "date", "nav"}
    if not need.issubset(df.columns):
        print(f"unexpected columns: {list(df.columns)[:8]}")
        return 0

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "nav"]).sort_values("date")
    out = {}
    for code, g in df.groupby("scheme_code"):
        g = g.drop_duplicates("date").sort_values("date")
        if len(g) < 30:
            continue
        nav = g["nav"].astype(float).tolist()
        dates = g["date"].dt.strftime("%Y-%m-%d").tolist()

        def ret(days):
            target = g["date"].iloc[-1] - pd.Timedelta(days=days)
            past = g[g["date"] <= target]
            if past.empty or not past["nav"].iloc[-1]:
                return None
            return round((nav[-1] / float(past["nav"].iloc[-1]) - 1) * 100, 2)

        rets = [(nav[i] / nav[i - 1] - 1) for i in range(1, len(nav)) if nav[i - 1]]
        mu = sum(rets) / len(rets) if rets else 0
        sd = math.sqrt(sum((x - mu) ** 2 for x in rets) / len(rets)) if rets else 0
        peak = 0.0; mdd = 0.0
        for x in nav:
            peak = max(peak, x)
            if peak: mdd = max(mdd, (peak - x) / peak)

        name = ""
        if "scheme_name" in g.columns:
            try:
                name = str(g["scheme_name"].iloc[-1])[:90]
            except Exception:
                name = ""

        out[str(code)] = {
            "name": name,
            "from": dates[0], "to": dates[-1], "n": len(nav),
            "nav": nav[-1],
            "r1y": ret(365), "r3y": ret(365 * 3), "r5y": ret(365 * 5),
            "vol": round(sd * math.sqrt(252) * 100, 2) if sd else None,
            "maxdd": round(mdd * 100, 2),
            "series": [round(x, 4) for x in nav[-POINTS:]],
            "series_dates": dates[-POINTS:],
        }

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(out),
        "points": POINTS,
        "note": ("NAV history from AMFI, summarised for the site. Returns are price-only NAV and "
                 "assume no entry or exit load, no expense drag beyond what the NAV already carries, "
                 "and no tax. The series is the last 250 observations, not the whole record."),
        "funds": out,
    }
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {OUT} | {len(out)} schemes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
