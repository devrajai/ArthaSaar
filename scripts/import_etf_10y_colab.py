#!/usr/bin/env python3
"""
import_etf_10y_colab.py - Drive ke 10-saal ETF files ko repo ke data/etf/ mein daalta hai.

KYUN YEH ZAROORI HAI. Drive par 358 ETF files hain jo 2016 se 10.96 saal cover karti hain. Repo ke
data/etf/ mein 358 files hain jo SIRF 2 SAAL cover karti hain. Dono ki ginti same hai, isliye farq
dikhna mushkil hai - par BANKBEES par: Drive 2,705 rows, repo 494 rows.

DO SCHEMA FARQ
  Drive: date, open, high, low, close, adj_close, volume     - adj_close hai, symbol nahi
  Repo:  date, open, high, low, close, volume, symbol        - symbol hai, adj_close nahi

Yeh script dono reconcile karta hai: symbol column add karta hai (filename se), aur adj_close rakhta
hai kyunki woh split-adjusted hai - aur is repo ne pehle bhi splits par kaam kiya hai.

COLAB MEIN
----------
  from google.colab import drive; drive.mount('/content/drive')
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/import_etf_10y_colab.py -O ie.py
  %run ie.py
  import_etf_10y()
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

DRIVE_ETF = "/content/drive/MyDrive/ArthaSaar/etf_10y"
REPO = "/content/ArthaSaar"


def import_etf_10y(drive_dir=DRIVE_ETF, repo=REPO, push=True, min_rows=200):
    import pandas as pd

    src = Path(drive_dir)
    if not src.exists():
        # the files may sit loose in My Drive rather than in a folder
        alt = Path("/content/drive/MyDrive")
        cands = sorted(alt.glob("*.parquet"))
        if len(cands) > 100:
            src = alt
            print(f"{drive_dir} nahi mila; {len(cands)} parquet files My Drive root mein mili")
        else:
            print(f"{drive_dir} nahi mila aur root mein bhi ETF files nahi")
            return 1

    repo_p = Path(repo)
    if not (repo_p / "docs" / "index.html").exists():
        print(f"{repo} ek ArthaSaar checkout nahi lagta. Clone it first:")
        print('  !git clone --depth 1 https://github.com/devrajai/ArthaSaar.git /content/ArthaSaar')
        return 1

    # PULL FIRST, OR THE COMPARISON IS AGAINST WHATEVER THIS CLONE HAPPENED TO HAVE. The first run
    # reported "upgraded 0, already as good 275" against a clone that had never been refreshed, so it
    # compared fresh Drive files with stale local ones and concluded there was nothing to do.
    for c in (["git", "fetch", "--depth", "1", "origin", "main"],
              ["git", "reset", "--hard", "origin/main"]):
        r = subprocess.run(c, cwd=repo_p, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"  {c[1]} failed, comparing against the local copy: {(r.stderr or r.stdout)[:120]}")
    print(f"repo at: {subprocess.run(['git','rev-parse','--short','HEAD'], cwd=repo_p, capture_output=True, text=True).stdout.strip()}")

    out = repo_p / "data" / "etf"
    out.mkdir(parents=True, exist_ok=True)

    files = sorted(src.glob("*.parquet"))
    print(f"source files: {len(files):,}")

    upgraded = same = skipped = 0
    for f in files:
        sym = f.stem.replace("_NS", "")
        target = out / f"{sym}_NS.parquet"
        try:
            d = pd.read_parquet(f)
            if "date" not in d.columns or "close" not in d.columns:
                skipped += 1
                continue
            if len(d) < min_rows:
                skipped += 1
                continue
            d["date"] = pd.to_datetime(d["date"])
            d = d.dropna(subset=["close"])
            d = d[d["close"] > 0]
            d = d.drop_duplicates("date").sort_values("date")

            # only replace when the new file actually has more history
            if target.exists():
                try:
                    old = pd.read_parquet(target)
                    if len(old) >= len(d):
                        same += 1
                        continue
                except Exception:
                    pass

            d["symbol"] = sym
            cols = [c for c in ("date", "open", "high", "low", "close",
                                "adj_close", "volume", "symbol") if c in d.columns]
            d[cols].to_parquet(target, index=False)
            upgraded += 1
        except Exception:
            skipped += 1

    print(f"upgraded {upgraded:,} | already as good {same:,} | skipped {skipped:,}")

    # NAME THE BIGGEST GAPS, so "0 upgraded" cannot be read as "nothing to do" without evidence
    shown = 0
    for f in files:
        sym = f.stem.replace("_NS", "")
        target = out / f"{sym}_NS.parquet"
        if not target.exists():
            continue
        try:
            old_n = len(pd.read_parquet(target))
            new_n = len(pd.read_parquet(f))
        except Exception:
            continue
        if new_n > old_n and shown < 5:
            print(f"  still short: {sym} repo {old_n:,} vs drive {new_n:,}")
            shown += 1
    if shown:
        print("  These were NOT replaced - the comparison above is why. Re-run after the reset "
              "takes effect, or check that the source path is the 10-year folder.")
    if not upgraded:
        print("nothing to commit")
        return 0

    if not push:
        print("push=False, repo mein likh diya par commit nahi kiya")
        return 0

    env = dict(os.environ)
    cmds = [
        ["git", "add", "-f", "data/etf"],
        ["git", "-c", "user.email=bot@arthasaar", "-c", "user.name=ArthaSaar",
         "commit", "-m",
         f"ETF history from two years to ten, {upgraded} files replaced\n\n"
         f"data/etf held 358 files covering about two years while Drive held 358 covering 10.96. "
         f"Same count, so nothing looked wrong until BANKBEES was opened: 494 rows against 2,705.\n\n"
         f"This replaces the shorter file wherever the longer one exists and leaves the rest alone. "
         f"Files that already had the deeper history are skipped rather than rewritten, so a second "
         f"run commits nothing."],
        ["git", "pull", "--rebase", "-q"],
        ["git", "push", "-q"],
    ]
    for c in cmds:
        r = subprocess.run(c, cwd=repo_p, env=env, capture_output=True, text=True)
        if r.returncode != 0 and "nothing to commit" not in (r.stdout + r.stderr):
            print(f"  {c[1]} failed: {(r.stderr or r.stdout)[:160]}")
            if c[1] == "push":
                return 1
    print("pushed")
    return 0


if __name__ == "__main__":
    print(__doc__)
    sys.exit(0)
