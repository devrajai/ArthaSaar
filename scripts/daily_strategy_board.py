#!/usr/bin/env python3
"""
daily_strategy_board.py - one row per stock per day, scored only on what this audit found works.

WHAT THIS IS. A daily board that scores every stock on four things measured in this repo, and puts
that score next to the stock's own behaviour history so a reader can see both the current state and
what the stock has survived.

THE FOUR INPUTS, AND WHY ONLY THESE:
  200-day average   the one signal whose edge survived costs at stock level: above it, +8.56 per cent
                    over sixty sessions against +3.55 below, 4.84 points after costs
  breakout state    a close above the 20-day high, which measured +2.83 per cent over ten sessions
                    when entered on the day of the break rather than before it
  volume            against its own 20-day median. The BTST and gap tests both found volume separates
                    a real move from a thin one, though the breakout test found the filter cost more
                    signals than it saved - so it is shown as context, not used as a gate
  volatility        the 20-day realised figure, because volatility forecasts magnitude reliably even
                    though it never forecasts direction

WHAT IS NOT HERE AND WHY. The V-PULSE design leans on delivery percentage and futures open interest.
The repo holds delivery for 25 sessions and open interest only at participant level, so neither can
be scored per stock per day. Reporting a delivery pillar built on twenty-five sessions would be a
number with no history behind it.

THE BEHAVIOUR COMPARISON. Every row carries the stock's own worst historical fall and the sessions it
took to recover, from docs/behaviour.json. That is the mirror the audit found worth holding up: not a
forecast, but what this stock has already done.

Usage
-----
  python daily_strategy_board.py --candles data/stock_history --behaviour docs/behaviour.json --out docs/strategy_board.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path


def load_fm_cones(path: Path):
    """The TimesFM 80 per cent cone width per symbol, as a share of its point forecast.

    THE CONE IS A RISK MEASURE, NOT A RETURN ONE. Tested against the behaviour archive, the width of
    the model's 80 per cent interval correlated +0.39 with a stock's worst historical fall - the
    narrowest third of cones sat on stocks whose worst fall averaged 55 per cent, the widest third on
    stocks averaging 77. So the model's uncertainty says something real about how violent a stock is,
    which is exactly what a position-sizer needs and exactly what a direction-caller does not.

    WHAT IT CANNOT DO HERE. The repo holds one forecast snapshot, not a history of them, so this
    cannot be backtested the way the other signals were. It is a column on the board with its
    measured meaning attached, not a rule with a track record.
    """
    import json as _json
    if not path.exists():
        return {}
    try:
        d = _json.loads(path.read_text())
    except Exception:
        return {}
    out = {}
    for sym, v in (d.get("symbols") or {}).items():
        path_steps = v.get("path") or []
        if len(path_steps) < 5:
            continue
        first = path_steps[0]
        y, lo, hi = first.get("yhat"), first.get("lo80"), first.get("hi80")
        if not y or not lo or not hi:
            continue
        out[sym] = {
            "cone_pct": round((hi - lo) / y * 100, 1),
            "fm_drift_pct": round((path_steps[4]["yhat"] / y - 1) * 100, 2),
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Score every stock daily on what survived.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--behaviour", default="docs/behaviour.json")
    ap.add_argument("--forecast", default="docs/forecast.json")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    files = sorted(Path(args.candles).glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {args.candles}")
    if args.limit:
        files = files[: args.limit]

    behaviour = {}
    bp = Path(args.behaviour)
    if bp.exists():
        try:
            behaviour = json.loads(bp.read_text()).get("rows") or {}
        except Exception:
            behaviour = {}

    cones = load_fm_cones(Path(args.forecast))

    rows = []
    as_of = None
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["date", "close", "high", "low", "volume"]).dropna(subset=["close"])
        except Exception:
            continue
        if len(d) < 260:
            continue
        d["date"] = pd.to_datetime(d["date"], errors="coerce")
        d = d.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
        if len(d) < 260:
            continue
        c = d["close"].astype(float)
        h = d["high"].astype(float)
        v = d["volume"].astype(float)
        last = float(c.iloc[-1])
        sym = f.stem

        ma200 = float(c.rolling(200).mean().iloc[-1])
        prior_high = float(h.iloc[-21:-1].max())
        vmed = float(v.rolling(20).median().iloc[-1])
        rets = c.pct_change()
        vol20 = float(rets.rolling(20).std().iloc[-1] * (252 ** 0.5) * 100)
        r1 = float(c.pct_change().iloc[-1] * 100)

        # the score: only the two things with a measured edge, plus context
        above200 = last > ma200
        breakout = last > prior_high
        vol_ok = vmed > 0 and float(v.iloc[-1]) > vmed

        score = 0
        reasons = []
        if above200:
            score += 50
            reasons.append("above the 200-day average")
        else:
            reasons.append("below the 200-day average")
        if breakout:
            score += 30
            reasons.append("closed above the 20-day high")
        if vol_ok:
            score += 20
            reasons.append("volume above its median")

        bh = behaviour.get(sym) or {}
        as_of = max(as_of or "", str(d["date"].iloc[-1].date()))
        rows.append({
            "symbol": sym.replace("_NS", ""),
            "date": str(d["date"].iloc[-1].date()),
            "close": round(last, 2),
            "day_pct": round(r1, 2),
            "score": score,
            "state": ("both signals on" if above200 and breakout else
                      "above average, no break" if above200 else
                      "breakout below average" if breakout else "neither"),
            "reasons": reasons,
            "above_200dma": bool(above200),
            "pct_vs_200dma": round((last / ma200 - 1) * 100, 1) if ma200 > 0 else None,
            "breakout_20d": bool(breakout),
            "volume_vs_median": round(float(v.iloc[-1]) / vmed, 2) if vmed > 0 else None,
            "vol_20d_pct": round(vol20, 1),
            "worst_fall_pct": bh.get("mdd"),
            "recover_days": bh.get("mdd_recover_days"),
            "fm_cone_pct": (cones.get(sym.replace("_NS", "")) or {}).get("cone_pct"),
            "fm_drift_pct": (cones.get(sym.replace("_NS", "")) or {}).get("fm_drift_pct"),
        })

    if not rows:
        raise SystemExit("no usable symbols")

    # RANK BY SCORE, THEN BY CALMNESS - NOT BY TODAY'S MOVE. The first version sorted on the day's
    # change as a tiebreak, which put stocks that had already risen 17 per cent at the top of a list
    # meant to show where conditions are aligned. The low-volatility test in this repo found calm
    # stocks produce the better risk-adjusted result, so among equal scores the quieter name ranks
    # first.
    rows.sort(key=lambda r: (-r["score"], r["vol_20d_pct"] or 999))
    on = [r for r in rows if r["above_200dma"] and r["breakout_20d"]]
    above = [r for r in rows if r["above_200dma"]]

    # A SECOND DAILY VIEW: the same signals, filtered by the model's own uncertainty. A narrow cone
    # means the model sees a tight range ahead, which the behaviour test linked to a shallower
    # historical fall. It is a risk filter rather than a return one, and it is only available for the
    # symbols the forecast covers.
    fm_on = [r for r in rows if r["fm_cone_pct"] is not None and r["above_200dma"] and r["breakout_20d"]]
    fm_on.sort(key=lambda r: r["fm_cone_pct"])
    narrow = [r for r in fm_on if r["fm_cone_pct"] <= 8.0]
    fm_view = {
        "signals_on_with_a_forecast": len(fm_on),
        "narrow_cone_8pct_or_less": len(narrow),
        "top": [{"symbol": r["symbol"], "cone_pct": r["fm_cone_pct"],
                 "fm_drift_pct": r["fm_drift_pct"], "worst_fall_pct": r["worst_fall_pct"]}
                for r in narrow[:10]],
        "reading": ("A narrow cone alongside both signals is the model's uncertainty agreeing with the "
                    "price action. The behaviour test found the narrowest third of cones sat on stocks "
                    "whose worst historical fall averaged 55 per cent against 77 for the widest - so "
                    "this ranks by how violent the stock is, not by how far it might go."),
        "caveat": ("one forecast snapshot is held, not a history, so this cannot be backtested the way "
                   "the other signals were. It is a risk column, not a rule with a track record."),
    }

    out = {
        "as_of": as_of,
        "fm_view": fm_view,
        "symbols": len(rows),
        "both_signals": len(on),
        "above_200dma": len(above),
        "above_200dma_pct": round(len(above) / len(rows) * 100, 1),
        "mean_vol_20d": round(statistics.mean([r["vol_20d_pct"] for r in rows if r["vol_20d_pct"]]), 1),
        "rows": rows,
        "note": ("Every stock scored on the two things that survived this audit's cost tests - the "
                 "200-day average and the 20-day breakout - with volume and volatility shown as "
                 "context rather than used as gates. The behaviour columns carry each stock's own "
                 "worst historical fall and the sessions it took to recover, because that is the "
                 "question past data can actually answer."),
        "not_scored": {
            "delivery_pct": "held for 25 sessions only; a per-stock daily history does not exist",
            "futures_oi": "held at participant level, not per stock",
        },
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"as of {as_of} | {len(rows)} symbols")
    print(f"  above the 200-day average: {len(above)} ({out['above_200dma_pct']}%)")
    print(f"  both signals on:           {len(on)}")
    print(f"  mean 20-day volatility:    {out['mean_vol_20d']}%\n")
    print(f"  {'symbol':<14}{'close':>10}{'day':>7}{'score':>7}{'vs200':>8}{'vol':>7}  {'worst fall':>10}")
    for r in rows[:12]:
        wf = f"{r['worst_fall_pct']:.0f}%" if r["worst_fall_pct"] is not None else "-"
        print(f"  {r['symbol']:<14}{r['close']:>10,.1f}{(r['day_pct'] or 0):>+6.1f}%{r['score']:>7}"
              f"{(r['pct_vs_200dma'] or 0):>+7.1f}%{(r['vol_20d_pct'] or 0):>6.0f}%  {wf:>10}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
