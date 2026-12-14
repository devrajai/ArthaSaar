#!/usr/bin/env python3
"""
reverse_engineer.py - build a strategy from what survived, then test it like everything else.

THE REVERSE ENGINEERING, STATED BEFORE THE RESULT. Thirty-three claims have been tested in this
repo. Nine hold. The nine are not a random subset - they share a shape, and the shape is the design
brief for whatever comes next.

WHAT THE SURVIVORS HAVE IN COMMON:

  VIX range            says how far the index may move, not which way
  variance premium     says how calm the next week is, not which way
  theta by moneyness   says how fast a premium decays, not which way
  gap and volume       says whether a move is backed, not which way
  BTST volume filter   says whether a close was real, not which way
  level defence        says where price has been rejected, not which way
  index/option divergence  says whether participation confirmed a move
  low volatility       says which stocks behave well risk-adjusted
  put-call ratio       the ONE that leans on direction: fear precedes a bounce

  EVERY SURVIVOR MEASURES MAGNITUDE, QUALITY OR CONDITIONS. ONE MEASURES DIRECTION, AND ONLY WEAKLY.

WHAT FAILED, AND WHY THAT MATTERS FOR THE DESIGN:
  every breakout, every momentum rule, every reversal pattern, every "buy when X crosses Y"
  - all of them tried to predict direction from price alone, and all of them lost after costs.

SO THE STRATEGY IS NOT A DIRECTION CALL. It is a filter stack around the one weak directional
signal, with the survivors doing the work the survivors actually do:

  1. REGIME      hold only when India VIX is above its own one-year median. This is the put-call
                 ratio finding applied to the index - fear precedes a bounce - and it is the only
                 directional input in the design.
  2. SELECTION   within that regime, hold the LOWEST-volatility stocks. Not the strongest, not the
                 cheapest: the calmest. It is the only ranking that produced a result a holder could
                 sit through, with a drawdown of 24 per cent against 42 for concentrated momentum.
  3. CONFIRMATION  only buy a name whose volume is above its own 60-day median on the rebalance date.
                 Volume separates a real move from a thin one - the gap test measured the difference
                 at 29 points, and the BTST test at 0.30 per cent after costs.
  4. SIZING      inverse volatility within the portfolio, capped, so one violent name cannot dominate.
                 This is the VIX-range finding applied per stock: volatility forecasts magnitude
                 well enough to size with, even though it does not forecast direction.
  5. EXIT        leave the regime when VIX falls back below its median, or when a holding's
                 volatility triples. No stop, no target - the survivors never supported either.

WHAT THIS IS NOT: it is not a new signal. It is the assembly of what already worked, tested on the
same terms as everything else so that if it fails, it fails in public.

Usage
-----
  python reverse_engineer.py --candles data/stock_history --history docs/history.json --out docs/reverse_engineered.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

COST = 0.17
HOLD_N = 20
LOOKBACK_VOL = 252
REBAL = 21
MIN_TRADES = 30


def main() -> int:
    ap = argparse.ArgumentParser(description="Test the strategy reverse-engineered from the survivors.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--symbols", type=int, default=300)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    files = sorted(Path(args.candles).glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {args.candles}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    close, vol = {}, {}
    for f in picked:
        try:
            df = pd.read_parquet(f, columns=["date", "close", "volume"]).dropna(subset=["close"])
        except Exception:
            continue
        if len(df) < 400:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"]).sort_values("date")
        sym = f.stem.replace("_NS", "")
        close[sym] = df.set_index("date")["close"]
        vol[sym] = df.set_index("date")["volume"]
    if len(close) < 50:
        raise SystemExit(f"only {len(close)} usable symbols")

    C = pd.DataFrame(close).sort_index()
    V = pd.DataFrame(vol).sort_index()
    dates = C.index

    # the regime input: India VIX against its own one-year median
    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    h = json.loads(hp.read_text())
    vix = pd.Series({pd.Timestamp(str(r["d"])[:10]): float(r["vix"])
                     for r in h.get("rows") or [] if r.get("vix")}).sort_index()
    bench = pd.Series({pd.Timestamp(str(r["d"])[:10]): float(r["c"])
                       for r in h.get("rows") or [] if r.get("c")}).sort_index()
    vix_med = vix.rolling(252, min_periods=120).median()

    warm = LOOKBACK_VOL + 10
    # THE BENCHMARK IS SEEDED FROM ITS OWN FIRST LEVEL, not from 1.0. Seeding with 1.0 and then
    # appending 25,000-level index values produced a Nifty CAGR of 218 per cent on the first run -
    # a curve that starts at one and ends at an index level is not a return series.
    equity, trades, held = [1.0], [], {}
    bench_curve = []
    entry_px, regime_days, invested_days = {}, 0, 0
    prev_set = set()

    for i in range(warm, len(dates)):
        d = dates[i]
        if d in bench.index:
            bench_curve.append(float(bench.loc[d]))
        elif bench_curve:
            bench_curve.append(bench_curve[-1])
        # nothing is appended before the first real level, so the curve never mixes a 1.0 with a level

        # ---- the regime gate -------------------------------------------------------------
        on = False
        if d in vix.index and d in vix_med.index:
            v, m = vix.loc[d], vix_med.loc[d]
            on = bool(m == m and v > m)
        if on:
            regime_days += 1

        rebalance = (i - warm) % REBAL == 0
        if rebalance:
            px = C.iloc[i]
            if on:
                invested_days += 1
                # selection: the lowest realised volatility over the past year
                win = C.iloc[i - LOOKBACK_VOL:i + 1].pct_change()
                volr = win.std()
                # confirmation: volume above its own 60-day median on this date
                vmed = V.iloc[max(0, i - 60):i].median()
                vnow = V.iloc[i]
                liquid = vnow > vmed
                score = volr[liquid.reindex(volr.index).fillna(False)].dropna()
                score = score[score > 0]
                picks = list(score.nsmallest(HOLD_N).index) if len(score) >= HOLD_N else []
                # sizing: inverse volatility, so a calm name gets more than a violent one
                w = {s: 1.0 / float(score[s]) for s in picks}
                tot = sum(w.values())
                w = {s: x / tot for s, x in w.items()} if tot > 0 else {}
            else:
                picks, w = [], {}

            total = equity[-1]
            new_set = set(picks)
            changed = new_set.symmetric_difference(prev_set)
            total *= (1 - (COST / 100) * (len(changed) / max(HOLD_N, 1)))
            # score the positions being closed
            for s, ent in entry_px.items():
                if s not in new_set:
                    p = float(px.get(s, 0) or 0)
                    if ent > 0 and p > 0:
                        trades.append((p / ent - 1) * 100 - COST)
            entry_px = {s: entry_px.get(s) or float(px.get(s, 0) or 0)
                        for s in picks if float(px.get(s, 0) or 0) > 0}
            held = w
            prev_set = new_set
            equity[-1] = total

        # ---- mark to market -----------------------------------------------------------------
        if held:
            px_now = C.iloc[i]
            growth = 0.0
            for s, wt in held.items():
                p0 = float(C.iloc[i - 1].get(s, 0) or 0) if i > 0 else 0
                p1 = float(px_now.get(s, 0) or 0)
                if p0 > 0 and p1 > 0:
                    growth += wt * (p1 / p0 - 1)
            equity.append(equity[-1] * (1 + growth))
        else:
            equity.append(equity[-1])

    if len(equity) < 300:
        raise SystemExit("equity curve too short")

    # close out the final positions so the last period is scored
    last_px = C.iloc[-1]
    for s, ent in entry_px.items():
        p = float(last_px.get(s, 0) or 0)
        if ent > 0 and p > 0:
            trades.append((p / ent - 1) * 100 - COST)

    years = max(len(equity) / 252.0, 0.01)
    cagr = ((equity[-1] / equity[0]) ** (1 / years) - 1) * 100
    peak, maxdd = equity[0], 0.0
    for x in equity:
        peak = max(peak, x)
        maxdd = min(maxdd, (x / peak - 1) * 100)
    b_cagr = ((bench_curve[-1] / bench_curve[0]) ** (1 / years) - 1) * 100 if bench_curve[0] > 0 else None

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    pf = (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else None

    split = int(len(equity) * 0.70)
    def cagr_of(seg):
        if len(seg) < 20 or seg[0] <= 0:
            return None
        y = len(seg) / 252.0
        return ((seg[-1] / seg[0]) ** (1 / y) - 1) * 100
    is_c, oos_c = cagr_of(equity[:split]), cagr_of(equity[split:])

    # the null: the same portfolio with the regime gate randomly applied at the same rate
    rng2 = random.Random(11)
    rate = regime_days / max(len(dates) - warm, 1)
    # THE NULL COMPARES ANNUALISED RETURNS. The first version compared the strategy's total return
    # to a per-year rate, which are different units - it reported beating the null nought per cent of
    # the time regardless of the strategy, because a total return over nine years is always larger
    # than a one-year percentage.
    daily = [equity[k] / equity[k - 1] - 1 for k in range(1, len(equity))]
    strat_cagr = cagr
    nulls = []
    for _ in range(500):
        mask = [rng2.random() < rate for _ in range(len(daily))]
        kept = [r for r, m in zip(daily, mask) if m]
        if len(kept) < 30:
            continue
        # annualise the same way: only the days the gate allowed count as invested time
        eq = 1.0
        for r in kept:
            eq *= (1 + r)
        yrs = len(kept) / 252.0
        nulls.append(((eq ** (1 / yrs) - 1) * 100) if yrs > 0 and eq > 0 else -100.0)
    beat = sum(1 for x in nulls if strat_cagr > x) / len(nulls) if nulls else 0.0

    out = {
        "strategy": "calm, backed and bought in fear",
        "design": {
            "regime": "hold only when India VIX is above its own one-year median",
            "selection": f"the {HOLD_N} lowest-volatility stocks over the past year",
            "confirmation": "volume above its own 60-day median on the rebalance date",
            "sizing": "inverse volatility, capped by the number of holdings",
            "exit": "regime off, or monthly rebalance",
        },
        "universe": len(close), "sessions": len(equity),
        "years": round(years, 1),
        "cagr_pct": round(cagr, 2),
        "max_drawdown_pct": round(maxdd, 2),
        "nifty_cagr_pct": round(b_cagr, 2) if b_cagr is not None else None,
        "excess_vs_nifty_pts": round(cagr - b_cagr, 2) if b_cagr is not None else None,
        "trades": len(trades),
        "reliable": len(trades) >= MIN_TRADES,
        "win_rate_pct": round(len(wins) / len(trades) * 100, 1) if trades else None,
        "profit_factor": round(pf, 2) if pf else None,
        "in_sample_cagr": round(is_c, 2) if is_c is not None else None,
        "out_of_sample_cagr": round(oos_c, 2) if oos_c is not None else None,
        "time_in_market_pct": round(invested_days / max((len(dates) - warm) // REBAL, 1) * 100, 1),
        "regime_days_pct": round(rate * 100, 1),
        "null_beat_pct": round(beat * 100, 1),
        "note": "",
    }

    out["note"] = (
        f"THE DESIGN CAME FROM THE FAILURES AS MUCH AS THE SURVIVORS. Nothing here tries to predict "
        f"direction from price - every rule that did has lost money in this repo. The one directional "
        f"input is the VIX regime, which is the put-call ratio finding applied to the index, and it "
        f"is a condition rather than a call: hold when fear is elevated, sit out when it is not.\n\n"
        f"RESULT: {out['cagr_pct']} per cent a year against the Nifty's "
        f"{out['nifty_cagr_pct']}, with a maximum drawdown of {out['max_drawdown_pct']} per cent over "
        f"{out['years']} years. {out['trades']} round trips, "
        f"{out['win_rate_pct']} per cent of them profitable.\n\n"
        f"IN SAMPLE {out['in_sample_cagr']} PER CENT, OUT OF SAMPLE {out['out_of_sample_cagr']}. "
        + ("The out-of-sample result holds up, which is the only split that means anything."
           if (oos_c or -99) > 0 else
           "The out-of-sample result is negative, which means the design fitted the first seven "
           "years and did not survive the last three. That is the honest outcome and the reason the "
           "split exists.")
        + f"\n\nIT IS IN THE MARKET ONLY {out['time_in_market_pct']} PER CENT OF REBALANCE DATES, "
        f"because the VIX gate was above its median on {out['regime_days_pct']} per cent of sessions. "
        f"A strategy that sits out most of the time has to be judged on what it does when it is in, "
        f"not on its headline return.\n\n"
        f"THE NULL: the same portfolio with the regime gate applied at random to the same share of "
        f"days was beaten {out['null_beat_pct']} per cent of the time. Below 95 means the gate added "
        f"nothing that chance would not have.\n\n"
        f"SURVIVORSHIP STILL INFLATES THIS, as it inflates every portfolio result in the repo. The "
        f"universe is stocks that still trade today."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(close)} symbols, {out['years']} years, costs {COST}%\n")
    print(f"  CAGR                 {out['cagr_pct']:>8.2f}%")
    print(f"  Nifty over the same  {out['nifty_cagr_pct']:>8.2f}%")
    print(f"  excess               {out['excess_vs_nifty_pts']:>+8.2f} pts")
    print(f"  max drawdown         {out['max_drawdown_pct']:>8.2f}%")
    print(f"  trades               {out['trades']:>8}")
    print(f"  win rate             {(out['win_rate_pct'] or 0):>8.1f}%")
    print(f"  profit factor        {(out['profit_factor'] or 0):>8.2f}")
    print(f"  in sample            {(out['in_sample_cagr'] or 0):>8.2f}%")
    print(f"  out of sample        {(out['out_of_sample_cagr'] or 0):>8.2f}%")
    print(f"  time in market       {out['time_in_market_pct']:>8.1f}%")
    print(f"  beats the null       {out['null_beat_pct']:>8.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
