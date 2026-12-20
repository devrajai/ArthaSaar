#!/usr/bin/env python3
"""
check_site_freshness.py - site kitne din se purani hai.

KYA HUA. 19 December se 20 December tak, chaar din, arthasaar.vercel.app ek purana build serve karti
rahi. Har deploy fail ho raha tha, par kisi ko pata nahi chala - kyunki koi cheez yeh nahi poochh rahi
thi ki site kitni purani hai. GitHub Actions green tha, pipeline chal raha tha, aur site sthir thi.

YEH SCRIPT. Site se ek marker maangti hai - service worker ka cache name - aur usse compare karti hai
jo repo mein hai. Agar woh purana hai, toh shor machati hai.

CHUPACHAAP FAILURE KA ILAJ SHOR HAI. Yeh script tab fail hoti hai jab site peeche ho, taaki agla din
koi bhi dekhe aur pata chale.

Usage
-----
  python check_site_freshness.py --url https://arthasaar.vercel.app
  python check_site_freshness.py --url ... --max-behind 1
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache",
                                               "User-Agent": "ArthaSaar-freshness-check"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def main() -> int:
    ap = argparse.ArgumentParser(description="Is the live site serving the current build?")
    ap.add_argument("--url", default="https://arthasaar.vercel.app")
    ap.add_argument("--local", default="docs/sw.js")
    ap.add_argument("--max-behind", type=int, default=0,
                    help="how many cache versions the live site may be behind before this fails")
    args = ap.parse_args()

    lp = Path(args.local)
    if not lp.exists():
        print(f"{lp} not found - cannot compare")
        return 1

    want = re.search(r"arthasaar-v(\d+)", lp.read_text(encoding="utf-8"))
    if not want:
        print(f"no cache marker in {lp}")
        return 1
    want_n = int(want.group(1))

    try:
        live_js = fetch(f"{args.url}/sw.js")
    except (urllib.error.URLError, Exception) as e:
        print(f"could not reach {args.url}: {str(e)[:120]}")
        print("A site that cannot be reached is not fresh. Treating as stale.")
        return 1

    got = re.search(r"arthasaar-v(\d+)", live_js)
    if not got:
        print(f"{args.url}/sw.js served no cache marker - the deploy is not ours or is very old")
        return 1
    got_n = int(got.group(1))

    behind = want_n - got_n
    print(f"repo build: v{want_n} | live site: v{got_n} | behind by {behind}")

    if behind > args.max_behind:
        print()
        print(f"STALE. The live site is {behind} build(s) behind the repository.")
        print("Every deploy since then failed. Check the Vercel dashboard's Deployments tab -")
        print("a failure with an empty build log usually means the build never started.")
        return 1

    print("site is current")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
