#!/usr/bin/env python3
"""
smoke_test_site.py - deploy ke baad site ke asli hisse check karo.

KYUN. "The homepage answered 200" deploy ka saboot nahi hai. 19-20 December ko homepage 200 deta raha
- ek purane build se. Aadha site kaam kar raha tha, aadha nahi, aur kisi ko pata nahi chala.

YEH SCRIPT. Chaar cheezein maangti hai jo deploy ke baad hi sach hoti hain:
  1. index.html khulta hai
  2. build stamp woh commit dikhata hai jo deploy hua
  3. sw.js khulta hai
  4. ek data file khulti hai (jo pipeline roz likhti hai)

Usage
-----
  python smoke_test_site.py --url https://arthasaar.vercel.app --commit abc1234
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.error
import urllib.request


def get(url, timeout=20):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache",
                                               "User-Agent": "ArthaSaar-smoke"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)[:100]


def main() -> int:
    ap = argparse.ArgumentParser(description="Does the deployed site actually work?")
    ap.add_argument("--url", required=True)
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA", "")[:7])
    ap.add_argument("--data-file", default="news_feed.json")
    args = ap.parse_args()

    base = args.url.rstrip("/")
    failures = []

    import time
    expected = args.commit.strip()[:7] if args.commit else ""
    code, html = 0, ""
    for attempt in range(6):
        code, html = get(f"{base}/?t={int(time.time())}")
        m0 = re.search(r"<!-- build: ([0-9a-f]{7})", html)
        live0 = m0.group(1) if m0 else None
        if code == 200 and "<html" in html.lower() and (not expected or live0 == expected):
            break
        if attempt < 5:
            time.sleep(5)
    ok = code == 200 and "<html" in html.lower()
    print(f"  {'ok  ' if ok else 'FAIL'}  /                      http {code}")
    if not ok:
        failures.append("/ did not return a page")

    code, _ = get(base + "/sw.js")
    ok = code == 200
    print(f"  {'ok  ' if ok else 'FAIL'}  /sw.js                 http {code}")
    if not ok:
        failures.append("sw.js missing")

    code, body = get(f"{base}/{args.data_file}")
    ok = code == 200 and body.lstrip().startswith("{")
    print(f"  {'ok  ' if ok else 'FAIL'}  /{args.data_file:<22} http {code}")
    if not ok:
        failures.append(f"{args.data_file} missing or not JSON")

    # the build stamp is the only check that says WHICH build is live
    m = re.search(r"<!-- build: ([0-9a-f]{7})", html)
    live = m.group(1) if m else None
    if args.commit:
        expected = args.commit.strip()[:7]
        ok = live == expected
        print(f"  {'ok  ' if ok else 'FAIL'}  build stamp            live {live or 'none'} vs {expected}")
        if not ok:
            failures.append(f"site serves build {live or 'none'}, expected {expected}")
    else:
        print(f"  info  build stamp            live {live or 'none'}")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
