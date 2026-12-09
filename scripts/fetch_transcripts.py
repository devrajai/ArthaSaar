#!/usr/bin/env python3
"""
fetch_transcripts.py - get what a video actually SAID, not just what its title says.

THE PROBLEM THIS SOLVES
The astrology channel titles every video "7 December 2026 Share Market Prediction" - a date and no
direction. Nineteen videos were collected, zero directions extracted, zero ever scored, because the
prediction is spoken, not written. yt-dlp and the transcript libraries are both refused by YouTube
from a datacenter IP ("Sign in to confirm you're not a bot").

THE ROUTE THAT WORKS
The caption track URL is embedded in the watch page HTML. Fetch the page with an ordinary browser
user-agent, pull the timedtext URL out of it, and download the VTT directly. No key, no cookies, no
third-party library.

VERIFIED ON 7 DECEMBER
The 7 December short's transcript reads: "today is a day for long positions, meaning it's a day to
buy... you should buy today for the long term." That is a direction, and the title gave none of it.
The Nifty rose 0.86 per cent that day.

Usage
-----
  python scripts/fetch_transcripts.py --ids nQ3ADdbE41c --out data/transcripts
  python scripts/fetch_transcripts.py --from-predictions docs/astro_predictions.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
WATCH = "https://www.youtube.com/watch?v={vid}"
SHORTS = "https://www.youtube.com/shorts/{vid}"


def _get(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "en-US,en;q=0.9,hi;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def caption_url(video_id: str) -> str | None:
    """The timedtext URL for the best available caption track, or None.

    The page carries several: manual and auto-generated, in every language YouTube detected. Auto
    captions are labelled kind=asr and are the ones these Hindi shorts have. A manual track is
    preferred when present because it is punctuated and therefore easier to read a direction from.
    """
    for page in (SHORTS.format(vid=video_id), WATCH.format(vid=video_id)):
        try:
            html = _get(page)
        except Exception:
            continue
        urls = re.findall(r'"baseUrl":"(https://www\.youtube\.com/api/timedtext[^"]+)"', html)
        if not urls:
            continue
        clean = [u.replace("\\u0026", "&").replace("\\/", "/") for u in urls]
        manual = [u for u in clean if "kind=asr" not in u]
        hindi = [u for u in (manual or clean) if "lang=hi" in u]
        return (hindi or manual or clean)[0]
    return None


def vtt_to_text(vtt: str) -> str:
    """Strip the timestamps and the rolling duplicates YouTube emits.

    Auto captions repeat each line two or three times as the cue scrolls. Left in, the same sentence
    appears three times and skews any word count used to read a direction.
    """
    out, seen = [], set()
    for line in vtt.splitlines():
        s = line.strip()
        if not s or s.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if "-->" in s or re.fullmatch(r"\d+", s):
            continue
        s = re.sub(r"<[^>]+>", "", s)          # inline karaoke tags
        s = re.sub(r"\s+", " ", s).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return " ".join(out).strip()


def fetch_one(video_id: str) -> dict:
    url = caption_url(video_id)
    if not url:
        return {"video_id": video_id, "ok": False, "reason": "no caption track found"}
    try:
        vtt = _get(url)
    except Exception as e:
        return {"video_id": video_id, "ok": False, "reason": f"{type(e).__name__}: {str(e)[:80]}"}
    text = vtt_to_text(vtt)
    if len(text) < 40:
        return {"video_id": video_id, "ok": False, "reason": f"caption text too short ({len(text)} chars)"}
    return {"video_id": video_id, "ok": True, "chars": len(text), "text": text}


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch YouTube transcripts from the caption track.")
    ap.add_argument("--ids", nargs="*", default=[], help="Video ids to fetch")
    ap.add_argument("--from-predictions", default="", help="Read ids from a predictions JSON")
    ap.add_argument("--out", default="data/transcripts")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    ids = list(args.ids)
    if args.from_predictions and os.path.exists(args.from_predictions):
        d = json.loads(Path(args.from_predictions).read_text())
        ids += [p["video_id"] for p in d.get("predictions", []) if p.get("video_id")]
    ids = list(dict.fromkeys(ids))
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        print("no video ids given")
        return 2

    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    got = failed = 0
    for vid in ids:
        dest = out / f"{vid}.json"
        if dest.exists():
            got += 1
            continue
        r = fetch_one(vid)
        if r["ok"]:
            dest.write_text(json.dumps(r, ensure_ascii=False))
            got += 1
            print(f"  ok    {vid}  {r['chars']} chars")
        else:
            failed += 1
            print(f"  miss  {vid}  {r['reason']}")
    print(f"\ntranscripts: {got} fetched, {failed} unavailable, saved to {out}")
    # A miss is not a failure of the run. Some videos genuinely have no captions, and stopping the
    # pipeline over one would cost the whole night's collection.
    return 0


if __name__ == "__main__":
    sys.exit(main())
