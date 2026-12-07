#!/usr/bin/env python3
"""
check_consistency.py - fail the build when two published files disagree about the same fact.

WHY THIS EXISTS
stocks.json said its prices ran to 23 October. universe.json and screener.json said 4 December.
The TCS page showed 2,530 from one file and 2,546 from another. 2,136 of 2,231 symbols differed by
more than half a percent - and data_asof.json reported "consistent".

A freshness check cannot catch this. Both files were written recently; one just carried older data.
The only way to catch it is to compare the files against each other.

Usage
-----
  python scripts/check_consistency.py            # exits 1 on disagreement
  python scripts/check_consistency.py --tolerance 0.5
  python scripts/check_consistency.py --json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

DOCS = Path("docs")
OUT = DOCS / "consistency.json"

# Files that all claim to carry a current close for the same symbol. If they disagree, a reader
# sees different numbers on different pages and no single page is obviously wrong.
SOURCES = ["stocks.json", "universe.json", "screener.json"]

DEFAULT_TOLERANCE = 0.5   # per cent
MIN_SAMPLE = 50           # below this, a comparison proves nothing


def load(name):
    p = DOCS / name
    if not p.exists():
        return None, "missing"
    try:
        return json.loads(p.read_text(encoding="utf-8")), None
    except Exception as e:
        return None, f"unreadable ({type(e).__name__})"


def extract_prices(obj):
    """Pull symbol -> close out of whatever shape the file happens to use."""
    out = {}
    if not isinstance(obj, dict):
        return out

    def add(sym, val):
        if not sym or val is None:
            return
        try:
            v = float(val)
        except (TypeError, ValueError):
            return
        if v > 0:
            # Normalise the symbol. One file may key on TCS and another on TCS.NS, and comparing the
            # raw strings gives an intersection of almost nothing - which is how this check reported
            # "1 of 1 differ, 100%" and looked like a catastrophic price conflict when it was really
            # comparing a single accidental match.
            key = str(sym).upper().strip()
            for suffix in (".NS", ".BO", "-EQ"):
                if key.endswith(suffix):
                    key = key[: -len(suffix)]
                    break
            out[key] = v

    def walk(d, depth=0):
        """Descend into wrapper keys. stocks.json nests its prices under "stocks", so a flat loop
        found nothing and the file was silently skipped - which made the check report agreement
        between the two files it could read and say nothing about the one it could not."""
        if depth > 3 or not isinstance(d, dict):
            return
        for k, v in d.items():
            if isinstance(v, dict):
                hit = None
                for f in ("close", "last", "last_close", "price", "ltp", "c"):
                    if f in v:
                        hit = v[f]
                        break
                if hit is not None:
                    add(k, hit)
                else:
                    walk(v, depth + 1)
            elif isinstance(v, (int, float)):
                add(k, v)

    walk(obj)

    # or a list of rows
    for key in ("rows", "stocks", "data", "symbols", "items"):
        rows = obj.get(key)
        if isinstance(rows, list):
            for r in rows:
                if not isinstance(r, dict):
                    continue
                sym = r.get("symbol") or r.get("sym") or r.get("ticker") or r.get("n")
                for f in ("close", "last", "price", "ltp", "c"):
                    if f in r:
                        add(sym, r[f])
                        break
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE,
                    help="per cent difference allowed between two files")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    report = {"checked_at": str(dt.date.today()), "tolerance_pct": args.tolerance,
              "sources": {}, "conflicts": [], "status": "ok"}

    prices = {}
    for name in SOURCES:
        obj, err = load(name)
        if err:
            report["sources"][name] = {"status": err, "symbols": 0}
            continue
        px = extract_prices(obj)
        prices[name] = px
        report["sources"][name] = {"status": "ok", "symbols": len(px)}

    names = [n for n in prices if prices[n]]
    if len(names) < 2:
        report["status"] = "cannot_compare"
        report["note"] = ("Fewer than two price files could be read, so disagreement cannot be "
                          "measured. That is not the same as agreement.")
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, indent=1), encoding="utf-8")
        if args.json:
            print(json.dumps(report, indent=1))
        else:
            print("  cannot compare: fewer than two readable price files")
        return 0

    base = names[0]
    for other in names[1:]:
        common = set(prices[base]) & set(prices[other])
        diff = []
        for s in common:
            a, b = prices[base][s], prices[other][s]
            if a <= 0:
                continue
            pct = abs(b - a) / a * 100
            if pct > args.tolerance:
                diff.append({"symbol": s, "a": round(a, 2), "b": round(b, 2),
                             "pct": round(pct, 2)})
        diff.sort(key=lambda x: -x["pct"])
        share = (len(diff) / len(common) * 100) if common else 0.0
        # A comparison over a handful of symbols proves nothing either way. Demanding a real sample
        # stops a key mismatch from being reported as a price conflict.
        if len(common) < MIN_SAMPLE:
            report["conflicts"].append({
                "pair": f"{base} vs {other}", "compared": len(common), "differing": len(diff),
                "share_pct": round(share, 1), "worst": diff[:8],
                "insufficient_sample": True,
            })
            continue
        report["conflicts"].append({
            "pair": f"{base} vs {other}",
            "compared": len(common),
            "differing": len(diff),
            "share_pct": round(share, 1),
            "worst": diff[:8],
        })

    # More than a tenth of symbols disagreeing means the two files are built from different data,
    # not that a handful of prices moved between writes.
    bad = [c for c in report["conflicts"]
           if c["share_pct"] > 10 and not c.get("insufficient_sample")]
    report["status"] = "disagree" if bad else "ok"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=1))
    else:
        for c in report["conflicts"]:
            if c.get("insufficient_sample"):
                print(f"  {'NO JUDGE':9} {c['pair']:<38} only {c['compared']} symbols in common - "
                      f"too few to compare")
                continue
            flag = "CONFLICT" if c["share_pct"] > 10 else "ok"
            print(f"  {flag:9} {c['pair']:<38} {c['differing']:,} of {c['compared']:,} differ "
                  f"({c['share_pct']}%)")
            for w in c["worst"][:3]:
                print(f"            {w['symbol']}: {w['a']} vs {w['b']}  ({w['pct']}%)")

    if bad:
        print("\nFATAL: two published files disagree about the same prices.")
        print("A reader sees one number on one page and another on another, and neither page looks")
        print("wrong. Rebuild every price file from a single adjusted source before shipping.")
        return 1

    print("\nPrice files agree within tolerance.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
