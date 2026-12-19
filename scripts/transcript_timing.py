#!/usr/bin/env python3
"""
transcript_timing.py - transcript ka call kis session par asar kar sakta tha.

PROBLEM JO YEH HAL KARTA HAI. Ek video jo 4 baje shaam ko aayi, usse agle din se pehle trade nahi kiya
ja sakta. Agar backtest usse usi din ka signal maan le, toh woh look-ahead bias hai - model ko woh
jaankari pehle mil gayi jo asli mein baad mein aayi.

AUR YEH DATA US RULE KO LAGANE KE LIYE KAAFI NAHI HAI. Transcript filenames mein sirf DATE hai, time
nahi. Toh 800+ transcripts ke liye yeh pata hi nahi chalta ki video market band hone se pehle aayi ya
baad mein.

ISLIYE DO CHEEZEIN.

1. JO PURANA HAI, USKE LIYE CONSERVATIVE DEFAULT. Har transcript ko maan lo ki din ke aakhir mein
   aayi. Matlab signal t+1 se lagta hai, t se nahi. Yeh kuch calls ko ek din late kar deta hai, par
   kisi ko early nahi karta - aur late hona bias nahi, sirf kam signal hai.

2. JO AAGE AAYEGA, USKE LIYE ASLI TIME. ScriptHaul ka manifest.json published_at mein poora ISO
   timestamp rakhta hai. Jab woh file maujood ho, woh use hoti hai, default nahi.

TEESRI BAAT JO DATA MEIN DIKHTI HAI AUR CHHUPANI NAHI CHAHIYE: creators apni galat calls delete karte
hain aur titles baad mein badalte hain. Toh jo archive hai woh woh nahi hai jo us din publish hua tha.
Yeh survivorship bias hai transcripts ke andar, aur iska koi fix nahi hai - sirf iska batana.

Usage
-----
  python transcript_timing.py --out docs/transcript_timing.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FOLDERS = [
    "data/transcripts_ipo", "data/transcripts_bhavishya", "data/transcripts_100days",
    "data/transcripts_podcasts", "data/transcripts_moneytalks", "data/transcripts_walkthetalk",
    "data/transcripts_btc",
]

# Market closes at 15:30 IST. A video after that cannot inform that day's session.
CLOSE_IST_HOUR = 15


# Each archive arrived with its own manifest, and the filenames carry the archive's sequence number
# (001, 002), not the YouTube id. Matching on video_id therefore found nothing - the ids in the
# manifest and the numbers in the filenames are two different keys for the same video. channel_index
# is the sequence number, and each folder is matched against its own manifest.
FOLDER_MANIFEST = {
    "data/transcripts_ipo": "ipo",
    "data/transcripts_bhavishya": "bhavishya",
    "data/transcripts_100days": "100days",
    "data/transcripts_podcasts": "podcasts",
    "data/transcripts_moneytalks": "moneytalks",
    "data/transcripts_walkthetalk": "walkthetalk",
    "data/transcripts_btc": "btc",
}


def load_manifest(name):
    """sequence number -> published_at, for one archive."""
    p = Path("data/yt_manifests") / (name + ".json")
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for v in (d.get("videos") or []):
        idx = v.get("channel_index")
        pub = v.get("published_at")
        if idx is not None and pub:
            out[int(idx)] = pub
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="When could each transcript's call have been acted on?")
    ap.add_argument("--out", default="docs/transcript_timing.json")
    args = ap.parse_args()

    rows = []
    with_time = without = 0

    for folder in FOLDERS:
        p = Path(folder)
        if not p.exists():
            continue
        mf = load_manifest(FOLDER_MANIFEST.get(folder, ""))
        for f in sorted(p.glob("*.txt")):
            m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})", f.stem)
            if not m:
                continue
            vid, date = m.group(1), m.group(2)
            pub = mf.get(int(vid))
            if pub:
                with_time += 1
                # published_at is ISO with a Z; keep the date and the hour
                hh = int(pub[11:13]) if len(pub) > 13 else CLOSE_IST_HOUR
                # 15:30 IST is 10:00 UTC
                actionable = date if hh < 10 else None
                rows.append({"video": vid, "date": date, "published_at": pub,
                             "actionable_same_day": bool(actionable),
                             "rule": "real timestamp"})
            else:
                without += 1
                rows.append({"video": vid, "date": date, "published_at": None,
                             "actionable_same_day": False,
                             "rule": "conservative: treated as end of day, acts on t+1"})

    same_day = sum(1 for r in rows if r["actionable_same_day"])
    out = {
        "transcripts": len(rows),
        "with_real_timestamp": with_time,
        "conservative_default": without,
        "rule": ("A transcript is actionable on its own date only when the upload time is known and "
                 "falls before the 15:30 IST close. Everything else is treated as known at end of day "
                 "and acts from the next session."),
        "why_conservative": ("Filenames carry a date and no time, so 800-plus transcripts cannot be "
                             "placed within the session. Treating them as end-of-day delays some "
                             "signals by one session; it never advances one, and late is not bias."),
        "survivorship_in_transcripts": ("Creators delete calls that went wrong and edit titles after "
                                        "the fact, so this archive is not what was published on those "
                                        "days. There is no fix for that from inside the archive, only "
                                        "the statement of it."),
        "actionable_same_day": same_day,
        "rows": rows[:2000],
    }

    Path(args.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"{len(rows)} transcripts | real timestamp {with_time} | conservative default {without}")
    if with_time:
        print(f"published before the 15:30 close, so actionable that day: {same_day} "
              f"({100 * same_day / max(1, with_time):.0f}% of those with a time)")
    if without and not with_time:
        print("\nNo manifest.json found, so every transcript is on the conservative default.")
        print("The ScriptHaul manifest carries published_at with a real time; committing it would")
        print("let the ones before 15:30 IST count on their own day.")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
