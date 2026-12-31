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


def commit_age_hours(sha, repo, timeout=15):
    """How old is this commit, in hours? None when it cannot be looked up.

    The GitHub API is read-only here and unauthenticated, so it is rate-limited to 60 calls an
    hour - one call a day is nothing. A lookup failure returns None and the caller treats the
    build as stale, which is the safe direction.
    """
    if not sha:
        return None
    import json
    import time as _t
    from datetime import datetime, timezone
    try:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/commits/{sha}",
            headers={"User-Agent": "ArthaSaar-smoke", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        ts = (d.get("commit") or {}).get("committer", {}).get("date")
        if not ts:
            return None
        then = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (_t.time() - then.timestamp()) / 3600.0
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Does the deployed site actually work?")
    ap.add_argument("--url", required=True)
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA", "")[:7])
    ap.add_argument("--data-file", default="news_feed.json")
    ap.add_argument("--max-age-hours", type=float, default=12.0,
                    help="a live build that is not HEAD is still fine if the commit it serves is "
                         "younger than this many hours (the pipeline commits data all day)")
    ap.add_argument("--repo", default="devrajai/ArthaSaar")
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
        if ok:
            print(f"  ok    build stamp            live {live}")
        else:
            # HEAD moved after the deploy - the pipeline commits data many times a day. What
            # matters is the age of the build that IS live, not whether it equals HEAD.
            age = commit_age_hours(live, args.repo)
            if age is not None and age <= args.max_age_hours:
                print(f"  ok    build stamp            live {live}, {age:.1f}h old "
                      f"(HEAD moved on; under the {args.max_age_hours:g}h limit)")
            else:
                why = "age unknown" if age is None else f"{age:.1f}h old"
                print(f"  FAIL  build stamp            live {live or 'none'} vs {expected} ({why})")
                failures.append(f"site serves build {live or 'none'}, expected {expected} ({why})")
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
