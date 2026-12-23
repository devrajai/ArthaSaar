#!/usr/bin/env python3
"""build_news_source_rank.py - Objective, transparent news-source quality metrics.

Computes neutral, verifiable statistics from docs/news_feed.json:
  - Item count
  - Hard factual event % (vs commentary)
  - Opinion %
  - Tip / "stocks to buy" clickbait-cue %
  - Multi-source duplicate share %
Pure Python stdlib. Never assigns biased editorial opinions.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

TIP_RE = re.compile(
    r"\b(stocks? to buy|buy now|multibagger|top picks?|brokerage picks?|target price|strong returns|to surge|can rally|set to jump)\b",
    re.I,
)


def compute(items: list[dict]) -> list[dict]:
    by_src: dict[str, dict] = {}
    for it in items:
        src = str(it.get("source") or "Unknown").strip()
        d = by_src.setdefault(src, {"source": src, "items": 0, "hard_events": 0, "opinion": 0, "tip_cues": 0, "dup_total": 0})
        d["items"] += 1
        if it.get("hard_event"):
            d["hard_events"] += 1
        if it.get("opinion"):
            d["opinion"] += 1
        if TIP_RE.search(str(it.get("title") or "")):
            d["tip_cues"] += 1
        dt_v = it.get("duplicate_titles")
        if (isinstance(dt_v, list) and len(dt_v) > 0) or (isinstance(dt_v, (int, float)) and dt_v > 0):
            d["dup_total"] += 1

    rows = []
    for d in by_src.values():
        n = max(1, d["items"])
        hard_pct = round(100.0 * d["hard_events"] / n, 1)
        op_pct = round(100.0 * d["opinion"] / n, 1)
        tip_pct = round(100.0 * d["tip_cues"] / n, 1)
        dup_pct = round(100.0 * d["dup_total"] / n, 1)
        # Transparent factual-signal index (0-100): rewards hard events, penalizes tip cues & opinions
        signal_idx = round(max(0.0, min(100.0, 50.0 + hard_pct * 0.5 - tip_pct * 0.8 - op_pct * 0.3)), 1)
        rows.append({
            "source": d["source"],
            "items": d["items"],
            "hard_event_pct": hard_pct,
            "opinion_pct": op_pct,
            "tip_cue_pct": tip_pct,
            "duplicate_pct": dup_pct,
            "factual_index": signal_idx,
        })
    rows.sort(key=lambda r: (-r["factual_index"], -r["items"], r["source"]))
    return rows


def self_test() -> int:
    sample = [
        {"source": "A", "title": "RBI keeps repo rate unchanged at 5.5%", "hard_event": True, "opinion": False, "duplicate_titles": 0},
        {"source": "B", "title": "4 stocks to buy for strong returns", "hard_event": False, "opinion": True, "duplicate_titles": 1},
    ]
    res = compute(sample)
    assert res[0]["source"] == "A" and res[0]["factual_index"] > res[1]["factual_index"], res
    print("build_news_source_rank self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    src = Path(args[args.index("--in") + 1]) if "--in" in args else Path("docs/news_feed.json")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else Path("docs/news_sources.json")
    if not src.exists():
        print(f"SKIP: {src} missing")
        return 0
    nf = json.loads(src.read_text(encoding="utf-8"))
    rows = compute(nf.get("items") or [])
    payload = {
        "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "feed_updated": nf.get("updated"),
        "total_items": len(nf.get("items") or []),
        "formula": "50 + 0.5*hard_event_pct - 0.8*tip_cue_pct - 0.3*opinion_pct (clamped 0-100)",
        "sources": rows,
        "caveat": (
            "Descriptive snapshot of the current rolling news_feed.json window, not a permanent "
            "reputation rating. Primary regulatory feeds (SEBI/RBI/NSE) appear separately."
        ),
    }
    out.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"news_sources.json: {len(rows)} sources from {payload['total_items']} items")
    return 0


if __name__ == "__main__":
    sys.exit(main())
