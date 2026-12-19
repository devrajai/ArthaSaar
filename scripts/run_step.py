#!/usr/bin/env python3
"""
run_step.py - ek pipeline step chalao aur uska nateeja record karo.

PROBLEM. Pipeline ke 200+ steps mein se kai `|| echo "..."` se khatam hote hain. Woh step ko fail hone
par bhi green dikhata hai. Nateeja: build_audit pipeline mein hai, chalta hai, fail hota hai, aur
docs/audit.json November se wahi ka wahi hai - jabki run page green hai.

61 files is waqt apne aas-paas ke files se peeche hain. Kai unme se isi tarah chupchaap fail ho rahe
hain, aur manifest woh dikhata hai par wajah nahi.

YEH KYA KARTA HAI. Step chalao, exit code dekho, aur data/step_outcomes.jsonl mein likho: kaunsa step,
kab, pass ya fail, aur fail hone par aakhri line. Phir exit 0 - pipeline nahi rukta, par record rehta
hai.

KYUN EXIT 0. Ek step fail hone se poora 200-step run rukna nahi chahiye; baaki 199 steps ka kaam
bachana hai. Par chup rehna bhi nahi chahiye. Record likhna dono karta hai.

Usage
-----
  python run_step.py --name "build_audit" -- python scripts/build_audit.py
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import os
import sys
from pathlib import Path

OUT = "data/step_outcomes.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser(description="Run a step and record whether it worked.")
    ap.add_argument("--name", required=True)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    args = ap.parse_args()

    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print("no command given")
        return 1

    started = dt.datetime.now(dt.timezone.utc)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        code = r.returncode
        tail = (r.stderr or r.stdout or "").strip().splitlines()
        tail = tail[-1][:300] if tail else ""
    except subprocess.TimeoutExpired:
        code, tail = 124, "timed out after 1800s"
    except Exception as e:
        code, tail = 1, f"{type(e).__name__}: {str(e)[:200]}"

    rec = {
        "step": args.name,
        "at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seconds": round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 1),
        "exit": code,
        "ok": code == 0,
        "tail": tail if code != 0 else "",
    }
    p = Path(OUT)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, separators=(",", ":")) + "\n")

    if code == 0:
        print(f"[ok]   {args.name}  {rec['seconds']}s")
    else:
        print(f"[FAIL] {args.name}  exit {code}  {tail}")
    return 0      # never stop the pipeline; the record is the point


if __name__ == "__main__":
    # THE WRAPPER THAT ENFORCES THE HARD-EXIT RULE WAS NOT FOLLOWING IT. AGENTS.md asks scripts that
    # pull in pandas, pyarrow or duckdb to end with os._exit, because a normal interpreter shutdown can
    # hang on a background thread after main() has returned - the step then times out with no error,
    # which reads like a slow job rather than a finished one. run_step.py runs those scripts and used
    # sys.exit itself.
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
