#!/usr/bin/env python3
"""
astro_sector_score.py - score a sector call against whatever this site can actually measure.

Two sources, in order:
  1. a Nifty sector index, where one exists in index_periods.json
  2. otherwise a short list of well-known listed names in that sector, averaged

The second is labelled as representative stocks rather than an index, because that is what it is:
five large names are not the sector, and a sector call can be right about the theme and wrong
about these five.

Usage
-----
  python scripts/astro_sector_score.py --date 2026-12-01
  python scripts/astro_sector_score.py --date 2026-12-01 --send
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
TOKEN = re.sub(r"\s+", "", os.environ.get("TG_TOKEN") or os.environ.get("TELEGRAM") or "")
CHATS = [c.strip() for c in (os.environ.get("TG_CHAT_ID") or "").strip().split(",") if c.strip()]

# sector -> index key, where the site holds one
INDEX = {
    "automobiles": "^CNXAUTO", "auto": "^CNXAUTO",
    "metals": "^CNXMETAL", "metal": "^CNXMETAL",
    "pharmaceuticals": "^CNXPHARMA", "pharma": "^CNXPHARMA",
    "infra": "^CNXINFRA", "infrastructure": "^CNXINFRA",
    "banking": "^NSEBANK", "bank": "^NSEBANK",
    "it": "^CNXIT", "fmcg": "^CNXFMCG", "realty": "^CNXREALTY",
    "energy": "^CNXENERGY", "psu bank": "^CNXPSUBANK",
}

# sector -> representative listed names, for the sectors with no index here
STOCKS = {
    "cement": ["ULTRACEMCO", "SHREECEM", "AMBUJACEM", "ACC", "DALBHARAT", "JKCEMENT"],
    "power": ["NTPC", "POWERGRID", "TATAPOWER", "ADANIPOWER", "JSWENERGY", "NHPC"],
    "capital goods": ["SIEMENS", "ABB", "CUMMINSIND", "BHEL", "LT", "THERMAX"],
    "healthcare": ["SUNPHARMA", "CIPLA", "DRREDDY", "APOLLOHOSP", "DIVISLAB", "LUPIN"],
    "aviation": ["INDIGO", "SPICEJET"],
    "gems and jewelry": ["TITAN", "KALYANKJIL", "THANGAMAYIL", "SENCO", "PCJEWELLER"],
    "leather": ["BATA", "RELAXO", "METROBRAND", "LIBERTYSHO", "KHADIM"],
    "leather and footwear": ["BATA", "RELAXO", "METROBRAND", "LIBERTYSHO", "KHADIM"],
    "media and entertainment": ["ZEEL", "SUNTV", "NETWORK18", "TV18BRDCST", "SAREGAMA", "NAZARA"],
    "media": ["ZEEL", "SUNTV", "NETWORK18", "TV18BRDCST", "SAREGAMA", "NAZARA"],
    "essential oils": [],
}


def jload(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def index_moves(day):
    d = jload("docs/index_periods.json") or {}
    out = {}
    for k, v in (d.get("indices") or {}).items():
        ds, cs = v.get("d") or [], v.get("c") or []
        if day in ds:
            i = ds.index(day)
            if i > 0 and cs[i - 1]:
                out[k] = round((cs[i] / cs[i - 1] - 1) * 100, 2)
    return out


def stock_moves(day):
    """symbol -> percent move on that date, from series.json and stocks.json."""
    st = (jload("docs/stocks.json") or {}).get("stocks") or {}
    se = (jload("docs/series.json") or {}).get("series") or {}
    out = {}
    for sym, rec in st.items():
        base = sym.replace(".NS", "")
        s = se.get(sym) or rec.get("series") or []
        if not s:
            continue
        # series.json holds closes only, so the day's move needs the date from the record
        if rec.get("close") is not None and len(s) >= 2:
            out[base] = None  # filled below only when the record's date matches
    # stocks.json carries one close and a change, for the latest session only. Use it when the
    # date lines up; for any other day read the dated closes in index_periods-style series.
    # data_asof.json nests the date under files, e.g. {"files": {"history.json": {"date": ...}}}.
    # Reading a top-level .date returned None, so the stock fallback never fired and nine sectors
    # were reported as unscorable when the data was there all along.
    asof = jload("docs/data_asof.json") or {}
    dated = asof.get("date")
    if not dated:
        for f in (asof.get("files") or {}).values():
            if isinstance(f, dict) and f.get("date"):
                dated = f["date"]
                break
    if dated == day:
        for sym, rec in st.items():
            if rec.get("chg_pct") is not None:
                out[sym.replace(".NS", "")] = round(float(rec["chg_pct"]), 2)
    if out:
        return {k: v for k, v in out.items() if v is not None}

    # fall back to dated history: docs/long_history.json and docs/series_dated.json if present
    for f in ("docs/series_dated.json", "docs/long_history.json"):
        d = jload(f) or {}
        for key, v in (d.get("series") or d.get("symbols") or {}).items():
            ds = v.get("d") or v.get("dates") or []
            cs = v.get("c") or v.get("close") or []
            if day in ds:
                i = ds.index(day)
                if i > 0 and cs[i - 1]:
                    out[key.replace(".NS", "")] = round((cs[i] / cs[i - 1] - 1) * 100, 2)
    return {k: v for k, v in out.items() if v is not None}


def send(text):
    if not TOKEN or not CHATS:
        print(f"CANNOT SEND - token {'set' if TOKEN else 'MISSING'}, {len(CHATS)} chats")
        return False
    ok = True
    for chat in CHATS:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML",
                                       "disable_web_page_preview": "true"}).encode()
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=25) as r:
                print(f"  -> http {r.status}")
        except Exception as e:
            print(f"  send failed: {type(e).__name__}: {str(e)[:90]}")
            ok = False
    return ok


def score(day):
    bank = jload("docs/astro_claims.json") or {}
    claim = next((c for c in bank.get("claims") or [] if c.get("for_date") == day), None)
    if not claim:
        return None, None
    im, sm = index_moves(day), stock_moves(day)

    rows, right, wrong, unchecked = [], 0, 0, []
    for side in ("positive", "negative"):
        for sec in claim.get(side) or []:
            key = INDEX.get(sec)
            if key and key in im:
                m, src = im[key], "index"
            elif sec in STOCKS and STOCKS[sec]:
                vals = [sm[n] for n in STOCKS[sec] if n in sm]
                if not vals:
                    unchecked.append(sec)
                    continue
                m, src = round(sum(vals) / len(vals), 2), f"{len(vals)} stocks"
            else:
                unchecked.append(sec)
                continue
            actual = "up" if m > 0 else "down"
            want = "up" if side == "positive" else "down"
            ok = actual == want
            right += ok
            wrong += not ok
            rows.append((sec, side, m, src, ok))
    return {"day": day, "claim": claim, "rows": rows, "right": right, "wrong": wrong,
            "unchecked": unchecked}, None


def message(res):
    c = res["claim"]
    L = ["\U0001F4CA <b>Astrology call, " + datetime.fromisoformat(res["day"]).strftime("%d %b %Y")
         + " \u2014 sector by sector</b>", "",
         "<b>Said positive:</b> " + ", ".join(c.get("positive") or []),
         "<b>Said negative:</b> " + ", ".join(c.get("negative") or []), "",
         "<b>What happened</b>"]
    for sec, side, m, src, ok in res["rows"]:
        L.append(f"{sec.title()} \u2014 {m:+.2f}% ({src}), said {side} \u2192 "
                 f"<b>{'RIGHT' if ok else 'WRONG'}</b>")
    L += ["", f"<b>Scored: {res['right']} right, {res['wrong']} wrong</b> of {len(res['rows'])} sectors."]
    if res["unchecked"]:
        L += ["", "Not scored: " + ", ".join(res["unchecked"])
              + " \u2014 no index and no usable stock data for them today."]
    L += ["", "<i>A sector call is scored on direction only: it does not say when, by how much, or "
          "whether the move lasted. Where a sector has no index, a handful of large listed names "
          "stands in for it, and five names are not the sector. The channel's claim, not this "
          "site's view.</i>"]
    return "\n".join(L)


def morning_message(day):
    bank = jload("docs/astro_claims.json") or {}
    c = next((x for x in bank.get("claims") or [] if x.get("for_date") == day), None)
    if not c:
        return None
    L = ["\U0001F52E <b>Astrology call for " + datetime.fromisoformat(day).strftime("%d %b %Y")
         + "</b>", "",
         "<b>Said positive:</b> " + ", ".join(c.get("positive") or []),
         "<b>Said negative:</b> " + ", ".join(c.get("negative") or []), "",
         "This is the channel's claim, not this site's view. We do not give calls.",
         "Tonight you get each sector scored against what actually moved."]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="")
    ap.add_argument("--when", choices=["morning", "evening"], default="evening")
    ap.add_argument("--send", action="store_true")
    args = ap.parse_args()
    day = args.date or datetime.now(IST).date().isoformat()

    if args.when == "morning":
        text = morning_message(day)
        if not text:
            print(f"no claim on file for {day}")
            return 0
        print(text)
        if args.send:
            return 0 if send(text) else 1
        return 0

    res, _ = score(day)
    if not res:
        print(f"no claim on file for {day}")
        return 0
    text = message(res)
    print(text)
    if args.send:
        return 0 if send(text) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
