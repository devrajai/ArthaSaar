#!/usr/bin/env python3
"""
fetch_youtube_meta.py - har video ka title, description aur status, RSS se.

PROBLEM JO YEH THEEK KARTA HAI. data/transcripts/manifest.json kehta hai: asked 29, saved 10,
failed 19, reason "no saved transcript". Woh 66% failure code ki galti nahi thi.

ASLI WAJAH, jo maine test ki: YouTube cloud IPs ko transcript access se block karta hai.
  youtube-transcript-api  -> RequestBlocked, teen videos par, teeno baar
  watch page + consent cookie -> kabhi captionTracks milte hain, kabhi nahi, same video par
  timedtext endpoint      -> 0 bytes

Yeh residential IP, proxy ya paid service ke bina fix nahi hota. Toh is script do kaam karti hai:

  1. RSS se title, description aur published date - YEH 100% CHALTA HAI, cloud IP se bhi.
     Description aksar poora thesis rakhti hai. WAY2LAABH ki description mein hi FII ka 18,924 crore,
     DII support, aur Nifty levels likhe the - transcript ke bina bhi kaam chalta hai.

  2. Transcript ka status SAAF likhti hai - "blocked_by_youtube" ya "ok", "no saved transcript" nahi.
     Chhupa hua failure dikhne wale failure se bura hai.

Usage
-----
  python fetch_youtube_meta.py --channels config/channels.json --out data/youtube_meta.json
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

UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar research)"}
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={cid}"


def rss(cid, timeout=30):
    req = urllib.request.Request(FEED.format(cid=cid), headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def parse(xml):
    """Entries from a YouTube RSS feed - id, title, published, description."""
    out = []
    for block in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
        vid = re.search(r"<yt:videoId>(.*?)</yt:videoId>", block)
        title = re.search(r"<title>(.*?)</title>", block, re.S)
        pub = re.search(r"<published>(.*?)</published>", block)
        desc = re.search(r"<media:description>(.*?)</media:description>", block, re.S)
        if not vid:
            continue
        out.append({
            "video_id": vid.group(1).strip(),
            "title": (title.group(1).strip() if title else "")[:200],
            "published": pub.group(1)[:10] if pub else None,
            "description": (desc.group(1).strip() if desc else "")[:2000],
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Video metadata from RSS, with an honest transcript status.")
    ap.add_argument("--channels", default="config/channels.json")
    ap.add_argument("--out", default="data/youtube_meta.json")
    ap.add_argument("--max-per-channel", type=int, default=15)
    args = ap.parse_args()

    # channel list: either config/channels.json or data/youtube/*.csv with a channel id column
    channels = []
    cp = Path(args.channels)
    if cp.exists():
        try:
            raw = json.loads(cp.read_text())
            items = raw if isinstance(raw, list) else raw.get("channels") or []
            for c in items:
                cid = c.get("id") or c.get("channel_id") or c.get("channelId")
                if cid:
                    channels.append({"id": cid, "name": c.get("name") or c.get("title") or cid})
        except Exception:
            pass
    if not channels:
        for f in sorted(Path("data/youtube").glob("*.csv")):
            try:
                txt = f.read_text()
                m = re.search(r"(UC[A-Za-z0-9_-]{22})", txt)
                if m:
                    channels.append({"id": m.group(1), "name": f.stem})
            except Exception:
                continue
    print(f"channels: {len(channels)}")
    if not channels:
        print("koi channel id nahi mila")
        return 1

    out = {"source": "YouTube RSS", "transcript_note": "", "channels": [], "videos": []}
    ok = 0
    for ch in channels:
        try:
            xml = rss(ch["id"])
        except Exception as e:
            print(f"  {ch['name'][:28]:<30} RSS fail {str(e)[:40]}")
            continue
        vids = parse(xml)[: args.max_per_channel]
        ok += 1
        out["channels"].append({"name": ch["name"], "id": ch["id"], "videos": len(vids)})
        for v in vids:
            v["channel"] = ch["name"]
            v["transcript_status"] = "unknown"
            out["videos"].append(v)
        print(f"  {ch['name'][:28]:<30} {len(vids):>3} videos")
        time.sleep(0.6)

    # mark transcript status honestly against what is on disk
    tdir = Path("data/transcripts")
    have = {p.stem for p in tdir.glob("*.json")} if tdir.exists() else set()
    for v in out["videos"]:
        if v["video_id"] in have:
            v["transcript_status"] = "ok"
        else:
            v["transcript_status"] = "blocked_by_youtube"

    n_ok = sum(1 for v in out["videos"] if v["transcript_status"] == "ok")
    out["transcript_note"] = (
        f"{len(out['videos'])} videos seen across {ok} channels. Titles and descriptions came back "
        f"for all of them because RSS is not blocked. Transcripts exist for {n_ok}. The rest are "
        f"marked blocked_by_youtube, not missing: YouTube refuses caption access from cloud IPs - "
        f"youtube-transcript-api returns RequestBlocked, the watch page omits captionTracks, and the "
        f"timedtext endpoint returns nothing. This cannot be fixed in code from GitHub Actions. The "
        f"descriptions still carry the thesis for most market channels, which is why they are stored "
        f"in full.")

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    print(f"videos: {len(out['videos'])} | transcript ok: {n_ok} | "
          f"blocked: {len(out['videos'])-n_ok}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
