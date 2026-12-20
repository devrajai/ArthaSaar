#!/usr/bin/env python3
"""
check_vercel_config.py - vercel.json ko deploy se pehle check karo.

KYA HUA. 19 December ko maine vercel.json banayi aur usme do fields daale:

    "buildCommand": null,
    "installCommand": null,

Vercel ke schema mein yeh string lete hain, ya key honi hi nahi chahiye. null dono mein se kuch nahi hai.
Nateeja: har deploy "Cloning completed" ke baad mar gaya, bina kisi log ke, aur chaar din tak site purani
rahi. Vercel ka error code BUILD_CONTAINER_EXITED_WITH_ERROR tha aur log khaali tha - kyunki container
build shuru hone se pehle hi exit ho gaya.

YEH SCRIPT. vercel.json ko padhti hai aur woh cheezein pakadti hai jo deploy ko chupchaap tod deti hain.
Pipeline mein chalti hai, toh galat config commit ho hi nahi sakti bina shor ke.

Usage
-----
  python check_vercel_config.py
  python check_vercel_config.py --file vercel.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Fields that take a string. null is not a string, and Vercel fails before the build starts when it
# finds one - with no log to say so.
STRING_FIELDS = ("buildCommand", "installCommand", "outputDirectory", "devCommand", "publicSource")

# Every field Vercel documents, so a valid file is not flagged. A checker that cries wolf gets
# switched off, and then it catches nothing.
KNOWN = {
    "$schema", "framework", "buildCommand", "installCommand", "devCommand", "outputDirectory",
    "publicSource", "cleanUrls", "trailingSlash", "headers", "redirects", "rewrites", "routes",
    "regions", "functions", "crons", "images", "github", "git", "build", "ignoreCommand",
    "installCommand", "trailingSlash", "redirects", "rewrites", "cleanUrls", "regions",
}


def check(path: Path) -> list[str]:
    problems = []

    if not path.exists():
        return [f"{path} does not exist - Vercel will fall back to zero-config, which is fine, but say so deliberately"]

    try:
        raw = path.read_text(encoding="utf-8")
    except Exception as e:
        return [f"{path} is unreadable: {e}"]

    try:
        d = json.loads(raw)
    except json.JSONDecodeError as e:
        return [f"{path} is not valid JSON: {e}"]

    if not isinstance(d, dict):
        return [f"{path} must be a JSON object, found {type(d).__name__}"]

    for k in STRING_FIELDS:
        if k in d and d[k] is None:
            problems.append(
                f'"{k}": null is invalid - it takes a string, or the key must be absent. '
                f'A null here makes the build exit before it starts, with no logs.')

    for k in d:
        if k not in KNOWN:
            problems.append(f'unknown field "{k}" - Vercel may reject the whole file')

    od = d.get("outputDirectory")
    if od:
        p = Path(od)
        if not p.exists() or not p.is_dir():
            problems.append(f'outputDirectory "{od}" does not exist in the repository')
        elif not (p / "index.html").exists():
            problems.append(f'outputDirectory "{od}" has no index.html - the site would serve nothing')

    if "headers" in d and not isinstance(d["headers"], list):
        problems.append('"headers" must be a list')

    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description="Catch a vercel.json that would break the deploy silently.")
    ap.add_argument("--file", default="vercel.json")
    args = ap.parse_args()

    problems = check(Path(args.file))
    if not problems:
        print(f"{args.file}: OK")
        return 0

    print(f"{args.file}: {len(problems)} problem(s)")
    for p in problems:
        print(f"  - {p}")
    print()
    print("These are the failures Vercel reports with an empty build log, so they are worth")
    print("catching here rather than on the dashboard.")
    return 1


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
