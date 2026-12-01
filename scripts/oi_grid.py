#!/usr/bin/env python3
"""oi_grid.py - support/resistance touch classes against forward returns."""
import json, math
from pathlib import Path
import pandas as pd, glob

FILES = sorted(glob.glob("data/fo/contracts/*.parquet"))
if not FILES: raise SystemExit("no option archive")
print(f"archive: {len(FILES)} sessions")

# build per-date, per-strike total OI for NIFTY
by_date = {}
for f in FILES:
    d = pd.read_parquet(f)
    d = d[d["symbol"] == "NIFTY"]
    if d.empty: continue
    date = str(d["date"].iloc[0])
    # nearest expiry only
    d = d[d["expiry"] == d["expiry"].min()]
    agg = d.groupby("strike").agg(ce=("oi", lambda s: s[d.loc[s.index, "type"] == "CE"].sum()),
                                  pe=("oi", lambda s: s[d.loc[s.index, "type"] == "PE"].sum()))
    by_date[date] = agg.to_dict("index")
dates = sorted(by_date)
print(f"dates: {len(dates)}")

# need index closes
H = json.loads(Path("docs/history.json").read_text()) if Path("docs/history.json").exists() else None
if H is None:
    import urllib.request
    u = "https://raw.githubusercontent.com/devrajai/ArthaSaar/main/docs/history.json"
    H = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "M"}), timeout=90).read())
close = {r["d"]: float(r["c"]) for r in H["rows"] if r.get("c")}

rows = []
for i in range(1, len(dates) - 21):
    prev, cur = dates[i - 1], dates[i]
    spot = close.get(cur)
    prev_spot = close.get(prev)
    if not spot or not prev_spot: continue
    chain = by_date[prev]
    puts = {k: v["pe"] for k, v in chain.items() if k < prev_spot}
    calls = {k: v["ce"] for k, v in chain.items() if k > prev_spot}
    if not puts or not calls: continue
    support = max(puts, key=lambda k: puts[k])
    resist = max(calls, key=lambda k: calls[k])
    # touch: close within 0.3% of either level
    for level, kind in ((support, "support"), (resist, "resistance")):
        if not level or abs(spot / level - 1) > 0.003: continue
        # OI change vs previous session on that strike
        now_oi = by_date[cur].get(level, {})
        base_oi = chain.get(level, {})
        key = "pe" if kind == "support" else "ce"
        a, b = base_oi.get(key), now_oi.get(key)
        if not a or not b: continue
        chg = (b / a - 1) * 100
        cls = "stable" if abs(chg) < 5 else ("surge" if chg > 20 else ("collapse" if chg < -20 else "moved"))
        fwd5 = (close[dates[i + 5]] / spot - 1) * 100 if dates[i + 5] in close else None
        fwd1 = (close[dates[i + 1]] / spot - 1) * 100 if dates[i + 1] in close else None
        fwd20 = (close[dates[i + 20]] / spot - 1) * 100 if dates[i + 20] in close else None
        rows.append({"date": cur, "level_type": kind, "oi_class": cls,
                     "oi_chg": round(chg, 1), "fwd1": fwd1, "fwd5": fwd5, "fwd20": fwd20})

print(f"touch events: {len(rows)}")
cells = {}
for r in rows:
    k = f"{r['level_type']} | OI {r['oi_class']}"
    cells.setdefault(k, []).append(r)

out = []
for k, v in sorted(cells.items()):
    f5 = [x["fwd5"] for x in v if x["fwd5"] is not None]
    f20 = [x["fwd20"] for x in v if x["fwd20"] is not None]
    if not f5: continue
    m = sum(f5) / len(f5)
    out.append({"cell": k, "n": len(v),
                "fwd5": round(m, 2), "fwd20": round(sum(f20) / len(f20), 2) if f20 else None,
                "up5": round(sum(1 for x in f5 if x > 0) / len(f5) * 100, 1)})
    print("%-32s n=%-4d fwd5 %+6.2f%%  up %5.1f%%  fwd20 %s" % (
        k, len(v), m, out[-1]["up5"], out[-1]["fwd20"]))

base5 = [x["fwd5"] for x in rows if x["fwd5"] is not None]
payload = {"updated": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "sessions": len(dates), "events": len(rows), "cells": out,
           "baseline5": round(sum(base5) / len(base5), 2) if base5 else None,
           "note": ("Support is the put strike with the most open interest below spot; resistance the "
                    "call strike with the most above. A touch is a close within 0.3% of the level. OI "
                    "class is the change on that strike from the previous session: stable under 5%, "
                    "surge above 20%, collapse below -20%. Levels come from the previous session, so "
                    "nothing uses information that was not known at the time."),
           "caveat": ("One year of data and one market regime. The event counts are small and the "
                      "page should say so beside every cell.")}
Path("docs/oi_grid.json").write_text(json.dumps(payload, separators=(",", ":")))
print("-> docs/oi_grid.json")
