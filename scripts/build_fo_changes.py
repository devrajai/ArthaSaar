#!/usr/bin/env python3
"""build_fo_changes.py - Build docs/fo_changes.json for F&O inclusions & exits watch.

Pure stdlib (no pandas/pyarrow). Reads:
  - data/fo/fo_changes.json          (curated circular-cited additions & exits)
  - docs/stocks.json                 (latest repo snapshot price, RSI, trend, P/E, sector)
  - docs/fo_membership.json.gz       (auto-checked to flip pending -> active / exited)

Follows the repo table contract (columns, rows, total) and keeps missing metrics as null.
Never fabricates prices, lot sizes, or recommendations.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

COLUMNS = [
    "phase", "action", "effective", "symbol", "name", "status",
    "close", "rsi_14", "adx", "trend", "pe", "sector", "circular", "alias",
]


def load_stocks_map(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8")).get("stocks") or {}
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if not isinstance(v, dict):
                continue
            sym = str(v.get("symbol") or k.replace(".NS", "")).strip().upper()
            out[sym] = v
    return out


def load_membership_summary(path: Path) -> tuple[str | None, set[str], dict]:
    if not path.exists():
        return None, set(), {"prev": None, "latest": None, "added": [], "removed": []}
    obj = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    rows = obj.get("rows") or []
    by_day: dict[str, set[str]] = {}
    for r in rows:
        if len(r) >= 2 and r[0] and r[1]:
            by_day.setdefault(str(r[0])[:10], set()).add(str(r[1]).strip().upper())
    dates = sorted(by_day)
    if not dates:
        return None, set(), {"prev": None, "latest": None, "added": [], "removed": []}
    last_d = dates[-1]
    diff = {"prev": None, "latest": last_d, "added": [], "removed": []}
    if len(dates) >= 2:
        prev_d = dates[-2]
        diff["prev"] = prev_d
        diff["added"] = sorted(by_day[last_d] - by_day[prev_d])
        diff["removed"] = sorted(by_day[prev_d] - by_day[last_d])
    return last_d, by_day[last_d], diff


def build(seed_path: Path, stocks_path: Path, mem_path: Path, out_path: Path) -> dict:
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    stocks = load_stocks_map(stocks_path)
    mem_date, mem_syms, mem_diff = load_membership_summary(mem_path)

    entries = []
    table_rows = []
    for ev in seed.get("events") or []:
        phase = ev.get("phase") or ""
        action = ev.get("action") or "add"
        eff = ev.get("effective") or ""
        circ = ev.get("circular") or ""
        lot_notice = ev.get("lot_size_notice")
        cond = ev.get("condition") or ""
        for item in ev.get("symbols") or []:
            sym = str(item.get("symbol") or "").strip().upper()
            if not sym:
                continue
            in_fo = sym in mem_syms
            if action == "add":
                status = "active_in_fo" if in_fo else "scheduled"
            else:
                status = "exited_fo" if not in_fo else "scheduled_exit"
            s = stocks.get(sym) or {}
            tech = s.get("tech") or {}
            fund = s.get("fund") or {}
            rec = {
                "phase": phase,
                "action": action,
                "effective": eff,
                "symbol": sym,
                "name": item.get("name") or s.get("name") or sym,
                "alias": item.get("alias"),
                "status": status,
                "in_fo_latest": in_fo,
                "close": s.get("close"),
                "rsi_14": tech.get("rsi_14"),
                "adx": tech.get("adx"),
                "trend": tech.get("trend"),
                "pe": fund.get("pe"),
                "sector": s.get("sector"),
                "circular": circ,
                "lot_size_notice": lot_notice,
                "condition": cond,
            }
            entries.append(rec)
            table_rows.append([rec.get(c) for c in COLUMNS])

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": seed.get("source") or "NSE F&O circulars",
        "membership_as_of": mem_date,
        "membership_count": len(mem_syms),
        "recent_membership_diff": mem_diff,
        "count": len(entries),
        "entries": entries,
        "columns": COLUMNS,
        "rows": table_rows,
        "total": len(table_rows),
        "caveat": seed.get("caveat") or "",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        seed = t / "seed.json"
        seed.write_text(json.dumps({
            "source": "test",
            "caveat": "test",
            "events": [
                {"phase": "P1", "action": "add", "effective": "2026-12-30", "circular": "C1",
                 "symbols": [{"symbol": "CUPID", "name": "Cupid"}, {"symbol": "GROWW", "name": "Groww"}]},
                {"phase": "Exit", "action": "remove", "effective": "2026-12-30", "circular": "C2",
                 "symbols": [{"symbol": "POLYCAB", "name": "Polycab"}]},
            ],
        }), encoding="utf-8")
        st = t / "stocks.json"
        st.write_text(json.dumps({"stocks": {"CUPID.NS": {"symbol": "CUPID", "close": 400.0, "tech": {"rsi_14": 60.0}, "fund": {"pe": 300.0}}}}), encoding="utf-8")
        fm = t / "fo_membership.json.gz"
        fm.write_bytes(gzip.compress(json.dumps({"rows": [["2026-12-21", "POLYCAB"], ["2026-12-30", "CUPID"]]}).encode("utf-8")))
        out = t / "out.json"
        p = build(seed, st, fm, out)
        by_s = {e["symbol"]: e for e in p["entries"]}
        assert by_s["CUPID"]["status"] == "active_in_fo" and by_s["CUPID"]["close"] == 400.0
        assert by_s["GROWW"]["status"] == "scheduled" and by_s["GROWW"]["close"] is None
        assert by_s["POLYCAB"]["status"] == "exited_fo"
        assert p["total"] == len(p["rows"]) == 3
    print("build_fo_changes self-test PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build docs/fo_changes.json from curated NSE F&O circulars.")
    ap.add_argument("--seed", default="data/fo/fo_changes.json")
    ap.add_argument("--stocks", default="docs/stocks.json")
    ap.add_argument("--membership", default="docs/fo_membership.json.gz")
    ap.add_argument("--out", default="docs/fo_changes.json")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    p = build(Path(args.seed), Path(args.stocks), Path(args.membership), Path(args.out))
    print(f"fo_changes.json: count={p['count']} | membership_as_of={p['membership_as_of']} ({p['membership_count']} symbols)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
