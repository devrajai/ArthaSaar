#!/usr/bin/env python3
"""build_corp_action_study.py - Ex-date reality check for dividends, splits & bonuses.

Joins docs/corp_actions.json (recent dividends/splits/buybacks) and
docs/corporate_actions.json (historical splits/bonuses since 2019) against daily
OHLC bars inside data/stock_history/ (runs inside CI). Measures whether prices
actually gained or simply adjusted around the ex-date vs all-session baseline.
"""
from __future__ import annotations

import datetime
import json
import statistics
import sys
from pathlib import Path


def _summarize(vals: list[float]) -> dict | None:
    if not vals:
        return None
    return {
        "n": len(vals),
        "mean_pct": round(sum(vals) / len(vals), 3),
        "median_pct": round(statistics.median(vals), 3),
        "up_pct": round(100.0 * sum(1 for x in vals if x > 0) / len(vals), 1),
    }


def _load_close_series(stock_dir: Path, sym: str) -> list[tuple[str, float]] | None:
    for cand in (stock_dir / f"{sym}.json", stock_dir / f"{sym}.csv"):
        if not cand.exists():
            continue
        if cand.suffix == ".json":
            try:
                j = json.loads(cand.read_text(encoding="utf-8"))
                rows = j if isinstance(j, list) else (j.get("rows") or j.get("data") or [])
                out = []
                for r in rows:
                    if isinstance(r, dict) and r.get("d") and r.get("c") is not None:
                        out.append((str(r["d"])[:10], float(r["c"])))
                    elif isinstance(r, list) and len(r) >= 5 and r[4] is not None:
                        out.append((str(r[0])[:10], float(r[4])))
                return sorted(out) if len(out) >= 30 else None
            except Exception:
                return None
    return None


def build(docs: Path, stock_dir: Path, out_path: Path) -> dict:
    ca_recent = json.loads((docs / "corp_actions.json").read_text(encoding="utf-8")) if (docs / "corp_actions.json").exists() else {}
    ca_hist = json.loads((docs / "corporate_actions.json").read_text(encoding="utf-8")) if (docs / "corporate_actions.json").exists() else {}

    events = []
    for it in ca_recent.get("items") or []:
        if it.get("s") and it.get("d") and it.get("k"):
            events.append({"sym": it["s"], "date": str(it["d"])[:10], "kind": str(it["k"]).lower()})
    for r in ca_hist.get("records") or []:
        if r.get("symbol") and r.get("ex_date") and r.get("type"):
            events.append({"sym": r["symbol"], "date": str(r["ex_date"])[:10], "kind": str(r["type"]).lower()})

    kind_counts: dict[str, int] = {}
    for ev in events:
        kind_counts[ev["kind"]] = kind_counts.get(ev["kind"], 0) + 1

    if not stock_dir.exists():
        payload = {
            "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "awaiting_stock_history",
            "events_catalogued": len(events),
            "kind_counts": kind_counts,
            "by_kind": {},
            "note": (
                "Event catalogue is loaded from docs/corp_actions.json and docs/corporate_actions.json. "
                "Full -5d / 0d / +5d / +20d price-drop returns compute automatically inside CI when "
                "data/stock_history/ is present (JSON bars)."
            ),
        }
        out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        return payload

    by_kind: dict[str, dict[str, list[float]]] = {}
    cache: dict[str, list[tuple[str, float]] | None] = {}
    matched = 0
    for ev in events:
        sym = ev["sym"]
        if sym not in cache:
            cache[sym] = _load_close_series(stock_dir, sym)
        ser = cache[sym]
        if not ser:
            continue
        dates = [d for d, _ in ser]
        # Find exact or first session >= ex_date
        idx = next((i for i, d in enumerate(dates) if d >= ev["date"]), None)
        if idx is None or idx < 5 or idx + 20 >= len(ser):
            continue
        c_prev = ser[idx - 1][1]
        c_m5 = ser[idx - 5][1]
        c_0 = ser[idx][1]
        c_p5 = ser[idx + 5][1]
        c_p20 = ser[idx + 20][1]
        if min(c_prev, c_m5, c_0, c_p5, c_p20) <= 0:
            continue
        bucket = by_kind.setdefault(ev["kind"], {"pre5": [], "day0": [], "post5": [], "post20": []})
        r0 = (c_0 / c_prev - 1.0) * 100.0
        if abs(r0) > 60:
            continue  # guard unadjusted split jumps
        bucket["pre5"].append((c_prev / c_m5 - 1.0) * 100.0)
        bucket["day0"].append(r0)
        bucket["post5"].append((c_p5 / c_0 - 1.0) * 100.0)
        bucket["post20"].append((c_p20 / c_0 - 1.0) * 100.0)
        matched += 1

    summary = {k: {w: _summarize(vs) for w, vs in d.items()} for k, d in by_kind.items()}
    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "ok" if matched else "no_matching_bars",
        "events_catalogued": len(events),
        "events_matched": matched,
        "kind_counts": kind_counts,
        "by_kind": summary,
        "caveat": (
            "Split/bonus prices are sometimes retroactively adjusted in EOD archives; dividends "
            "typically drop close to the dividend amount on ex-date. Moves >60% on day 0 are excluded."
        ),
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    s = _summarize([1.0, -1.0, 3.0])
    assert s["n"] == 3 and s["mean_pct"] == 1.0 and s["up_pct"] == 66.7
    print("build_corp_action_study self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    docs = Path(args[args.index("--docs") + 1]) if "--docs" in args else Path("docs")
    sdir = Path(args[args.index("--stocks") + 1]) if "--stocks" in args else Path("data/stock_history")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else docs / "corp_action_study.json"
    p = build(docs, sdir, out)
    print(f"corp_action_study.json: status={p['status']}, catalogued={p['events_catalogued']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
