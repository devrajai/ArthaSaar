#!/usr/bin/env python3
"""
rule_920_daily.py - the "9.20" strategy, recorded every session.

THE RULE
Gap down at the open. After 09:20, take the first five-minute candle that is green with a body of
at least 60% of its range. Enter at the next candle's open. Target 100 points, exit by 15:15 if
neither target nor stop is hit. One trade per day at most.

WHY A DAILY RECORD RATHER THAN ONE BACKTEST
A backtest over 60 sessions is an anecdote. A record that grows one session at a time is evidence,
and it is the only honest way to test an intraday rule when free data only reaches back 60 days.
Each day is scored once, written down, and never rewritten.

THE TRADE IS RECORDED, NOT SUGGESTED
This file notes what the rule would have done. It does not say to take it, and there is no "today's
signal" anywhere - a rule whose latest entry is open is a sign of nothing.

Usage
-----
  python scripts/rule_920_daily.py            # record today, score anything now complete
  python scripts/rule_920_daily.py --backfill # rebuild from the 60 days Yahoo holds
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, time, timezone
from pathlib import Path

OUT = "docs/rule_920.json"
TARGET = 100
BODY_MIN = 0.60
GAP_MIN = 0
COST_BPS = 5
SYMBOLS = (("^NSEI", "NIFTY"), ("^NSEBANK", "BANKNIFTY"))


def fetch(sym: str):
    try:
        import yfinance as yf
    except ImportError:
        return None
    try:
        df = yf.Ticker(sym).history(period="60d", interval="5m", auto_adjust=False)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    df = df.reset_index()
    tcol = "Datetime" if "Datetime" in df.columns else "Date"
    df["dt"] = __import__("pandas").to_datetime(df[tcol])
    df["d"] = df["dt"].dt.date.astype(str)
    df["t"] = df["dt"].dt.time
    return df


def run_day(prev_close, g):
    """One session. Returns a dict describing what the rule did, or why it did nothing."""
    g = g.sort_values("dt").reset_index(drop=True)
    day_open = float(g["Open"].iloc[0])
    gap = day_open - prev_close
    if gap >= 0:
        return {"fired": False, "why": "opened up, not a gap down", "gap": round(gap, 1)}
    if abs(gap) < GAP_MIN:
        return {"fired": False, "why": "gap too small", "gap": round(gap, 1)}

    cand = g[g["t"] >= time(9, 15)]
    if len(cand) < 3:
        return {"fired": False, "why": "too few candles", "gap": round(gap, 1)}

    entry_idx = None
    for i in range(1, len(cand)):
        r = cand.iloc[i]
        o, h, l, c = float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"])
        rng = h - l
        if rng <= 0:
            continue
        if c > o and (c - o) / rng >= BODY_MIN:
            if i + 1 < len(cand):
                entry_idx = i + 1
            break
    if entry_idx is None:
        return {"fired": False, "why": "no qualifying green candle", "gap": round(gap, 1)}

    e = float(cand.iloc[entry_idx]["Open"])
    exit_px, reason = None, "time exit"
    for j in range(entry_idx, len(cand)):
        r = cand.iloc[j]
        if float(r["High"]) >= e + TARGET:
            exit_px, reason = e + TARGET, "target"
            break
    if exit_px is None:
        upto = cand[cand["t"] <= time(15, 15)]
        last = upto.iloc[-1] if len(upto) else cand.iloc[-1]
        exit_px = float(last["Close"])
    cost = e * COST_BPS / 10000 * 2
    pnl = exit_px - e - cost
    return {"fired": True, "gap": round(gap, 1), "entry": round(e, 1),
            "exit": round(exit_px, 1), "reason": reason,
            "pnl": round(pnl, 1), "win": pnl > 0}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true")
    args = ap.parse_args()

    d = {}
    try:
        d = json.loads(Path(OUT).read_text())
    except Exception:
        d = {}
    days = {x["date"]: x for x in d.get("sessions") or []}

    for sym, label in SYMBOLS:
        df = fetch(sym)
        if df is None:
            print(f"  {label}: no 5-minute data")
            continue
        dates = sorted(df["d"].unique())
        prev_close = None
        added = 0
        for day in dates:
            g = df[df["d"] == day]
            if prev_close is not None:
                key = f"{label}|{day}"
                if key not in days:
                    res = run_day(prev_close, g)
                    res.update({"date": day, "symbol": label})
                    days[key] = res
                    added += 1
            prev_close = float(g.sort_values("dt")["Close"].iloc[-1])
        print(f"  {label}: {len(dates)} sessions, {added} new")

    sessions = sorted(days.values(), key=lambda x: (x["date"], x["symbol"]))
    tally = {}
    for label in ("NIFTY", "BANKNIFTY"):
        rows = [s for s in sessions if s["symbol"] == label and s.get("fired")]
        if not rows:
            tally[label] = {"trades": 0}
            continue
        wins = [r["pnl"] for r in rows if r["win"]]
        losses = [r["pnl"] for r in rows if not r["win"]]
        tally[label] = {
            "sessions_recorded": len([s for s in sessions if s["symbol"] == label]),
            "trades": len(rows),
            "wins": len(wins), "losses": len(losses),
            "win_rate": round(len(wins) / len(rows) * 100, 1),
            "total_pts": round(sum(r["pnl"] for r in rows), 1),
            "avg_win": round(sum(wins) / len(wins), 1) if wins else 0,
            "avg_loss": round(sum(losses) / len(losses), 1) if losses else 0,
        }

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "name": "9.20",
        "rule": ("Gap down at the open. After 09:20, the first five-minute candle that is green with a "
                 "body of at least 60% of its range; enter at the next candle's open. Target 100 "
                 "points, exit by 15:15 if not hit. One trade per day."),
        "cost_bps_per_side": COST_BPS,
        "note": ("A daily record of what the 9.20 rule would have done, scored once per session and "
                 "never rewritten. This is a record, not a signal: no current entry is shown and none "
                 "should be read from it."),
        "tally": tally,
        "sessions": sessions,
    }
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {OUT} | {len(sessions)} session records")
    for k, v in tally.items():
        if v.get("trades"):
            print(f"   {k:<10} {v['trades']} trades, win {v['win_rate']}%, total {v['total_pts']} pts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
