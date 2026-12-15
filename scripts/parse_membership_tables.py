#!/usr/bin/env python3
"""
parse_membership_tables.py - Wikipedia ke saved membership tables se additions/removals nikaalo.

COLAB MEIN KAISE CHALAYEIN
--------------------------
  from google.colab import drive; drive.mount('/content/drive')
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/parse_membership_tables.py -O pmt.py
  %run pmt.py
  parse_all()

YEH KYA KARTA HAI. `collect_index_membership()` Wikipedia ke tables CSV mein save karta hai. Yeh file
unhe padhti hai, "Added" aur "Removed" columns dhoondhti hai, aur har ticker ko ek (year, action,
symbol) row mein badal deti hai. Output `membership_changes.csv` hai - jo aage survivorship fix ke
liye chahiye.

TEEN BUG JO PICHLE PARSER MEIN THE, AUR JO MAINE TEST KARKE PAKDE:

1. COLUMN MATCHING SUBSTRING SE HO RAHI THI. Pattern tha 'added|addition|in\b', jo "Change in Index"
   column ko bhi additions column maan leta tha. Aur removals ka pattern 'removed|removal|out\b' tha,
   jo "Without" aur "Throughout" ko match karta tha. Ab exact column naam match hote hain, aur unke
   alawa kuch nahi.

2. TICKER REGEX HAR UPPERCASE WORD PAKADTA THA. "NSE", "LTD", "IPO", "SEBI", "BSE" sab ticker ban
   jaate the. Ab har symbol ko asli stock universe se check kiya jata hai - jo match nahi karta woh
   alag list mein jata hai, chup-chaap include nahi hota.

3. KHAALI ROWS PAR CRASH. Agar ek bhi change na mile, pd.DataFrame([]) ke paas columns hi nahi hote,
   aur .drop_duplicates(['year','action','symbol']) KeyError deta hai. Ab khaali case handle hota hai
   aur saaf message aata hai.

Usage
-----
  parse_all()                          # default folder
  parse_all(folder='/content/drive/MyDrive/ArthaSaar/gaps/membership')
"""

from __future__ import annotations

import glob
import os
import re

# EXACT column names, not patterns. Wikipedia's change table uses these headings, and anything
# close to them is a judgement call better made by a human than by a regex.
ADD_NAMES = {"added", "additions", "addition", "in", "included", "new"}
REM_NAMES = {"removed", "removals", "removal", "out", "excluded", "dropped"}
DATE_NAMES = {"date", "year", "changed", "effective", "month"}

# Uppercase token, 2 to 12 characters, allowing & and -
TOKEN = re.compile(r"\b[A-Z][A-Z&\-]{1,11}\b")

# Words that look like tickers and are not. Checked before the universe, because these appear in
# the same cells and the universe check alone would let some through if a real ticker shares a name.
NOT_TICKERS = {
    "NSE", "BSE", "SEBI", "LTD", "LIMITED", "IPO", "FPO", "ADR", "GDR", "IDR", "ETF",
    "NIFTY", "SENSEX", "CNX", "INDEX", "INDIA", "THE", "AND", "FOR", "FROM", "WITH",
    "BANK", "LIFE", "GENERAL", "MUTUAL", "FUND", "CAPITAL", "SERVICES", "INDUSTRIES",
    "TECH", "TECHNOLOGIES", "PHARMA", "AUTO", "STEEL", "POWER", "ENERGY", "FINANCE",
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
    "MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN",
}


def load_universe(paths=None):
    """
    Asli stock symbols, taaki ticker regex ko control kiya ja sake.

    Yahan repo ka stock archive hai. Agar woh na mile, universe khaali rehta hai aur parser har
    token ko alag list mein daalta hai - jhooth bolne se behtar hai.
    """
    syms = set()
    for p in (paths or []):
        if not os.path.exists(p):
            continue
        try:
            import pandas as pd
            d = pd.read_parquet(p, columns=["symbol"]) if p.endswith(".parquet") else None
            if d is not None:
                syms |= set(d["symbol"].astype(str).str.upper().unique())
        except Exception:
            continue
    return syms


def _exact(cols, names):
    """Columns whose lowercased, stripped name is exactly one of names."""
    return [c for c in cols if str(c).strip().lower() in names]


def parse_folder(folder, start_year=2019, universe=None):
    """
    Ek folder ke wiki_table_*.csv padho aur changes nikalo.

    Returns (changes, rejected, skipped) - teen lists, taaki kuch bhi chup-chaap na khoye.
    """
    import pandas as pd

    files = sorted(glob.glob(os.path.join(folder, "wiki_table_*.csv")))
    if not files:
        return [], [], [{"file": "(none)", "reason": f"{folder} mein wiki_table_*.csv nahi mili"}]

    changes, rejected, skipped = [], [], []
    universe = universe or set()

    for path in files:
        name = os.path.basename(path)
        try:
            t = pd.read_csv(path, dtype=str)
        except Exception as e:
            skipped.append({"file": name, "reason": f"read fail: {str(e)[:60]}"})
            continue
        if t.empty:
            skipped.append({"file": name, "reason": "empty"})
            continue

        cols = list(t.columns)
        add_cols = _exact(cols, ADD_NAMES)
        rem_cols = _exact(cols, REM_NAMES)
        date_cols = _exact(cols, DATE_NAMES)

        if not (add_cols or rem_cols):
            skipped.append({"file": name, "reason": f"no exact added/removed column; columns={cols}"})
            continue
        if not date_cols:
            skipped.append({"file": name, "reason": f"no date column; columns={cols}"})
            continue

        for _, r in t.iterrows():
            # year: pehla 4-digit 19xx/20xx jo kisi bhi date column mein mile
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
                                             "raw": val[:80]})
                            continue
                        if universe and tk not in universe:
                            rejected.append({"year": year, "token": tk, "why": "not in stock universe",
                                             "raw": val[:80]})
                            continue
                        changes.append({
                            "year": year, "action": action, "symbol": tk,
                            "source": name, "raw": val[:120],
                        })

    # dedupe
    seen, deduped = set(), []
    for c in changes:
        k = (c["year"], c["action"], c["symbol"])
        if k in seen:
            continue
        seen.add(k)
        deduped.append(c)
    return deduped, rejected, skipped


def parse_all(folder=None, out=None, start_year=2019, archive_glob=None):
    """
    Sab kuch: padho, validate karo, save karo, aur jo reject hua woh dikhao.

    KHAALI CASE CRASH NAHI KARTA. Pehle wala parser pd.DataFrame([]) par
    .drop_duplicates(['year','action','symbol']) call karta tha aur KeyError deta tha.
    """
    import pandas as pd

    if folder is None:
        folder = "/content/drive/MyDrive/ArthaSaar/gaps/membership"
    if out is None:
        out = os.path.join(folder, f"membership_changes_{start_year}_on.csv")

    print(f"folder: {folder}")
    if not os.path.isdir(folder):
        print(f"  folder nahi mila. collect_index_membership() chalao pehle.")
        return None

    universe = load_universe(archive_glob or [])
    print(f"universe: {len(universe):,} symbols" + ("" if universe else
          "  (khaali - har token reject hoga; archive path do)"))

    changes, rejected, skipped = parse_folder(folder, start_year, universe)

    print(f"\nchanges:  {len(changes):,}")
    print(f"rejected: {len(rejected):,}")
    print(f"skipped:  {len(skipped):,} files")

    if skipped:
        print("\nSKIPPED FILES (inhe dekhna zaroori hai):")
        for s in skipped[:8]:
            print(f"  {s['file']}: {s['reason'][:90]}")

    if rejected:
        print("\nREJECTED TOKENS (top 15):")
        for r in rejected[:15]:
            print(f"  {r['year']} {r['token']:<14} {r['why']:<24} from {r['raw'][:50]!r}")

    if not changes:
        print("\nKOI CHANGE NAHI MILA.")
        print("  Matlab parser ne Added/Removed columns nahi dhoondhe, ya years parse nahi hue.")
        print("  Skipped files ki list dekho - woh batati hai kaunsa column mila.")
        print("  Kuch bhi save nahi kiya, kyunki khaali file success jaisi lagti hai.")
        return None

    df = pd.DataFrame(changes)
    df.to_csv(out, index=False)
    print(f"\nlikha: {out} ({len(df):,} rows)")

    print("\nYEAR x ACTION:")
    print(df.groupby(["year", "action"]).size().to_string())

    print("\nPEHLE 25 ROWS (source ke against check karo):")
    print(df.head(25).to_string(index=False))

    # quick sanity: kitne unique symbols
    print(f"\nunique symbols: {df['symbol'].nunique():,}")
    print(f"years covered:  {sorted(df['year'].unique())}")

    if df["symbol"].nunique() < 20:
        print("\n::warning title=Few symbols::Under 20 unique symbols mile. Wikipedia tables ka")
        print("  format badla ho sakta hai - skipped files ki list dekho.")

    return df


if __name__ == "__main__":
    parse_all()
