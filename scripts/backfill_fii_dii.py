#!/usr/bin/env python3
"""
backfill_fii_dii.py - fill the FII/DII history from a public daily archive.

WHY. NSE's fiidiiTradeReact endpoint returns only the LATEST session, so the site's history
grew one row a day and on 31 December 2026 it held two dates. A question like "did FIIs buy
over 28-30 December?" could not be answered.

WHERE FROM. The Hugging Face dataset tietiy/nse-fii-dii-daily - one CSV per NSE trading day,
copied from NSE's own provisional FII/FPI and DII cash-market release, CC BY 4.0. It starts
2024-01-01 but is not complete: 2024 and 2025 carry a few dozen days each, 2026 most sessions.
It is a public copy of the exchange's numbers, not a different estimate - the 31 December 2026
row matches the one the site fetched from NSE itself, to the paisa.

WHAT IT DOES. Lists the dataset's files, downloads only the dates the published history does
not already hold, and merges them into docs/fii_dii.json. Existing rows are never overwritten:
the exchange's own figure (fetched by the pipeline) wins over a copy of it.

Credit: "tietiy.in" (CC BY 4.0) - kept in the file's note, as the licence asks.
"""
from __future__ import annotations

import csv
import io
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

OUT = "docs/fii_dii.json"
API = "https://huggingface.co/api/datasets/tietiy/nse-fii-dii-daily/tree/main?recursive=true"
RAW = "https://huggingface.co/datasets/tietiy/nse-fii-dii-daily/resolve/main/"
UA = {"User-Agent": "Mozilla/5.0 (ArthaSaar backfill)"}
CREDIT = "History before 2027 backfilled from the Hugging Face dataset tietiy/nse-fii-dii-daily (CC BY 4.0, tietiy.in), a copy of NSE's provisional FII/FPI and DII cash-market release."


def _get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def list_files() -> list[str]:
    t = json.loads(_get(API))
    return [x["path"] for x in t if x.get("type") == "file" and str(x.get("path", "")).endswith(".csv")]


def fetch_day(path: str):
    """Return (date, fii_net, dii_net) from one daily CSV, or None."""
    try:
        text = _get(RAW + path, 25).decode("utf-8", "replace")
        rows = list(csv.DictReader(io.StringIO(text)))
        date, fii, dii = None, None, None
        for r in rows:
            d = (r.get("date") or "")[:10]
            inst = (r.get("institution") or "").upper()
            net = r.get("net_buy_cr")
            if not d or net in (None, ""):
                continue
            date = date or d
            try:
                v = float(net)
            except ValueError:
                continue
            if inst.startswith("FII"):
                fii = v
            elif inst.startswith("DII"):
                dii = v
        if date and (fii is not None or dii is not None):
            return (date, fii, dii)
    except Exception:
        return None
    return None


def main() -> int:
    try:
        cur = json.loads(Path(OUT).read_text(encoding="utf-8"))
    except Exception:
        cur = {"updated": "", "count": 0, "latest": [], "history": [], "note": ""}

    hist = {r["date"]: r for r in (cur.get("history") or []) if r.get("date")}
    have = set(hist)

    try:
        files = list_files()
    except Exception as e:
        print("could not list the dataset:", type(e).__name__, e)
        return 0

    want = []
    for p in files:
        d = Path(p).stem
        if d not in have:
            want.append(p)
    print(f"dataset files {len(files)}, already held {len(have)}, to fetch {len(want)}")

    added = 0
    if want:
        with ThreadPoolExecutor(max_workers=8) as ex:
            for res in ex.map(fetch_day, want):
                if not res:
                    continue
                d, fii, dii = res
                if d in hist:
                    continue
                hist[d] = {"date": d, "fii": round(fii, 2) if fii is not None else None,
                           "dii": round(dii, 2) if dii is not None else None}
                added += 1

    out = dict(cur)
    out["history"] = [hist[k] for k in sorted(hist)]
    out["count"] = len(out["history"])
    out["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if added:
        out["backfilled"] = {"rows_added": added, "credit": CREDIT,
                             "at": out["updated"]}
    else:
        out.setdefault("backfilled", {"rows_added": 0, "credit": CREDIT, "at": out["updated"]})
    out["note"] = ((cur.get("note") or "") +
                   ("" if CREDIT in (cur.get("note") or "") else " " + CREDIT)).strip()
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"fii_dii.json: {out['count']} sessions, {added} added")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
