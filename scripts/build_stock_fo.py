#!/usr/bin/env python3
"""build_stock_fo.py - Stock-level OI walls, PCR aur rollover.

DATA. data/fo/fo_daily_master.parquet - 5,04,580 rows, 2016-01-01 se 2026-12-18, 375 stocks.
      Ek row = ek stock, ek din:
        fut_open/high/low/close, fut_oi, near_fut_oi, next_fut_oi, fut_vol, dte,
        ce_oi_total, pe_oi_total, pcr_oi, max_ce_oi_strike, max_pe_oi_strike

YEH INDEX KA NAHI, STOCK KA DATA HAI. Abhi tak site par OI walls sirf 4 indices ka tha
(oi_walls.json.gz, top-10 ladder). Yeh 375 stocks ka wall aur PCR deta hai - aur yeh kahin
free mein nahi milta, kyunki har jagah index ka wall dikhta hai.

TEEN PANEL
  walls     har stock ka sabse bada call aur put wall, futures price se kitna door, aur
            10 saal mein wo wall ek expiry ke andar kitni baar badla
  pcr       har stock ka put-call ratio aur uska 10-saal percentile
  rollover  next_fut_oi / fut_oi - position agle expiry mein ja rahi hai ya band ho rahi hai

SAAF BAAT. Wall ka matlab support/resistance nahi hai. Data khud kehta hai: index ke walls
ek expiry ke andar median 3-6% hilti hain aur sirf 2-7% baar apni jagah rehti hain. Stock
walls ka number yahan wahi naapa jaata hai - aur card par wahi likha jaata hai.
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DOCS = Path("docs")
SRC = Path("data/fo/fo_daily_master.parquet")
OUT = DOCS / "stock_fo.json"

MIN_ROWS = 60


def main() -> int:
    try:
        import pandas as pd
    except ImportError:
        print("stock_fo: pandas nahi")
        return 0
    if not SRC.exists():
        print("stock_fo: %s nahi mili" % SRC)
        return 0

    df = pd.read_parquet(SRC, columns=[
        "date", "symbol", "near_expiry", "fut_close", "fut_oi", "next_fut_oi", "dte",
        "ce_oi_total", "pe_oi_total", "pcr_oi", "max_ce_oi_strike", "max_pe_oi_strike"])
    df = df.dropna(subset=["fut_close", "pcr_oi"])
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["symbol", "date"])

    newest = df["date"].max()
    cutoff = newest - pd.Timedelta(days=30)     # jo stock abhi trade nahi karta, chhod do

    walls, pcrs, rolls = [], [], []
    for sym, g in df.groupby("symbol", sort=False):
        if g["date"].iloc[-1] < cutoff or len(g) < MIN_ROWS:
            continue
        g = g.reset_index(drop=True)
        last = g.iloc[-1]

        px = float(last["fut_close"])
        ce_w = last["max_ce_oi_strike"]
        pe_w = last["max_pe_oi_strike"]

        # ---- wall migration per expiry: expiry ke pehle aur aakhri session par wall kahan tha
        same_ce, n_exp, shifts = 0, 0, []
        for _e, eg in g.groupby("near_expiry", sort=False):
            eg = eg.sort_values("date")
            if len(eg) < 3:
                continue
            n_exp += 1
            a, b = eg.iloc[0]["max_ce_oi_strike"], eg.iloc[-1]["max_ce_oi_strike"]
            if a and b and float(a) > 0:
                shifts.append(abs(float(b) - float(a)) / float(a) * 100)
                if float(a) == float(b):
                    same_ce += 1

        walls.append({
            "symbol": sym,
            "close": round(px, 2),
            "ce_wall": None if ce_w is None else float(ce_w),
            "pe_wall": None if pe_w is None else float(pe_w),
            "ce_dist_pct": round((float(ce_w) - px) / px * 100, 1) if ce_w and px else None,
            "pe_dist_pct": round((float(pe_w) - px) / px * 100, 1) if pe_w and px else None,
            "ce_oi": None if last["ce_oi_total"] is None else int(last["ce_oi_total"]),
            "pe_oi": None if last["pe_oi_total"] is None else int(last["pe_oi_total"]),
            "dte": None if last["dte"] is None else int(last["dte"]),
            "expiries": n_exp,
            "wall_shift_median_pct": round(statistics.median(shifts), 2) if shifts else None,
            "wall_same_pct": round(same_ce / n_exp * 100, 1) if n_exp else None,
            "date": last["date"].date().isoformat(),
        })

        # ---- PCR aur uska 10-saal percentile
        v = g["pcr_oi"].dropna().to_numpy("float64")
        v = v[(v > 0) & (v < 100)]              # divide-by-near-zero artifacts
        if len(v) >= MIN_ROWS:
            cur = float(v[-1])
            pcrs.append({
                "symbol": sym,
                "pcr": round(cur, 3),
                "pct": round(float((v < cur).mean() * 100), 1),
                "median": round(float(statistics.median(v)), 3),
                "lo": round(float(v.min()), 3),
                "hi": round(float(v.max()), 3),
                "days": int(len(v)),
            })

        # ---- rollover: agle expiry mein kitna OI already baith chuka hai
        fo, nf = last["fut_oi"], last["next_fut_oi"]
        if fo and nf is not None and float(fo) > 0:
            total = float(fo) + float(nf)
            rolls.append({
                "symbol": sym,
                "roll_pct": round(float(nf) / total * 100, 1) if total else None,
                "fut_oi": int(fo),
                "next_oi": int(nf),
                "dte": None if last["dte"] is None else int(last["dte"]),
                "oi_chg_20d": None,
            })

    # 20-session OI change (alag pass - groupby ke andar rakhna bhaari tha)
    oi20 = {}
    for sym, g in df.groupby("symbol", sort=False):
        c = g["fut_oi"].to_numpy("float64")
        if len(c) > 20 and c[-21] > 0:
            oi20[sym] = round((c[-1] / c[-21] - 1) * 100, 1)
    for r in rolls:
        r["oi_chg_20d"] = oi20.get(r["symbol"])

    walls.sort(key=lambda r: -(r["ce_dist_pct"] or 0))
    pcrs.sort(key=lambda r: -r["pct"])
    rolls.sort(key=lambda r: -(r["roll_pct"] or 0))

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": newest.date().isoformat(),
        "symbols": len(walls),
        "walls": walls,
        "pcr": pcrs,
        "rollover": rolls,
        "note": ("Stock-level F&O: har stock ka sabse bada call aur put wall (max OI strike), "
                 "futures price se kitna door, uska 10-saal PCR percentile, aur agle expiry mein "
                 "rollover. Wall ka matlab support/resistance nahi - index par wahi naapa gaya to "
                 "wo ek expiry ke andar median 3-6% hilti hai aur sirf 2-7% baar apni jagah rehti "
                 "hai. Yeh position ka record hai, price ka forecast nahi."),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("stock_fo: %d symbols, %.0f KB" % (len(walls), OUT.stat().st_size / 1024))
    print("  walls %d | pcr %d | rollover %d" % (len(walls), len(pcrs), len(rolls)))
    if walls:
        w = walls[0]
        print("  sample: %s close %.1f ce_wall %s (%.1f%%) pe_wall %s shift %.2f%% same %.0f%%"
              % (w["symbol"], w["close"], w["ce_wall"], w["ce_dist_pct"] or 0, w["pe_wall"],
                 w["wall_shift_median_pct"] or 0, w["wall_same_pct"] or 0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
