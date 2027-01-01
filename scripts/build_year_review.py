#!/usr/bin/env python3
"""
build_year_review.py - the year in one file: 2026 in review.

WHAT IT ANSWERS. "How did 2026 go?" - the indices, the sectors, the stocks, the other asset
classes and the valuation, all from the same files the rest of the site reads.

SOURCES
  docs/index_periods.json    daily closes for the broad and sector indices (Yahoo)
  docs/sector_years.json     the sector medians by calendar year, already built
  data/stock_history/*.parquet   per-stock daily closes (the archive the chart pages use)
  data/macro/*.parquet       gold, silver, crude, bitcoin, USD/INR
  data/macro/nifty_pe_history.csv   the Nifty PE history the valuation card uses

WHAT IT DOES NOT DO. No forecast, no list to act on. The best and worst stocks are named with
their returns and that is all: a stock that rose 300% is a fact about last year, not a reason.

A SPLIT IS NOT A CRASH. The stock archive is unadjusted, so a bonus or split shows up as a
one-day fall of 50% or more. Any name with a move that large in the year is dropped from the
best and worst lists rather than shown as a 90% loser.
"""
from __future__ import annotations

import bisect
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

YEAR = 2026
OUT = "docs/year_review.json"
INDEX_FILE = "docs/index_periods.json"
SECTOR_YEARS = "docs/sector_years.json"
HIST = "data/stock_history"
STOCKS = "docs/stocks.json"
MACRO = "data/macro"
PE_CSV = "data/macro/nifty_pe_history.csv"

ASSETS = [
    ("Gold (COMEX, $/oz)", "gold_futures.parquet", "close"),
    ("Silver (COMEX, $/oz)", "silver_futures.parquet", "close"),
    ("Crude WTI ($/bbl)", "crude_wti.parquet", "close"),
    ("Bitcoin ($)", "bitcoin.parquet", "close"),
    ("USD/INR", "usd_inr.parquet", "close"),
]


def value_at(dates, closes, iso):
    """Last close on or before the date."""
    i = bisect.bisect_right(dates, iso) - 1
    return (dates[i], closes[i]) if i >= 0 else (None, None)


def year_return(dates, closes, y):
    """Return for calendar year y: the last close of y against the last close of y-1."""
    d_end, c_end = value_at(dates, closes, f"{y}-12-31")
    d_prev, c_prev = value_at(dates, closes, f"{y - 1}-12-31")
    if c_end and c_prev and d_end and d_prev and d_end[:4] == str(y) and d_prev[:4] == str(y - 1):
        return round((float(c_end) / float(c_prev) - 1) * 100, 2)
    return None


def main() -> int:
    year = YEAR
    start_iso = f"{year - 1}-12-31"
    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "year": year, "from": start_iso, "indices": [], "yearly": [],
        "sectors": [], "stocks": {"best": [], "worst": [], "dropped_corporate_action": 0},
        "assets": [], "valuation": {}, "compare": {"indices": [], "sectors": [], "assets": []},
        "note": "",
    }

    # ---------------- indices ----------------
    # The 2025 return needs a 2024 close. index_periods.json keeps two years, so it starts in
    # January 2025; index_history.json carries the long daily series for Nifty, Bank Nifty and
    # Sensex (2017 on) and is used for those three.
    hist25 = {}
    try:
        ih = json.loads(Path("docs/index_history.json").read_text(encoding="utf-8"))
        for ix in ih.get("indices") or []:
            dd = [r[0] for r in (ix.get("daily") or [])]
            cc = [r[4] for r in (ix.get("daily") or [])]
            if dd:
                hist25[ix.get("symbol")] = year_return(dd, cc, year - 1)
    except Exception as e:
        print("index_history not read:", type(e).__name__)

    try:
        ip = json.loads(Path(INDEX_FILE).read_text(encoding="utf-8"))
        for sym, rec in (ip.get("indices") or {}).items():
            d, c = rec.get("d") or [], rec.get("c") or []
            if len(d) < 30:
                continue
            s_d, s_c = value_at(d, c, start_iso)
            if s_c is None or not s_c:
                continue
            # the year's own window
            in_year = [(dd, cc) for dd, cc in zip(d, c) if dd[:4] == str(year)]
            if not in_year:
                continue
            hi = max(in_year, key=lambda x: x[1])
            lo = min(in_year, key=lambda x: x[1])
            e_d, e_c = in_year[-1]
            y_prev = hist25.get(sym)
            if y_prev is None:
                y_prev = year_return(d, c, year - 1)
            out["indices"].append({
                "symbol": sym, "name": rec.get("name") or sym, "kind": rec.get("kind") or "",
                "start": round(float(s_c), 2), "end": round(float(e_c), 2), "as_of": e_d,
                "pct": round((float(e_c) / float(s_c) - 1) * 100, 2),
                "prev_pct": y_prev,
                "high": round(float(hi[1]), 2), "high_date": hi[0],
                "low": round(float(lo[1]), 2), "low_date": lo[0],
                "from_high_pct": round((float(e_c) / float(hi[1]) - 1) * 100, 2),
            })
        out["indices"].sort(key=lambda x: -x["pct"])
        out["compare"]["indices"] = [
            {"name": x["name"], "y2025": x.get("prev_pct"), "y2026": x["pct"],
             "diff": (round(x["pct"] - x["prev_pct"], 2) if x.get("prev_pct") is not None else None)}
            for x in out["indices"]]

        # ---------------- yearly closes ----------------
        by_year = {}
        for sym in ("^NSEI", "^BSESN"):
            rec = (ip.get("indices") or {}).get(sym) or {}
            d, c = rec.get("d") or [], rec.get("c") or []
            last = {}
            for dd, cc in zip(d, c):
                last[dd[:4]] = cc          # the file is chronological, so the last write wins
            by_year[sym] = last
        # THE NIFTY'S LONGER YEAR TABLE comes from sector_years.json (2018 onward) - the
        # index_periods file only starts at the end of 2024, so on its own it gives two years.
        # Sensex is added wherever index_periods has both ends of the year.
        try:
            ny = json.loads(Path(SECTOR_YEARS).read_text(encoding="utf-8")).get("nifty_by_year") or {}
        except Exception:
            ny = {}
        years = sorted(set(ny) | set(by_year.get("^NSEI", {})) | set(by_year.get("^BSESN", {})))
        for y in years:
            if y < str(year - 11) or int(y) > year:
                continue          # the review is for this year - a 1 January bar is next year
            prev = str(int(y) - 1)
            row = {"year": int(y)}
            row["nifty"] = round(float(ny[y]), 2) if y in ny else None
            cur, pr = by_year.get("^BSESN", {}).get(y), by_year.get("^BSESN", {}).get(prev)
            row["sensex"] = round((cur / pr - 1) * 100, 2) if (cur and pr) else None
            nc = by_year.get("^NSEI", {}).get(y)
            row["nifty_close"] = round(float(nc), 2) if nc else None
            if row["nifty"] is None and row["sensex"] is None:
                continue
            out["yearly"].append(row)
    except Exception as e:
        print("indices step failed:", type(e).__name__, e)

    # ---------------- sectors ----------------
    try:
        sy = json.loads(Path(SECTOR_YEARS).read_text(encoding="utf-8"))
        rows = [r for r in (sy.get("rows") or []) if r.get("year") == year]
        rows.sort(key=lambda r: -(r.get("median_pct") or 0))
        out["sectors"] = [{"sector": r["sector"], "median_pct": r.get("median_pct"),
                           "n": r.get("n"), "up_pct": r.get("up_pct")} for r in rows]
        prev_rows = {r["sector"]: r.get("median_pct") for r in (sy.get("rows") or [])
                     if r.get("year") == year - 1}
        out["compare"]["sectors"] = [
            {"sector": r["sector"], "y2025": prev_rows.get(r["sector"]),
             "y2026": r.get("median_pct"),
             "diff": (round((r.get("median_pct") or 0) - prev_rows[r["sector"]], 1)
                      if prev_rows.get(r["sector"]) is not None and r.get("median_pct") is not None else None)}
            for r in rows]
    except Exception as e:
        print("sector step failed:", type(e).__name__, e)

    # ---------------- stocks ----------------
    try:
        meta = json.loads(Path(STOCKS).read_text(encoding="utf-8"))
        universe = {s["symbol"].upper(): s for s in (meta.get("stocks") or {}).values() if s.get("symbol")}
        rows, dropped = [], 0
        for f in sorted(Path(HIST).glob("*.parquet")):
            sym = f.stem.replace("_NS", "").replace("_BO", "").upper()
            if sym not in universe:
                continue
            try:
                t = pd.read_parquet(f, columns=["date", "close"]).dropna()
            except Exception:
                continue
            if len(t) < 120:
                continue
            t = t.sort_values("date")
            dd = t["date"].astype(str).str[:10].tolist()
            cc = t["close"].astype(float).tolist()
            s_d, s_c = value_at(dd, cc, start_iso)
            y_idx = [i for i, x in enumerate(dd) if x[:4] == str(year)]
            if s_c is None or not s_c or len(y_idx) < 100:
                continue
            e_c = cc[y_idx[-1]]
            if e_c <= 0:
                continue
            # a one-day move of 50% or more is a split or bonus the archive never adjusted
            jump = False
            for i in range(1, len(cc)):
                if dd[i][:4] != str(year):
                    continue
                if cc[i - 1] > 0 and abs(cc[i] / cc[i - 1] - 1) >= 0.5:
                    jump = True
                    break
            if jump:
                dropped += 1
                continue
            if s_c < 20:                      # a sub-20 rupee base makes a % meaningless
                continue
            rows.append({"symbol": sym, "name": (universe[sym].get("name") or sym),
                         "pct": round((e_c / s_c - 1) * 100, 1)})
        rows.sort(key=lambda r: -r["pct"])
        out["stocks"]["best"] = rows[:10]
        out["stocks"]["worst"] = rows[-10:][::-1]
        out["stocks"]["counted"] = len(rows)
        out["stocks"]["dropped_corporate_action"] = dropped
        out["stocks"]["up_pct"] = round(100.0 * sum(1 for r in rows if r["pct"] > 0) / len(rows), 1) if rows else None
    except Exception as e:
        print("stock step failed:", type(e).__name__, e)

    # ---------------- other assets ----------------
    for label, fn, col in ASSETS:
        p = Path(MACRO) / fn
        if not p.exists():
            continue
        try:
            t = pd.read_parquet(p, columns=["date", col]).dropna().sort_values("date")
            dd = t["date"].astype(str).str[:10].tolist()
            cc = t[col].astype(float).tolist()
            s_d, s_c = value_at(dd, cc, start_iso)
            if s_c is None or not s_c:
                continue
            y25 = year_return(dd, cc, year - 1)
            out["assets"].append({"name": label, "start": round(float(s_c), 2),
                                  "end": round(float(cc[-1]), 2), "as_of": dd[-1],
                                  "pct": round((float(cc[-1]) / float(s_c) - 1) * 100, 1),
                                  "prev_pct": y25})
            out["compare"]["assets"].append({
                "name": label, "y2025": y25,
                "y2026": round((float(cc[-1]) / float(s_c) - 1) * 100, 1),
                "diff": (round((float(cc[-1]) / float(s_c) - 1) * 100 - y25, 1)
                         if y25 is not None else None)})
        except Exception:
            continue
    out["assets"].sort(key=lambda x: -x["pct"])

    # ---------------- valuation ----------------
    try:
        with open(PE_CSV, newline="", encoding="utf-8") as fh:
            pe_rows = [r for r in csv.DictReader(fh) if r.get("pe") not in (None, "", "None")]
        pe_rows.sort(key=lambda r: r["date"])
        start_pe = None
        for r in pe_rows:
            if r["date"] <= start_iso:
                start_pe = r
        in_year = [r for r in pe_rows if r["date"][:4] == str(year)]
        if in_year and start_pe:
            pes = [float(r["pe"]) for r in in_year]
            out["valuation"] = {
                "pe_start": float(start_pe["pe"]), "pe_start_date": start_pe["date"],
                "pe_end": float(in_year[-1]["pe"]), "pe_end_date": in_year[-1]["date"],
                "pe_high": max(pes), "pe_low": min(pes), "pe_median": round(float(np.median(pes)), 2),
            }
    except Exception as e:
        print("valuation step failed:", type(e).__name__, e)

    out["note"] = (
        "The year from the site's own files. Index closes are Yahoo's daily series; the stock "
        "list is the price return of the names the screener carries (no dividends), with any "
        "name that had a 50%+ one-day move dropped because the archive is not split-adjusted. "
        "Gold, silver, crude and bitcoin end on the last date their macro file holds."
    )
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"year_review.json: {len(out['indices'])} indices, {len(out['sectors'])} sectors, "
          f"{len(out['stocks']['best'])} best / {len(out['stocks']['worst'])} worst stocks, "
          f"{len(out['assets'])} assets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
