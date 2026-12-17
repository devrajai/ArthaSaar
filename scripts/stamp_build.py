#!/usr/bin/env python3
"""
stamp_build.py - home page par build ki taareekh likhta hai, har deploy par.

KYUN. "Still no change" baar baar aaya, aur purani copy ko failed deploy se alag karna namumkin tha.
Marker add kiya, par woh haath se likha tha - isliye woh khud purana ho gaya: file par 16 December
likha tha jab 17 thi.

Yeh script usse pipeline se jodta hai. Jab bhi docs/index.html badalta hai, taareekh aaj ki ho jati hai,
aur screenshot se turant pata chal jata hai ki browser cache de raha hai ya site purani hai.

Usage
-----
  python stamp_build.py --file docs/index.html
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

PATTERN = re.compile(r"bm\.textContent = 'build [^']*';")


def main() -> int:
    ap = argparse.ArgumentParser(description="Stamp the build date into the home page.")
    ap.add_argument("--file", default="docs/index.html")
    args = ap.parse_args()

    p = Path(args.file)
    if not p.exists():
        print(f"{p} nahi mila")
        return 1

    h = p.read_text(encoding="utf-8")
    if not PATTERN.search(h):
        print("build marker not found - the line was renamed or removed")
        return 1

    now = dt.datetime.now(dt.timezone.utc)
    stamp = f"bm.textContent = 'build {now:%d %b %H:%M} UTC';"
    h2 = PATTERN.sub(stamp, h, count=1)
    if h2 == h:
        print("already stamped for this minute")
        return 0
    p.write_text(h2, encoding="utf-8")
    print(f"stamped: {now:%d %b %H:%M} UTC")
    return 0


if __name__ == "__main__":
    sys.exit(main())
