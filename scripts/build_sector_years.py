#!/usr/bin/env python3
"""
build_sector_years.py - which sector led each year, from the repo's own daily archive.

WHY. The site has a one-day sector snapshot and 1m/3m/6m relative strength, but no year-by-year
sector record - so "which sector led in 2021" could not be answered from this repo at all.

WHAT IT DOES. For every symbol in data/stock_history it takes the last close of each calendar
year, computes the year's return, groups by the sector in docs/stocks.json and writes the median
return of the sector for that year, the number of stocks behind it and the share that rose.
It also writes the Nifty's own year, and one measured question: did last year's winning sector
repeat the next year, against the all-sector median.

A stock needs a close in both years to count, so a 2017 listing has no 2016 return. Median, not
mean: one 20x stock does not move the number.

Usage
-----
  python scripts/build_sector_years.py --docs docs --history data/stock_history
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import pandas as pd

YEARS = list(range(2016, 2027))


def symbol_of(path: Path) -> str:
    s = path.stem  # e.g. RELIANCE_NS
    if s.endswith("_NS"):
        s = s[:-3]
    return s.upper()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--history", default="data/stock_history")
    ap.add_argument("--out", default="docs/sector_years.json")
    args = ap.parse_args()

    docs = Path(args.docs)
    stocks = json.loads((docs / "stocks.json").read_text(encoding="utf-8")).get("stocks", {})
    sector_of = {}
    for k, v in stocks.items():
        sym = str(v.get("symbol") or k.split(".")[0]).upper()
        sec = v.get("sector")
        if sec:
            sector_of[sym] = sec

    hist = Path(args.history)
    files = sorted(hist.glob("*.parquet"))
    if not files:
        print("no parquet files in", hist)
        return 1

    # year -> sector -> list of returns
    bucket: dict[int, dict[str, list[float]]] = {y: {} for y in YEARS}
    used = 0
    for f in files:
        sym = symbol_of(f)
        sec = sector_of.get(sym)
        if not sec:
            continue
        try:
            df = pd.read_parquet(f, columns=["date", "close"])
        except Exception:
            continue
        if df.empty:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date", "close"])
        df["year"] = df["date"].dt.year
        year_end = df.groupby("year")["close"].last()
        used += 1
        for y in YEARS:
            if y in year_end.index and (y - 1) in year_end.index:
                a = float(year_end[y - 1]); b = float(year_end[y])
                if a > 0 and b > 0:
                    bucket[y].setdefault(sec, []).append((b / a - 1.0) * 100.0)

    rows = []
    for y in YEARS:
        for sec, vals in bucket[y].items():
            if len(vals) < 5:          # a median of three stocks is not a sector
                continue
            vals_sorted = sorted(vals)
            rows.append({
                "year": y, "sector": sec,
                "median_pct": round(statistics.median(vals_sorted), 1),
                "n": len(vals),
                "up_pct": round(100.0 * sum(1 for v in vals_sorted if v > 0) / len(vals_sorted), 1),
            })

    # the Nifty's own year, for the same comparison
    nifty = {}
    nf = docs / ".." / "data" / "macro" / "nifty_index.parquet"
    if nf.exists():
        nd = pd.read_parquet(nf)
        nd["date"] = pd.to_datetime(nd["date"], errors="coerce")
        nd = nd.dropna(subset=["date", "close"])
        nd["year"] = nd["date"].dt.year
        ye = nd.groupby("year")["close"].last()
        for y in YEARS:
            if y in ye.index and (y - 1) in ye.index and ye[y - 1] > 0:
                nifty[str(y)] = round((float(ye[y]) / float(ye[y - 1]) - 1.0) * 100.0, 1)

    # did last year's winning sector repeat?
    by_year = {}
    for r in rows:
        by_year.setdefault(r["year"], []).append(r)
    repeat = []
    for y in YEARS[:-1]:
        cur = sorted(by_year.get(y, []), key=lambda r: -r["median_pct"])
        nxt = by_year.get(y + 1, [])
        if not cur or not nxt:
            continue
        top = cur[0]
        nxt_map = {r["sector"]: r["median_pct"] for r in nxt}
        if top["sector"] not in nxt_map:
            continue
        next_all = statistics.median([r["median_pct"] for r in nxt])
        repeat.append({
            "year": y, "sector": top["sector"], "this_year_pct": top["median_pct"],
            "next_year_pct": nxt_map[top["sector"]], "next_year_all_median_pct": round(next_all, 1),
            "beat": nxt_map[top["sector"]] > next_all,
        })

    out = {
        "updated": pd.Timestamp.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols_used": used,
        "years": sorted({r["year"] for r in rows}),
        "nifty_by_year": nifty,
        "rows": rows,
        "winner_repeat": repeat,
        "note": (
            "Median return of the sector's stocks for the calendar year, from the repo's own daily "
            "archive (last close of the year against the last close of the year before). The daily "
            "archive starts in 2019, so the first full year is 2020. A stock needs a close in both "
            "years to count, so a new listing has no return for its first year, and a sector needs "
            "at least five stocks. Median, not mean: one 20x stock does not move the number. "
            "Sectors are the stocks.json classification, a convenience label and not the exchange's "
            "own index - there is no NSE sector index history in this repo. Past years describe what "
            "happened; they are not a rotation to follow."
        ),
    }
    outp = Path(args.out)
    outp.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"sector_years: {len(rows)} rows, {len(set(r['sector'] for r in rows))} sectors, "
          f"{used} symbols used, {outp.stat().st_size:,} bytes")
    if repeat:
        beat = sum(1 for r in repeat if r["beat"])
        print(f"winner repeated and beat the median in {beat} of {len(repeat)} years")
    return 0


if __name__ == "__main__":
    sys.exit(main())
