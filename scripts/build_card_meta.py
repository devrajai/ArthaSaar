#!/usr/bin/env python3
"""build_card_meta.py - card registry: kaun sa card kaun si file par chalta hai.

KYUN. Data health page batata hai kaun si file stale hai. Par wo nahi batata ki "is file ke
stale hone se kaun sa card khaali dikhega". Yeh script app.js se card() calls padh kar woh
rishta nikaalti hai.

Kuch nahi recompute hota - sirf app.js ke card(title, ..., src, expectedHours) calls se
(title, file, hours) ka mapping nikala jata hai. Agar koi card src nahi deta, wo list mein
aata hai taaki pata rahe kaun si file ke bina wo card chalta hai.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
APP = DOCS / "app.js"
OUT = DOCS / "card_meta.json"

CARD_RE = re.compile(r"card\(\s*(['\"])((?:(?!\1)[^\\]|\\.){3,80})\1\s*,", re.S)
SRC_RE = re.compile(r"'([a-z0-9_]+\.json)'\s*,\s*(\d+)")
SRC_ONLY = re.compile(r"'([a-z0-9_]+\.json)'")
J_RE = re.compile(r"\bJ\(\s*['\"]([a-z0-9_]+\.json)['\"]\s*\)")


def main() -> int:
    if not APP.exists():
        print("card_meta: app.js nahi mili")
        return 0
    s = APP.read_text(encoding="utf-8")

    cards = []
    for m in CARD_RE.finditer(s):
        title = m.group(2).replace("\\'", "'").replace('\\"', '"')
        # is card ke call ka tail - agle card tak
        tail = s[m.end(): m.end() + 2600]
        cut = tail.find("card(")
        if cut > 0:
            tail = tail[:cut]
        sm = SRC_RE.search(tail)
        src, hours = (sm.group(1), int(sm.group(2))) if sm else (None, None)
        if src is None:
            # bina hours wala src bhi count karo
            so = SRC_ONLY.search(tail)
            if so:
                src = so.group(1)
        if src is None:
            # Safe fallback: look back within the same function for a single unambiguous J('file.json')
            head = s[max(0, m.start() - 2400): m.start()]
            fn_pos = max(head.rfind("function "), head.rfind("async function "))
            scope = head[fn_pos:] if fn_pos >= 0 else head[-1200:]
            jfiles = sorted(set(J_RE.findall(scope)))
            if len(jfiles) == 1:
                src = jfiles[0]
        cards.append({"title": title[:80], "src": src, "hours": hours})

    # duplicate title ek hi baar
    seen, uniq = set(), []
    for c in cards:
        k = (c["title"], c["src"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(c)

    by_file = {}
    for c in uniq:
        if c["src"]:
            by_file.setdefault(c["src"], []).append(c["title"])

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(uniq),
        "with_src": sum(1 for c in uniq if c["src"]),
        "cards": uniq,
        "by_file": by_file,
        "note": ("app.js ke card() calls se nikala gaya: title, source file, aur expected hours. "
                 "Data health page isse batata hai ki stale file ka asar kis card par padta hai."),
    }
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("card_meta: %d cards, %d with src, %d files, %.0f KB"
          % (len(uniq), payload["with_src"], len(by_file), OUT.stat().st_size / 1024))
    missing = [c["title"] for c in uniq if not c["src"]][:5]
    if missing:
        print("  src ke bina (pehle 5):", missing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
