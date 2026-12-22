#!/usr/bin/env python3
"""SEBI orders, circulars and press releases (upgraded from combined RSS).

SEBI publishes one combined RSS feed (https://www.sebi.gov.in/sebirss.xml),
but each item's URL path reveals its true bucket:
  - /legal/circulars/        -> circulars
  - /media-and-notifications/press-releases/ -> press_releases
  - /enforcement/            -> orders
No auth, no key, no scraping of protected pages.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

OUT = "docs/sebi.json"
DAYS = 90
FEEDS = [("combined", "https://www.sebi.gov.in/sebirss.xml")]
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar/1.0; +https://github.com/devrajai/ArthaSaar)"}


def fetch(url: str) -> str | None:
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:
        print("  %s -> %s" % (url, type(e).__name__))
        return None


def strip_tags(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse_items(xml: str) -> list[dict]:
    out = []
    for block in re.findall(r"<(?:item|entry)\b[\s\S]*?</(?:item|entry)>", xml, re.I):
        def pick(tag: str) -> str:
            m = re.search(r"<%s[^>]*>([\s\S]*?)</%s>" % (tag, tag), block, re.I)
            if not m:
                return ""
            v = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", m.group(1))
            return strip_tags(v)

        title = pick("title")
        link = pick("link")
        if not link:
            m = re.search(r'<link[^>]*href="([^"]+)"', block, re.I)
            link = m.group(1) if m else ""
        date = pick("pubDate") or pick("updated") or pick("published") or ""
        desc = pick("description") or pick("summary")
        if title:
            out.append({"title": title[:220], "link": link.strip(), "date": date.strip(), "desc": desc[:300]})
    return out


def classify_item(title: str, link: str) -> str:
    u = (link or "").lower()
    t = (title or "").lower()
    if "/circulars/" in u or "circular" in t:
        return "circulars"
    if "/press-releases/" in u or "board meeting" in t or "press release" in t:
        return "press_releases"
    if "/enforcement/" in u or "/orders/" in u or "appeal no." in t or "adjudication order" in t:
        return "orders"
    return "orders"


def topic_tag(title: str) -> str:
    t = (title or "").lower()
    if any(k in t for k in ("f&o", "derivative", "option", "futures", "margin", "clearing")):
        return "F&O / Margin"
    if any(k in t for k in ("mutual fund", "etf", "amc", "nav", "scheme")):
        return "Mutual Funds"
    if any(k in t for k in ("advertisement", "unregistered", "advisory", "finfluencer")):
        return "Advisory / Ads"
    if any(k in t for k in ("ipo", "listing", "disclosure", "sebi (icdr)", "lodr")):
        return "IPO / Listing"
    if any(k in t for k in ("board meeting",)):
        return "Board Meeting"
    if any(k in t for k in ("recovery", "appeal", "adjudication", "inspection")):
        return "Enforcement"
    return "General"


def to_date(s: str) -> datetime | None:
    s = (s or "").strip()
    for fmt in (
        "%d %b, %Y %z", "%d %b %Y %z", "%d %b, %Y %H:%M:%S %z",
        "%d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %z",
        "%d %b %Y", "%d %b, %Y", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d", "%d-%b-%Y",
    ):
        try:
            d = datetime.strptime(s, fmt)
            return d.replace(tzinfo=d.tzinfo or timezone.utc)
        except Exception:
            continue
    return None


def self_test() -> int:
    assert classify_item("Common Ad Code", "https://www.sebi.gov.in/legal/circulars/dec-2026/x.html") == "circulars"
    assert classify_item("Board Meeting", "https://www.sebi.gov.in/media-and-notifications/press-releases/dec-2026/x.html") == "press_releases"
    assert classify_item("Appeal No. 7205", "https://www.sebi.gov.in/enforcement/orders/dec-2026/x.html") == "orders"
    assert topic_tag("Common Advertisement Code") == "Advisory / Ads"
    assert topic_tag("Key decisions taken in SEBI Board Meeting") == "Board Meeting"
    print("fetch_sebi self-test PASS")
    return 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    out_path = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else OUT
    cutoff = datetime.now(timezone.utc) - timedelta(days=DAYS)
    result = {"orders": [], "circulars": [], "press_releases": [], "topics": {}, "note": ""}
    seen: set[str] = set()
    got_any = False

    for _, url in FEEDS:
        xml = fetch(url)
        if not xml:
            continue
        got_any = True
        items = parse_items(xml)
        print("  %s: %d items" % (url.rsplit("/", 1)[-1], len(items)))
        for it in items:
            d = to_date(it["date"])
            if d and d < cutoff:
                continue
            key = it["title"].lower()[:80]
            if key in seen:
                continue
            seen.add(key)
            bucket = classify_item(it["title"], it["link"])
            tag = topic_tag(it["title"])
            ds = d.strftime("%Y-%m-%d") if d else (it["date"] or "")[:10]
            result[bucket].append([ds, it["title"], it["link"], tag])
            result["topics"][tag] = result["topics"].get(tag, 0) + 1

    def sortr(rows: list) -> list:
        return sorted(rows, key=lambda r: r[0] or "", reverse=True)

    for k in ("orders", "circulars", "press_releases"):
        result[k] = sortr(result[k])[:400]
    result["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    result["count"] = len(result["orders"]) + len(result["circulars"]) + len(result["press_releases"])
    if not got_any:
        result["note"] = "SEBI's RSS feed was unreachable from this network; nothing fabricated."
    elif not result["count"]:
        result["note"] = "SEBI's feed responded but carried no items in the last %d days." % DAYS
    else:
        result["note"] = (
            "Parsed from SEBI's official combined RSS feed (sebirss.xml) and classified by URL path "
            "into Circulars, Press Releases, and Enforcement Orders."
        )

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False)
    print(
        "sebi: %d circulars, %d press_releases, %d orders -> %s"
        % (len(result["circulars"]), len(result["press_releases"]), len(result["orders"]), out_path)
    )
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
