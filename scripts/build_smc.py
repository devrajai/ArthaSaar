#!/usr/bin/env python3
"""
build_smc.py - Smart Money Concepts, computed from the daily candles that are already on disk.

WHY THESE FOUR AND NOT THE REST.

SMC has a large vocabulary and most of it is a story told after the fact. These four are chosen because
each one has a definition that is fully determined by the candles and cannot be adjusted after seeing
the outcome:

  FAIR VALUE GAP   three consecutive candles where candle 1's high is below candle 3's low (a gap up),
                   or candle 1's low is above candle 3's high (a gap down). No judgement, just a
                   comparison of three numbers.

  ORDER BLOCK      the last candle against the move, immediately before an impulse that breaks a
                   structure. "Impulse" is defined here as a close beyond the highest high (or lowest
                   low) of the previous N candles, so it is a number, not a feeling.

  LIQUIDITY SWEEP  a candle whose high trades above a prior swing high but whose close finishes back
                   below it - or the mirror below. The wick went there, the close did not follow.

  BREAK OF STRUCTURE / CHANGE OF CHARACTER
                   close beyond the most recent confirmed swing. CHoCH is the same event against the
                   prevailing direction, which is the first sign the trend may be done.

WHAT THIS DOES NOT DO. It does not say buy or sell, and it does not score anything. A fair value gap is
a description of three candles. Whether price respects it is a separate question, and one that deserves
its own test rather than a claim.

Output is small on purpose: only the most recent events per symbol, because a page that lists every
gap since 2019 is a page nobody reads.

Usage
-----
  python build_smc.py
  python build_smc.py --top 400 --days 120
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ARCH = "data/candles/daily_adj.parquet"
OUT = "docs/smc.json"

# A swing is confirmed by this many candles on each side. Three is the smallest number that cannot be
# an artefact of a single wick.
SWING_K = 3
# An impulse must close beyond the highest high of this many prior candles.
IMPULSE_N = 10


def detect(sym: str, rows: list[dict]) -> list[dict]:
    """Return the events found in one symbol's candles, newest last."""
    n = len(rows)
    if n < 30:
        return []

    o = [r["open"] for r in rows]
    h = [r["high"] for r in rows]
    l = [r["low"] for r in rows]
    c = [r["close"] for r in rows]
    d = [str(r["date"])[:10] for r in rows]

    out = []

    # ---- fair value gaps ----
    for i in range(2, n):
        if l[i] > h[i - 2]:
            out.append({"kind": "fvg", "dir": "up", "date": d[i],
                        "lo": round(h[i - 2], 2), "hi": round(l[i], 2),
                        "note": "gap between candle %d high and candle %d low" % (i - 2, i)})
        elif h[i] < l[i - 2]:
            out.append({"kind": "fvg", "dir": "down", "date": d[i],
                        "lo": round(h[i], 2), "hi": round(l[i - 2], 2),
                        "note": "gap between candle %d low and candle %d high" % (i - 2, i)})

    # ---- confirmed swings ----
    swings_hi, swings_lo = [], []
    for i in range(SWING_K, n - SWING_K):
        if h[i] == max(h[i - SWING_K:i + SWING_K + 1]):
            swings_hi.append((i, h[i]))
        if l[i] == min(l[i - SWING_K:i + SWING_K + 1]):
            swings_lo.append((i, l[i]))

    # ---- liquidity sweeps ----
    for i in range(1, n):
        for j, level in swings_hi:
            if j < i - 1 and h[i] > level and c[i] < level:
                out.append({"kind": "sweep", "dir": "up", "date": d[i],
                            "level": round(level, 2),
                            "note": "high %s took %s and closed back under" % (round(h[i], 2), round(level, 2))})
                break
        for j, level in swings_lo:
            if j < i - 1 and l[i] < level and c[i] > level:
                out.append({"kind": "sweep", "dir": "down", "date": d[i],
                            "level": round(level, 2),
                            "note": "low %s took %s and closed back over" % (round(l[i], 2), round(level, 2))})
                break

    # ---- break of structure / change of character ----
    for i in range(IMPULSE_N, n):
        prior_hi = max(h[i - IMPULSE_N:i])
        prior_lo = min(l[i - IMPULSE_N:i])
        if c[i] > prior_hi:
            out.append({"kind": "bos", "dir": "up", "date": d[i],
                        "level": round(prior_hi, 2),
                        "note": "closed %s above the %d-candle high %s" % (round(c[i], 2), IMPULSE_N, round(prior_hi, 2))})
            # an order block is the last down candle before that impulse
            for k in range(i - 1, max(i - 6, -1), -1):
                if c[k] < o[k]:
                    out.append({"kind": "ob", "dir": "up", "date": d[k],
                                "lo": round(l[k], 2), "hi": round(h[k], 2),
                                "note": "last down candle before the break on %s" % d[i]})
                    break
        elif c[i] < prior_lo:
            out.append({"kind": "bos", "dir": "down", "date": d[i],
                        "level": round(prior_lo, 2),
                        "note": "closed %s below the %d-candle low %s" % (round(c[i], 2), IMPULSE_N, round(prior_lo, 2))})
            for k in range(i - 1, max(i - 6, -1), -1):
                if c[k] > o[k]:
                    out.append({"kind": "ob", "dir": "down", "date": d[k],
                                "lo": round(l[k], 2), "hi": round(h[k], 2),
                                "note": "last up candle before the break on %s" % d[i]})
                    break

    for e in out:
        e["symbol"] = sym
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Detect fair value gaps, order blocks, sweeps and breaks.")
    ap.add_argument("--arch", default=ARCH)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--top", type=int, default=500, help="most heavily traded symbols to scan")
    ap.add_argument("--days", type=int, default=120, help="calendar days of candles to load")
    ap.add_argument("--keep", type=int, default=4, help="events to keep per symbol")
    args = ap.parse_args()

    if not Path(args.arch).exists():
        print(f"{args.arch} not found - nothing to scan")
        return 0

    try:
        import duckdb
    except ImportError:
        print("duckdb not installed")
        return 1

    con = duckdb.connect()
    con.execute("SET threads=1")
    con.execute("SET memory_limit='1300MB'")
    con.execute("SET preserve_insertion_order=false")

    import datetime as dt
    last = con.execute("SELECT max(date) FROM read_parquet(?)", [args.arch]).fetchone()[0]
    if last is None:
        print("no candles")
        return 0
    last = dt.date.fromisoformat(str(last)[:10])
    cut = (last - dt.timedelta(days=args.days)).isoformat()

    top = con.execute("""
      SELECT symbol, sum(close * volume) AS tv
      FROM read_parquet(?) WHERE date >= ?
      GROUP BY 1 HAVING count(*) >= 40 ORDER BY tv DESC LIMIT ?
    """, [args.arch, cut, args.top]).fetchall()
    syms = [r[0] for r in top]
    print("  universe: %d symbols" % len(syms))
    if not syms:
        return 0

    ph = ",".join("?" * len(syms))
    df = con.execute("""
      SELECT symbol, date, open, high, low, close
      FROM read_parquet(?) WHERE symbol IN (%s) AND date >= ?
      ORDER BY symbol, date
    """ % ph, [args.arch] + syms + [cut]).fetchdf()
    con.close()
    print("  loaded %d rows" % len(df))

    per_symbol = {}
    counts = {"fvg": 0, "ob": 0, "sweep": 0, "bos": 0}

    for sym, g in df.groupby("symbol", sort=False):
        g = g.dropna(subset=["close", "high", "low", "open"])
        if len(g) < 30:
            continue
        rows = g[["date", "open", "high", "low", "close"]].to_dict("records")
        events = detect(sym, rows)
        if not events:
            continue
        for e in events:
            counts[e["kind"]] = counts.get(e["kind"], 0) + 1
        # newest first, a few per symbol
        events.sort(key=lambda x: x["date"], reverse=True)
        per_symbol[sym] = events[:args.keep]

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": str(last),
        "symbols_scanned": len(per_symbol),
        "counts": counts,
        "definitions": {
            "fvg": "three consecutive candles where the first and third do not overlap",
            "ob": "the last candle against the move, immediately before an impulse that breaks structure",
            "sweep": "a wick beyond a confirmed swing whose close returns inside",
            "bos": "a close beyond the %d-candle extreme" % IMPULSE_N,
        },
        "note": "These describe candles. They do not say buy or sell, and no entry or exit is implied.",
        "events": per_symbol,
    }

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    size = Path(args.out).stat().st_size / 1024
    print("  wrote %s  %.0f KB  %d symbols  fvg=%d ob=%d sweep=%d bos=%d"
          % (args.out, size, len(per_symbol), counts.get("fvg", 0), counts.get("ob", 0),
             counts.get("sweep", 0), counts.get("bos", 0)))
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
