#!/usr/bin/env python3
"""
portfolio_rebalance.py - bring a portfolio back to its target weights, and say what to do.

PORTED FROM github.com/Jakeschincariol/trader-skill (MIT, trader-rebalance). The logic is the same
and the arithmetic is market-agnostic. Two things changed for India:

  WHOLE SHARES ONLY. The original defaults to fractional shares, which NSE and BSE do not allow.
  A fractional share is not an order you can place here, and a proposal you cannot place is worse
  than none - so quantities round down and the leftover stays in cash.

  RUPEES. The cash buffer and order limits are in rupees, and the defaults are set for an Indian
  retail account rather than a US one.

WHAT IT DOES, AND WHY EACH PART MATTERS
  band        a stock is only traded when it has drifted more than the band. Rebalancing on every
              one-point wobble costs brokerage and changes nothing.
  cash buffer a slice of the account is held back, so a buy is only funded by cash above the buffer.
  position cap no single stock is taken above a maximum share of the account.
  sells first sells are listed before buys, because the cash from a sell has to exist before a buy
              can be funded. Listing buys first produces a plan that cannot execute.
  min order   a trade below the floor is skipped - brokerage makes it pointless.
  no orders   this writes a proposal. It cannot place anything, and it never says a stock is good.

Usage
-----
  python portfolio_rebalance.py --holdings holdings.json --targets targets.json
  python portfolio_rebalance.py --holdings h.json --targets t.json --band 3 --write plan.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULTS = {
    "cash_buffer_pct": 10.0,      # of the account, held back and never spent
    "max_position_pct": 25.0,     # no single stock above this share of the account
    "min_order_inr": 500.0,       # skip trades smaller than this
    "max_order_inr": 200000.0,    # cap a single trade
    "band_pct": 5.0,              # only trade a drift bigger than this
}


def load(path: str, what: str):
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"{what} file not found: {p}")
    try:
        return json.loads(p.read_text())
    except ValueError as e:
        raise SystemExit(f"{what} is not valid JSON: {e}")


def normalise(holdings: dict, targets: dict, cash: float):
    """Shares held, prices, and target weights as fractions."""
    held = {}
    for sym, v in holdings.items():
        if isinstance(v, dict):
            held[sym] = {"qty": float(v.get("qty") or 0), "price": float(v.get("price") or 0)}
        else:
            held[sym] = {"qty": float(v or 0), "price": 0.0}

    tgt = {}
    total_w = 0.0
    for sym, w in targets.items():
        try:
            w = float(w)
        except (TypeError, ValueError):
            continue
        if w > 0:
            tgt[sym] = w
            total_w += w
    if total_w <= 0:
        raise SystemExit("targets must contain at least one positive weight")
    # weights are normalised, so a file written as 30/30/40 or 0.3/0.3/0.4 both work
    tgt = {s: w / total_w for s, w in tgt.items()}

    for s in tgt:
        if s not in held or held[s]["price"] <= 0:
            raise SystemExit(f"no price for {s}: every target needs a holding with a price")
    return held, tgt


def rebalance(holdings, targets, cash, band, cfg):
    value = cash + sum(h["qty"] * h["price"] for h in holdings.values())
    if value <= 0:
        raise SystemExit("account value is zero")

    rows = []
    for sym, w in targets.items():
        h = holdings[sym]
        cur = h["qty"] * h["price"]
        cur_w = cur / value * 100
        tgt_w = w * 100
        drift = cur_w - tgt_w
        rows.append({"symbol": sym, "qty": h["qty"], "price": h["price"],
                     "cur_w": cur_w, "tgt_w": tgt_w, "drift": drift})

    for r in rows:
        if r["symbol"] not in targets:
            r["tgt_w"] = 0.0
            r["drift"] = r["cur_w"]

    # only act where the drift clears the band
    movers = [r for r in rows if abs(r["drift"]) > band]

    sells, buys = [], []
    for r in movers:
        target_value = value * r["tgt_w"] / 100
        # a cap on the position, so a concentrated target cannot take over the account
        cap = value * cfg["max_position_pct"] / 100
        target_value = min(target_value, cap)
        delta_value = target_value - r["qty"] * r["price"]
        if delta_value < 0:
            qty = int(min(r["qty"], (-delta_value) // r["price"]))
            if qty > 0 and qty * r["price"] >= cfg["min_order_inr"]:
                sells.append({"symbol": r["symbol"], "side": "SELL", "qty": qty,
                              "price": r["price"], "value": qty * r["price"]})
        elif delta_value > 0:
            buys.append({"symbol": r["symbol"], "side": "BUY", "qty": 0,
                         "price": r["price"], "want_value": delta_value})

    # fund the buys: sells first, then cash above the buffer, capped per order
    available = sum(s["value"] for s in sells) + max(0.0, cash - value * cfg["cash_buffer_pct"] / 100)
    for b in buys:
        spend = min(b["want_value"], available, cfg["max_order_inr"])
        qty = int(spend // b["price"])          # whole shares: NSE and BSE allow nothing else
        if qty <= 0 or qty * b["price"] < cfg["min_order_inr"]:
            continue
        b["qty"] = qty
        b["value"] = qty * b["price"]
        available -= b["value"]

    return value, [r for r in rows], sells, [b for b in buys if b["qty"] > 0]


def main() -> int:
    ap = argparse.ArgumentParser(description="Propose rebalancing trades. Writes a plan, places nothing.")
    ap.add_argument("--holdings", required=True, help="JSON: {symbol: {qty, price}} or {symbol: qty}")
    ap.add_argument("--targets", required=True, help="JSON: {symbol: weight}")
    ap.add_argument("--cash", type=float, default=0.0)
    ap.add_argument("--band", type=float, default=None)
    ap.add_argument("--write", default="", help="Write the proposal to this path")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    cfg = dict(DEFAULTS)
    if args.band is not None:
        cfg["band_pct"] = args.band
    band = cfg["band_pct"]

    holdings = load(args.holdings, "holdings")
    targets = load(args.targets, "targets")
    held, tgt = normalise(holdings, targets, args.cash)

    value, rows, sells, buys = rebalance(held, tgt, args.cash, band, cfg)

    plan = {
        "account_value": round(value, 2), "cash": round(args.cash, 2),
        "band_pct": band, "sells": sells, "buys": buys,
        "note": "A proposal, not an order. Whole shares only. Nothing here judges whether a stock "
                "is worth holding - it only restores weights you set yourself.",
    }

    if args.write:
        Path(args.write).write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    if args.json:
        print(json.dumps(plan, indent=2))
        return 0 if (sells or buys) else 1

    print(f"account {value:,.0f}  cash {args.cash:,.0f}  band {band:.0f} points\n")
    print(f"{'symbol':<14}{'now':>8}{'target':>8}{'drift':>8}")
    for r in sorted(rows, key=lambda x: -abs(x["drift"])):
        mark = "  <-- outside the band" if abs(r["drift"]) > band else ""
        print(f"  {r['symbol']:<12}{r['cur_w']:>7.1f}%{r['tgt_w']:>7.1f}%{r['drift']:>+7.1f}{mark}")
    print()
    if not sells and not buys:
        print("Nothing outside the band. No trades proposed.")
        print("Exit 1: nothing to do is not a failure, and the caller can tell the difference.")
        return 1
    if sells:
        print("SELLS FIRST - the cash has to exist before a buy can be funded")
        for s in sells:
            print(f"  SELL {s['symbol']:<12} {s['qty']:>7} at {s['price']:>9,.2f}  = {s['value']:>10,.0f}")
    if buys:
        print("\nBUYS, funded by the sells and by cash above the buffer")
        for b in buys:
            print(f"  BUY  {b['symbol']:<12} {b['qty']:>7} at {b['price']:>9,.2f}  = {b['value']:>10,.0f}")
    print("\nA proposal, not an order. Whole shares only - NSE and BSE allow nothing else.")
    print("This restores weights you set yourself. It does not judge whether a stock is worth holding.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
