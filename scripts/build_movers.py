#!/usr/bin/env python3
"""build_movers.py - Day's high-low position aur out runners.

KYA BANATA HAI. docs/movers.json:
  day_pos    aaj ka close apne din ke high-low range mein kahan band hua (0 = low, 100 = high)
  pos_52w    52-hafte range mein kahan hai
  chg_1d / r1m / r3m
  flags      closed at high, closed at low, out runner

KYUN DAY POSITION ALAG CHEEZ HAI. 52-week position batata hai stock apne saal ke high se kitna
neeche hai - wo ek slow number hai. Day position batata hai aaj ke session mein buyer ya seller
kaun jeeta. Ek stock jo din ke low par band hua wo 52-week high ke paas bhi ho sakta hai; dono
numbers alag sawaal ke jawab hain.

SAAF BAAT. Din ke high par band hona agle din upar jane ka signal nahi hai. Yeh sirf batata hai
ki us session mein buyers ne aakhri word kaha. Uska base rate alag cheez hai, aur wo yahan nahi
naapa gaya.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
ARCH = Path("data/stock_history")
OUT = DOCS / "movers.json"


def main() -> int:
    try:
        import pandas as pd
    except ImportError:
        print("movers: pandas nahi")
        return 0
    if not ARCH.exists():
        print("movers: archive nahi mili")
        return 0

    # rs.json se 1m/3m returns (pehle se bane hue hain)
    rs = {}
    try:
        d = json.loads((DOCS / "rs.json").read_text(encoding="utf-8"))
        for r in d.get("rows") or []:
            rs[r["symbol"]] = {"r1m": r.get("r1m"), "r3m": r.get("r3m"), "name": r.get("name")}
    except Exception:
        pass

    # 52-week position stocks.json se
    pos52 = {}
    try:
        st = json.loads((DOCS / "stocks.json").read_text(encoding="utf-8")).get("stocks") or {}
        for _k, v in st.items():
            t = v.get("tech") or {}
            hi, lo, cl = t.get("high_52w"), t.get("low_52w"), v.get("close")
            if hi and lo and cl and hi > lo:
                # EASTSILK par 154 AA RAHA THA. stocks.json ka close uske apne high_52w se upar
                # hai - ya high purana hai ya close naya, par 154% ka matlab hi nahi banta.
                # Jo 0-100 ke bahar hai use chhod dete hain, clamp nahi karte - clamp karne se
                # galat number sahi dikhta hai.
                p52 = (cl - lo) / (hi - lo) * 100
                if 0 <= p52 <= 100:
                    pos52[v.get("symbol")] = round(p52, 1)
    except Exception:
        pass

    rows = []
    for f in sorted(ARCH.glob("*_NS.parquet")):
        try:
            df = pd.read_parquet(f, columns=["date", "high", "low", "close"]).dropna()
        except Exception:
            continue
        if len(df) < 2:
            continue
        df = df.sort_values("date")
        last = df.iloc[-1]
        prev = df.iloc[-2]
        hi, lo, cl = float(last["high"]), float(last["low"]), float(last["close"])
        pcl = float(prev["close"])
        if hi <= lo or cl < 20 or pcl <= 0:
            continue
        day_pos = (cl - lo) / (hi - lo) * 100
        chg = (cl / pcl - 1) * 100
        sym = f.stem.replace("_NS", "")
        m = rs.get(sym) or {}
        rows.append({
            "symbol": sym,
            "name": m.get("name") or sym,
            "close": round(cl, 2),
            "chg_1d": round(chg, 2),
            "day_pos": round(day_pos, 0),
            "pos_52w": pos52.get(sym),
            "r1m": m.get("r1m"),
            "r3m": m.get("r3m"),
            "date": str(last["date"])[:10],
        })

    if not rows:
        print("movers: kuch nahi bana")
        return 0

    # out runners: 1 mahine ke top performers (kam se kam 20 lakh turnover wale nahi pata,
    # isliye price floor 20 hi guard hai)
    runners = sorted([r for r in rows if r["r1m"] is not None], key=lambda r: -r["r1m"])[:40]
    at_high = sorted([r for r in rows if r["day_pos"] >= 95], key=lambda r: -r["chg_1d"])[:40]
    at_low = sorted([r for r in rows if r["day_pos"] <= 5], key=lambda r: r["chg_1d"])[:40]

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": rows[0]["date"],
        "count": len(rows),
        "runners": runners,
        "at_high": at_high,
        "at_low": at_low,
        "rows": rows,
        "note": ("day_pos = aaj ka close apne din ke high-low range mein kahan band hua, 0 se 100. "
                 "pos_52w = 52-hafte range mein kahan hai. Dono alag sawaal hain: ek din ka, ek "
                 "saal ka. Din ke high par band hona agle din upar jane ka signal nahi - wo sirf "
                 "batata hai ki us session mein buyers ne aakhri word kaha."),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("movers: %d stocks, %.0f KB" % (len(rows), OUT.stat().st_size / 1024))
    print("  runners %d | at_high %d | at_low %d" % (len(runners), len(at_high), len(at_low)))
    for r in runners[:3]:
        print("   %-12s 1m %+.1f%% | day_pos %.0f | 52w %.0f"
              % (r["symbol"], r["r1m"], r["day_pos"], r["pos_52w"] or 0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
