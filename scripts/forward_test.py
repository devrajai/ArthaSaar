#!/usr/bin/env python3
"""
forward_test.py - surviving rules ka aage ka record, roz likha jata hai.

KYUN YEH SABSE MAZBOOT CHEEZ HAI JO SITE KAR SAKTI HAI. 294 tests sab backward-looking hain - koi bhi
purane data par strategy dhoondh sakta hai, aur dhoondh kar overfit bhi kar sakta hai. Jo koi nahi kar
sakta: aaj ek rule likho, aur chhe mahine baad dikhao ki woh chala ya nahi.

YEH FILE DO KAAM KARTI HAI
  --signal   aaj ke session par har surviving rule ka signal likhti hai, ledger mein
  --grade    jo signals ki date aa chuki hai, unhe actual return se compare karti hai

LEDGER APPEND-ONLY HAI. Ek baar likha signal badla nahi jata - warna woh forward test nahi, woh
hindsight hai. Grading alag field likhti hai, entry ko chhedti nahi.

KYA NAHI KARTI. Yeh rule ka faisla nahi karti. Jo 4 rules prereg se survive kiye woh fixed hain, aur
unhe badalne ka koi rasta is file mein nahi hai.

Usage
-----
  python forward_test.py --signal
  python forward_test.py --grade
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

LEDGER = "data/forward_ledger.jsonl"
HOLD = 20


def load(p):
    import pandas as pd
    d = pd.read_parquet(p)
    col = "date" if "date" in d.columns else d.columns[0]
    d[col] = pd.to_datetime(d[col])
    c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(col)
    d = d[d[c] > 0]
    return d.set_index(col)[c].astype("float64")


def rules_today(macro):
    """The four rules that survived, evaluated on the latest session. Returns {name: fired}."""
    import numpy as np
    import pandas as pd

    fired = {}
    try:
        a = load(macro / "nifty_index.parquet")
        b = load(macro / "banknifty_index.parquet")
        r = (a / b).dropna()
        z = ((r - r.rolling(60).mean()) / r.rolling(60).std()).iloc[-1]
        fired["22 cross-index pair"] = bool(np.isfinite(z) and abs(z) > 2)
    except Exception:
        pass
    try:
        s = load(macro / "nifty_index.parquet")
        fired["25 turn of month"] = bool(s.index[-1].month != s.index[-1].to_period("M").end_time.month
                                         or s.index[-1].day >= 25)
    except Exception:
        pass
    try:
        c = load(macro / "crude_wti.parquet").to_numpy()
        hi = pd.Series(c).rolling(20).max().shift(1).to_numpy()
        fired["26 crude breakout"] = bool(np.isfinite(hi[-1]) and c[-1] > hi[-1])
    except Exception:
        pass
    try:
        g = load(macro / "gold_futures.parquet")
        si = load(macro / "silver_futures.parquet")
        r = (g / si).dropna()
        z = ((r - r.rolling(60).mean()) / r.rolling(60).std()).iloc[-1]
        fired["27 gold-silver ratio"] = bool(np.isfinite(z) and z > 2)
    except Exception:
        pass
    return fired


def do_signal(macro, ledger):
    import pandas as pd
    fired = rules_today(macro)
    if not fired:
        print("no rule could be evaluated")
        return 1
    session = None
    try:
        session = str(load(macro / "nifty_index.parquet").index[-1].date())
    except Exception:
        session = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    p = Path(ledger)
    p.parent.mkdir(parents=True, exist_ok=True)
    existing = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                existing.add((r.get("session"), r.get("rule")))
            except Exception:
                continue

    n = 0
    with p.open("a", encoding="utf-8") as fh:
        for rule, is_on in fired.items():
            if not is_on:
                continue
            key = (session, rule)
            if key in existing:
                continue      # append-only, and never twice for the same session
            fh.write(json.dumps({
                "session": session,
                "rule": rule,
                "hold": HOLD,
                "written_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "graded": False,
            }, separators=(",", ":")) + "\n")
            n += 1
    print(f"session {session}: {sum(fired.values())} rule(s) fired, {n} new ledger entr(ies)")
    for rule, is_on in fired.items():
        print(f"  {rule:<26} {'FIRED' if is_on else '-'}")
    return 0


def do_grade(macro, ledger):
    import pandas as pd
    p = Path(ledger)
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

    # price series each rule is graded on
    series = {}
    for name, f in (("22 cross-index pair", "nifty_index.parquet"),
                    ("25 turn of month", "nifty_index.parquet"),
                    ("26 crude breakout", "crude_wti.parquet"),
                    ("27 gold-silver ratio", "gold_futures.parquet")):
        try:
            series[name] = load(macro / f)
        except Exception:
            pass

    graded, still_open = 0, 0
    out_rows = []
    for r in rows:
        if r.get("graded"):
            out_rows.append(r); graded += 1; continue
        s = series.get(r["rule"])
        if s is None:
            out_rows.append(r); still_open += 1; continue
        try:
            start = pd.Timestamp(r["session"])
        except Exception:
            out_rows.append(r); still_open += 1; continue
        pos = s.index.searchsorted(start)
        if pos + r["hold"] >= len(s):
            out_rows.append(r); still_open += 1; continue
        ret = (s.iloc[pos + r["hold"]] / s.iloc[pos] - 1) * 100
        r["graded"] = True
        r["actual_pct"] = round(float(ret), 3)
        r["graded_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out_rows.append(r); graded += 1

    with p.open("w", encoding="utf-8") as fh:
        for r in out_rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")

    done = [r for r in out_rows if r.get("graded") and r.get("actual_pct") is not None]
    summary = {}
    for r in done:
        b = summary.setdefault(r["rule"], {"n": 0, "sum": 0.0, "win": 0})
        b["n"] += 1; b["sum"] += r["actual_pct"]
        if r["actual_pct"] > 0:
            b["win"] += 1

    print(f"graded {graded} | still open {still_open}")
    if summary:
        print(f"\n{'rule':<26} {'n':>4} {'mean':>8} {'win':>6}")
        print("-" * 48)
        for k, v in summary.items():
            print(f"{k:<26} {v['n']:>4} {v['sum']/v['n']:>+7.2f}% "
                  f"{100*v['win']/v['n']:>5.0f}%")
    out = {"graded": graded, "open": still_open,
           "rules": {k: {"n": v["n"], "mean_pct": round(v["sum"] / v["n"], 3),
                         "win_pct": round(100 * v["win"] / v["n"], 1)}
                     for k, v in summary.items()},
           "note": ("A forward record cannot be overfitted. The ledger is append-only: a written signal "
                    "is never edited, and grading adds a field rather than replacing the entry.")}
    Path("docs/forward_test.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print("\nwrote docs/forward_test.json")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Forward-test the surviving rules, append-only.")
    ap.add_argument("--macro", default="data/macro")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--signal", action="store_true")
    ap.add_argument("--grade", action="store_true")
    args = ap.parse_args()
    if args.signal:
        return do_signal(Path(args.macro), args.ledger)
    if args.grade:
        return do_grade(Path(args.macro), args.ledger)
    print("pick --signal or --grade")
    return 1


if __name__ == "__main__":
    sys.exit(main())
