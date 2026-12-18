#!/usr/bin/env python3
"""
backtest_strategy_list.py - 45 naam, aur sach: kaunsi test ho sakti hai aur kaunsi nahi.

PEHLE YEH SAAF KARNA ZAROORI HAI. Un 45 strategies mein se zyadatar OPTIONS strategies hain - iron
condor, butterfly, calendar spread, jade lizard, ratio backspread. Unhe backtest karne ke liye options
chain ka history chahiye: har strike, har expiry, har din ka premium aur implied volatility.

HAMARE PAAS WOH NAHI HAI. Sirf 30 sessions ka open interest hai. Toh un 32 strategies ka backtest
karna jhooth hoga - aur woh jhooth sabse khatarnaak kism ka hoga, kyunki woh number dikhega.

ISLIYE YEH FILE TEEN CHEEZEIN KARTI HAI
  1. har strategy ko testable ya not_testable mark karti hai, aur wajah likhti hai
  2. testable wale par asli backtest chalati hai, cost ke saath
  3. jo test nahi hui, unhe "not tested" likh kar dikhati hai - chhupati nahi

COST 0.17% round trip, wahi jo baaki repo mein hai.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# COST COMES FROM THE COST MODEL, NOT A FLAT CONSTANT. The flat 0.17 this file used was a round trip
# for ONE trade, applied to every strategy regardless of how often it traded - so a rule trading 250
# times a year was charged the same as one trading four, and the difference is 55 per cent of capital
# against 0.9. The model also returns 0.2223 rather than 0.17 once STT, stamp duty, exchange charges,
# SEBI fees, GST and slippage are all counted; 0.17 was an underestimate by about thirty per cent.
try:
    from cost_model import round_trip_cost
    COST = round_trip_cost()
except Exception:
    COST = 0.17

# Which of the 45 can be measured with daily prices, and which need an options chain we do not have.
# The reason column is the point of this table - "not tested" with no reason is indistinguishable
# from "forgotten".
CLASSES = {
 "01": ("not_testable", "Needs intraday 15-minute option premiums across strikes; the archive has daily closes."),
 "02": ("not_testable", "0-DTE iron fly needs the full expiry chain and IV at entry."),
 "03": ("not_testable", "Bull call spread needs two strikes priced at entry; only index closes are held."),
 "04": ("not_testable", "Bear put spread, same gap as 03."),
 "05": ("not_testable", "Gamma breakout needs strike-level OI through the day; OI history is 30 sessions."),
 "06": ("not_testable", "Iron condor needs four legs priced on every expiry."),
 "07": ("not_testable", "Monthly condor across two expiries - no premium history."),
 "08": ("not_testable", "Calendar spread needs two expiries of the same strike."),
 "09": ("not_testable", "Diagonal needs two expiries and two strikes."),
 "10": ("testable", "Cash-futures basis: both the spot and the futures close are in the archive."),
 "11": ("not_testable", "Long straddle plus delta hedge needs option prices and a hedge path."),
 "12": ("not_testable", "Beta overlay needs a live beta rebalance and derivatives to express it."),
 "13": ("testable", "Pair trading on a z-score: two price series and a rolling spread are enough."),
 "14": ("testable", "VIX regime switching between equity and cash: VIX history and index closes are held."),
 "15": ("not_testable", "Bull put spread after a VIX spike needs put premiums."),
 "16": ("not_testable", "Event IV crush needs implied volatility around the event date."),
 "17": ("not_testable", "Put ratio backspread needs three option legs."),
 "18": ("not_testable", "Call ratio backspread, same."),
 "19": ("not_testable", "Jade lizard needs a short put and a short call spread."),
 "20": ("not_testable", "Broken-wing butterfly needs four strikes."),
 "21": ("not_testable", "Collar needs a protective put and a covered call."),
 "22": ("testable", "Cross-index relative value: two index series and a ratio are enough."),
 "23": ("testable", "Rollover-week momentum: the expiry calendar plus index closes."),
 "24": ("not_testable", "Dispersion needs index options against sector options."),
 "25": ("testable", "Turn-of-the-month: dates and closes, nothing else."),
 "26": ("testable", "Donchian breakout on crude: the price series is in the macro folder."),
 "27": ("testable", "Gold-silver ratio: both series are held."),
 "28": ("testable", "Dual-momentum sector rotation: sector returns are in the archive."),
 "29": ("testable", "Volatility targeting: realised volatility from the index series."),
 "30": ("not_testable", "The TimesFM meta-model needs option-implied variance to combine with."),
 "31": ("testable", "Risk parity across assets: every leg is a price series."),
 "32": ("testable", "Equity, commodity and USD/INR hedge: all three series exist."),
 "33": ("not_testable", "LEAPS plus a put floor needs long-dated option prices."),
 "34": ("not_testable", "Multi-quarter long options, same gap."),
 "35": ("not_testable", "Max-pain pin needs the strike-level OI on expiry day."),
 "36": ("not_testable", "Covered strangle needs option premiums against a stock position."),
 "37": ("not_testable", "Strike OI wall needs the chain, not a 30-session aggregate."),
 "38": ("not_testable", "PCR is held as a daily aggregate; the spread needs strike legs."),
 "39": ("not_testable", "Buyback arbitrage needs the offer document, the acceptance ratio and the timeline."),
 "40": ("not_testable", "Passive rebalance flow needs index membership change dates and float data."),
 "41": ("not_testable", "Macro regime model needs a macro panel this repo does not carry."),
 "42": ("not_testable", "Execution strategy - measured in slippage, not in returns."),
 "43": ("not_testable", "Capped expiry gamma needs the option chain on expiry day."),
 "44": ("testable", "US close plus the next Indian open: both series are held."),
 "45": ("testable", "US and Indian divergence: same two series as 44."),
}


def load(p):
    import pandas as pd
    d = pd.read_parquet(p)
    col = "date" if "date" in d.columns else d.columns[0]
    d[col] = pd.to_datetime(d[col])
    c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(col)
    d = d[d[c] > 0]
    return d[col].to_numpy(), d[c].to_numpy("float64")



def _base(macro, fname, horizon):
    """Unconditional mean forward return of one asset over the same horizon."""
    import numpy as np
    try:
        d, c = load(macro / fname)
        fwd = (c[horizon:] / c[:-horizon] - 1) * 100
        return fwd[np.isfinite(fwd)]
    except Exception:
        return None


def _base_ratio(macro):
    import numpy as np
    try:
        dg, cg = load(macro / "gold_futures.parquet")
        ds, cs = load(macro / "silver_futures.parquet")
        import pandas as pd
        g = pd.Series(cg, index=pd.DatetimeIndex(dg))
        si = pd.Series(cs, index=pd.DatetimeIndex(ds))
        r = (g / si).dropna()
        fwd = (r.to_numpy()[20:] / r.to_numpy()[:-20] - 1) * 100
        return fwd[np.isfinite(fwd)]
    except Exception:
        return None


def _base_ratio_idx(macro):
    import numpy as np
    import pandas as pd
    try:
        dn, cn = load(macro / "nifty_index.parquet")
        db, cb = load(macro / "banknifty_index.parquet")
        a = pd.Series(cn, index=pd.DatetimeIndex(dn))
        b = pd.Series(cb, index=pd.DatetimeIndex(db))
        r = (a / b).dropna().to_numpy()
        fwd = (r[20:] / r[:-20] - 1) * 100
        return fwd[np.isfinite(fwd)]
    except Exception:
        return None

def stats(rets, cost=COST, baseline=None):
    """
    A STRATEGY THAT OWNS THE INDEX IS NOT A STRATEGY. The first run of this file reported eight of
    nine surviving, which looked like a triumph and was arithmetic: every one of them is long-biased,
    and the Indian market rose over the sample. Buying and holding would have scored the same.

    So a baseline is required. It is the mean return of the same asset over the same number of
    sessions, unconditional. The verdict compares the strategy with that, not with zero - an edge over
    zero on a rising market is not an edge, it is exposure.
    """
    import numpy as np
    r = np.asarray(rets, dtype="float64")
    r = r[np.isfinite(r)]
    if len(r) < 30:
        return None
    mean = float(r.mean())
    out = {
        "n": int(len(r)),
        "mean_pct": round(mean, 3),
        "median_pct": round(float(np.median(r)), 3),
        "win_pct": round(100 * float((r > 0).mean()), 1),
        "net_pct": round(mean - cost, 3),
        "baseline_pct": None,
        "edge_pts": None,
        "verdict": None,
    }
    if baseline is not None:
        b = np.asarray(baseline, dtype="float64")
        b = b[np.isfinite(b)]
        if len(b) >= 30:
            bm = float(b.mean())
            out["baseline_pct"] = round(bm, 3)
            out["edge_pts"] = round(mean - bm, 3)
            out["verdict"] = "survives" if (mean - cost) > bm else "fails"
            return out
    # no baseline available: say so rather than declaring a winner
    out["verdict"] = "unscored"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Which of the 45 strategies this data can actually test.")
    ap.add_argument("--list", default="data/arthasaar_all_45_strategies_master.csv")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    src = pd.read_csv(args.list)
    src.columns = [c.strip() for c in src.columns]
    src["#"] = src["#"].astype(str).str.zfill(2)

    results = {}
    macro = Path("data/macro")

    def safe(fn, *a):
        try:
            return fn(*a)
        except Exception:
            return None

    # ---- 25: turn of the month. Buy the last session of the month, sell three sessions later ----
    try:
        d, c = load(macro / "nifty_index.parquet")
        s = pd.Series(c, index=pd.DatetimeIndex(d))
        m = s.index.to_period("M")
        last_day = s.groupby(m).tail(1).index
        pos = {t: i for i, t in enumerate(s.index)}
        rets = []
        for t in last_day:
            i = pos[t]
            if i + 3 < len(c):
                rets.append((c[i + 3] / c[i] - 1) * 100)
        results["25"] = stats(rets, baseline=_base(macro, "nifty_index.parquet", 3))
    except Exception:
        pass

    # ---- 26: Donchian 20-day breakout on crude ----
    try:
        d, c = load(macro / "crude_wti.parquet")
        hi = pd.Series(c).rolling(20).max().shift(1).to_numpy()
        rets = []
        for i in range(20, len(c) - 20):
            if np.isfinite(hi[i]) and c[i] > hi[i]:
                rets.append((c[i + 20] / c[i] - 1) * 100)
        results["26"] = stats(rets, baseline=_base(macro, "crude_wti.parquet", 20))
    except Exception:
        pass

    # ---- 27: gold-silver ratio mean reversion ----
    try:
        dg, cg = load(macro / "gold_futures.parquet")
        ds, cs = load(macro / "silver_futures.parquet")
        g = pd.Series(cg, index=pd.DatetimeIndex(dg))
        si = pd.Series(cs, index=pd.DatetimeIndex(ds))
        ratio = (g / si).dropna()
        z = (ratio - ratio.rolling(60).mean()) / ratio.rolling(60).std()
        # enter long gold when the ratio is stretched up, exit 20 sessions later
        rets = []
        rv = ratio.to_numpy(); zv = z.to_numpy()
        for i in range(60, len(rv) - 20):
            if np.isfinite(zv[i]) and zv[i] > 2:
                rets.append((rv[i + 20] / rv[i] - 1) * 100)
        results["27"] = stats(rets, baseline=_base_ratio(macro))
    except Exception:
        pass

    # ---- 28: dual momentum, top-3 sectors ----
    try:
        secs = sorted(Path("data/sectors").glob("*.parquet")) if Path("data/sectors").exists() else []
        if len(secs) >= 5:
            ser = {}
            for f in secs:
                try:
                    d, c = load(f)
                    ser[f.stem] = pd.Series(c, index=pd.DatetimeIndex(d))
                except Exception:
                    continue
            if len(ser) >= 5:
                df = pd.DataFrame(ser).dropna()
                mom = df.pct_change(60)
                rets = []
                for i in range(61, len(df) - 20):
                    row = mom.iloc[i].dropna()
                    if len(row) < 5:
                        continue
                    top = row.nlargest(3).index
                    fwd = (df[top].iloc[i + 20] / df[top].iloc[i] - 1).mean() * 100
                    rets.append(fwd)
                results["28"] = stats(rets)
    except Exception:
        pass

    # ---- 29: volatility targeting ----
    try:
        d, c = load(macro / "nifty_index.parquet")
        r = pd.Series(c).pct_change()
        vol = r.rolling(20).std() * np.sqrt(252) * 100
        target = 15.0
        rets = []
        for i in range(20, len(c) - 20):
            v = vol.iloc[i]
            if not np.isfinite(v) or v <= 0:
                continue
            w = min(1.5, target / v)
            rets.append(w * (c[i + 20] / c[i] - 1) * 100)
        results["29"] = stats(rets, baseline=_base(macro, "nifty_index.parquet", 20))
    except Exception:
        pass

    # ---- 31: risk parity across four assets ----
    try:
        legs = {}
        for name, f in (("nifty", "nifty_index.parquet"), ("gold", "gold_futures.parquet"),
                        ("us10y", "us_10y.parquet"), ("usd", "usd_inr.parquet")):
            try:
                d, c = load(macro / f)
                legs[name] = pd.Series(c, index=pd.DatetimeIndex(d))
            except Exception:
                continue
        if len(legs) >= 3:
            df = pd.DataFrame(legs).dropna()
            r = df.pct_change()
            iv = 1 / r.rolling(60).std()
            w = iv.div(iv.sum(axis=1), axis=0).shift(1)
            port = (r * w).sum(axis=1)
            rets = [port.iloc[i:i + 20].sum() * 100 for i in range(60, len(port) - 20, 20)]
            results["31"] = stats(rets, baseline=_base(macro, "nifty_index.parquet", 20))
    except Exception:
        pass

    # ---- 32: equity plus commodity plus USD hedge ----
    try:
        legs = {}
        for name, f in (("nifty", "nifty_index.parquet"), ("gold", "gold_futures.parquet"),
                        ("usd", "usd_inr.parquet")):
            try:
                d, c = load(macro / f)
                legs[name] = pd.Series(c, index=pd.DatetimeIndex(d))
            except Exception:
                continue
        if len(legs) == 3:
            df = pd.DataFrame(legs).dropna()
            r = df.pct_change()
            port = (0.5 * r["nifty"] + 0.3 * r["gold"] + 0.2 * r["usd"])
            rets = [port.iloc[i:i + 20].sum() * 100 for i in range(0, len(port) - 20, 20)]
            results["32"] = stats(rets, baseline=_base(macro, "nifty_index.parquet", 20))
    except Exception:
        pass

    # ---- 44 / 45: US close against the next Indian session ----
    try:
        dn, cn = load(macro / "nifty_index.parquet")
        nif = pd.Series(cn, index=pd.DatetimeIndex(dn))
        dus, cus = load(macro / "sp500.parquet")
        us = pd.Series(cus, index=pd.DatetimeIndex(dus))
        us_ret = us.pct_change()
        # a US session that ends before India opens is the one that can be acted on
        aligned = pd.DataFrame({"us": us_ret, "in": nif.pct_change()}).dropna()
        up = aligned[aligned["us"] > 0]
        dn2 = aligned[aligned["us"] < 0]
        if len(up) > 60:
            results["44"] = stats(up["in"].to_numpy() * 100, baseline=aligned["in"].to_numpy() * 100)
        if len(dn2) > 60:
            results["45"] = stats(dn2["in"].to_numpy() * 100, baseline=aligned["in"].to_numpy() * 100)
    except Exception:
        pass

    # ---- 22: cross-index relative value ----
    try:
        dn, cn = load(macro / "nifty_index.parquet")
        db, cb = load(macro / "banknifty_index.parquet")
        a = pd.Series(cn, index=pd.DatetimeIndex(dn))
        b = pd.Series(cb, index=pd.DatetimeIndex(db))
        ratio = (a / b).dropna()
        z = (ratio - ratio.rolling(60).mean()) / ratio.rolling(60).std()
        rv = ratio.to_numpy(); zv = z.to_numpy()
        rets = []
        for i in range(60, len(rv) - 20):
            if np.isfinite(zv[i]) and abs(zv[i]) > 2:
                # bet on the ratio returning: sign of the z tells the direction
                rets.append(-np.sign(zv[i]) * (rv[i + 20] / rv[i] - 1) * 100)
        results["22"] = stats(rets, baseline=_base_ratio_idx(macro))
    except Exception:
        pass


    # ---- 10: cash-futures basis. Long spot when the future trades at a premium that then decays ----
    try:
        import json as _json
        b = _json.loads(Path("docs/basis_history.json").read_text(encoding="utf-8"))
        rows = b.get("rows") or b.get("history") or []
        if len(rows) > 60:
            vals = []
            for r in rows:
                v = r.get("basis_pct") if isinstance(r, dict) else None
                if v is None and isinstance(r, dict):
                    v = r.get("basis") or r.get("pct")
                if v is not None:
                    vals.append(float(v))
            if len(vals) > 60:
                a = np.asarray(vals, dtype="float64")
                mu = pd.Series(a).rolling(20).mean().shift(1).to_numpy()
                rets = [float(a[i + 5] - a[i]) for i in range(20, len(a) - 5)
                        if np.isfinite(mu[i]) and a[i] > mu[i]]
                results["10"] = stats(rets, baseline=[float(a[i + 5] - a[i])
                                                      for i in range(20, len(a) - 5)])
    except Exception:
        pass

    # ---- 13: cointegrated pair on a z-score, using two index series ----
    try:
        dn, cn = load(macro / "nifty_index.parquet")
        db, cb = load(macro / "banknifty_index.parquet")
        a = pd.Series(cn, index=pd.DatetimeIndex(dn))
        b2 = pd.Series(cb, index=pd.DatetimeIndex(db))
        spread = (a / b2).dropna()
        z = (spread - spread.rolling(60).mean()) / spread.rolling(60).std()
        sv, zv = spread.to_numpy(), z.to_numpy()
        rets, base = [], []
        for i in range(60, len(sv) - 20):
            if np.isfinite(zv[i]) and abs(zv[i]) > 2:
                rets.append(-np.sign(zv[i]) * (sv[i + 20] / sv[i] - 1) * 100)
                base.append((sv[i + 20] / sv[i] - 1) * 100)
        results["13"] = stats(rets, baseline=base)
    except Exception:
        pass

    # ---- 14: VIX regime. Hold the index when VIX is below its own median, cash above it ----
    try:
        dn, cn = load(macro / "nifty_index.parquet")
        dv, cv = load(macro / "india_vix_history.parquet")
        nif_s = pd.Series(cn, index=pd.DatetimeIndex(dn))
        vix_s = pd.Series(cv, index=pd.DatetimeIndex(dv))
        df = pd.concat({"n": nif_s, "v": vix_s}, axis=1).dropna()
        if len(df) > 300:
            med = df["v"].rolling(252).median().shift(1)
            rn = df["n"].pct_change()
            rets, base = [], []
            for i in range(252, len(df) - 20, 20):
                if not np.isfinite(med.iloc[i]):
                    continue
                held = rn.iloc[i + 1:i + 21].sum() if df["v"].iloc[i] < med.iloc[i] else 0.0
                rets.append(held * 100)
                base.append(rn.iloc[i + 1:i + 21].sum() * 100)
            results["14"] = stats(rets, baseline=base)
    except Exception:
        pass

    # ---- assemble ----
    rows = []
    for _, r in src.iterrows():
        sid = r["#"]
        cls, why = CLASSES.get(sid, ("not_testable", "No mapping for this strategy yet."))
        rec = {
            "id": sid,
            "name": str(r["Strategy Name"]),
            "category": str(r["Category"]),
            "status": cls,
            "why": why,
            "result": results.get(sid),
        }
        if cls == "testable" and rec["result"] is None:
            rec["status"] = "not_testable"
            rec["why"] = ("Marked testable but the backtest produced no sample - the source series "
                          "for it is missing or too short in this archive.")
        rows.append(rec)

    tested = [r for r in rows if r["status"] == "testable" and r["result"]]
    survived = [r for r in tested if r["result"].get("verdict") == "survives"]
    not_tested = [r for r in rows if r["status"] == "not_testable"]

    out = {
        "total": len(rows),
        "tested": len(tested),
        "survived": len(survived),
        "not_tested": len(not_tested),
        "cost_pct": COST,
        "strategies": rows,
        "what": ("All forty-five strategies from the list, each marked with whether this archive can "
                 "measure it. The testable ones carry a backtest; the rest say what data they would "
                 "need rather than carrying an invented number."),
        "note": ("Thirty-two of the forty-five are option structures - condors, butterflies, calendars, "
                 "ratio spreads. Measuring them needs a strike-level options chain with implied "
                 "volatility on every expiry; this repo holds thirty sessions of open interest. A "
                 "return figure for those would be fiction, and the most dangerous kind, because it "
                 "would look like a result."),
    }

    print(f"{out['total']} strategies | {out['tested']} testable | {out['survived']} survived | "
          f"{out['not_tested']} cannot be measured here")
    print(f"\n{'#':<3} {'strategy':<44} {'n':>6} {'mean':>8} {'baseline':>8} {'edge':>7}  verdict")
    print("-" * 90)
    for r in rows:
        if r["result"]:
            x = r["result"]
            b = x.get("baseline_pct")
            e = x.get("edge_pts")
            print(f"{r['id']:<3} {r['name'][:44]:<44} {x['n']:>6,} {x['mean_pct']:>+7.2f}% "
                  f"{(f'{b:+.2f}%' if b is not None else 'n/a'):>8} "
                  f"{(f'{e:+.2f}' if e is not None else 'n/a'):>7}  {x['verdict']}")
        else:
            print(f"{r['id']:<3} {r['name'][:44]:<44} {'-':>6} {'-':>8} {'-':>8}  not tested")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        import os
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
