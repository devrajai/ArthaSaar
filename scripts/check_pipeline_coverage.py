#!/usr/bin/env python3
"""
check_pipeline_coverage.py - kaunsi file ka builder pipeline mein hai aur kaunsi ka nahi.

KYUN. Manifest ne 58 files pakadi jo teen din se zyada purani thin, kuch 62 din. Wajah yeh nahi thi ki
builder toota - wajah yeh thi ki builder pipeline mein hai hi nahi. Script maujood hai, chalti nahi, aur
uski file October se wahin padi hai.

Yeh script har docs/*.json ke liye dhoondhti hai kaunsi script use likhti hai, aur check karti hai ki
woh script .github/workflows/pipeline.yml mein hai ya nahi. Teen category nikalti hain:

  wired     builder hai aur pipeline mein hai - theek
  orphan    builder hai par pipeline mein nahi - file kabhi update nahi hogi
  no_builder koi script isse likhti nahi - static file hai, ya kisi aur naam se banti hai

ORPHAN HI ASLI PROBLEM HAI. Woh file page par dikhti hai, purani hai, aur koi use refresh nahi karta.

Usage
-----
  python check_pipeline_coverage.py --docs docs --pipeline .github/workflows/pipeline.yml
  python check_pipeline_coverage.py --orphans-only
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Which published files have a builder, and which run.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--scripts", default="scripts")
    ap.add_argument("--pipeline", default=".github/workflows/pipeline.yml")
    ap.add_argument("--out", default="docs/pipeline_coverage.json")
    ap.add_argument("--orphans-only", action="store_true")
    args = ap.parse_args()

    docs = Path(args.docs)
    scripts_dir = Path(args.scripts)
    pipe = Path(args.pipeline)

    pipeline_text = pipe.read_text(encoding="utf-8") if pipe.exists() else ""

    # A MENTION IS NOT A BUILD. The first version counted any script that named a file, so
    # conditions_screen.json was attributed to vidhi_daily_learn.py because that script READS it, and
    # charges.json to check_data.py for the same reason. That inflated the orphan list with files
    # that were fine and would have sent someone wiring readers into a pipeline.
    #
    # A builder is a script that writes: json.dump / to_json / write_text / open(...,'w') within a
    # short window of the filename.
    WRITE = re.compile(r"json\.dump|to_json|write_text|open\s*\([^)]*['\"]w")
    builders = {}
    for sp in sorted(scripts_dir.glob("*.py")):
        try:
            text = sp.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for m in re.finditer(r"['\"]([a-z0-9_]+\.json)['\"]", text):
            fname = m.group(1)
            # look for a write call in the 400 characters around the mention
            lo, hi = max(0, m.start() - 400), min(len(text), m.end() + 400)
            if WRITE.search(text[lo:hi]):
                builders.setdefault(fname, set()).add(sp.name)

    rows = []
    for f in sorted(docs.glob("*.json")):
        name = f.name
        if name in ("data_manifest.json", "pipeline_coverage.json"):
            continue
        bs = sorted(builders.get(name, []))
        if not bs:
            status = "no_builder"
        elif any(b in pipeline_text for b in bs):
            status = "wired"
        else:
            status = "orphan"
        rows.append({"file": name, "builders": bs, "status": status,
                     "bytes": f.stat().st_size})

    by = {"wired": [], "orphan": [], "no_builder": []}
    for r in rows:
        by[r["status"]].append(r)

    out = {
        "files": len(rows),
        "wired": len(by["wired"]),
        "orphan": len(by["orphan"]),
        "no_builder": len(by["no_builder"]),
        "orphans": [{"file": r["file"], "builder": r["builders"][0], "bytes": r["bytes"]}
                    for r in by["orphan"]],
        "no_builder_list": [r["file"] for r in by["no_builder"]][:80],
        "what": ("Every published JSON, its builder, and whether that builder is in the pipeline. An "
                 "orphan is a file whose script exists but never runs, so the page shows whatever it "
                 "held the last time somebody ran it by hand."),
        "note": ("The fix for an orphan is one of two things and both are honest: wire the builder "
                 "into the pipeline, or delete the file so the page stops showing it. Leaving it is "
                 "the only option that lies."),
    }
    Path(args.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

    print(f"{len(rows)} files | {out['wired']} wired | {out['orphan']} orphan | "
          f"{out['no_builder']} no builder")
    if by["orphan"]:
        print(f"\n{len(by['orphan'])} orphan(s) - builder exists, pipeline never runs it:")
        for r in by["orphan"][:30]:
            print(f"  {r['file']:<36} <- {r['builders'][0]}")
    if not args.orphans_only and by["no_builder"]:
        print(f"\n{len(by['no_builder'])} file(s) with no builder found (static or built elsewhere):")
        for r in by["no_builder"][:12]:
            print(f"  {r['file']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
