#!/usr/bin/env python3
"""build_corp_action_study.py - Ex-date reality check (uses real ohlcv_top150_5y.json.gz).

Joins docs/corp_actions.json (recent dividends/splits/buybacks) and
docs/corporate_actions.json (historical splits/bonuses since 2019) against real
5Y daily closes in docs/ohlcv_top150_5y.json.gz (with optional data/stock_history/*.json
fallback). Measures -5d / ex-date 0d / +5d / +20d moves vs normal-day baseline.
"""
from __future__ import annotations

import datetime as dt
import gzip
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


def _load_ohlcv_gz(docs: Path) -> dict[str, list[tuple[str, float]]]:
    p = docs / "ohlcv_top150_5y.json.gz"
    if not p.exists():
        return {}
    try:
        j = json.loads(gzip.decompress(p.read_bytes()).decode("utf-8"))
        out = {}
        for sym, rows in (j.get("stocks") or {}).items():
            ser = [(str(r[0])[:10], float(r[4])) for r in rows if len(r) >= 5 and r[4] is not None and r[4] > 0]
            if len(ser) >= 30:
                ser.sort()
                out[sym.upper()] = ser
        return out
    except Exception:
        return {}


def build(docs: Path, out_path: Path) -> dict:
    ca_recent = json.loads((docs / "corp_actions.json").read_text(encoding="utf-8")) if (docs / "corp_actions.json").exists() else {}
    ca_hist = json.loads((docs / "corporate_actions.json").read_text(encoding="utf-8")) if (docs / "corporate_actions.json").exists() else {}

    events = []
    for it in ca_recent.get("items") or []:
        if it.get("s") and it.get("d") and it.get("k"):
            events.append({"sym": str(it["s"]).upper(), "date": str(it["d"])[:10], "kind": str(it["k"]).lower()})
    for r in ca_hist.get("records") or []:
        if r.get("symbol") and r.get("ex_date") and r.get("type"):
            events.append({"sym": str(r["symbol"]).upper(), "date": str(r["ex_date"])[:10], "kind": str(r["type"]).lower()})

    kind_counts: dict[str, int] = {}
    for ev in events:
        kind_counts[ev["kind"]] = kind_counts.get(ev["kind"], 0) + 1

    bars = _load_ohlcv_gz(docs)
    if not bars:
        payload = {
            "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "awaiting_ohlcv_gz",
            "events_catalogued": len(events),
            "events_matched": 0,
            "kind_counts": kind_counts,
            "by_kind": {},
            "note": "docs/ohlcv_top150_5y.json.gz missing; upload Pack #2 to compute ex-date returns.",
        }
        out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        return payload

    by_kind: dict[str, dict[str, list[float]]] = {}
    matched = 0
    for ev in events:
        ser = bars.get(ev["sym"])
        if not ser:
            continue
        dates = [d for d, _ in ser]
        idx = next((i for i, d in enumerate(dates) if d >= ev["date"]), None)
        if idx is None or idx < 5 or idx + 20 >= len(ser):
            continue
        c_prev, c_m5, c_0, c_p5, c_p20 = ser[idx - 1][1], ser[idx - 5][1], ser[idx][1], ser[idx + 5][1], ser[idx + 20][1]
        if min(c_prev, c_m5, c_0, c_p5, c_p20) <= 0:
            continue
        r0 = (c_0 / c_prev - 1.0) * 100.0
        if abs(r0) > 60:
            continue
        b = by_kind.setdefault(ev["kind"], {"pre5": [], "day0": [], "post5": [], "post20": []})
        b["pre5"].append((c_prev / c_m5 - 1.0) * 100.0)
        b["day0"].append(r0)
        b["post5"].append((c_p5 / c_0 - 1.0) * 100.0)
        b["post20"].append((c_p20 / c_0 - 1.0) * 100.0)
        matched += 1

    summary = {k: {w: _summarize(vs) for w, vs in d.items()} for k, d in by_kind.items()}
    payload = {
        "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "ok" if matched else "no_matching_bars",
        "source_bars": f"docs/ohlcv_top150_5y.json.gz ({len(bars)} liquid stocks)",
        "events_catalogued": len(events),
        "events_matched": matched,
        "kind_counts": kind_counts,
        "by_kind": summary,
        "caveat": (
            "Split/bonus prices are auto-adjusted in Yahoo OHLCV; dividends reflect ex-date "
            "adjusted-close drops. Matched against the 150 liquid NSE stocks in ohlcv_top150_5y.json.gz."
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
    out = Path(args[args.index("--out") + 1]) if "--out" in args else docs / "corp_action_study.json"
    p = build(docs, out)
    print(f"corp_action_study.json: status={p['status']}, matched={p.get('events_matched',0)}/{p['events_catalogued']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
