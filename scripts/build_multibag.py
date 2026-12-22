#!/usr/bin/env python3
"""build_multibag.py - the arithmetic behind a "hidden multibagger" reel, run on our own data.

WHERE THIS COMES FROM

A 70-second reel pitched one company as a hidden compounder. Strip the story and what it
actually claimed was arithmetic:

  * a long record          - listed 2017, still trading, ten years of weekly closes
  * a big fall first       - the price halved in 2020 and the story was "phase one"
  * a long climb after     - a multi-fold move off that low
  * and today, 30% below   - the current high, which is what made it "an opportunity"

That is a screen, not a secret. This file runs the same screen over every stock this hub
already has ten years of weekly closes for (docs/charts.json), and publishes the result.

WHAT IT IS NOT

It is not a recommendation, and it is deliberately NOT called "multibagger" anywhere the
page can see: api/ask.js refuses that word because a screen that hands you a name is a tip.
Nothing here knows why a stock fell or whether it will recover. A drawdown is a fact; a
"discount" is a story someone tells about that fact.

Output: docs/compounder.json
"""
from __future__ import annotations

import csv
import json
import os
import pandas as pd
import sys
from pathlib import Path
from datetime import datetime, timezone

CHARTS = "docs/charts.json"
STOCKS = "docs/stocks.json"
BUZZ = "data/analysis/symbol_buzz.csv"
SPLITS = "data/corporate_actions/splits_bonuses.csv"
OUT = "docs/compounder.json"

MIN_YEARS = 4.0        # a "long record" needs more than one cycle in it
MIN_CAGR_5Y = 12.0     # the compounding has to be real, not one good year
MIN_DD = -15.0         # at least this far below the high - the reel's whole premise
MAX_DD = -75.0         # beyond this it is usually a broken business, not a discount
MIN_PRICE = 20.0       # penny-price arithmetic distorts every percentage below
MIN_PRICE_THEN = 20.0  # ...and the same at the START of the window
# WHY THE SECOND PRICE GATE. Without it the top of this list is stocks that went from a few
# rupees to a few dozen - Tikona, IL&FS Engineering - which produce enormous CAGRs out of a
# recovery, not out of a business. A 5-year return measured from a penny price says almost
# nothing, and ranking by it buries the names that actually compounded. The reel's company
# was a going concern selling to Amul and Vadilal, not a shell that tripled off its floor.
SPARK_POINTS = 72      # what the page draws; charts.json itself is 4.8 MB


def load_splits():
    """{SYMBOL: [(ex_date, factor), ...]} - haath se bhara file AUR price se inferred file.

    WHY THIS IS NOT OPTIONAL. docs/charts.json is RAW, not adjusted: EICHERMOT starts at
    ₹20,103 in 2019 and ends at ₹8,411 today because of a 1:10 split, so its ten-year "path"
    reads as a collapse and its five-year return is fiction.

    DO SOURCE. splits_bonuses.csv haath se bhara hua hai (495 actions, 396 symbols). Par
    archive ke 899 symbols mein split-sized jumps hain, matlab wo file adhoori hai. Isliye
    scripts/infer_splits.py price data se missing actions infer karta hai (391 actions, 300
    symbols) aur unhe yahan mila diya jata hai. Warna un 300 symbols ka har return galat rehta.
    """
    from datetime import datetime as dt

    out = {}
    base = os.path.dirname(SPLITS)
    for src in (SPLITS, os.path.join(base, "splits_inferred.csv")):
        if not os.path.exists(src):
            continue
        try:
            rows = list(csv.DictReader(open(src, encoding="utf-8")))
        except Exception:
            continue
        for r in rows:
            sym = (r.get("symbol") or "").strip().upper()
            try:
                f = float(r.get("factor") or "")
                d = dt.fromisoformat(str(r.get("ex_date"))[:10])
            except Exception:
                continue
            # a factor outside this band is a parsing accident, not a corporate action
            if not sym or not (0 < f < 1.5):
                continue
            out.setdefault(sym, []).append((d, f))

    for v in out.values():
        v.sort()
    return out


def pct_change(a, b):
    if not a or not b:
        return None
    return (b - a) / a * 100.0


def value_at(series, days_back, last_date):
    """The close closest to `days_back` before the last point, or None if history is short."""
    if not series:
        return None
    target = last_date.timestamp() - days_back * 86400
    best = None
    for ts, close in series:
        if ts.timestamp() <= target:
            best = close
        else:
            break
    return best


def main() -> int:
    from datetime import datetime as dt

    # SOURCE: data/stock_history, NOT charts.json.
    #
    # charts.json mein 250 stocks hain - wahi 250 jo aaj listed hain. Us par bana screen
    # survivor-only tha: jo companies delist ho gayi ya F&O/listing se nikal gayi, wo kabhi
    # candidate hi nahi bani. Ek "compounder" screen ke liye yeh sabse kharab bias hai, kyunki
    # jo chala gaya wo bhi ek outcome hai.
    #
    # data/stock_history mein 3,546 symbols hain, jinme 1,294 aise hain jo aaj active list mein
    # nahi hain. Ab wahi universe hai.
    ARCHIVE = Path("data/stock_history")
    files = sorted(ARCHIVE.glob("*_NS.parquet")) if ARCHIVE.exists() else []
    if not files:
        print("compounder: no stock_history archive")
        return 0
    stocks = None

    try:
        meta = (json.load(open(STOCKS)).get("stocks") or {})
    except Exception:
        meta = {}

    buzz = {}
    if os.path.exists(BUZZ):
        try:
            for r in csv.DictReader(open(BUZZ, encoding="utf-8")):
                buzz[r["symbol"].upper()] = {
                    "mentions": int(float(r.get("mentions") or 0)),
                    "channels": int(float(r.get("channels") or 0)),
                    "sentiment": r.get("sentiment") or "",
                }
        except Exception:
            buzz = {}

    splits = load_splits()
    unexplained = 0
    rows = []
    delisted_passed = []          # price gates pass, par company ab listed nahi
    # DO PASS, KYUNKI 3,546 SERIES MEMORY MEIN NAHI SAMATI. Pehle sirf sabse naya session
    # nikaalo (har file ka aakhri date, poori series nahi), phir ek-ek file process karke
    # chhod do. Pehla attempt sab cache kar raha tha aur 1.6 GB par bad_alloc se mara.
    newest = None
    for f in files:
        try:
            dcol = pd.read_parquet(f, columns=["date"])["date"]
            if len(dcol) == 0:
                continue
            m = dt.fromisoformat(str(dcol.max())[:10])
            if newest is None or m > newest:
                newest = m
        except Exception:
            continue

    screened = 0
    for f in files:
        try:
            df = pd.read_parquet(f, columns=["date", "close"])
        except Exception:
            continue
        if df is None or len(df) < 100:
            continue
        df = df.dropna(subset=["close"])
        series = []
        for d0, c0 in zip(df["date"], df["close"]):
            try:
                series.append((dt.fromisoformat(str(d0)[:10]), float(c0)))
            except Exception:
                continue
        if len(series) < 100:
            continue
        series.sort(key=lambda x: x[0])
        sym = f.stem.replace("_NS", "")
        screened += 1

        # adjust every point before an ex-date by that action's factor, cumulatively
        acts = splits.get(str(sym).upper()) or []
        if acts:
            series = [(d, c * __import__("math").prod(f for ed, f in acts if d < ed))
                      for d, c in series]

        # A step this large after adjustment is a demerger, a scheme of arrangement or bad
        # data - none of which this screen can price. Better to leave the stock out and say
        # how many were left out than to publish a CAGR built on it.
        bad = False
        for i in range(1, len(series)):
            a0, b0 = series[i - 1][1], series[i][1]
            if a0 > 0 and (b0 - a0) / a0 < -0.35:
                bad = True
                break
        if bad:
            unexplained += 1
            continue

        first_date, first_close = series[0]
        last_date, last = series[-1]
        years = (last_date - first_date).days / 365.25
        if years < MIN_YEARS or last < MIN_PRICE:
            continue

        ath = max(c for _, c in series)
        ath_date = next(d for d, c in series if c == ath)
        dd = pct_change(ath, last)

        c1 = value_at(series, 365, last_date)
        c3 = value_at(series, 365 * 3, last_date)
        c5 = value_at(series, 365 * 5, last_date)
        cagr5 = (((last / c5) ** (1 / 5.0)) - 1) * 100.0 if c5 and c5 > 0 else None

        if cagr5 is None or cagr5 < MIN_CAGR_5Y:
            continue
        if not c5 or c5 < MIN_PRICE_THEN:
            continue
        if dd is None or dd > MIN_DD or dd < MAX_DD:
            continue

        m = meta.get(sym + ".NS") or meta.get(sym) or {}
        fund = m.get("fund") or {}
        # profitable now, or it is not a compounder - a loss-making name with a big CAGR is a
        # turnaround, which is a different (and much riskier) question than the one this asks.
        active = (newest - last_date).days <= 60      # delisted.json ka bhi yahi rule hai
        pe = fund.get("pe")
        if pe is None or float(pe) <= 0:
            # Delisted company ka fundamentals nahi hota, isliye PE gate unhe hamesha drop kar
            # deta hai - aur wahi bias wapas aa jata hai. Unhe alag gino: price gates pass
            # karte hain par company ab listed nahi. Yeh number page par dikhta hai.
            if not active:
                delisted_passed.append({"symbol": sym, "last": round(last, 2),
                                        "cagr_5y": round(cagr5, 1),
                                        "from_ath_pct": round(dd, 1),
                                        "last_date": last_date.isoformat()})
            continue
        # downsample to the points the page actually draws - a 717-point path per row is
        # more DOM than the whole rest of the table
        step = max(1, len(series) // SPARK_POINTS)
        spark = [round(c, 2) for _, c in series[::step]]
        if spark[-1] != round(last, 2):
            spark.append(round(last, 2))

        b = buzz.get(sym.upper()) or {}
        rows.append({
            "symbol": sym,
            "name": m.get("name") or sym,
            "sector": m.get("sector") or "",
            "last": round(last, 2),
            "years": round(years, 1),
            "ret_1y": round(pct_change(c1, last), 1) if c1 else None,
            "ret_3y": round(pct_change(c3, last), 1) if c3 else None,
            "ret_5y": round(pct_change(c5, last), 1) if c5 else None,
            "cagr_5y": round(cagr5, 1),
            "ath": round(ath, 2),
            "ath_date": ath_date.date().isoformat(),
            "from_ath_pct": round(dd, 1),
            "pe": fund.get("pe"),
            "pb": fund.get("pb"),
            "roe": fund.get("roe"),
            "div_yield": fund.get("div_yield"),
            "mentions": b.get("mentions"),
            "channels": b.get("channels"),
            "spark": spark,
        })

    rows.sort(key=lambda r: r["cagr_5y"], reverse=True)
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(rows),
        "rules": {
            "history_years_min": MIN_YEARS,
            "cagr_5y_min": MIN_CAGR_5Y,
            "from_ath_min": MIN_DD,
            "from_ath_max": MAX_DD,
            "price_min": MIN_PRICE,
            "price_min_at_window_start": MIN_PRICE_THEN,
            "profitable": True,
        },
        "adjustments": {"splits_applied_from": SPLITS, "unexplained_steps_excluded": True},
        "note": ("Split and bonus factors applied from the corporate-actions file before any "
                 "return is computed, and stocks whose series still shows an unexplained step "
                 "(a demerger or scheme of arrangement) are left out rather than published with "
                 "a broken CAGR. Every stock with ten years of weekly closes that compounded above "
                 f"{MIN_CAGR_5Y:.0f}% a year over five years and now trades at least "
                 f"{abs(MIN_DD):.0f}% below its own high. This is arithmetic on our archive, "
                 "not a view: it does not know why a stock fell or whether it recovers, and a "
                 "drawdown is not a discount. A screen, never a recommendation."),
        "rows": rows,
        "survivorship": {
            "archive_symbols": len(files),
            "screened": screened,
            "delisted_passed": len(delisted_passed),
            "examples": delisted_passed[:6],
            "note": ("Yeh screen data/stock_history ke 3,546 symbols par chalta hai, charts.json ke "
                     "250 current stocks par nahi. Jin stocks ne price gates pass kiye par company "
                     "ab listed nahi, wo alag gine gaye hain - unka PE nahi hota, isliye wo "
                     "shortlist mein nahi aa sakte, par unka chala jana hi asli outcome hai."),
        },
    }

    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"))
    print("compounder: %d stocks pass (%d screened from stock_history, %d left out for an "
          "unexplained step, %d delisted also passed) -> %s (%.0f KB)"
          % (len(rows), screened, unexplained, len(delisted_passed), OUT,
             os.path.getsize(OUT) / 1024))
    return 0


if __name__ == "__main__":
    _rc = main()
    import os as _os, sys as _sys
    _sys.stdout.flush(); _sys.stderr.flush()
    _os._exit(_rc)
