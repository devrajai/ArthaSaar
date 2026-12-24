#!/usr/bin/env python3
"""build_rolling.py - Rolling-return consistency matrix.

KYUN. mf.json mein sirf trailing returns hain (1Y, 3Y, 5Y). Woh ek window ka number hai, aur
window badalne par jawab badal jata hai. "Kya yeh fund har 3-saal ke window mein Nifty se
behtar raha?" - yeh sawaal trailing return nahi bata sakta, rolling returns batate hain.

DATA. data/mf/nav_direct_growth.parquet - 47,73,847 rows, 4,590 schemes, 2006 se 2026.
Benchmark: Nifty 50, docs/charts.json ki weekly series se.

KYA BANATA HAI. docs/rolling_returns.json - har scheme: kitne 3-saal ke windows, unme se kitne
mein Nifty se behtar, median rolling return, sabse kharab window.
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
NAV = Path("data/mf/nav_direct_growth.parquet")
OUT = DOCS / "rolling_returns.json"

YEARS = 3                 # window
STEP = 21                 # har 21st observation par ek window - mahine jaisa
MIN_WINDOWS = 12          # isse kam windows par kuch nahi kehna


def nifty_series():
    """charts.json se Nifty 50 ki weekly closes -> [(date, close)]."""
    try:
        ch = json.loads((DOCS / "charts.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    for it in ch.get("indices", []):
        if (it.get("symbol") or "").strip().lower() == "nifty index":
            return [(str(p[0])[:10], float(p[1])) for p in it.get("series") or []]
    return []


def main() -> int:
    try:
        import pandas as pd
        import numpy as np
    except ImportError:
        print("rolling: pandas/numpy nahi")
        return 0
    if not NAV.exists():
        print("rolling: %s nahi mili" % NAV)
        return 0

    # CODE-RANGE BATCHES MEIN PADHO. Poori 47.7 lakh rows ek saath padhne par groupby ka
    # indexer 36 MB maangta hai aur 1.6 GB par bhi ArrayMemoryError aata hai. Filter parquet
    # par laga hua hai, isliye sirf batch ke rows memory mein aate hain.
    import pyarrow.parquet as pq
    # to_pylist() 47 lakh ints ka Python list banata hai aur MemoryError deta hai.
    # np.unique arrow column par chalta hai aur sirf 4,590 codes return karta hai.
    _arr = pq.read_table(NAV, columns=["code"]).column("code").to_numpy()
    codes = np.unique(_arr).tolist()
    BATCH = 400
    batches = [codes[i:i + BATCH] for i in range(0, len(codes), BATCH)]
    print("rolling: %d schemes, %d batches" % (len(codes), len(batches)))

    # NAAM PARQUET KE `scheme` COLUMN SE.
    # mf.json mein sirf 400 schemes hain aur unke codes NAV file ke 4,590 codes se overlap hi
    # nahi karte (0 match) - isliye pehla version 1,298 schemes ke naam khaali chhod raha tha.
    names = {}
    try:
        _pf = pq.ParquetFile(NAV)
        for i in range(_pf.metadata.num_row_groups):
            t = _pf.read_row_group(i, columns=["code", "scheme"]).to_pandas()
            for c, nm in zip(t["code"], t["scheme"]):
                if str(c) not in names and nm:
                    names[str(c)] = str(nm)
            del t
    except Exception:
        pass

    nif = nifty_series()
    if not nif:
        print("rolling: Nifty series nahi mili")
        return 0
    nd = np.array([np.datetime64(d) for d, _ in nif])   # datetime64, warna Timestamp se compare nahi hota
    nv = np.array([c for _, c in nif], dtype="float64")

    def nifty_at(day):
        """Us date ke sabse kareeb wali weekly close (7 din ke andar)."""
        i = int(np.searchsorted(nd, np.datetime64(pd.Timestamp(day))))
        best = None
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(nd):
                gap = abs((pd.Timestamp(nd[j]) - pd.Timestamp(day)).days)
                if gap <= 7 and (best is None or gap < best[0]):
                    best = (gap, nv[j])
        return best[1] if best else None

    out = []
    groups = []
    for bi, batch in enumerate(batches):
        part = pd.read_parquet(NAV, columns=["code", "date", "nav"],
                               filters=[("code", ">=", batch[0]), ("code", "<=", batch[-1])])
        part = part.dropna(subset=["nav"])
        part["date"] = pd.to_datetime(part["date"])
        for code, g in part.groupby("code", sort=False):
            groups.append((code, g))
        del part
        if bi % 3 == 0:
            print("  batch %d/%d - %d schemes" % (bi + 1, len(batches), len(groups)))

    for code, g in groups:
        g = g.sort_values("date")
        if len(g) < 260:
            continue
        d = g["date"].to_numpy()
        v = g["nav"].to_numpy("float64")
        if (v <= 0).any():
            continue

        windows, beats, roll = [], 0, []
        idx = list(range(0, len(v), STEP))
        for i in idx:
            start = pd.Timestamp(d[i])
            end_target = start + pd.DateOffset(years=YEARS)
            j = int(np.searchsorted(d, np.datetime64(end_target)))
            if j >= len(v):
                break
            if v[i] <= 0:
                continue
            r = (v[j] / v[i] - 1) * 100
            nb = nifty_at(start)
            ne = nifty_at(pd.Timestamp(d[j]))
            if nb and ne and nb > 0:
                bench = (ne / nb - 1) * 100
                windows.append(r)
                roll.append(r)
                if r > bench:
                    beats += 1

        if len(windows) < MIN_WINDOWS:
            continue
        roll.sort()
        out.append({
            "code": int(code) if str(code).isdigit() else code,
            "name": (names.get(str(code)) or "")[:80],
            "windows": len(windows),
            "beat_pct": round(beats / len(windows) * 100, 1),
            "median_pct": round(statistics.median(roll), 1),
            "worst_pct": round(roll[0], 1),
            "best_pct": round(roll[-1], 1),
        })

    out.sort(key=lambda r: -r["beat_pct"])
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_years": YEARS,
        "count": len(out),
        "rows": out,
        "note": ("Har scheme ke " + str(YEARS) + "-saal ke rolling windows, har ~mahine ek. "
                 "beat_pct = kitne windows mein fund Nifty 50 se behtar raha. "
                 "median_pct = un windows ka median return. "
                 "Yeh trailing return se alag sawaal hai: 5-saal ka return ek hi window ka number "
                 "hai, aur window badalne par jawab badal jata hai."),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("rolling: %d schemes, %.0f KB" % (len(out), OUT.stat().st_size / 1024))
    for r in out[:3]:
        print("   %-52s beat %5.1f%% | median %6.1f%% | %d windows"
              % (r["name"][:52], r["beat_pct"], r["median_pct"], r["windows"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
