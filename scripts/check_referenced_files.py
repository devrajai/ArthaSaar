#!/usr/bin/env python3
"""
check_referenced_files.py - page jo file maangti hai, woh maujood hai ya nahi.

PROBLEM JO YEH PAKADTA HAI. Dev AI ka answer bank do files padh raha tha - vix_stats.json aur
pcr_stats.json - jo repository mein hain hi nahi. Woh test fixtures the, aur kisi ne unhe asli naam
samajh liya. Answer bank chalta raha, kyunki code ke paas unke liye fallback tha, aur jawab mein aise
numbers aa rahe the jo kahin se nahi aaye.

Yeh wahi silent success hai jo is hafte paanch baar aaya: kuch fail nahi hota, aur output plausible
lagta hai.

YEH KYA KARTI HAI. docs/index.html mein har J('...json') call dhoondhti hai, aur check karti hai ki woh
file docs/ mein hai ya nahi. Jo missing hon woh list hoti hain.

SIRF JSON. Images aur CSS alag handle hote hain, aur unke liye yeh check shor macha deta.

Usage
-----
  python check_referenced_files.py --html docs/index.html --docs docs
  python check_referenced_files.py --strict
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _pagesrc import page_source  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Every JSON the page asks for, does it exist?")
    ap.add_argument("--html", default="docs/index.html")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="docs/referenced_files.json")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    html = Path(args.html)
    if not html.exists():
        print(f"{html} nahi mila")
        return 1
    text = page_source(html)   # html + every local script it loads

    # every J('name.json') and every fetch of a json
    refs = set(re.findall(r"J\(\s*['\"]([a-z0-9_]+\.json)['\"]", text, re.I))
    refs |= set(re.findall(r"fetch\(\s*['\"]([a-z0-9_]+\.json)['\"]", text, re.I))
    # and the FILES manifest array, which lists what the page preloads
    m = re.search(r"const\s+FILES\s*=\s*\[(.*?)\]", text, re.S)
    if m:
        refs |= set(re.findall(r"['\"]([a-z0-9_]+\.json)['\"]", m.group(1), re.I))

    docs = Path(args.docs)
    # A file published as name.json.gz only is served to the page: fetchGz() asks for the .gz
    # twin first and falls back to the plain path. Counting only the plain .json reported four
    # live files - ban_list, max_pain, pcr_history, stock_oi - as missing, which is the same
    # kind of false alarm this check exists to prevent in the other direction.
    have = {p.name for p in docs.glob("*.json")}
    have_gz = {p.name[:-3] for p in docs.glob("*.json.gz")}
    have |= have_gz
    missing = sorted(r for r in refs if r not in have)
    present = sorted(r for r in refs if r in have)

    out = {
        "referenced": len(refs),
        "present": len(present),
        "missing": len(missing),
        "missing_list": missing,
        "gz_only": sorted(r for r in present if r not in {p.name for p in docs.glob("*.json")}),
        "what": ("Every JSON filename the page asks for, checked against the folder. A missing file "
                 "that the code handles gracefully produces a plausible answer from nothing."),
        "note": ("This check exists because two answer-bank files pointed at test fixtures - "
                 "vix_stats.json and pcr_stats.json - that were never in the repository. The page "
                 "kept working because the fallback path was silent."),
    }
    Path(args.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

    print(f"{len(refs)} JSON references | {len(present)} present | {len(missing)} missing")
    if missing:
        print("\nasked for, not in the folder:")
        for x in missing[:25]:
            print(f"  {x}")
    if args.strict and missing:
        print(f"\nSTRICT: {len(missing)} missing - failing")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
