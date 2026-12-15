#!/usr/bin/env python3
"""
timesfm_live_score.py - TimesFM ke forecast ko roz grade karo, taaki 27 runs 0 scored na rahein.

PROBLEM. docs/timesfm_score.json kehta hai `live_scored_runs: 0` - matlab forecast ban rahe hain par
kabhi grade nahi hue. Woh 431 walk-forward windows purane hain; naye forecast ka koi record nahi ki
woh sach nikle ya nahi.

YEH FILE KYA KARTI HAI. Jab bhi ek forecast bane, usko ek ledger mein likho. Jab uski date aa jaye,
actual close se compare karo. Do cheezein measure hoti hain:
  - COVERAGE: actual close 80% cone ke andar aaya ya nahi. Sahi calibration par 80% hona chahiye.
  - PINBALL LOSS: cone ki quality ka standard measure, jitna kam utna behtar.

KYA NAHI HOTI. Yeh direction nahi batati. TimesFM ka point forecast bhi direction nahi hai - woh
median hai, aur median ka matlab "aadha waqt isse upar, aadha neeche" hota hai, "upar jayega" nahi.

Usage
-----
  python timesfm_live_score.py --forecast docs/forecast.json --history docs/history.json --ledger docs/timesfm_ledger.jsonl --out docs/timesfm_live.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path


def load_ledger(path: Path):
    """Ledger padho - ek JSON line per forecast per symbol per step."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def append_ledger(path: Path, entries):
    """Naye forecasts ledger mein jodo, duplicate na karte hue."""
    seen = {(e["symbol"], e["made_on"], e["step"]) for e in load_ledger(path)}
    added = 0
    with path.open("a", encoding="utf-8") as f:
        for e in entries:
            k = (e["symbol"], e["made_on"], e["step"])
            if k in seen:
                continue
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
            seen.add(k)
            added += 1
    return added


def pinball(actual, yhat, lo, hi, alpha=0.20):
    """
    Pinball loss for an 80 per cent interval plus the point forecast.

    Yeh standard measure hai: agar actual cone ke andar hai toh loss chhota, bahar hai toh bada.
    """
    loss = 0.0
    # point forecast, median loss
    loss += abs(actual - yhat)
    # interval loss
    if actual < lo:
        loss += (alpha / 2) * (lo - actual) * 10
    elif actual > hi:
        loss += (alpha / 2) * (actual - hi) * 10
    return loss


def main() -> int:
    ap = argparse.ArgumentParser(description="TimesFM ko roz grade karo.")
    ap.add_argument("--forecast", default="docs/forecast.json")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--ledger", default="docs/timesfm_ledger.jsonl")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--index-symbol", default="NIFTY 50")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    fp = Path(args.forecast)
    if not fp.exists():
        raise SystemExit(f"{fp} nahi mila")
    fc = json.loads(fp.read_text())
    made_on = str(fc.get("updated") or datetime.now(timezone.utc).isoformat())[:10]

    # THE FIRST RUN SCORED 0 PER CENT COVERAGE, WHICH IS IMPOSSIBLE FOR AN 80 PER CENT CONE. The
    # bug: hist was the NIFTY index history, but forecast.json carries per-stock forecasts -
    # 20MICRONS, 21STCENMGM and so on. Every stock forecast was being compared against the NIFTY
    # close, so nothing was ever inside the cone. Each symbol now gets its own price series, with the
    # index history kept as a fallback for index-level symbols.
    hp = Path(args.history)
    index_hist = {}
    if hp.exists():
        h = json.loads(hp.read_text())
        index_hist = {str(r["d"])[:10]: float(r["c"]) for r in h.get("rows") or [] if r.get("c")}

    def hist_for(sym):
        """Ek symbol ka price series - pehle stock archive, phir index."""
        if sym == args.index_symbol:
            return index_hist
        f = Path(args.candles) / f"{sym}_NS.parquet"
        if f.exists():
            try:
                import pandas as pd
                d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
                d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
                return dict(zip(d["date"], d["close"].astype(float)))
            except Exception:
                pass
        return index_hist if sym == args.index_symbol else {}

    # aaj ke forecasts ledger mein likho
    entries = []
    for sym, v in (fc.get("symbols") or {}).items():
        for step in (v.get("path") or [])[:21]:
            entries.append({
                "symbol": sym, "made_on": made_on, "step": step.get("step"),
                "target_date": str(step.get("date"))[:10],
                "yhat": step.get("yhat"), "lo80": step.get("lo80"), "hi80": step.get("hi80"),
            })
    led = Path(args.ledger)
    added = append_ledger(led, entries)
    all_entries = load_ledger(led)

    # jo entries ki target date aa gayi, unhe grade karo
    scored = []
    _cache = {}
    for e in all_entries:
        td = e.get("target_date")
        sym = e.get("symbol")
        if sym not in _cache:
            _cache[sym] = hist_for(sym)
        h_sym = _cache[sym]
        if td not in h_sym or not e.get("yhat"):
            continue
        actual = h_sym[td]
        lo, hi = e.get("lo80"), e.get("hi80")
        if lo is None or hi is None:
            continue
        scored.append({
            "symbol": e["symbol"], "made_on": e["made_on"], "target_date": td,
            "step": e.get("step"), "yhat": e["yhat"], "actual": actual,
            "inside": bool(lo <= actual <= hi),
            "pinball": round(pinball(actual, e["yhat"], lo, hi), 3),
        })

    out = {
        "forecast_made_on": made_on,
        "entries_added": added,
        "ledger_size": len(all_entries),
        "scored": len(scored),
        "note": "",
    }

    if scored:
        inside = sum(1 for s in scored if s["inside"]) / len(scored) * 100
        by_step = {}
        for s in scored:
            by_step.setdefault(s["step"], []).append(s)
        out["coverage_pct"] = round(inside, 1)
        out["calibration"] = ("sahi" if 70 <= inside <= 90 else
                              "cone bahut tang" if inside < 70 else "cone bahut chaudi")
        out["by_step"] = {
            str(k): {"n": len(v),
                     "coverage_pct": round(sum(1 for x in v if x["inside"]) / len(v) * 100, 1),
                     "mean_pinball": round(statistics.mean([x["pinball"] for x in v]), 3)}
            for k, v in sorted(by_step.items())[:10]
        }
        out["recent"] = sorted(scored, key=lambda x: x["target_date"])[-10:]
        out["note"] = (
            f"{len(scored)} FORECAST GRADE HUE (ledger mein {len(all_entries)}, aaj {added} naye jode). "
            f"80% cone ne {inside:.1f}% waqt actual close ko cover kiya - "
            f"calibration {out['calibration']}. "
            f"Sahi calibration par 80% hona chahiye; 70-90% ke beech theek hai.\n\n"
            "YEH DIRECTION NAHI HAI. Point forecast median hai, aur median ka matlab 'aadha waqt isse "
            "upar, aadha neeche' hota hai - 'upar jayega' nahi. Jo cheez measure ho rahi hai woh cone "
            "ki quality hai, arrow ki nahi."
        )
    else:
        out["note"] = (
            f"{len(all_entries)} forecasts ledger mein hain par ek bhi grade nahi hua - kyunki kisi ki "
            f"target date abhi aayi nahi. Yeh ledger roz bharta rahega; jab dates aayengi, coverage "
            f"apne aap compute hogi. Pehla grade {made_on} ke forecast par milega, 21 din baad."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"made on {made_on} | ledger {len(all_entries)} | scored {len(scored)}")
    if scored:
        print(f"  coverage {out['coverage_pct']}% -> {out['calibration']}")
    else:
        print("  abhi koi grade nahi - target dates aane ka intezaar")
    return 0


if __name__ == "__main__":
    sys.exit(main())
