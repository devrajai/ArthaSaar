#!/usr/bin/env python3
"""build_delivery_scan.py - Delivery accumulation aur divergence scanner.

DATA. data/nse/delivery_adjusted.parquet - 47 lakh rows, 2016 se 2026, per stock per day:
      date, symbol, close, vwap, traded_qty, deliv_qty, delivery_pct

TEEN CHEEZEIN JO HAR SCREEN SE ALAG HAIN
  z20       aaj ka delivery % apne pichhle 20 session ke average se kitne standard deviation door
            hai. Raw % nahi - kyunki 40% delivery ek stock mein normal hai aur doosre mein
            chamatkar. Z-score dono ko ek hi paimane par laata hai.
  streak    kitne lagatar session se delivery % badh raha hai. Ek din ka spike noise hai;
            4 din ka badhna position banne ki taraf ishara hai.
  divergence delivery % upar ja raha hai par price flat - yaani log shares le rahe hain aur
            price nahi hila. Yeh woh combination hai jo na price chart dikhata hai na volume.

YEH KYA NAHI KEHTA. Delivery % zyada hone ka matlab yeh nahi ki price upar jayega. Yeh batata hai
ki traded shares mein se kitne actually deliver hoke account mein gaye - baaki intraday thi. Jo
le raha hai wo le raha hai; kyun, yeh data nahi kehta.
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
SRC = Path("data/nse/delivery_adjusted.parquet")
OUT = DOCS / "delivery_scan.json"

MIN_HISTORY = 30          # z-score ke liye kam se kam itne session
Z_FLAG = 1.5              # itne sigma upar = "accumulation"
FLAT_PRICE_PCT = 2.0      # 20 session mein itna se kam move = "flat"


def main() -> int:
    try:
        import pandas as pd
    except ImportError:
        print("delivery_scan: pandas nahi hai")
        return 0
    if not SRC.exists():
        print("delivery_scan: %s nahi mili" % SRC)
        return 0

    # SIRF 4 COLUMNS AUR DATE FILTER PARQUET PAR, PANDAS MEIN NAHI.
    # Pehle attempt saare 6 columns padh kar memory mein filter kar raha tha aur 1.6 GB par
    # ArrayMemoryError se mara (3.3M rows x 3 float64). Filter push-down se row groups skip
    # ho jate hain, aur deliv_qty/traded_qty yahan use hi nahi hote.
    # SIRF AAKHRI CHHE MAHINE. z20 ko 20 session chahiye aur streak ko usse thoda zyada - 125
    # session kaafi hai. 2023 se padhne par 2M rows banti hain aur 1.6 GB par phir bhi
    # ArrayMemoryError aata hai (sort ke waqt). Poora 10-saal archive yahan zaroori hi nahi.
    df = pd.read_parquet(SRC, columns=["date", "symbol", "close", "delivery_pct"],
                         filters=[("date", ">=", datetime(2026, 6, 1))])
    df = df.dropna(subset=["delivery_pct", "close"])
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["symbol", "date"])

    newest = df["date"].max()
    # sirf woh stocks jo abhi bhi trade kar rahe hain - 2020 mein ruke hue stock ka
    # "aaj ka delivery" kuch nahi batata
    cutoff = newest - pd.Timedelta(days=30)

    rows = []
    for sym, g in df.groupby("symbol", sort=False):
        if g["date"].iloc[-1] < cutoff:
            continue
        v = g["delivery_pct"].to_numpy("float64")
        c = g["close"].to_numpy("float64")
        if len(v) < MIN_HISTORY:
            continue

        last = float(v[-1])
        base = v[-21:-1]                       # pichhle 20, aaj ko chhod kar
        if len(base) < 15:
            continue
        mu = float(base.mean())
        sd = float(base.std())
        z = (last - mu) / sd if sd > 0 else 0.0

        # streak: kitne lagatar din delivery % pichhle din se upar
        streak = 0
        for i in range(len(v) - 1, 0, -1):
            if v[i] > v[i - 1]:
                streak += 1
            else:
                break

        # price 20 session mein
        px20 = (c[-1] / c[-21] - 1) * 100 if len(c) > 20 and c[-21] else None

        flag = "quiet"
        if z >= Z_FLAG and streak >= 2:
            flag = "accumulation"
        elif z >= Z_FLAG:
            flag = "spike"
        elif z <= -Z_FLAG:
            flag = "distribution"
        if flag in ("accumulation", "spike") and px20 is not None and abs(px20) <= FLAT_PRICE_PCT:
            flag = "flat + delivery"           # divergence: shares liye ja rahe, price nahi hila

        rows.append({
            "symbol": sym,
            "dlv": round(last, 1),
            "avg20": round(mu, 1),
            "z20": round(z, 2),
            "streak": streak,
            "px20": None if px20 is None else round(px20, 1),
            "close": round(float(c[-1]), 2),
            "flag": flag,
            "date": g["date"].iloc[-1].date().isoformat(),
        })

    rows.sort(key=lambda r: -r["z20"])
    counts = {}
    for r in rows:
        counts[r["flag"]] = counts.get(r["flag"], 0) + 1

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": newest.date().isoformat(),
        "count": len(rows),
        "flags": counts,
        "rows": rows,
        "note": ("z20 = aaj ka delivery % pichhle 20 session ke average se kitne standard deviation "
                 "door. Streak = lagatar kitne din se delivery % badh raha hai. 'flat + delivery' "
                 "wo case hai jahan delivery badh rahi hai par price 2% se kam hila - yaani shares "
                 "le liye ja rahe hain bina price badhne ke. Yeh position ka record hai, direction "
                 "ka forecast nahi."),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("delivery_scan: %d stocks, %.0f KB" % (len(rows), OUT.stat().st_size / 1024))
    print("  flags:", counts)
    top = [r for r in rows if r["flag"] in ("flat + delivery", "accumulation")][:5]
    for r in top:
        print("   %-12s dlv %.1f%% z %+.2f streak %d px20 %+.1f%% %s"
              % (r["symbol"], r["dlv"], r["z20"], r["streak"], r["px20"] or 0, r["flag"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
