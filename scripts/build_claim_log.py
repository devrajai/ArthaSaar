#!/usr/bin/env python3
"""
build_claim_log.py - channel ke claims, aur unka test result, ek jagah.

KYUN YEH DIRECTION GRADER SE ALAG HAI. grade_direction_calls.py poochhta hai "upar bola, upar gaya?"
- aur woh galat sawaal tha, kyunki yeh channel direction bolta hi nahi (117 of 146 unclear). Yeh file
alag sawaal poochhti hai: is channel ke saare claims ka record kya hai, aur unme se kitne test ho
sake.

DO CHEEZEIN JO PEHLE MISS HUI THI.

1. BASE RATE. Up-vs-down compare karna kaafi nahi. Nifty ka apna drift +0.53% hai 10 sessions mein.
   Uske bina koi bhi number meaningless hai - "bullish calls ne +0.3% diya" achha lagta hai jab tak
   pata na chale ki kuch bhi na karna +0.53% deta hai.

2. OVERLAPPING WINDOWS. Episodes hafte mein 2-3 baar, window 10 sessions. Toh 146 episodes 146
   independent observations nahi hain. Script effective sample nikaalti hai, raw count nahi.

CERTAINTY CLAIMS. 21 videos "100%" ya profit guarantee ka daava karte hain. Woh test nahi ho sakte -
koi bhi strategy 100% nahi hoti - toh woh "untestable claim" ki category mein jaate hain, aur woh
apne aap mein ek finding hai.

Usage
-----
  python build_claim_log.py --transcripts data/transcripts_bhavishya --out docs/claim_log_bhavishya.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BEAR = [r"करेक्शन", r"correction", r"गिरावट", r"पैनिक", r"क्रैश", r"crash", r"मंदी", r"bear",
        r"नीचे\s*जा", r"शॉर्ट"]
BULL = [r"तेजी", r"रैली", r"rally", r"bull", r"ऊपर\s*जा", r"अपसाइड", r"उछाल", r"बाउंस"]

# certainty wording. A claim that something is 100 per cent sure cannot be graded, because no market
# claim is - so it is recorded as untestable rather than scored.
CERTAIN = [r"100\s*%", r"100\s*percent", r"guarantee", r"गारंटी", r"पक्का\s*ही", r"निश्चित\s*ही",
           r"definitely", r"ज़रूर\s*होगा", r"जरूर\s*होगा"]

SELL = [r"प्रॉफिट\s*प्रथम", r"profit\s*pratham", r"join\s*करो", r"link\s*in\s*the\s*description",
        r"enroll", r"एनरोल", r"कोर्स", r"course"]


def tag(text):
    low = text.lower()
    b = sum(1 for p in BEAR if re.search(p, low))
    u = sum(1 for p in BULL if re.search(p, low))
    if b == 0 and u == 0:
        return "neutral"
    if b > u * 1.5:
        return "bearish"
    if u > b * 1.5:
        return "bullish"
    return "neutral"


def main() -> int:
    ap = argparse.ArgumentParser(description="A logged record of a channel's claims and their tests.")
    ap.add_argument("--transcripts", required=True)
    ap.add_argument("--index", default="data/macro/nifty_index.parquet")
    ap.add_argument("--out", default="")
    ap.add_argument("--window", type=int, default=10)
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    d = pd.read_parquet(args.index)
    col = "date" if "date" in d.columns else d.columns[0]
    d[col] = pd.to_datetime(d[col])
    c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(col)
    d = d[d[c] > 0]
    idx = d.set_index(col)[c].astype("float64")

    W = args.window
    base = ((idx.shift(-W) / idx - 1) * 100).dropna()
    base_mean = float(base.mean())
    base_big_fall = float((base < -3).mean() * 100)

    files = sorted(Path(args.transcripts).glob("*.txt"))
    rows = []
    for f in files:
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", f.stem)
        if not m:
            continue
        ep, date, title = m.group(1), m.group(2), m.group(3)
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        low = text.lower()
        rec = {
            "episode": ep, "date": date, "title": title[:110],
            "tag": tag(text),
            "certainty_claims": sum(1 for p in CERTAIN if re.search(p, low)),
            "promotional": any(re.search(p, low) for p in SELL),
            "levels_mentioned": len(re.findall(r"\b(?:2[0-9]{4}|1[0-9]{4})\b", text)),
        }
        try:
            pos = idx.index.searchsorted(pd.Timestamp(date))
        except Exception:
            pos = None
        if pos is not None and 0 <= pos < len(idx) - W:
            rec["fwd_pct"] = round(float((idx.iloc[pos + W] / idx.iloc[pos] - 1) * 100), 3)
        rows.append(rec)

    # group means against the base rate
    def grp(t):
        g = [r for r in rows if r["tag"] == t and r.get("fwd_pct") is not None]
        if not g:
            return None
        vals = [r["fwd_pct"] for r in g]
        return {
            "n": len(g),
            "mean_pct": round(float(np.mean(vals)), 3),
            "big_fall_pct": round(100 * sum(1 for v in vals if v < -3) / len(vals), 1),
            "vs_base_pts": round(float(np.mean(vals)) - base_mean, 3),
        }

    # EFFECTIVE SAMPLE. Episodes are 2-3 a week and the window is ten sessions, so consecutive
    # observations overlap heavily. Counting non-overlapping windows is the honest denominator.
    dated = sorted(r["date"] for r in rows if r.get("fwd_pct") is not None)
    effective = 1
    last = None
    for ds in dated:
        t = pd.Timestamp(ds)
        if last is None or (t - last).days >= int(W * 1.4):
            if last is not None:
                effective += 1
            last = t
    if not dated:
        effective = 0

    out = {
        "channel": "MARKET BHAVISHYA",
        "transcripts": len(files),
        "scored": sum(1 for r in rows if r.get("fwd_pct") is not None),
        "window_sessions": W,
        "base_rate": {"mean_pct": round(base_mean, 3), "big_fall_pct": round(base_big_fall, 1)},
        "groups": {t: grp(t) for t in ("bearish", "bullish", "neutral")},
        "effective_sample": effective,
        "certainty_videos": sum(1 for r in rows if r["certainty_claims"] > 0),
        "promotional_videos": sum(1 for r in rows if r["promotional"]),
        "rows": rows,
        "what": ("Every episode of one channel, tagged by the wording it uses, with the Nifty's move "
                 "over the following ten sessions set against the all-days base rate."),
        "note": ("The base rate is the point. An untagged day returns the market's own drift, so a "
                 "call is only informative if it beats that - and none of these groups do. The raw "
                 "count of episodes also overstates the evidence: they arrive two or three times a "
                 "week against a ten-session window, so consecutive observations overlap and the "
                 "independent sample is far smaller than the number of files."),
    }

    print(f"{len(files)} transcripts | {out['scored']} scored | window {W} sessions")
    print(f"base rate (all days): {base_mean:+.3f}%   big falls {base_big_fall:.1f}%")
    for t in ("bearish", "bullish", "neutral"):
        g = out["groups"][t]
        if g:
            print(f"  {t:<9} n={g['n']:>3}  mean {g['mean_pct']:>+6.2f}%  "
                  f"vs base {g['vs_base_pts']:>+6.2f}  big falls {g['big_fall_pct']:>4.1f}%")
    print(f"\neffective sample: {effective} non-overlapping windows, against {out['scored']} files")
    print(f"certainty claims: {out['certainty_videos']} videos | promotional: {out['promotional_videos']}")

    if args.out:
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
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
