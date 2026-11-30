#!/usr/bin/env python3
"""
build_astro_predictions.py - score a prediction channel against what the market did.

WHY THIS EXISTS
---------------
The astrology channel publishes a video almost every day with the target date in the title
("SHARE MARKET PREDICTION 30.11.2026"). fetch_youtube.py already stores the title and the publish
date. This lines each prediction up against what the Nifty actually did on the date it named, so
the record is a public scoreboard rather than an impression.

WHAT IT CAN AND CANNOT SCORE
----------------------------
A title that names a date does not necessarily name a direction. When the title carries a word
like UP, DOWN, BULLISH, BEARISH or GAP, the direction is recorded and scored. When it does not,
the prediction is kept with the market's outcome beside it and NO hit or miss is claimed - because
reading the direction out of a video this script cannot watch would be inventing the answer.

That distinction is the whole point. A scoreboard that silently marks a prediction as right when
it never said which way is worse than no scoreboard.

DATA BANK
---------
docs/astro_predictions.json keeps every prediction ever seen, with its outcome filled in as the
dates pass. It only ever grows: a prediction recorded once is never dropped, so the history can be
scored again later without re-collecting anything.

Usage
-----
  python scripts/build_astro_predictions.py
  python scripts/build_astro_predictions.py --channel "AstroStock Insights"
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/astro_predictions.json"
YT_DIR = Path("data/youtube")
HIST = "docs/history.json"

# direction words, and which way they point. Order matters: the first match wins.
DIRECTION = [
    ("up", ["gap up", "bullish", "up move", "uppar", "upward", "market up", "will rise",
            "positive", "teji", "up "]),
    ("down", ["gap down", "bearish", "down move", "niche", "downward", "market down", "will fall",
              "negative", "mandi", "down "]),
]

# 30.11.2026, 30-11-2026, 30/11/2026, 2026-11-30
DATE_PATS = [
    re.compile(r"\b(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})\b"),
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
]


def parse_pred_date(title: str):
    """The date a video is predicting about, if it names one."""
    t = str(title or "")
    for i, pat in enumerate(DATE_PATS):
        m = pat.search(t)
        if not m:
            continue
        try:
            if i == 0:
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            else:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return datetime(y, mo, d).date().isoformat()
        except Exception:
            continue
    return None


def parse_direction(title: str):
    low = " " + str(title or "").lower() + " "
    for name, words in DIRECTION:
        for w in words:
            if w in low:
                return name
    return None


def load_history():
    """date -> percent change of the Nifty close against the previous close."""
    try:
        d = json.loads(Path(HIST).read_text())
    except Exception:
        return {}
    out, prev = {}, None
    for r in d.get("rows") or []:
        try:
            day = str(r["d"])[:10]
            c = float(r["c"])
        except Exception:
            continue
        if prev is not None and prev:
            out[day] = round((c / prev - 1) * 100, 3)
        prev = c
    return out


def read_channel_rows(channel: str):
    rows = []
    if not YT_DIR.exists():
        return rows
    for f in sorted(YT_DIR.glob("*.csv")):
        try:
            with open(f, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    name = (r.get("channel_name") or "")
                    if channel.lower() not in name.lower():
                        continue
                    rows.append(r)
        except Exception:
            continue
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="AstroStock")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()

    prev = {}
    try:
        prev = json.loads(Path(args.out).read_text())
    except Exception:
        pass
    bank = {x["video_id"]: x for x in (prev.get("predictions") or []) if x.get("video_id")}

    rows = read_channel_rows(args.channel)
    hist = load_history()
    today = datetime.now(timezone.utc).date().isoformat()

    added = 0
    for r in rows:
        vid = (r.get("video_id") or "").strip()
        if not vid or vid in bank:
            continue
        title = r.get("title") or ""
        pred_date = parse_pred_date(title)
        bank[vid] = {
            "video_id": vid,
            "title": title,
            "published": (r.get("published") or "")[:10],
            "url": r.get("url") or "",
            "predicted_for": pred_date,
            "stated_direction": parse_direction(title),
            "outcome_pct": None,
            "outcome": None,
            "correct": None,
            "scored": False,
        }
        added += 1

    # fill in outcomes for every prediction whose date has passed
    scored = 0
    for x in bank.values():
        d = x.get("predicted_for")
        if not d or d > today:
            continue
        pct = hist.get(d)
        if pct is None:
            continue
        x["outcome_pct"] = pct
        x["outcome"] = "up" if pct > 0 else ("down" if pct < 0 else "flat")
        x["scored"] = True
        if x.get("stated_direction") and x["outcome"] != "flat":
            x["correct"] = (x["stated_direction"] == x["outcome"])
            scored += 1

    items = sorted(bank.values(), key=lambda x: (x.get("predicted_for") or "", x.get("published") or ""),
                   reverse=True)
    with_dir = [x for x in items if x.get("correct") is not None]
    right = sum(1 for x in with_dir if x["correct"])

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "channel": args.channel,
        "count": len(items),
        "with_direction": len(with_dir),
        "right": right,
        "hit_pct": round(right / len(with_dir) * 100, 1) if with_dir else None,
        "awaiting": sum(1 for x in items if x.get("predicted_for") and x["predicted_for"] > today),
        "unscored_no_direction": sum(1 for x in items if x.get("scored") and not x.get("stated_direction")),
        "note": ("Every prediction video from the tracked channel, with the Nifty's actual move on "
                 "the date it named. A hit rate is only reported for titles that stated a direction "
                 "- a title naming only a date is shown with the outcome beside it and is not "
                 "counted as right or wrong, because the direction was never stated in a form this "
                 "pipeline can read."),
        "predictions": items,
    }, separators=(",", ":"), ensure_ascii=False))

    print(f"-> {args.out} | {len(items)} predictions, {added} new")
    print(f"   stated a direction: {len(with_dir)} | right: {right}"
          + (f" ({right/len(with_dir)*100:.0f}%)" if with_dir else ""))
    print(f"   awaiting their date: {sum(1 for x in items if x.get('predicted_for') and x['predicted_for'] > today)}")
    for x in items[:4]:
        print(f"   {x.get('predicted_for') or '-':12s} {x.get('outcome') or 'pending':8s} "
              f"{x['title'][:52]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
