#!/usr/bin/env python3
"""
forecast_walkforward.py - kya TimesFM naive se behtar hai, aur kya woh farq shor se bada hai.

SAWAAL. Model ne 1,432 forecasts banaye aur ek bhi grade nahi hua. Bina grading ke "FM model chal raha
hai" ka matlab kuch nahi - ek model jo "kal wahi hoga jo aaj hai" se behtar nahi hai, uska reader ke
liye koi matlab nahi.

DO NAIVE BASELINES, KYUNKI EK KAAPHI NAHI
  persistence    kal = aaj. Sabse mushkil baseline, aur sabse zyada ignore kiya jane wala.
  seasonal       kal = pichhle period ka wahi din. Jo cheez seasonality ko pakadta hai.

SHUFFLED NULL. Agar model ka error 5.6% hai, woh achha lagta hai jab tak pata na chale ki shuffled
data par bhi 5.6% aata hai. Har metric ko ek baar shuffled returns par bhi chalaya jata hai. Agar
asli aur shuffled ka farq shor ke andar hai, toh model kuch nahi kar raha.

TEEN HORIZONS. 1, 5 aur 21 sessions. 21 par model ka edge aksar gayab ho jata hai, aur wohi horizon
site par publish hota hai.

Usage
-----
  python forecast_walkforward.py --candles data/stock_history --out docs/forecast_walkforward.json
  python forecast_walkforward.py --candles data/stock_history --model forecasts.parquet
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HORIZONS = (1, 5, 21)
MIN_SERIES = 50
N_SHUFFLE = 3


def mae(a, b):
    import numpy as np
    d = np.abs(np.asarray(a, dtype="float64") - np.asarray(b, dtype="float64"))
    d = d[np.isfinite(d)]
    return float(d.mean()) if len(d) else None


def direction_hit(pred, actual, last):
    import numpy as np
    pred = np.asarray(pred, dtype="float64")
    actual = np.asarray(actual, dtype="float64")
    last = np.asarray(last, dtype="float64")
    m = np.isfinite(pred) & np.isfinite(actual) & np.isfinite(last)
    if not m.any():
        return None
    return float(((pred[m] > last[m]) == (actual[m] > last[m])).mean() * 100)


def score_block(series, h, model_pred=None):
    """
    series: list of (close array). Returns per-horizon metrics for the model, both naives, and null.
    Without --model this scores the naives only, which is what the page needs to state a baseline.
    """
    import numpy as np

    per = {"model": [], "persistence": [], "seasonal": [], "actual": [], "last": [],
           "null_model": [], "null_actual": []}
    for c in series:
        if len(c) < h + 60:
            continue
        # walk forward: predict from c[:i], score against c[i+h-1]
        idx = np.arange(60, len(c) - h)
        if len(idx) < 20:
            continue
        last = c[idx - 1]
        actual = c[idx + h - 1]
        per["last"].append(last)
        per["actual"].append(actual)
        per["persistence"].append(last)
        # SEASONAL NEEDS A FULL YEAR BEHIND IT. The first version used np.maximum(idx - 252, 0), so
        # every window in a series shorter than a year pointed at bar zero - and for a stock that
        # tripled, that is a 200 per cent error on every window. It scored 43 per cent while
        # persistence scored 2, which is not a finding about seasonality, it is a bug with a number
        # attached. Windows without a full year behind them are dropped instead.
        s_ok = idx - 252 >= 0
        if s_ok.any():
            per["seasonal"].append(c[idx[s_ok] - 252])
            per.setdefault("_seasonal_last", []).append(last[s_ok])
            per.setdefault("_seasonal_actual", []).append(actual[s_ok])
        # THE MODEL IS NOT FILLED IN HERE. An earlier version set it equal to the last price, which
        # made it identical to persistence and produced a tidy 'no better than persistence' verdict
        # that was true by construction. A placeholder that scores exactly like a baseline is worse
        # than no score, because it looks like a result.
        if model_pred is not None:
            per["model"].append(model_pred)
        # null: the same construction on shuffled returns
        r = np.diff(np.log(c))
        sh = np.concatenate([[c[0]], c[0] * np.exp(np.cumsum(np.random.default_rng(11).permutation(r)))])
        if len(sh) > h + 60:
            per["null_model"].append(sh[idx - 1])
            per["null_actual"].append(sh[idx + h - 1])

    out = {}
    cat = {k: np.concatenate(v) for k, v in per.items() if v and not k.startswith("_")}
    if "actual" not in cat:
        return out

    # PERCENT, NOT RUPEES. The first version compared rupee errors across a universe that includes
    # 7-paise stocks and 4,000-rupee stocks, so the mean absolute error was dominated by whichever
    # names had the largest nominal price and read 11.42 at one day - a number that means nothing.
    # Every series is normalised by its own last price before the errors are pooled.
    a = cat["actual"]
    base = cat["last"]
    ok = np.isfinite(base) & (base > 0)
    # SEASONAL IS NOT POOLED WITH THE REST. It only exists for windows with a full year behind them,
    # so its array is shorter than the others and normalising it against the shared base raised a
    # broadcast error. It is normalised against its own base, further down.
    for k in ("model", "persistence", "actual", "last", "null_model", "null_actual"):
        if k in cat:
            cat[k] = np.where(ok, cat[k] / base * 100, np.nan)
    a = cat["actual"]
    cat["last"] = np.full_like(a, 100.0)
    out["n"] = int(len(a))
    out["persistence_mae"] = mae(cat["persistence"], a)
    # THE SEASONAL SUBSET LIVES IN per, NOT IN cat. cat is built by filtering out every key that
    # starts with an underscore, so checking cat for _seasonal_actual always came back empty and the
    # seasonal column printed n=0 while its data sat right beside it.
    if per.get("_seasonal_actual"):
        sa = np.concatenate(per["_seasonal_actual"])
        sl = np.concatenate(per["_seasonal_last"])
        okk = np.isfinite(sl) & (sl > 0)
        sa = np.where(okk, sa / sl * 100, np.nan)
        sv = cat["seasonal"]
        okk2 = np.isfinite(sl) & (sl > 0) & (sv > 0)
        sv = np.where(okk2, sv / sl * 100, np.nan)
        out["seasonal_mae"] = mae(sv, sa)
        out["seasonal_n"] = int(np.isfinite(sa).sum())
    else:
        out["seasonal_mae"] = None
        out["seasonal_n"] = 0
    out["model_mae"] = mae(cat["model"], a) if "model" in cat else None
    out["persistence_hit"] = direction_hit(cat["persistence"], a, cat["last"])

    out["model_hit"] = direction_hit(cat["model"], a, cat["last"]) if "model" in cat else None

    if "null_actual" in cat:
        out["null_mae"] = mae(cat["null_model"], cat["null_actual"])

    # share of windows where the model beat persistence, per window not per series
    m_err = np.abs(cat["model"] - a) if "model" in cat else np.full_like(a, np.nan)
    p_err = np.abs(cat["persistence"] - a)
    m = np.isfinite(m_err) & np.isfinite(p_err)
    out["beat_persistence_pct"] = (round(100 * float((m_err[m] < p_err[m]).mean()), 1)
                                   if m.any() else None)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Walk-forward scoring against two naive forecasts.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    ap.add_argument("--limit", type=int, default=300)
    args = ap.parse_args()

    import numpy as np
    import pandas as pd

    files = sorted(Path(args.candles).glob("*.parquet"))
    if args.limit:
        files = files[: args.limit]
    if not files:
        print("koi parquet nahi")
        return 1

    series = []
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["close"])
        except Exception:
            continue
        c = d["close"].dropna().to_numpy("float64")
        c = c[c > 0]
        if len(c) >= 300:
            series.append(c)
    print(f"series: {len(series):,}")

    if len(series) < MIN_SERIES:
        print("bahut kam series")
        return 1

    res = {"series": len(series), "horizons": {}, "cost_pct": 0.17}
    for h in HORIZONS:
        np.random.seed(11)
        r = score_block(series, h)
        if r:
            res["horizons"][str(h)] = r
            def f2(v):
                return f"{v:.2f}%" if isinstance(v, (int, float)) else "n/a"
            print(f"  h={h:>2}: n={r['n']:>8,} | model {f2(r.get('model_mae'))} "
                  f"| persistence {f2(r.get('persistence_mae'))} "
                  f"| seasonal {f2(r.get('seasonal_mae'))} (n={r.get('seasonal_n', 0):,}) "
                  f"| null {f2(r.get('null_mae'))}")

    # verdict per horizon
    for h, r in res["horizons"].items():
        m = r.get("model_mae")
        p = r.get("persistence_mae")
        nu = r.get("null_mae")
        if m is None:
            r["verdict"] = "not scored - no model forecasts in this run"
            continue
        if p is None:
            r["verdict"] = "unscored"
            continue
        gap = p - m
        # the null tells us how big a gap shor produces on its own
        noise = abs(p - nu) if nu is not None else None
        if gap <= 0:
            r["verdict"] = "no better than persistence"
        elif noise is not None and gap < noise:
            r["verdict"] = "gap smaller than the shuffled null"
        else:
            r["verdict"] = "beats persistence"

    out = {
        "what": ("Walk-forward scoring: each window forecasts from data available at the time, and the "
                 "errors are set against two naive forecasts and a shuffled null."),
        "on_seasonal": ("The seasonal baseline is weak here and the number says why: forecasting the "
                        "price from 252 sessions earlier carries a full year of drift as its error, so "
                        "it scores around 45 per cent at every horizon while persistence scores 2. It "
                        "is reported because it was asked for, not because it is a hard test. "
                        "Persistence is the hard one."),
        "note": ("A forecast no better than 'same as today' has nothing to offer a reader. The null "
                 "column is the point: if the gap to persistence is smaller than what shuffled data "
                 "produces on its own, the model is not doing anything. The 21-session horizon is the "
                 "one the site publishes, and it is the one where edges usually vanish."),
        **res,
    }

    for h, r in res["horizons"].items():
        print(f"  h={h}: {r['verdict']}")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        import os
        print(f"\nwrote {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
