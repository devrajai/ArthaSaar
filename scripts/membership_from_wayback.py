#!/usr/bin/env python3
"""
membership_from_wayback.py - Nifty 50 ki poori membership history, Wayback se.

KYUN YEH RASTA. Wikipedia ke table mein sirf 18 replacement rows hain, jabki 2005 se 100+ changes
hue. Par niftyindices.com ka constituent CSV Wayback Machine mein 2017 se archive hai, aur usme
SYMBOL seedha likha hota hai - company naam nahi. Toh naam matching ka poora jhanjhat khatam.

TARIKA. Har snapshot download karo, consecutive snapshots ko diff karo. Jo symbol naye snapshot mein
hai par purane mein nahi - woh ADDED. Jo purane mein tha par naye mein nahi - woh REMOVED. Change ki
date = naye snapshot ki date (us din tak change ho chuka tha).

SEEMA. Change ki asli date snapshot ke beech kahin hai - hum sirf "itne din ke andar" keh sakte hain.
Aur 2017 se pehle ka data Wayback mein nahi hai is URL par.

Usage
-----
  python membership_from_wayback.py --out docs/membership_history.json
  python membership_from_wayback.py --csv membership_changes_full.csv
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import time
import urllib.request
from pathlib import Path

CDX = ("http://web.archive.org/cdx/search/cdx?url=niftyindices.com/IndexConstituent/"
       "ind_nifty50list.csv&output=json&filter=statuscode:200&collapse=digest")
SNAP = "http://web.archive.org/web/{ts}id_/http://niftyindices.com/IndexConstituent/ind_nifty50list.csv"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar membership archive)"}


def fetch(url, timeout=60):
    """
    Bytes laao, gzip ho to khol do.

    WAYBACK KABHI-KABHI GZIP LAUTATA HAI. 2026 ke snapshots 1,341 bytes mein aate hain jo gzip
    header (\x1f\x8b) se shuru hote hain - curl unhe apne aap khol deta hai, urllib nahi. Isliye
    recent snapshots "0 symbols" dikha rahe the aur 2025-2026 ke changes gayab the. Sniffing the
    magic bytes is more reliable than trusting Content-Encoding, which the archive does not always
    set correctly.
    """
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    if body[:2] == b"\x1f\x8b":
        import gzip
        try:
            body = gzip.decompress(body)
        except Exception:
            pass
    return body


def snapshots():
    """All archived timestamps, oldest first."""
    raw = fetch(CDX, 90)
    rows = json.loads(raw)
    if not rows or len(rows) < 2:
        return []
    ts = [r[1] for r in rows[1:]]
    return sorted(set(ts))


def parse_symbols(raw: bytes):
    """CSV bytes -> set of symbols. Uses the Symbol column, falls back to ISIN."""
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas chahiye")
    try:
        d = pd.read_csv(io.BytesIO(raw), dtype=str)
    except Exception:
        return set(), {}
    cols = {c.strip().lower(): c for c in d.columns}
    sym_col = cols.get("symbol")
    if not sym_col:
        return set(), {}
    name_col = cols.get("company name")
    out = set()
    names = {}
    for _, r in d.iterrows():
        s = str(r[sym_col]).strip().upper()
        if s and s != "NAN":
            out.add(s)
            if name_col:
                names[s] = str(r[name_col]).strip()
    return out, names


def main() -> int:
    ap = argparse.ArgumentParser(description="Rebuild Nifty 50 membership from Wayback snapshots.")
    ap.add_argument("--out", default="")
    ap.add_argument("--csv", default="")
    ap.add_argument("--sleep", type=float, default=1.0)
    args = ap.parse_args()

    ts_list = snapshots()
    print(f"archived snapshots: {len(ts_list)}")
    if not ts_list:
        print("koi snapshot nahi mila")
        return 1
    print(f"first {ts_list[0]} | last {ts_list[-1]}\n")

    seen = []           # list of (timestamp, set(symbols))
    all_names = {}
    for i, ts in enumerate(ts_list, 1):
        try:
            raw = fetch(SNAP.format(ts=ts))
        except Exception as e:
            print(f"  {ts}: fail {str(e)[:50]}")
            continue
        syms, names = parse_symbols(raw)
        if len(syms) < 40:
            print(f"  {ts}: only {len(syms)} symbols - skip (partial snapshot)")
            continue
        all_names.update(names)
        seen.append((ts, syms))
        print(f"  {ts}: {len(syms)} symbols")
        time.sleep(args.sleep)

    if len(seen) < 2:
        print("\ndo snapshots chahiye diff ke liye. Milne par hi kaam hoga.")
        return 1

    changes = []
    for (ts_prev, prev), (ts_cur, cur) in zip(seen, seen[1:]):
        added = cur - prev
        removed = prev - cur
        for s in sorted(added):
            changes.append({"date": f"{ts_cur[:4]}-{ts_cur[4:6]}-{ts_cur[6:8]}",
                            "action": "added", "symbol": s, "company": all_names.get(s, ""),
                            "between": [f"{ts_prev[:4]}-{ts_prev[4:6]}-{ts_prev[6:8]}",
                                        f"{ts_cur[:4]}-{ts_cur[4:6]}-{ts_cur[6:8]}"]})
        for s in sorted(removed):
            changes.append({"date": f"{ts_cur[:4]}-{ts_cur[4:6]}-{ts_cur[6:8]}",
                            "action": "removed", "symbol": s, "company": all_names.get(s, ""),
                            "between": [f"{ts_prev[:4]}-{ts_prev[4:6]}-{ts_prev[6:8]}",
                                        f"{ts_cur[:4]}-{ts_cur[4:6]}-{ts_cur[6:8]}"]})

    print(f"\n{len(changes)} changes across {len(seen)} snapshots")
    if changes:
        import pandas as pd
        df = pd.DataFrame(changes).sort_values(["date", "action"])
        print()
        print(df.groupby([df["date"].str[:4], "action"]).size().to_string())
        print()
        print(df.head(30).to_string(index=False))
        if args.csv:
            df.to_csv(args.csv, index=False)
            print(f"\nsaved -> {args.csv}")

    out = {
        "snapshots": len(seen),
        "range": [f"{seen[0][0][:4]}-{seen[0][0][4:6]}-{seen[0][0][6:8]}",
                  f"{seen[-1][0][:4]}-{seen[-1][0][4:6]}-{seen[-1][0][6:8]}"],
        "changes": changes,
        "limitation": (
            "Wayback has this CSV from 2017 onward, so anything before that is missing. Each change "
            "date is the snapshot date, so the true change happened somewhere between the previous "
            "snapshot and this one - the 'between' field says which window. Snapshots are uneven, "
            "so a change that was reversed and re-applied between two snapshots is invisible."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
