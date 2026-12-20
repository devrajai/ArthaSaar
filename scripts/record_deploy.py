#!/usr/bin/env python3
"""
record_deploy.py - jo deploy asli mein laga, usse yaad rakho.

KYUN. Jab ek deploy fail hota hai, sabse pehla sawaal yeh hota hai: aakhri baar kab kuch laga tha, aur
kaunsa commit. 19-20 December ko yeh jawab kisi file mein nahi tha - dashboard mein tha, aur uske liye
har baar login karna padta tha.

YEH SCRIPT. docs/_ops/last-good-deploy.json likhti hai, sirf tab jab site sach mein badli ho. Purani
entries history mein rehti hain, toh "kab se toota hai" ka jawab bhi mil jata hai.

Usage
-----
  python record_deploy.py --url https://arthasaar.vercel.app --commit abc1234
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/_ops/last-good-deploy.json"


def main() -> int:
    ap = argparse.ArgumentParser(description="Record the commit the live site is actually serving.")
    ap.add_argument("--url", required=True)
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA", "")[:7])
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()

    try:
        req = urllib.request.Request(args.url.rstrip("/") + "/",
                                     headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            html = r.read().decode("utf-8", "replace")
    except Exception as e:
        print(f"could not reach {args.url}: {str(e)[:100]}")
        return 1

    m = re.search(r"<!-- build: ([0-9a-f]{7}) ([0-9T:Z-]+)", html)
    if not m:
        print("the live page carries no build stamp - it is serving a build from before stamping")
        return 1
    live_commit, live_at = m.group(1), m.group(2)

    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"history": []}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass

    if args.commit and live_commit != args.commit:
        print(f"live site serves {live_commit}, this commit is {args.commit} - not recording it as good")
        return 1

    entry = {"commit": live_commit, "stamped_at": live_at,
             "url": args.url, "recorded": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    hist = [h for h in data.get("history", []) if h.get("commit") != live_commit]
    hist.append(entry)
    data = {"last_good": entry, "history": hist[-30:]}
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"recorded {live_commit} as the live build at {args.url}")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
