#!/usr/bin/env python3
"""_pagesrc.py - the page's source, including the scripts it loads from docs/.

WHY THIS EXISTS. docs/index.html used to carry its whole 712 KB application inline, so any
check that grepped the HTML for a function name, a JSON filename or a fetch() call found it.
The app moved to docs/app.js so the browser can cache it - and the moment it did, those
greps matched nothing. check_html_js.py refused the page (correctly), while check_page.py and
check_site.py reported "0 JSON referenced" and passed: a gate that measures nothing and says
OK is the exact failure they were written to catch.

So every checker asks this helper for the text instead of reading the HTML alone. The HTML is
returned with each local <script src> file appended, which is what the browser ends up with.

External URLs are skipped deliberately: a page is not allowed to load third-party scripts
(AGENTS.md rule 2), and a checker must not silently start depending on one if it does.
"""
from __future__ import annotations

import re
from pathlib import Path

SCRIPT_SRC = re.compile(r'<script[^>]*\bsrc\s*=\s*["\']([^"\']+)["\'][^>]*>', re.I)


def local_scripts(html_path: str | Path) -> tuple[str, list[tuple[str, str]]]:
    """(html text, [(src as written, file text), ...]) for same-origin scripts only."""
    p = Path(html_path)
    html = p.read_text(encoding="utf-8", errors="replace")
    found: list[tuple[str, str]] = []
    for src in SCRIPT_SRC.findall(html):
        if src.startswith(("http://", "https://", "//")):
            continue
        f = (p.parent / src.split("?")[0].split("#")[0]).resolve()
        try:
            if f.is_file() and f.parent == p.parent.resolve():
                found.append((src, f.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    return html, found


def page_source(html_path: str | Path) -> str:
    """HTML plus every local script it loads - what the checks should be scanning."""
    html, scripts = local_scripts(html_path)
    if not scripts:
        return html
    return html + "\n" + "\n".join(f"/* ---- {src} ---- */\n{body}" for src, body in scripts)


if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "docs/index.html"
    h, sc = local_scripts(target)
    print(f"{target}: {len(h)} chars of HTML, {len(sc)} local script(s)")
    for src, body in sc:
        print(f"  {src}: {len(body)} chars")
