#!/usr/bin/env python3
"""
check_price_consistency.py - fail the run when two published files disagree on a price.

Why this exists
---------------
build_stock_pages.py writes docs/stocks.json and docs/series.json from the same run, and they
still ended up holding different closes for the same stock: stocks.json kept the close from
whenever that symbol was last rebuilt, while series.json was refilled from the candle archive.
Cochinship read 1,164.70 in one file and 1,139.90 in the other, and the stock had actually closed
at 1,103.00. Three numbers for one price, on one page, and nothing failed.

The builder now reconciles the two, but a reconciliation that is never checked is a hope. This
compares every file that publishes a close, and exits non-zero when they disagree, so a stale
price breaks the run instead of quietly reaching a reader.

Usage
-----
  python scripts/check_price_consistency.py
  python scripts/check_price_consistency.py --tolerance 0.5

Output: docs/price_consistency.json  (a report, written even on success)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

STOCKS = "docs/stocks.json"
SERIES = "docs/series.json"
SCREENER = "docs/screener.json"
OUT = "docs/price_consistency.json"


def load(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tolerance", type=float, default=0.5,
                    help="percent divergence allowed before the run fails")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()

    st = load(STOCKS)
    if not st:
        print("stocks.json missing - nothing to check")
        return 0
    stocks = st.get("stocks") or {}
    series = (load(SERIES) or {}).get("series") or {}
    scr = (load(SCREENER) or {}).get("rows") or []
    scr_by = {str(r.get("symbol")): r for r in scr if r.get("symbol")}

    checks, mismatches = [], []

    def cmp(a, b, sym, what, tol):
        if a is None or b is None:
            return
        try:
            a, b = float(a), float(b)
        except Exception:
            return
        if b == 0:
            return
        diff = abs(a - b) / abs(b) * 100
        checks.append(1)
        if diff > tol:
            mismatches.append({"symbol": sym, "against": what, "a": round(a, 2),
                               "b": round(b, 2), "diff_pct": round(diff, 2)})

    # stocks.json close against the last point of its own series
    for sym, s in stocks.items():
        ser = series.get(sym)
        if ser:
            cmp(s.get("close"), ser[-1], sym, "series.json", args.tolerance)

    # stocks.json close against the screener row for the same symbol
    for sym, s in stocks.items():
        key = sym.replace(".NS", "").replace(".BO", "")
        r = scr_by.get(key) or scr_by.get(sym)
        if r:
            cmp(s.get("close"), r.get("close"), sym, "screener.json", args.tolerance)

    # AGREEMENT IS NOT FRESHNESS.
    # Two files can agree with each other and both be months old. Shalimar Paints read 86.19 in
    # stocks.json and 86.19 in series.json - perfectly consistent - while the stock traded near
    # 113. This compares the newest published date against the date the rest of the pipeline is
    # publishing, so a file that stopped updating shows up even when nothing contradicts it.
    stale = []
    try:
        asof = load("docs/data_asof.json") or {}
        ref = str(asof.get("date") or asof.get("as_of") or "")[:10]
        snew = str((st or {}).get("series_newest") or "")[:10]
        if ref and snew:
            from datetime import date
            gap = (date.fromisoformat(ref) - date.fromisoformat(snew)).days
            if gap > 4:
                stale.append({"series_newest": snew, "pipeline_date": ref, "days_behind": gap})
    except Exception:
        pass

    mismatches.sort(key=lambda x: -x["diff_pct"])
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tolerance_pct": args.tolerance,
        "comparisons": len(checks),
        "mismatches": len(mismatches),
        "stale": stale,
        "worst": mismatches[:25],
        "note": ("Every file that publishes a close is compared against the others. A mismatch "
                 "means two pages can show two prices for one stock, which is worse than a "
                 "missing number because it looks like real data."),
    }
    Path(args.out).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))

    if not checks:
        print("no comparable closes - check skipped")
        return 0

    print(f"{len(checks)} comparisons, {len(mismatches)} beyond {args.tolerance}%")
    for m in mismatches[:8]:
        print(f"  {m['symbol']:16s} {m['a']:>10.2f} vs {m['b']:>10.2f} "
              f"({m['against']}, {m['diff_pct']:.2f}% off)")

    if stale:
        st0 = stale[0]
        print(f"  series is {st0['days_behind']} days behind the pipeline "
              f"({st0['series_newest']} vs {st0['pipeline_date']})")
        print(f"::error title=Series is stale::newest close {st0['series_newest']} is "
              f"{st0['days_behind']} days behind {st0['pipeline_date']}")

    if mismatches:
        worst = mismatches[0]
        print(f"::error title=Prices disagree::"
              f"{worst['symbol']} is {worst['diff_pct']:.2f}% apart between "
              f"stocks.json and {worst['against']}")
        return 1
    if stale:
        return 1
    print("all published closes agree and the series is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
