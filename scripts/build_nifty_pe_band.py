#!/usr/bin/env python3
"""build_nifty_pe_band.py - Historical NSE Index PE/PB/DivYield -> forward 3Y/5Y/10Y CAGR.

Reads data/macro/nifty_pe_history.csv (columns: date,close,pe,pb,div_yield) once
uploaded from NSE Indices archives / Colab backfill. If that file is absent, writes
an honest awaiting_archive JSON instead of fabricating valuation bands.
"""
from __future__ import annotations

import csv
import datetime
import json
import statistics
import sys
from pathlib import Path

BANDS = [("<18", 0.0, 18.0), ("18-22", 18.0, 22.0), ("22-26", 22.0, 26.0), (">26", 26.0, 999.0)]


def compute_bands(rows: list[dict]) -> dict:
    # rows sorted by date ascending: {date, close, pe, pb, div_yield}
    n = len(rows)
    out = {}
    for label, lo, hi in BANDS:
        entry = {"days": sum(1 for r in rows if lo <= r["pe"] < hi), "horizons": {}}
        for h_name, step, yrs in [("3y", 756, 3.0), ("5y", 1260, 5.0), ("10y", 2520, 10.0)]:
            cagrs = []
            for i in range(n - step):
                if lo <= rows[i]["pe"] < hi and rows[i]["close"] > 0:
                    cagr = ((rows[i + step]["close"] / rows[i]["close"]) ** (1.0 / yrs) - 1.0) * 100.0
                    cagrs.append(cagr)
            if cagrs:
                entry["horizons"][h_name] = {
                    "n": len(cagrs),
                    "median_cagr": round(statistics.median(cagrs), 2),
                    "mean_cagr": round(sum(cagrs) / len(cagrs), 2),
                    "min_cagr": round(min(cagrs), 2),
                    "max_cagr": round(max(cagrs), 2),
                    "positive_pct": round(100.0 * sum(1 for x in cagrs if x > 0) / len(cagrs), 1),
                }
        out[label] = entry
    return out


def build(src_csv: Path, out_path: Path) -> dict:
    if not src_csv.exists():
        payload = {
            "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "awaiting_archive",
            "expected_file": str(src_csv),
            "expected_columns": ["date", "close", "pe", "pb", "div_yield"],
            "note": (
                "Upload NSE historical Nifty 50 PE/PB/DivYield CSV (Colab backfill) to "
                "data/macro/nifty_pe_history.csv and this script populates real forward 3Y/5Y/10Y "
                "CAGR bands automatically. No numbers are fabricated while the archive is absent."
            ),
            "bands": {},
        }
        out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        return payload

    rows = []
    with src_csv.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append({
                    "date": (r["date"] or "").strip()[:10],
                    "close": float(r["close"]),
                    "pe": float(r["pe"]),
                    "pb": float(r["pb"]) if r.get("pb") else None,
                    "div_yield": float(r["div_yield"]) if r.get("div_yield") else None,
                })
            except (KeyError, ValueError, TypeError):
                continue
    rows.sort(key=lambda x: x["date"])
    latest = rows[-1] if rows else None
    split_date = "2021-03-31"
    pre_rows = [r for r in rows if r["date"] < split_date]
    post_rows = [r for r in rows if r["date"] >= split_date]
    monthly: dict[str, dict] = {}
    for r in rows:
        monthly[r["date"][:7]] = r
    series = [
        [
            ym,
            round(r["close"], 2),
            round(r["pe"], 2),
            round(r["pb"], 2) if r["pb"] is not None else None,
            round(r["div_yield"], 2) if r["div_yield"] is not None else None,
        ]
        for ym, r in sorted(monthly.items())
    ]
    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "ok" if rows else "empty",
        "rows": len(rows),
        "first": rows[0]["date"] if rows else None,
        "last": latest["date"] if latest else None,
        "latest": latest,
        "regime_split_date": split_date,
        "series": series,
        "bands": compute_bands(rows) if rows else {},
        "bands_standalone": compute_bands(pre_rows) if pre_rows else {},
        "bands_consolidated": compute_bands(post_rows) if post_rows else {},
        "caveat": (
            "Overlapping daily windows inflate apparent sample count; independent cycles are far fewer. "
            "NSE switched Nifty 50 P/E from standalone to consolidated earnings effective 31 Mar 2021 "
            "(P/E dropped from 40.43 to 33.20 overnight on a flat close), so pre- and post-April 2021 "
            "P/E levels are not strictly like-for-like. Valuation bands describe past ranges, not guaranteed future returns."
        ),
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    synth = [{"date": f"2010-{i}", "close": 100.0 * (1.10 ** (i / 252.0)), "pe": 16.0 if i < 100 else 28.0} for i in range(1000)]
    b = compute_bands(synth)
    assert b["<18"]["days"] == 100
    assert abs(b["<18"]["horizons"]["3y"]["median_cagr"] - 10.0) < 0.05
    print("build_nifty_pe_band self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    src = Path(args[args.index("--in") + 1]) if "--in" in args else Path("data/macro/nifty_pe_history.csv")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else Path("docs/nifty_pe_bands.json")
    p = build(src, out)
    print(f"nifty_pe_bands.json: status={p['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
