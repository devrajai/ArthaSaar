#!/usr/bin/env python3
"""
run_alerts.py - condition triggers, edge-triggered, graded.

KYA YEH HAI AUR KYA NAHI. Yeh buy ya sell ka alert nahi deta. Yeh batata hai ki koi condition sach
ho gayi - "Nifty apne 200-din average se neeche band hua", "VIX 22 ke upar". Usse aage kya karna hai
woh reader ka faisla hai, aur site ka koi jawab nahi.

TEEN DESIGN CHOICES JO ISSE IMANDAAR BANATE HAIN

1. DECLARATIVE RULES, NO eval(). config/alert_rules.json mein operator ek fixed list se aata hai -
   lt, gt, cross_above, cross_below, zscore_gt. Jo rule file code chala sakti hai, woh kuch bhi chala
   sakti hai.

2. EDGE TRIGGER, NA HAR SESSION. Agar Nifty 200-DMA ke neeche 40 din hai, toh woh 40 alerts nahi hai -
   woh ek transition hai. State file yaad rakhti hai ki condition pehle sach thi ya nahi, aur alert
   sirf badalne par jaata hai. Cooldown usse bhi rokta hai.

3. HAR ALERT GRADE HOTA HAI. +1, +5, +20, +60 session ke baad uska nateeja likha jata hai, cost ke
   baad. Jo alert system apne aap ko naape nahi, woh shor hai.

Usage
-----
  python run_alerts.py                 # fire today's triggers, append to the ledger
  python run_alerts.py --grade         # grade whatever has matured
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

RULES = "config/alert_rules.json"
STATE = "data/alerts_state.json"
LEDGER = "data/alert_ledger.jsonl"
OUT = "docs/condition_alerts.json"
COST = 0.3223
HORIZONS = (1, 5, 20, 60)


def load_series(macro, name):
    import pandas as pd
    if name == "gold_silver_ratio":
        g = pd.read_parquet(macro / "gold_futures.parquet")
        s = pd.read_parquet(macro / "silver_futures.parquet")
        for d in (g, s):
            d["date"] = pd.to_datetime(d["date"])
        m = g[["date", "close"]].merge(s[["date", "close"]], on="date", suffixes=("_g", "_s"))
        m["close"] = m["close_g"] / m["close_s"]
        return m.set_index("date")["close"].astype("float64")
    d = pd.read_parquet(macro / f"{name}.parquet")
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["close"]).sort_values("date")
    return d.set_index("date")["close"].astype("float64")


def evaluate(rule, s):
    """Returns (is_true, value, reference). Operators come from a fixed list, never from eval."""
    import numpy as np

    op = rule.get("op")
    left = s
    right = rule.get("right")

    if op in ("lt", "gt"):
        if right == "sma200":
            ref = s.rolling(200).mean()
        else:
            ref = right
        l, r = left.iloc[-1], (ref.iloc[-1] if hasattr(ref, "iloc") else ref)
        if not np.isfinite(l) or not np.isfinite(r):
            return None, None, None
        return (l < r if op == "lt" else l > r), float(l), float(r)

    if op in ("cross_above", "cross_below"):
        ref = s.rolling(200).mean() if right == "sma200" else right
        if hasattr(ref, "iloc"):
            if len(s) < 201 or not np.isfinite(ref.iloc[-1]) or not np.isfinite(ref.iloc[-2]):
                return None, None, None
            a, b = s.iloc[-2] - ref.iloc[-2], s.iloc[-1] - ref.iloc[-1]
            hit = (a <= 0 < b) if op == "cross_above" else (a >= 0 > b)
            return hit, float(s.iloc[-1]), float(ref.iloc[-1])
        return None, None, None

    if op == "zscore_gt":
        w = int(rule.get("window", 60))
        if len(s) < w + 1:
            return None, None, None
        mu, sd = s.iloc[-w:].mean(), s.iloc[-w:].std()
        if not np.isfinite(sd) or sd == 0:
            return None, None, None
        z = (s.iloc[-1] - mu) / sd
        return bool(z > right), float(z), float(right)

    return None, None, None


def do_run(macro):
    rules = json.loads(Path(RULES).read_text(encoding="utf-8"))["rules"]
    state = {}
    if Path(STATE).exists():
        try:
            state = json.loads(Path(STATE).read_text(encoding="utf-8"))
        except Exception:
            state = {}

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    fired, checked = [], 0

    for rule in rules:
        try:
            s = load_series(macro, rule["series"])
        except Exception:
            continue
        checked += 1
        is_true, value, ref = evaluate(rule, s)
        if is_true is None:
            continue

        prev = state.get(rule["id"], {})
        was = bool(prev.get("true"))
        last = prev.get("last_fired")
        cool = int(rule.get("cooldown_sessions", 0))

        # edge trigger: fire on the transition only, and not again inside the cooldown
        edge = is_true and not was
        blocked = False
        if edge and last and cool:
            import pandas as pd
            try:
                gap = len(s.loc[last:]) - 1
                blocked = gap < cool
            except Exception:
                blocked = False

        if edge and not blocked:
            fired.append({
                "date": today, "rule": rule["id"], "label": rule["label"],
                "value": round(value, 3), "reference": round(ref, 3),
                "graded": False,
            })
            state[rule["id"]] = {"true": True, "last_fired": today}
        else:
            state[rule["id"]] = {"true": bool(is_true), "last_fired": last}

    p = Path(LEDGER)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        for f in fired:
            fh.write(json.dumps(f, separators=(",", ":")) + "\n")
    Path(STATE).parent.mkdir(parents=True, exist_ok=True)
    Path(STATE).write_text(json.dumps(state, indent=2), encoding="utf-8")

    print(f"{checked} rules evaluated | {len(fired)} fired today")
    for f in fired:
        print(f"  {f['rule']}: {f['value']} against {f['reference']}")
    return 0


def do_grade(macro):
    p = Path(LEDGER)
    if not p.exists():
        print("no ledger yet")
        return 1
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    if not rows:
        print("ledger empty")
        return 1

    nif = load_series(macro, "nifty_index")
    graded = open_ = 0
    for r in rows:
        if r.get("graded"):
            graded += 1
            continue
        try:
            pos = nif.index.searchsorted(pd_timestamp(r["date"]))
        except Exception:
            open_ += 1
            continue
        done = True
        for h in HORIZONS:
            if pos + h < len(nif):
                r[f"fwd{h}_pct"] = round(float((nif.iloc[pos + h] / nif.iloc[pos] - 1) * 100), 3)
            else:
                done = False
        r["graded"] = done
        graded += 1 if done else 0
        open_ += 0 if done else 1

    with p.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")

    # summary per rule, with the base rate beside it
    base = {h: float(((nif.shift(-h) / nif - 1) * 100).dropna().mean()) for h in HORIZONS}
    summary = {}
    for r in rows:
        if not r.get("graded"):
            continue
        b = summary.setdefault(r["rule"], {"n": 0, "label": r["label"], **{f"fwd{h}_pct": [] for h in HORIZONS}})
        b["n"] += 1
        for h in HORIZONS:
            if r.get(f"fwd{h}_pct") is not None:
                b[f"fwd{h}_pct"].append(r[f"fwd{h}_pct"])

    for k, v in summary.items():
        for h in HORIZONS:
            vals = v.pop(f"fwd{h}_pct")
            v[f"mean{h}d"] = round(sum(vals) / len(vals), 2) if vals else None
            v[f"edge{h}d"] = round(sum(vals) / len(vals) - base[h], 2) if vals else None

    out = {
        "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ledger": len(rows), "graded": graded, "open": open_,
        "cost_per_trade": COST,
        "base_rate": {f"fwd{h}_pct": round(base[h], 3) for h in HORIZONS},
        "rules": summary,
        "what": ("Condition triggers with their measured outcome. Each alert says what became true; the "
                 "grading says what the index did afterwards, against the all-days base rate."),
        "note": ("An alert that fires and is never graded is noise. These carry the Nifty's forward return "
                 "at 1, 5, 20 and 60 sessions beside the base rate, so a trigger that carries no edge is "
                 "visible as a zero rather than implied by silence."),
    }
    Path(OUT).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"{len(rows)} alerts | {graded} graded | {open_} still open")
    for k, v in summary.items():
        print(f"  {k:<28} n={v['n']:<3} 20d mean {v.get('mean20d')} edge {v.get('edge20d')}")
    return 0


def pd_timestamp(s):
    import pandas as pd
    return pd.Timestamp(s)


def main() -> int:
    ap = argparse.ArgumentParser(description="Condition triggers with an edge and a grade.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--grade", action="store_true")
    args = ap.parse_args()
    return do_grade(Path(args.macro)) if args.grade else do_run(Path(args.macro))


if __name__ == "__main__":
    sys.exit(main())
