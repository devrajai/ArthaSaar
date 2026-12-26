#!/usr/bin/env python3
"""
grade_btc_calls.py - BTC live streams ke calls, aur unka record.

YEH SET CHHOTA HAI AUR SCRIPT WOH KEHTI HAI. Paanch episodes, ek hafte ka, ek channel. Site ka apna
rule hai ki 20 se kam observations par result publish nahi hota - toh yahan bhi nahi hoga. Jo farq
padta hai woh yeh hai ki machinery ab maujood hai: jab 50 episodes aa jayenge, wahi script chalegi
aur tab number asli hoga.

EK DATA PROBLEM JO SCRIPT PAKADTI HAI. Do files ka filename date ek hi hai (2025-11-18) par ek ka
title "17 Nov" kehta hai. Matlab filename ka date upload date hai, aur title mein video ka apna din.
Dono alag ho sakte hain, aur call ko grade karte waqt galat date chunna poora result galat kar deta hai.

ISLIYE SCRIPT DONO DATES NIKAALTI HAI, aur unke beech ka farq report karti hai. Grade filename date
par hoti hai - woh YouTube ka record hai - par farq chhupaya nahi jaata.

Usage
-----
  python grade_btc_calls.py --transcripts data/transcripts_btc --out docs/btc_calls.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

UP = [r"up", r"bull", r"long", r"breakout", r"moon", r"buy\s*zone", r"ऊपर", r"तेजी"]
DOWN = [r"down", r"bear", r"short", r"breakdown", r"dump", r"sell\s*zone", r"नीचे", r"गिरावट"]

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def title_day(title, year):
    """The day a title names, if it names one: '21 Nov', '17 Nov'."""
    m = re.search(r"\b(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", title.lower())
    if not m:
        return None
    d, mon = int(m.group(1)), MONTHS[m.group(2)]
    if 1 <= d <= 31:
        return f"{year}-{mon:02d}-{d:02d}"
    return None


def direction(text):
    low = text.lower()
    u = sum(1 for p in UP if re.search(p, low))
    d = sum(1 for p in DOWN if re.search(p, low))
    if u > 0 and d == 0:
        return "up"
    if d > 0 and u == 0:
        return "down"
    if u > d * 2 and u >= 5:
        return "up"
    if d > u * 2 and d >= 5:
        return "down"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Grade BTC stream calls, and refuse to publish on five.")
    ap.add_argument("--transcripts", default="data/transcripts_btc")
    ap.add_argument("--btc", default="data/macro/bitcoin.parquet")
    ap.add_argument("--out", default="docs/btc_calls.json")
    ap.add_argument("--min", type=int, default=20)
    args = ap.parse_args()

    import pandas as pd

    try:
        d = pd.read_parquet(args.btc)
        col = "date" if "date" in d.columns else d.columns[0]
        d[col] = pd.to_datetime(d[col])
        c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
        d = d.dropna(subset=[c]).sort_values(col)
        px = d.set_index(col)[c].astype("float64")
    except Exception as e:
        print(f"btc series not readable: {e}")
        return 1

    files = sorted(Path(args.transcripts).glob("*.txt"))
    if not files:
        print(f"no transcripts in {args.transcripts}")
        return 1

    rows, conflicts, unclear = [], [], 0
    for f in files:
        safe_stem = f.stem.encode("utf-8", "replace").decode("utf-8")
        safe_name = f.name.encode("utf-8", "replace").decode("utf-8")
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", safe_stem)
        if not m:
            continue
        date, title = m.group(2), m.group(3).replace("_", " ").strip()
        named = title_day(title, date[:4])
        if named and named != date:
            conflicts.append({"file": safe_name[:70], "filename_date": date, "title_says": named})
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        v = direction(text)
        if v is None:
            unclear += 1
            continue
        rec = {"date": date, "call": v, "title": title[:100], "video": m.group(1)}
        try:
            pos = px.index.searchsorted(pd.Timestamp(date))
        except Exception:
            pos = None
        for h in (1, 3):
            if pos is not None and 0 <= pos < len(px) - h:
                rec[f"fwd{h}_pct"] = round(float((px.iloc[pos + h] / px.iloc[pos] - 1) * 100), 3)
        rows.append(rec)

    n = len(rows)
    enough = n >= args.min
    out = {
        "transcripts": len(files),
        "clear_calls": n,
        "unclear": unclear,
        "minimum_for_publication": args.min,
        "published": enough,
        "date_conflicts": conflicts,
        "rows": rows,
        "what": ("Calls from five BTC live streams, graded against the Bitcoin close. The machinery is "
                 "here; the sample is not."),
        "note": ("Five episodes from one week is not a sample. This site hides any result built on "
                 "fewer than about twenty matches, and this is a quarter of that, so nothing is "
                 "published. When the archive reaches twenty clear calls the same script will publish "
                 "without being changed."),
    }
    try:
        from _jsonio import write as _write
        _write(args.out, out)
    except Exception:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")

    print(f"{len(files)} transcripts | {n} clear calls | {unclear} unclear")
    print(f"minimum to publish: {args.min} -> {'published' if enough else 'NOT published'}")
    if conflicts:
        print(f"\n{len(conflicts)} date conflict(s) - the filename and the title disagree:")
        for c in conflicts:
            print(f"  {c['filename_date']} in the name, {c['title_says']} in the title")
            print(f"    {c['file']}")
    for r in rows:
        print(f"  {r['date']}  {r['call']:<5} fwd1={r.get('fwd1_pct')} fwd3={r.get('fwd3_pct')}  "
              f"{r['title'][:44]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
