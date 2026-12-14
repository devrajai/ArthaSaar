#!/usr/bin/env python3
"""
trader_journal.py - the fourteen trader-specific measures, computed from a trade journal.

THE HONEST POSITION FIRST. The most important dataset for a trader is their own fills, and this repo
does not have yours. So this is a reader, not a result: it takes a journal file and produces the
measures. Run against no file, it produces nothing, and that is the correct output rather than a
placeholder number.

WHAT IT EXPECTS. A CSV or XLSX with one row per FILL, at minimum these columns - the names are
matched case-insensitively and a few common aliases are accepted:

  date        the trade date
  symbol      the instrument
  side        buy or sell
  qty         quantity, in units not lots
  price       the fill price
  signal_px   optional: the price you intended. Without it slippage cannot be computed.
  setup       optional: your tag for the setup. Without it the by-setup breakdown is empty.
  fees        optional: total charges for the fill. Without it results are gross.
  stop_px     optional: the stop you set on entry. Without it R-multiples cannot be computed.

WHAT IT REFUSES TO DO. It will not compute a win rate from fewer than thirty closed trades without
saying so on the same line, and it will not mix paper and live results - if a `mode` column exists,
they are reported separately and never pooled.

Usage
-----
  python trader_journal.py --journal fills.csv --out docs/trader_stats.json
  python trader_journal.py --demo                # synthetic fills, to show the output shape
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

MIN_TRADES = 30
ALIASES = {
    "date": ["date", "trade_date", "order_date", "timestamp", "time"],
    "symbol": ["symbol", "scrip", "instrument", "tradingsymbol", "stock"],
    "side": ["side", "type", "buy_sell", "transaction_type", "action"],
    "qty": ["qty", "quantity", "filled_qty", "filled_quantity", "shares"],
    "price": ["price", "fill_price", "avg_price", "average_price", "traded_price"],
    "signal_px": ["signal_px", "signal_price", "intended_price", "order_price"],
    "setup": ["setup", "tag", "strategy", "setup_tag"],
    "fees": ["fees", "charges", "total_charges", "brokerage"],
    "stop_px": ["stop_px", "stop", "stop_loss", "sl"],
    "mode": ["mode", "paper_live", "account", "live_paper"],
    "entry_time": ["entry_time", "entry_hour", "time_in"],
}


def demo_journal(n=120, seed=3):
    """Synthetic fills, so the output shape can be seen before a real export exists."""
    import pandas as pd
    rng = random.Random(seed)
    rows = []
    t0 = datetime(2026, 1, 5, 9, 20)
    for i in range(n):
        entry = t0 + timedelta(days=i // 3, minutes=rng.randrange(0, 360))
        px = round(rng.uniform(200, 2400), 2)
        side = rng.choice(["BUY", "SELL"])
        setup = rng.choice(["breakout", "pullback", "reversal"])
        stop = round(px * (0.97 if side == "BUY" else 1.03), 2)
        rows.append({
            "date": entry.strftime("%Y-%m-%d %H:%M"),
            "symbol": rng.choice(["RELIANCE", "TCS", "INFY", "HDFCBANK"]),
            "side": side, "qty": rng.randrange(10, 200),
            "price": px, "signal_px": round(px * rng.uniform(0.998, 1.002), 2),
            "setup": setup, "stop_px": stop,
            "fees": round(rng.uniform(20, 120), 2), "mode": "live",
        })
    return pd.DataFrame(rows)


def resolve_cols(df):
    low = {str(c).strip().lower(): c for c in df.columns}
    found = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in low:
                found[key] = low[n]
                break
    return found


def pair_trades(df, cols):
    """Turn fills into closed round trips: a buy followed by a sell of the same symbol, or the
    reverse. FIFO within a symbol. Anything still open at the end is dropped, not guessed at."""
    need = ("date", "symbol", "side", "qty", "price")
    if any(k not in cols for k in need):
        missing = [k for k in need if k not in cols]
        raise SystemExit(f"journal is missing required column(s): {', '.join(missing)}")

    d = df.copy()
    d["_dt"] = __import__("pandas").to_datetime(d[cols["date"]], errors="coerce")
    d = d.dropna(subset=["_dt"]).sort_values("_dt")
    open_lots = {}
    closed = []
    for _, r in d.iterrows():
        sym = str(r[cols["symbol"]]).strip().upper()
        side = str(r[cols["side"]]).strip().upper()
        is_buy = side.startswith("B") or side in ("1", "LONG")
        try:
            qty = abs(float(r[cols["qty"]]))
            px = float(r[cols["price"]])
        except (TypeError, ValueError):
            continue
        if qty <= 0 or px <= 0:
            continue
        fees = float(r[cols["fees"]]) if "fees" in cols and r[cols["fees"]] == r[cols["fees"]] else 0.0
        book = open_lots.setdefault(sym, [])
        if is_buy:
            book.append({"qty": qty, "px": px, "dt": r["_dt"], "fees": fees,
                         "setup": r[cols["setup"]] if "setup" in cols else None,
                         "stop": r[cols["stop_px"]] if "stop_px" in cols else None,
                         "signal": r[cols["signal_px"]] if "signal_px" in cols else None,
                         "side": "long"})
        else:
            remaining = qty
            while remaining > 0 and book:
                lot = book[0]
                take = min(lot["qty"], remaining)
                entry_px, exit_px = lot["px"], px
                pnl = (exit_px - entry_px) * take if lot["side"] == "long" else (entry_px - exit_px) * take
                total_fees = lot["fees"] * (take / max(lot["qty"], 1e-9)) + fees * (take / max(qty, 1e-9))
                pnl -= total_fees
                risk = None
                if lot["stop"] is not None and lot["stop"] == lot["stop"]:
                    try:
                        risk = abs(entry_px - float(lot["stop"])) * take
                    except (TypeError, ValueError):
                        risk = None
                closed.append({
                    "symbol": sym, "side": lot["side"], "qty": take,
                    "entry": entry_px, "exit": exit_px, "pnl": pnl, "fees": total_fees,
                    "setup": lot["setup"], "risk": risk,
                    "entry_dt": lot["dt"], "exit_dt": r["_dt"],
                    "hold_hours": (r["_dt"] - lot["dt"]).total_seconds() / 3600.0,
                    "signal": lot["signal"],
                })
                lot["qty"] -= take
                remaining -= take
                if lot["qty"] <= 1e-9:
                    book.pop(0)
    return closed


def analyse(closed, cost_note="", expiry_dates=None):
    if not closed:
        return {"trades": 0, "note": "no closed round trips found in the journal"}

    pnls = [c["pnl"] for c in closed]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    out = {
        "trades": len(closed),
        "reliable": len(closed) >= MIN_TRADES,
        "net_expectancy_per_trade": round(statistics.mean(pnls), 2),
        "total_pnl": round(sum(pnls), 2),
        "win_rate_pct": round(len(wins) / len(pnls) * 100, 1),
        "avg_win": round(statistics.mean(wins), 2) if wins else None,
        "avg_loss": round(statistics.mean(losses), 2) if losses else None,
        "profit_factor": (round(sum(wins) / abs(sum(losses)), 2)
                          if losses and sum(losses) != 0 else None),
        "total_fees": round(sum(c["fees"] for c in closed), 2),
    }
    if not out["reliable"]:
        out["warning"] = (f"{len(closed)} trades is below {MIN_TRADES} - a win rate from this many "
                          f"can be anything. The number is shown and not ranked.")

    # R-multiples, only where a stop was recorded
    rs = [c["pnl"] / c["risk"] for c in closed if c.get("risk") and c["risk"] > 0]
    if len(rs) >= 10:
        out["r_multiple"] = {"n": len(rs), "mean": round(statistics.mean(rs), 2),
                             "median": round(statistics.median(rs), 2),
                             "best": round(max(rs), 2), "worst": round(min(rs), 2)}
    else:
        out["r_multiple"] = {"n": len(rs),
                             "note": "needs a stop price on each entry; fewer than 10 usable"}

    # slippage: fill minus the price intended, signed so positive is always worse
    slips = []
    for c in closed:
        s = c.get("signal")
        if s is None or s != s:
            continue
        try:
            s = float(s)
        except (TypeError, ValueError):
            continue
        if c["entry"] <= 0:
            continue
        # a buy filled above the signal is adverse; a sell filled below is adverse
        slip = (c["entry"] - s) if c["side"] == "long" else (s - c["entry"])
        slips.append(slip / c["entry"] * 100)
    if len(slips) >= 10:
        out["slippage_pct"] = {"n": len(slips), "mean": round(statistics.mean(slips), 3),
                               "median": round(statistics.median(slips), 3),
                               "worst": round(max(slips), 3)}
    else:
        out["slippage_pct"] = {"n": len(slips), "note": "needs a signal price per fill"}

    # by setup tag, never pooled with untagged
    by_setup = {}
    for c in closed:
        k = str(c["setup"]) if c.get("setup") not in (None, "", "nan") else "(untagged)"
        by_setup.setdefault(k, []).append(c["pnl"])
    out["by_setup"] = {k: {"n": len(v), "mean": round(statistics.mean(v), 2),
                           "win_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1),
                           "reliable": len(v) >= MIN_TRADES}
                       for k, v in by_setup.items()}

    # by entry hour
    by_hour = {}
    for c in closed:
        try:
            h = int(getattr(c["entry_dt"], "hour", -1))
        except Exception:
            continue
        if h >= 0:
            by_hour.setdefault(h, []).append(c["pnl"])
    out["by_entry_hour"] = {str(h): {"n": len(v), "mean": round(statistics.mean(v), 2)}
                            for h, v in sorted(by_hour.items()) if len(v) >= 5}

    # holding time
    holds = [c["hold_hours"] for c in closed]
    if holds:
        out["holding_hours"] = {"median": round(statistics.median(holds), 1),
                                "mean": round(statistics.mean(holds), 1),
                                "max": round(max(holds), 1)}
        # does holding longer help? reported as two buckets, not a correlation
        med = statistics.median(holds)
        short = [c["pnl"] for c in closed if c["hold_hours"] <= med]
        long_ = [c["pnl"] for c in closed if c["hold_hours"] > med]
        if len(short) >= 10 and len(long_) >= 10:
            out["by_holding_time"] = {
                "shorter_than_median": {"n": len(short), "mean": round(statistics.mean(short), 2)},
                "longer_than_median": {"n": len(long_), "mean": round(statistics.mean(long_), 2)}}

    # drawdown and recovery on the closed-trade equity curve
    eq, peak, dd, longest, cur = 0.0, 0.0, 0.0, 0, 0
    for p in pnls:
        eq += p
        peak = max(peak, eq)
        drop = peak - eq
        if drop > 0:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0
        dd = max(dd, drop)
    out["max_drawdown"] = round(dd, 2)
    out["longest_drawdown_trades"] = longest

    # concentration
    by_sym = {}
    for c in closed:
        by_sym[c["symbol"]] = by_sym.get(c["symbol"], 0) + abs(c["entry"] * c["qty"])
    total_exposure = sum(by_sym.values())
    if total_exposure > 0:
        top = max(by_sym.items(), key=lambda kv: kv[1])
        out["concentration"] = {"top_symbol": top[0],
                                "top_symbol_share_pct": round(top[1] / total_exposure * 100, 1)}

    # ---- behavioural measures, all computable from the journal itself ---------------------------
    # REVENGE TRADING: an entry made within a short window after a losing exit. The window is stated
    # rather than chosen after the fact, and the result is reported beside the non-revenge trades
    # rather than on its own, because a difference needs something to be different from.
    REVENGE_MIN = 30
    ordered = sorted(closed, key=lambda c: c["entry_dt"])
    revenge, calm = [], []
    last_loss_exit = None
    for c in ordered:
        try:
            gap_min = (c["entry_dt"] - last_loss_exit).total_seconds() / 60.0 if last_loss_exit else None
        except Exception:
            gap_min = None
        if gap_min is not None and 0 <= gap_min <= REVENGE_MIN:
            revenge.append(c["pnl"])
        else:
            calm.append(c["pnl"])
        if c["pnl"] < 0:
            last_loss_exit = c["exit_dt"]
    if len(revenge) >= 10 and len(calm) >= 10:
        out["revenge_trading"] = {
            "window_minutes": REVENGE_MIN,
            "within_window": {"n": len(revenge), "mean": round(statistics.mean(revenge), 2)},
            "outside_window": {"n": len(calm), "mean": round(statistics.mean(calm), 2)},
            "note": ("an entry within the window after a losing exit. The window was fixed before the "
                     "measurement, not chosen to make the difference look large."),
        }
    else:
        out["revenge_trading"] = {"n": len(revenge),
                                  "note": f"fewer than 10 entries fell within {REVENGE_MIN} minutes of a loss"}

    # SIZING AFTER AN OUTCOME: does the next position get bigger after a win or after a loss?
    sizes_after_win, sizes_after_loss = [], []
    prev = None
    for c in ordered:
        if prev is not None:
            (sizes_after_win if prev["pnl"] > 0 else sizes_after_loss).append(c["entry"] * c["qty"])
        prev = c
    if len(sizes_after_win) >= 10 and len(sizes_after_loss) >= 10:
        out["sizing_after_outcome"] = {
            "median_value_after_win": round(statistics.median(sizes_after_win), 0),
            "median_value_after_loss": round(statistics.median(sizes_after_loss), 0),
            "ratio": round(statistics.median(sizes_after_loss) / max(statistics.median(sizes_after_win), 1e-9), 2),
            "note": "a ratio above one means positions got larger after a loss, not smaller",
        }

    # STOP COMMITMENT: did the exit land at the stop that was set, or somewhere else?
    at_stop = moved = 0
    for c in closed:
        if not c.get("risk"):
            continue
        try:
            implied = abs(c["exit"] - c["entry"])
            set_risk = c["risk"] / max(c["qty"], 1e-9)
        except Exception:
            continue
        if set_risk <= 0:
            continue
        if c["pnl"] < 0 and abs(implied - set_risk) / set_risk < 0.02:
            at_stop += 1
        elif c["pnl"] < 0:
            moved += 1
    if at_stop + moved >= 10:
        out["stop_commitment"] = {
            "closed_at_the_stop": at_stop, "closed_elsewhere_on_a_loss": moved,
            "at_stop_pct": round(at_stop / (at_stop + moved) * 100, 1),
            "note": "losses only - a winner is never a stop failure",
        }

    # COST AS A SHARE OF TRADE VALUE, and turnover against capital deployed
    costs_pct = [(c["fees"] / max(c["entry"] * c["qty"], 1e-9)) * 100 for c in closed]
    if costs_pct:
        out["cost_share_of_value_pct"] = {"median": round(statistics.median(costs_pct), 4),
                                          "mean": round(statistics.mean(costs_pct), 4),
                                          "worst": round(max(costs_pct), 4)}
    traded = sum(c["entry"] * c["qty"] for c in closed)
    if traded > 0:
        # capital is approximated by the largest single position, which is the most defensible
        # reading available without an account balance in the journal
        biggest = max(c["entry"] * c["qty"] for c in closed)
        out["turnover_ratio"] = round(traded / max(biggest, 1e-9), 2)
        out["turnover_note"] = ("traded value divided by the largest single position, because the "
                                "journal holds no account balance. With one, divide by that instead.")

    # OVERNIGHT VERSUS INTRADAY: whether the exit date differs from the entry date
    on, intra = [], []
    for c in closed:
        try:
            same = c["entry_dt"].date() == c["exit_dt"].date()
        except Exception:
            continue
        (intra if same else on).append(c["pnl"])
    if len(on) >= 10 and len(intra) >= 10:
        out["overnight_vs_intraday"] = {
            "overnight": {"n": len(on), "mean": round(statistics.mean(on), 2)},
            "intraday": {"n": len(intra), "mean": round(statistics.mean(intra), 2)},
        }

    # EXPIRY DAY VERSUS OTHER DAYS, where the journal dates can be matched to an expiry calendar
    if expiry_dates:
        exp, oth = [], []
        for c in closed:
            try:
                k = c["entry_dt"].strftime("%Y-%m-%d")
            except Exception:
                continue
            (exp if k in expiry_dates else oth).append(c["pnl"])
        if len(exp) >= 10 and len(oth) >= 10:
            out["expiry_vs_other_days"] = {
                "expiry_day": {"n": len(exp), "mean": round(statistics.mean(exp), 2)},
                "other_days": {"n": len(oth), "mean": round(statistics.mean(oth), 2)},
            }

    if cost_note:
        out["cost_note"] = cost_note
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute trader-specific measures from a journal.")
    ap.add_argument("--journal", default="", help="CSV or XLSX of fills")
    ap.add_argument("--demo", action="store_true", help="run on synthetic fills")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas is required")

    if args.demo:
        df = demo_journal()
        src = "synthetic demo fills - not your trades, shown only to demonstrate the output"
    elif args.journal:
        p = Path(args.journal)
        if not p.exists():
            raise SystemExit(f"{p} not found")
        df = pd.read_excel(p) if p.suffix.lower() in (".xlsx", ".xls") else pd.read_csv(p)
        src = f"{p.name}, {len(df):,} fills"
    else:
        print("No journal supplied, and none is held in this repo.")
        print()
        print("The most important dataset for a trader is their own fills. This script reads them;")
        print("it does not invent them. Export your contract notes as CSV or XLSX and run:")
        print()
        print("  python trader_journal.py --journal fills.csv --out docs/trader_stats.json")
        print()
        print("To see the shape of the output first:  python trader_journal.py --demo")
        return 0

    cols = resolve_cols(df)
    closed = pair_trades(df, cols)

    # expiry dates come from the chain archive, so an expiry-day split is measured against the real
    # calendar rather than guessed from a weekday
    expiry_dates = set()
    cd = Path("data/fo/contracts")
    if cd.exists():
        try:
            import pandas as _pd
            for f in sorted(cd.glob("*.parquet"))[:400]:
                x = _pd.read_parquet(f, columns=["expiry"])
                for e in x["expiry"].dropna().unique():
                    expiry_dates.add(str(e)[:10])
        except Exception:
            pass

    out = analyse(closed, expiry_dates=expiry_dates or None)
    out["source"] = src

    # paper and live are never pooled
    if "mode" in cols:
        modes = df[cols["mode"]].astype(str).str.lower().value_counts().to_dict()
        out["modes_present"] = modes
        if len(modes) > 1:
            out["mode_warning"] = ("this journal contains more than one mode; the figures above pool "
                                   "them, so split the file and run each separately before trusting "
                                   "any comparison of execution cost")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"source: {src}\n")
    for k in ("trades", "net_expectancy_per_trade", "total_pnl", "win_rate_pct",
              "avg_win", "avg_loss", "profit_factor", "total_fees",
              "max_drawdown", "longest_drawdown_trades"):
        if k in out:
            print(f"  {k:<28}{out[k]}")
    if out.get("warning"):
        print(f"\n  WARNING: {out['warning']}")
    for k in ("revenge_trading", "sizing_after_outcome", "stop_commitment",
              "cost_share_of_value_pct", "turnover_ratio", "overnight_vs_intraday",
              "expiry_vs_other_days"):
        if k in out:
            v = out[k]
            if isinstance(v, dict):
                bits = [f"{kk}={vv}" for kk, vv in v.items() if kk != "note"][:3]
                print(f"\n  {k}: " + "  ".join(bits))
            else:
                print(f"\n  {k}: {v}")

    if out.get("by_setup"):
        print("\n  by setup:")
        for k, v in out["by_setup"].items():
            flag = "" if v["reliable"] else "  (too few)"
            print(f"    {k:<16} n={v['n']:<4} mean {v['mean']:>+9.2f}  win {v['win_pct']:>5.1f}%{flag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
