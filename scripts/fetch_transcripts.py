#!/usr/bin/env python3
"""
fetch_transcripts.py - save what a video actually SAID.

WHY THIS EXISTS
The astrology channel titles every video "7 December 2026 Share Market Prediction" - a date and no
direction. Nineteen videos sat with no direction and nothing could be scored. The call is spoken:

  7 December   "a day to buy, and that too, going long... you should buy today for the long term."
  11 December  "the market will stay around the same as it was on the 10th... not much difference."

Neither appears in the title or the description. This script gets the spoken words.

THREE ROUTES, TRIED IN ORDER, BECAUSE THE FIRST TWO HAVE ALREADY FAILED FROM A DATACENTER IP
  1. youtube_transcript_api   - refused with YouTubeRequestFailed when tested from this sandbox
  2. the caption URL in the watch page - returns an empty body from a datacenter IP
  3. a transcript saved by hand at data/transcripts/<id>.txt - always works, needs a person

GitHub Actions runners are also datacenter IPs, so route 1 and 2 may fail there too. That is why the
script reports per-video status and exits non-zero only when EVERY attempt failed: a red run tells
you YouTube is blocking the runner, which is a different problem from a channel with no captions.

The manual route stays: tactiq.io exports a plain text transcript, and build_astro_predictions.py
reads data/transcripts/<video_id>.txt when it exists.

Usage
-----
  python scripts/fetch_transcripts.py --ids nQ3ADdbE41c x29C3t21PM0
  python scripts/fetch_transcripts.py --from-predictions docs/astro_predictions.json --limit 5
  python scripts/fetch_transcripts.py --config config/channels.json --max-new 10
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
OUT = Path("data/transcripts")


def log(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------------------------
# Route 1: the library
# ---------------------------------------------------------------------------------------------
def via_api(video_id: str) -> dict:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except Exception:
        return {"ok": False, "how": "api", "reason": "youtube_transcript_api not installed"}
    try:
        api = YouTubeTranscriptApi()
        for langs in (["hi"], ["en"], None):
            try:
                t = api.fetch(video_id, **({"languages": langs} if langs else {}))
                text = " ".join(s.text for s in t)
                if len(text) >= 40:
                    return {"ok": True, "how": "api", "text": text, "chars": len(text)}
            except Exception:
                continue
        return {"ok": False, "how": "api", "reason": "no usable caption track"}
    except Exception as e:
        return {"ok": False, "how": "api", "reason": f"{type(e).__name__}: {str(e)[:80]}"}


# ---------------------------------------------------------------------------------------------
# Route 2: the caption URL embedded in the watch page
# ---------------------------------------------------------------------------------------------
def _get(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Language": "en-US,en;q=0.9,hi;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def vtt_to_text(vtt: str) -> str:
    out, seen = [], set()
    for line in vtt.splitlines():
        s = line.strip()
        if not s or s.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if "-->" in s or re.fullmatch(r"\d+", s):
            continue
        s = re.sub(r"<[^>]+>", "", s)
        s = re.sub(r"\s+", " ", s).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return " ".join(out).strip()


def via_caption_url(video_id: str) -> dict:
    for page in (f"https://www.youtube.com/shorts/{video_id}",
                 f"https://www.youtube.com/watch?v={video_id}"):
        try:
            html = _get(page)
        except Exception:
            continue
        urls = re.findall(r'"baseUrl":"(https://www\.youtube\.com/api/timedtext[^"]+)"', html)
        if not urls:
            continue
        u = urls[0].replace("\\u0026", "&").replace("\\/", "/")
        try:
            vtt = _get(u)
        except Exception as e:
            return {"ok": False, "how": "caption_url", "reason": f"{type(e).__name__}: {str(e)[:60]}"}
        text = vtt_to_text(vtt)
        if len(text) >= 40:
            return {"ok": True, "how": "caption_url", "text": text, "chars": len(text)}
        return {"ok": False, "how": "caption_url", "reason": f"caption body empty ({len(vtt)} bytes)"}
    return {"ok": False, "how": "caption_url", "reason": "no caption url in the page"}


# ---------------------------------------------------------------------------------------------
# Route 3: a transcript a person saved
# ---------------------------------------------------------------------------------------------
def via_manual(video_id: str) -> dict:
    p = OUT / f"{video_id}.txt"
    if p.exists():
        text = p.read_text(encoding="utf-8", errors="replace")
        if len(text) >= 40:
            return {"ok": True, "how": "manual", "text": text, "chars": len(text)}
    return {"ok": False, "how": "manual", "reason": "no saved transcript"}


def fetch_one(video_id: str, pause: float = 0.0) -> dict:
    if pause:
        time.sleep(pause)
    attempts = []
    for fn in (via_api, via_caption_url, via_manual):
        r = fn(video_id)
        attempts.append(r)
        if r.get("ok"):
            return {"video_id": video_id, **r, "attempts": attempts}
    return {"video_id": video_id, "ok": False, "reason": attempts[-1].get("reason", "all routes failed"),
            "attempts": attempts}


def main() -> int:
    ap = argparse.ArgumentParser(description="Save YouTube transcripts.")
    ap.add_argument("--ids", nargs="*", default=[])
    ap.add_argument("--from-predictions", default="")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--pause", type=float, default=1.5)
    args = ap.parse_args()

    ids = list(args.ids)
    if args.from_predictions and os.path.exists(args.from_predictions):
        d = json.loads(Path(args.from_predictions).read_text())
        ids += [p["video_id"] for p in d.get("predictions", []) if p.get("video_id")]
    ids = list(dict.fromkeys(ids))
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        log("no video ids given")
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    saved = failed = 0
    manifest = []
    for vid in ids:
        r = fetch_one(vid, pause=args.pause)
        if r.get("ok"):
            (out / f"{vid}.json").write_text(json.dumps(
                {"video_id": vid, "how": r["how"], "chars": r["chars"], "text": r["text"]},
                ensure_ascii=False), encoding="utf-8")
            saved += 1
            log(f"  saved {vid}  {r['chars']} chars via {r['how']}")
        else:
            failed += 1
            log(f"  miss  {vid}  {r.get('reason')}")
        manifest.append({"video_id": vid, "ok": bool(r.get("ok")), "how": r.get("how"),
                         "reason": r.get("reason", "")})

    (out / "manifest.json").write_text(json.dumps(
        {"when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
         "asked": len(ids), "saved": saved, "failed": failed, "items": manifest}, indent=2))

    log(f"\ntranscripts: {saved} saved, {failed} unavailable")
    # Red only when nothing at all worked. One channel with no captions is normal; every request
    # failing means the runner is being refused, and that should not pass quietly.
    if saved == 0 and failed > 0:
        log("EVERY attempt failed. If this repeats, YouTube is refusing the runner's address - "
            "the manual route still works: save the transcript as data/transcripts/<id>.txt")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
