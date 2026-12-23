#!/usr/bin/env python3
"""rename_devai_to_devai.py - "Dev AI" ka naam "Dev AI" karo.

KHATRA JO SABSE PEHLE SAMBHALNA THA. Repo mein do alag cheezein hain jo ek jaise dikhti hain:

  1. VIDHIING  - ek ASLI STOCK hai (Vidhi Specialty Food Ingredients). Uska symbol aur
                 data/stock_history/VIDHIING_NS.parquet, aur 83 CSV/parquet files mein uska
                 data. Isse chhua to stock ka data kharab ho jayega.
  2. Dev AI  - hamara assistant. Iska naam badalna hai.

Tareeka: pehle VIDHIING ko ek placeholder se badal do, phir baaki sab devai ko devai karo,
phir placeholder wapas VIDHIING kar do. Isse stock ka ek byte nahi badalta.

DRY RUN:
    python scripts/rename_devai_to_devai.py --dry-run
ASLI:
    python scripts/rename_devai_to_devai.py
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(".")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
# binary / data files jo text replace ke liye nahi hain
SKIP_EXT = {".parquet", ".gz", ".zip", ".png", ".jpg", ".jpeg", ".webp", ".ico",
            ".woff", ".woff2", ".ttf", ".pdf", ".mp4", ".pyc"}
# stock data - VIDHIING yahan hota hai, isliye poora folder chhod dete hain
SKIP_PATHS = ("data/csv/", "data/nse/", "data/build_artifacts/", "data/stock_history/",
              "data/parquet/", "data/raw/", "data/snapshots/")

# DO CHEEZEIN BACHANI HAIN, EK NAHI:
#   VIDHIING                          - stock ka symbol
#   Vidhi Specialty Food Ingredients  - usi stock ki company ka naam (result_dates.csv aur
#                                       shareholding.json mein). Isse "Dev AI Specialty Food"
#                                       banana data ko jhooth bana dena hoga.
STOCK = "VIDHIING"
COMPANY = "Vidhi Specialty"
PLACEHOLDER = "\u0000KEEPSTOCK\u0000"
PLACEHOLDER2 = "\u0000KEEPCOMPANY\u0000"

# text replacements - order matters, lamba pehle
REPL = [
    ("DEVAI_PERSONA", "DEVAI_PERSONA"),
    ("devaiFab", "devaiFab"),
    ("devai_presets", "devai_presets"),
    ("devai_appreciation", "devai_appreciation"),
    ("devai_live_facts", "devai_live_facts"),
    ("devai_daily_learn", "devai_daily_learn"),
    ("devai_index_daily", "devai_index_daily"),
    ("devai_router", "devai_router"),
    ("devai_rebuild", "devai_rebuild"),
    ("devai_search", "devai_search"),
    ("devai_engine", "devai_engine"),
    ("devai_state", "devai_state"),
    ("devai_extra", "devai_extra"),
    ("devai_bank", "devai_bank"),
    ("Dev AI", "Dev AI"),
    ("Dev AI", "Dev AI"),
    ("devai", "devai"),
    ("DEVAI", "DEVAI"),
]


def wanted(p: Path) -> bool:
    if any(part in SKIP_DIRS for part in p.parts):
        return False
    if p.suffix.lower() in SKIP_EXT:
        return False
    s = str(p).replace("\\", "/")
    if any(x in s for x in SKIP_PATHS):
        return False
    return True


def transform(text: str) -> str:
    """VIDHIING ko bachao, baaki devai ko devai karo."""
    text = text.replace(STOCK, PLACEHOLDER)
    text = text.replace(COMPANY, PLACEHOLDER2)
    for a, b in REPL:
        text = text.replace(a, b)
    text = text.replace(PLACEHOLDER2, COMPANY)
    return text.replace(PLACEHOLDER, STOCK)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    changed, skipped_binary, files_renamed = [], 0, []

    # ---------------------------------------------------------------- 1. text
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = Path(dirpath) / fn
            if not wanted(p):
                continue
            try:
                raw = p.read_bytes()
            except Exception:
                continue
            if b"\x00" in raw[:8000]:
                skipped_binary += 1
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                skipped_binary += 1
                continue
            if "devai" not in text.lower():
                continue
            new = transform(text)
            if new != text:
                n = sum(1 for a, b in REPL if a in text)
                changed.append((str(p), len(text), len(new)))
                if not args.dry_run:
                    p.write_text(new, encoding="utf-8")

    # ---------------------------------------------------------------- 2. file names
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in list(filenames):
            if fn == "rename_devai_to_devai.py":
                continue
            if "devai" not in fn.lower() or STOCK.lower() in fn.lower():
                continue
            src = Path(dirpath) / fn
            newname = transform(fn)
            dst = src.parent / newname
            files_renamed.append((str(src), str(dst)))
            if not args.dry_run:
                src.rename(dst)
        # folder names bhi
        for d in list(dirnames):
            if "devai" in d.lower():
                src = Path(dirpath) / d
                dst = src.parent / transform(d)
                files_renamed.append((str(src), str(dst)))
                if not args.dry_run:
                    src.rename(dst)
                dirnames.remove(d)
                dirnames.append(dst.name)

    print(("DRY RUN - kuch nahi badla\n" if args.dry_run else "") +
          "text files changed: %d" % len(changed))
    for c in changed[:25]:
        print("   ", c[0])
    if len(changed) > 25:
        print("    ... %d more" % (len(changed) - 25))
    print("files/folders renamed: %d" % len(files_renamed))
    for a, b in files_renamed:
        print("   ", a, "->", Path(b).name)
    print("binary skipped: %d" % skipped_binary)

    # ---------------------------------------------------------------- 3. safety check
    if not args.dry_run:
        left = 0
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                if not wanted(p):
                    continue
                try:
                    t = p.read_text(encoding="utf-8")
                except Exception:
                    continue
                # VIDHIING ko chhod kar koi devai bacha?
                if re.search(r"devai(?!ing)", t, re.I):
                    left += 1
                    print("  !! bacha hua:", p)
        print("\nVIDHIING ke alawa bachi files: %d" % left)
        # stock data intact?
        import subprocess
        r = subprocess.run(["grep", "-ril", "VIDHIING", "--exclude-dir=.git", "."],
                           capture_output=True, text=True)
        print("VIDHIING wali files abhi bhi:", len(r.stdout.strip().split("\n")) if r.stdout.strip() else 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
