#!/usr/bin/env python3
"""build_min.py - app.js ko minify karke app.min.js banao.

KYUN. app.js 830 KB hai. Gzip ke baad 238 KB - par 3G par parse karna bhi mehnga hai, aur
purane phone par 830 KB ka JS parse hone mein second lagte hain. Minify karne se:

    raw    830 KB -> 539 KB
    gzip   238 KB -> 168 KB   (30% kam)

Sab kuch nahi bachta, par 3G par 70 KB ka farq asli hai.

SAFETY. Minified file tabhi likhi jaati hai jab esbuild chale AUR output parse ho. Agar kuch
bhi fail ho, purani app.min.js jaisi thi waisi rehti hai - site tootti nahi. index.html mein
onerror fallback bhi hai jo app.js load kar deta hai.

Agar esbuild nahi mila to script chup-chaap 0 par exit karti hai - pipeline nahi tootti.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

DOCS = Path("docs")
SRC = DOCS / "app.js"
OUT = DOCS / "app.min.js"
ESBUILD = Path("node_modules/.bin/esbuild")


def main() -> int:
    if not SRC.exists():
        print("min: app.js nahi mili")
        return 0
    exe = str(ESBUILD) if ESBUILD.exists() else (shutil.which("esbuild") or "")
    if not exe:
        print("min: esbuild nahi mila - app.min.js nahi banayi (site app.js use karegi)")
        return 0

    tmp = DOCS / "app.min.tmp.js"   # .js extension, warna node --check reject karta hai
    try:
        r = subprocess.run([exe, str(SRC), "--minify", "--target=es2019",
                            "--outfile=" + str(tmp), "--log-level=error"],
                           capture_output=True, text=True, timeout=180)
    except Exception as e:  # noqa: BLE001
        print("min: esbuild fail:", e)
        return 0
    if r.returncode != 0 or not tmp.exists():
        print("min: esbuild error:", (r.stderr or "")[:300])
        return 0

    # parse check - minifier ne kuch toda to purani file rakho
    chk = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True)
    if chk.returncode != 0:
        print("min: minified file parse nahi hui, purani rakhi:", (chk.stderr or "")[:200])
        tmp.unlink(missing_ok=True)
        return 0

    before = SRC.stat().st_size
    tmp.replace(OUT)
    after = OUT.stat().st_size
    print("min: app.js %.0f KB -> app.min.js %.0f KB (%.0f%% chhoti)"
          % (before / 1024, after / 1024, (1 - after / before) * 100))
    return 0


if __name__ == "__main__":
    sys.exit(main())
