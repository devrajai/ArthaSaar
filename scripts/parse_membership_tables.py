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


def parse_folder(folder, start_year=2019, universe=None, force_cols=None):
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

            for action, cs in (("added", add_cols), ("removed", rem_cols)):
                for c in cs:
                    val = r.get(c)
                    if not isinstance(val, str):
                        continue
                    for tk in TOKEN.findall(val):
                        if tk in NOT_TICKERS:
                            rejected.append({"year": year, "token": tk, "why": "known non-ticker",
                                             "raw": val[:70]})
                            continue
                        if universe and tk not in universe:
                            rejected.append({"year": year, "token": tk,
                                             "why": "not in stock universe", "raw": val[:70]})
                            continue
                        changes.append({"year": year, "action": action, "symbol": tk,
                                        "source": name, "raw": val[:100]})

    seen, deduped = set(), []
    for c in changes:
        k = (c["year"], c["action"], c["symbol"])
        if k in seen:
            continue
        seen.add(k)
        deduped.append(c)
    return deduped, rejected, skipped


def parse_all(folder=None, out=None, start_year=2019, force_cols=None, archive_glob=None):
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
    print(f"folder:   {folder}")
    print(f"universe: {len(universe):,} symbols" +
          ("" if universe else "  (khaali - koi universe filter nahi lagega)"))

    changes, rejected, skipped = parse_folder(folder, start_year, universe, force_cols)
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
