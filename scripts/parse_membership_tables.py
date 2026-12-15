#!/usr/bin/env python3
"""
parse_membership_tables.py - Wikipedia ke saved membership tables se additions/removals nikaalo.

COLAB MEIN KAISE CHALAYEIN
--------------------------
  from google.colab import drive; drive.mount('/content/drive')
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/parse_membership_tables.py -O pmt.py
  %run pmt.py
  inspect_tables()          # PEHLE YEH CHALAO - column names dikhata hai
  parse_all()               # phir yeh

PEHLE VERSION NE KUCH NAHI NIKAALA, AUR WAJAH MAINE KHUD BANAYI THI. Column matching exact naam par
thi ({"added","removed",...}), aur asli Wikipedia tables ke headings us list mein nahi the - toh har
file "no exact added/removed column" keh kar skip ho gayi. 0 changes.

Isliye ab do cheezein hain:

  1. inspect_tables() - har file ke columns, rows, aur pehli 3 rows dikhata hai. Yeh pehle chalao.
     Bina column names jaane parser likhna hi woh galti thi jo pehle hui.

  2. parse_all() - safe matching: column naam mein "add", "remov", "new", "exclu", "drop", "replac"
     ya "delet" hona chahiye. "in" aur "out" se kabhi match nahi karta, kyunki woh "Change in Index"
     aur "Without" ko pakad lete hain.

HAR SKIP KA KARAN COLUMNS KE SAATH PRINT HOTA HAI, alag line par, taaki truncate na ho.

Usage
-----
  inspect_tables()                    # columns dekho
  parse_all()                         # parse karo
  parse_all(force_cols=("Date","Added","Removed"))   # agar tumhe naam pata hain
"""

from __future__ import annotations

import glob
import os
import re

# Safe substrings only. "in" and "out" are deliberately absent - they match "Change in Index" and
# "Without", which is exactly the bug the first draft had.
# "includ" does NOT match "inclusions" - one has a d, the other an s. The stem "inclu" covers
# include, includes, inclusion and inclusions. That single missing letter made a table with an
# Inclusions column parse as removals only.
ADD_HINTS = ("add", "new", "inclu", "entered", "induct")
REM_HINTS = ("remov", "exclu", "drop", "delet", "exit", "replac")
DATE_HINTS = ("date", "year", "effective", "changed", "month", "when")

TOKEN = re.compile(r"\b[A-Z][A-Z&\-]{1,11}\b")

NOT_TICKERS = {
    "NSE", "BSE", "SEBI", "LTD", "LIMITED", "IPO", "FPO", "ADR", "GDR", "IDR", "ETF",
    "NIFTY", "SENSEX", "CNX", "INDEX", "INDIA", "THE", "AND", "FOR", "FROM", "WITH",
    "BANK", "LIFE", "GENERAL", "MUTUAL", "FUND", "CAPITAL", "SERVICES", "INDUSTRIES",
    "TECH", "TECHNOLOGIES", "PHARMA", "AUTO", "STEEL", "POWER", "ENERGY", "FINANCE",
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
    "MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN", "NA", "NAN", "NONE", "TOTAL",
}


def _hits(cols, hints):
    """Columns whose lowercased name contains any hint. Never matches on 'in' or 'out' alone."""
    out = []
    for c in cols:
        low = str(c).strip().lower()
        if any(h in low for h in hints):
            out.append(c)
    return out


def inspect_tables(folder=None, max_rows=3):
    """
    HAR FILE KE COLUMNS DIKHAO. Yeh pehle chalao.

    Pichhli baar parser likhne se pehle maine columns dekhe hi nahi the, aur exact matching ne sab
    kuch skip kar diya. Yeh function wahi galti dobara hone se rokti hai.
    """
    import pandas as pd

    if folder is None:
        folder = "/content/drive/MyDrive/ArthaSaar/gaps/membership"

    files = sorted(glob.glob(os.path.join(folder, "wiki_table_*.csv")))
    print(f"folder: {folder}")
    print(f"files:  {len(files)}\n")
    if not files:
        print("  koi wiki_table_*.csv nahi mili.")
        print("  Pehle collect_index_membership() chalao, ya folder path check karo.")
        return {}

    summary = {}
    for path in files:
        name = os.path.basename(path)
        try:
            t = pd.read_csv(path, dtype=str)
        except Exception as e:
            print(f"{name}: READ FAIL {str(e)[:60]}\n")
            continue
        cols = list(t.columns)
        adds = _hits(cols, ADD_HINTS)
        rems = _hits(cols, REM_HINTS)
        dates = _hits(cols, DATE_HINTS)
        verdict = "USABLE" if (adds or rems) and dates else "not usable"
        summary[name] = {"cols": cols, "adds": adds, "rems": rems, "dates": dates,
                         "rows": len(t), "usable": verdict == "USABLE"}
        print(f"{name}  ({len(t)} rows)  -> {verdict}")
        print(f"   columns: {cols}")
        if adds:
            print(f"   additions column(s): {adds}")
        if rems:
            print(f"   removals column(s):  {rems}")
        if dates:
            print(f"   date column(s):      {dates}")
        if len(t) and max_rows:
            for i, r in t.head(max_rows).iterrows():
                cells = " | ".join(f"{c}={str(r[c])[:28]}" for c in cols[:4])
                print(f"     row {i}: {cells}")
        print()

    usable = sum(1 for v in summary.values() if v["usable"])
    print(f"{usable} of {len(summary)} files usable")
    if usable == 0:
        print("\nKOI FILE USABLE NAHI. Upar ke columns dekho - jo headings dikh rahi hain, unhe")
        print("parse_all(force_cols=(...)) mein daal do, ya mujhe batao main parser adjust karun.")
    return summary


# A "List of replacements" cell holds BOTH sides in one string: "INFY replaced by HDFCBANK".
# Treating the whole cell as additions marks the departing stock as arriving. These phrases split it.
REPLACE_SPLIT = re.compile(
    r"\s+(?:replaced\s+by|replaced\s+with|replaces|replaced|in\s+place\s+of|substituted\s+by|"
    r"replacing|swap(?:ped)?\s+(?:with|for))\s+", re.I)


def split_replacement(cell):
    """
    'INFY replaced by HDFCBANK' -> ('INFY', 'HDFCBANK')  i.e. (out, in)

    Returns None when the cell is not a replacement phrase, so the caller falls back to the normal
    single-side path.
    """
    if not isinstance(cell, str):
        return None
    parts = REPLACE_SPLIT.split(cell, maxsplit=1)
    if len(parts) != 2:
        return None
    return parts[0].strip(), parts[1].strip()


def load_name_map(paths=None):
    """
    Company name -> symbol, docs/universe.json se.

    KYUN ZAROORI HAI: Wikipedia ke change tables COMPANY NAAM likhte hain ("Adani Ports"), ticker
    nahi ("ADANIPORTS"). Ticker regex sirf uppercase pakadta hai, toh "Adani Ports" aur "Wipro" se
    kuch nahi nikalta - aur woh chup-chaap kho jate hain. 2,661 companies ka name-symbol map
    docs/universe.json mein already hai.
    """
    import json as _json
    out = {}
    for pth in (paths or ["docs/universe.json"]):
        if not os.path.exists(pth):
            continue
        try:
            d = _json.loads(open(pth, encoding="utf-8").read())
        except Exception:
            continue
        for r in (d.get("rows") or []):
            sym, nm = r.get("symbol"), r.get("name")
            if sym and nm:
                out[_norm_name(nm)] = sym.upper()
    return out


def _norm_name(x):
    """Lowercase, strip the legal suffixes and punctuation, collapse spaces."""
    s = str(x).lower()
    for junk in ("limited", "ltd.", "ltd", "and", "&", "the", "co.", "corporation", "corp"):
        s = s.replace(junk, " ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(s.split())


def resolve(cell, name_map, universe):
    """
    Ek cell se symbols nikaalo: pehle uppercase tickers, phir company names.

    Returns (symbols, how) - how batata hai kaunsa rasta chala, taaki output check ho sake.
    """
    # MULTI-WORD CELLS ARE COMPANY NAMES, NOT TICKERS. "HDFC Bank" contains the uppercase token
    # "HDFC", which is a real symbol (HDFC Ltd), so the ticker path returned HDFC and lost the
    # BANK. A cell with more than one word is a name, and the name map is asked first.
    words = str(cell).replace(",", " ").split()
    if len(words) > 1 and name_map:
        n = _norm_name(cell)
        if n and n in name_map:
            return [name_map[n]], "name-exact"
        hits = {v for k, v in name_map.items() if n and (n in k or k in n)}
        if len(hits) == 1:
            return [hits.pop()], "name-fuzzy"

    toks = [t for t in TOKEN.findall(cell) if t not in NOT_TICKERS]
    if universe:
        toks = [t for t in toks if t in universe]
    if toks:
        return toks, "ticker"

    if not name_map:
        return [], "no-name-map"

    # whole-cell name match first
    n = _norm_name(cell)
    if not n:
        return [], "empty"
    if n in name_map:
        return [name_map[n]], "name-exact"
    # then substring, but only when it is unambiguous
    hits = {v for k, v in name_map.items() if n and (n in k or k in n)}
    if len(hits) == 1:
        return [hits.pop()], "name-fuzzy"
    if len(hits) > 1:
        return [], f"name-ambiguous({len(hits)})"
    return [], "name-no-match"


def load_universe(paths=None):
    """Asli stock symbols, ticker regex ko control karne ke liye."""
    syms = set()
    for p in (paths or []):
        if not os.path.exists(p):
            continue
        try:
            import pandas as pd
            if p.endswith(".parquet"):
                d = pd.read_parquet(p, columns=["symbol"])
                syms |= set(d["symbol"].astype(str).str.upper().unique())
        except Exception:
            continue
    return syms


def parse_folder(folder, start_year=2019, universe=None, force_cols=None, name_map=None):
    """Ek folder ke wiki_table_*.csv padho. Returns (changes, rejected, skipped)."""
    import pandas as pd

    files = sorted(glob.glob(os.path.join(folder, "wiki_table_*.csv")))
    if not files:
        return [], [], [{"file": "(none)", "reason": f"{folder} mein files nahi mili", "cols": []}]

    changes, rejected, skipped = [], [], []
    universe = universe or set()

    for path in files:
        name = os.path.basename(path)
        try:
            t = pd.read_csv(path, dtype=str)
        except Exception as e:
            skipped.append({"file": name, "reason": f"read fail: {str(e)[:50]}", "cols": []})
            continue
        if t.empty:
            skipped.append({"file": name, "reason": "empty", "cols": list(t.columns)})
            continue

        cols = list(t.columns)
        if force_cols:
            add_cols = [c for c in force_cols if c in cols]
            rem_cols = []
            date_cols = _hits(cols, DATE_HINTS) or [c for c in cols if c in force_cols][:1]
        else:
            add_cols = _hits(cols, ADD_HINTS)
            rem_cols = _hits(cols, REM_HINTS)
            date_cols = _hits(cols, DATE_HINTS)

            # A COLUMN THAT MATCHES BOTH IS A DATE COLUMN. "New addition date" contains "new" and
            # "add", so it was scanned for symbols and every date in it - "30 September 2022" -
            # landed in the rejected list while the real symbol columns went unread. A heading that
            # is also a date heading is a date.
            date_set = set(date_cols)
            add_cols = [c for c in add_cols if c not in date_set]
            rem_cols = [c for c in rem_cols if c not in date_set]

        if not (add_cols or rem_cols):
            skipped.append({"file": name, "reason": "no add/remove column", "cols": cols})
            continue
        if not date_cols:
            skipped.append({"file": name, "reason": "no date column", "cols": cols})
            continue

        for _, r in t.iterrows():
            year = None
            for dc in date_cols:
                v = r.get(dc)
                if isinstance(v, str):
                    m = re.search(r"(19|20)\d{2}", v)
                    if m:
                        year = int(m.group(0))
                        break
            if year is None or year < start_year:
                continue

            # REPLACEMENT CELLS FIRST. In a "List of replacements" column the departing and
            # arriving stocks sit in the same string, so the plain loop below would mark both as
            # added. Split it, and skip that cell in the plain loop.
            handled = set()
            for c in list(add_cols) + list(rem_cols):
                val = r.get(c)
                pair = split_replacement(val)
                if not pair:
                    continue
                out_cell, in_cell = pair
                out_syms, _ = resolve(out_cell, name_map, universe)
                in_syms, _ = resolve(in_cell, name_map, universe)
                for tk in out_syms:
                    changes.append({"year": year, "action": "removed", "symbol": tk,
                                    "source": name, "matched_by": "replacement-out",
                                    "raw": val[:100]})
                for tk in in_syms:
                    changes.append({"year": year, "action": "added", "symbol": tk,
                                    "source": name, "matched_by": "replacement-in",
                                    "raw": val[:100]})
                if not out_syms or not in_syms:
                    rejected.append({"year": year, "token": val[:30],
                                     "why": "replacement half unresolved",
                                     "raw": val[:70]})
                handled.add(c)

            for action, cs in (("added", add_cols), ("removed", rem_cols)):
                for c in cs:
                    if c in handled:
                        continue
                    val = r.get(c)
                    if not isinstance(val, str):
                        continue
                    syms, how = resolve(val, name_map, universe)
                    if not syms:
                        if how != "empty":
                            rejected.append({"year": year, "token": val[:30], "why": how,
                                             "raw": val[:70]})
                        continue
                    for tk in syms:
                        changes.append({"year": year, "action": action, "symbol": tk,
                                        "source": name, "matched_by": how, "raw": val[:100]})

    seen, deduped = set(), []
    for c in changes:
        k = (c["year"], c["action"], c["symbol"])
        if k in seen:
            continue
        seen.add(k)
        deduped.append(c)
    return deduped, rejected, skipped


def parse_all(folder=None, out=None, start_year=2019, force_cols=None, archive_glob=None,
              name_map_paths=None):
    """Sab kuch: padho, validate, save, aur jo reject/skip hua woh poora dikhao."""
    import pandas as pd

    if folder is None:
        folder = "/content/drive/MyDrive/ArthaSaar/gaps/membership"
    if out is None:
        out = os.path.join(folder, f"membership_changes_{start_year}_on.csv")

    if not os.path.isdir(folder):
        print(f"folder nahi mila: {folder}")
        print("  collect_index_membership() chalao pehle.")
        return None

    universe = load_universe(archive_glob or [])
    name_map = load_name_map(name_map_paths or ["docs/universe.json"])
    print(f"folder:   {folder}")
    print(f"universe: {len(universe):,} symbols" +
          ("" if universe else "  (khaali - koi universe filter nahi lagega)"))
    print(f"names:    {len(name_map):,} company names" +
          ("" if name_map else "  (khaali - company names se match nahi hoga)"))

    changes, rejected, skipped = parse_folder(folder, start_year, universe, force_cols, name_map)
    print(f"\nchanges:  {len(changes):,}")
    print(f"rejected: {len(rejected):,}")
    print(f"skipped:  {len(skipped):,} files")

    if skipped:
        print("\nSKIPPED FILES - columns ke saath (ek file, ek line):")
        for s in skipped:
            print(f"  {s['file']}: {s['reason']}")
            if s.get("cols"):
                print(f"      columns = {s['cols']}")

    if rejected:
        print("\nREJECTED TOKENS (top 12):")
        for r in rejected[:12]:
            print(f"  {r['year']} {r['token']:<14} {r['why']:<22} {r['raw'][:45]!r}")

    if not changes:
        print("\nKOI CHANGE NAHI MILA - kuch save nahi kiya.")
        print("  Skipped files ki columns dekho. Agar wahan 'Added'/'Removed' jaisi heading hai par")
        print("  parser ne nahi pakdi, to force_cols se do:")
        print('    parse_all(force_cols=("Date", "Added", "Removed"))')
        print("  Aur agar headings hi nahi hain, to yeh tables change history nahi hain.")
        return None

    df = pd.DataFrame(changes)
    df.to_csv(out, index=False)
    print(f"\nlikha: {out} ({len(df):,} rows)")
    print("\nYEAR x ACTION:")
    print(df.groupby(["year", "action"]).size().to_string())
    print("\nPEHLE 25 ROWS (source ke against check karo):")
    print(df.head(25).to_string(index=False))
    print(f"\nunique symbols: {df['symbol'].nunique():,}")
    print(f"years:          {sorted(df['year'].unique())}")
    return df


if __name__ == "__main__":
    inspect_tables()
