#!/usr/bin/env python3
"""
membership_wiki_full.py - Nifty 50 ki poori membership history, Wikipedia snapshot se.

KYA MILA. Wikipedia ke Nifty 50 page par ek table hai jisme 71 replacement rows hain, 2005 se 2026
tak, asli dates ke saath:

  Constituent excluded | Constituent included | Date of replacement | Reason | Ref
  Indian Hotels        | Tata Consultancy Svcs| 25 February 2005    | ...    | [17]

Yeh CSV export se bahut behtar hai. CSV mein sirf 18 rows aayi thi kyunki woh partial tha; HTML page
par poori table hai.

KYUN SNAPSHOT. Live Wikipedia page badalta rehta hai, par Wayback ke paas 2004 se 79 snapshots hain.
Sabse recent snapshot lo - usme poora itihaas hota hai, kyunki table historical hai.

SYMBOL KAISE. Usi page par constituent table bhi hai jisme Company name + Symbol dono hain. Usse
naam->symbol map banta hai. Jo companies nikal chuki hain aur us list mein nahi hain, unke liye
delivery parquet ke symbols se fuzzy match hota hai.

Usage
-----
  python membership_wiki_full.py --out docs/membership_full.json
  python membership_wiki_full.py --csv membership_changes_full.csv --snapshot 20261102155302
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

CDX = ("http://web.archive.org/cdx/search/cdx?url=en.wikipedia.org/wiki/Nifty_50"
       "&output=json&filter=statuscode:200&collapse=digest")
SNAP = "http://web.archive.org/web/{ts}id_/https://en.wikipedia.org/wiki/Nifty_50"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar membership archive)"}
UNIVERSE = "universe.json"

# Companies that have left the market entirely - merged, delisted or renamed. universe.json holds
# current listings only, so these are invisible to it, and they are exactly the names a survivorship
# study cares about. Kept short and explicit rather than guessed at.
DELISTED = {
    "jet airways": "JETAIRWAYS",
    "tata tea": "TATATEA",
    "reliance petroleum": "RPL",
    "sterlite industries": "STER",
    "cairn india": "CAIRN",
    "idea cellular": "IDEA",
    "satyam computer services": "SATYAMCOMP",
    "reliance capital": "RELCAPITAL",
    "sesa goa": "SESAGOA",
    "jp associates": "JPASSOCIAT",
    "unitech": "UNITECH",
    "suzlon": "SUZLON",
    "reliance communications": "RCOM",
    "glaxosmithkline pharmaceuticals": "GLAXO",
    "oriental bank of commerce": "ORIENTBANK",
    "shipping corporation of india": "SCI",
    "hdfc": "HDFC",
    "bharti infratel": "INFRATEL",
    "ltimindtree": "LTIM",
    "nestle india": "NESTLEIND",
    "ranbaxy laboratories": "RANBAXY",
    "cairn": "CAIRN",
}

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}


def fetch(url, timeout=90):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    if body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)
        except Exception:
            pass
    return body


def latest_snapshot():
    rows = json.loads(fetch(CDX))
    if len(rows) < 2:
        return None
    return rows[-1][1]


def flatten(cols):
    out = []
    for c in cols:
        if isinstance(c, tuple):
            out.append(str(c[1]) if len(c) > 1 else str(c[0]))
        else:
            out.append(str(c))
    return out


def parse_date(s):
    """'25 February 2005' -> '2005-02-25'. Also handles 'February 2005' and plain years."""
    if not isinstance(s, str):
        return None
    t = s.strip().lower()
    m = re.search(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", t)
    if m:
        d, mon, y = int(m.group(1)), MONTHS.get(m.group(2)), int(m.group(3))
        if mon:
            return f"{y:04d}-{mon:02d}-{d:02d}"
    m = re.search(r"([a-z]+)\s+(\d{4})", t)
    if m and m.group(1) in MONTHS:
        return f"{int(m.group(2)):04d}-{MONTHS[m.group(1)]:02d}-01"
    m = re.search(r"(\d{4})", t)
    if m:
        return f"{m.group(1)}-01-01"
    return None


def norm(x):
    s = str(x).lower()
    for junk in ("limited", "ltd.", "ltd", "and", "&", "the", "co.", "corporation", "corp", "india"):
        s = s.replace(junk, " ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(s.split())


def main() -> int:
    ap = argparse.ArgumentParser(description="Full Nifty 50 history from the Wikipedia page.")
    ap.add_argument("--snapshot", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--csv", default="")
    args = ap.parse_args()

    import pandas as pd

    ts = args.snapshot or latest_snapshot()
    if not ts:
        print("koi snapshot nahi mila")
        return 1
    print(f"snapshot: {ts}")

    html = fetch(SNAP.format(ts=ts)).decode("utf-8", "ignore")
    print(f"page: {len(html):,} chars")
    tables = pd.read_html(io.StringIO(html))
    print(f"tables: {len(tables)}")

    # --- name -> symbol map ----------------------------------------------------------------
    # THE PAGE TABLE HAS ONLY 50 NAMES. Most unresolved companies were not delisted at all -
    # Indian Hotels, Colgate, Tata Chemicals, Dabur and HPCL all still trade. They simply are not
    # current Nifty 50 members, so a map built from the constituent table alone cannot see them.
    # universe.json carries 2,661 current listings, which resolves most of the gap.
    name_map = {}
    members = set()
    if os.path.exists(UNIVERSE):
        try:
            u = json.loads(open(UNIVERSE, encoding="utf-8").read())
            for r in (u.get("rows") or []):
                if r.get("symbol") and r.get("name"):
                    name_map[norm(r["name"])] = r["symbol"].upper()
            print(f"  universe.json: {len(name_map):,} names")
        except Exception as e:
            print(f"  universe.json fail: {str(e)[:40]}")
    for tb in tables:
        cols = flatten(tb.columns)
        low = [c.lower() for c in cols]
        if "company name" in low and "symbol" in low and 40 <= len(tb) <= 60:
            ci, si = low.index("company name"), low.index("symbol")
            for _, r in tb.iterrows():
                nm, sym = r.iloc[ci], r.iloc[si]
                if isinstance(nm, str) and isinstance(sym, str):
                    name_map.setdefault(norm(nm), sym.strip().upper())
                    members.add(sym.strip().upper())
            print(f"  constituents: {len(tb)} rows (added to the map)")
            break

    # --- replacement table ----------------------------------------------------------------
    repl = None
    for tb in tables:
        cols = flatten(tb.columns)
        low = [c.lower() for c in cols]
        if any("excluded" in c for c in low) and any("included" in c for c in low):
            tb = tb.copy()
            tb.columns = cols
            repl = tb
            break

    if repl is None:
        print("replacement table nahi mila")
        return 1

    low = [c.lower() for c in repl.columns]
    out_i = next(i for i, c in enumerate(low) if "excluded" in c)
    in_i = next(i for i, c in enumerate(low) if "included" in c)
    dt_i = next(i for i, c in enumerate(low) if "date" in c)
    rs_i = next((i for i, c in enumerate(low) if "reason" in c), None)

    print(f"  replacements: {len(repl)} rows")

    def resolve(cell):
        if not isinstance(cell, str):
            return None
        k = norm(cell)
        # DELISTED keys must go through the same normalisation, or "cairn india" never matches a
        # cell normalised to "cairn" - norm() strips "india" along with the other legal suffixes.
        dk = norm_key_delisted.get(k)
        if dk:
            return dk
        if k in name_map:
            return name_map[k]
        hits = {v for kk, v in name_map.items() if k and (k in kk or kk in k)}
        if len(hits) == 1:
            return hits.pop()
        # fall back to an uppercase ticker sitting in the cell
        toks = re.findall(r"\b[A-Z][A-Z&\-]{2,11}\b", cell)
        return toks[0] if len(toks) == 1 else None

    norm_key_delisted = {norm(k): v for k, v in DELISTED.items()}
    changes, unresolved = [], []
    for _, r in repl.iterrows():
        d = parse_date(r.iloc[dt_i])
        if not d:
            continue
        for idx, action in ((out_i, "removed"), (in_i, "added")):
            cell = r.iloc[idx]
            sym = resolve(cell)
            rec = {"date": d, "year": int(d[:4]), "action": action,
                   "symbol": sym, "company": str(cell)[:60]}
            if rs_i is not None:
                rec["reason"] = str(r.iloc[rs_i])[:40]
            if sym:
                changes.append(rec)
            else:
                unresolved.append(rec)

    print(f"\nresolved: {len(changes)} | unresolved: {len(unresolved)}")
    if unresolved:
        print("UNRESOLVED (naam map mein nahi):")
        for u in unresolved[:15]:
            print(f"  {u['date']} {u['action']:<8} {u['company']!r}")

    if not changes:
        print("kuch resolve nahi hua")
        return 1

    df = pd.DataFrame(changes).drop_duplicates(["date", "action", "symbol"])
    df = df.sort_values(["date", "action"])
    print(f"\n{len(df)} changes, {df['date'].min()} to {df['date'].max()}")
    print(f"unique removed: {df[df['action']=='removed']['symbol'].nunique()}")
    print()
    print(df.groupby([df["date"].str[:4], "action"]).size().to_string())
    print()
    print(df.head(20).to_string(index=False))

    if args.csv:
        df.to_csv(args.csv, index=False)
        print(f"\nsaved -> {args.csv}")

    out = {
        "snapshot": ts,
        "source": "en.wikipedia.org/wiki/Nifty_50 via Wayback Machine",
        "changes": len(df),
        "unique_removed": int(df[df["action"] == "removed"]["symbol"].nunique()),
        "range": [df["date"].min(), df["date"].max()],
        "unresolved": unresolved,
        "rows": df.to_dict(orient="records"),
        "note": ("Real dates from the page's own replacement table, not inferred from snapshot "
                 "diffs. Companies that left long ago may be missing from the constituent name "
                 "map, so a few are unresolved - they are listed rather than dropped silently."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
