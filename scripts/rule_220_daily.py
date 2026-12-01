#!/usr/bin/env python3
"""
rule_220_daily.py - the "2.20" strategy, recorded every session.

THE RULE (14:20 window only)
Sideways morning: the 10:00-10:30 range is narrower than half the 14-day ATR, or no trade that day.
Range high and range low come from that window. At 14:20 place a breakout trigger at each edge; the
first side to trigger is the trade and the other is cancelled. Stop at the opposite edge of the
range. Targets tested at 70, 100 and 150 points. Optional fake-out filter: a breakout only counts if
price does not close back inside the range within two candles.

WHAT THIS DOES NOT TEST
The 9:20 window, because the notes give a time but no entry. The options version, because the repo
has no per-strike intraday premiums - a 100-point move in the index does not translate to a fixed
gain on an at-the-money option, since premium moves with decay, implied volatility and strike.

THE TRADE IS RECORDED, NOT SUGGESTED
No current entry, no "today's signal". A rule whose latest entry is open is a sign of nothing.

Usage
-----
  python scripts/rule_220_daily.py
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, time, timezone
from pathlib import Path

OUT = "docs/rule_220.json"
TARGETS = (70, 100, 150)
SIDEWAYS = 0.5
COST_BPS = 5
SYMBOLS = (("^NSEI", "NIFTY"), ("^NSEBANK", "BANKNIFTY"))


def load(sym):
    try:
        import pandas as pd
        import yfinance as yf
    except ImportError:
        return None, None
    try:
        df = yf.Ticker(sym).history(period="60d", interval="5m", auto_adjust=False)
        day = yf.Ticker(sym).history(period="3mo", interval="1d", auto_adjust=False).reset_index()
    except Exception:
        return None, None
    if df is None or df.empty or day is None or day.empty:
        return None, None
    df = df.reset_index()
    tc = "Datetime" if "Datetime" in df.columns else "Date"
    df["dt"] = pd.to_datetime(df[tc])
    df["d"] = df["dt"].dt.date.astype(str)
    df["t"] = df["dt"].dt.time
    day["d"] = pd.to_datetime(day["Date"]).dt.date.astype(str)
    tr = []
    for i in range(1, len(day)):
        h, l, pc = day["High"].iloc[i], day["Low"].iloc[i], day["Close"].iloc[i - 1]
        tr.append(max(h - l, abs(h - pc), abs(l - pc)))
    day = day.iloc[1:].copy()
    day["tr"] = tr
    day["atr14"] = day["tr"].rolling(14).mean()
    return df, dict(zip(day["d"], day["atr14"]))


def run_day(g, atr, target, fakeout):
    import pandas as pd
    if atr is None or pd.isna(atr):
        return {"fired": False, "why": "no ATR for this session"}
    rng = g[(g["t"] >= time(10, 0)) & (g["t"] <= time(10, 30))]
    if len(rng) < 5:
        return {"fired": False, "why": "too few candles in the 10:00-10:30 window"}
    rh, rl = float(rng["High"].max()), float(rng["Low"].min())
    if (rh - rl) > SIDEWAYS * atr:
        return {"fired": False, "why": "morning was not sideways",
                "range": round(rh - rl, 1), "atr": round(float(atr), 1)}

    after = g[g["t"] >= time(14, 20)].reset_index(drop=True)
    if len(after) < 2:
        return {"fired": False, "why": "no candles after 14:20"}

    idx, side = None, None
    for i in range(len(after)):
        if float(after.iloc[i]["High"]) >= rh:
            idx, side = i, "call"
            break
        if float(after.iloc[i]["Low"]) <= rl:
            idx, side = i, "put"
            break
    if idx is None:
        return {"fired": False, "why": "neither edge broke", "range_high": rh, "range_low": rl}

    if fakeout:
        for j in range(idx, min(idx + 3, len(after))):
            c = float(after.iloc[j]["Close"])
            if rl < c < rh:
                return {"fired": False, "why": "fake-out: closed back inside the range"}

    entry = rh if side == "call" else rl
    stop = rl if side == "call" else rh
    exit_px, why = None, "time"
    for j in range(idx, len(after)):
        h, l = float(after.iloc[j]["High"]), float(after.iloc[j]["Low"])
        if side == "call":
            if h >= entry + target:
                exit_px, why = entry + target, "target"
                break
            if l <= stop:
                exit_px, why = stop, "stop"
                break
        else:
            if l <= entry - target:
                exit_px, why = entry - target, "target"
                break
            if h >= stop:
                exit_px, why = stop, "stop"
                break
    if exit_px is None:
        exit_px = float(after.iloc[-1]["Close"])
    pnl = (exit_px - entry) if side == "call" else (entry - exit_px)
    pnl -= entry * COST_BPS / 10000 * 2
    return {"fired": True, "side": side, "range_high": round(rh, 1), "range_low": round(rl, 1),
            "entry": round(entry, 1), "exit": round(exit_px, 1), "reason": why,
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
    store = {x["key"]: x for x in d.get("sessions") or []}

    for sym, label in SYMBOLS:
        df, amap = load(sym)
        if df is None:
            print(f"  {label}: no 5-minute data")
            continue
        added = 0
        for day in sorted(df["d"].unique()):
            g = df[df["d"] == day].sort_values("dt").reset_index(drop=True)
            for tgt in TARGETS:
                for fo in (False, True):
                    key = f"{label}|{day}|{tgt}|{int(fo)}"
                    if key in store:
                        continue
                    res = run_day(g, amap.get(day), tgt, fo)
                    res.update({"key": key, "date": day, "symbol": label,
                                "target": tgt, "fakeout": fo})
                    store[key] = res
                    added += 1
        print(f"  {label}: {added} new session records")

    sessions = sorted(store.values(), key=lambda x: (x["date"], x["symbol"], x["target"]))
    tally = {}
    for label in ("NIFTY", "BANKNIFTY"):
        for tgt in TARGETS:
            for fo in (False, True):
                rows = [s for s in sessions
                        if s["symbol"] == label and s["target"] == tgt and s["fakeout"] == fo
                        and s.get("fired")]
                if not rows:
                    continue
                w = [r["pnl"] for r in rows if r["win"]]
                ls = [r["pnl"] for r in rows if not r["win"]]
                cum = 0; peak = 0; mdd = 0
                for r in rows:
                    cum += r["pnl"]; peak = max(peak, cum); mdd = max(mdd, peak - cum)
                tally[f"{label}|{tgt}|{int(fo)}"] = {
                    "symbol": label, "target": tgt, "fakeout": fo,
                    "trades": len(rows), "wins": len(w), "losses": len(ls),
                    "win_rate": round(len(w) / len(rows) * 100, 1),
                    "total_pts": round(cum, 1), "max_dd": round(mdd, 1),
                    "avg_win": round(sum(w) / len(w), 1) if w else 0,
                    "avg_loss": round(sum(ls) / len(ls), 1) if ls else 0,
                }

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "name": "2.20",
        "rule": ("Sideways morning: the 10:00-10:30 range narrower than half the 14-day ATR. At 14:20 "
                 "a breakout trigger sits at each edge; the first to trigger is the trade. Stop at the "
                 "opposite edge. Targets 70, 100 and 150 points, with and without a fake-out filter."),
        "cost_bps_per_side": COST_BPS,
        "note": ("A daily record of what the 2.20 rule would have done, scored once per session and "
                 "never rewritten. The 9:20 window is not included - the notes give a time but no "
                 "entry. The options version is not included either: the repo has no per-strike "
                 "intraday premiums, and a 100-point index move does not translate to a fixed gain on "
                 "an at-the-money option. A record, not a signal."),
        "tally": tally,
        "sessions": sessions,
    }
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    Path(OUT).write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    print(f"-> {OUT} | {len(sessions)} records")
    for k, v in sorted(tally.items()):
        print(f"   {k:<18} {v['trades']:>3} trades  win {v['win_rate']:>5}%  {v['total_pts']:>8} pts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
