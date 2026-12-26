#!/usr/bin/env python3
"""
check_html_js.py - fail the build if any script in the page does not parse.

WHY THIS EXISTS
A single missing bracket shipped to production and the site rendered a header and nothing else for
hours. The file was valid HTML, the deploy succeeded, and every check I had passed - because none of
them ran the JavaScript.

A syntax error is invisible to grep, to curl, to a file-size check and to the deploy hook. It is only
visible to a parser. This runs one.

WHAT IT CHECKS
Every inline <script> block in docs/index.html, parsed with node. It also checks that the entry
points are still present, because a file can parse and still have lost half its code to a bad edit.

Usage
-----
  python scripts/check_html_js.py            # exits 1 on any failure
  python scripts/check_html_js.py --verbose
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _pagesrc import local_scripts  # noqa: E402

PAGES = ["docs/index.html"]
REQUIRED = ["async function J(", "const SECTIONS", "function renderOverview", "function renderChartWindow", "function route("]


def blocks(html: str) -> list[str]:
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)


def main() -> int:
    verbose = "--verbose" in sys.argv
    failures = 0

    for page in PAGES:
        p = Path(page)
        if not p.exists():
            print(f"MISSING {page}")
            failures += 1
            continue
        html, ext = local_scripts(p)
        bl = blocks(html)
        # The app used to be inline, so "no inline block" meant "the page is empty". It now
        # lives in docs/app.js, so an empty inline list is fine PROVIDED an external script
        # carries the code - and that script gets the same parse treatment below.
        if not bl and not ext:
            print(f"{page}: no script at all, inline or external - the page cannot work")
            failures += 1
            continue

        for i, src in enumerate(bl):
            if not src.strip():
                continue
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(src)
                tmp = f.name
            r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
            if r.returncode != 0:
                failures += 1
                print(f"SYNTAX ERROR in {page}, script block {i}:")
                for line in (r.stderr or "").splitlines()[:6]:
                    print("   " + line)
            elif verbose:
                print(f"  {page} block {i}: parses ({len(src)} chars)")

        # an external app script must parse too - it is now where the page's code lives
        for src, body in ext:
            if not body.strip():
                continue
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(body)
                tmp = f.name
            r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
            if r.returncode != 0:
                failures += 1
                print(f"SYNTAX ERROR in {page} -> {src}:")
                for line in (r.stderr or "").splitlines()[:6]:
                    print("   " + line)
            elif verbose:
                print(f"  {page} {src}: parses ({len(body)} chars)")

        # entry points may now live in the external script, so search everything the page runs
        haystack = html + "\n" + "\n".join(b for _, b in ext)
        for need in REQUIRED:
            if need not in haystack:
                failures += 1
                print(f"MISSING from {page}: {need!r} - the page will not render")

    if failures:
        print(f"\n{failures} problem(s). Refusing to ship a page that cannot run.")
        return 1
    print(f"All pages parse and keep their entry points ({len(PAGES)} checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
