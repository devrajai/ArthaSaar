#!/usr/bin/env python3
"""
grade_direction_calls.py - direction channel ki call ko Nifty ke asli move se milao.

KYUN. Site par pehle se astro predictions ka ledger hai aur Telegram accuracy hai. Par ek aisa channel
nahi tha jo roz direction bole - "upar jaayega", "correction aayega", "rally aayegi" - aur jiska record
Nifty ke asli move se naapa ja sake.

YEH WOH KAAM KARTA HAI. Har transcript se direction nikaalta hai, aur uske agle 1 aur 5 session ka
Nifty return dekhta hai. Phir poochhta hai: jab channel ne "up" bola, market upar gaya?

SAFAI. Hindi ASR transcript se direction nikaalna levels nikaalne se aasan hai, kyunki direction ek
shabd hai aur level ek number. Isliye yeh script sirf direction nikaalti hai, aur numbers ko haath
nahi lagati - ASR 25270 ko 2570 sun sakta hai, aur ek galat level ek galat call se bura hai.

CONFIDENCE. Agar ek hi transcript mein "upar" aur "niche" dono milein, woh unclear hai. Woh ginti alag
hoti hai, guess nahi.

Usage
-----
  python grade_direction_calls.py --transcripts <dir> --out docs/direction_calls.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

UP = [r"ऊपर\s*जा", r"ऊपर\s*की\s*तरफ", r"तेजी", r"रैली", r"rally", r"bull", r"लॉन्ग\s*साइड",
      r"long\s*साइड", r"अपसाइड", r"उछाल", r"बाउंस"]
DOWN = [r"नीचे\s*जा", r"नीचे\s*की\s*तरफ", r"करेक्शन", r"correction", r"गिरावट", r"पैनिक",
        r"क्रैश", r"crash", r"शॉर्ट\s*साइड", r"मंदी", r"bear"]


def direction(text):
    """'up', 'down', or None. None means the words pulled both ways or neither."""
    low = text.lower()
    u = sum(1 for p in UP if re.search(p, low))
    d = sum(1 for p in DOWN if re.search(p, low))
    if u > 0 and d == 0:
        return "up"
    if d > 0 and u == 0:
        return "down"
    if u > d * 2 and u >= 3:
        return "up"
    if d > u * 2 and d >= 3:
        return "down"
    return None      # genuinely mixed - do not guess


def load_index(path):
    import pandas as pd
    d = pd.read_parquet(path)
    col = "date" if "date" in d.columns else d.columns[0]
    d[col] = pd.to_datetime(d[col])
    c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(col)
    d = d[d[c] > 0]
    return d.set_index(col)[c].astype("float64")


def main() -> int:
    ap = argparse.ArgumentParser(description="Grade a direction channel against Nifty.")
    ap.add_argument("--transcripts", required=True)
    ap.add_argument("--index", default="data/macro/nifty_index.parquet")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    idx = load_index(Path(args.index))
    files = sorted(Path(args.transcripts).glob("*.txt"))
    if not files:
        print(f"no transcripts in {args.transcripts}")
        return 1

    calls, unclear, nodate = [], 0, 0
    for f in files:
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", f.stem)
        if not m:
            nodate += 1
            continue
        date, title = m.group(2), m.group(3)
        try:
            text = f.read_text(encoding="utf-8", errors="replace")[:30000]
        except Exception:
            nodate += 1
            continue
        d = direction(text)
        if d is None:
            unclear += 1
            continue
        try:
            start = pd.Timestamp(date)
        except Exception:
            nodate += 1
            continue
        # the first session on or after the video date
        pos = idx.index.searchsorted(start)
        if pos >= len(idx):
            nodate += 1
            continue
        rec = {"date": date, "call": d, "title": title[:90],
               "video": m.group(1), "session": str(idx.index[pos].date())}
        for h in (1, 5):
            if pos + h < len(idx):
                rec[f"fwd{h}_pct"] = round(float((idx.iloc[pos + h] / idx.iloc[pos] - 1) * 100), 3)
        calls.append(rec)

    def score(h):
        up = [c for c in calls if c["call"] == "up" and c.get(f"fwd{h}_pct") is not None]
        dn = [c for c in calls if c["call"] == "down" and c.get(f"fwd{h}_pct") is not None]
        if len(up) < 20 or len(dn) < 20:
            return None
        u = sum(c[f"fwd{h}_pct"] for c in up) / len(up)
        v = sum(c[f"fwd{h}_pct"] for c in dn) / len(dn)
        return {
            "up_n": len(up), "up_mean_pct": round(u, 3),
            "up_hit_pct": round(100 * sum(1 for c in up if c[f"fwd{h}_pct"] > 0) / len(up), 1),
            "down_n": len(dn), "down_mean_pct": round(v, 3),
            "down_hit_pct": round(100 * sum(1 for c in dn if c[f"fwd{h}_pct"] < 0) / len(dn), 1),
            "gap_pts": round(u - v, 3),
        }

    s1, s5 = score(1), score(5)
    out = {
        "transcripts": len(files),
        "calls": len(calls),
        "unclear": unclear,
        "no_date": nodate,
        "by_1d": s1,
        "by_5d": s5,
        "rows": calls,
        "what": ("A daily direction channel, graded against what the Nifty did next. A call of up is "
                 "right when the index rises; down is right when it falls."),
        "note": ("Only direction is extracted, never a level. Automatic speech recognition turns 25270 "
                 "into 2570 often enough that a number from a transcript is not evidence. A transcript "
                 "that argues both ways is counted as unclear rather than assigned to whichever word "
                 "appeared last."),
    }

    print(f"{len(files)} transcripts | {len(calls)} clear calls | {unclear} unclear | {nodate} no date")
    for label, s in (("next session", s1), ("next 5 sessions", s5)):
        if s:
            print(f"\n{label}:")
            print(f"  said up   ({s['up_n']:>3})  mean {s['up_mean_pct']:>+6.2f}%  "
                  f"right {s['up_hit_pct']:>5.1f}% of the time")
            print(f"  said down ({s['down_n']:>3})  mean {s['down_mean_pct']:>+6.2f}%  "
                  f"right {s['down_hit_pct']:>5.1f}% of the time")
            print(f"  gap                   {s['gap_pts']:>+6.2f} pts")
        else:
            print(f"\n{label}: fewer than 20 calls on one side - not published")

    if args.out:
        # Titles from this channel carry emoji that arrived as surrogate pairs in the filename. They
        # are stripped rather than repaired - a title is a label, not content.
        def clean(o):
            if isinstance(o, str):
                return o.encode("utf-8", "ignore").decode("utf-8", "ignore")
            if isinstance(o, dict):
                return {clean(k): clean(v) for k, v in o.items()}
            if isinstance(o, list):
                return [clean(x) for x in o]
            return o
        Path(args.out).write_text(json.dumps(clean(out), ensure_ascii=False, separators=(",", ":")),
                                  encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
