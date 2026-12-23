#!/usr/bin/env python3
"""build_real_macro.py - RBI Repo cycle, 10Y G-Sec term spread & Real Repo Rate slot.

Uses existing docs/repo.json (27 RBI moves since 2015) and docs/india_bond.json
(3,376 daily 10Y G-Sec yields). If data/macro/india_cpi_monthly.csv (columns:
date,cpi_yoy) is later added from MoSPI/RBI DBIE, automatically computes the
historical Real Repo Rate (Repo - CPI YoY) series. Zero fabricated CPI values.
"""
from __future__ import annotations

import csv
import datetime
import json
import statistics
import sys
from pathlib import Path


def _summarize_moves(rows: list[dict], label: str) -> dict:
    horizons = {}
    for h in ("m1", "m3", "m6", "m12"):
        vals = [float(r[h]) for r in rows if r.get(h) is not None]
        if vals:
            horizons[h] = {
                "n": len(vals),
                "mean_pct": round(sum(vals) / len(vals), 2),
                "median_pct": round(statistics.median(vals), 2),
                "up_pct": round(100.0 * sum(1 for x in vals if x > 0) / len(vals), 1),
            }
    return {"label": label, "count": len(rows), "horizons": horizons}


def build(docs: Path, macro_dir: Path, out_path: Path) -> dict:
    repo = json.loads((docs / "repo.json").read_text(encoding="utf-8"))
    bond = json.loads((docs / "india_bond.json").read_text(encoding="utf-8")) if (docs / "india_bond.json").exists() else {}

    rows = repo.get("rows") or []
    cuts = [r for r in rows if (r.get("change_bp") or 0) < 0]
    hikes = [r for r in rows if (r.get("change_bp") or 0) > 0]

    current_repo = repo.get("current")
    latest_10y = bond.get("latest")
    term_spread = round(float(latest_10y) - float(current_repo), 2) if (latest_10y is not None and current_repo is not None) else None

    # Optional real MoSPI CPI CSV (date,cpi_yoy)
    cpi_path = macro_dir / "india_cpi_monthly.csv"
    cpi_series = []
    if cpi_path.exists():
        with cpi_path.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                d = (r.get("date") or "").strip()[:7]
                v = (r.get("cpi_yoy") or "").strip()
                if d and v:
                    try:
                        cpi_series.append({"m": d, "cpi_yoy": round(float(v), 2)})
                    except ValueError:
                        pass
        cpi_series.sort(key=lambda x: x["m"])

    latest_cpi = cpi_series[-1]["cpi_yoy"] if cpi_series else None
    real_repo = round(float(current_repo) - float(latest_cpi), 2) if (current_repo is not None and latest_cpi is not None) else None

    # Monthly 10Y G-Sec trend (last 48 months)
    bond_monthly = {}
    for row in bond.get("series") or []:
        if len(row) >= 2 and row[1] is not None:
            bond_monthly[str(row[0])[:7]] = round(float(row[1]), 3)
    bond_tail = [{"m": m, "y10": bond_monthly[m]} for m in sorted(bond_monthly)[-48:]]

    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo_updated": repo.get("updated"),
        "bond_updated": bond.get("updated"),
        "current_repo_pct": current_repo,
        "latest_10y_gsec_pct": latest_10y,
        "term_spread_10y_minus_repo_pp": term_spread,
        "cpi_status": "loaded" if cpi_series else "awaiting_archive",
        "latest_cpi_yoy_pct": latest_cpi,
        "real_repo_pct": real_repo,
        "cpi_series": cpi_series[-120:],
        "moves_count": len(rows),
        "cuts_vs_hikes": {
            "cuts": _summarize_moves(cuts, "RBI Rate Cuts"),
            "hikes": _summarize_moves(hikes, "RBI Rate Hikes"),
        },
        "recent_moves": rows[-12:],
        "bond_10y_48m": bond_tail,
        "caveat": (
            (
                "Real Repo Rate = current RBI Repo Rate minus latest monthly CPI YoY "
                "(data/macro/india_cpi_monthly.csv, FRED INDCPIALLMINMEI). "
                if cpi_series else
                "Monthly CPI CSV is not yet in data/macro/india_cpi_monthly.csv, so Real Repo Rate stays blank — never guessed. "
            )
            + "Term spread = 10Y G-Sec yield minus Repo rate. "
            + "Historical RBI moves and post-move Nifty returns come from docs/repo.json (2015-2026)."
        ),
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    s = _summarize_moves([{"m1": 2.0, "m12": 10.0}, {"m1": -1.0, "m12": 4.0}], "T")
    assert s["count"] == 2 and s["horizons"]["m1"]["mean_pct"] == 0.5 and s["horizons"]["m12"]["up_pct"] == 100.0
    print("build_real_macro self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    docs = Path(args[args.index("--docs") + 1]) if "--docs" in args else Path("docs")
    macro = Path(args[args.index("--macro") + 1]) if "--macro" in args else Path("data/macro")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else docs / "macro_real.json"
    p = build(docs, macro, out)
    print(f"macro_real.json: repo={p['current_repo_pct']}%, 10y={p['latest_10y_gsec_pct']}%, spread={p['term_spread_10y_minus_repo_pp']}pp, cpi={p['cpi_status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
