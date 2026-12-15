#!/usr/bin/env python3
"""
inspect_columns.py - sirf column names dikhao, ek per line, taaki kuch truncate na ho.

KYUN YEH FILE ALAG HAI. parse_membership_tables.py mein inspect_tables() columns ek hi line par
print karta hai, aur phone ke Colab output mein woh line kat jati hai. Isliye maine teen baar column
names ka andaza lagaya aur teen baar galat lagaya.

Yeh file chhoti hai aur sirf ek kaam karti hai: har column apni line par, number ke saath. Iska
output cut nahi ho sakta, aur usse main ek hi baar mein sahi parser likh sakta hoon.

COLAB MEIN
----------
  !wget -q https://raw.githubusercontent.com/devrajai/ArthaSaar/main/scripts/inspect_columns.py -O ic.py
  %run ic.py
  show()

Ya ek cell mein seedha:
  import glob, pandas as pd
  for f in sorted(glob.glob('/content/drive/MyDrive/ArthaSaar/gaps/membership/wiki_table_*.csv')):
      t = pd.read_csv(f, dtype=str)
      print('===', f.split('/')[-1], '|', len(t), 'rows')
      for i, c in enumerate(t.columns, 1):
          print(f'  {i}. {repr(c)}')
      print()
"""

import glob
import os


def show(folder=None, sample_rows=2):
    """Har file ke columns, ek per line, number ke saath."""
    import pandas as pd

    if folder is None:
        folder = "/content/drive/MyDrive/ArthaSaar/gaps/membership"

    files = sorted(glob.glob(os.path.join(folder, "wiki_table_*.csv")))
    print(f"folder: {folder}")
    print(f"files:  {len(files)}\n")
    if not files:
        print("  koi file nahi mili")
        return

    for path in files:
        name = os.path.basename(path)
        try:
            t = pd.read_csv(path, dtype=str)
        except Exception as e:
            print(f"=== {name} | READ FAIL: {str(e)[:50]}")
            print()
            continue

        print(f"=== {name} | {len(t)} rows | {len(t.columns)} columns")
        for i, c in enumerate(t.columns, 1):
            print(f"  {i}. {repr(c)}")
        if len(t) and sample_rows:
            print("  --- sample ---")
            for j in range(min(sample_rows, len(t))):
                print(f"  row {j}:")
                for c in t.columns:
                    v = str(t.iloc[j][c])
                    if v and v != "nan":
                        print(f"     {c!r} = {v[:70]!r}")
        print()


if __name__ == "__main__":
    show()
