#!/usr/bin/env python3
"""
vidhi_rebuild.py - rebuild every Vidhi AI number from fresh data, in dependency order.

WHAT "GROWS BY ITSELF" HONESTLY MEANS HERE

This is not a model that trains. It is a pipeline that re-derives every figure on the planner from
whatever data the archive now holds, so the site gets more accurate as the archive grows without
anyone editing a number by hand.

That is the only sense in which this can learn: the inputs improve, so the outputs improve. The
logic does not rewrite itself, because a system that changes its own rules without review is not
more intelligent - it is unaccountable, and nobody would be able to tell a genuine improvement from
a silent regression.

WHAT REBUILDS, AND WHY IN THIS ORDER
  stock_history   the input everything else reads
  sip_engine      per-instrument SIP multipliers
  horizons        rolling windows by holding period
  behaviour       per-stock drawdown and recovery
  xsec            cross-sectional momentum and low volatility
  vidhi           the fund shortlists per horizon and risk
  planner         the asset records and correlations

Anything that fails is reported and skipped; the rest still rebuild. A partial refresh beats a run
that stops at the first missing file.

Usage
-----
  python scripts/vidhi_rebuild.py
  python scripts/vidhi_rebuild.py --only sip_engine,horizons
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

STEPS = [
    ("stock_history", ["scripts/collect_stock_history.py", "--resume"]),
    ("sip_engine", ["scripts/sip_engine.py"]),
    ("behaviour", ["scripts/build_behaviour.py"]),
    ("xsec", ["scripts/build_xsec.py"]),
    ("vidhi", ["scripts/build_vidhi.py"]),
    ("planner", ["scripts/build_planner.py"]),
]

STATE = "docs/vidhi_state.json"


def load_state():
    try:
        return json.loads(Path(STATE).read_text())
    except Exception:
        return {"runs": [], "last": {}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    want = set(s.strip() for s in args.only.split(",") if s.strip())

    state = load_state()
    results = []
    for name, cmd in STEPS:
        if want and name not in want:
            continue
        script = Path(cmd[0])
        if not script.exists():
            results.append({"step": name, "status": "missing", "detail": str(script)})
            print(f"  {name:<16} skipped - {script} not present")
            continue
        t0 = datetime.now(timezone.utc)
        try:
            r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True, timeout=2400)
            ok = r.returncode == 0
            results.append({"step": name, "status": "ok" if ok else "failed",
                            "seconds": round((datetime.now(timezone.utc) - t0).total_seconds(), 1),
                            "tail": (r.stdout or "").strip().splitlines()[-3:]})
            print(f"  {name:<16} {'ok' if ok else 'failed'}")
        except subprocess.TimeoutExpired:
            results.append({"step": name, "status": "timeout"})
            print(f"  {name:<16} timed out")
        except Exception as e:
            results.append({"step": name, "status": "error", "detail": f"{type(e).__name__}: {e}"})
            print(f"  {name:<16} error - {type(e).__name__}")

    ok = sum(1 for r in results if r["status"] == "ok")
    state["runs"] = (state.get("runs") or [])[-20:] + [{
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ok": ok, "total": len(results), "steps": results,
    }]
    state["last"] = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "ok": ok, "total": len(results)}
    Path(STATE).parent.mkdir(parents=True, exist_ok=True)
    Path(STATE).write_text(json.dumps(state, indent=1))
    print(f"-> {STATE} | {ok} of {len(results)} steps rebuilt")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
