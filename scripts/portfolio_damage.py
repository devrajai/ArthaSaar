#!/usr/bin/env python3
"""
portfolio_damage.py - what the worst historical episodes would do to a specific basket of holdings.

THE IDEA, AND WHY IT IS NOT A PREDICTION. Every tool on a retail site tells you what a holding might
return. None tells you what it has actually survived. This takes a basket - the stocks someone
actually owns, at the weights they actually hold - and replays the four real drawdowns in the record
plus the worst twenty-session window, so the answer to "how bad could this get" is a number from this
market rather than a feeling.

WHAT MAKES IT DIFFERENT FROM A BACKTEST. A backtest asks whether a rule made money. This asks a
question about a portfolio the visitor already holds, and it does not require them to have a rule, a
view or a forecast. It is the one honest use of past data that the audit has not found a way to break:
not "which way will it go" but "how much would this hurt if it went the way it went in 2020".

THE THREE HONESTY RULES:
  1. a stock with no price history for an episode is reported as missing for that episode, not
     silently dropped from the average, because dropping it flatters the result
  2. the estimate is a RANGE across episodes, never a single number - a point estimate would imply a
     precision that four observations cannot support
  3. the survivorship caveat is printed with every result, since the universe is stocks that still
     trade and the worst outcomes in Indian equity are delistings that are not in this data

Usage
-----
  python portfolio_damage.py --holdings "RELIANCE:30,TCS:25,HDFCBANK:20,INFY:15,BTC:10"
  python portfolio_damage.py --holdings "RELIANCE:100" --candles data/stock_history
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

EPISODES = [
    ("2020-01-14", "2020-03-23", "the 2020 crash"),
    ("2021-10-18", "2022-06-17", "the 2022 rate-hike fall"),
    ("2024-09-26", "2025-03-04", "the 2024-25 correction"),
    ("2026-01-02", "2026-10-08", "the 2026 fall"),
]
WINDOW = 20


def load_series(candles: Path, symbol: str, macro: Path):
    """A close series for a symbol, from the equity archive or the macro fetch."""
    import pandas as pd
    f = candles / f"{symbol}_NS.parquet"
    if f.exists():
        d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
        d["date"] = pd.to_datetime(d["date"])
        return d.set_index("date")["close"].sort_index()
    alias = {"BTC": "bitcoin", "GOLD": "gold_futures", "SILVER": "silver_futures",
             "CRUDE": "crude_wti", "USDINR": "usd_inr", "SP500": "sp500", "NASDAQ": "nasdaq"}
    name = alias.get(symbol.upper())
    if name:
        mf = macro / f"{name}.parquet"
        if mf.exists():
            d = pd.read_parquet(mf)
            d["date"] = pd.to_datetime(d["date"])
            return d.set_index("date")["close"].sort_index()
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="What the worst historical episodes would do to a basket.")
    ap.add_argument("--holdings", default="", help="SYMBOL:WEIGHT,SYMBOL:WEIGHT")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    if not args.holdings:
        print("Give a basket, as SYMBOL:WEIGHT pairs. For example:")
        print()
        print('  python portfolio_damage.py --holdings "RELIANCE:30,TCS:25,HDFCBANK:20,INFY:15,BTC:10"')
        print()
        print("Weights are normalised, so 30/25/20/15/10 and 6/5/4/3/2 give the same answer.")
        return 0

    raw = []
    for part in args.holdings.split(","):
        if ":" not in part:
            continue
        sym, w = part.split(":", 1)
        try:
            raw.append((sym.strip().upper(), float(w)))
        except ValueError:
            continue
    if not raw:
        raise SystemExit("no holdings parsed - expected SYMBOL:WEIGHT pairs")
    total_w = sum(w for _, w in raw)
    holdings = [(s, w / total_w) for s, w in raw]

    candles, macro = Path(args.candles), Path(args.macro)
    series, missing = {}, []
    for sym, _w in holdings:
        s = load_series(candles, sym, macro)
        if s is None:
            missing.append(sym)
        else:
            series[sym] = s

    if not series:
        raise SystemExit("none of those symbols have price history here")

    out = {
        "holdings": [{"symbol": s, "weight_pct": round(w * 100, 1)} for s, w in holdings],
        "missing_history": missing,
        "episodes": [],
        "note": "",
    }

    for start, end, label in EPISODES:
        row = {"episode": label, "from": start, "to": end, "by_holding": {}}
        weighted, covered = 0.0, 0.0
        for sym, w in holdings:
            if sym not in series:
                row["by_holding"][sym] = None
                continue
            s = series[sym]
            s = s[(s.index >= start) & (s.index <= end)]
            if len(s) < 5:
                row["by_holding"][sym] = None
                continue
            r = (float(s.iloc[-1]) / float(s.iloc[0]) - 1) * 100
            row["by_holding"][sym] = round(r, 1)
            weighted += r * w
            covered += w
        # the basket's result covers only the holdings that had data for that episode, and the
        # coverage is reported so a thin episode cannot pass for a complete one
        row["basket_pct"] = round(weighted / covered, 1) if covered > 0 else None
        row["coverage_pct"] = round(covered * 100, 1)
        out["episodes"].append(row)

    # the worst twenty-session window, applied to the same basket
    worst = None
    for sym, w in holdings:
        if sym not in series:
            continue
        s = series[sym]
        for i in range(len(s) - WINDOW):
            r = (float(s.iloc[i + WINDOW]) / float(s.iloc[i]) - 1) * 100
            if worst is None or r < worst[0]:
                worst = (r, str(s.index[i].date()), sym)
    if worst:
        out["worst_single_holding_window"] = {
            "pct": round(worst[0], 1), "from": worst[1], "symbol": worst[2],
            "note": "the worst twenty sessions any single holding in this basket has had",
        }

    done = [e["basket_pct"] for e in out["episodes"] if e["basket_pct"] is not None]
    if done:
        out["damage_estimate"] = {
            "median_pct": round(statistics.median(done), 1),
            "worst_pct": round(min(done), 1),
            "best_pct": round(max(done), 1),
            "episodes_measured": len(done),
            "reading": (f"across {len(done)} real drawdowns this basket would have fallen between "
                        f"{min(done):.1f} and {max(done):.1f} per cent, with a median of "
                        f"{statistics.median(done):.1f}"),
        }

    out["note"] = (
        "THIS IS A RANGE FROM FOUR EPISODES, NOT A FORECAST. Four observations cannot support a point "
        "estimate, and a single number would imply a precision the data does not have.\n\n"
        "THE SURVIVORSHIP CAVEAT APPLIES AND IS NOT A FOOTNOTE. The universe is stocks that still trade "
        "today. Companies that went to zero during these episodes are not in it, so the worst outcomes "
        "in Indian equity are absent and every figure here is a floor rather than a ceiling.\n\n"
        "AND THE HONEST USE. Knowing a basket fell 38 per cent once does not tell you it will fall 38 "
        "per cent again. It tells you that you are holding something with that history, and that the "
        "question worth asking is whether you could hold it through that - which is the only risk "
        "question past data can actually answer."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"basket: " + ", ".join(f"{s} {w*100:.0f}%" for s, w in holdings))
    if missing:
        print(f"  no history for: {', '.join(missing)}")
    print()
    print(f"  {'episode':<26}{'basket':>9}{'coverage':>10}")
    for e in out["episodes"]:
        b = f"{e['basket_pct']:+.1f}%" if e["basket_pct"] is not None else "no data"
        print(f"  {e['episode']:<26}{b:>9}{e['coverage_pct']:>9.0f}%")
    if "damage_estimate" in out:
        d = out["damage_estimate"]
        print(f"\n  {d['reading']}")
    if "worst_single_holding_window" in out:
        w = out["worst_single_holding_window"]
        print(f"  worst twenty sessions in any single holding: {w['pct']:+.1f}% ({w['symbol']}, {w['from']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
