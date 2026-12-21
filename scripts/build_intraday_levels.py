#!/usr/bin/env python3
"""build_intraday_levels.py - the levels that only exist inside a session.

WHY THIS EXISTS

The Levels tab publishes pivots and Camarilla levels computed from the previous session's
range. Those are arithmetic and they are fine - but they say nothing about where today's
price sits BETWEEN them, and the question a reader actually asks during a session is
"is this near support, or has it already broken it".

This file answers that from the 1-minute archive in data/intraday/<year>/<yyyymmdd>.parquet,
which is real OHLCV, not closes pretending to be bars:

  prev_high / prev_low   the previous session's actual high and low
  prev_close             its last traded price
  orb15_high / orb15_low the first fifteen minutes - the opening range traders watch
  vwap                   sum(typical price x volume) / sum(volume), so a heavy minute
                         counts more than a quiet one
  day_high / day_low     the range so far this session
  pos_in_prev_range      where the last price sits between prev_low and prev_high, as a
                         percentage. 0 is at the low, 100 at the high, and outside that
                         band it says so rather than clamping to 0 or 100.

WHAT IT DOES NOT DO. It does not predict, and it does not call a level "support" - a level
is a price other people are watching, nothing more. It also never invents a bar: a symbol
with fewer than a handful of minutes is left out rather than published with zeros.

Usage:
  python scripts/build_intraday_levels.py                 # latest session in the archive
  python scripts/build_intraday_levels.py --day 2026-12-18
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timezone

ARCH = "data/intraday"
DAILY = "data/stock_history"
OUT = "docs/intraday_levels.json"
ORB_MINUTES = 15


def sessions():
    """Every archived session, oldest first, as (date string, path)."""
    out = []
    for p in glob.glob(os.path.join(ARCH, "*", "*.parquet")):
        stem = os.path.basename(p).split(".")[0]
        if len(stem) == 8 and stem.isdigit():
            out.append(("%s-%s-%s" % (stem[:4], stem[4:6], stem[6:]), p))
    return sorted(out)


def prev_from_daily(sym, session):
    """Previous session's high, low and close from the daily archive.

    WHY NOT THE INTRADAY ARCHIVE. The collector rotates its symbol list, so the previous
    session's file covers a partly different set of names - 39 of 102 on the day this was
    written. Requiring the same symbol yesterday silently dropped those rows. The daily
    archive has every symbol, and two schemas are in circulation in it (date as a timestamp,
    and date as a string with no ts column), so the columns are chosen defensively.
    """
    path = os.path.join(DAILY, sym + "_NS.parquet")
    if not os.path.exists(path):
        return None
    try:
        import pandas as pd

        df = pd.read_parquet(path)
        if "close" not in df.columns or "date" not in df.columns or len(df) < 2:
            return None
        # The last row of the daily archive IS the session we are measuring - the pipeline
        # writes the bhavcopy before this runs - so the row we want is the last one strictly
        # before it. Comparing on the date column handles both schemas in the folder: a
        # timestamp and a "YYYY-MM-DD" string both sort and slice the same way once cast.
        d = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        prior = df[d < session]
        if prior.empty:
            return None
        row = prior.iloc[-1]
        return {
            "prev_high": float(row["high"]),
            "prev_low": float(row["low"]),
            "prev_close": float(row["close"]),
        }
    except Exception:
        return None


def read_day(path):
    import pandas as pd

    df = pd.read_parquet(path)
    need = {"symbol", "datetime", "high", "low", "close", "volume"}
    if not need.issubset(df.columns):
        return None
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
    df = df.dropna(subset=["datetime", "close"])
    if df.empty:
        return None
    return df.sort_values(["symbol", "datetime"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="", help="YYYY-MM-DD; default is the newest session")
    ap.add_argument("--min-bars", type=int, default=30,
                    help="skip a symbol with fewer 1-minute bars than this")
    args = ap.parse_args()

    sess = sessions()
    if len(sess) < 2:
        print("intraday levels: need at least two archived sessions, found %d" % len(sess))
        return 0

    if args.day:
        idx = next((i for i, (d, _) in enumerate(sess) if d == args.day), None)
        if idx is None:
            print("intraday levels: %s is not in the archive" % args.day)
            return 0
    else:
        idx = len(sess) - 1

    day, path = sess[idx]
    prev_day, prev_path = sess[idx - 1]

    today = read_day(path)
    prev = read_day(prev_path)
    if today is None or prev is None:
        print("intraday levels: could not read the session pair")
        return 0

    # ---- previous session, per symbol
    pg = prev.groupby("symbol")
    prev_stats = {
        sym: {
            "prev_high": float(g["high"].max()),
            "prev_low": float(g["low"].min()),
            "prev_close": float(g["close"].iloc[-1]),
            "prev_bars": int(len(g)),
        }
        for sym, g in pg
    }

    rows = []
    used_daily = 0
    for sym, g in today.groupby("symbol"):
        if len(g) < args.min_bars:
            continue
        pv = prev_from_daily(sym, day) or prev_stats.get(sym)
        if not pv:
            continue
        if pv is not prev_stats.get(sym):
            used_daily += 1
        g = g.sort_values("datetime")
        first_ts = g["datetime"].iloc[0]
        orb = g[g["datetime"] < first_ts + __import__("pandas").Timedelta(minutes=ORB_MINUTES)]

        # typical price per bar, weighted by that bar's volume - the usual VWAP definition
        tp = (g["high"] + g["low"] + g["close"]) / 3.0
        vol = g["volume"].fillna(0).astype(float)
        vsum = float(vol.sum())
        vwap = float((tp * vol).sum() / vsum) if vsum > 0 else None

        last = float(g["close"].iloc[-1])
        ph, pl = pv["prev_high"], pv["prev_low"]
        width = (ph - pl) or 0.0
        pos = ((last - pl) / width * 100.0) if width > 0 else None

        rows.append({
            "symbol": sym,
            "last": round(last, 2),
            "prev_high": round(ph, 2),
            "prev_low": round(pl, 2),
            "prev_close": round(pv["prev_close"], 2),
            "gap_pct": round((float(g["open"].iloc[0]) - pv["prev_close"])
                             / pv["prev_close"] * 100.0, 2) if pv["prev_close"] else None,
            "orb15_high": round(float(orb["high"].max()), 2) if len(orb) else None,
            "orb15_low": round(float(orb["low"].min()), 2) if len(orb) else None,
            "vwap": round(vwap, 2) if vwap is not None else None,
            "day_high": round(float(g["high"].max()), 2),
            "day_low": round(float(g["low"].min()), 2),
            "pos_in_prev_range": round(pos, 1) if pos is not None else None,
            "bars": int(len(g)),
        })

    rows.sort(key=lambda r: r["symbol"])
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": day,
        "previous_session": prev_day,
        "interval": "1m",
        "count": len(rows),
        "orb_minutes": ORB_MINUTES,
        "note": ("Levels measured inside the session from the 1-minute archive: the previous "
                 "session's high and low, the first fifteen minutes, and volume-weighted average "
                 "price. pos_in_prev_range is where the last price sits between yesterday's low "
                 "(0) and high (100) - below 0 or above 100 means it has left that range. A level "
                 "is a price other people watch, not a prediction."),
        "rows": rows,
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"))
    print("intraday levels: %d symbols for %s (%d previous-session ranges from the daily "
          "archive) -> %s (%.0f KB)"
          % (len(rows), day, used_daily, OUT, os.path.getsize(OUT) / 1024))
    return 0


if __name__ == "__main__":
    _rc = main()
    import os as _os, sys as _sys
    _sys.stdout.flush(); _sys.stderr.flush()
    _os._exit(_rc)
