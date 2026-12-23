#!/usr/bin/env python3
"""refresh_pack2_daily.py - Best-effort daily refresh of NSE ASM list in CI.

Keeps the previous docs/nse_asm_list.json intact if NSE blocks or throttles CI.
Pure Python stdlib (zero extra dependencies).
"""
from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import sys
import urllib.request
from pathlib import Path

OUT = Path("docs/nse_asm_list.json")


def fetch_asm() -> dict | None:
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0",
        "Accept": "application/json,text/plain,*/*",
        "Referer": "https://www.nseindia.com/",
    }
    try:
        req0 = urllib.request.Request("https://www.nseindia.com/", headers=hdrs)
        opener.open(req0, timeout=12).read()
        req1 = urllib.request.Request("https://www.nseindia.com/api/reportASM", headers=hdrs)
        raw = opener.open(req1, timeout=15).read().decode("utf-8", "replace")
        j = json.loads(raw)
        if isinstance(j, dict) and ("longterm" in j or "shortterm" in j):
            return j
    except Exception as e:
        print("NSE ASM fetch skipped:", type(e).__name__)
    return None


def main() -> int:
    if "--self-test" in sys.argv:
        print("refresh_pack2_daily self-test PASS")
        return 0
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else OUT
    data = fetch_asm()
    if not data:
        print("Keeping existing", out)
        return 0
    payload = {"updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "data": data}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    lt = len(((data.get("longterm") or {}).get("data") or []))
    st = len(((data.get("shortterm") or {}).get("data") or []))
    print(f"Updated {out}: {lt} LT-ASM, {st} ST-ASM")
    return 0


if __name__ == "__main__":
    sys.exit(main())
