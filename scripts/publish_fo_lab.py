#!/usr/bin/env python3
"""publish_fo_lab.py - put the F&O lab export where the site can actually serve it.

WHY THIS EXISTS

The daily EOD updater writes data/arthasaar_fo_dashboard_data.json. The website is served
from docs/ only - vercel.json sets outputDirectory: docs, and GitHub Pages serves docs/ too -
so a file sitting in data/ is invisible to the page no matter how correct it is. This repo has
already paid for that lesson once: mf.json was generated and committed but never fetched, and
the Mutual Funds tab read "No fund data yet" while the data sat there.

The panel reads docs/arthasaar_fo_dashboard_data.json and renders an honest "not published
yet" card when the file is absent, so this step is safe to run before the updater exists and
safe to run on a day the market was closed.

It copies. It never invents, edits or fills in a number.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

SRC = Path("data/arthasaar_fo_dashboard_data.json")
DST = Path("docs/arthasaar_fo_dashboard_data.json")


def main() -> int:
    if not SRC.exists():
        # Not an error: the updater has not run yet, or has not been added. The site copes.
        print("fo lab: no %s yet - nothing to publish" % SRC)
        return 0

    try:
        payload = json.loads(SRC.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        # A half-written file must not be published. The page would render dashes everywhere
        # and look broken, which is worse than the honest "not published yet" card.
        print("fo lab: %s is not valid JSON (%s) - leaving the published copy alone" % (SRC, e))
        return 1

    if not isinstance(payload, dict) or not payload.get("data_as_of"):
        print("fo lab: %s has no data_as_of - refusing to publish it" % SRC)
        return 1

    DST.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SRC, DST)
    print("fo lab: published %s -> %s (as of %s)" % (SRC, DST, payload.get("data_as_of")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
