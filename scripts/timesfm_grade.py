#!/usr/bin/env python3
"""
timesfm_grade.py - TimesFM ke live forecasts ko grade karo.

PROBLEM JO YEH THEEK KARTA HAI. docs/timesfm_score.json kehta hai `live_scored_runs: 0` - 27 forecast
log hue, ek bhi grade nahi hua. Wajah do thi, aur dono code ki nahi, wiring ki:

  1. scripts/timesfm_live_score.py kisi bhi workflow mein chalayi nahi jaati. Woh file maujood hai,
     bas call nahi hoti.
  2. Woh `docs/forecast.json` aur `docs/timesfm_ledger.jsonl` dhoondhti hai. Asli forecast file
     `data/timesfm_forecasts.json` hai, aur ledger kabhi bana hi nahi.

YEH SCRIPT. Asli file padhti hai, ledger banati hai, aur jo forecasts puraane ho chuke hain unhe
actual price se grade karti hai.

DO METRICS:
  COVERAGE - actual close 10-90 band ke andar aaya? Sahi calibration par 80% hona chahiye.
  PINBALL  - band ki quality. Kam behtar. Ek chaudi band hamesha coverage jeetegi, isliye pinball
             zaroori hai - woh chaudai ko punish karta hai.

KYA NAHI KARTI. Direction nahi batati. TimesFM ka median "aadha waqt upar, aadha neeche" hai, "upar
jayega" nahi.

Usage
-----
  python timesfm_grade.py --forecast data/timesfm_forecasts.json \
      --parquet data/nse/delivery_adjusted.parquet \
      --ledger data/timesfm_ledger.jsonl --out docs/timesfm_live.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def pinball(actual, q_low, q_med, q_high):
    """Mean pinball loss over the 10th, 50th and 90th quantiles."""
    losses = []
    for q, pred in ((0.1, q_low), (0.5, q_med), (0.9, q_high)):
        d = actual - pred
        losses.append(max(q * d, (q - 1) * d))
    return sum(losses) / len(losses)


def main() -> int:
    ap = argparse.ArgumentParser(description="Grade TimesFM live forecasts.")
    ap.add_argument("--forecast", default="data/timesfm_forecasts.json")
    ap.add_argument("--parquet", default="data/nse/delivery_adjusted.parquet")
    ap.add_argument("--ledger", default="data/timesfm_ledger.jsonl")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    fp = Path(args.forecast)
    if not fp.exists():
        raise SystemExit(f"{fp} nahi mila")
    fc = json.loads(fp.read_text())

    made_on = str(fc.get("updated", ""))[:10]
    horizon = int(fc.get("horizon_days") or 21)
    rows = fc.get("forecasts") or []
    print(f"forecast made on {made_on} | horizon {horizon} sessions | {len(rows):,} series")

    # ---- 1. append to the ledger -------------------------------------------------------
    lp = Path(args.ledger)
    lp.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if lp.exists():
        for line in lp.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
                seen.add((e.get("symbol"), e.get("made_on")))
            except Exception:
                continue
    added = 0
    with lp.open("a") as f:
        for r in rows:
            key = (r.get("symbol"), made_on)
            if key in seen:
                continue
            f.write(json.dumps({
                "symbol": r.get("symbol"), "made_on": made_on,
                "last": r.get("last"), "horizon": horizon,
                "median_pct": r.get("median_chg_pct"),
                "low10_pct": r.get("low10_chg_pct"),
                "high90_pct": r.get("high90_chg_pct"),
            }) + "\n")
            added += 1
    print(f"ledger: {added:,} new entries, {len(seen)+added:,} total")

    # ---- 2. grade what has matured -----------------------------------------------------
    ledger = []
    for line in lp.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ledger.append(json.loads(line))
        except Exception:
            pass
    print(f"ledger entries: {len(ledger):,}")

    pp = Path(args.parquet)
    if not pp.exists():
        print(f"{pp} nahi mila - sirf ledger likha, grading nahi hui")
        return 1

    want = {e["symbol"] for e in ledger if e.get("symbol")}
    prices = {}
    for b in pqmod.ParquetFile(pp).iter_batches(
            batch_size=400_000, columns=["date", "symbol", "close"]):
        d = b.to_pandas().dropna(subset=["close"])
        d = d[d["close"] > 0]
        if d.empty:
            continue
        d["symbol"] = d["symbol"].astype(str).str.upper()
        d = d[d["symbol"].isin(want)]
        if d.empty:
            continue
        syms = d["symbol"].to_numpy()
        day = d["date"].to_numpy().astype("datetime64[D]").astype("int32")
        cl = d["close"].to_numpy(dtype="float32")
        for s in np.unique(syms):
            m = syms == s
            prices.setdefault(s, []).append((day[m], cl[m]))
    print(f"prices for {len(prices):,} of {len(want):,} symbols")

    graded = []
    pending = 0
    for e in ledger:
        s = e.get("symbol")
        if s not in prices:
            pending += 1
            continue
        day = np.concatenate([x[0] for x in prices[s]])
        cl = np.concatenate([x[1] for x in prices[s]]).astype("float64")
        o = np.argsort(day, kind="stable")
        day, cl = day[o], cl[o]
        made = np.datetime64(e["made_on"]).astype("datetime64[D]").astype("int32")
        i = int(np.searchsorted(day, made, side="right"))
        h = int(e.get("horizon") or horizon)
        if i == 0 or i + h >= len(cl):
            pending += 1
            continue
        base = cl[i - 1]
        actual = (cl[i + h] / base - 1) * 100
        lo = base * (1 + e["low10_pct"] / 100)
        md = base * (1 + e["median_pct"] / 100)
        hi = base * (1 + e["high90_pct"] / 100)
        graded.append({
            "symbol": s, "made_on": e["made_on"],
            "actual_pct": round(float(actual), 3),
            "inside": bool(lo <= cl[i + h] <= hi),
            "pinball": round(pinball(cl[i + h], lo, md, hi), 4),
        })

    print(f"\ngraded {len(graded):,} | still pending {pending:,}")
    out = {"forecast_file": args.forecast, "made_on": made_on, "horizon": horizon,
           "ledger_entries": len(ledger), "graded": len(graded), "pending": pending}
    if graded:
        cov = 100 * sum(1 for g in graded if g["inside"]) / len(graded)
        pb = float(np.mean([g["pinball"] for g in graded]))
        out["coverage_pct"] = round(cov, 1)
        out["target_coverage_pct"] = 80.0
        out["mean_pinball"] = round(pb, 4)
        out["note"] = (
            f"{len(graded):,} forecasts graded. The 10-90 band contained the actual close "
            f"{cov:.1f} per cent of the time against an 80 per cent target - "
            f"{'over' if cov > 88 else 'under' if cov < 72 else 'in line with'} calibration. "
            f"Mean pinball {pb:.4f}. A wide band wins coverage but loses pinball, so both are reported.")
        print(out["note"])
        print("\nworst 5 by pinball:")
        for g in sorted(graded, key=lambda x: -x["pinball"])[:5]:
            print(f"  {g['symbol']:<14} actual {g['actual_pct']:+.2f}%  inside={g['inside']}")
    else:
        import datetime as _dt, math as _math
        try:
            d0 = _dt.date.fromisoformat(made_on)
            due = (d0 + _dt.timedelta(days=_math.ceil(horizon * 7 / 5) + 1)).isoformat()
            out["first_grade_due"] = due
            due_msg = f" First grades due around {due} ({horizon} trading sessions after {made_on})."
        except ValueError:
            due_msg = ""
        out["note"] = ("No forecast has matured yet. The ledger now holds "
                       f"{len(ledger):,} entries and will grade them as their horizon passes.{due_msg}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
