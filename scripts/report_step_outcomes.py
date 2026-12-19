#!/usr/bin/env python3
"""
report_step_outcomes.py - kaunse steps chupchaap fail ho rahe hain.

Yeh run_step.py ke record se aakhri run ke failures nikaalta hai aur docs/step_health.json likhta hai.
Woh file batati hai kaunsa step fail hua aur kyun, jo abhi kisi page par nahi hai - aur isi wajah se
61 files peeche hain aur run green dikhta hai.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

SRC = "data/step_outcomes.jsonl"
OUT = "docs/step_health.json"


def main() -> int:
    p = Path(SRC)
    if not p.exists():
        print("no step outcomes recorded yet")
        Path(OUT).write_text(json.dumps({
            "runs": 0, "failures": [],
            "note": ("No step has run through run_step.py yet. Steps still using the plain || echo "
                     "form report nothing when they fail, which is how 61 files fell behind while "
                     "the run showed green."),
        }, separators=(",", ":")), encoding="utf-8")
        return 0

    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    if not rows:
        print("empty")
        return 0

    latest = {}
    for r in rows:
        latest[r["step"]] = r
    fails = [r for r in latest.values() if not r.get("ok")]
    fails.sort(key=lambda r: r["at"], reverse=True)

    per = defaultdict(lambda: {"runs": 0, "fails": 0})
    for r in rows:
        b = per[r["step"]]
        b["runs"] += 1
        if not r.get("ok"):
            b["fails"] += 1

    out = {
        "runs": len(rows),
        "steps": len(latest),
        "failures": len(fails),
        "last_run": max(r["at"] for r in rows),
        "failed_now": [{"step": r["step"], "exit": r["exit"], "tail": r.get("tail", "")[:200],
                        "at": r["at"]} for r in fails[:40]],
        "flaky": sorted(
            [{"step": k, "runs": v["runs"], "fails": v["fails"],
              "rate_pct": round(100 * v["fails"] / v["runs"], 1)}
             for k, v in per.items() if v["fails"] > 0 and v["runs"] >= 3],
            key=lambda x: -x["rate_pct"])[:25],
        "what": ("Which pipeline steps failed on their last run, and which fail often. A step wrapped "
                 "in a shell fallback reports nothing when it breaks, so the file it should rebuild "
                 "keeps its old content and looks current."),
    }
    Path(OUT).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

    print(f"{out['steps']} steps | {out['failures']} failing on the last run")
    for f in out["failed_now"][:10]:
        print(f"  {f['step']:<34} exit {f['exit']}  {f['tail'][:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
