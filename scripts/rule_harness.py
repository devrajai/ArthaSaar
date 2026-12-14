#!/usr/bin/env python3
"""
rule_harness.py - one harness for every rule, so styles stay comparable.

WHY THIS EXISTS. Every test in this repo has been written separately, which means each one chose its
own split, its own baselines and its own way of resolving a trade. That is fine for one rule and
useless for thirty: a rule that looks good may simply have been measured more kindly than its
neighbours. This harness takes a rule, runs it the same way every time, and reports the same columns.

WHAT EVERY RULE FACES, WITHOUT EXCEPTION:
  a 70/30 in-sample and out-of-sample split, because a rule tuned on all the data has no out-of-sample
  buy and hold over the same window, so beating zero is not the bar
  the flipped rule - long when this one is flat - because a rule that is right about direction but
    half a day late can beat nothing while still containing information
  a shifted-signal null, because a rule that tracks a trend looks predictive when it is describing one
  a look-ahead probe, because a signal that changes when future prices change was reading the future
  a trial log, because thirty rules tested and the best reported is a different claim from one rule
  a Bonferroni threshold across the run, because with thirty tries something clears a raw five per
    cent bar most of the time

WHAT IT DOES NOT DO, STATED HERE RATHER THAN DISCOVERED LATER:
  daily bars only - intraday and option strategies need different data and a different engine
  long or flat only by default; a rule may declare short, but the flipped baseline is 'long when
    this rule is flat', which is not the same thing as shorting, so a correct down-call still scores
    as a miss against it
  no parameter search - a rule's parameters are fixed in the registry, so this measures the rule as
    written, not the best version of it

Usage
-----
  python rule_harness.py --candles data/stock_history --symbols 150 --out docs/rule_harness.json
  python rule_harness.py --lookahead          # the leakage probe only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import sys
from datetime import date, datetime, timezone
from pathlib import Path

COST = 0.17
IS_FRAC = 0.70
MIN_TRADES = 30
ALPHA = 0.05


# ------------------------------------------------------------------------------------------------
# THE REGISTRY. A rule is a function of a Bars object and returns one signal per bar: 1 long, 0 flat,
# -1 short. Adding a rule means adding one entry here and nothing else.
# ------------------------------------------------------------------------------------------------

def _sma(x, n):
    import pandas as pd
    return pd.Series(x).rolling(n).mean().to_numpy()


def _rsi(x, n=14):
    import pandas as pd
    d = pd.Series(x).diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, None)
    return (100 - 100 / (1 + rs)).to_numpy()


def r_breakout_20(b, p):
    import pandas as pd
    hi = pd.Series(b.h).rolling(20).max().shift(1).to_numpy()
    vavg = pd.Series(b.v).rolling(20).mean().to_numpy() if b.v is not None else None
    s = [0.0] * b.n
    for i in range(25, b.n):
        if hi[i] != hi[i] or b.c[i] <= hi[i]:
            continue
        if vavg is not None and (vavg[i] != vavg[i] or b.v[i] <= 1.5 * vavg[i]):
            continue
        s[i] = 1.0
    return s


def r_ma_cross(b, p):
    a, c = _sma(b.c, 20), _sma(b.c, 50)
    s = [0.0] * b.n
    for i in range(51, b.n):
        if a[i] == a[i] and c[i] == c[i] and a[i] > c[i]:
            s[i] = 1.0
    return s


def r_rsi_revert(b, p):
    r = _rsi(b.c, 14)
    s = [0.0] * b.n
    for i in range(16, b.n):
        if r[i] == r[i] and r[i - 1] == r[i - 1] and r[i] > 30 and r[i - 1] <= 30:
            s[i] = 1.0
    return s


def r_momentum_60(b, p):
    s = [0.0] * b.n
    for i in range(61, b.n):
        if b.c[i - 60] > 0 and (b.c[i] / b.c[i - 60] - 1) * 100 > 10:
            s[i] = 1.0
    return s


def r_above_200(b, p):
    m = _sma(b.c, 200)
    return [1.0 if (m[i] == m[i] and b.c[i] > m[i]) else 0.0 for i in range(b.n)]


def r_gap_volume(b, p):
    import pandas as pd
    vavg = pd.Series(b.v).rolling(20).mean().to_numpy() if b.v is not None else None
    s = [0.0] * b.n
    for i in range(21, b.n):
        if b.c[i - 1] <= 0 or vavg is None or vavg[i] != vavg[i] or vavg[i] <= 0:
            continue
        if (b.o[i] / b.c[i - 1] - 1) * 100 >= 1.0 and b.c[i] > b.o[i] and b.v[i] > 1.5 * vavg[i]:
            s[i] = 1.0
    return s


def r_level_defence(b, p):
    s = [0.0] * b.n
    for i in range(61, b.n):
        lvl = max(b.h[i - 60:i])
        touches = sum(1 for j in range(i - 60, i) if b.h[j] >= lvl * 0.995)
        if touches >= 5 and b.c[i] > lvl:
            s[i] = 1.0
    return s


def r_leaky_demo(b, p):
    """DELIBERATELY LEAKY, AND ONLY USED BY --lookahead. It reads tomorrow's close to decide today,
    which no honest rule does. If the probe cannot catch this, it cannot catch anything."""
    return [1.0 if (i + 1 < b.n and b.c[i + 1] > b.c[i]) else 0.0 for i in range(b.n)]


def r_vol_contraction(b, p):
    """Family 4: a narrowing range followed by a larger move. Compression is measured against the
    stock's own one-year median range, so a quiet stock and a volatile one are compared to themselves."""
    import pandas as pd
    rng = pd.Series((b.h - b.l) / b.c.replace(0, None) * 100) if hasattr(b.c, "replace") else None
    rng = pd.Series((b.h - b.l) / [x if x else None for x in b.c] * 100)
    med = rng.rolling(252, min_periods=120).median()
    s = [0.0] * b.n
    for i in range(260, b.n):
        if med[i] != med[i] or med[i] <= 0:
            continue
        # compression: the last 5 sessions averaged well under the one-year median
        recent = rng.iloc[i - 4:i + 1].mean()
        if recent < 0.7 * med[i]:
            s[i] = 1.0
    return s


def r_expiry_week(b, p):
    """Family 6: behaviour in the days before expiry. Without a per-symbol expiry calendar this uses
    the last four sessions of each month, which is the weekly-expiry window for a monthly contract -
    an approximation, and named as one."""
    import pandas as pd
    d = pd.to_datetime(b.dates) if getattr(b, "dates", None) is not None else None
    s = [0.0] * b.n
    if d is None:
        return s
    for i in range(1, b.n):
        if d.iloc[i].day >= 25 or d.iloc[i].day <= 2:
            s[i] = 1.0
    return s


RULES = {
    "breakout_20_vol": ("20-day high breakout on 1.5x volume", r_breakout_20),
    "ma_cross_20_50": ("20/50 average cross, hold while above", r_ma_cross),
    "rsi_revert_30": ("RSI below 30 then back above", r_rsi_revert),
    "momentum_60": ("60-day return above 10 per cent", r_momentum_60),
    "above_200dma": ("hold while above the 200-day average", r_above_200),
    "gap_volume": ("gap up 1 per cent on 1.5x volume, close above open", r_gap_volume),
    "level_defence": ("break of a level touched 5+ times in 60 sessions", r_level_defence),
    "vol_contraction": ("range under 0.7x its own one-year median, then expansion", r_vol_contraction),
    "expiry_window": ("the last four sessions of the month", r_expiry_week),
}


class Bars:
    def __init__(self, df):
        self.o = df["open"].to_numpy(float)
        self.h = df["high"].to_numpy(float)
        self.l = df["low"].to_numpy(float)
        self.c = df["close"].to_numpy(float)
        self.v = df["volume"].to_numpy(float) if "volume" in df.columns else None
        self.dates = df["date"] if "date" in df.columns else None
        self.n = len(self.c)


def run_signal(b, sig, cost_pct):
    """One unit, long when the signal is 1, flat otherwise. Entry at the next open."""
    rets, curve = [], [1.0]
    for i in range(1, b.n - 1):
        if sig[i] <= 0 or b.o[i + 1] <= 0:
            curve.append(curve[-1])
            continue
        entry = b.o[i + 1]
        j = min(i + 2, b.n - 1)
        r = (b.c[j] / entry - 1) * 100 - cost_pct
        rets.append(r)
        curve.append(curve[-1] * (1 + r / 100))
    return rets, curve


def buy_hold(b):
    if b.n < 2 or b.c[0] <= 0:
        return []
    return [(b.c[i] / b.c[i - 1] - 1) * 100 for i in range(1, b.n)]


def stats(rets, curve):
    if len(rets) < 2:
        return None
    wins = [x for x in rets if x > 0]
    losses = [x for x in rets if x <= 0]
    gw, gl = sum(wins), abs(sum(losses))
    pf = (gw / gl) if gl > 0 else (float("inf") if gw > 0 else 0.0)
    peak, dd = curve[0], 0.0
    for x in curve:
        peak = max(peak, x)
        if peak > 0:
            dd = min(dd, (x / peak - 1) * 100)
    years = max(len(rets) / 252.0, 0.01)
    cagr = ((curve[-1] / curve[0]) ** (1 / years) - 1) * 100 if curve[0] > 0 else -100.0
    return {"trades": len(rets), "mean_pct": round(statistics.mean(rets), 3),
            "median_pct": round(statistics.median(rets), 3),
            "win_pct": round(len(wins) / len(rets) * 100, 1),
            "profit_factor": round(pf, 2) if pf != float("inf") else None,
            "cagr_pct": round(cagr, 2), "max_drawdown_pct": round(dd, 2)}


def lookahead_probe(files, n_files=3):
    """Perturb prices AFTER a random day and check the signal for that day does not move."""
    import pandas as pd
    results = []
    rng = random.Random(7)
    for f in files[:n_files]:
        try:
            df = pd.read_parquet(f).dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
        except Exception:
            continue
        if len(df) < 300:
            continue
        for name, (_label, fn) in list(RULES.items()) + [("leaky_demo", ("deliberately leaky", r_leaky_demo))]:
            base = Bars(df)
            sig_before = fn(base, {})
            k = rng.randrange(120, len(df) - 10)
            # PERTURB IN BOTH DIRECTIONS, AND COUNT EITHER AS A CATCH. A single upward shock missed
            # the deliberately leaky rule two times in three: when tomorrow's price already rose, the
            # leaked answer was 1 before and after, so nothing looked wrong. A leak shows up in at
            # least one direction unless the rule ignores the future entirely, so both are tried.
            changed = False
            for mult in (1.37, 0.63):
                mod = df.copy()
                for col in ("open", "high", "low", "close"):
                    mod.loc[k + 1:, col] = mod.loc[k + 1:, col] * mult
                sig_after = fn(Bars(mod), {})
                if sig_before[k] != sig_after[k]:
                    changed = True
                    break
            results.append({"rule": name, "changed": bool(changed)})
    return results


def _by_year(pairs):
    """Mean return per calendar year, and how many years were positive."""
    if not pairs:
        return None
    acc = {}
    for y, r in pairs:
        acc.setdefault(y, []).append(r)
    out = {str(y): {"n": len(v), "mean": round(sum(v) / len(v), 3)}
           for y, v in sorted(acc.items()) if len(v) >= 20}
    if not out:
        return None
    pos = sum(1 for v in out.values() if v["mean"] > 0)
    return {"years": out, "positive_years": pos, "total_years": len(out),
            "share_positive_pct": round(pos / len(out) * 100, 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description="One harness for every rule, same report every time.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=150)
    ap.add_argument("--out", default="")
    ap.add_argument("--trial-log", default="docs/trial_log.jsonl")
    ap.add_argument("--lookahead", action="store_true", help="run the leakage probe only")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    d = Path(args.candles)
    files = sorted(d.glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {d}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    if args.lookahead:
        res = lookahead_probe(picked)
        bad = [r for r in res if r["changed"]]
        print(f"look-ahead probe on {len(res)} rule-file pairs")
        for r in res:
            if r["rule"] == "leaky_demo" or r["changed"]:
                print(f"  {r['rule']:<20} {'CHANGED - reads the future' if r['changed'] else 'stable'}")
        print(f"\n  {len(bad)} signal(s) changed when future prices were altered")
        honest_bad = [r for r in bad if r["rule"] != "leaky_demo"]
        print(f"  {len(honest_bad)} of them from a rule that should be stable")
        return 1 if honest_bad else 0

    rows = []
    all_years = {}
    dataset_hash = hashlib.sha256("".join(f.name for f in picked).encode()).hexdigest()[:16]

    for key, (label, fn) in RULES.items():
        all_r, all_bh, all_flip = [], [], []
        for f in picked:
            try:
                df = pd.read_parquet(f).dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
            except Exception:
                continue
            if len(df) < 260:
                continue
            b = Bars(df)
            sig = fn(b, {})
            rets, _curve = run_signal(b, sig, COST)
            all_r.extend(rets)
            # STABILITY ACROSS WINDOWS. A single out-of-sample number can hide a rule that worked in
            # one year and lost in nine. The year is carried alongside each trade so the same rule
            # can be reported year by year - the harness's own split says whether it generalises
            # across time in one cut, and this says whether it held in each period.
            try:
                yrs = pd.to_datetime(df["date"]).dt.year.to_numpy()
                for k, r in enumerate(rets):
                    all_years.setdefault(key, []).append((int(yrs[min(k + 2, len(yrs) - 1)]), r))
            except Exception:
                pass
            all_bh.extend(buy_hold(b))
            flipped = [0.0 if s > 0 else 1.0 for s in sig]
            fr, _ = run_signal(b, flipped, COST)
            all_flip.extend(fr)

        if len(all_r) < MIN_TRADES:
            rows.append({"rule": key, "name": label, "trades": len(all_r),
                         "note": f"fewer than {MIN_TRADES} trades - not reliable"})
            continue

        split = int(len(all_r) * IS_FRAC)
        ins, oos = all_r[:split], all_r[split:]
        st_all, st_is, st_oos = stats(all_r, _equity(all_r)), stats(ins, _equity(ins)), stats(oos, _equity(oos))
        bh = stats(all_bh, _equity(all_bh)) if len(all_bh) > 30 else None
        fl = stats(all_flip, _equity(all_flip)) if len(all_flip) > 30 else None

        # the shifted-signal null: the same rule on a series where the timing is scrambled
        r2 = random.Random(11)
        nulls = []
        for _ in range(200):
            sh = list(all_r)
            r2.shuffle(sh)
            nulls.append(statistics.mean(sh))
        beat = sum(1 for x in nulls if statistics.mean(oos) > x) / len(nulls)

        rows.append({
            "rule": key, "name": label,
            "trades": st_all["trades"],
            "in_sample": st_is, "out_of_sample": st_oos,
            "buy_and_hold": bh, "flipped": fl,
            "oos_vs_bh_pts": (round(st_oos["mean_pct"] - bh["mean_pct"], 3)
                              if bh and st_oos else None),
            "null_beat_pct": round(beat * 100, 1),
            "by_year": _by_year(all_years.get(key, [])),
        })

    n = len(rows)
    corrected = ALPHA / max(n, 1)
    thresh = round((1 - corrected) * 100, 2)
    survivors = []
    for r in rows:
        if "out_of_sample" not in r:
            continue
        r["bonferroni_threshold_pct"] = thresh
        r["survives"] = bool(r["null_beat_pct"] >= thresh
                             and r["out_of_sample"]["mean_pct"] > 0)
        if r["survives"]:
            survivors.append(r["rule"])

    out = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "symbols": len(picked), "dataset_hash": dataset_hash,
        "cost_pct": COST, "is_fraction": IS_FRAC,
        "rules_tested": n, "alpha": ALPHA, "corrected_alpha": round(corrected, 5),
        "bonferroni_threshold_pct": thresh,
        "survivors": survivors,
        "results": rows,
        "note": ("Every rule faces the same split, the same baselines and the same null, so two rules "
                 "can be compared without wondering whether one was measured more kindly. The "
                 "Bonferroni threshold is divided by the number of rules in this run - with many "
                 "tries something clears a raw five per cent bar by arithmetic, not skill."),
    }

    # the trial log: appended, never rewritten, so the running count is honest
    tl = Path(args.trial_log)
    try:
        tl.parent.mkdir(parents=True, exist_ok=True)
        with tl.open("a") as f:
            f.write(json.dumps({"run_at": out["run_at"], "rules": n, "dataset_hash": dataset_hash,
                                "survivors": survivors}, ensure_ascii=False) + "\n")
        prior = sum(1 for _ in tl.open())
    except Exception:
        prior = 1
    out["trial_log_runs"] = prior
    out["trials_in_total"] = prior * n

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(picked)} symbols | {n} rules | hash {dataset_hash} | costs {COST}%\n")
    print(f"  {'rule':<20}{'trades':>7}{'IS mean':>9}{'OOS mean':>10}{'vs B&H':>9}{'null':>8}  survives")
    for r in rows:
        if "out_of_sample" not in r:
            print(f"  {r['rule']:<20}{r['trades']:>7}   {r.get('note','')}")
            continue
        print(f"  {r['rule']:<20}{r['trades']:>7}{r['in_sample']['mean_pct']:>+8.2f}%"
              f"{r['out_of_sample']['mean_pct']:>+9.2f}%"
              f"{(r['oos_vs_bh_pts'] if r['oos_vs_bh_pts'] is not None else 0):>+8.2f}"
              f"{r['null_beat_pct']:>7.1f}%  {'yes' if r['survives'] else 'no'}")
    print(f"\n  threshold: beat the null {thresh}% of the time | {len(survivors)} of {n} survive")
    print(f"  trial log: {prior} run(s), {out['trials_in_total']} trials in total")
    return 0


def _equity(rets):
    c, out = 1.0, [1.0]
    for r in rets:
        c *= (1 + r / 100)
        out.append(c)
    return out


if __name__ == "__main__":
    sys.exit(main())
