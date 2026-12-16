#!/usr/bin/env python3
"""
build_mf_lookup.py - har fund ka apna return, naam se dhoondhne ke liye.

KYA YEH HAI AUR KYA NAHI. Yeh ek LOOKUP hai, leaderboard nahi. Koi fund ka naam likhta hai aur uska
asli return dikhta hai. List kisi tarteeb mein nahi hai - alphabetical hai - kyunki ranked list
"yeh best hai" ka matlab de deti hai, aur uske liye koi test nahi hai.

KYUN NAAM DIKHANA THEEK HAI PAR RANKING NAHI. Ek fund ka apna return ek FACT hai. Woh 1,166 funds
mein se kaun sa sabse achha hai - woh ek CALL hai, aur past winner agla winner nahi hota. Repo ne
survivorship naapa: Nifty se nikle stocks ne nikalne ke baad -15.3% diya.

HAR ROW PAR CATEGORY MEDIAN BHI. Taaki pata rahe ki woh fund apni category mein kahan baithta hai.
16% akela kuch nahi kehta; 16% jab category median 14% ho, kuch kehta hai.

Usage
-----
  python build_mf_lookup.py --nav nav.parquet --rank docs/mf_rank.json --out docs/mf_lookup.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SUSPECT = 35.0
NIFTY5 = 7.50


def main() -> int:
    ap = argparse.ArgumentParser(description="Fund lookup by name.")
    ap.add_argument("--nav", required=True)
    ap.add_argument("--rank", default="docs/mf_rank.json")
    ap.add_argument("--out", default="")
    ap.add_argument("--limit", type=int, default=6000)
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    p = Path(args.nav)
    if not p.exists():
        raise SystemExit(f"{p} nahi mila")

    # category medians, so every row can say where it sits
    med_by_cat = {}
    rp = Path(args.rank)
    if rp.exists():
        try:
            for m in json.loads(rp.read_text()).get("category_medians", []):
                med_by_cat[str(m["category"]).lower()] = m["median_5y"]
        except Exception:
            pass

    def cat_median(cat):
        c = str(cat).lower()
        for k, v in med_by_cat.items():
            if k == c or k in c or c in k:
                return v
        return None

    cols = ["code", "scheme", "category", "date", "nav"]
    rows = []

    def flush(g):
        g = g.dropna(subset=["nav"])
        g = g[g["nav"] > 0]
        if len(g) < 400:
            return
        g = g.sort_values("date")
        dates = pd.to_datetime(g["date"]).to_numpy()
        nav = g["nav"].to_numpy(dtype="float64")
        rec = {"code": int(g["code"].iloc[0]),
               "scheme": re.sub(r"\s+", " ", str(g["scheme"].iloc[0]))[:95],
               "category": str(g["category"].iloc[0])[:50],
               "start": str(pd.Timestamp(dates[0]).date()),
               "end": str(pd.Timestamp(dates[-1]).date())}
        for y in (1, 3, 5, 10):
            target = dates[-1] - np.timedelta64(int(y * 365.25), "D")
            i = np.searchsorted(dates, target)
            if i >= len(dates) or dates[i] > target + np.timedelta64(20, "D"):
                continue
            span = (dates[-1] - dates[i]) / np.timedelta64(1, "D") / 365.25
            if span < y * 0.95 or nav[i] <= 0:
                continue
            c = ((nav[-1] / nav[i]) ** (1 / span) - 1) * 100
            if 0 < c <= SUSPECT:
                rec[f"r{y}y"] = round(c, 2)
        if "r5y" in rec or "r3y" in rec:
            rows.append(rec)

    cur, buf = None, []
    for b in pqmod.ParquetFile(p).iter_batches(batch_size=100_000, columns=cols):
        d = b.to_pandas()
        for code, g in d.groupby("code", sort=False):
            if code != cur:
                if cur is not None:
                    flush(pd.concat(buf, ignore_index=True))
                cur, buf = code, []
            buf.append(g)
    if cur is not None:
        flush(pd.concat(buf, ignore_index=True))

    for r in rows:
        r["cat_median_5y"] = cat_median(r["category"])
        r["vs_cat"] = (round(r["r5y"] - r["cat_median_5y"], 2)
                       if r.get("r5y") is not None and r["cat_median_5y"] is not None else None)

    rows.sort(key=lambda x: x["scheme"].lower())
    rows = rows[: args.limit]
    print(f"funds in the lookup: {len(rows):,}")

    out = {"funds": len(rows), "nifty_5y": NIFTY5,
           "note": ("A lookup, not a ranking. Rows are alphabetical on purpose - any order by return "
                    "would imply a best fund, and the past winner of a category is the outcome least "
                    "likely to repeat. Each row carries its own category median so a number has "
                    "something to sit against. Funds above 35 per cent are dropped as bad NAV points, "
                    "and funds that closed are absent entirely, which flatters every figure here."),
           "rows": rows}
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
        import os
        print(f"wrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
