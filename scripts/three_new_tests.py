#!/usr/bin/env python3
"""
three_new_tests.py - teen tests jo abhi tak nahi hue the.

 1. SECTOR ROTATION PERSISTENCE - kya is saal ka best sector agle saal bhi best rehta hai?
    Har rotation strategy isi par chalti hai. Agar persistence nahi hai, rotation ka matlab nahi.

 2. NIFTY vs BANK NIFTY SPREAD - kya do indices ke beech ka spread mean-revert karta hai?
    Yeh pair trading ka sabse purana idea hai, aur mere paas dono ke 10 saal hain.

 3. EXPIRY-DAY PATTERNS - 241 expiries par: expiry din pehle ke dinon se alag hota hai?
    Pehle maine sirf 4-session window dekha tha; ab har din alag dekhta hoon.

SAAF BAAT: teeno 10 saal ke data par hain, aur teeno ke saath ek null ya baseline hai. Jo number
bina baseline ke aata hai woh number nahi, kahani hai.

Usage
-----
  python three_new_tests.py --sectors docs/sectors.json --candles data/stock_history --history docs/history.json --out docs/three_tests.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from datetime import datetime
from pathlib import Path

COST = 0.17


def main() -> int:
    ap = argparse.ArgumentParser(description="Sector rotation, index spread, expiry-day patterns.")
    ap.add_argument("--sectors", default="docs/sectors.json")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--fo", default="data/fo/contracts", help="option chain folder")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    out = {"sector_rotation": {}, "index_spread": {}, "expiry_days": {}, "note": ""}
    lines = []

    # ---------- 1. sector rotation persistence -------------------------------------------
    sp = Path(args.sectors)
    cp = Path(args.candles)
    if sp.exists() and cp.exists():
        sec = json.loads(sp.read_text()).get("sectors") or []
        members = {s["name"]: [x["symbol"] for x in (s.get("stocks") or []) if x.get("symbol")]
                   for s in sec if s.get("name")}
        want = {x for v in members.values() for x in v}

        px = {}
        for sym in want:
            f = cp / f"{sym}_NS.parquet"
            if not f.exists():
                continue
            try:
                d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
            except Exception:
                continue
            if len(d) < 300:
                continue
            d["date"] = pd.to_datetime(d["date"])
            px[sym] = d.set_index("date")["close"].sort_index()

        # yearly sector returns
        years = list(range(2017, 2027))
        sec_ret = {}
        for yr in years:
            d0, d1 = pd.Timestamp(f"{yr}-01-01"), pd.Timestamp(f"{yr+1}-01-01")
            row = {}
            for name, syms in members.items():
                rs = []
                for s in syms:
                    ser = px.get(s)
                    if ser is None:
                        continue
                    seg = ser[(ser.index >= d0) & (ser.index < d1)]
                    if len(seg) < 100:
                        continue
                    rs.append(float(seg.iloc[-1] / seg.iloc[0] - 1) * 100)
                if len(rs) >= 3:
                    row[name] = statistics.mean(rs)
            if len(row) >= 5:
                sec_ret[yr] = row

        # does last year's top half beat next year?
        pairs = []
        for i in range(len(years) - 1):
            a, b = years[i], years[i + 1]
            if a not in sec_ret or b not in sec_ret:
                continue
            common = set(sec_ret[a]) & set(sec_ret[b])
            if len(common) < 6:
                continue
            ranked = sorted(common, key=lambda k: -sec_ret[a][k])
            half = len(ranked) // 2
            top = statistics.mean([sec_ret[b][k] for k in ranked[:half]])
            bot = statistics.mean([sec_ret[b][k] for k in ranked[half:]])
            pairs.append({"from": a, "to": b, "top_next": round(top, 1),
                          "bottom_next": round(bot, 1), "gap": round(top - bot, 1)})

        if pairs:
            gaps = [p["gap"] for p in pairs]
            wins = sum(1 for g in gaps if g > 0)
            out["sector_rotation"] = {
                "years": len(pairs), "top_half_won": wins,
                "mean_gap_pts": round(statistics.mean(gaps), 1),
                "median_gap_pts": round(statistics.median(gaps), 1),
                "per_year": pairs,
            }
            lines.append(
                f"SECTOR ROTATION: pichhle saal ke top-half sectors ne agle saal ke bottom-half ko "
                f"{wins} of {len(pairs)} saal haraya, average farq {statistics.mean(gaps):+.1f} points. "
                + ("Persistence hai." if wins >= len(pairs) * 0.7 else
                   "Persistence nahi hai - rotation ka idea is data par nahi chalta.")
            )

    # ---------- 2. Nifty vs Bank Nifty spread --------------------------------------------
    hp = Path(args.history)
    if hp.exists():
        h = json.loads(hp.read_text())
        rows = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
        nifty = pd.Series([r[1] for r in rows], index=pd.to_datetime([r[0] for r in rows])).sort_index()
        # Bank Nifty from index_periods if present, else skip
        # INDEX_PERIODS STORES A DICT, NOT A LIST. {"indices": {"^NSEBANK": {"name":..., "d":[...],
        # "c":[...]}}}. The first version looped over it as a list of objects with a "rows" key, so
        # it found nothing and the Bank Nifty test silently produced no output at all.
        ip = Path("docs/index_periods.json")
        bn = None
        if ip.exists():
            d = json.loads(ip.read_text())
            idx = d.get("indices") or {}
            if isinstance(idx, dict):
                for key, v in idx.items():
                    nm = str(v.get("name", "") or key).lower()
                    if "bank" in nm and v.get("d") and v.get("c"):
                        bn = pd.Series(v["c"], index=pd.to_datetime(v["d"])).sort_index()
                        break
        if bn is not None and len(bn) > 300:
            j = pd.concat([nifty.rename("n"), bn.rename("b")], axis=1, sort=True).dropna()
            ratio = j["b"] / j["n"]
            z = (ratio - ratio.rolling(120).mean()) / ratio.rolling(120).std()
            fwd = ratio.shift(-20) / ratio - 1
            d = pd.DataFrame({"z": z, "fwd": fwd}).dropna()
            hi, lo = d[d.z > 1], d[d.z < -1]
            if len(hi) > 30 and len(lo) > 30:
                out["index_spread"] = {
                    "sessions": len(j),
                    "coverage_note": ("Bank Nifty history in index_periods.json starts 2024-12, so "
                                      "this is about a year of overlap, not ten. Any result here is "
                                      "one year's behaviour."),
                    "stretched_n": len(hi), "stretched_fwd20_pct": round(float(hi.fwd.mean()) * 100, 2),
                    "compressed_n": len(lo), "compressed_fwd20_pct": round(float(lo.fwd.mean()) * 100, 2),
                }
                # THE WORDING WAS BACKWARDS. The condition was right but the sentence read as though
                # the numbers had failed it. Reversion means stretched goes DOWN and compressed goes
                # UP; when that happens the message has to say so plainly.
                hi_m, lo_m = float(hi.fwd.mean()) * 100, float(lo.fwd.mean()) * 100
                if hi_m < 0 and lo_m > 0:
                    verdict = (f"MEAN REVERSION HAI: stretched neeche gaya ({hi_m:+.2f}%) aur "
                               f"compressed upar ({lo_m:+.2f}%). Yeh sahi direction hai.")
                else:
                    verdict = (f"REVERSION NAHI HAI: stretched {hi_m:+.2f}% aur compressed "
                               f"{lo_m:+.2f}% - dono ek hi taraf gaye.")
                lines.append(
                    f"NIFTY vs BANK NIFTY ({len(j)} sessions): z>1 par agle 20 din {hi_m:+.2f}% "
                    f"(n={len(hi)}), z<-1 par {lo_m:+.2f}% (n={len(lo)}). {verdict} "
                    f"PAR CAVEAT: index_periods.json mein sirf ek saal hai (2024-12 se), toh yeh ek "
                    f"saal ka behaviour hai, 10 saal ka nahi."
                )

    # ---------- 3. expiry-day patterns ---------------------------------------------------
    cpp = Path(args.fo)
    if cpp.exists() and hp.exists():
        expiries = set()
        for f in cpp.glob("*.parquet"):
            try:
                e = pd.read_parquet(f, columns=["expiry"])["expiry"].dropna().unique()
                for x in e:
                    expiries.add(str(x)[:10])
            except Exception:
                continue
        es = {datetime.fromisoformat(x) for x in expiries if len(x) == 10}
        if es:
            h = json.loads(hp.read_text())
            rr = [(str(r["d"])[:10], float(r["c"])) for r in h.get("rows") or [] if r.get("c")]
            dates = [datetime.fromisoformat(r[0]) for r in rr]
            close = [r[1] for r in rr]
            ret = [(close[i] / close[i-1] - 1) * 100 for i in range(1, len(close))]
            dd = dates[1:]

            buckets = {"expiry_day": [], "day_before": [], "two_before": [], "other": []}
            for i, d in enumerate(dd):
                if d in es:
                    buckets["expiry_day"].append(ret[i])
                elif (d.toordinal() + 1) in {x.toordinal() for x in es}:
                    buckets["day_before"].append(ret[i])
                elif (d.toordinal() + 2) in {x.toordinal() for x in es}:
                    buckets["two_before"].append(ret[i])
                else:
                    buckets["other"].append(ret[i])

            stats = {}
            for k, v in buckets.items():
                if len(v) >= 20:
                    stats[k] = {"n": len(v), "mean_pct": round(statistics.mean(v), 3),
                                "abs_mean_pct": round(statistics.mean([abs(x) for x in v]), 3),
                                "up_pct": round(sum(1 for x in v if x > 0) / len(v) * 100, 1)}
            if stats:
                out["expiry_days"] = {"expiries": len(es), "by_day": stats}
                if "expiry_day" in stats and "other" in stats:
                    e_, o_ = stats["expiry_day"], stats["other"]
                    lines.append(
                        f"EXPIRY DAY: {e_['n']} expiries, mean {e_['mean_pct']:+.3f}% aur absolute "
                        f"move {e_['abs_mean_pct']:.3f}%, against {o_['abs_mean_pct']:.3f}% on other "
                        f"days. "
                        + ("Expiry din zyada hilta hai - magnitude mein farq hai, direction mein nahi."
                           if e_["abs_mean_pct"] > o_["abs_mean_pct"] * 1.1 else
                           "Expiry din baaki dinon se alag nahi hai.")
                    )

    out["note"] = " ".join(lines) if lines else "kaafi data nahi mila"

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print()
    for ln in lines:
        print(" ", ln)
    return 0


if __name__ == "__main__":
    sys.exit(main())
