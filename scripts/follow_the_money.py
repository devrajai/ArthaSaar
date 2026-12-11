#!/usr/bin/env python3
"""
follow_the_money.py - who has been buying and selling, from the exchange deal files.

THE INDIAN VERSION OF COPYING AN INVESTOR. The US version reads 13F filings: every quarter, a fund
managing over $100 million must publish what it holds. India has no equivalent filing, but the
exchanges publish something more immediate - bulk and block deals, naming the client, the side, the
quantity and the price, on the day it happens.

A 13F tells you what a fund held three months ago. A bulk deal tells you what it bought yesterday,
at what price. For following a buyer that is the more useful document, and it is free.

WHAT THIS DOES
  - groups the deal file by client and totals what each bought and sold by value
  - lists the stocks behind each name, so a reader can see whether a fund is building one position
    or spreading across many
  - flags a client that appears on both sides, which is usually a desk churning rather than an
    investor accumulating

WHAT IT IS NOT. A big buyer is not a reason to buy. A fund can be wrong, can be hedging, can be
rebalancing an index fund with no view at all. Nothing here ranks a stock or recommends one.

Usage
-----
  python follow_the_money.py                      # top buyers and sellers by value
  python follow_the_money.py --client "SOCIETE"
  python follow_the_money.py --symbol RELIANCE
  python follow_the_money.py --top 15 --min-cr 5
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

DEALS = Path("docs/deals.json")


def load(path: Path):
    d = json.loads(path.read_text())
    cols = d.get("columns") or ["Date", "Symbol", "Client", "Buy/Sell", "Quantity", "Price"]
    rows = []
    for kind in ("bulk", "block"):
        for r in d.get(kind) or []:
            if not isinstance(r, (list, tuple)) or len(r) < len(cols):
                continue
            rec = dict(zip(cols, r))
            try:
                qty = float(rec.get("Quantity") or 0)
                px = float(rec.get("Price") or 0)
            except (TypeError, ValueError):
                continue
            if qty <= 0 or px <= 0:
                continue
            rec["_value"] = qty * px
            rec["_kind"] = kind
            rec["_side"] = str(rec.get("Buy/Sell", "")).strip().upper()
            rows.append(rec)
    return d, rows


def by_client(rows, min_cr: float):
    """Total bought and sold per client, in rupees, keeping the stocks behind each."""
    agg = defaultdict(lambda: {"buy": 0.0, "sell": 0.0, "bought": [], "sold": []})
    for r in rows:
        c = str(r.get("Client") or "").strip()
        if not c:
            continue
        a = agg[c]
        if r["_side"].startswith("B"):
            a["buy"] += r["_value"]
            a["bought"].append((r.get("Symbol"), r["_value"], r.get("Price"), r.get("Date")))
        elif r["_side"].startswith("S"):
            a["sell"] += r["_value"]
            a["sold"].append((r.get("Symbol"), r["_value"], r.get("Price"), r.get("Date")))
    out = []
    for c, a in agg.items():
        net = a["buy"] - a["sell"]
        if max(a["buy"], a["sell"]) < min_cr * 1e7:
            continue
        out.append({"client": c, "buy": a["buy"], "sell": a["sell"], "net": net,
                    "bought": sorted(a["bought"], key=lambda x: -x[1])[:6],
                    "sold": sorted(a["sold"], key=lambda x: -x[1])[:6],
                    "both_sides": bool(a["bought"] and a["sold"])})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Who has been buying and selling, from the deal file.")
    ap.add_argument("--file", default=str(DEALS))
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--min-cr", type=float, default=1.0, help="Ignore clients below this rupee-crore total")
    ap.add_argument("--client", default="")
    ap.add_argument("--symbol", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write", default="", help="Write a compact JSON for the site")
    args = ap.parse_args()

    p = Path(args.file)
    if not p.exists():
        raise SystemExit(f"{p} not found - the deal file is written by the pipeline")
    d, rows = load(p)
    if not rows:
        raise SystemExit("no usable deal rows in the file")

    print(f"deal file as at {d.get('updated', 'unknown')}: {len(rows)} deals, "
          f"{sum(1 for r in rows if r['_kind'] == 'bulk')} bulk and "
          f"{sum(1 for r in rows if r['_kind'] == 'block')} block\n")

    if args.symbol:
        s = args.symbol.upper()
        hits = [r for r in rows if str(r.get("Symbol", "")).upper() == s]
        if not hits:
            print(f"no deals for {s} in this file")
            return 0
        for r in sorted(hits, key=lambda x: -x["_value"]):
            print(f"  {r.get('Date'):<12} {r['_side']:<5} {str(r.get('Client'))[:44]:<46} "
                  f"{r['_value'] / 1e7:>8.2f} cr at {r.get('Price')}")
        return 0

    agg = by_client(rows, args.min_cr)
    if args.client:
        agg = [a for a in agg if args.client.upper() in a["client"].upper()]
        if not agg:
            print(f"no client matching {args.client!r}")
            return 0

    if args.write:
        # A compact file for the site: net buyers and sellers, the stocks behind each, and the date
        # the deals belong to. Values in crore because that is the unit the page shows.
        # SORTED THE RIGHT WAY ROUND. The key was -net, which puts the most negative first, so the
        # "buyers" list began with the biggest seller and the slice took the smallest values. Sort
        # on net descending for buyers and ascending for sellers, and take the head of each.
        top_b = sorted([a for a in agg if a["net"] > 0], key=lambda a: a["net"], reverse=True)[:15]
        top_s = sorted([a for a in agg if a["net"] < 0], key=lambda a: a["net"])[:15]
        payload = {
            "updated": d.get("updated"),
            "deals": len(rows),
            "buyers": [{"client": a["client"], "net_cr": round(a["net"] / 1e7, 2),
                        "stocks": [str(x[0]) for x in a["bought"][:5]],
                        "both_sides": a["both_sides"]} for a in top_b],
            "sellers": [{"client": a["client"], "net_cr": round(a["net"] / 1e7, 2),
                         "stocks": [str(x[0]) for x in a["sold"][:5]],
                         "both_sides": a["both_sides"]} for a in top_s],
            "note": "Bulk and block deals from the exchanges, grouped by client. A big buyer is not "
                    "a reason to buy - a fund can be wrong, hedging, or an index fund rebalancing.",
        }
        out = Path(args.write)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        print(f"wrote {out} ({out.stat().st_size} bytes): "
              f"{len(payload['buyers'])} buyers, {len(payload['sellers'])} sellers")
        return 0

    if args.json:
        print(json.dumps(agg[: args.top], indent=2, default=str))
        return 0

    buyers = sorted(agg, key=lambda a: -a["net"])[: args.top]
    sellers = sorted(agg, key=lambda a: a["net"])[: args.top]

    print("BIGGEST NET BUYERS")
    for a in buyers:
        if a["net"] <= 0:
            continue
        names = ", ".join(str(x[0]) for x in a["bought"][:4])
        flag = "  [both sides]" if a["both_sides"] else ""
        print(f"  {a['client'][:44]:<46} net {a['net'] / 1e7:>8.2f} cr   {names}{flag}")

    print("\nBIGGEST NET SELLERS")
    for a in sellers:
        if a["net"] >= 0:
            continue
        names = ", ".join(str(x[0]) for x in a["sold"][:4])
        flag = "  [both sides]" if a["both_sides"] else ""
        print(f"  {a['client'][:44]:<46} net {a['net'] / 1e7:>8.2f} cr   {names}{flag}")

    print("\nA big buyer is not a reason to buy. A fund can be wrong, can be hedging, or can be an")
    print("index fund rebalancing with no view at all. Nothing here ranks or recommends a stock.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
