#!/usr/bin/env python3
"""
stamp_build.py - index.html mein build ka commit likho.

KYUN. Freshness check abhi sw.js ke cache marker se compare karta hai. Par sw.js ek service worker file
hai - browser usse cache karta hai, aur ek purana cache purana marker dikhata hai. Ek build stamp jo
HTML ke andar ho cache-proof hota hai, kyunki HTML har baar fresh aata hai.

YEH SCRIPT. docs/index.html mein ek comment line likhti hai:

    <!-- build: <commit> <timestamp> -->

Aur pehle se maujood stamp ko replace karti hai, toh file har run par sirf ek line se badalti hai.

Usage
-----
  python stamp_build.py --commit abc1234
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

STAMP = re.compile(r"<!-- build: [^>]*-->")


def main() -> int:
    ap = argparse.ArgumentParser(description="Write the commit into index.html so the page can be checked.")
    ap.add_argument("--file", default="docs/index.html")
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA", "")[:7])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    p = Path(args.file)
    if not p.exists():
        print(f"{p} not found")
        return 1

    commit = (args.commit or "unknown").strip()[:7]
    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"<!-- build: {commit} {when} -->"

    html = p.read_text(encoding="utf-8")
    if STAMP.search(html):
        new = STAMP.sub(line, html, count=1)
    else:
        # after <head> so it is inside the document and before anything that could be deferred
        if "<head>" in html:
            new = html.replace("<head>", "<head>\n" + line, 1)
        else:
            new = line + "\n" + html

    if new == html:
        print(f"stamp already current: {commit}")
        return 0

    if args.dry_run:
        print(f"would write: {line}")
        return 0

    p.write_text(new, encoding="utf-8")
    print(f"stamped {p}: {line}")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
