#!/usr/bin/env python3
"""
fetch_kaustubh_transcripts.py - Daily Shorts transcript collector for @kaustubhinvests.

Discovery sources (combined & deduplicated):
  1. Public YouTube Atom RSS feed (zero API key, last 15 uploads)
  2. data/youtube/kaustubhinvests.csv (when populated by youtube-live.yml)
  3. Optional --discover-all (uses yt-dlp --flat-playlist on /shorts to backfill ALL historical Shorts)

Transcript fetching:
  Uses youtube-transcript-api >= 1.0, < 2 (matching scripts/fetch_transcripts.py),
  preferring Hindi ("hi"), then English ("en"), then any available auto-caption track.

Outputs:
  - data/transcripts_kaustubh/<YYYY-MM-DD> - <video_id> - <safe_title>.txt
  - data/yt_manifests/kaustubhinvests.json  (tracks every seen ID so runs are resumable & idempotent)

Usage:
  python3 scripts/fetch_kaustubh_transcripts.py --self-test
  python3 scripts/fetch_kaustubh_transcripts.py --limit 15
  python3 scripts/fetch_kaustubh_transcripts.py --discover-all --limit 40
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CHANNEL_ID = "UCJ_4Y2ksIXrDAJGt56GCX2w"
CHANNEL_HANDLE = "@kaustubhinvests"
RSS_URL = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
SHORTS_URL = f"https://www.youtube.com/{CHANNEL_HANDLE}/shorts"

OUT_DIR = Path("data/transcripts_kaustubh")
MANIFEST = Path("data/yt_manifests/kaustubhinvests.json")
YT_CSV = Path("data/youtube/kaustubhinvests.csv")


def safe_filename(title: str, max_len: int = 72) -> str:
    s = html.unescape(str(title or "untitled"))
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return (s[:max_len].strip(" ._") or "untitled")


def norm_title(title: str) -> str:
    s = html.unescape(str(title or "")).lower()
    s = re.sub(r"#\w+", "", s)
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", s).strip()


def parse_rss_xml(xml_text: str):
    """Parse YouTube Atom feed entries into [{video_id, published, title}]."""
    out = []
    for entry in re.findall(r"<entry>(.*?)</entry>", xml_text, re.S):
        vid = re.findall(r"<yt:videoId>([^<]+)</yt:videoId>", entry)
        pub = re.findall(r"<published>([^<]+)</published>", entry)
        ttl = re.findall(r"<title[^>]*>(.*?)</title>", entry, re.S)
        if not vid:
            continue
        out.append({
            "video_id": vid[0].strip(),
            "published": (pub[0][:10] if pub else "0000-00-00"),
            "title": html.unescape(ttl[0].strip()) if ttl else vid[0].strip(),
            "source": "rss",
        })
    return out


def fetch_rss():
    req = urllib.request.Request(RSS_URL, headers={"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar/1.0)"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return parse_rss_xml(r.read().decode("utf-8", "replace"))


def load_csv_videos():
    if not YT_CSV.exists():
        return []
    out = []
    try:
        with YT_CSV.open("r", encoding="utf-8", errors="replace") as f:
            for row in csv.DictReader(f):
                vid = (row.get("video_id") or row.get("id") or "").strip()
                if not vid:
                    continue
                pub = str(row.get("published") or row.get("published_at") or "0000-00-00")[:10]
                title = (row.get("title") or vid).strip()
                out.append({"video_id": vid, "published": pub, "title": title, "source": "csv"})
    except Exception as e:
        print(f"CSV read skipped: {e}")
    return out


def discover_all_shorts():
    """Use yt-dlp --flat-playlist to list all historical Shorts IDs & titles (no video download)."""
    cmd = ["yt-dlp", "--flat-playlist", "--dump-single-json", "--no-warnings", SHORTS_URL]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not r.stdout.strip():
            print(f"yt-dlp discovery skipped (rc={r.returncode}): {r.stderr[:200]}")
            return []
        data = json.loads(r.stdout)
        out = []
        for e in data.get("entries") or []:
            vid = str(e.get("id") or "").strip()
            if not vid:
                continue
            ud = str(e.get("upload_date") or "")
            pub = f"{ud[:4]}-{ud[4:6]}-{ud[6:8]}" if len(ud) == 8 else "0000-00-00"
            out.append({
                "video_id": vid,
                "published": pub,
                "title": str(e.get("title") or vid).strip(),
                "source": "yt_dlp_shorts",
            })
        print(f"Discovered {len(out)} Shorts via yt-dlp")
        return out
    except FileNotFoundError:
        print("yt-dlp not installed; skipping --discover-all")
        return []
    except Exception as e:
        print(f"yt-dlp discovery error: {e}")
        return []


def load_manifest():
    if MANIFEST.exists():
        try:
            return json.loads(MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"channel": CHANNEL_HANDLE, "channel_id": CHANNEL_ID, "updated": None, "videos": {}}


def save_manifest(m):
    m["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_caption(video_id: str):
    """Fetch transcript using youtube-transcript-api >= 1.0, < 2."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except Exception:
        return {"ok": False, "status": "no_library", "reason": "youtube-transcript-api not installed"}

    api = YouTubeTranscriptApi()
    last_err = "no usable caption track"
    for langs in (["hi"], ["en"], None):
        try:
            fetched = api.fetch(video_id, **({"languages": langs} if langs else {}))
            lines = []
            plain = []
            for seg in fetched:
                txt = re.sub(r"\s+", " ", str(getattr(seg, "text", ""))).strip()
                if not txt:
                    continue
                sec = int(float(getattr(seg, "start", 0.0)))
                lines.append(f"[{sec // 60:02d}:{sec % 60:02d}] {txt}")
                plain.append(txt)
            full_plain = " ".join(plain)
            if len(full_plain) >= 30:
                lang_used = getattr(fetched, "language_code", langs[0] if langs else "auto")
                return {"ok": True, "lang": lang_used, "plain": full_plain, "lines": lines, "chars": len(full_plain)}
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:120]}"
            continue
    status = "no_captions" if "disabled" in last_err.lower() or "not found" in last_err.lower() or "usable" in last_err.lower() else "error"
    return {"ok": False, "status": status, "reason": last_err}


def dedupe_candidates(items):
    """Merge by video_id first (keeping best published date), then skip identical (date, norm_title)."""
    by_id = {}
    for it in items:
        vid = it["video_id"]
        if vid not in by_id or (by_id[vid]["published"] == "0000-00-00" and it["published"] != "0000-00-00"):
            by_id[vid] = it

    out = []
    seen_title_date = set()
    for it in sorted(by_id.values(), key=lambda x: x["published"], reverse=True):
        key = (it["published"], norm_title(it["title"]))
        if it["published"] != "0000-00-00" and key[1] and key in seen_title_date:
            continue
        seen_title_date.add(key)
        out.append(it)
    return out


def self_test() -> int:
    sample_xml = """<feed>
      <entry><yt:videoId>vid1</yt:videoId><published>2026-12-21T08:00:00+00:00</published><title>Ice Make #shorts</title></entry>
      <entry><yt:videoId>vid2</yt:videoId><published>2026-12-21T09:00:00+00:00</published><title>Ice Make #shorts</title></entry>
      <entry><yt:videoId>vid3</yt:videoId><published>2026-12-20T09:00:00+00:00</published><title>Aditya Vision: ₹1L -&gt; ₹3.2Cr</title></entry>
    </feed>"""
    parsed = parse_rss_xml(sample_xml)
    assert len(parsed) == 3
    deduped = dedupe_candidates(parsed)
    assert len(deduped) == 2, f"Expected duplicate title merged, got {len(deduped)}"
    assert safe_filename("A/B:C?D*E") == "A B C D E"
    print("SELF-TEST PASS: RSS parser, duplicate filter & filename sanitizer verified.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Daily Shorts transcript collector for @kaustubhinvests.")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit", type=int, default=20, help="Max new transcripts to fetch per run")
    ap.add_argument("--discover-all", action="store_true", help="Also run yt-dlp on /shorts to backfill older Shorts")
    ap.add_argument("--retry-errors", action="store_true", help="Retry videos previously marked status=error")
    ap.add_argument("--sleep", type=float, default=1.5)
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    manifest = load_manifest()
    vmap = manifest.setdefault("videos", {})

    raw = []
    try:
        rss_items = fetch_rss()
        print(f"RSS fetched: {len(rss_items)} entries")
        raw.extend(rss_items)
    except Exception as e:
        print(f"RSS fetch failed: {e}")

    raw.extend(load_csv_videos())
    if args.discover_all:
        raw.extend(discover_all_shorts())

    candidates = dedupe_candidates(raw)
    print(f"Unique candidates after dedupe: {len(candidates)}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fetched_n = 0
    tried_n = 0
    failed_n = 0

    for item in candidates:
        vid = item["video_id"]
        prev = vmap.get(vid) or {}
        st = prev.get("status")
        if st == "fetched":
            continue
        if st == "no_captions":
            continue
        if st == "error" and not args.retry_errors:
            continue
        if tried_n >= args.limit:
            break

        tried_n += 1
        res = fetch_caption(vid)
        if res["ok"]:
            fname = f"{item['published']} - {vid} - {safe_filename(item['title'])}.txt"
            fpath = OUT_DIR / fname
            content = (
                f"# {item['title']}\n"
                f"# https://www.youtube.com/shorts/{vid}\n"
                f"# published: {item['published']} | channel: {CHANNEL_HANDLE} | lang: {res['lang']}\n\n"
                f"{res['plain']}\n\n"
                + "\n".join(res["lines"])
                + "\n"
            )
            fpath.write_text(content, encoding="utf-8")
            vmap[vid] = {
                "title": item["title"],
                "published": item["published"],
                "status": "fetched",
                "lang": res["lang"],
                "chars": res["chars"],
                "file": str(fpath),
                "fetched_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            fetched_n += 1
            print(f"  OK   {vid} ({res['lang']}, {res['chars']} chars) -> {fname}")
        else:
            failed_n += 1
            vmap[vid] = {
                "title": item["title"],
                "published": item["published"],
                "status": res["status"],
                "reason": res.get("reason", ""),
                "checked_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            print(f"  SKIP {vid} [{res['status']}] {res.get('reason', '')[:90]}")

        if args.sleep > 0:
            time.sleep(args.sleep)

    save_manifest(manifest)
    print(f"Done: tried={tried_n}, fetched={fetched_n}, failed={failed_n}, total_tracked={len(vmap)}")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
